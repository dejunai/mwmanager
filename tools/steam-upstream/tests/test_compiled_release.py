"""Unit tests for compiled 0.101-beta EXE architecture:
- conflict_tools_cli.py unified routing
- CONFLICT_TOOLS_GUI=1 [[GUI_PROMPT]] input hook and isatty handling
- frozen-mode TOOL_DIR, subprocess dispatch, and source-reading fallbacks
- --sort --remove-unused-masters early-return fix
- two-zip release.py packaging
"""
import builtins
import io
import os
import sys
import types
import zipfile

import pytest

import conflict_tools_cli as CLI
import mwdialog_cellmods as CM
import mwdialog_check as CHECK
import mwdialog_console as MC
import mwdialog_logcapture as LC
import mwdialog_pathgrid as PG
import mwdialog_paths as MP
import mwdialog_scriptfix as SF
import mwdialog_text as MT
import mwdialog_version as MV
import release
import vortex_tidy as TIDY


# --------------------------------------------------------------------------- CLI routing

def test_cli_dispatch_routes_subcommands_and_bare_switches():
    assert CLI.dispatch(["--dry-run"]) == ("check", ["--dry-run"])
    assert CLI.dispatch([]) == ("check", [])
    assert CLI.dispatch(["check", "--full"]) == ("check", ["--full"])
    assert CLI.dispatch(["tidy", "--apply"]) == ("tidy", ["--apply"])
    assert CLI.dispatch(["TIDY", "--undo"]) == ("tidy", ["--undo"])
    assert CLI.dispatch(["luafix", "--json", "-"]) == ("luafix", ["--json", "-"])
    assert CLI.dispatch(["paths", "--deploy-lua"]) == ("paths", ["--deploy-lua"])
    assert CLI.dispatch(["logcapture", "--watch", "123"]) == ("logcapture", ["--watch", "123"])


def test_cli_help_prints_subcommands(capsys):
    assert CLI.main(["--help"]) == 0
    out = capsys.readouterr().out
    assert "tidy" in out and "luafix" in out and "paths" in out and "check" in out


def test_cli_dispatches_to_handler(monkeypatch):
    seen = []
    monkeypatch.setitem(CLI._DISPATCH, "tidy", lambda argv: (seen.append(("tidy", argv)), 0)[1])
    monkeypatch.setitem(CLI._DISPATCH, "check", lambda argv: (seen.append(("check", argv)), 0)[1])
    assert CLI.main(["tidy", "--lua-only"]) == 0
    assert CLI.main(["--dry-run"]) == 0
    assert seen == [("tidy", ["--lua-only"]), ("check", ["--dry-run"])]


# --------------------------------------------------------------------------- GUI prompt bridge & isatty

def test_gui_input_hook_single_multiline_and_eof(monkeypatch):
    monkeypatch.setenv("CONFLICT_TOOLS_GUI", "1")
    out = io.StringIO()
    monkeypatch.setattr(sys, "stdout", out)

    # Single-line prompt
    monkeypatch.setattr(sys, "stdin", io.StringIO("yes\n"))
    MC.install_input_hook(force=True)
    try:
        assert builtins.input("Apply changes? [y/N] ") == "yes"
        assert out.getvalue() == "[[GUI_PROMPT]] Apply changes? [y/N] \n"

        # Multi-line prompt
        out.truncate(0)
        out.seek(0)
        monkeypatch.setattr(sys, "stdin", io.StringIO("n\r\n"))
        assert builtins.input("\nLine one\nContinue? [y/N] ") == "n"
        assert out.getvalue() == "\nLine one\n[[GUI_PROMPT]] Continue? [y/N] \n"

        # EOF raises EOFError
        monkeypatch.setattr(sys, "stdin", io.StringIO(""))
        with pytest.raises(EOFError):
            builtins.input("Prompt? ")
    finally:
        MC.uninstall_input_hook()


def test_piped_non_gui_input_writes_plain_prompt(monkeypatch):
    monkeypatch.delenv("CONFLICT_TOOLS_GUI", raising=False)
    out = io.StringIO()
    monkeypatch.setattr(sys, "stdout", out)
    monkeypatch.setattr(sys, "stdin", io.StringIO("ok\n"))
    MC.install_input_hook(force=True)
    try:
        assert builtins.input("Plain? ") == "ok"
        assert out.getvalue() == "Plain? "
    finally:
        MC.uninstall_input_hook()


def test_gui_prompt_never_wrapped_by_text_writer():
    buf = io.StringIO()
    w = MT._WrapWriter(buf, width=40)
    long_prompt = "[[GUI_PROMPT]] " + ("word " * 25).strip() + "\n"
    w.write(long_prompt)
    w.flush()
    assert buf.getvalue() == long_prompt


def test_full_filter_stream_passes_gui_prompt_and_flushes_held():
    class FakeFilter:
        def __init__(self):
            self.buf = ["held question line\n"]
        def feed(self, line):
            return [line]
        def _flush(self):
            out = list(self.buf)
            self.buf = None
            return out
        def finish(self):
            return []

    raw = io.StringIO()
    fs = CHECK._FullConsoleFilterStream(raw)
    fs._filter = FakeFilter()
    fs.write("[[GUI_PROMPT]] Choose [y/N] \n")
    assert raw.getvalue() == "held question line\n[[GUI_PROMPT]] Choose [y/N] \n"


def test_gui_mode_sets_interactive_stdin_and_cell_conflicts(monkeypatch):
    non_tty = io.StringIO("y\n")
    monkeypatch.setattr(sys, "stdin", non_tty)
    monkeypatch.setattr(sys, "stdout", io.StringIO())
    monkeypatch.delenv("CONFLICT_TOOLS_GUI", raising=False)
    assert MC.stdin_interactive() is False
    args = types.SimpleNamespace(dry_run=False, no_interactive=False)
    assert CHECK.cell_conflicts_interactive(args) is False

    monkeypatch.setenv("CONFLICT_TOOLS_GUI", "1")
    assert MC.stdin_interactive() is True
    assert MC.console_interactive() == (True, "")
    assert CHECK.cell_conflicts_interactive(args) is True
    monkeypatch.setattr(builtins, "input", lambda p="": "Y")
    assert MC.ask("Confirm? ") == "y"


# --------------------------------------------------------------------------- Frozen-mode helpers & dispatch

def test_frozen_tool_dir_and_cli_executable(tmp_path, monkeypatch):
    fake_exe = tmp_path / "ConflictToolsGUI.exe"
    cli_exe = tmp_path / "conflict-tools.exe"
    fake_exe.write_bytes(b"")
    cli_exe.write_bytes(b"")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(fake_exe))
    assert MP.is_frozen() is True
    assert os.path.normcase(MP.tool_dir()) == os.path.normcase(str(tmp_path))
    assert os.path.normcase(MP.cli_executable()) == os.path.normcase(str(cli_exe))


def test_find_system_python_skips_windowsapps(monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(MP.shutil, "which", lambda n: None if n == "py" else (
        r"C:\Users\u\AppData\Local\Microsoft\WindowsApps\python3.exe" if n == "python3"
        else r"C:\Python314\python.exe"
    ))
    assert MP.find_system_python() == [r"C:\Python314\python.exe"]

    monkeypatch.setattr(MP.shutil, "which", lambda n: r"C:\Windows\py.exe" if n == "py" else None)
    assert MP.find_system_python() == [r"C:\Windows\py.exe", "-3"]

    monkeypatch.setattr(MP.shutil, "which", lambda n: None)
    assert MP.find_system_python() is None


def test_frozen_logcapture_uses_cli_exe(tmp_path, monkeypatch):
    cli_exe = tmp_path / "conflict-tools.exe"
    cli_exe.write_bytes(b"")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(cli_exe))
    seen = []
    monkeypatch.setattr(LC.subprocess, "Popen", lambda cmd, **kw: seen.append((cmd, kw)))
    LC.start_watcher(str(tmp_path), 4321, "Morrowind.exe", out=str(tmp_path / "out"))
    assert len(seen) == 1
    assert seen[0][0][:4] == [str(cli_exe), "logcapture", "--watch", "4321"]


def test_frozen_undo_all_calls_cli_tidy(tmp_path, monkeypatch):
    cli_exe = tmp_path / "conflict-tools.exe"
    cli_exe.write_bytes(b"")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(cli_exe))
    calls = []
    counts = iter([1, 0, 0])
    monkeypatch.setattr(CHECK, "tidy_applies", lambda _gd: next(counts))
    monkeypatch.setattr(
        CHECK.subprocess, "run",
        lambda cmd, cwd=None: (calls.append((cmd, cwd)), types.SimpleNamespace(returncode=0))[1]
    )
    args = types.SimpleNamespace(data_dir=str(tmp_path / "Data Files"), dry_run=False)
    label, rc = CHECK.undo_tidy(args)
    assert label == "vortex_tidy --undo" and rc == 0
    assert calls == [([str(cli_exe), "tidy", "--undo"], str(tmp_path))]


def test_frozen_vortex_tidy_omw2mwse_and_source_fallbacks(tmp_path, monkeypatch):
    cli_exe = tmp_path / "conflict-tools.exe"
    cli_exe.write_bytes(b"x" * 16)
    py_script = tmp_path / "omw2mwse.py"
    py_script.write_text("#!/usr/bin/env python3\n", encoding="utf-8")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(cli_exe))

    monkeypatch.setattr(MP, "find_system_python", lambda: [r"C:\Windows\py.exe", "-3"])
    assert TIDY._converter_cmd(str(py_script)) == [r"C:\Windows\py.exe", "-3", str(py_script)]

    monkeypatch.setattr(MP, "find_system_python", lambda: None)
    assert TIDY._converter_cmd(str(py_script)) is None

    stamp = TIDY.tools_stamp()
    assert stamp.startswith(f"vortex_tidy {MV.__version__}, code ")
    assert len(stamp.rsplit(" ", 1)[-1]) == 12

    m, ah = TIDY._tool_modules()
    assert m is not None and ah is not None


def test_frozen_scriptfix_cellmods_pathgrid_fallbacks(tmp_path, monkeypatch):
    cli_exe = tmp_path / "conflict-tools.exe"
    cli_exe.write_bytes(b"abc")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(cli_exe))

    monkeypatch.setattr(SF, "__file__", str(tmp_path / "nonexistent_scriptfix.py"))
    d = SF._code_digest()
    assert len(d) == 12 and d == MP.code_stamp("mwdialog_scriptfix")

    monkeypatch.setattr(CM.inspect, "getsource", lambda _o: (_ for _ in ()).throw(OSError("no source")))
    pv = CM._parser_version()
    assert len(pv) == 40
    assert pv != __import__("hashlib").sha1(b"unknown").hexdigest()

    monkeypatch.setattr(PG.inspect, "getsource", lambda _o: (_ for _ in ()).throw(OSError("no source")))
    src = PG._source(PG._code_version)
    assert "_code_version@" in src and MP.code_stamp("mwdialog_pathgrid") in src


# --------------------------------------------------------------------------- --sort --remove-unused-masters fix

def test_sort_with_remove_unused_masters_does_not_return_early(tmp_path, monkeypatch):
    game = tmp_path / "Morrowind"
    df = game / "Data Files"
    df.mkdir(parents=True)
    (game / "Morrowind.ini").write_text("[Game Files]\nGameFile0=Base.esm\n", encoding="utf-8")
    esm = df / "Base.esm"
    import struct
    import mwdialog_tes3 as T
    body = T.pack_sub("HEDR", struct.pack("<fI32s256sI", 1.3, 1, b"", b"", 0))
    esm.write_bytes(struct.pack("<4sIII", b"TES3", len(body), 0, 0) + body)

    called = []
    monkeypatch.setattr(CHECK, "run_sort", lambda args, plugins: called.append("sort"))
    monkeypatch.setattr(CHECK, "run_remove_unused_masters", lambda args, plugins, only=None: (called.append("unused"), {})[1])
    monkeypatch.setattr(CHECK, "scan", lambda args, plugins, bsas, data_dirs, report: CHECK.World(report))

    rc = CHECK.main([
        str(df), "--sort", "--remove-unused-masters", "--no-follow-fix",
        "--no-vortex", "--no-archive-lookup", "--no-sounds", "--dry-run",
    ])
    assert rc == 0
    assert "sort" in called
    assert "unused" in called


# --------------------------------------------------------------------------- Two-zip release.py

def test_release_check_accepts_compiled_exe_zip_and_rejects_gui_tests(tmp_path):
    good = tmp_path / "compiled.zip"
    with zipfile.ZipFile(good, "w") as zf:
        zf.writestr("conflict-tools/conflict-tools.exe", b"")
        zf.writestr("conflict-tools/ConflictToolsGUI.exe", b"")
        zf.writestr("conflict-tools/_internal/python314.dll", b"")
        zf.writestr("Release Notes v0.101 Beta.md", b"# notes\n")
    assert release.zip_problems(str(good)) == []

    bad = tmp_path / "bad_tests.zip"
    with zipfile.ZipFile(bad, "w") as zf:
        zf.writestr("conflict-tools/mwdialog_check.py", b"")
        zf.writestr("conflict-tools/gui/tests/test_conflict_tools_gui.py", b"")
        zf.writestr("Release Notes v0.101 Beta.md", b"# notes\n")
    probs = release.zip_problems(str(bad))
    assert any("tests/ should not be in the zip" in p for p in probs)


def test_release_both_builds_compiled_and_scripts_zips(tmp_path, monkeypatch):
    ver = "v" + MV.__version__
    notes_name = release.release_notes_name(ver)
    dist_dir = tmp_path / "dist"
    dist_dir.mkdir()
    (dist_dir / notes_name).write_bytes(b"# notes\n")

    exe_dir = tmp_path / "fake_exe"
    (exe_dir / "_internal").mkdir(parents=True)
    (exe_dir / "conflict-tools.exe").write_bytes(b"CLI")
    (exe_dir / "ConflictToolsGUI.exe").write_bytes(b"GUI")
    (exe_dir / "_internal" / "base_library.zip").write_bytes(b"LIB")

    monkeypatch.setattr(release, "DIST", str(dist_dir))
    assert release.main(["--both", "--exe-dir", str(exe_dir), ver]) == 0

    exe_zip = dist_dir / f"conflict-tools-{ver}.zip"
    scripts_zip = dist_dir / f"conflict-tools-{ver}-scripts.zip"
    assert exe_zip.is_file() and scripts_zip.is_file()

    with zipfile.ZipFile(exe_zip) as zf:
        names = [n.replace("\\", "/") for n in zf.namelist()]
        assert "conflict-tools/conflict-tools.exe" in names
        assert "conflict-tools/ConflictToolsGUI.exe" in names
        assert "conflict-tools/_internal/base_library.zip" in names
        assert not any(n.endswith(".py") for n in names)
        assert not any(n.endswith(".bat") for n in names)
        assert not any(n.startswith("conflict-tools/gui/") for n in names)

    with zipfile.ZipFile(scripts_zip) as zf:
        names = [n.replace("\\", "/") for n in zf.namelist()]
        assert "conflict-tools/mwdialog_check.py" in names
        assert "conflict-tools/gui/conflict_tools_gui.py" in names
        assert not any("gui/tests/" in n for n in names)
