"""mwstranded_data.json's additions for mwsuite: each interior's "rebuiltBy" (the plugins that rebuilt it) and,
for an object to move, "to": where it stands in the rebuilt layout when the rebuild moved the whole layout by
one offset the tool is sure of. Both are additions; an older reader and an older list still work."""
import json
import sys
import types

import conftest  # noqa: F401  (loads the modules)

CM = sys.modules["mwdialog_cellmods"]
KEY = ("i", "old place")


def world(shift=(3000, 0, 0), jitter=None):
    """base.esm's 25-object layout, which re.esp deletes and places again moved by `shift` (jitter: per-object
    extra moves), and add.esp's NPC placed for the old layout."""
    refs, gone = {}, set()
    for i in range(25):
        bk = ("base.esm", i)
        refs[bk] = (f"wall_{i % 5}", i * 100.0, 0.0, 0.0, "base.esm")
        gone.add(bk)
        j = (jitter or {}).get(i, (0, 0, 0))
        refs[("re.esp", i)] = (f"wall_{i % 5}", i * 100.0 + shift[0] + j[0], shift[1] + j[1], shift[2] + j[2],
                               "re.esp")
    refs[("add.esp", 0)] = ("npc_a", 50.0, 50.0, 0.0, "add.esp")
    return refs, gone


def run(refs, gone, arrival=(3000.0, 0.0, 0.0, 0.0)):
    lost = []
    CM.report_rearranged(
        [], {KEY: refs}, {KEY: {"re.esp": gone}}, {}, {KEY: "Old Place"},
        {"base.esm": 0, "re.esp": 1, "add.esp": 2}, {"base.esm": "Base.esm", "re.esp": "Re.esp", "add.esp": "Add.esp"},
        lambda p: {"base.esm"} if p != "base.esm" else set(), {p: {KEY} for p in ("base.esm", "re.esp", "add.esp")},
        {}, {"old place": [arrival]}, lost)
    return lost


def test_a_moved_layout_gives_the_spot_in_the_new_one(capsys):
    lost = run(*world())
    assert len(lost) == 1
    label, oid, x, y, z, plugin, arrival, rebuilt_by, to = lost[0]
    assert (label, oid, plugin, rebuilt_by) == ("Old Place", "npc_a", "Add.esp", ["Re.esp"])
    assert to == (3050, 50, 0)


def test_a_layout_rebuilt_in_place_or_moved_unevenly_has_no_spot(capsys):
    assert CM.layout_offset(*world(shift=(0, 0, 0)), "re.esp", "base.esm") is None
    uneven = {i: ((i % 3) * 400, (i % 4) * 300, 0) for i in range(25)}
    assert run(*world(jitter=uneven))[0][8] is None


def test_layout_offset_needs_enough_anchors():
    refs, gone = world()
    few = {bk: v for bk, v in refs.items() if bk[1] < 3}
    assert CM.layout_offset(few, {bk for bk in gone if bk[1] < 3}, "re.esp", "base.esm") is None
    assert CM.layout_offset(refs, gone, "re.esp", "base.esm") == (3000, 0, 0)


def write(tmp_path, monkeypatch, lost):
    monkeypatch.setattr(CM, "object_info", lambda order: ({"npc_a": "NPC_", "door_a": "DOOR", "rock": "STAT"}, {},
                                                         set()))
    df = tmp_path / "Data Files"
    df.mkdir()
    CM.write_stranded_data(types.SimpleNamespace(data_dir=str(df)), [], lost)
    return json.loads((df / "MWSE" / "config" / CM.STRANDED_DATA).read_text(encoding="utf-8"))


def test_the_list_has_rebuiltBy_and_to(tmp_path, monkeypatch, capsys):
    arr = (3000.0, 0.0, 0.0, 0.0)
    lost = run(*world())
    lost += [("Old Place", "door_a", 60, 60, 0, "Add.esp", arr, ["Re.esp"], (3060, 60, 0)),
             ("Old Place", "rock", 70, 70, 0, "Add.esp", arr, ["Re.esp"], (3070, 70, 0))]
    c = write(tmp_path, monkeypatch, lost)["cells"]["old place"]
    assert c["rebuiltBy"] == ["Re.esp"]
    by = {o["id"]: o for o in c["objects"]}
    assert by["npc_a"]["action"] == "move" and by["npc_a"]["to"] == [3050, 50, 0]
    assert "to" not in by["door_a"]                     # doors still go flat against a wall by the way in
    assert by["rock"]["action"] == "hide" and "to" not in by["rock"]
    assert by["npc_a"]["pos"] == [50, 50, 0]             # what mwstranded matches by is unchanged


def test_an_older_seven_field_entry_still_writes(tmp_path, monkeypatch, capsys):
    c = write(tmp_path, monkeypatch, [("Old Place", "npc_a", 50, 50, 0, "Add.esp", (1.0, 2.0, 3.0, 0.0))])
    cell = c["cells"]["old place"]
    assert cell["rebuiltBy"] == [] and "to" not in cell["objects"][0] and cell["objects"][0]["action"] == "move"
    assert c["version"] == 1
