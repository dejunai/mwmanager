"""Open issue 8: a file hard-linked into both the payload and Extras of one package is repaired in place through
one name; the other name's original is kept too, and --undo puts both back."""
import os
import types

import pytest

from conftest import vt


def test_undo_restores_both_names_of_a_linked_file(tmp_path, monkeypatch):
    monkeypatch.setattr(vt, "JOURNAL", str(tmp_path / "state" / "journal.jsonl"))
    root = tmp_path / "staging" / "TD"
    (root / "Textures").mkdir(parents=True)
    (root / "Extras" / "Textures").mkdir(parents=True)
    a, alias = root / "Textures" / "a.dds", root / "Extras" / "Textures" / "a.dds"
    a.write_bytes(b"original")
    try:
        os.link(a, alias)
    except OSError as e:
        pytest.skip(f"no hard links here: {e}")
    args = types.SimpleNamespace(staging=str(root.parent), _audit=str(tmp_path / "run"), _journal_extra={})
    aj = vt.AssetJournal(args)
    tok = aj.begin("TD", str(root), [str(a)])
    with open(a, "r+b") as f:                     # a repair in place: both names change
        f.write(b"repaired")
    aj.end(tok)
    assert alias.read_bytes() == b"repaired"
    assert "asset_unbacked" not in (tmp_path / "state" / "journal.jsonl").read_text(encoding="utf-8")
    assert vt.undo() == 0
    assert a.read_bytes() == b"original" and alias.read_bytes() == b"original"
