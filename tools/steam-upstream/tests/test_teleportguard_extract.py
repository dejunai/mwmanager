"""mwteleportguard: a dialogue result with two PositionCell lines defers the last one (where the player would end up)."""
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
MOD = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite", "mwteleportguard").replace("\\", "/")
pytestmark = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")

SCRIPT = r"""
local handlers, ran, moved = {}, {}, {}
event = { register = function(name, fn) handlers[name] = fn end }
package.preload["suitelog"] = function() return { info = function() end } end
package.preload["mwteleportguard.config"] = function()
  return { enabled = true, fadeTransition = false, forceGoodbye = false, logToMWSE = false }
end
package.preload["mwteleportguard.missingDoors"] = function() return {} end
tes3 = {
  event = setmetatable({}, { __index = function(_, k) return k end }),
  player = {},
  runLegacyScript = function(p) ran[#ran + 1] = p.command end,
  positionCell = function(p) moved[#moved + 1] = p.cell end,
}
tes3ui = { findMenu = function() return {} end }
tes3vector3 = { new = function(x, y, z) return { x = x, y = y, z = z } end }
timer = { simulate = "simulate", frame = { delayOneFrame = function(fn) fn() end }, delayOneFrame = function(fn) fn() end }
assert(loadfile("MOD/main.lua"))()
handlers.initialized()
local e = { reference = { id = "guide" }, command =
  'Journal "q" 10\nPlayer->PositionCell 1 2 3 0 "Balmora"\nPlayer->PositionCell 4 5 6 0 "Vivec, Arena"\n' }
handlers.infoResponse(e)
assert(e.block == true)
assert(#ran == 1 and ran[1]:find('Journal "q" 10', 1, true) and not ran[1]:lower():find("positioncell"), ran[1])
handlers.menuExit()
assert(#moved == 1 and moved[1] == "Vivec, Arena", tostring(moved[1]))
print("ok")
"""


def test_two_teleports_defer_the_last():
    r = subprocess.run([LUAJIT, "-"], input=SCRIPT.replace("MOD/", MOD + "/"), capture_output=True, text=True,
                       cwd=ROOT)
    assert r.returncode == 0 and r.stdout.strip().endswith("ok"), r.stdout + r.stderr
