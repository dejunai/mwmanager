"""mwpluginpatches scripted item stacks: carried items whose script has no variables drop item data that holds
nothing, so they stack; data with a soul, wear or Lua data, and items whose script has variables, are kept."""
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
MOD = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite", "mwpluginpatches").replace("\\", "/")
pytestmark = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")

BOOT = r"""
package.loaded["suitelog"] = { info = function() end }
package.loaded["mwpluginpatches.config"] = { enabled = true, scriptedItemStacksEnabled = true }
removed, handlers, later = {}, {}, nil
tes3 = { event = { loaded = "loaded", menuExit = "menuExit", activate = "activate" },
  removeItemData = function(p) assert(p.force) table.insert(removed, p.itemData) return true end }
tes3ui = { forcePlayerInventoryUpdate = function() end }
timer = { delayOneFrame = function(f) later = f end }
event = { register = function(n, f) handlers[n] = f end }
local none = { shortVariableCount = 0, longVariableCount = 0, floatVariableCount = 0 }
local some = { shortVariableCount = 1, longVariableCount = 0, floatVariableCount = 0 }
vial = { script = none }
blade = { script = none, maxCondition = 100 }
quest = { script = some }
e1, e2 = { data = {} }, { data = {} }
worn = { condition = 50, data = {} }
gem = { soul = {}, data = {} }
tagged = { data = { x = 1 } }
qd = { data = {} }
tes3.player = { object = { inventory = {
  { object = vial, variables = { e1, e2, gem, tagged } },
  { object = blade, variables = { worn } },
  { object = quest, variables = { qd } },
} } }
function tes3.player.object:hasItemEquipped(item, data)
  for _, entry in pairs(self.equipment or {}) do
    if entry.object == item and entry.itemData == data then return true end
  end
  return false
end
patch = assert(loadfile([[@@MOD@@/patches/scriptedItemStacks.lua]]))()
assert(patch.init())
"""


def run(script):
    out = subprocess.run([LUAJIT, "-"], input=BOOT.replace("@@MOD@@", MOD) + script, capture_output=True, text=True,
                         cwd=ROOT)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr


def test_only_empty_data_of_variable_free_scripts_is_dropped():
    run(r"""
handlers.loaded()
assert(#removed == 2 and removed[1] == e1 and removed[2] == e2, "the two empty vials only")
removed = {}
handlers.activate({ activator = tes3.player, target = { object = quest } })
assert(later == nil, "a script with variables: no scan")
handlers.activate({ activator = tes3.player, target = { object = vial } })
later()
assert(#removed == 2, "scanned after the pickup")
print("ok")
""")


def test_a_partly_burned_light_and_temporary_lua_data_are_kept():
    # L5: timeLeft below the light's full time, or non-empty tempData, is not "holds nothing"
    run(r"""
local torch = { script = { shortVariableCount = 0, longVariableCount = 0, floatVariableCount = 0 }, time = 600 }
local burned, fresh, temp = { timeLeft = 120, data = {} }, { timeLeft = 600, data = {} }, { tempData = { y = 2 } }
tes3.player.object.inventory = { { object = torch, variables = { burned, fresh } }, { object = vial, variables = { temp } } }
handlers.loaded()
assert(#removed == 1 and removed[1] == fresh, "only the full torch's empty data")
print("ok")
""")


def test_the_item_data_of_a_worn_item_is_kept():
    # removing it left the equipment slot pointing at freed data: the game crashed when the item was unequipped
    run(r"""
local same = { __eq = function(a,b) return a.native == b.native end }
e1.native = 42
setmetatable(e1, same)
local equipmentData = setmetatable({native=42}, same)
assert(e1 == equipmentData and not rawequal(e1, equipmentData))
tes3.player.object.equipment = { { object = vial, itemData = equipmentData } }
handlers.loaded()
assert(#removed == 1 and removed[1] == e2, "the worn vial keeps its data")
tes3.removeItemData = function() return false end
tes3ui.forcePlayerInventoryUpdate = function() error("refresh after rejected removal") end
assert(patch.scan() == 0, "failed removals do not count")
print("ok")
""")
