"""mwpluginpatches enchantingRealismSpells: Enchanting Realism gives the player every Magicka Expanded spell while an
enchanter answers "- to enchant", the Weather Magic pack's Ash Shell Paralysis disease among them, which froze the
player (Galbedir, 2026-12-02). Spells that act just by being had are taken back right after its handler; castable
ones stay; a passive spell the player already had is kept."""
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
MOD = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite").replace("\\", "/")

SCRIPT = r"""
local handlers = {}
event = { register = function(name, fn, o) table.insert(handlers, { fn = fn, p = o and o.priority or 0 }) end }
local logged = {}
mwse = { log = function(f, ...) logged[#logged + 1] = string.format(f, ...) end,
  Logger = { new = function() return { outputFile = true, info = function(_, ...) mwse.log(...) end } end }, }
lfs = { fileexists = function() return true end }
package.loaded["mwpluginpatches.config"] = {}
local paralysis = { id = "OJ_ME_ConjureAshShellParalysis", castType = 3 }
local lightning = { id = "OJ_ME_ConjureLightning", castType = 0 }
local aura = { id = "OJ_ME_SomeAbility", castType = 1 }
package.loaded["OperatorJack.MagickaExpanded.common"] = { spells = { paralysis, lightning, aura } }
local has = { [aura] = true }                                  -- an ability the player had already
tes3 = { event = { postInfoResponse = "postInfoResponse" }, spellType = { spell = 0, power = 5 },
  player = { object = { spells = { contains = function(_, s) return has[s] == true end } } },
  removeSpell = function(p) has[p.spell] = nil end }

local P = assert(loadfile("MOD/mwpluginpatches/patches/enchantingRealismSpells.lua"))()
assert(P.init())
-- Enchanting Realism's own handler, at priority 0: gives every tracked spell
table.insert(handlers, { p = 0, fn = function(e)
  if e.dialogue.id == "- to enchant" then for _, s in ipairs({ paralysis, lightning, aura }) do has[s] = true end end
end })
table.sort(handlers, function(a, b) return a.p > b.p end)
local function respond(topic) for _, h in ipairs(handlers) do h.fn({ dialogue = { id = topic } }) end end

respond("- to enchant")
assert(not has[paralysis], "the paralysis disease is taken back at once")
assert(has[lightning], "a castable spell stays for the enchanting menu")
assert(has[aura], "a passive spell the player already had is kept")
assert(#logged >= 2 and logged[#logged]:find("OJ_ME_ConjureAshShellParalysis", 1, true), "logged")

has[paralysis] = true
respond("Background")
assert(has[paralysis], "other topics are left alone")
print("OK")
"""


@pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")
def test_passive_spells_enchanting_realism_hands_out_are_taken_back():
    got = subprocess.run([LUAJIT, "-"], input=SCRIPT.replace("MOD", MOD), capture_output=True, text=True)
    assert got.returncode == 0 and got.stdout.strip().endswith("OK"), got.stdout + got.stderr
