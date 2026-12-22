"""--restore-all --dry-run only previews: plugins, their dates, backups and the fix log stay as they are.

MWManager's own restore_all did not take upstream's dry_run flag, so --restore-all --dry-run restored for real."""
import contextlib
import io
import os
import shutil
import struct
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import mwmanager_upstream  # noqa: E402


def sub(name, data):
    return name + struct.pack("<I", len(data)) + data


def rec(tag, body):
    return tag + struct.pack("<III", len(body), 0, 0) + body


def plugin(path, *models):
    hedr = struct.pack("<fI", 1.3, 0) + b"\0" * 288 + struct.pack("<I", len(models))
    data = rec(b"TES3", sub(b"HEDR", hedr)) + b"".join(
        rec(b"STAT", sub(b"NAME", b"s%d\0" % i) + sub(b"MODL", name.encode("cp1252") + b"\0"))
        for i, name in enumerate(models))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return data


def snapshot(root):
    """Every file under root: bytes and modification time."""
    out = {}
    for p in sorted(Path(root).rglob("*")):
        if p.is_file():
            out[str(p.relative_to(root))] = (p.read_bytes(), p.stat().st_mtime_ns)
    return out


class RestoreAllDryRun(unittest.TestCase):
    def setUp(self):
        import mwmanager as m
        self.m = m
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.game = self.base / "Game"
        self.data = self.game / "Data Files"
        self.data.mkdir(parents=True)
        self.manager = self.base / "MWManager"
        self.manager.mkdir()
        state = mwmanager_upstream.use_manager_dir(self.manager)
        state.__enter__()
        self.addCleanup(state.__exit__, None, None, None)
        plugin(self.data / "Morrowind.esm")
        (self.game / "Morrowind.ini").write_text("[Game Files]\nGameFile0=Mod.esp\n", encoding="cp1252")
        self.mod = self.data / "Mod.esp"
        self.original = plugin(self.mod, "original.nif")
        shutil.copy2(self.mod, str(self.mod) + ".bak")
        os.utime(str(self.mod) + ".bak", ns=(1_600_000_000_000_000_000, 1_600_000_000_000_000_000))
        self.changed = plugin(self.mod, "changed_later.nif")
        os.utime(self.mod, ns=(1_700_000_000_000_000_000, 1_700_000_000_000_000_000))
        self.log = self.manager / "outputs" / "restore_test.log"

    def run_main(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                rc = self.m.main([str(self.data), *args])
            except SystemExit as e:
                rc = e.code
        return rc, out.getvalue() + err.getvalue()

    def test_function_dry_run_previews_and_changes_nothing(self):
        before = snapshot(self.base)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = self.m.restore_all(str(self.data), True, str(self.log), dry_run=True)
        self.assertEqual(rc, 0)
        self.assertIn("Mod.esp  <- Mod.esp.bak", out.getvalue())
        self.assertIn("(dry run: nothing changed)", out.getvalue())
        self.assertNotIn("Restored", out.getvalue())
        self.assertEqual(snapshot(self.base), before)

    def test_cli_restore_all_dry_run_changes_nothing(self):
        before = snapshot(self.base)
        rc, text = self.run_main("--restore-all", "--dry-run")
        self.assertEqual(rc, 0, text)
        self.assertIn("(dry run: nothing changed)", text)
        self.assertNotIn("Restored", text)
        self.assertEqual(self.mod.read_bytes(), self.changed)
        self.assertEqual(snapshot(self.base), before)

    def test_cli_restore_all_without_dry_run_still_restores(self):
        rc, text = self.run_main("--restore-all", "--yes")
        self.assertEqual(rc, 0, text)
        self.assertIn("Restored 1 plugin(s)", text)
        self.assertEqual(self.mod.read_bytes(), self.original)
        self.assertTrue(any(p.is_file() and p.read_bytes() == self.changed for p in self.base.rglob("*")),
                        "what was replaced is backed up first")


if __name__ == "__main__":
    unittest.main()