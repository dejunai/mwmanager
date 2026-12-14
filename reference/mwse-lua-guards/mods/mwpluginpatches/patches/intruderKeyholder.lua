local logInfo = require("suitelog").info
-- Intruder (Syanide): from its start hour (19:00) to its end hour (06:00) anyone in a house, shop or "Quarters" is a
-- trespasser; after 15 s its NPCs report the crime and attack. It knows no keys, so a player who was given the key
-- to a place (Seyda Neen Coast Guard Quarters: the captain's attic key, 2026-12-04) is attacked there at 19:00.
--
-- Here, the player carrying a key that opens a door in the current cell counts as welcome there: that cell is put
-- on Intruder's own cell blacklist, in memory, while the player is in it (checked on every cell change, load and
-- menu close, so a key handed over in dialogue counts at once). The entry is taken out whenever a menu opens, so
-- Intruder's Mod Config page never saves it into its settings, and when the player leaves. Intruder's files are not
-- edited. By MW Conflict Tools Team.

local config = require("mwpluginpatches.config")

local this = {}
local INTRUDER_CONFIG = "Syanide.Intruder.config"

local added = nil   -- the cell id we put on Intruder's blacklist, nil when none
local active = false
local noted = nil    -- the cell and key last logged: check runs on every menu close, the line once

local function log(fmt, ...) logInfo("[mwpluginpatches] " .. fmt, ...) end

local function intruderConfig()
    local ok, c = pcall(require, INTRUDER_CONFIG)
    return ok and type(c) == "table" and type(c.blacklist) == "table" and c or nil
end

--- a key the player carries opens a locked door in this cell
function this.holdsKeyFor(cell)
    for door in cell:iterateReferences(tes3.objectType.door) do
        local key = door.lockNode and door.lockNode.key
        if key and tes3.getItemCount({ reference = tes3.player, item = key }) > 0 then return key end
    end
    return nil
end

function this.release()
    local c = intruderConfig()
    if added and c and c.blacklist[added] == "mwpluginpatches" then c.blacklist[added] = nil end
    added = nil
end

function this.check()
    this.release()
    if not (config.enabled and config.intruderKeyholderEnabled) then return end   -- the MCM switch, read now
    local c = intruderConfig()
    local cell = tes3.player and tes3.getPlayerCell()
    if not (c and cell and cell.isInterior) or c.blacklist[cell.id] then return end   -- the player's own entry wins
    local key = this.holdsKeyFor(cell)
    if not key then noted = nil return end
    c.blacklist[cell.id] = "mwpluginpatches"
    added = cell.id
    if noted == cell.id .. "|" .. key.id then return end
    noted = cell.id .. "|" .. key.id
    log("Intruder: you hold %s, a key to %s, so you are not a trespasser there.", key.name ~= "" and key.name or key.id,
        cell.id)
end

function this.init()
    if active or not (config.enabled and config.intruderKeyholderEnabled) or not intruderConfig() then return false end
    active = true
    event.register(tes3.event.cellChanged, this.check)
    event.register(tes3.event.loaded, this.check)
    event.register(tes3.event.menuEnter, this.release)
    event.register(tes3.event.menuExit, this.check)
    return true
end

return this
