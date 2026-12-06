
local logInfo = require("suitelog").info
-- Immersive Travel (rfuzzo) adds a "Take me to..." button on the
-- dialogue menu for caravaners, shipmasters, and other guides. That
-- button is added whenever the speaker has travel destinations, even
-- if a Service Refusal info would block vanilla travel -- Sorry We're
-- Closed night hours, and vanilla cases such as Blatta Hateria before
-- the Holamayan trip. Here, Immersive Travel's files are not edited.
-- Take me to... is never removed: both it and vanilla Travel stay. A
-- click on it asks the engine's Travel service check
-- (tes3.checkMerchantOffersService, the check the vanilla Travel button
-- makes). If that refuses with a Service Refusal reply, Immersive
-- Travel is not started and the NPC refuses in the dialogue exactly as
-- vanilla does: the click is handed to the vanilla Travel button, so the
-- engine shows its own refusal line. With no vanilla Travel button, a
-- short generic line is shown in the dialogue instead.
--
-- This module never reads an info's text. Reading it raises MWSE's
-- infoGetText, and Hide the Skooma answers that event for 16 Service
-- Refusal infos by taking the player's skooma and moon sugar. The check
-- runs only on a click (never when the menu opens), and the refusal shown
-- is the engine's own, so Hide the Skooma sees exactly what a vanilla
-- Travel click gives it. Matching uses only the engine check or filter
-- (dialogue:getInfo, or info:filter), which does not read text.
-- By MW Conflict Tools Team.

local config = require("mwpluginpatches.config")

local this = {}
local active = false

this.BUTTON_ID = "rf_id_travel_button"
this.VANILLA_TRAVEL_ID = "MenuDialog_service_travel"
this.DIALOGUE_ID = "Service Refusal"
this.HOOK_PROPERTY = "mwpluginpatches_hoursHooked"
-- shown only when there is no vanilla Travel button to hand the click to; %s is the speaker's name
this.REFUSAL_TEXT = "%s won't take you anywhere right now."
this.FALLBACK_TEXT = "No one will take you anywhere right now."
this.MENU_PRIORITY = -100

function this.activeNow()
    return config.enabled == true
        and config.immersiveTravelHoursEnabled == true
        and config.isImmersiveTravelInstalled() == true
end

function this.serviceTravelContext()
    local ctx = tes3 and tes3.dialogueFilterContext
    if type(ctx) == "table" and type(ctx.serviceTravel) == "number" then
        return ctx.serviceTravel
    end
    return 14
end

function this.getServiceRefusalDialogue()
    if not (tes3 and tes3.findDialogue) then return nil end
    local typ = tes3.dialogueType and tes3.dialogueType.service
    local page = tes3.dialoguePage and tes3.dialoguePage.service and tes3.dialoguePage.service.serviceRefusal
    local ok, dialogue = pcall(tes3.findDialogue, {
        topic = this.DIALOGUE_ID,
        type = typ,
        page = page,
    })
    if ok and dialogue then return dialogue end
    ok, dialogue = pcall(tes3.findDialogue, { topic = this.DIALOGUE_ID })
    if ok then return dialogue end
    return nil
end

local function eachInfo(dialogue, fn)
    if not dialogue or not dialogue.info then return end
    local list = dialogue.info
    local ok, n = pcall(function() return #list end)
    if ok and type(n) == "number" and n > 0 then
        for i = 1, n do
            local info = list[i]
            if info and fn(info) then return end
        end
        return
    end
    if type(tes3) == "table" and type(tes3.iterate) == "function" then
        local iterOk, stopped = pcall(function()
            for info in tes3.iterate(list) do
                if info and fn(info) then return true end
            end
        end)
        if iterOk and stopped then return end
    end
    -- never test .text here: on a real info that read raises infoGetText
    if type(list) == "table" and (list.filter or list.sourceMod or list.id) then
        local node = list
        local seen = 0
        while node and seen < 10000 do
            seen = seen + 1
            if fn(node) then return end
            node = node.nextIn or node.next
        end
    end
end

local function actorAndReference(mobileOrRef)
    if not mobileOrRef then return nil, nil end
    if mobileOrRef.reference then
        local ref = mobileOrRef.reference
        local npc = ref.baseObject or ref.object or mobileOrRef.object
        return npc, ref
    end
    if mobileOrRef.object or mobileOrRef.baseObject then
        local npc = mobileOrRef.baseObject or mobileOrRef.object
        return npc, mobileOrRef
    end
    return mobileOrRef, mobileOrRef
end

function this.infoApplies(info, actor, reference, dialogue)
    if not info or type(info.filter) ~= "function" then return false end
    local source = this.serviceTravelContext()
    local ok, passes = pcall(function()
        return info:filter(actor, reference, source, dialogue)
    end)
    return ok and passes == true
end

function this.travelService()
    local services = tes3 and tes3.merchantService
    if type(services) == "table" and services.travel ~= nil then return services.travel end
    return nil
end

-- The engine's own answer for the Travel service: tes3.checkMerchantOffersService runs
-- the same check as the vanilla Travel button, Service Refusal infos included, with the
-- service's own rules (disposition, faction, crime). Returns handled, info: handled is
-- false when that function is missing, so the caller falls back to the plain filter.
-- Only a refusal reply blocks the click; "no travel service" alone is Immersive
-- Travel's business (its own routes need no vanilla service). Travel is no flag in
-- tes3.merchantService (it comes from destinations), so the service is left out and
-- the check is the generic dialogue one in the Travel context. Requiring the service
-- sent every click to the bare filter below, which refused in daylight (2026-11-29).
function this.engineRefusal(reference)
    if not (tes3 and type(tes3.checkMerchantOffersService) == "function") then return false, nil end
    if not reference then return false, nil end
    local ok, offers, reply = pcall(tes3.checkMerchantOffersService, {
        reference = reference,
        service = this.travelService(),
        context = this.serviceTravelContext(),
    })
    if not ok then return false, nil end
    if offers == false and reply ~= nil then return true, reply end
    return true, nil
end

-- First Service Refusal info the engine would use for a Travel click,
-- from any plugin. The engine's service check is preferred: a bare filter of the
-- Service Refusal topic (dialogue:getInfo) is not the check the Travel button makes
-- and can match where vanilla Travel is served (Take me to... went missing in
-- daylight, 2026-11-29). dialogue:getInfo and a manual walk are the fallbacks.
function this.findRefusalInfo(mobileOrRef)
    local actor, reference = actorAndReference(mobileOrRef)
    local subject = reference or actor
    if not subject then return nil end
    local handled, refusal = this.engineRefusal(reference)
    if handled then return refusal end
    local dialogue = this.getServiceRefusalDialogue()
    if not dialogue then return nil end
    if type(dialogue.getInfo) == "function" then
        local ok, info = pcall(function()
            return dialogue:getInfo({ actor = subject, context = this.serviceTravelContext() })
        end)
        if ok and info then return info end
    end
    local found
    eachInfo(dialogue, function(info)
        if this.infoApplies(info, actor, reference, dialogue) then
            found = info
            return true
        end
    end)
    return found
end

-- Older name, kept so earlier tests or callers still resolve.
this.findClosedInfo = this.findRefusalInfo

-- The generic line, used only without a vanilla Travel button. Not the refusal info's text (see
-- the header): the speaker's name, read from the actor, never from the info.
function this.refusalText(mobileOrRef)
    local actor = actorAndReference(mobileOrRef)
    local ok, name = pcall(function() return actor and actor.name end)
    if ok and type(name) == "string" and name ~= "" then
        return string.format(this.REFUSAL_TEXT, name)
    end
    return this.FALLBACK_TEXT
end

-- Generic line in the dialogue text (tes3ui.showDialogueMessage), or a message box without it.
function this.showRefusal(text)
    if type(text) ~= "string" or text == "" then
        text = this.FALLBACK_TEXT
    end
    if tes3ui and type(tes3ui.showDialogueMessage) == "function" then
        local ok = pcall(tes3ui.showDialogueMessage, { text = text })
        if ok then return end
    end
    if tes3 and tes3.messageBox then
        tes3.messageBox(text)
    end
end

-- The vanilla Travel button on the same dialogue menu, when the speaker has one.
function this.vanillaTravelButton(menu)
    if not menu or type(menu.findChild) ~= "function" then return nil end
    local ok, button = pcall(menu.findChild, menu, this.VANILLA_TRAVEL_ID)
    if ok and button and button.visible ~= false then return button end
    return nil
end

-- Hand the click to vanilla Travel: the engine makes the same service check and, refusing,
-- shows the NPC's own Service Refusal reply in the dialogue (no travel menu opens).
function this.vanillaRefusal(menu)
    local button = this.vanillaTravelButton(menu)
    if not button or type(button.triggerEvent) ~= "function" then return false end
    local ok = pcall(button.triggerEvent, button, "mouseClick")
    return ok
end

function this.onTravelClick(mobileOrRef, menu)
    if not this.activeNow() then return end
    local info = this.findRefusalInfo(mobileOrRef)
    if not info then return end
    if not this.vanillaRefusal(menu) then
        this.showRefusal(this.refusalText(mobileOrRef))
    end
    return false   -- Immersive Travel is not started
end

local function hookClick(button, mobile, menu)
    if not button or button.getPropertyBool and button:getPropertyBool(this.HOOK_PROPERTY) then
        return
    end
    if type(button.registerBefore) == "function" then
        button:registerBefore("mouseClick", function()
            return this.onTravelClick(mobile, menu)
        end)
    end
    if type(button.setPropertyBool) == "function" then
        button:setPropertyBool(this.HOOK_PROPERTY, true)
    end
end

function this.onMenuDialog(e)
    if not this.activeNow() then return end
    if not e or not e.element then return end
    local menu = e.element
    if type(menu.findChild) ~= "function" then return end
    local button = menu:findChild(this.BUTTON_ID)
    if not button then return end
    local mobile
    if type(menu.getPropertyObject) == "function" then
        mobile = menu:getPropertyObject("PartHyperText_actor")
    end
    -- the button always stays; the refusal check waits for a click
    hookClick(button, mobile, menu)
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
    event.register("uiActivated", this.onMenuDialog, { filter = "MenuDialog", priority = this.MENU_PRIORITY })
    active = true
    logInfo("[mwpluginpatches] Immersive Travel: Take me to... gives the NPC's Service Refusal reply instead of travelling when vanilla Travel would refuse. Immersive Travel's files are not edited.")
    return true
end

return this