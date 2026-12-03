"""--update-saves: the report of what saved games need, the repairs, and --update-saves-undo."""
import json
import os
import struct
import zipfile

import pytest

from conftest import m, plugin, rec, sub, tes3, z, _load

MS = _load("mwdialog_saves")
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
    plugin(df / "Base.esm", [], [scpt("grows", 2, 0, 1), scpt("same", 1, 0, 0), scpt("modgrew", 2, 0, 0)])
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


def save(path, masters, cells, extra=(), mtime=None):
    data = tes3(masters) + b"".join(cells) + b"".join(extra)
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
            (struct.pack("<I", (3 << 24) | 1), sub("SCRI", z("grows")) + locals_(1, 0, 1)),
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
    assert "1 patch name(s), 2 plugin size(s), 2 deleted reference(s) dropped, 2 script(s) padded" in out
    assert os.path.getmtime(p) == 1_500_000                                   # the game's list keeps its order
    zips = list((tmp_path / "mwdialog_backup" / MS.SAVES_BACKUP).glob("update-saves-*.zip"))
    assert len(zips) == 1 and zipfile.ZipFile(zips[0]).read("a.ess") == original   # the original, zipped
    assert [q.name for q in (tmp_path / "Saves").iterdir()] == ["a.ess"]           # no temporary file left

    s = MS.read_save(str(p))
    names = [n for n, _s in s["masters"]]
    assert names[4] == SCRIPTFIX and dict(s["masters"])["Kept.esp"] == (df / "Kept.esp").stat().st_size
    assert (1, 7) not in s["refs"] and (1, 9) not in s["refs"] and (1, 10) in s["refs"] and (1, 8) in s["refs"]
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
    assert "No save needed a repair" in capsys.readouterr().out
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
    args = [str(df), "--plugins", "Base.esm", "--no-vortex", "--dry-run"]
    assert m.main(args + ["--update-saves", "2"]) == 0
    out = capsys.readouterr().out
    assert "s2.ess" in out and "s1.ess" in out and "s0.ess" not in out
    assert m.main(args + ["--update-saves=all"]) == 0
    assert "s0.ess" in capsys.readouterr().out
    assert m.main(args + ["--update-saves", "0"]) == 2
    assert {q: q.read_bytes() for q in (tmp_path / "Saves").iterdir()} == before


@pytest.mark.parametrize("bad", [b"\x01\x00", b""])
def test_pad_leaves_locals_alone_when_the_data_does_not_match_its_counts(bad):
    subs = [("SLCS", struct.pack("<3I", 2, 0, 0)), ("SLSD", bad)]
    assert MS.pad_locals(subs, (2, 0, 0), (3, 0, 0)) is None
