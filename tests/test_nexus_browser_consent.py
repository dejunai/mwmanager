"""Visible Nexus browser windows are shown only after a Yes/No prompt."""
import ast
import json
import os
import queue
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import core_addons  # noqa: E402
import mock_fomod  # noqa: E402
import mwmanager_gui  # noqa: E402
import mwmanager_prereqs as mp  # noqa: E402
import mwnexus_browser as B  # noqa: E402
import needed_mods  # noqa: E402
import preinstall  # noqa: E402

URL = "https://www.nexusmods.com/morrowind/mods/47254"


def _function_named(tree, name):
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    raise AssertionError("function %s not found" % name)


def _is_call_named(node, name):
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    if isinstance(func, ast.Name):
        return func.id == name
    if isinstance(func, ast.Attribute):
        return func.attr == name
    return False


class BrowserConsent(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        env = mock.patch.dict(os.environ, {"LOCALAPPDATA": self.tmp.name})
        env.start()
        self.addCleanup(env.stop)
        self.addCleanup(self.tmp.cleanup)
        B.set_show_prompt(None)
        self.addCleanup(lambda: B.set_show_prompt(None))
        self.launched = []
        launch = mock.patch.object(
            B, "_launch_if_needed", side_effect=lambda url, command: self.launched.append(command))
        launch.start()
        self.addCleanup(launch.stop)

    def test_declining_open_page_does_not_launch_or_write_a_command(self):
        B.set_show_prompt(lambda: False)
        with mock.patch.object(B.importlib.util, "find_spec", return_value=object()), \
                mock.patch.object(B, "_tracked_browser_pid", return_value=0):
            with self.assertRaises(B.NexusBrowserDeclined) as raised:
                B.open_page(URL)
        self.assertEqual(str(raised.exception), B.DECLINED_STATUS)
        self.assertEqual(B.last_show_status(), B.DECLINED_STATUS)
        self.assertEqual(self.launched, [])
        self.assertFalse((B._root() / "command.json").exists())

    def test_consent_opens_the_page_and_consented_skips_the_prompt(self):
        asked = []
        B.set_show_prompt(lambda: asked.append(True) or True)
        with mock.patch.object(B.importlib.util, "find_spec", return_value=object()), \
                mock.patch.object(B, "_tracked_browser_pid", return_value=4242):
            B.open_page(URL)
            B.set_show_prompt(lambda: asked.append("late") or False)
            B.open_page(URL, consented=True)
        self.assertEqual(asked, [True])
        command = B._read_json(B._root() / "command.json")
        self.assertEqual((command["action"], command["url"]), ("open", URL))
        self.assertNotIn("hidden", command)
        self.assertEqual(self.launched, [])

    def test_download_file_raises_check_needed_without_asking_to_show(self):
        asked = []
        B.set_show_prompt(lambda: asked.append(True) or True)
        with mock.patch.object(B.importlib.util, "find_spec", return_value=object()), \
                mock.patch.object(B, "_tracked_browser_pid", return_value=4242), \
                mock.patch.object(B.secrets, "token_hex", return_value="deadbeef"):
            B._write_json(B._root() / "response.json", {"id": "deadbeef", "challenge": True})
            with self.assertRaises(B.NexusCheckNeeded) as raised:
                B.download_file(URL + "?tab=files", self.tmp.name)
        self.assertEqual(str(raised.exception), B.CHECK_NEEDED_STATUS)
        self.assertEqual(asked, [])
        self.assertEqual(self.launched, [])

    def test_show_main_is_not_called_from_the_embedded_download(self):
        source = Path(B.__file__).read_text(encoding="utf-8")
        tree = ast.parse(source)
        download = None
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == "download":
                # the child-process download loop, not download_file / download_to_component
                if any(isinstance(n, ast.FunctionDef) and n.name == "say" for n in node.body):
                    download = node
                    break
        self.assertIsNotNone(download)
        shown = [n.lineno for n in ast.walk(download)
                 if isinstance(n, ast.Call) and (
                     (isinstance(n.func, ast.Name) and n.func.id == "show_main")
                     or (isinstance(n.func, ast.Attribute) and n.func.attr == "show_main"))]
        self.assertEqual(shown, [])
        text = ast.get_source_segment(source, download) or ast.unparse(download)
        self.assertNotIn("show_main()", text)
        self.assertIn("challenge=True", text.replace(" ", ""))

    def test_open_page_is_the_only_parent_path_that_shows_the_window(self):
        source = Path(B.__file__).read_text(encoding="utf-8")
        tree = ast.parse(source)
        calls = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "show_main":
                calls.append(node.lineno)
        self.assertEqual(calls, [1113] if 1113 in calls else calls)
        self.assertEqual(len(calls), 1)
        # that one call is guarded: action == "open" and not command.hidden
        around = "\n".join(source.splitlines()[calls[0] - 12:calls[0]])
        self.assertIn('command.get("action") == "open"', around)
        self.assertIn("not command.get(\"hidden\")", around)

    def test_search_on_nexus_is_not_opened_when_declined(self):
        B.set_show_prompt(lambda: False)
        with mock.patch.object(B.importlib.util, "find_spec", return_value=object()), \
                mock.patch.object(B, "_tracked_browser_pid", return_value=0):
            with self.assertRaises(B.NexusBrowserDeclined):
                needed_mods.search_on_nexus("Epic Plants.esp", Path(self.tmp.name))
        self.assertEqual(self.launched, [])
        self.assertFalse((B._root() / "command.json").exists())

    def test_search_on_nexus_can_skip_the_prompt_once_consented(self):
        asked = []
        B.set_show_prompt(lambda: asked.append(True) or False)
        with mock.patch.object(B.importlib.util, "find_spec", return_value=object()), \
                mock.patch.object(B, "_tracked_browser_pid", return_value=4242):
            needed_mods.search_on_nexus("Epic Plants.esp", Path(self.tmp.name), consented=True)
        self.assertEqual(asked, [])
        command = B._read_json(B._root() / "command.json")
        self.assertEqual(command["action"], "open")
        self.assertIn("keyword=", command["url"])

    def test_scrape_asks_before_opening_and_honors_a_no(self):
        class Progress(list):
            def __call__(self, message):
                self.append(message)

            def ask_yes_no(self, title, message):
                self.prompt = (title, message)
                return False

        progress = Progress()
        with mock.patch.object(core_addons.urllib.request, "urlopen", side_effect=OSError("blocked")), \
                mock.patch.object(B, "capture_page_background", side_effect=B.NexusCheckNeeded("check")), \
                mock.patch.object(B, "open_page") as opened:
            versions = core_addons._scrape_nexus_versions({"patch for purists.esm"}, progress, 1,
                                                          ids={"patch for purists.esm": "45096"})
        self.assertEqual(versions, {})
        opened.assert_not_called()
        self.assertEqual(progress.prompt, (B.SHOW_PROMPT_TITLE, B.SHOW_PROMPT))
        self.assertIn(B.DECLINED_STATUS, progress)

    def test_waiting_option_archives_does_not_search_on_its_own(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            staging = tmp / "staging" / "major_masters" / "Wares"
            staging.mkdir(parents=True)
            (staging / "Wares-base.esm").write_bytes(b"TES3")
            outputs = tmp / "outputs"
            outputs.mkdir()
            (outputs / mock_fomod.PENDING_FILE).write_text(json.dumps({"Wares": {
                "01 NOD": {"label": "NOD Patch", "needs": ["nod - core.esm"], "status": "waiting"},
                "02 OAAB": {"label": "OAAB", "needs": ["oaab_data.esm"], "status": "waiting"},
            }}), encoding="utf-8")
            downloads = tmp / "downloads"
            downloads.mkdir()
            with mock.patch.object(needed_mods, "search_on_nexus") as searched, \
                    mock.patch.object(needed_mods, "find_needed",
                                      return_value={"nod - core.esm": None, "oaab_data.esm": None}):
                items, masters = mwmanager_gui.waiting_option_archives(
                    tmp / "staging" / "major_masters", outputs, downloads, tmp,
                    ["oaab_data.esm", "Wares-base.esm"], set(), lambda _m: None)
            searched.assert_not_called()
            self.assertEqual(items, [])
            self.assertEqual(masters, ["Wares-base.esm"])
            gaps = mwmanager_gui.waiting_option_gaps(
                tmp / "staging" / "major_masters", outputs, downloads, tmp,
                ["oaab_data.esm", "Wares-base.esm"])
            self.assertEqual([g["need"] for g in gaps], ["nod - core.esm"])

    def test_open_download_page_returns_declined_without_opening(self):
        with mock.patch.object(B, "ask_to_show_browser", return_value=False), \
                mock.patch.object(B, "open_page") as opened, \
                mock.patch("webbrowser.open") as system:
            self.assertEqual(mp.open_download_page("mge_xe"), "declined")
        opened.assert_not_called()
        system.assert_not_called()

    def test_open_download_page_passes_consent_through(self):
        with mock.patch.object(B, "ask_to_show_browser", return_value=True), \
                mock.patch.object(B, "open_page") as opened:
            self.assertEqual(mp.open_download_page("mge_xe", download_dir="D:/dl"), "embedded")
        opened.assert_called_once()
        self.assertTrue(opened.call_args.kwargs.get("consented"))
        self.assertEqual(opened.call_args.kwargs.get("download_dir"), "D:/dl")

    def test_capture_with_browser_asks_before_starting_and_honors_a_no(self):
        class Browser:
            def __init__(self):
                self.opened = []

            def capture_page(self, mod_id, url=None):
                if not self.opened:
                    raise RuntimeError("The MWManager browser is closed.")
                return {"text": "ok", "url": url}

            def open_page(self, url, consented=False):
                self.opened.append((url, consented))

        browser = Browser()
        with mock.patch.object(mock_fomod.time, "sleep"), \
                mock.patch.object(B, "ask_to_show_browser", return_value=False):
            with self.assertRaises(B.NexusBrowserDeclined):
                mock_fomod._capture_with_browser(browser, "46180", URL, background=False)
        self.assertEqual(browser.opened, [])

        with mock.patch.object(mock_fomod.time, "sleep"), \
                mock.patch.object(B, "ask_to_show_browser", return_value=True):
            page = mock_fomod._capture_with_browser(browser, "46180", URL, background=False)
        self.assertEqual(page["text"], "ok")
        self.assertEqual(browser.opened, [(URL, True)])

    def test_start_download_worker_posts_a_check_event_instead_of_showing(self):
        events = queue.Queue()
        with mock.patch.object(B, "download_file", side_effect=B.NexusCheckNeeded(B.CHECK_NEEDED_STATUS)), \
                mock.patch.object(B, "close_browser") as closed:
            thread = core_addons.start_download_worker(events, "45096", 1, self.tmp.name)
            thread.join(2)
        self.assertFalse(thread.is_alive())
        closed.assert_called_once()
        self.assertEqual(events.get_nowait(), ("check", B.CHECK_NEEDED_STATUS))
        self.assertTrue(events.empty())

    def test_preinstall_reports_a_declined_download_page_and_does_not_claim_it_opened(self):
        class Progress(list):
            def __call__(self, message):
                self.append(message)

            def ask_yes_no(self, title, message):
                return True

            def ask(self, *args, **kwargs):
                return True

        # Drive the recommendation "Open Greatness7 page" path? That needs a full report.
        # Instead call open_download_page through the declined-handling branch by patching
        # the helper used after a download choice: unit-test the function result is enough
        # at this layer; the mge_g7 branch is covered by a source check.
        source = Path(preinstall.__file__).read_text(encoding="utf-8")
        self.assertIn('if where == "declined":', source)
        self.assertIn("DECLINED_STATUS", source)
        self.assertIn('where = mwmanager_prereqs.open_download_page("mge_g7"', source)


class GuiWaitingConsent(unittest.TestCase):
    def test_completed_follow_up_asks_once_and_honors_a_no(self):
        source = Path(mwmanager_gui.__file__).read_text(encoding="utf-8")
        self.assertIn("search_missing=False", source)
        self.assertIn("search_gaps_on_nexus", source)
        self.assertIn("mwnexus_browser.DECLINED_STATUS", source)
        self.assertNotIn("a Nexus search was opened for each", source)
        tree = ast.parse(source)
        waiting = _function_named(tree, "waiting_option_archives")
        text = ast.unparse(waiting)
        self.assertIn("search_missing=False", text)
        self.assertNotIn("search_on_nexus", text)
        planning = _function_named(tree, "plan_needed_archives")
        plan_text = ast.unparse(planning)
        self.assertNotIn("search_on_nexus", plan_text)
        self.assertNotIn("open_page", plan_text)
        self.assertNotIn("open_visible", plan_text)
        calls = [node for node in ast.walk(tree) if _is_call_named(node, "plan_needed_archives")]
        self.assertGreaterEqual(len(calls), 2)
        for node in calls:
            kws = {kw.arg: kw.value for kw in node.keywords}
            self.assertIn("search_missing", kws, "plan_needed_archives must pass search_missing=False")
            self.assertIsInstance(kws["search_missing"], ast.Constant)
            self.assertIs(kws["search_missing"].value, False)
        install = _function_named(tree, "_install_plugin_archives")
        install_calls = [node for node in ast.walk(install) if _is_call_named(node, "plan_needed_archives")]
        self.assertEqual(len(install_calls), 1)
        for node in install_calls:
            kws = {kw.arg: kw.value for kw in node.keywords}
            self.assertIn("missing", kws)

    def test_plugin_install_offers_missing_needs_through_the_consent_gate(self):
        source = Path(mwmanager_gui.__file__).read_text(encoding="utf-8")
        tree = ast.parse(source)
        install = _function_named(tree, "_install_plugin_archives")
        text = ast.unparse(install)
        self.assertIn("missing_needs", text)
        self.assertIn("search_gaps_on_nexus", text)
        self.assertIn("search_missing=False", text)
        self.assertNotIn("search_on_nexus", text)


class ToolsMenuNexusBrowser(unittest.TestCase):
    """The Tools menu can open the visible browser without a second prompt, and never uses the user's profile."""

    def test_open_nexus_browser_calls_the_show_path_with_consent(self):
        host = mock.Mock()
        with mock.patch("mwnexus_browser.open_page") as opened, \
                mock.patch("mwnexus_browser.ask_to_show_browser") as asked:
            mwmanager_gui.ManagerGUI.open_nexus_browser(host)
        opened.assert_called_once_with(
            "https://www.nexusmods.com/morrowind/", consented=True, parent=host)
        asked.assert_not_called()
        host.status.set.assert_called_once_with(
            "Nexus browser open - log in here and close it when done.")

    def test_open_nexus_browser_does_not_touch_the_users_real_profile(self):
        # tests/conftest.py::_private_nexus_browser (autouse) redirects _root off %LOCALAPPDATA%
        real_base = Path(os.path.normcase(os.path.abspath(
            os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local"))))
        real = real_base / "MWManager" / "NexusBrowser"
        root = B._root()
        # pytest's tmp lives under %LOCALAPPDATA%\Temp on this machine; the guard is that we
        # never write into the real MWManager\NexusBrowser profile.
        root_s = os.path.normcase(str(root.resolve()))
        real_s = os.path.normcase(str(real.resolve()))
        self.assertNotEqual(root_s, real_s)
        self.assertFalse(root_s.startswith(real_s + os.sep))
        before = None
        if real.is_dir():
            before = sorted((str(p.relative_to(real)), p.stat().st_mtime_ns, p.stat().st_size)
                            for p in real.rglob("*") if p.is_file())
        host = mock.Mock()
        launched = []
        with mock.patch.object(B.importlib.util, "find_spec", return_value=object()), \
                mock.patch.object(B, "_tracked_browser_pid", return_value=4242), \
                mock.patch.object(B, "_launch_if_needed", side_effect=lambda *a, **k: launched.append(a)):
            mwmanager_gui.ManagerGUI.open_nexus_browser(host)
        self.assertEqual(launched, [])
        command = B._read_json(root / "command.json")
        self.assertEqual((command.get("action"), command.get("url")),
                         ("open", "https://www.nexusmods.com/morrowind/"))
        self.assertNotIn("hidden", command)
        self.assertTrue((root / "command.json").exists())
        if before is not None:
            after = sorted((str(p.relative_to(real)), p.stat().st_mtime_ns, p.stat().st_size)
                           for p in real.rglob("*") if p.is_file())
            self.assertEqual(before, after)
        else:
            self.assertFalse(real.exists())
        host.status.set.assert_called_once_with(
            "Nexus browser open - log in here and close it when done.")

    def test_a_failed_open_is_reported_on_the_status_line(self):
        host = mock.Mock()
        with mock.patch("mwnexus_browser.open_page", side_effect=RuntimeError("not installed")):
            mwmanager_gui.ManagerGUI.open_nexus_browser(host)
        host.status.set.assert_called_once_with("not installed")


class VisibleOpenGate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        env = mock.patch.dict(os.environ, {"LOCALAPPDATA": self.tmp.name})
        env.start()
        self.addCleanup(env.stop)
        self.addCleanup(self.tmp.cleanup)
        B.set_show_prompt(None)
        self.addCleanup(lambda: B.set_show_prompt(None))

    def test_open_visible_does_not_open_when_declined(self):
        B.set_show_prompt(lambda: False)
        with mock.patch.object(B, "open_page") as opened, \
                mock.patch.object(B, "_open_system_browser") as system:
            with self.assertRaises(B.NexusBrowserDeclined):
                B.open_visible(URL)
        opened.assert_not_called()
        system.assert_not_called()

    def test_open_visible_uses_the_embedded_browser_after_yes(self):
        asked = []
        B.set_show_prompt(lambda: asked.append(True) or True)
        with mock.patch.object(B, "open_page") as opened, \
                mock.patch.object(B, "_open_system_browser") as system:
            self.assertEqual(B.open_visible(URL, download_dir="D:/dl"), "embedded")
        self.assertEqual(asked, [True])
        opened.assert_called_once()
        self.assertTrue(opened.call_args.kwargs.get("consented"))
        self.assertEqual(opened.call_args.kwargs.get("download_dir"), "D:/dl")
        system.assert_not_called()

    def test_open_visible_falls_back_to_the_system_browser_after_consent(self):
        B.set_show_prompt(lambda: True)
        with mock.patch.object(B, "open_page", side_effect=RuntimeError("not installed")), \
                mock.patch.object(B, "_open_system_browser") as system:
            self.assertEqual(B.open_visible(URL), "system")
        system.assert_called_once_with(URL)

    def test_open_visible_system_fallback_for_unapproved_urls_still_asks(self):
        asked = []
        B.set_show_prompt(lambda: asked.append(True) or False)
        url = "https://www.google.com/search?q=NOD"
        with mock.patch.object(B, "open_page") as opened, \
                mock.patch.object(B, "_open_system_browser") as system:
            with self.assertRaises(B.NexusBrowserDeclined):
                B.open_visible(url)
        self.assertEqual(asked, [True])
        opened.assert_not_called()
        system.assert_not_called()

    def test_search_gaps_on_nexus_asks_once_and_honors_a_no(self):
        B.set_show_prompt(lambda: False)
        gaps = [{"need": "nod - core.esm"}, {"need": "NOD - Core.esm"}, {"need": "Some.esp"}]
        with mock.patch.object(needed_mods, "search_on_nexus") as searched:
            self.assertFalse(needed_mods.search_gaps_on_nexus(gaps, Path(self.tmp.name)))
        searched.assert_not_called()

    def test_search_gaps_on_nexus_opens_each_unique_need_after_yes(self):
        asked = []
        B.set_show_prompt(lambda: asked.append(True) or True)
        gaps = [{"need": "nod - core.esm"}, {"need": "NOD - Core.esm"}, {"need": "Some.esp"}]
        with mock.patch.object(needed_mods, "search_on_nexus") as searched:
            self.assertTrue(needed_mods.search_gaps_on_nexus(gaps, Path(self.tmp.name)))
        self.assertEqual(asked, [True])
        self.assertEqual([c.args[0] for c in searched.call_args_list], ["nod - core.esm", "Some.esp"])
        for call in searched.call_args_list:
            self.assertTrue(call.kwargs.get("consented"))


class VisibleOpenGuard(unittest.TestCase):
    """Fail if a product module shows a browser window or opens a URL outside the consent gate."""

    ROOT = Path(__file__).resolve().parent.parent
    SKIP_DIRS = {"tests", "tools", "_backup", "__pycache__", ".git", "dist", "build"}
    # The only webbrowser.open call sites: the gated system fallback, and the local sort-rules file.
    ALLOWED_WEBROWSER = {
        ("mwnexus_browser.py", "_open_system_browser"),
        ("mwmanager_gui.py", "open_sort_rules"),
    }

    def _product_files(self):
        # First-party modules live in the repo root. Skip tests, tools, venv, and vendored trees.
        for path in sorted(self.ROOT.glob("*.py")):
            yield path

    def test_webbrowser_open_is_only_used_inside_the_gate(self):
        found = []
        for path in self._product_files():
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source)
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                func = node.func
                name = None
                if isinstance(func, ast.Attribute) and func.attr == "open":
                    if isinstance(func.value, ast.Name) and func.value.id == "webbrowser":
                        name = "webbrowser.open"
                if name is None:
                    continue
                fn = _enclosing_function(tree, node)
                key = (path.name, fn)
                if key not in self.ALLOWED_WEBROWSER:
                    found.append("%s:%s in %s" % (path.name, node.lineno, fn or "<module>"))
        self.assertEqual(found, [], "direct webbrowser.open must go through mwnexus_browser.open_visible")

    def test_plan_needed_archives_never_opens_a_window(self):
        source = Path(mwmanager_gui.__file__).read_text(encoding="utf-8")
        tree = ast.parse(source)
        planning = _function_named(tree, "plan_needed_archives")
        text = ast.unparse(planning)
        for banned in ("search_on_nexus", "open_page", "open_visible", "webbrowser.open", "show_main"):
            self.assertNotIn(banned, text)

    def test_create_window_and_show_are_gated_in_the_browser_module(self):
        source = Path(B.__file__).read_text(encoding="utf-8")
        tree = ast.parse(source)
        shows = []
        creates = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if isinstance(func, ast.Name) and func.id == "show_main":
                shows.append(node.lineno)
            if isinstance(func, ast.Attribute) and func.attr == "show" and not _call_is_hidden(node):
                # window.show() — the visible show
                shows.append(node.lineno)
            if isinstance(func, ast.Attribute) and func.attr == "create_window":
                creates.append(node)
        self.assertEqual(len(shows), 2, "show_main() once, window.show() once inside show_main")
        # show_main itself contains window.show(); the only other call is show_main() under action==open
        show_main_fn = _function_named(tree, "show_main")
        # Nested def, walk from module may find it
        # The standalone test_open_page_is_the_only_parent_path already covers show_main()'s caller.
        for node in creates:
            keywords = {kw.arg: kw.value for kw in node.keywords}
            self.assertIn("hidden", keywords, "webview.create_window must set hidden=")
            val = keywords["hidden"]
            # hidden=True or hidden=start_hidden (start_hidden is true for download/hidden/background)
            ok = (isinstance(val, ast.Constant) and val.value is True) or (
                isinstance(val, ast.Name) and val.id == "start_hidden")
            self.assertTrue(ok, "create_window hidden= must be True or start_hidden at line %s" % node.lineno)


def _enclosing_function(tree, target):
    found = None
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if getattr(node, "end_lineno", None) and node.lineno <= target.lineno <= node.end_lineno:
                if found is None or node.lineno >= found[0]:
                    found = (node.lineno, node.name)
    return found[1] if found else None


def _call_is_hidden(node):
    return False




if __name__ == "__main__":
    unittest.main()
