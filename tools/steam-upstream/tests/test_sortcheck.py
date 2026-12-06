"""--sort: a reorder only calls for --fix --multipatch when two plugins that change the same thing differently swap
places."""
import struct

import mwdialog_sortcheck as SC
from conftest import plugin, rec, sub, z


def stat(oid, mesh):
    return rec("STAT", sub("NAME", z(oid)) + sub("MODL", z(mesh)))


def cell(*refs, name="Balmora", flags=1):
    return rec("CELL", sub("NAME", z(name)) + sub("DATA", struct.pack("<Iii", flags, 0, 0)) + b"".join(refs))


def ref(index, oid, x):
    return sub("FRMR", struct.pack("<I", index)) + sub("NAME", z(oid)) + \
        sub("DATA", struct.pack("<6f", x, 0.0, 0.0, 0.0, 0.0, 0.0))


def test_flipped_pairs():
    assert SC.flipped_pairs(["a", "b", "c"], ["a", "b", "c"]) == []
    assert SC.flipped_pairs(["a", "b", "c"], ["c", "a", "b"]) == [("a", "c"), ("b", "c")]


def run(tmp_path, a_recs, b_recs):
    size = len(plugin(tmp_path / "M.esm", [], [stat("rock", "r.nif"), cell(ref(1, "rock", 0.0))]))
    plugin(tmp_path / "A.esp", [("M.esm", size)], a_recs)
    plugin(tmp_path / "B.esp", [("M.esm", size)], b_recs)
    paths = {n: str(tmp_path / n) for n in ("M.esm", "A.esp", "B.esp")}
    return SC.clashes(["M.esm", "A.esp", "B.esp"], ["M.esm", "B.esp", "A.esp"], paths)


def test_plugins_with_nothing_in_common_swap_freely(tmp_path):
    assert run(tmp_path, [stat("chair", "c.nif")], [stat("table", "t.nif")]) == []


def test_identical_copies_swap_freely(tmp_path):
    assert run(tmp_path, [stat("rock", "big.nif")], [stat("rock", "big.nif")]) == []


def test_two_versions_of_one_object_clash(tmp_path):
    found = run(tmp_path, [stat("rock", "big.nif")], [stat("rock", "small.nif")])
    assert [(a, b) for a, b, _k in found] == [("A.esp", "B.esp")]
    assert SC.describe(found[0][2]) == "STAT rock"


def test_two_moves_of_one_placed_reference_clash_and_other_references_dont(tmp_path):
    moved = (1 << 24) | 1                       # the master's rock, moved by both
    found = run(tmp_path, [cell(ref(moved, "rock", 100.0))], [cell(ref(moved, "rock", 200.0))])
    assert found and SC.describe(found[0][2]) == "a reference in 'balmora'"
    assert run(tmp_path, [cell(ref(moved, "rock", 100.0))], [cell(ref(moved, "rock", 100.0))]) == []
    assert run(tmp_path, [cell(ref(1, "rock", 100.0))], [cell(ref(1, "rock", 200.0))]) == [], "each its own new rock"


def test_an_unreadable_plugin_counts_as_changed(tmp_path):
    assert SC.clashes(["A.esp", "B.esp"], ["B.esp", "A.esp"], {"A.esp": str(tmp_path / "gone.esp"),
                                                                 "B.esp": str(tmp_path / "gone.esp")}) is None
