"""FOMOD options that only set flags install files through conditionalFileInstalls."""
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mock_fomod  # noqa: E402


CONFIG = """<?xml version="1.0" encoding="utf-8"?>
<config>
  <moduleName>Flag Matrix Pack</moduleName>
  <installSteps>
    <installStep name="Style">
      <optionalFileGroups>
        <group name="Style" type="SelectExactlyOne">
          <plugins>
            <plugin name="Combo A">
              <conditionFlags><flag name="ComboA">Active</flag></conditionFlags>
              <typeDescriptor><type name="Optional"/></typeDescriptor>
            </plugin>
            <plugin name="Combo B">
              <conditionFlags><flag name="ComboB">Active</flag></conditionFlags>
              <typeDescriptor><type name="Optional"/></typeDescriptor>
            </plugin>
          </plugins>
        </group>
      </optionalFileGroups>
    </installStep>
    <installStep name="Resolution">
      <optionalFileGroups>
        <group name="Resolution" type="SelectExactlyOne">
          <plugins>
            <plugin name="1k">
              <conditionFlags><flag name="1k">Active</flag></conditionFlags>
              <typeDescriptor><type name="Optional"/></typeDescriptor>
            </plugin>
          </plugins>
        </group>
      </optionalFileGroups>
    </installStep>
  </installSteps>
  <conditionalFileInstalls>
    <patterns>
      <pattern>
        <dependencies operator="And">
          <flagDependency flag="ComboA" value="Active"/>
          <flagDependency flag="1k" value="Active"/>
        </dependencies>
        <files>
          <folder source="01 Combo A - 1k\\Textures" destination="Textures" priority="0" />
        </files>
      </pattern>
      <pattern>
        <dependencies operator="And">
          <flagDependency flag="ComboB" value="Active"/>
          <flagDependency flag="1k" value="Active"/>
        </dependencies>
        <files>
          <folder source="02 Combo B - 1k\\Textures" destination="Textures" priority="0" />
        </files>
      </pattern>
    </patterns>
  </conditionalFileInstalls>
</config>
"""


def _write_matrix(root: Path, extras: bool) -> Path:
    package = root / "Flag Matrix Pack-1"
    package.mkdir()
    dest = package / "Extras" / "Flag Matrix Pack" if extras else package
    (dest / "fomod").mkdir(parents=True)
    (dest / "fomod" / "ModuleConfig.xml").write_text(CONFIG, encoding="utf-8")
    for folder, payload in (("01 Combo A - 1k", b"combo-a"), ("02 Combo B - 1k", b"combo-b")):
        path = dest / folder / "Textures" / "tx_sample.dds"
        path.parent.mkdir(parents=True)
        path.write_bytes(payload)
    return package


def _activate(package: Path, labels: set[str]) -> None:
    records = mock_fomod._discover_fomod(package, set())
    by_label = {item["label"]: item for item in records}
    chosen = {by_label[label]["key"] for label in labels}
    backup = package / "Off" / "option-backups"
    backup.mkdir(parents=True, exist_ok=True)
    mock_fomod._activate(package, package.name, records, chosen, {}, backup)


class ConditionalFlagInstalls(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_discover_records_flags_and_leaves_payloads_empty(self):
        package = _write_matrix(self.root, extras=False)
        records = mock_fomod._discover_fomod(package, set())
        self.assertEqual({item["label"] for item in records}, {"Combo A", "Combo B", "1k"})
        for item in records:
            self.assertEqual(item["payload_files"], {})
            self.assertEqual(item["all_payload_files"], {})
        flags = {item["label"]: item["condition_flags"] for item in records}
        self.assertEqual(flags["Combo A"], {"ComboA": "Active"})
        self.assertEqual(flags["Combo B"], {"ComboB": "Active"})
        self.assertEqual(flags["1k"], {"1k": "Active"})

    def test_matching_flags_install_the_pattern_folder_at_the_package_root(self):
        package = _write_matrix(self.root, extras=False)
        _activate(package, {"Combo A", "1k"})
        installed = package / "Textures" / "tx_sample.dds"
        self.assertTrue(installed.is_file())
        self.assertEqual(installed.read_bytes(), b"combo-a")
        self.assertFalse((package / "02 Combo B - 1k" / "Textures" / "tx_sample.dds").samefile(installed)
                         if (package / "02 Combo B - 1k" / "Textures" / "tx_sample.dds").exists() else True)

    def test_a_different_flag_pair_installs_the_other_pattern(self):
        package = _write_matrix(self.root, extras=False)
        _activate(package, {"Combo B", "1k"})
        installed = package / "Textures" / "tx_sample.dds"
        self.assertTrue(installed.is_file())
        self.assertEqual(installed.read_bytes(), b"combo-b")

    def test_an_incomplete_flag_set_installs_nothing(self):
        package = _write_matrix(self.root, extras=False)
        _activate(package, {"Combo A"})
        self.assertFalse((package / "Textures" / "tx_sample.dds").exists())

    def test_conditional_plugins_use_saved_active_order_and_do_not_appear_as_manual_choices(self):
        package = self.root / "stage" / "Conditional"
        data = self.root / "game" / "Data Files"
        output = self.root / "outputs"
        data.mkdir(parents=True)
        (package / "fomod").mkdir(parents=True)
        output.mkdir()
        (data / "Current.esm").write_bytes(b"TES3")
        (data / "Inactive.esm").write_bytes(b"TES3")
        (data.parent / "Morrowind.ini").write_text("[Game Files]\nGameFile0=Inactive.esm\n", encoding="utf-8")
        (self.root / "mwmanager_sort_order.txt").write_text("Current.esm\n", encoding="utf-8")
        (output / "mwmanager_core_addon_plan.json").write_text(
            '{"ordered_install_masters": ["Planned.esm"]}', encoding="utf-8")
        patterns = []
        for name in ("Current", "Inactive", "Planned"):
            source = package / "Extras" / name / f"{name}.esp"
            source.parent.mkdir(parents=True)
            source.write_bytes(b"TES3")
            patterns.append(f'<pattern><dependencies><fileDependency file="{name}.esm" state="Active"/>'
                            f'</dependencies><files><file source="Extras/{name}/{name}.esp" '
                            f'destination="{name}.esp"/></files></pattern>')
        (package / "fomod" / "ModuleConfig.xml").write_text(
            "<config><conditionalFileInstalls><patterns>" + "".join(patterns)
            + "</patterns></conditionalFileInstalls></config>", encoding="utf-8")

        with mock.patch("nexus_updates.check_and_offer_update", return_value=False), \
                mock.patch.object(mock_fomod, "_show_selector", return_value={"fomod:required"}) as selector:
            mock_fomod.process_staging(package.parent, data, output)
        self.assertEqual([row["key"] for row in selector.call_args.args[1]], ["fomod:required"])
        self.assertEqual({file.name for file in package.glob("*.esp")}, {"Current.esp"})

    def test_patterns_resolve_after_tidy_moves_the_fomod_and_sources_into_extras(self):
        package = _write_matrix(self.root, extras=True)
        self.assertTrue(mock_fomod._has_fomod(package))
        _activate(package, {"Combo A", "1k"})
        installed = package / "Textures" / "tx_sample.dds"
        self.assertTrue(installed.is_file())
        self.assertEqual(installed.read_bytes(), b"combo-a")
        # the source stays under Extras; only a root link/copy is deployable
        self.assertTrue((package / "Extras" / "Flag Matrix Pack" / "01 Combo A - 1k" /
                         "Textures" / "tx_sample.dds").is_file())


if __name__ == "__main__":
    unittest.main()
