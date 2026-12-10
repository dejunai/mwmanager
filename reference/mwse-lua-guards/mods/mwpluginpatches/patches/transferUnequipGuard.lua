local logInfo = require("suitelog").info
-- tes3.transferItem on an item an actor wears (UI Expansion's take from a companion, More QuickLoot, carryable
-- containers) unequips it first, and the unequipped event it fires can carry item data that has already been
-- moved. A handler that reads it (Static Set Bonus reads itemData.data) touches freed memory and Morrowind
-- crashes; pcall can't catch that. During wrapped, synchronous transfers this clears itemData before later
-- general listeners. MWSE calls item-filtered listeners first, regardless of priority.
-- By MW Conflict Tools Team.

local config = require("mwpluginpatches.config")

local this = {}
local active = false
local depth = 0             -- tes3.transferItem calls in progress (one can start another through an event)

function this.onUnequipped(e)
    if depth > 0 and e.itemData ~= nil then e.itemData = nil end
end

local function finish(ok, ...)
    depth = depth - 1
    if not ok then error((...), 0) end
    return ...
end

function this.init()
    if active then return true end
    if not (config.enabled and config.transferUnequipGuardEnabled) then return false end
    local original = tes3.transferItem
    if type(original) ~= "function" then return false end
    tes3.transferItem = function(...)
        depth = depth + 1
        return finish(pcall(original, ...))
    end
    event.register(tes3.event.unequipped, this.onUnequipped, { priority = 1000000 })
    active = true
    logInfo("[mwpluginpatches] Item transfers: general unequipped listeners are guarded during wrapped transfers.")
    return true
end

return this
