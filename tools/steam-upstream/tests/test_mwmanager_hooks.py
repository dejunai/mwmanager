"""Hooks for wrappers such as MWManager: the Multipatch header text, a caller's companion_copies.txt folder, extra
plugin authors that count as ours, --full's flags and steps as helpers, and --play's PLAY_REFUSED first line."""
import struct
import types

from conftest import _load, m
from test_full_redundant import full_args

MH = _load("mwdialog_hashes")
VC = _load("mwdialog_voicecarry")
MPATCH = _load("mwdialog_multipatch")
PF = _load("mwdialog_patchfile")


def test_the_multipatch_header_says_where_it_loads_like_the_other_patches():
    assert m.PLACE_PATCH_DESCRIPTION == PF.PLACE_PATCH_DESCRIPTION
    assert MPATCH.MULTIPATCH_DESCRIPTION.endswith(PF.PLACE_PATCH_DESCRIPTION)
    assert "LAST" not in MPATCH.MULTIPATCH_DESCRIPTION and "--sort places it" in MPATCH.MULTIPATCH_DESCRIPTION
    assert len(MPATCH.MULTIPATCH_DESCRIPTION.encode()) < 256


def test_companion_copies_can_live_in_a_callers_folder(tmp_path, monkeypatch):
    game = tmp_path / "game"
    game.mkdir()
    monkeypatch.delenv(VC.RULES_DIR_ENV, raising=False)
    assert VC.rules_path(str(game)) == str(game / VC.RULES_FILE)
    mine = tmp_path / "outputs"
    monkeypatch.setenv(VC.RULES_DIR_ENV, str(mine))
    assert VC.rules_path(str(game)) == str(mine / VC.RULES_FILE)
    VC.read_rules(str(game), create=True)                      # written there, with its comments
    assert (mine / VC.RULES_FILE).read_text(encoding="utf-8").startswith("; companion_copies.txt")
    (mine / VC.RULES_FILE).write_text("keep = Arran\n", encoding="utf-8")
    assert VC.read_rules(str(game))["keep"] == {"arran"}
    other = tmp_path / "attr"
    monkeypatch.setattr(VC, "RULES_DIR", str(other))           # the module attribute wins over the variable
    assert VC.rules_path(str(game)) == str(other / VC.RULES_FILE)


def header(author):
    hedr = struct.pack("<fI", 1.3, 0) + author.ljust(32, b"\0") + b"\0" * 256 + struct.pack("<I", 0)
    return b"TES3" + struct.pack("<I", 8 + len(hedr)) + b"\0" * 8 + b"HEDR" + struct.pack("<I", len(hedr)) + hedr


def test_a_callers_authors_count_as_ours(tmp_path, monkeypatch):
    monkeypatch.delenv(MH.OUR_AUTHORS_ENV, raising=False)
    assert MH.our_authors() == (b"mwdialog_check",)
    assert MH.is_ours(header(b"mwdialog_check")) and not MH.is_ours(header(b"mwmanager.py"))
    for n, author in (("ours.esp", b"mwdialog_check"), ("theirs.esp", b"mwmanager.py"), ("mod.esp", b"Someone")):
        (tmp_path / n).write_bytes(header(author))
    assert MH.our_plugins(str(tmp_path)) == ["ours.esp"]
    monkeypatch.setenv(MH.OUR_AUTHORS_ENV, "MWManager.py; other tool")
    assert MH.our_authors() == (b"mwdialog_check", b"mwmanager.py", b"other tool")
    assert MH.our_plugins(str(tmp_path)) == ["ours.esp", "theirs.esp"]
    monkeypatch.delenv(MH.OUR_AUTHORS_ENV)
    monkeypatch.setattr(MH, "OUR_AUTHOR", [b"mwdialog_check", "mwmanager.py"])   # a list in place of the name
    assert MH.our_plugins(str(tmp_path)) == ["ours.esp", "theirs.esp"]
    monkeypatch.setattr(MH, "OUR_AUTHOR", b"mwdialog_check")
    monkeypatch.setattr(MH, "EXTRA_AUTHORS", (b"mwmanager.py",))
    assert MH.is_ours(header(b"mwmanager.py"))


def test_run_full_runs_the_steps_full_steps_gives(tmp_path, monkeypatch):
    (tmp_path / "Data Files").mkdir()
    args = full_args(tmp_path, no_redundant=True, no_interactive=True, fresh_answers=True, yes=True,
                     no_sounds=True, ini=str(tmp_path / "Morrowind.ini"), vortex_dir=str(tmp_path / "staging"))
    common = m.full_common_args(args)
    assert common[:6] == ["--fix-log", args.fix_log, "--encoding", "cp1252", "--no-interactive", "--yes"]
    assert "--no-sounds" in common and "--no-vortex" in common and "--dry-run" not in common
    assert common[-4:] == ["--ini", args.ini, "--vortex-dir", args.vortex_dir]
    assert all(f.replace("_", "-").startswith(("dry-run", "sync-", "no-")) for f in m.FULL_COMMON_FLAGS)
    first, second = m.full_steps(args, str(tmp_path), common)
    want = []
    for what, extra in first + second:
        if isinstance(extra, list):
            want.append(extra if extra[0] in ("--redundant", "--redundant-auto", "--cell-conflicts") else extra + common)
    ran = []
    monkeypatch.setattr(m, "main", lambda argv: ran.append(list(argv[1:])) or 0)
    monkeypatch.setattr(m, "full_check", lambda *a, **k: 0)
    monkeypatch.setattr(m, "full_missing_masters", lambda *a, **k: [])
    monkeypatch.setattr(m, "full_reset", lambda *a, **k: 0)
    monkeypatch.setattr(m, "multipatch_aside", lambda *a, **k: 0)
    monkeypatch.setattr(m.sys.stdin, "isatty", lambda: False, raising=False)
    assert m.run_full(args) == 0
    assert ran == want
    assert [w for w, _e in first][-1] == "sort again (after the fixes)" and second[-1][1][:2] == ["--fix", "--multipatch"]


def play_scaffold(tmp_path, monkeypatch, failed):
    data = tmp_path / "Data Files"
    data.mkdir()
    (tmp_path / "Morrowind.exe").write_bytes(b"")
    monkeypatch.setattr(m, "read_load_order", lambda args: [])
    monkeypatch.setattr(m, "default_ini", lambda args: str(tmp_path / "none.ini"))
    monkeypatch.setattr(m.MP, "deploy_lua_tools", lambda dd: {"copied": [], "updated": [], "retired": [], "newer": []})
    monkeypatch.setattr(m.MP, "lua_prune_report", lambda dep: [])
    monkeypatch.setattr(m.MH, "verify", lambda *a, **k: {})
    monkeypatch.setattr(m.MH, "report", lambda *a: [(True, "HASH CHECK FAILED - NOT starting the game")])
    monkeypatch.setattr(m.MH, "failed", lambda res: failed)
    monkeypatch.setattr(m.subprocess, "run", lambda *a, **k: types.SimpleNamespace(stdout="steam.exe"))
    monkeypatch.setattr(m.subprocess, "Popen", lambda cmd, **kw: types.SimpleNamespace(pid=42))
    return types.SimpleNamespace(data_dir=str(data), exe="Morrowind.exe", play_anyway=False, play_force=False,
                                 steam_appid="22320", capture_logs=False)


def test_a_play_refusal_starts_with_a_machine_readable_line(tmp_path, monkeypatch, capsys):
    args = play_scaffold(tmp_path, monkeypatch, failed=True)
    assert m.launch_game(args) == m.MH.REFUSED == 4
    err = capsys.readouterr().err.splitlines()
    assert err[0] == "PLAY_REFUSED 4 hash_check" and "HASH CHECK FAILED" in err[1]
    args.play_force = True                                        # started regardless: no refusal line
    assert m.launch_game(args) == 0 and "PLAY_REFUSED" not in capsys.readouterr().err


def test_every_refusal_code_has_a_key(capsys):
    assert m.PLAY_REFUSED_KEYS == {3: "masters", 4: "hash_check", 5: "plugins_changed", 6: "sort_needed"}
    for code in range(3, 7):
        m.play_refused(code)
    assert capsys.readouterr().err.splitlines() == ["PLAY_REFUSED 3 masters", "PLAY_REFUSED 4 hash_check",
                                                    "PLAY_REFUSED 5 plugins_changed", "PLAY_REFUSED 6 sort_needed"]


def test_changed_plugins_refusal_line_comes_first_with_nobody_to_ask(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(m.MH, "WROTE", [])
    monkeypatch.setattr(m.MH, "plugins_changed", lambda data_dir, order: (["new.esp"], [], []))
    monkeypatch.setattr(m.sys, "stdin", types.SimpleNamespace(isatty=lambda: False))
    args = types.SimpleNamespace(data_dir=str(tmp_path), play_anyway=False)
    assert m.check_plugins_for_play(args, ["new.esp"]) == 5
    err = capsys.readouterr().err.splitlines()
    assert err[0] == "PLAY_REFUSED 5 plugins_changed" and err[1].startswith("=")
    assert any("NOT starting the game" in ln for ln in err)


def test_masters_refusal_line_comes_first(tmp_path, monkeypatch, capsys):
    args = play_scaffold(tmp_path, monkeypatch, failed=False)
    monkeypatch.setattr(m, "read_load_order", lambda a: ["Mod.esp"])
    monkeypatch.setattr(m, "index_dir", lambda d: {"mod.esp": "Mod.esp"})
    monkeypatch.setattr(m, "check_masters_for_play", lambda a, order: ["Mod.esp: master Gone.esm not in Data Files"])
    assert m.launch_game(args) == 3
    err = capsys.readouterr().err.splitlines()
    assert err[0] == "PLAY_REFUSED 3 masters" and err[1].startswith("--play: NOT starting the game")
