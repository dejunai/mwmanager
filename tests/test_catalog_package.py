"""The record catalog loads from the install when the manager folder has no database/ copy."""
import tempfile
import unittest
from pathlib import Path

import major_master_deploy as MMD
import plugin_install


class CatalogPackageDir(unittest.TestCase):
    def test_a_manager_without_database_uses_the_shipped_package(self):
        with tempfile.TemporaryDirectory() as temp:
            manager = Path(temp) / 'manager'
            manager.mkdir()
            found = MMD.catalog_package_dir(manager)
        self.assertEqual(found, Path(MMD.__file__).resolve().parent / 'database')
        self.assertTrue((found / 'catalog.py').is_file())
        self.assertTrue((found / 'schema.sql').is_file())

    def test_a_manager_copy_of_the_package_wins(self):
        with tempfile.TemporaryDirectory() as temp:
            local = Path(temp) / 'database'
            local.mkdir()
            (local / 'catalog.py').write_text('# local copy\n', encoding='utf-8')
            self.assertEqual(MMD.catalog_package_dir(Path(temp)), local)

    def test_index_deployment_imports_the_shipped_catalog(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manager, data = root / 'manager', root / 'Data Files'
            manager.mkdir()
            data.mkdir()
            plugin_install.index_deployment(manager, data, [], [])
            self.assertTrue((manager / 'game_catalog.sqlite3').is_file())


    def test_deploy_without_a_baseline_stops_before_linking(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            staging = root / "staging"
            package = staging / "Dummy"
            package.mkdir(parents=True)
            (package / "dummy.esm").write_bytes(b"ESM")
            data = root / "Data Files"
            data.mkdir()
            manager = root / "manager"
            manager.mkdir()
            with self.assertRaisesRegex(RuntimeError, "deployment requires a game baseline"):
                MMD.deploy(staging, data, manager, ["dummy.esm"], build_bsa=False, include_assets=True)
            self.assertFalse((data / "dummy.esm").exists())


if __name__ == '__main__':
    unittest.main()
