
local logInfo = require("suitelog").info
-- Let There Be Darkness (RedFurryDemon) sets an interior's ambient, fog and sun
-- colour from a table by cell name (RFD.LetThereBeDarkness.overrides, "TLaD"
-- or "DL"), tuned for the place as the official game builds it. In an interior
-- that Cell Fixes rebuilt from another mod's layout, those values light a
-- different room: Balmora, South Wall Cornerclub as South Wall_TG_Hideout.esp
-- builds it (ambient 55,35,35, no sun) got ambient 20,20,20 and a blue sun, so
-- the room went dark and its lamps glared. For the interiors listed in
-- MWSE\config\mwpluginpatches_rebuilt.json (written by mwdialog_check --fix),
-- the entry is taken out of the module table once at start, so LTBD treats the
-- place like any interior not in its table: the winner's own colours scaled by
-- its sliders. LTBD's files are not edited. By MW Conflict Tools Team.

local config = require("mwpluginpatches.config")

local this = {}

this.DATA = "mwpluginpatches_rebuilt"
this.MODULE = "RFD.LetThereBeDarkness.overrides"
this.TABLES = { "overrideTableTLaD", "overrideTableDL" }

-- Removes the listed cells from LTBD's cell tables; returns the names that had an entry.
function this.apply(overrides, cells)
    local hit = {}
    for _, name in ipairs(cells) do
        local key = string.lower(tostring(name))
        local found = false
        for _, t in ipairs(this.TABLES) do
            local tbl = overrides[t]
            if type(tbl) == "table" and tbl[key] ~= nil then
                tbl[key] = nil
                found = true
            end
        end
        if found then hit[#hit + 1] = tostring(name) end
    end
    return hit
end

function this.init()
    if config.enabled ~= true or config.ltbdRebuiltCellsEnabled ~= true then return false end
    local data = mwse.loadConfig(this.DATA)
    local cells = type(data) == "table" and type(data.cells) == "table" and data.cells or {}
    if #cells == 0 then return false end
    local ok, overrides = pcall(require, this.MODULE)
    if not ok or type(overrides) ~= "table" then return false end
    local hit = this.apply(overrides, cells)
    if #hit > 0 then
        logInfo("[mwpluginpatches] Let There Be Darkness: %d interior(s) Cell Fixes rebuilt keep their own "
            .. "lighting (scaled by LTBD's sliders) instead of LTBD's table for the original layout: %s",
            #hit, table.concat(hit, "; "))
    end
    return true
end

return this
