"""A missing MWSE core folder is reported as a loud MWSE-guards-deferred warning."""
import io
import sys
import tempfile
import types
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import mwmanager  # noqa: E402


class MwseGuardsDeferredTests(unittest.TestCase):
    def test_missing_mwse_folder_warns_on_stderr_and_does_not_install(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp) / "Data Files"
            data.mkdir()
            args = types.SimpleNamespace(data_dir=str(data), dry_run=False)
            err, out = io.StringIO(), io.StringIO()
            with redirect_stderr(err), redirect_stdout(out):
                code = mwmanager.install_mwse_lua_guards(args)
        self.assertEqual(code, 0)
        shown = err.getvalue()
        self.assertIn("WARNING: MWSE-guards-deferred", shown)
        self.assertIn("was not installed", shown)
        self.assertNotIn("MWSE-guards-deferred", out.getvalue())


if __name__ == "__main__":
    unittest.main()
