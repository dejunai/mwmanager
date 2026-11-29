"""Helper .bat/.cmd/.ps1 files are rejected by default; the user can install without them."""
import io
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import plugin_install  # noqa: E402


class HelperScriptReviewTests(unittest.TestCase):
    def test_a_data_files_root_uninstall_bat_is_blocked_until_the_user_chooses(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            downloads = root / "downloads"
            downloads.mkdir()
            archive = downloads / "MW Containers Animated-42238-2-10.zip"
            with zipfile.ZipFile(archive, "w") as zf:
                zf.writestr("Data Files/MW Containers Animated.esp", b"TES3")
                zf.writestr("Data Files/uninstall MW Containers Animated.bat", b"@echo off")
                zf.writestr("Data Files/Meshes/box.nif", b"nif")
            with mock.patch.object(plugin_install, "_archive_esm_masters", return_value=([], None)):
                (item,) = plugin_install.scan_archives(downloads, root)
            self.assertTrue(item["blocked"], item.get("problem"))
            self.assertIn("Data Files/uninstall MW Containers Animated.bat", item["blocked_payloads"])
            self.assertIn("uninstall MW Containers Animated.bat", item["problem"])
            self.assertIn("install without", item["problem"].casefold())
            plugin_install.remember_payload_override(
                root, archive, plugin_install.CHOICE_INSTALL_WITHOUT,
                item["blocked_payloads"], kind="plugin")
            with mock.patch.object(plugin_install, "_archive_esm_masters", return_value=([], None)):
                (item,) = plugin_install.scan_archives(downloads, root)
            self.assertFalse(item["blocked"], item.get("problem"))
            dest = root / "staging" / "containers"
            plugin_install.extract_archive(item, dest, root)
            self.assertTrue((dest / "Data Files" / "MW Containers Animated.esp").is_file())
            self.assertTrue((dest / "Data Files" / "Meshes" / "box.nif").is_file())
            leftover = list(dest.rglob("*.bat")) + list(dest.rglob("*.cmd")) + list(dest.rglob("*.ps1"))
            self.assertEqual(leftover, [])

    def test_helper_in_a_game_asset_path_still_requires_review(self):
        names = ["Textures/tool.bat", "Meshes/hack.ps1", "Tools/converter.exe"]
        self.assertEqual(
            plugin_install._blocked_archive_payloads(names),
            ["Meshes/hack.ps1", "Textures/tool.bat", "Tools/converter.exe"],
        )

    def test_root_and_tools_helpers_are_blocked_payloads(self):
        names = ["uninstall.cmd", "Tools/cleanup.ps1", "Docs/setup.bat"]
        blocked = plugin_install._blocked_archive_payloads(names)
        self.assertIn("uninstall.cmd", blocked)
        self.assertIn("Tools/cleanup.ps1", blocked)
        self.assertNotIn("Docs/setup.bat", blocked)


if __name__ == "__main__":
    unittest.main()
