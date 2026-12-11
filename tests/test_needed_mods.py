"""Batch step 3: the download archive that holds a needed plugin, from a cached index of archive contents."""
import json
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import needed_mods  # noqa: E402


def make_zip(path, members):
    with zipfile.ZipFile(path, "w") as z:
        for name in members:
            z.writestr(name, b"TES3")


class NeededModsTests(unittest.TestCase):
    def test_the_needed_plugin_is_found_in_its_own_mod_rather_than_a_patch_bundle(self):
        with tempfile.TemporaryDirectory() as tmp:
            dl = Path(tmp) / "downloads"
            dl.mkdir()
            make_zip(dl / "Epic Plants-12345-1-0.zip", ["Data Files/Epic Plants.esp", "Textures/a.dds"])
            make_zip(dl / "Patch Bundle-999-2-0.zip", ["Patches/Epic Plants.esp", "Other.esp"])
            make_zip(dl / "Unrelated-1-0.zip", ["Meshes/x.nif"])
            index = Path(tmp) / "index.json"
            found = needed_mods.find_needed(["epic plants.esp", "Glow.esp"], dl, index, Path(tmp))
            self.assertEqual(found, {"epic plants.esp": dl / "Epic Plants-12345-1-0.zip", "Glow.esp": None})

    def test_asset_provider_search_reads_staged_documentation_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            downloads = root / "downloads"
            downloads.mkdir()
            plants = downloads / "Garden Plants.zip"
            maps = downloads / "Color Maps.zip"
            make_zip(plants, ["Meshes/a.nif"])
            make_zip(maps, ["Textures/a.dds"])
            with mock.patch.object(needed_mods, "documented_nexus_ids", return_value={}) as read_docs, \
                    mock.patch.object(needed_mods, "vortex_mod_titles", return_value={}):
                found = needed_mods.find_needed(["Garden Plants (mod)", "Color Maps (mod)"],
                                                downloads, root / "index.json", root)
            self.assertEqual(found, {"Garden Plants (mod)": plants, "Color Maps (mod)": maps})
            read_docs.assert_called_once_with(root)

    def test_unchanged_archives_are_not_opened_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            dl = Path(tmp) / "downloads"
            dl.mkdir()
            make_zip(dl / "A-1.zip", ["A.esp"])
            index = Path(tmp) / "index.json"
            needed_mods.archive_index(dl, index, None)
            with mock.patch.object(needed_mods.core_addons, "_members", side_effect=AssertionError("opened")):
                self.assertEqual(needed_mods.archive_index(dl, index, None), {"A-1.zip": ["A.esp"]})
            make_zip(dl / "B-1.zip", ["B.esm"])                                # a new archive is listed
            self.assertEqual(needed_mods.archive_index(dl, index, None)["B-1.zip"], ["B.esm"])
            self.assertEqual(json.loads(index.read_text())["version"], needed_mods.INDEX_VERSION)


class ModNameMatchTests(unittest.TestCase):
    """OAAB_Data's asset-only options name mods; the real archives (these are real names) rarely match exactly."""

    def test_option_names_find_misleadingly_named_archives(self):
        cases = {
            "glass glowset (mod)": "Definative Glass Glowset-42762-2-0-1758844090",
            "sm bitter coast tree replacer (mod)": "SM_Bitter Coast Tree-49883-1-0-1622322145",
            "improved kwama eggs and egg sacs (mod)": "Kwama Egg sacs and Eggs Replacer-43555-1-1",
            "better telvanni crystals (mod)": "Better Telvanni Crystal V2 4k-59196-1-0-1780326665",
            "glow in the dahrk (mod)": "Glow in the Dahrk-45886-3-3-0-1765851739",
        }
        with mock.patch.object(needed_mods, "vortex_mod_titles", return_value={}):
            for need, name in cases.items():
                self.assertTrue(needed_mods.names_mod(need, name), need)

    def test_vortex_titles_name_what_the_archive_name_hides(self):
        titles = {"all-in-one-46180-16-03-26-1773677704": "Epic Plants"}      # as Vortex records it
        with mock.patch.object(needed_mods, "vortex_mod_titles", return_value=titles):
            self.assertTrue(needed_mods.names_mod("epic plants (mod)", "All-in-one-46180-16-03-26-1773677704"))
        with mock.patch.object(needed_mods, "vortex_mod_titles", return_value={}):          # no Vortex
            self.assertFalse(needed_mods.names_mod("epic plants (mod)", "All-in-one-46180-16-03-26-1773677704"))

    def test_titles_are_read_from_the_vortex_hourly_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            backup = Path(tmp) / "Vortex" / "temp" / "state_backups_full" / "hourly.json"
            backup.parent.mkdir(parents=True)
            backup.write_text(json.dumps({"persistent": {"mods": {"morrowind": {
                "All-in-one-46180-1": {"attributes": {"modName": "Epic Plants", "fileName": "All-in-one-46180-1.rar"}},
                "No title": {"attributes": {}}}}}}), encoding="utf-8")
            needed_mods._VORTEX_TITLES.clear()
            with mock.patch.dict(os.environ, {"APPDATA": tmp}):
                titles = needed_mods.vortex_mod_titles()
            needed_mods._VORTEX_TITLES.clear()
        self.assertEqual(titles, {"all-in-one-46180-1": "Epic Plants"})

    def test_patches_and_other_mods_do_not_stand_in(self):
        with mock.patch.object(needed_mods, "vortex_mod_titles", return_value={}):
            self.assertFalse(needed_mods.names_mod("glass glowset (mod)", "Glass Glowset - Weapon Sheathing Patch-48602"))
            self.assertFalse(needed_mods.names_mod("rr - better crystals (mod)", "Better Telvanni Crystal V2 4k-59196"))
            self.assertFalse(needed_mods.names_mod("sm bitter coast tree replacer (mod)", "Glowing Bitter Coast-47946"))

    def test_the_closest_archive_is_chosen_for_a_mod_need(self):
        with tempfile.TemporaryDirectory() as tmp:
            dl = Path(tmp) / "downloads"
            dl.mkdir()
            for name in ("MET Glass Glowset Textures-50170-1-0.7z", "Definative Glass Glowset-42762-2-0.rar"):
                (dl / name).write_bytes(b"x")
            with mock.patch.object(needed_mods, "archive_index", return_value={}):
                found = needed_mods.find_needed(["glass glowset (mod)"], dl, Path(tmp) / "i.json", Path(tmp))
        self.assertEqual(found["glass glowset (mod)"].name, "Definative Glass Glowset-42762-2-0.rar")

    def test_animated_containers_prefers_the_full_mod_over_mesh_addon(self):
        with tempfile.TemporaryDirectory() as tmp:
            dl = Path(tmp) / "downloads"
            dl.mkdir()
            proper = dl / "MW Containers Animated-42238-2-10-1706266667.7z"
            optional = dl / "Some Improved Animated Containers-44321-0-2-1707072703.zip"
            optional.write_bytes(b"optional")
            proper.write_bytes(b"full")
            with mock.patch.object(needed_mods, "archive_index", return_value={}):
                found = needed_mods.find_needed(
                    ["animated containers (mod)"], dl, Path(tmp) / "i.json", Path(tmp))
        self.assertEqual(found["animated containers (mod)"], proper)


class NexusFallbackTests(unittest.TestCase):
    def test_a_missing_mod_opens_a_nexus_search_that_downloads_to_the_archive_folder(self):
        self.assertEqual(needed_mods.nexus_search_url("Knife_Ears for Bretons.esp"),
                         "https://www.nexusmods.com/games/morrowind/mods?keyword=Knife%20Ears%20for%20Bretons")
        with mock.patch("mwnexus_browser.open_page") as opened:
            needed_mods.search_on_nexus("Epic Plants.esp", Path("K:/dl"))
        self.assertEqual(opened.call_args.kwargs["download_dir"], Path("K:/dl"))
        self.assertTrue(opened.call_args.args[0].startswith("https://www.nexusmods.com/"))


class BatchPlanTests(unittest.TestCase):
    def test_held_needs_become_batch_items_ahead_of_the_package(self):
        import mwmanager_gui
        import mock_fomod
        with tempfile.TemporaryDirectory() as tmp:
            out, dl = Path(tmp) / "outputs", Path(tmp) / "downloads"
            out.mkdir()
            dl.mkdir()
            make_zip(dl / "Epic Plants-1-0.zip", ["Epic Plants.esp"])
            (out / mock_fomod.PENDING_FILE).write_text(json.dumps({"OAAB_Data": {
                "01 Epic": {"label": "Epic Plants", "needs": ["Epic Plants.esp"], "status": "waiting"},
                "02 Ears": {"label": "Knife Ears", "needs": ["Knife Ears.esp"], "status": "waiting"},
                "03 TD": {"label": "TD Patch", "needs": ["Tamriel_Data.esm"], "status": "waiting"},
                "04 Skip": {"label": "Unchosen", "needs": ["Other.esp"], "status": "not chosen"}}}), encoding="utf-8")
            lines = []
            missing = []
            with mock.patch.object(needed_mods, "search_on_nexus") as searched:
                items = mwmanager_gui.plan_needed_archives("OAAB_Data", out, dl, Path(tmp), set(),
                                                           ["Tamriel_Data.esm"], lines.append,
                                                           missing=missing)
            self.assertEqual([(Path(i["archive"]).name, i["plugins"], i["needed_by"]) for i in items],
                             [("Epic Plants-1-0.zip", ["Epic Plants.esp"], "OAAB_Data")])
            searched.assert_not_called()
            self.assertEqual([c["need"] for c in missing], ["Knife Ears.esp"])
            text = " ".join(lines)
            self.assertIn("needs Epic Plants.esp; staging Epic Plants-1-0.zip first", text)
            self.assertIn("needs the major master Tamriel_Data.esm; stage it from Major masters", text)
            self.assertIn("needs Knife Ears.esp, which isn't in your downloads", text)
            self.assertNotIn("opening a Nexus search", text)
            self.assertNotIn("Other.esp", text)                                  # not chosen: not fetched
            with mock.patch.object(needed_mods, "search_on_nexus") as forced:
                # search_missing=True used to auto-open; it must not, even if a caller still passes it
                forced_lines = []
                mwmanager_gui.plan_needed_archives(
                    "OAAB_Data", out, dl, Path(tmp), set(),
                    ["Tamriel_Data.esm"], forced_lines.append, search_missing=True)
                forced.assert_not_called()
            self.assertNotIn("opening a Nexus search", " ".join(forced_lines))

            queued = {str((dl / "Epic Plants-1-0.zip").resolve()).casefold()}
            with mock.patch.object(needed_mods, "search_on_nexus"):
                self.assertEqual(mwmanager_gui.plan_needed_archives("OAAB_Data", out, dl, Path(tmp), queued,
                                                                    ["Tamriel_Data.esm"], lines.append), [])


class UnreadableArchiveTests(unittest.TestCase):
    def test_an_archive_that_could_not_be_listed_is_tried_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            dl = Path(tmp) / "downloads"
            dl.mkdir()
            (dl / "Epic Plants-1.7z").write_bytes(b"7z")
            index = Path(tmp) / "index.json"
            with mock.patch.object(needed_mods.core_addons, "_members", return_value=([], "7-Zip is required")):
                self.assertEqual(needed_mods.archive_index(dl, index, None), {})
            with mock.patch.object(needed_mods.core_addons, "_members", return_value=(["Data/Epic Plants.esp"], None)):
                self.assertEqual(needed_mods.archive_index(dl, index, "7z.exe"), {"Epic Plants-1.7z": ["Epic Plants.esp"]})


if __name__ == "__main__":
    unittest.main()


class NexusIdMatchTests(unittest.TestCase):
    """A typoed archive name is still found when its Nexus id matches the need."""

    def test_markdown_links_name_the_nexus_id(self):
        text = ("- 04 **Better Telvanni Crystal Patch** -- install if you use "
                "[Better Telvanni Crystals](https://www.nexusmods.com/morrowind/mods/50818)\n"
                "- 09 **Epic Plants Patch** -- [Epic Plants](https://www.nexusmods.com/morrowind/mods/46180)")
        self.assertEqual(needed_mods.nexus_ids_from_text(text), {
            "better telvanni crystals": 50818,
            "epic plants": 46180,
        })

    def test_archive_id_comes_from_filename_metadata_then_vortex(self):
        typo = "Better Telvanni Cristals 2K-50818-1-11-1647894668.zip"
        self.assertEqual(needed_mods.archive_nexus_mod_id(typo), 50818)
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "odd-name.7z"
            archive.write_bytes(b"x")
            archive.with_name(archive.name + ".meta.json").write_text(
                json.dumps({"mod_id": 50818}), encoding="utf-8")
            self.assertEqual(needed_mods.archive_nexus_mod_id(archive), 50818)
        vortex = {"c:\\dl\\hidden.rar": {"mod_id": 49883, "name": "SM Bitter Coast Tree"}}
        self.assertEqual(needed_mods.archive_nexus_mod_id("hidden.rar", vortex=vortex), 49883)

    def test_typoed_cristals_archive_matches_by_nexus_id(self):
        typo = "Better Telvanni Cristals 2K-50818-1-11-1647894668.zip"
        with mock.patch.object(needed_mods, "vortex_mod_titles", return_value={}):
            self.assertFalse(needed_mods.names_mod("better telvanni crystals (mod)", Path(typo).stem))
            self.assertTrue(needed_mods.names_mod(
                "better telvanni crystals (mod)", Path(typo).stem, archive=typo, nexus_id=50818))

    def test_find_needed_uses_id_from_package_readme_before_the_typoed_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dl = root / "downloads"
            dl.mkdir()
            typo = dl / "Better Telvanni Cristals 2K-50818-1-11-1647894668.zip"
            typo.write_bytes(b"x")
            docs = root / "staging" / "major_masters" / "OAAB_Data" / "Docs"
            docs.mkdir(parents=True)
            (docs / "README.md").write_text(
                "install if you use [Better Telvanni Crystals]"
                "(https://www.nexusmods.com/morrowind/mods/50818)\n",
                encoding="utf-8")
            (root / "outputs").mkdir()
            with mock.patch.object(needed_mods, "archive_index", return_value={}),                     mock.patch.object(needed_mods, "vortex_mod_titles", return_value={}):
                found = needed_mods.find_needed(
                    ["better telvanni crystals (mod)"], dl, root / "i.json", root)
        self.assertEqual(found["better telvanni crystals (mod)"], typo)

    def test_find_needed_reads_a_readme_nested_under_docs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dl = root / "downloads"
            dl.mkdir()
            typo = dl / "Better Telvanni Cristals 2K-50818-1-11-1647894668.zip"
            typo.write_bytes(b"x")
            docs = root / "staging" / "major_masters" / "OAAB_Data" / "Docs" / "OAAB_Data"
            docs.mkdir(parents=True)
            (docs / "README.md").write_text(
                "install if you use [Better Telvanni Crystals]"
                "(https://www.nexusmods.com/morrowind/mods/50818)\n",
                encoding="utf-8")
            (root / "outputs").mkdir()
            with mock.patch.object(needed_mods, "archive_index", return_value={}),                     mock.patch.object(needed_mods, "vortex_mod_titles", return_value={}):
                found = needed_mods.find_needed(
                    ["better telvanni crystals (mod)"], dl, root / "i.json", root)
        self.assertEqual(found["better telvanni crystals (mod)"], typo)

    def test_a_different_mod_id_is_not_accepted_as_the_need(self):
        with mock.patch.object(needed_mods, "vortex_mod_titles", return_value={}):
            self.assertFalse(needed_mods.names_mod(
                "better telvanni crystals (mod)",
                "RR - Better Telvanni Cephalopod Armor-44837-1-2",
                archive="RR - Better Telvanni Cephalopod Armor-44837-1-2-1565790914.rar",
                nexus_id=50818))


def test_folder_names_do_not_parse_the_vortex_backup(monkeypatch):
    """A staged folder is not an archive; names_mod must not parse Vortex's hourly backup to match it."""
    calls = []
    monkeypatch.setattr("core_addons.vortex_downloads", lambda *a, **k: calls.append(1) or {})
    from needed_mods import archive_nexus_mod_id, names_mod
    assert archive_nexus_mod_id("00 Tamriel Rebuilt") is None
    assert names_mod("Tamriel Rebuilt (mod)", "00 Tamriel Rebuilt") is True
    assert calls == []


def test_family_prefix_oaab_shipwrecks_needs_oaab_data():
    from needed_mods import family_required_mods
    assert family_required_mods("OAAB Shipwrecks") == ["OAAB_Data.esm"]
    assert family_required_mods("OAAB_Tombs Extended") == ["OAAB_Data.esm"]


def test_family_prefix_skips_oaab_data_itself_and_mid_string_names():
    from needed_mods import family_required_mods
    assert family_required_mods("OAAB_Data") == []
    assert family_required_mods("OAAB_Data.esm") == []
    assert family_required_mods("SuperOAAB_Tombs") == []
    assert family_required_mods("The OAAB Shipwrecks pack") == []


def test_family_prefix_table_is_data_driven(tmp_path):
    from needed_mods import family_required_mods
    table = tmp_path / "families.json"
    table.write_text(
        '{"prefixes": [{"prefix": "ACME", "requires": "ACME_Data.esm"}]}',
        encoding="utf-8",
    )
    assert family_required_mods("ACME Tools", rules_path=table) == ["ACME_Data.esm"]
    assert family_required_mods("ACME_Data.esm", rules_path=table) == []
    assert family_required_mods("OAAB Shipwrecks", rules_path=table) == []


def test_family_prefix_aatl_main_needs_aatl_data():
    from needed_mods import family_required_mods
    assert family_required_mods("AATL Main") == ["AATL_Data.esm"]
    assert family_required_mods("AATL Compatibility Patches") == ["AATL_Data.esm"]
    assert family_required_mods("AATL 2K-4K HD Textures") == ["AATL_Data.esm"]


def test_family_prefix_skips_aatl_data_itself_and_mid_string_names():
    from needed_mods import family_required_mods
    assert family_required_mods("AATL Data") == []
    assert family_required_mods("AATL_Data.esm") == []
    assert family_required_mods("Not An AATL Main") == []


def test_family_pattern_tamriel_rebuilt_add_ons_need_the_mainland():
    from needed_mods import family_required_mods
    assert family_required_mods("Tamriel Rebuilt - Museum of Artifacts") == [
        "TR_Mainland.esm", "Tamriel_Data.esm"]
    assert family_required_mods("Tamriel_Rebuilt Soundtrack") == [
        "TR_Mainland.esm", "Tamriel_Data.esm"]
    assert family_required_mods("TamrielRebuiltDaeGlow") == [
        "TR_Mainland.esm", "Tamriel_Data.esm"]
    assert family_required_mods("TR Guard fix") == [
        "TR_Mainland.esm", "Tamriel_Data.esm"]
    assert family_required_mods("TR_at_cobblestone") == [
        "TR_Mainland.esm", "Tamriel_Data.esm"]


def test_family_pattern_skips_tamriel_rebuilt_base_and_mid_string_names():
    from needed_mods import family_required_mods
    assert family_required_mods("Tamriel Rebuilt") == []
    assert family_required_mods("TR_Mainland.esm") == []
    assert family_required_mods("Djangos Dialogue - Tamriel Rebuilt") == []
    assert family_required_mods("Guarded Dungeon Entrances for Tamriel Rebuilt") == []
    assert family_required_mods("Tamriel Data") == []
    assert family_required_mods("Tamrielic Integrations") == []


class RequiredCompanionArchivesTests(unittest.TestCase):
    """A package-wide notes require is resolved to the other Nexus file, not this package or a sibling file."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.downloads = self.root / "downloads"
        self.downloads.mkdir()
        self.mod = self.root / "Shalk Armor-55961-1-1-1739384301"
        self.mod.mkdir()
        self.cleaned = self.downloads / "Cleaned ESP ShalkArmor 60815 1.0 2026-11-01T03-19Z DBQdBeMF.rar"
        self.outskirts = self.downloads / "Urshilaku Outskirts - Glass And Shalk 60815 1.0 2026-11-01T03-17Z 3aD5aufC.rar"
        self.main = self.downloads / "Shalk Armor-55961-1-1-1739384301.7z"
        for path in (self.cleaned, self.outskirts, self.main):
            path.write_bytes(b"PK\x03\x04")
        self.index = {
            self.cleaned.name: ["VA_ShalkArmor.ESP"],
            self.outskirts.name: ["Urshilaku Outskirts - Glass and Shalk.ESP"],
            self.main.name: ["VA_ShalkArmor.ESP"],
        }
        self.req = {"name": "VA_ShalkArmor.ESP", "nexus_id": 60815}

    def test_the_cleaned_60815_archive_is_chosen_over_the_main_shalk_armor_archive(self):
        found = needed_mods.find_requirement_archive(
            self.req, self.downloads, self.root, index=self.index, vortex={})
        self.assertEqual(found, self.cleaned)

    def test_a_missing_cleaned_archive_is_reported(self):
        self.cleaned.unlink()
        found = needed_mods.find_requirement_archive(
            self.req, self.downloads, self.root, index=self.index, vortex={})
        self.assertIsNone(found)
        messages = []
        items, missing = needed_mods.plan_required_companion_archives(
            self.mod, self.downloads, self.root, current_archive=self.main,
            index=self.index, progress=messages.append, vortex={})
        self.assertEqual(items, [])
        self.assertEqual(missing[0]["need"], "VA_ShalkArmor.ESP")
        self.assertEqual(missing[0]["nexus_id"], 60815)
        self.assertTrue(any("not in your downloads" in line for line in messages))

    def test_the_companion_is_queued_after_the_package(self):
        messages = []
        items, missing = needed_mods.plan_required_companion_archives(
            self.mod, self.downloads, self.root, current_archive=self.main,
            index=self.index, progress=messages.append, vortex={})
        self.assertEqual(missing, [])
        self.assertEqual(len(items), 1)
        self.assertEqual(Path(items[0]["archive"]), self.cleaned)
        self.assertEqual(items[0]["plugins"], ["VA_ShalkArmor.ESP"])
        self.assertTrue(items[0]["required_companion"])
        self.assertTrue(any("staging" in line and "after this package" in line for line in messages))
