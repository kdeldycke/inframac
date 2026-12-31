"""Read the small strings that the arm64 code of a Mach-O file builds.

Swift keeps a string of up to {data}`SMALL_STRING_BYTES` bytes in the two 64-bit
words of the string value, not in a table of strings: a small string. The first
word holds bytes 0 to 7. The second word holds bytes 8 to 14, then a last byte
of `0xE0` plus the length, for a string in ASCII. On arm64, code builds each
word in a register, 16 bits at a time: a `MOVZ` instruction, then up to three
`MOVK` instructions. A word that fits in 32 bits takes their 32-bit forms, like
the first word of `VPN` in the code of macOS 27.3.1. The bytes of the string sit
in the immediates of these instructions, where `strings` cannot see them.

{func}`small_strings` finds each instruction that writes the top 16 bits of a
second word: a 64-bit `MOVZ` or `MOVK` with a shift of 48 and an immediate of
`0xE000` to `0xEFFF`. It rebuilds the values that the `MOVZ` and `MOVK`
instructions write to each register within {data}`WINDOW` instructions of it,
and pairs that second word with each other value as the first word. It reads the
code sections of a thin or universal Mach-O file, and the mappings of code of a
file of the shared cache of dyld, which holds the libraries of the frameworks. It
does not read:

- An x86_64 slice, whose instructions build the same strings in another way.
- A string that code builds at run time, or reads from a resource, like a NIB
  file.
- A string whose two words come from instructions more than {data}`WINDOW`
  instructions apart.
- A small string that a data section holds, which one `LDR` instruction loads
  into a 128-bit register.
- A small string with a character outside ASCII, which Swift marks with `0xA0`
  in place of `0xE0`.

On macOS 27.3.1, with Python 3.13, the scan read the 6.4 GB of arm64 code of the
binaries that `lint-records` scans in about the time that `strings` took on these
binaries.
"""

from __future__ import annotations

import mmap
import re
import struct
from typing import Final

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Collection, Sequence
    from pathlib import Path


CODE_SECTION_FLAGS: Final = 0x80000400
"""The attributes of a section that holds instructions: `S_ATTR_PURE_INSTRUCTIONS`
and `S_ATTR_SOME_INSTRUCTIONS`."""

CPU_TYPE_ARM64: Final = 0x0100000C
"""The CPU type of an arm64 or arm64e slice."""

DYLD_CACHE_MAGIC: Final = b"dyld_v1"
"""The start of each file of the shared cache of dyld."""

FAT_MAGIC: Final = 0xCAFEBABE
"""The magic of a universal file, big-endian, whose entries give 32-bit offsets."""

FAT_MAGIC_64: Final = 0xCAFEBABF
"""The magic of a universal file whose entries give 64-bit offsets."""

LC_SEGMENT_64: Final = 0x19
"""The load command of a 64-bit segment, which lists its sections."""

MH_MAGIC_64: Final = 0xFEEDFACF
"""The magic of a thin 64-bit Mach-O file, little-endian."""

MOVE_WIDE_MASK: Final = 0x7F800000
"""The bits that tell a `MOVZ` or a `MOVK` instruction, of either width."""

MOVK: Final = 0x72800000
"""The bits of a `MOVK` instruction under {data}`MOVE_WIDE_MASK`."""

MOVZ: Final = 0x52800000
"""The bits of a `MOVZ` instruction under {data}`MOVE_WIDE_MASK`."""

SMALL_STRING_BYTES: Final = 15
"""The longest string that Swift keeps as a small string."""

TOP_WRITE_RE: Final = re.compile(rb"[\xfc\xfd][\xd2\xf2]")
"""Bytes 2 and 3 of a 64-bit `MOVZ` or `MOVK` with a shift of 48 and an immediate
of `0xE000` to `0xEFFF`: the write of the top 16 bits of the second word of a
small string in ASCII."""

VM_PROT_EXECUTE: Final = 4
"""The protection of a mapping of the shared cache that holds code."""

WINDOW: Final = 12
"""The instructions that {func}`strings_at` reads on each side of the top write of
a second word. The compiler can move the instructions of the two words apart."""


def slice_code(data: bytes | mmap.mmap, base: int) -> list[tuple[int, int]]:
    """The ranges of the code sections of the thin arm64 Mach-O file at `base`.

    A slice of another CPU has none.
    """
    magic, cpu_type, _, _, commands = struct.unpack_from("<IiiII", data, base)
    if magic != MH_MAGIC_64 or cpu_type != CPU_TYPE_ARM64:
        return []
    ranges = []
    # The load commands follow the header of 32 bytes.
    offset = base + 32
    for _ in range(commands):
        command, size = struct.unpack_from("<II", data, offset)
        if command == LC_SEGMENT_64:
            # A segment of 72 bytes, with its count of sections at byte 64, comes
            # before its sections, of 80 bytes each.
            (sections,) = struct.unpack_from("<I", data, offset + 64)
            for index in range(sections):
                _, length, start, _, _, _, flags = struct.unpack_from(
                    "<QQIIIII", data, offset + 72 + 80 * index + 32
                )
                if flags & CODE_SECTION_FLAGS and start:
                    ranges.append((base + start, base + start + length))
        offset += size
    return ranges


def code_ranges(data: bytes | mmap.mmap) -> list[tuple[int, int]]:
    """The ranges of `data` that hold arm64 code.

    These are the code sections of a thin Mach-O file or of the arm64 slices of a
    universal file, and the mappings of code of a file of the shared cache.

    :raises struct.error: on data cut short.
    """
    if data[: len(DYLD_CACHE_MAGIC)] == DYLD_CACHE_MAGIC:
        if b"arm64" not in data[:16]:
            return []
        offset, count = struct.unpack_from("<II", data, 0x10)
        ranges = []
        for index in range(count):
            _, size, start, _, protection = struct.unpack_from(
                "<QQQII", data, offset + 32 * index
            )
            if protection & VM_PROT_EXECUTE:
                ranges.append((start, start + size))
        return ranges
    (magic,) = struct.unpack_from(">I", data, 0)
    if magic not in (FAT_MAGIC, FAT_MAGIC_64):
        return slice_code(data, 0)
    layout, stride = (">iiQ", 32) if magic == FAT_MAGIC_64 else (">iiI", 20)
    (count,) = struct.unpack_from(">I", data, 4)
    ranges = []
    for index in range(count):
        cpu_type, _, start = struct.unpack_from(layout, data, 8 + stride * index)
        if cpu_type == CPU_TYPE_ARM64:
            ranges.extend(slice_code(data, start))
    return ranges


def register_values(words: Sequence[int]) -> dict[int, list[list[int]]]:
    """The values that the `MOVZ` and `MOVK` instructions of `words` build.

    A `MOVZ` starts a value in its register, and each `MOVK` of that register after
    it changes 16 bits of the value. A 32-bit instruction writes the low half of
    the register, and clears the high half.

    :return: for each register, its values in order, each as the index of its
        first instruction, the index of its last one, and the value.
    """
    built: dict[int, list[list[int]]] = {}
    for index, word in enumerate(words):
        operation = word & MOVE_WIDE_MASK
        if operation not in (MOVZ, MOVK):
            continue
        register = word & 31
        shift = 16 * ((word >> 21) & 3)
        part = ((word >> 5) & 0xFFFF) << shift
        if operation == MOVZ:
            built.setdefault(register, []).append([index, index, part])
        elif register in built:
            run = built[register][-1]
            kept = run[2] if word >> 31 else run[2] & 0xFFFFFFFF
            run[1:] = [index, kept & ~(0xFFFF << shift) | part]
    return built


def strings_at(
    data: bytes | mmap.mmap,
    position: int,
    start: int,
    end: int,
    lengths: Collection[int],
) -> set[bytes]:
    """The small strings that the code near the top write at `position` can build.

    :param start: the start of the code that holds `position`.
    :param end: the end of that code.
    :param lengths: the lengths of the strings to keep.
    """
    (word,) = struct.unpack_from("<I", data, position)
    immediate = (word >> 5) & 0xFFFF
    length = (immediate >> 8) & 0xF
    # The low byte of the immediate holds byte 14, which a shorter string leaves 0.
    if length not in lengths or (length < SMALL_STRING_BYTES and immediate & 0xFF):
        return set()
    low = max(start, position - 4 * WINDOW)
    high = min(end, position + 4 * (WINDOW + 1))
    values = register_values(struct.unpack_from(f"<{(high - low) // 4}I", data, low))
    here = (position - low) // 4
    register = word & 31
    second = next(
        (
            value
            for first, last, value in values.get(register, [])
            if first <= here <= last
        ),
        None,
    )
    if second is None:
        return set()
    tail = second.to_bytes(8, "little")[:7]
    found = set()
    for other, runs in values.items():
        if other == register:
            continue
        for _, _, value in runs:
            whole = value.to_bytes(8, "little") + tail
            if b"\0" not in whole[:length] and not any(whole[length:]):
                found.add(whole[:length])
    return found


def small_strings(path: Path, lengths: Collection[int]) -> set[bytes]:
    """The small strings of `lengths` bytes that the arm64 code of `path` can build.

    Each value of another register near a second word can be its first word, so
    the result also holds strings that the code never builds: look in it for
    known strings only. A file that cannot be read, or that holds no arm64 code,
    has none.
    """
    found: set[bytes] = set()
    try:
        with (
            path.open("rb") as handle,
            mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_READ) as data,
        ):
            for start, end in code_ranges(data):
                end = min(end, len(data))
                for match in TOP_WRITE_RE.finditer(data, start, end):
                    position = match.start() - 2
                    if position >= start and not (position - start) % 4:
                        found |= strings_at(data, position, start, end, lengths)
    except (OSError, ValueError, struct.error):
        return set()
    return found
