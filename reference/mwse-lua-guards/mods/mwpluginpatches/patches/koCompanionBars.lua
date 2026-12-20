local logInfo = require("suitelog").info
-- Seph's Enemy Bars and HUD Companion Health Bar: a knocked-out companion's bar shows 1 health, not 10000.
-- mwcompanions leaves a companion it knocked out ("Followers collapse instead of dying") at 10000 health while its
-- fatigue is negative, so a splash or lingering spell that slips past the blocked hits cannot kill it. The bars
-- read that health as it is and drew "10000/48" (or a bar far past full). The 10000 stays: it is what keeps the
-- companion alive. Only what the bars show changes.
-- How: neither mod has a function to hook (their update code is local), so this looks at the bars after they are
-- written. mwcompanions fires mwcompanions:collapsed when it knocks a companion out (and again when one is loaded
-- back into the world still knocked out) and mwcompanions:recovered when it gets up. While at least one companion is
-- knocked out, an enterFrame handler and an activationTargetChanged handler at a low priority (they run after
-- Seph's real-time timer, which fires before the frame's events, and after its target event) look for a health bar
-- whose current and maximum equal a knocked-out companion's health and base health, and set that bar, and the
-- "(10000/48)" in Seph's name label, to 1. Both handlers are registered only while someone is down and removed when
-- the last one gets up or a game loads, so nothing runs otherwise. The bars it finds: Seph's Enemy Bars' fill bar
-- (SephsEnemyBars:HealthBarFill) and HUD Companion Health Bar's two health bars (CompanionHealthBars:<id>.bar and
-- .bar0). No third-party file is edited and mwcompanions' health, fatigue and timers are not touched.
-- By MW Conflict Tools Team.

local config = require("mwpluginpatches.config")
local intercept = require("mwpluginpatches.intercept")   -- afterDispatch: unregister once the event is over

local this = {}
local registered = false
local running = false

this.COLLAPSED = "mwcompanions:collapsed"
this.RECOVERED = "mwcompanions:recovered"
this.PRIORITY = -1000
this.SHOWN_HEALTH = 1

local ENEMY_MENU = "SephsEnemyBars:BarMenu"
local ENEMY_FILL = "SephsEnemyBars:HealthBarFill"
local ENEMY_LABEL = "SephsEnemyBars:HealthBarLabel"
local HUD_MENU = "CompanionHealthBars:Menu"
local HUD_BAR = "CompanionHealthBars:%s.bar"

-- reference id -> safe handle of the knocked-out companion's reference
local downed = {}
local ids = {}

local function get(t, k)
    if t == nil then return nil end
    local ok, v = pcall(function() return t[k] end)
    if ok then return v end
    return nil
end

local function uiId(name)
    local id = ids[name]
    if id == nil then
        id = tes3ui.registerID(name)
        ids[name] = id
    end
    return id
end

local function near(a, b)
    return type(a) == "number" and type(b) == "number" and math.abs(a - b) < 0.5
end

-- the live mobile of a still-knocked-out companion, or nil (and the entry is dropped) once it is not
local function resolve(handle)
    local ref = handle and handle.valid and handle:valid() and handle:getObject()
    local mob = ref and ref.mobile
    local data = ref and ref.data
    if not mob or mob.isDead or not (data and data.mwcompanionsCollapsed) then return nil end
    return mob, ref
end

local function liveMobile(id, handle)
    local ok, mob, ref = pcall(resolve, handle)
    if not (ok and mob) then
        downed[id] = nil                    -- a handle that raises is as good as gone
        return nil
    end
    return mob, ref
end

-- true when a bar showing `current` out of `max` is the health of a knocked-out companion
local function isDownedHealth(current, max)
    for id, handle in pairs(downed) do
        local mob = liveMobile(id, handle)
        local health = mob and mob.health
        if health and near(current, health.current) and near(max, health.base) then
            return health.current, health.base
        end
    end
    return nil
end

local function fixFill(fill)
    local widget = get(fill, "widget")
    if not widget then return false end
    local current, max = isDownedHealth(get(widget, "current"), get(widget, "max"))
    if not current then return false end
    widget.current = this.SHOWN_HEALTH
    return current, max
end

-- Seph's Enemy Bars: the bar of whoever you look at; its name label carries "(current/base)" when it shows values
local function fixEnemyBar()
    local menu = tes3ui.findHelpLayerMenu(uiId(ENEMY_MENU))
    if not (menu and menu.visible) then return end
    local fill = menu:findChild(uiId(ENEMY_FILL))
    if not fill then return end
    local current, max = fixFill(fill)
    if not current then return end
    local label = menu:findChild(uiId(ENEMY_LABEL))
    if label and type(label.text) == "string" then
        local shown = string.format("(%d/%d)", current, max)
        local from, to = label.text:find(shown, 1, true)
        if from then
            label.text = label.text:sub(1, from - 1) .. string.format("(%d/%d)", this.SHOWN_HEALTH, max)
                .. label.text:sub(to + 1)
        end
    end
    menu:updateLayout()
end

-- HUD Companion Health Bar: one bar (two in "separate" mode) per companion, named by the reference id
local function fixHudBars()
    local multi = tes3ui.findMenu("MenuMulti")
    local hud = multi and multi:findChild(uiId(HUD_MENU))
    if not hud then return end
    local changed = false
    for id, handle in pairs(downed) do
        if liveMobile(id, handle) then
            local name = string.format(HUD_BAR, id)
            local bar = hud:findChild(uiId(name))
            if bar and fixFill(bar) then changed = true end
            bar = hud:findChild(uiId(name .. "0"))
            if bar and fixFill(bar) then changed = true end
        end
    end
    if changed then hud:updateLayout() end
end

local stop

local function frame()
    for id, handle in pairs(downed) do liveMobile(id, handle) end      -- drops anyone no longer knocked out
    if next(downed) == nil then
        stop()
        return
    end
    if tes3ui.menuMode() then return end
    pcall(fixEnemyBar)
    pcall(fixHudBars)
end

-- Never raises and never returns a value: MWSE treats any non-nil return from an event callback as a claim, which
-- would hide the event from every lower-priority handler, and an error would repeat every frame while someone is down.
function this.onFrame()
    pcall(frame)
end

local function start()
    if running then return end
    running = true
    event.register("enterFrame", this.onFrame, { priority = this.PRIORITY })
    event.register("activationTargetChanged", this.onFrame, { priority = this.PRIORITY })
end

stop = function()
    if not running then return end
    running = false
    intercept.afterDispatch(function()            -- called from the enterFrame handler itself
        if running then return end                -- started again in the meantime: keep the handlers
        event.unregister("enterFrame", this.onFrame)
        event.unregister("activationTargetChanged", this.onFrame)
    end)
end

function this.activeNow()
    return config.enabled == true and config.koCompanionBarsEnabled == true
end

function this.onCollapsed(e)
    if not this.activeNow() then return end
    local ref = e and e.reference
    if not (ref and ref.id) then return end
    local ok, handle = pcall(tes3.makeSafeObjectHandle, ref)
    if not (ok and handle) then return end
    downed[ref.id] = handle
    start()
end

function this.onRecovered(e)
    local ref = e and e.reference
    if ref and ref.id then downed[ref.id] = nil end
    if next(downed) == nil then stop() end
end

-- a load drops every knocked-out entry; mwcompanions announces the ones still down as they load into the world
function this.onLoad()
    downed = {}
    stop()
end

function this.isRunning()
    return running
end

function this.isRegistered()
    return registered
end

function this.init()
    if registered then return this.activeNow() end
    if not config.enabled then return false end
    if type(config.isKoCompanionBarsActive) == "function" and not config.isKoCompanionBarsActive() then
        return false
    end
    if type(event) ~= "table" or type(event.register) ~= "function" then
        return false
    end
    event.register(this.COLLAPSED, this.onCollapsed)
    event.register(this.RECOVERED, this.onRecovered)
    event.register("load", this.onLoad)
    registered = true
    return this.activeNow()
end

return this