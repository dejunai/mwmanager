local logInfo = require("suitelog").info
-- Etheral Ghosts: a ghost turns solid when it is nearly dead, so its corpse stays inside the walls.
-- Etheral Ghosts makes every creature in its Ghosts list ethereal (movementCollision = false) when the creature's
-- mobile activates, so a ghost chases you through walls. A ghost killed in that state keeps falling or sinking
-- through the wall or floor it died in. A ghost in the list is therefore made solid (movementCollision = true)
-- once its health drops below a share of its base health (15% by default, set on the MCM slider; 0 means only
-- when it dies), stays solid when it dies (a ghost killed in one hit too), and is made ethereal again if it heals
-- back above the share. A ghost at higher health and out of combat is left exactly as Etheral Ghosts made it, so
-- it still passes through walls to reach you.
-- When it is checked, all on events: a hit or spell that damages a ghost (damaged), its death, its mobile
-- activating (cell re-entry or a load, at a low priority so it runs after Etheral Ghosts' own handler and the
-- mod cannot make a hurt or dead ghost ethereal again), and combat starting. Nothing runs every frame.
-- Inside a wall: a hurt ghost that is still alive may be in the middle of a wall when it drops below the share,
-- and turning collision on there would trap it in the geometry. Rays are cast from its middle along the six axes;
-- a ray whose first surface is the back of a triangle starts inside a mesh. If any does, the ghost stays ethereal
-- and is checked again once a second (the only timer, started only while such a ghost, or a solid one that could
-- still heal, exists, and stopped when none does) until it is in the open, then it turns solid. A ghost that is
-- already dead is made solid at once without that check: a corpse does not move out of a wall by itself, so
-- waiting would only let it sink.
-- Which ghosts: the ids in Etheral Ghosts' config (its own table, read live, so its MCM list is followed). If
-- Etheral Ghosts is switched off in its MCM, this does nothing. Etheral Ghosts' files are not edited.
-- Each ghost turned solid or ethereal is one line in mwsuite.log.
-- By MW Conflict Tools Team.

local config = require("mwpluginpatches.config")

local this = {}

this.PRIORITY = -1000       -- below Etheral Ghosts' mobileActivated handler, so ours runs after it
this.TICK_SECONDS = 1
this.PROBE = 64             -- how far a ray looks for a surface (game units)
this.DEFAULT_PERCENT = 15
this.MOD_CONFIG = "etheralghosts.config"   -- MWSE keeps modules in package.loaded by lower-case name
this.DEFAULT_IDS = { "ghost", "ancestor_guardian", "spectre", "welkspr", "und_ghst", "und_wrth" }

local registered = false
local solid = setmetatable({}, { __mode = "k" })    -- reference -> true: we made it solid
local watch = {}                                    -- reference -> safe handle: waiting for a clear spot, or solid and alive
local ticker = nil
local fallbackGhosts = nil

local function get(t, k)
    if t == nil then return nil end
    local ok, v = pcall(function() return t[k] end)
    if ok then return v end
    return nil
end

function this.activeNow()
    return config.enabled == true and config.etheralGhostsSolidEnabled == true
end

function this.percent()
    local p = config.etheralGhostsSolidPercent
    if type(p) ~= "number" then p = this.DEFAULT_PERCENT end
    if p < 0 then p = 0 elseif p > 100 then p = 100 end
    return p
end

-- the ghost ids of Etheral Ghosts, or nil when it is switched off in its own settings -----------------
local function defaultIds(id)
    for _, word in ipairs(this.DEFAULT_IDS) do
        if string.find(id, word, 1, true) then return true end
    end
    return false
end

local function ghostList()
    local mod = package.loaded[this.MOD_CONFIG]
    if type(mod) == "table" then
        if mod.modEnabled == false then return nil end
        if type(mod.ghosts) == "table" then return mod.ghosts end
    end
    -- its config module is not loaded yet: its saved file, or its default match
    if fallbackGhosts == nil then
        local saved = nil
        if mwse and type(mwse.loadConfig) == "function" then
            local ok, v = pcall(mwse.loadConfig, "etheralGhosts")
            if ok and type(v) == "table" then saved = v end
        end
        if saved and saved.modEnabled == false then
            fallbackGhosts = false
        elseif saved and type(saved.ghosts) == "table" then
            fallbackGhosts = saved.ghosts
        else
            fallbackGhosts = true
        end
    end
    if fallbackGhosts == false then return nil end
    return fallbackGhosts
end

function this.isGhost(ref)
    local base = get(ref, "baseObject")
    local id = get(base, "id")
    if type(id) ~= "string" then return false end
    id = id:lower()
    local list = ghostList()
    if list == nil then return false end
    if list == true then return defaultIds(id) end
    return list[id] == true
end

-- health ------------------------------------------------------------------------------------------
local function isDown(mobile)
    if get(mobile, "isDead") == true then return true end
    local current = get(get(mobile, "health"), "current")
    return type(current) == "number" and current <= 0
end

local function isHurt(mobile)
    local health = get(mobile, "health")
    local current, base = get(health, "current"), get(health, "base")
    if type(current) ~= "number" or type(base) ~= "number" or base <= 0 then return false end
    return current < base * this.percent() / 100
end

-- inside a wall ----------------------------------------------------------------------------------
local function fromBehind(origin, direction, ref)
    local ignore = { ref }
    local back = tes3.rayTest({ position = origin, direction = direction, maxDistance = this.PROBE,
        ignore = ignore, useBackTriangles = true })
    if not back then return false end
    local front = tes3.rayTest({ position = origin, direction = direction, maxDistance = this.PROBE,
        ignore = ignore })
    if not front then return true end
    return type(front.distance) == "number" and type(back.distance) == "number" and front.distance > back.distance + 1
end

-- true when the ghost's middle is inside a mesh: the first surface a ray meets is the back of a triangle
function this.isInsideGeometry(ref, mobile)
    local ok, inside = pcall(function()
        if not (tes3 and tes3.rayTest and tes3vector3) then return false end
        local position = ref.position
        local height = get(mobile, "height")
        if type(height) ~= "number" or height <= 0 then height = 64 end
        local origin = tes3vector3.new(position.x, position.y, position.z + height / 2)
        for _, d in ipairs({ { 1, 0, 0 }, { -1, 0, 0 }, { 0, 1, 0 }, { 0, -1, 0 }, { 0, 0, 1 }, { 0, 0, -1 } }) do
            if fromBehind(origin, tes3vector3.new(d[1], d[2], d[3]), ref) then return true end
        end
        return false
    end)
    return ok and inside == true
end

-- the one timer ------------------------------------------------------------------------------------
local function stopTicker()
    if ticker then
        pcall(function() ticker:cancel() end)
        ticker = nil
    end
end

local function name(ref)
    return tostring(get(get(ref, "baseObject"), "id") or get(ref, "id") or "ghost")
end

local function setCollision(mobile, value)
    return pcall(function() mobile.movementCollision = value end)
end

local function unwatch(ref)
    watch[ref] = nil
    if next(watch) == nil then stopTicker() end
end

local tick

local function startTicker()
    if ticker or type(timer) ~= "table" or type(timer.start) ~= "function" then return end
    ticker = timer.start({ type = timer.simulate, duration = this.TICK_SECONDS, iterations = -1,
        persist = false, callback = function() tick() end })
end

local function watchRef(ref)
    if watch[ref] == nil then
        local ok, handle = pcall(tes3.makeSafeObjectHandle, ref)
        if not (ok and handle) then return end
        watch[ref] = handle
    end
    startTicker()
end

-- decide a ghost's state; returns "solid", "waiting" or "ethereal" (nil: not ours to touch)
function this.evaluate(ref, mobile, killed)
    if ref == nil or mobile == nil or not this.activeNow() then return nil end
    if not this.isGhost(ref) then return nil end
    if killed or isDown(mobile) then
        unwatch(ref)
        if solid[ref] ~= true and setCollision(mobile, true) then
            solid[ref] = true
            logInfo("[mwpluginpatches] Etheral Ghosts: %s is dead and now solid.", name(ref))
        elseif solid[ref] == true then
            setCollision(mobile, true)
        end
        return "solid"
    end
    if isHurt(mobile) then
        if solid[ref] == true then              -- already out of the walls: no new probe
            setCollision(mobile, true)          -- the mod's own handler may have run again since
            watchRef(ref)                       -- it may heal
            return "solid"
        end
        if this.isInsideGeometry(ref, mobile) then
            watchRef(ref)
            return "waiting"
        end
        if setCollision(mobile, true) then
            solid[ref] = true
            logInfo("[mwpluginpatches] Etheral Ghosts: %s is below %d%% health and now solid.", name(ref), this.percent())
        end
        watchRef(ref)                           -- it may heal
        return "solid"
    end
    if solid[ref] == true or watch[ref] ~= nil then
        setCollision(mobile, false)
        if solid[ref] == true then
            logInfo("[mwpluginpatches] Etheral Ghosts: %s is above %d%% health and ethereal again.", name(ref), this.percent())
        end
        solid[ref] = nil
        unwatch(ref)
    end
    return "ethereal"
end

tick = function()
    for ref, handle in pairs(watch) do
        local ok, object = pcall(function()
            if handle and handle.valid and handle:valid() then return handle:getObject() end
            return nil
        end)
        local mobile = ok and object and get(object, "mobile")
        if not mobile or get(object, "deleted") == true then
            watch[ref] = nil                    -- unloaded or gone: its mobile activating checks it again
        else
            local done, state = pcall(this.evaluate, object, mobile)
            if not done then
                watch[ref] = nil
            elseif state == nil then            -- no longer ours (this patch or Etheral Ghosts off, off its list)
                if solid[ref] == true and not isDown(mobile) and this.isGhost(object) then
                    setCollision(mobile, false) -- still a ghost to Etheral Ghosts: ethereal again, as it made it
                end
                solid[ref] = nil
                watch[ref] = nil
            end
        end
    end
    if next(watch) == nil then stopTicker() end
end

-- events ---------------------------------------------------------------------------------------------
function this.onMobileActivated(e)
    this.evaluate(get(e, "reference"), get(e, "mobile"))
end

function this.onDamaged(e)
    this.evaluate(get(e, "reference"), get(e, "mobile"), get(e, "killingBlow") == true)
end

function this.onDeath(e)
    this.evaluate(get(e, "reference"), get(e, "mobile"), true)
end

function this.onCombatStarted(e)
    local actor = get(e, "actor")
    this.evaluate(get(actor, "reference"), actor)
end

function this.onLoad()
    solid = setmetatable({}, { __mode = "k" })
    watch = {}
    stopTicker()
end

function this.isRegistered()
    return registered
end

function this.isTimerRunning()
    return ticker ~= nil
end

function this.init()
    if registered then return true end
    if not config.enabled then return false end
    if type(config.isEtheralGhostsActive) == "function" and not config.isEtheralGhostsActive() then
        return false
    end
    if type(event) ~= "table" or type(event.register) ~= "function" then
        return false
    end
    event.register("mobileActivated", this.onMobileActivated, { priority = this.PRIORITY })
    event.register("damaged", this.onDamaged)
    event.register("death", this.onDeath)
    event.register("combatStarted", this.onCombatStarted)
    event.register("load", this.onLoad)
    registered = true
    return true
end

return this