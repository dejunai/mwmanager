"""mwpluginpatches alchemy search: UI Expansion's ingredient search keeps an ingredient only for its name or an
effect the player knows (of Alchemical Knowledge's filtered kind, when set); the search text carries over to the
next ingredient slot until the alchemy menu closes."""
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
MOD = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite", "mwpluginpatches").replace("\\", "/")
pytestmark = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")

BOOT = r"""
handlers = {}
package.loaded["suitelog"] = { info = function() end }
package.loaded["mwpluginpatches.config"] = { enabled = true, alchemySearchEnabled = true,
  isUIExpansionActive = function() return true end }
local NAMES = { [10] = "Fortify %s", [20] = "Drain %s", [30] = "Restore Fatigue" }
local ATTR = { [0] = "Strength", [1] = "Intelligence" }
filter = { searchBlock = { input = { text = "Search" } }, searchTextPlaceholder = "Search" }
function filter:getSearchText() local t = self.searchBlock.input.text if t ~= "" and t ~= self.searchTextPlaceholder then return t end end
function filter:setFilterText(t) self.searchText = t end
ak = { filteredEffect = nil }
package.loaded["UI Expansion.common"] = { inventorySelectTypeFilterMap = { ingredient = filter } }
package.loaded["alchemicalKnowledge.common"] = ak
alchemyOpen, selectType = true, "ingredient"
tes3 = { objectType = { ingredient = "ingr" }, event = { filterInventorySelect = "f", uiActivated = "ui" },
  mobilePlayer = { alchemy = { current = 20 } }, gmst = { fWortChanceValue = 1 },
  findGMST = function() return { value = 15 } end,             -- skill 20 / 15: the first effect is shown
  player = { data = { alchemyKnowledge = {} } },
  getMagicEffectName = function(p) return string.format(NAMES[p.effect], ATTR[p.attribute] or "") end }
tes3ui = { getInventorySelectType = function() return selectType end,
  findMenu = function() return alchemyOpen or nil end, getPalette = function() return {} end }
event = { register = function(name, fn, o) handlers[name .. (o and o.filter or "")] = fn end }
function ingr(id, name, effects, attrs) return { id = id, name = name, objectType = "ingr", effects = effects,
  effectAttributeIds = attrs, effectSkillIds = { -1, -1, -1, -1 } } end
function keeps(item) local e = { type = "ingredient", item = item } handlers.f(e) return e.filter ~= false end
function menu() local m = { hooks = {} } function m:registerBefore(n, f) self.hooks[n] = f end return m end
patch = assert(loadfile([[@@MOD@@/patches/alchemySearch.lua]]))()
assert(patch.init())
"""


def run(script):
    out = subprocess.run([LUAJIT, "-"], input=BOOT.replace("@@MOD@@", MOD) + script, capture_output=True, text=True,
                         cwd=ROOT)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr


def test_unknown_effects_do_not_match_and_ak_kind_narrows():
    run(r"""
local hidden = ingr("a", "Ash Salts", { 30, 20, -1, -1 }, { -1, 1, -1, -1 })       -- Drain Intelligence unknown
local shown = ingr("b", "Bread", { 20, 30, -1, -1 }, { 1, -1, -1, -1 })            -- Drain Intelligence known
local mixed = ingr("c", "Corn", { 10, 20, -1, -1 }, { 0, 1, -1, -1 })              -- Fortify Strength known
filter.searchBlock.input.text = "Intelligence"
assert(not keeps(hidden), "only an unknown effect matches")
assert(keeps(shown), "a known effect matches")
tes3.player.data.alchemyKnowledge.a = { [2] = true }
assert(keeps(hidden), "learned through Alchemical Knowledge")
ak.filteredEffect = { id = 10 }
assert(not keeps(shown), "AK filter Fortify: Drain Intelligence does not count")
tes3.player.data.alchemyKnowledge.c = { [2] = true }
assert(not keeps(mixed), "Fortify Strength + Drain Intelligence is not Fortify Intelligence")
filter.searchBlock.input.text = "corn"
assert(keeps(mixed), "a name match stays")
filter.searchBlock.input.text = "Search"
assert(keeps(hidden), "no search: untouched")
print("ok")
""")


def test_search_text_carries_to_next_slot_until_alchemy_closes():
    run(r"""
local alch = menu() handlers.uiMenuAlchemy({ newlyCreated = true, element = alch })
local m1 = menu() handlers.uiMenuInventorySelect({ newlyCreated = true, element = m1 })
filter.searchBlock.input.text = "Intelligence"
m1.hooks.destroy()
filter.searchBlock.input.text = "Search"                                              -- UI Expansion's fresh box
local m2 = menu() handlers.uiMenuInventorySelect({ newlyCreated = true, element = m2 })
assert(filter.searchBlock.input.text == "Intelligence" and filter.searchText == "intelligence", "restored")
m2.hooks.destroy() alch.hooks.destroy()
filter.searchBlock.input.text = "Search"
local m3 = menu() handlers.uiMenuInventorySelect({ newlyCreated = true, element = m3 })
assert(filter.searchBlock.input.text == "Search", "forgotten once the alchemy menu closed")
print("ok")
""")
