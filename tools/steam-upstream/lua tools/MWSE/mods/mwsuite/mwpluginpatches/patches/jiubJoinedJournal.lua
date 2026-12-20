local logInfo = require("suitelog").info
-- Friends & Frens: Jiub's quest (aa_FF_jiub) stays at stage 1, "I was told Jiub was looking for me in Seyda Neen...",
-- from the rumor until the cliff racer hunt is done, so after he joins the journal still says to go and find him.
-- Once he has joined (his companion variable is 1), the journal shows JOINED_TEXT for that entry instead, the way a
-- journal typo fix is shown (textFixes.addJournalSwap): the quest stage and the stored entry are not changed, and
-- the text is swapped each time the journal pages are drawn. The join is remembered in the save (player data), so a
-- later "wait here" or an unloaded cell doesn't bring the old text back; a new game starts without it.
-- Checked on leaving a menu (the dialogue he joins in) and as the journal is drawn; the menu check comes off once
-- the join is seen. Friends & Frens' files are not edited. By MW Conflict Tools Team.

local textFixes = require("mwpluginpatches.patches.textFixes")
local suiteScript = require("suitescript")
local intercept = require("mwpluginpatches.intercept")   -- afterDispatch: unregister once the event is over

local this = {}

this.JIUB = "aa_comp_jiub"
this.STAGE_1_TEXT = "I was told Jiub was looking for me in Seyda Neen. I should talk to him if I want company on my journeys."
this.JOINED_TEXT = "Jiub joined me in Seyda Neen and travels with me now. He can't stand cliff racers; once we've killed "
    .. "twenty of them together, I should ask him about cliff racers."
local KEY = "mwpluginpatches_jiubJoined"

local started = false
local watching = false

--- True once Jiub has joined in this game (remembered in the player's data).
function this.joined()
    local player = tes3.player
    local data = player and player.data
    if not data then return false end
    if data[KEY] then return true end
    local ctx = suiteScript.context(tes3.getReference(this.JIUB))   -- nil while his script has no instance
    if ctx and ctx.companion == 1 then
        data[KEY] = true
        logInfo("[mwpluginpatches] Friends & Frens: Jiub joined; his journal entry now says so.")
        return true
    end
    return false
end

local function onMenuExit()
    if this.joined() and watching then
        watching = false
        intercept.afterDispatch(function()        -- not from inside the menuExit dispatch itself
            if not watching then event.unregister(tes3.event.menuExit, onMenuExit) end
        end)
    end
end

local function onLoaded()
    local seen = this.joined()
    if not seen and not watching then
        event.register(tes3.event.menuExit, onMenuExit)
        watching = true
    elseif seen and watching then
        event.unregister(tes3.event.menuExit, onMenuExit)
        watching = false
    end
end

function this.init()
    if started then return true end
    started = true
    textFixes.addJournalSwap(this.STAGE_1_TEXT, this.JOINED_TEXT, this.joined)
    event.register(tes3.event.loaded, onLoaded)
    logInfo("[mwpluginpatches] Friends & Frens: Jiub's journal entry is updated once he joins.")
    return true
end

return this
