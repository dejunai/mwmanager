"""mwpluginpatches contrabandIcon (open issue 18): while bartering, an inventory item Buying Game would report as
contraband to this merchant gets a red mark; its exemptions (smugglers, Alarm 0, a Khajiit buying moon sugar) and
items off its forbidden list get none, and nothing is marked outside barter."""
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
SUITE = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite").replace("\\", "/")
pytestmark = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")

SCRIPT = r"""
package.path = [[SUITE/?.lua;]] .. package.path
package.loaded["suitelog"] = { info = function() end }
package.loaded["mwpluginpatches.config"] = { enabled = true, contrabandIconEnabled = true,
  isBuyingGameInstalled = function() return true end }
package.loaded["buyingGame.common"] = { config = {
  forbidden = { dwrv_cuirass = true, ingred_moon_sugar_01 = true },
  smuggler = { smuggler_npc = true } } }
local handler
event = { register = function(name, fn, opt) assert(opt.filter == "MenuInventory") handler = fn end }
local merchant, barterOpen
tes3 = { event = { itemTileUpdated = "itemTileUpdated" }, objectType = { npc = 1, creature = 2 } }
tes3ui = { getServiceActor = function() return merchant end, findMenu = function() return barterOpen end }
local function seller(id, race, alarm)
  return { alarm = alarm or 50,
    object = { objectType = tes3.objectType.npc, race = { id = race or "Dark Elf" }, baseObject = { id = id } } }
end
-- a creature merchant: no race at all (reading one is an error here, as a guard against touching it)
local function creature(id)
  local obj = setmetatable({ objectType = tes3.objectType.creature, baseObject = { id = id } },
    { __index = function(_, k) if k == "race" then error("a creature has no race") end end })
  return { alarm = 50, object = obj }
end
-- an element that keeps its children, as a tile rebuilt in place does; marks = how many of ours it holds now
local function newTile()
  local el = { kids = {} }
  function el:findChild(id) for _, k in ipairs(self.kids) do if k.id == id then return k end end end
  function el:createImage(p)
    local k = { id = p.id, icon = p, destroy = function(me) for i, c in ipairs(el.kids) do if c == me then table.remove(el.kids, i) end end end }
    self.kids[#self.kids + 1] = k
    return k
  end
  return el
end
local function update(el, id) handler({ item = { id = id }, element = el }) return #el.kids end
local function tile(id) return update(newTile(), id) end
local patch = require("mwpluginpatches.patches.contrabandIcon")
assert(patch.init() == true)
barterOpen = {}
merchant = seller("arms_trader")
assert(tile("dwrv_cuirass") == 1, "contraband marked")
assert(tile("iron_cuirass") == 0, "ordinary item unmarked")
merchant = seller("smuggler_npc")
assert(tile("dwrv_cuirass") == 0, "smuggler: no mark")
merchant = seller("guard_shop", nil, 0)
assert(tile("dwrv_cuirass") == 0, "alarm 0: no mark")
merchant = seller("khajiit_trader", "Khajiit")
assert(tile("ingred_moon_sugar_01") == 0, "Khajiit and moon sugar: no mark")
assert(tile("dwrv_cuirass") == 1, "Khajiit still reports Dwemer armor")
barterOpen = nil
merchant = seller("arms_trader")
assert(tile("dwrv_cuirass") == 0, "not bartering: no mark")
barterOpen = {}
-- the mark has a fixed name, and the same tile updated again never holds two
merchant = seller("arms_trader")
local el = newTile()
assert(update(el, "dwrv_cuirass") == 1 and el.kids[1].id == "mwpp_contraband" and patch.NAME == "mwpp_contraband")
assert(update(el, "dwrv_cuirass") == 1, "updated again: still one mark")
assert(update(el, "dwrv_cuirass") == 1, "and again")
-- the item is no longer contraband for this merchant (exempt now, or another item in the tile): the mark goes
merchant = seller("smuggler_npc")
assert(update(el, "dwrv_cuirass") == 0, "exempt merchant: the mark is removed")
merchant = seller("arms_trader")
assert(update(el, "dwrv_cuirass") == 1)
assert(update(el, "iron_cuirass") == 0, "not contraband: the mark is removed")
assert(update(el, "dwrv_cuirass") == 1)
barterOpen = nil
assert(update(el, "dwrv_cuirass") == 0, "barter closed: the mark is removed")
barterOpen = {}
-- a creature merchant has no race: no error, and its contraband is marked like any other
merchant = creature("guar_trader")
assert(tile("dwrv_cuirass") == 1, "creature merchant: contraband marked")
assert(tile("ingred_moon_sugar_01") == 1, "creature merchant: no Khajiit exemption")
merchant = { alarm = 0, object = creature("x").object }
assert(tile("dwrv_cuirass") == 0, "creature merchant with Alarm 0: no mark")
print("ok")
"""


def test_contraband_is_marked_by_buying_games_own_rule():
    out = subprocess.run([LUAJIT, "-"], input=SCRIPT.replace("SUITE", SUITE), capture_output=True, text=True,
                         timeout=60)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr
