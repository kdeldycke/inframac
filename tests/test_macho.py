"""The read of the small strings that arm64 code builds."""

from __future__ import annotations

import struct

import pytest

from inframac.engine.macho import WINDOW, small_strings

ARM64 = 0x0100000C
X86_64 = 0x01000007
NOP = 0xD503201F
CODE = 0x80000400
"""The attributes of a section of instructions."""


def moves(register: int, value: int) -> list[int]:
    """The `MOVZ` and `MOVK` instructions that build `value` in `register`.

    A value of 32 bits takes the 32-bit forms, as a compiler emits them.
    """
    wide = value >> 32 != 0
    parts = [
        (shift, (value >> shift) & 0xFFFF)
        for shift in range(0, 64 if wide else 32, 16)
        if (value >> shift) & 0xFFFF
    ]
    first, other = (0xD2800000, 0xF2800000) if wide else (0x52800000, 0x72800000)
    return [
        (other if index else first) | shift // 16 << 21 | part << 5 | register
        for index, (shift, part) in enumerate(parts)
    ]


def build(text: bytes, gap: int = 0) -> list[int]:
    """The instructions that build `text` as a small string in ASCII, with `gap`
    instructions between the two words."""
    # Bytes 0 to 14 hold the text, and the last byte `0xE0` plus the length.
    whole = text.ljust(15, b"\0") + bytes([0xE0 | len(text)])
    first = moves(8, int.from_bytes(whole[:8], "little"))
    second = moves(9, int.from_bytes(whole[8:], "little"))
    return [*first, *[NOP] * gap, *second, NOP]


def code(*texts: bytes) -> bytes:
    """The instructions that build each of `texts`, too far apart to pair."""
    words = [word for text in texts for word in [*build(text), *[NOP] * 2 * WINDOW]]
    return struct.pack(f"<{len(words)}I", *words)


def section(name: bytes, size: int, at: int, flags: int) -> bytes:
    """A `section_64` of the segment `__TEXT`, with no relocation."""
    fields = (at, 2, 0, 0, flags, 0, 0, 0)
    return struct.pack("<16s16sQQ8I", name, b"__TEXT", 0, size, *fields)


def thin(text: bytes = b"", data: bytes = b"", cpu_type: int = ARM64) -> bytes:
    """A thin Mach-O file with a section of code and a section of data."""
    commands = 72 + 2 * 80
    start = 32 + commands
    size = start + len(text) + len(data)
    return (
        struct.pack("<IiiIIIII", 0xFEEDFACF, cpu_type, 0, 2, 1, commands, 0, 0)
        + struct.pack(
            "<II16s4Q2i2I", 0x19, commands, b"__TEXT", 0, size, 0, size, 5, 5, 2, 0
        )
        + section(b"__text", len(text), start, CODE)
        + section(b"__const", len(data), start + len(text), 0)
        + text
        + data
    )


def universal(slices: list[tuple[int, bytes]], *, wide: bool = False) -> bytes:
    """A universal file of `slices`, each a CPU type and a thin file."""
    stride = 32 if wide else 20
    at = 8 + stride * len(slices)
    entries = []
    bodies = b""
    for cpu_type, body in slices:
        if wide:
            entries.append(struct.pack(">iiQQII", cpu_type, 0, at, len(body), 2, 0))
        else:
            entries.append(struct.pack(">iiIII", cpu_type, 0, at, len(body), 2))
        bodies += body
        at += len(body)
    magic = 0xCAFEBABF if wide else 0xCAFEBABE
    return struct.pack(">II", magic, len(slices)) + b"".join(entries) + bodies


@pytest.mark.parametrize(
    ("lengths", "found"),
    [
        (
            range(1, 16),
            {b"Fig", b"Apples", b"OrchardHarvest", b"BlueberryMuffin"},
        ),
        ({6}, {b"Apples"}),
    ],
)
def test_small_strings_reads_the_code_of_a_thin_file(tmp_path, lengths, found):
    """A word of 32 bits takes the 32-bit instructions, and a 15-byte string fills
    the low byte of its top write. A section of data is not read."""
    path = tmp_path / "orchard"
    texts = (b"Fig", b"Apples", b"OrchardHarvest", b"BlueberryMuffin")
    path.write_bytes(thin(code(*texts), data=code(b"Quince")))
    assert small_strings(path, lengths) == found


def test_small_strings_of_a_thin_file_of_another_cpu(tmp_path):
    """A slice of another CPU is not read, even when its code builds a small string
    as arm64 code does."""
    path = tmp_path / "orchard"
    path.write_bytes(thin(code(b"Apples"), cpu_type=X86_64))
    assert small_strings(path, range(1, 16)) == set()


@pytest.mark.parametrize(
    ("words", "found"),
    [
        (build(b"Apples"), {b"Apples"}),
        (build(b"Apples", WINDOW), set()),
        # The top write of the second word, a `MOVK` with no `MOVZ` before it.
        ([*build(b"Apples")[:3], 0xF2800000 | 3 << 21 | 0xE600 << 5 | 9], set()),
    ],
)
def test_small_strings_pairs_the_words_within_a_window(tmp_path, words, found):
    path = tmp_path / "orchard"
    path.write_bytes(thin(struct.pack(f"<{len(words)}I", *words)))
    assert small_strings(path, {6}) == found


@pytest.mark.parametrize("wide", [False, True])
def test_small_strings_reads_the_arm64_slice_of_a_universal_file(tmp_path, wide):
    path = tmp_path / "orchard"
    path.write_bytes(
        universal(
            [
                (X86_64, thin(code(b"Apples"), cpu_type=X86_64)),
                (ARM64, thin(code(b"Pears"))),
            ],
            wide=wide,
        )
    )
    assert small_strings(path, range(1, 16)) == {b"Pears"}


@pytest.mark.parametrize(
    ("magic", "found"),
    [(b"dyld_v1  arm64e\0", {b"Apples"}), (b"dyld_v1  x86_64\0", set())],
)
def test_small_strings_reads_the_mappings_of_code_of_the_shared_cache(
    tmp_path, magic, found
):
    """A mapping without the execute protection holds no code, nor a cache of
    another CPU."""
    path = tmp_path / "dyld_shared_cache"
    apples, pears = code(b"Apples"), code(b"Pears")
    mappings = ((0x60, apples, 5), (0x60 + len(apples), pears, 3))
    path.write_bytes(
        magic
        + struct.pack("<II", 0x20, len(mappings))
        + bytes(8)
        + b"".join(
            struct.pack("<QQQII", 0, len(body), at, protection, protection)
            for at, body, protection in mappings
        )
        + bytes(0x60 - 0x20 - 32 * len(mappings))
        + apples
        + pears
    )
    assert small_strings(path, range(1, 16)) == found


@pytest.mark.parametrize(
    "body", [None, b"", thin(code(b"Apples"))[:20], thin(code(b"Apples"))[:200]]
)
def test_small_strings_of_a_file_it_cannot_read(tmp_path, body):
    """A missing, empty or cut file has none."""
    path = tmp_path / "orchard"
    if body is not None:
        path.write_bytes(body)
    assert small_strings(path, range(1, 16)) == set()
