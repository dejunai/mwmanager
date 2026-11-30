--[[
    mwcriminal core: the ownership, lock and detection questions every feature asks. Everything is answered on
    demand when the player activates something; nothing is scanned per frame or kept in a growing table (only
    the keyring containers are remembered, as safe handles).
]]
local config = require("mwcriminal.config")

local core = {}

-- keyring items whose container holds the keys (as abot Door Locks reads them)
local KEYRINGS = { g7_inventory_keys = "g7_container_KEYS", invhlp_keyring = "invhlp_keyring_rc" }
-- unowned interiors that are never someone's home, even with people inside
local SKIP_NAMES = { "cave", "cavern", "grotto", "tomb", "crypt", "barrow", "ruin", "ruins", "sewer", "sewers", "ship",
    "propylon", "mine", "stronghold", "yurt", "tent", "warehouse", "daedric", "shrine" }

function core.matchesAny(name, words)
    name = (name or ""):lower()
    for _, w in ipairs(words) do
        if name:find("%f[%w]" .. w .. "%f[%W]") then return true end
    end
    return false
end

-- ladders, trapdoors and hatches are load doors, but they are access, not a shop front
local ACCESS_WORDS = { "ladder", "trapdoor", "hatch" }

local function compact(s)
    return (s or ""):lower():gsub("[%s_%-]", "")
end

function core.isLadderOrHatch(door)
    local obj = door and door.object
    if not obj then return false end
    local text = compact(obj.id) .. compact(obj.name) .. compact(obj.mesh)
    for _, w in ipairs(ACCESS_WORDS) do
        if text:find(w, 1, true) then return true end
    end
    return false
end

function core.isSneaking()
    return tes3.mobilePlayer ~= nil and tes3.mobilePlayer.isSneaking
end

-- A faction owner whose plugin left the rank at -1 ("any rank": 5244 placed things in Dej's load order, 2516 of
-- them in TR_Mainland, 45 in Morrowind.esm) is open to everyone through tes3.hasOwnershipAccess: MWSE compares the
-- player's rank, -1 for a non-member, with the requirement, and -1 >= -1. OpenMW asks for membership first, and so
-- does mwcriminal: -1 means any member, never a stranger. Members keep the vanilla exception (rank >= requirement).
local function factionOwner(ref)
    local ok, owner, rank = pcall(tes3.getOwner, { reference = ref })
    if not ok or not owner or owner.objectType ~= tes3.objectType.faction then return nil end
    return owner, tonumber(rank) or 0
end

function core.isFactionGap(ref)
    local owner, rank = factionOwner(ref)
    return owner ~= nil and rank < 0 and owner.playerJoined ~= true
end

function core.hasAccess(ref)
    return tes3.hasOwnershipAccess({ target = ref }) and not core.isFactionGap(ref)
end

function core.isOwned(ref)
    return not core.hasAccess(ref)
end

-- the -1 rank becomes 0, the lowest rank, on the thing the player looks at: a member keeps access, and the engine,
-- Quick Loot, UI Expansion and Stealth Overhaul (all asking tes3.hasOwnershipAccess) now see a stranger's take from
-- it, or from the container it is, as theft. The reference isn't marked changed for it: once the plugin's -1 is
-- back (a reload), it is fixed again the next time the thing is looked at.
function core.fixFactionRank(ref)
    if not ref then return false end
    local owner, rank = factionOwner(ref)
    if not owner or rank >= 0 then return false end
    local ok = pcall(function() ref.itemData.requirement = 0 end)
    return ok
end

function core.isOutside(cell)
    return cell ~= nil and (not cell.isInterior or cell.isOrBehavesAsExterior == true)
end

-- a door from a true interior to the outside
function core.isExit(door)
    local dest = door.destination and door.destination.cell
    local src = door.cell
    return dest ~= nil and src ~= nil and not core.isOutside(src) and core.isOutside(dest)
end

local function alive(ref)
    return not ref.disabled and not ref.deleted and ref.isDead ~= true
end

function core.livingNPCs(cell)
    local list = {}
    for ref in cell:iterateReferences(tes3.objectType.npc) do
        if alive(ref) then list[#list + 1] = ref end
    end
    return list
end

function core.isPublic(cell)
    if not cell then return false end
    local id = cell.id or ""
    if core.matchesAny(id, config.publicNames) then return true end
    -- waistworks, canalworks, underworks: public canton halls even if a saved list lacks the word
    if id:lower():find("works%f[%W]") then return true end
    for _, ref in ipairs(core.livingNPCs(cell)) do
        local class = ref.object.class
        if class and class.id:lower():find("publican", 1, true) then return true end
    end
    return false
end

-- the town part of a cell name: "Balmora" for "Balmora, Hlaalo Manor" and for the exterior "Balmora"
local function place(cell)
    local name = cell.isInterior and cell.id or cell.name
    if not name then return nil end
    return (name:match("^([^,:]+)") or name):lower()
end

function core.npcAlive(npc)
    local ref = tes3.getReference(npc.id)
    return not (ref and ref.isDead == true)   -- an owner that can't be found is treated as alive
end

local function inside(npc, cell)
    for _, ref in ipairs(core.livingNPCs(cell)) do
        if ref.baseObject == npc or ref.object == npc then return true end
    end
    return false
end

function core.isEvening(hour)
    return hour < config.openHour or hour >= config.closeHour
end

-- a dest we can inspect (the player's cell, or one still in the active set). Unloaded
-- interiors often yield no NPCs from iterateReferences, which is not the same as empty.
local function cellIsActive(cell)
    if not cell then return false end
    if tes3.player and tes3.player.cell == cell then return true end
    if tes3.getActiveCells then
        local ok, active = pcall(tes3.getActiveCells)
        if ok and type(active) == "table" then
            for _, c in ipairs(active) do
                if c == cell then return true end
            end
            return false
        end
    end
    return true
end

-- the keyring's container, looked up once and then kept as a safe handle: hasKey runs each time the crosshair
-- lands on a locked container, and tes3.getReference searches every cell. A handle that has gone (a load) is
-- looked up again; a container that isn't found isn't remembered, so a keyring set up later is still seen.
local keyringBoxes = {}
local function keyringBox(id)
    local h = keyringBoxes[id]
    if h and h:valid() then return h:getObject() end
    keyringBoxes[id] = nil
    local box = tes3.getReference(id)
    if box and tes3.makeSafeObjectHandle then keyringBoxes[id] = tes3.makeSafeObjectHandle(box) end
    return box
end

function core.hasKey(ref)
    local key = ref.lockNode and ref.lockNode.key
    if not key then return false end
    local inv = tes3.player.object.inventory
    if inv:contains(key.id) then return true end
    for ring, holder in pairs(KEYRINGS) do
        if inv:contains(ring) then
            local box = keyringBox(holder)
            if box and box.object.inventory and box.object.inventory:contains(key.id) then return true end
        end
    end
    return false
end

--[[ What the evening rule wants for a door into an interior:
    "open"   unlock any lock (dead owner, faction member)
    "unlock" remove mwcriminal's own lock
    "lock"   lock it if it isn't
    nil      not a door mwcriminal manages ]]
function core.lockVerdict(door, hour)
    local dest = door.destination and door.destination.cell
    local src = door.cell
    if not dest or not src or core.isOutside(dest) or dest == src then return nil end
    if door.object.script then return nil end             -- quest and lock-script doors keep their own logic
    if core.isLadderOrHatch(door) then return nil end     -- ladders and sewer hatches are never evening-locked
    if core.isPublic(dest) then return nil end            -- a door into a hall, plaza or tavern is not a shop front
    if not (core.isOutside(src) or core.isPublic(src)) then return nil end   -- never lock the player in a home
    local owner = tes3.getOwner({ reference = door })
    if owner and owner.objectType == tes3.objectType.faction then
        if core.hasAccess(door) then return "open" end
    elseif owner and owner.objectType == tes3.objectType.npc then
        if not core.npcAlive(owner) then return "open" end
        if core.hasAccess(door) then return "unlock" end
        if not inside(owner, dest) then return "lock" end  -- home empty, owner alive elsewhere
        return core.isEvening(hour) and "lock" or "unlock"
    end
    local here = place(src)
    if not here or place(dest) ~= here or core.matchesAny(dest.id, SKIP_NAMES) then return nil end
    if #core.livingNPCs(dest) == 0 then
        -- an empty room we can see stays open; a dest that is not loaded may still
        -- have people inside, so after hours it is locked (Vivec shops off a hall)
        if cellIsActive(dest) then return "unlock" end
    end
    return core.isEvening(hour) and "lock" or "unlock"
end

-- mwcriminal's own unlocks are marked: only those doors may lock again
function core.unlock(door)
    tes3.unlock({ reference = door })
    if door.data then
        door.data.mwcriminalLocked = nil
        door.data.mwcriminalUnlocked = true
    end
end

-- applies the verdict; returns true when the door is locked afterwards
function core.applyVerdict(door, verdict)
    local ours = (door.data and door.data.mwcriminalLocked)
    local locked = tes3.getLocked({ reference = door })
    if locked and (verdict == "open" or (verdict == "unlock" and ours)) then
        core.unlock(door)
        return false
    end
    if verdict == "lock" and not locked then
        -- a lock keeps its level when opened: one that is open without our mark was picked, or opened by a key,
        -- spell or script, and locking it again would undo that (the shack quest: 15 picked, relocked at 38)
        local level = math.abs(door.lockNode and door.lockNode.level or 0)
        if level > 0 and not (door.data and door.data.mwcriminalUnlocked) then
            if door.data then door.data.mwcriminalLocked = nil end
            return false
        end
        if level == 0 then
            level = core.matchesAny(door.destination.cell.id, config.highSecurityNames) and config.highLockLevel
                or config.lockLevel
        end
        tes3.lock({ reference = door, level = level })
        if door.data then
            door.data.mwcriminalLocked = true
            door.data.mwcriminalUnlocked = nil
        end
        return true
    end
    if not locked then if door.data then door.data.mwcriminalLocked = nil end end
    return locked
end

-- apply the evening rule to one door; if mwcriminal no longer manages it, drop only our own lock
function core.applyEveningDoor(door, hour)
    local verdict = core.lockVerdict(door, hour)
    if verdict then
        return core.applyVerdict(door, verdict)
    end
    if door.data and door.data.mwcriminalLocked then
        core.unlock(door)
    end
    return tes3.getLocked({ reference = door })
end

-- lock or unlock every load door in a cell for the evening rule (a street or a public hall)
function core.applyCellLocks(cell, hour)
    if not cell or not cell.iterateReferences then return end
    for ref in cell:iterateReferences(tes3.objectType.door) do
        if ref.destination and ref.object and ref.object.objectType == tes3.objectType.door
            and not (ref.data and ref.data.mwcriminalKnockOpened) then
            core.applyEveningDoor(ref, hour)
        end
    end
end

-- who opens when the player knocks: awake hours, friendly enough, nearest to the arrival marker
function core.opener(door, hour)
    local dest = door.destination
    local night = hour >= config.knockUntilHour or hour < config.openHour
    local best, bestDist
    for _, ref in ipairs(core.livingNPCs(dest.cell)) do
        local obj = ref.object
        local member = obj.faction ~= nil and obj.faction.playerJoined
        local fight = obj.aiConfig and obj.aiConfig.fight or 100
        local disposition = obj.disposition or obj.baseDisposition or 0
        local willing = member or (not night and disposition >= 33)
        if willing and fight <= 75 and not obj.id:lower():find("child", 1, true) then
            local d = dest.marker and ref.position:distance(dest.marker.position) or 0
            if not best or d < bestDist then best, bestDist = ref, d end
        end
    end
    return best
end

-- Game day used to cache a knock result (same hour on a later day may roll again).
function core.gameDay()
    local wc = tes3.worldController
    local d = wc and wc.daysPassed
    if type(d) == "table" then d = d.value end
    if type(d) == "number" then return d end
    if tes3.getGlobal then
        local ok, v = pcall(tes3.getGlobal, "DaysPassed")
        if ok and type(v) == "number" then return v end
    end
    return 0
end

local function statCurrent(mobile, name)
    if not mobile then return 0 end
    local s = mobile[name]
    if type(s) == "table" then return tonumber(s.current or s.base) or 0 end
    return tonumber(s) or 0
end

local function clamp(x, lo, hi)
    if x < lo then return lo end
    if x > hi then return hi end
    return x
end

--[[ Chance a willing NPC actually opens, after the 3 s wait.

    base = knockAnswerFloor/100 + (knockAnswerCap - knockAnswerFloor)/100 * (disposition / 100)

    Disposition is the main input (0-100). A typical willing resident (disposition 50) starts
    near the middle of the floor-to-cap range. Night-only faction members can be below the
    usual willingness of 33; the floor still gives them a chance.

    Then:
      + 0.10 * Speechcraft/100
      + 0.10 * Personality/100
      + 0.10 * clamp(reputation, 0, 100)/100
      + 0.10 if the opener's faction is one the player has joined
      - 0.15 * lateness   (0 at closeHour, 1 at knockUntilHour or later / before openHour)
      - 0.20 * clamp(bounty, 0, 1000)/1000

    The result is clamped to [floor, cap]. Defaults: floor 20%, cap 80% (both MCM sliders).
    A second knock on the same door in the same game day and hour reuses the yes/no result.
]]
function core.knockLateness(hour)
    local openH = config.openHour or 7
    local closeH = config.closeHour or 19
    local untilH = config.knockUntilHour or 22
    if hour < openH or hour >= untilH then return 1 end
    if hour < closeH then return 0 end
    if untilH <= closeH then return 1 end
    return (hour - closeH) / (untilH - closeH)
end

function core.knockChance(who, hour)
    local capPct = tonumber(config.knockAnswerCap) or 80
    local floorPct = tonumber(config.knockAnswerFloor) or 20
    if floorPct > capPct then floorPct, capPct = capPct, floorPct end
    local cap, floor = capPct / 100, floorPct / 100
    local obj = who and who.object or {}
    local disposition = tonumber(obj.disposition or obj.baseDisposition) or 0
    local player = tes3.mobilePlayer
    local speech = statCurrent(player, "speechcraft")
    local pers = statCurrent(player, "personality")
    local bounty = 0
    if player and player.bounty ~= nil then bounty = tonumber(player.bounty) or 0 end
    local rep = 0
    if tes3.player and tes3.player.object and tes3.player.object.reputation ~= nil then
        rep = tonumber(tes3.player.object.reputation) or 0
    end
    local faction = obj.faction ~= nil and obj.faction.playerJoined == true
    local late = core.knockLateness(hour)
    local span = cap - floor
    local chance = floor + span * (clamp(disposition, 0, 100) / 100)
    chance = chance + 0.10 * (clamp(speech, 0, 100) / 100)
    chance = chance + 0.10 * (clamp(pers, 0, 100) / 100)
    chance = chance + 0.10 * (clamp(rep, 0, 100) / 100)
    if faction then chance = chance + 0.10 end
    chance = chance - 0.15 * late
    chance = chance - 0.20 * (clamp(bounty, 0, 1000) / 1000)
    chance = clamp(chance, floor, cap)
    return chance, {
        disposition = disposition, speechcraft = speech, personality = pers, reputation = rep,
        bounty = bounty, late = late, faction = faction, floor = floor, cap = cap,
    }
end

function core.isBlankSheet(book)
    if book.type ~= tes3.bookType.scroll then return false end
    local raw = book.text or ""
    return #raw:gsub("<[^>]*>", ""):gsub("%s+", "") == 0 and not raw:lower():find("<img", 1, true)
end

-- doors and containers don't move, so one placed object is its cell, id and rounded spot
-- shortcut: two identical doors within 64 units share a key, upgrade to sourceFormId if that ever bites
function core.blacklistKey(ref)
    local t = ref.object.objectType
    local id = ref.object.id:lower()
    if t == tes3.objectType.door or t == tes3.objectType.container then
        local p = ref.position
        return string.format("ref:%s|%s|%d,%d", (ref.cell.id or ""):lower(), id, math.floor(p.x / 64 + 0.5),
            math.floor(p.y / 64 + 0.5))
    end
    return "obj:" .. id
end

function core.isBlacklisted(ref)
    return config.blacklist[core.blacklistKey(ref)] ~= nil or config.blacklist["obj:" .. ref.object.id:lower()] ~= nil
end

local function actorFightsPlayer(mobile)
    if not mobile.inCombat then return false end
    for _, actor in ipairs(mobile.hostileActors or {}) do
        if actor and actor.reference == tes3.player then return true end
    end
    return false
end

local function isCreature(actor, ref)
    return actor.actorType == tes3.actorType.creature
        or (ref.object and ref.object.objectType == tes3.objectType.creature)
end

-- isGuard is a field of the actor's instance (tes3npcInstance: its mobile's object, or ref.object), not of the base
-- record, where it is always nil
local function isGuard(ref)
    local ok, yes = pcall(function()
        local inst = (ref.mobile and ref.mobile.object) or ref.object
        return inst ~= nil and inst.isGuard == true
    end)
    return ok and yes
end

local function followsPlayer(mobile)
    local planner = mobile.aiPlanner
    local ok, package = pcall(function() return planner and planner:getActivePackage() end)
    if not ok or not package then return false end
    local isFollow = package.type == tes3.aiPackage.follow
    local isEscort = config.includeEscorts and package.type == tes3.aiPackage.escort
    if not isFollow and not isEscort then return false end
    local targetActor = package.targetActor
    if targetActor == tes3.mobilePlayer or (targetActor and targetActor.reference == tes3.player) then return true end
    return package.target == tes3.player or package.target == tes3.mobilePlayer
end

-- engine fight at or above this is hostile (the usual Morrowind on-sight / attack cutoff)
core.HOSTILE_FIGHT = 50

-- blacklistAllCreatures covers a creature that is not following the player only at or below
-- this fight: passive animals such as Cait's Critters pigs (10), goats (20) and chickens (30)
core.PASSIVE_FIGHT = 30

-- engine fight, or the base AI fight if the mobile has not been stamped yet
local function actorFight(mobile, ref)
    local fight = mobile and mobile.fight
    if type(fight) == "number" then return fight end
    if type(fight) == "table" then return tonumber(fight.current or fight.base) or 0 end
    local ai = ref and ref.object and ref.object.aiConfig
    if ai and type(ai.fight) == "number" then return ai.fight end
    return 0
end

-- actually following the player: AI follow/escort, Attend Me, or a friendly-actor slot.
-- not gated on includeCreatures, so a pack guar still counts as a follower here
local function isPlayerFollower(mobile)
    if not mobile or mobile == tes3.mobilePlayer then return false end
    local ref = mobile.reference
    if not ref or mobile.isDead or ref.disabled or ref.deleted then return false end
    if type(ref.isValid) == "function" and not ref:isValid() then return false end
    if followsPlayer(mobile) then return true end
    if ref.data and (ref.data.attendMeCompanion == true or ref.data.attendMe == true) then return true end
    local hasAttendMe, attendMe = pcall(require, "AttendMeMWSE.followers")
    if hasAttendMe and attendMe and type(attendMe.isFollower) == "function" then
        local ok, isFollower = pcall(attendMe.isFollower, ref)
        if ok and isFollower then return true end
    end
    local friendlies = tes3.mobilePlayer and tes3.mobilePlayer.friendlyActors or {}
    if tes3.iterate then
        for friendly in tes3.iterate(friendlies) do
            if friendly == mobile then return true end
        end
    else
        for _, friendly in ipairs(friendlies) do
            if friendly == mobile then return true end
        end
    end
    return false
end

-- true when this object is a creature whose base fight is at or above the hostility threshold
function core.isHostileCreatureObject(obj)
    if not obj or obj.objectType ~= tes3.objectType.creature then return false end
    local fight = obj.aiConfig and obj.aiConfig.fight
    if type(fight) == "table" then fight = tonumber(fight.current or fight.base) end
    return type(fight) == "number" and fight >= core.HOSTILE_FIGHT
end

-- look up a base or unique instance id (trailing digits) as a hostile creature object
function core.hostileCreatureObjectForId(id)
    if type(id) ~= "string" or id == "" or type(tes3.getObject) ~= "function" then return nil end
    local obj = tes3.getObject(id)
    if core.isHostileCreatureObject(obj) then return obj end
    local base = id:match("^(.-)%d+$")
    if base and base ~= "" and base:lower() ~= id:lower() then
        obj = tes3.getObject(base)
        if core.isHostileCreatureObject(obj) then return obj end
    end
    return nil
end

-- whole plugins on the sneak-witness list (config.detectionPlugins, as mwcompanions' excluded plugins): every
-- creature a listed plugin defines, read from the plugin file itself, not obj.sourceMod (that names the last plugin to
-- change a record: a creature-buff patch of abot's water life would hide them all, and a plugin that edits an earlier
-- creature would be missed). Spawned and leveled creatures are matched by their base object's id.
core.PLUGIN_FIGHT_CAP_DEFAULT = 70
local pluginCreatures = {}            -- lower-case base id -> plugin file name

local function u32(s, i)
    local a, b, c, d = s:byte(i, i + 3)
    return a + b * 256 + c * 65536 + d * 16777216
end

--- every CREA record's id in one plugin file (lower case), or nil when the file can't be read.
--- Reads record headers only and skips every other record's body.
function core.creatureIdsOf(path)
    local f = io.open(path, "rb")
    if not f then return nil end
    local ids = {}
    while true do
        local head = f:read(16)
        if not head or #head < 16 then break end
        local tag, size = head:sub(1, 4), u32(head, 5)
        if tag == "CREA" then
            local body = f:read(size)
            if not body or #body < size then break end
            local sp = 1
            while sp + 7 <= #body do
                local st, ss = body:sub(sp, sp + 3), u32(body, sp + 4)
                if st == "NAME" then
                    ids[#ids + 1] = body:sub(sp + 8, sp + 7 + ss):gsub("%z.*$", ""):lower()
                    break
                end
                sp = sp + 8 + ss
            end
        elseif not f:seek("cur", size) then
            break
        end
    end
    f:close()
    return ids
end

--- rebuild the plugin creature list from config.detectionPlugins (at start-up and when the Mod Config menu closes)
function core.rebuildDetectionPlugins()
    pluginCreatures = {}
    local root = (type(tes3.installDirectory) == "string" and tes3.installDirectory ~= "")
        and (tes3.installDirectory .. "\\Data Files\\") or "Data Files\\"
    local plugins, count = 0, 0
    for name, on in pairs(config.detectionPlugins or {}) do
        local active = on and (type(tes3.isModActive) ~= "function" or tes3.isModActive(name))
        if active then
            local ids = core.creatureIdsOf(root .. name)
            if ids then
                plugins = plugins + 1
                for _, id in ipairs(ids) do
                    if not pluginCreatures[id] then count = count + 1 end
                    pluginCreatures[id] = name
                end
            end
        end
    end
    if plugins > 0 then   -- nothing listed is installed: no line
        mwse.log("[mwcriminal] %d creature(s) from %d listed plugin(s) are ignored as sneak witnesses up to fight %d",
            count, plugins, core.pluginFightCap())
    end
    return count
end

function core.pluginFightCap()
    local cap = tonumber(config.pluginFightCap)
    if not cap then return core.PLUGIN_FIGHT_CAP_DEFAULT end
    return cap
end

--- the listed plugin that defines this creature's base object, or nil
function core.detectionPluginOf(ref)
    if not ref then return nil end
    local base = ref.baseObject or ref.object
    local id = base and base.id
    if type(id) ~= "string" then return nil end
    return pluginCreatures[id:lower()]
end

-- sneak-witness list: explicit IDs, or (when the switch is on) creature followers and
-- passive creatures (fight PASSIVE_FIGHT or less and not in combat with the player).
-- never a creature with fight >= HOSTILE_FIGHT, even if listed or following, except a creature
-- from a listed plugin, which is covered up to pluginFightCap. Combat with the player always wins.
function core.isStealthBlacklisted(actor)
    if not actor then return false end
    local ref = actor.reference or actor
    if not ref or not ref.object then return false end
    local mobile = (actor.actorType and actor) or ref.mobile
    if mobile and actorFightsPlayer(mobile) then return false end
    if core.isPluginWitness(mobile, ref) then return true end
    if mobile and isCreature(mobile, ref) and actorFight(mobile, ref) >= core.HOSTILE_FIGHT then
        return false
    end
    if (not mobile) and ref.object.objectType == tes3.objectType.creature then
        if core.isHostileCreatureObject(ref.object) then return false end
    end
    if core.isExplicitlyStealthBlacklisted(ref) then return true end
    if config.blacklistAllCreatures then
        if mobile and isCreature(mobile, ref) then
            if isPlayerFollower(mobile) or actorFight(mobile, ref) <= core.PASSIVE_FIGHT then return true end
        elseif not mobile and ref.object.objectType == tes3.objectType.creature then
            local fight = ref.object.aiConfig and ref.object.aiConfig.fight
            if type(fight) == "table" then fight = tonumber(fight.current or fight.base) end
            if type(fight) == "number" and fight <= core.PASSIVE_FIGHT then return true end
        end
    end
    return false
end

--- a creature from a listed plugin, not in combat with the player, at or below pluginFightCap
function core.isPluginWitness(mobile, ref)
    ref = ref or (mobile and mobile.reference)
    if not ref or not ref.object then return false end
    if not next(pluginCreatures) then return false end
    if mobile then
        if not isCreature(mobile, ref) or actorFightsPlayer(mobile) then return false end
    elseif ref.object.objectType ~= tes3.objectType.creature then
        return false
    end
    if not core.detectionPluginOf(ref) then return false end
    local fight = actorFight(mobile, ref)
    if not mobile then
        local f = ref.object.aiConfig and ref.object.aiConfig.fight
        if type(f) == "table" then f = tonumber(f.current or f.base) end
        fight = type(f) == "number" and f or 0
    end
    return fight <= core.pluginFightCap()
end

function core.isExplicitlyStealthBlacklisted(ref)
    if not ref or not ref.object then return false end
    local id = ref.object.id and ref.object.id:lower()
    local instanceId = ref.id and ref.id:lower()
    local blacklist = config.companionBlacklist or {}
    if (id and blacklist[id]) or (instanceId and blacklist[instanceId]) then return true end
    return false
end

function core.isCompanion(mobile)
    if not mobile or mobile == tes3.mobilePlayer then return false end
    local ref = mobile.reference
    if not ref or mobile.isDead or ref.disabled or ref.deleted then return false end
    if type(ref.isValid) == "function" and not ref:isValid() then return false end   -- isValid never raises
    if actorFightsPlayer(mobile) or isGuard(ref) then return false end
    if not config.includeCreatures and isCreature(mobile, ref) then return false end
    if followsPlayer(mobile) then return true end
    local friendlies = tes3.mobilePlayer.friendlyActors or {}
    if tes3.iterate then
        for friendly in tes3.iterate(friendlies) do
            if friendly == mobile then return true end
        end
    else
        for _, friendly in ipairs(friendlies) do
            if friendly == mobile then return true end
        end
    end
    if ref.data and ref.data.attendMeCompanion == true then return true end
    local hasAttendMe, attendMe = pcall(require, "AttendMeMWSE.followers")
    if hasAttendMe and attendMe and type(attendMe.isFollower) == "function" then
        local ok, isFollower = pcall(attendMe.isFollower, ref)
        if ok and isFollower then return true end
    end
    if mobile.actorType == tes3.actorType.npc then
        local base = ref.baseObject
        local script = base and base.script
        if script then
            local hasCompanionVar = false
            for _, list in pairs({ script.shortVariableNames, script.longVariableNames, script.shortVarNames,
                script.longVarNames }) do
                if type(list) == "table" then
                    for _, name in pairs(list) do
                        if type(name) == "string" and name:lower() == "companion" then
                            hasCompanionVar = true
                            break
                        end
                    end
                end
                if hasCompanionVar then break end
            end
            if hasCompanionVar and ref.context then
                local ok, value = pcall(function() return ref.context.companion end)
                if ok and value == 1 then return true end
            end
        end
    end
    return false
end

-- true for real followers, pets, explicitly listed non-hostile actors, and (when the
-- switch is on) passive creatures (fight 30 or less) such as farm animals. never a creature with
-- fight >= HOSTILE_FIGHT or already in combat with the player, even if listed
function core.ignoredDetector(mobile)
    local ref = mobile and mobile.reference
    if not ref or mobile.isDead then return false end
    if actorFightsPlayer(mobile) or isGuard(ref) then return false end
    if core.isPluginWitness(mobile, ref) then return true end
    if isCreature(mobile, ref) and actorFight(mobile, ref) >= core.HOSTILE_FIGHT then return false end
    if core.isExplicitlyStealthBlacklisted(ref) then return true end
    if config.blacklistAllCreatures and isCreature(mobile, ref)
        and (isPlayerFollower(mobile) or actorFight(mobile, ref) <= core.PASSIVE_FIGHT) then
        return true
    end
    return core.isStealthBlacklisted(mobile) or core.isCompanion(mobile)
end

-- drop hostile creatures that were imported or saved into the sneak-witness list
function core.scrubHostileCompanionBlacklist()
    local list = config.companionBlacklist
    if type(list) ~= "table" then return 0 end
    local removed = 0
    local drop = {}
    for id, on in pairs(list) do
        if on and core.hostileCreatureObjectForId(id) then
            drop[id] = true
        end
    end
    for id in pairs(drop) do
        list[id] = nil
        removed = removed + 1
    end
    if removed > 0 then
        mwse.saveConfig("mwcriminal", config)
    end
    return removed
end

return core
