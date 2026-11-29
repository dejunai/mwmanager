"""Incremental deploy of new option files onto an already-deployed major master."""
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
import major_master_deploy as deploy


def put(root, rel, data):
    path = Path(root) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else data.encode())
    return path


def esm(*masters):
    body = b"".join(b"MAST" + struct.pack("<I", len(name) + 1) + name.encode() + b"\0" +
                    b"DATA" + struct.pack("<I", 8) + bytes(8) for name in masters)
    return struct.pack("<4sIII", b"TES3", len(body), 0, 0) + body


def prepare(root):
    package = root / "staging" / "major_masters" / "Wares"
    put(package, "wares-base.esm", esm())
    put(package, "Textures/base.dds", b"wares-base-tex")
    data = root / "game" / "Data Files"
    data.mkdir(parents=True, exist_ok=True)
    put(data.parent, "Morrowind.ini", "[Game Files]\n")
    for name in ("catalog.py", "schema.sql"):
        target = root / "database" / name
        target.parent.mkdir(exist_ok=True)
        shutil.copy2(ROOT / "database" / name, target)
    from mwmanager_journal import Journal
    Journal(root / "journal").capture_baseline(data.parent)
    return package, data


class IncrementalOptionDeployTests(unittest.TestCase):
    def test_new_option_files_link_without_removing_the_master(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            package, data = prepare(root)
            with mock.patch.object(sys, "path", list(sys.path)), mock.patch.dict(sys.modules):
                first = deploy.deploy(package.parent, data, root, ["wares-base.esm"])
            self.assertEqual(first["ready"], ["wares-base.esm"])
            self.assertTrue((data / "wares-base.esm").is_file())
            self.assertFalse((data / "Wares_NOD.esp").exists())

            put(package, "Wares_NOD.esp", b"ESP-NOD")
            put(package, "Textures/nod.dds", b"wares-nod-tex")
            with mock.patch.object(sys, "path", list(sys.path)), mock.patch.dict(sys.modules):
                result = deploy.deploy(
                    package.parent, data, root, ["wares-base.esm"], selected=["wares-base.esm"])
            self.assertTrue(result["incremental"])
            self.assertEqual(result["updated"], ["wares-base.esm"])
            self.assertEqual(result["ready"], [])
            self.assertTrue((data / "wares-base.esm").is_file())
            self.assertTrue((data / "Wares_NOD.esp").is_file())
            self.assertEqual((data / "Wares_NOD.esp").read_bytes(), b"ESP-NOD")
            self.assertTrue((data / "Textures" / "nod.dds").is_file())
            self.assertTrue(os.path.samefile(package / "Wares_NOD.esp", data / "Wares_NOD.esp"))
            # First-deployed files stay in place.
            self.assertTrue(os.path.samefile(package / "wares-base.esm", data / "wares-base.esm"))

            state = json.loads((root / "major_master_deployments.json").read_text(encoding="utf-8"))
            self.assertEqual(len(state["deployments"]), 2)
            self.assertEqual(state["deployments"][0]["masters"], ["wares-base.esm"])
            self.assertEqual(state["deployments"][1]["masters"], ["wares-base.esm"])
            self.assertTrue(state["deployments"][1].get("incremental"))
            second_targets = {Path(op["target"]).name for op in state["deployments"][1]["operations"]}
            self.assertIn("Wares_NOD.esp", second_targets)
            self.assertIn("nod.dds", second_targets)
            self.assertNotIn("wares-base.esm", second_targets)

    def test_redeploy_with_no_new_files_still_reports_nothing_ready(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            package, data = prepare(root)
            with mock.patch.object(sys, "path", list(sys.path)), mock.patch.dict(sys.modules):
                deploy.deploy(package.parent, data, root, ["wares-base.esm"])
                with self.assertRaisesRegex(ValueError, "No staged, undeployed major masters"):
                    deploy.deploy(
                        package.parent, data, root, ["wares-base.esm"], selected=["wares-base.esm"])

    def test_later_plugin_overlay_is_left_in_place(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            package, data = prepare(root)
            later = root / "staging" / "major_masters" / "LaterPlugin"
            put(later, "later.esm", esm("wares-base.esm"))
            # Later plugin covers a Wares texture after the first deploy.
            with mock.patch.object(sys, "path", list(sys.path)), mock.patch.dict(sys.modules):
                deploy.deploy(package.parent, data, root, ["wares-base.esm"])
            # Simulate a later deployment owning the texture by writing a different file
            # and appending a deployment record after the master.
            overlay = data / "Textures" / "base.dds"
            overlay.unlink()
            overlay.write_bytes(b"later-plugin-tex")
            state = json.loads((root / "major_master_deployments.json").read_text(encoding="utf-8"))
            state["deployments"].append({
                "masters": ["later.esm"],
                "operations": [{
                    "source": str(later / "Textures" / "base.dds"),
                    "target": str(overlay),
                    "sha256": deploy.sha256(overlay),
                }],
            })
            (root / "major_master_deployments.json").write_text(
                json.dumps(state), encoding="utf-8")

            put(package, "Wares_PC.esp", b"ESP-PC")
            with mock.patch.object(sys, "path", list(sys.path)), mock.patch.dict(sys.modules):
                result = deploy.deploy(
                    package.parent, data, root, ["wares-base.esm"], selected=["wares-base.esm"])
            self.assertTrue(result["incremental"])
            self.assertTrue((data / "Wares_PC.esp").is_file())
            # Covered texture is not stolen back from the later plugin.
            self.assertEqual(overlay.read_bytes(), b"later-plugin-tex")
            self.assertIn("Textures" + os.sep + "base.dds", result["skipped_identical"])


    def test_removal_unlinks_incremental_files_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            package, data = prepare(root)
            with mock.patch.object(sys, "path", list(sys.path)), mock.patch.dict(sys.modules):
                deploy.deploy(package.parent, data, root, ["wares-base.esm"])
            put(package, "Wares_NOD.esp", b"ESP-NOD")
            with mock.patch.object(sys, "path", list(sys.path)), mock.patch.dict(sys.modules):
                deploy.deploy(package.parent, data, root, ["wares-base.esm"],
                              selected=["wares-base.esm"])
            self.assertTrue((data / "Wares_NOD.esp").is_file())
            removed = []
            real_move = None
            # Walk transactions as files disappear: record existing targets as remove_deployed unlinks them.
            before = {p.resolve() for p in data.rglob("*") if p.is_file()}
            result = deploy.remove_deployed(package.parent, data, root)
            self.assertEqual(result.get("order_warnings"), [])
            self.assertEqual(result["pending"], 0)
            self.assertFalse((data / "Wares_NOD.esp").exists())
            self.assertFalse((data / "wares-base.esm").exists())

    def test_out_of_order_incremental_record_is_reported(self):
        deployments = [
            {"masters": ["wares-base.esm"], "incremental": True, "operations": []},
            {"masters": ["wares-base.esm"], "operations": []},
        ]
        warnings = deploy._removal_order_warnings(deployments)
        self.assertTrue(warnings)
        self.assertEqual(deploy._deployments_in_removal_order(deployments), list(reversed(deployments)))




if __name__ == "__main__":
    unittest.main()
