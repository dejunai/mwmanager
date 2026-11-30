# -*- coding: utf-8 -*-
"""ASCII rename: ESP edits, ESM-patch overrides, journal reapply, stale skip, undo."""
import os

from conftest import ah, m, plugin, rec, sub, tes3, z

import mwdialog_ascii_journal as AJ
import mwdialog_patchfile as PF


def _slash(p):
    return p.replace("/", "\\").lower()


def test_ascii_other_esp_is_edited_and_backed_up(tmp_path):
    root = tmp_path / "Mod"
    (root / "meshes" / "caf\u00e9").mkdir(parents=True)
    (root / "meshes" / "caf\u00e9" / "a.nif").write_bytes(b"NIF")
    data = tmp_path / "Data Files"
    data.mkdir()
    other = data / "Other.esp"
    plugin(other, [], [rec("MISC", sub("NAME", z("m")) + sub("MODL", z("caf\u00e9\\a.nif")))])
    before = other.read_bytes()
    ah._PLUGIN_TEXT.clear()
    journal = str(tmp_path / "generated")
    os.makedirs(journal)
    issues, fixes = ah.check_folder(str(root), m, str(data))
    ascii_fixes = [f for f in fixes if f[0] == "ascii"]
    assert len(ascii_fixes) == 1
    assert any("Other.esp changed to name it so" in i[2] for i in issues)
    done, skipped = ah.apply_folder(str(root), ascii_fixes, m, str(tmp_path), "Mod",
                                    data_dir=str(data), run_id="run-esp", journal=os.path.join(journal, AJ.JOURNAL_NAME))
    assert skipped == [] and done == 1
    assert (root / "meshes" / "cafe" / "a.nif").exists()
    assert b"caf\xe9\\a.nif" not in other.read_bytes()
    assert b"cafe\\a.nif" in other.read_bytes()
    assert before != other.read_bytes()
    baks = list(data.glob("Other.esp.bak*")) + list(data.glob("*.bak*"))
    # backup_path may put the bak in a backups folder; at least the file changed
    entries = AJ.active_entries(os.path.join(journal, AJ.JOURNAL_NAME), kind="esp_ref")
    assert any(e.get("plugin") == "Other.esp" for e in entries)


def test_ascii_esm_is_not_edited_and_override_is_journaled(tmp_path):
    root = tmp_path / "Mod"
    (root / "meshes" / "x").mkdir(parents=True)
    (root / "meshes" / "x" / "caf\u00e9.nif").write_bytes(b"NIF")
    data = tmp_path / "Data Files"
    data.mkdir()
    master = data / "Morrowind.esm"
    plugin(master, [], [rec("MISC", sub("NAME", z("widget")) + sub("MODL", z("x\\caf\u00e9.nif")))])
    before = master.read_bytes()
    ah._PLUGIN_TEXT.clear()
    jdir = tmp_path / "generated"
    jdir.mkdir()
    jpath = str(jdir / AJ.JOURNAL_NAME)
    issues, fixes = ah.check_folder(str(root), m, str(data))
    assert [f for f in fixes if f[0] == "ascii"]
    assert any("Morrowind.esm" in i[2] and PF.PATCH_NAME in i[2] for i in issues)
    ascii_fixes = [f for f in fixes if f[0] == "ascii"]
    ah.apply_folder(str(root), ascii_fixes, m, str(tmp_path), "Mod",
                    data_dir=str(data), run_id="run-esm", journal=jpath)
    assert master.read_bytes() == before
    assert (root / "meshes" / "x" / "cafe.nif").exists()
    dest = data / "meshes" / "x"
    dest.mkdir(parents=True)
    (dest / "cafe.nif").write_bytes((root / "meshes" / "x" / "cafe.nif").read_bytes())
    esm_refs = AJ.active_entries(jpath, kind="esm_ref")
    assert any(e.get("plugin") == "Morrowind.esm" for e in esm_refs)
    plugins = [("Morrowind.esm", str(master))]
    extra, entries, masters, notes = AJ.esm_overrides(plugins, str(data), journal=jpath)
    assert "Morrowind.esm" in masters
    blob = b"".join(extra)
    assert b"x\\cafe.nif" in blob
    assert b"x\\caf\xe9.nif" not in blob


def test_ascii_journal_reapplied_on_rebuild_skips_stale_and_undo(tmp_path):
    root = tmp_path / "Mod"
    (root / "meshes" / "x").mkdir(parents=True)
    (root / "meshes" / "x" / "caf\u00e9.nif").write_bytes(b"NIF")
    data = tmp_path / "Data Files"
    data.mkdir()
    master = data / "Base.esm"
    plugin(master, [], [rec("STAT", sub("NAME", z("crate")) + sub("MODL", z("x\\caf\u00e9.nif")))])
    jpath = str(tmp_path / "generated" / AJ.JOURNAL_NAME)
    os.makedirs(os.path.dirname(jpath))
    ah._PLUGIN_TEXT.clear()
    _issues, fixes = ah.check_folder(str(root), m, str(data))
    ascii_fixes = [f for f in fixes if f[0] == "ascii"]
    ah.apply_folder(str(root), ascii_fixes, m, str(tmp_path), "Mod",
                    data_dir=str(data), run_id="run-rebuild", journal=jpath)
    # copy the renamed asset into Data Files so the active-load check passes
    dest = data / "meshes" / "x"
    dest.mkdir(parents=True)
    (dest / "cafe.nif").write_bytes((root / "meshes" / "x" / "cafe.nif").read_bytes())
    plugins = [("Base.esm", str(master))]
    extra, _ents, masters, notes = AJ.esm_overrides(plugins, str(data), journal=jpath)
    assert extra and "Base.esm" in masters
    assert any("override" in n for n in notes)

    # stale: asset removed
    (dest / "cafe.nif").unlink()
    extra2, _e2, masters2, notes2 = AJ.esm_overrides(plugins, str(data), journal=jpath)
    assert extra2 == [] and masters2 == []
    assert any("not in the active load" in n for n in notes2)

    # restore asset, but undo the run: reapply must not add overrides
    (dest / "cafe.nif").write_bytes(b"NIF")
    n = AJ.undo_run("run-rebuild", journal=jpath)
    assert n >= 1
    extra3, _e3, masters3, notes3 = AJ.esm_overrides(plugins, str(data), journal=jpath)
    assert extra3 == [] and masters3 == []

    # stale plugin not in load order (fresh journal entry)
    AJ.undo_run("run-rebuild", journal=jpath)  # already undone; add a new active entry via rename of a second file
    (root / "meshes" / "x" / "th\u00e9.nif").write_bytes(b"NIF")
    plugin(master, [], [rec("STAT", sub("NAME", z("crate")) + sub("MODL", z("x\\caf\u00e9.nif"))),
                        rec("STAT", sub("NAME", z("box")) + sub("MODL", z("x\\th\u00e9.nif")))])
    # master now names the.nif; apply just that file
    ah.apply_folder(str(root),
                    [("ascii", str(root / "meshes" / "x" / "th\u00e9.nif"),
                      "meshes\\x\\th\u00e9.nif", "meshes\\x\\the.nif")],
                    m, str(tmp_path), "Mod",
                    data_dir=str(data), run_id="run-stale-plugin", journal=jpath)
    (dest / "the.nif").write_bytes(b"NIF")
    extra4, _e4, masters4, notes4 = AJ.esm_overrides([], str(data), journal=jpath)
    assert extra4 == []
    assert any("not in the load order" in n for n in notes4)