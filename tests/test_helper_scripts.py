"""Uninstall/helper .bat/.cmd/.ps1 files are dropped, not treated as a blocking payload review."""
import io
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import plugin_install  # noqa: E402


class HelperScriptDropTests(unittest.TestCase):
    def test_data_files_root_uninstall_bat_is_dropped_not_blocked(self):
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
            self.assertFalse(item["blocked"], item.get("problem"))
            self.assertEqual(item["blocked_payloads"], [])
            self.assertEqual(
                item["dropped_helpers"],
                ["Data Files/uninstall MW Containers Animated.bat"],
            )
            dest = root / "staging" / "containers"
            buf = io.StringIO()
            with redirect_stdout(buf):
                plugin_install.extract_archive(item, dest, root)
            self.assertIn("Dropping non-game helper script:", buf.getvalue())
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
        self.assertEqual(plugin_install._dropped_helper_scripts(names), [])

    def test_root_and_tools_helpers_are_dropped(self):
        names = ["uninstall.cmd", "Tools/cleanup.ps1", "Docs/setup.bat"]
        dropped = plugin_install._dropped_helper_scripts(names)
        self.assertIn("uninstall.cmd", dropped)
        self.assertIn("Tools/cleanup.ps1", dropped)
        # Docs .bat was already excluded from blocked payloads; not a helper we must list
        blocked = plugin_install._blocked_archive_payloads(names)
        self.assertEqual(blocked, [])


if __name__ == "__main__":
    unittest.main()
