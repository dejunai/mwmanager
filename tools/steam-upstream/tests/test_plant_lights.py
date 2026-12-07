"""mwpluginpatches plant lights: each meshless light of radius under 512 in the loaded cells is dimmed by the share of
the herbs within 160 still unpicked, back up as they regrow; a GH pick (activate, blocked) is seen one frame later;
it does not start while Harvest Lights is on. In an exterior every plant carries its own light whatever the count, and a
plant ref gone dead when its cell unloaded does not stop the next rebuild."""
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
MOD = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite", "mwpluginpatches").replace("\\", "/")
pytestmark = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")

BOOT = r"""
handlers, saved, hlOn, daysPassed = {}, nil, false, 0
logCount = 0
package.loaded["suitelog"] = { info = function() logCount = logCount + 1 end }
package.loaded["mwpluginpatches.config"] = { enabled = true, plantLightsEnabled = true,
  graphicHerbalismRespawnEnabled = true, herbRespawnDays = 30,
  isGraphicHerbalismActive = function() return true end }
event = { register = function(n, f) handlers[n] = f end }
lfs = { fileexists = function(p) return hlOn and p:find("HarvestLights", 1, true) ~= nil end }
ghLists = { whitelist = {}, blacklist = {} }
mwse = { loadConfig = function(name)
    if name == "HarvestLights" then return { enabled = true } end
    if name == "graphicHerbalism" then return ghLists end
    return saved
  end,
  saveConfig = function(_, t) saved = t end }
local function vec(x, y) return { x = x, y = y, z = 0,
  distance = function(a, b) return math.sqrt((a.x - b.x) ^ 2 + (a.y - b.y) ^ 2) end } end
local CONT, LIGHT = 1, 2
function herb(id, x, y, script)
  local o = { id = id, objectType = CONT, organic = true, script = script }
  local scene = {
    effectsUpdated = 0, detached = {},
    updateEffects = function(self) self.effectsUpdated = self.effectsUpdated + 1 end,
    detachChild = function(self, child)
      self.detached[#self.detached + 1] = child
      if type(child) == "table" then child.parent = nil; child.parentNode = nil end
    end,
    detachEffect = function(self, light) self.effectDetached = light end,
  }
  local ref = { object = o, baseObject = o, position = vec(x, y), data = {}, sceneNode = scene }
  ref.getOrCreateAttachedDynamicLight = function(self, node)
    self.own = node
    node.parent = self.sceneNode
    node.parentNode = self.sceneNode
    node.affectedNodes = { self.sceneNode }
    return { light = node }
  end
  ref.deleteDynamicLightAttachment = function(self, removeFromParent)
    assert(removeFromParent ~= true, "deleteDynamicLightAttachment(true) is unsafe")
    self.deletedWith = removeFromParent
    self.own = nil
  end
  ref.getAttachedDynamicLight = function(self) return self.own and { light = self.own } or nil end
  return ref
end
function lamp(id, x, y, radius, mesh)
  local o = { id = id, objectType = LIGHT, radius = radius or 128, mesh = mesh or "" }
  return { object = o, baseObject = o, position = vec(x, y), light = { dimmer = 1, diffuse = "green", ambient = 0 } }
end
function cellOf(refs, interior) return { isInterior = interior, iterateReferences = function()
  local i = 0 return function() i = i + 1 return refs[i] end end } end
-- a cave: three mushrooms under one light, a comberry far from any light, a torch-like light with a mesh
m1, m2, m3 = herb("bc_shroom", 0, 0), herb("bc_shroom", 50, 0), herb("bc_shroom", 0, 50)
berry = herb("comberry", 2000, 0)
glow = lamp("bc mushroom 128", 20, 20)
torch = lamp("torch", 30, 0, 128, "l\\torch.nif")
big = lamp("blue coast ref 512", 0, 0, 512)
cave = cellOf({ m1, m2, m3, berry, glow, torch, big })
world = { cave }
frames = {}
timers = {}
timer = { delayOneFrame = function(f) frames[#frames + 1] = f end, simulate = 1,
  start = function(t) timers[#timers + 1] = t.callback end }
function fireTimers() local f = timers timers = {} for _, g in ipairs(f) do g() end end
function nextFrame() local f = frames frames = {} for _, g in ipairs(f) do g() end end
niPointLight = { new = function() return {
  setRadius = function(self, r) self.radius = r end,
  detachedNodes = {},
  detachAffectedNode = function(self, node) self.detachedNodes[#self.detachedNodes + 1] = node end,
} end }
tes3 = {
  event = setmetatable({}, { __index = function(_, k) return k end }),
  objectType = { container = CONT, light = LIGHT },
  getModList = function() return { "Morrowind.esm" } end,
  dataHandler = { nonDynamicData = { cells = world } },
  getActiveCells = function() return world end,
  getGlobal = function(name) if name == "DaysPassed" then return daysPassed or 0 end end,
}
patch = assert(loadfile([[@@MOD@@/patches/plantLights.lua]]))()
"""


def run(script):
    out = subprocess.run([LUAJIT, "-"], input=BOOT.replace("@@MOD@@", MOD) + script, capture_output=True, text=True,
                         cwd=ROOT)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr


def test_each_pick_dims_the_groups_light_and_regrowth_restores_it():
    run(r"""
patch.PLANT_LIMIT = 0                                    -- a busy cell: the designers' light is dimmed
assert(patch.init())
world = { cellOf({}) }                                   -- at start no cell's herbs are loaded
handlers.loaded()
world[1] = cave
handlers.cellChanged()
assert(glow.light.dimmer == 1, "nothing picked: full")
handlers.activate({ target = m1 }) m1.data.GH = 1      -- GH sets its state after our activate handler
assert(glow.light.dimmer == 1, "not before GH has picked")
nextFrame()
assert(math.abs(glow.light.dimmer - 2 / 3) < 1e-6, "1 of 3 picked: 2/3")
handlers.activate({ target = m2 }) m2.data.GH = 1
m3.data.GH = 1 handlers.containerClosed({ reference = m3 })
nextFrame()
assert(glow.light.dimmer == 0, "all picked: out")
m1.data.GH = nil m2.data.GH = nil m3.data.GH = nil      -- GH regrows them
handlers.cellChanged()
assert(glow.light.dimmer == 1, "regrown: back")
assert(torch.light.dimmer == 1 and big.light.dimmer == 1, "lights with a mesh, or region-sized, are left alone")
print("ok")
""")


def test_not_started_while_harvest_lights_is_on():
    run(r"""
hlOn = true
assert(not patch.init())
assert(handlers.containerClosed == nil)
print("ok")
""")


def test_a_quiet_cells_plants_carry_their_own_lights():
    run(r"""
assert(patch.init())
world = { cave }
handlers.loaded()
assert(glow.light.dimmer == 0, "the designers' light is off")
assert(m1.own and m2.own and m3.own and not berry.own, "each glowing plant has its own light")
assert(m1.own.diffuse == "green" and math.abs(m1.own.radius - 86.4) < 1e-6 and m1.own.dimmer == 1, "its colour, 0.675 of its reach")
handlers.activate({ target = m1 }) m1.data.GH = 1
nextFrame()
assert(not m1.own and m2.own, "picked: that plant's light is out, the others stay")
m1.data.GH = nil
handlers.cellChanged()
assert(m1.own, "regrown: lit again")
print("ok")
""")


def test_a_bc_mushroom_light_a_lighting_mod_widened_still_counts():
    # TLAD Lights sets bc mushroom 256 to radius 300 at start; the coast lights (512 and up) still don't count
    run(r"""
assert(patch.isClusterLight({ object = { objectType = LIGHT, radius = 300, mesh = "" } }))
assert(not patch.isClusterLight({ object = { objectType = LIGHT, radius = 512, mesh = "" } }))
print("ok")
""")


def test_the_pairing_line_is_logged_once_a_session_not_on_every_cell_change():
    run(r"""
assert(patch.init())
handlers.loaded()
for _ = 1, 5 do handlers.cellChanged() end
assert(logCount == 1, "one pairing line, not one per cell change: " .. logCount)
print("ok")
""")


def test_an_exterior_always_gives_each_plant_its_own_light_however_many():
    run(r"""
patch.PLANT_LIMIT = 0                                    -- more lit plants than the limit allows
assert(patch.init())
world = { cellOf({ m1, m2, m3, berry, glow }, false) }   -- an exterior cell
handlers.cellChanged()
assert(glow.light.dimmer == 0, "the designers' light is off, not dimmed by share")
assert(m1.own and m2.own and m3.own and not berry.own, "each glowing plant has its own light")
handlers.activate({ target = m1 }) m1.data.GH = 1
nextFrame()
assert(not m1.own and m2.own and m3.own, "picked: that light is out")
m2.data.GH = 1 m3.data.GH = 1 handlers.containerClosed({ reference = m2 }) handlers.containerClosed({ reference = m3 })
assert(not m2.own and not m3.own and glow.light.dimmer == 0, "all picked: no glow left")
-- the same count in an interior is a busy cell: dimmed by share instead
m1.data.GH = nil m2.data.GH = nil m3.data.GH = nil
world = { cellOf({ m1, m2, m3, berry, glow }, true) }
handlers.cellChanged()
assert(glow.light.dimmer == 1 and not m1.own, "a busy interior keeps the designers' light")
print("ok")
""")


def test_a_plant_ref_dead_after_its_cell_unloaded_does_not_stop_the_rebuild():
    run(r"""
assert(patch.init())
world = { cellOf({ m1, m2, m3, glow }, false) }
handlers.loaded()
assert(m1.own and m2.own and m3.own)
-- walk on: the first cell unloads (its refs are dead: any access raises), a new one with a plant and a light loads
for k in pairs(m1) do m1[k] = nil end
setmetatable(m1, { __index = function() error("sol: 'self' argument is lua_nil") end })
for k in pairs(m2) do m2[k] = nil end
setmetatable(m2, { __index = function() error("sol: 'self' argument is lua_nil") end })
n1 = herb("bc_shroom", 5000, 0)
glow2 = lamp("bc mushroom 256", 5010, 10, 300)
world = { cellOf({ n1, m3, glow, glow2 }, false) }
handlers.cellChanged()
assert(n1.own and glow2.light.dimmer == 0, "the new cell is paired and lit")
assert(m3.own, "a plant still loaded keeps its light")
print("ok")
""")


def test_a_plant_without_a_scene_node_yet_is_lit_on_a_retry():
    run(r"""
assert(patch.init())
m1.sceneNode = nil                                       -- its cell is still loading in
world = { cellOf({ m1, m2, glow }, false) }
handlers.cellChanged()
assert(not m1.own and m2.own, "no scene node: not lit yet, the others are")
assert(#timers == 1, "one retry is waiting")
m1.sceneNode = {}
fireTimers()
assert(m1.own, "lit on the retry")
assert(#timers == 0, "nothing left waiting")
-- a retry from before the cells changed again does nothing
m1.own = nil m1.sceneNode = nil
handlers.cellChanged()
old = timers[1]
handlers.cellChanged()
m1.sceneNode = {}
timers = { old }
fireTimers()
assert(not m1.own, "a stale retry is ignored")
print("ok")
""")


def test_a_scripted_herb_on_the_gh_whitelist_is_lit_and_dims_when_picked():
    # AbaPulu_egg_blight is organic with a script and is on Graphic Herbalism's whitelist, so GH harvests it.
    # plantLights used to skip every scripted container, and the mine's eggsack_glow_256 lights stayed on.
    run(r"""
ghLists.whitelist = { abapulu_egg_blight = true }
blight = herb("AbaPulu_egg_blight", 0, 0, "MW_BAB_Curedisable")
crate = herb("AB_o_DeCrateEgg_Miners", 10, 0, "MW_BAB_MinersReturnScript")
glow2 = lamp("eggsack_glow_256", 20, 20, 256)
world = { cellOf({ blight, crate, glow2 }, true) }        -- a quiet interior: one light per plant
assert(patch.init())
handlers.loaded()
assert(glow2.light.dimmer == 0, "the designers' light is off")
assert(blight.own and not crate.own, "the whitelisted egg is lit, the scripted crate is not")
handlers.activate({ target = blight }) blight.data.GH = 1
nextFrame()
assert(not blight.own, "picked: that plant's light is out")
blight.data.GH = nil blight.own = nil
patch.PLANT_LIMIT = 0                                     -- a busy interior: the group light is dimmed
handlers.cellChanged()
assert(glow2.light.dimmer == 1 and not blight.own, "a busy interior keeps the designers' light")
handlers.activate({ target = blight }) blight.data.GH = 1
nextFrame()
assert(glow2.light.dimmer == 0, "picked: the group light is out")
print("ok")
""")


def test_a_harvested_plant_is_not_relit_on_cell_reentry_while_on_cooldown():
    # GH clears data.GH when the engine restocks a plant; the respawn patch puts the
    # harvested mesh back afterward. On cell re-entry the plant must stay unlit until
    # the cooldown ends (Seyda Neen: the glow came back where the mushrooms were gone).
    run(r"""
assert(patch.init())
assert(patch.CELL_PRIORITY == -110, "rebuild after the respawn patch")
world = { cellOf({ m1, m2, glow }, false) }
handlers.loaded()
assert(m1.own and m2.own)
handlers.activate({ target = m1 }) m1.data.GH = 1 m1.data.GH_harvestDay = 0
nextFrame()
assert(not m1.own and m2.own, "just picked: that light is out")
-- leave and come back: GH has cleared data.GH (restocked), cooldown still running
m1.data.GH = nil
daysPassed = 0
handlers.cellChanged()
assert(not m1.own and m2.own, "still on cooldown: not relit")
daysPassed = 30
handlers.cellChanged()
assert(m1.own and m2.own, "cooldown over: lit again")
print("ok")
""")

def test_a_plant_light_is_never_deleted_with_true_and_the_scene_is_told():
    # dropLight used to call deleteDynamicLightAttachment(true). MWSE dereferences
    # light->parentNode with no null check, which can leave a stale light in the
    # engine's dynamic-light list. The light is unlinked, taken off its parent,
    # removed with false, and the scene is told after a light is attached or removed.
    run(r"""
assert(patch.init())
world = { cellOf({ m1, m2, glow }, false) }
handlers.loaded()
assert(m1.own and m1.sceneNode.effectsUpdated >= 1, "the scene is told after the light is attached")
local afterAttach = m1.sceneNode.effectsUpdated
local light = m1.own
handlers.activate({ target = m1 }) m1.data.GH = 1
nextFrame()
assert(not m1.own, "picked: that plant's light is out")
assert(m1.deletedWith == false, "deleteDynamicLightAttachment(false), never true")
assert(light.detachedNodes[1] == m1.sceneNode, "unlinked from the node it lit")
assert(m1.sceneNode.effectDetached == light, "the effect is detached")
assert(m1.sceneNode.effectsUpdated > afterAttach, "the scene is told after the light is removed")
assert(m1.sceneNode.detached[1] == light, "taken off its parent")
m2.own.parentNode = nil m2.own.parent = nil
handlers.activate({ target = m2 }) m2.data.GH = 1
nextFrame()
assert(not m2.own and m2.deletedWith == false, "a light with no parent is still removed with false")
print("ok")
""")
