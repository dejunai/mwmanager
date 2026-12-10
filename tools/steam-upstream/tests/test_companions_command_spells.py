"""Command Spells: Quest Hand-Off is a page of MW Suite: Companions, bound to the mwpluginpatches setting."""
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
LUAJIT = Path(os.environ.get("MWMANAGER_LUAJIT", ROOT / "tools" / "luajit" / "luajit.exe"))
MODS = ROOT / "lua tools" / "MWSE" / "mods" / "mwsuite"
pytestmark = pytest.mark.skipif(not LUAJIT.is_file(), reason="LuaJIT not available")

# A recording stand-in for the Mod Config Menu: page labels in order, and each setting's page and variable.
HARNESS = r"""
package.path = [[MODS\?.lua;]] .. package.path
local order, buttons, closes, logs, saved = {}, {}, {}, {}, {}
local noop = function() end
local function node(owner)
    return setmetatable({}, { __index = function(_, key)
        if key == "register" then return noop end
        if key == "createCategory" then return function(_, data) return node(owner) end end
        if key:match("^create") then return function(_, data)
            if type(data) == "table" and data.variable and data.variable.id then
                buttons[data.variable.id] = { data = data, page = owner }
            end
            return node(owner)
        end end
    end })
end
mwse = {
    mcm = {
        createTemplate = function(data)
            closes[#closes + 1] = data.onClose
            local t = node(nil)
            t.createSideBarPage = function(_, d) order[#order + 1] = d.label; return node(d.label) end
            t.createPage = function(_, d) order[#order + 1] = d.label; return node(d.label) end
            t.createExclusionsPage = function(_, d) order[#order + 1] = d.label; return node(d.label) end
            return t
        end,
        createTableVariable = function(data) return data end,
    },
    log = function(message, ...) logs[#logs + 1] = string.format(message, ...) end,
    saveConfig = function(name) saved[#saved + 1] = name end,
}
tes3 = { objectType = { npc = 1, creature = 2 } }
event = { trigger = function() end }
local PATCHES = PATCHES_VALUE
if PATCHES then
    package.preload["mwpluginpatches.config"] = function() return PATCHES end
else
    package.preload["mwpluginpatches.config"] = function() error("no mwpluginpatches") end
end
package.preload["mwcompanions.config"] = function() return {} end

require("mwcompanions.mcm")
local function check(ok, what) if not ok then error("FAIL: " .. tostring(what), 2) end end
BODY
print("ok")
"""

PATCHES = "(function() local p = { commandHandOffEnabled = true, saves = 0 } p.save = function() p.saves = p.saves + 1 end; return p end)()"


def run(body, patches=True):
    script = (HARNESS.replace("MODS", str(MODS)).replace("PATCHES_VALUE", PATCHES if patches else "nil")
              .replace("BODY", body))
    out = subprocess.run([str(LUAJIT), "-"], input=script, capture_output=True, text=True, cwd=ROOT)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr


def test_command_spells_is_a_companions_page_bound_to_the_pluginpatches_setting():
    run(r"""
local want = "Settings,Excluded Plugins,Blacklist,Whitelist,Command Spells,Credits"
check(table.concat(order, ",") == want, "page order: " .. table.concat(order, ","))
local b = buttons.commandHandOffEnabled
check(b ~= nil, "the Command Spells switch is on the menu")
check(b.page == "Command Spells", "it is on the Command Spells page, got " .. tostring(b.page))
check(b.data.variable.table == PATCHES, "the switch changes the mwpluginpatches config")
b.data.variable.table.commandHandOffEnabled = false
for _, close in ipairs(closes) do close() end
check(PATCHES.saves == 1, "closing the menu saves the mwpluginpatches settings once, saved " .. PATCHES.saves)
check(#logs == 0, table.concat(logs, "\n"))
""")


def test_without_pluginpatches_the_page_is_left_out_and_logged_once():
    run(r"""
check(buttons.commandHandOffEnabled == nil, "no switch without mwpluginpatches")
for _, label in ipairs(order) do check(label ~= "Command Spells", "no Command Spells page") end
check(#logs == 1 and logs[1]:find("[mwcompanions] the Command Spells page is unavailable", 1, true),
      "logged once: " .. table.concat(logs, "\n"))
for _, close in ipairs(closes) do close() end
""", patches=False)
