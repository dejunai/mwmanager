"""One pytest run for MWManager's tests and the vendored upstream ones:

    python -m pytest tests tools/steam-upstream/tests

Both sides import the same module names (mwdialog_check, mwdialog_paths, vortex_tidy, conftest...) from different
folders, and MWManager composes its copies (mwmanager_upstream.compose). So each side keeps its own set of those
modules: the upstream set is what tools/steam-upstream/tests/conftest.py loads, and before each file is collected
and each test runs, sys.modules (and which of the two folders comes first on sys.path) is switched to that side's
set. Running either folder alone is unchanged: nothing is switched until the upstream conftest is loaded."""
import os
import sys
import tempfile
import types
from pathlib import Path

import pytest

# No test (nor a process it starts) writes MWManager's real journal folder: mwmanager_journal sends the real
# folder to this one instead. (A crossed module set once left test entries in the real install ledger.)
os.environ.setdefault("MWMANAGER_JOURNAL_REDIRECT", tempfile.mkdtemp(prefix="mwmanager-test-journal-"))

ROOT = Path(__file__).resolve().parent
UP = ROOT / "tools" / "steam-upstream"
UP_TESTS = UP / "tests"
# Standalone release construction belongs to the Conflict Tools checkout. The
# vendored source snapshot deliberately does not ship its release/build scripts.
collect_ignore = []
if not (UP / "release.py").is_file():
    collect_ignore.append(str(UP_TESTS / "test_release.py"))
if not all((UP / name).is_file() for name in ("release.py", "conflict_tools_cli.py")):
    collect_ignore.append(str(UP_TESTS / "test_compiled_release.py"))
LUAJIT = ROOT / "tools" / "luajit" / "luajit.exe"
if os.name == "nt" and LUAJIT.is_file():
    os.environ.setdefault("MWMANAGER_LUAJIT", str(LUAJIT))
NAMES = {p.stem for p in UP.glob("*.py")} | {"conftest"}
_sets = {"mwm": {}, "up": {}}
_state = {"side": "mwm", "split": False}


def _side(path):
    try:
        Path(path).resolve().relative_to(UP_TESTS)
    except ValueError:
        return "mwm"
    return "up"


def _switch(side):
    if not _state["split"] or _state["side"] == side:
        return
    held = _sets[_state["side"]]
    held.clear()
    for name in NAMES:
        if name in sys.modules:
            held[name] = sys.modules.pop(name)
    sys.modules.update(_sets[side])
    first, second = (str(UP), str(ROOT)) if side == "up" else (str(ROOT), str(UP))
    for p in (second, first):
        while p in sys.path:
            sys.path.remove(p)
        sys.path.insert(0, p)
    _state["side"] = side


def pytest_plugin_registered(plugin, manager):
    f = getattr(plugin, "__file__", None)
    if _state["split"] or not f:
        return
    if Path(f).resolve() == UP_TESTS / "conftest.py":
        _state["split"] = True
        _state["side"] = "up"                   # what is loaded now is what the upstream conftest loaded
        _switch("mwm")


def pytest_collectstart(collector):
    path = getattr(collector, "path", None)
    if path is not None and path != ROOT:
        _switch(_side(path))


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_protocol(item, nextitem):
    _switch(_side(item.path))


@pytest.fixture(autouse=True)
def _generated_in_tmp_on_both_sides(tmp_path, monkeypatch):
    """Every copy of mwdialog_paths in reach (in sys.modules, in the side held aside, and the MP a loaded module
    holds, which can be a copy of the other side or a re-import) has its GENERATED_DIR under the test's tmp_path:
    a module that reaches a copy of the other side (the ASCII rename journal, vortex_paths.json, the game caches)
    never writes the checkout's generated\\ folder. Each side's own conftest may still point its copy elsewhere."""
    seen = {}
    holders = list(sys.modules.values()) + list(_sets["mwm"].values()) + list(_sets["up"].values())
    for mod in holders:
        if getattr(mod, "__name__", None) == "mwdialog_paths":
            seen[id(mod)] = mod
        for attr in ("MP", "paths", "mwdialog_paths"):
            ref = getattr(mod, attr, None) if isinstance(mod, types.ModuleType) else None
            if isinstance(ref, types.ModuleType) and ref.__name__ == "mwdialog_paths":
                seen[id(ref)] = ref
    for mod in seen.values():
        if hasattr(mod, "GENERATED_DIR"):
            monkeypatch.setattr(mod, "GENERATED_DIR", str(tmp_path / "generated"))


def pytest_sessionfinish(session):
    _switch("mwm")
