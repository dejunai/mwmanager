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
