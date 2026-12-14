import os

import pytest

from conftest import m
from test_anthology_override import game


@pytest.mark.parametrize("touched", [False, True])
def test_doubled_check_reuses_the_guards_cell_read(tmp_path, monkeypatch, touched):
    args, plugins = game(tmp_path)
    monkeypatch.setattr(m, "IN_FULL", False)
    real = m.run_cell_conflicts
    reads = []
    monkeypatch.setattr(m, "run_cell_conflicts",
                        lambda *a, **k: reads.append(k.get("collect", False)) or real(*a, **k))
    assert m.build_compatibility_guard(args, plugins) == 0
    if touched:                                    # a fix wrote a plugin in between: read again
        st = os.stat(plugins[-1][1])
        os.utime(plugins[-1][1], ns=(st.st_atime_ns, st.st_mtime_ns + 10**9))
    args.dry_run = True
    m._fix_doubled(args, plugins)
    assert reads == ([False, True] if touched else [False])


def test_the_kept_read_matches_a_fresh_collect(tmp_path):
    args, plugins = game(tmp_path, cells=10)
    keep = {}
    check = m.copy.copy(args)
    check.only_incompatible = True
    assert m.run_cell_conflicts(check, plugins, incompatible_only=True, keep=keep) == 0
    fresh = m.run_cell_conflicts(args, plugins, collect=True)
    kept = keep["ctx"]
    assert set(kept) == set(fresh)
    for k in ("pairs", "name_of", "total_new", "pos", "masters", "edits"):
        assert repr(kept[k]) == repr(fresh[k]), k
    assert repr(kept["doubled"]()) == repr(fresh["doubled"]())
