local logInfo = require("suitelog").info
-- An item with a script gets its own item data in the world, and a carried item with item data never stacks.
-- When the script has no variables (Bitter and Blighted's empty vials only disable themselves once the mine is
-- fixed), that data holds nothing: here it is dropped from carried items so they stack. Data with anything in it
-- (a soul, wear, charge, a partly burned light, an owner, Lua or temporary Lua data) is kept, and so is the data of an item worn. Checked on load, after a pickup and when a menu closes.
-- No mod's files are edited. By MW Conflict Tools Team.

local config = require("mwpluginpatches.config")

local this = {}

local function noVariables(script)
    return script ~= nil and (script.shortVariableCount or 0) + (script.longVariableCount or 0)
        + (script.floatVariableCount or 0) == 0
end

local function holdsNothing(item, data)
    if data.soul or data.owner then return false end
    if item.maxCondition and data.condition and data.condition < item.maxCondition then return false end
    if item.enchantment and data.charge and data.charge < (item.enchantment.maxCharge or 0) then return false end
    -- a light's burn time left: removing the data would refill it
    local okT, left = pcall(function() return data.timeLeft end)
    local okM, full = pcall(function() return item.time end)
    if okT and type(left) == "number" and okM and type(full) == "number" and left < full then return false end
    for _, key in ipairs({ "data", "tempData" }) do
        local ok, lua = pcall(function() return data[key] end)
        if ok and type(lua) == "table" and next(lua) ~= nil then return false end
    end
    return true
end

-- Returns how many item data were dropped.
function this.scan()
    local player = tes3.player
    if not player then return 0 end
    -- the item data of what is worn stays: the equipment slot keeps pointing at it, and removing it left a
    -- dangling pointer that crashed the game when the item was later unequipped (taken from a companion)
    local actor = player.object
    local drop = {}
    for _, stack in pairs(actor.inventory) do
        local item = stack.object
        if stack.variables and noVariables(item.script) then
            for _, data in pairs(stack.variables) do
                if holdsNothing(item, data) and not actor:hasItemEquipped(item, data) then
                    drop[#drop + 1] = { item, data }
                end
            end
        end
    end
    local removed = 0
    for _, d in ipairs(drop) do
        if tes3.removeItemData({ from = player, item = d[1], itemData = d[2], force = true, updateGUI = false }) then
            removed = removed + 1
        end
    end
    if removed > 0 then tes3ui.forcePlayerInventoryUpdate() end
    return removed
end

function this.onActivate(e)
    if e.activator == tes3.player and e.target and e.target.object and noVariables(e.target.object.script) then
        timer.delayOneFrame(this.scan)
    end
end

function this.init()
    if not (config.enabled and config.scriptedItemStacksEnabled) then return false end
    -- a handler's return value claims the event (MWSE skips every later handler): scan's count must not leak
    local function scan() this.scan() end
    event.register(tes3.event.loaded, scan)
    event.register(tes3.event.menuExit, scan)
    event.register(tes3.event.activate, this.onActivate, { priority = -1000 })
    logInfo("[mwpluginpatches] Carried items whose script has no variables stack.")
    return true
end

return this
