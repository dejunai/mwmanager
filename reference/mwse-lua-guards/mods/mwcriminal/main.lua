--[[
    mwcriminal: sneaking, theft and door locks in one place.
    One activate handler (priority 9300, above abot Door Locks and Modern Lockpicking so it decides first), one
    detectSneak handler and one book-menu hook. Each behavior has its own MCM switch; all start off.
    By MW Conflict Tools Team.
]]

local logInfo = require("suitelog").info
local config = require("mwcriminal.config")
local core = require("mwcriminal.core")
local interop = require("mwcriminal.interop")
local inspectorUI = require("mwcriminal.inspectorUI")

local NAME = "mwcriminal"
local function save() mwse.saveConfig(NAME, config) end

package.loaded["companionsneak"] = interop
package.loaded["companionsneak.config"] = config
package.loaded["companionsneak.interop"] = interop
package.loaded["mwcompanionsneak"] = interop
package.loaded["mwcompanionsneak.config"] = config
package.loaded["mwcompanionsneak.interop"] = interop
package.loaded["mwcompanionsneak.inspectorUI"] = inspectorUI

local ownedBookOpen = false   -- the book being opened is someone else's and the player is standing
local opener                  -- { ref, position, facing, cell } of the NPC who answered the last knock
local knockSound
local pendingKnock            -- simulate timer while a knock is waiting for an answer
local debugLog
-- shortcut: TAKE_TRACE logs every owned-book Take tint step to mwcriminal.log (grey Take on owned books); remove
-- once the cause is found.
local TAKE_TRACE = false
local lastActivate            -- { id, clock } of the last book activation seen (tracer)
local function trace(fmt, ...)
    if TAKE_TRACE and debugLog then pcall(debugLog, "[take trace] " .. fmt, ...) end
end
local function colorText(c)
    if type(c) ~= "table" and type(c) ~= "userdata" then return tostring(c) end
    local ok, s = pcall(function() return string.format("%.2f,%.2f,%.2f", c[1] or c.r, c[2] or c.g, c[3] or c.b) end)
    return ok and s or tostring(c)
end

local function lockedFeedback(ref)
    local isDoor = ref.object.objectType == tes3.objectType.door
    tes3.playSound({ sound = isDoor and "LockedDoor" or "LockedChest", reference = ref })
    if config.lockedNotification then tes3ui.showNotifyMenu(isDoor and "The door is locked." or "It is locked.") end
end

local function restoreOpener()
    if not opener then return end
    local o = opener
    opener = nil
    local ref = o.ref:valid() and o.ref:getObject()
    if ref then
        ref.position = o.position
        ref.facing = o.facing
        if ref.data then ref.data.mwcriminal_openerSpot = nil end
    end
end

-- a save made while the opener stands back keeps them there: the spot they came from is in their saved data
local function adoptSavedOpener()
    local cell = tes3.player and tes3.player.cell
    if not cell then return end
    for ref in cell:iterateReferences(tes3.objectType.npc) do
        local spot = ref.data and ref.data.mwcriminal_openerSpot
        if type(spot) == "table" and tonumber(spot[1]) then
            opener = { ref = tes3.makeSafeObjectHandle(ref), position = tes3vector3.new(spot[1], spot[2], spot[3]),
                facing = spot[4] or ref.facing, cell = cell }
            return
        end
    end
end

local function cancelPendingKnock()
    if not pendingKnock then return end
    pendingKnock:cancel()
    pendingKnock = nil
end

-- inward stand-back from the destination marker: prefer ~192 units, step closer if a
-- wall or a missing floor is in the way. Rays run only against a loaded dest cell
-- (its staticObjectsRoot, or the player's current/active cells) so an unloaded
-- interior is not tested against the exterior the player is still in.
local STAND_FAR = 192
local STAND_NEAR = 72
local STAND_STEP = 32
local WALL_PAD = 40

local function cellCanRay(cell)
    if not tes3.rayTest or not cell then return false end
    if cell.staticObjectsRoot then return true end
    if tes3.player and tes3.player.cell == cell then return true end
    if tes3.getActiveCells then
        local ok, active = pcall(tes3.getActiveCells)
        if ok and active then
            for _, c in ipairs(active) do
                if c == cell then return true end
            end
        end
    end
    return false
end

local function ray(cell, from, dir, maxDistance, wantNormal)
    if not cellCanRay(cell) or not from or not dir then return nil end
    local p = { position = from, direction = dir, maxDistance = maxDistance }
    if wantNormal then p.returnNormal = true end
    if cell.staticObjectsRoot then p.root = cell.staticObjectsRoot end
    local ok, hit = pcall(tes3.rayTest, p)
    if ok then return hit end
    return nil
end

local function faceToward(fromPos, toPos)
    if not fromPos or not toPos then return nil end
    local dx = (toPos.x or 0) - (fromPos.x or 0)
    local dy = (toPos.y or 0) - (fromPos.y or 0)
    if dx * dx + dy * dy < 1 then return nil end
    return math.atan2(dx, dy)
end

local function doorFacing(marker)
    local facing = (marker.facing or 0) + math.pi
    if facing > math.pi then facing = facing - 2 * math.pi end
    return facing
end

-- a tes3vector3 built from an existing vector, so tests that only stub :copy() still work
local function vecCopy(base, x, y, z)
    local v = base:copy()
    v.x, v.y, v.z = x, y, z
    return v
end

local function standBack(marker, cell)
    local fwd = marker.forwardDirection
    local origin = marker.position
    local facing = doorFacing(marker)
    local far = STAND_FAR
    if fwd then
        local wall = ray(cell, origin + fwd * 8, fwd, STAND_FAR, false)
        if wall and wall.distance then
            local clear = wall.distance + 8 - WALL_PAD
            if clear < far then far = clear end
        end
    end
    if far < STAND_NEAR then far = STAND_NEAR end
    if not fwd then return origin, facing end
    local dist = far
    while dist >= STAND_NEAR do
        local candidate = origin + fwd * dist
        local from = candidate:copy()
        from.z = (from.z or 0) + 80
        local floor = ray(cell, from, vecCopy(fwd, 0, 0, -1), 240, true)
        if floor and floor.intersection and (not floor.normal or (floor.normal.z or 0) >= 0.7) then
            local roof = ray(cell, vecCopy(candidate, candidate.x, candidate.y, floor.intersection.z + 8),
                vecCopy(fwd, 0, 0, 1), 120, false)
            if not roof then
                local pos = candidate:copy()
                pos.z = floor.intersection.z
                return pos, facing
            end
        elseif not floor and not cellCanRay(cell) then
            break
        end
        dist = dist - STAND_STEP
    end
    return origin + fwd * far, facing
end

local function placeOpener(who, dest, marker, towardPos)
    local pos, facing = standBack(marker, dest.cell)
    local toward = towardPos and faceToward(pos, towardPos)
    if toward then facing = toward end
    who.position = pos
    who.facing = facing
    local orientation = { 0, 0, facing }
    if tes3vector3 and tes3vector3.new then orientation = tes3vector3.new(0, 0, facing) end
    pcall(tes3.positionCell, { reference = who, cell = dest.cell, position = pos, orientation = orientation })
end

-- the same arrival as walking through: the destination marker, companions included
local function enterDoor(door)
    local dest = door.destination
    local marker = dest and dest.marker
    if not dest or not marker then return end
    local facing = marker.facing or 0
    local orientation = marker.orientation or { 0, 0, facing }
    if not marker.orientation and tes3vector3 and tes3vector3.new then
        orientation = tes3vector3.new(0, 0, facing)
    end
    pcall(tes3.positionCell, {
        reference = tes3.player,
        cell = dest.cell,
        position = marker.position,
        orientation = orientation,
        teleportCompanions = true,
    })
end

-- after the wait: the NPC inside opens, or a brief message says nobody did
local function answerKnock(door)
    if not tes3.getLocked({ reference = door }) then return end
    local hour = tes3.worldController.hour.value
    local who = core.opener(door, hour)
    if not who then
        tes3.messageBox("There is no response.")
        return
    end
    local day = core.gameDay()
    local hourFloor = math.floor(hour)
    local data = door.data
    local cached = data and data.mwcriminalKnockDay == day and data.mwcriminalKnockHour == hourFloor
        and data.mwcriminalKnockYes ~= nil
    local yes
    if cached then
        yes = data.mwcriminalKnockYes
        if config.debugMode then
            debugLog("Knock at %s: reused %s from day %s hour %s",
                door.object and door.object.id or "door", yes and "yes" or "no", tostring(day), tostring(hourFloor))
        end
    else
        local chance, p = core.knockChance(who, hour)
        local roll = math.random()
        yes = roll < chance
        if data then
            data.mwcriminalKnockDay = day
            data.mwcriminalKnockHour = hourFloor
            data.mwcriminalKnockYes = yes
        end
        if config.debugMode then
            debugLog("Knock at %s: chance %.0f%% (disp %d speech %d pers %d rep %d late %.2f bounty %d faction %s) roll %.3f -> %s",
                door.object and door.object.id or "door", chance * 100, p.disposition, p.speechcraft, p.personality,
                p.reputation, p.late, p.bounty, p.faction and "yes" or "no", roll, yes and "yes" or "no")
        end
    end
    if not yes then
        tes3.messageBox("There is no response.")
        return
    end
    restoreOpener()
    local dest = door.destination
    local marker = dest and dest.marker
    if marker then
        opener = { ref = tes3.makeSafeObjectHandle(who), position = who.position:copy(), facing = who.facing,
            cell = dest.cell }
        if who.data then
            who.data.mwcriminal_openerSpot = { who.position.x, who.position.y, who.position.z, who.facing }
            who.modified = true
        end
        -- stand back first so they are already clear of the doorway when the cell loads
        placeOpener(who, dest, marker)
    end
    core.unlock(door)
    core.knockPass = { key = core.blacklistKey(door), cells = { [door.cell.id] = true } }
    if dest and dest.cell then core.knockPass.cells[dest.cell.id] = true end
    core.invitedCell = dest and dest.cell and dest.cell.id   -- a guest: Intruder stays quiet in there
    enterDoor(door)
    -- the interior is loaded now: snap to a clear floor if a ray can see one, and face the player
    if marker then
        placeOpener(who, dest, marker, tes3.player and tes3.player.position)
    end
    tes3ui.showNotifyMenu(who.object.name .. " opens the door.")
end

-- play a knock at the door and wait 3 s of game time for someone willing to open
local function knock(door)
    if pendingKnock then return end
    if knockSound then tes3.playSound({ sound = knockSound, reference = door }) end
    local handle = tes3.makeSafeObjectHandle(door)
    pendingKnock = timer.start({
        type = timer.simulate,
        duration = 3,
        callback = function()
            pendingKnock = nil
            local ref = handle:valid() and handle:getObject()
            if ref then answerKnock(ref) end
        end,
    })
end

local function onDoor(door)
    if core.isExit(door) then
        -- a lock with a key, or a door with its own script (a jail, a quest), is the story's: only mwcriminal's own
        -- evening lock and plain locks are opened
        local storyLock = (door.lockNode and door.lockNode.key) or door.object.script
        if config.interiorExit and tes3.getLocked({ reference = door })
            and ((door.data and door.data.mwcriminalLocked) or not storyLock) then
            core.unlock(door)
        end
        return
    end
    -- a knock that just opened this door must stay unlocked so a standing use can go in; sneaking may lock again
    local knockOpened = core.isKnockOpened(door)
    if config.eveningLocks and not (knockOpened and not core.isSneaking()) then
        core.applyEveningDoor(door, tes3.worldController.hour.value)
        if knockOpened and tes3.getLocked({ reference = door }) then core.knockPass = nil end
    end
    if not tes3.getLocked({ reference = door }) or core.hasKey(door) or core.isSneaking() then
        if knockOpened and not tes3.getLocked({ reference = door }) then
            core.knockPass = nil
        end
        return
    end
    if config.knocking and door.destination and not door.object.script then
        knock(door)
        return false
    end
    if config.sneakToPick then
        lockedFeedback(door)
        return false
    end
end

local function addToBlacklist(ref)
    if not core.lockable(ref.object) then return end      -- only what locks: anything else activates as usual
    local key = core.blacklistKey(ref)
    if config.blacklist[key] then
        tes3.messageBox("%s is already on the mwcriminal blacklist.", ref.object.name or ref.object.id)
        return
    end
    config.blacklist[key] = string.format("%s (%s)", ref.object.name ~= "" and ref.object.name or ref.object.id,
        ref.cell.displayName or ref.cell.id)
    save()
    -- take off a night lock we placed; an ESP or script lock is left alone
    if tes3.worldController then
        core.applyEveningDoor(ref, tes3.worldController.hour.value)
    end
    tes3.messageBox("%s added to the mwcriminal blacklist (remove it in the mod's settings).", config.blacklist[key])
end

local function onActivate(e)
    ownedBookOpen = false
    if not config.enabled or e.activator ~= tes3.player then return end
    local ref = e.target
    if config.factionOwnership then core.fixFactionRank(ref) end
    local obj = ref.object
    local t = obj.objectType
    if t == tes3.objectType.door then return onDoor(ref) end
    local sneaking = core.isSneaking()
    if t == tes3.objectType.container and tes3.getLocked({ reference = ref }) and not core.hasKey(ref) then
        if sneaking then return end
        if config.sneakToPick then
            lockedFeedback(ref)
            return false
        end
    end
    if t == tes3.objectType.book then
        lastActivate = { id = obj.id, clock = os.clock() }
        trace("activate %s: readStanding=%s sneaking=%s owned=%s blank=%s", obj.id, tostring(config.readStanding),
            tostring(sneaking), tostring(core.isOwned(ref)), tostring(core.isBlankSheet(obj)))
        if config.plainPaper and core.isBlankSheet(obj) then core.takeAsPaper(ref, obj) return false end
        if config.readStanding and not sneaking and core.isOwned(ref) then
            ownedBookOpen = true
            trace("activate %s: owned and standing, Take will be tinted", obj.id)
            return
        end
    end
    if config.sneakToSteal and not core.meansToSteal() and core.isOwned(ref) then return false end
end

-- Take tint restored as before 0.97.1 (acea1de).
local function describe(el)
    if not el then return "nil" end
    local ok, s = pcall(function()
        return string.format("%s(type=%s visible=%s color=%s)", tostring(el.name), tostring(el.type),
            tostring(el.visible), colorText(el.color))
    end)
    return ok and s or "?"
end

local function traceTree(el, depth)
    if depth > 3 then return end
    for _, child in ipairs(el.children or {}) do
        trace("%s%s", string.rep("  ", depth), describe(child))
        traceTree(child, depth + 1)
    end
end

local function onBookMenu(e)
    trace("%s opened (newlyCreated=%s): ownedBookOpen=%s, last book activate=%s %.2fs ago", tostring(e.element.name),
        tostring(e.newlyCreated), tostring(ownedBookOpen), lastActivate and lastActivate.id or "none",
        lastActivate and (os.clock() - lastActivate.clock) or -1)
    if not ownedBookOpen then return end
    ownedBookOpen = false
    local take = e.element:findChild("MenuBook_button_take") or e.element:findChild("MenuBook_PickupButton")
        or e.element:findChild("MenuScroll_Pickup")
    if not take then
        trace("no Take element found; the menu's elements:")
        traceTree(e.element, 1)
        return
    end
    -- negative_color reads flat grey (0.5) in game though Morrowind.ini sets it red (traced 2026-12-08);
    -- health_color loads, with the same default red (200,60,30)
    local red = tes3ui.getPalette("health_color")
    trace("Take found: %s, %d child(ren); setting %s", describe(take), #take.children, colorText(red))
    take.color = red
    for _, child in ipairs(take.children) do child.color = red end
    e.element:updateLayout()
    for _, child in ipairs(take.children) do trace("  after: %s", describe(child)) end
    if TAKE_TRACE then
        local menu = e.element
        pcall(timer.delayOneFrame, function()
            local ok, again = pcall(function()
                return menu:findChild("MenuBook_button_take") or menu:findChild("MenuBook_PickupButton")
                    or menu:findChild("MenuScroll_Pickup")
            end)
            trace("one frame later: same element=%s, %s", tostring(ok and again == take), describe(ok and again or nil))
            for _, child in ipairs(ok and again and again.children or {}) do trace("  child: %s", describe(child)) end
        end, timer.real)
    end
end

local LOG_DIR = "Data Files\\MWSE\\logs"
local logFile

-- what debugMode asks for; warnings still go to MWSE.log
debugLog = function(fmt, ...)
    if not logFile then
        pcall(function() lfs.mkdir(LOG_DIR) end)
        logFile = io.open(LOG_DIR .. "\\mwcriminal.log", "w")
        if not logFile then return end
        logFile:write(os.date("mwcriminal log, started %Y-%m-%d %H:%M:%S"), "\n")
    end
    logFile:write(os.date("[%H:%M:%S] "), string.format(fmt, ...), "\n")
    logFile:flush()
end

local function onDetectSneak(e)
    if not (config.enabled and config.companionDetection) or e.target ~= tes3.mobilePlayer then return end
    local d = e.detector
    if not d then return end
    -- a dead actor sees nothing: Stealth Overhaul's sneak-start seeding asks the engine about every actor in
    -- range with line of sight, corpses included, and its suspicion for one then holds the crosshair shut
    if d.isDead == true then
        e.isDetected = false
        d.isPlayerDetected = false
        d.isPlayerHidden = true
        interop.clearSuspicion(d.reference)
        return false
    end
    if not core.ignoredDetector(d) then return end
    e.isDetected = false
    d.isPlayerDetected = false
    d.isPlayerHidden = true
    interop.clearSuspicion(d.reference)
    if config.debugMode then
        debugLog("Suppressed sneak detection from %s: %s",
            core.isCompanion(d) and "companion" or "blacklisted entity",
            d.reference and d.reference.id or "unknown")
    end
    return false   -- Stealth Overhaul (priority 1000) never sees it
end

local lastEvening

local function applyEveningLocks()
    if not config.enabled or not config.eveningLocks or not tes3.player then return end
    local hour = tes3.worldController.hour.value
    lastEvening = core.isEvening(hour)
    core.applyCellLocks(tes3.player.cell, hour)
end

-- a death in a loaded cell can leave a door we locked (the owner just died); refresh those cells
local function onDeath(e)
    if not config.enabled or not config.eveningLocks then return end
    local ref = e and (e.reference or (e.mobile and e.mobile.reference))
    if not ref or not ref.object or ref.object.objectType ~= tes3.objectType.npc then return end
    core.refreshLoadedCellLocks()
end

-- when opening hours start or end while the player is standing in a street or hall
local function onEveningTick()
    if not config.enabled or not config.eveningLocks or not tes3.worldController then return end
    local evening = core.isEvening(tes3.worldController.hour.value)
    if lastEvening ~= evening then applyEveningLocks() end
end

-- Only friendly actors that ignoredDetector allows: wild or hostile creatures are never hidden
-- here. Strangers are handled per check by onDetectSneak.
local function onCompanionSweep()
    if not (config.enabled and config.companionDetection) or tes3.menuMode() then return end
    local player = tes3.mobilePlayer
    if not player or not player.isSneaking then return end

    for mobile in tes3.iterate(player.friendlyActors or {}) do
        if core.ignoredDetector(mobile) then
            mobile.isPlayerDetected = false
            mobile.isPlayerHidden = true
            interop.clearSuspicion(mobile.reference)
        end
    end
end

-- the key with exactly its modifiers: K and Shift+K are different binds
local function pressed(bind, e)
    return bind ~= nil and bind.keyCode ~= nil and e.keyCode == bind.keyCode
        and (bind.isShiftDown == true) == (e.isShiftDown == true)
        and (bind.isAltDown == true) == (e.isAltDown == true)
        and (bind.isControlDown == true) == (e.isControlDown == true)
end

-- Shift+K (by default) on the door or container under the crosshair puts it on the Blacklist; Shift alone is
-- the run key, so Shift+activate blacklisted things the player only ran up to and opened
local function onBlacklistKeyDown(e)
    if not config.enabled or tes3ui.menuMode() or not pressed(config.blacklistKey, e) then return end
    local ref = tes3.getPlayerTarget()
    if ref and ref.object and core.lockable(ref.object) then addToBlacklist(ref) end
end

-- the steal-standing key, pressed while standing: take or open the owned thing under the crosshair
local function onStealKeyDown(e)
    if not (config.enabled and config.sneakToSteal) or not pressed(config.standingStealKey, e) then return end
    if tes3ui.menuMode() or core.isSneaking() then return end
    local ref = tes3.getPlayerTarget()
    if not (ref and core.isOwned(ref)) then return end
    core.stealing = true
    local ok, err = pcall(tes3.player.activate, tes3.player, ref)
    core.stealing = false
    if not ok then logInfo("[mwcriminal] steal standing failed: %s", tostring(err)) end
end

local function onInspectorKeyDown(e)
    if not config.enabled then return end
    if not pressed(config.inspectorKey, e) then return end

    local inspectorId = tes3ui.registerID("mwcriminal:DetectionInspector")
    local blacklistId = tes3ui.registerID("mwcriminal:BlacklistMenu")
    if tes3ui.findMenu(inspectorId) or tes3ui.findMenu(blacklistId) then
        inspectorUI.close()
    elseif not tes3ui.menuMode() then
        local standingKey = config.standingStealKey
        if standingKey and standingKey.keyCode == e.keyCode and not core.isSneaking() then return end
        inspectorUI.open()
    end
end

-- Essential Indicators: a locked door or container that is a crime to open uses the same red as
-- stealing (Essential Indicators' ownership color). A lock that is not a crime stays white. The
-- previous brownish-orange locked tint is not used. Crime is core.isOwned (no access, including a
-- faction thing left at rank -1 for a non-member) and the player does not have the key. In vanilla,
-- using the key is never a crime, so a lock whose key is on the player (core.hasKey: lockNode.key
-- in inventory or on a supported keyring) stays white even when the lock is owned.
local ei
local STEAL_RED = { 1.0, 0.1, 0.1, 1.0 }   -- Essential Indicators' default ownershipColor

local stealRGBA          -- read once per load: Essential Indicators' saved settings file
local function stealColor()
    if not stealRGBA then
        local c = mwse.loadConfig("Essential Indicators")
        local col = c and c.ownershipColor
        stealRGBA = (type(col) == "table" and type(col.r) == "number")
            and { col.r, col.g or 0.1, col.b or 0.1, col.a or 1.0 } or STEAL_RED
    end
    return stealRGBA[1], stealRGBA[2], stealRGBA[3], stealRGBA[4]
end

local function onTargetChanged(e)
    if not ei then return end
    local ref = e.current
    local t = ref and ref.object.objectType
    if config.enabled and config.lockedCrosshair and (t == tes3.objectType.door or t == tes3.objectType.container)
        and tes3.getLocked({ reference = ref }) then
        if core.isOwned(ref) and not core.hasKey(ref) then
            local r, g, b, a = stealColor()
            ei.registerColorOverride(r, g, b, a, NAME, 900)
        else
            -- white, so Essential Indicators' looser "has an NPC owner" check cannot leave a legal lock red
            ei.registerColorOverride(1.0, 1.0, 1.0, 1.0, NAME, 900)
        end
    else
        ei.deregisterColorOverride(NAME)
    end
end

-- ahead of Quick Loot (priority 0), which reads the owner once when it builds its menu for the target
local function onFactionTarget(e)
    if config.enabled and config.factionOwnership and e.current then core.fixFactionRank(e.current) end
end

local function onCellChanged(e)
    if core.invitedCell and not (e.cell and e.cell.id == core.invitedCell) then core.invitedCell = nil end
    if core.knockPass and not (e.cell and core.knockPass.cells[e.cell.id]) then core.knockPass = nil end
    cancelPendingKnock()
    if opener and e.previousCell == opener.cell then restoreOpener() end
    applyEveningLocks()
end

-- one MWSE.log line per switch that duplicates an original mod still switched on
local function warnOverlaps()
    local function on(name, key, installed)
        if not installed then return false end
        local c = mwse.loadConfig(name)
        if c == nil then return true end
        return c[key] == true
    end
    local checks = {
        { config.sneakToSteal, on("noAccidentalTheft", "enabled", lfs.fileexists("Data Files\\MWSE\\mods\\mer\\accidentalTheftProtection\\main.lua")), "Accidental Theft Protection" },
        { config.eveningLocks or config.knocking, on("abotDoor_Locks", "modEnabled", lfs.fileexists("Data Files\\MWSE\\mods\\abot\\Door Locks\\main.lua")), "abot Door Locks" },
    }
    local conflicts = {}
    for _, c in ipairs(checks) do
        if c[1] and c[2] then conflicts[#conflicts + 1] = c[3] end
    end
    if #conflicts > 0 then
        logInfo("[mwcriminal] Warning: enabled switches overlap mwcriminal: %s. Turn one off.",
            table.concat(conflicts, ", "))
    end
end

event.register(tes3.event.initialized, function()
    local function makeSound(id, file)
        local existing = tes3.getSound(id)
        if existing then return existing end
        return tes3.createObject({ objectType = tes3.objectType.sound, id = id, filename = file, volume = 1 })
    end
    -- our own knock: LockedDoor is the same rattle as a failed open, so it is not used as a fallback
    if tes3.getFileExists("Sound\\mwcriminal\\knock.wav") then
        knockSound = makeSound("mwcKnock", "mwcriminal\\knock.wav")
    end
    if not knockSound then knockSound = tes3.getSound("ab01KnockKnockSND") end
    if not knockSound and tes3.getFileExists("Sound\\abot\\knockdoor.wav") then
        knockSound = makeSound("ab01KnockKnockSND", "abot\\knockdoor.wav")
    end
    event.register(tes3.event.activate, onActivate, { priority = 9300 })
    event.register(tes3.event.uiActivated, onBookMenu, { filter = "MenuBook" })
    event.register(tes3.event.uiActivated, onBookMenu, { filter = "MenuScroll" })
    event.register(tes3.event.detectSneak, onDetectSneak, { priority = 2000 })
    event.register(tes3.event.cellChanged, onCellChanged)
    event.register(tes3.event.death, onDeath)
    event.register(tes3.event.activationTargetChanged, onFactionTarget, { priority = 1000 })
    core.wrapIntruder()                       -- an answered knock makes the player a guest Intruder leaves alone
    local ok, interop = pcall(require, "Essential Indicators.interop")
    if ok and type(interop) == "table" then
        ei = interop
        event.register(tes3.event.activationTargetChanged, onTargetChanged)
        -- a lock picked or opened in a menu (Modern Lockpicking) leaves the same target in view
        event.register(tes3.event.menuExit, function() onTargetChanged({ current = tes3.getPlayerTarget() }) end)
    end
    -- Modern Lockpicking opens a door as soon as its lock is picked: a loading door then loads the next cell. It asks
    -- its own shouldOpen() first, after the unlock, so answering no there leaves the door unlocked and shut.
    local okLock, lockController = pcall(require, "tauer.modern-lockpicking.services.locks.lockController")
    if okLock and type(lockController) == "table" and type(lockController.shouldOpen) == "function" then
        local shouldOpen = lockController.shouldOpen
        lockController.shouldOpen = function(ref, ...)
            if config.enabled and config.noLoadDoorOnPick and ref and ref.object
                and ref.object.objectType == tes3.objectType.door and ref.destination then
                return false
            end
            return shouldOpen(ref, ...)
        end
    end
    core.scrubHostileCompanionBlacklist()
    if core.scrubUnlockableBlacklist() > 0 then save() end
    core.rebuildDetectionPlugins()
    if config.enabled then warnOverlaps() end
end)
event.register("keyDown", function(e)
    onStealKeyDown(e)
    onInspectorKeyDown(e)
    onBlacklistKeyDown(e)
end)
event.register(tes3.event.loaded, function()
    opener = nil
    pcall(adoptSavedOpener)
    stealRGBA = nil
    core.invitedCell = nil
    core.knockPass = nil
    cancelPendingKnock()
    lastEvening = nil
    applyEveningLocks()
    timer.start({
        type = timer.simulate,
        duration = 0.35,
        iterations = -1,
        callback = onCompanionSweep,
    })
    timer.start({
        type = timer.simulate,
        duration = 1,
        iterations = -1,
        callback = onEveningTick,
    })
end)
event.register(tes3.event.modConfigReady, function() require("mwcriminal.mcm") end)
-- the Mod Config menu closed: the listed plugins may have changed
event.register("mwcriminal:changed", function() core.rebuildDetectionPlugins() end)
