"""--update-saves never re-sorts a load order to fit saves to it: with Morrowind.ini's plugin list cut off it
refuses and writes nothing. --update-saves-undo doesn't use the load order, so it doesn't look."""
import mwdialog_check as MC
import mwdialog_saves as MS


def test_a_cut_off_plugin_list_refuses_instead_of_sorting(tmp_path, monkeypatch, capsys):
    data = tmp_path / "Data Files"
    data.mkdir()
    monkeypatch.setattr(MC, "truncated_game_files", lambda args: ("Last.esp", None, 255))
    sorted_it = []
    real_main = MC.main
    monkeypatch.setattr(MC, "main", lambda argv=None: sorted_it.append(argv) or real_main(argv))
    monkeypatch.setattr(MS, "update_saves", lambda *a, **k: (_ for _ in ()).throw(AssertionError("fitted saves")))
    assert real_main([str(data), "--update-saves"]) == 2
    assert not sorted_it, "the cut-off repair (--add-all-esp --sort --yes) must not run"
    assert "Nothing was written" in capsys.readouterr().out


def test_undo_does_not_look_at_the_plugin_list(tmp_path, monkeypatch):
    data = tmp_path / "Data Files"
    data.mkdir()

    def looked(args):
        raise AssertionError("undo checked the load order")
    monkeypatch.setattr(MC, "truncated_game_files", looked)
    monkeypatch.setattr(MS, "undo", lambda game_dir, log=print: 0)
    assert MC.main([str(data), "--update-saves-undo"]) == 0
