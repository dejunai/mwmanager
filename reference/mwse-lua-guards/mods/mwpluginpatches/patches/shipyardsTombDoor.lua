local logInfo = require("suitelog").info
-- Shipyards of Vvardenfell: the kidnap quest enables its own door (in_velothismall_ndoor_01_shipy) over the real
-- Thelas Ancestral Tomb's, leading to the quest's copy of the tomb, and never takes it away again. Once Lalaine is
-- gone (ShipyardMOD3 90) nothing of the quest is left in there (the reward is Goras's, in Sadrith Mora; Mavon's
-- last scene is outdoors), so the quest door is disabled and the real tomb can be entered again. The plugin is not
-- edited. By MW Conflict Tools Team.

local this = {}

local QUEST = "ShipyardMOD3"
local DONE = 90
local DOOR = "in_velothismall_ndoor_01_shipy"

function this.check(index)
    if (index or tes3.getJournalIndex({ id = QUEST }) or 0) < DONE then return end
    local door = tes3.getReference(DOOR)
    if door and not door.disabled then
        door:disable()
        logInfo("[mwpluginpatches] Shipyards: the quest's Thelas tomb door is gone; the real tomb is open again.")
    end
end

local function onJournal(e)
    -- the event comes before the quest's index is updated: its new index is e.index
    if e.topic and e.topic.id:lower() == QUEST:lower() then this.check(e.index) end
end

function this.init()
    if not tes3.getObject(DOOR) then return false end
    event.register(tes3.event.loaded, function() this.check() end)
    event.register(tes3.event.journal, onJournal)
    return true
end

return this
