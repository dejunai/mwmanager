
local logInfo = require("suitelog").info
local config = require("mwpluginpatches.config")

local lostHeirDelay = {}

local sourceMod = "t_lostheir.esp"
local topic = "A2_4_MiloGone"
local journalIndex = 1

local function journalRequirementsAreMet()
    return tes3.getJournalIndex({ id = topic }) >= journalIndex
end

local function onReferenceActivated(e)
    if not config.lostHeirDelayEnabled or not config.isLostHeirActive() then
        return
    end

    if not e or not e.reference then return end
    -- only the mod's people and creatures wait for the quest; its buildings, doors and containers stay put
    local kind = e.reference.object and e.reference.object.objectType
    if kind ~= tes3.objectType.npc and kind ~= tes3.objectType.creature then return end
    local src = e.reference.sourceMod
    if src and (src:lower() == sourceMod or src:lower() == "lostheir.esp") then
        -- Only references this patch disabled are enabled again: The Lost Heir's own scripts and dialogue
        -- disable some of its actors, and those stay as the plugin left them. The mark lives in the save.
        local ref = e.reference
        if not ref.supportsLuaData then return end
        if not journalRequirementsAreMet() then
            if not ref.disabled then
                ref.data.mwpp_lostHeirDisabled = true
                ref:disable()
            end
        elseif ref.data.mwpp_lostHeirDisabled then
            ref.data.mwpp_lostHeirDisabled = nil
            if ref.disabled then ref:enable() end
        end
    end
end

-- A disabled reference may get no referenceActivated, and the cell the player stands in when the quest moves on
-- doesn't load again: once the journal allows it, the ones this patch disabled in the loaded cells come back here
-- (on the journal update, a load and each cell change).
local function releaseMarked()
    if not config.lostHeirDelayEnabled or not journalRequirementsAreMet() then return end
    local ok, cells = pcall(tes3.getActiveCells)
    if not ok or type(cells) ~= "table" then return end
    for _, cell in ipairs(cells) do
        for _, kind in ipairs({ tes3.objectType.npc, tes3.objectType.creature }) do
            for ref in cell:iterateReferences(kind) do
                if ref.supportsLuaData and ref.data and ref.data.mwpp_lostHeirDisabled then
                    ref.data.mwpp_lostHeirDisabled = nil
                    if ref.disabled then ref:enable() end
                end
            end
        end
    end
end
lostHeirDelay.releaseMarked = releaseMarked

local function onJournal(e)
    local id = e and e.topic and e.topic.id
    if type(id) == "string" and id:lower() == topic:lower() then releaseMarked() end
end

function lostHeirDelay.init()
    if not config.lostHeirDelayEnabled or not config.isLostHeirActive() then
        return
    end

    event.register("referenceActivated", onReferenceActivated)
    event.register("journal", onJournal)
    event.register("loaded", releaseMarked)
    event.register("cellChanged", releaseMarked)
    logInfo("[mwpluginpatches] The Lost Heir Delayer patch active.")
end

return lostHeirDelay
