"""mwpluginpatches Hidden Robe Armor parts: under a robe, every part a pauldron or bracer assigns is hidden (the
upper-arm parts of a pauldron too), following Hidden Robe Armor's switches and blacklist; on NPCs too."""
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
MOD = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite", "mwpluginpatches").replace("\\", "/")
pytestmark = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")

BOOT = r"""
package.loaded["suitelog"] = { info = function() end }
package.loaded["mwpluginpatches.config"] = { enabled = true, hiddenRobeArmorPartsEnabled = true }
hra = { enabled = true, hidePauldrons = true, hideBracers = true, blacklist = {} }
robeOn = { object = { id = "Robe_A" } }
worn = robeOn
tes3 = { player = {}, objectType = { armor = "armo", clothing = "clot" }, clothingSlot = { robe = 11 },
  armorSlot = { leftPauldron = 2, rightPauldron = 3, leftBracer = 9, rightBracer = 10, cuirass = 1 },
  getEquippedItem = function() return worn end }
mwse = { loadConfig = function() return hra end }
patch = assert(loadfile([[@@MOD@@/patches/hiddenRobeArmorParts.lua]]))()
function part(ref, item) return patch.onBodyPartAssigned({ reference = ref, object = item, index = 13 }) end
pauldron = { id = "Bonemold_Pauldron_L", objectType = "armo", slot = 2 }
bracer = { id = "bracer", objectType = "armo", slot = 10 }
cuirass = { id = "cuirass", objectType = "armo", slot = 1 }
"""


def run(script):
    out = subprocess.run([LUAJIT, "-"], input=BOOT.replace("@@MOD@@", MOD) + script, capture_output=True, text=True,
                         cwd=ROOT)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr


def test_pauldron_upper_arm_part_hidden_under_robe_per_hra_settings():
    run(r"""
assert(part(tes3.player, pauldron) == false, "a pauldron's upper-arm part is hidden under a robe")
assert(part(tes3.player, bracer) == false, "bracers too")
assert(part(tes3.player, cuirass) == nil, "a cuirass is left alone")
assert(part({ id = "jiub" }, pauldron) == false, "an NPC in a robe too")
worn = nil assert(part(tes3.player, pauldron) == nil, "no robe") worn = robeOn
hra.blacklist["bonemold_pauldron_l"] = true assert(part(tes3.player, pauldron) == nil, "blacklisted pauldron")
hra.blacklist = { robe_a = true } assert(part(tes3.player, bracer) == nil, "blacklisted robe") hra.blacklist = {}
hra.hidePauldrons = false assert(part(tes3.player, pauldron) == nil and part(tes3.player, bracer) == false, "per switch")
hra.enabled = false assert(part(tes3.player, bracer) == nil, "Hidden Robe Armor off")
print("ok")
""")
