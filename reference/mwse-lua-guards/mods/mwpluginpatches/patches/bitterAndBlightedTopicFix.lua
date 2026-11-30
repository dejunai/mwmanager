-- Bitter and Blighted: the "Abaesen-Pulu Egg Mine" topic stays on Seyda Neen
-- citizens after the quest is finished, because the plugin's unfiltered lines
-- still pass. Hide it once MW_BittercoastMine is at a finished stage (100
-- cured, 110 killed the queen, 120 declined). Only the half that the loaded
-- game needs is registered: the journal hook until the quest is finished, the
-- response filter from then on. Each comes off when its part is over; the
-- loaded hook stays so another save in the same session is checked again.
-- By dej (dejunai).

local config = require("mwpluginpatches.config")
local intercept = require("mwpluginpatches.intercept")

local bitterAndBlightedTopicFix = {}
local ready = false
local filtering, watching = false, false

local TOPIC, QUEST, FINISHED = "abaesen-pulu egg mine", "mw_bittercoastmine", 100

local function onInfoFilter(e)
    if not e.passes then return end          -- first: infoFilter runs for every response tried
    if e.dialogue and e.dialogue.id and e.dialogue.id:lower() == TOPIC then
        local journal = tes3.getJournalIndex({ id = "MW_BittercoastMine" }) or 0
        if journal >= FINISHED then
            e.passes = false
            return false
        end
    end
end

local onJournal

-- the parts the quest stage needs: the journal hook before 100, the filter from 100 on
local function settle(index)
    local finished = index >= FINISHED
    if finished and not filtering then
        filtering = true
        event.register(tes3.event.infoFilter, onInfoFilter)
    elseif not finished and filtering then
        filtering = false
        event.unregister(tes3.event.infoFilter, onInfoFilter)
    end
    if not finished and not watching then
        watching = true
        event.register(tes3.event.journal, onJournal)
    elseif finished and watching then
        watching = false
        event.unregister(tes3.event.journal, onJournal)
    end
end

onJournal = function(e)
    if e.topic and e.topic.id:lower() == QUEST then
        if e.index >= FINISHED and not filtering then
            filtering = true                             -- the filter goes on now, for the very next responses
            event.register(tes3.event.infoFilter, onInfoFilter)
        end
        if e.index >= FINISHED then                      -- this hook comes off after the journal event is over
            intercept.afterDispatch(function() settle(tes3.getJournalIndex({ id = "MW_BittercoastMine" }) or 0) end)
        end
    end
end

local function onLoaded()
    settle(tes3.getJournalIndex({ id = "MW_BittercoastMine" }) or 0)
end

function bitterAndBlightedTopicFix.state() return watching, filtering end   -- for tests

function bitterAndBlightedTopicFix.init()
    if ready then return true end
    if not config.bitterAndBlightedTopicFixEnabled or not config.isBitterAndBlightedActive() then
        return false
    end

    event.register(tes3.event.loaded, onLoaded)
    ready = true
    if tes3.player and tes3.getJournalIndex then onLoaded() end
    mwse.log("[mwpluginpatches] Bitter and Blighted 'Abaesen-Pulu Egg Mine': journal hook before the quest ends, filter after.")
    return true
end

return bitterAndBlightedTopicFix
