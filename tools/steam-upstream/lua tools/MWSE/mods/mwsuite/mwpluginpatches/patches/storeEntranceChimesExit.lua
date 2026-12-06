
local logInfo = require("suitelog").info
-- Store Entrance Chimes (R-Zero) places a Door Chime activator in tradehouses and
-- taverns. Its script (R0_doorchime_scr) rings a random one of four sounds when the
-- player enters the cell near the chime, or activates the chime by hand: the engine
-- runs PlaySound3D on the chime itself, a placed object with a 3D model in the cell
-- the player stands in. The Alternative version no longer rings when leaving,
-- because the chime is no longer part of the door.
-- Here, Store Entrance Chimes' files are not edited. When the player leaves a
-- chimed cell through a door within 256 units of a chime, one of the same four
-- sounds is rung once, the way the chime rings it: the engine's own PlaySound3D,
-- run on a real placed object in the cell the player arrives in (the door they just
-- came out of, which has a 3D model), or on the player if no such door is found.
-- (A sound tied to the door marker, which has no model, was cut short.) A load,
-- recall, intervention, or fast travel does not set the door flag, so those
-- transitions stay quiet, and walking in still uses the original entry chime.
-- By MW Conflict Tools Team.

local config = require("mwpluginpatches.config")

local this = {}
local active = false
local pending = nil
local scheduledRing = nil
local skipCellChange = false

this.DISTANCE = 256
this.PENDING_SECONDS = 2
this.DOOR_RANGE = 1024
this.ACTIVATE_PRIORITY = -10
this.CHIME_IDS = {
    r0_furn_com_doorchime_01 = true,
    r0_furn_com_doorchime_02 = true,
    r0_furn_com_doorchime_03 = true,
}
this.SOUNDS = {
    "R0_snd_doorchime_01",
    "R0_snd_doorchime_02",
    "R0_snd_doorchime_03",
    "R0_snd_doorchime_04",
}

local function now()
    if tes3 and type(tes3.getSimulationTimestamp) == "function" then
        local ok, t = pcall(tes3.getSimulationTimestamp)
        if ok and type(t) == "number" then return t end
    end
    return os.clock()
end

local function get(t, k)
    if t == nil then return nil end
    local ok, v = pcall(function() return t[k] end)
    if ok then return v end
    return nil
end

function this.activeNow()
    return config.enabled == true
        and config.storeEntranceChimesExitEnabled == true
        and config.isStoreEntranceChimesActive() == true
end

local function isChimeId(id)
    if id == nil then return false end
    return this.CHIME_IDS[string.lower(tostring(id))] == true
end

local function distance(a, b)
    if a == nil or b == nil then return math.huge end
    if type(a.distance) == "function" then
        local ok, d = pcall(a.distance, a, b)
        if ok and type(d) == "number" then return d end
    end
    local ax, ay, az = get(a, "x") or 0, get(a, "y") or 0, get(a, "z") or 0
    local bx, by, bz = get(b, "x") or 0, get(b, "y") or 0, get(b, "z") or 0
    local dx, dy, dz = ax - bx, ay - by, az - bz
    return math.sqrt(dx * dx + dy * dy + dz * dz)
end

local function chimeNear(cell, position)
    if cell == nil or position == nil then return false end
    local iter = cell.iterateReferences
    if type(iter) ~= "function" then return false end
    local objectType = tes3 and tes3.objectType and tes3.objectType.activator
    local ok, gen = pcall(iter, cell, objectType)
    if not ok or gen == nil then return false end
    for ref in gen do
        local obj = get(ref, "object")
        if isChimeId(get(obj, "id")) and distance(position, get(ref, "position")) <= this.DISTANCE then
            return true
        end
    end
    return false
end

local function soundExists(id)
    if tes3 and type(tes3.getSound) == "function" then
        local ok, sound = pcall(tes3.getSound, id)
        if ok and sound ~= nil then return true end
    end
    if tes3 and type(tes3.getObject) == "function" then
        local ok, obj = pcall(tes3.getObject, id)
        if ok and obj ~= nil then return true end
    end
    return false
end

function this.pickSound()
    local names = {}
    for i = 1, #this.SOUNDS do
        if soundExists(this.SOUNDS[i]) then
            names[#names + 1] = this.SOUNDS[i]
        end
    end
    if #names == 0 then return nil end
    return names[math.random(1, #names)]
end

local function usable(ref)
    return ref ~= nil and get(ref, "disabled") ~= true and get(ref, "deleted") ~= true
end

-- The door the player just came out of, in the cell they arrived in: a placed object
-- with a 3D model, like the chime itself. Nearest to the player, within DOOR_RANGE.
local function arrivalDoor(cell, previousCell, position)
    if cell == nil or previousCell == nil or position == nil then return nil end
    local iter = cell.iterateReferences
    if type(iter) ~= "function" then return nil end
    local objectType = tes3 and tes3.objectType and tes3.objectType.door
    local ok, gen = pcall(iter, cell, objectType)
    if not ok or gen == nil then return nil end
    local best, bestDistance = nil, this.DOOR_RANGE
    for ref in gen do
        local back = get(get(ref, "destination"), "cell")
        if back ~= nil and back == previousCell and usable(ref) and get(ref, "sceneNode") ~= nil then
            local d = distance(position, get(ref, "position"))
            if d <= bestDistance then best, bestDistance = ref, d end
        end
    end
    return best
end

-- The chime's own call: PlaySound3D, run by the engine's script runner on the object.
local function playOn(ref, sound)
    if tes3 == nil then return false end
    if type(tes3.runLegacyScript) == "function" then
        local ok, ran = pcall(tes3.runLegacyScript, {
            command = string.format('PlaySound3D "%s"', sound),
            reference = ref,
        })
        if ok and ran == true then return true end
    end
    if type(tes3.playSound) ~= "function" then return false end
    return pcall(tes3.playSound, { sound = sound, reference = ref }) == true
end

local function ring(cell, previousCell)
    local sound = this.pickSound()
    local player = tes3 and tes3.player
    if sound == nil or player == nil then return false end
    local emitter = arrivalDoor(get(player, "cell") or cell, previousCell, get(player, "position"))
    local kind = "door"
    if emitter == nil then emitter, kind = player, "player" end
    local played = playOn(emitter, sound)
    logInfo("[mwpluginpatches] Store Entrance Chimes: exit ring %s on %s (%s)",
        sound, kind, played and "started" or "failed")
    return played
end

function this.onActivate(e)
    pending = nil
    if not this.activeNow() then return end
    if e == nil or e.block == true or e.claim == true then return end
    local activator = get(e, "activator")
    local player = tes3 and tes3.player
    if player == nil or activator ~= player then return end
    local target = get(e, "target")
    local obj = get(target, "object")
    local objectType = tes3 and tes3.objectType and tes3.objectType.door
    if obj == nil or get(obj, "objectType") ~= objectType then return end
    if get(target, "destination") == nil then return end
    local cell = get(player, "cell") or get(activator, "cell")
    local position = get(player, "position")
    if not chimeNear(cell, position) then return end
    pending = { time = now() }
end

function this.onLoaded()
    pending = nil
    scheduledRing = nil
    skipCellChange = true
end

function this.onCellChanged(e)
    scheduledRing = nil
    if skipCellChange then
        skipCellChange = false
        pending = nil
        return
    end
    local flag = pending
    pending = nil
    if not this.activeNow() then return end
    if flag == nil or e == nil or get(e, "previousCell") == nil then return end
    local age = now() - (flag.time or 0)
    if age < 0 or age > this.PENDING_SECONDS then return end
    -- The fade may hold game time, so wait in real time until the new cell is in.
    local arrived, previous = get(e, "cell"), get(e, "previousCell")
    local function go()
        if scheduledRing ~= go then return end
        scheduledRing = nil
        if not this.activeNow() then return end
        ring(arrived, previous)
    end
    scheduledRing = go
    timer.start({ type = timer.real, duration = 0.75, callback = go })
end

function this.init()
    if active then return true end
    if not this.activeNow() then return false end
    if type(event) ~= "table" or type(event.register) ~= "function" then return false end
    local ev = (tes3 and tes3.event) or {}
    event.register(ev.activate or "activate", this.onActivate, { priority = this.ACTIVATE_PRIORITY })
    event.register(ev.cellChanged or "cellChanged", this.onCellChanged)
    event.register(ev.loaded or "loaded", this.onLoaded)
    active = true
    logInfo("[mwpluginpatches] Store Entrance Chimes: leaving a chimed shop through a door rings the chime once. Store Entrance Chimes' files are not edited.")
    return true
end

return this
