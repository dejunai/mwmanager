"""Byte-identical files from a second deployment are recorded as a second provider instead of being relinked."""
import json
import os
import shutil
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import deploy_sharing
import major_master_deploy
import plugin_install
from mwmanager_journal import Journal
from workflow_safety import DurableTransaction


def put(root, rel, data):
    path = Path(root) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def esm():
    return struct.pack("<4sIII", b"TES3", 0, 0, 0)


class SharedProviderTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.game = self.root / "game"
        self.data = self.game / "Data Files"
        put(self.game, "Morrowind.ini", b"[Game Files]\n")
        put(self.data, "Sound/Vo/line.mp3", b"original voice")
        for name in ("catalog.py", "schema.sql"):
            target = self.root / "database" / name
            target.parent.mkdir(exist_ok=True)
            shutil.copy2(ROOT / "database" / name, target)
        self.journal = Journal(self.root / "journal")
        self.journal.capture_baseline(self.game)

    def target(self, rel="Sound/Vo/line.mp3"):
        return self.data / rel

    def deploy(self, name, files, *, providers=True):
        package = self.root / "staging" / "plugins" / name
        for rel, data in files.items():
            put(package, rel, data)
        state = plugin_install._read_deployment_state(self.root, strict=True)
        index = deploy_sharing.ProviderIndex(self.root, state) if providers else None
        tx = DurableTransaction(self.root / "transactions" / "plugin-deploy", [self.root]).begin()
        linked, skipped, operations = plugin_install.deploy_package(
            package, self.data, name, transaction=tx, providers=index)
        entry = plugin_install.record_deployment(self.root, {}, package, operations, [], [], self.data, state=state)
        plugin_install._write_deployment_state(self.root, state)
        tx.commit()
        return package, entry["id"], (linked, skipped), entry

    def remove(self, *ids):
        return plugin_install.remove_deployments(self.root, self.data, set(ids))

    def assert_journal_matches_disk(self):
        report = self.journal.verify(self.game, against="deployed", full_hash=True)
        self.assertTrue(report["ok"], report)

    def assert_full_rollback_restores_baseline(self):
        plan = self.journal.plan_rollback(self.game)
        self.assertEqual(plan["refuse"], [])
        self.journal.execute_rollback(self.game, plan)
        self.assertEqual(self.target().read_bytes(), b"original voice")
        self.assertFalse(self.target("Sound/Vo/other.mp3").exists())

    def test_identical_file_is_a_second_provider_and_leaves_the_first_link(self):
        first, first_id, _, _ = self.deploy("Voices A", {"Sound/Vo/line.mp3": b"voice"})
        second, _, counts, entry = self.deploy("Voices B", {"Sound/Vo/line.mp3": b"voice",
                                                            "Sound/Vo/other.mp3": b"new"})
        self.assertEqual(counts, (1, 1))
        self.assertTrue(os.path.samefile(first / "Sound/Vo/line.mp3", self.target()))
        shared = [op for op in entry["operations"] if op.get("shared")]
        self.assertEqual([op["shared"] for op in shared], [{"ledger": "plugin", "id": first_id}])
        self.assertIsNone(shared[0]["backup"])
        self.assertFalse((second / "Off").exists())     # nothing moved aside
        self.assert_journal_matches_disk()
        self.assert_full_rollback_restores_baseline()

    def test_same_size_different_bytes_and_no_ledger_relink_as_before(self):
        first, _, _, _ = self.deploy("Voices A", {"Sound/Vo/line.mp3": b"voice"})
        second, _, counts, entry = self.deploy("Voices B", {"Sound/Vo/line.mp3": b"VOICE"})
        self.assertEqual(counts, (1, 0))
        self.assertTrue(os.path.samefile(second / "Sound/Vo/line.mp3", self.target()))
        third, _, counts, entry = self.deploy("Voices C", {"Sound/Vo/line.mp3": b"VOICE"}, providers=False)
        self.assertEqual(counts, (1, 0))
        self.assertFalse(any(op.get("shared") for op in entry["operations"]))
        self.assertTrue(os.path.samefile(third / "Sound/Vo/line.mp3", self.target()))

    def test_edited_first_link_is_not_shared(self):
        self.deploy("Voices A", {"Sound/Vo/line.mp3": b"voice"})
        os.utime(self.target(), ns=(1, 1))              # changed since its deployment
        second, _, counts, _ = self.deploy("Voices B", {"Sound/Vo/line.mp3": b"voice"})
        self.assertEqual(counts, (1, 0))
        self.assertTrue(os.path.samefile(second / "Sound/Vo/line.mp3", self.target()))

    def test_removing_the_second_provider_keeps_the_first_providers_file(self):
        first, _, _, _ = self.deploy("Voices A", {"Sound/Vo/line.mp3": b"voice"})
        _second, second_id, _, _ = self.deploy("Voices B", {"Sound/Vo/line.mp3": b"voice",
                                                             "Sound/Vo/other.mp3": b"new"})
        result = self.remove(second_id)
        self.assertEqual((result["removed"], result["handed_over"]), (1, 0))
        self.assertTrue(os.path.samefile(first / "Sound/Vo/line.mp3", self.target()))
        self.assertFalse(self.target("Sound/Vo/other.mp3").exists())
        self.assert_journal_matches_disk()
        self.assert_full_rollback_restores_baseline()

    def test_removing_the_first_provider_hands_the_file_and_its_backup_to_the_second(self):
        _first, first_id, _, _ = self.deploy("Voices A", {"Sound/Vo/line.mp3": b"voice"})
        second, second_id, _, _ = self.deploy("Voices B", {"Sound/Vo/line.mp3": b"voice"})
        third, third_id, _, _ = self.deploy("Voices C", {"Sound/Vo/line.mp3": b"voice"})
        result = self.remove(first_id)
        self.assertEqual(result["handed_over"], 1)
        self.assertTrue(os.path.samefile(third / "Sound/Vo/line.mp3", self.target()))
        state = plugin_install._read_deployment_state(self.root)
        records = {entry["id"]: entry["operations"][0] for entry in state["deployments"]}
        self.assertNotIn("shared", records[third_id])
        self.assertEqual(Path(records[third_id]["backup"]).read_bytes(), b"original voice")
        self.assertTrue(Path(records[third_id]["backup"]).is_relative_to(third))
        self.assertEqual(records[second_id]["shared"], {"ledger": "plugin", "id": third_id})
        self.assert_journal_matches_disk()

        result = self.remove(third_id)                  # the remaining provider takes it over again
        self.assertEqual(result["handed_over"], 1)
        self.assertTrue(os.path.samefile(second / "Sound/Vo/line.mp3", self.target()))
        self.assert_journal_matches_disk()
        self.remove(second_id)                          # the last provider restores the original
        self.assertEqual(self.target().read_bytes(), b"original voice")
        self.assertEqual(plugin_install._read_deployment_state(self.root)["deployments"], [])
        self.assert_journal_matches_disk()

    def test_removing_both_providers_together_restores_the_original(self):
        _first, first_id, _, _ = self.deploy("Voices A", {"Sound/Vo/line.mp3": b"voice"})
        _second, second_id, _, _ = self.deploy("Voices B", {"Sound/Vo/line.mp3": b"voice"})
        result = self.remove(first_id, second_id)
        self.assertEqual(result["handed_over"], 0)
        self.assertEqual(self.target().read_bytes(), b"original voice")

    def test_full_rollback_after_a_handoff_restores_the_original(self):
        _first, first_id, _, _ = self.deploy("Voices A", {"Sound/Vo/line.mp3": b"voice"})
        self.deploy("Voices B", {"Sound/Vo/line.mp3": b"voice", "Sound/Vo/other.mp3": b"new"})
        self.remove(first_id)
        self.assert_journal_matches_disk()
        self.assert_full_rollback_restores_baseline()

    def test_failed_handoff_rolls_the_removal_back(self):
        first, first_id, _, _ = self.deploy("Voices A", {"Sound/Vo/line.mp3": b"voice"})
        self.deploy("Voices B", {"Sound/Vo/line.mp3": b"voice"})
        before = (self.root / "plugin_deployments.json").read_bytes()
        with mock.patch.object(plugin_install, "_journal_removal", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.remove(first_id)
        self.assertTrue(os.path.samefile(first / "Sound/Vo/line.mp3", self.target()))
        backup = Path(json.loads(before)["deployments"][0]["operations"][0]["backup"])
        self.assertEqual(backup.read_bytes(), b"original voice")
        self.assertEqual((self.root / "plugin_deployments.json").read_bytes(), before)

    def test_edited_first_provider_is_set_aside_and_the_second_takes_over(self):
        _first, first_id, _, _ = self.deploy("Voices A", {"Sound/Vo/line.mp3": b"voice"})
        second, _, _, _ = self.deploy("Voices B", {"Sound/Vo/line.mp3": b"voice"})
        os.utime(self.target(), ns=(1, 1))
        result = self.remove(first_id)
        self.assertEqual(result["handed_over"], 1)
        self.assertEqual(len(result["altered"]), 1)
        self.assertTrue(os.path.samefile(second / "Sound/Vo/line.mp3", self.target()))

    def test_major_master_removal_hands_identical_files_to_the_plugin(self):
        masters = self.root / "staging" / "major_masters" / "Voices Master"
        put(masters, "Voices.esm", esm())
        put(masters, "Sound/Vo/line.mp3", b"voice")
        with mock.patch.object(sys, "path", list(sys.path)), mock.patch.dict(sys.modules):
            major_master_deploy.deploy(masters.parent, self.data, self.root, ["Voices.esm"])
        self.assertTrue(os.path.samefile(masters / "Sound/Vo/line.mp3", self.target()))
        plugin, plugin_id, counts, entry = self.deploy("Voices B", {"Sound/Vo/line.mp3": b"voice"})
        self.assertEqual(counts, (0, 1))
        self.assertEqual(entry["operations"][0]["shared"], {"ledger": "major-master"})
        self.assert_journal_matches_disk()

        result = major_master_deploy.remove_deployed(masters.parent, self.data, self.root)
        self.assertEqual((result["handed_over"], result["pending"]), (1, 0))
        self.assertFalse((self.data / "Voices.esm").exists())
        self.assertTrue(os.path.samefile(plugin / "Sound/Vo/line.mp3", self.target()))
        operation = plugin_install._read_deployment_state(self.root)["deployments"][0]["operations"][0]
        self.assertNotIn("shared", operation)
        self.assertEqual(Path(operation["backup"]).read_bytes(), b"original voice")
        self.assert_journal_matches_disk()

        self.remove(plugin_id)
        self.assertEqual(self.target().read_bytes(), b"original voice")
        self.assert_journal_matches_disk()

    def test_major_master_removal_without_a_second_provider_is_unchanged(self):
        masters = self.root / "staging" / "major_masters" / "Voices Master"
        put(masters, "Voices.esm", esm())
        put(masters, "Sound/Vo/line.mp3", b"voice")
        with mock.patch.object(sys, "path", list(sys.path)), mock.patch.dict(sys.modules):
            major_master_deploy.deploy(masters.parent, self.data, self.root, ["Voices.esm"])
        result = major_master_deploy.remove_deployed(masters.parent, self.data, self.root)
        self.assertEqual(result["handed_over"], 0)
        self.assertEqual(self.target().read_bytes(), b"original voice")

    def test_redeploying_a_package_keeps_its_backup_record(self):
        deployments = []
        first = {"id": "a", "archive": "x.7z", "operations": [
            {"target_relative": "Sound/a.mp3", "backup": "B", "backup_relative": "Off/B"}]}
        plugin_install._merge_redeployment(deployments, first)
        plugin_install._merge_redeployment(deployments, {"id": "b", "archive": "x.7z", "operations": [
            {"target_relative": "Sound/a.mp3", "backup": None, "shared": {"ledger": "plugin", "id": "z"}}]})
        self.assertEqual(deployments[0]["operations"][0]["backup"], "B")
        plugin_install._merge_redeployment(deployments, {"id": "c", "archive": "y.7z", "operations": [
            {"target_relative": "Sound/a.mp3", "backup": None, "shared": {"ledger": "plugin", "id": "z"}}]})
        plugin_install._merge_redeployment(deployments, {"id": "d", "archive": "y.7z", "operations": [
            {"target_relative": "Sound/a.mp3", "backup": "C", "backup_relative": "Off/C"}]})
        self.assertEqual(deployments[1]["operations"][0]["backup"], "C")


if __name__ == "__main__":
    unittest.main()
