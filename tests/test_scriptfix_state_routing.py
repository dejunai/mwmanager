"""Scriptfix's report and the patch-inputs record stay out of the game install under MWManager: they go to its
outputs and its own folder. Outside a game folder every other state file keeps the path upstream gives it
(tests/test_stress28_round4.py covers game folders)."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import mwmanager_upstream  # noqa: E402


class StateRouting(unittest.TestCase):
    def test_new_upstream_files_go_to_mwmanagers_folders(self):
        with tempfile.TemporaryDirectory() as temp, mwmanager_upstream.use_manager_dir(Path(temp) / "manager") as scanner:
            import mwdialog_paths as MP
            import mwdialog_scriptfix
            game = str(Path(temp) / "not-an-install")
            os.mkdir(game)
            report = mwdialog_scriptfix.write_report(game, {}, {}, "flag", dry_run=False)
            self.assertEqual(report, os.path.join(scanner.OUTPUT_DIR, "mwdialog_scriptfix_report.txt"))
            self.assertIn("--scriptfix", Path(report).read_text(encoding="utf-8"))
            self.assertEqual(os.listdir(game), [])
            inputs = MP.state_path(game, "mwdialog_patch_inputs.json")
            self.assertEqual(inputs, os.path.join(scanner.MANAGER_DIR, "mwdialog_patch_inputs.json"))
            self.assertEqual(MP.state_path(game, "mwdialog_load_order.txt"), os.path.join(game, "mwdialog_load_order.txt"))


if __name__ == "__main__":
    unittest.main()
