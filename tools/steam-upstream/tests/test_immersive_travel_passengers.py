"""mwpluginpatches immersiveTravelPassengers: Immersive Travel's actor-list helper (the passenger pool) leaves out
dead, disabled and deleted actors; living actors and non-actors are kept, and an empty pool stays empty."""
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
package.loaded["mwpluginpatches.config"] = { enabled = true, immersiveTravelPassengersEnabled = true,
  isImmersiveTravelInstalled = function() return true end }
tes3 = { objectType = { npc = 1, creature = 2, activator = 3 } }
local function ref(id, t, extra)
  local r = { id = id, baseObject = { objectType = t } }
  for k, v in pairs(extra or {}) do r[k] = v end
  return r
end
local live, corpse, hidden, gone = ref("live", 1), ref("corpse", 1, { isDead = true }),
  ref("hidden", 1, { disabled = true }), ref("gone", 2, { deleted = true })
local unknown = ref("unknown", 1, { isDead = nil })
local sign = ref("sign", 3, { disabled = true })
local common = { referenceListToTable = function(list) return list end }
package.loaded["rfuzzo.ImmersiveTravel.common"] = common
local patch = require("mwpluginpatches.patches.immersiveTravelPassengers")
assert(patch.init() == true)
local out = common.referenceListToTable({ live, corpse, hidden, gone, unknown, sign })
local ids = {}
for _, r in ipairs(out) do ids[#ids + 1] = r.id end
assert(table.concat(ids, ",") == "live,unknown,sign", table.concat(ids, ","))
assert(#common.referenceListToTable({ corpse }) == 0, "no eligible actor: an empty pool")
assert(patch.init() == true, "a second init doesn't wrap twice")
assert(#common.referenceListToTable({ live }) == 1)
print("ok")
"""


def test_passenger_pool_skips_dead_disabled_and_deleted_actors():
    out = subprocess.run([LUAJIT, "-"], input=SCRIPT.replace("SUITE", SUITE), capture_output=True, text=True,
                         timeout=60)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr
