"""mwfloatfix_data.json judges movement, not position: an item a patch carried along with its support, or one
lowered with the land, still rests; a support deleted while an equal copy stays under the item (a doubled-object
deletion, a mod's re-placed copy) still holds it; and outdoor items --fix's floating-items pass already put down or
found resting are left out of the list (only what that pass left is for the game to check)."""
import json
import struct
import sys
import types

from conftest import m
import test_float_drops as FD

CM = sys.modules[m.write_float_data.__module__]
TAGS = {"furn_de_table": "STAT", "furn_de_table_copy": "STAT", "furn_de_bench": "STAT", "misc_com_bottle_01": "MISC"}
MODELS = {"furn_de_table": "f\\table.nif", "furn_de_table_copy": "mymod\\table.nif", "furn_de_bench": "f\\bench.nif"}
DEPS = {"morrowind.esm": set(), "tables.esp": {"morrowind.esm"}, "items.esp": {"morrowind.esm"},
        "lower.esp": {"morrowind.esm"}}
OURS = frozenset({"cf.esp"})
ROOM = ("i", "balmora, inn")


def deps(p):
    return DEPS.get(p, set())


def v(pi, plugin, oid, pos, deleted=False, scale=1.0):
    return (pi, plugin, oid, None if deleted else pos, scale, deleted)


def judge(refs, key=ROOM, land_v=None):
    return CM.float_items({key: refs}, land_v or {}, deps, TAGS, ours=OURS, model_of=MODELS)


def test_an_item_carried_along_with_its_table_still_rests():
    found = judge({
        ("morrowind.esm", 1): [v(0, "morrowind.esm", "furn_de_table", (100.0, 100.0, 0.0)),
                               v(1, "tables.esp", "furn_de_table", (100.0, 100.0, -50.0)),
                               v(9, "cf.esp", "furn_de_table", (100.0, 100.0, 50.0))],
        ("items.esp", 1): [v(2, "items.esp", "misc_com_bottle_01", (105.0, 95.0, 40.0)),
                           v(9, "cf.esp", "misc_com_bottle_01", (105.0, 95.0, 90.0))],
    })
    assert found == {}


def test_an_item_moved_differently_from_its_table_is_listed_where_it_is_now():
    found = judge({
        ("morrowind.esm", 1): [v(0, "morrowind.esm", "furn_de_table", (100.0, 100.0, 0.0)),
                               v(9, "cf.esp", "furn_de_table", (100.0, 100.0, 50.0))],
        ("items.esp", 1): [v(2, "items.esp", "misc_com_bottle_01", (105.0, 95.0, 40.0)),
                           v(9, "cf.esp", "misc_com_bottle_01", (105.0, 95.0, 60.0))],
    })
    assert found == {"balmora, inn": {("misc_com_bottle_01", 105, 95, 60): ("items.esp", "furn_de_table moved by cf.esp")}}


def test_an_item_moved_off_its_table_is_listed_as_moved_off_it():
    # the table is looked for where the item's author put the bottle, not where the patch put it
    found = judge({
        ("morrowind.esm", 1): [v(0, "morrowind.esm", "furn_de_table", (100.0, 100.0, 0.0)),
                               v(1, "tables.esp", "furn_de_table", (100.0, 100.0, 0.0))],
        ("items.esp", 1): [v(2, "items.esp", "misc_com_bottle_01", (105.0, 95.0, 40.0)),
                           v(9, "cf.esp", "misc_com_bottle_01", (405.0, 95.0, 40.0))],
    })
    assert found == {"balmora, inn": {("misc_com_bottle_01", 405, 95, 40): ("items.esp",
                                                                           "moved off furn_de_table by cf.esp")}}


def _deleted_table(*kept):
    refs = {
        ("morrowind.esm", 1): [v(0, "morrowind.esm", "furn_de_table", (100.0, 100.0, 0.0)),
                               v(1, "tables.esp", "furn_de_table", None, deleted=True)],
        ("items.esp", 1): [v(2, "items.esp", "misc_com_bottle_01", (105.0, 95.0, 40.0))],
    }
    for i, (oid, pos) in enumerate(kept):
        refs[("tables.esp", i + 1)] = [v(1, "tables.esp", oid, pos)]
    return judge(refs)


def test_a_deleted_table_with_its_doubled_copy_still_under_the_item_holds_it():
    assert _deleted_table(("furn_de_table", (105.0, 102.0, 0.0))) == {}
    assert _deleted_table(("furn_de_table_copy", (100.0, 100.0, 1.0))) == {}      # the same mesh under another id


def test_a_deleted_table_replaced_by_something_else_or_elsewhere_is_listed():
    why = {"balmora, inn": {("misc_com_bottle_01", 105, 95, 40): ("items.esp", "furn_de_table deleted by tables.esp")}}
    assert _deleted_table(("furn_de_table", (140.0, 100.0, 0.0))) == why          # 40 units across
    assert _deleted_table(("furn_de_table", (100.0, 100.0, -20.0))) == why        # 20 lower
    assert _deleted_table(("furn_de_bench", (100.0, 100.0, 0.0))) == why          # another thing


def _land(height):
    return struct.pack("<f", height / 8.0) + bytes(4225 + 3)


def test_an_item_lowered_with_the_land_still_rests_and_one_left_up_is_listed():
    land_v = {(0, 0): [(0, "morrowind.esm", _land(0.0)), (3, "lower.esp", _land(-30.0))]}
    key = ("e", 0, 0)
    lowered = judge({("items.esp", 1): [v(2, "items.esp", "misc_com_bottle_01", (100.0, 100.0, 10.0)),
                                        v(9, "cf.esp", "misc_com_bottle_01", (100.0, 100.0, -20.0))]}, key, land_v)
    assert lowered == {}
    left = judge({("items.esp", 1): [v(2, "items.esp", "misc_com_bottle_01", (100.0, 100.0, 10.0))]}, key, land_v)
    assert left == {"#0,0": {("misc_com_bottle_01", 100, 100, 10): ("items.esp", "land lowered 30 by lower.esp")}}


def _aux(tmp_path):
    """The suite data pass --fix ends with, on the order with Cell Fixes in it: what mwfloatfix_data.json lists."""
    data = tmp_path / "Data Files"
    order = ["Master.esm", "Ports.esp", "Squat.esp", m.CELL_WINNER_PATCH]
    args = types.SimpleNamespace(data_dir=str(data), dry_run=False, ini=str(tmp_path / "Morrowind.ini"),
                                 fix_log="fix.log", fix=False)
    m.run_cell_conflicts(args, [(n, str(data / n)) for n in order], aux_only=True)
    payload = json.loads((data / "MWSE" / "config" / CM.FLOAT_DATA).read_text(encoding="utf-8"))
    return [e["id"] for es in payload["cells"].values() for e in es]


def _quiet_other_writers(monkeypatch):
    for name in ("write_collide_data", "write_ghost_statics", "write_performer_data", "write_stranded_data",
                 "write_quest_data"):
        monkeypatch.setattr(m, name, lambda *a, **k: 0)


def test_an_item_fix_put_down_is_left_out_of_the_list(tmp_path, monkeypatch):
    _quiet_other_writers(monkeypatch)
    assert FD.run(tmp_path) is not None                                         # the bucket was put down
    saved = json.loads((tmp_path / CM.FLOAT_SETTLED_FILE).read_text(encoding="utf-8"))
    assert [i[1] for i in saved["items"]] == ["misc_com_bucket_01"]
    assert "misc_com_bucket_01" not in _aux(tmp_path)


def test_a_stale_record_is_not_trusted(tmp_path, monkeypatch):
    _quiet_other_writers(monkeypatch)
    FD.run(tmp_path)
    path = tmp_path / CM.FLOAT_SETTLED_FILE
    saved = json.loads(path.read_text(encoding="utf-8"))
    saved["fnv1a"] = "00000000"                                                 # Cell Fixes was rebuilt since
    path.write_text(json.dumps(saved), encoding="utf-8")
    assert CM.read_float_settled(str(tmp_path), str(tmp_path / "Data Files")) == set()
    assert "misc_com_bucket_01" in _aux(tmp_path)


def test_a_dry_run_writes_no_record(tmp_path):
    FD.run(tmp_path, dry_run=True)
    assert not (tmp_path / CM.FLOAT_SETTLED_FILE).exists()