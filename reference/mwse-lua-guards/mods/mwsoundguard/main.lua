--[[
    mwsoundguard v2 - stops one object from stacking the same sound over and over, whatever mod causes it.

    The case it was built for: on the chargen ship the lanterns (light_com_lantern_02_200_Boat) run the
    "Float" script. Expanded Sounds' Float does, every frame:
        if ( GetSoundPlaying "plx_ES_Water" == 0 )  PlayLoopSound3DVP "plx_ES_Water", 0.6, 1.0
    On these light objects the engine keeps answering "not playing" even after the loop has started, so
    a new copy of the loop is added every frame until the game falls over. tes3.getSoundPlaying asks the
    same engine function, so this mod cannot rely on it alone: it keeps its own record of what it let start.

    Rules, per (object, sound), for objects other than NPCs and creatures; voice lines never.
    The player is an NPC, so most of their sounds (voices, footsteps, combat) are left alone. A second start of a
    known environmental loop on the player is blocked: TawernAmbient01 / TawernAmbient02, and any other loop
    mwscriptfix_data lists as "on player".
      * looping sounds: the first start is let through. Another start of the same loop on the same object
        within loopGap seconds is a duplicate and is blocked, as is any start while the engine says it is
        playing. After suspectLimit duplicates in a row the pair is classified:
          - engine sees the loop playing -> from then on blocked only while the engine says it is playing
            (so a later StopSound + restart still works);
          - engine says it is NOT playing although it was started -> "runaway": every further start is
            blocked (the one copy keeps playing) until the object leaves the active cells or a save loads.
        More than maxLoopStarts starts within loopWindow seconds is also a runaway (slow stacking).
      * one-shot sounds: when --fix has cached a sound's length and its file is unchanged, wait for that
        length divided by pitch before allowing the next request. Otherwise use the v2 rate and gap limits.
      * safety net: at most globalCap new object sounds per globalWindow seconds across the whole game.
    Every runaway is reported once per object type and sound with details (object, cell, sound, file, script and
    the plugins they come from) in Data Files\MWSE\logs\mwsoundguard.log, plus a summary there each minute.

    Config (MWSE\config\mwsoundguard.json, optional): see DEFAULTS below. exemptSounds = { ["sound id"] = true }.
    No per-frame handler; nothing is saved to the save game. Any error inside the guard lets the sound play.
]]

local logInfo = require("suitelog").info

local DEFAULTS = {
    enabled = false,
    loopGap = 1.0,            -- s: a second start of the same loop on the same object this soon is a duplicate
    suspectLimit = 3,         -- this many duplicates of one loop -> runaway
    loopWindow = 10,          -- s
    maxLoopStarts = 4,        -- loop starts allowed per object and sound within loopWindow
    oneShotPerSecond = 8,     -- one-shot starts allowed per object and sound per second
    oneShotMinGap = 0.05,     -- s: restart of a still-playing one-shot this soon is dropped
    globalWindow = 0.05,      -- s
    globalCap = 32,           -- new object sounds allowed per globalWindow, all objects together
    summarySeconds = 60,
    trace = false,            -- log every allowed loop start on an object (diagnostics)
    traceLimit = 300,
    exemptSounds = {},        -- sound id (lower case) -> true
    attributeCallers = true,  -- note which Lua file:line called tes3.playSound / tes3.removeSound (for the log)
    watchActors = false,      -- log-only: note loops restarted on NPCs and creatures (never blocks them)
    actorLogLimit = 200,      -- lines the actor watch writes per session
}

local config = DEFAULTS
do
    local ok, loaded = pcall(mwse.loadConfig, "mwsoundguard", DEFAULTS)
    if ok and type(loaded) == "table" then
        config = loaded
        for k, v in pairs(DEFAULTS) do
            if type(config[k]) ~= type(v) then config[k] = v end
        end
    end
    local ex = {}
    for k, v in pairs(config.exemptSounds) do
        if v and type(k) == "string" then ex[k:lower()] = true end
    end
    config.exemptSounds = ex
end

local clock = os.clock
local watchActor                                 -- defined with the actor watch below
local T_NPC, T_CREATURE = tes3.objectType.npc, tes3.objectType.creature

local soundLengths
do
    local ok, data = pcall(mwse.loadConfig, "mwsoundguard_data")
    if ok and type(data) == "table" and data.version == 1 and type(data.sounds) == "table" then
        soundLengths = data.sounds
    elseif not ok or data ~= nil or lfs.attributes("Data Files\\MWSE\\config\\mwsoundguard_data.json") then
        logInfo("[mwsoundguard] sound cache could not be read; using v2 one-shot limits")
    end
end

-- mwscriptfix_data.json (mwdialog_check --scriptfix): which scripts the recompile rewrote, and why it left others
local scriptfix
do
    local ok, data = pcall(mwse.loadConfig, "mwscriptfix_data")
    if ok and type(data) == "table" and type(data.scripts) == "table" then scriptfix = data end
end

-- why a runaway is still possible: one line for the log
local function scriptfixNote(scriptId)
    if not scriptId or scriptId == "" or scriptId == "?" or scriptId == "none" then
        return "no script on the object: the sound is the object's own (a light's or door's), an MWSE mod's "
            .. "or another script's; recompiling this object's script can't change it"
    end
    if not scriptfix then return "mwscriptfix_data.json not found: --scriptfix hasn't been run" end
    local id = scriptId:lower()
    if scriptfix.scripts[id] then return "MWScriptFix rewrote this script (" .. tostring(scriptfix.scripts[id].owner) .. ")" end
    local sk = type(scriptfix.skipped) == "table" and scriptfix.skipped[id]
    if sk then return "MWScriptFix left this script as it is: " .. tostring(sk.why) end
    return "not in MWScriptFix: the script has no GetSoundPlaying-guarded play (the restarts come from elsewhere)"
end

local function cachedDuration(snd, pitch)
    if not soundLengths or not snd or type(pitch) ~= "number" or pitch <= 0 or pitch >= math.huge
        or pitch ~= pitch then return nil end
    if type(snd.id) ~= "string" then return nil end
    local entry = soundLengths[snd.id:lower()]
    if type(entry) ~= "table" or type(entry.file) ~= "string" or type(entry.length) ~= "number"
        or entry.length <= 0 or entry.length >= math.huge or entry.length ~= entry.length then return nil end
    if type(snd.filename) ~= "string"
        or snd.filename:gsub("/", "\\"):lower() ~= entry.file:gsub("/", "\\"):lower() then return nil end
    local ok, attrs = pcall(lfs.attributes, "Data Files\\Sound\\" .. entry.file:gsub("/", "\\"))
    if not ok or not attrs or attrs.size ~= entry.size or attrs.modification ~= entry.mtime then return nil end
    local duration = entry.length / pitch
    return duration < math.huge and duration or nil
end

-- ---------------------------------------------------------------- state
-- refs[reference] = false (never guarded: actor) or { [sound object or temp path] = record }
local refs = setmetatable({}, { __mode = "k" })
local Q = {}                                   -- reused tes3.getSoundPlaying params (no allocation per call)
local gWindowStart, gCount, gBlocked = -1, 0, 0
local stats = { dupLoops = 0, runawayBlocks = 0, oneShotBlocks = 0, capBlocks = 0, runaways = 0, errors = 0 }
local pending = {}                             -- "object|sound" -> blocked since last summary (own log only)
local traceLines = 0
local currentCaller = nil                      -- "file:line" of the Lua code inside tes3.playSound right now
local lastRemover = setmetatable({}, { __mode = "k" })    -- reference -> "file:line" of the last removeSound

-- ---------------------------------------------------------------- logging
local LOG_DIR = "Data Files\\MWSE\\logs"
local logFile, logTried = nil, false

local function ownLog(fmt, ...)
    if not logFile then
        if logTried then return end
        logTried = true
        pcall(lfs.mkdir, LOG_DIR)
        logFile = io.open(LOG_DIR .. "\\mwsoundguard.log", "w")
        if not logFile then return end
        logFile:write(os.date("mwsoundguard log, session started %Y-%m-%d %H:%M:%S\n"))
    end
    logFile:write(string.format(fmt, ...), "\n")
    logFile:flush()
end

local function safe(f, ...)
    local ok, v = pcall(f, ...)
    if ok and v ~= nil then return v end
    return "?"
end

local function describe(ref, snd, path)
    local d = {}
    d.ref = safe(function() return ref.id end)
    d.obj = safe(function() return ref.object.id end)
    d.base = safe(function() return ref.baseObject.id end)
    d.mesh = safe(function() return ref.object.mesh end)
    d.name = safe(function() return ref.object.name end)
    d.objMod = safe(function() return ref.object.sourceMod end)
    d.objType = safe(function() return table.find(tes3.objectType, ref.object.objectType) end)
    d.cell = safe(function() local c = ref.cell return c.editorName or c.id end)
    d.script = safe(function() return ref.object.script.id end)
    d.scriptMod = safe(function() return ref.object.script.sourceMod end)
    d.attached = safe(function() return ref.object.sound.id end)
    d.sound = snd and safe(function() return snd.id end) or tostring(path)
    d.file = snd and safe(function() return snd.filename end) or tostring(path)
    d.soundMod = snd and safe(function() return snd.sourceMod end) or "-"
    return d
end

-- an object id that is only a number (or missing) names nothing: add what can be read about the object
local function objectName(ref)
    local id = safe(function() return ref.object.id end)
    if id ~= "?" and not string.find(id, "^%d+$") then return id end
    local base = safe(function() return ref.baseObject.id end)
    return string.format("%s [mesh %s, name %s, base %s, from %s]", id, safe(function() return ref.object.mesh end),
        safe(function() return ref.object.name end), base, safe(function() return ref.object.sourceMod end))
end

local function keyName(ref, snd, path)
    return objectName(ref) .. "|" .. (snd and safe(function() return snd.id end) or tostring(path))
end

local function enginePlaying(snd, ref)
    if not snd then return false end
    Q.sound, Q.reference = snd, ref
    local ok, r = pcall(tes3.getSoundPlaying, Q)
    Q.sound, Q.reference = nil, nil
    return ok and r == true
end

local reportedKeys = {}                        -- "object|sound" -> number of references reported

local function reportRunaway(ref, snd, path, rec, why)
    stats.runaways = stats.runaways + 1
    local name = rec.name or keyName(ref, snd, path)
    rec.name = name
    local seen = reportedKeys[name]
    if seen then                                 -- same object type and sound on another copy: short note only
        reportedKeys[name] = seen + 1
        if seen < 50 then
            ownLog("RUNAWAY again: %s on %s (%s)", name, safe(function() return ref.id end), why)
        end
        return
    end
    reportedKeys[name] = 1
    local d = describe(ref, snd, path)
    local playing = enginePlaying(snd, ref) and "yes" or "no"
    local own = d.attached ~= "?" and d.attached == d.sound
    ownLog("RUNAWAY %s: %s (%s) on %s [object %s from %s, type %s] in cell %s; file %s (sound from %s); "
        .. "object's script %s (from %s); object's own sound %s%s; engine says playing: %s; %d start(s) in %.2f s",
        rec.loop and "loop" or "one-shot", d.sound, why, d.ref, objectName(ref), d.objMod, tostring(d.objType), d.cell,
        d.file, d.soundMod, d.script, d.scriptMod, d.attached,
        own and " (this IS the object's own sound: the engine plays it, no script or mod starts it)" or "",
        playing, rec.total, clock() - rec.first)
    ownLog("  started by: %s%s", rec.caller and ("Lua " .. rec.caller)
        or "no Lua caller seen (the engine, an mwscript, or a mod that calls tes3.playSound through a saved copy)",
        lastRemover[ref] and ("; last tes3.removeSound on this object from " .. lastRemover[ref]) or "")
    ownLog("  scriptfix: %s", scriptfixNote(d.script))
    if playing == "no" and rec.loop then
        ownLog("  note: the engine reports this loop as not playing, so a script that checks GetSoundPlaying "
            .. "before PlayLoopSound3D will keep asking; mwsoundguard keeps one copy and drops the rest.")
    end
end

local function noteBlock(ref, snd, path, rec)
    rec.blocked = rec.blocked + 1
    local name = rec.name
    if not name then
        name = keyName(ref, snd, path)               -- computed once per object and sound
        rec.name = name
    end
    pending[name] = (pending[name] or 0) + 1
end

-- known environmental loops played on the player (YABS tavern ambience and the like). Built from
-- mwscriptfix_data.json repairs that say "on player", plus the two Tawern ids if that file is missing.
local playerEnvLoops = { tawernambient01 = true, tawernambient02 = true }
do
    local ok, data = pcall(mwse.loadConfig, "mwscriptfix_data")
    if ok and type(data) == "table" and type(data.scripts) == "table" then
        for _, info in pairs(data.scripts) do
            for _, repair in ipairs(type(info) == "table" and type(info.repairs) == "table" and info.repairs or {}) do
                if type(repair) == "string" then
                    local sound = repair:match("^[Ll]oop:%s*(.-)%s*%([Oo]n [Pp]layer%)%s*$")
                    if sound and sound ~= "" then playerEnvLoops[sound:lower()] = true end
                end
            end
        end
    end
end

local function isPlayerRef(ref)
    local player = tes3.player
    return player ~= nil and ref == player
end

local function isPlayerEnvLoop(e)
    if e.flags ~= 1 then return false end
    local snd = e.sound
    local id = snd and snd.id
    return type(id) == "string" and playerEnvLoops[id:lower()] == true
end

-- ---------------------------------------------------------------- actor watch (log only)
-- NPC and creature sounds are never blocked (voices, footsteps, combat), except a second start of a known
-- environmental loop on the player (see playerEnvLoops). With watchActors on, a loop started again on the
-- same actor while it was started less than loopWindow s ago is written to the own log, with the Lua caller
-- when there is one (R-Zero's Flies stacked loops on corpses this way).
local actorRecs = setmetatable({}, { __mode = "k" })
local actorLines = 0

watchActor = function(e, ref)
    if e.flags ~= 1 or actorLines >= config.actorLogLimit then return end
    local key = e.sound or e.path
    if not key then return end
    local per = actorRecs[ref]
    if not per then per = {} actorRecs[ref] = per end
    local now = clock()
    local last = per[key]
    per[key] = now
    if last and now - last < config.loopWindow then
        actorLines = actorLines + 1
        ownLog("actor loop restarted (not blocked): %s on %s (%s) in %s after %.1f s; started by %s",
            e.sound and safe(function() return e.sound.id end) or tostring(e.path), safe(function() return ref.id end),
            objectName(ref), safe(function() local c = ref.cell return c.editorName or c.id end), now - last,
            currentCaller and ("Lua " .. currentCaller) or "no Lua caller seen")
        if actorLines == config.actorLogLimit then ownLog("actor watch: line limit reached for this session") end
    end
end

-- ---------------------------------------------------------------- core
local function guard(e)
    if e.block or e.isVoiceover then return end
    local ref = e.reference
    if not ref then return end                       -- UI, wind, 2D sounds: not tied to an object

    -- NPCs and creatures are not guarded (voices, footsteps, combat). The player is an NPC: only a
    -- known environmental loop on the player is guarded, so a second start of that loop can be blocked.
    -- Other player sounds must not mark the player as "never guarded", or a later tavern loop would slip through.
    if not (isPlayerRef(ref) and isPlayerEnvLoop(e)) then
        local ot = ref.object.objectType
        if ot == T_NPC or ot == T_CREATURE then
            if not isPlayerRef(ref) then
                refs[ref] = false
            end
            if config.watchActors then watchActor(e, ref) end
            return
        end
    end

    local per = refs[ref]
    if per == nil or per == false then
        per = {}
        refs[ref] = per
    end

    local snd = e.sound
    local path = (not snd) and e.path or nil
    local key = snd or path
    if not key then return end

    local rec = per[key]
    local now = clock()
    local loop = e.flags == 1                         -- documented: 1 = looping, 0 = not
    local duration = not loop and cachedDuration(snd, e.pitch) or nil

    if rec == nil then
        if snd and next(config.exemptSounds) and config.exemptSounds[snd.id:lower()] then
            per[key] = false
            return
        end
        rec = { loop = loop, first = now, last = -1e9, w0 = now, n = 0, suspect = 0, over = 0,
                total = 0, blocked = 0, runaway = false, reported = false, name = nil, mode = nil }
        per[key] = rec
    elseif rec == false then
        return                                        -- exempt sound
    end
    rec.total = rec.total + 1
    if currentCaller then rec.caller = currentCaller end

    rec.loop = loop
    if loop then
        local mode = rec.mode
        if mode == "blind" then                       -- runaway the engine can't see: keep the one copy
            stats.runawayBlocks = stats.runawayBlocks + 1
            e.block = true
            noteBlock(ref, snd, path, rec)
            return
        end
        if mode == "engine" then                      -- engine sees this loop: trust it from now on
            if enginePlaying(snd, ref) then
                stats.dupLoops = stats.dupLoops + 1
                e.block = true
                noteBlock(ref, snd, path, rec)
                return
            end
        elseif now - rec.last < config.loopGap then
            rec.suspect = rec.suspect + 1
            stats.dupLoops = stats.dupLoops + 1
            e.block = true
            noteBlock(ref, snd, path, rec)
            if rec.suspect >= config.suspectLimit then
                if enginePlaying(snd, ref) then
                    rec.mode = "engine"
                    ownLog("duplicate loop starts: %s (engine sees it playing; extra starts are dropped)", keyName(ref, snd, path))
                else
                    rec.mode = "blind"
                    rec.runaway = true
                    reportRunaway(ref, snd, path, rec, string.format("%d restarts within %.1f s", rec.suspect, config.loopGap))
                end
            end
            return
        elseif enginePlaying(snd, ref) then           -- already playing on this object: a plain duplicate
            stats.dupLoops = stats.dupLoops + 1
            e.block = true
            noteBlock(ref, snd, path, rec)
            return
        else
            if now - rec.w0 > config.loopWindow then
                rec.w0, rec.n, rec.suspect = now, 0, 0
            end
            rec.n = rec.n + 1
            if rec.n > config.maxLoopStarts then
                rec.mode = "blind"
                rec.runaway = true
                e.block = true
                noteBlock(ref, snd, path, rec)
                reportRunaway(ref, snd, path, rec, string.format("%d starts within %d s", rec.n, config.loopWindow))
                return
            end
        end
    else
        if duration then
            if rec.oneShotUntil and now < rec.oneShotUntil then
                stats.oneShotBlocks = stats.oneShotBlocks + 1
                e.block = true
                noteBlock(ref, snd, path, rec)
                return
            end
        else
            if now - rec.w0 >= 1.0 then
                if rec.n > config.oneShotPerSecond then rec.over = rec.over + 1 else rec.over = 0 end
                rec.w0, rec.n = now, 0
            end
            rec.n = rec.n + 1
            if rec.n > config.oneShotPerSecond then
                stats.oneShotBlocks = stats.oneShotBlocks + 1
                e.block = true
                noteBlock(ref, snd, path, rec)
                if rec.over >= 2 and not rec.reported then
                    rec.reported = true
                    reportRunaway(ref, snd, path, rec, string.format("over %d starts per second for 3 s", config.oneShotPerSecond))
                end
                return
            end
            if now - rec.last < config.oneShotMinGap and enginePlaying(snd, ref) then
                stats.oneShotBlocks = stats.oneShotBlocks + 1
                e.block = true
                noteBlock(ref, snd, path, rec)
                return
            end
        end
    end

    -- global safety net
    if now - gWindowStart >= config.globalWindow then
        gWindowStart, gCount = now, 0
    end
    gCount = gCount + 1
    if gCount > config.globalCap then
        stats.capBlocks = stats.capBlocks + 1
        gBlocked = gBlocked + 1
        e.block = true
        return
    end

    rec.last = now
    rec.oneShotUntil = duration and now + duration or nil
    if loop and config.trace and traceLines < config.traceLimit then
        traceLines = traceLines + 1
        local d = describe(ref, snd, path)
        ownLog("trace: loop %s started on %s (%s, script %s) in %s", d.sound, d.ref, d.obj, d.script, d.cell)
    end
end

-- ---------------------------------------------------------------- fail-open wrapper
local registered = false
local onSound
local summaryTimer = nil                -- the once-a-minute summary (started below); turned off with the guard

local function disableSelf(err)
    if registered then
        pcall(event.unregister, tes3.event.addSound, onSound, { priority = -100 })
        pcall(event.unregister, tes3.event.addTempSound, onSound, { priority = -100 })
        registered = false
    end
    if summaryTimer then
        pcall(function() summaryTimer:cancel() end)
        summaryTimer = nil
    end
    pcall(mwse.log, "[mwsoundguard] turned itself off after repeated errors; last: %s", tostring(err))
end

onSound = function(e)
    local ok, err = pcall(guard, e)
    if not ok then
        stats.errors = stats.errors + 1
        if stats.errors == 1 then pcall(mwse.log, "[mwsoundguard] error (sound allowed): %s", tostring(err)) end
        if stats.errors >= 10 then disableSelf(err) end
    end
end

local function summary()
    local lines = {}
    for k, n in pairs(pending) do lines[#lines + 1] = string.format("  %s: %d blocked", k, n) end
    if #lines == 0 and gBlocked == 0 then return end
    table.sort(lines)
    ownLog("summary: duplicate loop starts %d, runaway blocks %d, one-shot blocks %d, global cap blocks %d (%d new)",
        stats.dupLoops, stats.runawayBlocks, stats.oneShotBlocks, stats.capBlocks, gBlocked)
    for _, l in ipairs(lines) do ownLog("%s", l) end
    pending = {}
    gBlocked = 0
end

local function forget(e)
    if e.reference then refs[e.reference] = nil end
end

local function reset()
    refs = setmetatable({}, { __mode = "k" })
end


local function startSummaryTimer()
    if summaryTimer then
        summaryTimer:cancel()
        summaryTimer = nil
    end
    summaryTimer = timer.start({ type = timer.real, duration = config.summarySeconds, iterations = -1, persist = false, callback = summary })
end

-- Lua attribution: tes3.playSound / tes3.removeSound are wrapped once (at initialized, when the guard is on),
-- so a block or a runaway can name the Lua file and line that asked for the sound. The wrapper only notes the
-- caller and calls the original with the same arguments; any error in the note is ignored.
local wrapped = false

-- one "file:line" string per call site, made once: playSound runs often, and the pattern match and the
-- string building were done on every call. Nothing is looked up while the guard (or attribution) is off.
local callSites = {}
local function callerOf()                       -- call it straight from a wrapper (no pcall in between)
    if not (config.enabled and config.attributeCallers) then return nil end
    local info = debug.getinfo(3, "Sl")          -- 1 this, 2 the wrapper, 3 the mod's code
    if not info then return nil end
    local file = info.short_src or info.source or "?"
    local site = callSites[file]
    if not site then
        local ok, src = pcall(string.gsub, file, "^.-[/\\][Mm][Oo][Dd][Ss][/\\]", "")
        site = { name = (ok and src or "?") }
        callSites[file] = site
    end
    local line = info.currentline or -1
    local where = site[line]
    if not where then
        where = site.name .. ":" .. tostring(info.currentline)
        site[line] = where
    end
    return where
end

local function finishPlay(prev, ...)
    currentCaller = prev
    return ...
end

local function wrapSoundCalls()
    if wrapped or not config.attributeCallers then return end
    local origPlay, origRemove = tes3.playSound, tes3.removeSound
    if type(origPlay) ~= "function" then return end
    wrapped = true
    tes3.playSound = function(...)
        local prev = currentCaller
        currentCaller = callerOf()
        return finishPlay(prev, origPlay(...))     -- the addSound event fires inside, while the caller is set
    end
    if type(origRemove) == "function" then
        tes3.removeSound = function(p, ...)
            local who = callerOf()
            pcall(function()
                local ref = type(p) == "table" and p.reference
                if ref and type(ref) ~= "string" then lastRemover[ref] = who end
            end)
            return origRemove(p, ...)
        end
    end
end

local function applySettings()
    if config.enabled then wrapSoundCalls() end
    if config.enabled and not registered then
        event.register(tes3.event.addSound, onSound, { priority = -100 })
        event.register(tes3.event.addTempSound, onSound, { priority = -100 })
        event.register(tes3.event.referenceDeactivated, forget)
        registered = true
        startSummaryTimer()
        logInfo("[mwsoundguard] enabled (v2)")
    elseif not config.enabled and registered then
        pcall(event.unregister, tes3.event.addSound, onSound, { priority = -100 })
        pcall(event.unregister, tes3.event.addTempSound, onSound, { priority = -100 })
        pcall(event.unregister, tes3.event.referenceDeactivated, forget)
        registered = false
        if summaryTimer then
            summaryTimer:cancel()
            summaryTimer = nil
        end
        logInfo("[mwsoundguard] disabled")
    end
end

event.register(tes3.event.initialized, function()
    applySettings()
end)

event.register(tes3.event.loaded, function()
    reset()
    if config.enabled then
        startSummaryTimer()
    end
end)

local function registerModConfig()
    local mcm = require("mwsoundguard.mcm")
    mcm.register(config, applySettings)
end
event.register(tes3.event.modConfigReady, registerModConfig)

-- for tests and other mods
return { config = config, stats = stats, refs = function() return refs end, summary = summary, guard = guard, applySettings = applySettings, playerEnvLoops = playerEnvLoops }
