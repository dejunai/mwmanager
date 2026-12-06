"""One standalone-tool rule for every install and deploy path, and the journal of game-folder writes a run
made without an entry of its own. Every path is a temporary folder."""
import contextlib
import io
import sys
import tempfile
import time
import types
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import plugin_install  # noqa: E402
from test_journal import Fixture, write  # noqa: E402


def _zip(path, members):
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in members.items():
            archive.writestr(name, data)
    return path


class ToolLayoutRule(unittest.TestCase):
    def test_programs_with_no_data_files_content_are_a_tool(self):
        detail = plugin_install.tool_layout_detail(["Tool 1.0/tool.exe", "Tool 1.0/lib/core.dll",
                                                     "Tool 1.0/readme.txt"])
        self.assertIn("outside Data Files", detail)
        self.assertIn("tool.exe", detail)

    def test_data_files_content_or_no_programs_is_not_a_tool(self):
        for names in (["Data Files/x.esp", "tool.exe"], ["Pack/meshes/a.nif", "helper.dll"],
                      ["MWSE/mods/x/main.lua", "x.dll"], ["Mod.esp", "setup.exe"], ["readme.html"],
                      ["Textures/a.dds"]):
            self.assertIsNone(plugin_install.tool_layout_detail(names), names)


class TidyBlacklistPatterns(unittest.TestCase):
    def test_tidy_built_ins_and_starter_patterns_without_the_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            patterns = plugin_install.tool_blacklist_patterns(Path(tmp))
        for pattern in ("Morrowind Code Patch*", "MCP beta*", "NIFZER0EDIT*", "*Breezify*"):
            self.assertIn(pattern, patterns)

    def test_the_mwmanager_blacklist_file_adds_patterns(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager = Path(tmp)
            (manager / plugin_install.TIDY_BLACKLIST_FILE).write_text("; comment\n*Some Tool*\n", encoding="utf-8")
            tool = plugin_install.classify_tool_archive(
                Path("Author's Some Tool 2.0-123.zip"), {}, ["SomeTool/notes.html"], manager)
            self.assertEqual(tool["route"], "tool")
            self.assertEqual(tool["reason"], plugin_install.TOOL_ACTION)
            self.assertIn("*Some Tool*", tool["detail"])
            self.assertNotIn("*Some Tool*", tool["reason"])

    def test_a_top_folder_name_matches_too(self):
        with tempfile.TemporaryDirectory() as tmp:
            tool = plugin_install.classify_tool_archive(
                Path("download-58500.zip"), {}, ["NIFZER0EDIT_v2_7.html"], Path(tmp))
        self.assertIsNotNone(tool)

    def test_ordinary_mods_are_not_tools(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name, members in (("Better Bodies.zip", ["meshes/b/a.nif", "Better Bodies.esp"]),
                                  ("Sheathe Your Weapon - MWSE.zip", ["Data Files/MWSE/mods/s/main.lua"])):
                self.assertIsNone(plugin_install.classify_tool_archive(Path(name), {}, members, Path(tmp)), name)


class EveryPathRefusesATool(unittest.TestCase):
    def test_a_minimal_extract_call_refuses_a_tool_and_unpacks_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = _zip(root / "downloads" / "Vurt's Breezify V1.0.zip",
                           {"Breezify 1.0/breezify.bat": b"@echo", "Breezify 1.0/python/python39.dll": b"MZ"})
            destination = root / "staging" / "breezify"
            with contextlib.redirect_stdout(io.StringIO()) as out:
                with self.assertRaises(ValueError) as raised:
                    plugin_install.extract_archive({"archive": str(archive)}, destination, root)
            self.assertFalse(destination.exists())
            self.assertIn("MWMANAGER-DETAIL", out.getvalue())
            self.assertNotIn("MWMANAGER-DETAIL", str(raised.exception))

    def test_an_exe_only_updater_is_refused_by_its_layout(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = _zip(root / "downloads" / "Some Updater-1.zip",
                           {"Updater.exe": b"MZ", "Newtonsoft.Json.dll": b"MZ", "Updater.exe.config": b"<x/>"})
            with contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaisesRegex(ValueError, "standalone tool"):
                    plugin_install.extract_archive({"archive": str(archive)}, root / "staging" / "u", root)

    def test_the_prerequisite_installer_is_still_trusted(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = _zip(root / "MWSE-Update.zip", {"MWSE-Update.exe": b"MZ", "Newtonsoft.Json.dll": b"MZ"})
            package = plugin_install.extract_archive({"archive": str(archive), "trusted_prerequisite": True},
                                                     root / "staging" / "prereq", root)
            self.assertTrue((Path(package) / "MWSE-Update.exe").is_file())

    def test_scan_marks_a_tool_blocked_with_an_action_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            downloads = root / "downloads"
            _zip(downloads / "Tool Pack-77.zip", {"Tool/tool.exe": b"MZ", "Tool/readme.txt": b"r"})
            with contextlib.redirect_stdout(io.StringIO()):
                (item,) = plugin_install.scan_archives(downloads, root)
            self.assertTrue(item["blocked"])
            self.assertEqual(item["utility_route"], "tool")
            self.assertIn(plugin_install.TOOL_ACTION, item["problem"])
            self.assertIn("outside Data Files", item["utility_detail"])
            title, _body = plugin_install.blocked_deploy_notice([item])
            self.assertEqual(title, "Standalone utility")

    def test_deploy_refuses_a_staged_tool_before_writing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = root / "game" / "Data Files"
            data.mkdir(parents=True)
            package = root / "staging" / "tool"
            write(package / "tool.exe", b"MZ")
            write(package / "lib.dll", b"MZ")
            with contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaisesRegex(ValueError, "standalone tool"):
                    plugin_install.deploy_package(package, data, "Tool", manager=root)
            self.assertEqual(sorted(p.name for p in (root / "game").rglob("*")), ["Data Files"])

    def test_major_master_staging_asks_the_same_classifier(self):
        source = (ROOT / "core_addons.py").read_text(encoding="utf-8")
        body = source[source.index("def _stage_core_master_archives"):]
        body = body[:body.index("\ndef ")]
        self.assertIn("classify_tool_archive(", body)


class UntrackedGameWrites(Fixture):
    def _checkpoints(self):
        self.journal.capture_baseline(self.game)
        self.journal.capture_prerequisites(self.game)

    def test_files_a_run_created_are_journaled_and_rolled_back(self):
        self._checkpoints()
        time.sleep(0.05)
        since = time.time()
        time.sleep(0.05)
        short = write(self.game / "Data Files/Meshes/lefty/tr_a_iron_bracer_29e6.nif", b"short copy")
        repair = write(self.game / "Data Files/Off/Found at Setup/plugin repairs/bc.esp", b"old plugin")
        write(self.game / "Data Files/Existing Mod.esp", b"changed in place")      # a game original
        write(self.game / "Saves/two.ess", b"save")                                 # user data
        written = self.journal.journal_untracked_writes(self.game, since, tool="mwmanager.py", operation="t")
        self.assertEqual(written, ["Data Files/Meshes/lefty/tr_a_iron_bracer_29e6.nif",
                                   "Data Files/Off/Found at Setup/plugin repairs/bc.esp"])
        self.assertEqual(self.journal.journal_untracked_writes(self.game, since, tool="mwmanager.py",
                                                               operation="t"), [])
        plan = self.journal.plan_rollback(self.game)
        deletes = {step["path"] for step in plan["steps"] if step["op"] == "delete"}
        self.assertIn("Data Files/Meshes/lefty/tr_a_iron_bracer_29e6.nif", deletes)
        self.assertNotIn("Data Files/Meshes/lefty/tr_a_iron_bracer_29e6.nif", plan["unexplained"])
        self.journal.execute_rollback(self.game, plan)
        self.assertFalse(short.exists())
        self.assertFalse(repair.exists())

    def test_nothing_older_than_the_run_and_nothing_without_a_baseline(self):
        self.assertEqual(self.journal.journal_untracked_writes(self.game, 0, tool="t", operation="t"), [])
        self._checkpoints()
        write(self.game / "Data Files/early.nif", b"before the run")
        self.assertEqual(self.journal.journal_untracked_writes(self.game, time.time() + 60, tool="t",
                                                               operation="t"), [])

    def test_excluded_folders_are_not_walked(self):
        self._checkpoints()
        since = time.time() - 1
        write(self.game / "MWManager/outputs/log.txt", b"log")
        self.assertEqual(self.journal.journal_untracked_writes(
            self.game, since, tool="t", operation="t", exclude=(self.game / "MWManager",)), [])


class ScannerRunHook(unittest.TestCase):
    def test_a_writing_run_journals_its_untracked_writes_and_others_do_not(self):
        import mwmanager_upstream
        scanner = mwmanager_upstream.compose()
        ledger = mock.Mock()
        ledger.journal_untracked_writes.return_value = []
        with mock.patch.dict(vars(scanner), {"_install_ledger": lambda: ledger}):
            hook = vars(scanner)["_journal_untracked_game_writes"]
            for skipped in ({"dry_run": True}, {"rollback": True}, {"verify": True}, {"capture_baseline": True}):
                hook(types.SimpleNamespace(data_dir="X/Data Files", **skipped), 1.0)
            hook(None, 1.0)
            ledger.journal_untracked_writes.assert_not_called()
            hook(types.SimpleNamespace(data_dir="X/Data Files", dry_run=False), 5.0)
        args, kwargs = ledger.journal_untracked_writes.call_args
        self.assertEqual(args[1], 5.0)
        self.assertEqual(Path(args[0]).name, "X")

    def test_main_calls_the_hook_when_the_outer_run_ends(self):
        source = (ROOT / "mwmanager_overrides.py").read_text(encoding="utf-8")
        main = source[source.index("\ndef main(argv=None):"):]
        main = main[:main.index("\ndef ", 10)]
        self.assertIn("_journal_untracked_game_writes(TOP_ARGS, RUN_STARTED)", main)


if __name__ == "__main__":
    unittest.main()
