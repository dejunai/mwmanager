
local logInfo = require("suitelog").info
-- Quest tidy, for every quest plugin at once, from MWSE\config\mwpluginpatches_quests.json (mwdialog_check --fix
-- reads the load order's dialogue for it, because MWSE can't read conditions or result scripts):
--   topics: a topic only one quest teaches and talks about is hidden once that quest is finished (the plugin's
--     unfiltered lines would keep offering it for the rest of the game).
--   stuck: a started quest whose finishing lines belong only to named speakers is taken off the journal's quest
--     lists (Active and All, also under abot's Smart Journal and Better Questlist) for as long as all of them
--     are gone: dead, deleted, or disabled by another plugin. No waiting: the quest is hidden the moment the
--     last one goes and listed again when one comes back. Nothing in the quest is changed, the journal pages
--     keep its entries, and the lists are only trimmed when the journal opens or a quest list is picked.
--     A disabled speaker counts as gone when a script in the load order disables them and nothing enables them
--     again (the "disables" list in the json, and the built-in list below), or when this save has already seen
--     them in the world (a person a quest switches on later starts disabled and must not hide their quest).
-- No plugin is edited. By MW Conflict Tools Team.

local questTidy = {}
local ready = false
local cfg                  -- the mwpluginpatches config: its switches are read when used, not when this loads

-- Known cases, for a json written before it had a "disables" list: Note to Hrisskar's only finisher is
-- disabled by The Vanilla Quest Tweaks' warn-Fargoth endings and by AFFargoth's bad-behaviour ending.
local KNOWN_STUCK = { nth_hrisskar = { "hrisskar flat-foot" } }
local KNOWN_DISABLED = { ["hrisskar flat-foot"] = true }

local hidden = {}          -- topic dialogue -> its quest's dialogue
local stuck = {}           -- quest dialogue -> { speaker ids }
local disables = {}        -- speaker id -> true: disabled by a plugin, never enabled again
local hiddenIds = {}       -- quest ids (lower case) off the lists right now
local hiddenNames = {}     -- the same quests' journal names (lower case)

local function flag(name)
    if cfg == nil then return true end
    return cfg.enabled ~= false and cfg[name] == true
end

local function finished(quest)
    local index = quest.journalIndex
    if not index or index <= 0 then return false end
    local info = quest:getJournalInfo(index)
    return info ~= nil and info.isQuestFinished == true
end

local function onInfoFilter(e)
    if not e.passes then return end          -- first: infoFilter runs for every response tried
    local quest = hidden[e.dialogue]
    if quest and flag("questTidyEnabled") and finished(quest) then
        e.passes = false
    end
end

local function store()
    local data = tes3.player.data
    data.mwpluginpatches_questTidy = data.mwpluginpatches_questTidy or {}
    local s = data.mwpluginpatches_questTidy
    s.seen = s.seen or {}                    -- speaker id -> true last seen gone, false last seen in the world
    return s
end

-- true gone, false here, nil unknown (never seen)
local function gone(id, s)
    local ref = tes3.getReference(id)
    if not ref then return s.seen[id] end                 -- deleted or never loaded: what we last saw
    if ref.isDead or ref.deleted then
        s.seen[id] = true
        return true
    end
    if ref.disabled then
        if disables[id] or s.seen[id] ~= nil then
            s.seen[id] = true
            return true
        end
        return false                                      -- may simply not have been switched on yet
    end
    s.seen[id] = false
    return false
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

-- An older version closed such quests for good (isFinished) after 72 game hours: open them again, they are
-- hidden from the lists instead now.
local function reopenClosed(s)
    if not s.closed then return end
    for quest in pairs(stuck) do
        if s.closed[quest.id:lower()] then setOpen(quest, true) end
    end
    s.closed, s.since = nil, nil
end

local function refresh()
    if not tes3.player then return end
    local s = store()
    reopenClosed(s)
    local ids, names = {}, {}
    for quest, speakers in pairs(stuck) do
        if (quest.journalIndex or 0) > 0 and not finished(quest) then
            local allGone = true
            for _, speaker in ipairs(speakers) do
                if gone(speaker, s) ~= true then allGone = false end      -- every speaker is looked at
            end
            if allGone then
                local id = quest.id:lower()
                ids[id] = true
                local ok, name = pcall(quest.loadQuestName, quest)
                if ok and type(name) == "string" and name ~= "" then names[name:lower()] = true end
                if not hiddenIds[id] then
                    logInfo("[mwpluginpatches] Quest tidy: %s is off the quest lists, %s gone.", quest.id,
                        table.concat(speakers, ", "))
                end
            elseif hiddenIds[quest.id:lower()] then
                logInfo("[mwpluginpatches] Quest tidy: %s is back on the quest lists.", quest.id)
            end
        end
    end
    hiddenIds, hiddenNames = ids, names
end

local function onWorldChange()
    if flag("questListHideEnabled") then refresh() end
end

-- a quest list entry: its dialogue (quest id) or its text ("0711 > Name", abot's Smart Journal puts a prefix
-- before the name, with ' > ' between)
local function listed(el)
    local d = el:getPropertyObject("PartHyperText_dialog")
    local id = d and type(d.id) == "string" and d.id:lower()
    if id and (hiddenIds[id] or hiddenNames[id]) then return true end
    local text = type(el.text) == "string" and el.text:lower()
    if not text then return false end
    if hiddenNames[text] then return true end
    local from = 1
    while true do
        local _, b = text:find(" > ", from, true)
        if not b then return false end
        if hiddenNames[text:sub(b + 1)] then return true end
        from = b + 1
    end
end

local loggedPrune = false

local function prune(menu)
    if not menu or not flag("questListHideEnabled") then return end
    if next(hiddenIds) == nil then return end
    local scroll = menu:findChild(tes3ui.registerID("MenuJournal_topicscroll"))
    local pane = scroll and scroll:findChild(tes3ui.registerID("PartScrollPane_pane"))
    local kids = pane and pane.children
    if not kids then return end
    local doomed = {}
    for i = 1, #kids do
        if listed(kids[i]) then doomed[#doomed + 1] = kids[i] end
    end
    if #doomed > 0 then
        for _, el in ipairs(doomed) do el:destroy() end
        pane:updateLayout()
        if scroll.widget then scroll.widget:contentsChanged() end
        if not loggedPrune then
            loggedPrune = true
            logInfo("[mwpluginpatches] Quest tidy: %d quest(s) taken off the journal's quest list.", #doomed)
        end
    end
end

-- Smart Journal and Better Questlist rebuild or redo the quest list after the journal opens or a bookmark is
-- clicked. A rebuild can reuse the rows and change only their contents.
local function afterJournalUpdate(e)
    prune(e.source)
end

local function afterListPicked(e)                -- Quests / Active / All bookmark clicked: the list is rebuilt
    if not flag("questListHideEnabled") then return end
    refresh()
    prune(e.source:getTopLevelMenu())
end

local BOOKMARKS = { "MenuJournal_button_bookmark_quests", "MenuJournal_button_bookmark_quests_active",
                    "MenuJournal_button_bookmark_quests_all" }

local function onJournalOpened(e)
    local menu = e.element
    if e.newlyCreated then
        if menu.registerAfter then menu:registerAfter("update", afterJournalUpdate) end
        for _, name in ipairs(BOOKMARKS) do
            local button = menu:findChild(tes3ui.registerID(name))
            if button then button:registerAfter("mouseClick", afterListPicked) end
        end
    end
    if flag("questListHideEnabled") then
        refresh()
        prune(menu)
    end
end

function questTidy.counts()                    -- for tests
    local t, q = 0, 0
    for _ in pairs(hidden) do t = t + 1 end
    for _ in pairs(stuck) do q = q + 1 end
    return t, q
end

function questTidy.init(config)
    if ready then return true end
    cfg = config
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
    local function addStuck(questId, speakers)
        local quest = questDialogue(questId)
        if quest and not stuck[quest] and type(speakers) == "table" and #speakers > 0 then
            stuck[quest] = speakers
            q = q + 1
        end
    end
    for questId, speakers in pairs(data.stuck or {}) do addStuck(questId, speakers) end
    for questId, speakers in pairs(KNOWN_STUCK) do addStuck(questId, speakers) end
    for id in pairs(KNOWN_DISABLED) do disables[id] = true end
    for _, id in ipairs(type(data.disables) == "table" and data.disables or {}) do
        if type(id) == "string" then disables[id] = true end
    end
    if t > 0 then event.register(tes3.event.infoFilter, onInfoFilter) end
    if q > 0 then
        event.register(tes3.event.loaded, onWorldChange)
        event.register(tes3.event.cellChanged, onWorldChange)
        event.register(tes3.event.uiActivated, onJournalOpened, { filter = "MenuJournal" })
    end
    ready = true
    logInfo("[mwpluginpatches] Quest tidy: %d quest topic(s) hidden after their quest, %d quest(s) off the quest "
        .. "lists while everyone who can finish them is gone.", t, q)
    return true
end

return questTidy
