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
tes3 = { event = { itemTileUpdated = "itemTileUpdated" } }
tes3ui = { getServiceActor = function() return merchant end, findMenu = function() return barterOpen end }
local function seller(id, race, alarm)
  return { alarm = alarm or 50, object = { race = { id = race or "Dark Elf" }, baseObject = { id = id } } }
end
local function tile(id)
  local el = { marks = 0 }
  function el:createImage(p) self.marks = self.marks + 1 self.icon = p return {} end
  handler({ item = { id = id }, element = el })
  return el.marks
end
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
print("ok")
"""


def test_contraband_is_marked_by_buying_games_own_rule():
    out = subprocess.run([LUAJIT, "-"], input=SCRIPT.replace("SUITE", SUITE), capture_output=True, text=True,
                         timeout=60)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr
