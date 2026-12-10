"""deploy.py ships exactly what deploy_manifest.txt names (git-tracked files only), never tests, .git/CI, dev
files, audits or backups; it saves the target in deploy.ini, backs up what it overwrites (SHA256SUMS.txt,
NEW_FILES.txt, a relative ROLLBACK.ps1), hash-checks, deploys any tracked file that differs from or is missing
in the target (a restored file included), and an
unknown switch does nothing. Temporary folders only. Python 3.9+."""
import importlib.util
import os
import re
import shutil
import subprocess

import pytest

from conftest import SRC

DEPLOY = os.path.join(SRC, "deploy.py")
pytestmark = pytest.mark.skipif(not os.path.isfile(DEPLOY) or shutil.which("git") is None,
                                reason="deploy.py is not vendored here (MWManager), or git is missing")
DEV = ("tests/", "diag/", ".git", ".github/", "deploy.py", "deploy.ini", "deploy_manifest.txt", "doc_scan.py", "sync.py",
       "tes3diff.py", "generated/", "dummy", "agents.md", "_backup/", "backups/", "docs/changes.md",
       "docs/dev/no-pack/")


def load():
    spec = importlib.util.spec_from_file_location("deploy_under_test", DEPLOY)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def is_dev(rel):
    low = rel.replace("\\", "/").lower()
    return low.startswith(DEV) or "/tests/" in low or "audit" in low.rsplit("/", 1)[-1] or "/.git" in low


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", "-c", "core.autocrlf=false",
                    *args], check=True, capture_output=True)


def put(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else data.encode())


@pytest.fixture
def proj(tmp_path):
    p = tmp_path / "project"
    p.mkdir()
    shutil.copyfile(DEPLOY, str(p / "deploy.py"))
    shutil.copyfile(os.path.join(SRC, "deploy_manifest.txt"), str(p / "deploy_manifest.txt"))
    for rel, data in {"vortex_tidy.py": "print(1)\n", "mwdialog_x.py": "x = 1\n", "tidy.bat": "@echo off\n",
                      "Play Morrowind.bat": "@echo off\n", "README.md": "# readme\n", "LICENSE": "mit\n", "docs/MORE_INFO.md": "more\n",
                      "docs/CHANGES.md": "c\n", "docs/dev/LUA_MOD_BUGS.md": "bugs\n", "LUA_EDIT_AUDIT.md": "audit\n", "AGENTS.md": "a\n", "sync.py": "s\n",
                      "docs/dev/OFF-LAYOUT.md": "off\n", "docs/dev/No-Pack/SEAMS_PLAN.md": "plan\n",
                      "tests/test_a.py": "def test(): pass\n",
                      "tests/fixtures/f.lua": "--\n", "diag/d.py": "d\n", ".gitignore": "deploy.ini\n",
                      ".github/workflows/ci.yml": "on: push\n",
                      "lua tools/MWSE/mods/mwsuite/mwguard/main.lua": "return 1\n",
                      "lua tools/MWSE/core/initialize.lua": "core\n",
                      "lua tools/mwsuite-metadata.toml": "[tools]\n",
                      "tools/luajit/luajit.exe": b"MZ", "tools/luajit/jit/.gitignore": "*\n"}.items():
        put(p / rel, data)
    put(p / "untracked.py", "not tracked\n")
    git(p, "init", "-q")
    git(p, "add", "-A", ".", ":!untracked.py")
    git(p, "commit", "-q", "-m", "init")
    dep = load()
    return p, dep, tmp_path


def run(dep, proj_dir, *argv):
    return dep.main(list(argv), project=str(proj_dir), ini=str(proj_dir / "deploy.ini"))


def tree(root):
    out = {}
    for base, _ds, fns in os.walk(str(root)):
        for fn in fns:
            p = os.path.join(base, fn)
            out[os.path.relpath(p, str(root)).replace(os.sep, "/")] = open(p, "rb").read()
    return out


def test_the_real_manifest_ships_no_test_or_dev_file():
    dep = load()
    files = dep.ship_list(dep.tracked_files(SRC), dep.read_manifest(os.path.join(SRC, "deploy_manifest.txt")))
    assert files, "the manifest ships nothing"
    bad = [r for r, d in files if is_dev(r) or is_dev(d)]
    assert bad == [], bad
    assert not any("/mwse/core/" in d.lower() for _r, d in files)
    dests = {d for _r, d in files}
    assert {"vortex_tidy.py", "mwdialog_check.py", "README.md", "LICENSE", "docs/MORE_INFO.md"} <= dests
    assert {"gui/conflict_tools_gui.py", "gui/Conflict Tools GUI.bat"} <= dests
    assert not any(d.lower().startswith("gui/tests/") for d in dests)
    assert "docs/CHANGES.md" not in dests and "docs/OFF-LAYOUT.md" not in dests and "docs/LUA-DEBUGGING.md" not in dests
    assert {"docs/dev/OFF-LAYOUT.md", "docs/dev/LUA-DEBUGGING.md", "docs/dev/LUA_MOD_BUGS.md"} <= dests
    assert not any(d.replace("\\", "/").lower().startswith("docs/dev/no-pack/") for d in dests)
    assert "vortex_tidy_blacklist.txt" not in dests
    assert "mwdialog_auto-merge.blacklist.txt" not in dests


def test_release_zip_excludes_the_untested_gui():
    # The checkbox GUI deploys with deploy.py but stays out of the player zip until tested.
    release = pytest.importorskip("release")
    dep = load()
    ship = dep.ship_list(dep.tracked_files(SRC), dep.read_manifest(os.path.join(SRC, "deploy_manifest.txt")))
    dests = {d for _r, d in ship}
    assert {"gui/conflict_tools_gui.py", "gui/Conflict Tools GUI.bat"} <= dests
    files = release.release_files(ship)
    assert files and "mwdialog_check.py" in files
    assert not any(f.replace("\\", "/").startswith("gui/") for f in files)
    assert "gui/**" in release.RELEASE_EXCLUDE
    assert "docs/dev/No-Pack/**" in release.RELEASE_EXCLUDE
    assert not any("docs/dev/No-Pack/" in f.replace("\\", "/") for f in files)
    assert not any(d.replace("\\", "/").lower().startswith("docs/dev/no-pack/") for d in dests)


def test_rules_in_the_manifest_cannot_ship_a_never_file(tmp_path):
    dep = load()
    rules = [("include", "**", None)]
    tracked = ["tests/test_x.py", "a/tests/b.py", ".gitignore", ".github/x.yml", "deploy.py", "sync.py",
               "CODEX_AUDIT-1.MD", "_backup/n.txt", "backups/b.zip", "docs/CHANGES.md",
               "docs/dev/No-Pack/SEAMS_PLAN.md", "mwdialog_x.py",
               "tes3diff.py", "dummy assets/mwdialog_dummy.nif", "generated/dummy/mwdialog_dummy.nif", "x/dummy/y.nif",
               "generated/mwdialog_play_hashes.json", "release.py", "dist/conflict-tools-v1.zip"]
    assert [d for _r, d in dep.ship_list(tracked, rules)] == ["mwdialog_x.py"]


def test_a_deploy_ships_the_manifest_set_and_nothing_dev(proj, capsys):
    p, dep, tmp = proj
    target, backups = tmp / "game" / "conflict-tools", tmp / "bk"
    assert run(dep, p, str(target), "--backups", str(backups)) == 0
    got = tree(target)
    assert set(got) == {"vortex_tidy.py", "mwdialog_x.py", "tidy.bat", "Play Morrowind.bat", "README.md", "LICENSE",
                        "docs/MORE_INFO.md", "docs/dev/LUA_MOD_BUGS.md", "docs/dev/OFF-LAYOUT.md",
                        "lua tools/MWSE/mods/mwsuite/mwguard/main.lua",
                        "lua tools/mwsuite-metadata.toml", "tools/luajit/luajit.exe"}
    assert not [r for r in got if is_dev(r)]                              # the deployed tree has no test/dev file
    assert got["README.md"] == b"# readme\n"
    assert "deploy.ini" in os.listdir(str(p))                             # saved for next time
    assert run(dep, p) == 0                                               # no argument: the saved target
    assert "Nothing to copy" in capsys.readouterr().out


def test_dry_run_and_unknown_switches_write_nothing(proj, capsys):
    p, dep, tmp = proj
    target = tmp / "t"
    assert run(dep, p, str(target), "--dry-run") == 0
    assert not target.exists() and not (p / "deploy.ini").exists()
    with pytest.raises(SystemExit) as e:
        run(dep, p, str(target), "--fast")
    assert e.value.code == 2
    assert not target.exists() and not (p / "deploy.ini").exists()
    with pytest.raises(SystemExit) as e:
        run(dep, p, "--help")
    assert e.value.code == 0 and "deploy_manifest.txt" in capsys.readouterr().out


def test_no_target_and_nothing_saved_stops_with_a_message(proj, capsys):
    p, dep, _tmp = proj
    assert run(dep, p) == 2
    assert "no target folder given" in capsys.readouterr().out


def test_a_new_target_replaces_the_saved_one(proj):
    p, dep, tmp = proj
    assert run(dep, p, str(tmp / "one"), "--backups", str(tmp / "bk")) == 0
    assert run(dep, p, str(tmp / "two")) == 0
    assert dep.read_ini(str(p / "deploy.ini"))["target"] == str(tmp / "two")
    assert dep.read_ini(str(p / "deploy.ini"))["backups"] == str(tmp / "bk")


def test_overwritten_files_are_backed_up_with_sums_and_a_relative_rollback(proj):
    p, dep, tmp = proj
    target, backups = tmp / "t", tmp / "bk"
    assert run(dep, p, str(target), "--backups", str(backups)) == 0
    (target / "vortex_tidy.py").write_text("old\n")
    put(p / "mwdialog_new.py", "n\n")
    git(p, "add", "mwdialog_new.py")
    assert run(dep, p) == 0
    (b,) = [x for x in sorted(os.listdir(str(backups))) if x.startswith("conflict-tools-deploy-")][-1:]
    b = backups / b
    sums = (b / "SHA256SUMS.txt").read_text().splitlines()
    assert len(sums) == 1 and sums[0].endswith("  t/vortex_tidy.py") and len(sums[0].split("  ")[0]) == 64
    assert (b / "t" / "vortex_tidy.py").read_text() == "old\n"
    assert (b / "NEW_FILES.txt").read_text().split() == ["mwdialog_new.py"]
    ps1 = (b / "ROLLBACK.ps1").read_text()
    assert "-split '  ', 2" in ps1 and str(tmp) not in ps1 and '"..' in ps1     # relative to the backup folder
    assert (target / "vortex_tidy.py").read_text() == "print(1)\n"


def test_a_file_the_project_renamed_away_is_retired_from_the_target(proj, capsys):
    """The old mwsoundfix helper stayed in the deployed lua tools after the rename, and --play kept putting it
    back into Data Files. A shipped file git no longer tracks is backed up, then removed; one changed in the
    target is kept."""
    p, dep, tmp = proj
    target, backups = tmp / "t", tmp / "bk"
    put(p / "mwdialog_edited.py", "e\n")
    git(p, "add", "mwdialog_edited.py")
    git(p, "commit", "-q", "-m", "edited")
    assert run(dep, p, str(target), "--backups", str(backups)) == 0
    old = "lua tools/MWSE/mods/mwsuite/mwguard/main.lua"
    git(p, "mv", "lua tools/MWSE/mods/mwsuite/mwguard", "lua tools/MWSE/mods/mwsuite/mwwatch")
    git(p, "rm", "-q", "mwdialog_edited.py")
    git(p, "commit", "-q", "-m", "rename")
    (target / "mwdialog_edited.py").write_text("changed in the target\n")
    capsys.readouterr()
    assert run(dep, p) == 0
    out = capsys.readouterr().out
    assert not (target / old).exists() and not (target / "lua tools/MWSE/mods/mwsuite/mwguard").exists()
    assert (target / "lua tools/MWSE/mods/mwsuite/mwwatch/main.lua").read_text() == "return 1\n"
    assert "WARNING: kept mwdialog_edited.py" in out and (target / "mwdialog_edited.py").exists()
    (b,) = [x for x in sorted(os.listdir(str(backups))) if x.startswith("conflict-tools-deploy-")][-1:]
    sums = (backups / b / "SHA256SUMS.txt").read_text()
    assert f"  t/{old}" in sums and (backups / b / "t" / old).read_text() == "return 1\n"     # ROLLBACK restores it


def test_a_case_only_rename_then_removal_is_retired_not_a_collision(proj, capsys):
    """A lowercase-to-caps rename, then a move out of the ship set, leaves two deleted names that would go
    to the same dest. That is one retire, not a copy collision."""
    p, dep, tmp = proj
    target, backups = tmp / "t", tmp / "bk"
    lower, upper = "docs/dev/lua_fingerprint.md", "docs/dev/LUA_FINGERPRINT.md"
    put(p / lower, "fp\n")
    git(p, "add", lower)
    git(p, "commit", "-q", "-m", "add fingerprint")
    assert run(dep, p, str(target), "--backups", str(backups)) == 0
    assert (target / lower).is_file() or (target / upper).is_file()
    # two-step mv so a case-only rename works on a case-insensitive filesystem
    git(p, "mv", lower, "docs/dev/lua_fingerprint_tmp.md")
    git(p, "mv", "docs/dev/lua_fingerprint_tmp.md", upper)
    git(p, "commit", "-q", "-m", "case rename")
    git(p, "mv", upper, "docs/dev/No-Pack/LUA_FINGERPRINT.md")
    git(p, "commit", "-q", "-m", "move to No-Pack")
    capsys.readouterr()
    assert run(dep, p, str(target), "--dry-run") == 0
    dry = capsys.readouterr()
    assert "two files would go to" not in dry.err and "two files would go to" not in dry.out
    assert "lua_fingerprint.md" in dry.out.lower()
    assert run(dep, p) == 0
    assert not (target / lower).exists() and not (target / upper).exists()
    (b,) = [x for x in sorted(os.listdir(str(backups))) if x.startswith("conflict-tools-deploy-")][-1:]
    sums = (backups / b / "SHA256SUMS.txt").read_text().lower()
    assert "lua_fingerprint.md" in sums


def test_two_current_files_to_the_same_dest_are_still_a_collision():
    """The retire fold must not weaken the check for files a deploy would actually copy."""
    dep = load()
    rules = [("include", "docs/one.md", "docs/same.md"), ("include", "docs/two.md", "docs/same.md")]
    with pytest.raises(dep.DeployError, match="two files would go to"):
        dep.ship_list(["docs/one.md", "docs/two.md"], rules)


def test_backups_inside_the_target_or_its_game_are_refused(proj, capsys):
    p, dep, tmp = proj
    game = tmp / "Morrowind"
    put(game / "Morrowind.exe", b"MZ")
    target = game / "conflict-tools"
    assert run(dep, p, str(target), "--backups", str(game / "bk")) == 1
    assert run(dep, p, str(target), "--backups", str(target / "bk")) == 1
    assert "inside the target or its game install" in capsys.readouterr().err
    assert not target.exists()


def test_a_changed_lua_tools_file_in_the_target_is_replaced(proj, capsys):
    p, dep, tmp = proj
    target = tmp / "t"
    backups = tmp / "bk"
    assert run(dep, p, str(target), "--backups", str(backups)) == 0
    lua = target / "lua tools" / "MWSE" / "mods" / "mwsuite" / "mwguard" / "main.lua"
    lua.write_text("return 2 -- edited in the target\n")
    later = os.path.getmtime(str(p / "lua tools" / "MWSE" / "mods" / "mwsuite" / "mwguard" / "main.lua")) + 100
    os.utime(str(lua), (later, later))
    (p / "vortex_tidy.py").write_text("print(2)\n")
    capsys.readouterr()
    assert run(dep, p) == 0
    out = capsys.readouterr().out
    assert "WARNING: kept lua tools/MWSE/mods/mwsuite/mwguard/main.lua" not in out
    assert lua.read_text() == "return 1\n"
    assert (target / "vortex_tidy.py").read_text() == "print(2)\n"        # the rest goes on
    (b,) = [x for x in sorted(os.listdir(str(backups))) if x.startswith("conflict-tools-deploy-")][-1:]
    rel = "lua tools/MWSE/mods/mwsuite/mwguard/main.lua"
    assert (backups / b / "t" / rel).read_text() == "return 2 -- edited in the target\n"


def test_an_older_committed_lua_tools_file_in_the_target_is_replaced(proj):
    p, dep, tmp = proj
    target = tmp / "t"
    assert run(dep, p, str(target), "--backups", str(tmp / "bk")) == 0
    src = p / "lua tools" / "MWSE" / "mods" / "mwsuite" / "mwguard" / "main.lua"
    src.write_text("return 3\n")
    git(p, "commit", "-q", "-am", "newer lua")
    dst = target / "lua tools" / "MWSE" / "mods" / "mwsuite" / "mwguard" / "main.lua"
    os.utime(str(dst), (os.path.getmtime(str(src)) + 100,) * 2)          # newer mtime, but a known older version
    assert run(dep, p) == 0
    assert dst.read_text() == "return 3\n"


def test_a_restored_lua_tools_file_is_deployed(proj):
    """An uncommitted restore of an earlier version used to be skipped: git still ranked the target's later
    committed copy as newer. It now deploys because the hashes differ, whatever the file dates."""
    p, dep, tmp = proj
    target = tmp / "t"
    src = p / "lua tools" / "MWSE" / "mods" / "mwsuite" / "mwguard" / "main.lua"
    assert run(dep, p, str(target), "--backups", str(tmp / "bk")) == 0
    src.write_text("return 2\n")
    git(p, "commit", "-q", "-am", "newer lua")
    assert run(dep, p) == 0
    dst = target / "lua tools" / "MWSE" / "mods" / "mwsuite" / "mwguard" / "main.lua"
    assert dst.read_text() == "return 2\n"
    src.write_text("return 1\n")                                    # uncommitted restore of the earlier content
    os.utime(str(dst), (os.path.getmtime(str(src)) + 100,) * 2)
    assert run(dep, p) == 0
    assert dst.read_text() == "return 1\n"

# Relative destinations of markdown links and images, ignoring fenced/inline code and URL schemes.
_INLINE = re.compile(
    r"""(?xs)
    !?\[(?:[^\]\\]|\\.)*]
    \(\s*
    (?:<(?P<angle>[^>\n]+)>|(?P<bare>[^\s)]+))
    (?:\s+(?:"[^"]*"|'[^']*'|\([^)]*\)))?
    \s*\)
    """
)


def _mask_code(text):
    """Blank out fenced and inline code so an example [text](path) is not treated as a link."""
    out, fence = [], None
    for line in text.splitlines(True):
        if fence:
            out.append("\n" if line.endswith("\n") else "")
            if line.lstrip().startswith(fence):
                fence = None
            continue
        m = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if m:
            fence = m.group(1)[0] * len(m.group(1))
            out.append("\n" if line.endswith("\n") else "")
            continue
        out.append(re.sub(r"`[^`\n]+`", lambda mm: " " * len(mm.group(0)), line))
    return "".join(out)


def relative_md_links(text):
    """(line, destination path without a fragment) for each relative markdown link or image."""
    found = []
    for m in _INLINE.finditer(_mask_code(text)):
        raw = (m.group("angle") or m.group("bare") or "").strip()
        dest = raw.split()[0] if raw else ""
        if dest.startswith("<") and dest.endswith(">"):
            dest = dest[1:-1]
        scheme = dest.split(":", 1)[0].lower() if ":" in dest and not dest[1:2] == ":" else ""
        if scheme in ("http", "https", "mailto", "file", "ftp", "data", "irc") or dest.startswith("//"):
            continue
        path = dest.split("#", 1)[0]
        if not path:
            continue
        line = text[:m.start()].count("\n") + 1
        found.append((line, path))
    return found


def test_every_relative_markdown_link_in_the_shipped_docs_resolves(tmp_path, monkeypatch):
    """A real deploy to a temp folder: every relative markdown link in a shipped doc resolves both in the
    repository (from the source file) and in the deployed tree (from where that file landed)."""
    dep = load()
    monkeypatch.setattr(dep, "busy", lambda: [])
    target, backups = tmp_path / "dest", tmp_path / "bk"
    ini = str(tmp_path / "deploy.ini")
    assert dep.main([str(target), "--backups", str(backups)], project=SRC, ini=ini) == 0
    shipped = dep.ship_list(dep.tracked_files(SRC), dep.read_manifest(os.path.join(SRC, "deploy_manifest.txt")))
    docs = [(s, d) for s, d in shipped if d.lower().endswith((".md", ".markdown"))]
    assert docs, "no markdown shipped"
    missing = []
    for src, dest in docs:
        text = open(os.path.join(SRC, src), encoding="utf-8").read()
        for line, rel in relative_md_links(text):
            rel = rel.replace("\\", "/")
            for root, here, label in ((SRC, src, "repo"), (str(target), dest, "deployed")):
                folder = os.path.dirname(here).replace("\\", "/")
                want = os.path.normpath(os.path.join(root, folder, rel) if folder else os.path.join(root, rel))
                if not os.path.exists(want):
                    missing.append(f"{src}:{line} ({label}) {rel} -> {os.path.relpath(want, root)}")
    assert missing == [], "relative markdown links that do not resolve:\n  " + "\n  ".join(missing)

def test_a_target_outside_any_game_install_never_asks_what_is_running(proj):
    p, dep, tmp = proj

    def probe():
        raise AssertionError("the running-game check is only for a target in a Morrowind install")
    assert dep.main([str(tmp / "t"), "--backups", str(tmp / "bk")], project=str(p), ini=str(p / "deploy.ini"),
                    probe=probe) == 0
    assert (tmp / "t" / "vortex_tidy.py").is_file()


@pytest.mark.parametrize("marker", ["Morrowind.exe", "Data Files"])
def test_a_target_in_a_game_install_refuses_while_the_game_runs(proj, capsys, marker):
    p, dep, tmp = proj
    game = tmp / "Morrowind"
    if marker == "Data Files":
        (game / "Data Files").mkdir(parents=True)
    else:
        put(game / marker, b"MZ")
    target = game / "conflict-tools"
    argv = [str(target), "--backups", str(tmp / "bk")]
    kw = {"project": str(p), "ini": str(p / "deploy.ini")}
    assert dep.main(argv, probe=lambda: ["Morrowind.exe"], **kw) == 1
    assert "Morrowind.exe is running" in capsys.readouterr().err
    assert not target.exists()
    assert dep.main(argv, probe=lambda: [], **kw) == 0
    assert (target / "vortex_tidy.py").is_file()


def test_a_target_refuses_while_a_tool_there_holds_its_lock(proj, capsys):
    """A tool running from the target would load new modules mid-run: deploy waits for it."""
    import mwdialog_paths as MP
    p, dep, tmp = proj
    game = tmp / "Morrowind"
    put(game / "Morrowind.exe", b"MZ")
    target = game / "conflict-tools"
    target.mkdir()
    lock = target / "mwdialog.lock"
    lock.write_bytes(bytes(1))
    argv = [str(target), "--backups", str(tmp / "bk")]
    kw = {"project": str(p), "ini": str(p / "deploy.ini"), "probe": lambda: []}
    with open(lock, "r+b") as held:
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(held.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert MP.lock_in_use(str(lock))
        assert dep.main(argv, **kw) == 1
        assert "conflict tool is running" in capsys.readouterr().err
        assert not (target / "vortex_tidy.py").exists()
        if os.name == "nt":
            held.seek(0)
            msvcrt.locking(held.fileno(), msvcrt.LK_UNLCK, 1)
    assert not MP.lock_in_use(str(lock))
    assert dep.main(argv, **kw) == 0
    assert (target / "vortex_tidy.py").is_file()


def test_an_unknown_process_list_counts_as_running(monkeypatch):
    """Writers ask before writing; when Windows can't list programs, they must refuse, not guess."""
    import mwdialog_paths as MP
    import vortex_tidy as vt
    dep = load()
    monkeypatch.setattr(MP, "running_programs", lambda prefixes: None)
    assert vt.morrowind_process_running() is True
    assert dep.busy() and "could not list" in dep.busy()[0]
    monkeypatch.setattr(MP, "running_programs", lambda prefixes: [])
    assert vt.morrowind_process_running() is False and dep.busy() == []


def test_only_the_game_blocks_a_deploy_not_mwmanager(monkeypatch):
    import mwdialog_paths as MP
    dep = load()
    asked = []
    monkeypatch.setattr(MP, "running_programs", lambda prefixes: asked.append(prefixes) or [])
    dep.busy()
    assert [p.lower() for p in asked[0]] == ["morrowind"]
