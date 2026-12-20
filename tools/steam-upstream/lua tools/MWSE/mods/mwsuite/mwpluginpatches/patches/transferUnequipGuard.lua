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
-- the wrapped calls in progress (one can start another through an event): { ref = the actor it takes from or
-- adds to, item = the moved item's id (nil for addItem: it re-evaluates everything the actor wears) }
local calls = {}

local function lowerId(x)
    if type(x) == "string" then return x:lower() end
    local ok, id = pcall(function() return x.id end)
    return ok and type(id) == "string" and id:lower() or nil
end

local function refOf(x)
    if type(x) ~= "table" and type(x) ~= "userdata" then return x end
    local ok, r = pcall(function() return x.reference end)       -- a mobile actor: its reference
    return (ok and r) or x
end

-- only the unequips of the call's own actor (and, for a removal or transfer, of the item being moved) lose their
-- item data; any other actor's, the player's included, keep it
local function covered(e)
    local who, item = e.reference, lowerId(e.item)
    for i = #calls, 1, -1 do
        local c = calls[i]
        local ref = c.ref
        local same = ref == who or (type(ref) == "string" and lowerId(who) == ref:lower())
        if same and (c.item == nil or c.item == item) then return true end
    end
    return false
end

function this.onUnequipped(e)
    if #calls > 0 and e.itemData ~= nil and covered(e) then e.itemData = nil end
end

local function finish(ok, ...)
    calls[#calls] = nil
    if not ok then error((...), 0) end
    return ...
end

local function callOf(name, p)
    if type(p) ~= "table" then return { ref = false } end
    local ref = refOf(name == "transferItem" and p.from or p.reference)
    return { ref = ref, item = name ~= "addItem" and lowerId(p.item) or nil }
end

function this.init()
    if active then return true end
    if not (config.enabled and config.transferUnequipGuardEnabled) then return false end
    local wrapped = 0
    for _, name in ipairs({ "transferItem", "removeItem", "addItem" }) do
        local original = tes3[name]
        if type(original) == "function" then
            tes3[name] = function(p, ...)
                calls[#calls + 1] = callOf(name, p)
                return finish(pcall(original, p, ...))
            end
            wrapped = wrapped + 1
        end
    end
    if wrapped == 0 then return false end
    event.register(tes3.event.unequipped, this.onUnequipped, { priority = 1000000 })
    active = true
    logInfo("[mwpluginpatches] Item transfers: an actor's own unequips during a wrapped transfer, removal or addition are guarded.")
    return true
end

return this
