
local logInfo = require("suitelog").info
-- Trainer Log: the 27 training topics are added once per loaded game (on load, or when the first trainer is
-- talked to), and UI Expansion's training menu icons are scaled every time that menu opens. The topic hook on
-- MenuDialog is one-shot: it is registered only while the topics are still to be added and comes off once they
-- are. The icon scaling stays (it runs whenever a training menu opens). By MW Conflict Tools Team.

local config = require("mwpluginpatches.config")
local intercept = require("mwpluginpatches.intercept")

local trainerLogUnlock = {}
local dialogHooked = false

local TRAINING_TOPICS = {
    "Training - Acrobatics",
    "Training - Alchemy",
    "Training - Alteration",
    "Training - Armorer",
    "Training - Athletics",
    "Training - Axe",
    "Training - Block",
    "Training - Blunt Weapon",
    "Training - Conjuration",
    "Training - Destruction",
    "Training - Enchant",
    "Training - Hand-to-Hand",
    "Training - Heavy Armor",
    "Training - Illusion",
    "Training - Light Armor",
    "Training - Long Blade",
    "Training - Marksman",
    "Training - Medium Armor",
    "Training - Mercantile",
    "Training - Mysticism",
    "Training - Restoration",
    "Training - Security",
    "Training - Short Blade",
    "Training - Sneak",
    "Training - Spear",
    "Training - Speechcraft",
    "Training - Unarmored",
}

local unlocked = false

local id_skill_1 = tes3ui.registerID("UIEXP_MenuTraining_Skill1")
local id_skill_2 = tes3ui.registerID("UIEXP_MenuTraining_Skill2")
local id_skill_3 = tes3ui.registerID("UIEXP_MenuTraining_Skill3")

local function onMenuServiceTraining(e)
    local menu = e.element or tes3ui.findMenu("MenuServiceTraining")
    if not menu then return end

    local ids = { id_skill_1, id_skill_2, id_skill_3 }
    for _, btnId in ipairs(ids) do
        local block = menu:findChild(btnId)
        if block and block.children and block.children[1] then
            local border = block.children[1]
            if border.children then
                for _, child in ipairs(border.children) do
                    if child.type == tes3.uiElementType.image and child.contentPath then
                        local path = child.contentPath
                        if path:lower():find("icons") and (path:lower():find("/k/") or path:lower():find("\\k\\")) then
                            local rfdPath = path:gsub("[\\/][kK][\\/]", "/RFD/"):gsub("[\\/][kK][\\/]", "\\RFD\\")
                            if tes3.getFileExists(rfdPath) or lfs.attributes("Data Files/" .. rfdPath) or lfs.attributes("data files/" .. rfdPath) then
                                child.contentPath = rfdPath
                            end
                            child.width = 128
                            child.height = 128
                            child.scaleMode = true
                        end
                    end
                end
            end
        end
    end
    menu:updateLayout()
end

local onMenuDialog

local function hookDialog(on)
    if on and not dialogHooked then
        dialogHooked = true
        event.register(tes3.event.uiActivated, onMenuDialog, { filter = "MenuDialog" })
    elseif not on and dialogHooked then
        dialogHooked = false
        event.unregister(tes3.event.uiActivated, onMenuDialog, { filter = "MenuDialog" })
    end
end

local function unlockTopics()
    if unlocked then return end
    for _, topic in ipairs(TRAINING_TOPICS) do
        tes3.addTopic({ topic = topic })
    end
    unlocked = true
    logInfo("[mwpluginpatches] Trainer Log: auto-unlocked 27 training topics.")
end

onMenuDialog = function(e)
    if unlocked then return end
    local serviceActor = tes3ui.getServiceActor()
    if serviceActor and serviceActor.reference and serviceActor.reference.baseObject then
        local ai = serviceActor.reference.baseObject.aiConfig
        if ai and ai.offersTraining then
            unlockTopics()
            intercept.afterDispatch(function() if unlocked then hookDialog(false) end end)
        end
    end
end

-- Trainer Log writes one line per trainer it knows by ID, so trainers added by other mods get none and the
-- topics never show for them. For such a trainer, the first line of each of their three trained skills' topics
-- passes, and its text is rebuilt in Trainer Log's own wording from that trainer's skill and cell.
local topicSkill, known, carriers = nil, {}, {}

local function skillOfTopic(dialogue)
    if not topicSkill then
        topicSkill = {}
        for skill = 0, 26 do topicSkill["training - " .. tes3.getSkillName(skill):lower()] = skill end
    end
    return topicSkill[dialogue.id:lower()]
end

local function knownTrainers(dialogue)
    local set = known[dialogue]
    if not set then
        set = {}
        for _, info in pairs(dialogue.info) do
            if info.actor then set[info.actor.id:lower()] = true end
            carriers[dialogue] = carriers[dialogue] or info
        end
        known[dialogue] = set
    end
    return set
end

-- The engine trains an NPC's three highest skills.
local function trainedValue(reference, skill)
    local mobile = reference and reference.mobile
    if not mobile or not mobile.skills then return nil end
    local value = mobile.skills[skill + 1].base
    local higher = 0
    for i, stat in ipairs(mobile.skills) do
        if i ~= skill + 1 and (stat.base > value or (stat.base == value and i < skill + 1)) then higher = higher + 1 end
    end
    if higher < 3 then return value end
end

local function unlistedTrainer(reference, dialogue)
    local base = reference and reference.baseObject
    local ai = base and base.aiConfig
    if not ai or not ai.offersTraining or knownTrainers(dialogue)[base.id:lower()] then return nil end
    return trainedValue(reference, skillOfTopic(dialogue))
end

-- A trainer who would refuse the Training service (Elone until you are a Blade, low
-- disposition, Service Requirements...) does not tell what they teach. This uses the
-- same check as the Training button. Looking up Service Refusal with getInfo was
-- matching Info Refusal ("Some words should be shared only by friends"), which hid
-- the topics for strangers who would still train.
local function refusesTraining(reference)
    if not reference or not tes3.checkMerchantOffersService then return nil end
    local service = tes3.merchantService and tes3.merchantService.training or 0x4000
    local offers, reply = tes3.checkMerchantOffersService({
        reference = reference,
        service = service,
        context = tes3.dialogueFilterContext.serviceTraining,
    })
    if offers then return nil end
    return reply or true
end

-- One log line per trainer and refusal, so a trainer whose topics stay hidden can be traced in mwsuite.log.
local reported = {}

local function refusalId(refusal)
    if type(refusal) == "table" or type(refusal) == "userdata" then return refusal.id end
end

local function onInfoFilter(e)
    if not skillOfTopic(e.dialogue) then return end
    if not e.passes and unlistedTrainer(e.reference, e.dialogue) and carriers[e.dialogue] == e.info then e.passes = true end
    if e.passes then
        local refusal = refusesTraining(e.reference)
        if refusal then
            e.passes = false
            local base = e.reference and e.reference.baseObject
            local key = tostring(base and base.id) .. tostring(refusalId(refusal) or "noreply")
            if not reported[key] then
                reported[key] = true
                -- never read the refusal's text: that raises infoGetText, and other mods' handlers (Hide the Skooma) act on it
                local src, rid = "the training service", "refused"
                if type(refusal) == "table" or type(refusal) == "userdata" then
                    src = tostring(refusal.sourceMod)
                    rid = tostring(refusalId(refusal) or "?")
                end
                logInfo("[mwpluginpatches] Trainer Log: %s's training topics are hidden: a refusal from %s passes (info %s).",
                    tostring(base and base.id), src, rid)
            end
        end
    end
end

local function place(cell)
    if not cell then return "" end
    if cell.isInterior then return cell.name or cell.id end
    local name = cell.name or (cell.region and cell.region.name) or cell.id
    return string.format("%s (%d,%d)", name, cell.gridX, cell.gridY)
end

local function onInfoGetText(e)
    for dialogue, info in pairs(carriers) do
        if info == e.info then
            local actor = tes3ui.getServiceActor()
            local reference = actor and actor.reference
            local value = unlistedTrainer(reference, dialogue)
            if not value then return end
            local skillName = tes3.getSkillName(skillOfTopic(dialogue))
            if value >= 100 then
                e.text = string.format("Yes, I am a Master in %s; I can train you to the maximum level of 100. -%s",
                    skillName, place(reference.cell))
            else
                local rank = value < 25 and "a Novice" or value < 50 and "an Apprentice" or value < 75 and "a Journeyman" or "an Expert"
                e.text = string.format("Yes, I am %s in %s. I can train you up to level %d. -%s",
                    rank, skillName, value, place(reference.cell))
            end
            return
        end
    end
end

function trainerLogUnlock.dialogHooked() return dialogHooked end   -- for tests
trainerLogUnlock.onInfoFilter, trainerLogUnlock.onInfoGetText = onInfoFilter, onInfoGetText   -- for tests

function trainerLogUnlock.init()
    if not config.trainerLogUnlockEnabled or not config.isTrainerLogActive() then
        return
    end

    event.register(tes3.event.loaded, function()
        unlocked = false
        if config.trainerLogAutoUnlockOnLoad then
            unlockTopics()
        end
        hookDialog(not unlocked)
    end)

    event.register(tes3.event.uiActivated, onMenuServiceTraining, { filter = "MenuServiceTraining", priority = -10 })
    event.register(tes3.event.infoFilter, onInfoFilter)
    event.register(tes3.event.infoGetText, onInfoGetText)
    logInfo("[mwpluginpatches] Trainer Log topic unlock and training icon scaling patches active.")
end

return trainerLogUnlock
