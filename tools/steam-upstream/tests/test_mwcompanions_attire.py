"""mwcompanions attire: with noHoods / noRobes on, a companion's hood or robe equip is blocked and one already worn comes
off (a Robe-n-Hood hood is taken away); other NPCs, and other gear, are left alone."""
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
MOD = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite", "mwcompanions").replace("\\", "/")
pytestmark = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")

BOOT = r"""
cfg = { enabled = true, noHoods = true, noRobes = true }
package.loaded["mwcompanions.config"] = cfg
package.loaded["mwcompanions.core"] = {
  isAttendMeCompanion = function() return false end,
  companionVar = function(ref) return ref.isCompanion and 1 or nil end,
  isFollower = function() return false end }
package.loaded["RobenHood.staticConfig"] = { robeHoodMap = { robe_a = "RnH_Hood_A" } }
removed, unequipped = {}, {}
tes3 = { player = {}, objectType = { npc = "npc", clothing = "clot", armor = "armo" },
  clothingSlot = { robe = 11 }, armorSlot = { helmet = 0 },
  removeItem = function(p) table.insert(removed, p.item.id) end }
robe = { id = "robe_a", objectType = "clot", slot = 11, name = "Robe" }
hood = { id = "RnH_Hood_A", objectType = "armo", slot = 0, name = "Hood" }
cowl = { id = "x_cowl", objectType = "armo", slot = 0, name = "Wool Hood" }
helm = { id = "steel_helm", objectType = "armo", slot = 0, name = "Steel Helm" }
shirt = { id = "shirt", objectType = "clot", slot = 0, name = "Shirt" }
function npc(companion, gear)
  local r = { isCompanion = companion, baseObject = { objectType = "npc" }, object = { equipment = {} } }
  for _, g in ipairs(gear) do table.insert(r.object.equipment, { object = g }) end
  r.mobile = { unequip = function(_, p) table.insert(unequipped, p.item.id) end }
  return r
end
attire = assert(loadfile([[@@MOD@@/attire.lua]]))()
"""


def run(script):
    out = subprocess.run([LUAJIT, "-"], input=BOOT.replace("@@MOD@@", MOD) + script, capture_output=True, text=True,
                         cwd=ROOT)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr


def test_companion_loses_robe_and_hoods_others_keep_them():
    run(r"""
local jiub = npc(true, { robe, hood, cowl, shirt })
assert(attire.strip(jiub) == 3)
assert(removed[1] == "RnH_Hood_A" and #removed == 1, "Robe-n-Hood's hood taken away")
assert(#unequipped == 2, "robe and the named hood come off, the shirt stays")
local e = { reference = jiub, item = robe }
assert(attire.onEquip(e) == false and e.block, "a companion can't put a robe on")
assert(attire.onEquip({ reference = jiub, item = helm }) == nil, "a helmet is fine")
local townsfolk = npc(false, { robe, hood })
assert(attire.strip(townsfolk) == 0 and attire.onEquip({ reference = townsfolk, item = robe }) == nil, "not a companion")
cfg.noRobes = false
removed, unequipped = {}, {}
assert(attire.strip(npc(true, { robe, hood })) == 1 and removed[1] == "RnH_Hood_A", "robes allowed: only the hood goes")
cfg.noHoods = false
assert(attire.strip(npc(true, { robe, hood })) == 0, "both off: nothing changes")
print("ok")
""")
