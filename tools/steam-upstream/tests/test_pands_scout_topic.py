"""Privileges & Services: the "scout's services" companion topic is hidden while companions warp
to the player."""
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
MOD = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite", "mwpluginpatches").replace("\\", "/")
pytestmark = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")


def test_scout_topic_hidden_only_while_companions_warp():
    script = r"""
package.loaded["suitelog"] = { info = function() end }
package.loaded["mwpluginpatches.config"] = { enabled = true }
event = { register = function() end }
tes3 = { event = setmetatable({}, { __index = function(_, k) return k end }) }
local cc = { enabled = true, warp = false }
package.loaded["mwcompanions.config"] = cc
package.loaded["mwcompanions.core"] = { attendMeHandlesWarping = function() return false end }
local ps = assert(loadfile([[@@MOD@@/patches/pandsfixes.lua]]))()
local function try(topic) local e = { passes = true, dialogue = { id = topic } } ps.onInfoFilter(e) return e.passes end
assert(try("scout's services"), "no warp: kept")
cc.warp = true
assert(not try("Scout's Services"), "warp on: hidden")
assert(try("little secret"), "other topics untouched")
print("ok")
"""
    out = subprocess.run(
        [LUAJIT, "-"],
        input=script.replace("@@MOD@@", MOD),
        capture_output=True,
        text=True,
        cwd=ROOT,
    )
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr
