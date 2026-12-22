"""Regression coverage for the December MWManager issue review."""
import hashlib
import json
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

import mock_fomod as fomod
import mwmanager_upstream


def test_renamed_fomod_file_and_missing_source(tmp_path):
    source = tmp_path / "a.nif"
    source.write_bytes(b"mesh")
    xml = ET.fromstring(r'<files><file source="a.nif" destination="Meshes\b.nif"/><file source="missing.nif" destination="Meshes"/></files>')
    missing = []
    result = fomod._fomod_payload(tmp_path, xml, missing=missing)
    assert list(result.values()) == [source]
    assert Path(next(iter(result))).parts == ("Meshes", "b.nif")
    assert missing == ["missing.nif"]


def test_fomod_root_and_config_docs(tmp_path):
    config = tmp_path / "fomod"
    config.mkdir()
    (tmp_path / "Readme.txt").write_text("Root readme")
    (config / "Notes.txt").write_text("Config readme")
    assert "Root readme" in fomod._read_docs([tmp_path], root_only=True)
    assert "Config readme" in fomod._read_docs([config], root_only=True)


def test_invalid_fomod_reports_package(tmp_path):
    import pytest
    config = tmp_path / "fomod"
    config.mkdir()
    (config / "ModuleConfig.xml").write_text("<invalid")
    with pytest.raises(fomod.OptionsCancelled, match="cannot read FOMOD"):
        fomod._discover_fomod(tmp_path, set())


def test_inferred_required_group_cannot_replay_empty():
    records = [{"key": "a", "number": 1}, {"key": "b", "number": 1}]
    assert fomod._empty_required_groups(records, set()) == {"bain:01"}
    assert not fomod._empty_required_groups(records, {"b"})


def test_composed_cell_and_master_journal_routes():
    scanner = mwmanager_upstream.compose()
    import mwdialog_cellfix as cellfix
    import mwdialog_masters as masters
    import mwdialog_patchfile as patchfile
    assert cellfix.conflict_rule_backup_path is scanner.conflict_rule_backup_path
    assert masters.write_plugin_bytes is scanner.write_plugin_bytes
    assert patchfile.write_plugin_bytes is scanner.write_plugin_bytes
    assert Path(cellfix.CELL_CONFLICTS_FILE).parent == Path(scanner.OUTPUT_DIR)
    assert Path(scanner.COPIES_REMOVED_FILE).parent == Path(scanner.OUTPUT_DIR)


def test_tidy_asset_undo_restores_original(tmp_path):
    tidy = mwmanager_upstream.compose_tidy()
    staging = tmp_path / "staging"
    package = staging / "Package"
    package.mkdir(parents=True)
    asset = package / "asset.dds"
    backup = tmp_path / "original.dds"
    asset.write_bytes(b"new")
    backup.write_bytes(b"original")
    digest = lambda data: hashlib.sha256(data).hexdigest()
    journal = tmp_path / "journal.jsonl"
    entries = [
        {"run": "test", "staging": str(staging)},
        {"asset": str(asset), "backup": str(backup), "before": digest(b"original"), "mod": "Package"},
        {"asset_after": str(asset), "after": digest(b"new")},
    ]
    journal.write_text("".join(json.dumps(entry) + "\n" for entry in entries), encoding="utf-8")
    with mock.patch.object(tidy, "JOURNAL", str(journal)), mock.patch.object(tidy, "OUTPUT_DIR", str(tmp_path)):
        assert tidy.undo(str(staging), plugin="Package") == 0
    assert asset.read_bytes() == b"original"


def test_manager_reports_interrupted_plugin_writes(tmp_path, capsys):
    scanner = mwmanager_upstream.compose()
    data = tmp_path / "Data Files"
    data.mkdir()
    temp = data / "Foo.esp.k3j9x_2a.mwdtmp"
    temp.write_bytes(b"partial")
    with mock.patch("mwmanager_gamestate.use_game", return_value=None), \
            mock.patch.object(scanner, "_ensure_vortex_paths"), \
            mock.patch.object(scanner, "run_save_update", return_value=0), \
            mock.patch.object(scanner, "MAIN_DEPTH", 1), \
            mock.patch.object(scanner, "TOP_ARGS", None):
        assert scanner._main([str(data), "--update-saves", "--dry-run", "--no-vortex"]) == 0
    warning = capsys.readouterr().err
    assert "Foo.esp.k3j9x_2a.mwdtmp" in warning
    assert "the plugin itself is missing" in warning
    assert temp.read_bytes() == b"partial"


def test_composed_strict_guard_still_reaches_writer(tmp_path):
    import pytest
    scanner = mwmanager_upstream.compose()
    path = tmp_path / "Active.esp"
    path.write_bytes(b"original")
    args = type("Args", (), {"preserve_saves": "strict"})()
    with mock.patch.object(scanner, "TOP_ARGS", args), mock.patch.object(scanner, "MAIN_DEPTH", 1):
        with pytest.raises(OSError, match="preserve-saves=strict"):
            scanner.write_plugin_bytes(str(path), b"new")
    assert path.read_bytes() == b"original"


def _cross_platform_patch(tes3, path):
    import struct
    header = tes3.pack_sub("HEDR", bytes(300))
    for name in ("Base.esm", "Mod.omwaddon", "Mod.esp"):
        header += tes3.pack_sub("MAST", name.encode() + b"\0")
        header += tes3.pack_sub("DATA", struct.pack("<Q", 16))
    cell = tes3.pack_sub("NAME", b"Test Cell\0") + tes3.pack_sub("DATA", struct.pack("<Iii", 1, 0, 0))
    for index, ref in [(2, 5), (3, 6), (1, 7)]:
        cell += tes3.pack_sub("FRMR", struct.pack("<I", (index << 24) | ref))
        cell += tes3.pack_sub("NAME", b"item\0")
    data = b"TES3" + struct.pack("<III", len(header), 0, 0) + header
    data += b"CELL" + struct.pack("<III", len(cell), 0, 0) + cell
    path.write_bytes(data)
    return data


def test_cross_platform_patch_dependency_and_staged_rewrite(tmp_path):
    import struct
    import mwdialog_tes3 as tes3
    from plugin_install import deduplicate_and_order
    tidy = mwmanager_upstream.compose_tidy()
    stage = tmp_path / "staging"
    pkg = stage / "Package"
    pkg.mkdir(parents=True)
    patch = pkg / "Patch.esp"
    original = _cross_platform_patch(tes3, patch)
    assert fomod._plugin_masters(patch) == {"base.esm", "mod.esp"}
    items = deduplicate_and_order([{"archive": "Patch.zip", "plugins": ["Patch.esp"], "rank": (0,),
                                    "plugin_masters": {"Patch.esp": ["Base.esm", "Mod.omwaddon", "Mod.esp"]}}],
                                  {"Base.esm", "Mod.esp"}, tmp_path)
    assert not items[0].get("blocked", False)
    with mock.patch.object(tidy, "CONVERTED_ADDONS", {}):
        assert tidy.update_omwaddon_masters(str(stage), apply_changes=False, only=["Package"]) == 1
    assert patch.read_bytes() == original
    rewritten, changes = tidy._rewrite_masters(original, {"mod.omwaddon": "Mod.esp"})
    assert changes == [("Mod.omwaddon", "Mod.esp")]
    recs = list(tes3.iter_records(rewritten))
    masters = [tes3.cstr(value) for name, value in tes3.iter_subs(recs[0][3]) if name == "MAST"]
    refs = [struct.unpack("<I", value)[0] for name, value in tes3.iter_subs(recs[1][3]) if name == "FRMR"]
    assert masters == ["Base.esm", "Mod.esp"]
    assert [(v >> 24, v & 0xffffff) for v in refs] == [(2, 5), (2, 6), (1, 7)]
    assert tidy._rewrite_masters(rewritten, {"mod.omwaddon": "Mod.esp"}) == (rewritten, [])

    import os
    other_pkg = stage / "Other"
    other_pkg.mkdir()
    other = other_pkg / "Other.esp"
    _cross_platform_patch(tes3, other)
    hardlink = tmp_path / "original-link.esp"
    os.link(patch, hardlink)
    with mock.patch.object(tidy, "CONVERTED_ADDONS", {}), \
            mock.patch.object(tidy, "JOURNAL", str(tmp_path / "tidy-journal.jsonl")), \
            mock.patch.object(tidy, "TIDY_BACKUP_CACHE", str(tmp_path / "backup-cache.json")), \
            mock.patch.object(tidy, "_TIDY_BACKUP_CACHE_DATA", None), \
            mock.patch.object(tidy, "OUTPUT_DIR", str(tmp_path)):
        assert tidy.update_omwaddon_masters(str(stage), apply_changes=True, only=["Package"]) == 1
        assert patch.read_bytes() == rewritten
        assert hardlink.read_bytes() == original
        assert other.read_bytes() == original
        assert tidy.undo(str(stage), plugin="Package") == 0
        assert patch.read_bytes() == original


def test_openmw_aliases_only_apply_to_explicit_unambiguous_twins():
    from core_addons import duplicate_openmw_master_aliases
    assert duplicate_openmw_master_aliases(["mod.omwaddon"]) == {}
    assert duplicate_openmw_master_aliases(["mod.omwaddon", "mod.esp", "mod.esm"]) == {}
    assert duplicate_openmw_master_aliases(["Mod.omwaddon", "Mod.esp"]) == {"mod.omwaddon": "Mod.esp"}


def test_cross_platform_live_fix_is_journaled_and_rollback_restores_original(tmp_path):
    from types import SimpleNamespace
    import struct
    import mwmanager_journal
    scanner = mwmanager_upstream.compose()
    import mwdialog_tes3 as tes3
    manager = tmp_path / "manager"
    manager.mkdir()
    game = tmp_path / "game"
    data = game / "Data Files"
    data.mkdir(parents=True)
    base = data / "Base.esm"
    mod = data / "Mod.esp"
    for path in (base, mod):
        path.write_bytes(b"TES3" + struct.pack("<III", 0, 0, 0))
    patch = data / "Patch.esp"
    original = _cross_platform_patch(tes3, patch)
    (game / "Morrowind.ini").write_text("[Game Files]\nGameFile0=Base.esm\nGameFile1=Mod.esp\nGameFile2=Patch.esp\n")
    with mwmanager_upstream.use_manager_dir(manager):
        journal = mwmanager_journal.Journal(manager / "journal")
        journal.capture_baseline(game)
        args = SimpleNamespace(data_dir=str(data), only=None, dry_run=False,
                               fix_log=str(manager / "fix.log"), preserve_saves=None)
        order = [(path.name, str(path)) for path in (base, mod, patch)]
        assert scanner.fix_omwaddon_masters(args, order) == 1
        assert b"Mod.omwaddon" not in patch.read_bytes()
        entries, problems = journal.entries()
        assert not problems
        assert any(e["path"] == "Data Files/Patch.esp" and e["tag"] == "plugin-write" for e in entries)
        plan = journal.plan_rollback(game)
        assert not plan["refuse"] and not plan["unexplained"]
        journal.execute_rollback(game, plan)
        assert patch.read_bytes() == original


def test_lua_mentions_exclude_archived_scripts_in_composed_layers(tmp_path):
    scanner = mwmanager_upstream.compose()
    import mwdialog_redundant as redundant
    assert redundant.lua_mentions is scanner.lua_mentions
    data = tmp_path / "Data Files"
    files = {
        "MWSE/mods/Bard/main.lua": 'local response = "LiveId"; tes3.isModActive("Bard.esp")',
        "MWSE/mods/Bard/own_data.json": '{"response": "JsonId"}',
        "MWSE/backups/mods/Old/main.lua": 'local response = "RetiredId"; local plugin = "Old.esp"',
        "MWSE/logs/trace.lua": 'local x = "LoggedId"',
        "MWSE/config/cache.json": '{"response": "CachedId"}',
        "Bard-metadata.toml": 'depends = ["Base.esm"]',
    }
    for rel, text in files.items():
        path = data / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    names, ids = scanner.lua_mentions(str(data))
    assert names == {"bard.esp", "base.esm"}
    assert {"liveid", "jsonid", "own_data"} <= ids
    assert not {"retiredid", "loggedid", "cachedid"} & ids


def test_composed_scan_keeps_active_lua_named_dialogue_id(tmp_path):
    import struct
    from types import SimpleNamespace
    from test_catalog_identity import plugin, record, sub
    from mwdialog_multipatch import hidden_line_moves

    scanner = mwmanager_upstream.compose()
    data = tmp_path / "Data Files"
    data.mkdir()
    actor = record(b"NPC_", sub(b"NAME", b"ulvil\0"), sub(b"FNAM", b"Someone\0"))
    cell = record(b"CELL", sub(b"NAME", b"Town, Home\0"), sub(b"DATA", struct.pack("<Iii", 1, 0, 0)),
                  sub(b"FRMR", struct.pack("<I", 1)), sub(b"NAME", b"ulvil\0"),
                  sub(b"DATA", struct.pack("<6f", 0, 0, 0, 0, 0, 0)))
    dial = record(b"DIAL", sub(b"NAME", b"proposal\0"), sub(b"DATA", b"\0"))

    def info(iid, actor_id=None):
        subs = [sub(b"INAM", iid + b"\0"), sub(b"PNAM", b"\0"), sub(b"NNAM", b"\0"),
                sub(b"DATA", struct.pack("<B3xibbbx", 0, 0, -1, -1, -1))]
        if actor_id:
            subs.append(sub(b"ONAM", actor_id + b"\0"))
        subs.append(sub(b"NAME", b"Hello."))
        return record(b"INFO", *subs)

    plugin(data / "a.esp", actor, cell, dial, info(b"1", b"ulvil"))
    plugin(data / "b.esp", dial, info(b"9"))
    plugins = [(name, str(data / name)) for name in ("a.esp", "b.esp")]
    live = data / "MWSE/mods/Bard/main.lua"
    archived = data / "MWSE/backups/mods/Retired/main.lua"
    for path in (live, archived):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('local response = "9"', encoding="utf-8")
    manager = tmp_path / "manager"
    manager.mkdir()
    args = SimpleNamespace(data_dir=str(data), no_sounds=True, dry_run=True, plugins=["a.esp", "b.esp"],
                           asset_check=False, fix=False, openmw_cfg=None)
    with mwmanager_upstream.use_manager_dir(manager):
        report = scanner.Report()
        world = scanner.scan(args, plugins, [], [str(data)], report)
        assert "9" in world.lua_ids
        assert not world.hidden_moves
        assert not [issue for issue in report.issues if "never shown" in issue[4]]
        entries = []
        hidden_line_moves(world, plugins, entries)
        assert not entries
        live.unlink()
        report = scanner.Report()
        world = scanner.scan(args, plugins, [], [str(data)], report)
        assert "9" not in world.lua_ids
        assert any(issue[3] == "1" and "never shown" in issue[4] for issue in report.issues)
        assert world.hidden_moves


def test_sort_and_remove_unused_masters_both_run_in_manager(tmp_path, monkeypatch):
    import struct
    import mwdialog_tes3 as tes3

    scanner = mwmanager_upstream.compose()
    manager = tmp_path / "manager"
    manager.mkdir()
    data = tmp_path / "game" / "Data Files"
    data.mkdir(parents=True)
    (data.parent / "Morrowind.ini").write_text("[Game Files]\nGameFile0=Base.esm\n")
    header = tes3.pack_sub("HEDR", struct.pack("<fI32s256sI", 1.3, 1, b"", b"", 0))
    (data / "Base.esm").write_bytes(b"TES3" + struct.pack("<III", len(header), 0, 0) + header)
    called = []
    monkeypatch.setattr(scanner, "run_sort", lambda args, plugins: called.append("sort"))
    monkeypatch.setattr(scanner, "run_remove_unused_masters",
                        lambda args, plugins, only=None: (called.append("unused"), {})[1])
    monkeypatch.setattr(scanner, "scan", lambda args, plugins, bsas, data_dirs, report: scanner.World(report))
    with mwmanager_upstream.use_manager_dir(manager):
        rc = scanner.main([str(data), "--sort", "--remove-unused-masters", "--no-follow-up",
                           "--no-vortex", "--no-archive-lookup", "--no-sounds", "--dry-run"])
    assert rc == 0
    assert called == ["sort", "unused"]


def test_source_paths_and_manager_prompt_protocol_remain_independent(monkeypatch):
    import io
    import sys
    from types import SimpleNamespace
    import mwdialog_console as console
    import mwdialog_paths as paths

    scanner = mwmanager_upstream.compose()
    monkeypatch.delenv("CONFLICT_TOOLS_GUI", raising=False)
    monkeypatch.setenv("MWMANAGER_CONFLICT_GUI", "1")
    monkeypatch.setattr(sys, "stdin", io.StringIO("y\n"))
    monkeypatch.setattr(sys, "stdout", io.StringIO())
    assert not console.is_gui_mode()
    assert not console.stdin_interactive()
    assert scanner.cell_conflicts_interactive(SimpleNamespace(dry_run=False, no_interactive=False))
    assert not scanner.cell_conflicts_interactive(SimpleNamespace(dry_run=True, no_interactive=False))
    assert Path(paths.tool_dir()) == Path(scanner.__file__).resolve().parent
    assert paths.find_system_python() == [sys.executable]


def test_releasing_delegated_game_locks_does_not_close_a_missing_handle(monkeypatch):
    import mwdialog_paths as paths
    own = paths._tool_lock_file()
    inherited = "inherited-game.lock"
    own_handle = mock.Mock()
    monkeypatch.setattr(paths, "_RUN_LOCKS", {own: own_handle, inherited: None})
    monkeypatch.setattr(paths, "_DELEGATED_LOCKS", {inherited})
    paths.release_game_locks()
    assert paths._RUN_LOCKS == {own: own_handle}
    assert not paths._DELEGATED_LOCKS
    own_handle.close.assert_not_called()
