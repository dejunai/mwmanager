"""--clean empty CELL cleanup (TESTool): a CELL record with no references and no LAND or PGRD record in the
plugin is removed; a cell with references, or with a LAND/PGRD record, stays. --preserve-saves=strict keeps it."""
import argparse
import struct

from conftest import hedr_count, m, plugin, rec, records_of, sub, z


def interior(name, refs=b"", extra=b""):
    return rec("CELL", sub("NAME", z(name)) + sub("DATA", struct.pack("<Iif", 1, 0, 0.0)) + extra + refs)


def exterior(x, y, refs=b"", name="Wild"):
    return rec("CELL", sub("NAME", z(name)) + sub("DATA", struct.pack("<Iii", 0, x, y)) + refs)


def ref(i, name, x=0.0):
    return sub("FRMR", struct.pack("<I", i)) + sub("NAME", z(name)) + sub("DATA", struct.pack("<6f", x, 0, 0, 0, 0, 0))


def dialogue(cell=None, scvr=None):
    body = sub("INAM", z("1")) + sub("PNAM", z("")) + sub("NNAM", z(""))
    if cell is not None:
        body += sub("ANAM", z(cell))
    if scvr is not None:
        body += sub("SCVR", scvr)
    return rec("DIAL", sub("NAME", z("Greeting 1")) + sub("DATA", b"\x01")) + rec("INFO", body)


def script(text):
    return rec("SCPT", sub("SCTX", z(text)))


def clean(tmp_path, recs, masters=(), preserve=None):
    df = tmp_path / "Data Files"
    df.mkdir(exist_ok=True)
    p = df / "Mod.esp"
    plugin(str(p), [(n, 0) for n in masters], recs)
    plugins = [(n, str(df / n)) for n in masters] + [("Mod.esp", str(p))]
    args = argparse.Namespace(dry_run=False, yes=True, fix_log=str(tmp_path / "log.txt"))
    if preserve:
        args.preserve_saves = preserve
    m.run_clean(args, plugins, None)
    return [t for _o, t, _f, _b in records_of(p)], p


def test_empty_cells_without_land_or_pgrd_are_removed(tmp_path):
    recs, p = clean(tmp_path, [interior("EmptyRoom"), exterior(3, 4)])
    assert "CELL" not in recs
    assert hedr_count(p) == len(recs) - 1


def test_empty_cell_with_land_stays(tmp_path):
    land = rec("LAND", sub("INTV", struct.pack("<ii", 3, 4)) + sub("VHGT", b"\0" * 4234))
    recs, _p = clean(tmp_path, [exterior(3, 4), land])
    assert recs.count("CELL") == 1


def test_empty_cell_with_pathgrid_stays(tmp_path):
    pgrd = rec("PGRD", sub("NAME", z("Room")) + sub("DATA", struct.pack("<ii", 0, 0)))
    recs, _p = clean(tmp_path, [interior("Room"), pgrd])
    assert recs.count("CELL") == 1


def test_cell_with_a_reference_stays(tmp_path):
    recs, _p = clean(tmp_path, [interior("Room", ref(1, "thing")), exterior(3, 4, ref(2, "thing"))])
    assert recs.count("CELL") == 2


def test_cell_emptied_by_duplicate_cleanup_is_removed(tmp_path):
    df = tmp_path / "Data Files"
    df.mkdir()
    mw, pe = df / "Morrowind.esm", df / "Mod.esp"
    plugin(str(mw), [], [interior("Room", ref(1, "thing", 1.0))])
    plugin(str(pe), [("Morrowind.esm", mw.stat().st_size)], [interior("Room", ref((1 << 24) | 1, "thing", 1.0))])
    args = argparse.Namespace(dry_run=False, yes=True, fix_log=str(tmp_path / "log.txt"))
    m.run_clean(args, [("Morrowind.esm", str(mw)), ("Mod.esp", str(pe))], None)
    assert [t for _o, t, _f, _b in records_of(pe)] == ["TES3"]


def test_empty_cell_named_by_dialogue_filter_stays(tmp_path):
    recs, _p = clean(tmp_path, [interior("FilterRoom"), dialogue(cell="FilterRoom")])
    assert recs.count("CELL") == 1


def test_empty_cell_named_by_not_cell_condition_stays(tmp_path):
    recs, _p = clean(tmp_path, [interior("CondRoom"), dialogue(scvr=b"0BLX0CondRoom")])
    assert recs.count("CELL") == 1


def test_empty_cell_named_by_script_stays(tmp_path):
    recs, _p = clean(tmp_path, [interior("ScriptRoom"), script('GetPCCell "ScriptRoom"')])
    assert recs.count("CELL") == 1
    recs, _p = clean(tmp_path, [interior("ItemRoom"), script('PlaceItemCell "thing" "ItemRoom" 0 0 0')])
    assert recs.count("CELL") == 1


def test_empty_cell_another_plugin_filters_on_stays(tmp_path):
    df = tmp_path / "Data Files"
    df.mkdir()
    plugin(str(df / "Base.esm"), [], [dialogue(cell="SharedRoom")])
    plugin(str(df / "Mod.esp"), [("Base.esm", (df / "Base.esm").stat().st_size)], [interior("SharedRoom")])
    args = argparse.Namespace(dry_run=False, yes=True, fix_log=str(tmp_path / "log.txt"))
    m.run_clean(args, [("Base.esm", str(df / "Base.esm")), ("Mod.esp", str(df / "Mod.esp"))], None)
    assert [t for _o, t, _f, _b in records_of(df / "Mod.esp")].count("CELL") == 1


def test_preserve_saves_strict_keeps_empty_cells(tmp_path):
    recs, _p = clean(tmp_path, [interior("EmptyRoom")], preserve="strict")
    assert recs.count("CELL") == 1


def _override(tmp_path, mine):
    df = tmp_path / "Data Files"
    df.mkdir()
    mw, pe = df / "Morrowind.esm", df / "Mod.esp"
    plugin(str(mw), [], [interior("Room", extra=sub("AMBI", struct.pack("<4If", 1, 2, 3, 4, 0.5)))])
    plugin(str(pe), [("Morrowind.esm", mw.stat().st_size)], [interior("Room", extra=mine)])
    args = argparse.Namespace(dry_run=False, yes=True, fix_log=str(tmp_path / "log.txt"))
    m.run_clean(args, [("Morrowind.esm", str(mw)), ("Mod.esp", str(pe))], None)
    return [t for _o, t, _f, _b in records_of(pe)]


def test_empty_override_that_changes_the_cell_settings_stays(tmp_path):
    # a lighting mod's cell: no references, only new AMBI data
    assert _override(tmp_path, sub("AMBI", struct.pack("<4If", 9, 9, 9, 9, 0.9))) == ["TES3", "CELL"]


def test_empty_override_identical_to_the_master_is_removed(tmp_path):
    assert _override(tmp_path, sub("AMBI", struct.pack("<4If", 1, 2, 3, 4, 0.5))) == ["TES3"]


def test_a_new_cell_with_its_own_settings_stays(tmp_path):
    region_cell = rec("CELL", sub("NAME", z("Named")) + sub("DATA", struct.pack("<Iii", 0, 5, 6))
                      + sub("RGNN", z("Ascadian Isles")))
    recs, _p = clean(tmp_path, [interior("Lit Room", extra=sub("AMBI", struct.pack("<4If", 1, 2, 3, 4, 0.5))),
                                region_cell])
    assert recs.count("CELL") == 2


def test_an_empty_cell_another_plugin_gives_land_stays(tmp_path):
    df = tmp_path / "Data Files"
    df.mkdir()
    plugin(str(df / "Cells.esp"), [], [exterior(7, 8)])
    land = rec("LAND", sub("INTV", struct.pack("<ii", 7, 8)) + sub("VHGT", b"\0" * 4234))
    plugin(str(df / "Land.esp"), [], [land])
    args = argparse.Namespace(dry_run=False, yes=True, fix_log=str(tmp_path / "log.txt"))
    m.run_clean(args, [("Cells.esp", str(df / "Cells.esp")), ("Land.esp", str(df / "Land.esp"))], None)
    assert [t for _o, t, _f, _b in records_of(df / "Cells.esp")] == ["TES3", "CELL"]
