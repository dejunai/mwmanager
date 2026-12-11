"""BAIN folder prefixes: '00Core', '000 Core', and the traps that must not match."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mwmanager_bain as bain
import mwmanager_install as ext
import mwmanager_upstream
import mock_fomod


class SharedPattern(unittest.TestCase):
    def groups(self, pattern, name):
        match = pattern.match(name)
        self.assertIsNotNone(match, name)
        return match.group(1), match.group(2)

    def test_legacy_base_mod_is_required_and_addons_remain_optional(self):
        with tempfile.TemporaryDirectory() as tmp:
            package = Path(tmp)
            wrapper = package / "Extras" / "Rise of House Telvanni"
            for folder, plugin in (("Base Mod", "Rise of House Telvanni.esm"),
                                   ("Patches and Addons", "Optional.esp")):
                path = wrapper / folder / plugin
                path.parent.mkdir(parents=True)
                path.write_bytes(b"TES3")
            choices = {record["label"]: record["required"] for record in mock_fomod._discover(package, set())}
            self.assertEqual(choices, {"Base Mod": True, "Patches and Addons": False})

    def test_core_allows_two_or_three_zeros_with_or_without_a_separator(self):
        cases = {
            "00 Core": ("00", "Core"),
            "00Core": ("00", "Core"),
            "00CORE": ("00", "CORE"),
            "00_Core": ("00", "Core"),
            "00 - Core": ("00", "Core"),
            "00.Core": ("00", "Core"),
            "00 Data Files": ("00", "Data Files"),
            "000 Core": ("000", "Core"),
            "000Core": ("000", "Core"),
            "000_Core": ("000", "Core"),
            "000 - Core": ("000", "Core"),
            "000 MANUAL INSTALL ONLY USE THIS FOLDER 000": (
                "000", "MANUAL INSTALL ONLY USE THIS FOLDER 000"),
        }
        for name, expected in cases.items():
            with self.subTest(name=name):
                self.assertEqual(self.groups(bain.CORE_OPTION, name), expected)
                self.assertTrue(bain.is_core_folder(name))
                self.assertEqual(self.groups(bain.NUMBERED_OPTION, name), expected)
                self.assertEqual(self.groups(bain.OPTION_RE, name), expected)

    def test_numbered_options_accept_two_or_three_digits_including_glued_names(self):
        cases = {
            "01Patch": ("01", "Patch"),
            "01a": ("01", "a"),
            "01 Patch": ("01", "Patch"),
            "03SMSOP": ("03", "SMSOP"),
            "01STOSP": ("01", "STOSP"),
            "01 - 2K Textures": ("01", "2K Textures"),
            "011 Skyrim-Like Trees": ("011", "Skyrim-Like Trees"),
            "010 Optional - Tamriel Data Integration": (
                "010", "Optional - Tamriel Data Integration"),
            "001 Core - Interiors With Glow in the Dahrk": (
                "001", "Core - Interiors With Glow in the Dahrk"),
            "100 Patch - Patch for Purists": ("100", "Patch - Patch for Purists"),
        }
        for name, expected in cases.items():
            with self.subTest(name=name):
                self.assertEqual(self.groups(bain.NUMBERED_OPTION, name), expected)
                self.assertEqual(self.groups(bain.OPTION_RE, name), expected)
                self.assertFalse(bain.is_core_folder(name), name)

    def test_a_one_digit_name_is_an_option_only_when_a_separator_is_present(self):
        self.assertEqual(self.groups(bain.OPTION_RE, "1 - Shacks Docks and Ships"),
                         ("1", "Shacks Docks and Ships"))
        self.assertEqual(self.groups(bain.OPTION_RE, "0 - Core"), ("0", "Core"))
        self.assertIsNone(bain.NUMBERED_OPTION.match("1 - Shacks Docks and Ships"))
        self.assertFalse(bain.is_core_folder("0 - Core"))
        self.assertIsNone(bain.OPTION_RE.match("6th"))
        self.assertIsNone(bain.OPTION_RE.match("1Core"))

    def test_year_like_and_bare_numbers_are_not_options(self):
        for name in ("2020Textures", "01", "00", "000", "2048x2048",
                     "6th", "00-", ""):
            with self.subTest(name=name):
                self.assertIsNone(bain.CORE_OPTION.match(name), name)
                self.assertIsNone(bain.NUMBERED_OPTION.match(name), name)
                self.assertFalse(bain.is_core_folder(name), name)

    def test_four_zeros_are_not_a_core_prefix(self):
        self.assertIsNone(bain.CORE_OPTION.match("0000 Core"))
        self.assertIsNone(bain.NUMBERED_OPTION.match("0000 Core"))


class RequiredDirPaths(unittest.TestCase):
    def test_mandatory_plugins_are_found_under_glued_and_three_digit_core_folders(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in (
                "Root.esm",
                "Data Files/Nested.esp",
                "Extras/00Core/Required.esm",
                "Extras/000 Core/Totsp.esm",
                "Extras/00_Core/Also.esp",
                "Extras/00 - Data Files/Legacy.esp",
                "Extras/03SMSOP/Optional.esp",
                "Extras/010 Optional - Tamriel Data Integration/Optional2.esp",
                "Extras/Unused-at-Install/00 Core/Unused.esp",
            ):
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.touch()
            self.assertEqual(mock_fomod._available_staged_plugins(root), {
                "root.esm", "nested.esp", "required.esm", "totsp.esm",
                "also.esp", "legacy.esp",
            })

    def test_a_plugin_inside_a_core_folder_is_not_offered_as_a_nested_choice(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("Extras/00Core/Core.esm", "Extras/000 Core/Totsp.esm",
                         "Extras/03SMSOP/Optional.esp"):
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"TES3")
            records = mock_fomod._discover_plugin_choices(root, set())
            labels = {r["label"] for r in records}
            self.assertNotIn("00Core", labels)
            self.assertNotIn("000 Core", labels)
            self.assertIn("03SMSOP", labels)


def _write_package(mod, files):
    for rel, data in files.items():
        path = mod / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


class TidyRecognizesGluedAndThreeDigitCore(unittest.TestCase):
    def tidy(self, staging, manager):
        args = ext.mwmanager_parser().parse_args(
            ["--staging", str(staging), "--game-data-files", str(staging / "Data Files"),
             "--no-assets"])
        args.lua_only = False
        with mwmanager_upstream.use_manager_dir(manager):
            ext.run_pre_option_tidy(args)

    def test_a_00Core_folder_is_linked_into_the_root_like_00_Core(self):
        # Dallara Imperial Forts packs the core as '00Core' (no separator) and
        # options as '01STOSP', '02PFP', '03SMSOP'.
        with tempfile.TemporaryDirectory() as tmp:
            staging = Path(tmp) / "staging"
            mod = staging / "Dallara Imperial Forts"
            _write_package(mod, {
                "00Core/Data Files/Dallara.esm": b"TES3core",
                "00Core/Data Files/Textures/fort.dds": b"tex",
                "03SMSOP/Data Files/Wolverine Hall SMSOP.esp": b"TES3opt",
            })
            self.tidy(staging, tmp)
            kept = next(p for p in (mod / "Extras").rglob("00Core") if p.is_dir())
            self.assertTrue(os.path.samefile(kept / "Data Files" / "Dallara.esm",
                                             mod / "Dallara.esm"))
            self.assertEqual((mod / "Textures" / "fort.dds").read_bytes(), b"tex")
            options = [r["path"].name for r in mock_fomod._discover(mod, set())]
            self.assertIn("03SMSOP", options)
            self.assertFalse(any("00Core" == n for n in options))

    def test_totsp_style_000_Core_is_linked_and_three_digit_options_are_offered(self):
        # Solstheim Tomb of the Snow Prince (Nexus 46810) uses '000 Core' and
        # three-digit options such as '010 Optional - Tamriel Data Integration'
        # and '100 Patch - Patch for Purists'.
        with tempfile.TemporaryDirectory() as tmp:
            staging = Path(tmp) / "staging"
            mod = staging / "Solstheim Tomb of the Snow Prince"
            _write_package(mod, {
                "000 Core/Textures/rock.dds": b"coretex",
                "000 Core/STOTSP.esm": b"TES3core",
                "010 Optional - Tamriel Data Integration/TD_Integration.esp": b"TES3td",
                "100 Patch - Patch for Purists/PfP_Patch.esp": b"TES3pfp",
            })
            self.tidy(staging, tmp)
            kept = next(p for p in (mod / "Extras").rglob("000 Core") if p.is_dir())
            self.assertTrue(os.path.samefile(kept / "STOTSP.esm", mod / "STOTSP.esm"))
            self.assertEqual((mod / "Textures" / "rock.dds").read_bytes(), b"coretex")
            options = [r["path"].name for r in mock_fomod._discover(mod, set())]
            self.assertIn("010 Optional - Tamriel Data Integration", options)
            self.assertIn("100 Patch - Patch for Purists", options)
            self.assertNotIn("000 Core", options)


if __name__ == "__main__":
    unittest.main()