"""--update-saves fits saves to the order the game loads: the plugins Morrowind.ini switches on, by date (masters
first). It refuses when that order can't be known: no list, or a listed plugin not in Data Files."""
import os

import mwdialog_check as MC
import mwdialog_saves as MS


def test_no_ini_list_refuses(tmp_path, monkeypatch, capsys):
    data = tmp_path / "Data Files"
    data.mkdir()
    monkeypatch.setattr(MC, "truncated_game_files", lambda args: None)
    monkeypatch.setattr(MS, "update_saves", lambda *a, **k: (_ for _ in ()).throw(AssertionError("fitted saves")))
    assert MC.main([str(data), "--update-saves"]) == 2
    assert "no plugin list" in capsys.readouterr().out


def ini_game(tmp_path, monkeypatch, names):
    data = tmp_path / "Data Files"
    data.mkdir()
    (tmp_path / "Morrowind.ini").write_text("[Game Files]\n" + "".join(f"GameFile{i}={n}\n" for i, n in enumerate(names)))
    monkeypatch.setattr(MC, "truncated_game_files", lambda args: None)
    return data


def test_a_listed_plugin_missing_from_data_files_refuses(tmp_path, monkeypatch, capsys):
    data = ini_game(tmp_path, monkeypatch, ["Base.esm", "Virtual.esp"])
    (data / "Base.esm").write_bytes(b"")
    monkeypatch.setattr(MS, "update_saves", lambda *a, **k: (_ for _ in ()).throw(AssertionError("fitted saves")))
    assert MC.main([str(data), "--update-saves"]) == 2
    assert "Virtual.esp" in capsys.readouterr().out


def test_dates_not_the_ini_decide_the_order(tmp_path, monkeypatch, capsys):
    data = ini_game(tmp_path, monkeypatch, ["B.esp", "A.esp", "Base.esm"])
    for i, n in enumerate(["Base.esm", "A.esp", "B.esp"]):
        (data / n).write_bytes(b"")
        os.utime(data / n, (1_000_000 + i * 86400,) * 2)
    seen = []
    monkeypatch.setattr(MS, "update_saves", lambda order, *a, **k: seen.append([n for n, _p in order]) or 0)
    assert MC.main([str(data), "--update-saves", "--dry-run"]) == 0
    assert seen == [["Base.esm", "A.esp", "B.esp"]]
    assert "loads by date" in capsys.readouterr().out
