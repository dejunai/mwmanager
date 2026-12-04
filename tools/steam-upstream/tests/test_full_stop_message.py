"""--full's mid-run check names the errors that stop it (the report also lists ones the last --fix repairs)."""
from conftest import fold, m


def test_full_check_names_the_unfixable_errors(tmp_path, monkeypatch, capsys):
    game = tmp_path
    (game / "Data Files").mkdir()

    def fake_main(argv):
        print("    ERROR 1: previous (PNAM) link points to a deleted response\n    ERROR 2: could not read file")
        return 0

    monkeypatch.setattr(m, "main", fake_main)
    monkeypatch.setattr(m, "_unfixable_errors", lambda _a: [("Gone.esp", "", "could not read file")])
    monkeypatch.setattr(m.subprocess, "Popen", lambda *_a, **_k: None)
    args = m.argparse.Namespace(data_dir=str(game / "Data Files"), ini=None)
    assert m.full_check(args, str(game), "the first fix", allow_fixable=True) == 1
    out = fold(capsys.readouterr().out)
    assert "1 unfixable error(s)" in out and "other 1 error(s)" in out
    assert "Gone.esp: could not read file" in out


def test_full_check_continues_when_every_error_is_fixable(tmp_path, monkeypatch, capsys):
    (tmp_path / "Data Files").mkdir()
    monkeypatch.setattr(m, "main", lambda _argv: print("    ERROR 1: fixable") or 0)
    monkeypatch.setattr(m, "_unfixable_errors", lambda _a: [])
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
