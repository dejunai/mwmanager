local logInfo = require("suitelog").info
-- Immersive Travel picks random passengers by copying NPCs from the active cells' actor lists. Dead actors are
-- in those lists too (pre-placed corpses, a murdered tax collector), so a corpse could ride along; disabled ones
-- are NPCs a mod or quest is keeping out of sight. Its list helper (common.referenceListToTable, used for
-- cell.actors only when choosing passengers) now leaves out dead, disabled and deleted actors. With none left the
-- trip runs without passengers. Immersive Travel's files are not edited. By MW Conflict Tools Team.

local config = require("mwpluginpatches.config")

local this = {}
local active = false

local ACTOR = { [tes3.objectType.npc] = true, [tes3.objectType.creature] = true }

--- True for an actor that must not become a passenger.
function this.ineligible(ref)
    local obj = ref and ref.baseObject
    if not (obj and ACTOR[obj.objectType]) then return false end
    return ref.isDead == true or ref.disabled == true or ref.deleted == true
end

function this.init()
    if active then return true end
    if not (config.enabled and config.immersiveTravelPassengersEnabled and config.isImmersiveTravelInstalled()) then
        return false
    end
    local ok, common = pcall(require, "rfuzzo.ImmersiveTravel.common")
    if not ok or type(common) ~= "table" or type(common.referenceListToTable) ~= "function" then return false end
    local original = common.referenceListToTable
    common.referenceListToTable = function(list)
        local refs = original(list)
        if type(refs) ~= "table" then return refs end
        local kept = {}
        for _, ref in ipairs(refs) do
            if not this.ineligible(ref) then kept[#kept + 1] = ref end
        end
        return kept
    end
    active = true
    logInfo("[mwpluginpatches] Immersive Travel: dead, disabled and deleted actors are never picked as passengers.")
    return true
end

return this
