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
  getCell = function(p) local known = { Balmora = true, ["Vivec, Arena"] = true }; return known[p.id] and { id = p.id } or nil end,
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


def test_another_actors_positioncell_is_not_taken_for_the_player():
    script = SCRIPT.split("local e = {")[0] + r"""
local e = { reference = { id = "guide" }, command = 'FakePlayer->PositionCell 1 2 3 0 "Balmora"' }
handlers.infoResponse(e)
assert(e.block ~= true, "FakePlayer is not the player")
print("ok")
"""
    r = subprocess.run([LUAJIT, "-"], input=script.replace("MOD/", MOD + "/"), capture_output=True, text=True,
                       cwd=ROOT)
    assert r.returncode == 0 and r.stdout.strip().endswith("ok"), r.stdout + r.stderr


def test_a_placeatpc_after_the_teleport_runs_at_the_new_place():
    script = SCRIPT.split("local e = {")[0] + r"""
local e = { reference = { id = "guide" }, command =
  'Journal "q" 10\nPlayer->PositionCell 1 2 3 0 "Balmora"\nPlaceAtPC "gold_001" 1 0 0\n' }
handlers.infoResponse(e)
assert(e.block == true)
assert(#ran == 1 and ran[1]:find('Journal "q" 10', 1, true) and not ran[1]:find("PlaceAtPC", 1, true), ran[1])
handlers.menuExit()
assert(#moved == 1 and moved[1] == "Balmora")
assert(#ran == 2 and ran[2]:find("PlaceAtPC", 1, true), "placed after the move: " .. tostring(ran[2]))
print("ok")
"""
    r = subprocess.run([LUAJIT, "-"], input=script.replace("MOD/", MOD + "/"), capture_output=True, text=True,
                       cwd=ROOT)
    assert r.returncode == 0 and r.stdout.strip().endswith("ok"), r.stdout + r.stderr


def _run_after_setup(body):
    script = SCRIPT.split("local e = {")[0] + body
    return subprocess.run([LUAJIT, "-"], input=script.replace("MOD/", MOD + "/"), capture_output=True, text=True,
                          cwd=ROOT)


def test_an_unquoted_cell_name_loses_its_trailing_spaces():
    r = _run_after_setup(r"""
local e = { reference = { id = "guide" }, command = 'Player->PositionCell 1 2 3 0 Balmora   ' }
handlers.infoResponse(e)
assert(e.block == true)
handlers.menuExit()
assert(moved[1] == "Balmora", "[" .. tostring(moved[1]) .. "]")
print("ok")
""")
    assert r.returncode == 0 and r.stdout.strip().endswith("ok"), r.stdout + r.stderr


def test_an_unknown_cell_is_left_to_the_game():
    r = _run_after_setup(r"""
local e = { reference = { id = "guide" }, command = 'Journal "q" 10\nPlayer->PositionCell 1 2 3 0 "Balmorra"' }
handlers.infoResponse(e)
assert(e.block ~= true and #ran == 0, "not intercepted")
print("ok")
""")
    assert r.returncode == 0 and r.stdout.strip().endswith("ok"), r.stdout + r.stderr


def test_a_failing_command_still_blocks_the_engine_teleport():
    r = _run_after_setup(r"""
tes3.runLegacyScript = function() error("bad script") end
local e = { reference = { id = "guide" }, command = 'Journal "q" 10\nPlayer->PositionCell 1 2 3 0 "Balmora"' }
handlers.infoResponse(e)
assert(e.block == true, "blocked even though the commands failed")
handlers.menuExit()
assert(moved[1] == "Balmora")
print("ok")
""")
    assert r.returncode == 0 and r.stdout.strip().endswith("ok"), r.stdout + r.stderr
