"""The private inventory: one TOML file per machine."""

from __future__ import annotations

import pytest

from inframac.inventory import (
    Account,
    InventoryError,
    StatusPage,
    load_inventory,
    parse_machine,
    select_machines,
)


def test_parse_machine():
    machine = parse_machine(
        "orchard",
        'roles = ["server"]\nhost = "orchard-mac"\n\n'
        '[[accounts]]\nname = "alice"\nroles = ["admin"]\n',
    )
    assert machine.transport == "ssh"
    assert machine.host == "orchard-mac"
    assert machine.accounts == (Account("alice", ("admin",)),)


def test_parse_machine_reads_the_steps_of_its_status_page():
    machine = parse_machine(
        "orchard",
        'host = "orchard-mac"\n\n[status-page]\ntitle = "Reach this Mac"\n'
        'steps = ["Accept the invite.", "Connect to `orchard-mac`."]\n',
    )
    assert machine.status_page == StatusPage(
        "Reach this Mac", ("Accept the invite.", "Connect to `orchard-mac`.")
    )
    assert machine.records == {}


def test_parse_machine_reads_its_guest_page():
    machine = parse_machine(
        "orchard",
        'host = "orchard-mac"\nguest-page = "http://orchard-mac.tail1234.ts.net:8080/"\n',
    )
    assert machine.guest_page == "http://orchard-mac.tail1234.ts.net:8080/"
    assert machine.records == {}


def test_parse_machine_reads_the_full_name_of_an_account():
    machine = parse_machine(
        "orchard",
        'host = "orchard-mac"\n\n[[accounts]]\nname = "bob"\n'
        'roles = ["guest"]\nfull-name = "Bob Apple"\n',
    )
    assert machine.accounts[0].full_name == "Bob Apple"


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ('roles = ["server"]', "needs a host"),
        ('transport = "local"\nhost = "x"', "takes no host"),
        ('transport = "ftp"', "transport must be one of"),
        ('host = "x"\ncolor = "red"', "unknown keys color"),
        ('host = "x"\nroles = "server"', "must be an array of strings"),
        ('host = "x"\nskip = "defaults:*"', "skip must be an array of strings"),
        ('host = "x"\nrevive = "defaults:*"', "revive must be an array of strings"),
        ('host = "x"\n[[accounts]]\nroles = []', "needs a name"),
        ('host = "x"\n[[accounts]]\nname = "a"\nfull-name = 1', "full-name is a"),
        (
            'host = "x"\n[[accounts]]\nname = "a"\n[[accounts]]\nname = "a"',
            "appears twice",
        ),
        ('host = "x"\n[status-page]\nsteps = ["a"]', "needs a title"),
        ('host = "x"\n[status-page]\ntitle = "t"', "needs at least one step"),
        ('host = "x"\n[status-page]\ntitle = "t"\nsteps = "a"', "array of strings"),
        (
            'host = "x"\n[status-page]\ntitle = "t"\nsteps = ["a"]\nlink = "b"',
            "title and steps only",
        ),
        ('host = "x"\nguest-page = "orchard-mac:8080"', "guest-page is the http"),
        ('host = "x"\nguest-page = 8080', "guest-page is the http"),
        ("host = ", "orchard"),
    ],
)
def test_parse_machine_refuses_bad_files(text, message):
    with pytest.raises(InventoryError, match=message):
        parse_machine("orchard", text)


def test_parse_machine_reads_the_records_it_skips():
    machine = parse_machine(
        "orchard", 'host = "orchard-mac"\nskip = ["defaults:org.example.weather:*"]\n'
    )
    assert machine.skip == ("defaults:org.example.weather:*",)
    assert machine.records == {}


def test_parse_machine_reads_the_retired_records_it_revives():
    machine = parse_machine(
        "orchard", 'host = "orchard-mac"\nrevive = ["defaults:org.example.weather:*"]\n'
    )
    assert machine.revive == ("defaults:org.example.weather:*",)
    assert machine.records == {}


def test_parse_machine_keeps_its_record_tables():
    machine = parse_machine(
        "orchard",
        'host = "orchard-mac"\n\n'
        '[[defaults]]\ndomain = "org.example.weather"\nkey = "Unit"\n'
        'value = "celsius"\nroles = ["base"]\n',
    )
    assert machine.records == {
        "defaults": [
            {
                "domain": "org.example.weather",
                "key": "Unit",
                "value": "celsius",
                "roles": ["base"],
            }
        ]
    }


def test_load_inventory(tmp_path):
    (tmp_path / "orchard.toml").write_text('host = "orchard-mac"\n', encoding="UTF-8")
    (tmp_path / "desk.toml").write_text('transport = "local"\n', encoding="UTF-8")
    machines = load_inventory(tmp_path)
    assert list(machines) == ["desk", "orchard"]
    assert [machine.name for machine in select_machines(machines, [])] == [
        "desk",
        "orchard",
    ]
    assert [machine.name for machine in select_machines(machines, ["orchard"])] == [
        "orchard"
    ]
    with pytest.raises(InventoryError, match="Unknown machines: meadow"):
        select_machines(machines, ["meadow"])


@pytest.mark.parametrize(
    ("files", "message"),
    [
        ({}, "No machine in"),
        (
            {"a.toml": 'transport = "local"', "b.toml": 'transport = "local"'},
            "Only the controller is local",
        ),
    ],
)
def test_load_inventory_refuses(tmp_path, files, message):
    for name, text in files.items():
        (tmp_path / name).write_text(text, encoding="UTF-8")
    with pytest.raises(InventoryError, match=message):
        load_inventory(tmp_path)


def test_load_inventory_needs_a_folder(tmp_path):
    with pytest.raises(InventoryError, match="No inventory folder"):
        load_inventory(tmp_path / "missing")


PAGE_FILE = (
    'host = "orchard-mac"\n\n'
    '[[file]]\npath = "/Library/WebServer/Documents/recipes.html"\n'
    'source = "../recipes.html"\nroot = true\nroles = ["server"]\n'
)


def test_a_file_record_reads_its_source_beside_the_inventory(tmp_path):
    (tmp_path / "recipes.html").write_text("<p>Soup</p>\n", encoding="UTF-8")
    folder = tmp_path / "inventory"
    folder.mkdir()
    (folder / "orchard.toml").write_text(PAGE_FILE, encoding="UTF-8")
    (table,) = load_inventory(folder)["orchard"].records["file"]
    assert table == {
        "path": "/Library/WebServer/Documents/recipes.html",
        "content": "<p>Soup</p>\n",
        "root": True,
        "roles": ["server"],
    }


@pytest.mark.parametrize(
    ("text", "folder", "message"),
    [
        (PAGE_FILE, False, "needs the folder of the machine file"),
        (PAGE_FILE, True, "the source ../recipes.html does not read"),
        (PAGE_FILE.replace("source =", 'content = "x"\nsource ='), True, "not both"),
        (PAGE_FILE.replace('"../recipes.html"', "1"), True, "source is a path"),
    ],
)
def test_parse_machine_refuses_a_bad_source(tmp_path, text, folder, message):
    with pytest.raises(InventoryError, match=message):
        parse_machine("orchard", text, tmp_path if folder else None)
