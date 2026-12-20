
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

-- shortcut: TRACE logs, on entering each listed interior, whether LTBD's table entry is back and the colours the
-- cell ends up with (South Wall Cornerclub over-bright again days later); remove once the cause is found.
local TRACE = false
local traced = {}           -- lower-case cell name -> true for the listed interiors

local function colours(cell)
    local ok, s = pcall(function()
        local a, s2, f = cell.ambientColor, cell.sunColor, cell.fogColor
        return string.format("ambient %.0f,%.0f,%.0f sun %.0f,%.0f,%.0f fog %.0f,%.0f,%.0f", a.r, a.g, a.b,
            s2.r, s2.g, s2.b, f.r, f.g, f.b)
    end)
    return ok and s or "?"
end

local function onCellTrace(e)
    local cell = e.cell
    local name = cell and cell.isInterior and cell.id and cell.id:lower()
    if not (name and traced[name]) then return end
    local ok, overrides = pcall(require, this.MODULE)
    local back = {}
    for _, t in ipairs(this.TABLES) do
        if ok and type(overrides) == "table" and type(overrides[t]) == "table" and overrides[t][name] ~= nil then
            back[#back + 1] = t
        end
    end
    local ok2, ltbd = pcall(mwse.loadConfig, "Let There Be Darkness")
    logInfo("[mwpluginpatches] LTBD trace: entered %s; table entry %s; LTBD useOverrides=%s; colours after LTBD: %s",
        cell.id, #back > 0 and ("BACK in " .. table.concat(back, ", ")) or "absent",
        tostring(ok2 and type(ltbd) == "table" and ltbd.useOverrides), colours(cell))
end

function this.init()
    if config.enabled ~= true or config.ltbdRebuiltCellsEnabled ~= true then return false end
    local data = mwse.loadConfig(this.DATA)
    local cells = type(data) == "table" and type(data.cells) == "table" and data.cells or {}
    if TRACE then
        logInfo("[mwpluginpatches] LTBD trace: %s generated %s, %d cell(s)", this.DATA,
            tostring(type(data) == "table" and data.generated), #cells)
        for _, name in ipairs(cells) do traced[string.lower(tostring(name))] = true end
        if event and tes3 and tes3.event then
            pcall(event.register, tes3.event.cellChanged, onCellTrace, { priority = -1000 })   -- after LTBD's
        end
    end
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
