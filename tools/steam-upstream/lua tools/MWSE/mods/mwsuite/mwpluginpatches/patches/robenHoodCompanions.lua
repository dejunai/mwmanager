local logInfo = require("suitelog").info
-- Robe-n-Hood (jett) puts hoods and weather hats on NPCs and deletes a helmet it takes for one of its own, on every
-- weather change and every time an NPC is loaded. It means to spare followers, but only while they are on a follow
-- package, so a companion told to wait lost the hood the player gave him (Jiub, 2026-12-08). Here Robe-n-Hood's
-- handlers skip every NPC whose script's `companion` is 1: its mobileActivated handler is not run for one, and its
-- weather handler runs its own per-NPC update (the mobileActivated handler) for every other NPC in the active cells.
-- Robe-n-Hood's files are not edited. By MW Conflict Tools Team.

local config = require("mwpluginpatches.config")
local intercept = require("mwpluginpatches.intercept")
local suiteScript = require("suitescript")

local this = {}
local active = false
local update                 -- Robe-n-Hood's mobileActivated handler: its update for one NPC

this.SOURCE = "/mods/robenhood/main.lua"

--- True for an NPC whose script's `companion` is 1 (read only through an attached script instance).
function this.isCompanion(ref)
    local obj = ref and ref.baseObject
    if not (obj and obj.objectType == tes3.objectType.npc and obj.script) then return false end
    local ctx = suiteScript.context(ref)
    if not ctx then return false end
    local ok, value = pcall(function() return ctx.companion end)
    return ok and value == 1
end

local function onActivated(original)
    update = original
    return function(e)
        if this.isCompanion(e and e.reference) then return end
        return original(e)
    end
end

-- shortcut: the per-NPC update reads tes3.getCurrentWeather(), which is the new weather (e.to) at both events
local function onWeather(original)
    return function(e)
        if not update then return original(e) end
        for _, cell in pairs(tes3.getActiveCells()) do
            for ref in cell:iterateReferences(tes3.objectType.npc) do
                if not this.isCompanion(ref) then update({ reference = ref }) end
            end
        end
    end
end

function this.installed()
    return (lfs and lfs.fileexists and lfs.fileexists("Data Files/MWSE/mods/RobenHood/main.lua")) or false
end

function this.init()
    if active then return true end
    if not (config.enabled and config.robenHoodCompanionsEnabled and this.installed()) then return false end
    local ok = intercept.wrapHandlers({ label = "Robe-n-Hood", source = this.SOURCE, event = "mobileActivated",
        what = "companion skip", wrap = onActivated })
    for _, ev in ipairs({ "weatherTransitionFinished", "weatherChangedImmediate" }) do
        ok = intercept.wrapHandlers({ label = "Robe-n-Hood", source = this.SOURCE, event = ev,
            what = "companion skip", wrap = onWeather }) and ok
    end
    active = ok == true
    if active then
        logInfo("[mwpluginpatches] Robe-n-Hood: NPCs whose 'companion' is 1 keep the headgear they wear.")
    end
    return active
end

return this
