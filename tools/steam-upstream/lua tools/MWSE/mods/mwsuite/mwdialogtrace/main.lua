--[[
    mwdialogtrace - a read-only trace of how the game picks dialogue replies and runs their results.

    Off by default. While off, nothing but the settings page is registered. While on, it only listens: it never
    sets passes, block, claim or text, never reads an info's text (that would raise infoGetText for every other
    mod) and never changes the dialogue menu. Everything goes to Data Files\MWSE\logs\mwdialogtrace.log (new each
    session, capped at 5 MB). Lines during a choice click, lines about watched infos and the dialogue open/close,
    click, verdict and warning lines are flushed at once; other lines (lookups, results and walks outside a click)
    are buffered and flushed with the next flushed line, when a menu is left and when the log is closed.

    What it logs, each line stamped with the clock, seconds since the trace started and a running number:
      - LOOKUP: every dialogue lookup (MWSE's dialogueFiltered): why it ran (clickAnswer, clickTopic, greeting,
        script, service..., from tes3.dialogueFilterContext), the topic, the chosen INFO id and its plugin, the
        speaker, and the Lua file that asked for it when it came from Lua (dialogue:getInfo, such as UI
        Expansion's topic recolour) rather than from the engine.
      - WALK: a filter walk started from Lua (infoFilter, one summary per walk): topic, candidates tried, caller.
      - TEXT: an info's text was fetched (infoGetText, seen last, read-only), only during a choice click or for
        a watched info, with the Lua file and line that read it ("read by engine" when no Lua asked). Other text
        fetches (a save load fetches thousands) are ignored without reading their id.
      - RESULT>: a reply's result script reached infoResponse at the highest priority; RESULT<: the same event
        at the lowest priority, with block; RESULT RAN: postInfoResponse (the game ran it). A result seen
        first but not last was stopped by a handler in between; seen last with block set was blocked. Without
        postInfoResponse, an unblocked result is unconfirmed: a nested response can arrive first. The result's script is
        followed into scriptExecute (highest and lowest priority, only while a result is pending): a script a
        handler stops or blocks there is logged as RESULT SCRIPT STOPPED / BLOCKED instead of RESULT RAN, as
        its commands did not run though postInfoResponse came ("RESULT RAN ..., its script ran" when it did).
      - CLICK / CLICK DONE: a choice button was pressed / the game's own click handler returned.
      - BUTTONS: the number of choice buttons (and their labels) after a dialogue menu update, when it changes.
      - VERDICT: for each choice click, whether the reply it picked got its result run, skipped or blocked.
        A verdict also warns when, during the click and before the result, Lua read the text of an INFO other
        than the picked one (that load can replace the result the game is about to run), and when the result's
        command is word for word the one an earlier, different INFO ran (a result buffer left over from another
        INFO). The trace never reads a result itself: it only compares the e.command values infoResponse hands
        it. A Lua read of another INFO's result does not raise an event, so only text reads can be named.
      - WATCH: every filter verdict for the watched infos (config "watch": topic + INFO id), by default the
        Imperial Employment Office register reply and the skooma seller's price reply.
    Lookups are tagged with where they fall: [click #n, before its result] / [click #n, after its result].
]]

local VERSION = "1.0.3"
local CONFIG_NAME = "mwdialogtrace"
local LOG_DIR = "Data Files\\MWSE\\logs"
local LOG_PATH = LOG_DIR .. "\\mwdialogtrace.log"
local LOG_CAP = 5 * 1024 * 1024
local FIRST = 1000000                        -- infoResponse: before anything else
local LAST = -1000000                        -- infoResponse and the observers: after everything else
local VERDICT_DELAY = 1.5                    -- real seconds after a choice click before its verdict is written
local WALK_GAP = 0.02                        -- seconds: a quieter gap than this between candidates starts a new walk
local FOREIGN_MAX = 5                        -- other INFOs' text reads remembered per click
local COMMANDS_MAX = 2000                    -- distinct result commands remembered per session

local DEFAULT_WATCH = {
    { label = "Imperial Employment Office: register (Choice 1)",
      dialogue = "register at the Imperial Employment Office", id = "97804943224158099" },
    { label = "sell skooma: price reply (Choice 1)", dialogue = "skooma", id = "823125861218767791" },
}

local config = mwse.loadConfig(CONFIG_NAME, {
    enabled = false,
    logEveryLookup = true,   -- off: only engine lookups for clicks and greetings, watched infos and Lua lookups
    logTopicPopulation = false, -- routine population outside a click produces thousands of lines
    logLuaWalks = true,      -- summarise filter walks started from Lua (dialogue:getInfo and the like)
    watch = DEFAULT_WATCH,
})

local M = { VERSION = VERSION, config = config }   -- returned for the tests; MWSE ignores it

---------------------------------------------------------------------------------------------------------------
-- log
---------------------------------------------------------------------------------------------------------------
local logFile, logBytes, logFailed, opened = nil, 0, false, false
local seq, t0 = 0, os.clock()

local function openLog()
    if logFile or logFailed then return logFile end
    if lfs and lfs.mkdir then pcall(lfs.mkdir, LOG_DIR) end
    local ok, fh = pcall(io.open, LOG_PATH, opened and "a" or "w")
    if ok and fh then
        logFile, opened = fh, true
    else
        logFailed = true
    end
    return logFile
end

local function writeLine(flush, fmt, ...)
    local fh = openLog()
    if not fh or logBytes > LOG_CAP then return end
    local ok, msg = pcall(string.format, fmt, ...)
    if not ok then msg = tostring(fmt) end
    seq = seq + 1
    local line = string.format("%s %+9.3f #%d %s\n", os.date("%H:%M:%S"), os.clock() - t0, seq, msg)
    logBytes = logBytes + #line
    pcall(fh.write, fh, line)
    if logBytes > LOG_CAP then
        pcall(fh.write, fh, "log size cap reached, no more lines this session\n")
        flush = true
    end
    if flush then pcall(fh.flush, fh) end
end

-- written and flushed at once
local function log(fmt, ...) writeLine(true, fmt, ...) end
M.log = log

local function flushLog()
    if logFile then pcall(logFile.flush, logFile) end
end

local function closeLog()
    if logFile then pcall(logFile.close, logFile) end
    logFile = nil
end

---------------------------------------------------------------------------------------------------------------
-- small readers (all pcall'd, none of them reads an info's text)
---------------------------------------------------------------------------------------------------------------
local idCache = setmetatable({}, { __mode = "k" })   -- info -> id; info.id reads the plugin from disk

local function infoId(info)
    if info == nil then return "none" end
    local hit = idCache[info]
    if hit then return hit end
    local ok, id = pcall(function() return info.id end)
    id = ok and id and tostring(id) or "?"
    pcall(function() idCache[info] = id end)
    return id
end

local function infoSource(info)
    if info == nil then return "-" end
    local ok, m = pcall(function() return info.sourceMod end)
    return ok and m or "?"
end

local function objId(o)
    if o == nil then return "-" end
    local ok, id = pcall(function() return o.id end)
    return ok and id and tostring(id) or "?"
end

local function speakerOf(e)
    local ok, id = pcall(function()
        local r = e.reference
        if r then return r.id end
        local a = e.actor
        return a and a.id
    end)
    return ok and id or "-"
end

local function oneLine(s, n)
    s = tostring(s or ""):gsub("[\r\n]+", " | ")
    if #s > n then s = s:sub(1, n) .. "..." end
    return s
end

local contextNames = {}
local function contextName(ctx)
    if next(contextNames) == nil then
        local t = tes3 and tes3.dialogueFilterContext
        if type(t) == "table" then for k, v in pairs(t) do contextNames[v] = k end end
    end
    return contextNames[ctx] or tostring(ctx)
end

local function contextIs(ctx, name)
    local t = tes3 and tes3.dialogueFilterContext
    return type(t) == "table" and t[name] ~= nil and ctx == t[name]
end

-- The Lua file and line that asked for a lookup, or nil when the engine did. Skips this file, MWSE's event
-- dispatcher and C frames.
local function shortSource(s)
    s = tostring(s or ""):gsub("^@", ""):gsub("/", "\\")
    return s:match("[Mm][Oo][Dd][Ss]\\(.*)$") or s
end

local function luaCaller()
    if not (debug and debug.getinfo) then return nil end
    for level = 3, 30 do
        local i = debug.getinfo(level, "Sl")
        if not i then return nil end
        local s = tostring(i.source or "")
        local low = s:lower():gsub("/", "\\")
        if i.what ~= "C" and s:sub(1, 1) == "@" and not low:find("mwdialogtrace", 1, true)
            and not low:find("core\\lib\\event.lua", 1, true) then
            return shortSource(s) .. ":" .. tostring(i.currentline or 0)
        end
    end
    return nil
end
M.luaCaller = luaCaller

---------------------------------------------------------------------------------------------------------------
-- watched infos
---------------------------------------------------------------------------------------------------------------
local watched = {}      -- { label, info }

local function resolveWatch()
    watched = {}
    local list = type(config.watch) == "table" and config.watch or DEFAULT_WATCH
    for _, w in ipairs(list) do
        if type(w) == "table" and w.dialogue and w.id then
            local ok, info = pcall(tes3.getDialogueInfo, { dialogue = w.dialogue, id = tostring(w.id) })
            if ok and info then
                watched[#watched + 1] = { label = w.label or w.id, info = info }
                idCache[info] = tostring(w.id)
                log("WATCH %s: topic '%s' INFO %s (%s)", w.label or "?", w.dialogue, w.id, infoSource(info))
            else
                log("WATCH %s: topic '%s' INFO %s not found in the loaded plugins", w.label or "?", w.dialogue, w.id)
            end
        end
    end
end

local function watchOf(info)
    if info == nil then return nil end
    for _, w in ipairs(watched) do
        if w.info == info then return w end
    end
    return nil
end

---------------------------------------------------------------------------------------------------------------
-- state: the current choice click and the current result
---------------------------------------------------------------------------------------------------------------
local active = false
local clicks = 0
local click = nil        -- { n, text, chosen, response, lookups, luaLookups, done, foreign = { "id by caller" } }
local resp = nil         -- { info, id, sawFirst, sawLast, block, ran, settled, sameAs }
local commands = {}      -- result command (as handed to infoResponse) -> the first INFO id seen with it
local commandCount = 0
local lastButtons = nil    -- the last "count: texts" logged
local walk = nil         -- { dial, ref, count, caller, t }

local function inClick()
    return click ~= nil and not click.done
end

-- buffered unless a choice click is in progress or the line is about a watched info
local function logQuiet(important, fmt, ...) writeLine(important or inClick(), fmt, ...) end

local function phase()
    if not click or click.done then return "" end
    if click.response then return string.format(" [click #%d, after its result]", click.n) end
    return string.format(" [click #%d, before its result]", click.n)
end

local function settleResponse()
    local r = resp
    if not r or r.settled then return end
    r.settled = true
    if r.ran then return end
    if not r.sawLast then
        log("!! RESULT STOPPED %s: reached infoResponse first but not last; a handler between priority %d and %d "
            .. "claimed it or returned false", r.id, FIRST, LAST)
    elseif r.block then
        log("!! RESULT BLOCKED %s: e.block was true at the lowest priority", r.id)
    else
        log("!! RESULT UNCONFIRMED %s: Lua did not block it; no postInfoResponse was seen before the next result or menu change", r.id)
    end
end

local function clickWarnings(c)
    local parts = {}
    if c.foreign and #c.foreign > 0 then
        parts[#parts + 1] = string.format("; WARNING: Lua read another INFO's text during the click before its "
            .. "result (%s); that load can replace the result the game runs", table.concat(c.foreign, ", "))
    end
    local r = c.response
    if r and r.sameAs then
        parts[#parts + 1] = string.format("; WARNING: its result command is the same as INFO %s's (a result "
            .. "left over from another INFO?)", r.sameAs)
    end
    return table.concat(parts)
end
M.clickWarnings = clickWarnings

local function settleClick()
    local c = click
    if not c or c.done then return end
    c.done = true
    settleResponse()
    local w = watchOf(c.chosen)
    local tag = w and (" (watched: " .. w.label .. ")") or ""
    if not c.chosen then
        log("VERDICT click #%d '%s': no clickAnswer lookup was seen (no reply picked, or MWSE raised no "
            .. "dialogueFiltered); lookups during it: %d, from Lua: %d", c.n, c.text, c.lookups, c.luaLookups)
    elseif not c.response then
        log("VERDICT click #%d '%s': picked %s (%s)%s but its result never reached infoResponse%s; lookups "
            .. "during it: %d, from Lua: %d%s", c.n, c.text, infoId(c.chosen), infoSource(c.chosen), tag,
            w and " although it has one: SKIPPED" or " (fine if it has no result script)", c.lookups, c.luaLookups,
            clickWarnings(c))
    else
        local r = c.response
        local how = r.ran and "RAN" or r.scriptStopped or (not r.sawLast and "STOPPED by a handler")
            or (r.block and "BLOCKED")
            or "NOT RUN by the game"
        log("VERDICT click #%d '%s': picked %s (%s)%s, result %s; lookups during it: %d, from Lua: %d%s",
            c.n, c.text, infoId(c.chosen), infoSource(c.chosen), tag, how, c.lookups, c.luaLookups, clickWarnings(c))
    end
end
M.settleClick = settleClick

local function laterSettle(c)
    if not (timer and timer.start) then return end
    pcall(timer.start, { type = timer.real, duration = VERDICT_DELAY, callback = function()
        if active and click == c then settleClick() end
    end })
end

---------------------------------------------------------------------------------------------------------------
-- handlers (observers only)
---------------------------------------------------------------------------------------------------------------
local function endWalk()
    local w = walk
    walk = nil
    if w and w.caller and config.logLuaWalks then
        logQuiet(false, "WALK topic '%s' speaker %s: %d candidate(s) tried, asked by %s%s", objId(w.dial), objId(w.ref),
            w.count, w.caller, w.phase)
    end
end

local function onInfoFilter(e)
    local dial, ref, now = e.dialogue, e.reference, os.clock()
    if not walk or walk.dial ~= dial or walk.ref ~= ref or now - walk.t > WALK_GAP then
        endWalk()
        walk = { dial = dial, ref = ref, count = 0, caller = luaCaller(), phase = phase() }
    end
    walk.count, walk.t = walk.count + 1, now
    local w = watchOf(e.info)
    if w then
        log("WATCH filter %s (%s) for %s: passes=%s%s", infoId(e.info), w.label, speakerOf(e),
            tostring(e.passes), phase())
    end
end

local function onDialogueFiltered(e)
    endWalk()
    local ctx = e.context
    local w = watchOf(e.info)
    local topicPopulation = contextIs(ctx, "topicPopulation")
    if topicPopulation and config.logTopicPopulation ~= true and not inClick() and not w then
        return
    end
    local caller = luaCaller()
    local isAnswer = contextIs(ctx, "clickAnswer")
    if click and not click.done then
        click.lookups = click.lookups + 1
        if caller then click.luaLookups = click.luaLookups + 1 end
    end
    if isAnswer and click and not click.done and click.chosen == nil then click.chosen = e.info end
    -- a topic click or a greeting ends the previous click
    if click and not click.done and (contextIs(ctx, "clickTopic") or contextIs(ctx, "greeting")) then
        settleClick()
    end
    local wanted = config.logEveryLookup or topicPopulation
        or isAnswer or w or caller or contextIs(ctx, "clickTopic")
        or contextIs(ctx, "greeting")
    if not wanted then return end
    logQuiet(w ~= nil or isAnswer, "LOOKUP %s topic '%s' -> %s (%s) speaker %s%s%s%s", contextName(ctx), objId(e.dialogue), infoId(e.info),
        infoSource(e.info), speakerOf(e), caller and (", asked by " .. caller) or "",
        w and (" WATCHED: " .. w.label) or "", phase())
end

local function onInfoGetText(e)
    -- only during a choice click or for a watched info; anything else (a save load fetches thousands of texts)
    -- returns before info.id, which reads the plugin from disk
    local w = watchOf(e.info)
    if not w and not inClick() then return end
    local caller = luaCaller()
    local id = infoId(e.info)
    local c = click
    -- another INFO's text loaded by Lua inside a click, before the picked reply's result was handed out
    if caller and inClick() and c.response == nil and e.info ~= c.chosen then
        c.foreign = c.foreign or {}
        if #c.foreign < FOREIGN_MAX then c.foreign[#c.foreign + 1] = id .. " by " .. caller end
    end
    log("TEXT %s (%s)%s%s, read by %s", id, infoSource(e.info), w and (" WATCHED: " .. w.label) or "", phase(),
        caller or "engine")
end

local hookScripts                              -- below: the result's script in scriptExecute

local function onResponseFirst(e)
    endWalk()
    settleResponse()
    resp = { info = e.info, id = infoId(e.info), sawLast = false, block = nil, ran = false, settled = false }
    -- compare with the commands other INFOs were handed: e.command only, never a result read from an info
    local cmd = type(e.command) == "string" and e.command:gsub("%s+$", "") or ""
    if cmd ~= "" then
        local first = commands[cmd]
        if first == nil then
            if commandCount < COMMANDS_MAX then commands[cmd], commandCount = resp.id, commandCount + 1 end
        elseif first ~= resp.id then
            resp.sameAs = first
        end
    end
    if click and not click.done and click.response == nil and (click.chosen == nil or click.chosen == e.info) then
        click.response = resp
        click.chosen = click.chosen or e.info
    end
    hookScripts(true)
    local w = watchOf(e.info)
    logQuiet(w ~= nil, "RESULT> %s (%s) topic '%s' speaker %s block=%s%s: %s%s%s", resp.id, infoSource(e.info), objId(e.dialogue),
        speakerOf(e), tostring(e.block == true), w and (" WATCHED: " .. w.label) or "", oneLine(e.command, 240),
        resp.sameAs and (" (same command as INFO " .. resp.sameAs .. ")") or "", phase())
end

local function onResponseLast(e)
    if resp and resp.info == e.info then
        resp.sawLast, resp.block = true, e.block == true
    end
    logQuiet(watchOf(e.info) ~= nil, "RESULT< %s block=%s", infoId(e.info), tostring(e.block == true))
end

-- The result's script itself: the game runs it through scriptExecute (e.info set) between infoResponse and
-- postInfoResponse, and a handler there (one filtered by the speaker's own script, say) can stop its commands
-- while postInfoResponse still comes. Seen at the highest and the lowest priority, as infoResponse is.
-- Registered only while a result is pending: scriptExecute fires for every running script, every frame.
local function onScriptFirst(e)
    if e.info and resp and resp.info == e.info then resp.scriptFirst = true end
end

local function onScriptLast(e)
    if e.info and resp and resp.info == e.info then resp.scriptLast, resp.scriptBlock = true, e.block == true end
end

local scriptHooked = false
hookScripts = function(on)
    if on == scriptHooked or not (tes3 and tes3.event and tes3.event.scriptExecute) then return end
    local fn = on and event.register or event.unregister
    pcall(fn, tes3.event.scriptExecute, onScriptFirst, { priority = FIRST })
    pcall(fn, tes3.event.scriptExecute, onScriptLast, { priority = LAST })
    scriptHooked = on
end
M.hookScripts = hookScripts

local function onPostResponse(e)
    hookScripts(false)
    local r = resp and resp.info == e.info and resp or nil
    if r then r.settled = true end
    local w = watchOf(e.info) ~= nil
    if r and r.scriptFirst and not r.scriptLast then
        log("!! RESULT SCRIPT STOPPED %s (%s): the game started its script, but a scriptExecute handler between "
            .. "priority %d and %d claimed it or returned false; its commands did not run", r.id,
            infoSource(e.info), FIRST, LAST)
        r.scriptStopped = "STOPPED in scriptExecute"
    elseif r and r.scriptBlock then
        log("!! RESULT SCRIPT BLOCKED %s (%s): e.block was true at the lowest scriptExecute priority; its commands "
            .. "did not run", r.id, infoSource(e.info))
        r.scriptStopped = "BLOCKED in scriptExecute"
    else
        if r then r.ran = true end
        logQuiet(w, "RESULT RAN %s (%s)%s", infoId(e.info), infoSource(e.info),
            (r and r.scriptLast) and ", its script ran" or "")
    end
end

-- choice buttons ------------------------------------------------------------------------------------------
local HOOKED = "mwdialogtrace:hooked"

local function answerBlocks(menu)
    local list = {}
    pcall(function()
        local pane = menu:findChild("MenuDialog_scroll_pane")
        local content = pane and pane:getContentElement()
        for _, child in ipairs(content and content.children or {}) do
            if child.name == "MenuDialog_answer_block" then list[#list + 1] = child end
        end
    end)
    return list
end

local function onAnswerClickBefore(e)
    if not active then return end
    endWalk()
    if click and not click.done then settleClick() end
    clicks = clicks + 1
    local text = "?"
    pcall(function() text = oneLine(e.source.text, 80) end)
    click = { n = clicks, text = text, chosen = nil, response = nil, lookups = 0, luaLookups = 0, done = false }
    log("CLICK #%d choice '%s'", click.n, text)
    laterSettle(click)
end

local function onAnswerClickAfter()
    if not active or not click then return end
    log("CLICK DONE #%d: the game's click handler returned; lookups so far %d (from Lua %d), result %s",
        click.n, click.lookups, click.luaLookups,
        click.response and (click.response.ran and "ran" or "started") or "not yet started")
end

local function onMenuUpdate(e)
    if not active then return end
    local menu = e.source
    local blocks = answerBlocks(menu)
    for _, b in ipairs(blocks) do
        local hooked = false
        pcall(function() hooked = b:getPropertyBool(HOOKED) end)
        if not hooked then
            pcall(function()
                b:setPropertyBool(HOOKED, true)
                b:registerBefore("mouseClick", onAnswerClickBefore)
                b:registerAfter("mouseClick", onAnswerClickAfter)
            end)
        end
    end
    local texts = {}
    for i, b in ipairs(blocks) do
        local t = "?"
        pcall(function() t = oneLine(b.text, 40) end)
        texts[i] = "'" .. t .. "'"
    end
    local shown = #blocks .. (#texts > 0 and (": " .. table.concat(texts, ", ")) or "")
    if shown ~= lastButtons then             -- a new count or new buttons
        lastButtons = shown
        log("BUTTONS %s%s", shown, phase())
    end
end

local function onDialogActivated(e)
    if not e.newlyCreated then return end
    lastButtons = nil
    local who = "-"
    pcall(function()
        local m = tes3ui.getServiceActor()
        who = m and m.reference and m.reference.id or "-"
    end)
    log("DIALOGUE OPEN with %s", who)
    pcall(function() e.element:registerAfter("update", onMenuUpdate) end)
end

local function onMenuExit()
    endWalk()
    settleClick()
    settleResponse()
    if lastButtons ~= nil then log("DIALOGUE CLOSED (menus left)") end
    lastButtons = nil
    flushLog()
end

---------------------------------------------------------------------------------------------------------------
-- switching on and off: nothing stays registered while off
---------------------------------------------------------------------------------------------------------------
local HOOKS = {
    { "infoFilter", onInfoFilter, { priority = LAST } },
    { "dialogueFiltered", onDialogueFiltered, { priority = LAST } },
    { "infoGetText", onInfoGetText, { priority = LAST } },
    { "infoResponse", onResponseFirst, { priority = FIRST } },
    { "infoResponse", onResponseLast, { priority = LAST } },
    { "postInfoResponse", onPostResponse, { priority = LAST } },
    { "uiActivated", onDialogActivated, { filter = "MenuDialog", priority = LAST } },
    { "menuExit", onMenuExit, { priority = LAST } },
}

local function eventName(name)
    return (tes3 and tes3.event and tes3.event[name]) or name
end

function M.start()
    if active then return true end
    active = true
    click, resp, walk, lastButtons = nil, nil, nil, nil
    commands, commandCount = {}, 0
    log("mwdialogtrace %s on (read-only). MWSE build %s", VERSION, tostring(mwse.buildNumber or "?"))
    resolveWatch()
    for _, h in ipairs(HOOKS) do
        if not event.isRegistered or not event.isRegistered(eventName(h[1]), h[2], h[3]) then
            event.register(eventName(h[1]), h[2], h[3])
        end
    end
    return true
end

function M.stop()
    if not active then return end
    settleClick()
    settleResponse()
    endWalk()
    for _, h in ipairs(HOOKS) do
        pcall(event.unregister, eventName(h[1]), h[2], h[3])
    end
    hookScripts(false)
    active = false
    log("mwdialogtrace off")
    closeLog()
end

function M.isActive() return active end

local function initializedNow()
    local ok, v = pcall(function() return tes3.isInitialized() end)
    return ok and v == true
end

local onInitialized
onInitialized = function()
    event.unregister(eventName("initialized"), onInitialized)
    if config.enabled == true then M.start() end
end

function M.apply()
    if config.enabled == true then
        if initializedNow() then
            M.start()
        elseif not event.isRegistered or not event.isRegistered(eventName("initialized"), onInitialized) then
            event.register(eventName("initialized"), onInitialized)
        end
    else
        M.stop()
        if event.isRegistered and event.isRegistered(eventName("initialized"), onInitialized) then
            event.unregister(eventName("initialized"), onInitialized)
        end
    end
end

---------------------------------------------------------------------------------------------------------------
-- settings
---------------------------------------------------------------------------------------------------------------
local function saveConfig()
    -- a plain copy: the config holds no functions, but keep the save explicit
    mwse.saveConfig(CONFIG_NAME, {
        enabled = config.enabled == true, logEveryLookup = config.logEveryLookup ~= false,
        logTopicPopulation = config.logTopicPopulation == true,
        logLuaWalks = config.logLuaWalks ~= false, watch = config.watch,
    })
end

local function onModConfigReady()
    local template = mwse.mcm.createTemplate({ name = "MW Suite: Dialogue Trace", config = config })
    template.onClose = function() saveConfig() end
    local page = template:createSideBarPage({
        label = "Settings",
        description = "A read-only trace of dialogue: which reply the game picks for a topic or a choice button, "
            .. "whether its result script runs, and which Lua mods look dialogue up in between. It never changes "
            .. "a conversation. Log: Data Files\\MWSE\\logs\\mwdialogtrace.log. Version " .. VERSION .. ".",
    })
    page:createOnOffButton({
        label = "Enabled",
        configKey = "enabled",
        description = "On: trace every conversation from now on (no restart needed). Off: nothing is listening, "
            .. "and the log file is closed.",
        callback = function() saveConfig() M.apply() end,
    })
    page:createOnOffButton({
        label = "Log every lookup",
        configKey = "logEveryLookup",
        description = "Includes voice, service and script lookups. Routine topic population has its own switch below. "
            .. "Choice and topic clicks, greetings, Lua lookups and watched replies are always traced.",
        callback = function() saveConfig() end,
    })
    page:createOnOffButton({
        label = "Log routine topic population",
        configKey = "logTopicPopulation",
        description = "Writes topic-population lookups outside choice clicks, which can produce thousands of lines. "
            .. "Watched replies and population during traced clicks still use the regular trace.",
        callback = function() saveConfig() end,
    })
    page:createOnOffButton({
        label = "Summarise lookups made from Lua",
        configKey = "logLuaWalks",
        description = "On: each filter walk another Lua mod starts (for example UI Expansion recolouring the topic "
            .. "list after a click) gets one line with the number of lines tried and the file that asked.",
        callback = function() saveConfig() end,
    })
    template:register()
end

event.register(eventName("modConfigReady"), onModConfigReady)
M.apply()

return M
