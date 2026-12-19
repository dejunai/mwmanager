"""--sort's follow-up (--fix --multipatch after a reorder that changes which version of a record wins) is for a
standalone --sort. Every --sort that --full runs, and the sort --auto-merge runs when it rebuilds an existing merge,
carries --no-follow-up, so --full builds the patches once, in its own final --fix --multipatch.
Temporary folders only; nothing outside tmp_path is read or written."""
import os

import pytest

from conftest import fold, m, misc, plugin, rec, sub, z
from test_full_redundant import full_args


def stat(oid, mesh):
    return rec("STAT", sub("NAME", z(oid)) + sub("MODL", z(mesh)))


# ---------------------------------------------------------------------------------------------------------------
# (1) --full's sort steps and auto-merge's internal sort

def _sort_steps(steps):
    return [(what, extra) for what, extra in steps if isinstance(extra, list) and "--sort" in extra]


@pytest.mark.parametrize("variant", ["plain", "add_all_esp", "with_merge", "preserve_saves_strict"])
def test_every_full_sort_step_carries_no_follow_up(tmp_path, variant):
    (tmp_path / "Data Files").mkdir()
    kw = {}
    if variant == "add_all_esp":
        kw["add_all_esp"] = True
    elif variant == "preserve_saves_strict":
        kw["preserve_saves"] = "strict"
    elif variant == "with_merge":
        m.write_merge_record(str(tmp_path), {m.AUTO_MERGE_NAME: ["A.esp"]})
    args = full_args(tmp_path, **kw)
    first, second = m.full_steps(args, str(tmp_path), m.full_common_args(args))
    sorts = _sort_steps(first + second)
    assert len(sorts) == 4, sorts                                  # sort, after the fixes, merged, after --clean
    for what, extra in sorts:
        assert "--no-follow-up" in extra, (what, extra)
    # --full's final fix and Multipatch is its own step, after the last sort: no sort comes after it
    steps = [extra for _what, extra in first + second]
    last_fix = max(i for i, e in enumerate(steps) if isinstance(e, list) and "--fix" in e and "--multipatch" in e)
    assert not any(isinstance(e, list) and "--sort" in e for e in steps[last_fix + 1:])


def test_run_full_passes_no_follow_up_to_every_sort_it_runs(tmp_path, monkeypatch):
    import sys
    steps = []

    def fake(argv):
        steps.append(list(argv[1:]))
        return 0
    monkeypatch.setattr(m, "main", fake)
    monkeypatch.setattr(m, "full_check", lambda *a, **k: 0)
    monkeypatch.setattr(m, "full_missing_masters", lambda *a, **k: [])
    monkeypatch.setattr(m, "full_reset", lambda *a, **k: 0)
    monkeypatch.setattr(m, "multipatch_aside", lambda *a, **k: 0)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False, raising=False)
    (tmp_path / "Data Files").mkdir()
    m.run_full(full_args(tmp_path, no_redundant=True, no_interactive=True, fresh_answers=True))
    sorts = [a for a in steps if "--sort" in a]
    assert len(sorts) == 4, steps
    assert all("--no-follow-up" in a for a in sorts), sorts
    merges = [a for a in steps if "--auto-merge" in a]
    assert merges and all("--no-follow-up" in a for a in merges), merges


def test_auto_merge_rebuild_sorts_without_the_follow_up(tmp_path, monkeypatch):
    df = tmp_path / "Data Files"
    df.mkdir()
    plugin(df / "Morrowind.esm", [], [misc("base")])
    mor = os.path.getsize(df / "Morrowind.esm")
    for n in ("A.esp", "B.esp"):
        plugin(df / n, [("Morrowind.esm", mor)], [misc(n[0].lower() + "_thing")])
    plugin(df / m.AUTO_MERGE_NAME, [("Morrowind.esm", mor)], [misc("a_thing"), misc("b_thing")])
    (tmp_path / "Morrowind.ini").write_text(
        "[Game Files]\nGameFile0=Morrowind.esm\nGameFile1=mwdialog_check AutoMerge.esp\n")
    m.write_load_order(str(tmp_path), ["Morrowind.esm", m.AUTO_MERGE_NAME])
    m.write_merge_record(str(tmp_path), {m.AUTO_MERGE_NAME: ["A.esp", "B.esp"]})
    calls = []

    def spy(argv):                      # the internal sort is recorded, not run
        calls.append(list(argv[1:]))
        return 0
    monkeypatch.setattr(m, "main", spy)
    args = m.parse_check_argv([str(df), "--auto-merge", "--yes", "--no-vortex", "--no-archive-lookup",
                               "--no-master-guard", "--fix-log", str(tmp_path / "fixes.log")], m.check_parser())
    plugins, bsas, dirs = m.resolve(args, m.Report())
    assert m.run_auto_merge(args, plugins, bsas, dirs) == 0
    sorts = [c for c in calls if "--sort" in c]
    assert len(sorts) == 1, calls                                   # step 2 of the rebuild
    assert "--no-follow-up" in sorts[0], sorts


# ---------------------------------------------------------------------------------------------------------------
# (2) a standalone --sort whose swap changes a winner

def clashing_game(tmp_path):
    """Morrowind.esm, then A.esp before B.esp by date; A and B change STAT rock differently. A rule puts B first,
    so --sort swaps them and the winner of STAT rock changes."""
    data = tmp_path / "Data Files"
    data.mkdir()
    size = len(plugin(data / "Morrowind.esm", [], [stat("rock", "r.nif")]))
    plugin(data / "A.esp", [("Morrowind.esm", size)], [stat("rock", "big.nif")])
    plugin(data / "B.esp", [("Morrowind.esm", size)], [stat("rock", "small.nif")])
    base = m.DATE_BASE
    for i, n in enumerate(("Morrowind.esm", "A.esp", "B.esp")):
        os.utime(data / n, (base + 86400 * i, base + 86400 * i))
    (tmp_path / "Morrowind.ini").write_text("[Game Files]\nGameFile0=Morrowind.esm\nGameFile1=A.esp\nGameFile2=B.esp\n")
    m.write_load_order(str(tmp_path), ["Morrowind.esm", "A.esp", "B.esp"])
    (tmp_path / m.RULES_FILE).write_text("[Order]\nB.esp\nA.esp\n")
    return data


@pytest.mark.parametrize("no_follow", [False, True])
def test_standalone_sort_follows_up_only_without_no_follow_up(tmp_path, monkeypatch, capsys, no_follow):
    data = clashing_game(tmp_path)
    multipatch_calls = []
    real_mp = m.run_multipatch

    def spy_mp(*a, **k):
        multipatch_calls.append(1)
        return real_mp(*a, **k)
    monkeypatch.setattr(m, "run_multipatch", spy_mp)
    flags = ["--sort", "--yes", "--no-vortex", "--no-content-order", "--no-mlox-rules",
             "--ini", str(tmp_path / "Morrowind.ini"), "--fix-log", str(tmp_path / "fixes.log")]
    if no_follow:
        flags.append("--no-follow-up")
    rc = m.main([str(data), *flags])
    out = capsys.readouterr().out
    assert rc in (0, 1), out
    assert m.read_load_order(m.parse_check_argv([str(data)], m.check_parser())) == \
        ["Morrowind.esm", "B.esp", "A.esp"]                           # the swap happened
    assert "1 pair(s) of plugins that change the same thing swapped places" in out
    if no_follow:
        assert "FOLLOW-UP: --fix --multipatch with the new load order" not in out
        assert not multipatch_calls
        assert "FIX PLAN" not in out
        assert "so --fix and --multipatch run" not in out             # the sort doesn't promise a follow-up
        assert "at the end of --full" not in out                      # standalone --no-follow-up: nothing about it
    else:
        assert "FOLLOW-UP: --fix --multipatch with the new load order" in out
        assert multipatch_calls                                       # --multipatch was turned on
        assert "FIX PLAN" in out                                      # --fix was turned on
        assert "swapped places, so --fix and --multipatch run:" in out


def test_full_sort_says_fix_and_multipatch_run_once_at_the_end(tmp_path, monkeypatch, capsys):
    """Inside --full a sort carries --no-follow-up: its clash line must not say --fix and --multipatch run now."""
    data = clashing_game(tmp_path)
    monkeypatch.setattr(m, "IN_FULL", True)
    rc = m.main([str(data), "--sort", "--yes", "--no-follow-up", "--no-vortex", "--no-content-order",
                 "--no-mlox-rules", "--ini", str(tmp_path / "Morrowind.ini"), "--fix-log", str(tmp_path / "fixes.log")])
    out = capsys.readouterr().out
    assert rc in (0, 1), out
    assert "1 pair(s) of plugins that change the same thing swapped places" in out
    assert "so --fix and --multipatch run" not in out
    assert "--fix and --multipatch are deferred to the end of --full" in fold(out)
    assert "FOLLOW-UP: --fix --multipatch with the new load order" not in out
