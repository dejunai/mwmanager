"""--update-saves outside --play: which plugins are on comes from our own load order file (mwdialog_load_order.txt),
never from Morrowind.ini's [Game Files], which is only written from it at --play or when a run changes the order and
can be cut off (Windows' 32,767-character section limit, a mod manager) or stale in between. The ini is read only when
there is no load order file. Temporary folders only; mwdialog_saves.update_saves is replaced, no save is touched."""
import os
import types

import mwdialog_check as MC
import mwdialog_loadorder as LO
import mwdialog_saves as MS

NAMES = ["Base.esm", "A.esp", "B.esp", "C.esp"]


def game(tmp_path, listed, ini_names, on_disk=NAMES):
    data = tmp_path / "Data Files"
    data.mkdir()
    for i, n in enumerate(on_disk):
        (data / n).write_bytes(b"")
        os.utime(data / n, (1_000_000 + i * 86400,) * 2)
    if ini_names is not None:
        (tmp_path / "Morrowind.ini").write_text(
            "[Game Files]\n" + "".join(f"GameFile{i}={n}\n" for i, n in enumerate(ini_names)))
    if listed is not None:
        MC.write_load_order(str(tmp_path), listed, "test")
        MC.LOAD_ORDER_WRITTEN.discard(os.path.abspath(str(tmp_path)))     # setting up, not a run that changed it
    return data


def said(capsys):
    """stdout with the printer's line wrapping undone"""
    return " ".join(capsys.readouterr().out.split())


def capture(monkeypatch):
    seen = []
    monkeypatch.setattr(MS, "update_saves", lambda order, *a, **k: seen.append([n for n, _p in order]) or 0)
    return seen


def test_a_truncated_ini_does_not_drop_a_plugin_the_load_order_file_lists(tmp_path, monkeypatch, capsys):
    data = game(tmp_path, NAMES, NAMES[:2])                      # the ini was cut after A.esp; B and C are still on
    seen = capture(monkeypatch)
    assert MC.main([str(data), "--update-saves"]) == 0           # a real run (not --dry-run)
    assert seen == [NAMES]                                       # nothing omitted
    out = said(capsys)
    assert "fitted to mwdialog_load_order.txt (4 plugins)" in out and "Morrowind.ini lists 2" in out
    assert "missing from it: B.esp, C.esp" in out


def test_a_stale_ini_plugin_that_the_load_order_file_turned_off_is_not_fitted(tmp_path, monkeypatch, capsys):
    data = game(tmp_path, NAMES[:3], NAMES, on_disk=NAMES)       # C.esp is on disk and in the ini, off in the file
    seen = capture(monkeypatch)
    assert MC.main([str(data), "--update-saves", "--dry-run"]) == 0
    assert seen == [NAMES[:3]]
    assert "not in the load order: C.esp" in said(capsys)


def test_a_load_order_file_plugin_missing_from_data_files_refuses_and_names_the_file(tmp_path, monkeypatch, capsys):
    data = game(tmp_path, NAMES + ["Gone.esp"], NAMES)           # the ini looks fine, the real list names a missing plugin
    seen = capture(monkeypatch)
    assert MC.main([str(data), "--update-saves"]) == 2
    out = said(capsys)
    assert seen == [] and "mwdialog_load_order.txt lists names that aren't plugin files in Data Files: Gone.esp" in out
    assert "Nothing was written" in out


def test_a_matching_ini_and_load_order_file_say_nothing_extra(tmp_path, monkeypatch, capsys):
    data = game(tmp_path, NAMES, NAMES)
    seen = capture(monkeypatch)
    assert MC.main([str(data), "--update-saves", "--dry-run"]) == 0
    assert seen == [NAMES] and "fitted to" not in capsys.readouterr().out


def test_without_a_load_order_file_the_ini_list_is_still_used(tmp_path, monkeypatch):
    data = game(tmp_path, None, NAMES[:3])
    seen = capture(monkeypatch)
    assert MC.main([str(data), "--update-saves", "--dry-run"]) == 0
    assert seen == [NAMES[:3]]


def test_the_shared_helper_for_a_wrapper_reads_nothing_into_the_ini_and_writes_nothing(tmp_path):
    data = game(tmp_path, NAMES, NAMES[:1])
    path = LO.MP.state_path(str(tmp_path), LO.LOAD_ORDER_FILE)
    before = (os.path.getmtime(path), (tmp_path / "Morrowind.ini").read_bytes())
    msgs = []
    args = types.SimpleNamespace(data_dir=str(data), ini=None)
    order, rc = LO.game_order_for_saves(args, str(data), log=msgs.append)
    assert rc is None and [n for n, _p in order] == NAMES
    assert (os.path.getmtime(path), (tmp_path / "Morrowind.ini").read_bytes()) == before


def test_an_empty_load_order_file_and_no_ini_refuse(tmp_path):
    data = tmp_path / "Data Files"
    data.mkdir()
    msgs = []
    order, rc = LO.game_order_for_saves(types.SimpleNamespace(data_dir=str(data), ini=None), str(data), log=msgs.append)
    assert order is None and rc == 2 and "no plugin list" in msgs[0] and "Nothing was written" in msgs[0]


def snapshot(tmp_path):
    return {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file() and "game-locks" not in p.parts}


def test_an_empty_load_order_file_refuses_and_writes_nothing(tmp_path, monkeypatch, capsys):
    data = game(tmp_path, ["Base.esm"], ["Base.esm"])          # the ini lists only the master; A..C are on disk
    path = tmp_path / "generated" / LO.LOAD_ORDER_FILE
    if not path.exists():
        path = next(tmp_path.rglob(LO.LOAD_ORDER_FILE))
    path.write_text("")
    for bak in tmp_path.rglob(LO.LOAD_ORDER_FILE + ".bak"):
        bak.write_text("")
    before = snapshot(tmp_path)
    seen = capture(monkeypatch)
    assert MC.main([str(data), "--update-saves"]) == 2           # a real run: refused, not rebuilt from the ini
    assert seen == []
    assert snapshot(tmp_path) == before                         # the order file, its backup and the ini untouched
    assert "lists no plugins and its backup has none either" in said(capsys)


def test_a_folder_or_a_name_listed_twice_is_not_a_plugin(tmp_path, monkeypatch, capsys):
    data = game(tmp_path, ["Base.esm", "Meshes"], None)
    (data / "Meshes").mkdir()
    seen = capture(monkeypatch)
    assert MC.main([str(data), "--update-saves"]) == 2
    assert seen == [] and "aren't plugin files in Data Files: Meshes" in said(capsys)
    MC.write_load_order(str(tmp_path), ["Base.esm", "A.esp", "a.ESP"], "test")
    assert MC.main([str(data), "--update-saves"]) == 2
    assert seen == [] and "lists a.ESP more than once" in said(capsys)
