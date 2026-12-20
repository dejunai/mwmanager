
local logInfo = require("suitelog").info
-- Morrowind Comes Alive bar sitters (MCA.esm, script MCA_sitters), and other
-- Animated Morrowind eaters.
--
-- 1. Facing. Small QoL Improvements ("faceMe") sets e.target.facing toward the
--    player in its activate handler. A seated pose is rooted off the actor's
--    origin (MCA's bar-drinker pelvis is about 24 units behind it), so turning
--    swings the body off its stool, and the new facing is saved. The facing is
--    remembered at activate priority 10000 and put back at -10000, after any
--    default-priority handler, and once more when the menu closes. Activation
--    is not blocked, so pickpocketing and other activate handlers still run.
--    Covered: MCA sitters, and any NPC with its own animation file that stays
--    put (Wander distance 0, or no AI package).
--
-- 2. Seat height. Eaters (AM\AM_Eater.nif: MCA's, and Animated Morrowind -
--    Danae's Edits' own, such as Farys in Pelagiad's Halfway Tavern) stand at
--    floor height, a few units from a stool or bench, for the original Animated
--    Morrowind eater pose, which lifts the pelvis about 53 units above the origin
--    and has Idle2-Idle4. Danae's Edits and Repopulated Morrowind also ship a
--    different AM\xAM_Eater.kf under the same name: only Idle and Idle2, with the
--    pelvis about 11 units above the origin (the origin is the seat). When that
--    version wins, those eaters sit on the floor with the stool through them.
--    Which version is deployed is read once from the file itself (its text keys:
--    Idle3/Idle4 present or not), not from the actor's animation layers, which
--    also carry the base animation's idles and so cannot tell them apart. Known
--    files: 22183 bytes, SHA-256 0AEF29909FB1FD97... (MCA, Resources - Animated
--    Morrowind) and 28571 bytes, 8687DB8266C3D68E... (Danae's Edits, Repopulated).
--    With the seat-rooted version, an eater is moved up onto the seat top of the
--    nearest stool or bench within SEAT_RADIUS (unless it is already level with
--    it), and its Wander idles are set to Idle2 only, the one seated idle that
--    animation has. Repopulated's own eaters (script GVRM_Night_NPC_Delete_Eat)
--    are built for that file and are left alone. With MCA's version deployed, or
--    a file that cannot be read (in a BSA), nothing is changed.
--
-- 3. Drinkers. MCA's bar drinkers (MCA\MCA_AM_SitBar.nif) have only Idle8 and
--    Idle9 in xMCA_AM_SitBar.kf and no Idle, so between two drinks the game
--    plays the standard standing Idle and they stand up through their stool.
--    MWSE cannot rename animation groups, and a Wander package always returns
--    to Idle between its idles, so once each time a drinker is loaded it is
--    given tes3.playAnimation{ group = Idle8, loopCount = -1 }: the seated drink
--    loops as its resting pose. That pauses its AI, as a seated pose should;
--    combatStarted hands control back (group = 0). Skipped when the deployed
--    file has its own Idle.
--
-- 4. Lost seats. A sitter (eater or MCA drinker) with no seat where it was
--    placed, because a layout mod (or Cell Fixes' rebuilt interior, or
--    mwstranded) moved the stools, sits in mid-air. It is moved onto the
--    nearest free seat (stool, chair, bench or seat by id or model) within
--    LATCH_RADIUS on its floor, facing the way the seat does, one sitter per
--    seat (a seat with a sitter at it, or claimed this session, is taken). If
--    none is free it is left where it is and logged. Done here, in the game,
--    not offline: MCA's sitters come from levelled lists, the seat offset
--    depends on which .kf is deployed, and which seats are taken depends on
--    who else is in the cell, none of which is known before the game runs.
--
-- 5. Any seated NPC. An NPC with its own animation file (Animated Morrowind's
--    hand-placed sitters, which have names and no MCA script) whose live pose is
--    sitting on a chair (pelvis 20-65 units above its origin and a knee level
--    with it, so not standing, kneeling or sitting on the floor) and with no
--    seat under its pelvis is moved onto the nearest free seat as in 4., so its
--    pelvis lands over the seat. The pose is read from its own bones a second
--    after it is loaded, so the animation is playing. Switched separately
--    (posedSittersEnabled) and works without MCA.
--
-- Not done (out of scope): lowering eaters placed for the seat-rooted file
-- when MCA's version wins.
--
-- Runs once per actor, one frame after mobileActivated, and on loaded for
-- actors already in the active cells. Nothing runs per frame. The two .kf
-- files are read (never written) once per session. No mod's files are edited.
-- By MW Conflict Tools Team.

local config = require("mwpluginpatches.config")

local this = {}

this.SITTER_SCRIPT = "mca_sitters"
this.EATER_MESH = "am\\am_eater.nif"
this.DRINKER_MESH = "mca\\mca_am_sitbar.nif"
this.EATER_KF = "Meshes\\AM\\xAM_Eater.kf"
this.DRINKER_KF = "Meshes\\MCA\\xMCA_AM_SitBar.kf"
-- eaters built for the seat-rooted file: Repopulated Morrowind's own
this.SKIP_EATER_SCRIPTS = { ["gvrm_night_npc_delete_eat"] = true }
this.KNOWN_EATER_SIZES = {
    [22183] = "Morrowind Comes Alive / Resources - Animated Morrowind",
    [28571] = "Animated Morrowind - Danae's Edits / Repopulated Morrowind",
}
this.SEAT_WORDS = { "stool", "bench", "chair", "seat" }
this.SEAT_RADIUS = 16      -- MCA eaters stand 2-15 units from their seat; drinkers about 19
this.SEAT_MIN_RISE = 8     -- a seat top less than this above the origin: already seated
this.SEAT_MAX_RISE = 70    -- a seat top higher than this above the origin is not a seat for it
this.DRINKER_SEAT_RADIUS = 32   -- drinkers stand about 19-24 units in front of their stool
this.LATCH_RADIUS = 192    -- how far a sitter with no seat looks for a free one
this.LATCH_MAX_STEP = 64   -- a seat's floor this far above or below the sitter is on another floor
-- where the sitter's origin goes, in front of the seat along its facing, so the pose lands on it
this.DRINKER_OFFSET = 24   -- MCA's bar-drinker pelvis is about 24 units behind its origin
-- shortcut: 8 is the middle of the measured 2-15; measure the pose if latched floor eaters sit off their stool
this.FLOOR_EATER_OFFSET = 8
this.POSE_DELAY = 1        -- seconds after load before the pose is read
this.POSE_MIN, this.POSE_MAX = 20, 65   -- chair-seated pelvis height above the origin
this.KNEE_LEVEL = 15       -- a knee this close to the pelvis height: thighs level, as on a chair
this.UNDER_RADIUS = 24     -- a seat whose centre is this close to the pelvis is under it
this.SEATED_RADIUS = 24    -- a seat this close to the origin, its base at the origin's height, is the one it sits on
this.SEAT_BASE_TOL = 32    -- how far the seat's base may be from the origin's height (a chair's model reaches far above its seat)
this.PRIORITY_SAVE = 10000
this.PRIORITY_RESTORE = -10000

this.savedFacing = setmetatable({}, { __mode = "k" })
this.seatDone = setmetatable({}, { __mode = "k" })
this.drinkerDone = setmetatable({}, { __mode = "k" })
this.posedDrinkers = setmetatable({}, { __mode = "k" })
this.claimed = setmetatable({}, { __mode = "k" })   -- seat -> sitter latched onto it
this.chairSitters = setmetatable({}, { __mode = "k" })   -- NPCs seen in a chair pose
this.poseDone = setmetatable({}, { __mode = "k" })
this.kfCache = {}
this.logged = {}

local function logOnce(key, fmt, ...)
    if this.logged[key] then return end
    this.logged[key] = true
    logInfo("[mwpluginpatches] " .. fmt, ...)
end

local function lower(s)
    if type(s) ~= "string" then return "" end
    return string.lower(s)
end

local function facingOn()
    return config.enabled == true and config.mcaSitterFacingEnabled == true
end

local function seatOn()
    return config.enabled == true and config.mcaSitterSeatEnabled == true
end

local function posedOn()
    return config.enabled == true and config.posedSittersEnabled == true
end

local function isNpc(ref)
    local obj = ref and ref.object
    return obj ~= nil and tes3.objectType ~= nil and obj.objectType == tes3.objectType.npc
end

local function baseOf(ref)
    if not ref then return nil end
    local ok, base = pcall(function() return ref.baseObject end)
    if ok and base then return base end
    return ref.object
end

function this.isMcaSitter(ref)
    if not isNpc(ref) then return false end
    local base = baseOf(ref)
    local script = base and base.script
    if not script then
        script = ref.object and ref.object.script
    end
    return script ~= nil and lower(script.id) == this.SITTER_SCRIPT
end

local function meshOf(ref)
    local base = baseOf(ref)
    local mesh = base and base.mesh
    if (mesh == nil or mesh == "") and ref and ref.object then mesh = ref.object.mesh end
    return lower(mesh):gsub("/", "\\")
end

local function scriptId(ref)
    local base = baseOf(ref)
    local script = base and base.script
    if not script and ref and ref.object then script = ref.object.script end
    return script and lower(script.id) or ""
end

-- Any eater (MCA's, Danae's Edits', other Animated Morrowind ones), except the
-- ones built for the seat-rooted file.
function this.isEater(ref)
    if not isNpc(ref) or meshOf(ref) ~= this.EATER_MESH then return false end
    return not this.SKIP_EATER_SCRIPTS[scriptId(ref)]
end

function this.isMcaDrinker(ref)
    return this.isMcaSitter(ref) and meshOf(ref) == this.DRINKER_MESH
end

local function activePackage(mobile)
    local planner = mobile and mobile.aiPlanner
    if not planner or type(planner.getActivePackage) ~= "function" then return nil end
    local ok, pkg = pcall(planner.getActivePackage, planner)
    if ok then return pkg end
    return nil
end

-- An NPC held in place by its own pose: MCA sitter, or own animation file and
-- Wander distance 0 (or no AI package).
function this.isPosed(ref)
    if not isNpc(ref) then return false end
    if this.isMcaSitter(ref) then return true end
    if meshOf(ref) == "" then return false end
    local mobile = ref.mobile
    if not mobile then return false end
    local pkg = activePackage(mobile)
    if pkg == nil then return true end
    local wander = tes3.aiPackage and tes3.aiPackage.wander
    return wander ~= nil and pkg.type == wander and (tonumber(pkg.distance) or 0) == 0
end

local function aliveTarget(e)
    if not e or e.activator ~= tes3.player then return nil end
    local ref = e.target
    if not ref or not ref.mobile or ref.mobile.isDead then return nil end
    return ref
end

function this.onActivateSave(e)
    if not facingOn() then return end
    local ref = aliveTarget(e)
    if ref and this.isPosed(ref) and type(ref.facing) == "number" then
        -- Track only the NPC just activated, so a later menu close cannot undo an
        -- unrelated turn of someone clicked earlier.
        for old in pairs(this.savedFacing) do this.savedFacing[old] = nil end
        this.savedFacing[ref] = ref.facing
    end
end

local function restore(ref, why)
    local f = this.savedFacing[ref]
    if f == nil then return false end
    if ref.facing ~= f then
        ref.facing = f
        logOnce("facing", "MCA sitters: put a seated NPC's facing back after it was turned (%s); "
            .. "further restores are not logged.", why)
        return true
    end
    return false
end

function this.onActivateRestore(e)
    if not facingOn() or not e then return end
    local ref = e.target
    if ref and this.savedFacing[ref] ~= nil then
        pcall(restore, ref, "activate")
    end
end

-- A dialogue window can turn the speaker too; check once when the menu closes.
function this.onMenuExit()
    for ref in pairs(this.savedFacing) do
        pcall(restore, ref, "menu closed")
        this.savedFacing[ref] = nil
    end
end

-- A Data Files file's bytes, read once, or nil and why ("bsa", "missing").
function this.readDataFile(rel)
    if type(tes3.getFileSource) ~= "function" then return nil, "missing" end
    local ok, src, path = pcall(tes3.getFileSource, rel)
    if not ok or src == nil then return nil, "missing" end
    if src ~= "file" then return nil, tostring(src) end
    local tried = {}
    for _, p in ipairs({ path, "Data Files\\" .. rel }) do
        if type(p) == "string" and p ~= "" and not tried[p] then
            tried[p] = true
            local fh = io.open(p, "rb")
            if fh then
                local data = fh:read("*a")
                fh:close()
                if type(data) == "string" then return data end
            end
        end
    end
    return nil, "unreadable"
end

-- The animation groups a .kf defines, from its text keys ("Idle3: Start").
function this.kfGroups(data)
    local groups = {}
    if type(data) ~= "string" then return groups end
    for name in string.lower(data):gmatch("(idle%d?): start") do groups[name] = true end
    return groups
end

local function groupList(groups)
    local list = {}
    for name in pairs(groups) do list[#list + 1] = name end
    table.sort(list)
    return #list > 0 and table.concat(list, ", ") or "none"
end

-- "floor" (MCA / original Animated Morrowind: the pose lifts the body onto the
-- seat), "seat" (Danae's Edits / Repopulated: rooted at the seat) or "unknown".
function this.eaterKind()
    local hit = this.kfCache.eater
    if hit then return hit end
    local data, why = this.readDataFile(this.EATER_KF)
    local kind, detail
    if not data then
        kind, detail = "unknown", why
    else
        local g = this.kfGroups(data)
        local known = this.KNOWN_EATER_SIZES[#data]
        detail = string.format("%d bytes%s, idles: %s", #data, known and (", " .. known) or "", groupList(g))
        if g.idle3 or g.idle4 then
            kind = "floor"
        elseif g.idle2 then
            kind = "seat"
        else
            kind = "unknown"
        end
    end
    this.kfCache.eater = kind
    local action = (kind == "seat") and "eaters are lifted onto their seat"
        or (kind == "floor") and "MCA's own eater animation is deployed; eaters are left as they are"
        or "not recognised; eaters are left as they are"
    logInfo("[mwpluginpatches] MCA sitters: %s is %s (%s); %s.", this.EATER_KF, kind, tostring(detail), action)
    return kind
end

-- "noRest" (Idle8 but no Idle: drinkers stand between drinks), "rest" or "unknown".
function this.drinkerKind()
    local hit = this.kfCache.drinker
    if hit then return hit end
    local data, why = this.readDataFile(this.DRINKER_KF)
    local kind, detail
    if not data then
        kind, detail = "unknown", why
    else
        local g = this.kfGroups(data)
        detail = string.format("%d bytes, idles: %s", #data, groupList(g))
        if g.idle then
            kind = "rest"
        elseif g.idle8 then
            kind = "noRest"
        else
            kind = "unknown"
        end
    end
    this.kfCache.drinker = kind
    logInfo("[mwpluginpatches] MCA sitters: %s is %s (%s); %s.", this.DRINKER_KF, kind, tostring(detail),
        kind == "noRest" and "drinkers keep their seated drink as their resting pose" or "drinkers are left as they are")
    return kind
end

local function isSeatId(id)
    id = lower(id)
    for _, word in ipairs(this.SEAT_WORDS) do
        if string.find(id, word, 1, true) then return true end
    end
    return false
end

local function isSeat(seat)
    local obj = seat.object
    return obj ~= nil and (isSeatId(obj.id) or isSeatId(obj.mesh))
end

-- The seat's top and floor z (floor: its origin when the model gives no lower bound).
local function seatBox(seat)
    local obj = seat.object
    local box = obj and obj.boundingBox
    if (not box or not box.max) and seat.sceneNode and type(seat.sceneNode.createBoundingBox) == "function" then
        local ok, b = pcall(seat.sceneNode.createBoundingBox, seat.sceneNode, 1)
        if ok then box = b end
    end
    if not box or not box.max or type(box.max.z) ~= "number" then return nil end
    local scale = tonumber(seat.scale) or 1
    local low = box.min and type(box.min.z) == "number" and box.min.z or 0
    return seat.position.z + box.max.z * scale, seat.position.z + low * scale
end

local function seatTop(seat)
    return (seatBox(seat))
end

-- Nearest stool, bench or chair within radius (default SEAT_RADIUS) whose top is
-- at most SEAT_MAX_RISE above the origin. Returns the reference and its top z.
function this.findSeat(ref, radius)
    radius = radius or this.SEAT_RADIUS
    local cell, pos = ref.cell, ref.position
    if not cell or not pos or type(cell.iterateReferences) ~= "function" then return nil end
    local types = { tes3.objectType.static, tes3.objectType.activator }
    local best, bestTop, bestD
    local ok = pcall(function()
        for seat in cell:iterateReferences(types) do
            if seat ~= ref and not seat.disabled and not seat.deleted and seat.position and isSeat(seat) then
                local dx, dy = seat.position.x - pos.x, seat.position.y - pos.y
                local d = math.sqrt(dx * dx + dy * dy)
                if d <= radius and (bestD == nil or d < bestD) then
                    local top = seatTop(seat)
                    local rise = top and (top - pos.z)
                    -- a seat already level with the origin (actor seated on reload) still counts
                    if rise and rise >= -5 and rise <= this.SEAT_MAX_RISE then
                        best, bestTop, bestD = seat, top, d
                    end
                end
            end
        end
    end)
    if not ok then return nil end
    return best, bestTop
end

local function idleOnlyIdle2(ref, mobile)
    if type(tes3.setAIWander) ~= "function" then return false end
    local pkg = activePackage(mobile)
    local duration = (pkg and tonumber(pkg.duration)) or 5
    local ok = pcall(tes3.setAIWander, {
        reference = ref,
        range = 0,
        duration = duration,
        idles = { 100, 0, 0, 0, 0, 0, 0, 0 },
    })
    return ok
end

local function isSitter(ref)
    return this.chairSitters[ref] == true or this.isEater(ref) or this.isMcaSitter(ref)
end

-- A seat is taken when a sitter latched onto it, or another sitter is at it.
local function seatTaken(seat, ref, cell)
    local by = this.claimed[seat]
    if by and by ~= ref and not by.deleted and by.cell == cell then return true end
    local r2 = this.DRINKER_SEAT_RADIUS * this.DRINKER_SEAT_RADIUS
    for other in cell:iterateReferences(tes3.objectType.npc) do
        if other ~= ref and not other.disabled and not other.deleted and other.position and isSitter(other) then
            local dx, dy = other.position.x - seat.position.x, other.position.y - seat.position.y
            if dx * dx + dy * dy <= r2 then return true end
        end
    end
    return false
end

-- A sitter with no seat where it stands: onto the nearest free seat on its floor within LATCH_RADIUS,
-- origin `offset` units in front of it along the seat's facing, at the seat's top (onTop) or floor.
function this.latch(ref, offset, onTop, keepFacing)
    local cell, pos = ref.cell, ref.position
    if not cell or not pos or type(cell.iterateReferences) ~= "function" then return "no seat" end
    local best, bestD, bestZ
    local ok = pcall(function()
        for seat in cell:iterateReferences({ tes3.objectType.static, tes3.objectType.activator }) do
            if not seat.disabled and not seat.deleted and seat.position and isSeat(seat) then
                local dx, dy = seat.position.x - pos.x, seat.position.y - pos.y
                local d = math.sqrt(dx * dx + dy * dy)
                local top, floor = seatBox(seat)
                if top and d <= this.LATCH_RADIUS and (bestD == nil or d < bestD)
                    and math.abs(floor - pos.z) <= this.LATCH_MAX_STEP and not seatTaken(seat, ref, cell) then
                    best, bestD, bestZ = seat, d, onTop and top or floor
                end
            end
        end
    end)
    if not ok or not best then
        logInfo("[mwpluginpatches] Sitters: %s has no seat where it was placed and no free one within %d "
            .. "units; left where it is.", tostring(ref.id), this.LATCH_RADIUS)
        return "no seat"
    end
    local f = (best.orientation and tonumber(best.orientation.z)) or 0
    if keepFacing then f = tonumber(ref.facing) or f end          -- the pose is placed along its own facing
    local x, y = best.position.x + offset * math.sin(f), best.position.y + offset * math.cos(f)
    local from = string.format("%.0f,%.0f,%.0f", pos.x, pos.y, pos.z)
    ref.position = tes3vector3.new(x, y, bestZ)
    if not keepFacing then ref.facing = f end
    this.claimed[best] = ref
    logInfo("[mwpluginpatches] Sitters: %s had no seat where it was placed (%s); moved onto %s %.0f units "
        .. "away, %s.", tostring(ref.id), from, tostring(best.id), bestD,
        keepFacing and "keeping its own facing" or "facing its way")
    return "latched"
end

-- Returns a short status string (used by tests and the log).
function this.fixSeat(ref)
    if not seatOn() then return "off" end
    if not ref or ref.deleted or ref.disabled or not ref.mobile then return "invalid" end
    if this.seatDone[ref] then return "done" end
    if not this.isEater(ref) then return "not an eater" end
    this.seatDone[ref] = true
    local kind = this.eaterKind()
    if kind == "floor" then
        if this.findSeat(ref) then return "MCA eater animation" end
        return this.latch(ref, this.FLOOR_EATER_OFFSET, false)
    end
    if kind ~= "seat" then return "unknown eater animation" end
    idleOnlyIdle2(ref, ref.mobile)
    local seat, top = this.findSeat(ref)
    if not seat then return this.latch(ref, 0, true) end
    local pos = ref.position
    local x, y, z = pos.x, pos.y, pos.z
    if top - z < this.SEAT_MIN_RISE then return "already seated" end
    if tes3vector3 and type(tes3vector3.new) == "function" then
        ref.position = tes3vector3.new(x, y, top)
    else
        pos.z = top
    end
    logOnce("seat", "MCA sitters: the deployed AM\\xAM_Eater.kf is a seat-rooted version (Danae's Edits / "
        .. "Repopulated Morrowind); eaters are lifted onto their stool (first: %s onto %s, +%.0f).",
        tostring(ref.id), tostring(seat.id), top - z)
    return "seated"
end

-- A bone's place relative to the actor: height above its origin, and how far ahead of it.
local function boneRel(ref, name)
    local node = ref.sceneNode
    local bone = node and type(node.getObjectByName) == "function" and node:getObjectByName(name)
    local t = bone and bone.worldTransform and bone.worldTransform.translation
    if not t then return nil end
    local f = tonumber(ref.facing) or 0
    local dx, dy = t.x - ref.position.x, t.y - ref.position.y
    return t.z - ref.position.z, dx * math.sin(f) + dy * math.cos(f), t
end

-- The pelvis's distance ahead of the origin and world position when the live pose is
-- sitting on a chair; nil when standing, kneeling, on the floor, or not readable.
function this.chairPose(ref)
    local h, fwd, at = boneRel(ref, "Bip01 Pelvis")
    if not h then return nil end
    local scale = tonumber(ref.scale) or 1
    if h < this.POSE_MIN * scale or h > this.POSE_MAX * scale then return nil end
    local knee = boneRel(ref, "Bip01 L Calf") or boneRel(ref, "Bip01 R Calf")
    if not knee or math.abs(knee - h) > this.KNEE_LEVEL * scale then return nil end
    return fwd, at
end

-- A seat is under the pelvis when its top is just below it (a stool), or when the pelvis is over it and the
-- seat's base is at the origin's height (a chair: its model's top is the back, far above where anyone sits).
-- A seat within SEATED_RADIUS of the origin counts the same, so someone placed squarely on a chair is left alone.
local function seatUnder(ref, at)
    local cell, o = ref.cell, ref.position
    if not cell or not o or type(cell.iterateReferences) ~= "function" then return false end
    local found = false
    local R, S = this.UNDER_RADIUS, this.SEATED_RADIUS
    pcall(function()
        for seat in cell:iterateReferences({ tes3.objectType.static, tes3.objectType.activator }) do
            if not seat.disabled and not seat.deleted and seat.position and isSeat(seat) then
                local top, base = seatBox(seat)
                if top then
                    local dx, dy = seat.position.x - at.x, seat.position.y - at.y
                    local ox, oy = seat.position.x - o.x, seat.position.y - o.y
                    local overPelvis = dx * dx + dy * dy <= R * R
                    local nearOrigin = ox * ox + oy * oy <= S * S
                    if overPelvis and top <= at.z + 5 and top >= at.z - 40 then
                        found = true
                        return
                    end
                    if (overPelvis or nearOrigin) and math.abs(base - o.z) <= this.SEAT_BASE_TOL
                        and at.z >= base and at.z <= top + 5 then
                        found = true
                        return
                    end
                end
            end
        end
    end)
    return found
end

-- Anything at all just under the pelvis, well above the floor (a throne, bed, crate, barrel, log...): the NPC sits
-- on it, whatever it is called. A downward ray from the pelvis; no rayTest (or it fails): unknown, as before.
this.SUPPORT_ABOVE_FLOOR = 8
local function supportedBelow(ref, at)
    if not (tes3.rayTest and tes3vector3) then return false end
    local h = at.z - ref.position.z
    local ok, hit = pcall(tes3.rayTest, { position = tes3vector3.new(at.x, at.y, at.z + 1),
        direction = tes3vector3.new(0, 0, -1), ignore = { ref }, maxDistance = h + 1 })
    return ok and hit ~= nil and type(hit.distance) == "number" and hit.distance < h - this.SUPPORT_ABOVE_FLOOR
end

local function posedCandidate(ref)
    return isNpc(ref) and meshOf(ref) ~= "" and not this.isEater(ref) and not this.isMcaSitter(ref)
end

-- An NPC with its own animation sitting on nothing goes onto the nearest free seat.
function this.fixPosed(ref)
    if not posedOn() then return "off" end
    if not ref or ref.deleted or ref.disabled or not ref.mobile or ref.mobile.isDead then return "invalid" end
    if this.poseDone[ref] then return "done" end
    if not posedCandidate(ref) then return "not posed" end
    local fwd, at = this.chairPose(ref)
    if fwd == nil then return "not seated" end
    this.poseDone[ref] = true
    this.chairSitters[ref] = true
    if seatUnder(ref, at) then return "on a seat" end
    if supportedBelow(ref, at) then return "on something" end    -- a position kept in the save is never moved
    return this.latch(ref, -fwd, false, true)       -- its own facing stays: it was placed that way
end

-- Once each time a drinker is loaded: the seated drink (Idle8) loops as its
-- resting pose. See 3. above for why playAnimation.
function this.fixDrinker(ref)
    if not seatOn() then return "off" end
    if not ref or ref.deleted or ref.disabled or not ref.mobile then return "invalid" end
    if this.drinkerDone[ref] then return "done" end
    if not this.isMcaDrinker(ref) then return "not an MCA drinker" end
    local groups = tes3.animationGroup
    if not groups or groups.idle8 == nil or type(tes3.playAnimation) ~= "function" then return "no animation api" end
    this.drinkerDone[ref] = true
    if not this.findSeat(ref, this.DRINKER_SEAT_RADIUS) then this.latch(ref, this.DRINKER_OFFSET, false) end
    local kind = this.drinkerKind()
    if kind ~= "noRest" then return kind == "rest" and "has a resting idle" or "unknown drinker animation" end
    local flags = tes3.animationStartFlag
    local ok = pcall(tes3.playAnimation, {
        reference = ref,
        group = groups.idle8,
        startFlag = flags and flags.immediate or nil,
        loopCount = -1,
    })
    if not ok then return "play failed" end
    this.posedDrinkers[ref] = true
    logOnce("drinker", "MCA sitters: bar drinkers keep their seated drink (Idle8) as their resting pose "
        .. "(first: %s); further drinkers are not logged.", tostring(ref.id))
    return "posed"
end

-- A posed drinker that starts a fight gets its AI back.
function this.onCombatStarted(e)
    local mobile = e and e.actor
    local ref = mobile and mobile.reference
    if not ref or not this.posedDrinkers[ref] then return end
    this.posedDrinkers[ref] = nil
    pcall(tes3.playAnimation, { reference = ref, group = 0 })
end

function this.onMobileDeactivated(e)
    local ref = e and e.reference
    if not ref then return end
    this.drinkerDone[ref] = nil
    this.posedDrinkers[ref] = nil
end

-- a callback for later that gets the reference back through a safe handle, and does nothing when it is gone
-- (the reference itself is not kept across the wait); without handles in this build the reference is used as before
local function whenValid(ref, fn)
    if type(tes3.makeSafeObjectHandle) ~= "function" then return function() fn(ref) end end
    local ok, handle = pcall(tes3.makeSafeObjectHandle, ref)
    if not ok or not handle then return function() fn(ref) end end
    return function()
        if handle:valid() then fn(handle:getObject()) end
    end
end

local function schedule(ref)
    if not ref then return end
    local drinker = this.isMcaDrinker(ref)
    if drinker and this.drinkerDone[ref] then return end
    if not drinker and this.seatDone[ref] then return end
    local run = whenValid(ref, function(r)
        if drinker then this.fixDrinker(r) else this.fixSeat(r) end
    end)
    if timer and type(timer.delayOneFrame) == "function" then
        timer.delayOneFrame(function() pcall(run) end)
    else
        pcall(run)
    end
end

local function wanted(ref)
    return this.isEater(ref) or this.isMcaDrinker(ref)
end

-- shortcut: one look a second after load; an NPC whose pose is not playing yet is checked again next load
local function schedulePosed(ref)
    if this.poseDone[ref] or not posedCandidate(ref) then return end
    if timer and type(timer.start) == "function" then
        local run = whenValid(ref, function(r) this.fixPosed(r) end)
        timer.start({ duration = this.POSE_DELAY, callback = function() pcall(run) end })
    end
end

function this.onMobileActivated(e)
    local ref = e and e.reference
    if not ref then return end
    if seatOn() and wanted(ref) then schedule(ref) end
    if posedOn() then schedulePosed(ref) end
end

function this.onLoaded()
    -- a loaded game starts every actor's animation afresh
    for ref in pairs(this.drinkerDone) do this.drinkerDone[ref] = nil end
    for ref in pairs(this.posedDrinkers) do this.posedDrinkers[ref] = nil end
    local seat, posed = seatOn(), posedOn()
    if not seat and not posed then return end
    local cells = type(tes3.getActiveCells) == "function" and tes3.getActiveCells() or {}
    for _, cell in ipairs(cells) do
        if cell and type(cell.iterateReferences) == "function" then
            pcall(function()
                for ref in cell:iterateReferences(tes3.objectType.npc) do
                    if ref.mobile and seat and wanted(ref) then schedule(ref) end
                    if ref.mobile and posed then schedulePosed(ref) end
                end
            end)
        end
    end
end

local started = false

function this.init()
    if started then return true end
    if not config.isMcaActive() and not posedOn() then return false end
    started = true
    event.register(tes3.event.activate, this.onActivateSave, { priority = this.PRIORITY_SAVE })
    event.register(tes3.event.activate, this.onActivateRestore, { priority = this.PRIORITY_RESTORE })
    event.register(tes3.event.menuExit, this.onMenuExit)
    event.register(tes3.event.mobileActivated, this.onMobileActivated)
    event.register(tes3.event.loaded, this.onLoaded)
    event.register(tes3.event.mobileDeactivated, this.onMobileDeactivated)
    event.register(tes3.event.combatStarted, this.onCombatStarted)
    logInfo("[mwpluginpatches] Sitters: MCA facing kept on activate (%s), MCA eater seat height and "
        .. "drinker pose (%s), seated NPCs onto a free seat (%s).",
        facingOn() and "on" or "off", seatOn() and "on" or "off", posedOn() and "on" or "off")
    return true
end

return this
