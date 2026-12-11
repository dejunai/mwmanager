"""Workflow tests use a temporary fake game, never the user's installation."""
import sys
import json
import os
import shutil
import struct
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mwmanager_workflow import (JobCancelled, JobControl, checkpoint, log_tone,
                                preflight_signature, progress_fraction)
import test_gui_smoke as smoke


class WorkflowLogicTests(unittest.TestCase):
    def test_cli_init_runs_each_canonical_pass_once(self):
        from contextlib import ExitStack
        from mwmanager_upstream import compose, use_manager_dir
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = root / "game" / "Data Files"
            data.mkdir(parents=True)
            core = ["Morrowind.esm", "Tribunal.esm", "Bloodmoon.esm"]
            for name in [*core, "AreaEffectArrows.esp", "XE Sky Variations.esp"]:
                (data / name).touch()
            with use_manager_dir(str(root / "manager")), ExitStack() as mocks:
                scanner = compose()
                order = Path(scanner.LOAD_ORDER_PATH)
                order.parent.mkdir(parents=True, exist_ok=True)
                order.write_text("\n".join([*core, scanner.PATCH_NAME, scanner.PLACE_PATCH_NAME]),
                                 encoding="utf-8")
                for name, result in (("_install_ledger", True), ("initialize_manager", (0, core)),
                                     ("install_mwse_lua_guards", 0), ("lint_installed_core_mwse", None),
                                     ("post_init_data_files_maintenance", 0), ("refresh_init_catalog", 0),
                                     ("write_load_order", None)):
                    mocks.enter_context(mock.patch.object(scanner, name, return_value=result))
                mocks.enter_context(mock.patch("core_addons.configured_master_names", return_value=[]))
                mocks.enter_context(mock.patch("core_addons.scan_downloads", return_value={}))
                passes = []
                mocks.enter_context(mock.patch.object(
                    scanner, "run_full", side_effect=lambda args: passes.append(list(args.plugins)) or 0))
                self.assertEqual(scanner.main([str(data), "--init", "--no-vortex", "--downloads-dir", tmp]), 0)
            self.assertEqual(passes, [core, core + ["AreaEffectArrows.esp"],
                                     core + ["AreaEffectArrows.esp", "XE Sky Variations.esp"]])

    def test_full_builds_the_esm_patch_before_checking_the_unmerged_order(self):
        from mwmanager_upstream import compose, use_manager_dir
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = root / "game" / "Data Files"
            data.mkdir(parents=True)
            with use_manager_dir(str(root / "manager")):
                scanner = compose()
                args = types.SimpleNamespace(data_dir=str(data), init=True, init_scope=True,
                                             dry_run=False, yes=True, plugins=["Morrowind.esm"],
                                             encoding="cp1252", fix_log="fix.log", ini=None, vortex_dir=None,
                                             fresh_answers=True, add_all_esp=False, no_redundant=True, play=False)

                def step(argv):
                    if "--fix" in argv:
                        self.assertFalse(scanner.defer_generated_fixes(types.SimpleNamespace(fix=True)))
                        (data / scanner.PATCH_NAME).touch()
                    return 0

                def check(_args, _game, stage, *, allow_fixable):
                    self.assertTrue((data / scanner.PATCH_NAME).exists(), stage)
                    return 0

                with mock.patch.object(scanner, "main", side_effect=step), \
                        mock.patch.object(scanner, "full_check", side_effect=check), \
                        mock.patch.object(scanner, "full_reset", return_value=0), \
                        mock.patch.object(scanner, "full_missing_masters", return_value=[]), \
                        mock.patch.object(scanner, "write_load_order"), \
                        mock.patch.object(scanner, "pending_cell_conflicts", return_value=[]):
                    self.assertEqual(scanner.run_full(args), 0)
                self.assertFalse(scanner.FULL_FINAL_PASS)

    def test_cli_init_requires_a_rollback_baseline_before_starting(self):
        from mwmanager_upstream import compose, use_manager_dir
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = root / "game" / "Data Files"
            data.mkdir(parents=True)
            with use_manager_dir(str(root / "manager")):
                scanner = compose()
                with mock.patch.object(scanner, "initialize_manager") as init:
                    self.assertEqual(scanner.main([str(data), "--init", "--no-vortex"]), 2)
                init.assert_not_called()

    def test_integrity_report_scans_in_background_and_discards_an_old_games_result(self):
        import mwmanager_gui as gui
        owner = types.SimpleNamespace(settings={"game_dir": "old"}, status=mock.Mock(),
                                      _show_tool_report=mock.Mock())
        owner._scan_for_report = types.MethodType(gui.ManagerGUI._scan_for_report, owner)
        with mock.patch.object(gui, "run_in_background") as background, \
                mock.patch("mwmanager_integrity.inspect") as inspect, \
                mock.patch("mwmanager_integrity.render", return_value=["report"]):
            gui.ManagerGUI.show_integrity_report(owner)
            inspect.assert_not_called()
            _, work, finished = background.call_args.args
            self.assertEqual(work(), ["report"])
            inspect.assert_called_once_with(gui.APP_DIR, Path("old") / "Data Files", include_untracked=False)
            owner.settings["game_dir"] = "new"
            finished(["report"], None)
        owner._show_tool_report.assert_not_called()
        self.assertFalse(owner._report_scan_running)

    def test_bsa_build_reports_file_progress_and_packer_wait(self):
        from major_master_deploy import _pack_assets
        with tempfile.TemporaryDirectory() as tmp:
            package = Path(tmp) / "package"
            textures = package / "Textures"
            textures.mkdir(parents=True)
            for index in range(2001):
                (textures / f"asset-{index}.dds").write_bytes(b"x")
            messages = []

            class FakeProcess:
                stdout = iter(("Packed 500 files\n", "Starting segment 2\n"))

                def wait(self, timeout=None):
                    return 0

                def kill(self):
                    pass

            def fake_popen(*_args, **kwargs):
                (Path(kwargs["cwd"]) / "Example_assets.bsa").write_bytes(b"bsa")
                return FakeProcess()

            with mock.patch("major_master_deploy.subprocess.Popen", side_effect=fake_popen):
                packed = _pack_assets(package, "Example.esm", Path("bsapack.exe"), messages.append)

            self.assertTrue(packed[0].is_file())
            self.assertIn("Preparing BSA for Example.esm: 2,000 assets ready…", messages)
            self.assertIn("Building BSA for Example.esm from 2,001 assets; please be patient…", messages)
            self.assertIn("BSAPack: Packed 500 files", messages)
            self.assertIn("BSAPack: Starting segment 2", messages)

    def test_cancellation_is_cooperative_and_opt_in(self):
        control = JobControl()
        control.check()
        control.cancelled.set()
        with self.assertRaises(JobCancelled):
            control.check()
        checkpoint(lambda _message: None)   # old CLI/test progress functions

    def test_diagnostic_prefixes_not_filenames_set_severity(self):
        for text in ("0 errors", "Mod failed adventures.esp", "Textures/error.dds", "No errors found"):
            self.assertEqual(log_tone(text), "progress")
        self.assertEqual(log_tone("  ERROR: cannot read"), "error")
        self.assertEqual(log_tone("Warning: missing texture"), "attention")
        self.assertEqual(log_tone("Finished staging"), "complete")

    def test_counts_are_determinate_only_when_valid(self):
        self.assertEqual(progress_fraction("Staging master 2 of 3: X"), (2, 3))
        self.assertEqual(progress_fraction("1,000 of 2,000 files"), (1000, 2000))
        self.assertIsNone(progress_fraction("still working"))
        self.assertIsNone(progress_fraction("1 of 0"))
        self.assertEqual(progress_fraction("[3/12] reading Tribunal.esm"), (3, 12))
        self.assertEqual(progress_fraction("BSAPack: Processed 40 / 80 files"), (40, 80))

    def test_preflight_cache_invalidates_after_change_or_removal(self):
        with tempfile.TemporaryDirectory() as tmp:
            game = Path(tmp)
            exe = game / "Morrowind.exe"
            exe.write_bytes(b"old")
            before = preflight_signature(game)
            self.assertEqual(before, preflight_signature(game))
            exe.write_bytes(b"new executable")
            self.assertNotEqual(before, preflight_signature(game))
            exe.unlink()
            self.assertNotEqual(before, preflight_signature(game))

    def test_native_conflict_review_uses_themed_picker_not_console_input(self):
        import mwmanager_upstream
        with tempfile.TemporaryDirectory() as tmp, mwmanager_upstream.use_manager_dir(tmp) as scanner:
            args = types.SimpleNamespace(data_dir=str(Path(tmp) / "Data Files"), dry_run=True,
                                         use_answers=False, only_new=False)
            conflict = {"place": [], "refs": [], "settings": [], "doubled": False, "dups": 0}
            with mock.patch.dict(os.environ, {"MWMANAGER_CONFLICT_GUI": "1"}), \
                    mock.patch("mwmanager_workflow.conflict_answer", return_value="s") as picker, \
                    mock.patch("builtins.input", side_effect=AssertionError("No console input in GUI mode")):
                self.assertEqual(scanner.conflict_session(
                    args, [(("a.esp", "b.esp"), conflict)],
                    {"a.esp": "A.esp", "b.esp": "B.esp"}, {}, 1), 0)
            picker.assert_called_once()
            labels = picker.call_args.args[2]
            self.assertIn((scanner.CONFLICT_LATER, "s"), labels)

    def test_backend_selection_does_not_deploy_other_staged_packages(self):
        from major_master_deploy import deploy
        with tempfile.TemporaryDirectory() as tmp:
            manager = Path(tmp)
            staging, data = manager / "staging" / "major_masters", manager / "game" / "Data Files"
            data.mkdir(parents=True)
            (data.parent / "Morrowind.ini").write_text("[Game Files]\n")
            from mwmanager_journal import Journal
            Journal(manager / "journal").capture_baseline(data.parent)
            database = manager / "database"
            database.mkdir()
            original = Path(__file__).resolve().parents[1] / "database"
            for name in ("catalog.py", "schema.sql"):
                shutil.copy2(original / name, database / name)
            for name in ("Selected.esm", "Unselected.esm"):
                package = staging / Path(name).stem
                package.mkdir(parents=True)
                (package / name).write_bytes(struct.pack("<4sIII", b"TES3", 0, 0, 0))
                texture = package / "Textures" / f"{Path(name).stem}.dds"
                texture.parent.mkdir()
                texture.write_bytes(b"test asset")
            with mock.patch.object(sys, "path", list(sys.path)), mock.patch.dict(sys.modules):
                result = deploy(staging, data, manager, ["Selected.esm", "Unselected.esm"],
                                selected=["Selected.esm"])
            self.assertEqual(result["ready"], ["Selected.esm"])
            self.assertTrue((data / "Selected.esm").is_file())
            self.assertTrue((data / "Textures" / "Selected.dds").is_file())
            self.assertFalse((data / "Unselected.esm").exists())
            self.assertFalse((data / "Textures" / "Unselected.dds").exists())

    def test_a_grass_plugin_deploys_to_data_files_grass_not_the_root(self):
        from major_master_deploy import deploy
        with tempfile.TemporaryDirectory() as tmp:
            manager = Path(tmp)
            staging, data = manager / "staging" / "major_masters", manager / "game" / "Data Files"
            data.mkdir(parents=True)
            (data.parent / "Morrowind.ini").write_text("[Game Files]\n")
            from mwmanager_journal import Journal
            Journal(manager / "journal").capture_baseline(data.parent)
            database = manager / "database"
            database.mkdir()
            original = Path(__file__).resolve().parents[1] / "database"
            for name in ("catalog.py", "schema.sql"):
                shutil.copy2(original / name, database / name)
            package = staging / "TOTSP"
            (package / "Grass").mkdir(parents=True)
            (package / "TOTSP.esm").write_bytes(struct.pack("<4sIII", b"TES3", 0, 0, 0))
            (package / "Grass" / "Rem-TOTSP.esp").write_bytes(struct.pack("<4sIII", b"TES3", 0, 0, 0))
            with mock.patch.object(sys, "path", list(sys.path)), mock.patch.dict(sys.modules):
                deploy(staging, data, manager, ["TOTSP.esm"], selected=["TOTSP.esm"])
            self.assertTrue((data / "Grass" / "Rem-TOTSP.esp").is_file())   # where MGE XE reads it
            self.assertFalse((data / "Rem-TOTSP.esp").exists())              # never loaded as a game plugin


@unittest.skipUnless(smoke.TK_OK, "Tk display unavailable")
class WorkflowGuiTests(unittest.TestCase):
    setUp = smoke.GuiSmokeTests.setUp
    tearDown = smoke.GuiSmokeTests.tearDown
    pump = smoke.GuiSmokeTests.pump

    def finish_job(self):
        for _ in range(80):
            self.pump(0.04)
            if self.app._active_job is None:
                break
        self.assertIsNone(self.app._active_job)
        self.assertEqual(self.errors, [])

    def test_setup_reuses_one_window_and_keeps_output(self):
        self.app.settings["init_complete"] = 0
        done = []
        self.app._run_progress_job("Initial setup", "Sort...", lambda report: report("First step"),
                                   lambda r, e: done.append(e))
        self.finish_job()
        first = self.app._setup_view.window
        self.app._run_progress_job("Catalog", "Index...", lambda report: report("Second step"),
                                   lambda r, e: done.append(e))
        self.finish_job()
        self.assertEqual(first, self.app._setup_view.window)
        text = self.app._setup_view.log.get("1.0", "end")
        self.assertIn("First step", text)
        self.assertIn("Second step", text)
        self.assertEqual(done, [None, None])

    def test_follow_output_stays_at_bottom_until_disabled(self):
        from mwmanager_workflow import JobView
        view = JobView(self.app)
        self.app.update_idletasks()
        for index in range(200):
            view.append(f"Log item {index}")
        self.app.update_idletasks()
        view.log.yview_moveto(0.25)
        view.append("A new log item")
        self.app.update_idletasks()
        self.assertGreater(view.log.yview()[1], 0.99)
        view.follow.set(False)
        view.log.yview_moveto(0.25)
        view.append("Read without following")
        self.assertLess(view.log.yview()[1], 0.8)

    def test_hardlink_heartbeat_updates_stage_without_log_spam(self):
        from mwmanager_workflow import JobView
        view = JobView(self.app)
        view.append("MWMANAGER-STAGE: Hardlinking OAAB: 500 files scanned; 500 linked")
        self.assertIn("500 files scanned", view.stage.get())
        self.assertNotIn("Hardlinking OAAB", view.log.get("1.0", "end"))

    def test_action_line_follows_current_work(self):
        from mwmanager_workflow import JobView
        view = JobView(self.app)
        view.append("Staging master 3 of 10: OAAB_Data")
        view.append("Tidy OAAB_Data: Applying Tidy moves 2,000 of 6,578")
        self.assertIn("Staging master 3 of 10", view.stage.get())
        self.assertIn("Applying Tidy moves 2,000", view.activity.get())
        self.assertEqual((str(view.progress["mode"]), int(view.progress["value"])), ("determinate", 2000))
        for detail in ("  indented detail", "####################", "ASSET CHECK (each mod's own files)",
                       "G:\\projects\\MWManager\\outputs\\plan.txt"):
            view.append(detail)
        self.assertIn("Applying Tidy moves 2,000", view.activity.get())

    def test_tiny_counters_do_not_flip_the_bar_and_a_finished_counter_lets_it_move(self):
        from mwmanager_workflow import JobView
        view = JobView(self.app)
        view.begin("Deploy", "", None)
        for package in ("A", "B", "C"):                          # one 0-of-1 / 1-of-1 pair per package
            view.append(f"Tidy {package}: Applying Tidy moves 0 of 1")
            view.append(f"Tidy {package}: Applying Tidy moves 1 of 1")
        self.assertEqual(str(view.progress["mode"]), "indeterminate")
        view.append("Tidy D: Applying Tidy moves 6,578 of 6,578")
        self.assertEqual(str(view.progress["mode"]), "determinate")
        view.append("Hardlinking selected masters and their assets")
        self.assertEqual(str(view.progress["mode"]), "indeterminate")
        view.finish()

    def test_a_full_step_header_replaces_the_stale_title(self):
        from mwmanager_workflow import JobView
        view = JobView(self.app)
        view.append("MWMANAGER-STAGE: Sorting — indexing plugin 46/46: Wares_TR_npcs.esp")
        view.append("# --full step 6/11: clean and fix with the asset check (no Multipatch yet)")
        self.assertEqual(view.stage.get(), "--full step 6/11: clean and fix with the asset check (no Multipatch yet)")
        self.assertIn("--full step 6/11", view.log.get("1.0", "end"))

    def test_siege_set_aside_for_tr_names_tr_mainland_as_its_winner(self):
        import mwmanager_upstream
        scanner = mwmanager_upstream.compose()
        winner = scanner.WINNER_RE.search(self.g.FIREMOTH_DISABLED_REASON).group("w").strip()
        self.assertEqual(winner, "TR_Mainland.esm")      # a real plugin: Siege stays off while TR is active

    def test_cancel_waits_for_safe_boundary_and_all_actions_restore(self):
        started, release = threading.Event(), threading.Event()
        done = []
        cancelled = mock.Mock()

        def worker(report):
            started.set()
            release.wait(3)
            report.check_cancelled()
            return "should not finish"

        self.app.settings["init_complete"] = 0
        self.app._run_progress_job("Initial setup", "Working", worker, lambda r, e: done.append(r),
                                   on_cancel=cancelled)
        for _ in range(100):                         # the worker thread can start late on a loaded machine
            self.pump(0.05)
            if started.is_set():
                break
        self.assertTrue(started.is_set())
        self.assertTrue(self.app.generate_button.instate(["disabled"]))
        self.app._job_view.request_cancel()
        self.assertIsNotNone(self.app._active_job)
        release.set()
        self.finish_job()
        self.assertEqual(done, [])
        cancelled.assert_called_once_with()
        # Setup is still incomplete: mutations remain disabled, but Resume and
        # Options are available instead of stranding the entire application.
        self.assertTrue(self.app.generate_button.instate(["disabled"]))
        self.assertEqual(self.app.file_menu.entrycget(0, "state"), "normal")
        self.assertIn("safe boundary", self.app.status.get())

    def test_empty_downloads_is_not_the_working_directory(self):
        self.app.settings["archive_downloads_dir"] = ""
        with mock.patch.object(self.g.messagebox, "showwarning") as warning, \
                mock.patch.object(self.app, "open_options") as options, \
                mock.patch.object(self.app, "_run_progress_job") as job:
            self.app.stage_major_masters(force_scan=True)
        warning.assert_called_once()
        options.assert_called_once()
        job.assert_not_called()

    def test_master_suggestions_run_only_with_dev_options(self):
        downloads = Path(self.app.settings["game_dir"]).parent / "downloads"
        downloads.mkdir(exist_ok=True)
        self.app.settings["archive_downloads_dir"] = str(downloads)
        for dev, expected in ((False, 0), (True, 1)):
            self.app.settings["dev_options"] = dev
            with mock.patch.object(self.app, "_run_progress_job") as job,                     mock.patch("core_addons.scan_downloads", return_value={"archives": []}),                     mock.patch("core_addons.verify_nexus_versions", side_effect=lambda plan, **_: plan),                     mock.patch("core_addons.find_companions"),                     mock.patch("core_addons.prepare_core_master_review"),                     mock.patch("core_addons.suggest_masters", return_value=[]) as suggest:
                self.app.stage_major_masters(force_scan=True)
                job.call_args.args[2](mock.Mock())
            self.assertEqual(suggest.call_count, expected)

    def test_same_session_resume_keeps_confirmed_paths_and_checkpoints(self):
        self.app.settings.update(first_run=1, paths_confirmed=False)
        self.app._setup_start()
        self.app._setup_complete("preflight_complete")
        with mock.patch.object(self.app, "_begin_first_run") as resume, \
                mock.patch.object(self.app, "_open_detected_paths") as choose_paths:
            self.app._resume_setup()
        resume.assert_called_once()
        choose_paths.assert_not_called()
        self.assertTrue(self.app._setup_done("preflight_complete"))

    def test_failed_save_puts_turned_off_plugins_back(self):
        data = Path(self.app.settings["game_dir"]) / "Data Files"
        (data / "Extra.esp").write_bytes(b"TES3")
        self.app.active_names.discard("extra.esp")
        before = self.g.read_disabled_plugins()
        with mock.patch.object(self.g, "write_order", side_effect=OSError("disk full")), \
                mock.patch.object(self.g.messagebox, "showerror") as error:
            self.assertFalse(self.app.save())
        error.assert_called_once()
        self.assertTrue((data / "Extra.esp").is_file())
        self.assertFalse((self.g.disabled_plugins_dir() / "Extra.esp").exists())
        self.assertEqual(self.g.read_disabled_plugins(), before)

    def test_patch_generation_stops_when_load_order_save_fails(self):
        with mock.patch.object(self.app, "save", return_value=False), \
                mock.patch.object(self.app, "_run_progress_job") as job:
            self.app.generate_patches(force=True)
        job.assert_not_called()

    def test_pending_load_order_changes_must_be_saved_or_discarded_explicitly(self):
        self.app.load_order_dirty = True
        with mock.patch.object(self.g.messagebox, "askyesnocancel", return_value=True), \
                mock.patch.object(self.app, "save", return_value=False):
            self.assertFalse(self.app._resolve_pending_load_order("playing"))

        with mock.patch.object(self.g.messagebox, "askyesnocancel", return_value=False):
            self.assertTrue(self.app._resolve_pending_load_order("closing"))
        self.assertFalse(self.app.load_order_dirty)

    def test_turning_a_plugin_off_is_journaled(self):
        data = Path(self.app.settings["game_dir"]) / "Data Files"
        (data / "Extra.esp").write_bytes(b"TES3")
        self.app.active_names.discard("extra.esp")
        journal = mock.Mock()
        journal.has_baseline.return_value = True
        journal.start_run.return_value = {"run": "r1"}
        journal.move_original.side_effect = lambda game, src, dst, run, tag: os.replace(src, dst)
        with mock.patch("mwmanager_journal.Journal", return_value=journal):
            self.app.save()
        moved = [call.args[1].name for call in journal.move_original.call_args_list]
        self.assertIn("Extra.esp", moved)
        journal.finish_run.assert_called_once()
        self.assertTrue((self.g.disabled_plugins_dir() / "Extra.esp").is_file())

    def test_distant_land_notice_opens_mge_until_regeneration_is_confirmed(self):
        game = Path(self.app.settings["game_dir"])
        (game / "MGEXEgui.exe").write_bytes(b"MZ")
        status = self.g.APP_DIR / "outputs" / "distant_land_status.json"
        status.parent.mkdir(parents=True, exist_ok=True)
        status.write_text(json.dumps({"regeneration_required": True, "game_dir": str(game.resolve())}), "utf-8")
        with mock.patch("mwmanager_dialogs.askyesno", side_effect=[False, True]), \
                mock.patch.object(self.g, "_ShellProgram") as opened:
            self.app._acknowledge_distant_land()                 # not finished yet: MGE XE opens
        opened.assert_called_once_with(game / "MGEXEgui.exe")
        self.assertTrue(json.loads(status.read_text("utf-8"))["regeneration_required"])
        with mock.patch("mwmanager_dialogs.askyesno", return_value=True):
            self.app._acknowledge_distant_land()                 # finished: the notice goes
        self.assertFalse(json.loads(status.read_text("utf-8"))["regeneration_required"])

    def test_generate_patches_says_how_it_finished(self):
        summary = ["--full summary", "=" * 70,
                   "turn back on what earlier runs turned off                      ok                    0s",
                   "clean and fix with the asset check (no Multipatch yet)         issues reported     235s",
                   "Active plugins now: 26", "--full finished with no errors."]
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "report.txt"
            report.write_text("report", encoding="utf-8")
            with mock.patch("mwmanager_dialogs.askyesno", return_value=True) as ask, \
                    mock.patch.object(self.app, "_show_report") as shown:
                self.app._report_generation({"summary": summary}, report)
            text = ask.call_args.args[1]
            self.assertIn("Finished with no errors. Active plugins now: 26.", text)
            self.assertIn("• clean and fix with the asset check (no Multipatch yet)", text)
            self.assertNotIn("turn back on", text)
            shown.assert_called_once_with("MWManager report", report)
            with mock.patch("mwmanager_dialogs.showinfo") as info:          # nothing to look at: just the result
                self.app._report_generation({"summary": ["Found 0 ERROR, 2 WARN, 0 INFO."]}, report)
            self.assertEqual(info.call_args.args[1], "Finished with no errors.")

    def test_edited_master_files_are_deleted_only_on_yes(self):
        jobs = []
        self.app._run_progress_job = lambda title, initial, worker, complete: jobs.append(complete)
        self.app.remove_master_button = mock.Mock()
        self.app._remove_masters_job(Path("staging"), Path("data"))
        result = {"masters": ["A.esm"], "removed": 5, "restored": 0, "registrations": 0,
                  "pending": 1, "edited": ["data/Textures/a.dds"]}
        with mock.patch("mwmanager_dialogs.askyesno", side_effect=[True, True]) as ask, \
                mock.patch("major_master_deploy.save_altered", return_value=Path("saved")) as save, \
                mock.patch.object(self.app, "refresh"), \
                mock.patch.object(self.app, "_remove_masters_job") as again:
            jobs[0](result, None)
        self.assertEqual(ask.call_args_list[0].args[0], "Save Altered Files?")
        self.assertIn("no longer match the originals", ask.call_args_list[0].args[1])
        save.assert_called_once()
        again.assert_called_once_with(Path("staging"), Path("data"), remove_edited=True)

    def stage(self):
        self.app.major_masters = ["Selected.esm", "Unselected.esm"]
        self.app.selected_major_masters = {"selected.esm"}
        staging = self.g.APP_DIR / "staging" / "major_masters"
        paths = {}
        for name in self.app.major_masters:
            package = staging / Path(name).stem
            package.mkdir(parents=True)
            plugin = package / name
            plugin.write_bytes(b"TES3")
            paths[name.casefold()] = plugin
        self.app._set_master_stage_ready(self.app.major_masters, True)
        return paths

    def test_deploy_cancel_precedes_preflight(self):
        paths = self.stage()
        package = paths["selected.esm"].parent
        (package / "Chosen.esp").touch()
        (package / "Off").mkdir()
        (package / "Off" / "Unchosen.esp").touch()
        with mock.patch.object(self.g.messagebox, "confirm_deployment", return_value=False) as confirm, \
                mock.patch.object(self.app, "_run_progress_job") as job:
            self.app.deploy_major_masters()
        job.assert_not_called()
        manifest = confirm.call_args.args[1]
        self.assertIn("Selected.esm", manifest)
        self.assertIn("Chosen.esp", manifest)
        self.assertNotIn("Unselected.esm", manifest)
        self.assertNotIn("Unchosen.esp", manifest)

    def master_widgets(self):
        def descendants(widget):
            for child in widget.winfo_children():
                yield child
                yield from descendants(child)
        return list(descendants(self.app._major_master_dialog))

    def test_the_gold_button_says_done_until_the_master_order_changes(self):
        """After a deployment the window came back with "Save master order" as the only way on, so nothing looked
        finished; it reads Save only when there is something to save."""
        self.stage()
        self.app.open_major_masters()
        widgets = self.master_widgets()
        gold = next(w for w in widgets if isinstance(w, self.g.ttk.Button)
                    and str(w.cget("style")) == "MasterSave.TButton")
        self.assertEqual(gold.cget("text"), "Done")
        tree = next(w for w in widgets if isinstance(w, self.g.ttk.Treeview))
        for _ in range(200):
            self.app.update()
            if not tree.exists("__scanning__"):
                break
            time.sleep(0.01)
        self.assertFalse(tree.exists("__scanning__"))
        tree.selection_set(tree.get_children()[0])
        self.app.update()
        with mock.patch.object(self.g.messagebox, "askyesno", return_value=True),                 mock.patch.object(self.g.messagebox, "showwarning"):          # the first move asks to confirm
            next(w for w in widgets if isinstance(w, self.g.ttk.Button) and w.cget("text") == "Move down").invoke()
        self.assertEqual(gold.cget("text"), "Save master order")

    def test_a_finished_deployment_closes_the_masters_window(self):
        """Its summary opened behind the Major Masters window, which stayed open."""
        self.stage()
        self.app._preflight_signature = preflight_signature(self.app.settings["game_dir"])
        self.app.open_major_masters()
        jobs = []
        self.app._run_progress_job = lambda title, initial, worker, complete: jobs.append(complete)
        with mock.patch.object(self.g.messagebox, "confirm_deployment", return_value=True):
            self.app.deploy_major_masters()
        result = {"ready": ["Selected.esm"], "backed_up": [], "skipped_identical": [], "archives": [],
                  "conflicts": [], "linked": ["Selected.esm"]}
        with mock.patch.object(self.app, "save"), mock.patch.object(self.app, "refresh"), \
                mock.patch.object(self.g, "write_gui_state"), mock.patch("mwmanager_dialogs.showinfo"), \
                mock.patch.object(self.g.messagebox, "showinfo") as summary, \
                mock.patch("mwmanager_dialogs.askyesno", return_value=False), \
                mock.patch.object(self.app, "_resolve_waiting_options"):
            jobs[0](result, None)
        self.assertTrue(summary.called)
        self.assertIsNone(getattr(self.app, "_major_master_dialog", None))

    def test_deploy_passes_only_selected_masters(self):
        self.stage()
        self.app._preflight_signature = preflight_signature(self.app.settings["game_dir"])
        jobs = []
        self.app._run_progress_job = lambda title, initial, worker, complete: jobs.append((title, worker))
        with mock.patch.object(self.g.messagebox, "confirm_deployment", return_value=True), \
                mock.patch("plugin_install.check_deploy_path_lengths"), \
                mock.patch("major_master_deploy.deploy", return_value={}) as deploy:
            self.app.deploy_major_masters()
            self.assertEqual(jobs[0][0], "Deploy Major Masters")
            jobs[0][1](lambda _line: None)
        self.assertEqual(deploy.call_args.kwargs["selected"], ["Selected.esm"])
        self.assertEqual(deploy.call_args.args[3], ["Selected.esm", "Unselected.esm"])

    def test_every_archive_is_asked_its_options_before_any_is_staged(self):
        """Staging a voice add-on after its options kept the next archive's options waiting for minutes: the batch
        now asks every archive first, then stages them all with the saved answers (no window)."""
        self.app._preflight_signature = preflight_signature(self.app.settings["game_dir"])
        jobs = []
        self.app._run_progress_job = lambda title, initial, worker, complete, **_kw: jobs.append(worker)
        downloads = Path(self.tmp.name) / "downloads"
        downloads.mkdir(exist_ok=True)
        items = []
        for name in ("A.7z", "B.7z", "A-123-1-1.7z"):        # the third has the first one's mod name
            (downloads / name).write_bytes(b"7z")
            items.append({"archive": str(downloads / name), "plugins": [name[0] + ".esp"]})
        calls, names = [], []

        class Stop(Exception):
            pass

        def tidy(*args, **kwargs):
            env = kwargs.get("env") or {}
            calls.append((Path(env["MWMANAGER_SOURCE_ARCHIVE"]).name, "ask" if kwargs.get("ask_only") else
                          "stage" if env.get("MWMANAGER_REUSE_FOMOD") == "1" else "?"))
            names.append((env.get("MWMANAGER_PLUGIN_NAME"), kwargs.get("only")))
            if not kwargs.get("ask_only"):
                raise Stop
            return 1

        unpacked = {}

        def extract(item, destination, _manager):
            import threading
            unpacked[Path(item["archive"]).name] = threading.current_thread().name
            destination.mkdir(parents=True)
            return destination
        with mock.patch("plugin_install.extract_archive", side_effect=extract), \
                mock.patch.object(self.g, "run_tidy_steps", side_effect=tidy), \
                mock.patch.object(self.g, "plan_needed_archives", return_value=[]):
            self.app._install_plugin_archives(items)
            with self.assertRaises(Stop):
                jobs[0](lambda _line: None)
        self.assertEqual(calls, [("A.7z", "ask"), ("B.7z", "ask"), ("A-123-1-1.7z", "ask"), ("A.7z", "stage")])
        # tidy gets the short name; the staging folder is "<short name>-<Nexus id>", not the download name
        self.assertEqual(names, [("A", "A"), ("B", "B"), ("A", "A-123"), ("A", "A")])
        # B unpacked in the background while A's options were asked, and was used without a question
        self.assertEqual(unpacked["B.7z"], "MWManager unpack ahead")

    def test_option_review_and_extraction_stop_at_fifteen_before_tidy(self):
        self.app._preflight_signature = preflight_signature(self.app.settings["game_dir"])
        jobs = []
        self.app._run_progress_job = lambda title, initial, worker, complete, **_kw: jobs.append(worker)
        downloads = Path(self.tmp.name) / "downloads"
        downloads.mkdir(exist_ok=True)
        items = [{"archive": str(downloads / f"Package{index:02d}.zip"), "plugins": []}
                 for index in range(1, 17)]
        for item in items:
            Path(item["archive"]).write_bytes(b"archive")
        first_batch = [f"Package{index:02d}" for index in range(1, 16)]
        extracted, asked = [], []

        class StopAtTidy(Exception):
            pass

        def extract(item, destination, _manager):
            extracted.append(Path(item["archive"]).stem)
            destination.mkdir(parents=True)
            return destination

        def tidy(*args, **kw):
            self.assertEqual(kw["env"]["MWMANAGER_TIDY_BATCH"].split(os.pathsep), first_batch)
            if not kw.get("ask_only"):
                raise StopAtTidy
            asked.append(kw["only"])

        with mock.patch("plugin_install.extract_archive", side_effect=extract), \
                mock.patch.object(self.g, "run_tidy_steps", side_effect=tidy), \
                mock.patch.object(self.g, "plan_needed_archives", return_value=[]):
            self.app._install_plugin_archives(items)
            with self.assertRaises(StopAtTidy):
                jobs[0](lambda _line: None)
        self.assertEqual(asked, first_batch)
        self.assertCountEqual(extracted, first_batch)

    def test_plugin_deploy_extracts_separately_when_archive_stage_names_collide(self):
        from hashlib import sha256

        self.app._preflight_signature = preflight_signature(self.app.settings["game_dir"])
        jobs = []
        self.app._run_progress_job = lambda title, initial, worker, complete, **_kw: jobs.append(worker)
        older = self.g.APP_DIR / "Mod-12345-1-0.zip"
        newer = self.g.APP_DIR / "Mod 1.4-12345-1-4.zip"
        older.write_bytes(b"old archive")
        newer.write_bytes(b"new archive")
        stage = self.g.APP_DIR / "staging" / "plugins" / "Mod-12345"
        stage.mkdir(parents=True)
        marker = stage / ".mwmanager-stage.json"
        marker.write_text(json.dumps({"archive_path": str(older)}), encoding="utf8")
        payload = stage / "Mod 1.0.esp"
        payload.write_bytes(b"old plugin")

        class StopAtExtraction(Exception):
            pass

        choice = {"archive": str(newer), "plugins": ["Mod 1.4.esp"]}
        with mock.patch.object(self.g, "staging_folder_name", return_value=stage.name), \
                mock.patch("plugin_install.extract_archive", side_effect=StopAtExtraction) as extract, \
                mock.patch.object(self.g, "plan_needed_archives", return_value=[]):
            self.app._install_plugin_archives([choice])
            with self.assertRaises(StopAtExtraction):
                jobs[0](lambda _line: None)
        digest = sha256(str(newer.resolve()).casefold().encode("utf8")).hexdigest()[:12]
        extract.assert_called_once_with(choice, stage.with_name(f"Mod-12345 [{digest}]"), self.g.APP_DIR)
        self.assertEqual(payload.read_bytes(), b"old plugin")
        self.assertEqual(json.loads(marker.read_text(encoding="utf8"))["archive_path"], str(older))

    def test_plugin_deploy_reuses_this_sessions_preflight(self):
        """Deploying queued plugins right after the major masters ran the whole preflight (hashing every master
        and BSA) again, though nothing it checks had changed."""
        self.app._preflight_signature = preflight_signature(self.app.settings["game_dir"])
        jobs = []
        self.app._run_progress_job = lambda title, initial, worker, complete, **_kw: jobs.append(worker)
        self.app._install_plugin_archives([])
        lines = []
        with mock.patch("preinstall.run_preinstall") as preflight:
            try:
                jobs[0](lines.append)
            except Exception:
                pass                            # only whether the preflight ran matters here
        preflight.assert_not_called()
        self.assertTrue(any("Reusing this session's successful preflight" in line for line in lines))

    def test_declining_a_short_final_batch_leaves_its_plugins_staged(self):
        self.app._preflight_signature = preflight_signature(self.app.settings["game_dir"])
        jobs = []
        self.app._run_progress_job = lambda title, initial, worker, complete, **_kw: jobs.append(worker)
        stage = self.g.APP_DIR / "staging" / "plugins" / "Final"
        stage.mkdir(parents=True)
        (stage / "Final.esp").write_bytes(b"TES3")
        (stage / "Compatibility.esp").write_bytes(b"TES3")
        (stage / "Off").mkdir()
        (stage / "Off" / "Unchosen.esp").touch()
        progress = mock.Mock()
        progress.ask_yes_no.return_value = False
        self.app._install_plugin_archives([{"archive": "Final.zip", "staging_package": str(stage),
                                            "plugins": ["Final.esp"]}], accept_staged=True)
        with mock.patch.object(self.g.os, "startfile", create=True), \
                mock.patch.object(self.g, "plan_needed_archives", return_value=[]), \
                mock.patch("plugin_install.deploy_package") as deploy:
            result = jobs[0](progress)
        self.assertTrue(result["stopped"])
        self.assertEqual(progress.ask_yes_no.call_args.args[0], "Review staged mods before deployment")
        self.assertTrue(progress.ask_yes_no.call_args.kwargs["deployment"])
        manifest = progress.ask_yes_no.call_args.args[1]
        self.assertIn("Final.esp", manifest)
        self.assertIn("Compatibility.esp", manifest)
        self.assertNotIn("Unchosen.esp", manifest)
        deploy.assert_not_called()
        self.assertTrue((stage / "Final.esp").is_file())

    def test_asset_only_batch_commits_without_running_global_checks_when_deferred(self):
        from mwmanager_journal import Journal
        import plugin_install

        Journal(self.g.APP_DIR / "journal").capture_baseline(self.app.settings["game_dir"])
        self.app._preflight_signature = preflight_signature(self.app.settings["game_dir"])
        jobs = []
        self.app._run_progress_job = lambda _title, _initial, worker, complete, **_kw: jobs.append(worker)
        items = []
        for name in ("first", "second"):
            stage = self.g.APP_DIR / "staging" / "plugins" / name
            (stage / "Textures").mkdir(parents=True)
            (stage / "Textures" / f"{name}.dds").write_bytes(b"texture")
            items.append({"archive": f"{name}.zip", "staging_package": str(stage), "plugins": []})
        self.app._install_plugin_archives(items, accept_staged=True, defer_asset_only_checks=True)

        progress = mock.Mock()
        progress.ask_yes_no.return_value = True
        with mock.patch.object(self.g.os, "startfile", create=True), \
                mock.patch.object(self.g, "plan_needed_archives", return_value=[]), \
                mock.patch("plugin_install.index_deployment"), \
                mock.patch.object(plugin_install, "_write_deployment_state",
                                  wraps=plugin_install._write_deployment_state) as save, \
                mock.patch.object(self.g, "_popen") as checks:
            jobs[0](progress)

        checks.assert_not_called()
        save.assert_called_once()
        deployments = plugin_install.list_deployments(self.g.APP_DIR)
        self.assertEqual({Path(record["archive"]).name for record in deployments}, {"first.zip", "second.zip"})
        data = Path(self.app.settings["game_dir"]) / "Data Files"
        for name in ("first", "second"):
            self.assertEqual((data / "Textures" / f"{name}.dds").read_bytes(), b"texture")
        self.assertFalse((self.g.APP_DIR / "transactions" / "plugin-deploy" / "state.json").exists())

    def test_automated_archive_queue_runs_full_only_after_all_batches_are_active(self):
        from mwdialog_loadorder import ini_game_files
        from mwmanager_journal import Journal

        game = Path(self.app.settings["game_dir"])
        (game / "Morrowind.ini").write_bytes(b"[Game Files]\nGameFile0=Morrowind.esm\n")
        Journal(self.g.APP_DIR / "journal").capture_baseline(game)
        self.app._preflight_signature = preflight_signature(game)
        jobs = []
        self.app._run_progress_job = lambda _title, _initial, worker, _complete, **_kw: jobs.append(worker)
        staged = self.g.APP_DIR / "staging" / "plugins"
        names = [f"Queued{number:02d}.esp" for number in range(16)]
        items = []
        for name in names:
            stage = staged / Path(name).stem
            stage.mkdir(parents=True)
            (stage / name).write_bytes(b"TES3")
            items.append({"archive": f"{stage.name}.zip", "staging_package": str(stage), "plugins": [name]})
        progress = mock.Mock()
        progress.ask_yes_no.return_value = True

        def check(*_args, **_kwargs):
            self.assertTrue(set(names).issubset(ini_game_files(game / "Morrowind.ini")))
            return types.SimpleNamespace(stdout=[], wait=lambda: 0)

        with mock.patch.object(self.g.os, "startfile", create=True), \
                mock.patch("plugin_install.index_deployment"), \
                mock.patch.object(self.g, "_popen", side_effect=check) as checks:
            self.app._install_plugin_archives(items, accept_staged=True, automatic=True, defer_pathgrids=True)
            result = jobs[0](progress)

        self.assertEqual(result["processed"], 16)
        self.assertEqual(progress.ask_yes_no.call_count, 2)
        self.assertEqual([call.args[0][4:] for call in checks.call_args_list],
                         [["--sort", "--full", "--yes"], ["--cell-conflicts", "--no-interactive"]])

    def test_prepared_stage_signature_tracks_payload_archive_and_settings(self):
        from plugin_install import prepared_stage_signature

        root = self.g.APP_DIR
        archive = root / "mod.zip"
        archive.write_bytes(b"download")
        package = root / "package"
        package.mkdir()
        plugin = package / "Mod.esp"
        plugin.write_bytes(b"prepared")
        signature = prepared_stage_signature(package, archive, {"bsa": False})
        (package / "Off").mkdir()
        (package / "Off" / "replacement.dds").write_bytes(b"backup")
        self.assertEqual(signature, prepared_stage_signature(package, archive, {"bsa": False}))
        self.assertNotEqual(signature, prepared_stage_signature(package, archive, {"bsa": True}))
        changed_archive = root / "another.zip"
        changed_archive.write_bytes(archive.read_bytes())
        self.assertNotEqual(signature, prepared_stage_signature(package, changed_archive, {"bsa": False}))
        plugin.write_bytes(b"changed payload")
        self.assertNotEqual(signature, prepared_stage_signature(package, archive, {"bsa": False}))

    def test_automatic_queue_retries_prepared_dependency_after_later_batch(self):
        from mwdialog_loadorder import ini_game_files
        from mwmanager_journal import Journal

        game = Path(self.app.settings["game_dir"])
        (game / "Morrowind.ini").write_bytes(b"[Game Files]\nGameFile0=Morrowind.esm\n")
        Journal(self.g.APP_DIR / "journal").capture_baseline(game)
        self.app._preflight_signature = preflight_signature(game)
        jobs = []
        self.app._run_progress_job = lambda _title, _initial, worker, _complete, **_kw: jobs.append(worker)
        names = ["Patch.esp", "Unusable.esp"] + [f"Queued{n:02}.esp" for n in range(13)] + ["Provider.esm"]
        entries = []
        for name in names:
            stage = self.g.APP_DIR / "staging" / "plugins" / Path(name).stem
            stage.mkdir(parents=True)
            (stage / name).write_bytes(b"TES3")
            entries.append({"archive": f"{stage.name}.zip", "staging_package": str(stage), "plugins": [name]})
        progress = mock.Mock()
        progress.ask_yes_no.return_value = True
        requirements = {"Patch.esp": ["provider.esm"], "Unusable.esp": ["absent.esm"]}
        with mock.patch.object(self.g.os, "startfile", create=True), \
                mock.patch("major_master_deploy.esm_master_names",
                           side_effect=lambda path: requirements.get(path.name, [])), \
                mock.patch("plugin_install.index_deployment"), \
                mock.patch.object(self.g, "_popen", return_value=types.SimpleNamespace(stdout=[], wait=lambda: 0)):
            self.app._install_plugin_archives(entries, accept_staged=True, automatic=True)
            result = jobs[0](progress)
        self.assertEqual(result["committed"], 15)
        self.assertEqual(result["held"], ["Unusable: Missing required master(s): absent.esm"])
        self.assertIn("Patch.esp", ini_game_files(game / "Morrowind.ini"))
        self.assertNotIn("Unusable.esp", ini_game_files(game / "Morrowind.ini"))

    def test_deployment_activates_staged_plugins_before_checks_and_rolls_back_if_ini_write_fails(self):
        from mwdialog_loadorder import ini_game_files

        game = Path(self.app.settings["game_dir"])
        data = game / "Data Files"
        ini = game / "Morrowind.ini"
        initial = b"[Game Files]\nGameFile0=Morrowind.esm\nGameFile1=A Mod.esp\n"
        ini.write_bytes(initial)
        from mwmanager_journal import Journal
        Journal(self.g.APP_DIR / "journal").capture_baseline(game)
        self.g.write_order(["Morrowind.esm", "A Mod.esp"])
        original_order = self.g.SORT_FILE.read_bytes()
        self.app._preflight_signature = preflight_signature(self.app.settings["game_dir"])
        stage = self.g.APP_DIR / "staging" / "plugins" / "Ready"
        (stage / "OFF").mkdir(parents=True)
        for path in (stage / "Chosen.esp", stage / "OFF" / "New Mod.esp"):
            path.write_bytes(b"TES3")
        item = {"archive": str(game / "Ready.zip"), "staging_package": str(stage),
                "plugins": ["New Mod.esp"], "selected_plugins": ["New Mod.esp"]}
        self.g._write_ready_plugin_stages([item])
        jobs = []
        self.app._run_progress_job = lambda title, initial, worker, complete, **_kw: jobs.append((worker, complete))
        self.app._install_plugin_archives([dict(item)])

        def check(*args, **kwargs):
            expected = ["Morrowind.esm", "A Mod.esp", "Chosen.esp"]
            self.assertEqual(self.g.read_order(), expected)
            self.assertEqual(ini_game_files(ini), expected)
            return types.SimpleNamespace(stdout=[], wait=lambda: 0)

        progress = mock.Mock()
        progress.ask_yes_no.return_value = True
        worker, complete = jobs[0]
        with mock.patch.object(self.g.os, "startfile", create=True), \
                mock.patch.object(self.g, "plan_needed_archives", return_value=[]), \
                mock.patch("plugin_install.index_deployment"), \
                mock.patch.object(self.g, "_popen", side_effect=check) as checks:
            with mock.patch("mwdialog_loadorder.write_ini_game_files", side_effect=OSError("INI locked")):
                with self.assertRaisesRegex(OSError, "INI locked"):
                    worker(progress)
            checks.assert_not_called()
            self.assertEqual(ini.read_bytes(), initial)
            self.assertEqual(self.g.SORT_FILE.read_bytes(), original_order)
            self.assertFalse((data / "Chosen.esp").exists())
            self.assertTrue(self.g._read_ready_plugin_stages())

            # Retry the completed stage with a conflict to review after all deployment is done.
            report = self.g.APP_DIR / "outputs" / "mwmanager_new_conflicts.txt"
            report.parent.mkdir(parents=True, exist_ok=True)
            report.write_text("A Mod.esp|Chosen.esp", encoding="utf-8")
            self.app._install_plugin_archives([dict(item)], review_cell_conflicts=False, defer_pathgrids=True,
                                              defer_asset_only_checks=True)
            worker, complete = jobs[1]
            result = worker(progress)
            flags = [call.args[0][4:] for call in checks.call_args_list]
            self.assertEqual(flags, [["--sort", "--all", "--yes", "--defer-pathgrids"],
                                     ["--cell-conflicts", "--no-interactive"]])

        with mock.patch.object(self.g.messagebox, "showinfo"), \
                mock.patch.object(self.g.messagebox, "showwarning"):
            complete(result, None)
        self.assertTrue((data / "Chosen.esp").is_file())
        self.assertIn("chosen.esp", self.app.active_names)
        self.assertNotIn("new mod.esp", self.app.active_names)

    def test_major_master_check_uses_only_plugins_selected_by_the_installer(self):
        self.app.major_masters = ["Missing.esm"]
        Path(self.app.settings["archive_downloads_dir"]).mkdir()
        from plugin_install import deduplicate_and_order
        items = deduplicate_and_order([
            {"archive": "Installer.zip", "plugins": ["Optional.esp"], "rank": (0,),
             "plugin_masters": {"Optional.esp": ["Missing.esm"]}, "has_fomod": True},
            {"archive": "Plain.zip", "plugins": ["Plain.esp"], "rank": (1,),
             "plugin_masters": {"Plain.esp": ["Missing.esm"]}},
        ], set(), self.g.APP_DIR)
        with mock.patch.object(self.g.messagebox, "askyesnocancel", return_value=True), \
                mock.patch.object(self.app, "_run_progress_job",
                                  side_effect=lambda _title, _initial, _worker, complete: complete(items, None)), \
                mock.patch.object(self.app, "_show_plugin_archive_picker") as picker:
            self.app.install_plugins()
        installer, plain = picker.call_args.args[0]
        self.assertFalse(installer.get("blocked", False))
        self.assertIn("checked after options", installer["problem"])
        self.assertTrue(plain["blocked"])
        self.assertIn("Missing.esm", plain["problem"])

        self.app._preflight_signature = preflight_signature(self.app.settings["game_dir"])
        stage = self.g.APP_DIR / "staging" / "plugins" / "Installer"
        (stage / "Extras").mkdir(parents=True)
        (stage / "Base.esp").write_bytes(b"TES3")
        master = b"Missing.esm\0"
        body = b"MAST" + struct.pack("<I", len(master)) + master
        optional = stage / "Extras" / "Optional.esp"
        optional.write_bytes(b"TES3" + struct.pack("<III", len(body), 0, 0) + body)
        item = {"archive": "Installer.zip", "staging_package": str(stage), "plugins": ["Base.esp", "Optional.esp"]}
        jobs = []
        self.app._run_progress_job = lambda title, initial, worker, complete, **_kw: jobs.append(worker)
        self.app._install_plugin_archives([item], accept_staged=True)
        progress = mock.Mock()
        progress.ask_yes_no.return_value = False

        with mock.patch.object(self.g.os, "startfile", create=True), \
                mock.patch.object(self.g, "plan_needed_archives", return_value=[]), \
                mock.patch("plugin_install.deploy_package") as deploy:
            self.assertTrue(jobs[0](progress)["stopped"])
            self.assertNotIn("Optional.esp", progress.ask_yes_no.call_args.args[1])
            progress.reset_mock()
            optional.rename(stage / optional.name)
            with self.assertRaisesRegex(ValueError, "must be deployed first: missing.esm"):
                jobs[0](progress)
            progress.ask_yes_no.assert_not_called()
            deploy.assert_not_called()

    def test_plugins_deployed_with_a_master_stay_active(self):
        self.stage()
        self.app._preflight_signature = preflight_signature(self.app.settings["game_dir"])
        jobs = []
        self.app._run_progress_job = lambda title, initial, worker, complete: jobs.append(complete)
        with mock.patch.object(self.g.messagebox, "confirm_deployment", return_value=True):
            self.app.deploy_major_masters()
        result = {"ready": ["Selected.esm"], "backed_up": [], "skipped_identical": [], "archives": [],
                  "conflicts": [], "linked":["Selected.esm", "Companion.esp", "Textures\\x.dds",
                                                         "Extras\\Optional.esp"]}
        with mock.patch.object(self.app, "save") as save, mock.patch.object(self.app, "refresh"), \
                mock.patch.object(self.g, "write_gui_state"), mock.patch("mwmanager_dialogs.showinfo"), \
                mock.patch.object(self.g.messagebox, "showinfo"), \
                mock.patch("mwmanager_dialogs.askyesno", return_value=True) as ask, \
                mock.patch.object(self.app, "generate_patches") as full:
            jobs[0](result, None)
        self.assertIn("--full", ask.call_args.args[1])
        full.assert_called_once_with(mode="full", force=True)
        save.assert_called_once()
        self.assertIn("companion.esp", self.app.active_names)
        self.assertIn("Companion.esp", self.app.order)
        self.assertNotIn("optional.esp", self.app.active_names)       # only Data Files' root is deployed as a plugin

    def test_master_conflicts_ask_before_any_review_window(self):
        conflicts = [("CELL", "Vivec", [], []), ("NPC_", "fargoth", [], []), ("GMST", "x", [], [])]
        with mock.patch("mwmanager_dialogs.askyesno", return_value=False) as ask, \
                mock.patch.object(self.g.tk, "Toplevel") as window:
            self.app._resolve_major_master_conflicts(conflicts)
        text = ask.call_args.args[1]
        self.assertEqual(ask.call_args.kwargs["default"], "no")     # accepting the load order is recommended
        self.assertIn("3 conflicts", text)
        self.assertIn("Extreme: 1", text)
        window.assert_not_called()

    def test_status_window_lines_are_kept_in_a_file(self):
        from mwmanager_workflow import JobView
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "status.log"
            log.write_text("last session\n", encoding="utf-8")
            Path(tmp, "status.prev.log").write_text("older session\n", encoding="utf-8")
            view = JobView.__new__(JobView)
            view.status_log = log
            view._record("Staging master 1 of 2: A.esm")
            view._record("could not move x: [WinError 3]")
            self.assertEqual(log.read_text(encoding="utf-8").splitlines(),
                             ["Staging master 1 of 2: A.esm", "could not move x: [WinError 3]"])
            self.assertEqual(Path(tmp, "status.prev.log").read_text(encoding="utf-8"), "last session\n")

    def test_incomplete_stage_never_deploys(self):
        self.stage()
        self.app._set_master_stage_ready(["Selected.esm"], False)
        with mock.patch.object(self.g.messagebox, "showwarning") as warning, \
                mock.patch.object(self.app, "_run_progress_job") as job:
            self.app.deploy_major_masters()
        warning.assert_called_once()
        job.assert_not_called()

    def test_long_prompts_are_scrollable_and_buttons_reachable(self):
        import mwmanager_dialogs as prompts
        found = []

        def close():
            for window in self.app.winfo_children():
                if isinstance(window, smoke.tk.Toplevel):
                    def visit(parent):
                        for widget in parent.winfo_children():
                            found.append(widget)
                            visit(widget)
                    visit(window)
                    window.destroy()
        self.app.after(100, close)
        prompts.showwarning("Many blockers", "A detailed diagnostic.\n" * 100, parent=self.app)
        self.assertTrue(any(isinstance(w, smoke.tk.Text) for w in found))
