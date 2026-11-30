"""plan_mod must not apply a move whose destination would exceed Windows MAX_PATH."""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mwdialog_offlayout as OL  # noqa: E402
import mwmanager_install as ext  # noqa: E402
import mwmanager_upstream  # noqa: E402
import py_compat  # noqa: E402


class PlanModMaxPathGuard(unittest.TestCase):
    def setUp(self):
        tmp = py_compat.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.manager = root / "manager"
        self.staging = root / "staging"
        self.mod = self.staging / "Long Pack"
        self.mod.mkdir(parents=True)
        # An OpenMW script beside a Morrowind plugin: tidy sets the script aside under Off/<plugin>/OpenMW,
        # which lengthens the path (the vestiges failure was this kind of set-aside).
        (self.mod / "hello.omwscripts").write_text("script", encoding="utf-8")
        (self.mod / "Dummy.esp").write_bytes(b"ESP")
        (self.manager / "outputs").mkdir(parents=True)

    def _plan(self):
        with mwmanager_upstream.use_manager_dir(str(self.manager)):
            return ext.plan_mod(str(self.mod))

    def _lengthening_moves(self, plan):
        found = []
        for src, dst, why in plan:
            if not dst:
                continue
            if os.path.normcase(os.path.abspath(src)) == os.path.normcase(os.path.abspath(dst)):
                continue
            if len(os.path.abspath(dst)) > len(os.path.abspath(src)):
                found.append((src, dst, why))
        return found

    def test_an_openmw_set_aside_is_planned_when_the_destination_fits(self):
        plan = self._plan()
        moved = self._lengthening_moves(plan)
        self.assertTrue(moved, plan)
        _src, dst, _why = max(moved, key=lambda item: len(os.path.abspath(item[1])))
        self.assertIn("%sOff%s" % (os.sep, os.sep), os.path.abspath(dst))
        self.assertFalse(OL.too_long(dst))

    def test_a_move_that_would_exceed_max_path_is_left_in_place_and_listed(self):
        planned = self._lengthening_moves(self._plan())
        self.assertTrue(planned)
        src, dst, _why = max(planned, key=lambda item: len(os.path.abspath(item[1])) - len(os.path.abspath(item[0])))
        gap = len(os.path.abspath(dst)) - len(os.path.abspath(src))
        self.assertGreater(gap, 4)
        limit = len(os.path.abspath(src)) + gap // 2
        with mock.patch.object(OL, "MAX_PATH_CHARS", limit):
            plan = self._plan()
        self.assertFalse(self._lengthening_moves(plan), plan)
        self.assertTrue(Path(src).is_file())
        listed = [(a, b, why) for a, b, why in plan
                  if b and os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))]
        self.assertEqual(len(listed), 1, plan)
        self.assertEqual(os.path.basename(listed[0][0]), "max_path_too_long.txt")
        self.assertIn("not moved", listed[0][2])
        with mwmanager_upstream.use_manager_dir(str(self.manager)):
            failed = ext.apply(plan, str(self.staging))
        self.assertEqual(failed, [])
        self.assertTrue(Path(src).is_file())
        self.assertFalse(Path(dst).exists())
        listing = Path(listed[0][0])
        self.assertTrue(listing.is_file())
        self.assertIn(os.path.basename(src), listing.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
