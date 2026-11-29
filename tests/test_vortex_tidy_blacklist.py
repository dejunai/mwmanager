"""Tidy never touches Breezify; the exclusion list is generated when missing."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import vortex_tidy  # noqa: E402


class TidyBlacklistTests(unittest.TestCase):
    def test_starter_text_includes_breezify_and_built_in_patterns(self):
        text = vortex_tidy.blacklist_starter_text()
        self.assertIn("*Breezify*", text)
        self.assertIn("Morrowind Code Patch*", text)
        self.assertIn("NIFZER0EDIT*", text)

    def test_a_missing_file_is_created_with_breezify_and_existing_files_are_left_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "mwmanager_vortex_tidy_blacklist.txt"
            with mock.patch.object(vortex_tidy, "BLACKLIST_FILE", str(path)):
                self.assertFalse(path.exists())
                patterns = vortex_tidy.blacklist(create=True)
                self.assertTrue(path.is_file())
                self.assertIn("*Breezify*", path.read_text(encoding="utf-8"))
                self.assertTrue(any("Breezify" in pat for pat in patterns))
                original = path.read_text(encoding="utf-8")
                path.write_text("; user file\nMy Tool*\n", encoding="utf-8")
                again = vortex_tidy.blacklist(create=True)
                self.assertEqual(path.read_text(encoding="utf-8"), "; user file\nMy Tool*\n")
                self.assertIn("My Tool*", again)
                # Built-in MCP / NIFZER0EDIT stay in the returned patterns even when the file omits them
                self.assertTrue(any("Morrowind Code Patch" in pat for pat in again))

    def test_breezify_is_still_excluded_when_the_file_is_missing_and_not_created(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "missing.txt"
            with mock.patch.object(vortex_tidy, "BLACKLIST_FILE", str(path)):
                patterns = vortex_tidy.blacklist(create=False)
                self.assertFalse(path.exists())
                self.assertIn("*Breezify*", patterns)

    def test_an_author_prefixed_breezify_folder_matches_the_pattern(self):
        import fnmatch
        patterns = ["*Breezify*"]
        self.assertTrue(any(fnmatch.fnmatch("Vurt's Breezify V1.0 60580".casefold(), pat.casefold())
                            for pat in patterns))
        self.assertTrue(any(fnmatch.fnmatch("Breezify 1.0".casefold(), pat.casefold())
                            for pat in patterns))


if __name__ == "__main__":
    unittest.main()
