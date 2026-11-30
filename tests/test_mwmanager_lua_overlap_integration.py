"""Staged and deployed MWSE trees are fingerprinted together for user-facing overlap lines."""
import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import lua_fingerprint as LF  # noqa: E402

SAMPLE = '''
local function playClink(e)
    tes3.playSound({ sound = "item clink" })
end
event.register("playItemSound", playClink)
event.register("addSound", playClink)
'''


class StagedDeployedLuaOverlapTests(unittest.TestCase):
    def test_check_lua_overlaps_flags_staged_and_deployed_mods_and_logs_detail(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manager = root / "manager"
            game = root / "game"
            deployed = game / "Data Files" / "MWSE" / "mods" / "Character Sound Overhaul"
            staged = manager / "staging" / "plugins" / "ImpactSounds" / "MWSE" / "mods" / "Impact Sounds"
            deployed.mkdir(parents=True)
            staged.mkdir(parents=True)
            (deployed / "main.lua").write_text(SAMPLE, encoding="utf-8")
            (staged / "main.lua").write_text(SAMPLE, encoding="utf-8")
            cache = root / "cache"
            buf = io.StringIO()
            with redirect_stdout(buf):
                result = LF.check_lua_overlaps(manager, game, cache_dir=cache, log=True)
            self.assertGreaterEqual(len(result["conflicts"]), 1)
            hit = result["conflicts"][0]
            self.assertTrue(hit.get("message"))
            text = buf.getvalue()
            user = [line for line in text.splitlines() if not line.startswith("MWMANAGER-DETAIL:")]
            self.assertEqual(user, [hit["message"]])
            self.assertTrue(any(line.startswith("MWMANAGER-DETAIL:") for line in text.splitlines()))


if __name__ == "__main__":
    unittest.main()
