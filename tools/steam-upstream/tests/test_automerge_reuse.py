"""--auto-merge with --yes: a merge byte for byte the one the last run built is used again without the
before/after check (it can't change what is applied), and is the same file a full rebuild makes."""
import os

from conftest import m, misc, plugin


def setup(tmp_path):
    df = tmp_path / "Data Files"
    df.mkdir()
    plugin(df / "Morrowind.esm", [], [misc("base")])
    mor = os.path.getsize(df / "Morrowind.esm")
    for n in ("A.esp", "B.esp"):
        plugin(df / n, [("Morrowind.esm", mor)], [misc(n[0].lower() + "_thing")])
    (tmp_path / "Morrowind.ini").write_text("[Game Files]\nGameFile0=Morrowind.esm\nGameFile1=A.esp\nGameFile2=B.esp\n")
    m.write_load_order(str(tmp_path), ["Morrowind.esm", "A.esp", "B.esp"])
    args = m.parse_check_argv([str(df), "--auto-merge", "--yes", "--no-follow-up", "--no-vortex",
                               "--no-archive-lookup", "--no-master-guard",
                               "--fix-log", str(tmp_path / "fixes.log")], m.check_parser())
    return df, args


def merge_once(args):
    plugins, bsas, dirs = m.resolve(args, m.Report())
    assert m.run_auto_merge(args, plugins, bsas, dirs) == 0
    out = os.path.join(args.data_dir, m.AUTO_MERGE_NAME)
    state = (open(out, "rb").read(), os.path.getmtime(out), m.read_load_order(args),
             dict(m.read_merge_record(os.path.dirname(args.data_dir))))
    unmerge = m.copy.copy(args)
    unmerge.unmerge = [m.AUTO_MERGE_NAME]
    assert m.run_unmerge(unmerge, m.resolve(args, m.Report())[0]) == 0      # set aside, as --full's first step
    return state


def test_an_unchanged_merge_is_reused_and_equals_a_rebuild(tmp_path, monkeypatch, capsys):
    _df, args = setup(tmp_path)
    scans = []
    real_scan = m.scan
    monkeypatch.setattr(m, "scan", lambda *a: scans.append(1) or real_scan(*a))
    first = merge_once(args)
    assert len(scans) == 2 and first[3] == {m.AUTO_MERGE_NAME: ["A.esp", "B.esp"]}
    reused = merge_once(args)
    assert len(scans) == 2                                         # the check was skipped
    assert "used again as it is" in capsys.readouterr().out
    os.remove(m.MP.state_path(str(tmp_path), m.MERGE_BUILT_RECORD))
    rebuilt = merge_once(args)
    assert len(scans) == 4                                         # checked again
    assert reused == rebuilt == first


def test_a_changed_input_is_checked_again(tmp_path, monkeypatch):
    df, args = setup(tmp_path)
    scans = []
    real_scan = m.scan
    monkeypatch.setattr(m, "scan", lambda *a: scans.append(1) or real_scan(*a))
    merge_once(args)
    plugin(df / "B.esp", [("Morrowind.esm", os.path.getsize(df / "Morrowind.esm"))], [misc("b_other")])
    merge_once(args)
    assert len(scans) == 4


def test_without_yes_the_check_still_runs(tmp_path, monkeypatch):
    _df, args = setup(tmp_path)
    scans = []
    real_scan = m.scan
    monkeypatch.setattr(m, "scan", lambda *a: scans.append(1) or real_scan(*a))
    merge_once(args)
    args.yes = False
    monkeypatch.setattr(m.sys.stdin, "isatty", lambda: True, raising=False)
    monkeypatch.setattr("builtins.input", lambda *_a: "y")
    merge_once(args)
    assert len(scans) == 4
