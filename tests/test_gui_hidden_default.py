"""GUI tests hide Tk windows unless MWMANAGER_TEST_SHOW_GUI=1."""
import os
import sys
import tkinter as tk
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# Matches tests.conftest.PARK_OFFSET (importing conftest as a module is brittle).
PARK_OFFSET = 10000


def _is_parked(win):
    win.update_idletasks()
    return abs(int(win.winfo_rootx())) >= PARK_OFFSET or abs(int(win.winfo_rooty())) >= PARK_OFFSET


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
        self.assertTrue(abs(x) >= PARK_OFFSET or abs(y) >= PARK_OFFSET, geometry)
        self.assertTrue(_is_parked(root), f"rootx={root.winfo_rootx()} rooty={root.winfo_rooty()}")

    def test_on_screen_geometry_is_kept_off_the_desktop(self):
        """Product and tests often set WxH+X+Y for the visible desktop (for
        example test_dialogs uses 800x600+200+120). That must not flash."""
        self.assertNotEqual(os.environ.get("MWMANAGER_TEST_SHOW_GUI"), "1")
        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.geometry("800x600+200+120")
        root.update()
        self.assertTrue(_is_parked(root), f"rootx={root.winfo_rootx()} rooty={root.winfo_rooty()} geom={root.geometry()}")
        self.assertEqual(root.winfo_width(), 800)
        self.assertEqual(root.winfo_height(), 600)
        # The requested on-screen offset is preserved, just shifted off the desktop.
        self.assertEqual(root.winfo_x(), 200 + PARK_OFFSET)
        self.assertEqual(root.winfo_y(), 120 + PARK_OFFSET)

    def test_theme_center_does_not_clamp_parked_windows_on_screen(self):
        """mwmanager_theme.center keeps real windows on the desktop; during the
        suite that clamp must not pull a parent-relative dialog back on screen."""
        from mwmanager_theme import center

        self.assertNotEqual(os.environ.get("MWMANAGER_TEST_SHOW_GUI"), "1")
        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.geometry("800x600+200+120")
        root.update()
        dialog = tk.Toplevel(root)
        self.addCleanup(dialog.destroy)
        dialog.geometry("400x300")
        center(dialog, root, 400, 300)
        dialog.update_idletasks()
        self.assertTrue(_is_parked(root), f"parent rootx={root.winfo_rootx()}")
        self.assertTrue(_is_parked(dialog), f"dialog rootx={dialog.winfo_rootx()} geom={dialog.geometry()}")
        centre_x = root.winfo_rootx() + root.winfo_width() // 2
        centre_y = root.winfo_rooty() + root.winfo_height() // 2
        self.assertLess(abs(dialog.winfo_rootx() + dialog.winfo_width() // 2 - centre_x), 30)
        self.assertLess(abs(dialog.winfo_rooty() + dialog.winfo_height() // 2 - centre_y), 40)


if __name__ == "__main__":
    unittest.main()
