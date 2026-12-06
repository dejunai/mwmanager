"""SHA256SUMS.txt and relative ROLLBACK.ps1 for deployment backups."""

import json
import os
import tempfile
import unittest
from pathlib import Path

import major_master_deploy
import mwmanager_backup_manifest as manifest


class BackupManifest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.backup = self.root / "backup"
        self.game = self.root / "Morrowind"
        (self.game / "Data Files").mkdir(parents=True)
        self.backup.mkdir()
        self.payload = self.backup / "pkg" / "0" / "Data Files" / "Replaced.esp"
        self.payload.parent.mkdir(parents=True)
        self.payload.write_bytes(b"old-plugin-bytes")

    def tearDown(self):
        self.tmp.cleanup()

    def test_write_and_hash_check(self):
        dest = "Data Files/Replaced.esp"
        result = manifest.write_backup_manifest(
            self.backup, [(self.payload, dest)], game_dir=self.game)
        self.assertTrue(result["ok"])
        self.assertGreaterEqual(result["checked"], 3)  # payload + map + script
        self.assertTrue((self.backup / "SHA256SUMS.txt").is_file())
        self.assertTrue((self.backup / "ROLLBACK.ps1").is_file())
        mapping = json.loads((self.backup / "restore-map.json").read_text(encoding="utf-8"))
        self.assertEqual(mapping["game_dir_name"], "Morrowind")
        self.assertNotIn("\\", json.dumps(mapping["files"]))
        self.assertEqual(mapping["files"], [
            {"src": "pkg/0/Data Files/Replaced.esp", "dest": dest},
        ])
        # The map must never record an absolute game path.
        raw = (self.backup / "restore-map.json").read_text(encoding="utf-8")
        self.assertNotIn(str(self.game), raw)
        self.assertNotIn(str(self.game).replace("\\", "/"), raw)
        sums = (self.backup / "SHA256SUMS.txt").read_text(encoding="utf-8")
        self.assertIn(manifest.sha256_file(self.payload) + "  pkg/0/Data Files/Replaced.esp\n", sums)
        self.assertIn("  ROLLBACK.ps1\n", sums)
        self.assertIn("  restore-map.json\n", sums)
        self.assertNotIn("SHA256SUMS.txt", sums)
        script = (self.backup / "ROLLBACK.ps1").read_text(encoding="utf-8")
        self.assertIn("$PSScriptRoot", script)
        self.assertIn("-GameDir", script)
        self.assertIn("-DryRun", script)
        self.assertEqual(manifest.verify_backup_manifest(self.backup)["checked"], result["checked"])

    def test_hash_check_detects_tampering(self):
        manifest.write_backup_manifest(self.backup, [(self.payload, "Data Files/Replaced.esp")])
        self.payload.write_bytes(b"tampered")
        with self.assertRaisesRegex(RuntimeError, "mismatch"):
            manifest.verify_backup_manifest(self.backup)

    def test_hash_check_detects_missing_sums_and_script(self):
        empty = self.root / "empty"
        empty.mkdir()
        with self.assertRaises(FileNotFoundError):
            manifest.verify_backup_manifest(empty)
        (empty / "SHA256SUMS.txt").write_text("deadbeef  missing.bin\n", encoding="utf-8")
        with self.assertRaises(FileNotFoundError):
            manifest.verify_backup_manifest(empty)
        (empty / "ROLLBACK.ps1").write_text("# stub\n", encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "missing"):
            manifest.verify_backup_manifest(empty)

    def test_rejects_unsafe_destinations_and_sum_paths(self):
        with self.assertRaises(ValueError):
            manifest.write_backup_manifest(self.backup, [(self.payload, r"C:\Games\Morrowind\Data Files\x.esp")])
        with self.assertRaises(ValueError):
            manifest.write_backup_manifest(self.backup, [(self.payload, "../outside.esp")])
        outside = self.root / "outside.esp"
        outside.write_bytes(b"nope")
        with self.assertRaises(ValueError):
            manifest.write_backup_manifest(self.backup, [(outside, "Data Files/x.esp")])

    def test_write_manifest_if_present_skips_empty_and_missing(self):
        missing = self.root / "no-such-backup"
        self.assertIsNone(manifest.write_manifest_if_present(missing))
        vacant = self.root / "vacant"
        vacant.mkdir()
        self.assertIsNone(manifest.write_manifest_if_present(vacant))
        result = manifest.write_manifest_if_present(self.backup)
        self.assertTrue(result["ok"])
        self.assertEqual(result["files"], 1)

    def test_finalize_uses_operations_and_records_game_relative_dest(self):
        operations = [{
            "kind": "link",
            "source": str(self.root / "staged" / "Replaced.esp"),
            "target": str(self.game / "Data Files" / "Replaced.esp"),
            "backup": str(self.payload),
        }]
        result = major_master_deploy._finalize_deployment_backup(
            self.backup, operations, self.game / "Data Files")
        self.assertTrue(result["ok"])
        mapping = json.loads((self.backup / "restore-map.json").read_text(encoding="utf-8"))
        self.assertEqual(mapping["files"][0]["dest"], "Data Files/Replaced.esp")
        manifest.verify_backup_manifest(self.backup)

    def test_finalize_skips_when_nothing_was_backed_up(self):
        vacant = self.root / "unused-backup-id"
        self.assertIsNone(major_master_deploy._finalize_deployment_backup(
            vacant, [], self.game / "Data Files"))
        self.assertFalse(vacant.exists())

    def test_deploy_commit_sites_write_the_manifest(self):
        source = Path(major_master_deploy.__file__).read_text(encoding="utf-8")
        self.assertIn("def _finalize_deployment_backup(", source)
        calls = [line for line in source.splitlines()
                 if line.strip() == "_finalize_deployment_backup(backup_root, operations, data_dir)"]
        self.assertEqual(len(calls), 2)

    @unittest.skipUnless(os.name == "nt", "ROLLBACK.ps1 is invoked with PowerShell")
    def test_rollback_script_dry_run_lists_the_destination(self):
        import subprocess
        manifest.write_backup_manifest(
            self.backup, [(self.payload, "Data Files/Replaced.esp")], game_dir=self.game)
        completed = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
             "-File", str(self.backup / "ROLLBACK.ps1"),
             "-GameDir", str(self.game), "-DryRun"],
            check=False, capture_output=True, text=True,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("would restore Data Files/Replaced.esp", completed.stdout)
        # Dry-run must not write the game folder.
        self.assertFalse((self.game / "Data Files" / "Replaced.esp").exists())


if __name__ == "__main__":
    unittest.main()
