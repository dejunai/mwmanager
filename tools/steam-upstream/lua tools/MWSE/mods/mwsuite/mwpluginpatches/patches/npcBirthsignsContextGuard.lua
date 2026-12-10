
local logInfo = require("suitelog").info
-- NPC Birthsigns reads the 'companion' script variable (ref.context) of an NPC the player activates. When that
-- NPC's script has no instance attached yet, the engine dereferences a null script and Morrowind crashes
-- (ScriptRecord::getLocalVarByName); pcall can't catch it. Its activate handler is skipped for exactly that
-- target (a script but no instance, as suitescript.context checks); every other activation runs as before, and
-- the next activation, once the instance is there, gives the birthsign as usual. abot\npc birthsigns\main.lua
-- stays as released. By MW Conflict Tools Team.

local config = require("mwpluginpatches.config")
local intercept = require("mwpluginpatches.intercept")
local suiteScript = require("suitescript")

local this = {}
local active = false

--- True when reading the target's script variables would crash: it has a script but no script instance.
function this.unsafe(e)
    local ref = e and e.target
    local obj = ref and ref.object
    return obj ~= nil and obj.script ~= nil and suiteScript.context(ref) == nil
end

function this.init()
    if active then return true end
    if not (config.enabled and config.npcBirthsignsContextGuardEnabled and config.isNpcBirthsignsInstalled()) then
        return false
    end
    active = intercept.skipWhen({
        label = "NPC Birthsigns",
        source = "/mods/abot/npc birthsigns/main.lua",
        event = "activate",
        what = "script-instance guard",
        when = this.unsafe,
    }) == true
    if active then
        logInfo("[mwpluginpatches] NPC Birthsigns: its companion check skips an NPC whose script isn't attached yet.")
    end
    return active
end

return this
