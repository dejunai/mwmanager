
local logInfo = require("suitelog").info
-- Robe-n-Hood (jett) remembers, the first time it sees an NPC, whether that NPC wears a helmet
-- (ref.data.jett_permanentHelm). One that didn't is treated as never owning one: on every weather change and
-- every time it is loaded, the helmet it wears is taken for one of Robe-n-Hood's own hats and removed with
-- tes3.removeItem, which deletes it, before a hood or weather hat goes on. A helmet the player gave a companion
-- (Jiub, 2026-12-02) vanished that way, again and again; Robe-n-Hood only spares followers while they are on a
-- follow package, so one told to wait, or between packages, lost it.
-- Here, just before Robe-n-Hood's handlers (same events, higher priority), an NPC wearing a helmet that is not
-- one of Robe-n-Hood's hoods or weather hats is marked as owning a helmet, so Robe-n-Hood leaves it on.
-- Robe-n-Hood's files are not edited. By MW Conflict Tools Team.

local config = require("mwpluginpatches.config")

local this = {}
local ready = false
local own                    -- lower-case ids of every hood and weather hat Robe-n-Hood puts on

local function addLeveled(list, seen)
    if not list or seen[list] then return end
    seen[list] = true
    for _, node in ipairs(list.list or {}) do
        local obj = node.object
        if obj and obj.objectType == tes3.objectType.leveledItem then
            addLeveled(obj, seen)
        elseif obj and obj.id then
            own[obj.id:lower()] = true
        end
    end
end

--- Robe-n-Hood's own headgear, read from its staticConfig (hoods by robe, leveled lists by weather)
function this.headgear()
    if own then return own end
    own = {}
    local ok, static = pcall(require, "RobenHood.staticConfig")
    if not ok or type(static) ~= "table" then return own end
    for _, hood in pairs(static.robeHoodMap or {}) do own[tostring(hood):lower()] = true end
    local seen = {}
    for _, conf in pairs(static.itemWeatherMap or {}) do
        for _, id in ipairs({ conf.item, conf.femaleItem }) do
            local obj = id and tes3.getObject(id)
            if obj and obj.objectType == tes3.objectType.leveledItem then
                addLeveled(obj, seen)
            elseif obj then
                own[obj.id:lower()] = true
            end
        end
    end
    return own
end

--- marks an NPC wearing a helmet that isn't Robe-n-Hood's as owning one; returns true when it did
function this.guard(ref)
    if not (ref and ref.mobile and ref.data and ref.baseObject
            and ref.baseObject.objectType == tes3.objectType.npc) then return false end
    if ref.data.jett_permanentHelm == true then return false end
    local helmet = tes3.getEquippedItem({ actor = ref, objectType = tes3.objectType.armor,
        slot = tes3.armorSlot.helmet })
    if not helmet or this.headgear()[helmet.object.id:lower()] then return false end
    ref.data.jett_permanentHelm = true
    return true
end

local function onWeather()
    for _, cell in pairs(tes3.getActiveCells()) do
        for ref in cell:iterateReferences(tes3.objectType.npc) do this.guard(ref) end
    end
end

local function onMobileActivated(e) this.guard(e.reference) end

function this.installed()
    return (lfs and lfs.fileexists and lfs.fileexists("Data Files/MWSE/mods/RobenHood/main.lua")) or false
end

function this.init()
    if ready then return true end
    if config.robenHoodHelmetsEnabled == false or not this.installed() then return false end
    -- Robe-n-Hood: weather events at priority 0, mobileActivated at -10; these run first
    event.register(tes3.event.weatherTransitionFinished, onWeather, { priority = 10 })
    event.register(tes3.event.weatherChangedImmediate, onWeather, { priority = 10 })
    event.register(tes3.event.mobileActivated, onMobileActivated, { priority = 0 })
    ready = true
    logInfo("[mwpluginpatches] Robe-n-Hood: a helmet that isn't one of its hoods or weather hats is kept (it "
        .. "deleted helmets the player gave).")
    return true
end

return this
