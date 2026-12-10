"""mwconsole's MCM: the selection details hotkey (Alt+I) goes through the template registry, its button opens
the details window, and nothing in the menu still refers to the removed mweffectinspector."""
import os
import subprocess
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
LUAJIT = Path(os.environ.get("MWMANAGER_LUAJIT", ROOT / "tools" / "luajit" / "luajit.exe"))
MOD = ROOT / "lua tools" / "MWSE" / "mods" / "mwsuite" / "mwconsole"
pytestmark = pytest.mark.skipif(not LUAJIT.is_file(), reason="LuaJIT not available")

PRELUDE = r'''
local MOD, SAVED = arg[1], arg[2]
tes3 = { player = { id = "player" }, getFileSource = function() return nil end }
local calls = {}
mwse = {
    loadConfig = function(name, defaults)
        if SAVED == "old" then
            return { enabled = true, effects = { hotkey = { keyCode = 34, isAltDown = false, isShiftDown = true, isControlDown = false } } }
        end
        if SAVED == "altI" then
            return { enabled = true, panel = { hotkey = { keyCode = 23, isAltDown = true, isShiftDown = false, isControlDown = false } } }
        end
        return defaults
    end,
    saveConfig = function() end,
}
local function stubModule(fields)
    return setmetatable(fields or {}, { __index = function() return function() end end })
end
package.preload["mwconsole.config"] = function() return assert(loadfile(MOD .. "/config.lua"))() end
package.preload["mwconsole.guard"] = function()
    return stubModule({ run = function(where, fn, ...) calls[#calls + 1] = { where = where, args = { ... } } return true, fn(...) end })
end
package.preload["mwconsole.registry"] = function() return stubModule({ commands = {}, list = function() return {} end }) end
package.preload["mwconsole.complete.index"] = function() return stubModule({ built = false }) end
package.preload["mwconsole.toggles"] = function() return stubModule({ LIST = {} }) end
package.preload["mwconsole.effects.window"] = function() return stubModule() end
local opened = {}
package.preload["mwconsole.selection.panel"] = function()
    return stubModule({ openDetails = function(ref) opened[#opened + 1] = ref end })
end
local messages, dialog = {}, nil
tes3.messageBox = function(opts)
    if opts.callback then dialog = opts else messages[#messages + 1] = opts.message end
end
local savedCommands, failWrite = {}, false
local store = {
    BASE = "b", SCRIPTS = "s", data = { commands = savedCommands },
    load = function() return true end,
    save = function() return not failWrite, "disk full" end,
    get = function(name) return savedCommands[name] end,
    put = function(name, entry) savedCommands[name] = entry end,
    remove = function(name) savedCommands[name] = nil end,
}
local registry = require("mwconsole.registry")
registry.RESERVED = {}
registry.isTaken = function(name) return registry.commands[name] ~= nil end
registry.register = function(entry) registry.commands[entry.name] = entry; return true, entry end
registry.unregister = function(name) registry.commands[name] = nil end
package.preload["mwconsole.user.commands"] = function() return assert(loadfile(MOD .. "/user/commands.lua"))() end
package.preload["mwconsole.user.store"] = function() return store end
package.preload["mwconsole.user.runner"] = function()
    return stubModule({ compile = function(code) return loadstring(code) end })
end
package.preload["mwconsole.complete.mwscript_sigs"] = function() return { isVanilla = function() return false end } end
package.preload["mwconsole.log"] = function() return stubModule() end
package.preload["mwconsole.console_ui"] = function() return stubModule() end

local components, registered = {}, nil
local function component(kind, data)
    local c = setmetatable({ kind = kind, data = data or {}, components = {} }, { __index = function(t, k)
        return function(self, d)
            local child = component(k, type(d) == "table" and d or { label = d })
            components[#components + 1] = child
            return child
        end
    end })
    return c
end
mwse.mcm = {
    createTableVariable = function(d) return d end,
    createVariable = function(d) return d end,
    createTemplate = function(d)
        local t = component("template", d)
        t.register = function(self) registered = self end
        t.createSideBarPage = function(self, d2)
            local p = component("page", d2)
            p.sidebar = component("sidebar", {})
            return p
        end
        return t
    end,
}
local config = require("mwconsole.config")
local mcm = assert(loadfile(MOD .. "/mcm.lua"))()
local template = mcm.build(nil)
'''


def run_lua(body, saved="new"):
    script = PRELUDE + body
    result = subprocess.run([str(LUAJIT), "-", str(MOD), saved], input=script, capture_output=True, text=True, cwd=ROOT)
    assert result.returncode == 0, result.stderr + result.stdout


def test_details_hotkey_is_registered_through_the_template():
    run_lua(r'''
assert(registered == template, "template:register() was not called")
local found
for _, c in ipairs(components) do
    if c.kind == "createKeyBinder" and c.data.variable and c.data.variable.id == "hotkey" then found = c end
end
assert(found, "no hotkey key binder")
assert(found.data.variable.table == config.panel, "the hotkey lives in config.panel")
assert(found.data.label == "Selection details hotkey", tostring(found.data.label))
local k = config.panel.hotkey
assert(k.keyCode == 23 and k.isAltDown and not k.isShiftDown and not k.isControlDown, "default Alt+I")
assert(config.effects.hotkey == nil, "no hotkey left under effects")
''')


def test_show_my_details_button_opens_the_details_window():
    run_lua(r'''
local btn
for _, c in ipairs(components) do
    if c.kind == "createButton" and c.data.buttonText == "Show my details now" then btn = c end
end
assert(btn and btn.data.description and #btn.data.description > 10, "button with a description")
btn.data.callback()
assert(#opened == 1 and opened[1] == tes3.player, "opens the details window on the player")
''')


def test_settings_do_not_treat_mweffectinspector_as_installed():
    """The Credits page may name the retired mweffectinspector; settings and actions must not."""
    run_lua(r'''
local skip = { createPage = true, createCategory = true, createInfo = true, createHyperlink = true }
local named
for _, c in ipairs(components) do
    if c.kind == "createCategory" and type(c.data.label) == "string" and c.data.label:find("mweffectinspector", 1, true) then
        named = true
    end
    if not skip[c.kind] then
        for _, key in ipairs({ "label", "description", "text", "buttonText" }) do
            local v = c.data[key]
            assert(type(v) ~= "string" or not v:lower():find("mweffectinspector", 1, true), c.kind .. " " .. tostring(v))
        end
    end
end
assert(named, "Credits should name mweffectinspector")
''')


def test_an_older_saved_hotkey_moves_to_the_details_window():
    run_lua(r'''
local k = config.panel.hotkey
assert(k and k.keyCode == 34 and k.isShiftDown, "the saved key is kept")
assert(config.effects.hotkey == nil, "and removed from effects")
assert(config.panel.on == true, "other panel defaults still filled")
''', saved="old")


def test_a_saved_alt_i_stays_alt_i():
    run_lua(r'''
local k = config.panel.hotkey
assert(k.keyCode == 23 and k.isAltDown and not k.isControlDown and not k.isShiftDown, "saved Alt+I stays")
assert(config.panel.hotkeyMoved == nil, "no hotkeyMoved flag")
''', saved="altI")


def test_developer_toggle_tracks_the_setting_and_mcm_saves_live_input():
    run_lua(r'''
local function componentNamed(label)
    for i = #components, 1, -1 do
        if components[i].data.label == label then return components[i] end
    end
    error("missing component " .. label)
end
config.enabled = true
local function toggle()
    local button = componentNamed("User script commands")
    button.setText = function(self, value) self.shown = value end
    return button
end
local button = toggle()
assert(button:getText() == "Off (turn on...)")
button.data.callback(button)
dialog.callback({ button = 1 })
assert(not config.userScripts.on and button.shown == "Off (turn on...)")
button.data.callback(button)
dialog.callback({ button = 0 })
assert(config.userScripts.on and button.shown == "On (turn off)")

mcm.build(nil)
button = toggle()
assert(button:getText() == "On (turn off)", "redraw uses the live setting")
local nameField = componentNamed("Command name")
local codeField = componentNamed("Lua snippet")
nameField.elements = { inputField = { text = " QuickCheck " } }
codeField.elements = { inputField = { text = "x = )" } }
local save = componentNamed("Add snippet")
save.data.callback()
assert(next(savedCommands) == nil and codeField.elements.inputField.text == "x = )")
codeField.elements.inputField.text = "return '100%'"
failWrite = true
save.data.callback()
assert(next(savedCommands) == nil and messages[#messages]:find("disk full", 1, true))
failWrite = false
save.data.callback()
assert(savedCommands.quickcheck.code == "return '100%'", "reads the unsubmitted text")
assert(registry.commands.quickcheck, "the saved command is immediately registered")
assert(nameField.elements.inputField.text == "" and codeField.elements.inputField.text == "")
button.data.callback(button)
assert(not config.userScripts.on and button.shown == "Off (turn on...)")
assert(registry.commands.quickcheck == nil and savedCommands.quickcheck, "disabling unloads without deleting")
nameField.elements.inputField.text = "another"
codeField.elements.inputField.text = "return true"
save.data.callback()
assert(savedCommands.another == nil and messages[#messages]:find("commands are off", 1, true))
-- greyed out until user scripts are on: the fields and the button are built disabled while it's off
assert(nameField.data.checkDisabled() and codeField.data.checkDisabled() and save.data.checkDisabled())
config.userScripts.on = true
assert(not nameField.data.checkDisabled() and not save.data.checkDisabled())
''')


def test_the_toggle_keys_are_called_console_macros_not_quick_keys():
    # Dej: "enable quick keys" is easily confused with Morrowind's quick keys; the config key stays "toggles"
    src = (Path(__file__).resolve().parents[1] / "lua tools" / "MWSE" / "mods" / "mwsuite" / "mwconsole" / "mcm.lua").read_text(encoding="utf-8")
    assert 'createCategory("Console Macros")' in src and 'label = "Console Macros"' in src
    assert "Quick toggle keys" not in src
    assert 'variable = var(config.toggles, "on")' in src


COMMAND_ROWS = r'''
local registry = require("mwconsole.registry")
registry.list = function()
  return {
    { name = "zeta", source = "Zeta Mod" },
    { name = "Beta", source = "alpha mod", description = "does beta" },
    { name = "alpha", source = "Zeta Mod", description = "does alpha" },
    { name = "mine", source = "whatever", kind = "user" },
    { name = "gamma", source = "alpha mod" },
  }
end
local rows = mcm.commandRows()
local out = {}
for _, r in ipairs(rows) do out[#out + 1] = r.group .. "/" .. r.line end
assert(table.concat(out, " ; ") ==
  "alpha mod/Beta: does beta ; alpha mod/gamma ; Your scripts (user)/mine ; Zeta Mod/alpha: does alpha ; Zeta Mod/zeta",
  table.concat(out, " ; "))
'''


def test_commands_page_rows_are_grouped_by_mod_then_by_command():
    # the paged list starts a new header whenever the group changes, so one mod's rows must be next to each other
    run_lua(COMMAND_ROWS)
