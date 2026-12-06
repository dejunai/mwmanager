"""Findings of the 0.97-beta release review: --dry-run never runs a switch that has no preview, --update-saves
never re-sorts before it refuses, a scan that stopped early or an unreadable BSA never proves an object or mesh gone,
a malformed FRMR fails only its own save, and --play with no load order refuses instead of crashing."""
import struct

import pytest

import mwdialog_check as MC
from conftest import plugin, rec, sub, z, _load
from test_update_saves import full_save, game, order, save

MS = _load("mwdialog_saves")
T = MS.T


@pytest.mark.parametrize("flag", ["--restore=Demo.esp", "--restore-dates", "--restore-unused", "--clean-up-undo",
                                  "--longpaths-undo", "--merge-plan", "--update-saves-undo"])
def test_dry_run_refuses_a_switch_without_a_preview(tmp_path, monkeypatch, flag):
    data = tmp_path / "Data Files"
    data.mkdir()
    monkeypatch.setattr(MC, "resolve", lambda *a: (_ for _ in ()).throw(AssertionError("ran")))
    with pytest.raises(SystemExit) as e:
        MC.main([str(data), flag, "--dry-run"])
    assert e.value.code == 2


def test_dry_run_play_does_not_launch(tmp_path, monkeypatch, capsys):
    data = tmp_path / "Data Files"
    data.mkdir()
    monkeypatch.setattr(MC, "truncated_game_files", lambda args: None)
    monkeypatch.setattr(MC, "split_exact_groups", lambda args: [])
    monkeypatch.setattr(MC, "launch_game", lambda args: (_ for _ in ()).throw(AssertionError("launched")))
    assert MC.main([str(data), "--play", "--dry-run"]) == 0
    assert "skipped because of --dry-run" in capsys.readouterr().out


def test_update_saves_refuses_a_split_group_before_sorting(tmp_path, monkeypatch, capsys):
    data = tmp_path / "Data Files"
    data.mkdir()
    monkeypatch.setattr(MC, "truncated_game_files", lambda args: None)
    monkeypatch.setattr(MC, "split_exact_groups", lambda args: [("rules.txt", ["B.esp", "D.esp"], [("C.esp", 0)], [])])
    sorted_it = []
    real_main = MC.main
    monkeypatch.setattr(MC, "main", lambda argv=None: sorted_it.append(argv) or real_main(argv))
    MS_ = __import__("mwdialog_saves")
    monkeypatch.setattr(MS_, "update_saves", lambda *a, **k: (_ for _ in ()).throw(AssertionError("fitted saves")))
    assert real_main([str(data), "--update-saves"]) == 2
    assert not sorted_it, "--sort --yes must not run"
    assert "Nothing was" in capsys.readouterr().out


def test_save_undo_does_not_look_for_split_groups(tmp_path, monkeypatch):
    data = tmp_path / "Data Files"
    data.mkdir()
    monkeypatch.setattr(MC, "split_exact_groups", lambda args: (_ for _ in ()).throw(AssertionError("looked")))
    monkeypatch.setattr(__import__("mwdialog_saves"), "undo", lambda game_dir, log=print: 0)
    assert MC.main([str(data), "--update-saves-undo"]) == 0


def test_play_without_any_load_order_refuses(tmp_path, monkeypatch, capsys):
    data = tmp_path / "Data Files"
    data.mkdir()
    (tmp_path / "Morrowind.exe").write_bytes(b"")
    monkeypatch.setattr(MC, "truncated_game_files", lambda args: None)
    monkeypatch.setattr(MC, "split_exact_groups", lambda args: [])
    assert MC.main([str(data), "--play"]) == 2
    assert "load order is unknown" in " ".join(capsys.readouterr().err.split())


@pytest.mark.parametrize("tail", [b"CELL\x05\0\0\0", rec("CELL", b"x" * 8)[:-3]])
def test_a_cut_short_plugin_is_not_a_complete_scan(tmp_path, tail):
    p = tmp_path / "Cut.esp"
    p.write_bytes(plugin(tmp_path / "x.esp", [], [rec("MISC", sub("NAME", z("thing")))]) + tail)
    with pytest.raises(T.FormatError):
        list(MS.walk(str(p), {b"MISC"}))
    cur = MS.current_state([("Cut.esp", str(p))], str(tmp_path), str(tmp_path), set(), {"thing", "other"})
    assert cur["objects"] is None                       # nothing is taken out as a lost object


def test_an_unreadable_bsa_never_proves_a_mesh_gone(tmp_path):
    bad = tmp_path / "Bad.bsa"
    bad.write_bytes(struct.pack("<III", 0x100, 10_000, 5))
    p = tmp_path / "Base.esm"
    plugin(p, [], [])
    cur = MS.current_state([("Base.esm", str(p))], str(tmp_path), str(tmp_path), set(), {"gen1"}, [str(bad)])
    assert cur["bsa"] is None
    s = {"placed": {"gen1": 1}, "created": {"gen1": "gone.nif"}, "carried": set(), "state": set()}
    assert MS.gone_objects(s, cur)[1] == []


def test_a_malformed_frmr_fails_only_its_save(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(MS, "game_running", lambda: False)
    df = game(tmp_path)
    full_save(tmp_path, df)
    bad = rec("CELL", sub("NAME", z("Here")) + sub("DATA", struct.pack("<3I", 1, 0, 0)) + sub("FRMR", b"\1\0"))
    save(tmp_path / "Saves" / "bad.ess", [("Base.esm", (df / "Base.esm").stat().st_size)], [bad])
    assert MS.update_saves(order(df), str(df), str(tmp_path), 15, dry_run=True) == 1
    out = capsys.readouterr().out
    assert "bad.ess: couldn't read it" in out and "a.ess" in out


def test_release_check_finds_a_second_tree(tmp_path):
    import zipfile
    release = pytest.importorskip("release")
    good, bad = tmp_path / "good.zip", tmp_path / "bad.zip"
    with zipfile.ZipFile(good, "w") as z_:
        z_.writestr("conflict-tools/mwdialog_check.py", "")
        z_.writestr("Release Notes v0.97.1 Beta.md", "")
    with zipfile.ZipFile(bad, "w") as z_:
        z_.writestr("conflict-tools/mwdialog_check.py", "")
        z_.writestr("Release Notes v0.97.1 Beta.md", "")
        z_.writestr("conflict-tools-v0.97-beta/conflict-tools/mwdialog_check.py", "")
    assert release.zip_problems(str(good)) == []
    assert len(release.zip_problems(str(bad))) == 2
    assert release.main(["--check", str(bad)]) == 1


def test_a_double_click_scan_is_a_dry_run():
    import os
    path = os.path.join(os.path.dirname(MC.__file__), "mwdialog_check.bat")
    if not os.path.isfile(path):
        pytest.skip("mwdialog_check.bat is not vendored here")
    bat = open(path, encoding="ascii").read()
    scan = bat.split(":doubleclick", 1)[1]
    assert '"%GAME%Data Files" --dry-run >' in scan
