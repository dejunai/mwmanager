
local logInfo = require("suitelog").info
-- Immersive Travel (rfuzzo) puts the player on a silt strider, boat or other
-- mount and takes away fighting and activating for the trip. Its own
-- combatStart block does not stop an actor that is already fighting, so a
-- cliff racer could still attack a player who cannot fight back. Here,
-- Immersive Travel's files are not edited. While a trip is in progress, any
-- actor near the player (on the mount) or hostile to the player gets Fight 0
-- and its combat stopped. Its own Fight comes back when the trip ends or it
-- is left behind. The player's companions and Immersive Travel's own crew and
-- passengers (ref.data.rfuzzo_invincible / rfuzzo_noscript) are left alone.
-- The original Fight is kept in ref.data, so a save or a cell unload mid-trip
-- still gets it back. By MW Conflict Tools Team.

local config = require("mwpluginpatches.config")
local travel = require("mwsaveguard.immersive_travel")
local events = require("mwsaveguard.events")

local this = {}
local active = false
local held = {} -- [reference] = true while this patch holds its Fight at 0

this.RANGE = 4096 -- half a cell around the player
this.LEAVE = 6144 -- a held actor farther than this is given its Fight back
this.TICK = 0.5
this.KEY = "mwpluginpatches_travelFight"

function this.activeNow()
    return config.enabled == true
        and config.immersiveTravelBubbleEnabled == true
        and config.isImmersiveTravelInstalled() == true
end

-- Immersive Travel registers its save block only during a trip; that handler closes over its isTraveling
function this.traveling()
    return travel.isImmersiveTraveling(travel._isTraveling == nil and events.handlers("save") or nil)
end

local function listed(list, mob)
    for _, m in ipairs(list or {}) do
        if m == mob then return true end
    end
    return false
end

function this.exempt(mob)
    local player = tes3.mobilePlayer
    if mob == nil or mob == player or mob.isDead then return true end
    local data = mob.reference and mob.reference.data
    if data and (data.rfuzzo_invincible or data.rfuzzo_noscript) then return true end
    return listed(player and player.friendlyActors, mob)
end

local function hold(mob)
    local ref = mob.reference
    if not held[ref] then
        if ref.data[this.KEY] == nil then ref.data[this.KEY] = mob.fight end
        held[ref] = true
    end
    if mob.fight ~= 0 then mob.fight = 0 end
    if mob.inCombat then pcall(mob.stopCombat, mob, true) end
end

-- with no mobile (cell unloaded) the key stays in ref.data and onMobileActivated gives it back
function this.release(ref)
    held[ref] = nil
    local data = ref.data
    local fight = data and data[this.KEY]
    local mob = ref.mobile
    if fight == nil or not mob then return end
    mob.fight = fight
    data[this.KEY] = nil
end

function this.tick()
    if not tes3.mobilePlayer then return end
    if not (this.activeNow() and this.traveling()) then
        for ref in pairs(held) do pcall(this.release, ref) end
        return
    end
    local near = {}
    local function take(mob)
        if not this.exempt(mob) then
            near[mob.reference] = true
            hold(mob)
        end
    end
    local ok, list = pcall(tes3.findActorsInProximity, { reference = tes3.player, range = this.RANGE })
    for _, mob in ipairs(ok and list or {}) do take(mob) end
    for _, mob in ipairs(tes3.mobilePlayer.hostileActors or {}) do take(mob) end
    -- right after a load the player or a held reference can lack a position for a moment
    local here = tes3.player and tes3.player.position
    for ref in pairs(held) do
        local there = here and ref.position
        if not near[ref] and (not ref.mobile or (there and here:distance(there) > this.LEAVE)) then
            pcall(this.release, ref)
        end
    end
end

function this.onMobileActivated(e)
    local ref = e.reference
    if ref and not held[ref] and ref.data and ref.data[this.KEY] ~= nil and not this.traveling() then
        this.release(ref)
    end
end

function this.onLoad()
    held = {}
end

function this.onLoaded()
    timer.start({ duration = this.TICK, iterations = -1, type = timer.simulate, callback = this.tick })
end

function this.heldCount()
    local n = 0
    for _ in pairs(held) do n = n + 1 end
    return n
end

function this.init()
    if active then return true end
    if not this.activeNow() then return false end
    local ev = tes3.event or {}
    event.register(ev.load or "load", this.onLoad)
    event.register(ev.loaded or "loaded", this.onLoaded)
    event.register(ev.mobileActivated or "mobileActivated", this.onMobileActivated)
    active = true
    logInfo("[mwpluginpatches] Immersive Travel: hostile actors near the mount are calmed for the trip. Immersive Travel's files are not edited.")
    return true
end

return this
