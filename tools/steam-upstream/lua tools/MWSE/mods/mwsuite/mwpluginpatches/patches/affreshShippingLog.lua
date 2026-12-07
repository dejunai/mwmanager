
local logInfo = require("suitelog").info
-- AFFresh (AFFresh.esm): Raflod the Braggart's "fetch a book" quest (journal
-- AF_BraggingRights) only accepts bk_Warehouse_log. Other mods place books with
-- the same name, Warehouse Shipping Log, under a different id (Animated Morrowind's
-- AM_Warehouse_log in the Census and Excise Office, for one), so a copy the player
-- reasonably brings him does not count. Here, AFFresh's files are not edited. Any
-- BOOK whose name is exactly "Warehouse Shipping Log" is treated as a copy: the
-- "Did you find it?" line is offered at stage 10 when the combined count is at
-- least one, and the aliases are converted to bk_Warehouse_log before the result
-- script so RemoveItem succeeds and the two-copy bonus uses that combined count.
--
-- The three lines are recognised by their INFO id only (checked against
-- AFFresh.esm 1.3b). Never read an info's text or result here: on a real
-- tes3dialogueInfo, info.text loads the line from the plugin into the engine's
-- shared buffer and raises infoGetText. Done for every candidate of every walk,
-- that replaced the result the game was about to run, so greetings and Choice
-- answers ran "Journal AF_BraggingRights 10" instead of their own scripts.
-- By MW Conflict Tools Team.

local config = require("mwpluginpatches.config")

local this = {}
local ready = false
local aliases = nil

local TOPIC = "fetch a book"
local QUEST = "AF_BraggingRights"
local STAGE = 10
local CANONICAL = "bk_Warehouse_log"
local DISPLAY_NAME = "Warehouse Shipping Log"
local SPEAKER = "raflod the braggart"

-- AFFresh.esm, topic "fetch a book", speaker raflod the braggart
this.PROMPT_INFO = "2088928468298011999"    -- "Did you find it?" with Choice "Give him the book" 1 "Say no" 2
this.GIVE_ONE_INFO = "1344432387246429689"  -- Choice 1, RemoveItem bk_Warehouse_log 1
this.GIVE_TWO_INFO = "118519011561118105"   -- Choice 1, RemoveItem bk_Warehouse_log 2

local function idOf(info)
    if not info then return nil end
    local ok, id = pcall(function() return info.id end)
    if ok and id ~= nil then return tostring(id) end
    return nil
end

-- the prompt is only forced for its own speaker: e.passes can be false because
-- someone else is being asked
local function isSpeaker(e)
    local ok, id = pcall(function()
        local ref = e.reference
        local obj = ref and (ref.baseObject or ref.object)
        return obj and obj.id
    end)
    return ok and type(id) == "string" and id:lower() == SPEAKER
end

local function isFetchTopic(dialogue)
    return dialogue ~= nil and dialogue.id ~= nil and tostring(dialogue.id):lower() == TOPIC
end

function this.isPromptInfo(info)
    return idOf(info) == this.PROMPT_INFO
end

function this.isGiveTwoInfo(info)
    return idOf(info) == this.GIVE_TWO_INFO
end

function this.isGiveOneInfo(info)
    return idOf(info) == this.GIVE_ONE_INFO
end

local function isOurs(info)
    local id = idOf(info)
    return id == this.PROMPT_INFO or id == this.GIVE_ONE_INFO or id == this.GIVE_TWO_INFO
end

local function collectAliases()
    local ids, seen = {}, {}
    if not (tes3 and tes3.iterateObjects and tes3.objectType and tes3.objectType.book) then
        aliases = ids
        return ids
    end
    -- case and spaces are ignored: Morrowind.esm and Unique Uniques name bk_Warehouse_log "Warehouse shipping log"
    local wanted = DISPLAY_NAME:lower()
    for book in tes3.iterateObjects(tes3.objectType.book) do
        local name = book and type(book.name) == "string" and book.name:lower():gsub("^%s+", ""):gsub("%s+$", "")
        if name == wanted and book.id then
            local key = tostring(book.id):lower()
            if not seen[key] then
                seen[key] = true
                ids[#ids + 1] = book.id
            end
        end
    end
    aliases = ids
    return ids
end

local function aliasList()
    if aliases == nil then collectAliases() end
    return aliases or {}
end

local function itemCount(id)
    if not (tes3 and tes3.player and tes3.getItemCount) then return 0 end
    return tes3.getItemCount({ reference = tes3.player, item = id }) or 0
end

function this.combinedCount()
    local n = 0
    local seen = {}
    for _, id in ipairs(aliasList()) do
        local key = tostring(id):lower()
        if not seen[key] then
            seen[key] = true
            n = n + itemCount(id)
        end
    end
    return n
end

function this.convertAliases()
    if not (tes3 and tes3.player and tes3.removeItem and tes3.addItem) then return 0 end
    if tes3.getObject and tes3.getObject(CANONICAL) == nil then return 0 end
    local moved = 0
    for _, id in ipairs(aliasList()) do
        if tostring(id):lower() ~= CANONICAL:lower() then
            local c = itemCount(id)
            if c > 0 then
                tes3.removeItem({ reference = tes3.player, item = id, count = c, playSound = false })
                tes3.addItem({ reference = tes3.player, item = CANONICAL, count = c, playSound = false })
                moved = moved + c
            end
        end
    end
    return moved
end

local function journalIndex()
    if not (tes3 and tes3.getJournalIndex) then return nil end
    return tes3.getJournalIndex({ id = QUEST }) or 0
end

local function journalReady()
    return journalIndex() == STAGE
end

-- one MWSE.log line each time what Raflod's "Did you find it?" is judged on changes (stage, copies carried):
-- enough to tell from the log why a book did or did not count
local lastReport = nil
function this.report(stage)
    local parts = {}
    for _, id in ipairs(aliasList()) do
        local c = itemCount(id)
        if c > 0 then parts[#parts + 1] = string.format("%s x%d", tostring(id), c) end
    end
    local carried = #parts > 0 and table.concat(parts, ", ") or "none"
    local key = tostring(stage) .. "|" .. carried
    if key == lastReport then return false end
    lastReport = key
    logInfo("[mwpluginpatches] AFFresh: Raflod's 'fetch a book' at %s %s; Warehouse Shipping Logs carried: %s "
        .. "(%d id(s) count as the log).", QUEST, tostring(stage), carried, #aliasList())
    return true
end

-- cheapest test first: the topic, then the journal stage, and only then the info's id
-- (the report reads only the speaker and the journal, never the info)
local function onInfoFilter(e)
    if not isFetchTopic(e.dialogue) then return end
    if isSpeaker(e) then this.report(journalIndex()) end
    if not journalReady() then return end
    local info = e.info
    if not isOurs(info) then return end
    -- the give-one / give-two lines need the converted book to pass their own conditions; the prompt only needs
    -- the combined count, so filtering the prompt converts nothing before the player answers
    if not this.isPromptInfo(info) and this.combinedCount() >= 1 then
        this.convertAliases()
    end
    if e.passes then return end
    -- only the prompt: the give-one / give-two lines also require Choice == 1,
    -- which this handler does not test. After convert, those lines pass on their own.
    if this.isPromptInfo(info) and isSpeaker(e) and this.combinedCount() >= 1 then
        e.passes = true
    end
end

local function onInfoResponse(e)
    if not isFetchTopic(e.dialogue) then return end
    if not journalReady() then return end
    if not isOurs(e.info) then return end
    this.convertAliases()
end

local function onLoaded()
    aliases = nil
    lastReport = nil
    collectAliases()
end

function this.init()
    if ready then return true end
    if not config.affreshShippingLogEnabled or not config.isAFFreshActive() then
        return false
    end
    event.register(tes3.event.infoFilter, onInfoFilter)
    event.register(tes3.event.infoResponse, onInfoResponse)
    event.register(tes3.event.loaded, onLoaded)
    if tes3.iterateObjects then collectAliases() end
    ready = true
    logInfo("[mwpluginpatches] AFFresh: any Warehouse Shipping Log counts for Raflod's fetch-a-book quest.")
    return true
end

return this
