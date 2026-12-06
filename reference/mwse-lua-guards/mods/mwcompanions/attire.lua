--[[
    mwcompanions attire: companions wear no hood, and (separate switch) no robe (user, 2026-12-04: Jiub, given a
    robe while following, kept putting a hood on over his helmet). Robe-n-Hood gives any robed NPC a hood on a
    random roll and means to spare followers, but missed him. Here a companion never equips what is switched off: the
    equip is blocked, and one already on comes off (a Robe-n-Hood hood is taken away, since Robe-n-Hood made it,
    so the helmet goes back on). A hood is anything in the helmet slot named "hood", or one of Robe-n-Hood's.
    Companion = Attend Me companion, an NPC whose script's `companion` is 1, or anyone following the player.
    Robe-n-Hood's files are not edited. By MW Conflict Tools Team.
]]

local config = require("mwcompanions.config")
local core = require("mwcompanions.core")

local this = {}
local rnhHoods

local function robeNHoodHoods()
    if rnhHoods then return rnhHoods end
    rnhHoods = {}
    local ok, static = pcall(require, "RobenHood.staticConfig")
    if ok and type(static) == "table" then
        for _, hood in pairs(static.robeHoodMap or {}) do rnhHoods[tostring(hood):lower()] = true end
    end
    return rnhHoods
end

function this.isCompanion(ref)
    if not ref or ref == tes3.player or not ref.mobile or not ref.baseObject
            or ref.baseObject.objectType ~= tes3.objectType.npc then return false end
    return core.isAttendMeCompanion(ref) or core.companionVar(ref) == 1 or core.isFollower(ref.mobile)
end

--- "robe", "hood" or nil
function this.kind(item)
    if not item then return nil end
    if item.objectType == tes3.objectType.clothing and item.slot == tes3.clothingSlot.robe then return "robe" end
    if item.objectType == tes3.objectType.armor and item.slot == tes3.armorSlot.helmet then
        if robeNHoodHoods()[item.id:lower()] or (item.name or ""):lower():find("hood", 1, true) then return "hood" end
    end
    return nil
end

local function blocked(kind)
    return config.enabled and ((kind == "hood" and config.noHoods) or (kind == "robe" and config.noRobes))
end
local function on() return config.enabled and (config.noHoods or config.noRobes) end

function this.onEquip(e)
    if blocked(this.kind(e.item)) and this.isCompanion(e.reference) then
        e.block = true
        return false
    end
end

--- takes robes and hoods off a companion; returns how many
function this.strip(ref)
    if not (on() and this.isCompanion(ref)) then return 0 end
    local off = {}
    for _, stack in pairs(ref.object.equipment or {}) do
        if blocked(this.kind(stack.object)) then off[#off + 1] = stack.object end
    end
    for _, item in ipairs(off) do
        if robeNHoodHoods()[item.id:lower()] then
            tes3.removeItem({ reference = ref, item = item, playSound = false, reevaluateEquipment = true })
        else
            ref.mobile:unequip({ item = item })
        end
    end
    return #off
end

function this.stripAll()
    if not on() then return end
    for _, cell in pairs(tes3.getActiveCells()) do
        for ref in cell:iterateReferences(tes3.objectType.npc) do this.strip(ref) end
    end
end

function this.register()
    event.register(tes3.event.equip, this.onEquip, { priority = 100 })
    event.register(tes3.event.equipped, function(e)
        if blocked(this.kind(e.item)) and this.isCompanion(e.reference) then
            local ref = e.reference
            timer.delayOneFrame(function() this.strip(ref) end)
        end
    end)
    -- after Robe-n-Hood's own handlers (weather at 0, mobileActivated at -10)
    event.register(tes3.event.mobileActivated, function(e) this.strip(e.reference) end, { priority = -100 })
    event.register(tes3.event.weatherTransitionFinished, this.stripAll, { priority = -100 })
    event.register(tes3.event.weatherChangedImmediate, this.stripAll, { priority = -100 })
    event.register(tes3.event.loaded, this.stripAll)
    event.register(tes3.event.cellChanged, this.stripAll, { priority = -100 })
end

return this
