"""--update-saves: the report of what saved games need, the repairs, and --update-saves-undo."""
import json
import os
import struct
import zipfile

import pytest

from conftest import m, plugin, rec, sub, tes3, z, _load

MS = _load("mwdialog_saves")
T = MS.T
SCRIPTFIX = "mwdialog_check - MWScriptFix.esp"


def schd(name, shorts, longs, floats, data=0):
    return name.encode().ljust(32, b"\0") + struct.pack("<5I", shorts, longs, floats, data, 0)


def scpt(name, shorts, longs, floats):
    return rec("SCPT", sub("SCHD", schd(name, shorts, longs, floats)))


def locals_(shorts, longs, floats):
    out = sub("SLCS", struct.pack("<3I", shorts, longs, floats))
    out += sub("SLSD", b"\x01\x00" * shorts) if shorts else b""
    out += sub("SLLD", b"\x02\0\0\0" * longs) if longs else b""
    return out + (sub("SLFD", struct.pack("<f", 3.0) * floats) if floats else b"")


def cell(name, refs):
    """refs: [(frmr bytes, extra subrecords)]."""
    return rec("CELL", sub("NAME", z(name)) + sub("DATA", struct.pack("<3I", 1, 0, 0))
               + b"".join(sub("FRMR", f) + sub("NAME", z("thing")) + extra for f, extra in refs))


def game(tmp_path):
    df = tmp_path / "Data Files"
    (tmp_path / "Saves").mkdir(parents=True)
    df.mkdir()
    plugin(df / "Base.esm", [], [scpt("grows", 2, 0, 1), scpt("same", 1, 0, 0), scpt("modgrew", 2, 0, 0)]
           + [rec("MISC", sub("NAME", z(o))) for o in ("thing", "crate", "barrel")])
    plugin(df / "Kept.esp", [("Base.esm", 1)], [])
    plugin(df / SCRIPTFIX, [("Base.esm", 1)], [scpt("glob", 1, 1, 0)])
    # Cell Fixes deletes Base.esm's references 7 and 9
    plugin(df / m.CELL_WINNER_PATCH, [("Base.esm", 1)],
           [cell("Here", [(struct.pack("<I", (1 << 24) | r), sub("DELE", b"\0" * 4)) for r in (7, 9)])])
    (tmp_path / "mwdialog_merged.txt").write_text("[Merged.esp]\nGoneA.esp\n")
    (df / "MWSE" / "config").mkdir(parents=True)
    (df / MS.SCRIPTFIX_DATA).write_text(json.dumps({"scripts": {"grows": {}, "glob": {}}}))
    return df


def order(df):
    return [(n, str(df / n)) for n in ("Base.esm", "Kept.esp", SCRIPTFIX, m.CELL_WINNER_PATCH)]


def save(path, masters, cells, extra=(), mtime=None, count=0):
    data = tes3(masters, count) + b"".join(cells) + b"".join(extra)
    path.write_bytes(data)
    if mtime:
        os.utime(path, (mtime, mtime))
    return data


def full_save(tmp_path, df):
    base_size = (df / "Base.esm").stat().st_size
    masters = [("Base.esm", base_size), ("GoneA.esp", 5), ("Other.esp", 5), ("Kept.esp", 999),
               ("mwdialog_check - MWSoundFix.esp", 4)]
    moved = struct.pack("<I", (1 << 24) | 9)
    refs = [(struct.pack("<I", (1 << 24) | 7), b""),                       # Cell Fixes deletes it: comes back
            (struct.pack("<I", (1 << 24) | 8), b""),
            (struct.pack("<II", 2, 3), b""),                                # wide form: GoneA.esp's ref 3
            (struct.pack("<I", (2 << 24) | 4), sub("DELE", b"\0" * 4)),
            (struct.pack("<I", (3 << 24) | 6), b""),                       # Other.esp's: dropped with it
            (struct.pack("<I", (4 << 24) | 1), sub("SCRI", z("grows")) + locals_(1, 0, 1)),
            (struct.pack("<I", (1 << 24) | 2), sub("SCRI", z("modgrew")) + locals_(1, 0, 0))]
    moved_cell = rec("CELL", sub("NAME", z("There")) + sub("DATA", struct.pack("<3I", 1, 0, 0))
                     + sub("MVRF", moved) + sub("CNDT", b"\0" * 8) + sub("FRMR", moved) + sub("NAME", z("crate"))
                     + sub("FRMR", struct.pack("<I", (1 << 24) | 10)) + sub("NAME", z("barrel")))
    globals_ = [rec("SCPT", sub("SCHD", schd("same", 1, 0, 0)) + locals_(1, 0, 0)),
                rec("SCPT", sub("SCHD", schd("glob", 0, 0, 0)) + locals_(0, 0, 0)),
                rec("SCPT", sub("SCHD", schd("gone", 0, 0, 0)) + locals_(0, 0, 0))]
    p = tmp_path / "Saves" / "a.ess"
    return p, save(p, masters, [cell("Here", refs), moved_cell], globals_, mtime=1_500_000)


def test_report_finds_gone_plugins_deleted_refs_and_script_locals(tmp_path):
    df = game(tmp_path)
    p, _data = full_save(tmp_path, df)
    s = MS.read_save(str(p))
    assert (2, 3) in s["refs"] and s["refs"][(2, 4)] is True and (1, 9) in s["refs"]
    cur = MS.current_state(order(df), str(df), str(tmp_path), set(s["locals"]))
    a = MS.assess(s, cur)
    assert a["missing"] == [("GoneA.esp", "merged into Merged.esp", 2), ("Other.esp", "not in the load order", 1)]
    assert a["renamed"] == {5: SCRIPTFIX}
    assert a["resized"] == ["Kept.esp", "mwdialog_check - MWSoundFix.esp"]   # the renamed patch too
    assert a["deleted"] == 2
    assert a["pad"] == ["glob", "grows"] and a["more"] == ["modgrew"] and a["gone_scripts"] == ["gone"]


def test_repair_backs_up_rewrites_and_undo_puts_it_back(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(MS, "game_running", lambda: False)
    df = game(tmp_path)
    p, original = full_save(tmp_path, df)
    assert MS.update_saves(order(df), str(df), str(tmp_path), 15) == 0
    out = capsys.readouterr().out
    assert ("1 patch name(s), 1 plugin size(s), 2 deleted reference(s) dropped, 1 plugin list rewritten in load "
            "order, 2 gone plugin(s) taken out, 3 of their reference(s) dropped, 2 script(s) padded") in out
    assert os.path.getmtime(p) == 1_500_000                                   # the game's list keeps its order
    zips = list((tmp_path / "mwdialog_backup" / MS.SAVES_BACKUP).glob("update-saves-*.zip"))
    assert len(zips) == 1 and zipfile.ZipFile(zips[0]).read("a.ess") == original   # the original, zipped
    assert [q.name for q in (tmp_path / "Saves").iterdir()] == ["a.ess"]           # no temporary file left

    s = MS.read_save(str(p))
    names = [n for n, _s in s["masters"]]
    assert names == [n for n, _p in order(df)]                  # the load order now: gone ones out, new ones in
    assert dict(s["masters"])["Kept.esp"] == (df / "Kept.esp").stat().st_size
    assert (1, 7) not in s["refs"] and (1, 9) not in s["refs"] and (1, 10) in s["refs"] and (1, 8) in s["refs"]
    assert set(s["refs"]) == {(1, 8), (1, 10), (1, 2), (2, 1)}               # Kept.esp's ref renumbered 4 -> 2
    assert s["locals"]["grows"] == (2, 0, 1) and s["locals"]["glob"] == (1, 1, 0)
    assert s["locals"]["modgrew"] == (1, 0, 0)                                # not scriptfix's: left alone
    data = p.read_bytes()
    assert b"MVRF" not in data                                               # the moved block went with it
    recs = {MS.T.cstr(MS.T.first_sub(b, b"SCHD")[:32]): b for _o, t, _f, b in MS.T.iter_records(data) if t == "SCPT"}
    assert MS.T.first_sub(recs["glob"], b"SCHD") == schd("glob", 1, 1, 0)
    assert MS.T.first_sub(recs["glob"], b"SLLD") == b"\0" * 4
    cells = [b for _o, t, _f, b in MS.T.iter_records(data) if t == "CELL"]
    assert MS.T.first_sub(cells[0], b"SLSD") is not None
    assert struct.unpack("<f", MS.T.first_sub(cells[0], b"SLFD")[:4])[0] == 3.0   # saved values kept, in order

    assert MS.update_saves(order(df), str(df), str(tmp_path), 15) == 0       # nothing left this phase can do
    assert "No save needed an update" in capsys.readouterr().out
    assert MS.undo(str(tmp_path)) == 0
    assert p.read_bytes() == original
    assert MS.undo(str(tmp_path)) == 1                                       # that run is undone


def test_undo_leaves_a_save_made_since_alone(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(MS, "game_running", lambda: False)
    df = game(tmp_path)
    p, _original = full_save(tmp_path, df)
    MS.update_saves(order(df), str(df), str(tmp_path), 15)
    p.write_bytes(b"saved over in the game")
    assert MS.undo(str(tmp_path)) == 0
    assert p.read_bytes() == b"saved over in the game"
    assert "saved over since" in capsys.readouterr().out


def test_a_crash_at_the_replace_leaves_undo_a_run_it_can_see(tmp_path, monkeypatch, capsys):
    """The manifest names the save before the save is replaced: stopped in between, undo still finds the run and
    leaves the untouched save as it is."""
    monkeypatch.setattr(MS, "game_running", lambda: False)
    df = game(tmp_path)
    p, original = full_save(tmp_path, df)
    real = os.replace

    def power_cut(src, dst):
        if str(dst).endswith(".ess"):
            raise OSError("power cut")
        return real(src, dst)
    monkeypatch.setattr(MS.os, "replace", power_cut)
    MS.update_saves(order(df), str(df), str(tmp_path), 15)
    monkeypatch.setattr(MS.os, "replace", real)
    assert p.read_bytes() == original
    folder = tmp_path / "mwdialog_backup" / MS.SAVES_BACKUP
    manifests = list(folder.glob("update-saves-*.json"))
    assert len(manifests) == 1 and "a.ess" in manifests[0].read_text(encoding="utf-8")
    assert not list(folder.glob("*.json.tmp"))
    capsys.readouterr()
    MS.update_saves(order(df), str(df), str(tmp_path), 15, dry_run=True)
    assert "a.ess.mwdtmp is left from a write that didn't finish" in capsys.readouterr().out
    assert MS.undo(str(tmp_path)) == 0
    out = capsys.readouterr().out
    assert p.read_bytes() == original and "Never replaced" in out and "saved over since" not in out


def test_refused_while_the_game_runs(tmp_path, monkeypatch):
    monkeypatch.setattr(MS, "game_running", lambda: True)
    df = game(tmp_path)
    p, original = full_save(tmp_path, df)
    assert MS.update_saves(order(df), str(df), str(tmp_path), 15) == 2
    assert MS.undo(str(tmp_path)) == 2
    assert p.read_bytes() == original


def test_cli_picks_newest_saves_and_dry_run_writes_nothing(tmp_path, capsys):
    df = game(tmp_path)
    for i in range(3):
        save(tmp_path / "Saves" / f"s{i}.ess", [("Base.esm", 1)], [], mtime=1_000_000 + i)
    before = {q: q.read_bytes() for q in (tmp_path / "Saves").iterdir()}
    (tmp_path / "Morrowind.ini").write_text("[Game Files]\nGameFile0=Base.esm\n")
    args = [str(df), "--plugins", "Base.esm", "--no-vortex", "--dry-run"]
    assert m.main(args + ["--update-saves", "2"]) == 0
    out = capsys.readouterr().out
    assert "s2.ess" in out and "s1.ess" in out and "s0.ess" not in out
    assert m.main(args + ["--update-saves=all"]) == 0
    assert "s0.ess" in capsys.readouterr().out
    assert m.main(args + ["--update-saves", "0"]) == 2
    assert {q: q.read_bytes() for q in (tmp_path / "Saves").iterdir()} == before


def test_gone_scripts_and_objects_are_taken_out(tmp_path, monkeypatch, capsys):
    """Scripts and objects no loaded plugin defines (a removed mod's), and objects the game made whose mesh is gone,
    are taken out with their references, saved states and variables. A made object an inventory holds stays."""
    monkeypatch.setattr(MS, "game_running", lambda: False)
    df = game(tmp_path)
    (df / "Meshes").mkdir()
    (df / "Meshes" / "here.nif").write_bytes(b"")
    base = (df / "Base.esm").stat().st_size
    made = [rec("LIGH", sub("NAME", z(i)) + sub("MODL", z(m))) for i, m in
            (("gen1", "gone.nif"), ("gen2", "here.nif"), ("gen3", "gone.nif"))]
    zero = lambda r: struct.pack("<I", r)
    refs = [(struct.pack("<I", (1 << 24) | 8), sub("SCRI", z("gone")) + locals_(1, 0, 0)),   # script gone: vars go
            (zero(1), b""), (zero(2), b""), (zero(3), b""), (zero(4), b"")]
    names_ = ["thing", "gen1", "gen2", "gen3", "vanished"]
    cells = rec("CELL", sub("NAME", z("Here")) + sub("DATA", struct.pack("<3I", 1, 0, 0)) + b"".join(
        sub("FRMR", f) + sub("NAME", z(n)) + extra for (f, extra), n in zip(refs, names_)))
    state = [rec("NPCC", sub("NAME", z("vanished_npc")) + sub("NPCO", struct.pack("<i", 1) + z("gen3").ljust(32, bytes(1)))),
             rec("SCPT", sub("SCHD", schd("gone", 0, 0, 0)) + locals_(0, 0, 0))]
    p = tmp_path / "Saves" / "b.ess"
    save(p, [("Base.esm", base), ("Kept.esp", (df / "Kept.esp").stat().st_size)], made + [cells], state, count=7)
    names_now = [n for n, _p in order(df)]
    assert MS.update_saves(order(df), str(df), str(tmp_path), 15) == 0
    out = capsys.readouterr().out
    assert "lost their mesh (taken out, with their 1 reference(s)): gen1" in out and "vanished_npc" in out
    s = MS.read_save(str(p))
    assert sorted(s["placed"]) == ["gen2", "gen3", "thing"]            # gen1 (no mesh) and vanished gone
    assert set(s["created"]) == {"gen2", "gen3"} and s["state"] == set()   # gen3 is carried: kept
    assert s["scripts"] == set() and s["locals"] == {}                 # the gone script and its variables
    assert [n for n, _s in s["masters"]] == names_now
    assert struct.unpack_from("<I", p.read_bytes(), 320)[0] == 4     # HEDR's count: gen1, vanished_npc, gone out


def test_a_reordered_load_order_rewrites_the_list_and_the_keys():
    """The game reloads every plugin to load a save whose list differs from the load order, even only in order
    (a reload that crashed): the list is written in the current order and each key follows its plugin."""
    data = tes3([("B.esp", 1), ("A.esp", 1)]) + cell("Here", [(struct.pack("<I", (1 << 24) | 5), b""),
                                                             (struct.pack("<I", (2 << 24) | 6), b"")])
    cur = {"loaded": {"a.esp": ("A.esp", "A.esp"), "b.esp": ("B.esp", "B.esp")}, "sizes": {"a.esp": 1, "b.esp": 1},
           "deleted": set(), "counts": {}, "scriptfix": set(), "headers": {}}
    new, did, _dropped = MS.repair(data, cur)
    assert did["order"] == 1 and not did["sizes"] and not did["gone"]
    masters = [T.cstr(b) for n, b in T.iter_subs(next(b for _o, t, _f, b in T.iter_records(new) if t == "TES3"))
               if n == "MAST"]
    assert masters == ["A.esp", "B.esp"]
    cells = [b for _o, t, _f, b in T.iter_records(new) if t == "CELL"]
    assert [MS.frmr(b) for n, b in T.iter_subs(cells[0]) if n == "FRMR"] == [(2, 5), (1, 6)]
    assert MS.repair(new, cur)[0] == new                               # done once: the same bytes again


def test_renumbering_takes_the_short_key_form_at_255():
    """Real saves key positions up to 255 in 4 bytes, past it in 8: a key that moves to 255 changes form."""
    masters = [("Base.esm", 1), ("Gone.esp", 1)] + [(f"P{i}.esp", 1) for i in range(3, 257)]
    data = tes3(masters) + cell("Here", [(struct.pack("<II", 256, 5), b""), (struct.pack("<II", 2, 1), b"")])
    cur = {"loaded": {n.lower(): (n, n) for n, _s in masters if n != "Gone.esp"}, "sizes": {}, "deleted": set(),
           "counts": {}, "scriptfix": set(), "headers": {}}
    new, did, _dropped = MS.repair(data, cur)
    assert did["gone"] == 1 and did["gone_refs"] == 1
    cells = [b for _o, t, _f, b in MS.T.iter_records(new) if t == "CELL"]
    assert MS.T.first_sub(cells[0], b"FRMR") == struct.pack("<I", (255 << 24) | 5)


@pytest.mark.parametrize("bad", [b"\x01\x00", b""])
def test_pad_leaves_locals_alone_when_the_data_does_not_match_its_counts(bad):
    subs = [("SLCS", struct.pack("<3I", 2, 0, 0)), ("SLSD", bad)]
    assert MS.pad_locals(subs, (2, 0, 0), (3, 0, 0)) is None


def test_renumbering_takes_the_long_key_form_past_255():
    """The other way across the boundary: a plugin added ahead moves a key from 255 to 256, so it widens to 8
    bytes; one that stays at or below 255 keeps the short form."""
    masters = [(f"P{i}.esp", 1) for i in range(1, 256)]                 # positions 1..255
    data = tes3(masters) + cell("Here", [(struct.pack("<I", (255 << 24) | 5), b""),
                                         (struct.pack("<I", (1 << 24) | 7), b"")])
    now = [("New.esp", 1)] + masters                                        # everything moves up one
    cur = {"loaded": {n.lower(): (n, n) for n, _s in now}, "sizes": {}, "deleted": set(), "counts": {},
           "scriptfix": set(), "headers": {}}
    new, did, _dropped = MS.repair(data, cur)
    assert did["order"] == 1
    cells = [b for _o, t, _f, b in MS.T.iter_records(new) if t == "CELL"]
    keys = [b for n, b in MS.T.iter_subs(cells[0]) if n == "FRMR"]
    assert keys == [struct.pack("<II", 256, 5), struct.pack("<I", (2 << 24) | 7)]
    assert MS.repair(new, cur)[0] == new                               # done once: the same bytes again


def test_locals_that_shrank_or_stayed_are_left_alone(tmp_path, monkeypatch):
    """Padding trusts growth only: a script with fewer locals now (a mod update removed one) is reported and its
    saved values untouched, even when --scriptfix rewrote it; equal counts are not a repair at all."""
    monkeypatch.setattr(MS, "game_running", lambda: False)
    df = game(tmp_path)
    base_size = (df / "Base.esm").stat().st_size
    p = tmp_path / "Saves" / "a.ess"
    save(p, [("Base.esm", base_size)],
         [cell("Here", [(struct.pack("<I", (1 << 24) | 1), sub("SCRI", z("grows")) + locals_(3, 0, 1)),
                        (struct.pack("<I", (1 << 24) | 2), sub("SCRI", z("same")) + locals_(1, 0, 0))])])
    before = MS.read_save(str(p))
    cur = MS.current_state(order(df), str(df), str(tmp_path), set(before["locals"]))
    a = MS.assess(before, cur)
    assert a["other"] == ["grows"] and a["pad"] == [] and a["more"] == []     # 'same' is equal: not listed
    MS.update_saves(order(df), str(df), str(tmp_path), 15)
    after = MS.read_save(str(p))
    assert after["locals"] == before["locals"]
    cells = [b for _o, t, _f, b in MS.T.iter_records(p.read_bytes()) if t == "CELL"]
    assert MS.T.first_sub(cells[0], b"SLSD") == b"\x01\x00" * 3


def test_undo_refuses_a_zipped_original_that_was_changed(tmp_path, monkeypatch, capsys):
    """The manifest keeps the original's hash: a zip whose copy no longer matches it is not restored."""
    monkeypatch.setattr(MS, "game_running", lambda: False)
    df = game(tmp_path)
    p, _original = full_save(tmp_path, df)
    MS.update_saves(order(df), str(df), str(tmp_path), 15)
    repaired = p.read_bytes()
    zp = next((tmp_path / "mwdialog_backup" / MS.SAVES_BACKUP).glob("update-saves-*.zip"))
    with zipfile.ZipFile(zp, "w") as zf:
        zf.writestr("a.ess", b"not the original")
    assert MS.undo(str(tmp_path)) == 1
    assert p.read_bytes() == repaired and "no longer matches" in capsys.readouterr().out


@pytest.mark.parametrize("flag", ["--unscrew-saves", "--unfuq-saves"])
def test_aliases(flag):
    assert m.parse_check_argv(["x", flag, "3"]).update_saves == "3"
    assert m.parse_check_argv(["x", flag]).update_saves == "15"


def test_a_plugin_name_outside_cp1252_is_written_not_raised(tmp_path, monkeypatch):
    """Written in --encoding (here cp1251, as a Russian install sets it); under cp1252 it reads back as ?s, not raised."""
    monkeypatch.setattr(MS, "game_running", lambda: False)
    monkeypatch.setattr(T, "ENC", "cp1251")
    df = game(tmp_path)
    plugin(df / "Город.esp", [("Base.esm", 1)], [])
    p, _original = full_save(tmp_path, df)
    assert MS.update_saves(order(df) + [("Город.esp", str(df / "Город.esp"))], str(df), str(tmp_path), 15) == 0
    assert MS.read_save(str(p))["masters"][-1][0] == "Город.esp"


def test_one_failed_save_fails_the_run(tmp_path, monkeypatch):
    monkeypatch.setattr(MS, "game_running", lambda: False)
    df = game(tmp_path)
    full_save(tmp_path, df)
    (tmp_path / "Saves" / "broken.ess").write_bytes(b"not a save")
    assert MS.update_saves(order(df), str(df), str(tmp_path), 15) == 1


def test_two_runs_in_one_second_keep_two_backups(tmp_path, monkeypatch):
    monkeypatch.setattr(MS, "game_running", lambda: False)
    monkeypatch.setattr(MS.time, "strftime", lambda fmt, *a: "20260101-000000")
    df = game(tmp_path)
    full_save(tmp_path, df)
    MS.update_saves(order(df), str(df), str(tmp_path), 15)
    p2 = tmp_path / "Saves" / "b.ess"
    p2.write_bytes((tmp_path / "Saves" / "a.ess").read_bytes())
    os.replace(tmp_path / "Saves" / "a.ess", tmp_path / "keep.ess")
    p, original = full_save(tmp_path, df)
    MS.update_saves(order(df), str(df), str(tmp_path), 15)
    folder = tmp_path / "mwdialog_backup" / MS.SAVES_BACKUP
    assert sorted(q.name for q in folder.glob("*.json")) == ["update-saves-20260101-000000-2.json",
                                                             "update-saves-20260101-000000.json"]
    assert MS.undo(str(tmp_path)) == 0 and p.read_bytes() == original     # the second run's



def test_full_always_syncs_master_sizes(tmp_path):
    from test_mwmanager_hooks import full_args
    import mwdialog_check as m
    assert "--sync-master-sizes" in m.full_common_args(full_args(tmp_path))


def test_undo_with_a_bad_original_can_be_tried_again(tmp_path, monkeypatch, capsys):
    """A zipped original that fails its hash check keeps the run: once the zip is right, undo puts the save back."""
    monkeypatch.setattr(MS, "game_running", lambda: False)
    df = game(tmp_path)
    p, original = full_save(tmp_path, df)
    MS.update_saves(order(df), str(df), str(tmp_path), 15)
    z = next((tmp_path / "mwdialog_backup" / MS.SAVES_BACKUP).glob("update-saves-*.zip"))
    good = z.read_bytes()
    with zipfile.ZipFile(z, "w") as w:
        w.writestr("a.ess", b"not the original")
    assert MS.undo(str(tmp_path)) == 1
    assert "no longer matches" in capsys.readouterr().out
    z.write_bytes(good)
    assert MS.undo(str(tmp_path)) == 0                                     # the run was kept
    assert p.read_bytes() == original
