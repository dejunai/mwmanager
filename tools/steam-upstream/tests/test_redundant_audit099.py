"""--redundant findings of the v0.99 audit (COPILOT_99_AUDIT P1-P8): an orphan stays on while any active plugin
needs it as a master, two orphans copying each other are not both turned off, an undo is remembered as a keep,
an unreadable plugin keeps its masters protected, and a damaged load order file is not rebuilt from the ini.
Temporary folders only."""
import os

import pytest

from conftest import m, misc, rec, sub, z
from test_redundant import BASE, MW, find, game, order, run
from test_redundant_orphan import ANCHOR, scpt


def test_p1_an_orphan_that_a_kept_duplicate_needs_as_a_master_stays_on(tmp_path):
    """D.esp copies K.esp (exact: asked, or reported only) and needs M.esp, which adds only an unused script."""
    spec = [BASE, ANCHOR, ("M.esp", [scpt("munused")], MW, ""), ("K.esp", [misc("dupe", 5)], MW, ""),
            ("D.esp", [misc("dupe", 5)], MW + [("M.esp", 0)], "")]
    df, _p = game(tmp_path, spec)
    r = find(df, [s[0] for s in spec])
    assert "d.esp" in [e["plugin"] for e in r["exact"]]
    assert "m.esp" not in [e["plugin"] for e in r["orphan"]]
    assert "m.esp" in [e["plugin"] for e in r["orphan_kept"]]


def test_p2_of_two_orphans_copying_each_other_one_stays(tmp_path):
    spec = [BASE, ANCHOR, ("O1.esp", [misc("a", 7), scpt("one")], MW, ""),
            ("O2.esp", [misc("a", 7), scpt("two")], MW, "")]
    df, _p = game(tmp_path, spec)
    got = [e["plugin"] for e in find(df, [s[0] for s in spec])["orphan"]]
    assert len(got) == 1                                  # "a" = 7 stays in one active plugin


def test_p3_undoing_an_orphan_is_not_a_keep(tmp_path, monkeypatch):
    spec = [BASE, ANCHOR, ("Orph.esp", [scpt("s")], [], "")]
    game(tmp_path, spec)
    monkeypatch.setattr("sys.stdin.isatty", lambda: False, raising=False)
    run(tmp_path, "--redundant", "--no-interactive")
    assert "Orph.esp" not in order(tmp_path)
    run(tmp_path, "--redundant-undo", "Orph.esp")
    assert "Orph.esp" in order(tmp_path)
    run(tmp_path, "--redundant", "--no-interactive")
    assert "Orph.esp" not in order(tmp_path)              # the undo wiped the answer: decided again


def test_p4_an_unreadable_plugin_keeps_its_masters_protected(tmp_path):
    spec = [BASE, ANCHOR, ("M.esp", [scpt("munused")], MW, ""), ("Bad.esp", [misc("x2", 1)], MW + [("M.esp", 0)], "")]
    df, paths = game(tmp_path, spec)
    with open(paths["bad.esp"], "ab") as f:
        f.write(b"MISC\xff\xff\xff\x7f")                   # a record that runs past the end: the body can't be read
    r = find(df, [s[0] for s in spec])
    assert "m.esp" not in [e["plugin"] for e in r["orphan"]]
    with open(paths["bad.esp"], "wb") as f:
        f.write(b"junk")                                   # not even a header: nothing is offered at all
    r = find(df, [s[0] for s in spec])
    assert r["orphan"] == [] and r["exact"] == []


def test_p6_a_damaged_load_order_file_is_not_rebuilt_from_the_ini(tmp_path):
    game(tmp_path, [BASE, ANCHOR])
    path = m.MP.state_path(str(tmp_path), m.LOAD_ORDER_FILE)
    with open(tmp_path / "Morrowind.ini", "w") as f:
        f.write("[Game Files]\nGameFile0=Morrowind.esm\n")
    open(path, "w").close()
    with pytest.raises(SystemExit) as ex:
        run(tmp_path, "--redundant", "--no-interactive")
    assert ex.value.code == 2
    assert open(path).read() == ""


def test_p8_undo_does_not_claim_a_missing_plugin_is_back(tmp_path, monkeypatch, capsys):
    spec = [BASE, ANCHOR, ("Orph.esp", [scpt("s")], [], "")]
    df, paths = game(tmp_path, spec)
    monkeypatch.setattr("sys.stdin.isatty", lambda: False, raising=False)
    run(tmp_path, "--redundant", "--no-interactive")
    os.remove(paths["orph.esp"])
    capsys.readouterr()
    run(tmp_path, "--redundant-undo", "Orph.esp")
    out = " ".join(capsys.readouterr().out.split())
    assert "Not found in Data Files" in out and "Turned back on" not in out
    assert "Orph.esp" in m.read_redundant(str(tmp_path))[0]
