from pathlib import Path
import json
import struct
import tempfile
import unittest

import plugin_install
from workflow_safety import DurableTransaction


class MeshTextureProtectionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.data = self.root / "game" / "Data Files"
        self.data.mkdir(parents=True)
        self.protection = self.root / "protected_replacer_textures.json"

    def package(self, name, files, *, mod_id=None, file_id=None):
        package = self.root / name
        package.mkdir()
        for relative, content in files.items():
            target = package / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
        if mod_id:
            (package / ".mwmanager-stage.json").write_text(
                json.dumps({"NEXUS_MOD_ID": str(mod_id), "nexus_file_id": str(file_id)}), encoding="utf-8")
        return package

    def mesh(self, texture="stone.dds", tag=b""):
        ref = f"textures\\{texture}".encode()
        return tag + struct.pack("<I", len(ref)) + ref + b"\0"

    def deploy(self, package, transaction=None):
        return plugin_install.deploy_package(package, self.data, package.name, self.protection,
                                             transaction=transaction)

    def test_only_textures_used_by_the_pack_mesh_are_protected(self):
        base = self.package("mesh-base", {"meshes/ramp.nif": self.mesh(),
                                         "textures/stone.dds": b"base",
                                         "textures/unused.dds": b"old"}, mod_id=100, file_id=10)
        self.deploy(base)
        vanilla = self.package("vanilla-textures", {"meshes/unrelated.nif": self.mesh("other.dds"),
                                                   "textures/stone.dds": b"vanilla",
                                                   "textures/unused.dds": b"allowed"})
        linked, skipped, _ = self.deploy(vanilla)
        self.assertEqual((linked, skipped), (2, 1))
        self.assertEqual((self.data / "textures/stone.dds").read_bytes(), b"base")
        self.assertEqual((self.data / "textures/unused.dds").read_bytes(), b"allowed")
        self.assertEqual(next((vanilla / "Off").rglob("stone.dds")).read_bytes(), b"vanilla")
        table = json.loads(self.protection.read_text(encoding="utf-8"))
        self.assertEqual(list(table["textures"]), ["textures/stone.dds"])
        self.assertEqual(table["textures"]["textures/stone.dds"][0]["pack"], "nexus:100:file:10")

    def test_matching_texture_variant_passes_and_keeps_mesh_ownership(self):
        mesh = self.package("mesh-base", {"meshes/ramp.nif": self.mesh(),
                                         "textures/stone.dds": b"base"}, mod_id=100, file_id=10)
        self.deploy(mesh)
        (self.root / "mwmanager_texture_compatibility.json").write_text(
            json.dumps({"nexus:200:file:21": ["nexus:100:file:10"]}), encoding="utf-8")
        variant = self.package("new-mesh-textures", {"textures/stone.dds": b"compatible"}, mod_id=200, file_id=21)
        self.assertEqual(self.deploy(variant)[:2], (1, 0))
        vanilla_variant = self.package("old-mesh-textures", {"textures/stone.dds": b"vanilla"},
                                       mod_id=200, file_id=22)
        self.assertEqual(self.deploy(vanilla_variant)[:2], (0, 1))
        self.assertEqual((self.data / "textures/stone.dds").read_bytes(), b"compatible")

    def test_texture_extension_aliases_are_checked_in_the_same_directory(self):
        mesh = self.package("mesh", {"meshes/ramp.nif": self.mesh("ruins/stone.tga"),
                                      "textures/ruins/stone.bmp": b"base"})
        self.deploy(mesh)
        vanilla = self.package("vanilla", {"textures/ruins/stone.dds": b"held",
                                            "textures/other/stone.dds": b"unrelated"})
        self.assertEqual(self.deploy(vanilla)[:2], (1, 1))
        self.assertFalse((self.data / "textures/ruins/stone.dds").exists())
        self.assertEqual((self.data / "textures/other/stone.dds").read_bytes(), b"unrelated")

        (self.root / "mwmanager_texture_compatibility.json").write_text(
            json.dumps({"package:variant": ["package:mesh"]}), encoding="utf-8")
        variant = self.package("variant", {"textures/ruins/stone.dds": b"compatible"})
        self.assertEqual(self.deploy(variant)[:2], (1, 0))
        self.assertEqual((self.data / "textures/ruins/stone.dds").read_bytes(), b"compatible")

    def test_replacing_the_mesh_transfers_protection_and_missing_mesh_releases_it(self):
        before = self.package("mesh-base", {"meshes/ramp.nif": self.mesh(),
                                           "textures/stone.dds": b"base"})
        after = self.package("mesh-replacement", {"meshes/ramp.nif": self.mesh(tag=b"\0changed\0"),
                                                  "textures/stone.dds": b"replacement"})
        self.deploy(before)
        self.assertEqual(self.deploy(after)[:2], (2, 0))
        (self.data / "meshes/ramp.nif").unlink()
        vanilla = self.package("vanilla", {"textures/stone.dds": b"allowed"})
        self.assertEqual(self.deploy(vanilla)[:2], (1, 0))
        self.assertEqual((self.data / "textures/stone.dds").read_bytes(), b"allowed")

    def test_new_pack_owns_the_pair_when_the_mesh_bytes_are_identical(self):
        old = self.package("old-mesh", {"meshes/ramp.nif": self.mesh(),
                                         "textures/stone.dds": b"old"})
        new = self.package("new-mesh", {"meshes/ramp.nif": self.mesh(),
                                         "textures/stone.dds": b"new"})
        self.deploy(old)
        self.deploy(new)
        config = self.root / "mwmanager_texture_compatibility.json"
        config.write_text(json.dumps({"package:variant": ["package:new-mesh"]}), encoding="utf-8")
        variant = self.package("variant", {"textures/stone.dds": b"compatible"})
        self.assertEqual(self.deploy(variant)[:2], (1, 0))
        self.assertEqual((self.data / "textures/stone.dds").read_bytes(), b"compatible")

    def test_compatibility_must_cover_every_mesh_still_using_the_texture(self):
        one = self.package("first-mesh", {"meshes/ramp.nif": self.mesh(),
                                         "textures/stone.dds": b"one"})
        two = self.package("second-mesh", {"meshes/steps.nif": self.mesh(),
                                          "textures/stone.dds": b"two"})
        self.deploy(one)
        with self.assertRaisesRegex(ValueError, "package:first-mesh"):
            self.deploy(two)
        self.assertFalse((self.data / "meshes/steps.nif").exists())

        config = self.root / "mwmanager_texture_compatibility.json"
        config.write_text(json.dumps({"package:second-mesh": ["package:first-mesh"],
                                      "package:partial": ["package:first-mesh"],
                                      "package:both": ["package:first-mesh", "package:second-mesh"]}),
                          encoding="utf-8")
        self.deploy(two)
        partial = self.package("partial", {"textures/stone.dds": b"incomplete"})
        held = {}
        result = plugin_install.deploy_package(partial, self.data, partial.name, self.protection,
                                               held_textures=held)
        self.assertEqual(result[:2], (0, 1))
        self.assertEqual(held, {"textures/stone.dds": {"package:second-mesh"}})
        both = self.package("both", {"textures/stone.dds": b"compatible"})
        self.assertEqual(self.deploy(both)[:2], (1, 0))
        self.assertEqual((self.data / "textures/stone.dds").read_bytes(), b"compatible")

    def test_legacy_protection_and_transactional_migration(self):
        self.protection.write_text('["textures/stone.dds"]', encoding="utf-8")
        vanilla = self.package("vanilla", {"textures/stone.dds": b"held"})
        self.assertEqual(self.deploy(vanilla)[:2], (0, 1))
        base = self.package("mesh-base", {"meshes/ramp.nif": self.mesh(), "textures/stone.dds": b"base"})
        tx = DurableTransaction(self.root / "transaction", [self.root]).begin()
        self.assertEqual(self.deploy(base, tx)[:2], (2, 0))
        self.assertEqual(json.loads(self.protection.read_text(encoding="utf-8"))["legacy"], [])
        tx.rollback()
        self.assertEqual(json.loads(self.protection.read_text(encoding="utf-8")), ["textures/stone.dds"])
        self.assertFalse((self.data / "meshes/ramp.nif").exists())
