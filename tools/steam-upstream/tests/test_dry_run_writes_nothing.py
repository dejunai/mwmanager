"""A dry run writes nothing into the game folder or Data Files: its caches and reports go where the tools keep
their own files (mwdialog_paths.cache_path), never beside Morrowind.ini, for a game the tools are not installed
in. The asset cache (mwdialog_asset_cache.sqlite) used to land in the game folder itself."""
import os

import pytest

from conftest import ah, m
from test_cache import install

MP = m.MP if hasattr(m, "MP") else __import__("mwdialog_paths")


def snapshot(root):
    out = {}
    for dp, _dn, fn in os.walk(root):
        for f in fn:
            p = os.path.join(dp, f)
            st = os.stat(p)
            out[os.path.relpath(p, root)] = (st.st_size, st.st_mtime_ns)
        for d in _dn:
            out.setdefault(os.path.relpath(os.path.join(dp, d), root) + os.sep, None)
    return out


@pytest.mark.parametrize("flags", [
    ["--asset-check", "--dry-run"],
    ["--fix", "--dry-run", "--yes"],
    ["--full", "--dry-run"],
    ["--all", "--dry-run"],
])
def test_a_dry_run_leaves_the_game_folder_and_data_files_untouched(tmp_path, flags):
    g, df = install(tmp_path)
    before = snapshot(str(g))
    m.main([str(df), "--plugins", "Base.esm", "--no-vortex", "--no-archive-lookup", "--no-sounds",
            "--no-follow-up", *flags])
    ah.close_caches()
    after = snapshot(str(g))
    changed = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
    assert changed == []


def test_the_asset_cache_is_never_written_in_the_game_folder(tmp_path):
    g, df = install(tmp_path)
    m.main([str(df), "--plugins", "Base.esm", "--asset-check", "--no-vortex", "--dry-run"])
    ah.close_caches()
    assert not (g / ah.CACHE_DB).exists()
    path = ah.shared_cache(str(g)).path
    assert os.path.isfile(path)
    assert path == MP.cache_path(str(g), ah.CACHE_DB)
    assert not os.path.normcase(os.path.abspath(path)).startswith(os.path.normcase(os.path.abspath(str(g))) + os.sep)


def test_cache_path_honours_a_callers_route(tmp_path, monkeypatch):
    g, _df = install(tmp_path)
    out = tmp_path / "outputs"
    monkeypatch.setattr(MP, "state_path", lambda base, name: os.path.join(str(out), name))
    assert MP.cache_path(str(g), ah.CACHE_DB) == os.path.join(str(out), ah.CACHE_DB)


def test_cache_path_installed_in_the_game_uses_its_generated_folder(tmp_path, monkeypatch):
    g, _df = install(tmp_path)
    tools = g / "conflict-tools"
    tools.mkdir()
    monkeypatch.setattr(MP, "TOOL_DIR", str(tools))
    monkeypatch.setattr(MP, "GENERATED_DIR", str(tools / "generated"))
    assert MP.cache_path(str(g), ah.CACHE_DB) == os.path.join(str(tools / "generated"), ah.CACHE_DB)


def test_cache_path_is_one_folder_per_game(tmp_path):
    a, b = tmp_path / "a" / "Morrowind", tmp_path / "b" / "Morrowind"
    for g in (a, b):
        g.mkdir(parents=True)
        (g / "Morrowind.ini").write_text("")
    pa, pb = MP.cache_path(str(a), ah.CACHE_DB), MP.cache_path(str(b), ah.CACHE_DB)
    assert pa != pb and pa == MP.cache_path(str(a), ah.CACHE_DB)
    assert os.path.isdir(os.path.dirname(pa))


def test_cache_path_honours_the_cache_dir_variable(tmp_path, monkeypatch):
    g, _df = install(tmp_path)
    monkeypatch.setenv("MWDIALOG_CACHE_DIR", str(tmp_path / "elsewhere"))
    path = MP.cache_path(str(g), ah.CACHE_DB)
    assert os.path.dirname(os.path.dirname(path)) == str(tmp_path / "elsewhere")
    monkeypatch.setattr(MP, "GENERATED_DIR", str(tmp_path / "generated"))   # never the checkout's own
    monkeypatch.delenv("MWDIALOG_CACHE_DIR")
    path = MP.cache_path(str(g), ah.CACHE_DB)
    assert os.path.dirname(os.path.dirname(path)) == str(tmp_path / "generated")


def test_a_folder_that_is_no_game_keeps_its_place(tmp_path):
    assert MP.cache_path(str(tmp_path), ah.CACHE_DB) == os.path.join(str(tmp_path), ah.CACHE_DB)
