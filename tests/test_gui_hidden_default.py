"""GUI tests hide Tk windows unless MWMANAGER_TEST_SHOW_GUI=1."""
import os
import sys
import tkinter as tk
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class HiddenGuiTests(unittest.TestCase):
    def test_new_windows_are_parked_off_screen(self):
        self.assertNotEqual(os.environ.get("MWMANAGER_TEST_SHOW_GUI"), "1")
        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.update_idletasks()
        root.deiconify()
        root.update_idletasks()
        geometry = root.geometry()
        self.assertIn("+", geometry)
        parts = geometry.split("+")
        self.assertGreaterEqual(len(parts), 3)
        x, y = int(parts[1]), int(parts[2])
        self.assertTrue(abs(x) >= 10000 or abs(y) >= 10000, geometry)
        try:
            alpha = float(root.attributes("-alpha"))
        except tk.TclError:
            alpha = None
        if alpha is not None:
            self.assertEqual(alpha, 0)


if __name__ == "__main__":
    unittest.main()
