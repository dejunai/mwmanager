--[[
    mwcompanions: following, warping and follower combat in one place (replaces the companion suite's
    Smart Companions and Easy Escort parts). One 1-second timer, only while a switch that needs it is on; no
    per-frame handler. Followers come from the engine's friendlyActors list each time; nothing is cached.
]]

local logInfo = require("suitelog").info
local config = require("mwcompanions.config")
local core = require("mwcompanions.core")
local attire = require("mwcompanions.attire")
local share = require("mwcompanions.share")

local NAME = "mwcompanions"
local tick          -- the 1 s timer
local muteUntil = 0 -- os.clock() until which followers' Attack/Hello lines are muted
local ordering = false -- true from the player's Attend Me command click/key until the next frame: that fight is let through
local lastLog = {}     -- "actor>target" -> os.clock() of the last debug line about that pair (bounded, reset on load)
local logCount = 0
local amHotkey         -- Attend Me's command key, read when the game starts and when this menu closes

local function followers()
    local list = {}
    local fa = tes3.mobilePlayer and tes3.mobilePlayer.friendlyActors or {}
    for i = 1, #fa do
        local kind = core.followerKind(fa[i])
        if kind > 0 then list[#list + 1] = { mobile = fa[i], kind = kind } end
    end
    return list
end

local function setTraits(mob)
    if mob.alarm > 0 then mob.alarm = 0 end
    if mob.actorType ~= tes3.actorType.npc then return end
    if mob.waterBreathing < 1 then mob.waterBreathing = 1 end
    if mob.acrobatics.current < 150 then mob.acrobatics.current = 150 end
    if mob.athletics.current < 220 then mob.athletics.current = 220 end
end

-- shortcut: the flag stays on a follower dismissed mid-levitation until it follows again; clear it on dismissal if that shows
local function matchPlayer(mob, attr, flag)
    local data = mob.reference.data
    if tes3.mobilePlayer[attr] > 0 then
        if mob[attr] <= 0 then
            mob[attr] = 1
            data[flag] = true
            if attr == "levitate" then mob.isFlying = true end
        end
    elseif data[flag] then
        mob[attr] = 0
        data[flag] = nil
        if attr == "levitate" then mob.isFlying = false end
    end
end

-- companion combat controls (dej (dejunai), MWS-33) -------------------------------------------------------------------
-- Followers that start fights on their own. MWSE can't change how far the engine lets an actor notice another, so
-- the fight itself is filtered at combatStart: a follower may only start one with an actor inside the detection range,
-- that is fighting the player's side (ignorePassive), or while the player fights (waitForPlayer). A follower who is
-- attacked always fights back. Escorts are left to escortSelfDefense.
local DEFAULT_AI_DISTANCE = 7168   -- used only when the game's AI distance can't be read

local function controlsOn()
    return config.enabled == true and ((tonumber(config.detectionPercent) or 100) < 100
        or config.ignorePassive == true or config.waitForPlayer == true)
end

--- the detection range in game units (a share of the AI Distance option), or nil while the slider is at 100
local function detectionRange()
    local pct = tonumber(config.detectionPercent) or 100
    if pct >= 100 then return nil end
    local ok, d = pcall(function() return tes3.worldController.mobManager.processManager.aiDistance end)
    if not ok or type(d) ~= "number" or d <= 0 then d = DEFAULT_AI_DISTANCE end
    return d * math.max(pct, 0) / 100
end

local function idOf(mob)
    local ok, id = pcall(function() return mob.reference.id end)
    return ok and tostring(id) or "?"
end

local function logStopped(mob, target, why)
    if not config.debugLog then return end
    local key = idOf(mob) .. ">" .. idOf(target)
    local now = os.clock()
    if lastLog[key] and now - lastLog[key] < 5 then return end
    if not lastLog[key] then
        logCount = logCount + 1
        if logCount > 200 then lastLog, logCount = {}, 1 end
    end
    lastLog[key] = now
    logInfo("[%s] %s does not start a fight with %s: %s", NAME, idOf(mob), idOf(target), why or "?")
end

--- follower `mob` may start a fight with `target` under the switches (partyFight: target is in the player's fight)
local function mayEngage(mob, target, partyFight, quiet)
    if not controlsOn() then return true end
    local ok, allowed, why = pcall(core.mayEngage, mob, target, { range = detectionRange(),
        ignorePassive = config.ignorePassive == true, waitForPlayer = config.waitForPlayer == true,
        partyFight = partyFight })
    if not ok then return true end   -- an unreadable actor: the engine decides, as before
    if not allowed and not quiet then logStopped(mob, target, why) end
    return allowed
end

-- fights that go nowhere (dej (dejunai), t370u: Jiub shouted combat lines every second while a bird 715 units up kept
-- the player "in combat": joinPlayersFight started his fight against it each second, and the engine plays the Attack
-- line at each start). A follower doesn't start a fight with a target that is out of reach (core.cannotReach), nor one
-- it started REPEAT_STARTS times within REPEAT_WINDOW seconds with no hit either way, for BACKOFF_SECONDS. Starts after
-- the first within the window mute the follower's Attack and Hit lines for BARK_MUTE_SECONDS. A hit on the follower by
-- the target (or by the follower on it) ends the back-off and the mute at once. Weak tables keyed by the mobiles, so
-- nothing outlives the actors; nothing runs per frame (the starts are the 1 s sweep and the engine's own combatStart).
local BACKOFF_SECONDS = 30
local REPEAT_WINDOW = 10
local REPEAT_STARTS = 3
local BARK_MUTE_SECONDS = 3
local MAX_BACKOFF_LOGS = 100
local WEAK = { __mode = "k" }
local engage = setmetatable({}, WEAK)     -- follower mobile -> target mobile -> { starts = {clock}, hold = clock, hitAt = clock }
local barkMute = setmetatable({}, WEAK)   -- follower mobile -> os.clock() until which its Attack and Hit lines are muted
local backOffLogs = 0

local function backOffOn() return config.enabled == true and config.backOff == true end

local function pairState(mob, target, create)
    local per = engage[mob]
    if not per then
        if not create then return nil end
        per = setmetatable({}, WEAK)
        engage[mob] = per
    end
    local s = per[target]
    if not s and create then
        s = { starts = {} }
        per[target] = s
    end
    return s
end

local function beginBackOff(mob, target, s, why)
    s.hold = os.clock() + BACKOFF_SECONDS
    s.starts = {}
    if backOffLogs < MAX_BACKOFF_LOGS then
        backOffLogs = backOffLogs + 1
        logInfo("[%s] %s backs off %s for %d s: %s", NAME, idOf(mob), idOf(target), BACKOFF_SECONDS, why)
        if backOffLogs == MAX_BACKOFF_LOGS then logInfo("[%s] (no more back-off lines this load)", NAME) end
    end
end

--- follower `mob` should not start a fight with `target` now. Logs once when a back-off begins, not while it lasts.
local function backedOff(mob, target)
    if ordering or not backOffOn() then return false end
    local now = os.clock()
    local s = pairState(mob, target, true)
    if s.hitAt and now - s.hitAt < REPEAT_WINDOW then return false end   -- it hits us: defend
    if s.hold and now < s.hold then return true end
    local ok, why = pcall(core.cannotReach, mob, target)
    if ok and why then
        beginBackOff(mob, target, s, why)
        return true
    end
    return false
end

--- a fight against `target` is starting: remember it, mute the lines of a repeat, back off at the third
local function noteStart(mob, target)
    if ordering or not backOffOn() then return end
    -- one fighting the player is a real fight, hit or not (Luthien left the player alone with a troll, 2026-12-10)
    local ad = target and target.actionData
    if ad and ad.target == tes3.mobilePlayer then return end
    local now = os.clock()
    local s = pairState(mob, target, true)
    local kept = {}
    for _, t in ipairs(s.starts) do
        if now - t < REPEAT_WINDOW then kept[#kept + 1] = t end
    end
    local repeated = #kept > 0
    kept[#kept + 1] = now
    s.starts = kept
    if repeated then barkMute[mob] = now + BARK_MUTE_SECONDS end
    if #kept >= REPEAT_STARTS then
        beginBackOff(mob, target, s, string.format("started %d times in %d s without a hit either way", #kept,
            REPEAT_WINDOW))
    end
end

--- a hit between the two: a real fight, so no back-off, no mute, and a hit on the follower is always answered
local function noteHit(victim, attacker)
    if not victim or not attacker then return end
    local now = os.clock()
    local s = pairState(victim, attacker)       -- the attacker struck a follower of ours
    if s then s.hold, s.starts, s.hitAt = nil, {}, now end
    s = pairState(attacker, victim)             -- a follower of ours struck it
    if s then s.hold, s.starts, s.hitAt = nil, {}, now end
    barkMute[victim] = nil
    barkMute[attacker] = nil
end

--- a fight this mod starts after checking it above: its own combatStart is not checked a second time
local function startChecked(mob, enemy)
    noteStart(mob, enemy)
    local was = ordering
    ordering = true
    local ok, err = pcall(mob.startCombat, mob, enemy)
    ordering = was
    if not ok then mwse.log("[%s] startCombat failed for %s: %s", NAME, idOf(mob), tostring(err)) end
end

local function commandedElsewhere(mob)
    return core.isAttendMeCompanion(mob.reference) and not core.isAttendMeActivelyFollowing(mob)
end

-- no fight between the player and their own people (dej (dejunai), t305u: Jiub was knocked out, the player's hits and
-- splash on him went uncounted as friendly fire because a knocked-out companion is on a wander package and reads as
-- "not a follower", the engine made him hostile to the player, and the player stayed "in combat" with him, so the
-- recovery that waits for the player's fight to end never ended: a deadlock). core.isPartySide counts a knocked-out
-- companion as ours; combatStart between the player's side and itself is blocked (noFriendlyFire), one that still
-- starts is ended, and the recovery asks whether a REAL enemy is left, not whether the player is "in combat".
local FEUD_LOG_MAX = 50
local feudLogs = 0

local function inList(list, mob)
    for _, a in ipairs(list or {}) do
        if a == mob then return true end
    end
    return false
end

local function feudLog(fmt, ...)
    if feudLogs >= FEUD_LOG_MAX then return end
    feudLogs = feudLogs + 1
    logInfo(fmt, ...)
    if feudLogs == FEUD_LOG_MAX then logInfo("[%s] (no more feud lines this load)", NAME) end
end

--- a living actor in the player's hostile list that is not the player's own side (nor an escort); nil if none
local function realFoe()
    local me = tes3.mobilePlayer
    for _, a in ipairs(me and me.hostileActors or {}) do
        if a and not a.isDead and not core.isPartySide(a) and not core.isEscort(a) then return a end
    end
    return nil
end

--- whether the player is in a fight with someone who is not one of their own: only a living enemy on the player's
--- hostile list counts. The engine's combat flag alone doesn't, since a stuck flag held a recovery forever (t305u).
local function playerInRealFight()
    local me = tes3.mobilePlayer
    return me ~= nil and me.inCombat and realFoe() ~= nil
end

--- `mob` (the player's side) is in a fight with the player: ended on both sides, the hit count reset, and the player
--- taken out of combat when only the player's own people kept them in it. Returns true if there was a feud.
local function endFeud(mob, why)
    local me = tes3.mobilePlayer
    if not me or not mob or mob == me then return false end
    pcall(function() mob.friendlyFireHitCount = 0 end)
    local ok, tangled = pcall(function()
        return inList(me.hostileActors, mob) or inList(mob.hostileActors, me)
            or (mob.actionData ~= nil and mob.actionData.target == me)
    end)
    if not (ok and tangled) then return false end
    pcall(mob.stopCombat, mob, true)
    local _, still = pcall(inList, me.hostileActors, mob)
    local cleared = false
    if still == true and not realFoe() then
        cleared = pcall(me.stopCombat, me, true)
    end
    feudLog("[%s] %s was in a fight with the player (%s): ended%s", NAME, idOf(mob), why or "found",
        cleared and ", the player taken out of combat" or "")
    return true
end

-- with assist on, a companion kept out of the player's fight by the detection range joins once an enemy of the
-- player's comes within it (checked each second)
local function joinPlayersFight(list)
    local hostile = {}
    for _, a in ipairs(tes3.mobilePlayer.hostileActors or {}) do
        if a and not a.isDead and not core.isPartySide(a) then hostile[#hostile + 1] = a end
    end
    if #hostile == 0 then return end
    for _, f in ipairs(list) do
        local mob = f.mobile
        if f.kind == 2 and not mob.inCombat and not core.isEscort(mob) and not commandedElsewhere(mob) then
            local best, bestD
            for _, a in ipairs(hostile) do
                if not backedOff(mob, a) then
                    local d = core.distanceBetween(mob, a)
                    if not bestD or d < bestD then best, bestD = a, d end
                end
            end
            if best and mayEngage(mob, best, true, true) then
                if config.debugLog then
                    logInfo("[%s] %s joins the player's fight against %s", NAME, idOf(mob), idOf(best))
                end
                startChecked(mob, best)
            end
        end
    end
end

local function onCombatStart(e)
    -- the player and their people never start a fight with each other (a knocked-out companion included)
    if config.enabled and config.noFriendlyFire and e.actor and e.target and core.areFriends(e.actor, e.target) then
        feudLog("[%s] %s will not fight %s: the same side, combat blocked", NAME, idOf(e.actor), idOf(e.target))
        e.block = true
        return false
    end
    if ordering or not (controlsOn() or backOffOn()) then return end
    local mob, target, me = e.actor, e.target, tes3.mobilePlayer
    if not mob or not target or not me or mob == me or target == me then return end
    if core.isEscort(mob) or not core.isFollower(mob) or core.isFollower(target) then return end
    if backedOff(mob, target) then
        e.block = true
        return false
    end
    if controlsOn() and not mayEngage(mob, target, false) then
        e.block = true
        return false
    end
    noteStart(mob, target)
end

-- Attend Me's Attack orders (its action menu, or its key held and released on a target) are the player's own: the
-- fight they start in that frame is let through. Attend Me's files are not touched; these run before its handlers.
local function attendMeActions()
    local m = package.loaded["attendmemwse.actions"]
    return type(m) == "table" and m or nil
end

local function readAttendMeHotkey()
    local ok, cfg = pcall(mwse.loadConfig, "AttendMeMWSE")
    amHotkey = (ok and type(cfg) == "table" and type(cfg.attendHotkey) == "table") and cfg.attendHotkey or nil
end

local function openOrderWindow()
    ordering = true
    timer.delayOneFrame(function() ordering = false end)
end

local function onKeyUp(e)
    if not controlsOn() or not amHotkey or not attendMeActions() then return end
    local ok, same = pcall(tes3.isKeyEqual, { expected = amHotkey, actual = e })
    if ok and same then openOrderWindow() end
end

local function onMouseButtonDown(e)
    if not controlsOn() or e.button ~= 0 then return end
    local am = attendMeActions()
    if not am or type(am.isOpen) ~= "function" then return end
    local ok, open = pcall(am.isOpen)
    if ok and open then openOrderWindow() end
end

-- A companion (companion = 1) left with no AI package at all stands still, off the follower list and the HUD, and its
-- script's follow part never runs (2026-12-01: Jiub, package nil, AI on, not knocked down). Being told to wait is a
-- wander package, so no package is never meant: it gets its follow on the player back. Attend Me runs its own.
-- shortcut: the planner state is logged once per actor per session while the cause of the lost package is unknown
-- (setAIFollow did not take on Jiub); drop it once that is fixed
local reported, rebuilt, forced = {}, {}, {}
local apart = {}   -- reference id -> sweeps in a row a known companion was in another cell than the player

-- whether the engine runs this actor's AI now (its list of mobiles with running AI)
local function aiRunning(mob)
    for _, m in ipairs(tes3.worldController.mobManager.processManager.allMobileActors) do
        if m == mob then return true end
    end
    return false
end

local function plannerState(mob)
    local function get(fn) local ok, v = pcall(fn); return ok and tostring(v) or "err" end
    local pl = mob.aiPlanner
    local slots = {}
    for i = 0, 31 do
        local ok, pk = pcall(function() return pl.packages[i] end)
        if ok and pk then
            slots[#slots + 1] = string.format("%d:%s%s%s", i, get(function() return pk.type end),
                get(function() return pk.isDone end) == "true" and " done" or "",
                get(function() return pk.isStarted end) == "true" and " started" or "")
        end
    end
    local function plannerListed()
        for _, p in ipairs(tes3.worldController.mobManager.processManager.allPlanners) do
            if p == pl then return true end
        end
        return false
    end
    return string.format("cur=%s nextOpen=%s slots=[%s] engineId=%s knockedOut=%s canMove=%s freeAction=%s behavior=%s "
        .. "aiRunning=%s | packageCount=%s combatSession=%s inCombat=%s hostiles=%s target=%s beforeCombat=%s "
        .. "plannerOwnsMobile=%s plannerListed=%s activeAI=%s",
        get(function() return pl.currentPackageIndex end), get(function() return pl.nextOpenPackageIndex end),
        table.concat(slots, " "), get(function() return tes3.getCurrentAIPackageId({ reference = mob.reference }) end),
        get(function() return mob.isKnockedOut end), get(function() return mob.canMove end),
        get(function() return mob.hasFreeAction end), get(function() return mob.actionData.aiBehaviorState end),
        get(function() return aiRunning(mob) end),
        get(function() return mob.actionData.aiPackageCount end), get(function() return mob.combatSession ~= nil end),
        get(function() return mob.inCombat end), get(function() return #mob.hostileActors end),
        get(function() local t = mob.actionData.target; return t and t.reference.id end),
        get(function() return mob.actionBeforeCombat.aiBehaviorState end),
        get(function() return pl.mobile == mob end), get(function() return plannerListed() end),
        get(function() return mob.activeAI end))
end

-- no planner at all is a mobile being taken down as its cell unloads (2026-12-04: Jiub, collapsed, left behind),
-- not a lost package: it counts as having one, so it is neither reported nor given a follow
local function hasPackage(mob)
    if not mob.aiPlanner then return true end
    local ok, p = pcall(function() return mob.aiPlanner:getActivePackage() end)
    return not ok or p ~= nil
end

-- a package given to an actor is only taken in on its next AI update, so it is checked a second later. Still none:
-- an actor whose AI the engine is not running (aiRunning=false) gets a fresh distance check; one whose AI runs
-- gets its reference disabled and enabled, so the engine builds a new mobile and planner from its AI config, which
-- setAIFollow has set to follow. Each at most once per actor per load, so a failing actor can't loop.
local function checkLater(ref)
    local handle = tes3.makeSafeObjectHandle(ref)
    timer.start({ type = timer.simulate, duration = 1, callback = function()
        if not handle:valid() then return end
        local r = handle:getObject()
        local mob = r.mobile
        if not mob or hasPackage(mob) then
            if mob then logInfo("[%s] %s follows again: %s", NAME, idOf(mob), plannerState(mob)) end
            return
        end
        local running = aiRunning(mob)
        logInfo("[%s] %s still has no AI package a second later: %s", NAME, idOf(mob), plannerState(mob))
        if not running and not forced[r.id] then
            forced[r.id] = true
            local pm = tes3.worldController.mobManager.processManager
            pcall(pm.checkPlayerDistance, pm)
            tes3.setAIFollow({ reference = r, target = tes3.player })
            logInfo("[%s]   its AI was not running: forced the engine's AI distance check (now aiRunning=%s)", NAME,
                tostring(aiRunning(mob)))
            checkLater(r)
        elseif not rebuilt[r.id] then
            rebuilt[r.id] = true
            r:disable()
            timer.delayOneFrame(function()
                if not handle:valid() then return end
                r:enable()
                timer.delayOneFrame(function()
                    if not handle:valid() or not r.mobile then return end
                    tes3.setAIFollow({ reference = r, target = tes3.player })
                    logInfo("[%s]   disabled and enabled it to rebuild its AI planner", NAME)
                    checkLater(r)
                end)
            end)
        end
    end })
end

local function refollow(mob)
    local ref = mob and mob.reference
    if not ref or mob.isDead or mob.inCombat or ref.disabled then return false end
    if hasPackage(mob) then return false end
    if core.isAttendMeCompanion(ref) or core.followerKind(mob) ~= 2 then return false end
    -- only one seen following the player (marked in its saved data): Companions of Morrowind sets companion = 1
    -- on its people before they are hired, with no AI package at all (one on a silt strider joined, 2026-12-01)
    if not (ref.data and ref.data.mwcompanionsFollowed) then return false end
    tes3.setAIFollow({ reference = ref, target = tes3.player })
    if not reported[ref.id] then
        reported[ref.id] = true
        logInfo("[%s] %s is a companion with no AI package: following the player again (further repairs of it "
            .. "are not logged this load)%s  before: %s", NAME, idOf(mob), "\n", plannerState(mob))
        -- the same readings from a healthy actor nearby, to compare against
        for _, cell in ipairs(tes3.getActiveCells()) do
            local healthy
            for other in cell:iterateReferences(tes3.objectType.npc) do
                if other ~= ref and other.mobile and not other.mobile.isDead and hasPackage(other.mobile) then
                    healthy = other.mobile
                    break
                end
            end
            if healthy then
                logInfo("[%s]   healthy %s: %s", NAME, idOf(healthy), plannerState(healthy))
                break
            end
        end
        checkLater(ref)
    end
    return true
end

-- shortcut: a watch for the moment a following companion is left with no package (cause unknown: Jiub,
-- 2026-12-01), with the last companion events; drop it once the cause is found and fixed
local watched = {}   -- reference id -> safe handle, companions seen following this load
local history = {}   -- the last companion events, oldest first (at most HISTORY)
local HISTORY = 30

local function note(mob, what)
    if not (mob and mob.reference and watched[mob.reference.id]) then return end
    history[#history + 1] = string.format("%.1f %s: %s", os.clock(), idOf(mob), what)
    if #history > HISTORY then table.remove(history, 1) end
end

-- companions following the player, kept in the save so Warp Now finds them in cells that aren't loaded
local function known()
    local data = tes3.player.data
    data.mwcompanionsKnown = data.mwcompanionsKnown or {}
    return data.mwcompanionsKnown
end

-- known companions told to wait: not brought back. Marked when seen not following for WAIT_SWEEPS sweeps in a row, or
-- the moment one last seen not following is left behind (its mobile deactivates, or its cell unloads); cleared when
-- it is seen following the player again
local function waiting()
    local data = tes3.player.data
    data.mwcompanionsWaiting = data.mwcompanionsWaiting or {}
    return data.mwcompanionsWaiting
end

-- sweeps (one second each; none run while a menu is open) in a row a loaded companion is seen not following before
-- it is marked waiting. Counted in sweeps, not os.clock(), which keeps running in menus
local WAIT_SWEEPS = 10
local offTicks = {}   -- known companion id -> sweeps in a row it was seen loaded and not following

-- a known companion's reference, loaded or not, by the roster's id (an actor left in a cell that isn't loaded is
-- found this way too: Jiub, left in Balmora, 2026-12-10). The roster's base id is not tried as a second lookup: it
-- can only return the reference the id already found, so it is not kept as a fallback
local function knownRef(id) return tes3.getReference(id) end

local function markWaiting(id, why)
    if waiting()[id] then return end
    waiting()[id] = true
    logInfo("[%s] %s waits: not brought back until it follows again (%s)", NAME, id, why)
end

-- positive evidence that a companion follows: a follower kind and a real follow or escort package (a companion
-- between packages is neither; refollow gives it one). Attend Me runs its own follow, so its companions count as is
local function followsPlayer(mob)
    if core.followerKind(mob) == 0 then return false end
    if core.isAttendMeCompanion(mob.reference) then return true end
    local ok, p = pcall(function() return mob.aiPlanner and mob.aiPlanner:getActivePackage() end)
    return ok and p ~= nil
end

-- as a mobile deactivates (its cell unloads, or it is left behind): was it told to wait? A fresh reading of its
-- package first; with no planner left to read (an actor being taken down), the last sweep's reading
local LEFT_SWEEPS = 2                   -- sweeps off a follow package before an unloaded companion counts as waiting
local function toldToWait(mob, id)
    if mob and mob.reference and not mob.isDead and not mob.reference.disabled and mob.aiPlanner then
        local ok, p = pcall(function() return mob.aiPlanner:getActivePackage() end)
        if ok and p ~= nil then return core.followerKind(mob) == 0 and not core.isCollapsed(mob) end
    end
    return (offTicks[id] or 0) >= LEFT_SWEEPS
end

-- the race this closes: a companion told to wait is only marked after WAIT_SWEEPS sweeps, so leaving the cell sooner
-- left it "known, not waiting, not here", and the left-behind fetch brought it back
local function onMobileDeactivated(e)
    if not (config.enabled and tes3.player and tes3.player.data) then return end
    local ref = e.reference
    local id = ref and ref.id
    if not id or not known()[id] or waiting()[id] then return end
    local ok, wait = pcall(toldToWait, e.mobile or ref.mobile, id)
    if ok and wait then
        offTicks[id] = nil
        markWaiting(id, "left behind")
    end
end

-- on a cell change: one last seen not following that is no longer loaded (the deactivation above did not mark it).
-- Two sweeps off, not one: a companion on a moment's catch-up package (AiTravel, a follow aimed elsewhere) when the
-- player went through a door was left behind, not told to wait, and the left-behind fetch is for exactly that one
local function markLeftWaiters()
    for id in pairs(known()) do
        if (offTicks[id] or 0) >= LEFT_SWEEPS and not waiting()[id] then
            local ref = knownRef(id)
            if not (ref and ref.mobile) then
                offTicks[id] = nil
                markWaiting(id, "its cell unloaded")
            end
        end
    end
end

local function watchFollowers(list)
    for _, f in ipairs(list) do
        if f.kind == 2 and hasPackage(f.mobile) then
            local ref = f.mobile.reference
            if not watched[ref.id] then watched[ref.id] = tes3.makeSafeObjectHandle(ref) end
            if ref.data and not ref.data.mwcompanionsFollowed then ref.data.mwcompanionsFollowed = true end
            known()[ref.id] = ref.baseObject.id
        end
    end
    -- the roster (user, 2026-12-10): every loaded NPC with companion = 1 joins it; it leaves when it dies, is disabled
    -- or its companion is set to 0 (dismissed, or a script decided so). Not following for a moment doesn't remove it
    -- (Jiub was dropped while following); not following for 10 sweeps marks it waiting
    local okList, actors = pcall(function() return tes3.worldController.mobManager.processManager.allMobileActors end)
    for _, m in ipairs(okList and actors or {}) do
        local ref = m.reference
        if ref and not m.isDead and not ref.disabled and not known()[ref.id] and core.companionVar(ref) == 1 then
            known()[ref.id] = ref.baseObject.id
            logInfo("[%s] %s joins the companion roster", NAME, ref.id)
        end
    end
    for id in pairs(known()) do
        local ref = knownRef(id)
        local mob = ref and ref.mobile
        local gone = ref and (ref.disabled and "disabled" or mob and mob.isDead and "dead"
            or mob and core.companionVar(ref) == 0 and "companion set to 0")
        if gone then
            known()[id], waiting()[id], offTicks[id] = nil, nil, nil
            logInfo("[%s] %s leaves the companion roster: %s", NAME, id, gone)
        elseif mob then
            -- told to wait: seen not following for WAIT_SWEEPS sweeps (a moment off its package, as after a load, is
            -- not enough); or left behind sooner (onMobileDeactivated). Following again clears both
            if core.followerKind(mob) == 0 and not (ref.data and ref.data.mwcompanionsCollapsed) then
                offTicks[id] = (offTicks[id] or 0) + 1
                if offTicks[id] >= WAIT_SWEEPS then markWaiting(id, "not following for " .. WAIT_SWEEPS .. " sweeps") end
            elseif (ref.data and ref.data.mwcompanionsCollapsed) or followsPlayer(mob) then
                offTicks[id], waiting()[id] = nil, nil
            end
        end
    end
    for id, handle in pairs(watched) do
        local ref = handle:valid() and handle:getObject()
        local mob = ref and ref.mobile
        if mob and mob.isDead then
            -- a companion that should have been knocked out died (Jiub, 2026-12-04, cause unknown)
            watched[id] = nil
            logInfo("[%s] %s, a following companion, died. What happened to companions before it (oldest first):"
                .. "%s  %s", NAME, idOf(mob), "\n", #history > 0 and table.concat(history, "\n  ") or "(nothing noted)")
        elseif not mob then
            watched[id] = nil
        elseif not hasPackage(mob) then
            watched[id] = nil
            logInfo("[%s] %s, a following companion, now has no AI package. What happened to companions "
                .. "before it (oldest first):%s  %s%s  now: %s", NAME, idOf(mob), "\n",
                #history > 0 and table.concat(history, "\n  ") or "(nothing noted)", "\n", plannerState(mob))
        end
    end
end

local function refollowAll()
    if not config.enabled or not tes3.player then return end
    for _, cell in ipairs(tes3.getActiveCells()) do
        for ref in cell:iterateReferences(tes3.objectType.npc) do
            if ref.mobile then refollow(ref.mobile) end
        end
    end
end

-- a companion left behind in a cell the player went out of (a door taken while it was in a fight: the engine only
-- takes a follower through that is not fighting, 2026-12-06 Jiub at the Thelas Ancestral Tomb door) is in no
-- friendlyActors list and no loaded cell, so the sweep below never sees it. The ones kept in the save as following
-- are brought behind the player once they have been apart for two sweeps, whether or not they were in a fight (it is
-- frozen with their cell), and the fight they left is ended so the follow order can be given back. One knocked out
-- (it gets up where it fell, the player goes back for it) or told to wait is not one of these.
local function fetchLeftBehind(player, list)
    local here = {}
    for _, f in ipairs(list) do here[f.mobile.reference.id] = true end
    local brought = {}
    for id in pairs(known()) do
        local ref = knownRef(id)
        local mob = ref and ref.mobile
        -- only one that has followed the player: companion = 1 alone is set on unhired NPCs too (_arh_comp_ag, Codex)
        if ref and not ref.disabled and not here[id] and not (mob and mob.isDead) and not waiting()[id]
            and ref.data and ref.data.mwcompanionsFollowed
            and not (ref.data and (ref.data.mwcompanionsCollapsed or ref.data.rfuzzo_invincible))
            and not core.isAttendMeCompanion(ref) and core.cellsApart(ref, player) then
            apart[id] = (apart[id] or 0) + 1
            if apart[id] >= 2 then brought[#brought + 1] = ref end
        else
            apart[id] = nil
        end
    end
    for i, ref in ipairs(brought) do
        apart[ref.id] = nil
        local from = ref.cell and ref.cell.id
        local pos = core.warpSpot(i, #brought, player.position, player.facing)
        local ok = pcall(tes3.positionCell, { reference = ref, cell = player.cell, position = pos,
            orientation = player.orientation:copy() })
        if not ok then ref.position = pos end
        logInfo("[%s] %s was left behind in %s: brought behind the player", NAME, ref.id, tostring(from))
        local handle = tes3.makeSafeObjectHandle(ref)
        timer.delayOneFrame(function()
            if not handle:valid() then return end
            local r = handle:getObject()
            local m = r.mobile
            if not m or m.isDead then return end
            if m.inCombat then m:stopCombat(true) end
            refollow(m)
        end)
    end
end

local function sweep()
    if not config.enabled or not tes3.player or tes3.menuMode() then return end
    local list = followers()
    local far = {}
    local canWarp = config.warp and not core.attendMeHandlesWarping()
    local me = tes3.mobilePlayer
    local atEase = config.sheatheAfterCombat and not (me.inCombat or me.weaponReady or me.castReady)
    watchFollowers(list)
    for _, f in ipairs(list) do
        local mob = f.mobile
        -- the engine can end a follower's fight with the weapon still out, and it then stays out
        if atEase and f.kind == 2 and mob.weaponReady and not mob.inCombat then mob.weaponReady = false end
        -- a fight kept on with no AI package at all and nobody near the player is a stale one (the same left-behind
        -- case, in a cell that loaded again): it is ended so the companion follows and may warp
        if f.kind == 2 and mob.inCombat and not hasPackage(mob) and canWarp
            and (core.cellsApart(mob.reference, tes3.player)
                or mob.reference.position:distance(tes3.player.position) > config.warpDistance) then
            mob:stopCombat(true)
        end
        if f.kind == 2 then refollow(mob) end
        if config.followerTraits then setTraits(mob) end
        if config.levitateWater then
            matchPlayer(mob, "levitate", "mwcompanionsLevitate")
            matchPlayer(mob, "waterWalking", "mwcompanionsWaterWalk")
        end
        if canWarp and core.shouldWarp(mob, f.kind, config.warpDistance) then
            far[#far + 1] = mob.reference
        end
    end
    if config.assist and me.inCombat and controlsOn() then joinPlayersFight(list) end
    local player = tes3.player
    for i, ref in ipairs(far) do
        local pos = core.warpSpot(i, #far, player.position, player.facing)
        local ok = pcall(tes3.positionCell, { reference = ref, cell = player.cell, position = pos,
            orientation = player.orientation:copy() })
        if not ok then ref.position = pos end
    end
    if canWarp then fetchLeftBehind(player, list) end
end

-- Warp Now (Mod Config button): every companion known to follow the player, loaded or not, knocked out or not, that
-- is in another cell or beyond the warp distance is brought behind the player. A stop-gap for one left where the
-- player can't go back; a knocked-out one gets up a few seconds after it arrives (its mobileActivated re-arms it).
-- Asked for in the menu, done when the menu closes.
local warpPending = false

local function warpNow()
    if not tes3.player then return 0 end
    local p = tes3.player
    local far = {}
    for id, base in pairs(known()) do
        local ref = knownRef(id)
        if not ref then logInfo("[%s] Warp Now: %s (%s) not found", NAME, id, tostring(base)) end
        local mob = ref and ref.mobile
        if ref and not ref.disabled and not (mob and mob.isDead) and not waiting()[id]
            and ref.data and ref.data.mwcompanionsFollowed       -- never an unhired NPC with companion = 1
            and (core.cellsApart(ref, p) or ref.position:distance(p.position) > config.warpDistance) then
            far[#far + 1] = ref
        end
    end
    for i, ref in ipairs(far) do
        local pos = core.warpSpot(i, #far, p.position, p.facing)
        local ok = pcall(tes3.positionCell, { reference = ref, cell = p.cell, position = pos,
            orientation = p.orientation:copy() })
        if not ok then ref.position = pos end
    end
    tes3.messageBox("%d companion(s) brought to you.", #far)
    return #far
end

local function restartTick()
    if tick then tick:cancel() end
    tick = nil
    if config.enabled and (config.warp or config.levitateWater or config.followerTraits
            or config.sheatheAfterCombat or (config.assist and controlsOn())) then
        tick = timer.start({ type = timer.simulate, duration = 1, iterations = -1, callback = sweep })
    end
end

local DOWN_HEALTH = 10000

-- collapse instead of death: health back, knocked out, waiting where it fell, then following again (one told to
-- wait goes on waiting)
-- the follow or escort order it had, so getting up gives that back (an escort keeps its destination)
local function orderToKeep(mob)
    local ok, keep = pcall(function()
        local p = mob.aiPlanner:getActivePackage()
        if not p or (p.type ~= tes3.aiPackage.follow and p.type ~= tes3.aiPackage.escort) then return nil end
        local d, c = p.destination, p.destinationCell
        local k = { escort = p.type == tes3.aiPackage.escort or nil, duration = p.duration, cell = c and c.id }
        if d and (d.x ~= 0 or d.y ~= 0 or d.z ~= 0) then k.x, k.y, k.z = d.x, d.y, d.z end
        return k
    end)
    return ok and keep or nil
end

local function giveOrderBack(ref, keep)
    keep = keep or {}
    local p = { reference = ref, target = tes3.player, duration = keep.duration, cell = keep.cell }
    if keep.x then p.destination = { keep.x, keep.y, keep.z } end
    if keep.escort and p.destination then tes3.setAIEscort(p) else tes3.setAIFollow(p) end
end

-- one recovery timer per collapsed actor: the pending one by reference id. A new request cancels the old one (a retry
-- replaces its own timer; the re-arm on load or activation only adds one when none is pending, so it never cuts a
-- collapse short). MWSE cancels timers on load, so the table starts empty then.
local recoverTimers = {}

local function recoverPending(id)
    local old = recoverTimers[id]
    return old ~= nil and old.state ~= timer.expired     -- active or paused; a cancelled timer is expired
end

local function scheduleRecover(id, seconds)
    local old = recoverTimers[id]
    if old and old.state ~= timer.expired then pcall(old.cancel, old) end
    recoverTimers[id] = timer.start({ type = timer.simulate, duration = seconds, callback = "mwcompanions:recover",
        data = { id = id } })
end

local function collapse(mob, attacker)
    local ref = mob.reference
    -- told to wait: not following, or an Attend Me companion it told to stay
    local waiting = not core.isFollower(mob)
        or (core.isAttendMeCompanion(ref) and not core.isAttendMeActivelyFollowing(mob))
    local keep = not waiting and orderToKeep(mob) or nil
    note(mob, "collapsed instead of dying (combat stopped, wander, fatigue -16000)")
    -- health far out of reach while down (user, 2026-12-04): anything that slips past the blocked hits can't kill
    -- it; fatigue keeps it down, and getting up sets the collapse health
    mob.health.current = DOWN_HEALTH
    -- every enemy on it turns to the player, not only the one that struck (Jiub, 2026-12-04: a second ghost kept
    -- hitting him while he was down, and he died)
    local foes = {}
    if attacker then foes[1] = attacker end
    for _, a in ipairs(mob.hostileActors or {}) do foes[#foes + 1] = a end
    mob:stopCombat(true)
    for _, a in ipairs(foes) do
        if a ~= tes3.mobilePlayer and a.actionData and a.actionData.target == mob then
            a.actionData.target = tes3.mobilePlayer
        end
    end
    -- off the follow package, or the engine moves the unconscious follower through the next door
    tes3.setAIWander({ reference = ref, idles = { 40, 0, 0, 0, 0, 0, 0, 0 }, reset = true })
    if ref.data then
        ref.data.mwcompanionsCollapsed = true
        ref.data.mwcompanionsCollapsedWaiting = waiting or nil
        ref.data.mwcompanionsCollapsedOrder = keep
    end
    mob.fatigue.currentRaw = -16000
    scheduleRecover(ref.id, config.collapseSeconds)
    endFeud(mob, "knocked out")
    -- health bars that show 10000 for this actor are told (mwpluginpatches koCompanionBars)
    event.trigger("mwcompanions:collapsed", { reference = ref })
end

-- the collapsed reference itself: tes3.getReference finds the first reference of an object, which is another
-- one when the object has two (a clone), and that one isn't collapsed, so the collapsed one never got up
local function collapsedRef(id)
    for _, cell in ipairs(tes3.getActiveCells()) do
        for ref in cell:iterateReferences({ tes3.objectType.npc, tes3.objectType.creature }) do
            if ref.id == id and ref.data and ref.data.mwcompanionsCollapsed then return ref end
        end
    end
    return tes3.getReference(id)
end

local function recover(e)
    local id = e.timer.data.id
    recoverTimers[id] = nil                    -- it has fired: nothing is pending until a retry or a re-arm adds one
    local ref = collapsedRef(id)
    if not ref or not (ref.data and ref.data.mwcompanionsCollapsed) then return end
    -- in a cell that isn't loaded: try again later; the player goes back for it, it is not warped (user, 2026-12-04)
    if not ref.mobile then
        scheduleRecover(id, 10)
        return
    end
    -- not in the middle of the fight that downed it (user, 2026-12-05: Jiub got up while the skeleton still fought)
    -- the companion himself may be what keeps the player "in combat" (t305u): that fight is ended first, and only a
    -- real enemy still on the player's list holds the recovery
    if tes3.mobilePlayer and tes3.mobilePlayer.inCombat then
        endFeud(ref.mobile, "found before getting up")
        if playerInRealFight() then
            scheduleRecover(id, 3)
            return
        end
    end
    local waiting, keep = ref.data.mwcompanionsCollapsedWaiting, ref.data.mwcompanionsCollapsedOrder
    ref.data.mwcompanionsCollapsed, ref.data.mwcompanionsCollapsedWaiting = nil, nil
    ref.data.mwcompanionsCollapsedOrder = nil
    event.trigger("mwcompanions:recovered", { reference = ref })
    local h = ref.mobile.health
    h.current = math.max(1, math.min(h.current, h.base * config.collapseHealth / 100))
    note(ref.mobile, waiting and "got up after collapsing (fatigue restored, still waiting)"
        or "got up after collapsing (fatigue restored, its follow or escort order given back)")
    ref.mobile.fatigue.currentRaw = ref.mobile.fatigue.base
    logInfo("[%s] %s got up after collapsing (health %.1f)", NAME, ref.id, h.current)
    if not waiting then giveOrderBack(ref, keep) end
end

-- the recovery timer is not always in the save (2026-12-01: Jiub's saves kept the collapsed mark but no timer, and
-- he stood where he fell for good), so a collapsed actor gets it again whenever it is loaded into the world
local function rearmRecovery(ref)
    if ref and ref.data and ref.data.mwcompanionsCollapsed then
        -- loaded back into the world still down (after a save load or a cell change): bars are told again
        event.trigger("mwcompanions:collapsed", { reference = ref })
        if not recoverPending(ref.id) then scheduleRecover(ref.id, 3) end
    end
end

local function onMobileActivated(e) rearmRecovery(e.reference) end

-- escorts can't die: a killing blow drains fatigue to zero, they stay down while the fight lasts, then get up.
-- Only escorts down right now are listed (bounded, cleared on recovery; a load drops it and fatigue regenerates).
-- Kept as safe handles: a downed escort's cell can unload mid-fight, and its old mobile must not be touched then.
local downed = {}   -- reference id -> safe handle of the reference
local downedTimer

local function anyHostile(mob)
    for _, a in ipairs(mob.hostileActors or {}) do
        if a and not a.isDead and a ~= tes3.mobilePlayer and not core.isPartySide(a) then return true end
    end
    return false
end

local function holdDowned()
    local left = false
    for id, handle in pairs(downed) do
        local ref = handle:valid() and handle:getObject()
        local mob = ref and ref.mobile
        if not mob or ref.disabled or mob.isDead then
            downed[id] = nil
        else
            endFeud(mob, "downed escort")
            if playerInRealFight() or anyHostile(mob) then
                mob.fatigue.currentRaw = 0
                left = true
            else
                downed[id] = nil
                mob.fatigue.currentRaw = mob.fatigue.base
            end
        end
    end
    if not left and downedTimer then
        downedTimer:cancel()
        downedTimer = nil
    end
end

local function knockDownEscort(mob, attacker)
    downed[mob.reference.id] = tes3.makeSafeObjectHandle(mob.reference)
    mob:stopCombat(true)
    if mob.health.current < 1 then mob.health.current = 1 end
    mob.fatigue.currentRaw = 0
    if attacker and attacker ~= tes3.mobilePlayer and attacker.actionData and attacker.actionData.target == mob then
        attacker.actionData.target = tes3.mobilePlayer
    end
    if not downedTimer then
        downedTimer = timer.start({ type = timer.simulate, duration = 0.5, iterations = -1, callback = holdDowned })
    end
end

local function soulTrapping(attacker, target)
    return attacker == tes3.mobilePlayer and not core.isCompanion(target)
        and tes3.isAffectedBy({ reference = target.reference, effect = tes3.effect.soultrap })
end

-- a hit on a protected actor is blocked outright: zeroing only a positive damage let spell damage through (Jiub,
-- 2026-12-04: ancestral ghosts' splash spells killed him while he was down)
local function stopHit(e)
    e.damage = 0
    e.block = true
end

-- only a hit that would kill. A magic hit used to collapse anyone under half health, whatever it did (Jiub,
-- 2026-12-04: saved at 23.7/48, the first tick of a lingering effect after a load knocked him out, and getting up at
-- 40% health put him under half again, so he never stayed up); stopHit blocks magic as well, so it isn't needed.
-- Magic damage can come signed either way, hence the abs.
local function lethal(mob, e)
    return e.damage ~= nil and e.damage ~= 0 and mob.health.current - math.abs(e.damage) <= 0
end

local function onDamage(e)
    if not config.enabled then return end
    local mob, attacker = e.mobile, e.attacker
    if mob and attacker and e.damage and e.damage ~= 0 then noteHit(mob, attacker) end
    if e.damage and e.damage ~= 0 then
        note(mob, string.format("damaged %.0f by %s (%s, health %.0f, follower kind %d)", e.damage, idOf(attacker),
            tostring(e.source), mob.health.current, core.followerKind(mob)))
    end
    -- friendly fire first: a lethal hit from the player or another follower is cancelled, not turned into a collapse
    if config.noFriendlyFire and attacker and not e.magicSourceInstance and e.damage > 0
        and core.areFriends(mob, attacker) and not soulTrapping(attacker, mob) then
        e.damage = 0
        mob.friendlyFireHitCount = 0
        if mob.actionData and mob.actionData.target == attacker then mob:stopCombat(true) end
        return
    end
    local data = mob.reference.data
    if config.escortProtection and mob ~= tes3.mobilePlayer then
        if downed[mob.reference.id] then
            stopHit(e)
            return
        end
        if lethal(mob, e) and core.isEscort(mob) then
            stopHit(e)
            knockDownEscort(mob, attacker)
            return
        end
    end
    if config.resilient and mob ~= tes3.mobilePlayer then
        if data.mwcompanionsCollapsed then
            stopHit(e)
            return
        end
        -- a companion told to wait is still the player's (user, 2026-12-04: Jiub died waiting in a tomb)
        if lethal(mob, e) and (core.isFollower(mob) or core.companionVar(mob.reference) == 1
                or core.isAttendMeCompanion(mob.reference)) then
            logInfo("[%s] %s collapsed instead of dying: hit %s by %s (%s), health %.1f", NAME, idOf(mob),
                tostring(e.damage), idOf(attacker), e.magicSourceInstance and "magic" or tostring(e.source),
                mob.health.current)
            stopHit(e)
            collapse(mob, attacker)
            return
        end
    end
end

local function onSpellResist(e)
    if not (config.enabled and config.noFriendlyFire) or not (e.caster and e.target) or e.caster == e.target then return end
    local effect = e.effect and e.effect.object
    if not (effect and effect.isHarmful) then return end
    local caster, target = e.caster.mobile, e.target.mobile
    if effect.id == tes3.effect.soultrap and caster == tes3.mobilePlayer then return end
    if core.areFriends(caster, target) then
        e.resistedPercent = 100
        target.friendlyFireHitCount = 0
    end
end

local function onCombatStarted(e)
    if not config.enabled then return end
    local actor, target = e.actor, e.target
    note(actor, "combat started against " .. idOf(target))
    -- a fight inside the player's side that got past combatStart (another mod's startCombat, a spell): ended next
    -- frame, and the others are not called to join it
    if config.noFriendlyFire and actor and target and core.areFriends(actor, target) then
        local ours = (actor == tes3.mobilePlayer) and target or actor
        local handle = tes3.makeSafeObjectHandle(ours.reference)
        timer.delayOneFrame(function()
            local ref = handle:valid() and handle:getObject()
            if ref and ref.mobile then endFeud(ref.mobile, "started anyway") end
        end)
        return
    end
    if config.escortSelfDefense and target ~= tes3.mobilePlayer and core.isEscort(actor)
        and not core.isSelfDefense(actor, target) then
        local handle = tes3.makeSafeObjectHandle(actor.reference)
        timer.delayOneFrame(function()
            local ref = handle:valid() and handle:getObject()
            if ref and ref.mobile and ref.mobile.inCombat then ref.mobile:stopCombat(true) end
        end)
        return
    end
    if not config.assist then return end
    local enemy = (target == tes3.mobilePlayer and actor) or (actor == tes3.mobilePlayer and target) or nil
    if not enemy or core.isPartySide(enemy) then return end
    for _, f in ipairs(followers()) do
        if f.kind == 2 and not f.mobile.inCombat and not core.isEscort(f.mobile) and not commandedElsewhere(f.mobile)
            and not backedOff(f.mobile, enemy) and mayEngage(f.mobile, enemy, true) then
            startChecked(f.mobile, enemy)
        end
    end
end

local function onInfoFilter(e)
    if not e.passes then return end
    local id = e.dialogue and e.dialogue.id
    if id ~= "Attack" and id ~= "Hello" and id ~= "Hit" then return end
    local ref = e.reference
    local mob = ref and ref.mobile
    if not mob then return end
    local now = os.clock()
    if id ~= "Hit" and now < muteUntil and core.isFollower(mob) then
        e.passes = false
        return
    end
    -- the Attack and Hit lines of a follower whose fight is being restarted with nothing in reach (see backedOff)
    if id ~= "Hello" and backOffOn() then
        local until_ = barkMute[mob]
        if until_ and now < until_ then e.passes = false end
    end
end

local function sneakingAtFollower(ref)
    if not (config.enabled and config.noSneakActivate) then return false end
    local me = tes3.mobilePlayer
    local mob = ref and ref.mobile
    return me ~= nil and me.isSneaking == true and mob ~= nil and core.isFollower(mob)
end

local function onActivate(e)
    if e.activator ~= tes3.player then return end
    if sneakingAtFollower(e.target) then return false end
end

-- More QuickLoot (herbert100) opens its pickpocket menu on whoever the crosshair rests on while sneaking. Activating
-- a follower then does nothing (above), so that menu is only a way to rob them by mistake. Its own events decide
-- which menu a target gets: "pick_container" (any handler may set block, checked before the menu is built) and
-- "reactivate_container" (the menu kept for a target looked at again). Ours run first and block both for a
-- follower. Without Quick Loot nobody triggers them; a payload without a reference is left alone.
local QL_PICK = "herbert:MQL.pick_container"
local QL_REACTIVATE = "herbert:MQL.reactivate_container"

local function onQuickLootPick(e)
    if type(e) ~= "table" or e.block then return end
    local ok, follower = pcall(sneakingAtFollower, e.ref)
    if ok and follower then e.block = true end
end

local function onQuickLootReactivate(e)
    if type(e) ~= "table" or e.block or type(e.container) ~= "table" then return end
    local ok, follower = pcall(function()
        local handle = e.container.handle
        return sneakingAtFollower(handle and handle:getObject())
    end)
    if ok and follower then e.block = true end
end

local function onCellChanged(e)
    if not config.enabled or not e.previousCell then return end
    if next(watched) then
        history[#history + 1] = string.format("%.1f player entered %s", os.clock(), tostring(e.cell and e.cell.id))
        if #history > HISTORY then table.remove(history, 1) end
    end
    markLeftWaiters()
    if config.muteOnCellChange then muteUntil = os.clock() + 3 end
    if config.warp or config.levitateWater then timer.delayOneFrame(sweep) end
    timer.delayOneFrame(refollowAll)
end

-- one MWSE.log line per switch that duplicates an original option still switched on
local function warnOverlaps()
    if not lfs.fileexists("Data Files\\MWSE\\mods\\abot\\Smart Companions\\main.lua") then return end
    local sc = mwse.loadConfig("abotSmart_Companions")
    local checks = {}
    if sc then
        local function n(k) return (tonumber(sc[k]) or 0) > 0 or sc[k] == true end
        checks = {
            { config.warp, n("autoWarp") or n("autoMoveCC"), "Smart Companions warp / automove" },
            { config.levitateWater, n("warpLevitate") or n("warpWaterWalk"), "Smart Companions warp levitate / water walk" },
            { config.followerTraits, n("fixAlarm") or n("fixWaterBreathing") or n("fixAcrobatics") or n("fixAthletics"),
                "Smart Companions follower fixes" },
            { config.noFriendlyFire, n("noFriendlyFireMagic") or n("noFriendlyFireDamage"), "Smart Companions friendly fire" },
            { config.resilient, n("followersResiliency"), "Smart Companions resilient followers" },
            { config.assist, n("autoAttack"), "Smart Companions auto attack" },
            { config.muteOnCellChange, n("muteCC"), "Smart Companions mute on cell change" },
            { config.noSneakActivate, n("skipActivatingFollowerWhileSneaking"), "Smart Companions skip activation while sneaking" },
        }
    end
    local conflicts = {}
    for _, c in ipairs(checks) do
        if c[1] and c[2] then conflicts[#conflicts + 1] = c[3] end
    end
    if #conflicts > 0 then
        logInfo("[%s] Warning: enabled switches overlap mwcompanions: %s. Turn one off.", NAME,
            table.concat(conflicts, ", "))
    end
end

event.register(tes3.event.initialized, function()
    attire.register()
    share.register()
    timer.register("mwcompanions:recover", recover)
    event.register(tes3.event.damage, onDamage)
    event.register(tes3.event.spellResist, onSpellResist)
    event.register(tes3.event.combatStarted, onCombatStarted)
    event.register(tes3.event.combatStart, onCombatStart, { priority = 10 })
    event.register(tes3.event.keyUp, onKeyUp, { priority = 1000 })
    event.register(tes3.event.mouseButtonDown, onMouseButtonDown, { priority = 1000 })
    event.register(tes3.event.infoFilter, onInfoFilter)
    event.register(tes3.event.activate, onActivate)
    event.register(QL_PICK, onQuickLootPick, { filter = tes3.objectType.npc, priority = 1000 })
    event.register(QL_PICK, onQuickLootPick, { filter = tes3.objectType.creature, priority = 1000 })
    event.register(QL_REACTIVATE, onQuickLootReactivate, { priority = 1000 })
    event.register(tes3.event.cellChanged, onCellChanged)
    event.register(tes3.event.mobileActivated, onMobileActivated)
    event.register(tes3.event.mobileDeactivated, onMobileDeactivated)
    event.register(tes3.event.combatStopped, function(e) note(e.actor, "combat stopped") end)
    event.register(tes3.event.infoResponse, function(e)       -- a dialogue result that runs on a watched companion
        local ref = e.reference
        if ref and ref.mobile and e.command and e.command ~= "" then
            note(ref.mobile, string.format("dialogue %s '%s': %s", tostring(e.info and e.info.id),
                tostring(e.dialogue and e.dialogue.id), (e.command:gsub("%s+", " ")):sub(1, 120)))
        end
    end)
    event.register(tes3.event.menuExit, function()
        timer.delayOneFrame(refollowAll)   -- after a dialogue
        if warpPending then
            warpPending = false
            warpNow()
        end
    end)
    core.rebuildPluginLists()
    readAttendMeHotkey()
    if config.enabled then warnOverlaps() end
end)
event.register(tes3.event.loaded, function()
    tick = nil   -- MWSE cancels all non-persistent timers before loaded
    recoverTimers = {}
    downedTimer = nil
    downed = {}
    muteUntil = 0
    ordering = false
    engage, barkMute, backOffLogs = setmetatable({}, WEAK), setmetatable({}, WEAK), 0
    lastLog, logCount, feudLogs = {}, 0, 0
    reported, rebuilt, forced, apart = {}, {}, {}, {}
    watched, history = {}, {}
    offTicks = {}   -- the sweep count toward waiting starts over in each save; the saved waiting flag is kept
    restartTick()
    for _, cell in ipairs(tes3.getActiveCells()) do      -- actors already in the world when the save loaded
        for ref in cell:iterateReferences({ tes3.objectType.npc, tes3.objectType.creature }) do rearmRecovery(ref) end
    end
    timer.delayOneFrame(refollowAll)
end)
event.register("mwcompanions:changed", function()
    core.rebuildPluginLists()            -- the excluded plugins may have changed in the Mod Config menu
    readAttendMeHotkey()
    restartTick()
end)
event.register("mwcompanions:warpNow", function() warpPending = true end)
event.register(tes3.event.modConfigReady, function() require("mwcompanions.mcm") end)
