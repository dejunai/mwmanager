"""MWManager's side of the Conflict Tools v0.98.1-beta sync (c0a2731): the suite's root files, the new data file the
rollback explains, where the new state files go, the new switches, saves fitted to the load order the game uses,
the NPC link order rules, and Play telling the player why it did not start."""
import contextlib
import io
import os
import struct
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import mwmanager_upstream  # noqa: E402

SUITE_ROOT = ROOT / "tools" / "steam-upstream" / "lua tools" / "MWSE" / "mods" / "mwsuite"


def _sub(tag, data):
    return tag + struct.pack("<I", len(data)) + data


def _record(tag, body):
    return tag + struct.pack("<I", len(body)) + b"\0" * 8 + body


def make_plugin(path, masters=("Morrowind.esm",), records=()):
    """records: (tag, [(subtag, text), ...]); the first sub is the record's NAME."""
    header = _sub(b"HEDR", struct.pack("<fI", 1.3, 0) + b"\0" * 288 + struct.pack("<I", len(records)))
    for master in masters:
        header += _sub(b"MAST", master.encode() + b"\0") + _sub(b"DATA", struct.pack("<Q", 0))
    data = _record(b"TES3", header)
    for tag, subs in records:
        body = b"".join(_sub(s.encode(), t.encode() + b"\0") for s, t in subs)
        data += _record(tag.encode(), body)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


class SuiteRootFiles(unittest.TestCase):
    def test_plainpaper_is_installed_because_the_suite_requires_it(self):
        # mwcriminal\core.lua and mwpluginpatches\patches\readBooksTake.lua: require("plainpaper")
        self.assertTrue((SUITE_ROOT / "plainpaper.lua").is_file())
        core = (SUITE_ROOT / "mwcriminal" / "core.lua").read_text(encoding="utf-8", errors="replace")
        self.assertIn('require("plainpaper")', core)
        import mwmanager as mwmanager_init   # the composed tool (mwmanager_init alone is only a layer)
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp) / "Game" / "Data Files"
            (data / "MWSE").mkdir(parents=True)
            args = types.SimpleNamespace(data_dir=str(data), dry_run=True)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(mwmanager_init.install_mwse_lua_guards(args), 0)
        self.assertIn("would install suite file plainpaper.lua", out.getvalue())

    def test_every_root_lua_or_json_of_the_suite_is_planned_except_its_own_main(self):
        import mwmanager as mwmanager_init   # the composed tool (mwmanager_init alone is only a layer)
        wanted = sorted(p.name for p in SUITE_ROOT.iterdir()
                        if p.is_file() and p.suffix.lower() in (".lua", ".json") and p.name.lower() != "main.lua")
        self.assertIn("plainpaper.lua", wanted)
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp) / "Game" / "Data Files"
            (data / "MWSE").mkdir(parents=True)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                mwmanager_init.install_mwse_lua_guards(types.SimpleNamespace(data_dir=str(data), dry_run=True))
        planned = sorted(line.split("suite file ", 1)[1].split()[0]
                         for line in out.getvalue().splitlines() if "would install suite file " in line)
        # the bootstrap (MWManager's own main.lua) is planned in place of the suite's main.lua
        self.assertEqual(sorted(n for n in planned if n != "main.lua"), wanted)
        self.assertEqual(planned.count("main.lua"), 1)


class JournalAndState(unittest.TestCase):
    def test_rollback_explains_the_conditionals_data_file_like_the_other_scriptfix_data(self):
        import mwmanager_journal as j
        self.assertTrue(j.generated_runtime("data files/mwse/config/mwscriptfix_data.json"))
        self.assertTrue(j.generated_runtime("data files/mwse/config/mwconditionals_data.json"))
        self.assertFalse(j.generated_runtime("data files/mwse/config/mwfloatfix_blacklist.json"))

    def test_new_state_files_stay_out_of_the_game_folder(self):
        scanner = mwmanager_upstream.compose()
        import mwdialog_paths as MP
        with tempfile.TemporaryDirectory() as tmp:
            game = Path(tmp) / "Game"
            game.mkdir()
            (game / "Morrowind.ini").write_text("[Game Files]\n", encoding="utf-8")
            manager = os.path.normcase(os.path.abspath(scanner.MANAGER_DIR))
            outputs = os.path.normcase(os.path.abspath(scanner.OUTPUT_DIR))
            for name in ("mwdialog_sort_snapshot.json", "mwdialog_merged_built.txt", "mwdialog_copies_removed.txt",
                         "mwdialog_lua_manifest.json"):
                where = os.path.normcase(os.path.abspath(MP.state_path(str(game), name)))
                self.assertTrue(where.startswith(outputs + os.sep), (name, where))
            rules = os.path.normcase(os.path.abspath(MP.state_path(str(game), "companion_copies.txt")))
            self.assertEqual(rules, os.path.join(manager, "companion_copies.txt"))

    def test_placeholder_patch_description_no_longer_says_load_last(self):
        scanner = mwmanager_upstream.compose()
        self.assertNotIn("LAST", scanner.PLACE_PATCH_DESCRIPTION)
        self.assertIn("--sort", scanner.PLACE_PATCH_DESCRIPTION)

    def test_the_tidy_core_reapply_hook_is_a_no_op_in_the_manager_folder(self):
        # upstream apply_main now asks mwse_core_due(HERE); HERE is MWManager's folder, which has no mwse-version.txt
        tidy = mwmanager_upstream.compose_tidy()
        self.assertFalse(os.path.exists(os.path.join(tidy.HERE, tidy.MWSE_VERSION_FILE)))
        self.assertFalse(tidy.mwse_core_due(tidy.HERE)[0])


class Switches(unittest.TestCase):
    def setUp(self):
        self.scanner = mwmanager_upstream.compose()

    def run_main(self, *argv):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit) as stop:
                self.scanner.main(list(argv))
        return stop.exception.code, err.getvalue()

    def test_capture_logs_is_play_only(self):
        code, err = self.run_main(str(Path(tempfile.gettempdir()) / "no such data files"), "--capture-logs")
        self.assertEqual(code, 2)
        self.assertIn("--capture-logs is only used with --play", err)
        self.assertIn("mwmanager.py --play --capture-logs", err)

    def test_what_has_no_preview_is_refused_under_dry_run(self):
        code, err = self.run_main(str(Path(tempfile.gettempdir()) / "no such data files"), "--dry-run",
                                  "--merge-plan", "--update-saves-undo")
        self.assertEqual(code, 2)
        self.assertIn("--merge-plan, --update-saves-undo can't be previewed", " ".join(err.split()))
        self.assertIn("nothing was changed", " ".join(err.split()))

    def test_the_new_switches_are_listed(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            with self.assertRaises(SystemExit):
                self.scanner.main(["x", "--help"])
        for flag in ("--capture-logs", "--no-voice-carry", "--no-copy-dedupe", "--unscrew-saves"):
            self.assertIn(flag, out.getvalue())

    def test_full_hands_the_new_switches_to_every_step_and_never_to_the_game(self):
        import inspect
        source = inspect.getsource(self.scanner.run_full)
        self.assertIn('"no_voice_carry", "no_copy_dedupe"', source)
        self.assertNotIn('"--capture-logs"', source)
        self.assertIn("--full does not capture logs", source)

class SavesFitTheLoadOrderTheGameUses(unittest.TestCase):
    def setUp(self):
        self.scanner = mwmanager_upstream.compose()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.game = Path(tmp.name) / "Game"
        self.data = self.game / "Data Files"
        make_plugin(self.data / "Morrowind.esm", masters=())
        make_plugin(self.data / "Late.esp")
        make_plugin(self.data / "Early.esp")
        os.utime(self.data / "Morrowind.esm", (946684800, 946684800))
        os.utime(self.data / "Early.esp", (946684800 + 86400, 946684800 + 86400))
        os.utime(self.data / "Late.esp", (946684800 + 2 * 86400, 946684800 + 2 * 86400))
        self.ini = self.game / "Morrowind.ini"
        scope = mwmanager_upstream.use_manager_dir(str(Path(tmp.name) / "manager"))
        scope.__enter__()
        self.addCleanup(scope.__exit__, None, None, None)
        self.order = Path(self.scanner.LOAD_ORDER_PATH)

    def run_update(self, listed):
        self.ini.write_text("[Game Files]\n" + "".join(f"GameFile{i}={n}\n" for i, n in enumerate(listed)),
                            encoding="cp1252")
        args = types.SimpleNamespace(data_dir=str(self.data), ini=str(self.ini), update_saves="15",
                                     update_saves_undo=False, dry_run=True, plugins=None)
        out, err = io.StringIO(), io.StringIO()
        with mock.patch("mwdialog_saves.update_saves", return_value=0) as update, \
                mock.patch("workflow_safety.mutation_lock", lambda *a, **k: contextlib.nullcontext()), \
                mock.patch.object(self.scanner, "active_archives", return_value=[]), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = self.scanner.run_save_update(args)
        return rc, update, out.getvalue(), err.getvalue()

    def test_saves_are_fitted_to_the_dates_the_game_loads_by_not_the_ini_order(self):
        rc, update, out, _err = self.run_update(["Morrowind.esm", "Late.esp", "Early.esp"])
        self.assertEqual(rc, 0)
        game = update.call_args[0][0]
        self.assertEqual([name for name, _path in game], ["Morrowind.esm", "Early.esp", "Late.esp"])
        self.assertIn("loads by date", out)

    def test_an_ini_in_date_order_says_nothing_extra(self):
        rc, update, out, _err = self.run_update(["Morrowind.esm", "Early.esp", "Late.esp"])
        self.assertEqual(rc, 0)
        self.assertNotIn("loads by date", out)

    def test_a_listed_plugin_that_is_not_in_data_files_refuses_and_writes_nothing(self):
        rc, update, out, _err = self.run_update(["Morrowind.esm", "Ghost.esp", "Early.esp"])
        self.assertEqual(rc, 2)
        update.assert_not_called()
        self.assertIn("Ghost.esp", out)
        self.assertIn("Nothing was written", " ".join(out.split()))

    def test_no_plugin_list_refuses(self):
        rc, update, out, _err = self.run_update([])
        self.assertEqual(rc, 2)
        update.assert_not_called()
        self.assertIn("no plugin list", out)


    def test_saved_order_wins_over_an_ini_missing_an_installed_plugin(self):
        self.order.parent.mkdir(parents=True, exist_ok=True)
        self.order.write_text("Morrowind.esm\nEarly.esp\nLate.esp\n")
        rc, update, _out, _err = self.run_update(["Morrowind.esm", "Early.esp"])
        self.assertEqual(rc, 0)
        self.assertEqual([n for n, _ in update.call_args.args[0]], ["Morrowind.esm", "Early.esp", "Late.esp"])

    def test_empty_working_order_uses_its_adjacent_backup_or_refuses(self):
        self.order.parent.mkdir(parents=True, exist_ok=True)
        self.order.write_bytes(b"")
        rc, update, _out, _err = self.run_update(["Morrowind.esm"])
        self.assertEqual(rc, 2)
        update.assert_not_called()
        self.assertEqual(self.order.read_bytes(), b"")
        self.order.with_suffix(".txt.bak").write_text("Morrowind.esm\nEarly.esp\n")
        rc, update, out, _err = self.run_update(["Morrowind.esm"])
        self.assertEqual(rc, 0)
        self.assertEqual([n for n, _ in update.call_args.args[0]], ["Morrowind.esm", "Early.esp"])
        self.assertIn("using its backup", out)

    def test_early_manager_esm_repair_does_not_start_the_play_patch_block(self):
        changed = [("Early.esp", "updated")]
        ours = {self.scanner.PATCH_NAME.lower(), self.scanner.MULTI_PATCH_NAME.lower()}
        order = ["Morrowind.esm", self.scanner.PATCH_NAME, "Early.esp", self.scanner.MULTI_PATCH_NAME]
        self.assertEqual(self.scanner.interleaved_in_patches(str(self.data), order, changed, ours), [])
        order[-2], order[-1] = order[-1], order[-2]
        self.assertEqual(self.scanner.interleaved_in_patches(str(self.data), order, changed, ours)[0][0],
                         "Early.esp")


class NpcLinksOrderPlugins(unittest.TestCase):
    def setUp(self):
        self.scanner = mwmanager_upstream.compose()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name) / "Game" / "Data Files"
        self.master = make_plugin(self.data / "Morrowind.esm", masters=())

    def rules(self, *plugins):
        with contextlib.redirect_stderr(io.StringIO()):
            return self.scanner.content_rules([("Morrowind.esm", str(self.master))] + [(n, str(p)) for n, p in plugins])

    def test_a_plugin_whose_npcs_use_a_class_only_one_other_plugin_defines_loads_after_it(self):
        classes = make_plugin(self.data / "Classes.esp", records=[("CLAS", [("NAME", "cls_mage_x")])])
        npcs = make_plugin(self.data / "Npcs.esp", records=[("NPC_", [("NAME", "npc_a"), ("CNAM", "cls_mage_x")])])
        rules = self.rules(("Classes.esp", classes), ("Npcs.esp", npcs))
        self.assertEqual([(kind, order) for kind, order, _why in rules], [("order", ["Classes.esp", "Npcs.esp"])])
        self.assertTrue(rules[0][2].startswith(self.scanner.LINK_WHY))
        self.assertIn("class 'cls_mage_x'", rules[0][2])

    def test_no_rule_when_the_user_has_the_definer_as_a_master_or_two_plugins_define_it(self):
        classes = make_plugin(self.data / "Classes.esp", records=[("CLAS", [("NAME", "cls_mage_x")])])
        more = make_plugin(self.data / "More.esp", records=[("CLAS", [("NAME", "cls_mage_x")])])
        npcs = make_plugin(self.data / "Npcs.esp", records=[("NPC_", [("NAME", "npc_a"), ("CNAM", "cls_mage_x")])])
        self.assertEqual(self.rules(("Classes.esp", classes), ("More.esp", more), ("Npcs.esp", npcs)), [])
        with_master = make_plugin(self.data / "Npcs2.esp", masters=("Morrowind.esm", "Classes.esp"),
                                  records=[("NPC_", [("NAME", "npc_b"), ("CNAM", "cls_mage_x")])])
        self.assertEqual(self.rules(("Classes.esp", classes), ("Npcs2.esp", with_master)), [])

    def test_a_class_a_master_defines_gives_no_rule(self):
        make_plugin(self.master, masters=(), records=[("CLAS", [("NAME", "cls_mage_x")])])
        npcs = make_plugin(self.data / "Npcs.esp", records=[("NPC_", [("NAME", "npc_a"), ("CNAM", "cls_mage_x")])])
        other = make_plugin(self.data / "Other.esp", records=[("CLAS", [("NAME", "cls_mage_x")])])
        self.assertEqual(self.rules(("Npcs.esp", npcs), ("Other.esp", other)), [])


class PlayTellsWhyItDidNotStart(unittest.TestCase):
    def test_each_refusal_says_what_to_do(self):
        import mwmanager_gui as gui
        for code in (3, 4, 5, 6):
            title, text = gui.play_refusal(code, Path("outputs") / "mwmanager_play_last.txt")
            self.assertEqual(title, "Morrowind was not started")
            self.assertIn("Generate Patches", text)
            self.assertIn("mwmanager_play_last.txt", text)
        self.assertIn("sort", gui.play_refusal(6, "x")[1])
        title, text = gui.play_refusal(2, "x")
        self.assertIn("exited with code 2", text)

    def watch(self, polls):
        import mwmanager_gui as gui
        process = types.SimpleNamespace(poll=mock.Mock(side_effect=polls))
        shown, status, later = [], [], []
        fake = types.SimpleNamespace(status=types.SimpleNamespace(set=status.append),
                                     after=lambda ms, fn: later.append((ms, fn)))
        fake._watch_play_start = lambda p, log: gui.ManagerGUI._watch_play_start(fake, p, log)
        with mock.patch.object(gui.messagebox, "showwarning",
                               side_effect=lambda title, text, **kw: shown.append((title, text))):
            fake._watch_play_start(process, "log.txt")
            while later:
                _ms, fn = later.pop(0)
                fn()
        return shown, status

    def test_a_refused_start_is_shown_once_the_launcher_has_ended(self):
        shown, status = self.watch([None, None, 6])
        self.assertEqual(len(shown), 1)
        self.assertIn("updated or added since the last sort", shown[0][1])
        self.assertEqual(status, ["Morrowind was not started."])

    def test_a_started_game_shows_nothing(self):
        shown, status = self.watch([None, 0])
        self.assertEqual((shown, status), ([], []))


if __name__ == "__main__":
    unittest.main()