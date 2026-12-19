local logInfo = require("suitelog").info
-- tes3.transferItem or tes3.removeItem on an item an actor wears (UI Expansion's take from a companion, More
-- QuickLoot, carryable containers, Buying Game's restock taking back what a merchant was sold and put on) unequips
-- it first, and tes3.addItem to an actor re-evaluates its equipment, unequipping everything it wears (Drip adding
-- loot to an NPC as it loads). The unequipped events these fire can carry item data already moved or freed. A handler that reads it (Static Set Bonus reads itemData.data) touches freed memory and Morrowind
-- crashes; pcall can't catch that. During wrapped, synchronous transfers this clears itemData before later
-- general listeners. MWSE calls item-filtered listeners first, regardless of priority.
-- By MW Conflict Tools Team.

local config = require("mwpluginpatches.config")

local this = {}
local active = false
local depth = 0             -- wrapped calls in progress (one can start another through an event)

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
    local wrapped = 0
    for _, name in ipairs({ "transferItem", "removeItem", "addItem" }) do
        local original = tes3[name]
        if type(original) == "function" then
            tes3[name] = function(...)
                depth = depth + 1
                return finish(pcall(original, ...))
            end
            wrapped = wrapped + 1
        end
    end
    if wrapped == 0 then return false end
    event.register(tes3.event.unequipped, this.onUnequipped, { priority = 1000000 })
    active = true
    logInfo("[mwpluginpatches] Item transfers: general unequipped listeners are guarded during wrapped transfers, removals and additions.")
    return true
end

return this
