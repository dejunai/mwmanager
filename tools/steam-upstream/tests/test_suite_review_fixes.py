"""Fixes and speedups from the suite review: mwguard's saved exempt list gains new suite names, F4 and sOK are spelled the
way MWSE spells them, the save-name validator does not double its prefix, plant lights pair once per cell and a
rest only dims again, mwcollide and mwstranded skip cells settled while they stayed loaded, the share finds its owner
once per opening, quick toggle builds its slot table once."""
import os
import re
import subprocess

import pytest

from test_mwguard import HARNESS as GUARD_HARNESS
from test_mwcompanions import run as run_companions
from test_plant_lights import BOOT as PLANT_BOOT

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
MODS = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite").replace("\\", "/")
pytestmark = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")


def lua(script, tmp_path):
    path = tmp_path / "t.lua"
    path.write_text(script, encoding="utf-8")
    out = subprocess.run([LUAJIT, str(path)], capture_output=True, text=True, cwd=ROOT, timeout=60)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr


def source(rel):
    with open(os.path.join(MODS, rel), encoding="utf-8") as f:
        return f.read()


# -- mwguard ----------------------------------------------------------------------------------------------

def test_saved_exempt_list_gains_new_suite_names_and_keeps_the_users(tmp_path):
    harness = GUARD_HARNESS.replace("c.enabled = ENABLED", "c.enabled = ENABLED; c.exemptMods = { 'MyMod' }")
    lua("ENABLED = true\nMODS = [[" + MODS + "]]\n" + harness + r'''
local function from(path) return load("return function() end", "@C:\\Game\\Data Files\\MWSE\\mods\\" .. path)() end
local newer = from("mwsuite\\mwquicktoggle\\main.lua")     -- not in the old saved list
event.register("simulate", newer)
assert(registry.simulate[1] == newer, "a suite mod added after the list was saved is measured")
local mine = from("MyMod\\main.lua")                        -- the user's own addition
event.register("simulate", mine)
assert(registry.simulate[2] == mine, "the user's own exempt entry was dropped")
local other = from("randommod\\main.lua")
event.register("simulate", other)
assert(registry.simulate[3] ~= other, "an unlisted mod must still be wrapped")
print("ok")
''', tmp_path)


# -- names MWSE spells one way ----------------------------------------------------------------------------

def test_exitguard_uses_scanCode_F4_and_saveguard_gmst_sOK():
    exitguard = source("mwexitguard/main.lua")
    assert "scanCode.F4" in exitguard and "scanCode.f4" not in exitguard
    saveguard = source("mwsaveguard/main.lua")
    assert "tes3.gmst.sOK" in saveguard and not re.search(r"gmst\.sOk\b", saveguard)


def test_validator_does_not_double_the_saves_prefix(tmp_path):
    lua(r'''
package.path = [[''' + MODS + r'''/?.lua;]] .. package.path
local v = require("mwsaveguard.validator")
local present = {}
lfs = { fileexists = function(p) return present[p] == true end }
present["saves\\Slot.ess"] = true
assert(v.resolveSavePath("Saves\\Slot") == "saves\\Slot.ess", v.resolveSavePath("Saves\\Slot"))
assert(v.resolveSavePath("SAVES\\Slot.ess") == "saves\\Slot.ess")
assert(v.resolveSavePath("Slot") == "saves\\Slot.ess")
present["saves\\Slot.ess"] = nil
present["saves\\Other.ess"] = true
assert(v.resolveSavePath("Saves\\sub\\Other") == "saves\\Other.ess")
print("ok")
''', tmp_path)


# -- plant lights -----------------------------------------------------------------------------------------

def run_plants(script):
    boot = PLANT_BOOT.replace("@@MOD@@", MODS + "/mwpluginpatches")
    boot = boot.replace('info = function() end', 'info = function(...) logs[#logs + 1] = string.format(...) end')
    out = subprocess.run([LUAJIT, "-"], input="logs = {}\n" + boot + script, capture_output=True, text=True, cwd=ROOT)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr


def test_a_rest_only_dims_again_from_the_pairs_and_an_unpaired_pick_logs_nothing():
    run_plants(r"""
patch.PLANT_LIMIT = 0                                    -- a busy cell: the designers' light is dimmed
assert(patch.init())
world = { cave }
handlers.cellChanged()
local scans = 0
local scan = cave.iterateReferences
cave.iterateReferences = function(...) scans = scans + 1 return scan(...) end
m1.data.GH = 1
handlers.calcRestInterrupt()
assert(scans == 0, "a rest scanned the cell again")
assert(math.abs(glow.light.dimmer - 2 / 3) < 1e-6, "the rest dims from the cached pairs")
m1.data.GH = nil
handlers.calcRestInterrupt()
assert(glow.light.dimmer == 1, "regrown by the rest: back to full")
local before = #logs
berry.data.GH = 1
handlers.activate({ target = berry }) nextFrame()
for i = before + 1, #logs do assert(not logs[i]:find("no cluster light"), logs[i]) end
print("ok")
""")


def test_pairing_by_grid_matches_the_plain_radius_test():
    run_plants(r"""
patch.PLANT_LIMIT = 0                                    -- a busy cell: the designers' light is dimmed
assert(patch.init())
local L = lamp("bc mushroom 128", 0, 0)
local near = { herb("h", 160, 0), herb("h", -100, -100), herb("h", 0, -160) }
local far = { herb("h", 161, 0), herb("h", -150, -150), herb("h", 320, 320) }
local refs = { L }
for _, h in ipairs(near) do refs[#refs + 1] = h end
for _, h in ipairs(far) do refs[#refs + 1] = h end
world = { cellOf(refs) }
handlers.cellChanged()
for _, h in ipairs(far) do h.data.GH = 1 end
handlers.calcRestInterrupt()
assert(L.light.dimmer == 1, "herbs beyond 160 are not this light's")
near[1].data.GH = 1
handlers.calcRestInterrupt()
assert(math.abs(L.light.dimmer - 2 / 3) < 1e-6, "a herb exactly 160 away is")
near[2].data.GH = 1 near[3].data.GH = 1
handlers.calcRestInterrupt()
assert(L.light.dimmer == 0)
print("ok")
""")


# -- mwcollide / mwstranded: settled cells are skipped ---------------------------------------------------

SETTLE_COMMON = r'''
package.path = [[@@MODS@@/?.lua;]] .. package.path
handlers, queue = {}, {}
event = { register = function(name, fn) handlers[name] = fn end }
timer = { delayOneFrame = function(fn) queue[#queue + 1] = fn end }
function flush() local q = queue queue = {} for _, fn in ipairs(q) do fn() end end
table.size = function(t) local n = 0 for _ in pairs(t) do n = n + 1 end return n end
tes3 = { event = setmetatable({}, { __index = function(_, k) return k end }),
  objectType = { npc = "npc", creature = "crea", door = "door" } }
tes3.vector3 = nil
tes3vector3 = { new = function(x, y, z) return { x = x, y = y, z = z } end }
mwse = { mcm = {}, log = function() end }
scans = 0
local function ref(id, x, y, z)
  local r = { object = { id = id }, position = { x = x, y = y, z = z }, startingPosition = { x = x, y = y, z = z },
    disabled = false, deleted = false }
  function r:disable() self.disabled = true end
  function r:enable() self.disabled = false end
  return r
end
function makeCell(interior, id, refs)
  return { isInterior = interior, id = id, editorName = id, gridX = 1, gridY = 2,
    iterateReferences = function() scans = scans + 1 local i = 0 return function() i = i + 1 return refs[i] end end }
end
thing = ref("Crate_01", 10, 20, 30)
'''


def test_mwcollide_scans_a_settled_cell_once_until_a_switch_a_reload_or_an_unload(tmp_path):
    lua(SETTLE_COMMON.replace("@@MODS@@", MODS) + r'''
CFG = { enabled = true, spread = false, log = false }
mwse.loadConfig = function(name, d)
  if name == "mwcollide" then return CFG end
  return { generated = "t", cells = { ["dark room"] = { { id = "Crate_01", pos = { 10, 20, 30 }, from = "A.esp",
    kept = "B.esp", keptObject = "Crate_01" } } } }
end
local cell = makeCell(true, "Dark Room", { thing })
active = { cell }
tes3.getActiveCells = function() return active end
tes3.player = { data = {}, cell = cell }
require("mwcollide.main")
handlers.initialized()
handlers.cellChanged() flush()
assert(thing.disabled and scans == 1, "hidden on the first pass")
handlers.cellChanged() flush()
assert(scans == 1, "a settled cell was scanned again: " .. scans)
CFG.enabled = false
handlers.cellChanged() flush()
assert(scans == 2 and not thing.disabled, "a switch change settles it again")
CFG.enabled = true
handlers.loaded() flush()
assert(scans == 3 and thing.disabled, "a loaded game starts over")
active = {}
handlers.cellChanged() flush()
active = { cell }
handlers.cellChanged() flush()
assert(scans == 4, "a cell that unloaded is scanned when it loads again: " .. scans)
print("ok")
''', tmp_path)


def test_mwstranded_scans_a_settled_interior_once_until_a_switch_a_reload_or_an_unload(tmp_path):
    lua(SETTLE_COMMON.replace("@@MODS@@", MODS) + r'''
CFG = { enabled = true, move = true, hide = true, log = false }
mwse.loadConfig = function(name, d)
  if name == "mwstranded" then return CFG end
  return { generated = "t", cells = { ["dark room"] = { objects = { { id = "Crate_01", pos = { 10, 20, 30 },
    action = "hide", from = "A.esp" } } } } }
end
local cell = makeCell(true, "Dark Room", { thing })
active = { cell }
tes3.getActiveCells = function() return active end
tes3.player = { data = {}, cell = cell }
require("mwstranded.main")
handlers.initialized()
handlers.cellChanged() flush()
assert(thing.disabled and scans == 1, "hidden on the first pass")
handlers.cellChanged() flush()
assert(scans == 1, "a settled interior was scanned again: " .. scans)
CFG.enabled = false
handlers.cellChanged() flush()
assert(scans == 2 and not thing.disabled, "a switch change settles it again")
CFG.enabled = true
handlers.loaded() flush()
assert(scans == 3 and thing.disabled, "a loaded game starts over")
active = {}
handlers.cellChanged() flush()
active = { cell }
handlers.cellChanged() flush()
assert(scans == 4, "an interior that unloaded is scanned when it loads again: " .. scans)
print("ok")
''', tmp_path)


# -- share ----------------------------------------------------------------------------------------------

def test_share_finds_its_owner_once_per_opening(tmp_path):
    lua(r'''
package.loaded["mwcompanions.config"] = { enabled = true, shareEquipped = true }
package.loaded["suitelog"] = { info = function() end }
handlers = {}
event = { register = function(name, fn) handlers[name] = fn end }
tes3 = { event = setmetatable({}, { __index = function(_, k) return k end }) }
local share = assert(loadfile([[''' + MODS + r'''/mwcompanions/share.lua]]))()
share.register()
local lookups = 0
local jiub = { mobile = {} }
local menu = { getPropertyInt = function() return 0 end,
  getPropertyObject = function() lookups = lookups + 1 return jiub end }
for _ = 1, 50 do assert(share.owner(menu) == jiub) end
assert(lookups == 1, "looked up per tile: " .. lookups)
local other = { mobile = {} }
jiub = other
handlers.uiActivated()                                     -- opened again, maybe for someone else
assert(share.owner(menu) == other and lookups == 2)
handlers.menuExit()
assert(share.owner(menu) == other and lookups == 3, "closing drops it")
print("ok")
''', tmp_path)


# -- quick toggle -----------------------------------------------------------------------------------------

def test_quick_toggle_builds_its_slot_table_once_and_again_after_a_menu_closes(tmp_path):
    lua(r'''
package.path = [[''' + MODS + r'''/mwquicktoggle/?.lua;]] .. package.path
local handlers = {}
event = { register = function(name, fn, opts)
  handlers[name] = handlers[name] or {}
  handlers[name][opts and opts.priority or 0] = fn
end }
include = function() return nil end
mwse = { loadConfig = function(_, d) d.enabled = true return d end, saveConfig = function() end, mcm = {} }
timer = { delayOneFrame = function() end }
local bindings, builds, asked = {}, 0, {}
for i = 1, 10 do bindings[i] = { code = i + 1, device = 0 } end
bindings[2] = { code = 1, device = 1 }                    -- mouse button 1
tes3 = { keybind = {}, objectType = { weapon = 1, armor = 2, clothing = 3, light = 4 }, quickKeyType = { item = 1 }, mobilePlayer = {},
  menuMode = function() return false end, worldController = { inputController = {} },
  player = { data = {}, object = {} },
  getInputBinding = function(i) builds = builds + 1 return bindings[i] end,
  getQuickKey = function(p) asked[#asked + 1] = p.slot end }
for i = 1, 10 do tes3.keybind["quick" .. i] = i end
require("main")
local function key(code) handlers.keyDown[9999]({ keyCode = code }) end
for _ = 1, 20 do key(2) end                               -- slot 1's key
assert(builds == 10, "the bindings were read " .. builds .. " times, not once")
assert(#asked == 20 and asked[1] == 1)
asked = {}
key(1) assert(#asked == 0, "the mouse button's code is not a keyboard key")
handlers.mouseButtonDown[9999]({ button = 1 }) assert(asked[1] == 2, "mouse button 1 is slot 2")
bindings[3] = { code = 40, device = 0 }                  -- rebound in the Controls menu
asked = {}
key(40) assert(#asked == 0, "the table is only rebuilt when a menu closes")
handlers.menuExit[0]()
key(40) assert(asked[1] == 3, "rebuilt after the menu closed")
key(4) assert(#asked == 1, "the old key of slot 3 is gone")
print("ok")
''', tmp_path)


# -- mwcompanions: one recovery timer per collapsed actor ---------------------------------------------------

def test_a_collapsed_companion_has_one_recovery_timer_pending():
    run_companions(r"""
on("resilient")
timer.active, timer.expired = 0, 1
local made = {}
timer.start = function(p)
  local t = { p = p, state = 0, cancel = function(self) self.state = 1 end }
  made[#made + 1] = t
  return t
end
local f = actor("f", { package = "follow" })
local enemy = actor("enemy"); enemy.actionData.target = f
f.hostileActors = { enemy }
handlers.damage({ mobile = f, attacker = enemy, damage = 150 })
check(#made == 1 and made[1].p.callback == "mwcompanions:recover", "the collapse starts one timer")
handlers.mobileActivated({ reference = f.reference })
check(#made == 1, "coming into a cell while it is pending adds none: " .. #made)
tes3.mobilePlayer.inCombat = true
tes3.mobilePlayer.hostileActors = { enemy }             -- a real enemy holds the recovery
handlers["timer:mwcompanions:recover"]({ timer = { data = made[1].p.data } })
check(#made == 2 and made[2].p.duration == 3, "the retry is the one pending timer")
handlers.mobileActivated({ reference = f.reference })
check(#made == 2, "still one")
made[2].state = 1                                        -- MWSE cancelled it on a load
handlers.mobileActivated({ reference = f.reference })
check(#made == 3, "with none pending the re-arm adds one")
""")
