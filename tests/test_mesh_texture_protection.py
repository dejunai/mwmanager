from pathlib import Path
import os
import struct
import tempfile
import unittest

from deploy_sharing import ProviderIndex
from mesh_texture_protection import UnusedTexturePack
import plugin_install
from test_staged_dummy_assets import bsa
from workflow_safety import DurableTransaction


class MeshTextureReviewTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.data = self.root / "game" / "Data Files"
        self.data.mkdir(parents=True)
        self.state = {"deployments": []}
        self.providers = ProviderIndex(self.root, self.state)

    def package(self, name, files):
        package = self.root / name
        for relative, content in files.items():
            target = package / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
        return package

    def stock(self, files):
        archive = self.data / "Morrowind.bsa"
        archive.write_bytes(bsa(list(files.items())))
        os.utime(archive, (100, 100))

    def mesh(self, *textures):
        data = bytearray()
        for texture in textures:
            ref = f"textures/{texture}".encode()
            data += struct.pack("<I", len(ref)) + ref + b"\0"
        return bytes(data)

    def deploy(self, package, label=None, *, transaction=None, warnings=None):
        label = label or package.name
        result = plugin_install.deploy_package(package, self.data, label, transaction=transaction,
                                               texture_warnings=warnings, providers=self.providers)
        entry = dict(id=package.name, staging_package=str(package), label=package.name,
                     plugins=[label] if label.casefold().endswith(".esp") else [], operations=result[2])
        self.state["deployments"].append(entry)
        self.providers.note(entry)
        return result

    def test_mixed_pack_deploys_every_file_and_warns_only_about_removed_references(self):
        self.stock({"meshes/ramp.nif": self.mesh("ruins/old.tga", "shared.dds"),
                    "meshes/steps.nif": self.mesh("ruins/old.tga")})
        mesh = self.package("Modern Meshes", {
            "Meshes/ramp.nif": self.mesh("new.dds", "shared.tga"),
            "Meshes/steps.nif": self.mesh("other.dds"),
        })
        self.deploy(mesh, "Modern Meshes.esp")
        # Start with a fresh provider index to exercise the existing deployment record format.
        self.providers = ProviderIndex(self.root, self.state)
        pack = self.package("Vanilla Textures", {
            "Textures/ruins/old.dds": b"unused by the replacement meshes",
            "Textures/shared.dds": b"still sampled by the replacement",
            "Textures/new.dds": b"made for the replacement",
            "Sound/bonus.wav": b"a useful non-texture",
        })
        warnings = {}
        self.assertEqual(self.deploy(pack, warnings=warnings)[:2], (4, 0))
        self.assertEqual(warnings, {"Modern Meshes.esp": {"textures/ruins/old.dds"}})
        self.assertTrue((self.data / "Textures/ruins/old.dds").is_file())
        self.assertFalse((pack / "Off").exists())

    def test_blocks_only_when_every_texture_has_lost_all_consumers(self):
        self.stock({"meshes/ramp.nif": self.mesh("old.dds"),
                    "meshes/wall.nif": self.mesh("old.dds")})
        self.deploy(self.package("Ramp", {"meshes/ramp.nif": self.mesh("new.dds")}))
        first = self.package("Still Useful", {"textures/old.dds": b"still used by the stock wall"})
        warnings = {}
        self.assertEqual(self.deploy(first, warnings=warnings)[:2], (1, 0))
        self.assertEqual(warnings, {"Ramp": {"textures/old.dds"}})
        self.deploy(self.package("Wall", {"meshes/wall.nif": self.mesh("new.dds")}))
        all_unused = self.package("Unused", {"textures/old.dds": b"no consumer", "meta.ini": b"staging metadata"})
        with self.assertRaisesRegex(UnusedTexturePack, "no useful assets"):
            self.deploy(all_unused, warnings=warnings)
        self.assertEqual(warnings, {"Ramp": {"textures/old.dds"}, "Wall": {"textures/old.dds"}})
        self.assertEqual((self.data / "textures/old.dds").read_bytes(), b"still used by the stock wall")
        self.assertEqual((all_unused / "textures/old.dds").read_bytes(), b"no consumer")
        self.assertFalse((self.data / "meta.ini").exists())

    def test_nonstock_mesh_and_direct_plugin_references_keep_texture_useful(self):
        self.stock({"meshes/ramp.nif": self.mesh("old.dds")})
        mesh = self.package("Ramp", {"meshes/ramp.nif": self.mesh("new.dds")})
        self.deploy(mesh)
        custom = self.package("Custom", {"meshes/custom.nif": self.mesh("old.tga")})
        self.deploy(custom)
        first = self.package("Texture One", {"textures/old.dds": b"consumed by custom mesh"})
        self.assertEqual(self.deploy(first)[:2], (1, 0))
        (self.data / "meshes/custom.nif").unlink()
        (self.data / "Direct.esp").write_bytes(b"LAND...Textures/Old.BMP\0")
        second = self.package("Texture Two", {"textures/old.dds": b"consumed by plugin"})
        self.assertEqual(self.deploy(second)[:2], (1, 0))

    def test_rollback_ignores_old_owner_and_restores_stock_usage(self):
        self.stock({"meshes/ramp.nif": self.mesh("stone.dds")})
        replacement = self.package("Ramp", {"meshes/ramp.nif": self.mesh("new.dds")})
        transaction = DurableTransaction(self.root / "transaction", [self.root]).begin()
        self.deploy(replacement, transaction=transaction)
        transaction.rollback()
        pack = self.package("Stock Texture", {"textures/stone.dds": b"used"})
        warnings = {}
        self.assertEqual(self.deploy(pack, warnings=warnings)[:2], (1, 0))
        self.assertEqual(warnings, {})

    def test_registered_bsa_mesh_and_packed_texture_only_payload(self):
        self.stock({"meshes/ramp.nif": self.mesh("ruins/old.dds")})
        replacement = self.package("Packed Mesh", {
            "Packed.bsa": bsa([("meshes/ramp.nif", self.mesh("new.dds"))]),
        })
        self.deploy(replacement, "Packed Mesh.esp")
        (self.data.parent / "Morrowind.ini").write_text("[Archives]\nArchive 0=Packed.bsa\n", encoding="ascii")
        pack = self.package("Packed Textures", {"Only.bsa": bsa([("textures/ruins/old.tga", b"unused")])})
        warnings = {}
        with self.assertRaises(UnusedTexturePack):
            self.deploy(pack, warnings=warnings)
        self.assertEqual(warnings, {"Packed Mesh.esp": {"textures/ruins/old.dds"}})
        self.assertFalse((self.data / "Only.bsa").exists())

    def test_pack_replacing_the_mesh_itself_deploys_with_its_texture(self):
        self.stock({"meshes/ramp.nif": self.mesh("old.dds")})
        self.deploy(self.package("Existing", {"meshes/ramp.nif": self.mesh("new.dds")}))
        pack = self.package("New", {"meshes/ramp.nif": self.mesh("old.dds"), "textures/old.dds": b"used"})
        warnings = {}
        self.assertEqual(self.deploy(pack, warnings=warnings)[:2], (2, 0))
        self.assertEqual(warnings, {})

    def test_same_owner_still_uses_texture_on_another_replacement(self):
        self.stock({"meshes/ramp.nif": self.mesh("old.dds"),
                    "meshes/wall.nif": self.mesh("old.dds")})
        self.deploy(self.package("Replacements", {"meshes/ramp.nif": self.mesh("new.dds"),
                                                   "meshes/wall.nif": self.mesh("old.tga")}))
        pack = self.package("Texture", {"textures/old.dds": b"used by a replacement mesh"})
        warnings = {}
        self.assertEqual(self.deploy(pack, warnings=warnings)[:2], (1, 0))
        self.assertEqual(warnings, {})

    def test_archive_first_leaves_stock_mesh_as_the_consumer(self):
        self.stock({"meshes/ramp.nif": self.mesh("old.dds")})
        self.deploy(self.package("Replacements", {"meshes/ramp.nif": self.mesh("new.dds")}))
        (self.data.parent / "Morrowind.ini").write_text("[General]\nTryArchiveFirst=1\n", encoding="ascii")
        pack = self.package("Texture", {"textures/old.dds": b"used by the stock mesh"})
        warnings = {}
        self.assertEqual(self.deploy(pack, warnings=warnings)[:2], (1, 0))
        self.assertEqual(warnings, {})
