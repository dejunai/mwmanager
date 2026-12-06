
local logInfo = require("suitelog").info
-- Immersive Travel (rfuzzo) blocks every save while you are on a gondola,
-- silt strider, or other mount, and shows "You cannot save the game while
-- travelling". Sophisticated Save System (and the engine autosave) can fire
-- mid-trip, so that box pops up on its own. Here, Immersive Travel's files
-- are not edited. An autosave during a trip is still blocked, but the box is
-- held back. A save from the menu or a quicksave still shows it. By MW Conflict Tools Team.

local config = require("mwpluginpatches.config")
local intercept = require("mwpluginpatches.intercept")
local travel = require("mwsaveguard.immersive_travel")

local this = {}
local active = false
local current = nil

this.SAVE_PRIORITY = 100
this.SOURCE = "/mods/rfuzzo/immersivetravel/main.lua"
this.MESSAGE = travel.MESSAGE

function this.activeNow()
    return config.enabled == true
        and config.immersiveTravelAutosaveEnabled == true
        and config.isImmersiveTravelInstalled() == true
end

function this.isAutosaveRequest(e)
    return travel.isAutosaveRequest(e)
end

function this.isImmersiveTraveling(handlers)
    return travel.isImmersiveTraveling(handlers)
end

-- Runs before Immersive Travel's default-priority save handler (and before
-- Sophisticated Save System renames "autosave"). Returning false stops the
-- chain, so that handler never shows its box; the save stays blocked.
function this.onSave(e)
    current = e
    if not this.activeNow() then
        return
    end
    if not travel.isImmersiveTraveling() then
        return
    end
    if not travel.isAutosaveRequest(e) then
        return
    end
    return false
end

function this.init()
    if active then
        return true
    end
    if not this.activeNow() then
        return false
    end
    if type(event) ~= "table" or type(event.register) ~= "function" then
        return false
    end
    local ev = (tes3 and tes3.event) or {}
    event.register(ev.save or "save", this.onSave, { priority = this.SAVE_PRIORITY })
    intercept.wrapHandlers({
        label = "Immersive Travel",
        source = this.SOURCE,
        event = "save",
        what = "autosave silence",
        wrap = function(original)
            travel.noteTraveling(original)
            return function(e, ...)
                current = e
                if this.activeNow() and travel.isAutosaveRequest(e) then
                    local travelling = travel.isImmersiveTraveling()
                    if travelling then
                        return false
                    end
                end
                return original(e, ...)
            end
        end,
    })
    intercept.messageBoxDrop({
        label = "Immersive Travel",
        source = this.SOURCE,
        prefix = this.MESSAGE,
        when = function()
            return this.activeNow() and travel.isAutosaveRequest(current)
        end,
    })
    active = true
    logInfo("[mwpluginpatches] Immersive Travel: the cannot-save-while-travelling message is hidden for autosaves; a menu save or quicksave still shows it. Immersive Travel's files are not edited.")
    return true
end

return this
