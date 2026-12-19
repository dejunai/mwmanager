"""--fix empty CELL cleanup for masters: an empty CELL record in an .esm (no references, no header settings
besides NAME and DATA, no LAND or PGRD record) is deleted through the ESM fixes patch; the master itself is
not changed. Official masters are never cleaned. A cell a plugin places something in, overrides, or that a
door or script names, stays."""
import struct

from conftest import m, misc, plugin, rec, records_of, sub, z


def interior(name, refs=b"", extra=b""):
    return rec("CELL", sub("NAME", z(name)) + sub("DATA", struct.pack("<Iif", 1, 0, 0.0)) + extra + refs)


def exterior(x, y, refs=b"", name="Wild", extra=b""):
    return rec("CELL", sub("NAME", z(name)) + sub("DATA", struct.pack("<Iii", 0, x, y)) + extra + refs)


def ref(i, name, x=0.0):
    return sub("FRMR", struct.pack("<I", i)) + sub("NAME", z(name)) + sub("DATA", struct.pack("<6f", x, 0, 0, 0, 0, 0))


def door(i, dest):
    return (sub("FRMR", struct.pack("<I", i)) + sub("NAME", z("door_thing"))
            + sub("DATA", struct.pack("<6f", 0, 0, 0, 0, 0, 0)) + sub("DNAM", z(dest)))


def dialogue(cell=None, scvr=None):
    body = sub("INAM", z("1")) + sub("PNAM", z("")) + sub("NNAM", z(""))
    if cell is not None:
        body += sub("ANAM", z(cell))
    if scvr is not None:
        body += sub("SCVR", scvr)
    return rec("DIAL", sub("NAME", z("Greeting 1")) + sub("DATA", b"\x01")) + rec("INFO", body)


def script(text):
    return rec("SCPT", sub("SCHD", z("test_script").ljust(32, b"\0") + bytes(20)) + sub("SCTX", z(text)))


def game(tmp_path):
    df = tmp_path / "Data Files"
    df.mkdir()
    land = rec("LAND", sub("INTV", struct.pack("<ii", 3, 4)) + sub("VHGT", b"\0" * 4234))
    base = [
        misc("thing"),
        rec("DOOR", sub("NAME", z("door_thing"))),
        interior("Start", door(1, "DoorRoom")),
        interior("DoorRoom"),                        # empty, but a door leads there
        interior("EmptyRoom"),                       # empty, nothing uses it
        interior("Filled", ref(1, "thing")),         # has a reference
        interior("ModRoom"),                         # empty in the master, a plugin puts things in it
        interior("HeaderOverride"),                  # empty in the master, a plugin overrides its header
        exterior(3, 4), land,                        # empty, but a LAND record is there
        exterior(5, 6),                              # empty, nothing uses it
        exterior(7, 8, extra=sub("RGNN", z("Wilderness"))),   # empty, but has region data
        interior("FilterRoom"),                       # empty, but dialogue filters on it
        interior("CondRoom"),                         # empty, but a 'not cell' condition names it
        interior("ScriptRoom"),                       # empty, but a script looks it up
    ]
    plugin(df / "Base.esm", [], base)
    size = (df / "Base.esm").stat().st_size
    plugin(df / "Mod.esp", [("Base.esm", size)], [
        interior("ModRoom", ref(1, "thing")),
        interior("HeaderOverride"),
        dialogue(cell="FilterRoom"),
        dialogue(scvr=b"0BLX0CondRoom"),
        script('GetPCCell "ScriptRoom"'),
    ])
    (tmp_path / "Morrowind.ini").write_text(
        "[Game Files]\nGameFile0=Base.esm\nGameFile1=Mod.esp\n", encoding="utf-8")
    return df


def scan_world(df, names=("Base.esm", "Mod.esp")):
    plugins = [(n, str(df / n)) for n in names]
    args = m.parse_check_argv([str(df), "--no-vortex"], m.check_parser())
    report = m.Report()
    world = m.scan(args, plugins, [], [str(df)], report)
    return world, plugins


def test_master_empty_cells_become_patch_deletions(tmp_path):
    df = game(tmp_path)
    before = (df / "Base.esm").read_bytes()
    world, plugins = scan_world(df)
    fixes = [fx for fx in world.item_fixes if fx.get("delete_in_patch")]
    assert all(fx["plugin"] == "Base.esm" and fx["tag"] == "CELL" for fx in fixes)
    assert {fx["key"] for fx in fixes} == {("i", "emptyroom"), ("e", 5, 6)}
    assert all(fx["drop_record"] for fx in fixes)
    paths = {n.lower(): p for n, p in plugins}
    collect = []
    m.apply_item_fixes(paths["base.esm"], "Base.esm", fixes, [], collect=collect)
    assert (df / "Base.esm").read_bytes() == before
    deleted = {}
    for _off, tag, _flags, body in m.iter_records(b"".join(collect)):
        assert tag == "CELL"
        deleted[m.cell_key(body)[0]] = body
    assert set(deleted) == {("i", "emptyroom"), ("e", 5, 6)}
    for key, body in deleted.items():
        head, pers, n0, temp = m.split_cell(body)
        assert any(n == "DELE" for n, _d in head)
        assert not pers and not temp
        assert m.cell_key(body)[0] == key


def test_fix_writes_deleted_empty_cells_to_the_esm_patch(tmp_path):
    df = game(tmp_path)
    before = (df / "Base.esm").read_bytes()
    rc = m.main([str(df), "--fix", "--yes", "--no-vortex", "--no-archive-lookup", "--no-sounds", "--no-interactive"])
    assert rc in (0, 1)
    assert (df / "Base.esm").read_bytes() == before
    recs = records_of(df / m.PATCH_NAME)
    dead = {m.cell_key(body)[0] for _o, tag, _f, body in recs
            if tag == "CELL" and any(n == "DELE" for n, _d in m.split_cell(body)[0])}
    assert dead == {("i", "emptyroom"), ("e", 5, 6)}


def test_official_masters_are_never_cleaned(tmp_path):
    df = tmp_path / "Data Files"
    df.mkdir()
    plugin(df / "Morrowind.esm", [], [misc("thing"), interior("VanillaEmpty")])
    size = (df / "Morrowind.esm").stat().st_size
    plugin(df / "Other.esm", [("Morrowind.esm", size)], [interior("OtherEmpty")])
    (tmp_path / "Morrowind.ini").write_text(
        "[Game Files]\nGameFile0=Morrowind.esm\nGameFile1=Other.esm\n", encoding="utf-8")
    world, _plugins = scan_world(df, ("Morrowind.esm", "Other.esm"))
    fixes = [fx for fx in world.item_fixes if fx.get("delete_in_patch")]
    assert [(fx["plugin"], fx["key"]) for fx in fixes] == [("Other.esm", ("i", "otherempty"))]
