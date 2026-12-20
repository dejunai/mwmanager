"""Unused masters: a master an .esp header lists but nothing in the plugin uses is removed from the header
(and CELL reference master numbers are renumbered). --full does this automatically; a master is never edited."""
import os
import struct

import mwdialog_masters as MM
from conftest import m, misc, plugin, rec, records_of, sub, z


def cell_with_ref(name, master_idx, refnum=5, obj="thing"):
    frmr = (master_idx << 24) | refnum
    return rec("CELL", sub("NAME", z(name)) + sub("DATA", struct.pack("<Iif", 1, 0, 0.0))
               + sub("FRMR", struct.pack("<I", frmr)) + sub("NAME", z(obj))
               + sub("DATA", struct.pack("<6f", 0, 0, 0, 0, 0, 0)))


def headers(path):
    with open(path, "rb") as f:
        data = f.read()
    return m.read_header_masters(path)


def sizes(df, *names):
    return [(n, (df / n).stat().st_size) for n in names]


def test_unused_master_is_removed_and_file_kept_with_bak(tmp_path):
    df = tmp_path / "Data Files"
    df.mkdir()
    plugin(df / "Base.esm", [], [misc("base_thing")])
    plugin(df / "Extra.esm", [("Base.esm", (df / "Base.esm").stat().st_size)], [misc("extra_thing")])
    mod = df / "Mod.esp"
    plugin(mod, sizes(df, "Base.esm", "Extra.esm"), [misc("base_thing"), misc("mod_thing")])
    old = os.path.getmtime(mod) - 1000
    os.utime(mod, (old, old))
    lookup = {n.lower(): str(df / n) for n in ("Base.esm", "Extra.esm")}
    rows = MM.remove_unused_masters(str(mod), lookup, apply=False)
    assert [(n, out) for n, out, _r in rows] == [("Base.esm", "kept"), ("Extra.esm", "would remove")]
    assert headers(mod) == ["Base.esm", "Extra.esm"]              # dry run: nothing written
    rows = MM.remove_unused_masters(str(mod), lookup, apply=True)
    assert [(n, out) for n, out, _r in rows] == [("Base.esm", "kept"), ("Extra.esm", "removed")]
    assert headers(mod) == ["Base.esm"]
    assert any(p.name.lower().startswith("mod.esp.bak") for p in tmp_path.rglob("*"))
    assert int(os.path.getmtime(mod)) == int(old)
    assert [t for _o, t, _f, _b in records_of(mod)] == ["TES3", "MISC", "MISC"]


def test_references_to_later_masters_are_renumbered(tmp_path):
    df = tmp_path / "Data Files"
    df.mkdir()
    plugin(df / "A.esm", [], [misc("a_thing")])
    a = sizes(df, "A.esm")
    plugin(df / "B.esm", a, [misc("b_thing")])
    ab = a + sizes(df, "B.esm")
    plugin(df / "C.esm", ab, [misc("c_thing")])
    mod = df / "Mod.esp"
    plugin(mod, sizes(df, "A.esm", "B.esm", "C.esm"), [cell_with_ref("Room", 3, 5, "c_thing")])
    lookup = {n.lower(): str(df / n) for n in ("A.esm", "B.esm", "C.esm")}
    rows = MM.remove_unused_masters(str(mod), lookup, apply=True)
    assert [(n, out) for n, out, _r in rows] == [("A.esm", "removed"), ("B.esm", "removed"), ("C.esm", "kept")]
    assert headers(mod) == ["C.esm"]
    cells = [b for _o, t, _f, b in records_of(mod) if t == "CELL"]
    assert len(cells) == 1
    v = next(struct.unpack_from("<I", d)[0] for n, d in m.iter_subs(cells[0]) if n == "FRMR")
    assert v == (1 << 24) | 5
    assert b"c_thing" in cells[0]


def test_removing_middle_master_only_lowers_later_indices(tmp_path):
    df = tmp_path / "Data Files"
    df.mkdir()
    plugin(df / "A.esm", [], [misc("a_thing")])
    plugin(df / "B.esm", sizes(df, "A.esm"), [misc("b_thing")])
    plugin(df / "C.esm", sizes(df, "A.esm", "B.esm"), [misc("c_thing")])
    mod = df / "Mod.esp"
    # reference to master 3; master 2 (B) is unused, master 1 (A) is used by name only
    plugin(mod, sizes(df, "A.esm", "B.esm", "C.esm"),
           [cell_with_ref("Room", 3, 7, "c_thing"), rec("BOOK", sub("NAME", z("book1")) + sub("TEXT", z("a_thing")))])
    lookup = {n.lower(): str(df / n) for n in ("A.esm", "B.esm", "C.esm")}
    rows = MM.remove_unused_masters(str(mod), lookup, apply=True)
    assert [(n, out) for n, out, _r in rows] == [("A.esm", "kept"), ("B.esm", "removed"), ("C.esm", "kept")]
    assert headers(mod) == ["A.esm", "C.esm"]
    cells = [b for _o, t, _f, b in records_of(mod) if t == "CELL"]
    v = next(struct.unpack_from("<I", d)[0] for n, d in m.iter_subs(cells[0]) if n == "FRMR")
    assert v == (2 << 24) | 7


def test_override_and_reference_keep_master(tmp_path):
    df = tmp_path / "Data Files"
    df.mkdir()
    plugin(df / "Base.esm", [], [misc("base_thing")])
    plugin(df / "Other.esm", sizes(df, "Base.esm"), [misc("other_thing")])
    mod = df / "Mod.esp"
    plugin(mod, sizes(df, "Base.esm", "Other.esm"),
           [cell_with_ref("Room", 1, 2, "base_thing"), misc("other_thing")])
    lookup = {n.lower(): str(df / n) for n in ("Base.esm", "Other.esm")}
    usage = MM.master_usage(str(mod), "Base.esm", lookup)
    assert usage["ref"] and usage["listed"]
    rows = MM.unused_masters(str(mod), lookup)
    assert all(out is not None for _m, out, _u in rows)      # both kept: Base by ref/override, Other by override
    u = MM.master_usage(str(mod), "Other.esm", lookup)
    assert any("MISC other_thing" in x for x in u["overrides"])


def test_inventory_item_from_master_keeps_it(tmp_path):
    df = tmp_path / "Data Files"
    df.mkdir()
    plugin(df / "Base.esm", [], [misc("base_item")])
    plugin(df / "Extra.esm", sizes(df, "Base.esm"), [misc("extra_item")])
    mod = df / "Mod.esp"
    npco = sub("NPCO", struct.pack("<I", 1) + b"base_item".ljust(32, b"\0"))
    plugin(mod, sizes(df, "Base.esm", "Extra.esm"),
           [rec("CONT", sub("NAME", z("chest")) + sub("MODL", z("m\\chest.nif")) + npco)])
    lookup = {n.lower(): str(df / n) for n in ("Base.esm", "Extra.esm")}
    rows = MM.remove_unused_masters(str(mod), lookup, apply=True)
    assert [(n, out) for n, out, _r in rows] == [("Base.esm", "kept"), ("Extra.esm", "removed")]
    assert headers(mod) == ["Base.esm"]


def test_missing_master_is_kept(tmp_path):
    df = tmp_path / "Data Files"
    df.mkdir()
    mod = df / "Mod.esp"
    plugin(mod, [("Missing.esm", 10)], [misc("mod_thing")])
    before = mod.read_bytes()
    rows = MM.remove_unused_masters(str(mod), {}, apply=True)
    assert [(n, out) for n, out, r in rows] == [("Missing.esm", "kept")]
    assert "not installed" in rows[0][2]
    assert mod.read_bytes() == before


def test_esm_is_never_edited(tmp_path):
    df = tmp_path / "Data Files"
    df.mkdir()
    esm = df / "Base.esm"
    plugin(esm, [], [misc("base_thing")])
    before = esm.read_bytes()
    assert MM.remove_unused_masters(str(esm), {}, apply=True) == []
    assert esm.read_bytes() == before


def test_standalone_switch_and_full_step(tmp_path):
    df = tmp_path / "Data Files"
    df.mkdir()
    plugin(df / "Base.esm", [], [misc("base_thing")])
    plugin(df / "Extra.esm", [("Base.esm", (df / "Base.esm").stat().st_size)], [misc("extra_thing")])
    mod = df / "Mod.esp"
    plugin(mod, sizes(df, "Base.esm", "Extra.esm"), [misc("base_thing"), misc("mod_thing")])
    (tmp_path / "Morrowind.ini").write_text(
        "[Game Files]\nGameFile0=Base.esm\nGameFile1=Extra.esm\nGameFile2=Mod.esp\n", encoding="utf-8")
    first, second = m.full_steps(m.parse_check_argv([str(df), "--full"], m.check_parser()), str(tmp_path), [])
    assert ("remove unused masters", ["--remove-unused-masters"]) in first
    # cleaned in a full run automatically (no --yes needed)
    m.IN_FULL = True
    try:
        rc = m.main([str(df), "--remove-unused-masters", "--no-vortex", "--no-archive-lookup", "--no-sounds",
                     "--no-interactive"])
    finally:
        m.IN_FULL = False
    assert rc in (0, 1)
    assert headers(mod) == ["Base.esm"]


def _talk_and_place(tmp_path, cell_filter):
    df = tmp_path / "Data Files"
    df.mkdir()
    plugin(df / "Place.esm", [], [rec("CELL", sub("NAME", z("Exampleport, Inn"))
                                      + sub("DATA", struct.pack("<Iif", 1, 0, 0.0))), misc("x")])
    dial = rec("DIAL", sub("NAME", z("rumors")) + sub("DATA", b"\0"))
    info = rec("INFO", sub("INAM", z("1")) + sub("PNAM", z("")) + sub("NNAM", z(""))
               + sub("DATA", b"\0" * 12) + sub("ANAM", z(cell_filter)) + sub("NAME", z("hi")))
    plugin(df / "Talk.esp", sizes(df, "Place.esm"), [dial, info])
    rows = MM.remove_unused_masters(str(df / "Talk.esp"), {"place.esm": str(df / "Place.esm")}, apply=False)
    return [(n, out) for n, out, _r in rows]


def test_dialogue_cell_filter_prefix_keeps_master(tmp_path):
    # The game matches a dialogue cell filter by prefix: "Exampleport" matches "Exampleport, Inn".
    assert _talk_and_place(tmp_path, "Exampleport") == [("Place.esm", "kept")]


def test_dialogue_cell_filter_that_starts_no_master_cell_still_removes(tmp_path):
    assert _talk_and_place(tmp_path, "Elsewhere") == [("Place.esm", "would remove")]


def _talk_uses(tmp_path, records):
    df = tmp_path / "Data Files"
    df.mkdir()
    glob = rec("GLOB", sub("NAME", z("place_global")) + sub("FNAM", b"s") + sub("FLTV", struct.pack("<f", 0)))
    plugin(df / "Place.esm", [], [rec("CELL", sub("NAME", z("Exampleport, Inn"))
                                      + sub("DATA", struct.pack("<Iif", 1, 0, 0.0))), misc("place_sword"), glob])
    plugin(df / "Talk.esp", sizes(df, "Place.esm"), records)
    rows = MM.remove_unused_masters(str(df / "Talk.esp"), {"place.esm": str(df / "Place.esm")}, apply=False)
    return [(n, out) for n, out, _r in rows]


def _info(extra):
    return [rec("DIAL", sub("NAME", z("rumors")) + sub("DATA", b"\0")),
            rec("INFO", sub("INAM", z("1")) + sub("PNAM", z("")) + sub("NNAM", z("")) + sub("DATA", b"\0" * 12)
                + sub("NAME", z("hi")) + extra)]


def test_result_script_item_keeps_master(tmp_path):
    assert _talk_uses(tmp_path, _info(sub("BNAM", b"Player->AddItem place_sword 1"))) == [("Place.esm", "kept")]


def test_global_variable_condition_keeps_master(tmp_path):
    assert _talk_uses(tmp_path, _info(sub("SCVR", b"02sX0place_global") + sub("INTV", struct.pack("<i", 1)))) \
        == [("Place.esm", "kept")]


def test_script_cell_prefix_keeps_master(tmp_path):
    scpt = rec("SCPT", sub("SCHD", z("talk_s").ljust(32, b"\0") + b"\0" * 20)
               + sub("SCTX", b'begin talk_s\nif ( GetPCCell "Exampleport" )\nendif\nend'))
    assert _talk_uses(tmp_path, [scpt]) == [("Place.esm", "kept")]


def _run_remove(tmp_path, preserve):
    import argparse
    df = tmp_path / "Data Files"
    df.mkdir()
    plugin(df / "Base.esm", [], [misc("base_thing")])
    mod = df / "Mod.esp"
    plugin(mod, sizes(df, "Base.esm"), [misc("mod_thing")])                  # Base.esm is not used
    before = mod.read_bytes()
    args = argparse.Namespace(data_dir=str(df), dry_run=False, yes=True, fix_log=str(tmp_path / "log.txt"),
                              preserve_saves=preserve)
    done = m.run_remove_unused_masters(args, [("Base.esm", str(df / "Base.esm")), ("Mod.esp", str(mod))])
    return done, mod.read_bytes() == before


def test_preserve_saves_strict_only_lists_unused_masters(tmp_path):
    assert _run_remove(tmp_path, "strict") == ({}, True)


def test_unused_master_is_removed_without_strict(tmp_path):
    done, unchanged = _run_remove(tmp_path, "basic")
    assert done == {"Mod.esp": ["Base.esm"]} and not unchanged


def test_an_escort_or_follow_target_keeps_its_master(tmp_path):
    df = tmp_path / "Data Files"
    df.mkdir()
    plugin(df / "Base.esm", [], [rec("NPC_", sub("NAME", z("guide_npc")))])
    mod = df / "Mod.esp"
    ai_f = sub("AI_F", struct.pack("<3fH", 0, 0, 0, 0) + b"guide_npc".ljust(32, b"\0") + b"\0\0")
    plugin(mod, sizes(df, "Base.esm"), [rec("NPC_", sub("NAME", z("follower")) + ai_f)])
    rows = MM.remove_unused_masters(str(mod), {"base.esm": str(df / "Base.esm")}, apply=True)
    assert [(n, out) for n, out, _r in rows] == [("Base.esm", "kept")]
