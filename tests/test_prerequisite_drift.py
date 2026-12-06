"""Prerequisite files that changed outside the journal (a component's own updater): rollback re-hashes a proper
update and restores everything else, by rules and never by names. Every path is a temporary folder."""
import contextlib
import io
import os
import struct
import sys
import time
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import mwmanager_journal as mj  # noqa: E402
from test_journal import Fixture, write  # noqa: E402

OLD, NEW = 1_700_000_000, 1_700_090_000        # link times: one old build session, one new one (within a day)
SIBLING = OLD + 60                              # a binary of the old session, a minute from the others


def pe(stamp, tail=b"x"):
    """The smallest header pe_build_stamp reads: MZ, e_lfanew at 0x3C, PE signature, then the link time."""
    head = bytearray(0x40) + b"PE\0\0" + b"\0\0\0\0" + struct.pack("<I", stamp)
    head[:2] = b"MZ"
    head[0x3C:0x40] = struct.pack("<I", 0x40)
    return bytes(head) + tail


class Drift(Fixture):
    def setUp(self):
        super().setUp()
        self.journal.capture_baseline(self.game)
        self.old = {"MWSE.dll": pe(OLD, b"a"), "lua51.dll": pe(OLD + 1, b"b"), "CSSE.dll": pe(OLD + 2, b"c"),
                    "MWSE-Update.exe": pe(SIBLING, b"u"), "mwse-version.txt": b"1" * 40}
        for name, data in self.old.items():
            write(self.game / name, data)
        self.journal.capture_prerequisites(self.game)
        self.snapshot = {rel: info["sha256"] for rel, info in self.journal.prerequisites()["files"].items()}

    def update(self, binaries=("MWSE.dll", "lua51.dll", "CSSE.dll", "MWSE-Update.exe"), marker=b"2" * 40):
        for number, name in enumerate(binaries):
            write(self.game / name, pe(NEW + number, b"new-" + name.encode()))
        if marker is not None:
            write(self.game / "mwse-version.txt", marker)

    def plan(self):
        return self.journal.plan_rollback(self.game)

    def ops(self, plan):
        return {(s["op"], s["path"]) for s in plan["steps"] if s["op"] in ("rehash", "restore")
                and s["path"] in self.old}


class ProperUpdateIsRehashed(Drift):
    def test_a_complete_update_becomes_the_new_checkpoint(self):
        self.update()
        plan = self.plan()
        self.assertEqual(plan["unexplained"], [])
        self.assertEqual(self.ops(plan), {("rehash", name) for name in self.old})
        old_copy = self.manager / "journal" / "prerequisites" / "files" / self.snapshot["MWSE.dll"]
        new_bytes = (self.game / "MWSE.dll").read_bytes()
        self.journal.execute_rollback(self.game, plan)
        record = self.journal.prerequisites()
        self.assertEqual(record["files"]["MWSE.dll"]["sha256"], mj.sha256_file(self.game / "MWSE.dll"))
        self.assertNotEqual(record["files"]["MWSE.dll"]["sha256"], self.snapshot["MWSE.dll"])
        self.assertTrue(old_copy.is_file())                     # the old copy stays recoverable
        self.assertEqual(old_copy.read_bytes(), self.old["MWSE.dll"])
        self.assertEqual((self.game / "MWSE.dll").read_bytes(), new_bytes)
        self.assertEqual({e["path"] for e in record["rehashed"]}, set(self.old))
        self.assertEqual(self.journal.verify(self.game, against="prerequisites", full_hash=True)["ok"], True)
        log = (self.manager / "journal" / "prerequisite_drift.log").read_text(encoding="utf-8")
        self.assertIn("rules 1=yes, 2=yes, 3=yes, 4=yes, 5=yes, 6=yes -> rehash", log)
        self.assertFalse((self.manager / "backups").exists())   # nothing was replaced, so nothing to back up


class UnprovenUpdateIsRestored(Drift):
    def check_restored(self, plan, names):
        self.assertTrue(all(op == "restore" for op, _ in self.ops(plan)), plan["steps"])
        current = {name: (self.game / name).read_bytes() for name in names}
        self.journal.execute_rollback(self.game, plan)
        for name in names:
            self.assertEqual((self.game / name).read_bytes(), self.old[name], name)
        backups = sorted((self.manager / "backups").glob("prerequisite-drift-*"))
        self.assertEqual(len(backups), 1)
        for name in names:
            self.assertEqual((backups[0] / "files" / name).read_bytes(), current[name], name)
        self.assertTrue((backups[0] / "SHA256SUMS.txt").is_file())
        script = (backups[0] / "ROLLBACK.ps1").read_text(encoding="utf-8")
        self.assertNotIn(str(self.game), script)
        self.assertTrue(self.journal.verify(self.game, against="prerequisites", full_hash=True)["ok"])
        return backups[0]

    def test_a_binary_of_the_old_build_left_behind_is_a_mixed_set(self):
        self.update(binaries=("MWSE.dll", "lua51.dll", "CSSE.dll"))
        plan = self.plan()
        self.assertEqual({op for op, _ in self.ops(plan)}, {"restore"})
        self.assertIn("MWSE-Update.exe", " ".join(plan["drift_detail"]))
        self.assertIn("3=NO", " ".join(plan["drift_detail"]))
        self.check_restored(plan, ["MWSE.dll", "lua51.dll", "CSSE.dll", "mwse-version.txt"])

    def test_no_version_record_change_is_not_proof(self):
        self.update(marker=None)
        plan = self.plan()
        self.assertIn("4=NO", " ".join(plan["drift_detail"]))
        self.check_restored(plan, ["MWSE.dll", "lua51.dll", "CSSE.dll", "MWSE-Update.exe"])

    def test_an_older_binary_is_a_downgrade_not_an_update(self):
        self.update()
        write(self.game / "lua51.dll", pe(OLD - 5000, b"older"))
        plan = self.plan()
        self.assertIn("2=NO", " ".join(plan["drift_detail"]))
        self.assertEqual({op for op, _ in self.ops(plan)}, {"restore"})

    def test_binaries_from_different_days_are_not_one_build(self):
        self.update()
        write(self.game / "CSSE.dll", pe(NEW + 3 * 86400, b"later"))
        self.assertIn("2=NO", " ".join(self.plan()["drift_detail"]))

    def test_an_interrupted_updater_leaves_a_temp_file_newer_than_the_record(self):
        self.update()
        temp = write(self.game / "MWSE-Update.exe.tmp", b"half")
        later = (self.game / "mwse-version.txt").stat().st_mtime + 100
        os.utime(temp, (later, later))
        plan = self.plan()
        self.assertIn("6=NO", " ".join(plan["drift_detail"]))
        self.assertEqual({op for op, _ in self.ops(plan)}, {"restore"})

    def test_a_file_carrying_mwmanagers_own_edit_is_not_release_content(self):
        write(self.game / "Data Files/MWSE/core/ui.lua", b"-- core\n")
        self.journal.capture_prerequisites(self.game)
        self.snapshot = {rel: info["sha256"] for rel, info in self.journal.prerequisites()["files"].items()}
        self.update()
        write(self.game / "Data Files/MWSE/core/ui.lua", b"-- core\n-- MWManager: isolated logs\n")
        plan = self.plan()
        self.assertIn("5=NO", " ".join(plan["drift_detail"]))
        self.assertIn(("restore", "Data Files/MWSE/core/ui.lua"),
                      {(s["op"], s["path"]) for s in plan["steps"]})

    def test_other_release_files_with_no_local_edit_ride_along(self):
        write(self.game / "Data Files/MWSE/core/ui.lua", b"-- core\n")
        self.journal.capture_prerequisites(self.game)
        self.update()
        write(self.game / "Data Files/MWSE/core/ui.lua", b"-- core, next release\n")
        plan = self.plan()
        self.assertIn(("rehash", "Data Files/MWSE/core/ui.lua"), {(s["op"], s["path"]) for s in plan["steps"]})


def cli_args():
    import argparse
    parser = argparse.ArgumentParser()
    mj.add_arguments(parser)
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args(["--rollback", "--dry-run"])


class PlanText(Drift):
    def test_dry_run_says_which_way_each_file_goes_and_logs_the_rules_aside(self):
        self.update(binaries=("MWSE.dll", "lua51.dll", "CSSE.dll"))
        args = cli_args()
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = mj.run_cli(self.game, args, self.journal)
        self.assertEqual(code, 0)
        shown = out.getvalue()
        self.assertIn("restore: MWSE.dll", shown)
        self.assertIn("current copy backed up, prerequisite copy restored", shown)
        self.assertNotIn("same session", shown)                 # the reasons are in the log channel only
        self.assertIn("MWMANAGER-DETAIL:", err.getvalue())
        self.assertIn("same session", err.getvalue())
        self.assertEqual((self.game / "MWSE.dll").read_bytes()[-12:], b"new-MWSE.dll")   # dry run changed nothing

    def test_dry_run_shows_a_rehash(self):
        self.update()
        args = cli_args()
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            mj.run_cli(self.game, args, self.journal)
        self.assertIn("rehash: MWSE.dll", out.getvalue())

    def test_a_store_only_rollback_plans_no_drift_steps(self):
        self.update()
        plan = self.journal.plan_rollback(self.game, preserve_prerequisites=False)
        self.assertEqual(self.ops(plan), set())


class Helpers(unittest.TestCase):
    def test_build_stamp_only_for_real_plausible_headers(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            good = write(Path(tmp) / "a.dll", pe(OLD))
            self.assertEqual(mj.pe_build_stamp(good), OLD)
            self.assertIsNone(mj.pe_build_stamp(write(Path(tmp) / "b.dll", b"not a binary")))
            self.assertIsNone(mj.pe_build_stamp(write(Path(tmp) / "c.dll", pe(0x7FFFFFFF))))     # a hash, not a date
            self.assertIsNone(mj.pe_build_stamp(write(Path(tmp) / "d.dll", pe(12345))))
            self.assertIsNone(mj.pe_build_stamp(Path(tmp) / "missing.dll"))

    def test_version_files(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            for text, want in ((b"A25E9E84CC1C4267D8FA64F3AB617170B71AEEB8\n", "a25e9e84cc1c4267d8fa64f3ab617170b71aeeb8"),
                               (b"2.1.0", "2.1.0"), (b"hello world", None), (b"x" * 500, None)):
                self.assertEqual(mj.marker_value(write(Path(tmp) / "v.txt", text)), want, text[:20])


if __name__ == "__main__":
    unittest.main()
