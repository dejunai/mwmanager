"""Multipatch summoned-creature fix (tes3cmd --summons-persist / TES3Merge summons): a known summoned
creature whose last record lacks the persistent record flag gets the flag (0x400) set in the Multipatch."""
import argparse
import struct

from conftest import m, sub, z, rec, plugin

import mwdialog_multipatch as MP


def game(tmp_path):
    df = tmp_path / "Data Files"
    df.mkdir(exist_ok=True)
    return df


def crea(id_, flags=0):
    body = sub("NAME", z(id_)) + sub("MODL", z("c\\summon.nif")) + sub("FNAM", z(id_)) + sub("NPDT", bytes(12))
    return rec("CREA", body, flags)


def flags_of(raw):
    return struct.unpack_from("<I", raw, 12)[0]


def name_of(raw):
    return m.cstr(m.first_sub(raw[16:], b"NAME"))


def load(tmp_path, files):
    df = game(tmp_path)
    out = []
    for name, recs in files:
        p = df / name
        plugin(str(p), [] if name.endswith(".esm") else [("Morrowind.esm", 0)], recs)
        out.append((name, str(p)))
    return df, out


def _run(tmp_path, monkeypatch, files, **extra):
    df, plugins = load(tmp_path, files)
    w = m.World(m.Report())
    w.file_sizes = {}
    got = {}
    monkeypatch.setattr(m, "write_patch", lambda path, *a, extra=(), **k: got.setdefault("recs", list(extra)))
    monkeypatch.setattr(m, "next_free_date", lambda *a, **k: None)
    monkeypatch.setattr(m, "read_load_order", lambda *a, **k: [])
    monkeypatch.setattr(m, "merged_objects", lambda *a, **k: ([], []))
    args = argparse.Namespace(dry_run=False, data_dir=str(df), fix_log=str(tmp_path / "log.txt"),
                              no_merge_objects=True, ini=None, **extra)
    m.run_multipatch(args, plugins, w)
    return got.get("recs", []), (tmp_path / "log.txt")


def test_known_summon_without_flag_is_flagged_persistent(tmp_path, monkeypatch):
    recs, log = _run(tmp_path, monkeypatch, [("Morrowind.esm", [crea("scamp_summon")])])
    creas = [r for r in recs if r[:4] == b"CREA"]
    assert len(creas) == 1 and name_of(creas[0]) == "scamp_summon"
    assert flags_of(creas[0]) & MP.HDR_PERSISTENT
    assert "scamp_summon" in log.read_text(encoding="utf-8")


def test_later_plugin_clearing_the_flag_is_fixed_again(tmp_path, monkeypatch):
    recs, _log = _run(tmp_path, monkeypatch, [("Morrowind.esm", [crea("scamp_summon", MP.HDR_PERSISTENT)]),
                                              ("Later.esp", [crea("scamp_summon")])])
    creas = [r for r in recs if r[:4] == b"CREA"]
    assert len(creas) == 1 and flags_of(creas[0]) & MP.HDR_PERSISTENT


def test_last_plugin_keeping_the_flag_needs_no_record(tmp_path, monkeypatch):
    recs, _log = _run(tmp_path, monkeypatch, [("Morrowind.esm", [crea("scamp_summon")]),
                                              ("Later.esp", [crea("scamp_summon", MP.HDR_PERSISTENT)])])
    assert not [r for r in recs if r[:4] == b"CREA"]


def test_deleted_summon_is_not_restored(tmp_path, monkeypatch):
    recs, _log = _run(tmp_path, monkeypatch, [("Morrowind.esm", [crea("scamp_summon", MP.HDR_PERSISTENT)]),
                                              ("Later.esp", [crea("scamp_summon", 0x20)])])
    assert not [r for r in recs if r[:4] == b"CREA"]


def test_unknown_creature_is_not_flagged(tmp_path, monkeypatch):
    recs, _log = _run(tmp_path, monkeypatch, [("Morrowind.esm", [crea("mudcrab")])])
    assert not [r for r in recs if r[:4] == b"CREA"]


def test_merged_copy_keeps_its_body_and_gets_the_flag():
    merged = crea("scamp_summon")
    merged = merged[:12] + struct.pack("<I", 0) + merged[16:]       # object merge wrote it without the flag
    got = MP.summon_persist_fixes([], {"scamp_summon": merged})
    assert len(got) == 1 and flags_of(got[0][2]) & MP.HDR_PERSISTENT
    assert got[0][2][16:] == merged[16:]


def test_a_merge_plugins_creature_is_the_one_flagged(tmp_path):
    from conftest import plugin, sub
    early = crea("scamp_summon")
    late = early[:16] + early[16:] + sub("FNAM", b"Merged\0")
    late = late[:4] + struct.pack("<I", len(late) - 16) + late[8:]
    plugin(tmp_path / "Mod.esp", [], [early])
    plugin(tmp_path / "Merged_Objects.esp", [], [late])
    got = MP.summon_persist_fixes([("Mod.esp", str(tmp_path / "Mod.esp")),
                                   ("Merged_Objects.esp", str(tmp_path / "Merged_Objects.esp"))])
    assert len(got) == 1 and got[0][1] == "Merged_Objects.esp" and b"Merged" in got[0][2]
