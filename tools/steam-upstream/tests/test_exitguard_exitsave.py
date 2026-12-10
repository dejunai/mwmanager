"""mwexitguard Save Before Exiting: every Exit Guard exit saves to a time-stamped exitsave_<date-time> first when the switch is on; a save that
doesn't go through (a save handler held or blocked it) asks before exiting instead of quitting unsaved."""
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
GUARD = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite", "mwexitguard").replace("\\", "/")
needs_luajit = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")

BOOT = r"""
calls, handlers, boxes = {}, {}, {}
saveResult, mainMenu, dead = true, false, false
os.date = function(f) return (f:gsub("%%%a", "X")) end   -- every stamp field reads X
SAVE = "save:exitsave_XXX-XXX:Exit Save (X/X/X X:X:X)"
local function rec(s) calls[#calls + 1] = s end
package.loaded["suitelog"] = { info = function() end }
package.loaded["mwexitguard.config"] = @@CONFIG@@
package.loaded["mwexitguard.exit"] = { now = function(reason) rec("exit:" .. reason) end }
package.loaded["mwexitguard.newgame"] = { init = function() end }
event = { register = function(name, fn) handlers[name] = fn end }
mwseLogs = {}
mwse = { log = function(f, ...) mwseLogs[#mwseLogs + 1] = string.format(f, ...) end }
tes3ui = { registerID = function(s) return s end }
tes3 = {
  scanCode = { F4 = 62 }, gmst = {},
  findGMST = function() return nil end,
  onMainMenu = function() return mainMenu end,
  messageBox = function(t) boxes[#boxes + 1] = t end,
  saveGame = function(p) rec("save:" .. p.file .. ":" .. p.name) return saveResult end,
}
tes3.player = {}
tes3.mobilePlayer = setmetatable({}, { __index = function(_, k) if k == "isDead" then return dead end end })
assert(loadfile([[@@GUARD@@/main.lua]]))()
handlers.initialized()
function altF4() return handlers.keyDown({ keyCode = 62, isAltDown = true }) end
function seq() return table.concat(calls, ",") end
"""


def run(script, config="{ enabled = true, enableAltF4 = true, skipConfirmation = true, exitSave = true }"):
    script = BOOT.replace("@@CONFIG@@", config).replace("@@GUARD@@", GUARD) + script
    out = subprocess.run([LUAJIT, "-"], input=script, capture_output=True, text=True, cwd=ROOT)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr


@needs_luajit
def test_saves_then_exits():
    run(r"""
altF4()
assert(seq() == SAVE .. ",exit:Exit Guard", seq())
print("ok")
""")


@needs_luajit
def test_a_save_that_did_not_go_through_asks_first():
    run(r"""
saveResult = false
altF4()
assert(seq() == SAVE and #boxes == 1, seq())
boxes[1].callback({ button = 1 })            -- Cancel: still running
assert(seq() == SAVE, seq())
boxes[1].callback({ button = 0 })            -- Exit without saving
assert(calls[#calls]:find("^exit:"), seq())
print("ok")
""")


@needs_luajit
def test_no_save_from_the_main_menu_or_when_dead_or_switched_off():
    run(r"""
mainMenu = true altF4()
mainMenu, dead = false, true altF4()
assert(seq() == "exit:Exit Guard,exit:Exit Guard", seq())
print("ok")
""")
    run(r"""
altF4()
assert(seq() == "exit:Exit Guard", seq())
print("ok")
""", config="{ enabled = true, enableAltF4 = true, skipConfirmation = true }")


@needs_luajit
def test_no_save_during_character_creation_and_saves_are_noted_in_mwse_log():
    run(r"""
charGen = 10
tes3.findGlobal = function(id) assert(id == "CharGenState") return { value = charGen } end
altF4()
assert(seq() == "exit:Exit Guard", seq())
assert(mwseLogs[#mwseLogs]:find("character creation", 1, true))
charGen = -1
altF4()
assert(seq() == "exit:Exit Guard," .. SAVE .. ",exit:Exit Guard", seq())
assert(mwseLogs[#mwseLogs]:find("Exit save written: exitsave_", 1, true))
print("ok")
""")


PRUNE = r"""
files = { "exitsave_20261201-100000.ess", "exitsave_20261203-100000.ess", "exitsave_20261202-100000.ess",
          "sss_1.ess", "quicksave.ess", "exitsave.ess", "my exitsave_x.ess", "exitsave_000-manual.ess" }
removed = {}
lfs = { dir = function(d) assert(d == "Saves") local i = 0 return function() i = i + 1 return files[i] end end }
os.remove = function(p) removed[#removed + 1] = p return true end
"""


@needs_luajit
def test_keeps_only_the_newest_exit_saves_after_writing_one():
    run(PRUNE + r"""
altF4()
assert(seq() == SAVE .. ",exit:Exit Guard", seq())
assert(#removed == 1 and removed[1] == "Saves\\exitsave_20261201-100000.ess", table.concat(removed, ","))
print("ok")
""", config="{ enabled = true, enableAltF4 = true, skipConfirmation = true, exitSave = true, exitSaveKeep = 2 }")


@needs_luajit
def test_nothing_is_pruned_when_the_save_did_not_go_through():
    run(PRUNE + r"""
saveResult = false
altF4()
assert(#removed == 0, table.concat(removed, ","))
print("ok")
""", config="{ enabled = true, enableAltF4 = true, skipConfirmation = true, exitSave = true, exitSaveKeep = 1 }")


@needs_luajit
def test_an_empty_exit_gmst_does_not_turn_every_message_box_into_exit():
    run(r"""
tes3.findGMST = function() return { value = "" } end
local registered = 0
local function box(text)
  return { findChild = function(_, id)
    if id == "MenuMessage_message" then return { text = text } end
    if id == "MenuMessage_button_0" then return { register = function() registered = registered + 1 end } end
  end, children = {} }
end
handlers.uiActivated({ element = box("Do you want to rest?") })
assert(registered == 0, "an unrelated message box is left alone")
handlers.uiActivated({ element = box("Are you sure you want to exit?") })
assert(registered == 1)
print("ok")
""")


def test_mcm_warns_that_saves_named_like_exit_saves_are_deleted():
    with open(os.path.join(GUARD, "mcm.lua"), encoding="utf-8") as f:
        mcm = f.read()
    assert "a save you name yourself like an exit save (exitsave_ followed by a date and time)" in mcm
