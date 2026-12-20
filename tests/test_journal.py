import contextlib
import hashlib
import io
import json
import os
import shutil
import struct
import sys
import tempfile
import types
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mwmanager_journal as mj  # noqa: E402
import mwmanager_prereqs as mp  # noqa: E402


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else data.encode())
    return path


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def make_hashdb(path, entries):
    blob = b"\0" * 12
    for name, data in entries.items():
        blob += name.encode().ljust(1024, b"\0") + hashlib.md5(data).hexdigest().encode()
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("goggame-1.hashdb", blob)


SHIPPED = {
    "Morrowind.exe": b"vanilla exe",
    "Morrowind.ini": b"[General]\r\nvanilla=1\r\n",
    "Data Files\\Morrowind.esm": b"esm",
    "Data Files\\Siege at Firemoth.esp": b"siege",
    "Data Files\\Textures\\a.dds": b"original texture",
    "Data Files\\Docs\\readme.txt": b"doc",
}


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.game = self.tmp / "Morrowind"
        self.manager = self.tmp / "MWManager"
        self.manager.mkdir()
        for rel, data in SHIPPED.items():
            write(self.game / rel.replace("\\", "/"), data)
        make_hashdb(self.game / "goggame-1.hashdb", SHIPPED)
        write(self.game / "MWSE.dll", b"mwse")
        write(self.game / "Data Files/MWSE/core/initialize.lua", b"-- core\n")
        write(self.game / "mcpatch/describe.json", b"[]")
        write(self.game / "Saves/one.ess", b"save")
        # a pre-existing playthrough: these are part of the user's starting state
        write(self.game / "Data Files/Existing Mod.esp", b"older mod")
        write(self.game / "Data Files/MWSE/mods/old/main.lua", b"-- old mod\n")
        known = {name: (hashlib.sha256(data).hexdigest(),) for name, data in
                 (("Morrowind.esm", b"esm"),)}
        known.update({n: ("0" * 64,) for n in ("Tribunal.esm", "Bloodmoon.esm", "Morrowind.bsa", "Tribunal.bsa",
                                                 "Bloodmoon.bsa")})
        hashes = mock.patch.object(mp, "CORE_FILE_HASHES", known)
        hashes.start()
        self.addCleanup(hashes.stop)
        patcher = mock.patch.object(mj, "MANAGER_DIR", self.manager)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.journal = mj.Journal(self.manager / "journal")


class BaselineTests(Fixture):
    def test_hashdb_and_layers(self):
        self.assertEqual(len(mj.read_hashdb(self.game / "goggame-1.hashdb")), len(SHIPPED))
        record = self.journal.capture_baseline(self.game)
        layers = {rel: info["layer"] for rel, info in record["files"].items()}
        self.assertEqual(layers["Data Files/Textures/a.dds"], "start")
        self.assertTrue(record["files"]["Data Files/Textures/a.dds"]["store_match"])
        self.assertEqual(layers["Morrowind.exe"], "game-exe")
        self.assertEqual(layers["Data Files/Existing Mod.esp"], "start")
        self.assertEqual(layers["Data Files/MWSE/mods/old/main.lua"], "start")
        self.assertEqual(layers["MWSE.dll"], "prereq:mwse")
        self.assertEqual(mj.classify("MWSE-Update.exe.config"), "prereq:mwse")
        self.assertEqual(mj.classify("MWSE-Update.pdb"), "prereq:mwse")
        self.assertEqual(layers["Data Files/MWSE/core/initialize.lua"], "prereq:mwse")
        self.assertEqual(layers["mcpatch/describe.json"], "prereq:mcp")
        self.assertEqual(layers["Saves/one.ess"], "user-data")
        for name in ("mgeHost64.log", "mgeXE.log", "Morrowind_d3d9.log", "MWSE.log", "Warnings.txt",
                     "ProgramFlow.txt"):
            self.assertEqual(mj.classify(name), "user-data")
        self.assertEqual(layers["goggame-1.hashdb"], "store-meta")
        self.assertTrue(record["files"]["Data Files/Morrowind.esm"]["core_ok"])
        self.assertEqual(len(record["warnings"]), 5)                # 2 masters + 3 BSAs absent in the fixture
        self.assertTrue(all(w.endswith("is missing.") for w in record["warnings"]))
        self.assertTrue(self.journal.baseline_ini.is_file())
        with self.assertRaises(FileExistsError):
            self.journal.capture_baseline(self.game)

    def test_only_core_masters_are_validated(self):
        write(self.game / "Data Files/Textures/a.dds", b"already changed by an old mod")
        write(self.game / "Morrowind.exe", b"code-patched exe, any variation")
        write(self.game / "Data Files/Morrowind.esm", b"edited master")
        (self.game / "goggame-1.hashdb").unlink()                   # Steam/Epic: no store list at all
        record = self.journal.capture_baseline(self.game)
        self.assertEqual(record["files"]["Data Files/Textures/a.dds"]["layer"], "start")
        self.assertIsNone(record["files"]["Data Files/Textures/a.dds"]["store_match"])
        self.assertFalse(record["files"]["Data Files/Morrowind.esm"]["core_ok"])
        self.assertTrue(any(w.startswith("Data Files/Morrowind.esm has been modified") for w in record["warnings"]))
        self.assertFalse(any("a.dds" in w or "Morrowind.exe" in w for w in record["warnings"]))
        self.assertTrue(any("Tribunal.esm is missing" in w for w in record["warnings"]))

    def test_reinstall_marker_change_invalidates_and_force_archives_baseline(self):
        self.journal.capture_baseline(self.game)
        self.assertTrue(self.journal.baseline_matches_install(self.game)[0])
        marker = self.game / "goggame-1.hashdb"
        stat = marker.stat()
        os.utime(marker, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000_000))
        matches, reason = self.journal.baseline_matches_install(self.game)
        self.assertFalse(matches)
        self.assertIn("marker changed", reason)
        self.journal.record("old", "Data Files/old.esp", "create", "0" * 64, {"kind": "absent"})
        replacement = self.journal.capture_baseline(self.game, force=True)
        self.assertEqual(replacement["version"], 2)
        history = list((self.journal.root / "history").glob("install-*"))
        self.assertEqual(len(history), 1)
        self.assertTrue((history[0] / "baseline" / "baseline.json").is_file())
        self.assertTrue((history[0] / "install.jsonl").is_file())
        self.assertFalse(self.journal.ledger.exists())

    def test_prerequisites_are_a_separate_default_rollback_checkpoint(self):
        for rel in ("MWSE.dll", "Data Files/MWSE/core/initialize.lua", "mcpatch/describe.json"):
            (self.game / rel).unlink()
        self.journal.capture_baseline(self.game)
        self.assertNotIn("MWSE.dll", self.journal.baseline()["files"])

        write(self.game / "MWSE.dll", b"prerequisite mwse")
        write(self.game / "Morrowind.exe", b"code patched exe")
        write(self.game / "Data Files/not-a-prerequisite.esp", b"mod")
        checkpoint = self.journal.capture_prerequisites(self.game)
        self.assertIn("MWSE.dll", checkpoint["files"])
        self.assertNotIn("Data Files/not-a-prerequisite.esp", checkpoint["files"])
        partial = write(self.game / "MWSE-Update.exe.tmp", b"partial updater output")

        original = self.journal.preserve_original(self.game, self.game / "MWSE.dll")
        write(self.game / "MWSE.dll", b"changed by a later mod")
        self.journal.record("mod", "MWSE.dll", "modify", sha(self.game / "MWSE.dll"), original)
        normal = self.journal.plan_rollback(self.game)
        self.assertEqual(normal["prerequisite_steps"], [])
        self.journal.execute_rollback(self.game, normal)
        self.assertEqual((self.game / "MWSE.dll").read_bytes(), b"prerequisite mwse")

        store_only = self.journal.plan_rollback(self.game, preserve_prerequisites=False)
        self.assertIn(("delete", "MWSE.dll"),
                      {(step["op"], step["path"]) for step in store_only["prerequisite_steps"]})
        self.assertIn(("delete", "MWSE-Update.exe.tmp"),
                      {(step["op"], step["path"]) for step in store_only["prerequisite_steps"]})
        self.journal.execute_rollback(self.game, store_only)
        self.assertFalse((self.game / "MWSE.dll").exists())
        self.assertFalse(partial.exists())
        self.assertEqual((self.game / "Morrowind.exe").read_bytes(), b"vanilla exe")

    def test_fast_wipe_wipes_folders_whole_and_puts_originals_back(self):
        import mwmanager_journal as J
        self.journal.capture_baseline(self.game)
        self.journal.capture_prerequisites(self.game)
        deployed = write(self.game / "Data Files/Sound/Vo/TR/a.mp3", b"voice")          # a folder nothing keeps
        stray = write(self.game / "Data Files/Textures/tr_new.dds", b"deployed")       # beside a kept texture
        land = write(self.game / "Data Files/distantland/terrain.bin", b"generated")
        original = self.journal.preserve_original(self.game, self.game / "Data Files/Siege at Firemoth.esp")
        write(self.game / "Data Files/Siege at Firemoth.esp", b"fixed by --fix")
        self.journal.record("fix", "Data Files/Siege at Firemoth.esp", "modify", "ab" * 32, original)
        wiped = []
        real = J.wipe_folder
        with mock.patch.object(J, "wipe_folder", lambda path: wiped.append(Path(path).name) or real(path)):
            counts = self.journal.fast_wipe(self.game)
        self.assertIn("Sound", wiped)                          # whole, not file by file
        self.assertFalse(deployed.exists())
        self.assertFalse(stray.exists())
        self.assertEqual((self.game / "Data Files/Textures/a.dds").read_bytes(), b"original texture")
        self.assertEqual((self.game / "Data Files/Siege at Firemoth.esp").read_bytes(), b"siege")
        self.assertTrue(land.exists())                         # MGE XE kept: its distant land stays
        self.assertTrue((self.game / "Saves/one.ess").exists())
        self.assertTrue((self.game / "MWSE.dll").exists())     # a prerequisite
        self.assertEqual(counts["originals_restored"], 1)

    def test_wipe_folder_leaves_nothing(self):
        import mwmanager_journal as J
        folder = self.tmp / "staging"
        write(folder / "a" / "b" / "c.txt", b"x")
        J.wipe_folder(folder)
        self.assertFalse(folder.exists())

    def test_mge_distant_land_is_left_alone_when_mge_stays(self):
        self.journal.capture_baseline(self.game)
        write(self.game / "mgeXE.toml", b"[graphics]\nvsync = \"immediate\"\n")
        self.journal.capture_prerequisites(self.game)
        land = write(self.game / "Data Files/distantland/terrain.bin", b"generated for the modded load order")
        write(self.game / "mgeXE.toml", b"[graphics]\nvsync = \"immediate\"\n[distant_land]\non = true\n")
        report = self.journal.verify(self.game, against="prerequisites", full_hash=True)
        self.assertEqual((report["changed"], report["extra"], report["unexplained"]), ([], [], []))
        keep = self.journal.plan_rollback(self.game)
        self.assertEqual(keep["unexplained"], [])
        self.journal.execute_rollback(self.game, keep)
        self.assertTrue(land.exists())                         # regenerate it later; not removed with MGE kept
        store_only = self.journal.plan_rollback(self.game, preserve_prerequisites=False)
        self.assertIn(("delete", "Data Files/distantland/terrain.bin"),
                      {(step["op"], step["path"]) for step in store_only["prerequisite_steps"]})

    def test_rollback_deletes_unjournaled_floatfix_runtime_files(self):
        self.journal.capture_baseline(self.game)
        self.journal.capture_prerequisites(self.game)
        data = write(self.game / "Data Files/MWSE/config/mwfloatfix_data.json", b'{"cells":{}}')
        rescue = write(self.game / "Data Files/MWSE/config/mwfloatfix_rescue.json", b'{"actors":{}}')
        plan = self.journal.plan_rollback(self.game)
        self.assertEqual((plan["refuse"], plan["unexplained"]), ([], []))
        ops = {(step["op"], step["path"]) for step in plan["steps"]}
        self.assertIn(("delete", "Data Files/MWSE/config/mwfloatfix_data.json"), ops)
        self.assertIn(("delete", "Data Files/MWSE/config/mwfloatfix_rescue.json"), ops)
        self.journal.execute_rollback(self.game, plan)
        self.assertFalse(data.exists())
        self.assertFalse(rescue.exists())

    def test_rollback_deletes_unjournaled_suite_data_files(self):
        self.journal.capture_baseline(self.game)
        self.journal.capture_prerequisites(self.game)
        paths = [write(self.game / f"Data Files/MWSE/config/{name}", b"{}")
                 for name in ("mwsoundguard_data.json", "mwsoundfix_data.json", "mwscriptfix_data.json",
                              "mwinfoloop_cache.json")]
        plan = self.journal.plan_rollback(self.game)
        self.assertEqual((plan["refuse"], plan["unexplained"]), ([], []))
        ops = {(step["op"], step["path"]) for step in plan["steps"]}
        for path in paths:
            self.assertIn(("delete", path.relative_to(self.game).as_posix()), ops)
        self.journal.execute_rollback(self.game, plan)
        self.assertTrue(all(not path.exists() for path in paths))

    def test_rollback_archives_legacy_ini_and_registered_generated_files(self):
        import mwmanager_generated as generated
        import mwmanager_backup_manifest as manifest
        old = write(self.game / "mwdialog_backup/legacy/Morrowind.ini.mwdialog-original.bak", b"preexisting")
        self.journal.capture_baseline(self.game)
        self.journal.capture_prerequisites(self.game)
        ini = write(self.game / "mwdialog_backup/legacy/Morrowind.ini.mwdialog-20261210-095231.bak", b"old ini")
        play = write(self.game / "mwdialog_backup/Morrowind.ini.mwdialog-play.bak", b"play")
        runtime = write(self.game / "Data Files/MWSE/config/mwinfoloop_cache.json", b"{}")
        interrupted = write(self.game / "Data Files/Foo.esp.k3j9x_2a.mwdtmp", b"recoverable plugin")
        short = write(self.game / "Data Files/Meshes/Lefty/tr_a_iron_bracer_29e6.nif", b"mesh")
        registered = write(self.game / "Data Files/generated.esp", b"patch")
        write(self.manager / "outputs" / generated.SHORT_MESH_RECORD_NAME,
              "Lefty/tr_a_iron_bracer_29e6.nif\tLefty/long_mesh_name.nif\n")
        generated.register_game_generated(self.manager, self.game, registered)
        unknown = write(self.game / "mwdialog_backup/legacy/notes.bak", b"personal")
        plan = self.journal.plan_rollback(self.game)
        self.assertEqual(plan["unexplained"], [unknown.relative_to(self.game).as_posix()])
        unknown.unlink()
        self.assertTrue(self.journal.verify(self.game, against="deployed")["ok"])
        plan = self.journal.plan_rollback(self.game)
        paths = [ini, play, runtime, interrupted, short, registered]
        expected = {path.relative_to(self.game).as_posix(): path.read_bytes() for path in paths}
        self.assertEqual(plan["unexplained"], [])
        self.assertEqual({step["path"] for step in plan["steps"] if step.get("archive_generated")}, set(expected))
        self.assertTrue(all(path.is_file() for path in paths))
        self.journal.execute_rollback(self.game, plan)
        archives = list((self.manager / "backups").glob("rollback-generated-*"))
        self.assertEqual(len(archives), 1)
        self.assertTrue(manifest.verify_backup_manifest(archives[0])["ok"])
        for rel, content in expected.items():
            self.assertEqual((archives[0] / "files" / rel).read_bytes(), content)
            self.assertFalse((self.game / rel).exists())
        self.assertEqual(old.read_bytes(), b"preexisting")
        self.assertTrue(self.journal.verify(self.game, against="prerequisites", full_hash=True)["ok"])

    def test_failed_generated_archive_prevents_rollback_deletion(self):
        self.journal.capture_baseline(self.game)
        snapshot = write(self.game / "Morrowind.ini.mwdialog-play.bak", b"last ini")
        write(self.game / "Morrowind.ini", b"changed")
        plan = self.journal.plan_rollback(self.game)
        with mock.patch("mwmanager_backup_manifest.write_backup_manifest", side_effect=OSError("disk full")):
            with self.assertRaisesRegex(OSError, "disk full"):
                self.journal.execute_rollback(self.game, plan)
        self.assertEqual(snapshot.read_bytes(), b"last ini")
        self.assertEqual((self.game / "Morrowind.ini").read_bytes(), b"changed")

    def test_old_timestamp_short_mesh_still_journaled(self):
        import mwmanager_generated as generated
        import time
        self.journal.capture_baseline(self.game)
        source = write(self.game / "Data Files/Meshes/Lefty/long_original.nif", b"mesh")
        # An old source created before this run may be hardlinked under a short name.
        short = source.with_name("short_1234.nif")
        os.link(source, short)
        write(self.manager / "outputs" / generated.SHORT_MESH_RECORD_NAME,
              "Lefty/short_1234.nif\tLefty/long_original.nif\n")
        written = self.journal.journal_untracked_writes(
            self.game, time.time() + 60, tool="test", operation="short mesh")
        self.assertEqual(written, [short.relative_to(self.game).as_posix()])
        plan = self.journal.plan_rollback(self.game)
        self.assertIn(source.relative_to(self.game).as_posix(), plan["unexplained"])
        self.assertIn(short.relative_to(self.game).as_posix(), {s["path"] for s in plan["steps"]})

    def test_rollback_keeps_mwconsole_user_commands_and_scripts(self):
        self.journal.capture_baseline(self.game)
        self.journal.capture_prerequisites(self.game)
        paths = ["mwconsole.json", "mwconsole/user_commands.json",
                 "mwconsole/user_commands.json.bak", "mwconsole/user_commands.json.bad-20261220-010000",
                 "mwconsole/scripts/my-command.lua", "mwconsole/scripts/removed/my-old-command.lua"]
        kept = [write(self.game / "Data Files/MWSE/config" / name, b"user content") for name in paths]
        plan = self.journal.plan_rollback(self.game)
        self.assertEqual((plan["refuse"], plan["unexplained"]), ([], []))
        self.journal.execute_rollback(self.game, plan)
        for path in kept:
            self.assertEqual(path.read_bytes(), b"user content")
        self.assertTrue(self.journal.verify(self.game, against="prerequisites", full_hash=True)["ok"])

    def test_rollback_leaves_mwsuite_settings_and_does_not_refuse(self):
        settings = (
            "mwguard.json", "mwfloatfix.json", "mwfloatfix_blacklist.json",
            "mwhangwatch.json", "mwsaveguard.json", "mwsoundguard.json",
            "mwperformers.json", "mwcollide.json", "mwstranded.json",
            "mwcompanions.json", "mwcriminal.json", "mwcustomclasspersistence.json",
            "mweffectinspector.json", "mwexitguard.json", "mwmouseguard.json",
            "mwpluginpatches.json", "mwpluginpatches_typos.txt", "mwquicktoggle.json", "mwteleportguard.json",
            "mwwarnsuppression.json",
        )
        for name in settings:
            self.assertEqual(mj.classify(f"Data Files/MWSE/config/{name}"), "user-data", name)
            self.assertFalse(mj.generated_runtime(f"data files/mwse/config/{name}"), name)
        # a prereq's own config, and journaled suite data, stay outside user-data
        self.assertEqual(mj.classify("Data Files/MWSE/config/mwse.json"), "prereq:mwse")
        for name in ("mwcollide_data.json", "mwstranded_data.json", "mwpluginpatches_quests.json"):
            self.assertEqual(mj.classify(f"Data Files/MWSE/config/{name}"), "prereq:mwse", name)
            self.assertFalse(mj.generated_runtime(f"data files/mwse/config/{name}"), name)
        self.journal.capture_baseline(self.game)
        self.journal.capture_prerequisites(self.game)
        kept = [write(self.game / f"Data Files/MWSE/config/{name}", b"{\"enabled\":true}")
                for name in settings]
        plan = self.journal.plan_rollback(self.game)
        self.assertEqual((plan["refuse"], plan["unexplained"]), ([], []))
        planned = {step["path"] for step in plan["steps"] + plan["prerequisite_steps"]}
        for path in kept:
            self.assertNotIn(path.relative_to(self.game).as_posix(), planned)
        self.journal.execute_rollback(self.game, plan)
        self.assertTrue(all(path.is_file() for path in kept))

    def test_rollback_still_refuses_an_unlisted_mwse_config(self):
        self.journal.capture_baseline(self.game)
        self.journal.capture_prerequisites(self.game)
        stray = write(self.game / "Data Files/MWSE/config/mwse.json", b"{}")
        plan = self.journal.plan_rollback(self.game)
        self.assertIn("Data Files/MWSE/config/mwse.json", plan["unexplained"])
        self.assertFalse(any(step.get("path") == "Data Files/MWSE/config/mwse.json"
                             and step["op"] == "delete" for step in plan["steps"]))

    def test_rollback_skips_a_journal_original_when_current_file_matches_prerequisite_checkpoint(self):
        plugin = self.game / "Data Files/XE Sky Variations.esp"
        self.journal.capture_baseline(self.game)
        write(plugin, b"downloaded prerequisite")
        original = self.journal.preserve_original(self.game, plugin)
        write(plugin, b"tidied prerequisite")
        self.journal.record("tidy", "Data Files/XE Sky Variations.esp", "replace", sha(plugin), original)
        self.journal.capture_prerequisites(self.game)
        plan = self.journal.plan_rollback(self.game, preserve_prerequisites=False)
        self.assertEqual(plan["refuse"], [])
        self.assertNotIn("Data Files/XE Sky Variations.esp", {step["path"] for step in plan["steps"]})
        self.assertIn(("delete", "Data Files/XE Sky Variations.esp"),
                      {(step["op"], step["path"]) for step in plan["prerequisite_steps"]})

    def test_prerequisite_absence_deletes_a_file_created_after_checkpoint(self):
        self.journal.capture_baseline(self.game)
        self.journal.capture_prerequisites(self.game)
        generated = write(self.game / "Data Files/Meshes/m/a.nif", b"generated later")
        original = self.journal.preserve_original(self.game, generated)
        generated.write_bytes(b"repaired later")
        self.journal.record("repair", "Data Files/Meshes/m/a.nif", "replace",
                            sha(generated), original)
        plan = self.journal.plan_rollback(self.game)
        self.assertIn({"op": "delete", "path": "Data Files/Meshes/m/a.nif"},
                      plan["steps"])
        self.assertFalse(any(step.get("op") == "restore"
                             and step.get("path") == "Data Files/Meshes/m/a.nif"
                             for step in plan["steps"]))
        self.journal.execute_rollback(self.game, plan)
        self.assertFalse(generated.exists())


class LedgerTests(Fixture):
    def test_cli_real_rollback_verifies_and_archives(self):
        self.journal.capture_baseline(self.game)
        settings = self.manager / "mwmanager_gui_settings.json"
        settings.write_text(json.dumps({"first_run": 0, "init_complete": 1}), encoding="utf-8")
        deployments = self.manager / "major_master_deployments.json"
        deployments.write_text(json.dumps({"version": 1, "deployments": [{"masters": ["A.esm"]}]}),
                               encoding="utf-8")
        plugin_deployments = self.manager / "plugin_deployments.json"
        plugin_deployments.write_text(json.dumps({"version": 1, "deployments": [{"plugins": ["Normal.esp"]}]}),
                                      encoding="utf-8")
        generated = write(self.game / "Data Files/generated.esp", b"generated")
        nested = write(self.game / "Data Files/MWSE/mods/x/main.lua", b"return 1")
        staged = write(self.manager / "staging/major_masters/Keep/.mwmanager-stage.json", b"{}")
        self.journal.record("run", "Data Files/generated.esp", "create", sha(generated), {"kind": "absent"})
        self.journal.record("run", "Data Files/MWSE/mods/x/main.lua", "create", sha(nested), {"kind": "absent"})
        rc = mj.main(["--game-dir", str(self.game), "--journal-dir", str(self.journal.root), "--rollback", "--gog-only"])
        self.assertEqual(rc, 0)
        self.assertFalse(generated.exists())
        self.assertFalse((self.game / "Data Files/MWSE/mods/x").exists())   # folders the rollback emptied go too
        self.assertTrue((self.game / "Data Files/MWSE/mods/old/main.lua").is_file())
        self.assertTrue(staged.exists())
        self.assertFalse(self.journal.ledger.exists())
        self.assertTrue(list((self.journal.root / "history").glob("install-*.jsonl")))
        self.assertTrue(self.journal.verify(self.game, against="baseline", full_hash=True)["ok"])
        self.assertEqual(json.loads(settings.read_text())["first_run"], 1)
        self.assertEqual(json.loads(settings.read_text())["init_complete"], 0)
        self.assertEqual(json.loads(deployments.read_text())["deployments"], [])
        self.assertEqual(json.loads(plugin_deployments.read_text())["deployments"], [])
        setup = json.loads((self.manager / "mwmanager_setup_state.json").read_text())
        self.assertTrue(setup["steps"]["paths_confirmed"]["completed_at"])
        self.assertIsNone(setup["steps"]["preflight_complete"]["completed_at"])

    def test_rollback_reports_a_journal_entry_that_has_no_path(self):
        self.journal.capture_baseline(self.game)
        self.journal.ledger.parent.mkdir(parents=True, exist_ok=True)
        self.journal.ledger.write_text(
            '{"op": "deploy", "mod": "GhostMod", "ts": "2000-01-01T00:00:00"}\n',
            encoding="utf-8")
        rc = mj.main(["--game-dir", str(self.game), "--journal-dir", str(self.journal.root),
                      "--rollback", "--gog-only"])
        self.assertEqual(rc, 1)
        entries, problems = self.journal.entries()
        self.assertEqual(entries, [])
        self.assertTrue(any("no path" in p for p in problems))

    def test_rollback_archives_install_decisions_and_order_state(self):
        self.journal.capture_baseline(self.game)
        write(self.manager / "disabled_plugins/Old.esp", b"old")
        write(self.manager / "mwmanager_disabled.txt", "Old.esp\tdisabled\n")
        write(self.manager / "mwmanager_conflict_answers.json", "{}\n")
        write(self.manager / "mwmanager_fix_answers.json", '{"repair": "apply"}\n')
        write(self.manager / "mwmanager_cell_winners.txt", "A.esp\n")
        write(self.manager / "mwmanager_rules.txt", "[Order]\nA.esp\nB.esp\n")
        write(self.manager / "mwmanager_sort_order.txt", "A.esp\nB.esp\n")
        rc = mj.main(["--game-dir", str(self.game), "--journal-dir", str(self.journal.root), "--rollback", "--gog-only"])
        self.assertEqual(rc, 0)
        for name in ("disabled_plugins", "mwmanager_disabled.txt", "mwmanager_conflict_answers.json",
                     "mwmanager_fix_answers.json", "mwmanager_cell_winners.txt", "mwmanager_rules.txt", "mwmanager_sort_order.txt"):
            self.assertFalse((self.manager / name).exists())
        history = self.journal.root / "history"
        self.assertTrue(list(history.glob("*-disabled_plugins/Old.esp")))
        self.assertTrue(list(history.glob("*-mwmanager_disabled.txt")))
        self.assertTrue(list(history.glob("*-mwmanager_conflict_answers.json")))
        self.assertTrue(list(history.glob("*-mwmanager_fix_answers.json")))
        self.assertTrue(list(history.glob("*-mwmanager_rules.txt")))

    def test_rollback_never_reaches_outside_the_game_folder(self):
        outside = write(self.game.parent / "outside.txt", b"keep")
        with self.assertRaises(ValueError):
            self.journal.execute_rollback(self.game, {"steps": [{"op": "delete", "path": "../outside.txt"}],
                                                      "refuse": []})
        self.assertTrue(outside.exists())

    def test_no_staging_clears_staging_only_after_verified_rollback(self):
        self.journal.capture_baseline(self.game)
        staged = write(self.manager / "staging/major_masters/Incomplete/file.txt", b"partial")
        generated = write(self.game / "Data Files/generated.esp", b"generated")
        self.journal.record("run", "Data Files/generated.esp", "create", sha(generated), {"kind": "absent"})

        rc = mj.main(["--game-dir", str(self.game), "--journal-dir", str(self.journal.root),
                      "--rollback", "--no-staging"])

        self.assertEqual(rc, 0)
        self.assertFalse(staged.exists())
        self.assertFalse((self.manager / "staging").exists())

    def test_chain_tamper_and_torn_line(self):
        for n in range(3):
            self.journal.record("r", f"Data Files/n{n}.esp", "create", "0" * 64, {"kind": "absent"})
        entries, problems = self.journal.entries()
        self.assertEqual([e["seq"] for e in entries], [1, 2, 3])
        self.assertEqual(problems, [])
        lines = self.journal.ledger.read_text().splitlines()
        self.journal.ledger.write_text("\n".join(lines) + "\n{\"torn")
        _entries, problems = self.journal.entries()
        self.assertEqual(len(problems), 1)
        self.assertIn("incomplete", problems[0])
        lines[1] = lines[1].replace("n1.esp", "evil.esp")
        self.journal.ledger.write_text("\n".join(lines) + "\n")
        _entries, problems = self.journal.entries()
        self.assertTrue(any("chain broken" in p for p in problems))

    def test_first_original_wins(self):
        first = {"kind": "off", "location": "game:Data Files/Off/a.dds", "sha256": "1" * 64}
        self.journal.record("r1", "Data Files/Textures/a.dds", "replace", "2" * 64, first)
        later = self.journal.record("r2", "Data Files\\Textures\\A.dds", "replace", "3" * 64,
                                    {"kind": "off", "location": "game:x", "sha256": "9" * 64})
        self.assertIsNone(later["original"])
        self.assertEqual(self.journal.first_original("data files/textures/a.dds")["sha256"], "1" * 64)


class RoundTripTests(Fixture):
    def deploy(self, answers):
        j, g = self.journal, self.game
        run = j.start_run("mwmanager.py", {"fomod": answers})
        # replace a shipped texture; its original goes to Data Files\Off
        tex, off = g / "Data Files/Textures/a.dds", g / "Data Files/Off/Textures/a.dds"
        off.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(tex, off)
        write(tex, b"better texture " + answers["variant"].encode())
        j.record(run["run"], "Data Files/Textures/a.dds", "replace", sha(tex),
                 {"kind": "off", "location": "game:Data Files/Off/Textures/a.dds", "sha256": sha(off)})
        # disable a shipped plugin into MWManager\disabled_plugins
        esp, kept = g / "Data Files/Siege at Firemoth.esp", self.manager / "disabled_plugins/Siege at Firemoth.esp"
        kept.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(esp, kept)
        j.record(run["run"], "Data Files/Siege at Firemoth.esp", "disable", None,
                 {"kind": "disabled", "location": "manager:disabled_plugins/Siege at Firemoth.esp",
                  "sha256": sha(kept)})
        # patch MWSE core with its original kept in Data Files\MWSE\backups
        core, backup = g / "Data Files/MWSE/core/initialize.lua", g / "Data Files/MWSE/backups/core/initialize.lua"
        backup.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(core, backup)
        write(core, b"-- core, fixed\n")
        j.record(run["run"], "Data Files/MWSE/core/initialize.lua", "modify", sha(core),
                 {"kind": "mwse-backups", "location": "game:Data Files/MWSE/backups/core/initialize.lua",
                  "sha256": sha(backup)})
        # a new file
        new = write(g / "Data Files/New Mod.esp", b"new plugin")
        j.record(run["run"], "Data Files/New Mod.esp", "create", sha(new), {"kind": "absent"})
        write(g / "Morrowind.ini", b"[General]\r\nvanilla=0\r\n[Game Files]\r\nGameFile1=New Mod.esp\r\n")
        j.finish_run(run)
        return {rel: sha(g / rel) for rel in ("Data Files/Textures/a.dds", "Data Files/MWSE/core/initialize.lua",
                                               "Data Files/New Mod.esp")}

    def test_deploy_rollback_redeploy(self):
        j = self.journal
        j.capture_baseline(self.game)
        first = self.deploy({"variant": "4k"})
        self.assertTrue(j.verify(self.game, against="deployed")["ok"], j.verify(self.game, against="deployed"))
        before = j.verify(self.game)
        self.assertFalse(before["ok"])
        self.assertEqual(before["unexplained"], [], before)
        write(self.game / "Data Files/sneaky.esp", b"x")
        self.assertIn("Data Files/sneaky.esp", j.verify(self.game)["unexplained"])
        os.remove(self.game / "Data Files/sneaky.esp")

        plan = j.plan_rollback(self.game)
        self.assertEqual(plan["refuse"], [])
        ops = {(s["op"], s["path"]) for s in plan["steps"]}
        self.assertIn(("delete", "Data Files/New Mod.esp"), ops)
        self.assertIn(("restore", "Data Files/Siege at Firemoth.esp"), ops)
        self.assertIn(("restore", "Morrowind.ini"), ops)
        self.assertEqual(sorted(plan["cleanup_after_verify"]),
                         ["game:Data Files/MWSE/backups/core/initialize.lua", "game:Data Files/Off/Textures/a.dds"])
        before_files = {p: sha(p) for p in self.game.rglob("*") if p.is_file()}
        self.assertEqual(before_files, {p: sha(p) for p in self.game.rglob("*") if p.is_file()})  # plan is read-only

        j.execute_rollback(self.game, plan)
        self.assertEqual(j.cleanup_used_backups(self.game, plan), plan["cleanup_after_verify"])  # dry run
        self.assertTrue((self.game / "Data Files/Off/Textures/a.dds").exists())
        j.cleanup_used_backups(self.game, plan, apply=True)
        self.assertFalse((self.game / "Data Files/Off").exists())
        self.assertFalse((self.game / "Data Files/MWSE/backups").exists())
        result = j.verify(self.game, full_hash=True)
        self.assertTrue(result["ok"], result)
        self.assertTrue((self.game / "MWSE.dll").exists())          # prerequisites are kept
        self.assertTrue((self.game / "Saves/one.ess").exists())
        self.assertEqual((self.game / "Data Files/Existing Mod.esp").read_bytes(), b"older mod")  # starting state
        self.assertTrue((self.game / "Data Files/MWSE/mods/old/main.lua").exists())
        j.archive_ledger()

        runs, problems = j._read_jsonl(j.runs)
        self.assertEqual(problems, [])
        answers = json.loads((j.root / runs[0]["inputs"]["fomod"]).read_text())
        self.assertEqual(self.deploy(answers), first)
        self.assertTrue(j.verify(self.game, against="deployed", full_hash=True)["ok"])

    def test_rollback_refuses_when_an_original_is_gone(self):
        self.journal.capture_baseline(self.game)
        self.deploy({"variant": "x"})
        os.remove(self.manager / "disabled_plugins/Siege at Firemoth.esp")
        plan = self.journal.plan_rollback(self.game)
        self.assertTrue(any("Siege at Firemoth" in r for r in plan["refuse"]))
        with self.assertRaises(RuntimeError):
            self.journal.execute_rollback(self.game, plan)
        self.assertFalse(self.journal.verify(self.game)["ok"])

    def test_gui_deployment_operations_join_install_rollback(self):
        self.journal.capture_baseline(self.game)
        package = self.manager / "staging" / "mod"
        backup = write(package / "Off/mod/replaced/Textures/a.dds", b"original texture")
        staged = write(package / "Textures/a.dds", b"replacement")
        target = self.game / "Data Files/Textures/a.dds"
        target.unlink()
        os.link(staged, target)
        created = write(self.game / "Data Files/New.esp", b"new")
        moved_source = self.game / "Data Files/Siege at Firemoth.esp"
        moved_target = self.game / "Data Files/Off/Official Add-Ons/Siege at Firemoth.esp"
        moved_target.parent.mkdir(parents=True)
        shutil.move(moved_source, moved_target)
        operations = [{"target": str(target), "backup": str(backup)},
                      {"target": str(created), "backup": None}]
        moves = [{"source": str(moved_source), "target": str(moved_target)}]
        self.journal.record_deployment(self.game, operations, moves=moves, tool="plugin_install.py",
                                       tag="plugin-deployment")
        plan = self.journal.plan_rollback(self.game)
        self.assertEqual((plan["refuse"], plan["unexplained"]), ([], []))
        self.journal.execute_rollback(self.game, plan)
        self.assertEqual(target.read_bytes(), b"original texture")
        self.assertEqual(staged.read_bytes(), b"replacement")
        self.assertFalse(os.path.samefile(staged, target))
        self.assertFalse(created.exists())
        self.assertTrue(moved_source.is_file())
        self.assertFalse(moved_target.exists())

    def test_a_big_hardlink_deployment_is_one_ledger_entry_and_is_not_rehashed(self):
        """600,000 linked files were each hashed again to record them and added a ledger line each per deploy."""
        self.journal.capture_baseline(self.game)
        operations = []
        for i in range(4):
            source = write(self.manager / f"staging/voices/Sound/v{i}.mp3", f"voice {i}".encode())
            target = self.game / f"Data Files/Sound/v{i}.mp3"
            target.parent.mkdir(parents=True, exist_ok=True)
            os.link(source, target)
            st = source.stat()
            operations.append({"source": str(source), "target": str(target), "backup": None, "sha256": None,
                               "verification": "hardlink", "size": st.st_size, "mtime_ns": st.st_mtime_ns})
        lines_before = len(self.journal.ledger.read_text(encoding="utf-8").splitlines()) \
            if self.journal.ledger.is_file() else 0
        real = mj.sha256_file
        hashed = []
        with mock.patch.object(mj, "BATCH_MIN", 3), \
                mock.patch.object(mj, "sha256_file", lambda path, *a, **k: hashed.append(Path(path).name) or real(path)):
            self.journal.record_deployment(self.game, operations, tool="major_master_deploy.py", tag="major-master")
        self.assertFalse([name for name in hashed if name.startswith("v")])
        lines = self.journal.ledger.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines) - lines_before, 1)
        mj._LEDGER_CACHE.clear()
        mj._MERGED.clear()
        mj._MANIFESTS.clear()
        entries, problems = self.journal.entries()
        self.assertEqual(problems, [])
        mine = {e["path"]: e for e in entries if e["path"].startswith("Data Files/Sound/")}
        self.assertEqual(sorted(mine), [f"Data Files/Sound/v{i}.mp3" for i in range(4)])
        self.assertTrue(all(e["after_sha256"].startswith("stat:") for e in mine.values()))
        self.assertTrue(self.journal.verify(self.game, against="deployed")["ok"])
        changed = self.game / "Data Files/Sound/v0.mp3"
        changed.unlink()
        write(changed, b"edited by hand, a different size")
        self.assertIn("Data Files/Sound/v0.mp3", self.journal.verify(self.game, against="deployed")["changed"])
        plan = self.journal.plan_rollback(self.game)
        self.assertEqual(plan["refuse"], [])
        self.journal.execute_rollback(self.game, plan)
        self.assertFalse(any((self.game / f"Data Files/Sound/v{i}.mp3").exists() for i in range(4)))

    def test_a_missing_batch_manifest_stops_rollback(self):
        self.journal.capture_baseline(self.game)
        with mock.patch.object(mj, "BATCH_MIN", 2):
            run = self.journal.start_run("major_master_deploy.py")
            self.journal.record_many([{"run": run["run"], "path": f"Data Files/n{i}.dds", "action": "create",
                                       "after_sha256": "ab" * 32, "original": {"kind": "absent"}} for i in range(2)])
        for manifest in self.journal.manifests.iterdir():
            manifest.unlink()
        mj._LEDGER_CACHE.clear()
        mj._MERGED.clear()
        mj._MANIFESTS.clear()
        self.assertTrue(self.journal.entries()[1])
        self.assertTrue(self.journal.plan_rollback(self.game)["refuse"])

    def test_a_deployment_is_one_pointer_and_altered_files_are_kept_on_rollback(self):
        """The install ledger holds one pointer per plugin deployment; the plugin's own journal holds only what
        MWManager changed in its files; a file that changed after deployment goes to Off\\<plugin>\\Altered
        Assets on rollback instead of being deleted; only a game original is copied into the journal."""
        self.journal.capture_baseline(self.game)
        first = write(self.game / "Data Files/Textures/shared.dds", b"mod A texture")
        self.journal.record_deployment(self.game, [{"target": str(first), "backup": None}],
                                       tool="plugin_install.py", tag="plugin-deployment", mod="sha256-aaaa",
                                       label="Mod A-1-0.zip")
        backup_a = write(self.manager / "staging/b/Off/b/replaced/Textures/shared.dds", b"mod A texture")
        first.write_bytes(b"mod B texture")
        backup_esp = write(self.manager / "staging/b/Off/b/replaced/Existing Mod.esp", b"older mod")
        esp = write(self.game / "Data Files/Existing Mod.esp", b"mod B plugin")
        mesh = write(self.game / "Data Files/Meshes/b.nif", b"mod B mesh")
        self.journal.record_deployment(self.game, [{"target": str(first), "backup": str(backup_a)},
                                                   {"target": str(esp), "backup": str(backup_esp)},
                                                   {"target": str(mesh), "backup": None}],
                                       tool="plugin_install.py", tag="plugin-deployment", mod="sha256-bbbb",
                                       label="Mod B-2-0.zip")
        raw = [json.loads(line) for line in self.journal.ledger.read_text(encoding="utf-8").splitlines()]
        pointers = [e for e in raw if e.get("manifest")]
        self.assertEqual({e["owner"] for e in pointers}, {"sha256-aaaa", "sha256-bbbb"})
        self.assertFalse(any("shared.dds" in e["path"] or "b.nif" in e["path"] for e in raw))
        self.assertFalse(any(self.journal.mod_ledgers.glob("*.jsonl")))   # deployments are not per-file lines
        originals = self.manager / "journal/originals"
        self.assertFalse((originals / hashlib.sha256(b"mod A texture").hexdigest()).exists())
        self.assertTrue((originals / hashlib.sha256(b"older mod").hexdigest()).is_file())   # a game original
        # an asset repair MWManager makes to B's texture goes to B's own journal
        run = self.journal.start_run("mwmanager_assets_ext.py")
        first.write_bytes(b"repaired texture")
        self.journal.record(run["run"], "Data Files/Textures/shared.dds", "modify", sha(first))
        self.assertTrue(self.journal.mod_ledger("sha256-bbbb").is_file())
        mesh.unlink()
        write(mesh, b"mod B mesh, edited afterwards")        # altered after deployment, not by MWManager
        mj._LEDGER_CACHE.clear()
        mj._MERGED.clear()
        mj._MANIFESTS.clear()
        plan = self.journal.plan_rollback(self.game)
        self.assertEqual(plan["refuse"], [])
        self.journal.execute_rollback(self.game, plan)
        self.assertFalse(first.exists())                       # our own repair is not "altered"
        self.assertEqual(esp.read_bytes(), b"older mod")
        self.assertFalse(mesh.exists())
        kept = self.game / "Data Files/Off/Mod B-2-0/Altered Assets/Meshes/b.nif"
        self.assertEqual(kept.read_bytes(), b"mod B mesh, edited afterwards")
        self.assertNotIn("Data Files/Off/Mod B-2-0/Altered Assets/Meshes/b.nif",
                         self.journal.verify(self.game)["extra"])
        self.journal.archive_ledger()
        self.assertFalse(self.journal.mod_ledgers.exists())

    def test_legacy_unknown_asset_backups_are_renamed_and_journaled(self):
        self.journal.capture_baseline(self.game)
        old = write(self.game / "Data Files/Off/Unknown Plugin/Reprocessed textures/Textures/old.dds", b"old")
        write(Path(str(old) + ".repaired.sha256"), b"digest\n")
        self.assertEqual(self.journal.migrate_unknown_asset_backups(self.game), 2)
        new = self.game / "Data Files/Off/Found at Setup/Reprocessed textures/Textures/old.dds"
        self.assertTrue(new.is_file())
        self.assertFalse(old.exists())
        plan = self.journal.plan_rollback(self.game)
        self.assertEqual(plan["unexplained"], [])
        self.journal.execute_rollback(self.game, plan)
        self.assertFalse(new.exists())

    def test_legacy_official_assets_are_consolidated_and_journaled(self):
        self.journal.capture_baseline(self.game)
        old = write(self.game / "Data Files/Off/Official Assets/Textures/old.dds", b"old")
        self.assertEqual(self.journal.migrate_official_asset_backups(self.game), 1)
        new = self.game / "Data Files/Off/Found at Setup/Official Assets/Textures/old.dds"
        self.assertTrue(new.is_file())
        self.assertFalse(old.exists())
        plan = self.journal.plan_rollback(self.game)
        self.assertEqual(plan["unexplained"], [])
        self.journal.execute_rollback(self.game, plan)
        self.assertFalse(new.exists())

    def test_gui_archive_registration_relies_on_baseline_ini(self):
        from major_master_deploy import register_archives
        self.journal.capture_baseline(self.game)
        archive = write(self.manager / "staging/New Assets.bsa", b"bsa")
        added = register_archives(self.game / "Morrowind.ini", [archive], self.manager)
        self.assertEqual(added, ["Archive 0=New Assets.bsa"])
        self.assertEqual(list(self.game.glob("Morrowind.ini.mwmanager-predeploy-*.bak")), [])
        self.assertEqual(self.journal.entries(), ([], []))
        plan = self.journal.plan_rollback(self.game)
        self.assertIn(("restore", "Morrowind.ini"), {(step["op"], step["path"]) for step in plan["steps"]})
        self.journal.execute_rollback(self.game, plan)
        self.assertEqual((self.game / "Morrowind.ini").read_bytes(), SHIPPED["Morrowind.ini"])


class ModAndCliTests(Fixture):
    def test_stage_markers_and_archive_checks(self):
        archive = write(self.tmp / "downloads/Sound_Data-58854-2-0-1700000000.7z", b"archive bytes")
        stage = self.manager / "staging/Sound_Data"
        write(stage / ".mwmanager-stage.json", json.dumps({"archive": str(archive), "sha256": sha(archive),
                                                           "selected_masters": []}))
        (mod_key,) = self.journal.import_stage_markers(self.manager / "staging")
        self.assertEqual(self.journal.mods()[mod_key]["nexus_mod_id"], "58854")
        self.assertEqual(self.journal.plan_mod_rollback(mod_key)["status"], "ready")
        write(archive, b"different")
        self.assertEqual(self.journal.plan_mod_rollback(mod_key)["status"], "archive-changed")
        archive.unlink()
        plan = self.journal.plan_mod_rollback(mod_key)
        self.assertEqual(plan["status"], "archive-missing")
        self.assertEqual(plan["download_page"], "https://www.nexusmods.com/morrowind/mods/58854?tab=files")
        opened = []
        fake = types.SimpleNamespace(open_page=opened.append)
        with mock.patch.dict(sys.modules, {"mwnexus_browser": fake}), contextlib.redirect_stdout(io.StringIO()):
            code = mj.main(["--game-dir", str(self.game), "--journal-dir", str(self.journal.root),
                            "--mod-rollback", mod_key, "--dry-run", "--open-download"])
        self.assertEqual((code, opened), (1, [plan["download_page"]]))

    def test_cli_refuses_real_rollback_with_unexplained_files(self):
        args = ["--game-dir", str(self.game), "--journal-dir", str(self.journal.root)]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(mj.main(args + ["--verify"]), 2)
            self.assertEqual(mj.main(args + ["--capture-baseline"]), 0)
            self.assertEqual(mj.main(args + ["--capture-baseline"]), 2)
            self.assertEqual(mj.main(args + ["--verify"]), 0)
            write(self.game / "Data Files/New.esp", b"x")
            self.assertEqual(mj.main(args + ["--rollback"]), 1)
            self.assertTrue((self.game / "Data Files/New.esp").is_file())
            self.assertEqual(mj.main(args + ["--rollback", "--dry-run"]), 0)
        self.assertTrue((self.game / "Data Files/New.esp").exists())
        self.assertIn("Not explained by the journal", out.getvalue())
        self.assertTrue(all(len(line) <= mj.WIDTH for line in out.getvalue().splitlines()))


class PrereqTests(unittest.TestCase):
    def setUp(self):
        self.game = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.game, ignore_errors=True)

    def test_nothing_installed(self):
        found = mp.detect(self.game)
        self.assertEqual(mp.missing_keys(found), ["mwse", "mcp", "mcp_beta", "mge_xe"])
        self.assertTrue(all("NOT detected" in line for line in mp.summary_lines(found)))

    def test_detects_with_versions(self):
        fixed = b"\xbd\x04\xef\xfe" + struct.pack("<IIIII", 0x10000, (0 << 16) | 18, (0 << 16) | 0, 0, 0)
        write(self.game / "MGEXEgui.exe", b"MZ" + b"\0" * 64 + fixed + b"\0" * 40)
        write(self.game / "d3d8.dll", b"MZ")
        write(self.game / "MWSE.dll", b"MZ")
        write(self.game / "Data Files/MWSE/core/initialize.lua", b"")
        write(self.game / "mwse-version.txt", "a" * 40)
        write(self.game / "mcpatch/describe.json", json.dumps([{"category": "Beta", "patches": [
            {"id": i} for i in range(180, 196)]}]))
        write(self.game / "MCP Readme.txt", "Morrowind Code Patch version 2.4\r\n")
        found = mp.detect(self.game)
        self.assertEqual(mp.missing_keys(found), [])
        self.assertEqual(found["mge_xe"]["version"], "0.18.0.0")
        self.assertEqual(found["mwse"]["build"], "a" * 40)
        self.assertEqual(found["mcp"]["version"], "2.4")
        self.assertTrue(found["mcp"]["skunk_works_beta"])

    def test_pages_are_official_and_open_in_embedded_browser(self):
        for key, page in mp.PAGES.items():
            self.assertTrue(page["page"].startswith("https://www.nexusmods.com/morrowind/mods/"), key)
        opened = []

        def record(url, download_dir=None, *, consented=False, parent=None):
            opened.append((url, download_dir, consented))

        class Declined(Exception):
            pass

        def gate(ask, open_page=None):
            def open_visible(url, download_dir=None, *, consented=False, parent=None):
                if not consented and not ask(parent):
                    raise Declined()
                try:
                    if open_page is not None:
                        open_page(url, download_dir=download_dir, consented=True, parent=parent)
                    return "embedded"
                except Declined:
                    raise
                except Exception:
                    import webbrowser
                    webbrowser.open(url)
                    return "system"
            return types.SimpleNamespace(
                ask_to_show_browser=ask, open_page=open_page, open_visible=open_visible,
                NexusBrowserDeclined=Declined, DECLINED_STATUS="declined-status")

        with mock.patch.dict(sys.modules, {"mwnexus_browser": gate(lambda parent=None: True, record)}):
            self.assertEqual(mp.open_download_page("mge_xe"), "embedded")
        self.assertEqual(opened, [(mp.PAGES["mge_xe"]["page"], None, True)])

        def broken(_url, download_dir=None, *, consented=False, parent=None):
            raise RuntimeError("no webview")
        with mock.patch.dict(sys.modules, {"mwnexus_browser": gate(lambda parent=None: True, broken)}), \
                mock.patch("webbrowser.open") as system:
            self.assertEqual(mp.open_download_page("mwse"), "system")
        system.assert_called_once_with(mp.PAGES["mwse"]["page"])

        with mock.patch.dict(sys.modules, {"mwnexus_browser": gate(lambda parent=None: False)}), \
                mock.patch("webbrowser.open") as system:
            self.assertEqual(mp.open_download_page("mge_xe"), "declined")
        system.assert_not_called()


if __name__ == "__main__":
    unittest.main()


class FakeProgress:
    def __init__(self, answers):
        self.answers, self.asked, self.lines = list(answers), [], []

    def __call__(self, line):
        self.lines.append(line)

    def ask_yes_no(self, title, message):
        self.asked.append((title, message))
        return self.answers.pop(0)


class PreflightTests(Fixture):
    def test_missing_prerequisites_open_first_official_page_only(self):
        import preinstall
        report = {"blockers": ["The Morrowind Code Patch was not found", "MGE XE was not found",
                               "MWSE.dll was not found"],
                  "missing_keys": ["mcp", "mcp_beta", "mge_xe", "mwse"], "hash_mismatches": [],
                  "recommendations": [], "status": [], "mwse": {}}
        progress = FakeProgress([True, False])
        with mock.patch.object(preinstall, "inspect_install", return_value=report), \
                mock.patch.object(mp, "open_download_page", return_value="embedded") as opened:
            self.assertFalse(preinstall.run_preinstall(self.game, self.manager, progress))
        download_dir = opened.call_args.args[1]
        self.assertEqual(download_dir.parent, self.manager / "pre-reqs" / "mwse")
        self.assertTrue(download_dir.name.startswith("download-"))
        message = progress.asked[0][1]
        for page in ("mods/19510", "mods/26348", "mods/59957", "mods/45468"):
            self.assertIn(page, message)
        order = [message.index(page) for page in
                 ("mods/45468", "mods/19510", "mods/26348", "mods/59957")]
        self.assertEqual(order, sorted(order))
        self.assertFalse(self.journal.has_baseline())

    def test_baseline_offered_once_and_required(self):
        import preinstall
        self.assertFalse(preinstall._offer_baseline(self.game, self.manager, FakeProgress([False])))
        self.assertFalse(self.journal.has_baseline())
        before = {p: sha(p) for p in self.game.rglob("*") if p.is_file()}
        self.assertTrue(preinstall._offer_baseline(self.game, self.manager, FakeProgress([True])))
        self.assertTrue(self.journal.has_baseline())
        self.assertEqual(before, {p: sha(p) for p in self.game.rglob("*") if p.is_file()})  # read-only
        quiet = FakeProgress([])
        self.assertTrue(preinstall._offer_baseline(self.game, self.manager, quiet))
        self.assertEqual(quiet.asked, [])

    def test_core_masters_checked_against_known_hashes(self):
        import preinstall
        report = preinstall.inspect_install(self.game, self.manager, check_latest=None)
        self.assertIn("SHA-256 matches the original: Morrowind.esm", report["status"])
        write(self.game / "Data Files/Morrowind.esm", b"edited")
        report = preinstall.inspect_install(self.game, self.manager, check_latest=None)
        self.assertEqual([m[0] for m in report["hash_mismatches"]], ["Morrowind.esm"])


class ManagerCliTests(Fixture):
    def test_mwmanager_flags_dispatch_to_the_journal(self):
        import mwmanager
        data = str(self.game / "Data Files")
        out = io.StringIO()
        with mock.patch.object(mj, "DEFAULT_ROOT", self.journal.root), contextlib.redirect_stdout(out):
            self.assertEqual(mwmanager._main([data, "--verify"]), 2)
            self.assertEqual(mwmanager._main([data, "--capture-baseline"]), 0)
            self.assertEqual(mwmanager._main([data, "--rollback"]), 0)
            self.assertEqual(mwmanager._main([data, "--rollback", "--dry-run"]), 0)
            self.assertEqual(mwmanager._main([data, "--verify"]), 0)
        self.assertTrue(self.journal.has_baseline())
        self.assertIn("Rollback complete", out.getvalue())
