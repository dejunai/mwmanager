
local logInfo = require("suitelog").info
-- Quest tidy, for every quest plugin at once, from MWSE\config\mwpluginpatches_quests.json (mwdialog_check --fix
-- reads the load order's dialogue for it, because MWSE can't read conditions or result scripts):
--   topics: a topic only one quest teaches and talks about is hidden once that quest is finished (the plugin's
--     unfiltered lines would keep offering it for the rest of the game).
--   stuck: a started quest whose finishing lines belong only to named speakers is closed when all of them are
--     gone: dead, or disabled for three game days running (another plugin took them out of the world). It
--     opens again if one of them comes back.
-- No plugin is edited. By dej (dejunai).

local questTidy = {}
local ready = false

local DISABLED_HOURS = 72
local hidden = {}          -- topic dialogue -> its quest's dialogue
local stuck = {}           -- quest dialogue -> { speaker ids }

local function finished(quest)
    local index = quest.journalIndex
    if not index or index <= 0 then return false end
    local info = quest:getJournalInfo(index)
    return info ~= nil and info.isQuestFinished == true
end

local function onInfoFilter(e)
    if not e.passes then return end          -- first: infoFilter runs for every response tried
    local quest = hidden[e.dialogue]
    if quest and finished(quest) then
        e.passes = false
    end
end

local function store()
    local data = tes3.player.data
    data.mwpluginpatches_questTidy = data.mwpluginpatches_questTidy or { since = {}, closed = {} }
    return data.mwpluginpatches_questTidy
end

-- true gone, false here, nil unknown (no such reference)
local function gone(id, since, now)
    local ref = tes3.getReference(id)
    if not ref then return nil end
    if ref.isDead or ref.deleted then return true end
    if not ref.disabled then
        since[id] = nil
        return false
    end
    since[id] = since[id] or now
    return now - since[id] >= DISABLED_HOURS
end

local function questOf(dialogue)
    for _, q in ipairs(tes3.worldController.quests) do
        for _, d in ipairs(q.dialogue) do
            if d == dialogue then return q end
        end
    end
end

local function setOpen(dialogue, open)
    local q = questOf(dialogue)
    if not q then return false end
    q.isFinished = not open
    q.isActive = open
    return true
end

local function checkStuck()
    if not tes3.player then return end
    local s = store()
    local now = tes3.getSimulationTimestamp()
    for quest, speakers in pairs(stuck) do
        local id = quest.id:lower()
        local closed = s.closed[id]
        if closed or (quest.journalIndex or 0) > 0 and not finished(quest) then
            local allGone, back = true, false
            for _, speaker in ipairs(speakers) do
                local g = gone(speaker, s.since, now)
                if g ~= true then allGone = false end
                if g == false then back = true end
            end
            if not closed and allGone and setOpen(quest, false) then
                s.closed[id] = true
                logInfo("[mwpluginpatches] Quest tidy: %s can't be finished any more (%s gone), closed.", quest.id,
                    table.concat(speakers, ", "))
                tes3.messageBox("A quest in your journal can no longer be finished and has been closed.")
            elseif closed and back and setOpen(quest, true) then
                s.closed[id] = nil
                logInfo("[mwpluginpatches] Quest tidy: %s opened again, a speaker who can finish it is back.", quest.id)
            elseif closed then
                setOpen(quest, false)             -- the flag may not survive a reload: set it again
            end
        end
    end
end

function questTidy.counts()                    -- for tests
    local t, q = 0, 0
    for _ in pairs(hidden) do t = t + 1 end
    for _ in pairs(stuck) do q = q + 1 end
    return t, q
end

function questTidy.init()
    if ready then return true end
    local data = mwse.loadConfig("mwpluginpatches_quests")
    if type(data) ~= "table" then
        logInfo("[mwpluginpatches] Quest tidy: MWSE\\config\\mwpluginpatches_quests.json is missing (run mwdialog_check --fix).")
        return false
    end
    local journal, topicType = tes3.dialogueType.journal, tes3.dialogueType.topic
    local quests = {}
    local function questDialogue(id)
        if quests[id] == nil then
            quests[id] = tes3.findDialogue({ topic = id, type = journal }) or false
        end
        return quests[id] or nil
    end
    local t, q = 0, 0
    for topic, questId in pairs(data.topics or {}) do
        local d, quest = tes3.findDialogue({ topic = topic, type = topicType }), questDialogue(questId)
        if d and quest then
            hidden[d] = quest
            t = t + 1
        end
    end
    for questId, speakers in pairs(data.stuck or {}) do
        local quest = questDialogue(questId)
        if quest and type(speakers) == "table" and #speakers > 0 then
            stuck[quest] = speakers
            q = q + 1
        end
    end
    if t > 0 then event.register(tes3.event.infoFilter, onInfoFilter) end
    if q > 0 then
        event.register(tes3.event.loaded, checkStuck)
        event.register(tes3.event.cellChanged, checkStuck)
    end
    ready = true
    logInfo("[mwpluginpatches] Quest tidy: %d quest topic(s) hidden after their quest, %d quest(s) closed if "
        .. "everyone who can finish them is gone.", t, q)
    return true
end

return questTidy
