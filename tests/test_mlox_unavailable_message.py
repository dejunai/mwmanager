"""mlox detail is chosen before no_mlox_rules is set, so a failed ensure is not called a user disable."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _block_after(path, marker, size=900):
    source = path.read_text(encoding="utf-8")
    start = source.index(marker)
    return source[start:start + size]


class MloxDetailTests(unittest.TestCase):
    def test_init_evaluates_detail_before_setting_the_flag(self):
        block = _block_after(ROOT / "mwmanager_init.py", "if not ensure_mlox_rules(game_dir")
        requested = "requested = getattr(args, " + chr(34) + "no_mlox_rules" + chr(34) + ", False)"
        # Use a normal string below via unicode escapes so this file is easy to write.
        self.assertLess(block.index('requested = getattr(args, "no_mlox_rules", False)'),
                        block.index("args.no_mlox_rules = True"))
        self.assertIn("unavailable; initialization can continue", block)
        self.assertIn("disabled by request", block)

    def test_overrides_warn_before_setting_the_flag(self):
        block = _block_after(ROOT / "mwmanager_overrides.py", "if not ensure_mlox_rules(game_dir")
        self.assertLess(block.index('requested = getattr(args, "no_mlox_rules", False)'),
                        block.index("args.no_mlox_rules = True"))
        self.assertIn("mlox rules unavailable; sorting will lack those rules.", block)
        after = block[block.index("args.no_mlox_rules = True"):]
        self.assertIn('if not getattr(args, "no_mlox_rules", False):', after)


if __name__ == "__main__":
    unittest.main()
