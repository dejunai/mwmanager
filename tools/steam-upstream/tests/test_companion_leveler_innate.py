"""mwpluginpatches' Companion Leveler hook, run in LuaJIT with stubs shaped like Companion Leveler's Ability List
(kl_abList_menu > kl_abList_block > thin border > vertical scroll pane). Its list shows only the kl_ab_* class
abilities it teaches, so a companion's own powers and abilities never showed; the hook adds them under "Innate"."""
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
PATCHES = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite", "mwpluginpatches", "patches")
pytestmark = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")

SCRIPT = r"""
local function check(ok, what) if not ok then error(what, 2) end end
local cfg = { enabled = true, companionLevelerInnateEnabled = true }
cfg.isCompanionLevelerInstalled = function() return true end
package.preload["mwpluginpatches.config"] = function() return cfg end
package.preload["suitelog"] = function() return { info = function() end } end

local function element()
  local e = { children = {}, labels = {} }
  function e:createLabel(t) local l = { text = t.text } self.labels[#self.labels + 1] = l return l end
  return e
end
local content = element()
local pane = { getContentElement = function() return content end }
local block = { children = { { children = { pane } } } }
local menu = { updateLayout = function() end, findChild = function(_, id) return id == "kl_abList_block" and block or nil end }
local open = false
tes3ui = { registerID = function(s) return s end, getPalette = function() return {} end,
           findMenu = function(id) return open and id == "kl_abList_menu" and menu or nil end }
tes3 = { objectType = { npc = 1, creature = 2 }, spellType = { spell = 0, ability = 1, blight = 2, disease = 3, curse = 4, power = 5 },
         palette = { headerColor = "h", disabledColor = "d" } }
local calls = 0
package.preload["companionLeveler.menus.abilityList"] = function()
  return { createWindow = function(ref) calls = calls + 1 open = true return "made" end }
end

package.path = [[PATCHES\?.lua;]] .. package.path
local patch = require("companionLevelerInnate")
check(patch.init() == true, "the hook installs")
check(patch.init() == true, "a second init does not wrap twice")

local function spell(id, name, castType) return { id = id, name = name, castType = castType } end
local juib = { object = { objectType = tes3.objectType.npc, spells = {
  spell("racial_ab", "Eye of Night", 5),
  spell("res_x", "Resist Disease", 1),
  spell("kl_ab_npc_agent", "Agent", 1),              -- Companion Leveler's own: already in its list
  spell("fire_bite", "Fire Bite", 0),                -- a plain spell is not innate
} } }
local creature = setmetatable({ objectType = tes3.objectType.creature,
  spells = { spell("res_x", "Resist Disease", 1) } }, { __index = function(_, k) error("unknown field " .. k) end })
check(#patch.innate({ object = creature }) == 1, "creatures retain their innate spells without a race property")
local cl = require("companionLeveler.menus.abilityList")
check(cl.createWindow(juib) == "made" and calls == 1, "Companion Leveler's window is still built once, result kept")
local texts = {}
for _, l in ipairs(content.labels) do texts[#texts + 1] = l.text end
local got = table.concat(texts, "|")
check(got == "Innate:|Eye of Night (Power)|Resist Disease (Ability)", got)

content.labels = {}
cl.createWindow({ object = { spells = {} } })
check(content.labels[2] and content.labels[2].text == "None", "a companion without any shows None")

cfg.companionLevelerInnateEnabled = false
package.loaded["companionLevelerInnate"] = nil
check(require("companionLevelerInnate").init() == false, "switched off: no hook")
print("ok")
"""


def test_innate_abilities_and_powers_are_listed_for_any_companion():
    out = subprocess.run([LUAJIT, "-"], input=SCRIPT.replace("PATCHES", PATCHES), capture_output=True, text=True,
                         timeout=60)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stderr + out.stdout
