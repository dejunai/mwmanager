"""Open issue 7: only a move that renamed something makes the asset check scan its mod again. An empty-folder
removal or a max_path_too_long.txt list counts as done (progress) but not as a rename."""
import inspect

from conftest import vt


def test_only_real_renames_are_reported(tmp_path, monkeypatch):
    monkeypatch.setattr(vt, "JOURNAL", str(tmp_path / "journal.jsonl"))
    staging = tmp_path / "staging"
    (staging / "TD" / "Empty").mkdir(parents=True)
    (staging / "TD" / "Textures").mkdir()
    (staging / "TD" / "Textures" / "a.dds").write_bytes(b"x")
    lst = staging / "TD" / "max_path_too_long.txt"
    monkeypatch.setitem(vt.LIST_TEXT, str(lst).lower(), None)
    moves = [(str(staging / "TD" / "Empty"), None, "empty folder"),
             (str(lst), str(lst), "list"),
             (str(staging / "TD" / "Textures" / "a.dds"), str(staging / "TD" / "Off" / "a.dds"), "moved")]
    progress, renamed = [], []
    assert vt.apply(moves, str(staging), progress, None, renamed) == []
    assert sorted(progress) == [0, 1, 2] and renamed == [2]
    assert (staging / "TD" / "Off" / "a.dds").exists()


def test_the_post_move_scan_uses_the_renames():
    src = inspect.getsource(vt.run_apply) if hasattr(vt, "run_apply") else inspect.getsource(vt)
    assert 'for i in st["renamed"]}' in src
