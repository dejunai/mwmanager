local suiteScript = require("suitescript")

local logInfo = require("suitelog").info
-- Guild of Vampire Hunters: the rumor stage of "Vampire Hunters: Kill Merta"
-- (VH_Merta index 1, INFO 13776209862664423254) is flagged Finished, so the
-- Vivec rumor (latest rumors INFO 2752622354292611467, result
-- "Journal VH_Merta 1") completes the quest. The plugin is not edited and the
-- journal info keeps its Finished flag. Instead, when that rumor is spoken its
-- result is rewritten the way mwteleportguard rewrites commands: the original
-- result is blocked and run again with "Journal VH_Merta 1" changed to
-- "SetJournalIndex VH_Merta 1". The quest index still moves to 1 (so the rumor
-- is not repeated), but no journal entry is added and the quest is not
-- finished. The journal event from that one call is stopped before other mods
-- see it, so notification mods do not announce "Quest Finished" for it.
-- The rumor line is also hidden from:
--   * Ordinators. It uses NotClass Ordinator, which YAGD's Guard-class
--     ordinators (for example SP_ordinator wan) slip past; speakers whose name
--     or id contains "ordinator" are blocked.
--   * NoLore speakers. Vanilla rumors skip any speaker whose script declares a
--     NoLore local; this line has no such filter, so (for example) Imperial
--     Employment Office's Augustus Severinus could tell it.
-- Event-driven only (infoFilter, infoResponse, journal); nothing runs per frame.
-- By MW Conflict Tools Team.

local config = require("mwpluginpatches.config")

local this = {}
local ready = false

local QUEST = "VH_Merta"
local RUMOR_INDEX = 1
local RUMOR_TOPIC_INFO = "2752622354292611467"
local NOLORE_NAMES = { nolore = true, t_local_nolore = true }

local suppressJournal = false

local function hasOrdinator(s)
    return type(s) == "string" and s:lower():find("ordinator", 1, true) ~= nil
end

local function speakerIdAndName(e)
    local id, name
    local function take(obj)
        if not obj then return end
        if obj.id and not id then id = obj.id end
        if obj.name and not name then name = obj.name end
        if obj.baseObject then
            if obj.baseObject.id and not id then id = obj.baseObject.id end
            if obj.baseObject.name and not name then name = obj.baseObject.name end
        end
    end
    if e then
        take(e.actor)
        if e.reference then
            take(e.reference)
            take(e.reference.object)
            take(e.reference.baseObject)
        end
    end
    return id, name
end

local function isOrdinatorSpeaker(e)
    local id, name = speakerIdAndName(e)
    return hasOrdinator(id) or hasOrdinator(name)
end

local function scriptHasNoLore(script)
    if not script then return nil end
    local getter = script.getVariableData
    if type(getter) ~= "function" then return nil end
    local ok, vars = pcall(getter, script)
    if not (ok and type(vars) == "table") then return nil end
    for name in pairs(vars) do
        if type(name) == "string" and NOLORE_NAMES[name:lower()] then return true end
    end
    return false
end

local function contextHasNoLore(ref)
    local ok, ctx = pcall(suiteScript.context, ref)
    if not (ok and ctx) then return false end
    for _, n in ipairs({ "NoLore", "T_Local_NoLore" }) do
        local got, v = pcall(function() return ctx[n] end)
        if got and v ~= nil then return true end
    end
    return false
end

local function isNoLoreSpeaker(e)
    if not e then return false end
    local objs = {}
    if e.actor then objs[#objs + 1] = e.actor end
    local ref = e.reference
    if ref then
        if ref.baseObject then objs[#objs + 1] = ref.baseObject end
        if ref.object then objs[#objs + 1] = ref.object end
    end
    local sawScript = false
    for _, obj in ipairs(objs) do
        local okS, script = pcall(function() return obj.script end)
        if okS and script then
            local has = scriptHasNoLore(script)
            if has == true then return true end
            if has == false then sawScript = true end
        end
    end
    if not sawScript and ref then return contextHasNoLore(ref) end
    return false
end

local function infoId(info)
    if not info then return "" end
    return tostring(info.id or "")
end

-- Returns the command with the rumor's "Journal VH_Merta 1" line changed to
-- "SetJournalIndex VH_Merta 1", or nil when there is nothing to change.
local function rewriteCommand(cmd)
    if type(cmd) ~= "string" or not cmd:lower():find("vh_merta", 1, true) then return nil end
    local changed = false
    local out = {}
    for line in (cmd .. "\n"):gmatch("([^\n]*)\n") do
        local body = line:gsub("\r$", "")
        local code = body:gsub(";.*$", "")
        local low = code:lower()
        if low:match('^%s*journal[%s,]+"?vh_merta"?[%s,]+0*1%s*$') then
            out[#out + 1] = "SetJournalIndex VH_Merta 1"
            changed = true
        else
            out[#out + 1] = body
        end
    end
    if not changed then return nil end
    while #out > 0 and out[#out]:match("^%s*$") do out[#out] = nil end
    return table.concat(out, "\r\n")
end

local function onInfoFilter(e)
    if not e or not e.passes then return end
    if infoId(e.info) ~= RUMOR_TOPIC_INFO then return end
    if isOrdinatorSpeaker(e) or isNoLoreSpeaker(e) then
        e.passes = false
        return false
    end
end

local function onInfoResponse(e)
    if not e or e.block then return end
    local cmd = e.command
    if type(cmd) ~= "string" or not cmd:lower():find("vh_merta", 1, true) then return end
    if infoId(e.info) ~= RUMOR_TOPIC_INFO then return end
    local rewritten = rewriteCommand(cmd)
    if not rewritten then return end
    e.block = true
    suppressJournal = true
    local ok, err = pcall(tes3.runLegacyScript, {
        command = rewritten,
        reference = e.reference or tes3.player,
        dialogue = e.dialogue,
        info = e.info,
    })
    suppressJournal = false
    if not ok then
        mwse.log("[mwpluginpatches] killMertaFix: rewritten rumor result failed: %s", tostring(err))
    end
end

local function onJournal(e)
    if not suppressJournal then return end
    if not (e and e.topic and e.topic.id and e.topic.id:lower() == QUEST:lower()) then return end
    if e.index ~= RUMOR_INDEX then return end
    suppressJournal = false
    return false
end

this.rewriteCommand = rewriteCommand

function this.isOrdinatorSpeaker(e)
    return isOrdinatorSpeaker(e)
end

function this.isNoLoreSpeaker(e)
    return isNoLoreSpeaker(e)
end

function this.init()
    if ready then return true end
    if not config.killMertaFixEnabled or not config.isGuildOfVampireHuntersActive() then
        return false
    end

    event.register(tes3.event.infoFilter, onInfoFilter)
    event.register(tes3.event.infoResponse, onInfoResponse)
    event.register(tes3.event.journal, onJournal, { priority = 100000 })
    ready = true
    logInfo("[mwpluginpatches] Guild of Vampire Hunters: the Kill Merta rumor sets the quest index without finishing it; Ordinators and NoLore speakers do not tell it.")
    return true
end

return this
