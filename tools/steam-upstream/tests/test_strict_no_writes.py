"""--preserve-saves=strict leaves every active plugin byte for byte as it is, through --clean, --fix and --full
(the 0.100.3 release audit's fixtures: a deliberate override, a stale master size, an .omwaddon master)."""
import io
import contextlib

import pytest

from conftest import m, misc, plugin
from test_master_sync import _game

FLAGS = ["--preserve-saves=strict", "--yes", "--no-vortex", "--no-mlox-rules", "--no-content-order"]


def _setup(tmp_path, mode):
    g, d = _game(tmp_path)
    names = ["Base.esm", "Change.esp", "Restore.esp"] if mode == "winner" else ["Base.esp", "Mod.esp"]
    base = d / names[0]
    plugin(base, [], [misc("token", 1)])
    for n in names[1:]:
        master = "Base.omwaddon" if mode == "rename" else names[0]
        plugin(d / n, [(master, base.stat().st_size + (40 if mode == "size" else 0))],
               [misc("token", 99 if n == "Change.esp" else 1) if mode == "winner" else misc("unique")])
    (g / "Morrowind.ini").write_text("[Game Files]\n" + "".join(f"GameFile{i}={n}\n" for i, n in enumerate(names)))
    return d, names


@pytest.mark.parametrize("mode,flags", [("winner", ["--clean"]), ("winner", ["--full"]), ("size", ["--full"]),
                                        ("size", ["--clean", "--sync-master-sizes"]), ("rename", ["--fix"]),
                                        ("winner", ["--header", "Change.esp", "--set-author", "Someone"])])
def test_strict_changes_no_active_plugin(tmp_path, mode, flags):
    d, names = _setup(tmp_path, mode)
    before = {n: (d / n).read_bytes() for n in names}
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        m.main([str(d)] + FLAGS + flags)
    assert {n: (d / n).read_bytes() for n in names} == before


def test_strict_merge_keeps_an_existing_active_plugin(tmp_path):
    d, names = _setup(tmp_path, "winner")
    before = {n: (d / n).read_bytes() for n in names}
    err = io.StringIO()
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
        m.main([str(d)] + FLAGS + ["--merge", str(d / "Restore.esp"), str(d / "Change.esp")])
    assert {n: (d / n).read_bytes() for n in names} == before
    assert "kept as it is" in err.getvalue()


def test_the_write_guard_refuses_an_active_plugin_under_strict(tmp_path, monkeypatch):
    p = tmp_path / "Mod.esp"
    plugin(p, [], [misc("a")])
    monkeypatch.setattr(m, "TOP_ARGS", type("A", (), {"preserve_saves": "strict"})())
    m.write_plugin_bytes(str(p), p.read_bytes())       # no run going on: a later in-process caller is not held
    monkeypatch.setattr(m, "MAIN_DEPTH", 1)
    with pytest.raises(OSError, match="strict"):
        m.write_plugin_bytes(str(p), p.read_bytes())
    m.write_plugin_bytes(str(tmp_path / "New.esp"), p.read_bytes())    # a new file is not an active input


def test_strict_plans_no_edit_of_an_active_esp(monkeypatch):
    monkeypatch.setattr(m, "TOP_ARGS", type("A", (), {"preserve_saves": "strict"})())
    rep = type("R", (), {"fixes": [("Mod.esp", 40, ("drop_ref", 5), "removed", "msg", None, None)], "issues": []})()
    world = type("W", (), {"unfixable": {}})()
    esp, esm, skipped, _man = m.plan_fixes(rep, world, [("Mod.esp", "x")], None, True)
    assert not esp and not esm and "strict" in skipped["Mod.esp"]
