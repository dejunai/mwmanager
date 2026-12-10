"""--play never turns a plugin on (Dej, 2026-12-08): the top-level releases (release_redundant, release_lost_winners)
that turn plugins back on by themselves are skipped when --play is on the command line, and still run for other runs.
The active set --play writes is never larger than the one it started with. Temporary folders only; the game is
never started (subprocess.Popen is replaced)."""
import types
from collections import OrderedDict

import pytest

from conftest import m
from test_redundant import MW, game, order, write
from test_redundant_release_chain import WORLD, own, set_off

PATCH = "mwdialog_check Multipatch.esp"


@pytest.fixture
def no_game(monkeypatch, tmp_path):
    started = []
    (tmp_path / "Morrowind.exe").write_bytes(b"MZ")
    monkeypatch.setattr(m.MP, "deploy_lua_tools", lambda dd: {"copied": [], "updated": [], "retired": [], "newer": []})
    monkeypatch.setattr(m.MP, "lua_prune_report", lambda dep: [])
    monkeypatch.setattr(m.subprocess, "run", lambda *a, **k: types.SimpleNamespace(stdout="steam.exe"))
    monkeypatch.setattr(m.subprocess, "Popen", lambda cmd, **kw: started.append(cmd))
    monkeypatch.setattr(m.MH, "WROTE", [])
    return started


def play(tmp_path, *extra):
    return m.main([str(tmp_path / "Data Files"), "--no-vortex", "--fix-log", str(tmp_path / "fix.log"), "--play"]
                  + list(extra))


def ini_files(tmp_path):
    return [v for k, v in m.read_ini_sections(str(tmp_path / "Morrowind.ini")).get("game files", [])
            if k.lower().startswith("gamefile")]


def test_play_does_not_turn_on_a_redundant_off_plugin_whose_kept_plugin_is_off_but_installed(tmp_path, no_game):
    """Tonight's case: Tamriel was turned off for Shotn, Shotn was later turned off for Tr. Shotn is off but in Data
    Files, so nothing is gone; even if it were, --play must not turn Tamriel on."""
    game(tmp_path, [WORLD, own("Tr.esp", "tr cell"), own("Shotn.esp", "shotn cell"), own("Tamriel.esp", "tamriel cell")])
    m.write_load_order(str(tmp_path), ["Morrowind.esm", "Tr.esp"])
    set_off(tmp_path, [("Tamriel.esp", ("Shotn.esp", "another version of Shotn.esp (your choice)")),
                       ("Shotn.esp", ("Tr.esp", "another version of Tr.esp (your choice)"))])
    play(tmp_path)
    assert order(tmp_path) == ["Morrowind.esm", "Tr.esp"]
    assert "Tamriel.esp" not in ini_files(tmp_path) and "Shotn.esp" not in ini_files(tmp_path)
    assert set(m.read_redundant(str(tmp_path))[0]) == {"Tamriel.esp", "Shotn.esp"}


def test_play_does_not_turn_on_a_redundant_off_plugin_whose_kept_plugin_is_missing(tmp_path, no_game):
    game(tmp_path, [WORLD, own("Tr.esp", "tr cell"), own("Shotn.esp", "shotn cell")])
    m.write_load_order(str(tmp_path), ["Morrowind.esm", "Tr.esp"])
    set_off(tmp_path, [("Shotn.esp", ("Gone.esp", "another version of Gone.esp (your choice)"))])
    play(tmp_path)
    assert order(tmp_path) == ["Morrowind.esm", "Tr.esp"]
    assert "Shotn.esp" in m.read_redundant(str(tmp_path))[0]
    # the same state in a run that is not --play still brings it back
    m.main([str(tmp_path / "Data Files"), "--no-vortex", "--fix-log", str(tmp_path / "fix.log"),
            "--redundant", "--no-interactive"])
    assert "Shotn.esp" in order(tmp_path)


def disabled_game(tmp_path, winner_gone):
    df, _p = game(tmp_path, [WORLD, own("Loser.esp", "loser cell"), own("Winner.esp", "winner cell")])
    m.write_load_order(str(tmp_path), ["Morrowind.esm", "Winner.esp"] if not winner_gone else ["Morrowind.esm"])
    m.write_disabled(str(tmp_path), {"Loser.esp": "turned off by --cell-conflicts (conflicts with Winner.esp)"})
    if winner_gone:
        m.write_load_order(str(tmp_path), ["Morrowind.esm"])
    return df


def test_play_does_not_turn_on_a_plugin_turned_off_for_a_winner_that_is_gone(tmp_path, no_game):
    disabled_game(tmp_path, winner_gone=True)
    play(tmp_path)
    assert "Loser.esp" not in order(tmp_path)
    assert "Loser.esp" in m.read_disabled(str(tmp_path))


def test_a_run_that_is_not_play_still_turns_that_plugin_back_on(tmp_path):
    disabled_game(tmp_path, winner_gone=True)
    m.main([str(tmp_path / "Data Files"), "--no-vortex", "--fix-log", str(tmp_path / "fix.log"), "--header", "Loser.esp"])
    assert "Loser.esp" in order(tmp_path)


@pytest.mark.parametrize("flag", ["--play-anyway", "--play-force"])
def test_play_anyway_and_play_force_do_not_turn_plugins_on_either(tmp_path, no_game, flag):
    game(tmp_path, [WORLD, own("Tr.esp", "tr cell"), own("Shotn.esp", "shotn cell")])
    m.write_load_order(str(tmp_path), ["Morrowind.esm", "Tr.esp"])
    set_off(tmp_path, [("Shotn.esp", ("Gone.esp", "another version of Gone.esp (your choice)"))])
    play(tmp_path, flag)
    assert "Shotn.esp" not in order(tmp_path)


def test_play_leaves_our_generated_patches_that_are_in_the_list_alone(tmp_path, no_game):
    game(tmp_path, [WORLD, own("Mod.esp", "mod cell")])
    write(str(tmp_path / "Data Files"), PATCH, [own("x", "x cell")[1][0]], MW, "")
    m.write_load_order(str(tmp_path), ["Morrowind.esm", "Mod.esp", PATCH])
    play(tmp_path)
    assert order(tmp_path) == ["Morrowind.esm", "Mod.esp", PATCH]
    assert ini_files(tmp_path) == ["Morrowind.esm", "Mod.esp", PATCH]


def test_play_does_not_add_a_generated_patch_that_is_not_in_the_list(tmp_path, no_game):
    game(tmp_path, [WORLD, own("Mod.esp", "mod cell")])
    write(str(tmp_path / "Data Files"), PATCH, [own("x", "x cell")[1][0]], MW, "")
    m.write_load_order(str(tmp_path), ["Morrowind.esm", "Mod.esp"])
    play(tmp_path)
    assert order(tmp_path) == ["Morrowind.esm", "Mod.esp"]
