"""--remove-generated (and --full's reset) says how many stand-ins of each kind it removed."""
import os
import types

import mwdialog_generated as G


def test_removed_stand_ins_are_counted_by_kind(tmp_path, capsys):
    game = tmp_path / "Morrowind"
    data = game / "Data Files"
    entries = {}
    for rel in ("Sound\\a.wav", "Sound\\b.wav", "Music\\c.mp3", "Textures\\d.dds", "Icons\\e.dds"):
        full = data / rel
        full.parent.mkdir(parents=True, exist_ok=True)
        full.write_bytes(b"x" * 4)
        entries[rel.lower()] = (rel, "4", "Mod.esp")
    rec = G.MP.state_path(str(game), G.GENERATED_RECORD)
    os.makedirs(os.path.dirname(rec), exist_ok=True)
    G.write_generated_record(rec, entries)
    G.run_remove_generated(types.SimpleNamespace(data_dir=str(data), dry_run=False))
    out = capsys.readouterr().out
    assert "5 previously generated file(s) removed: 2 sounds, 1 icons, 1 music, 1 textures." in out
    assert not (data / "Sound" / "a.wav").exists()
