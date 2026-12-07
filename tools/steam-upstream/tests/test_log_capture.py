"""--play --capture-logs: what a capture copies, when it is marked -crash, and that pruning only removes its own folders."""
import os
import types

import pytest

from conftest import _load, m

LC = _load("mwdialog_logcapture")


@pytest.fixture
def game(tmp_path, monkeypatch):
    monkeypatch.setattr(LC, "app_error_events", lambda process, since: [])
    monkeypatch.setattr(LC, "scrub_paths", lambda game, staging=(), downloads=(): (list(staging), list(downloads)))
    g = tmp_path / "Morrowind"
    (g / "Data Files" / "MWSE" / "logs").mkdir(parents=True)
    for n in ("MWSE.log", "Warnings.txt", "mgeXE.log", "mgeHost64.log", "dxvk_d3d9.log", "MSOC.log", "Morrowind.ini"):
        (g / n).write_text(n)
    (g / "Data Files" / "MWSE" / "logs" / "mwsuite.log").write_text("suite")
    (g / "MWSE_MiniDump.dmp").write_bytes(b"dump")
    (g / "Morrowind.exe.1234.dmp").write_bytes(b"dump")
    (g / "Readme.txt").write_text("not a log")
    return g, tmp_path / "captures"


def test_a_capture_copies_only_the_logs(game):
    g, out = game
    dest = LC.capture(str(g), str(out), exit_code=0)
    names = sorted(os.listdir(dest))
    assert names == sorted(["MWSE.log", "Warnings.txt", "mgeXE.log", "mgeHost64.log", "dxvk_d3d9.log", "MSOC.log",
                            "Morrowind.ini", "logs", "capture.txt"])
    assert os.listdir(os.path.join(dest, "logs")) == ["mwsuite.log"]
    assert not dest.endswith("-crash") and "crash:        no" in open(os.path.join(dest, "capture.txt")).read()
    assert (g / "MWSE.log").read_text() == "MWSE.log"                # originals untouched


def test_a_capture_is_marked_crash_by_exit_code_or_mwse_log(game):
    g, out = game
    assert LC.capture(str(g), str(out), exit_code=0xC0000005).endswith("-crash")
    assert not LC.capture(str(g), str(out), exit_code=0).endswith("-crash")
    (g / "MWSE.log").write_text("...\nMorrowind has crashed! To help improve game stability...\n")
    dest = LC.capture(str(g), str(out), exit_code=0)
    assert dest.endswith("-crash") and "MWSE.log says" in open(os.path.join(dest, "capture.txt")).read()


def test_application_error_events_mark_a_crash_and_are_saved(game, monkeypatch):
    g, out = game
    monkeypatch.setattr(LC, "app_error_events", lambda process, since: ["Source: Application Error\nMorrowind.exe"])
    dest = LC.capture(str(g), str(out), exit_code=0, started=1.0)
    assert dest.endswith("-crash") and os.path.isfile(os.path.join(dest, "windows-events.txt"))


def test_every_captured_file_is_scrubbed_of_personal_data(game, monkeypatch):
    g, out = game
    profile, user, pc, sid = r"C:\Users\Zorblax", "Zorblax", "ZORB-PC7", "S-1-5-21-1111111111-2222222222-333333333-1000"
    gp = str(g)
    event = ("Source: Application Error\nUser: " + sid + "\nComputer: " + pc + "\n"
             "Faulting application path: " + gp + "\\Morrowind.exe\n"
             "Faulting module path: C:\\WINDOWS\\System32\\ntdll.dll\n"
             "Report: " + profile.replace("\\", "/") + "/AppData/Local/CrashDumps\n")
    monkeypatch.setattr(LC, "app_error_events", lambda process, since: [event])
    (g / "MWSE.log").write_text(f"Loading {gp}\\Data Files\\MWSE\\mods\\x.lua\nuser {user} on {pc.lower()}\n")
    (g / "Data Files" / "MWSE" / "logs" / "mwsuite.log").write_text(f"saved to {profile}\\Documents\\x\n")
    (g / "Morrowind.ini").write_text(f"[General]\nPath={gp.upper()}\n")
    (g / "MSOC.log").write_bytes("a\0b".encode("utf-16"))                 # can't be scrubbed: left out
    dest = LC.capture(gp, str(out), exit_code=0, started=1.0, who=([profile], [user], [pc]))
    texts = {}
    for root, _d, files in os.walk(dest):
        for n in files:
            texts[n] = open(os.path.join(root, n), encoding="utf-8").read()
    everything = "\n".join(texts.values()).lower()
    for secret in (profile, user, pc, sid, gp, "zorblax"):
        assert secret.lower() not in everything, secret
    assert "MSOC.log" not in texts and "MSOC.log" in texts["capture.txt"]
    ev = texts["windows-events.txt"]
    assert "<SID>" in ev and "<COMPUTERNAME>" in ev and "<MORROWIND>\\Morrowind.exe" in ev
    assert "C:\\WINDOWS\\System32\\ntdll.dll" in ev and "<USERPROFILE>/AppData/Local" in ev
    assert "<MORROWIND>\\Data Files\\MWSE\\mods\\x.lua" in texts["MWSE.log"]


def test_pruning_keeps_the_newest_and_deletes_only_its_own_folders(tmp_path):
    out = tmp_path / "captures"
    mine = ["20261101-100000", "20261102-100000-crash", "20261103-100000-2", "20261104-100000"]
    for d in mine:
        (out / d).mkdir(parents=True)
    for other in ("my notes", "20261101-100000-keep", "2026"):
        (out / other).mkdir()
    (out / "20261100-000000").write_text("a file, not a capture folder")
    (out / "watcher.log").write_text("log")
    assert LC.prune(str(out), keep=2) == mine[:2]
    assert sorted(os.listdir(out)) == sorted(mine[2:] + ["my notes", "20261101-100000-keep", "2026",
                                                         "20261100-000000", "watcher.log"])


def test_capture_keeps_twenty(game):
    g, out = game
    for i in range(22):
        (out / f"20260101-0000{i:02d}").mkdir(parents=True)
    LC.capture(str(g), str(out), exit_code=0)
    assert len(os.listdir(out)) == LC.KEEP and "20260101-000000" not in os.listdir(out)


@pytest.mark.skipif(os.name != "nt", reason="waits on a Windows process")
def test_the_watcher_captures_when_the_game_is_already_gone(game):
    g, out = game
    assert LC.main(["--watch", "999999", "--game-dir", str(g), "--out", str(out)]) == 0
    caps = [d for d in os.listdir(out) if LC.STAMP_RE.match(d)]
    assert len(caps) == 1 and "exited" in (out / "watcher.log").read_text()


def test_play_starts_the_watcher_after_the_game_and_only_when_asked(tmp_path, monkeypatch, capsys):
    data = tmp_path / "Data Files"
    data.mkdir()
    (tmp_path / "Morrowind.exe").write_bytes(b"")
    order = []
    monkeypatch.setattr(m, "read_load_order", lambda args: [])
    monkeypatch.setattr(m, "default_ini", lambda args: str(tmp_path / "none.ini"))
    monkeypatch.setattr(m.MP, "deploy_lua_tools", lambda dd: {"copied": [], "updated": [], "retired": [], "newer": []})
    monkeypatch.setattr(m.MP, "lua_prune_report", lambda dep: [])
    monkeypatch.setattr(m.MH, "verify", lambda *a, **k: {})
    monkeypatch.setattr(m.MH, "report", lambda *a: [])
    monkeypatch.setattr(m.MH, "failed", lambda res: False)
    monkeypatch.setattr(m.subprocess, "run", lambda *a, **k: types.SimpleNamespace(stdout="steam.exe"))
    monkeypatch.setattr(m.subprocess, "Popen", lambda cmd, **kw: order.append("game") or types.SimpleNamespace(pid=42))
    kws = []
    monkeypatch.setattr(m.LC, "start_watcher",
                        lambda game, pid, exe, **kw: order.append(("watch", pid, exe)) or kws.append(kw) or "OUT")
    args = types.SimpleNamespace(data_dir=str(data), exe="Morrowind.exe", play_anyway=False, play_force=False,
                                 steam_appid="22320", capture_logs=False)
    assert m.launch_game(args) == 0 and order == ["game"]
    args.capture_logs = True
    args.vortex_dir, args.vortex_downloads = "S:\\staging", None
    assert m.launch_game(args) == 0 and order[1:] == ["game", ("watch", 42, "Morrowind.exe")]
    # the game's start time (taken just before the Popen) and the Vortex folders --play knows of go to the watcher
    assert len(kws) == 1 and abs(kws[0].pop("started") - m.time.time()) < 60
    assert kws == [{"staging": ["S:\\staging"], "downloads": [None]}]
    assert "logs will be saved" in capsys.readouterr().out


def test_capture_logs_without_play_does_not_start_the_game(tmp_path, monkeypatch, capsys):
    data = tmp_path / "Data Files"
    data.mkdir()
    launched = []
    monkeypatch.setattr(m, "truncated_game_files", lambda args: None)
    monkeypatch.setattr(m, "split_exact_groups", lambda args: [])
    monkeypatch.setattr(m, "launch_game", lambda args: launched.append(True) or 0)
    args = m.parse_check_argv([str(data), "--capture-logs"])
    assert args.capture_logs and not args.play
    rc = m.main([str(data), "--capture-logs", "--no-vortex", "--no-sounds", "--no-master-guard", "--no-interactive"])
    assert not launched
    assert rc in (0, 1, 2)
    assert "--capture-logs: ignored: it is only used with --play" in capsys.readouterr().err


def run_full_steps(tmp_path, monkeypatch, **kw):
    from test_full_redundant import full_args
    steps = []

    def fake(argv):
        steps.append(list(argv[1:]))
        return 0

    monkeypatch.setattr(m, "main", fake)
    monkeypatch.setattr(m, "full_check", lambda *a, **k: 0)
    monkeypatch.setattr(m, "full_missing_masters", lambda *a, **k: [])
    monkeypatch.setattr(m, "full_reset", lambda *a, **k: 0)
    monkeypatch.setattr(m, "multipatch_aside", lambda *a, **k: 0)
    monkeypatch.setattr(m.sys.stdin, "isatty", lambda: False, raising=False)
    (tmp_path / "Data Files").mkdir()
    rc = m.run_full(full_args(tmp_path, no_redundant=True, no_interactive=True, fresh_answers=True,
                              capture_logs=True, play_anyway=False, play_force=False, **kw))
    assert rc == 0
    return steps


def test_full_play_passes_capture_logs_only_to_the_game_start(tmp_path, monkeypatch, capsys):
    steps = run_full_steps(tmp_path, monkeypatch, play=True)
    plays = [a for a in steps if a and a[0] == "--play"]
    assert plays == [["--play", "--capture-logs"]]                 # the explicit --play carries it
    assert all("--capture-logs" not in a for a in steps if a[0] != "--play")    # never one of --full's steps
    assert "--capture-logs" not in m.INCLUDES["--full"]
    assert "does not capture logs" not in capsys.readouterr().err


def test_full_without_play_says_it_does_not_capture(tmp_path, monkeypatch, capsys):
    steps = run_full_steps(tmp_path, monkeypatch, play=False)
    assert all("--capture-logs" not in a for a in steps) and not any(a[0] == "--play" for a in steps)
    assert "--full on its own does not capture logs" in capsys.readouterr().err


def test_captured_logs_scrub_the_staging_and_downloads_folders(game):
    g, out = game
    staging, downloads = r"D:\Vortex\morrowind\mods", r"E:\Downloads\morrowind"
    (g / "MWSE.log").write_text(f"Loaded {staging}\\Some Mod\\x.esp\nfrom {downloads.lower()}\\a.7z\n")
    dest = LC.capture(str(g), str(out), exit_code=0, staging=[staging], downloads=[downloads])
    text = open(os.path.join(dest, "MWSE.log"), encoding="utf-8").read()
    assert "Vortex" not in text and "Downloads" not in text.replace("<DOWNLOADS>", "")
    assert "<STAGING>\\Some Mod\\x.esp" in text and "<DOWNLOADS>\\a.7z" in text
    assert "Vortex staging and downloads" in open(os.path.join(dest, "capture.txt"), encoding="utf-8").read()


def test_scrub_paths_finds_what_pack_report_finds(tmp_path, monkeypatch):
    g = tmp_path / "Morrowind"
    st1, st2, dl = tmp_path / "staging1", tmp_path / "staging2", tmp_path / "downloads"
    for d in (g, st1, st2, dl):
        d.mkdir()
    (g / LC.JOURNAL_NAME).write_text('{"run": 1, "staging": "%s"}\nnot json\n{"op": "move"}\n'
                                     % str(st2).replace("\\", "\\\\"), encoding="utf-8")
    monkeypatch.setattr(LC.MP, "resolve_staging", lambda required=False: str(st1))
    monkeypatch.setattr(LC.MP, "resolve_downloads", lambda required=False: str(dl))
    assert LC.scrub_paths(str(g), [str(st1)], [None]) == ([str(st1), str(st2)], [str(dl)])

    def gone(required=False):
        raise LC.MP.VortexPathError("no Vortex")
    monkeypatch.setattr(LC.MP, "resolve_staging", gone)
    monkeypatch.setattr(LC.MP, "resolve_downloads", gone)
    (g / LC.JOURNAL_NAME).unlink()
    assert LC.scrub_paths(str(g)) == ([], [])


def test_a_quick_first_exits_mwse_log_is_kept_when_a_relaunch_rewrote_it(game):
    g, out = game
    first = [("MWSE.log", b"first run\nMorrowind has crashed! oops\n")]
    (g / "MWSE.log").write_text("second run\n")
    dest = LC.capture(str(g), str(out), exit_code=0, earlier=first)
    assert open(os.path.join(dest, LC.FIRST_EXIT_DIR, "MWSE.log"), encoding="utf-8").read().startswith("first run")
    assert open(os.path.join(dest, "MWSE.log"), encoding="utf-8").read() == "second run\n"
    info = open(os.path.join(dest, "capture.txt"), encoding="utf-8").read()
    assert "first-exit" in info and dest.endswith("-crash") and "first exit's MWSE.log" in info
    # the same log (nothing rewrote it): no second copy
    (g / "MWSE.log").write_bytes(first[0][1])
    dest = LC.capture(str(g), str(out), exit_code=0, earlier=first)
    assert not os.path.exists(os.path.join(dest, LC.FIRST_EXIT_DIR))
    assert LC.snapshot_logs(str(g)) == first


def test_the_watcher_passes_the_start_time_and_folders(monkeypatch, tmp_path):
    got = []
    monkeypatch.setattr(LC, "watch", lambda *a: got.append(a))
    assert LC.main(["--watch", "7", "--game-dir", str(tmp_path), "--out", str(tmp_path / "o"), "--started", "123.5",
                    "--staging", "S1", "--staging", "S2", "--downloads", "D"]) == 0
    assert got == [(7, str(tmp_path), "Morrowind.exe", str(tmp_path / "o"), 123.5, ["S1", "S2"], ["D"])]
    cmds = []
    monkeypatch.setattr(LC.subprocess, "Popen", lambda cmd, **kw: cmds.append(cmd))
    LC.start_watcher("G", 9, out="O", started=10.25, staging=[None, "S"], downloads=[None])
    cmd = cmds[0]
    assert cmd[cmd.index("--started") + 1] == "10.25" and cmd[cmd.index("--staging") + 1] == "S"
    assert cmd.count("--staging") == 1 and "--downloads" not in cmd


def test_pruning_orders_numbered_captures_by_number(tmp_path):
    out = tmp_path / "captures"
    names = ["20261101-100000", "20261101-100000-2", "20261101-100000-10-crash", "20261101-100000-3"]
    for d in names:
        (out / d).mkdir(parents=True)
    assert LC.prune(str(out), keep=1) == ["20261101-100000", "20261101-100000-2", "20261101-100000-3"]
    assert os.listdir(out) == ["20261101-100000-10-crash"]


def test_watcher_log_is_cut_back_to_its_newest_lines(tmp_path):
    out = tmp_path / "captures"
    out.mkdir()
    log = out / "watcher.log"
    log.write_bytes(b"".join(b"old line %06d\n" % i for i in range(40000)))
    assert log.stat().st_size > LC.WATCHER_LOG_MAX
    LC.log_line(str(out), "newest")
    data = log.read_bytes()
    assert len(data) <= LC.WATCHER_LOG_MAX // 2 + 200
    assert data.startswith(b"old line ") and b"old line 039999\n" in data and data.rstrip().endswith(b"newest")
    assert not LC.prune_watcher_log(str(log))                    # small again: left alone
