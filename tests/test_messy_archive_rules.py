"""Rule-based messy-archive fixes: compression ratio, Nexus-id dedup, utility name matching."""
import struct
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import plugin_install  # noqa: E402
from core_addons import _archive_rank  # noqa: E402
from tools.archive_corpus import build  # noqa: E402


def _item(name, nexus, plugins, **extra):
    item = {
        "archive": name,
        "plugins": list(plugins),
        "plugin_masters": {},
        "asset_count": extra.get("asset_count", 1),
        "download_time": 0,
        "archive_rank": list(_archive_rank(Path(name))),
        "nexus_mod_id": nexus,
        "has_mwse": False,
        "has_fomod": False,
        "has_bain": False,
        "replacer": False,
        "rank": (2, 0, 0, 0, name.casefold()),
        "blocked": False,
        "problem": "",
        "selected_plugins": list(plugins),
    }
    item.update(extra)
    return item


def _dedup(items, tmp: Path):
    (tmp / "outputs").mkdir(exist_ok=True)
    return plugin_install.deduplicate_and_order(items, set(), tmp)


class CompressionRatioAssetTests(unittest.TestCase):
    def test_a_flat_texture_under_the_asset_threshold_is_not_a_ratio_anomaly(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / "into-the-abyss.zip"
            with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.writestr("00 Core/Textures/INTA/c/Weaver_g.dds", b"\0" * (3 * 1024 * 1024))
                zf.writestr("Into the Abyss.esp", b"TES3")
            report = plugin_install.analyze_archive({"archive": str(archive)}, root)
            codes = {finding["code"] for finding in report["findings"]}
            self.assertNotIn("compression_ratio_anomaly", codes)
            self.assertFalse(report["blocked"])

    def test_a_complete_block_compressed_dds_can_exceed_the_ratio_threshold(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / "high-ratio-dds.zip"
            header = bytearray(128)
            struct.pack_into("<4s4I", header, 0, b"DDS ", 124, 0x81007, 4096, 4096)
            struct.pack_into("<II4s", header, 76, 32, 4, b"DXT1")
            texture = header + bytes(8 * 1024 * 1024)
            with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.writestr("Textures/Complete.dds", texture)
                zf.writestr("Textures/ExtraData.dds", texture + b"extra")
            report = plugin_install.analyze_archive({"archive": str(archive)}, root)
            paths = [f["path"] for f in report["findings"] if f["code"] == "compression_ratio_anomaly"]
            self.assertEqual(paths, ["Textures/ExtraData.dds"])

    def test_the_corpus_zip_bomb_texture_is_still_flagged(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = {path.name: path for path in build(Path(tmp) / "corpus")}
            report = plugin_install.analyze_archive({"archive": str(paths["high-ratio.zip"])}, Path(tmp))
            self.assertIn("compression_ratio_anomaly", {finding["code"] for finding in report["findings"]})
            self.assertTrue(report["blocked"])

    def test_a_highly_compressed_non_asset_is_still_flagged(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "payload.zip"
            with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.writestr("payload.bin", b"A" * (2 * 1024 * 1024))
            report = plugin_install.analyze_archive({"archive": str(archive)}, Path(tmp))
            self.assertIn("compression_ratio_anomaly", {finding["code"] for finding in report["findings"]})


class ArchiveFormatTests(unittest.TestCase):
    def test_seven_zip_download_named_zip_can_be_scanned_and_extracted(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            seven_zip = plugin_install._seven_zip(root)
            if not seven_zip:
                self.skipTest("7-Zip is required to build the archive fixture")
            plugin = root / "Example.esp"
            contents = b"TES3" + bytes(12)
            plugin.write_bytes(contents)
            downloads = root / "downloads"
            downloads.mkdir()
            archive = downloads / "Mislabeled.zip"
            subprocess.run([seven_zip, "a", "-t7z", str(archive), plugin.name],
                           cwd=root, capture_output=True, check=True)

            (item,) = plugin_install.scan_archives(downloads, root)
            self.assertFalse(item["blocked"], item["problem"])
            self.assertEqual(item["plugin_masters"], {"Example.esp": []})
            package = plugin_install.extract_archive(item, root / "staged", root)
            self.assertEqual((package / plugin.name).read_bytes(), contents)


class NexusIdDedupTests(unittest.TestCase):
    def test_extras_do_not_drop_the_main_doors_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            items = [
                _item("The Doors of Oblivion-44398-1-0.rar", "44398", ["The Doors of Oblivion.esp"], asset_count=400),
                _item("The Doors of Oblivion 1.4 missing files plus extras-44398-1-4-1551761702.rar",
                      "44398", [], asset_count=46),
            ]
            kept = {Path(item["archive"]).name for item in _dedup(items, root)}
            self.assertEqual(kept, {
                "The Doors of Oblivion-44398-1-0.rar",
                "The Doors of Oblivion 1.4 missing files plus extras-44398-1-4-1551761702.rar",
            })

    def test_tribunal_and_vanilla_variants_are_both_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            items = [
                _item("djg_tidr_tribunal-34851.7z", "34851", ["TIDR - Tribunal.ESP"]),
                _item("djg_tidr_vanillamw-34851.7z", "34851", ["TIDR - Red Lights MW.ESP", "TIDR - Toxic Waste.ESP"]),
            ]
            kept = {Path(item["archive"]).name for item in _dedup(items, Path(tmp))}
            self.assertEqual(kept, {"djg_tidr_tribunal-34851.7z", "djg_tidr_vanillamw-34851.7z"})

    def test_deployments_without_archive_ranks_do_not_hide_candidates(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager = Path(tmp)
            unknown = _item("Unknown-12345-1-0.zip", "12345", ["Unknown.esp"])
            known = _item("Known-23456-1-0.zip", "23456", ["Known.esp"])
            plugin_install._write_deployment_state(manager, {"version": 1, "deployments": [
                {"plugins": ["Unknown.esp", "Known.esp"], "rank": None},
                {"plugins": ["Known.esp"], "rank": known["archive_rank"]},
            ]})
            self.assertEqual(_dedup([unknown, known], manager), [unknown])

    def test_a_newer_main_version_still_supersedes_the_older_main(self):
        with tempfile.TemporaryDirectory() as tmp:
            items = [
                _item("Cool Mod-12345-1-0.zip", "12345", ["Cool.esp"]),
                _item("Cool Mod-12345-1-1.zip", "12345", ["Cool.esp"]),
            ]
            kept = [Path(item["archive"]).name for item in _dedup(items, Path(tmp))]
            self.assertEqual(kept, ["Cool Mod-12345-1-1.zip"])


class OptionalMasterTests(unittest.TestCase):
    def test_missing_masters_in_separate_addons_go_to_option_review(self):
        configurations = [
            ("Core.esm", r"Mod Addons\Extra.esp"),
            (r"Base Mod\Core.esm", r"Patches and Addons\Extra.esp"),
            (r"00Core\Data Files\Core.esm", r"03SMSOP\Extra.esp"),
        ]
        for core, addon in configurations:
            with self.subTest(core=core, addon=addon), tempfile.TemporaryDirectory() as tmp:
                candidate = _item("Mod.zip", None, ["Core.esm", "Extra.esp"],
                                  plugin_masters={"Extra.esp": ["Unavailable.esm"]},
                                  archive_risk={"member_names": [core, addon]})
                (found,) = _dedup([candidate], Path(tmp))
                self.assertFalse(found["blocked"])
                self.assertIn("Master requirements are checked after options", found["problem"])

    def test_missing_masters_in_base_content_still_block_the_archive(self):
        configurations = [
            ["Core.esm", "Extra.esp"],
            [r"00 Core\Core.esm", r"00 Core\Data Files\Extra.esp"],
            [r"Addons\Core.esm", r"Addons\Extra.esp"],
            ["Core.esm", "Extra.esp", r"Optional\Extra.esp"],
        ]
        for members in configurations:
            with self.subTest(members=members), tempfile.TemporaryDirectory() as tmp:
                candidate = _item("Mod.zip", None, ["Core.esm", "Extra.esp"],
                                  plugin_masters={"Extra.esp": ["Unavailable.esm"]},
                                  archive_risk={"member_names": members})
                (found,) = _dedup([candidate], Path(tmp))
                self.assertTrue(found["blocked"])
                self.assertIn("Missing required master(s): Unavailable.esm", found["problem"])


class UtilityNameAndPayloadMessageTests(unittest.TestCase):
    def test_mwse_edition_label_does_not_make_an_addon_a_standalone_utility(self):
        for name in (
            "Sheathe Your Weapon - MWSE-54117-1-1-1741539956.zip",
            "Improved Global Map Markers MWSE 56554 1.7 2026-09-17T12-25Z OmEgmwZv.zip",
        ):
            with self.subTest(name=name):
                self.assertIsNone(plugin_install._utility_archive_route(Path(name), {"title": Path(name).stem}))
        self.assertIsNotNone(plugin_install._utility_archive_route(Path("MWSE-45468.zip"), {}))

    def test_breezify_matches_with_an_author_prefix(self):
        route = plugin_install._utility_archive_route(
            Path("Vurt's Breezify V1.0 60580 1.0 2026-10-20T05-50Z M4op4Ni1.zip"), {})
        self.assertIsNotNone(route)
        self.assertEqual(route[0], "root")
        self.assertIn("Breezify belongs in the Morrowind root", route[1])

    def test_an_unprefixed_breezify_archive_still_matches(self):
        route = plugin_install._utility_archive_route(Path("Breezify V1.0.zip"), {})
        self.assertIsNotNone(route)
        self.assertIn("Breezify", route[1])

    def test_a_recognized_utility_problem_is_the_route_reason_not_a_payload_wall(self):
        findings = [
            plugin_install._risk_finding("high", "suspicious_payload",
                                         "Archive contains executable, library, or script payload: python/python.exe",
                                         path="python/python.exe")
            for _ in range(20)
        ]
        text = plugin_install._scan_problem_text(
            {"findings": findings},
            "Breezify belongs in the Morrowind root; root utility deployment is not available yet.",
        )
        self.assertEqual(
            text,
            "Breezify belongs in the Morrowind root; root utility deployment is not available yet.",
        )
        self.assertNotIn("python.exe", text)

    def test_many_unmatched_payloads_are_summarized_in_one_line(self):
        findings = [
            plugin_install._risk_finding(
                "high", "suspicious_payload",
                "Archive contains executable, library, or script payload: python/Lib/a%s.pyc" % i,
                path="python/Lib/a%s.pyc" % i,
            )
            for i in range(12)
        ]
        text = plugin_install._scan_problem_text({"findings": findings})
        self.assertIn("12 executable, library, or script files", text)
        self.assertIn("for example python/Lib/a0.pyc", text)
        self.assertIn("needs review or a utility installer", text)
        self.assertLess(text.count(";"), 3)


if __name__ == "__main__":
    unittest.main()
