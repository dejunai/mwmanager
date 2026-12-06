local config = require("mwcriminal.config")
local core = require("mwcriminal.core")

local interop = {}

interop.isCompanion = core.isCompanion
interop.isBlacklisted = core.isStealthBlacklisted

function interop.blacklistEntity(id)
    if type(id) ~= "string" or id == "" then return false end
    id = id:lower()
    if core.hostileCreatureObjectForId(id) then return false end
    config.companionBlacklist[id] = true
    mwse.saveConfig("mwcriminal", config)
    return true
end

function interop.unblacklistEntity(id)
    if type(id) ~= "string" or id == "" then return end
    config.companionBlacklist[id:lower()] = nil
    mwse.saveConfig("mwcriminal", config)
end

function interop.clearSuspicion(ref)
    if not ref then return end
    local stealthOverhaul = core.optional("StormAtronach.SO.interop")
    if not stealthOverhaul or type(stealthOverhaul.clearSuspicion) ~= "function" then return end
    if type(stealthOverhaul.isEnabled) == "function" then
        local enabledOk, enabled = pcall(stealthOverhaul.isEnabled)
        if not enabledOk or not enabled then return end
    end
    pcall(stealthOverhaul.clearSuspicion, ref)
end

--- Stealth Overhaul's suspicion of the player for this actor, 0..1 (what its sneak crosshair shows the highest of),
--- or 0 when Stealth Overhaul is missing or off
function interop.getSuspicion(ref)
    if not ref then return 0 end
    local stealthOverhaul = core.optional("StormAtronach.SO.interop")
    if not stealthOverhaul or type(stealthOverhaul.getSuspicion) ~= "function" then return 0 end
    if type(stealthOverhaul.isEnabled) == "function" then
        local enabledOk, enabled = pcall(stealthOverhaul.isEnabled)
        if not enabledOk or not enabled then return 0 end
    end
    local gotOk, value = pcall(stealthOverhaul.getSuspicion, ref)
    if gotOk and type(value) == "number" then return value end
    return 0
end

--- take a world book into the inventory without its window (ownership and mwcriminal's steal rules kept);
--- true when taken, false when the player may not take it now
function interop.takeAsPaper(ref)
    if not (ref and ref.object) then return false end
    core.fixFactionRank(ref)
    return core.takeAsPaper(ref, ref.object)
end

return interop
