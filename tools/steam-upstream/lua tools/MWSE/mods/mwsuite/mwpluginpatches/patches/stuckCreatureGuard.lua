local logInfo = require("suitelog").info
-- Stuck creature safety net. A creature can drift into the ceiling at runtime (a Bitter and Blighted kwama
-- forager in Abaesen-Pulu Egg Mine did, and Jiub kept trying to kill it). Rays are cast up and down from a
-- creature's origin: it is flagged when a ceiling is within about 60 units above (less for a small creature:
-- 0.8 of its height) or no floor is within about 100 units below. The first flag moves it to the nearest path
-- grid point of its cell that passes the same two checks; the second flag disables it (never deletes it).
-- When it is checked: when a creature's mobile activates (its cell loads), when the player changes cell
-- (every creature of the loaded cells, a few a tick), and once a second while a creature is in combat
-- (only then; nothing runs every frame, and no timer runs when nobody fights).
-- Left alone: dead or disabled creatures, fliers (including a levitating one), swimmers and anything in water,
-- a creature falling or jumping, one on a follow or escort package (a companion), an essential creature (never
-- disabled), and a creature that was placed that way: if the spot its plugin gave it is flagged too, the
-- creature is left where it is (a ceiling dweller). A creature handled is not checked again for a few seconds
-- so it can settle. Each move or disable is one line in mwsuite.log. No mod's files are edited.
-- By MW Conflict Tools Team.

local config = require("mwpluginpatches.config")

local this = {}

this.CEILING = 60           -- a ceiling closer than this above the origin flags it
this.CEILING_OF_HEIGHT = 0.8 -- for a creature shorter than CEILING / this: 0.8 of its height
this.CEILING_MIN = 16
this.FLOOR = 100            -- no floor within this far below the origin flags it
this.LIFT = 16              -- the floor ray starts this far above the origin, so a creature standing on the floor hits it
this.SWEEP_SECONDS = 1
this.BATCH = 6              -- creatures checked a tick
this.TICK_SECONDS = 0.05
this.SETTLE_SECONDS = 3     -- no new check for a creature this long after it was moved
this.SCAN_AGAIN_SECONDS = 5 -- a cell change does not re-check a creature checked this recently
this.MAX_NODE_DISTANCE = 4096
this.NODE_TRIES = 8
this.DATA_KEY = "mwStuckFlags"

local registered = false
local queue, queued = {}, {}
local inCombat = {}                       -- mobile -> reference, creatures in combat now
local checkedAt = setmetatable({}, { __mode = "k" })
local settleUntil = setmetatable({}, { __mode = "k" })
local ignored = setmetatable({}, { __mode = "k" })   -- references left alone this session
local tickRunning, sweepRunning = false, false

local function get(t, k)
    if t == nil then return nil end
    local ok, v = pcall(function() return t[k] end)
    if ok then return v end
    return nil
end

local function now()
    return os.clock()
end

function this.activeNow()
    return config.enabled == true and config.stuckCreatureGuardEnabled == true
end

local function lower(s)
    if type(s) == "string" then return s:lower() end
    return nil
end

-- why a creature is not checked (nil: check it) ---------------------------------------------------
function this.skipReason(ref)
    if get(ref, "deleted") == true or get(ref, "disabled") == true then return "gone" end
    if ignored[ref] then return "ignored" end
    local mobile = get(ref, "mobile")
    if mobile == nil then return "no mobile" end
    local obj = get(ref, "object")
    if get(obj, "objectType") ~= nil and tes3 and tes3.objectType and get(obj, "objectType") ~= tes3.objectType.creature then
        return "not a creature"
    end
    if get(mobile, "isDead") == true then return "dead" end
    if get(obj, "flies") == true then return "flier" end
    if get(obj, "swims") == true and get(obj, "walks") ~= true then return "swimmer" end
    if get(mobile, "isFlying") == true then return "flying" end
    if get(mobile, "isSwimming") == true then return "in water" end
    if get(mobile, "isFalling") == true or get(mobile, "isJumping") == true then return "airborne" end
    local lev = get(mobile, "levitate")
    if type(lev) == "number" and lev > 0 then return "levitating" end
    local data = get(ref, "data")
    if type(data) == "table" and data.mwStuckIgnore then return "marked" end
    local until_ = settleUntil[ref]
    if until_ and now() < until_ then return "settling" end
    if tes3 and type(tes3.getCurrentAIPackageId) == "function" and tes3.aiPackage then
        local ok, id = pcall(tes3.getCurrentAIPackageId, { reference = ref })
        if ok and id ~= nil and (id == tes3.aiPackage.follow or id == tes3.aiPackage.escort) then
            return "companion"
        end
    end
    return nil
end

-- rays -----------------------------------------------------------------------------------------------
local function ray(ref, from, dir, maxDistance, root)
    local ok, hit = pcall(tes3.rayTest, {
        position = from, direction = dir, maxDistance = maxDistance, root = root, ignore = { ref },
    })
    if ok and hit and hit.distance then return hit.distance end
    return nil
end

local function floorRoots(cell)
    local game = tes3.game
    return { get(cell, "staticObjectsRoot"), get(game, "worldLandscapeRoot"), get(game, "worldObjectRoot") }
end

-- ceiling limit for this creature: CEILING, or less for a small one
function this.ceilingLimit(ref)
    local h = get(get(ref, "mobile"), "height")
    if type(h) == "number" and h > 0 and h * this.CEILING_OF_HEIGHT < this.CEILING then
        return math.max(this.CEILING_MIN, h * this.CEILING_OF_HEIGHT)
    end
    return this.CEILING
end

-- rays from pos (a vector) for this creature; returns { flagged, ceiling, floor }
function this.probe(ref, pos)
    local cell = get(ref, "cell")
    local ceilRoot = get(cell, "staticObjectsRoot")
    local limit = this.ceilingLimit(ref)
    local ceiling = ray(ref, tes3vector3.new(pos.x, pos.y, pos.z + 2), tes3vector3.new(0, 0, 1), limit, ceilRoot)
    local floor
    for _, root in ipairs(floorRoots(cell)) do
        floor = ray(ref, tes3vector3.new(pos.x, pos.y, pos.z + this.LIFT), tes3vector3.new(0, 0, -1),
            this.FLOOR + this.LIFT, root)
        if floor then break end
    end
    return { flagged = ceiling ~= nil or floor == nil, ceiling = ceiling, floor = floor }
end

-- the nearest path grid point of the creature's cell that passes the same checks: node, 0-based index
function this.findSpot(ref)
    local cell = get(ref, "cell")
    local grid = get(cell, "pathGrid")
    if grid == nil or get(grid, "isLoaded") == false then return nil end
    local nodes = get(grid, "nodes")
    if type(nodes) ~= "table" or #nodes == 0 then return nil end
    local p = ref.position
    local list = {}
    local limit2 = this.MAX_NODE_DISTANCE * this.MAX_NODE_DISTANCE
    for i, node in ipairs(nodes) do
        local np = get(node, "position")
        if np then
            local d = (np.x - p.x) ^ 2 + (np.y - p.y) ^ 2 + (np.z - p.z) ^ 2
            if d <= limit2 then list[#list + 1] = { node = node, index = i - 1, d = d } end
        end
    end
    table.sort(list, function(a, b) return a.d < b.d end)
    for i = 1, math.min(#list, this.NODE_TRIES) do
        if not this.probe(ref, list[i].node.position).flagged then return list[i].node, list[i].index end
    end
    return nil
end

local function cellName(ref)
    local cell = get(ref, "cell")
    return get(cell, "editorName") or get(cell, "name") or "?"
end

local function refId(ref)
    return get(ref, "id") or "?"
end

local function describe(r)
    local c = r.ceiling and string.format("ceiling %.0f above", r.ceiling) or "no ceiling hit"
    local f = r.floor and string.format("floor %.0f below", r.floor) or "no floor within reach"
    return c .. ", " .. f
end

local function readCount(ref)
    local data = get(ref, "data")
    local n = type(data) == "table" and data[this.DATA_KEY] or 0
    return type(n) == "number" and n or 0
end

local function writeCount(ref, n)
    local data = get(ref, "data")
    if type(data) == "table" then data[this.DATA_KEY] = n end
end

-- check one creature; returns "moved", "disabled", "left" or nil (fine or skipped)
function this.check(ref)
    if not this.activeNow() then return nil end
    if this.skipReason(ref) then return nil end
    checkedAt[ref] = now()
    local result = this.probe(ref, ref.position)
    if not result.flagged then
        -- free now: an old strike no longer counts, so one flag weeks later moves it again, never disables it
        if readCount(ref) > 0 then writeCount(ref, nil) end
        return nil
    end
    -- placed that way by its plugin: a ceiling dweller, left alone
    local start = get(ref, "startingPosition")
    local startCell = get(ref, "startingCell")
    if start and (startCell == nil or startCell == ref.cell) and this.probe(ref, start).flagged then
        ignored[ref] = true
        return nil
    end
    local n = readCount(ref) + 1
    if n >= 2 then
        if get(get(ref, "object"), "essential") == true or get(get(ref, "baseObject"), "essential") == true then
            ignored[ref] = true
            logInfo("[mwpluginpatches] Stuck creature %s in %s is flagged again (%s), but it is essential: left in place.",
                refId(ref), cellName(ref), describe(result))
            return "left"
        end
        -- a strike counts only once the disable went through (setEnabled returns false when refused)
        local okE, done = pcall(tes3.setEnabled, { reference = ref, enabled = false })
        local ok = okE and done ~= false
        if not okE then ok = pcall(function() ref:disable() end) end
        settleUntil[ref] = now() + this.SETTLE_SECONDS
        if not ok then
            logInfo("[mwpluginpatches] Stuck creature %s in %s flagged a second time (%s): disabling was refused, left.",
                refId(ref), cellName(ref), describe(result))
            return "left"
        end
        writeCount(ref, n)
        logInfo("[mwpluginpatches] Stuck creature %s in %s flagged a second time (%s): disabled.",
            refId(ref), cellName(ref), describe(result))
        return "disabled"
    end
    local node, index = this.findSpot(ref)
    if node == nil then
        writeCount(ref, n)    -- as before: no point to move to still counts, so a second flag disables
        settleUntil[ref] = now() + this.SETTLE_SECONDS
        logInfo("[mwpluginpatches] Stuck creature %s in %s flagged (%s): no free path grid point, left in place.",
            refId(ref), cellName(ref), describe(result))
        return "left"
    end
    local pos = node.position
    local okP, executed = pcall(tes3.positionCell, { reference = ref, cell = ref.cell, position = pos:copy(),
        orientation = ref.orientation })
    local ok = okP and executed ~= false
    settleUntil[ref] = now() + this.SETTLE_SECONDS
    if not ok then
        logInfo("[mwpluginpatches] Stuck creature %s in %s flagged (%s): the move was refused, left in place.",
            refId(ref), cellName(ref), describe(result))
        return "left"
    end
    -- a strike counts only after a completed move
    writeCount(ref, n)
    logInfo("[mwpluginpatches] Stuck creature %s in %s flagged (%s): moved to path grid point %d (%.0f, %.0f, %.0f).",
        refId(ref), cellName(ref), describe(result), index, pos.x, pos.y, pos.z)
    return "moved"
end

-- the work queue: a few creatures a tick -------------------------------------------------------------
local function tick()
    tickRunning = false
    if not this.activeNow() then queue, queued = {}, {}; return end
    for _ = 1, this.BATCH do
        local ref = table.remove(queue, 1)
        if ref == nil then break end
        queued[ref] = nil
        pcall(this.check, ref)
    end
    if #queue > 0 then
        tickRunning = true
        timer.start({ type = timer.simulate, duration = this.TICK_SECONDS, iterations = 1, callback = tick })
    end
end

function this.enqueue(ref)
    if ref == nil or queued[ref] then return end
    queued[ref] = true
    queue[#queue + 1] = ref
    if not tickRunning then
        tickRunning = true
        timer.start({ type = timer.simulate, duration = this.TICK_SECONDS, iterations = 1, callback = tick })
    end
end

-- events ---------------------------------------------------------------------------------------------
function this.onMobileActivated(e)
    if not this.activeNow() then return end
    local ref = e and e.reference
    local mobile = get(ref, "mobile")
    if mobile == nil or get(mobile, "actorType") ~= tes3.actorType.creature then return end
    this.enqueue(ref)
end

function this.onCellChanged()
    if not this.activeNow() then return end
    inCombat = {}
    local cells = type(tes3.getActiveCells) == "function" and tes3.getActiveCells() or {}
    local t = now()
    for _, cell in ipairs(cells) do
        for ref in cell:iterateReferences(tes3.objectType.creature) do
            local last = checkedAt[ref]
            if not (last and t - last < this.SCAN_AGAIN_SECONDS) then this.enqueue(ref) end
        end
    end
end

local function sweep()
    sweepRunning = false
    if not this.activeNow() then inCombat = {}; return end
    local count = 0
    for mobile, ref in pairs(inCombat) do
        if get(mobile, "isDead") == true or get(mobile, "inCombat") == false or get(ref, "mobile") ~= mobile then
            inCombat[mobile] = nil
        else
            pcall(this.check, ref)
            count = count + 1
        end
    end
    if count > 0 then this.startSweep() end
end

function this.startSweep()
    if sweepRunning then return end
    sweepRunning = true
    timer.start({ type = timer.simulate, duration = this.SWEEP_SECONDS, iterations = 1, callback = sweep })
end

function this.onCombatStarted(e)
    if not this.activeNow() then return end
    local mobile = e and e.actor
    if mobile == nil or get(mobile, "actorType") ~= tes3.actorType.creature then return end
    local ref = get(mobile, "reference")
    if ref == nil then return end
    inCombat[mobile] = ref
    this.startSweep()
end

function this.onCombatStopped(e)
    local mobile = e and e.actor
    if mobile then inCombat[mobile] = nil end
end

-- MWSE cancels every timer right before `loaded`, so a pending tick or sweep never runs: clear both flags
-- (or enqueue/startSweep would never start a timer again this session), then queue the active cells again.
function this.onLoaded()
    queue, queued, inCombat = {}, {}, {}
    tickRunning, sweepRunning = false, false
    ignored = setmetatable({}, { __mode = "k" })
    this.onCellChanged()
end

function this.isRegistered()
    return registered
end

function this.init()
    if registered then return this.activeNow() end
    if not config.enabled then return false end
    if type(event) ~= "table" or type(event.register) ~= "function" then return false end
    event.register(tes3.event.mobileActivated, this.onMobileActivated)
    event.register(tes3.event.cellChanged, this.onCellChanged)
    event.register(tes3.event.combatStarted, this.onCombatStarted)
    event.register(tes3.event.combatStopped, this.onCombatStopped)
    event.register(tes3.event.loaded, this.onLoaded)
    registered = true
    return this.activeNow()
end

return this
