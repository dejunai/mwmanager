local logInfo = require("suitelog").info
-- When a Command Humanoid / Command Creature hold ends, the engine puts the actor back on the exact spot where the
-- command found it, in that cell. If a script gave the actor an AI package meanwhile, that return can come later:
-- once that package goes. Shipyards of Vvardenfell's Scroll of Lost Souls commands Lalaine for 240 s, her own line
-- has her follow the player to a tomb (AiFollowCell), and when the kidnapper there tells her to stay (AiWander)
-- she vanished and stood back home where the scroll caught her, most times.
-- Here, an actor a script took over while commanded is watched until the game is reloaded: a jump back to the
-- command's starting spot from another cell is undone, putting it back where it stood. A command no script touched
-- ends as in vanilla. By MW Conflict Tools Team.

local config = require("mwpluginpatches.config")

local this = {}
local watched = {}          -- reference -> { caster, start, startCell, cell, pos, ori, taken, ended }
local ticker

local function isCommand(id)
    return id == tes3.effect.commandHumanoid or id == tes3.effect.commandCreature
end

--- the package a script gave the actor, or nil while it still runs the command's own follow of the caster
function this.scriptPackage(mobile, caster)
    local planner = mobile and mobile.aiPlanner
    local pkg = planner and planner:getActivePackage()
    if not pkg then return nil end
    if pkg.type == tes3.aiPackage.follow and pkg.targetActor == (caster and caster.mobile) and not pkg.destinationCell then
        return nil
    end
    return pkg
end

local function atStart(ref, w)
    return ref.cell == w.startCell and ref.position:distance(w.start) < 2
end

function this.restore(ref, w)
    tes3.positionCell({ reference = ref, cell = w.cell, position = w.pos, orientation = w.ori })
    -- the return comes when the script's follow goes, so it is not given back: a wander set since (the
    -- kidnapper's "stay") is kept, otherwise it stands where it is. Its mobile is back a frame after the move.
    timer.delayOneFrame(function()
        local planner = ref.mobile and ref.mobile.aiPlanner
        local now = planner and planner:getActivePackage()
        if not (now and now.type == tes3.aiPackage.wander) then
            pcall(tes3.setAIWander, { reference = ref, range = 0, idles = { 0, 0, 0, 0, 0, 0, 0, 0 } })
        end
    end)
    logInfo("[mwpluginpatches] Command ended: %s was sent back to where it was commanded; kept in %s instead "
        .. "(a script had taken it over)", ref.id, w.cell.id)
end

function this.record()
    for ref, w in pairs(watched) do
        if w.taken and ref.cell ~= w.cell and atStart(ref, w) then    -- may be in a cell no longer loaded
            watched[ref] = nil
            pcall(this.restore, ref, w)
        elseif ref.disabled or not ref.mobile or ref.mobile.isDead then
            watched[ref] = nil
        else
            w.cell, w.pos, w.ori = ref.cell, ref.position:copy(), ref.orientation:copy()
            local p = this.scriptPackage(ref.mobile, w.caster)
            if p then w.taken = true end
            if w.ended and not w.taken then watched[ref] = nil end
        end
    end
    if next(watched) == nil and ticker then ticker:cancel() ticker = nil end
end

function this.onActivated(e)
    local ref = e.target
    if not (isCommand(e.effectId) and ref and ref.mobile) then return end
    if not watched[ref] then
        watched[ref] = { caster = e.caster, start = ref.position:copy(), startCell = ref.cell }
    end
    watched[ref].ended = false
    this.record()
    if not ticker then
        ticker = timer.start({ type = timer.simulate, duration = 0.25, iterations = -1, callback = this.record })
    end
end

function this.onDeactivated(e)
    if not (isCommand(e.effectId) and e.target and watched[e.target]) then return end
    watched[e.target].ended = true
    this.record()
end

-- asked for (2026-12-04): the Scroll of Lost Souls' command lasts 480 s instead of 240, so it is still holding
-- Lalaine when the kidnapper speaks; the object in memory is changed, the plugin is not
this.PAD = { ["shipyardmod kidnapspell"] = 480 }

function this.padScroll()
    for id, seconds in pairs(this.PAD) do
        local ench = tes3.getObject(id)
        for _, eff in ipairs(ench and ench.effects or {}) do
            if isCommand(eff.id) and eff.duration < seconds then
                eff.duration = seconds
                logInfo("[mwpluginpatches] %s: command lasts %d s", id, seconds)
            end
        end
    end
end

function this.init()
    if not (config.enabled and config.commandHandOffEnabled) then return false end
    this.padScroll()
    event.register(tes3.event.magicEffectActivated, this.onActivated)
    event.register(tes3.event.magicEffectDeactivated, this.onDeactivated)
    event.register(tes3.event.loaded, function() watched = {} ticker = nil end)
    return true
end

return this
