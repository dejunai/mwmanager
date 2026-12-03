"""mwpluginpatches robenHoodHelmets: an NPC wearing a helmet that isn't one of Robe-n-Hood's hoods or weather hats is
marked as owning it (ref.data.jett_permanentHelm) before Robe-n-Hood's handlers run, so Robe-n-Hood never deletes
it (Jiub's given helmet, 2026-12-02); its own hoods and hats are left to it."""
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
MOD = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite").replace("\\", "/")

SCRIPT = r"""
package.path = [[MOD/?.lua;]] .. package.path
local registered = {}
event = { register = function(name, fn, opts) registered[name] = { fn = fn, priority = opts and opts.priority } end }
mwse = { log = function() end }
lfs = { fileexists = function() return true end }
package.loaded["mwpluginpatches.config"] = { robenHoodHelmetsEnabled = true }
local LEV, ARMOR, NPC = 1, 2, 3
local objects = {
  JX_Rain_m = { objectType = LEV, list = { { object = { id = "JX_RainHat_1", objectType = ARMOR } } } },
  JX_Ash = { objectType = LEV, list = { { object = { id = "JX_AshHood", objectType = ARMOR } } } },
}
package.loaded["RobenHood.staticConfig"] = {
  robeHoodMap = { common_robe_01 = "AB_c_CommonHood01" },
  itemWeatherMap = { [4] = { item = "JX_Rain_m", femaleItem = "JX_Rain_f" }, [6] = { item = "JX_Ash" } },
}
tes3 = {
  event = { weatherTransitionFinished = "weatherTransitionFinished", weatherChangedImmediate = "weatherChangedImmediate",
            mobileActivated = "mobileActivated" },
  objectType = { leveledItem = LEV, armor = ARMOR, npc = NPC },
  armorSlot = { helmet = 0 },
  getObject = function(id) return objects[id] end,
}
local worn = {}
tes3.getEquippedItem = function(p) local id = worn[p.actor]; return id and { object = { id = id } } or nil end
local function npc(helmet, data)
  local r = { mobile = {}, data = data or {}, baseObject = { objectType = NPC } }
  worn[r] = helmet
  return r
end
local cellRefs = {}
tes3.getActiveCells = function()
  return { { iterateReferences = function() local i = 0; return function() i = i + 1; return cellRefs[i] end end } }
end

local P = assert(loadfile("MOD/mwpluginpatches/patches/robenHoodHelmets.lua"))()
assert(P.init())
assert(registered.weatherTransitionFinished.priority == 10 and registered.mobileActivated.priority == 0,
  "ahead of Robe-n-Hood (weather 0, mobileActivated -10)")

local jiub = npc("iron_helmet", { jett_permanentHelm = false })      -- seen first with no helmet
registered.mobileActivated.fn({ reference = jiub })
assert(jiub.data.jett_permanentHelm == true, "a given helmet: marked as his own, so it is never removed")

local hooded = npc("AB_c_CommonHood01", { jett_permanentHelm = false })
local rainy = npc("JX_RainHat_1", { jett_permanentHelm = false })
local bare = npc(nil, { jett_permanentHelm = false })
cellRefs = { hooded, rainy, bare }
registered.weatherTransitionFinished.fn({})
assert(hooded.data.jett_permanentHelm == false, "Robe-n-Hood's own hood: left to it")
assert(rainy.data.jett_permanentHelm == false, "its weather hat (from its leveled list): left to it")
assert(bare.data.jett_permanentHelm == false, "no helmet: nothing to keep")

local fresh = npc("glass_helm", {})                                    -- never seen by Robe-n-Hood yet
registered.weatherChangedImmediate.fn({})
cellRefs = { fresh }
registered.weatherChangedImmediate.fn({})
assert(fresh.data.jett_permanentHelm == true, "marked before Robe-n-Hood's first look too")
print("OK")
"""


@pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")
def test_a_helmet_that_isnt_robe_n_hoods_is_kept():
    got = subprocess.run([LUAJIT, "-"], input=SCRIPT.replace("MOD", MOD), capture_output=True, text=True)
    assert got.returncode == 0 and got.stdout.strip().endswith("OK"), got.stdout + got.stderr
