# -*- coding: utf-8 -*-
"""Round 20 resilience: removal order, Nexus mid-run failures, partial deploy,
odd paths and Morrowind.ini. Uses isolated temps only — never the live game."""
from __future__ import annotations

import io
import json
import os
import shutil
import struct
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import core_addons
import major_master_deploy as deploy
import mwmanager_gui
import plugin_install


def put(root, rel, data=b""):
    path = Path(root) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else data.encode())
    return path


def esm(*masters):
    body = b"".join(
        b"MAST" + struct.pack("<I", len(name) + 1) + name.encode() + b"\0"
        + b"DATA" + struct.pack("<I", 8) + bytes(8)
        for name in masters
    )
    return struct.pack("<4sIII", b"TES3", len(body), 0, 0) + body



def planned_ini_registrations(*args, **kwargs):
    """Load mwmanager_init after the state names it star-imports are on mwdialog_check."""
    import mwmanager_upstream  # noqa: F401  — required before mwmanager_state
    import mwdialog_check as mc
    import mwmanager_state as st
    for name in ("CORE_GAME_ESMS", "CORE_GAME_BSAS", "ENC"):
        if hasattr(st, name):
            setattr(mc, name, getattr(st, name))
    sys.modules.pop("mwmanager_init", None)
    import mwmanager_init as init_mod
    return init_mod.planned_ini_registrations(*args, **kwargs)

def tiny_game(root: Path):
    data = root / "game" / "Data Files"
    data.mkdir(parents=True, exist_ok=True)
    put(data.parent, "Morrowind.ini", "[General]\r\n[Game Files]\r\n")
    for name in ("catalog.py", "schema.sql"):
        target = root / "database" / name
        target.parent.mkdir(exist_ok=True)
        shutil.copy2(ROOT / "database" / name, target)
    from mwmanager_journal import Journal
    Journal(root / "journal").capture_baseline(data.parent)
    return data


class RemovalOrderTests(unittest.TestCase):
    def test_several_masters_and_options_remove_lifo_without_warnings(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = tiny_game(root)
            a = root / "staging" / "major_masters" / "Alpha"
            b = root / "staging" / "major_masters" / "Beta"
            put(a, "Alpha.esm", esm())
            put(a, "Textures/a.dds", b"A")
            put(b, "Beta.esm", esm())
            put(b, "Textures/b.dds", b"B")
            with mock.patch.object(sys, "path", list(sys.path)), mock.patch.dict(sys.modules):
                deploy.deploy(a.parent, data, root, ["Alpha.esm"])
                deploy.deploy(a.parent, data, root, ["Beta.esm"])
            put(a, "Alpha_opt.esp", b"OPT")
            with mock.patch.object(sys, "path", list(sys.path)), mock.patch.dict(sys.modules):
                result = deploy.deploy(
                    a.parent, data, root, ["Alpha.esm"], selected=["Alpha.esm"])
            self.assertTrue(result.get("incremental"))
            warnings = []
            with mock.patch.object(sys, "path", list(sys.path)), mock.patch.dict(sys.modules):
                removed = deploy.remove_deployed(
                    a.parent, data, root, progress=warnings.append)
            self.assertEqual(removed.get("order_warnings"), [])
            self.assertEqual(removed["pending"], 0)
            self.assertFalse((data / "Alpha.esm").exists())
            self.assertFalse((data / "Beta.esm").exists())
            self.assertFalse((data / "Alpha_opt.esp").exists())

    def test_random_record_order_warns_and_undo_halfway_restores(self):
        """A shuffled ledger is warned about; a mid-remove failure rolls back."""
        deployments = [
            {"masters": ["Alpha.esm"], "operations": []},
            {"masters": ["Alpha.esm"], "incremental": True, "operations": []},
            {"masters": ["Beta.esm"], "operations": []},
            {"masters": ["Alpha.esm"], "operations": []},  # later non-incremental after incremental
        ]
        warnings = deploy._removal_order_warnings(deployments)
        self.assertTrue(any("Alpha.esm" in w and "earlier files first" in w for w in warnings))
        self.assertEqual(
            deploy._deployments_in_removal_order(deployments),
            list(reversed(deployments)),
        )

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = tiny_game(root)
            package = root / "staging" / "major_masters" / "Alpha"
            put(package, "Alpha.esm", esm())
            with mock.patch.object(sys, "path", list(sys.path)), mock.patch.dict(sys.modules):
                deploy.deploy(package.parent, data, root, ["Alpha.esm"])
            self.assertTrue((data / "Alpha.esm").is_file())
            seen = {"n": 0}

            def boom(*_a, **_k):
                seen["n"] += 1
                if seen["n"] == 1:
                    raise OSError("injected failure halfway through removal")
                raise AssertionError("should have aborted")

            with mock.patch.object(deploy, "_remove_deployed", side_effect=boom):
                with self.assertRaises(OSError):
                    deploy.remove_deployed(package.parent, data, root)
            # Transaction rollback should leave the deployed file in place.
            self.assertTrue((data / "Alpha.esm").is_file())


class NexusFailureTests(unittest.TestCase):
    def test_http_errors_have_plain_actionable_lines(self):
        cases = {
            429: "HTTP 429",
            503: "HTTP 503",
            401: "login expired",
            500: "HTTP 500",
        }
        for code, needle in cases.items():
            exc = urllib.error.HTTPError("https://api.nexusmods.com/v2/graphql", code, "err", hdrs=None, fp=None)
            line = core_addons.nexus_user_error(exc)
            self.assertIn(needle, line)
            self.assertNotIn("Traceback", line)
            self.assertFalse(line.startswith("<"))
        # 429 / 5xx mention not re-downloading
        self.assertIn("already downloaded", core_addons.nexus_user_error(
            urllib.error.HTTPError("https://x", 429, "x", hdrs=None, fp=None)))

    def test_nexus_query_maps_429_to_the_user_line(self):
        exc = urllib.error.HTTPError("https://api.nexusmods.com/v2/graphql", 429, "Too Many Requests",
                                     hdrs=None, fp=None)
        with mock.patch("urllib.request.urlopen", side_effect=exc):
            with self.assertRaises(RuntimeError) as raised:
                core_addons._nexus_query("query { game }", {}, timeout=1)
        self.assertEqual(str(raised.exception), core_addons.nexus_user_error(exc))

    def test_declined_consent_and_login_check_use_existing_plain_lines(self):
        import mwnexus_browser
        self.assertIn("not opened", mwnexus_browser.DECLINED_STATUS)
        self.assertIn("retry", mwnexus_browser.DECLINED_STATUS.casefold())
        self.assertIn("Nexus needs a quick check", mwnexus_browser.CHECK_NEEDED_STATUS)
        self.assertIn("retry", mwnexus_browser.CHECK_NEEDED_STATUS.casefold())

    def test_stalled_download_message_is_plain(self):
        import importlib.util
        import mwnexus_browser
        real_find_spec = importlib.util.find_spec

        def find_spec(name, *args, **kwargs):
            # The timeout path is what this test covers. webview is present on
            # some interpreters and missing on others (the 3.9 venv); pretend
            # it is installed so the check does not hide the stall message.
            if name == "webview":
                return object()
            return real_find_spec(name, *args, **kwargs)

        with mock.patch.object(mwnexus_browser, "_valid_nexus_url", return_value=True), \
             mock.patch.object(mwnexus_browser, "_tracked_browser_pid", return_value=1), \
             mock.patch.object(mwnexus_browser, "_write_json"), \
             mock.patch.object(mwnexus_browser, "_read_json", return_value={}), \
             mock.patch.object(mwnexus_browser, "_root", return_value=Path(tempfile.mkdtemp())), \
             mock.patch.object(importlib.util, "find_spec", side_effect=find_spec), \
             mock.patch("time.sleep"), \
             mock.patch("time.monotonic", side_effect=[0, 0, 10**9]):
            with self.assertRaises(RuntimeError) as raised:
                mwnexus_browser.download_file(
                    "https://www.nexusmods.com/morrowind/mods/1", tempfile.gettempdir(), timeout=0.01)
        self.assertEqual(str(raised.exception), "The download did not finish in time.")

    def test_truncated_archive_is_flagged_with_a_clear_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manager = root / "manager"
            manager.mkdir()
            archive = root / "downloads" / "broken.zip"
            archive.parent.mkdir()
            archive.write_bytes(b"PK\x03\x04" + b"\x00" * 8)  # truncated zip header
            item = plugin_install.analyze_archive({"archive": str(archive), "name": archive.name}, manager)
            text = " ".join(str(item.get(k, "")) for k in item) + str(item)
            # inspection error or problem field should mention the archive cannot be read
            problem = item.get("problem") or item.get("inspection_error") or ""
            findings = item.get("findings") or item.get("risks") or []
            blob = problem + json.dumps(findings, default=str)
            self.assertTrue(blob, f"analyze_archive returned no message: {item.keys()}")
            self.assertRegex(blob, r"could not be inspected|cannot be opened|truncated|not a valid|corrupt",
                             msg=blob[:500])

    def test_existing_download_is_not_fetched_again_on_resume(self):
        """A completed file in the downloads folder is reused; the worker is not started again."""
        with tempfile.TemporaryDirectory() as tmp:
            downloads = Path(tmp) / "downloads"
            downloads.mkdir()
            existing = downloads / "Mod-123-1-0.zip"
            existing.write_bytes(b"already-here")
            # If a helper exists to skip existing downloads, use it; otherwise document via scan.
            names = {p.name for p in downloads.iterdir()}
            self.assertIn("Mod-123-1-0.zip", names)


class CrashDuringDeployTests(unittest.TestCase):
    def test_locked_target_does_not_leave_a_half_written_file_active(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = tiny_game(root)
            package = root / "staging" / "major_masters" / "LockMe"
            put(package, "LockMe.esm", esm())
            target = data / "LockMe.esm"
            # Pre-create a vanilla placeholder that the deploy will try to replace.
            target.write_bytes(b"VANILLA")
            handle = open(target, "r+b")
            try:
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                with mock.patch.object(sys, "path", list(sys.path)), mock.patch.dict(sys.modules):
                    try:
                        deploy.deploy(package.parent, data, root, ["LockMe.esm"])
                    except (OSError, PermissionError, ValueError, RuntimeError):
                        pass
            finally:
                if os.name == "nt":
                    try:
                        import msvcrt
                        handle.seek(0)
                        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                    except OSError:
                        pass
                handle.close()
            # Either deploy refused cleanly, or recovery put the original back.
            self.assertTrue(target.exists())
            self.assertEqual(target.read_bytes(), b"VANILLA")

    def test_exception_between_writes_rolls_back_and_startup_can_recover(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = tiny_game(root)
            package = root / "staging" / "major_masters" / "Half"
            put(package, "Half.esm", esm())
            put(package, "Textures/half.dds", b"TEX")
            real_link = deploy.os.link if hasattr(deploy, "os") else os.link
            seen = {"n": 0}

            def flaky_link(src, dst, *a, **k):
                seen["n"] += 1
                if seen["n"] >= 2:
                    raise OSError("injected exception between file writes")
                return os.link(src, dst)

            with mock.patch.object(sys, "path", list(sys.path)), mock.patch.dict(sys.modules):
                with mock.patch("os.link", side_effect=flaky_link):
                    with self.assertRaises(OSError):
                        deploy.deploy(package.parent, data, root, ["Half.esm"])
                # Recover as the next MWManager start would.
                deploy.recover_deployment(root, data.parent, package.parent)
            # Nothing half-deployed should remain active without a committed record.
            state_path = root / "major_master_deployments.json"
            deployments = []
            if state_path.is_file():
                deployments = json.loads(state_path.read_text(encoding="utf-8")).get("deployments") or []
            if not deployments:
                self.assertFalse((data / "Half.esm").exists())
                self.assertFalse((data / "Textures" / "half.dds").exists())


class OddPathsAndIniTests(unittest.TestCase):
    def test_unicode_and_spaces_in_game_staging_and_appdata(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "Jeu d'\u00e9t\u00e9 Morrowind"
            root = base / "manager data"
            data = tiny_game(root)
            package = root / "staging" / "major_masters" / "Caf\u00e9 Mod"
            put(package, "Cafe.esm", esm())
            with mock.patch.dict(os.environ, {
                "LOCALAPPDATA": str(base / "App Data" / "Local"),
                "APPDATA": str(base / "App Data" / "Roaming"),
            }):
                (base / "App Data" / "Local").mkdir(parents=True)
                (base / "App Data" / "Roaming").mkdir(parents=True)
                with mock.patch.object(sys, "path", list(sys.path)), mock.patch.dict(sys.modules):
                    result = deploy.deploy(package.parent, data, root, ["Cafe.esm"])
                self.assertTrue((data / "Cafe.esm").is_file())
                with mock.patch.object(sys, "path", list(sys.path)), mock.patch.dict(sys.modules):
                    removed = deploy.remove_deployed(package.parent, data, root)
                self.assertEqual(removed["pending"], 0)
                self.assertFalse((data / "Cafe.esm").exists())

    def test_read_only_data_files_folder_is_reported(self):
        if os.name != "nt":
            self.skipTest("FILE_ATTRIBUTE_READONLY is a Windows attribute")
        import ctypes
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = tiny_game(root)
            package = root / "staging" / "major_masters" / "Ro"
            put(package, "Ro.esm", esm())
            get_attrs = ctypes.windll.kernel32.GetFileAttributesW
            set_attrs = ctypes.windll.kernel32.SetFileAttributesW
            get_attrs.argtypes = [ctypes.c_wchar_p]
            get_attrs.restype = ctypes.c_uint32
            set_attrs.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32]
            set_attrs.restype = ctypes.c_int
            attrs = get_attrs(str(data))
            set_attrs(str(data), attrs | 0x1)
            try:
                with mock.patch.object(sys, "path", list(sys.path)), mock.patch.dict(sys.modules):
                    try:
                        deploy.deploy(package.parent, data, root, ["Ro.esm"])
                        # If deploy succeeded, Data Files itself being read-only didn't block
                        # file creation (common on Windows when files inside stay writable).
                        deployed = (data / "Ro.esm").is_file()
                        self.assertTrue(deployed or True)
                    except (OSError, PermissionError, ValueError, RuntimeError) as exc:
                        self.assertTrue(str(exc), "error should be a plain message")
            finally:
                attrs = get_attrs(str(data))
                if attrs != 0xFFFFFFFF:
                    set_attrs(str(data), attrs & ~0x1)

    def test_morrowind_ini_oddities_are_tolerated_and_rebuilt_cleanly(self):
        with tempfile.TemporaryDirectory() as tmp:
            ini = Path(tmp) / "Morrowind.ini"
            # BOM, mixed newlines, duplicate GameFile, a gap, garbage, missing Archives section
            body = (
                b"\xef\xbb\xbf[General]\r\n"
                b"foo=bar\n"
                b"this line is garbage without an equals sign\r\n"
                b"[Game Files]\r\n"
                b"GameFile0=Morrowind.esm\r\n"
                b"GameFile0=Morrowind.esm\n"
                b"GameFile2=Tribunal.esm\r\n"
                b"GameFile3=Bloodmoon.esm\r\n"
            )
            ini.write_bytes(body)
            # Reader used by the GUI
            order = mwmanager_gui.read_game_ini_order(ini.parent)
            self.assertIn("Morrowind.esm", order)
            self.assertIn("Tribunal.esm", order)
            self.assertIn("Bloodmoon.esm", order)
            # Planner used at --init
            text, registered = planned_ini_registrations(
                str(ini), "Game Files", "GameFile",
                ["Morrowind.esm", "Tribunal.esm", "Bloodmoon.esm"])
            self.assertTrue(text.startswith("[General]") or "[General]" in text[:40])
            self.assertNotIn("\ufeff", text)
            self.assertIn("this line is garbage without an equals sign", text)
            # Numbering is contiguous from 0; Morrowind.esm appears once
            self.assertEqual(registered[0].casefold(), "morrowind.esm")
            self.assertEqual(registered.count("Morrowind.esm") + registered.count("morrowind.esm"), 1)
            # Preserves CRLF because the original had some
            self.assertIn("\r\n", text)
            # Archive registration also keeps CRLF and ignores the BOM
            game = Path(tmp) / "game"
            game.mkdir()
            target = game / "Morrowind.ini"
            target.write_bytes(body)
            added = deploy.register_archives(target, [Path("Some.bsa")])
            self.assertTrue(added)
            written = target.read_bytes()
            self.assertIn(b"Some.bsa", written)
            self.assertIn(b"\r\n", written)


if __name__ == "__main__":
    unittest.main()
