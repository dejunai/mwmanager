"""Required mods in FOMOD optional choices and BAIN folders, from XML and option text."""
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
import xml.etree.ElementTree as ET
import zipfile

import mock_fomod


FOMOD_PATTERN = """<?xml version="1.0" encoding="utf-8"?>
<config xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
  <moduleName>Diverse Blood sample</moduleName>
  <installSteps>
    <installStep name="Plugins">
      <optionalFileGroups>
        <group name="Patches" type="SelectAny">
          <plugins>
            <plugin name="Tamriel Data patch">
              <description>Blood for Tamriel Data lands.</description>
              <files><file source="td.esp" destination="td.esp"/></files>
              <typeDescriptor>
                <dependencyType>
                  <defaultType name="Optional"/>
                  <patterns>
                    <pattern>
                      <dependencies operator="And">
                        <fileDependency file="Tamriel_Data.esm" state="Active"/>
                      </dependencies>
                      <type name="Recommended"/>
                    </pattern>
                  </patterns>
                </dependencyType>
              </typeDescriptor>
            </plugin>
            <plugin name="Without that land">
              <description>Use this if Tamriel Data is not installed.</description>
              <files><file source="vanilla.esp" destination="vanilla.esp"/></files>
              <typeDescriptor>
                <dependencyType>
                  <defaultType name="Optional"/>
                  <patterns>
                    <pattern>
                      <dependencies>
                        <fileDependency file="Tamriel_Data.esm" state="Missing"/>
                      </dependencies>
                      <type name="Recommended"/>
                    </pattern>
                  </patterns>
                </dependencyType>
              </typeDescriptor>
            </plugin>
            <plugin name="Incompatible extra">
              <description>Do not use with the incompatible plugin.</description>
              <files><file source="extra.esp" destination="extra.esp"/></files>
              <typeDescriptor>
                <dependencyType>
                  <defaultType name="Optional"/>
                  <patterns>
                    <pattern>
                      <dependencies>
                        <fileDependency file="Incompatible.esm" state="Active"/>
                      </dependencies>
                      <type name="NotUsable"/>
                    </pattern>
                  </patterns>
                </dependencyType>
              </typeDescriptor>
            </plugin>
          </plugins>
        </group>
      </optionalFileGroups>
    </installStep>
  </installSteps>
</config>
"""

FOMOD_MODULE_AND_TEXT = """<?xml version="1.0" encoding="utf-8"?>
<config>
  <moduleName>Text and module deps</moduleName>
  <moduleDependencies operator="And">
    <fileDependency file="OAAB_Data.esm" state="Active"/>
  </moduleDependencies>
  <installSteps>
    <installStep name="Options">
      <optionalFileGroups>
        <group name="Compatibility" type="SelectAny">
          <plugins>
            <plugin name="Patch for BCOM">
              <description>Requires AATL_Data. Install this if you use Beautiful Cities.</description>
              <files><folder source="bcom" destination=""/></files>
              <typeDescriptor><type name="Optional"/></typeDescriptor>
            </plugin>
          </plugins>
        </group>
      </optionalFileGroups>
    </installStep>
  </installSteps>
</config>
"""


def _write_fomod(root: Path, xml: str) -> Path:
    config = root / "fomod" / "ModuleConfig.xml"
    config.parent.mkdir(parents=True)
    config.write_text(xml, encoding="utf-8")
    return root


def _discover(mod: Path):
    with redirect_stdout(io.StringIO()) as out:
        records = mock_fomod._discover_fomod(mod, set())
        mock_fomod._attach_requires(records, mod, mod / "manager")
    return records, out.getvalue()


class FomodRequirementTests(unittest.TestCase):
    def test_regular_plugin_stage_records_archive_identity(self):
        import plugin_install
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / "Mod.zip"
            with zipfile.ZipFile(archive, "w") as payload:
                payload.writestr("Patch.esp", b"plugin")
            package = plugin_install.extract_archive({"archive": str(archive), "nexus_mod_id": "12345"},
                                                     root / "staged", root)
            self.assertEqual(mock_fomod._selection_identity(package),
                             "nexus:12345:sha256:" + plugin_install._sha256_file(archive))

    def test_dependency_pattern_recommended_names_the_required_plugin(self):
        with tempfile.TemporaryDirectory() as tmp:
            mod = _write_fomod(Path(tmp) / "mod", FOMOD_PATTERN)
            records, log = _discover(mod)
            patch = next(item for item in records if item["label"] == "Tamriel Data patch")
            self.assertIn("tamriel_data.esm", {name.casefold() for name in patch["targets"]})
            names = {req["name"].casefold() for req in patch["requires"]}
            self.assertIn("tamriel_data.esm", names)
            self.assertIn("MWMANAGER-DETAIL:", log)
            self.assertIn("Tamriel_Data.esm", log)
            self.assertIn("fileDependency", log)

    def test_missing_state_is_not_a_requirement(self):
        with tempfile.TemporaryDirectory() as tmp:
            records, _log = _discover(_write_fomod(Path(tmp) / "mod", FOMOD_PATTERN))
            vanilla = next(item for item in records if item["label"] == "Without that land")
            self.assertNotIn("tamriel_data.esm", {name.casefold() for name in vanilla["targets"]})
            self.assertFalse(any("tamriel_data" in req["name"].casefold() for req in vanilla["requires"]))

    def test_notusable_pattern_is_not_treated_as_a_requirement(self):
        root = ET.fromstring(FOMOD_PATTERN)
        plugin = next(el for el in root.iter()
                      if el.tag.rsplit('}', 1)[-1].casefold() == 'plugin'
                      and el.attrib.get('name') == 'Incompatible extra')
        self.assertEqual(mock_fomod._fomod_option_needed_files(plugin), [])
        with tempfile.TemporaryDirectory() as tmp:
            mod = _write_fomod(Path(tmp) / "mod", FOMOD_PATTERN)
            records = mock_fomod._discover_fomod(mod, set())
            types = {item["label"]: item["option_type"] for item in records}
            self.assertEqual(types["Incompatible extra"], "Optional")
            self.assertEqual(types["Without that land"], "Recommended")
            self.assertEqual(types["Tamriel Data patch"], "Optional")
            records = mock_fomod._discover_fomod(mod, {"incompatible.esm", "tamriel_data.esm"})
            types = {item["label"]: item["option_type"] for item in records}
            self.assertNotIn("Incompatible extra", types)
            self.assertEqual(types["Tamriel Data patch"], "Recommended")
            self.assertEqual(types["Without that land"], "Optional")

    def test_optional_plugin_and_conditional_files_use_one_priority_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            package = _write_fomod(root / "mod", """<config>
              <installSteps><installStep><optionalFileGroups><group><plugins>
                <plugin name="Patch"><files>
                  <file source="patch/Patch.esp" destination="Patch.esp" priority="9"/>
                </files></plugin>
              </plugins></group></optionalFileGroups></installStep></installSteps>
              <conditionalFileInstalls><patterns><pattern>
                <dependencies><fileDependency file="Base.esm" state="Active"/></dependencies>
                <files><file source="fallback/patch.esp" destination="patch.esp" priority="1"/>
                       <file source="fallback/extra.esp" destination="extra.esp"/></files>
              </pattern></patterns></conditionalFileInstalls>
            </config>""")
            for rel, content in [("patch/Patch.esp", b"selected"), ("fallback/patch.esp", b"fallback"),
                                 ("fallback/extra.esp", b"conditional")]:
                path = package / rel
                path.parent.mkdir(exist_ok=True)
                path.write_bytes(content)
            records = mock_fomod._discover_fomod(package, {"base.esm"})
            chosen = {records[0]["key"]}
            backup = root / "backup"
            state = mock_fomod._activate(package, "Pack", records, chosen, {}, backup, {"base.esm"})
            self.assertEqual((package / "Patch.esp").read_bytes(), b"selected")
            self.assertEqual((package / "extra.esp").read_bytes(), b"conditional")
            self.assertEqual(set(state["files"]), {"Patch.esp", "extra.esp"})
            mock_fomod._activate(package, "Pack", records, set(), state, backup, {"base.esm"}, set())
            self.assertFalse((package / "Patch.esp").exists())
            self.assertFalse((package / "extra.esp").exists())

    def test_flag_dependent_step_and_required_option_follow_choices(self):
        with tempfile.TemporaryDirectory() as tmp:
            package = _write_fomod(Path(tmp) / "mod", """<config><installSteps>
              <installStep><group><plugin name="Enable">
                <conditionFlags><flag name="enabled">yes</flag></conditionFlags>
              </plugin></group></installStep>
              <installStep><visible><flagDependency flag="enabled" value="yes"/></visible>
                <group><plugin name="Patch"><typeDescriptor><dependencyType>
                  <defaultType name="NotUsable"/><patterns><pattern>
                    <dependencies><flagDependency flag="enabled" value="yes"/></dependencies>
                    <type name="Required"/>
                  </pattern></patterns>
                </dependencyType></typeDescriptor></plugin></group>
              </installStep>
            </installSteps></config>""")
            enable, patch = mock_fomod._discover_fomod(package, set())
            resolve = mock_fomod._resolve_fomod_choices
            self.assertEqual(resolve([enable, patch], {patch["key"]})[0], set())
            self.assertEqual(resolve([enable, patch], {enable["key"]})[0], {enable["key"], patch["key"]})

    def test_module_dependencies_and_option_text_are_detected(self):
        with tempfile.TemporaryDirectory() as tmp:
            records, log = _discover(_write_fomod(Path(tmp) / "mod", FOMOD_MODULE_AND_TEXT))
            installer = next(item for item in records if item.get("key") == "fomod:required")
            self.assertIn("oaab_data.esm", {name.casefold() for name in installer["targets"]})
            self.assertIn("moduleDependencies", log)
            patch = next(item for item in records if item["label"] == "Patch for BCOM")
            names = {req["name"].casefold() for req in patch["requires"]}
            self.assertTrue(any("bcom" in name for name in names), names)
            self.assertTrue(any("aatl data" in name or "aatl_data" in name for name in names), names)
            self.assertTrue(any("beautiful cities" in name for name in names), names)

    def test_base_game_masters_are_not_reported(self):
        self.assertEqual(mock_fomod._text_needed_mods("Requires Tribunal and Bloodmoon"), [])
        self.assertIn("Tamriel_Data.esm", mock_fomod._text_needed_mods("Requires Tamriel_Data.esm"))


class BainRequirementTests(unittest.TestCase):
    def test_folder_name_and_readme_name_required_mods(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "mod"
            option = root / "00 Core"
            option.mkdir(parents=True)
            (option / "core.esp").write_bytes(b"not-a-plugin")
            patch = root / "10 Patch for Tamriel Rebuilt"
            patch.mkdir()
            (patch / "readme.txt").write_text("Requires OAAB_Data.esm.\n", encoding="utf-8")
            (patch / "patch.esp").write_bytes(b"not-a-plugin")
            # Extras layout is what _option_dirs looks at after tidy; put folders under Extras too.
            extras = root / "Extras"
            extras.mkdir()
            (extras / "10 Patch for Tamriel Rebuilt").mkdir()
            (extras / "10 Patch for Tamriel Rebuilt" / "readme.txt").write_text(
                "Requires OAAB_Data.esm.\n", encoding="utf-8")
            (extras / "10 Patch for Tamriel Rebuilt" / "patch.esp").write_bytes(b"not-a-plugin")
            with redirect_stdout(io.StringIO()) as out:
                records = mock_fomod._discover(root, set())
                mock_fomod._attach_requires(records, root, root / "manager")
            log = out.getvalue()
            patch_rec = next(item for item in records if "Tamriel Rebuilt" in item["label"]
                             or "tamriel rebuilt" in item.get("key", "").casefold())
            names = {req["name"].casefold() for req in patch_rec["requires"]}
            self.assertTrue(any("oaab_data.esm" in name for name in names), names)
            self.assertTrue(any("tamriel rebuilt" in name or "tr_mainland" in name or "tr mainland" in name
                                for name in names), names)
            self.assertIn("MWMANAGER-DETAIL:", log)



    def test_folder_ending_in_patch_names_the_required_mod(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "mod"
            extras = root / "Extras"
            (extras / "00 Core").mkdir(parents=True)
            (extras / "00 Core" / "core.esp").write_bytes(b"not-a-plugin")
            glow = extras / "04 - Optional - Glow in the Dahrk Patch"
            glow.mkdir()
            (glow / "readme.txt").write_text("Optional meshes.\n", encoding="utf-8")
            (glow / "glow.esp").write_bytes(b"not-a-plugin")
            data = extras / "01 Tamriel_Data Patch"
            data.mkdir()
            (data / "readme.txt").write_text("TD patch.\n", encoding="utf-8")
            (data / "td.esp").write_bytes(b"not-a-plugin")
            with redirect_stdout(io.StringIO()):
                records = mock_fomod._discover(root, set())
                mock_fomod._attach_requires(records, root, root / "manager")
            def names_for(rec):
                found = {str(name).casefold() for name in rec.get("targets") or []}
                for req in rec.get("requires") or []:
                    found.add((req["name"] if isinstance(req, dict) else str(req)).casefold())
                return found
            glow_rec = next(item for item in records if "glow in the dahrk" in item["label"].casefold())
            self.assertTrue(any("glow in the dahrk" in name for name in names_for(glow_rec)), names_for(glow_rec))
            td_rec = next(item for item in records if "tamriel_data" in item["label"].casefold())
            self.assertTrue(any("tamriel_data" in name or "tamriel data" in name for name in names_for(td_rec)),
                            names_for(td_rec))
            self.assertIn("OAAB_Data (mod)", mock_fomod._text_needed_mods("03 OAAB_Data Addon"))
            self.assertIn("TR (mod)", mock_fomod._text_needed_mods("01 TR Version"))
            self.assertEqual(mock_fomod._text_needed_mods("02 Vanilla"), [])


FOMOD_README_GROUP = """<?xml version="1.0" encoding="UTF-8"?>
<config xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
  <moduleName>Notes pack</moduleName>
  <installSteps>
    <installStep name="ReadMes">
      <optionalFileGroups>
        <group name="ReadMes" type="SelectAny">
          <plugins>
            <plugin name="Notes on Compatibility">
              <description>Requires Better Armors.</description>
              <files><file source="notes.txt" destination="notes.txt"/></files>
              <typeDescriptor><type name="Optional"/></typeDescriptor>
            </plugin>
          </plugins>
        </group>
      </optionalFileGroups>
    </installStep>
  </installSteps>
</config>
"""


class FomodDocSkipTests(unittest.TestCase):
    def test_readmes_group_is_not_offered(self):
        with tempfile.TemporaryDirectory() as tmp:
            records, _log = _discover(_write_fomod(Path(tmp) / "mod", FOMOD_README_GROUP))
            self.assertFalse(any(item["label"] == "Notes on Compatibility" for item in records), records)



    def test_oaab_named_package_requires_oaab_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "OAAB Shipwrecks"
            extras = root / "Extras"
            core = extras / "00 Core"
            core.mkdir(parents=True)
            (core / "ship.esp").write_bytes(b"not-a-plugin")
            with redirect_stdout(io.StringIO()) as out:
                records = mock_fomod._discover(root, set())
                mock_fomod._attach_requires(records, root, root / "manager")
            log = out.getvalue()
            names = set()
            for rec in records:
                names.update(str(n).casefold() for n in rec.get("targets") or [])
                for req in rec.get("requires") or []:
                    names.add((req["name"] if isinstance(req, dict) else str(req)).casefold())
            self.assertTrue(any("oaab_data" in name for name in names), names)
            self.assertIn("family prefix", log)
            self.assertIn("OAAB_Data.esm", log)

    def test_oaab_data_package_does_not_require_itself(self):
        self.assertEqual(mock_fomod._text_needed_mods("OAAB_Data"), [])
        self.assertIn("OAAB_Data.esm", mock_fomod._text_needed_mods("Patch for OAAB Shipwrecks"))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "OAAB_Data"
            extras = root / "Extras"
            core = extras / "00 Core"
            core.mkdir(parents=True)
            (core / "OAAB_Data.esm").write_bytes(b"not-a-plugin")
            with redirect_stdout(io.StringIO()) as out:
                mock_fomod._discover(root, set())
            self.assertNotIn("family prefix", out.getvalue())

if __name__ == "__main__":
    unittest.main()


def test_available_staged_plugins_include_only_active_and_mandatory_files(tmp_path):
    from mock_fomod import _available_staged_plugins

    for name in (
        "Root.esm", "Data Files/Nested.esp", "Extras/00_Core/Required.esm",
        "Extras/00 - Data Files/Also Required.esp", "Extras/Alternate.esp",
        "Extras/Unused-at-Install/00 Core/Unused.esp", "Extras/00 Core/Off/Disabled.esp",
    ):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    assert _available_staged_plugins(tmp_path) == {
        "root.esm", "nested.esp", "required.esm", "also required.esp",
    }


def test_bain_readme_does_not_make_the_options_own_plugin_a_requirement(tmp_path):
    from mock_fomod import _discover

    option = tmp_path / "Extras" / "02 Firemoth Remover"
    option.mkdir(parents=True)
    (option / "TR_Firemoth_remover.esp").touch()
    (option / "README.txt").write_text(
        "TR_Firemoth_remover.esp removes the Tamriel Rebuilt version of Firemoth.\n"
        "Requires Tamriel_Data.esm.", encoding="utf-8")
    record, = _discover(tmp_path, {"tr_firemoth_remover.esp", "tamriel_data.esm"})
    assert "tr_firemoth_remover.esp" not in record["targets"]
    assert "tamriel_data.esm" in record["targets"]
