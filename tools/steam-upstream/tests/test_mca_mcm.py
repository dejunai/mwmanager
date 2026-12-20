"""MCA setup options use the original questionnaire values."""
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
LUAJIT = Path(os.environ.get("MWMANAGER_LUAJIT", ROOT / "tools" / "luajit" / "luajit.exe"))
MODS = ROOT / "lua tools" / "MWSE" / "mods" / "mwsuite"
pytestmark = pytest.mark.skipif(not LUAJIT.is_file(), reason="LuaJIT not available")


def run(script):
    result = subprocess.run([str(LUAJIT), "-"], input=script.replace("MODS", str(MODS)),
                            capture_output=True, text=True, cwd=ROOT)
    assert result.returncode == 0, result.stderr


def test_original_mca_options_and_values():
    run(r'''
local settings = {}
local node = {}
local function newNode()
    local n = { sidebar = node }
    return setmetatable(n, { __index = function(_, key)
        if key == "register" then return function() end end
        if key:match("^create") then return function(_, data)
            if type(data) == "table" and data.variable and data.variable.id then
                settings[data.variable.id] = { kind = key, data = data }
            end
            return newNode()
        end end
    end })
end
node.createInfo = function() end
local config = setmetatable({ save = function() end }, { __index = function(_, key)
    if key:match("^is") then return function() return false end end
end })
package.preload["mwpluginpatches.config"] = function() return config end
package.preload["mwpluginpatches.patches.potionDrinkSound"] = function() return { hasGulpSamples = function() return false end } end
tes3 = { objectType = { miscItem = 1 } }
mwse = { mcm = {
    createTemplate = function() return newNode() end,
    createTableVariable = function(data) return data end,
} }
assert(loadfile([[MODS\mwpluginpatches\mcm.lua]]))()
local party = settings.mcaPartySize
assert(party.kind == "createDropdown" and party.data.description)
for i, option in ipairs({ "2-5", "2-10", "2-20" }) do
    assert(party.data.options[i].label == option and party.data.options[i].value == i - 1)
end
assert(#party.data.options == 3)
assert(not settings.arrilleInnCompatibilityEnabled and not settings.doorLockCompatibilityEnabled)
assert(not settings.doorLockedNotification)
local courtesans = settings.mcaCourtesans.data.options
for i, pair in ipairs({ {"Enable", "all"}, {"Disable", "none"}, {"Disable male only", "female"},
                         {"Disable female only", "male"} }) do
    assert(courtesans[i].label == pair[1] and courtesans[i].value == pair[2])
end
''')


def test_invalid_legacy_party_size_is_repaired_and_reported():
    run(r'''
package.path = [[MODS\?.lua;]] .. package.path
local saved, logged
mwse = {
    loadConfig = function(name) if name == "mwpluginpatches" then return { mcaPartySize = 3 } end end,
    saveConfig = function(_, value) saved = value.mcaPartySize end,
    log = function(message) logged = message end,
  Logger = { new = function() return { outputFile = true, info = function(_, ...) mwse.log(...) end } end },
}
tes3 = setmetatable({}, { __index = function() return function() return nil end end })
lfs = { fileexists = function() return false end }
local config = require("mwpluginpatches.config")
assert(config.mcaPartySize == 2 and saved == 2 and logged:find("invalid", 1, true))
''')


def test_retired_door_switches_are_cleared_from_saved_settings():
    run(r'''
package.path = [[MODS\?.lua;]] .. package.path
local saved
mwse = {
    loadConfig = function(name)
        if name == "mwpluginpatches" then
            return { arrilleInnCompatibilityEnabled = true, doorLockCompatibilityEnabled = true, enabled = true }
        end
    end,
    saveConfig = function(_, value) saved = value end,
    log = function() end,
}
tes3 = setmetatable({}, { __index = function() return function() return nil end end })
lfs = { fileexists = function() return false end }
local config = require("mwpluginpatches.config")
assert(saved and saved.enabled == true)
assert(saved.arrilleInnCompatibilityEnabled == nil and saved.doorLockCompatibilityEnabled == nil)
''')



def test_an_old_water_life_quickloot_off_carries_over():
    for old, new, want in (("false", "nil", "false"), ("false", "true", "true"), ("true", "nil", "nil")):
        run(r'''
package.path = [[MODS\?.lua;]] .. package.path
local saved
mwse = {
    loadConfig = function(name)
        if name == "mwpluginpatches" then
            return { enabled = true, abotFishQuickLootEnabled = OLD, quickLootScriptedCorpsesEnabled = NEW }
        end
    end,
    saveConfig = function(_, value) saved = value end,
    log = function() end,
}
tes3 = setmetatable({}, { __index = function() return function() return nil end end })
lfs = { fileexists = function() return false end }
local config = require("mwpluginpatches.config")
assert(saved and saved.abotFishQuickLootEnabled == nil, "the old key is dropped")
assert(saved.quickLootScriptedCorpsesEnabled == WANT, tostring(saved.quickLootScriptedCorpsesEnabled))
'''.replace("OLD", old).replace("NEW", new).replace("WANT", want))

def test_invalid_party_size_in_initialized_save_is_repaired():
    run(r'''
package.path = [[MODS\?.lua;]] .. package.path
local config = { mcaEnabled = true, mcaPartySize = 2, euEnabled = false,
                 isMcaActive = function() return true end }
package.preload["mwpluginpatches.config"] = function() return config end
local globals = { MCA_Loaded = { value = 1 }, MCA_MoreEnemies = { value = 3 } }
tes3 = { findGlobal = function(name) return globals[name] end }
local logs = 0
mwse = { log = function() logs = logs + 1 end,
  Logger = { new = function() return { outputFile = true, info = function(_, ...) mwse.log(...) end } end }, }
local startup = require("mwpluginpatches.patches.autoStartup")
startup.applyStartupConfig()
assert(globals.MCA_MoreEnemies.value == 2 and logs == 1)
globals.MCA_MoreEnemies.value = 1
startup.applyStartupConfig()
assert(globals.MCA_MoreEnemies.value == 1 and logs == 1)
config.mcaEnabled = false
globals.MCA_MoreEnemies.value = 3
startup.applyStartupConfig()
assert(globals.MCA_MoreEnemies.value == 3 and logs == 1)
''')


def test_plugin_defaults_are_checked_again_once_the_game_data_is_loaded():
    run(r'''
package.path = [[MODS\?.lua;]] .. package.path
local saved, handlers, loaded = nil, {}, false
mwse = {
    loadConfig = function(name) if name == "mwpluginpatches" then return { doorLockedNotification = true } end end,
    saveConfig = function(_, value) saved = value end,
    log = function() end,
  Logger = { new = function() return { outputFile = true, info = function() end } end },
}
event = { register = function(name, fn) handlers[name] = fn end }
tes3 = setmetatable({ event = { initialized = "initialized" },
    isModActive = function(name) return loaded and name == "MCA.esm" end },
    { __index = function() return function() return nil end end })
lfs = { fileexists = function() return false end }
local config = require("mwpluginpatches.config")
assert(saved and saved.mcaEnabled == nil, "a save before the data is loaded leaves the plugin default out")
assert(config.mcaEnabled == false)
loaded = true
handlers.initialized()
assert(config.mcaEnabled == true, "MCA is seen once the game data is loaded")
config.save()
assert(saved.mcaEnabled == nil, "still its default: not saved, so it follows MCA being removed later")
config.mcaEnabled = false
config.save()
assert(saved.mcaEnabled == false, "changed in the MCM: saved")
''')
