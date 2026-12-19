"""Security regressions for vortex_tidy.py:
- F-020/F-021: a .cmd/.bat omw2mwse launcher must not get cmd.exe metacharacters as arguments.
- F-038: max_path_too_long.txt writes replace the file (breaking hard links) and use the staged write guard.
- F-039: apply and undo refuse moves through directory symlinks/junctions that leave the staging folder."""
import json
import os
import sys

import pytest

from conftest import vt


def _dir_link(target, link):
    """Make a directory symbolic link (or a junction on Windows); skip when the OS refuses."""
    try:
        os.symlink(str(target), str(link), target_is_directory=True)
        return
    except (OSError, NotImplementedError):
        pass
    if os.name == "nt":
        try:
            import _winapi
            _winapi.CreateJunction(str(target), str(link))
            return
        except (OSError, ImportError, AttributeError):
            pass
    pytest.skip("no directory symlinks or junctions here")


# ------------------------------------------------------------------ F-020/F-021 batch launchers

def test_batch_arguments_with_shell_characters_are_refused(tmp_path):
    cmd = ["C:/tools/omw2mwse.cmd"]
    plain = ["--staged-root", str(tmp_path / "GoodMod-1-0"), "--title", "A Plain Mod"]
    assert vt._batch_arg_problem(cmd, cmd + plain) is None
    for bad in ("Bad&Mod", "Bad|Mod", "Bad>Mod", "Bad^Mod", "Bad%Mod", "Bad!Mod", 'Bad"Mod', "Bad\nMod"):
        prob = vt._batch_arg_problem(cmd, cmd + ["--staged-root", str(tmp_path / bad)])
        assert prob and "command-shell character" in prob, bad
    assert vt._batch_arg_problem(["C:/tools/omw2mwse.exe"], ["C:/tools/omw2mwse.exe", "Bad&Mod"]) is None
    assert vt._batch_arg_problem([sys.executable, "omw2mwse.py"], [sys.executable, "omw2mwse.py", "Bad&Mod"]) is None


def test_run_converter_refuses_a_batch_launcher_with_unsafe_arguments(tmp_path, monkeypatch):
    mod = tmp_path / "Bad&Mod-1-0"
    mod.mkdir()
    monkeypatch.setitem(vt.CONVERTER, "cmd", ["C:/tools/omw2mwse.cmd"])
    monkeypatch.setitem(vt.CONVERTER, "env", None)

    def boom(*a, **k):
        pytest.fail("the batch converter was run with unsafe arguments")

    monkeypatch.setattr(vt.subprocess, "run", boom)
    code, data, err = vt.run_converter(str(mod), "normal", dry_run=True)
    assert code is None and data is None
    assert "command-shell character" in err and "'&'" in err


def test_run_converter_still_runs_a_batch_launcher_with_plain_arguments(tmp_path, monkeypatch):
    mod = tmp_path / "GoodMod-1-0"
    mod.mkdir()
    monkeypatch.setitem(vt.CONVERTER, "cmd", ["C:/tools/omw2mwse.cmd"])
    monkeypatch.setitem(vt.CONVERTER, "env", None)
    seen = []

    class P:
        returncode = 0
        stdout = b""
        stderr = b""

    monkeypatch.setattr(vt.subprocess, "run", lambda argv, **k: seen.append(list(argv)) or P())
    code, data, err = vt.run_converter(str(mod), "normal", dry_run=True)
    assert seen and seen[0][0] == "C:/tools/omw2mwse.cmd"
    assert code == 0 and data is None and err == ""


def test_converter_rollback_refuses_a_batch_launcher_with_unsafe_arguments(tmp_path, monkeypatch):
    mod = tmp_path / "Bad%Mod-1-0"
    mod.mkdir()
    monkeypatch.setattr(vt, "recovery_journals", lambda d: ["x/journal.json"])
    monkeypatch.setitem(vt.CONVERTER, "cmd", ["C:/tools/omw2mwse.cmd"])
    monkeypatch.setitem(vt.CONVERTER, "env", None)

    def boom(*a, **k):
        pytest.fail("the batch converter rollback was run with unsafe arguments")

    monkeypatch.setattr(vt.subprocess, "run", boom)
    ok, msg = vt.converter_rollback(str(mod))
    assert not ok and "command-shell character" in msg and "'%'" in msg


# ------------------------------------------------------------------ F-038 the list writer

def test_put_text_uses_the_staged_write_guard(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(vt.MS, "check_write", lambda p: seen.append(p))
    p = tmp_path / "max_path_too_long.txt"
    vt._put_text(str(p), "one\ntwo\n")
    assert seen and os.path.abspath(seen[0]) == os.path.abspath(str(p))
    assert p.read_bytes() == b"one\r\ntwo\r\n"


def test_put_text_replaces_the_entry_and_breaks_a_hard_link(tmp_path):
    outside = tmp_path / "live.txt"
    outside.write_bytes(b"live\r\n")
    lst = tmp_path / "staging" / "TD" / "max_path_too_long.txt"
    lst.parent.mkdir(parents=True)
    try:
        os.link(outside, lst)
    except OSError:
        pytest.skip("no hard links here")
    vt._put_text(str(lst), "one\ntwo\n")
    assert outside.read_bytes() == b"live\r\n"            # the other name keeps its bytes
    assert lst.read_bytes() == b"one\r\ntwo\r\n"
    assert lst.stat().st_nlink == 1                       # a new file at the list path


def test_put_text_does_not_write_through_a_symlink(tmp_path):
    outside = tmp_path / "live.txt"
    outside.write_bytes(b"live\r\n")
    lst = tmp_path / "max_path_too_long.txt"
    try:
        os.symlink(str(outside), str(lst))
    except (OSError, NotImplementedError):
        pytest.skip("no file symlinks here")
    vt._put_text(str(lst), "one\n")
    assert outside.read_bytes() == b"live\r\n"
    assert lst.read_bytes() == b"one\r\n" and not lst.is_symlink()


# ------------------------------------------------------------------ F-039 directory links in moves

def test_apply_refuses_a_move_through_a_directory_link(tmp_path, monkeypatch):
    staging = tmp_path / "staging"
    mod = staging / "Mod"
    mod.mkdir(parents=True)
    src = mod / "a.txt"
    src.write_bytes(b"data")
    outside = tmp_path / "outside"
    outside.mkdir()
    _dir_link(outside, mod / "Docs")
    dst = mod / "Docs" / "a.txt"
    monkeypatch.setattr(vt, "JOURNAL", str(tmp_path / "journal.jsonl"))
    failed = vt.apply([(str(src), str(dst), "moved")], str(staging))
    assert [(f[0], f[1]) for f in failed] == [(str(src), str(dst))]
    assert src.read_bytes() == b"data"
    assert not (outside / "a.txt").exists()


def test_apply_still_moves_ordinary_paths(tmp_path, monkeypatch):
    staging = tmp_path / "staging"
    mod = staging / "Mod"
    mod.mkdir(parents=True)
    src = mod / "a.txt"
    src.write_bytes(b"data")
    dst = mod / "Docs" / "a.txt"
    monkeypatch.setattr(vt, "JOURNAL", str(tmp_path / "journal.jsonl"))
    assert vt.apply([(str(src), str(dst), "moved")], str(staging)) == []
    assert dst.read_bytes() == b"data" and not src.exists()


def test_undo_refuses_to_restore_through_a_directory_link(tmp_path, monkeypatch):
    staging = tmp_path / "staging"
    mod = staging / "Mod"
    mod.mkdir(parents=True)
    target = mod / "Target"
    target.mkdir()
    moved = target / "a.txt"
    moved.write_bytes(b"data")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "a.txt").write_bytes(b"keep")
    _dir_link(outside, mod / "Docs")
    journal = tmp_path / "journal.jsonl"
    monkeypatch.setattr(vt, "JOURNAL", str(journal))
    monkeypatch.setattr(vt, "read_intent", lambda: None)
    head = {"run": "2026-01-01 00:00:00", "staging": str(staging)}
    op = {"src": str(mod / "Docs" / "a.txt"), "dst": str(moved)}
    journal.write_text(json.dumps(head) + "\n" + json.dumps(op) + "\n", encoding="utf-8")
    assert vt.undo() == 1
    assert (outside / "a.txt").read_bytes() == b"keep"    # the link target was not touched
    assert moved.read_bytes() == b"data" and moved.exists()
    left = [ln for ln in journal.read_text(encoding="utf-8").splitlines() if json.loads(ln).get("src") == op["src"]]
    assert left                                                 # the move stays in the journal for another try
