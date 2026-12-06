local logInfo = require("suitelog").info
-- Diseases Restored (h11_dr_* creature scripts): on every cell change a diseased creature gets its disease spell
-- and +15/+20 to some attributes (ModAgility...), with no flag to do it once, so the bonus piles up for as long as the
-- creature lives. 2026-12-05: a Decayed Skeleton outside a tomb had 895 Intelligence, Willpower and Agility (40 in
-- its record, 57 cell changes) and could not be hit. Here an h11_dr_ creature's attributes are kept within the
-- largest single bonus those scripts give (MAX_BONUS) over its own record; damage and drains are left alone.
-- Diseases Restored's files are not edited. By MW Conflict Tools Team.

local this = {}

local PREFIX = "h11_dr_"
local MAX_BONUS = 20          -- the largest one-time Mod<Attribute> in Diseases Restored's scripts (guar, rat)

--- how far each attribute's base is past its record plus one bonus (index -> excess), or nil when none is
function this.excess(recordAttributes, stats)
    local out
    for i, rec in ipairs(recordAttributes) do
        local over = stats[i].base - (rec + MAX_BONUS)
        if over > 0 then
            out = out or {}
            out[i] = over
        end
    end
    return out
end

local function sweep()
    for _, cell in ipairs(tes3.getActiveCells()) do
        for ref in cell:iterateReferences(tes3.objectType.creature) do
            local script, mob = ref.object.script, ref.mobile
            if script and mob and not mob.isDead and script.id:lower():sub(1, #PREFIX) == PREFIX then
                local over = this.excess(ref.baseObject.attributes, mob.attributes)
                if over then
                    for i, v in pairs(over) do
                        tes3.modStatistic({ reference = ref, attribute = i - 1, value = -v })
                    end
                    logInfo("[mwpluginpatches] Diseases Restored: %s's piled-up attribute bonus taken back", ref.id)
                end
            end
        end
    end
end

-- the scripts run on the frame the cell changed; look a moment later
local function later() timer.start({ type = timer.simulate, duration = 1, callback = sweep }) end

function this.init()
    if not tes3.getScript(PREFIX .. "undead") then return false end
    event.register(tes3.event.cellChanged, later)
    event.register(tes3.event.loaded, later)
    return true
end

return this
