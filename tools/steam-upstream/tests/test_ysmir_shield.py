"""mwpluginpatches ysmirShield: when the fight ends only the patch's own Shield spell is retired."""
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
MOD = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite", "mwpluginpatches").replace("\\", "/")
pytestmark = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")

SCRIPT = r"""
local handlers = {}
event = { register = function(name, fn) handlers[name] = fn end }
package.preload["suitelog"] = function() return { info = function() end } end
package.preload["mwpluginpatches.config"] = function()
  return { ysmirShieldEnabled = true, isYsmirActive = function() return true end }
end
local patchSpell = { id = "exo_nord_combat_shield" }
local ownSpell = { id = "own shield" }
tes3 = {
  effect = { shield = 3 }, spellState = { retired = 7 }, objectType = { npc = 1 },
  removeEffects = function() error("removes every Shield spell") end,
  getObject = function(id) if id == "exo_nord_combat_shield" then return patchSpell end end,
}
local mine = { source = patchSpell, state = 4 }
local theirs = { source = ownSpell, state = 4 }
local nord = { reference = { baseObject = { objectType = 1, race = { id = "Nord" } } } }
function nord:isAffectedByObject() return true end
function nord:getActiveMagicEffects(p) assert(p.effect == 3) return { { instance = mine }, { instance = theirs } } end
local patch = assert(loadfile("MOD/patches/ysmirShield.lua"))()
patch.init()
handlers.combatStopped({ actor = nord })
assert(mine.state == 7, "the patch's shield is retired")
assert(theirs.state == 4, "the Nord's own Shield spell stays")
print("ok")
"""


def test_only_the_patch_shield_is_removed():
    r = subprocess.run([LUAJIT, "-"], input=SCRIPT.replace("MOD/", MOD + "/"), capture_output=True, text=True,
                       cwd=ROOT)
    assert r.returncode == 0 and r.stdout.strip().endswith("ok"), r.stdout + r.stderr
