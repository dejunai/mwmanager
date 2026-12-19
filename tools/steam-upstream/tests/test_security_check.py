"""Security regressions in mwdialog_check / mwdialog_longpaths / mwdialog_loadorder: containment of
plugin-derived paths, --only authorization for long-path repairs, dependency tracking, strict preservation,
ReDoS-free version matching, and CSV formula neutralization. Temporary folders only."""
import csv
import os
import struct
import time
import types
from collections import OrderedDict

from conftest import m, plugin, rec, sub, tes3, z

import mwdialog_loadorder as LO

lp = m.longpaths_module()


# ---------------------------------------------------------------- F-005: sound repair containment
def test_sound_repair_skips_refs_that_leave_sound_or_are_absolute(tmp_path, monkeypatch, capsys):
    game = tmp_path / "Morrowind"
    df = game / "Data Files"
    df.mkdir(parents=True)
    (game / "Morrowind.ini").write_text("[Game Files]\n")
    outside = tmp_path / "outside.wav"
    outside.write_bytes(b"not a wav file " * 10)
    p = df / "Mod.esp"
    plugin(p, [], [
        rec("SOUN", sub("NAME", z("snd_trav")) + sub("FNAM", z("..\\..\\outside.wav"))),
        rec("SOUN", sub("NAME", z("snd_abs")) + sub("FNAM", z(str(outside)))),
        rec("INFO", sub("SNAM", z("..\\..\\outside.wav"))),
        rec("SCPT", sub("NAME", z("scr")) + sub("SCTX", z('Say "..\\..\\outside.wav"'))),
    ], count=4)
    m.write_load_order(str(game), ["Mod.esp"])
    calls = []
    monkeypatch.setattr(m, "repair_sound_ffmpeg", lambda: str(tmp_path / "ffmpeg.exe"))
    monkeypatch.setattr(m.subprocess, "run",
                        lambda *a, **k: calls.append(a) or types.SimpleNamespace(returncode=1))
    args = types.SimpleNamespace(data_dir=str(df), dry_run=False, fix_log=str(game / "fix.log"),
                                 ini=str(game / "Morrowind.ini"))
    before = outside.read_bytes()
    assert m.run_repair_sounds(args) == 0
    assert calls == []
    assert outside.read_bytes() == before
    assert "0 sound file(s)" in capsys.readouterr().err


# ---------------------------------------------------------------- F-006 / F-024: long paths
from test_cache import nif  # noqa: E402
from test_longpaths import LONGDIR, dds, field, fix, game  # noqa: E402


def _misc_icon(id_, model, icon):
    b = sub("NAME", z(id_)) + sub("MODL", z(model)) + sub("FNAM", z("Thing"))
    b += sub("MCDT", struct.pack("<fii", 1.0, 1, 0)) + sub("ITEX", z(icon))
    return rec("MISC", b)


def test_only_does_not_move_long_paths_or_rewrite_their_records(game):
    g, df = game
    long_mesh = f"{LONGDIR}\\sub\\thing.nif"
    long_path = df / f"Meshes/{LONGDIR}/sub/thing.nif"
    long_path.parent.mkdir(parents=True)
    long_path.write_bytes(nif("tx_ok.dds"))
    tex = df / "Textures/tx_ok.dds"
    tex.parent.mkdir(parents=True)
    tex.write_bytes(dds())
    esp = df / "Mod.esp"
    esp.write_bytes(tes3(count=1) + _misc_icon("mod_thing", long_mesh, "ok.dds"))
    before = esp.read_bytes()
    fix(df, ["Mod.esp"], "--only", "Mod.esp")
    assert long_path.exists()
    assert esp.read_bytes() == before                      # no record points at a path that was not moved


def test_failed_second_move_discards_the_whole_record_edit(game, monkeypatch):
    g, df = game
    mesh = f"{LONGDIR}\\sub\\thing.nif"
    icon = f"{LONGDIR}\\icon_folder\\thing.tga"
    for rel, data in (("Meshes/" + mesh.replace("\\", "/"), nif("tx_ok.dds")),
                      ("Textures/tx_ok.dds", dds()),
                      ("Icons/" + icon.replace("\\", "/"), dds())):
        path = df / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    esp = df / "Mod.esp"
    esp.write_bytes(tes3(count=1) + _misc_icon("mod_thing", mesh, icon))
    real = lp._move

    def flaky(src, dst):
        if "icons" in dst.lower():
            raise OSError("locked")
        return real(src, dst)

    monkeypatch.setattr(lp, "_move", flaky)
    fix(df, ["Mod.esp"])
    assert field(esp, "MISC", "mod_thing", "MODL") == mesh
    assert field(esp, "MISC", "mod_thing", "ITEX") == icon  # the whole combined edit is kept


# ---------------------------------------------------------------- F-007: shortened mesh containment
def test_fix_long_names_rejects_paths_that_leave_the_mesh_folder(tmp_path):
    game_dir = tmp_path / "Morrowind"
    df = game_dir / "Data Files"
    df.mkdir(parents=True)
    (game_dir / "Morrowind.ini").write_text("[Game Files]\n")
    esc = "evil_long_mesh_name_that_escapes_the_meshes_tree.nif"
    src = tmp_path / esc
    src.write_bytes(b"mesh-bytes")
    p = df / "Body.esp"
    original = plugin(p, [], [
        rec("BODY", sub("NAME", z("trav")) + sub("MODL", z(f"..\\..\\{esc}"))),
        rec("BODY", sub("NAME", z("abs")) + sub("MODL", z(str(src)))),
    ], count=2)
    args = m.argparse.Namespace(data_dir=str(df), dry_run=False, fix_log=str(game_dir / "fix.log"))
    before = sorted(str(x.relative_to(tmp_path)) for x in tmp_path.rglob("*"))
    assert m.fix_long_names(args, [(p.name, str(p))], []) == 0
    assert p.read_bytes() == original
    assert sorted(str(x.relative_to(tmp_path)) for x in tmp_path.rglob("*")) == before


# ---------------------------------------------------------------- F-025: strict preservation
from test_redundant import MW, game as red_game, misc as red_misc, order, run as red_run  # noqa: E402
from test_full_redundant import cell_of  # noqa: E402

WORLD = ("Morrowind.esm", [red_misc("a", 1), red_misc("b", 1), red_misc("c", 1)], [], "")


def _own(name, tag):
    return (name, [cell_of(tag)], MW, "")


def test_strict_preservation_keeps_redundant_release_from_turning_plugins_on(tmp_path, capsys):
    df, _p = red_game(tmp_path, [WORLD, _own("Tr.esp", "tr cell"), _own("Shotn.esp", "shotn cell")])
    m.write_load_order(str(tmp_path), ["Morrowind.esm", "Tr.esp"])
    m.write_redundant(str(tmp_path), OrderedDict([("Shotn.esp", ("Gone.esp", "another version"))]), set())
    red_run(tmp_path, "--redundant", "--no-interactive", "--preserve-saves=strict")
    assert order(tmp_path) == ["Morrowind.esm", "Tr.esp"]
    assert set(m.read_redundant(str(tmp_path))[0]) == {"Shotn.esp"}


def test_strict_preservation_refuses_redundant_undo_and_keeps_decisions(tmp_path, capsys):
    df, _p = red_game(tmp_path, [WORLD, _own("Tr.esp", "tr cell"), _own("Back.esp", "back cell")])
    m.write_load_order(str(tmp_path), ["Morrowind.esm", "Tr.esp"])
    m.write_redundant(str(tmp_path), OrderedDict([("Back.esp", ("Kept.esp", "x"))]), set())
    args = types.SimpleNamespace(data_dir=str(df), dry_run=False, redundant_undo=["Back.esp"],
                                 preserve_saves="strict", ini=str(tmp_path / "Morrowind.ini"),
                                 fix_log=str(tmp_path / "fix.log"))
    assert m.run_redundant_undo(args) == 2
    assert order(tmp_path) == ["Morrowind.esm", "Tr.esp"]
    assert set(m.read_redundant(str(tmp_path))[0]) == {"Back.esp"}
    assert "refused" in capsys.readouterr().out


# ---------------------------------------------------------------- F-026: version matcher ReDoS
def test_version_token_matcher_stays_fast_on_long_digit_runs():
    rx = LO.name_matcher("Foo_v<ver>.esp")
    assert rx is not None
    assert rx.match("Foo_v1.2.3.esp") and rx.match("Foo_v2.esp")
    start = time.time()
    assert rx.match("Foo_v" + "1" * 4000 + "x!") is None
    assert time.time() - start < 1.0


# ---------------------------------------------------------------- F-028: CSV formula neutralization
def test_csv_export_neutralizes_formula_cells(tmp_path, capsys):
    game_dir = tmp_path / "Morrowind"
    df = game_dir / "Data Files"
    df.mkdir(parents=True)
    (game_dir / "Morrowind.ini").write_text("[Game Files]\n")
    evil = "=cmd|' /c calc'!A0"
    p = df / "Mod.esp"
    plugin(p, [], [rec("DIAL", sub("NAME", z(evil)) + sub("DATA", b"\x7f"))], count=1)
    m.write_load_order(str(game_dir), ["Mod.esp"])
    out = tmp_path / "report.csv"
    rc = m.main([str(df), "--plugins", "Mod.esp", "--no-vortex", "--no-archive-lookup", "--no-interactive",
                 "--no-sounds", "--csv", str(out)])
    assert rc in (0, 1)
    with open(out, newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    assert rows[0] == ["severity", "plugin", "topic", "response_id", "message"]
    topics = [r[2] for r in rows[1:]]
    assert "'" + evil in topics
    assert evil not in topics
