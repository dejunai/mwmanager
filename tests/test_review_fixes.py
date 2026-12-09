"""Fixes from the MWManager review: atomic settings, a locked setup step file, Vortex detection outside the GUI."""
import os
import json
import stat
import sys
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import mwmanager_gui  # noqa: E402
import mwmanager_setup_state as setup_state  # noqa: E402
import plugin_install  # noqa: E402


class AtomicSettingsTests(unittest.TestCase):
    def test_a_failed_write_leaves_the_old_settings_whole(self):
        with tempfile.TemporaryDirectory() as tmp:
            ini, prefs = Path(tmp, "mwmanager.ini"), Path(tmp, "prefs.json")
            with mock.patch.object(mwmanager_gui, "MWMANAGER_INI", ini), \
                    mock.patch.object(mwmanager_gui, "SETTINGS_FILE", prefs):
                mwmanager_gui.write_settings({"theme": "dark"})
                before = (ini.read_bytes(), prefs.read_bytes())
                with mock.patch.object(mwmanager_gui.os, "replace", side_effect=OSError("disk full")):
                    with self.assertRaises(OSError):
                        mwmanager_gui.write_settings({"theme": "light"})
                self.assertEqual((ini.read_bytes(), prefs.read_bytes()), before)
                self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()), ["mwmanager.ini", "prefs.json"])


class SetupStateLockTests(unittest.TestCase):
    def test_threads_changing_different_steps_lose_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            path, game = Path(tmp, "state.json"), Path(tmp, "game")
            setup_state.start(path, game)

            def work(step, n):
                for i in range(20):
                    setup_state.begin(path, game, step, pid=n * 100 + i)
                    setup_state.set_pid(path, game, step, n)

            threads = [threading.Thread(target=work, args=(step, n)) for n, step in enumerate(setup_state.STEPS)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            steps = setup_state.load(path, game)["steps"]
            self.assertEqual({s: (steps[s]["attempts"], steps[s]["pid"]) for s in setup_state.STEPS},
                             {s: (20, n) for n, s in enumerate(setup_state.STEPS)})


class VortexDetectionTests(unittest.TestCase):
    def test_preinstall_finds_vortex_without_loading_the_gui(self):
        source = (ROOT / "preinstall.py").read_text(encoding="utf-8")
        self.assertNotIn("import mwmanager_gui", source)
        import mwmanager_detect
        self.assertIs(mwmanager_gui.vortex_install_path, mwmanager_detect.vortex_install_path)


class CatalogStepTests(unittest.TestCase):
    def test_the_catalog_step_is_begun_once_per_run(self):
        source = (ROOT / "mwmanager_gui.py").read_text(encoding="utf-8")
        body = source[source.index("def _run_initial_catalog"):]
        body = body[:body.index("\n    def ", 1)]
        self.assertEqual(body.count('setup_state.begin(state_path, game_dir, "catalog_complete"'), 1)
        loop = body[body.index("for label, command in commands:"):]
        self.assertNotIn("setup_state.begin(", loop)                      # inside the loop: set_pid only


class KeyboardToggleTests(unittest.TestCase):
    def test_space_toggles_the_selected_plugins_but_not_locked_ones(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "Data Files").mkdir()
            for name in ("A.esp", "B.esp"):
                (Path(tmp) / "Data Files" / name).write_bytes(b"")
            gui = mock.Mock(settings={"game_dir": tmp}, merge_inputs=set(), major_masters=set(),
                            active_names={"b.esp"}, _active_job=None)
            gui.tree.selection.return_value = ("A.esp", "B.esp", "Morrowind.esm")
            gui._toggle_active = lambda names: mwmanager_gui.ManagerGUI._toggle_active(gui, names)
            self.assertEqual(mwmanager_gui.ManagerGUI._toggle_active_key(gui), "break")
            self.assertEqual(gui.active_names, {"a.esp"})            # A on, B off; the core master untouched
            gui.refresh.assert_called_once()


class OptionsInstallCheckTests(unittest.TestCase):
    def test_options_checks_the_install_like_the_first_window(self):
        source = (ROOT / "mwmanager_gui.py").read_text(encoding="utf-8")
        options = source[source.index("    def open_options"):]
        options = options[:min(i for i in (options.find("\n    def ", 1), options.find("\ndef ", 1)) if i > 0)]
        self.assertIn("mwmanager_detect.valid_install(str(game))", options)


class PluginPathSafetyTests(unittest.TestCase):
    def test_archive_groundcover_stays_out_of_the_game_plugin_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            package, data = root / "package", root / "Data Files"
            grass = package / "Grass" / "Variant" / "Cover.esp"
            grass.parent.mkdir(parents=True)
            grass.write_bytes(b"groundcover")
            game_plugin = package / "Nested" / "Quest.esp"
            game_plugin.parent.mkdir()
            game_plugin.write_bytes(b"quest")

            manifest = plugin_install.staged_deployment_plugin_files(package)
            self.assertEqual(manifest, {"Grass/Cover.esp": grass, "Quest.esp": game_plugin})
            plugin_install.deploy_package(package, data, "Groundcover and Quest")
            self.assertEqual((data / "Grass" / "Cover.esp").read_bytes(), b"groundcover")
            self.assertFalse((data / "Cover.esp").exists())
            self.assertEqual((data / "Quest.esp").read_bytes(), b"quest")

    def test_splash_deployment_keeps_custom_collisions_and_reuses_numbered_targets(self):
        import major_master_deploy
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            package, data = root / "package", root / "Data Files"
            outgoing, installed = package / "Splash", data / "Splash"
            outgoing.mkdir(parents=True)
            installed.mkdir(parents=True)
            (installed / "Lake.tga").write_bytes(b"custom first")
            (installed / "LAKE01.TGA").write_bytes(b"custom second")
            (installed / "Splash_Netch.tga").write_bytes(b"stock")
            (outgoing / "lake.tga").write_bytes(b"third")
            (outgoing / "Splash_Netch.tga").write_bytes(b"replacer")
            known = {"splash_netch.tga": major_master_deploy.sha256(installed / "Splash_Netch.tga")}
            with mock.patch.object(major_master_deploy, "_STOCK_SPLASHES", known):
                linked, skipped, operations = plugin_install.deploy_package(package, data, "Screens")
                self.assertEqual((linked, skipped), (2, 0))
                self.assertEqual((installed / "Lake.tga").read_bytes(), b"custom first")
                self.assertEqual((installed / "LAKE01.TGA").read_bytes(), b"custom second")
                self.assertEqual((installed / "lake02.tga").read_bytes(), b"third")
                self.assertEqual((installed / "Splash_Netch.tga").read_bytes(), b"replacer")
                replaced = next(op for op in operations if Path(op["target"]).name == "Splash_Netch.tga")
                self.assertEqual(Path(replaced["backup"]).read_bytes(), b"stock")
                self.assertEqual(plugin_install.deploy_package(package, data, "Screens"), (0, 2, []))

                newer = root / "other" / "Splash" / "Splash_Netch.tga"
                newer.parent.mkdir(parents=True)
                newer.write_bytes(b"other")
                plugin_install.deploy_package(newer.parent.parent, data, "Other Screens")
                self.assertEqual((installed / "Splash_Netch.tga").read_bytes(), b"replacer")
                self.assertEqual((installed / "Splash_Netch01.tga").read_bytes(), b"other")

    def test_deployments_store_paths_relative_to_their_trusted_roots(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            package, data = root / "package", root / "Data Files"
            source = package / "Test.esp"
            source.parent.mkdir(parents=True)
            data.mkdir()
            source.write_bytes(b"plugin")
            _linked, _skipped, operations = plugin_install.deploy_package(package, data, "Test.esp")
            self.assertEqual(operations[0]["source_relative"], "Test.esp")
            self.assertEqual(operations[0]["target_relative"], "Test.esp")
            self.assertIsNone(operations[0]["backup_relative"])
    @unittest.skipUnless(os.name == "nt", "Windows manifest sharing behavior")
    def test_deployment_manifest_retries_a_transient_windows_sharing_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            state = {"version": 1, "deployments": [{"label": "Test"}]}
            real_replace = os.replace
            attempts = []

            def sharing_conflict(source, target):
                attempts.append(target)
                if len(attempts) == 1:
                    raise PermissionError(5, "Access is denied")
                real_replace(source, target)

            with mock.patch("workflow_safety.os.replace", side_effect=sharing_conflict):
                plugin_install._write_deployment_state(root, state)
            self.assertEqual(plugin_install._read_deployment_state(root), state)
            self.assertEqual(attempts, [root / "plugin_deployments.json"] * 2)
            self.assertEqual(list(root.glob("*.tmp")), [])

    def test_deploy_backs_up_an_existing_file_across_drives(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            package, data = root / "package", root / "Data Files"
            (package / "meshes").mkdir(parents=True)
            (data / "meshes").mkdir(parents=True)
            source = package / "meshes" / "flora.nif"
            target = data / "meshes" / "flora.nif"
            source.write_bytes(b"new-mesh")
            target.write_bytes(b"old-mesh")

            def refuse_replace(src, dst, *args, **kwargs):
                exc = OSError(17, "The system cannot move the file to a different disk drive")
                exc.winerror = 17
                raise exc

            with mock.patch("os.replace", side_effect=refuse_replace):
                linked, skipped, operations = plugin_install.deploy_package(package, data, "GH.esp")
            self.assertEqual(linked, 1)
            self.assertEqual(target.read_bytes(), b"new-mesh")
            backup = Path(operations[0]["backup"])
            self.assertTrue(backup.is_file())
            self.assertEqual(backup.read_bytes(), b"old-mesh")

    def test_archive_analysis_reports_zip_risks_without_extracting(self):

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / "risky.zip"
            with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.writestr("Meshes/example.nif", b"one")
                zf.writestr("meshes/EXAMPLE.NIF", b"two")
                zf.writestr("installer.exe", b"payload")
                zf.writestr("large.txt", b"A" * (2 * 1024 * 1024))
                link = zipfile.ZipInfo("redirected")
                link.create_system = 3
                link.external_attr = 0o120000 << 16
                zf.writestr(link, b"outside")
                reparse = zipfile.ZipInfo("reparse")
                reparse.create_system = 0
                reparse.external_attr = 0x400
                zf.writestr(reparse, b"outside")

            report = plugin_install.analyze_archive({"archive": str(archive)}, root)

            self.assertTrue(report["blocked"])
            codes = {finding["code"] for finding in report["findings"]}
            self.assertTrue({"path_collision", "suspicious_payload",
                             "compression_ratio_anomaly", "link_member"} <= codes)
            self.assertFalse((root / "staging").exists())

    def test_archive_analysis_preserves_allowed_mwse_and_script_payloads(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / "safe-scripts.zip"
            with zipfile.ZipFile(archive, "w") as zf:
                zf.writestr("Data Files/MWSE/mods/example/main.lua", b"safe")
                zf.writestr("OpenMW/Scripts/example.py", b"safe")
                zf.writestr("Docs/setup.exe", b"documentation-only")

            report = plugin_install.analyze_archive({"archive": str(archive)}, root)

            self.assertTrue(report["safe"])
            self.assertNotIn("suspicious_payload",
                             {finding["code"] for finding in report["findings"]})

    def test_a_utility_the_user_allowed_unblocks_its_archive_and_survives_a_rescan(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            downloads = root / "downloads"
            downloads.mkdir()
            with zipfile.ZipFile(downloads / "Mod-123-1-0.zip", "w") as zf:
                zf.writestr("Mod.esp", b"TES3")
                zf.writestr("Tools/converter.exe", b"utility")
            with mock.patch.object(plugin_install, "_archive_esm_masters", return_value=([], None)):
                (item,) = plugin_install.scan_archives(downloads, root)
                self.assertTrue(item["blocked"])
                self.assertEqual(item["blocked_payloads"], ["Tools/converter.exe"])
                plugin_install.allow_payloads(root, item["archive"], item["blocked_payloads"])
                (item,) = plugin_install.scan_archives(downloads, root)        # the cached scan is redone
            self.assertFalse(item["blocked"])
            self.assertEqual(item["blocked_payloads"], [])
            self.assertTrue(plugin_install.analyze_archive(item, root)["safe"])       # what extraction checks
            with zipfile.ZipFile(downloads / "Mod-123-1-0.zip", "a") as zf:
                zf.writestr("Tools/other.dll", b"new")               # a binary the user never saw stays blocked
            self.assertFalse(plugin_install.analyze_archive(item, root)["safe"])

    def test_approved_payload_is_quarantined_immediately_after_extraction(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / "Mod.zip"
            with zipfile.ZipFile(archive, "w") as zf:
                zf.writestr("Mod.esp", b"TES3")
                zf.writestr("Tools/converter.exe", b"utility")
            plugin_install.allow_payloads(root, archive, ["Tools/converter.exe"])
            destination = root / "staging" / "Mod"

            plugin_install.extract_archive(
                {"archive": str(archive), "plugins": ["Mod.esp"]}, destination, root)

            self.assertFalse((destination / "Tools/converter.exe").exists())
            self.assertEqual(
                (destination / "Off" / "Mod" / "executables" / "Tools" / "converter.exe").read_bytes(),
                b"utility",
            )

    def test_archive_analysis_detects_encryption_from_zip_flags(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / "encrypted.zip"
            with zipfile.ZipFile(archive, "w") as zf:
                zf.writestr("payload.txt", b"content")
            data = bytearray(archive.read_bytes())
            for signature, flag_offset in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):
                offset = data.find(signature)
                while offset >= 0:
                    flags = int.from_bytes(data[offset + flag_offset:offset + flag_offset + 2],
                                           "little") | 1
                    data[offset + flag_offset:offset + flag_offset + 2] = flags.to_bytes(2, "little")
                    offset = data.find(signature, offset + 4)
            archive.write_bytes(data)

            report = plugin_install.analyze_archive({"archive": str(archive)}, root)

            self.assertTrue(report["blocked"])
            self.assertIn("encrypted_member",
                          {finding["code"] for finding in report["findings"]})

    def test_archive_analysis_reads_7z_solid_encryption_and_link_attributes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / "risky.7z"
            archive.write_bytes(b"placeholder")
            listing = mock.Mock(returncode=0, stderr="", stdout=(
                f"Path = {archive}\nType = 7z\nSolid = +\nEncrypted = +\n\n"
                "Path = good.txt\nSize = 10\nPacked Size = 10\nSymbolic Link = -\n\n"
                "Path = redirected\nSize = 1\nPacked Size = 1\n"
                "Mode = lrwxrwxrwx\nSymbolic Link = outside\n\n"))
            with mock.patch.object(plugin_install, "_seven_zip", return_value="7z.exe"), \
                    mock.patch.object(plugin_install.subprocess, "run", return_value=listing) as run:
                report = plugin_install.analyze_archive({"archive": str(archive)}, root)

            codes = {finding["code"] for finding in report["findings"]}
            self.assertTrue({"solid_archive", "encrypted_member", "link_member"} <= codes)
            self.assertEqual(
                [finding["path"] for finding in report["findings"]
                 if finding["code"] == "link_member"],
                ["redirected"],
            )
            self.assertTrue(report["blocked"])
            self.assertTrue(all(call.args[0][1] == "l" for call in run.call_args_list))

    def test_archive_analysis_applies_expansion_and_member_count_limits(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / "oversized.zip"
            with zipfile.ZipFile(archive, "w") as zf:
                zf.writestr("one.bin", b"123456")
                zf.writestr("two.bin", b"123456")
            with mock.patch.multiple(
                    plugin_install, MAX_EXPANDED_MEMBER_BYTES=4,
                    MAX_EXPANDED_ARCHIVE_BYTES=8, MAX_ARCHIVE_MEMBERS=1):
                report = plugin_install.analyze_archive({"archive": str(archive)}, root)

            codes = {finding["code"] for finding in report["findings"]}
            self.assertTrue({"oversized_member", "oversized_archive",
                             "excessive_member_count"} <= codes)

    def test_extraction_refuses_fresh_high_severity_findings(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / "payload.zip"
            with zipfile.ZipFile(archive, "w") as zf:
                zf.writestr("setup.exe", b"payload")
            destination = root / "staging"

            # a lone program is also a standalone tool by its layout: either reason refuses it
            with self.assertRaisesRegex(ValueError, "suspicious|setup.exe|standalone tool"):
                plugin_install.extract_archive({"archive": str(archive)}, destination, root)
            self.assertFalse(destination.exists())

    def test_extraction_retries_a_rename_a_scanner_briefly_blocks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / "voices.zip"
            with zipfile.ZipFile(archive, "w") as zf:
                zf.writestr("Sound/Vo/a.mp3", b"mp3")
            destination = root / "staging"
            real_replace, calls = os.replace, []

            def flaky(src, dst):
                calls.append(dst)
                if len(calls) == 1:
                    raise PermissionError(5, "Access is denied")
                real_replace(src, dst)

            with mock.patch.object(plugin_install.os, "replace", side_effect=flaky), \
                    mock.patch.object(plugin_install.time, "sleep"):
                plugin_install.extract_archive({"archive": str(archive)}, destination, root)
            self.assertTrue((destination / "Sound/Vo/a.mp3").is_file())

    def test_regular_scan_does_not_open_payloads_after_high_risk_finding(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            downloads, manager = root / "downloads", root / "manager"
            downloads.mkdir()
            manager.mkdir()
            archive = downloads / "risky.zip"
            with zipfile.ZipFile(archive, "w") as zf:
                zf.writestr("Example.esp", b"plugin header")
                zf.writestr("setup.exe", b"payload")

            with mock.patch.object(
                    plugin_install, "_archive_esm_masters",
                    side_effect=AssertionError("payload was opened")) as inspect_master:
                items = plugin_install.scan_archives(downloads, manager)

            self.assertTrue(items[0]["blocked"])
            inspect_master.assert_not_called()
            self.assertTrue(items[0]["archive_risk"]["blocked"])

    def test_failed_extraction_does_not_leave_partial_staging(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / "unsafe.zip"
            with zipfile.ZipFile(archive, "w") as zf:
                zf.writestr("good/a.txt", b"partial")
                link = zipfile.ZipInfo("link")
                link.create_system = 3
                link.external_attr = 0o120000 << 16
                zf.writestr(link, b"outside")
            destination = root / "staging" / "unsafe"
            with self.assertRaisesRegex(ValueError, "symbolic link"):
                plugin_install.extract_archive({"archive": str(archive)}, destination, root)
            self.assertFalse(destination.exists())
            self.assertFalse(list(destination.parent.glob("*.extracting")))

    def test_deploy_refuses_a_linked_target_component(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            package, data = root / "package", root / "Data Files"
            (package / "linked").mkdir(parents=True)
            (package / "linked" / "file.txt").write_bytes(b"payload")
            (data / "linked").mkdir(parents=True)
            real_lstat = Path.lstat
            symbolic_link = mock.Mock(st_mode=stat.S_IFLNK, st_reparse_tag=0)
            with mock.patch.object(
                    Path, "lstat", autospec=True,
                    side_effect=lambda path: symbolic_link if path == data / "linked" else real_lstat(path)):
                with self.assertRaisesRegex(ValueError, "symbolic link or junction"):
                    plugin_install.deploy_package(package, data, "Test.esp")
            self.assertFalse((data / "linked" / "file.txt").exists())

    def test_deploy_refuses_a_linked_staging_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            package, data = root / "package", root / "Data Files"
            (package / "linked").mkdir(parents=True)
            (package / "linked" / "file.txt").write_bytes(b"payload")
            data.mkdir()
            real_link = plugin_install._path_is_link
            with mock.patch.object(
                    plugin_install, "_path_is_link",
                    side_effect=lambda path: Path(path).resolve() == (package / "linked").resolve()
                    or real_link(Path(path))):
                with self.assertRaisesRegex(ValueError, "Staged package contains"):
                    plugin_install.deploy_package(package, data, "Test.esp")

    def test_transactional_deploy_rolls_back_game_and_staging_changes(self):
        from workflow_safety import DurableTransaction
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manager, data, package = root / "manager", root / "game" / "Data Files", root / "staging"
            manager.mkdir()
            data.mkdir(parents=True)
            package.mkdir()
            source = package / "Test.esp"
            source.write_bytes(b"new plugin")
            target = data / "Test.esp"
            target.write_bytes(b"old plugin")
            transaction = DurableTransaction(
                manager / "transactions" / "plugin-deploy", [manager, data.parent, package]).begin()
            linked, skipped, operations = plugin_install.deploy_package(
                package, data, "Test.esp", transaction=transaction)
            self.assertEqual((linked, skipped), (1, 0))
            self.assertEqual(target.read_bytes(), b"new plugin")
            self.assertEqual(len(operations), 1)
            transaction.rollback()
            self.assertEqual(target.read_bytes(), b"old plugin")
            self.assertFalse((manager / "transactions" / "plugin-deploy").exists())

    def test_long_voice_backup_paths_stay_distinct_and_restore_originals(self):
        from workflow_safety import DurableTransaction

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            data, package = root / "Data Files", root / "stage"
            assets = [Path("Sound", "Voice", speaker, "guild" * 10, "line.mp3")
                      for speaker in ("First Speaker" * 3, "Second Speaker" * 3)]
            for index, asset in enumerate(assets):
                for directory, contents in ((package, b"new voice"), (data, bytes([index]))):
                    path = directory / asset
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(contents)
            longest_source_or_target = max(len(str(directory / asset))
                                          for directory in (data, package) for asset in assets)
            limit = longest_source_or_target + 5
            transaction = DurableTransaction(root / "transaction", [root]).begin()

            with mock.patch.object(plugin_install, "WINDOWS_MAX_PATH", limit):
                linked, skipped, operations = plugin_install.deploy_package(
                    package, data, "Long Voice Archive", transaction=transaction)

            self.assertEqual((linked, skipped), (2, 0))
            backups = {Path(operation["backup"]) for operation in operations}
            self.assertEqual(len(backups), 2)
            self.assertTrue(all(len(str(path)) < limit and "Off" in path.parts for path in backups))
            self.assertTrue(all((data / asset).read_bytes() == b"new voice" for asset in assets))
            transaction.rollback()
            self.assertEqual([(data / asset).read_bytes() for asset in assets], [b"\0", b"\1"])

    def test_prechecked_deploy_reuses_validation_but_rechecks_actual_backup_path(self):
        from workflow_safety import DurableTransaction

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            package, data = root / "stage", root / "game" / "Data Files"
            package.mkdir()
            data.mkdir(parents=True)
            (package / "plugin.esp").write_bytes(b"staged plugin")
            (data / "plugin.esp").write_bytes(b"newly present target")
            tx = DurableTransaction(root / "transaction", [root]).begin()
            long_backup = package / "Off" / ("x" * 250 + ".esp")
            with mock.patch.object(plugin_install, "check_deploy_path_lengths") as check, \
                    mock.patch.object(plugin_install, "_deployment_backup_path", return_value=long_backup):
                with self.assertRaisesRegex(ValueError, "backup path exceeds MAX_PATH"):
                    plugin_install.deploy_package(package, data, "plugin", transaction=tx, paths_checked=True)
            check.assert_not_called()
            self.assertEqual((data / "plugin.esp").read_bytes(), b"newly present target")
            tx.rollback()

    def test_replacement_links_share_a_journal_flush_and_restore_originals(self):
        from workflow_safety import DurableTransaction

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            data, package = root / "game" / "Data Files", root / "staging"
            names = ("first.mp3", "second.mp3", "third.mp3")
            for path in (package / "Sound", data / "Sound"):
                path.mkdir(parents=True)
            for name in names:
                (package / "Sound" / name).write_bytes(f"new {name}".encode())
                (data / "Sound" / name).write_bytes(f"old {name}".encode())
            transaction = DurableTransaction(root / "transaction", [root]).begin()
            with mock.patch.object(transaction, "record_many", wraps=transaction.record_many) as record:
                linked, skipped, operations = plugin_install.deploy_package(
                    package, data, "Voices", transaction=transaction)
            self.assertEqual((linked, skipped), (3, 0))
            record.assert_called_once()
            intents = record.call_args.args[0]
            self.assertEqual(len(intents), 3)
            self.assertTrue(all(intent["sha256"] and intent["original_sha256"] for intent in intents))
            self.assertTrue(all(Path(op["backup"]).is_file() for op in operations))
            self.assertTrue(all((data / "Sound" / name).read_bytes() == f"new {name}".encode() for name in names))
            transaction.rollback()
            self.assertTrue(all((data / "Sound" / name).read_bytes() == f"old {name}".encode() for name in names))

    def test_fresh_asset_links_share_a_durable_batch_and_recover_partway_failure(self):
        from workflow_safety import DurableTransaction

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data, package = root / "game" / "Data Files", root / "staging"
            data.mkdir(parents=True)
            (package / "Sound").mkdir(parents=True)
            for name in ("first.mp3", "second.mp3", "third.mp3"):
                (package / "Sound" / name).write_bytes(name.encode())
            transaction = DurableTransaction(root / "transaction", [root]).begin()
            original_link = os.link

            def fail_on_second_link(source, target):
                if list((data / "Sound").glob("*.mp3")):
                    raise OSError("simulated link failure")
                original_link(source, target)

            with mock.patch("workflow_safety.os.link", side_effect=fail_on_second_link), \
                    mock.patch.object(transaction, "link_many", wraps=transaction.link_many) as link_batch:
                with self.assertRaisesRegex(OSError, "simulated link failure"):
                    plugin_install.deploy_package(package, data, "Voices", transaction=transaction)

            link_batch.assert_called_once()
            self.assertEqual(len(link_batch.call_args.args[0]), 3)
            self.assertEqual(len(list((data / "Sound").glob("*.mp3"))), 1)
            transaction.rollback()
            self.assertFalse(list((data / "Sound").glob("*.mp3")))
            self.assertEqual(len(list((package / "Sound").glob("*.mp3"))), 3)

    def test_seven_zip_link_entries_are_rejected_before_extraction(self):
        listing = mock.Mock(returncode=0, stderr="", stdout=(
            "Path = payload.txt\nSize = 7\n\n"
            "Path = redirected\nMode = lrwxrwxrwx\nSymbolic Link = outside\n\n"))
        with mock.patch.object(plugin_install.subprocess, "run", return_value=listing) as run:
            linked = plugin_install._seven_zip_link_members("7z.exe", Path("archive.7z"))
        self.assertEqual(linked, ["redirected"])
        self.assertEqual(run.call_count, 1)

    def test_removal_refuses_a_linked_target_component(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manager, data, package = root / "manager", root / "game" / "Data Files", root / "staging"
            manager.mkdir()
            (data / "linked").mkdir(parents=True)
            package.mkdir()
            source = package / "linked" / "file.txt"
            source.parent.mkdir()
            source.write_bytes(b"payload")
            target = data / "linked" / "file.txt"
            target.write_bytes(b"payload")
            state = {"version": 1, "deployments": [{
                "id": "unsafe", "plugins": [], "archives": [], "registered_archives": [],
                "staging_package": str(package), "operations": [{
                    "source": str(source), "target": str(target), "backup": None,
                    "size": 7, "sha256": None,
                }],
            }]}
            (manager / "plugin_deployments.json").write_text(json.dumps(state), encoding="utf-8")
            real_lstat = Path.lstat
            mount_point = getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", 0xA0000003)
            junction = mock.Mock(st_mode=stat.S_IFDIR, st_reparse_tag=mount_point)
            with mock.patch.object(
                    Path, "lstat", autospec=True,
                    side_effect=lambda path: junction if path == data / "linked" else real_lstat(path)), mock.patch.object(
                    stat, "IO_REPARSE_TAG_MOUNT_POINT", mount_point, create=True):
                with self.assertRaisesRegex(ValueError, "symbolic link or junction"):
                    plugin_install.remove_deployments(manager, data, {"unsafe"})
            self.assertTrue(target.exists())

    def test_legacy_removal_accepts_an_equivalent_trusted_root_spelling(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manager, data, package = root / "manager", root / "game" / "Data Files", root / "staging"
            manager.mkdir()
            data.mkdir(parents=True)
            package.mkdir()
            source, target = package / "Test.esp", data / "Test.esp"
            source.write_bytes(b"plugin")
            os.link(source, target)
            alias_root = root / "RUNNER~1" / "game" / "Data Files"
            state = {"version": 1, "deployments": [{
                "id": "legacy", "plugins": [], "archives": [], "registered_archives": [],
                "staging_package": str(package), "operations": [{
                    "source": str(source), "target": str(alias_root / target.name), "backup": None,
                    "size": 6, "sha256": None,
                }],
            }]}
            (manager / "plugin_deployments.json").write_text(json.dumps(state), encoding="utf-8")
            real_samefile = os.path.samefile

            def samefile(first, second):
                first, second = Path(first), Path(second)
                if {first, second} == {alias_root, data.resolve()}:
                    return True
                return real_samefile(first, second)

            with mock.patch.object(plugin_install.os.path, "samefile", side_effect=samefile):
                result = plugin_install.remove_deployments(manager, data, {"legacy"})
            self.assertEqual(result["removed"], 1)
            self.assertFalse(target.exists())
            with self.assertRaisesRegex(ValueError, "outside its trusted root"):
                plugin_install._relative_to_root_identity(
                    root / "other-game" / "Data Files" / target.name, data.resolve(),
                    label="Deployment removal target")

    def test_removal_rolls_back_when_a_later_step_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manager, data, package = root / "manager", root / "game" / "Data Files", root / "staging"
            manager.mkdir()
            data.mkdir(parents=True)
            package.mkdir()
            source, target = package / "Test.esp", data / "Test.esp"
            source.write_bytes(b"plugin")
            os.link(source, target)
            state = {"version": 1, "deployments": [{
                "id": "selected", "plugins": ["Test.esp"], "archives": [],
                "registered_archives": ["Archive=0.0"], "staging_package": str(package),
                "operations": [{"source": str(source), "target": str(target), "backup": None,
                                "size": 6, "sha256": None}],
            }]}
            state_path = manager / "plugin_deployments.json"
            state_path.write_text(json.dumps(state), encoding="utf-8")
            with mock.patch("major_master_deploy.unregister_archives",
                            side_effect=RuntimeError("INI locked")):
                with self.assertRaisesRegex(RuntimeError, "INI locked"):
                    plugin_install.remove_deployments(manager, data, {"selected"})
            self.assertTrue(target.is_file())
            self.assertEqual(target.read_bytes(), b"plugin")
            self.assertEqual(json.loads(state_path.read_text("utf-8")), state)

    def test_removal_moves_altered_files_to_off_and_removes_the_rest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manager, data, package = root / "manager", root / "game" / "Data Files", root / "staging"
            manager.mkdir()
            data.mkdir(parents=True)
            package.mkdir()
            operations = []
            for name in ("Safe.esp", "Changed.esp"):
                source, target = package / name, data / name
                source.write_bytes(b"payload")
                if name == "Safe.esp":
                    os.link(source, target)
                else:
                    target.write_bytes(b"payload")
                operations.append({"source": str(source), "target": str(target), "backup": None,
                                   "size": 7,
                                   "sha256": plugin_install._sha256_file(source)
                                   if name == "Changed.esp" else None})
            (data / "Changed.esp").write_bytes(b"modified")
            state = {"version": 1, "deployments": [{
                "id": "partial", "plugins": ["Safe.esp", "Changed.esp"], "archives": [],
                "registered_archives": [], "staging_package": str(package), "operations": operations,
            }]}
            state_path = manager / "plugin_deployments.json"
            state_path.write_text(json.dumps(state), encoding="utf-8")
            result = plugin_install.remove_deployments(manager, data, {"partial"})
            self.assertFalse((data / "Safe.esp").exists())
            self.assertFalse((data / "Changed.esp").exists())
            altered = data / "Off" / "staging" / "Altered Assets" / "Changed.esp"
            self.assertEqual(altered.read_bytes(), b"modified")
            self.assertEqual(result["altered"], [str(altered)])
            self.assertEqual(result["pending"], 0)
            self.assertEqual(json.loads(state_path.read_text("utf-8"))["deployments"], [])
            self.assertTrue(plugin_install.has_altered_assets(data, "staging"))
            self.assertEqual(plugin_install.settle_altered_assets(data, "staging", "restore"), 1)
            self.assertEqual((data / "Changed.esp").read_bytes(), b"modified")
            self.assertFalse(plugin_install.has_altered_assets(data, "staging"))


    def test_a_removed_mod_is_unpacked_again_from_its_archive(self):
        """Rolling back a mod puts its staged folder back to what its archive holds, not a tidy undo log."""
        import zipfile
        with tempfile.TemporaryDirectory() as tmp:
            manager = Path(tmp) / "manager"
            data = Path(tmp) / "game" / "Data Files"
            package = manager / "staging" / "plugins" / "Mod"
            data.mkdir(parents=True)
            source = package / "Mod.esp"
            source.parent.mkdir(parents=True)
            source.write_bytes(b"tidied plugin")
            (package / "Off").mkdir()
            os.link(source, data / "Mod.esp")
            archive = Path(tmp) / "Mod-123-1-0.zip"
            with zipfile.ZipFile(archive, "w") as zf:
                zf.writestr("Data Files/Mod.esp", "plugin as shipped")
            state = {"version": 1, "deployments": [{
                "id": "mod", "label": "Mod", "plugins": ["Mod.esp"], "archives": [], "registered_archives": [],
                "archive": str(archive), "staging_package": str(package), "mod": "archive-Mod-123-1-0",
                "operations": [{"source": str(source), "target": str(data / "Mod.esp"), "backup": None,
                                "size": 13, "sha256": None}]}]}
            (manager / "plugin_deployments.json").write_text(json.dumps(state), encoding="utf-8")
            result = plugin_install.remove_deployments(manager, data, {"mod"})
            self.assertFalse((data / "Mod.esp").exists())
            self.assertEqual(result["unpack"], [{"package": str(package), "archive": str(archive), "label": "Mod",
                                                 "mod": "archive-Mod-123-1-0"}])
            with mock.patch.object(plugin_install, "analyze_archive", return_value={"blocked": False}):
                plugin_install.unpack_again(manager, package, archive)
            self.assertEqual((package / "Data Files/Mod.esp").read_bytes(), b"plugin as shipped")
            self.assertFalse((package / "Off").exists())
            with self.assertRaises(ValueError):
                plugin_install.unpack_again(manager, Path(tmp) / "elsewhere", archive)
            with self.assertRaises(FileNotFoundError):
                plugin_install.unpack_again(manager, package, Path(tmp) / "gone.zip")
            self.assertTrue(package.is_dir())                  # no archive: the folder is left as it is

    def test_repair_from_archive_replaces_a_hardlinked_deployed_plugin(self):
        """A corrupt staged plugin is the same file as the deployed one; repair restores both from the archive."""
        import zipfile
        with tempfile.TemporaryDirectory() as tmp:
            manager = Path(tmp) / "manager"
            data = Path(tmp) / "game" / "Data Files"
            package = manager / "staging" / "plugins" / "Mod"
            data.mkdir(parents=True)
            source = package / "Mod.esp"
            source.parent.mkdir(parents=True)
            source.write_bytes(b"plugin as shipped")
            os.link(source, data / "Mod.esp")
            archive = Path(tmp) / "Mod-123-1-0.zip"
            with zipfile.ZipFile(archive, "w") as zf:
                zf.writestr("Mod.esp", "plugin as shipped")
            state = {"version": 1, "deployments": [{
                "id": "mod", "label": "Mod", "plugins": ["Mod.esp"], "archive": str(archive),
                "staging_package": str(package),
                "operations": [{"source": str(source), "target": str(data / "Mod.esp"),
                                "source_relative": "Mod.esp", "target_relative": "Mod.esp",
                                "backup": None, "size": 17, "sha256": None}]}]}
            (manager / "plugin_deployments.json").write_text(json.dumps(state), encoding="utf-8")
            source.write_bytes(b"CORRUPT")
            self.assertEqual((data / "Mod.esp").read_bytes(), b"CORRUPT")
            self.assertTrue(os.path.samefile(source, data / "Mod.esp"))
            with mock.patch.object(plugin_install, "analyze_archive", return_value={"blocked": False}):
                with self.assertRaises(FileNotFoundError) as raised:
                    plugin_install.repair_package_from_archive(
                        manager, package, None, data)
                self.assertIn("archive is not available to unpack again", str(raised.exception))
                self.assertEqual(source.read_bytes(), b"CORRUPT")
                self.assertEqual((data / "Mod.esp").read_bytes(), b"CORRUPT")
                result = plugin_install.repair_package_from_archive(
                    manager, package, archive, data)
            self.assertTrue(result["repaired"])
            self.assertEqual((package / "Mod.esp").read_bytes(), b"plugin as shipped")
            self.assertEqual((data / "Mod.esp").read_bytes(), b"plugin as shipped")
            self.assertTrue(os.path.samefile(package / "Mod.esp", data / "Mod.esp"))


class JobCancellationTests(unittest.TestCase):
    def test_tidy_without_output_still_observes_cancellation(self):
        class BlockingOutput:
            def __init__(self):
                self.release = threading.Event()

            def __iter__(self):
                return self

            def __next__(self):
                self.release.wait()
                raise StopIteration

        output = BlockingOutput()
        process = mock.Mock(stdout=output)
        progress = mock.Mock()
        progress.check_cancelled.side_effect = [None, mwmanager_gui.JobCancelled("stop")]
        with mock.patch.object(mwmanager_gui, "_popen", return_value=process), \
                mock.patch.object(mwmanager_gui.managed_processes, "terminate",
                                  side_effect=lambda _process: output.release.set()) as terminate:
            with self.assertRaises(mwmanager_gui.JobCancelled):
                mwmanager_gui.run_tidy_steps(
                    Path(sys.executable), Path("staging"), Path("Data Files"),
                    progress, "test", quiet={})
        terminate.assert_called_once_with(process)


class PerplexityFixTests(unittest.TestCase):
    def test_replacing_a_plugin_in_place_changes_the_signature(self):
        with tempfile.TemporaryDirectory() as tmp:
            plugin = Path(tmp, "Data Files", "A.esp")
            plugin.parent.mkdir()
            plugin.write_bytes(b"TES3")
            before = mwmanager_gui.ordered_signature(["A.esp"], ["A.esp"], {"a.esp"}, tmp)
            plugin.write_bytes(b"TES3 changed")
            self.assertNotEqual(before, mwmanager_gui.ordered_signature(["A.esp"], ["A.esp"], {"a.esp"}, tmp))

    def test_ready_to_ship_finds_markers_in_any_case(self):
        import ready_to_ship
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "a.py").write_text("# Remove before " + "shipping\n", encoding="utf-8")
            listed = mock.Mock(stdout=b"a.py\0")
            with mock.patch.object(ready_to_ship, "ROOT", Path(tmp)), \
                    mock.patch.object(ready_to_ship.subprocess, "run", return_value=listed):
                self.assertEqual(len(ready_to_ship.markers()), 1)


if __name__ == "__main__":
    unittest.main()
