"""Staged and deployed MWSE trees are fingerprinted together for overlap lines."""
import io
from contextlib import redirect_stdout
from pathlib import Path

import lua_fingerprint as LF


SAMPLE = '''
local function playClink(e)
    tes3.playSound({ sound = "item clink" })
end
event.register("playItemSound", playClink)
event.register("addSound", playClink)
'''


def test_check_lua_overlaps_flags_staged_and_deployed_mods_and_logs_detail(tmp_path):
    manager = tmp_path / "manager"
    game = tmp_path / "game"
    deployed = game / "Data Files" / "MWSE" / "mods" / "Character Sound Overhaul"
    staged = manager / "staging" / "plugins" / "ImpactSounds" / "MWSE" / "mods" / "Impact Sounds"
    deployed.mkdir(parents=True)
    staged.mkdir(parents=True)
    (deployed / "main.lua").write_text(SAMPLE, encoding="utf-8")
    (staged / "main.lua").write_text(SAMPLE, encoding="utf-8")
    cache = tmp_path / "cache"
    buf = io.StringIO()
    with redirect_stdout(buf):
        result = LF.check_lua_overlaps(manager, game, cache_dir=cache, log=True)
    assert len(result["conflicts"]) >= 1
    hit = result["conflicts"][0]
    assert hit.get("message")
    text = buf.getvalue()
    user = [line for line in text.splitlines() if not line.startswith(LF.DETAIL_PREFIX)]
    assert user == [hit["message"]]
    assert any(line.startswith(LF.DETAIL_PREFIX) for line in text.splitlines())
