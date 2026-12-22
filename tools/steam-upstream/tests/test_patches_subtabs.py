"""The Patches pages group their categories under one tab per mod; only where a setting is shown changes."""
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
LUAJIT = Path(os.environ.get("MWMANAGER_LUAJIT", ROOT / "tools" / "luajit" / "luajit.exe"))
MODS = ROOT / "lua tools" / "MWSE" / "mods" / "mwsuite"
pytestmark = pytest.mark.skipif(not LUAJIT.is_file(), reason="LuaJIT not available")

# Builds every page with a recording stand-in for the Mod Config Menu, runs each page's postCreate against a fake
# interface tree, and prints one line per tab: page | tab | category headings shown while that tab is picked.
HARNESS = r'''
package.path = [[MODS\?.lua;]] .. package.path
local pages, order, settings, logs = {}, {}, {}, {}
local noop = function() end
local function node()
    return setmetatable({}, { __index = function(_, key)
        if key == "register" then return noop end
        if key:match("^create") then return function(_, data)
            if type(data) == "table" and data.variable and data.variable.id then settings[data.variable.id] = data end
            return node()
        end end
    end })
end
local function newPage(data)
    local page = { label = data.label, cats = {}, sidebar = node() }
    function page:createCategory(label)
        local category = { label = label, elements = { outerContainer = { visible = true } } }
        setmetatable(category, { __index = function(_, key)
            if key:match("^create") then return function(_, data)
                if type(data) == "table" and data.variable and data.variable.id then settings[data.variable.id] = data end
                return node()
            end end
        end })
        self.cats[#self.cats + 1] = category
        return category
    end
    setmetatable(page, { __index = function(_, key)
        if key:match("^create") then return function(_, d)
            if type(d) == "table" and d.variable and d.variable.id then settings[d.variable.id] = d end
            return node()
        end end
    end })
    pages[data.label] = page
    order[#order + 1] = data.label
    return page
end
local config = setmetatable({ save = noop }, { __index = function(_, key)
    if key:match("^is") then return function() return false end end
end })
package.preload["mwpluginpatches.config"] = function() return config end
package.preload["mwpluginpatches.patches.potionDrinkSound"] = function() return { hasGulpSamples = function() return false end } end
tes3 = {
    objectType = { miscItem = 1 }, flowDirection = { topToBottom = 0, leftToRight = 1 },
    uiState = { active = 4, normal = 0 }, uiEvent = { mouseClick = "mouseClick" },
}
tes3ui = { registerID = function(s) return s end }
mwse = {
    mcm = {
        createTemplate = function(name)
            local t = node()
            print("TEMPLATE|" .. name)
            -- pages of any menu but the Patches one are keyed "<menu>/<page>", as labels repeat across menus
            local prefix = name == "MW Suite: Plugin Patches" and "" or (name .. "/")
            t.createSideBarPage = function(_, data)
                local page = newPage({ label = prefix .. data.label })
                page.label = data.label
                return page
            end
            return t
        end,
        createTableVariable = function(data) return data end,
    },
    log = function(message, ...) logs[#logs + 1] = string.format(message, ...) end,
}
assert(loadfile([[MODS\mwpluginpatches\mcm.lua]]))()

local function element(parent)
    local e = { children = {}, widget = {}, handlers = {}, parent = parent }
    function e:createBlock()
        local c = element(self)
        self.children[#self.children + 1] = c
        return c
    end
    function e:createButton(p)
        local c = element(self)
        c.text = p.text
        self.children[#self.children + 1] = c
        return c
    end
    function e:register(name, fn) self.handlers[name] = fn end
    function e:reorder(args)
        local list = self.parent.children
        for i, c in ipairs(list) do if c == self then table.remove(list, i) break end end
        for i, c in ipairs(list) do if c == args.before then table.insert(list, i, self) return end end
    end
    function e:getTopLevelMenu() return self end
    function e:updateLayout() end
    return e
end
local function buttonsOf(bar)
    local list, rows = {}, {}
    for _, row in ipairs(bar.children) do
        local names = {}
        for _, b in ipairs(row.children) do list[#list + 1] = b; names[#names + 1] = b.text end
        rows[#rows + 1] = table.concat(names, "+")
    end
    return list, rows
end
local function visibleHeadings(page)
    local out = {}
    for _, c in ipairs(page.cats) do if c.elements.outerContainer.visible then out[#out + 1] = c.label end end
    return out
end

for _, label in ipairs(order) do
    local page = pages[label]
    if page.postCreate then
        local container = element()
        local fake = element(container)
        container.children[1] = fake
        page.elements = { subcomponentsContainer = container }
        page:postCreate()
        local bar = container.children[1]
        assert(bar ~= fake and container.children[2] == fake, "the tab bar is the first thing on the page")
        local buttons, rows = buttonsOf(bar)
        print("PAGE|" .. label .. "|rows|" .. table.concat(rows, " / "))
        local seen = {}
        for _, b in ipairs(buttons) do
            b.handlers.mouseClick()
            for _, other in ipairs(buttons) do
                assert((other.widget.state == tes3.uiState.active) == (other == b), "only the picked tab is active")
            end
            local shown = visibleHeadings(page)
            for _, h in ipairs(shown) do
                assert(not seen[h], "category under two tabs: " .. h)
                seen[h] = true
            end
            print("TAB|" .. label .. "|" .. b.text .. "|" .. table.concat(shown, " ; "))
        end
        for _, c in ipairs(page.cats) do assert(seen[c.label], "category under no tab: " .. c.label) end
    elseif label == "Patches" or label:find("/", 1, true) then
        print("CATS|" .. label .. "|" .. table.concat(visibleHeadings(page), " ; "))
    end
end
assert(#logs == 0, table.concat(logs, "\n"))
print("ORDER|" .. table.concat(order, ","))
local count = 0
for _ in pairs(settings) do count = count + 1 end
print("SETTINGS|" .. count)
'''


def run_harness():
    result = subprocess.run([str(LUAJIT), "-"], input=HARNESS.replace("MODS", str(MODS)),
                            capture_output=True, text=True, cwd=ROOT)
    assert result.returncode == 0, result.stderr
    return result.stdout.splitlines()


def parse(lines):
    layout = {}
    for line in lines:
        parts = line.split("|")
        if parts[0] == "TAB":
            layout.setdefault(parts[1], []).append((parts[2], [h for h in parts[3].split(" ; ") if h]))
    return layout


def test_every_patch_page_has_mod_tabs_sorted_and_no_general_tab():
    layout = parse(run_harness())
    assert set(layout) == {"Quests", "Startup", "Interface", "Gameplay", "Performance"}
    for page, tabs in layout.items():
        names = [name for name, _ in tabs]
        assert "General" not in names, page
        assert names == sorted(names, key=lambda n: n.lower().removeprefix("the ")), page
        assert all(shown for _, shown in tabs), page


def test_the_suites_own_fixes_are_in_the_suite_fixes_menu():
    lines = run_harness()
    assert [l for l in lines if l.startswith("TEMPLATE|")] == [
        "TEMPLATE|MW Suite: Plugin Patches", "TEMPLATE|MW Suite: Suite Fixes"]
    cats = {l.split("|")[1]: l.split("|")[2].split(" ; ") for l in lines if l.startswith("CATS|")}
    assert cats["MW Suite: Suite Fixes/Gameplay"] == [
        "Stuck Creatures: Out of the Ceiling", "Seated NPCs: Onto a Free Seat", "Scripted Items: Stack in Inventory",
        "Potion Drinking Sound [Vanilla Drink]", "Empty Merchant Barter",
        "Item Transfers: Guard General Unequip Listeners"]
    assert cats["MW Suite: Suite Fixes/Quests"] == ["Quest Tidy (all quest plugins)"]
    assert cats["MW Suite: Suite Fixes/Interface"] == ["Shrines: Cancel and Blessing Tooltips"]


def test_each_category_sits_on_the_tab_of_the_mod_it_fixes():
    layout = parse(run_harness())
    flat = {page: {name: shown for name, shown in tabs} for page, tabs in layout.items()}
    quests = flat["Quests"]
    assert [h.split(":")[0] for h in quests["Friends & Frens"]] == ["Friends & Frens"] * 4
    assert len(quests["Quests for Clans and Vampire Legends"]) == 1
    interface = flat["Interface"]
    assert len(interface["UI Expansion"]) == 3
    assert len(interface["Companion Leveler"]) == 1
    gameplay = flat["Gameplay"]
    assert len(gameplay["Robe-n-Hood"]) == 2 and len(gameplay["NPC Birthsigns"]) == 1
    assert len(gameplay["Immersive Travel"]) == 4
    assert "Immersive Travel: No Corpses as Passengers [Not detected]" in gameplay["Immersive Travel"]
    assert len(gameplay["Buying Game"]) == 1
    assert gameplay["Buying Game"][0].startswith("Buying Game: Contraband Marked While Bartering")
    assert "Buying Game" not in interface
    assert len(gameplay["Graphic Herbalism"]) == 2
    assert "Fishing Rod" in " ".join(gameplay["Abot's Water Life"]) and len(gameplay["Abot's Water Life"]) == 1
    assert [h.split(" [")[0] for h in gameplay["More QuickLoot"]] == ["More QuickLoot: Empty Scripted Corpses"]
    assert len(flat["Startup"]) == 5
    assert len(flat["Performance"]) == 4


def test_no_setting_was_added_or_removed_by_the_tabs():
    lines = run_harness()
    count = int([l for l in lines if l.startswith("SETTINGS|")][0].split("|")[1])
    assert count == len(set(__import__("re").findall(
        r'id = "(\w+)", table = config',
        (MODS / "mwpluginpatches" / "mcm.lua").read_text(encoding="utf-8"))))


def test_the_first_patches_page_has_no_new_patches_heading():
    lines = run_harness()
    cats = {l.split("|")[1]: [h for h in l.split("|")[2].split(" ; ") if h] for l in lines if l.startswith("CATS|")}
    assert cats["Patches"] == []
    assert not any("New Patches" in h for shown in cats.values() for h in shown)
    assert not any("New Patches" in l for l in lines)
    mcm = (MODS / "mwpluginpatches" / "mcm.lua").read_text(encoding="utf-8")
    assert "newPatches" not in mcm and "New Patches" not in mcm
    for key in ("transferUnequipGuardEnabled", "immersiveTravelPassengersEnabled", "contrabandIconEnabled"):
        assert mcm.count('id = "%s", table = config' % key) == 1, key


def test_typo_fixes_has_its_own_page_after_quests_with_no_tab_row():
    lines = run_harness()
    order = [l for l in lines if l.startswith("ORDER|")][0].split("|")[1].split(",")
    assert order[order.index("Quests") + 1] == "Typos"
    assert order == ["Patches", "Quests", "Typos", "Known Typos", "Startup", "Interface", "Gameplay", "Performance",
                     "MW Suite: Suite Fixes/Gameplay", "MW Suite: Suite Fixes/Quests", "MW Suite: Suite Fixes/Interface"]
    assert "Typos" not in parse(lines)
