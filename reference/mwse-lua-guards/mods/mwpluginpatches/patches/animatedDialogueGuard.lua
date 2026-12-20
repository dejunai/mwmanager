-- Animated Dialogue: its particle, storm and flicker passes keep the particle controllers and lights they found
-- when a dialogue starts, and update them on every render frame of the dialogue, the opening camera move included.
-- A particle node the engine takes out of the scene while the menu is open (Samarys Tomb Guard, 2026-12-06: his
-- greeting runs StartCombat Player, so the torch flame in his hand, a SuperSpray particle node, is detached) keeps
-- living in that cache with no parent, and its next update reads the missing parent's transform and crashes
-- (Morrowind.exe+0x2e80ac). While MenuDialog is open, a render handler that runs before Animated Dialogue's drops
-- each cached particle controller whose target is gone or has no parent, each particle entry whose reference or
-- scene node is no longer live, and each flicker light with no parent; the same pass runs once right after
-- Animated Dialogue's dialogueStarted. Only property reads, each inside pcall; nothing runs outside dialogue.
-- An error on one entry skips that entry only. If Animated Dialogue's tables are truly missing, one log line
-- naming what is missing, and nothing else.
-- Animated Dialogue's modules are found in package.loaded under the lowercased name MWSE's require stores them by
-- (core\initialize.lua convertModuleName); the exact-case key never exists.
-- On load (priority 1000, before the old cell is unloaded): one log line with the fill light's state and the
-- cache sizes; Animated Dialogue's own fill light still on a speaker is taken off through its controller
-- (removeLight: stopUpdating, then detach), and the flicker, particle and storm caches are emptied, so nothing
-- of the old cell is kept into the new game. Animated Dialogue's files are not edited. By MW Conflict Tools Team.
local config = require("mwpluginpatches.config")
local intercept = require("mwpluginpatches.intercept")   -- afterDispatch: unregister once the event is over
local logInfo = require("suitelog").info

local this = {}
this.RENDER_PRIORITY = 1000        -- Animated Dialogue's render handlers use the default (0)
this.STARTED_PRIORITY = -1000      -- after Animated Dialogue's own dialogueStarted handlers have filled their tables
this.LOAD_PRIORITY = 1000          -- before other load handlers, while the old cell is still loaded
this.LOG_CAP = 50
this.STARTED_EVENT = "tauer.animatedDialogue.dialogueStarted"
this.MODULES = {
    particles = "tauer.animated-dialogue.services.particles.particleController",
    storms = "tauer.animated-dialogue.services.weather.weatherStormController",
    flicker = "tauer.animated-dialogue.services.lights.lightFlickerController",
    fill = "tauer.animated-dialogue.services.lights.lightFillController",
}

local active, registered, failedLogged, entryErrorLogged = false, false, false, false
this.logged = 0
this.dropped = 0
this.cache = {}

local function log(fmt, ...) logInfo("[mwpluginpatches] Animated Dialogue guard: " .. fmt, ...) end

local function drop(what, name)
    this.dropped = this.dropped + 1
    if this.logged < this.LOG_CAP then
        this.logged = this.logged + 1
        log("dropped %s %s before Animated Dialogue updated it%s", what, tostring(name),
            this.logged == this.LOG_CAP and " (further drops are not logged)" or "")
    end
end

local function entryError(where, err)
    if not entryErrorLogged then
        entryErrorLogged = true
        log("skipped a %s entry it could not read: %s (further skips are not logged)", where, tostring(err))
    end
end

local function get(t, k)
    if t == nil then return nil end
    local ok, v = pcall(function() return t[k] end)
    if ok then return v end
    return nil
end

local function refName(ref)
    local ok, id = pcall(function() return ref.id end)
    return ok and id or "?"
end

-- the module table MWSE's require stored: lowercased key first, the exact key as given second
function this.module(key)
    local found = this.cache[key]
    if found then return found end
    local name = this.MODULES[key]
    local mod = package.loaded[(name:gsub("[/\\]", "."):lower())]
    if type(mod) ~= "table" then mod = package.loaded[name] end
    if type(mod) == "table" then
        this.cache[key] = mod
        return mod
    end
    return nil
end

-- a reference with a scene node, not deleted or disabled; nil when it can't be read
function this.liveSceneNode(ref)
    if ref == nil then return nil end
    local ok, node = pcall(function()
        if ref.deleted or ref.disabled then return nil end
        return ref.sceneNode
    end)
    if ok then return node end
    return nil
end

-- a controller whose target is still in the scene: the target and its parent are there
function this.controllerOk(controller)
    local target = get(controller, "target")
    if target == nil then return false end
    return get(target, "parent") ~= nil
end

-- drops the bad controllers from a list in place; returns how many are left
function this.pruneControllers(list, owner)
    if type(list) ~= "table" then return 0 end
    for i = #list, 1, -1 do
        if not this.controllerOk(list[i]) then
            local target = get(list[i], "target")
            drop("a particle controller", (target and get(target, "name") or "with no target") .. " on " .. owner)
            table.remove(list, i)
        end
    end
    return #list
end

-- nil when Animated Dialogue's tables are where expected, else what is missing
function this.missing()
    local particles, flicker, storms = this.module("particles"), this.module("flicker"), this.module("storms")
    if not (particles or flicker or storms) then
        return "none of its particle, storm or flicker modules is in package.loaded"
    end
    if particles and type(particles.entries) ~= "table" then return "particleController.entries is not a table" end
    if flicker and type(flicker.lights) ~= "table" then return "lightFlickerController.lights is not a table" end
    if storms and storms.stormControllers ~= nil and type(storms.stormControllers) ~= "table" then
        return "weatherStormController.stormControllers is not a table"
    end
    return nil
end

local function checkParticleEntry(entries, i)
    local entry = entries[i]
    local ref = get(entry, "reference")
    local node = this.liveSceneNode(ref)
    if node == nil then
        drop("a particle entry", refName(ref))
        table.remove(entries, i)
    elseif node == get(entry, "sceneNode") then
        -- a changed scene node is resolved again by Animated Dialogue from the live node
        if this.pruneControllers(get(entry, "controllers"), refName(ref)) == 0 then
            table.remove(entries, i)
        end
    end
end

local function checkFlickerEntry(lights, i)
    local entry = lights[i]
    local ref = get(entry, "reference")
    local light = get(entry, "light")
    if this.liveSceneNode(ref) == nil or light == nil or get(light, "parent") == nil then
        drop("a flicker light", refName(ref))
        table.remove(lights, i)
    end
end

-- nil when the pass ran, else what is missing; an error on one entry skips that entry only
function this.validate()
    local why = this.missing()
    if why then return why end
    local particles, flicker, storms = this.module("particles"), this.module("flicker"), this.module("storms")
    if particles then
        local entries = particles.entries
        for i = #entries, 1, -1 do
            local ok, err = pcall(checkParticleEntry, entries, i)
            if not ok then entryError("particle", err) end
        end
    end
    if storms and type(storms.stormControllers) == "table" then
        local ok, err = pcall(this.pruneControllers, storms.stormControllers, "the storm")
        if not ok then entryError("storm", err) end
    end
    if flicker then
        local lights = flicker.lights
        for i = #lights, 1, -1 do
            local ok, err = pcall(checkFlickerEntry, lights, i)
            if not ok then entryError("flicker", err) end
        end
    end
    return nil
end

local function failSafe(why)
    if not failedLogged then
        failedLogged = true
        log("Animated Dialogue's tables were not found (%s); this guard does nothing.", tostring(why))
    end
    this.stopRender()
    active = false
end

function this.onRender()
    if not active then return end
    local ok, why = pcall(this.validate)
    if not ok then
        -- not a missing table: log it once and keep guarding
        entryError("whole", why)
    elseif why then
        failSafe(why)
    end
end

function this.onDialogueStarted()
    this.onRender()
end

function this.stopRender()
    if registered then
        registered = false
        intercept.afterDispatch(function()        -- failSafe runs inside the render handler
            if registered then return end
            event.unregister(tes3.event.render, this.onRender, { priority = this.RENDER_PRIORITY })
        end)
    end
end

function this.onMenuDialogClosed()
    this.stopRender()
end

function this.onMenuDialog(e)
    if not active then return end
    if not registered then
        registered = true
        event.register(tes3.event.render, this.onRender, { priority = this.RENDER_PRIORITY })
    end
    if e and e.newlyCreated and e.element then
        e.element:registerAfter(tes3.uiEvent.destroy, this.onMenuDialogClosed)
    end
end

local function size(t) return type(t) == "table" and #t or -1 end

local function emptyCaches()
    local particles, flicker, storms = this.module("particles"), this.module("flicker"), this.module("storms")
    if particles and type(particles.entries) == "table" then particles.entries = {} end
    if flicker and type(flicker.lights) == "table" then flicker.lights = {} end
    if storms and type(storms.stormControllers) == "table" then storms.stormControllers = {} end
end

-- before the old cell is unloaded: report, take Animated Dialogue's fill light off its speaker, empty the caches
function this.cleanupForLoad()
    local particles, flicker, storms, fill =
        this.module("particles"), this.module("flicker"), this.module("storms"), this.module("fill")
    local light = fill and get(fill, "light")
    local parent = fill and get(fill, "parentNode")
    local attached = light ~= nil and parent ~= nil
    local action = "nothing to take off"
    if attached then
        local remove = get(fill, "removeLight") or get(fill, "detach")
        if type(remove) == "function" then
            local ok, err = pcall(remove)
            action = ok and "taken off through its controller" or ("could not be taken off: " .. tostring(err))
        else
            action = "left on: its controller has no removeLight or detach"
        end
    end
    log("on load: fill light %s (%s on %s), %s; flicker lights %d, particle entries %d, storm controllers %d emptied.",
        attached and "attached" or "not attached", tostring(light and get(light, "name")),
        tostring(parent and get(parent, "name")), action,
        size(flicker and flicker.lights), size(particles and particles.entries), size(storms and storms.stormControllers))
    emptyCaches()
end

function this.onLoad()
    this.stopRender()
    local ok, err = pcall(this.cleanupForLoad)
    if not ok then log("on load: cleanup stopped: %s", tostring(err)) end
end

function this.onLoaded()
    this.stopRender()
    pcall(emptyCaches)
end

function this.init()
    if active or not config.animatedDialogueGuardEnabled or not config.isAnimatedDialogueActive() then
        return false
    end
    active = true
    event.register(tes3.event.uiActivated, this.onMenuDialog, { filter = "MenuDialog" })
    event.register(tes3.event.load, this.onLoad, { priority = this.LOAD_PRIORITY })
    event.register(tes3.event.loaded, this.onLoaded)
    event.register(this.STARTED_EVENT, this.onDialogueStarted, { priority = this.STARTED_PRIORITY })
    log("particle controllers and flicker lights Animated Dialogue cached are checked each frame while MenuDialog is open; its fill light and caches are cleared on load.")
    return true
end

return this
