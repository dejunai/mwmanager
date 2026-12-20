local logInfo = require("suitelog").info
local config = require("mwpluginpatches.config")

local this = {}
local ID = "Gold_001_Fornicius_Elayne_U"
local CELL = "Underground Velothi Mansion, Upper Level"

function this.init()
    if not tes3.isModActive("Quests for Clans and Vampire Legends.ESP") then return end
    local coin = tes3.getObject(ID)
    if not coin or coin.objectType ~= tes3.objectType.miscItem or coin.script then return end

    local function isPlacedCoin(ref)
        return config.enabled and config.fakeGoldCoinEnabled and ref and not ref.disabled and not ref.deleted
            and ref.object == coin and ref.cell and ref.cell.id == CELL
    end

    local function replace(ref)
        local item = tes3.createObject({ id = "mwct_fakecoin_fornicius_elayne", objectType = tes3.objectType.miscItem,
            name = coin.name, mesh = coin.mesh, icon = coin.icon, weight = coin.weight, value = coin.value })
        if not item then return end
        local owner, requirement = tes3.getOwner({ reference = ref })
        local replacement = tes3.createReference({ object = item, position = ref.position,
            orientation = ref.orientation, cell = ref.cell, scale = ref.scale })
        if not replacement then return end
        local ok, err = pcall(function()
            replacement.stackSize = ref.stackSize
            if owner then
                tes3.setOwner({ reference = replacement, owner = owner,
                    requiredRank = type(requirement) == "number" and requirement or nil,
                    requiredGlobal = type(requirement) ~= "number" and requirement or nil })
            end
        end)
        if ok then pcall(function() ref:disable() end) end
        if not ok or not ref.disabled then         -- the state, not disable()'s return value
            replacement:delete()
            mwse.log("[mwpluginpatches] Fake Gold Coin replacement failed: %s", tostring(err or "original still enabled"))
            return
        end
        logInfo("[mwpluginpatches] Replaced the placed Fake Gold Coin with a non-currency ID.")
    end

    local function queue(ref)
        if not isPlacedCoin(ref) then return end
        local handle = tes3.makeSafeObjectHandle(ref)
        timer.delayOneFrame(function()
            local current = handle:valid() and handle:getObject()
            if isPlacedCoin(current) then replace(current) end
        end)
    end

    event.register(tes3.event.referenceActivated, function(e) queue(e.reference) end)
    event.register(tes3.event.loaded, function()
        local cell = tes3.player and tes3.player.cell
        if cell and cell.id == CELL then
            for ref in cell:iterateReferences(tes3.objectType.miscItem) do queue(ref) end
        end
    end)
end

return this
