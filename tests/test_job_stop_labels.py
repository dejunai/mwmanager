"""Stop and Force stop say that stop pauses and Resume continues."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mwmanager_workflow


class JobStopLabelTests(unittest.TestCase):
    def test_labels_say_stop_pauses_and_resume_continues(self):
        source = Path(mwmanager_workflow.__file__).read_text(encoding="utf-8")
        self.assertIn('text="Stop (pauses; Resume continues)"', source)
        self.assertIn('text="Force stop (pauses; Resume continues)"', source)
        self.assertNotIn('text="Stop after current operation"', source)
        self.assertNotIn('text="Force stop"', source.replace(
            'text="Force stop (pauses; Resume continues)"', ""))


if __name__ == "__main__":
    unittest.main()
