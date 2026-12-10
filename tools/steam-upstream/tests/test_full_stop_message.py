"""--full's mid-run check names the errors that stop it (the report also lists ones the last --fix repairs)."""
from conftest import fold, m


def test_full_check_names_the_unfixable_errors(tmp_path, monkeypatch, capsys):
    game = tmp_path
    (game / "Data Files").mkdir()

    def fake_main(argv):
        print("    ERROR 1: previous (PNAM) link points to a deleted response\n    ERROR 2: could not read file")
        return 0

    monkeypatch.setattr(m, "main", fake_main)
    monkeypatch.setattr(m, "_classify_errors", lambda _a, _s=None: (
        None, None, [], [(("ERROR", "Gone.esp", "", "", "could not read file"), None)]))
    monkeypatch.setattr(m.subprocess, "Popen", lambda *_a, **_k: None)
    args = m.argparse.Namespace(data_dir=str(game / "Data Files"), ini=None)
    assert m.full_check(args, str(game), "the first fix", allow_fixable=True) == 1
    out = fold(capsys.readouterr().out)
    assert "1 unfixable error(s)" in out and "other 1 error(s)" in out
    assert "Gone.esp: could not read file" in out


def test_full_check_continues_when_every_error_is_fixable(tmp_path, monkeypatch, capsys):
    (tmp_path / "Data Files").mkdir()
    monkeypatch.setattr(m, "main", lambda _argv: print("    ERROR 1: fixable") or 0)
    monkeypatch.setattr(m, "_classify_errors", lambda _a, _s=None: (None, None, [], []))
    args = m.argparse.Namespace(data_dir=str(tmp_path / "Data Files"), ini=None)
    assert m.full_check(args, str(tmp_path), "the first fix", allow_fixable=True) == 0
    assert "the last --fix will repair; continuing" in capsys.readouterr().out


def test_full_reset_takes_plugins_that_are_gone_out_of_the_load_order(tmp_path, capsys):
    """--full works on the files in Data Files now: a plugin removed outside the tools (a Vortex uninstall)
    is taken out of the load order instead of stopping the run as an unreadable file."""
    df = tmp_path / "Data Files"
    df.mkdir()
    (df / "Base.esm").write_bytes(b"")
    m.write_load_order(str(tmp_path), ["Base.esm", "Gone.esp"])
    args = m.argparse.Namespace(data_dir=str(df), dry_run=True, ini=None, use_answers=False)
    assert m.full_reset(args, str(tmp_path)) == 0
    assert "Gone.esp" in fold(capsys.readouterr().out)
    assert m.read_load_order(args) == ["Base.esm", "Gone.esp"]           # a dry run changes nothing
    args.dry_run = False
    assert m.full_reset(args, str(tmp_path)) == 0
    assert m.read_load_order(args) == ["Base.esm"]


def test_full_check_classifies_its_own_scan_as_a_fresh_scan_would(tmp_path, monkeypatch, capsys):
    """The mid-run check scans once: the errors it counts are classified from that scan, with the same
    answer a separate scan of the same files gives."""
    from conftest import plugin
    from test_dialogue import dial, info

    df = tmp_path / "Data Files"
    df.mkdir()
    plugin(df / "a.esp", [], [dial("foo"), info("1", prev="2"), info("2", prev="1")])   # a loop --fix relinks
    m.write_load_order(str(tmp_path), ["a.esp", "Gone.esp"])                            # unfixable: not there
    monkeypatch.setattr(m.subprocess, "Popen", lambda *_a, **_k: None)
    scans, classified = [], []
    real_scan, real_classify, real_unfix = m.scan, m._classify_errors, m._unfixable_errors
    monkeypatch.setattr(m, "scan", lambda *a: scans.append(1) or real_scan(*a))
    monkeypatch.setattr(m, "_classify_errors", lambda *a: classified.append(real_classify(*a)) or classified[-1])
    args = m.parse_check_argv([str(df)], m.check_parser())
    assert m.full_check(args, str(tmp_path), "the first fix", allow_fixable=True) == 1
    assert len(scans) == 1 and m.FULL_CHECK_SCANS is None
    assert len(classified) == 1                           # one classification: the gate and the stop report share it
    unfix = m._unfixable_rows(classified[0][3])
    assert unfix == [("Gone.esp", "", "listed in the load order but not found in Data Files")]
    assert real_unfix(args) == unfix                      # the old separate scan: same answer
    assert "1 unfixable error(s)" in fold(capsys.readouterr().out)


def test_full_reset_turns_back_on_what_earlier_runs_turned_off(tmp_path, monkeypatch):
    """--full's reset turns the recorded plugins back on itself (no nested main run)."""
    df = tmp_path / "Data Files"
    df.mkdir()
    for n in ("Base.esm", "Off.esp"):
        (df / n).write_bytes(b"")
    m.write_load_order(str(tmp_path), ["Base.esm"])
    m.write_disabled(str(tmp_path), {"Off.esp": "doubled"})
    called = []
    monkeypatch.setattr(m, "read_checked_masters", lambda _p: [])
    monkeypatch.setattr(m, "main", lambda argv: called.append(argv) or 0)
    args = m.argparse.Namespace(data_dir=str(df), dry_run=False, ini=None, use_answers=False, preserve_saves=None)
    assert m.full_reset(args, str(tmp_path)) == 0
    assert not called
    assert [n.lower() for n in m.read_load_order(args)] == ["base.esm", "off.esp"]
    assert not m.read_disabled(str(tmp_path))
