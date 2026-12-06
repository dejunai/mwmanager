"""Payload review: reject executables by default, remember a per-archive choice, keep MGE dirs."""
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


def _zip(path: Path, members: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as archive:
        for name, payload in members.items():
            archive.writestr(name, payload)
    return path


def _scan(root: Path, archive: Path):
    with mock.patch.object(plugin_install, "_archive_esm_masters", return_value=([], None)):
        items = plugin_install.scan_archives(archive.parent, root)
    return next(item for item in items if Path(item["archive"]).name == archive.name)


class LegitimatePluginWithExecutableTests(unittest.TestCase):
    def test_a_plugin_with_a_helper_bat_is_blocked_with_three_choices(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = _zip(root / "downloads" / "MW Containers Animated-42238.zip", {
                "Data Files/MW Containers Animated.esp": b"TES3",
                "Data Files/uninstall MW Containers Animated.bat": b"@echo off",
                "Data Files/Meshes/box.nif": b"nif",
            })
            item = _scan(root, archive)
            self.assertTrue(item["blocked"], item.get("problem"))
            self.assertIn("Data Files/uninstall MW Containers Animated.bat", item["blocked_payloads"])
            review = plugin_install.classify_payload_review(item)
            self.assertEqual(review["kind"], "plugin")
            self.assertEqual(review["default"], plugin_install.CHOICE_INSTALL_WITHOUT)
            self.assertFalse(review["requires_confirm"])
            self.assertIn("approve all", review["message"].casefold())
            self.assertIn("decline", review["message"].casefold())
            self.assertIn("install without", review["message"].casefold())
            self.assertIn("uninstall MW Containers Animated.bat", review["message"])

    def test_install_without_executables_is_remembered_and_drops_the_bat(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = _zip(root / "downloads" / "HelperBat.esp.zip", {
                "Mod.esp": b"TES3",
                "uninstall.bat": b"@echo off",
            })
            item = _scan(root, archive)
            buf = io.StringIO()
            with redirect_stdout(buf):
                line = plugin_install.remember_payload_override(
                    root, archive, plugin_install.CHOICE_INSTALL_WITHOUT,
                    item["blocked_payloads"], kind="plugin")
            text = buf.getvalue()
            self.assertIn("Installing", line)
            self.assertIn("uninstall.bat", line)
            self.assertTrue(any(row.startswith("MWMANAGER-DETAIL:") for row in text.splitlines()))
            user_lines = [row for row in text.splitlines() if not row.startswith("MWMANAGER-DETAIL:")]
            self.assertEqual(user_lines, [line])
            item = _scan(root, archive)
            self.assertFalse(item["blocked"], item.get("problem"))
            self.assertEqual(item["payload_choice"], plugin_install.CHOICE_INSTALL_WITHOUT)
            dest = root / "staging" / "helper"
            plugin_install.extract_archive(item, dest, root)
            self.assertTrue((dest / "Mod.esp").is_file())
            self.assertEqual(list(dest.rglob("*.bat")), [])

    def test_approve_all_quarantines_the_executable_and_keeps_the_plugin(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = _zip(root / "downloads" / "ToolPlugin.zip", {
                "Mod.esp": b"TES3",
                "Tools/converter.exe": b"MZ",
            })
            item = _scan(root, archive)
            plugin_install.remember_payload_override(
                root, archive, plugin_install.CHOICE_APPROVE_ALL,
                item["blocked_payloads"], kind="plugin")
            item = _scan(root, archive)
            self.assertFalse(item["blocked"], item.get("problem"))
            dest = root / "staging" / "tool"
            plugin_install.extract_archive(item, dest, root)
            self.assertTrue((dest / "Mod.esp").is_file())
            leftover = list(dest.rglob("converter.exe"))
            self.assertTrue(leftover)
            self.assertTrue(any("executables" in part.casefold() or "off" in str(p).casefold()
                                for p in leftover for part in p.parts))


class ProgramsOnlyArchiveTests(unittest.TestCase):
    def test_an_exe_only_archive_gets_the_strong_warning_and_defaults_to_decline(self):
        names = ["Tools/setup.exe", "readme.txt"]
        self.assertEqual(plugin_install.payload_prompt_kind(names), "programs")
        self.assertFalse(plugin_install.has_legitimate_game_payload(names))
        message = plugin_install.payload_user_message("UtilityOnly.zip", names, "programs")
        self.assertIn("no Morrowind plugin", message)
        self.assertIn("only programs or scripts", message)
        self.assertIn("Do not install it unless you trust the source", message)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = _zip(root / "downloads" / "UtilityOnly.zip", {
                "Tools/setup.exe": b"MZ",
                "readme.txt": b"hi",
            })
            item = _scan(root, archive)
            review = plugin_install.classify_payload_review(item)
            self.assertEqual(review["kind"], "programs")
            self.assertEqual(review["default"], plugin_install.CHOICE_DECLINE)
            self.assertTrue(review["requires_confirm"])
            self.assertTrue(item["blocked"])
            dest = root / "staging" / "utility"
            with self.assertRaises(ValueError):
                plugin_install.extract_archive(item, dest, root)
            self.assertFalse(dest.exists())


class InjectorReshadeTests(unittest.TestCase):
    def test_d3d9_and_enb_archives_take_the_strong_warning_and_never_write_outside_data_files(self):
        names = ["d3d9.dll", "enbseries.ini", "ReShade.ini"]
        self.assertTrue(plugin_install.is_injector_or_reshade_archive(names))
        self.assertEqual(plugin_install.payload_prompt_kind(names), "programs")
        message = plugin_install.payload_user_message("ENB-test.zip", names, "programs", injector=True)
        self.assertIn("injector, ReShade, or ENB", message)
        self.assertIn("above Data Files", message)
        self.assertIn("Do not install this archive unless you trust the source", message)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            game = root / "game"
            data = game / "Data Files"
            data.mkdir(parents=True)
            (game / "Morrowind.exe").write_bytes(b"MZ")
            archive = _zip(root / "downloads" / "d3d9-enb.zip", {
                "d3d9.dll": b"MZ",
                "enbseries.ini": b"[EFFECT]",
                "ReShade.ini": b"[GENERAL]",
            })
            item = _scan(root, archive)
            self.assertTrue(item["blocked"])
            self.assertTrue(item.get("injector_archive"))
            review = plugin_install.classify_payload_review(item)
            self.assertEqual(review["kind"], "programs")
            self.assertTrue(review["injector"])
            # Even if the user later approved quarantine, deploy must not place dlls beside Morrowind.exe.
            plugin_install.remember_payload_override(
                root, archive, plugin_install.CHOICE_APPROVE_ALL,
                item["payload_candidates"], kind="programs", injector=True)
            item = _scan(root, archive)
            dest = root / "staging" / "enb"
            # by its layout (a dll and no Data Files content) it is a standalone tool: an approval never
            # unpacks it for deployment
            with self.assertRaisesRegex(ValueError, "standalone tool"):
                plugin_install.extract_archive(item, dest, root)
            self.assertFalse(dest.exists())
            self.assertFalse((game / "d3d9.dll").exists())
            self.assertFalse((game / "enbseries.ini").exists())
            self.assertFalse((game / "ReShade.ini").exists())
            self.assertTrue((game / "Morrowind.exe").is_file())
            # Not even under Data Files as a sneaky game-root install
            self.assertFalse((data / "d3d9.dll").exists())


class MgeDirStillDeploysToGameRootTests(unittest.TestCase):
    def test_mge3_support_files_are_not_warned_and_still_deploy_beside_the_executable(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            names = ["Mod.esp", "mge3/x.ovr", "meshes/a.nif"]
            self.assertTrue(plugin_install.has_legitimate_game_payload(names))
            self.assertFalse(plugin_install.is_injector_or_reshade_archive(names))
            self.assertEqual(plugin_install.payload_prompt_kind(names), "plugin")
            self.assertEqual(plugin_install._blocked_archive_payloads(names), [])
            archive = _zip(root / "downloads" / "MGEDecor.zip", {
                "Mod.esp": b"TES3",
                "mge3/x.ovr": b"ovr",
                "meshes/a.nif": b"nif",
            })
            item = _scan(root, archive)
            self.assertFalse(item["blocked"], item.get("problem"))
            self.assertEqual(item.get("blocked_payloads") or [], [])
            dest = root / "staging" / "mgepack"
            plugin_install.extract_archive(item, dest, root)
            game = root / "game"
            data = game / "Data Files"
            data.mkdir(parents=True)
            (game / "Morrowind.exe").write_bytes(b"MZ")
            linked, skipped, operations = plugin_install.deploy_package(dest, data, "MGEDecor")
            self.assertTrue((game / "mge3" / "x.ovr").is_file())
            self.assertFalse((data / "mge3").exists())
            self.assertTrue((data / "meshes" / "a.nif").is_file())
            self.assertTrue((data / "Mod.esp").is_file())
            self.assertTrue(any(op.get("target_root") == "game" for op in operations))
            # Injector files still would not be allowed just because mge3 is present
            self.assertEqual(
                plugin_install.payload_prompt_kind(["Mod.esp", "mge3/x.ovr", "d3d9.dll"]),
                "programs",
            )


if __name__ == "__main__":
    unittest.main()
