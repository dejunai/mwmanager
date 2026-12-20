"""mwcriminal: sneaking, theft and door locks, run under LuaJIT against stubbed MWSE."""
import os
import subprocess

import pytest


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
MODS = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite")
pytestmark = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")

HARNESS = r'''
handlers, sounds, soundAt, notices, boxes, added, crimes, timers, logs, createdSounds = {}, {}, {}, {}, {}, {}, {}, {}, {}, {}
legacyConfigs, installed = {}, {}
local shift = false
heldKey = nil                                           -- the key the stub input controller holds down
local saved
mwse = {
  loadConfig = function(name, defaults)
    if name ~= "mwcriminal" then return legacyConfigs[name] end
    if not defaults then return nil end
    local c = {}
    for k, v in pairs(defaults) do c[k] = v end
    c.blacklist = {}
    return c
  end,
  saveConfig = function(name, c) saved = c end,
  log = function(fmt, ...) logs[#logs + 1] = string.format(fmt, ...) end,
  Logger = { new = function()
    return { outputFile = true, info = function(_, fmt, ...) logs[#logs + 1] = string.format(fmt, ...) end }
  end },
}
lfs = { fileexists = function(path) return installed[path] == true end }
local V = {}
V.__index = V
function vec(x, y, z) return setmetatable({ x = x, y = y, z = z }, V) end
function V:copy() return vec(self.x, self.y, self.z) end
function V:distance(o) return math.sqrt((self.x - o.x) ^ 2 + (self.y - o.y) ^ 2 + (self.z - o.z) ^ 2) end
V.__add = function(a, b) return vec(a.x + b.x, a.y + b.y, a.z + b.z) end
V.__mul = function(a, s) return vec(a.x * s, a.y * s, a.z * s) end
local inventory = {}
tes3 = {
  scanCode = { k = 37, lCtrl = 29 },
  objectType = { door = 1, npc = 2, container = 3, book = 4, faction = 5, creature = 6, sound = 7, miscItem = 8 },
  bookType = { book = 0, scroll = 1 },
  actorType = { creature = 1, npc = 2 },
  aiPackage = { follow = 3, escort = 2 },
  crimeType = { theft = 5 },
  event = setmetatable({}, { __index = function(_, k) return k end }),
  player = { object = { inventory = { contains = function(_, id) return inventory[id] end }, reputation = 0 }, position = vec(10, 10, 0) },
  mobilePlayer = { isSneaking = false, friendlyActors = {}, speechcraft = { current = 0 },
    personality = { current = 0 }, bounty = 0 },
  iterate = function(list)
    local index = 0
    return function() index = index + 1; return list[index] end
  end,
  menuMode = function() return false end,
  findActorsInProximity = function() return {} end,
  worldController = { hour = { value = 12 }, daysPassed = 1,
    inputController = { isShiftDown = function() return shift end,
      isKeyDown = function(_, code) return code == heldKey end } },
  refs = {},
  getLocked = function(p) return p.reference.locked == true end,
  lock = function(p)
    local r = p.reference
    r.locked, r.level = true, p.level
    r.lockNode = r.lockNode or {}
    r.lockNode.level = p.level
  end,
  unlock = function(p) p.reference.locked = false end,
  getOwner = function(p) return p.reference.owner end,
  hasOwnershipAccess = function(p) return not p.target.owner or p.target.access == true end,
  objects = {},
  getReference = function(id) return tes3.refs[id] end,
  getObject = function(id)
    if not id then return nil end
    return tes3.objects[id] or tes3.objects[tostring(id):lower()]
  end,
  playSound = function(p)
    local s = p.sound
    sounds[#sounds + 1] = (type(s) == "table" and s.id) or s
    soundAt[#soundAt + 1] = p.reference
  end,
  addItem = function(p) added[#added + 1] = p; return p.count or 1 end,   -- MWSE returns the count added
  setItemIsStolen = function() end,
  triggerCrime = function(p) crimes[#crimes + 1] = p end,
  makeSafeObjectHandle = function(r) return { valid = function() return true end, getObject = function() return r end } end,
  getSound = function(id) return createdSounds[id] end,
  getFileExists = function(path)
    path = path:gsub("/", "\\"):lower()
    return path == "sound\\mwcriminal\\knock.wav"
  end,
  createObject = function(p)
    local obj = { id = p.id, filename = p.filename }
    createdSounds[p.id] = obj
    return obj
  end,
  positionCell = function(p)
    p.reference.position = p.position
    if p.cell then p.reference.cell = p.cell end
    if p.orientation then
      local z = p.orientation[3] or p.orientation.z
      if z then p.reference.facing = z end
    end
  end,
  messageBox = function(fmt, ...) boxes[#boxes + 1] = string.format(fmt, ...) end,
}
timer = {
  simulate = "simulate",
  start = function(value)
    value.cancel = function(self) self.cancelled = true end
    timers[#timers + 1] = value
    return value
  end,
}
tes3ui = {
  showNotifyMenu = function(s) notices[#notices + 1] = s end,
  getPalette = function() return "red" end,
  registerID = function(id) return id end,
  findMenu = function() return nil end,
  menuMode = function() return false end,
}
event = { register = function(name, fn, opts) handlers[name .. (opts and opts.filter or "")] = fn end }
eiColor, eiRgb = nil, nil
package.preload["Essential Indicators.interop"] = function()
  return { registerColorOverride = function(r, g, b, a, id) eiColor, eiRgb = id, {r, g, b, a} end,
           deregisterColorOverride = function(id) if eiColor == id then eiColor, eiRgb = nil, nil end end }
end
package.preload["AttendMeMWSE.followers"] = function()
  return { isFollower = function(ref) return ref.data and ref.data.attendMe == true end }
end
package.path = [[MODS\?.lua;]] .. package.path
require("mwcriminal.main")
handlers.initialized()
config = require("mwcriminal.config")
config.enabled = true
for _, k in ipairs({ "sneakToSteal", "readStanding", "plainPaper", "companionDetection", "interiorExit",
    "sneakToPick", "eveningLocks", "knocking" }) do config[k] = true end

function cell(id, interior, actors, name)
  local c = { id = id, isInterior = interior, isOrBehavesAsExterior = not interior,
    name = interior and id or nil, displayName = name or id, actors = actors or {} }
  function c:iterateReferences()
    local i = 0
    return function() i = i + 1; return self.actors[i] end
  end
  return c
end
function npc(id, opts)
  opts = opts or {}
  local obj = { id = id, name = opts.name or id, objectType = tes3.objectType.npc, class = { id = opts.class or "commoner" },
    disposition = opts.disposition or 50, aiConfig = { fight = opts.fight or 30 }, faction = opts.faction }
  local r = { object = obj, baseObject = obj, position = vec(100, 0, 0), facing = 0, isDead = opts.dead }
  tes3.refs[id] = r
  return r
end
local town = cell("Balmora", false, {}, "Balmora")
tes3.player.cell = town
function door(dest, opts)
  opts = opts or {}
  return { object = { id = "door", objectType = tes3.objectType.door, script = opts.script }, cell = opts.from or town,
    destination = { cell = dest, marker = { position = vec(0, 0, 0), forwardDirection = vec(0, 1, 0), facing = 0 } },
    owner = opts.owner, access = opts.access, locked = opts.locked, data = {}, position = vec(0, 0, 0),
    lockNode = opts.key and { key = { id = opts.key } } or nil }
end
local itemSeq = 0
function item(type, opts)
  opts = opts or {}
  itemSeq = itemSeq + 1
  -- unique default ids: plainpaper caches the blank-sheet result per book id
  return { object = { id = opts.id or ("thing_" .. itemSeq), name = "Thing", objectType = type, type = opts.bookType, text = opts.text,
    value = 5 }, owner = opts.owner, cell = town, position = vec(0, 0, 0), data = {}, itemData = "data",
    delete = function(self) self.deleted = true end }
end
function activate(target) return handlers.activate({ target = target, activator = tes3.player }) end
function hour(h) tes3.worldController.hour.value = h end
function sneak(on) tes3.mobilePlayer.isSneaking = on end
_rand = 0
math.random = function() return _rand end
function setRand(v) _rand = v end
function setShift(on) shift = on end
function check(ok, message) if not ok then error(message, 2) end end
function reset() sounds, soundAt, notices, boxes, added, crimes = {}, {}, {}, {}, {}, {} end
function fireKnock()
  for i = #timers, 1, -1 do
    local t = timers[i]
    if t.duration == 3 and t.type == timer.simulate and not t.cancelled and t.callback then
      t.cancelled = true
      t.callback()
      return t
    end
  end
end
'''


def run(body):
    script = HARNESS.replace("MODS", MODS) + body + '\nprint("ok")\n'
    out = subprocess.run([LUAJIT, "-"], input=script, capture_output=True, text=True, cwd=ROOT)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr


def run_config(body, stored_config, paper_config="nil", patches_config="nil"):
    prelude = r'''
local storedConfig = STORED_CONFIG
local paperConfig = PAPER_CONFIG
local patchesConfig = PATCHES_CONFIG
local saved
local legacy = {
  enabled = true,
  includeCreatures = false,
  includeEscorts = false,
  blacklistAllCreatures = false,
  blacklist = { ["Custom_NPC"] = true },
  inspectorKey = { keyCode = 12, isShiftDown = true, isAltDown = false, isControlDown = true },
  debugMode = true,
}
tes3 = { scanCode = { k = 37, lCtrl = 29 } }
mwse = {
  loadConfig = function(name, defaults)
    if name == "mwcriminal" then
      if not defaults then return storedConfig end
      local config = {}
      for key, value in pairs(defaults) do config[key] = value end
      for key, value in pairs(storedConfig or {}) do config[key] = value end
      return config
    end
    if name == "mwcompanionsneak" then return legacy end
    if name == "mwplainpaperfix" then return paperConfig end
    if name == "mwpluginpatches" then return patchesConfig end
    return nil
  end,
  saveConfig = function(name, config) saved = config end,
}
lfs = { fileexists = function() return storedConfig ~= nil end }
package.path = [[MODS\?.lua;]] .. package.path
function check(ok, message) if not ok then error(message, 2) end end
'''
    script = (prelude.replace("STORED_CONFIG", stored_config).replace("PAPER_CONFIG", paper_config)
              .replace("PATCHES_CONFIG", patches_config)
              .replace("MODS", MODS) + body + '\nprint("ok")\n')
    out = subprocess.run([LUAJIT, "-"], input=script, capture_output=True, text=True, cwd=ROOT)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr


def test_overlap_warnings_require_installed_mods():
    run(r'''
legacyConfigs.noAccidentalTheft = { enabled = true }
legacyConfigs.abotDoor_Locks = { modEnabled = true }
handlers.initialized()
check(#logs == 0, "orphaned configs must not produce warnings")
installed["Data Files\\MWSE\\mods\\mer\\accidentalTheftProtection\\main.lua"] = true
installed["Data Files\\MWSE\\mods\\abot\\Door Locks\\main.lua"] = true
handlers.initialized()
local text = table.concat(logs, "\n")
check(text:find("Accidental Theft Protection", 1, true), "installed theft mod must warn")
check(text:find("abot Door Locks", 1, true), "installed door mod must warn")
logs = {}
legacyConfigs.noAccidentalTheft.enabled = false
legacyConfigs.abotDoor_Locks.modEnabled = false
handlers.initialized()
check(#logs == 0, "disabled installed mods must not warn")
''')


def test_exits_keys_and_sneak_to_pick():
    run(r'''
local home = cell("Balmora, Home", true)
local exit = door(town, { from = home, locked = true })
check(activate(exit) == nil and not exit.locked, "locked exit to the exterior is unlocked and passes")
config.knocking = false
local locked = door(cell("Balmora, Tomb", true), { locked = true })
check(activate(locked) == false and sounds[1] == "LockedDoor", "standing at a locked door plays the locked sound")
check(#notices == 0, "no notice unless switched on")
config.lockedNotification = true; reset()
activate(locked)
check(sounds[1] == "LockedDoor", "locked sound still plays when the notice is on")
check(notices[1] == "The door is locked.", "optional notice for players without sound")
local keyed = door(cell("Balmora, Tomb", true), { locked = true, key = "tomb_key" })
inventory.tomb_key = true
check(activate(keyed) == nil, "the key holder passes standing")
sneak(true)
check(activate(locked) == nil, "sneaking passes to the lockpicking")
sneak(false); reset()
local chest = item(tes3.objectType.container); chest.locked = true
check(activate(chest) == false and sounds[1] == "LockedChest", "locked containers need sneaking too")
''')


def test_owned_doors_allow_keys_without_sneaking():
    run(r'''
local owner = npc("house_owner")
local home = cell("Balmora, House", true)
config.knocking = false
inventory.house_key = true
local locked = door(home, { owner = owner.object, locked = true, key = "house_key" })
check(activate(locked) == nil and #sounds == 0, "standing key holder passes an owned locked door")
local unlocked = door(home, { owner = owner.object, key = "house_key" })
config.eveningLocks = false
check(activate(unlocked) == nil and not unlocked.locked, "standing key holder passes an owned unlocked door")
inventory.house_key = nil
local missing = door(home, { owner = owner.object, locked = true, key = "house_key" })
check(activate(missing) == false, "an owned locked door still requires sneaking without its key")
reset()
inventory.g7_inventory_keys = true
tes3.refs.g7_container_KEYS = { object = { inventory = { contains = function(_, id) return id == "house_key" end } } }
check(activate(missing) == nil and #sounds == 0, "a key in the keyring also permits standing")
''')


def test_evening_locks():
    run(r'''
local owner = npc("hlaalo")
local inside = cell("Balmora, Hlaalo House", true, { owner })
local home = door(inside, { owner = owner.object })
hour(12)
check(activate(home) == nil and not home.locked, "home is open by day with its owner inside")
hour(23)
check(activate(home) == false and home.locked and home.level == 38, "home locks in the evening (too late for a knock)")
fireKnock()
check(home.locked and boxes[1] == "There is no response.", "a night knock gets no answer after the wait")
check(home.data.mwcriminalLocked, "mwcriminal remembers its own lock")
hour(9)
check(activate(home) == nil and not home.locked and not home.data.mwcriminalLocked, "its own lock is removed by day")

-- PrisonMarker is a door with a destination; a lock on it (no 3D) crashed every save that loaded it (2026-11-30)
local office = cell("Balmora, Census Office", true, { npc("clerk") })
local prison = door(office, {})
prison.object.id = "PrisonMarker"
prison.object.isLocationMarker = true
local front = door(office, {})
hour(23)
activate(prison)
check(not prison.locked, "a location marker door is never evening-locked")
prison.data.mwcriminalLocked = true      -- a save from before the fix: our old mark is on it
local unlocks, realUnlock = 0, tes3.unlock
tes3.unlock = function(p) if p.reference == prison then unlocks = unlocks + 1 end return realUnlock(p) end
hour(9)
activate(prison)
check(unlocks == 0, "nor unlocked: an unlock leaves a lock node, which the save keeps")
tes3.unlock = realUnlock
hour(23)
check(activate(front) == false and front.locked, "an ordinary door into the same office still locks")
hour(9)
activate(front)

local away = npc("traveller")
local empty = door(cell("Balmora, Traveller House", true), { owner = away.object })
hour(12)
check(activate(empty) == false and empty.locked, "empty home of a living owner who is elsewhere is locked by day")
fireKnock()

local corpse = npc("victim", { dead = true })
local deadHome = door(cell("Balmora, Victim House", true), { owner = corpse.object, locked = true })
hour(21)
config.knocking = false
activate(deadHome)
check(deadHome.locked and not deadHome.data.mwcriminalLocked, "a plugin lock on a dead owner's door is left alone")
local oursDead = door(cell("Balmora, Victim House Two", true), { owner = corpse.object, locked = true })
oursDead.data.mwcriminalLocked = true
check(activate(oursDead) == nil and not oursDead.locked and not oursDead.data.mwcriminalLocked,
  "a lock mwcriminal placed on a dead owner's door is removed")

tes3.player.data = {}
local wiped = cell("Balmora, Wiped House", true, { npc("w1", { dead = true }), npc("w2", { dead = true }) })
local wipedDoor = door(wiped)
hour(23)
check(activate(wipedDoor) == nil and not wipedDoor.locked, "no owner on the door, everyone inside dead: it is not night-locked")
local wipedPlugin = door(wiped, { locked = true })
activate(wipedPlugin)
check(wipedPlugin.locked and not wipedPlugin.data.mwcriminalLocked, "an ESP lock on a dead household is left alone")
local wipedOurs = door(wiped, { locked = true })
wipedOurs.data.mwcriminalLocked = true
check(activate(wipedOurs) == nil and not wipedOurs.locked and not wipedOurs.data.mwcriminalLocked,
  "mwcriminal's own lock on a dead household is removed")
wiped.actors = {}                            -- the interior is no longer in memory
local later = door(wiped)
check(activate(later) == nil and not later.locked, "remembered once seen: still not night-locked")
config.knocking = true
local lived = door(cell("Balmora, Lived House", true, { npc("l1", { dead = true }), npc("l2") }))
check(activate(lived) == false and lived.locked, "one resident still alive: it locks")
fireKnock()
tes3.player.data = nil
hour(21)

local guild = { objectType = tes3.objectType.faction }
local hall = door(cell("Balmora, Guild of Fighters", true, { npc("smith") }), { owner = guild, access = true, locked = true })
activate(hall)
fireKnock()
check(not hall.locked, "faction houses open to members")

local pub = door(cell("Balmora, Eight Plates", true, { npc("pub", { class = "Publican" }) }))
hour(23)
check(activate(pub) == nil and not pub.locked, "public places never lock")

local vacant = door(cell("Balmora, Vacant Shack", true))
check(activate(vacant) == nil and not vacant.locked, "empty unowned interior stays open")

local plugin = door(cell("Balmora, Quiet House", true, { npc("resident") }), { locked = true })
hour(12)
config.knocking = false
activate(plugin)
check(plugin.locked, "a plugin's lock is never removed by the daytime rule")
config.knocking = true

local scripted = door(cell("Balmora, Quest House", true, { npc("q") }), { script = {} })
hour(21)
check(activate(scripted) == nil and not scripted.locked, "scripted doors are left to their script")

local cellar = door(cell("Balmora, Home: Cellar", true, { npc("c") }), { from = cell("Balmora, Home", true) })
check(activate(cellar) == nil and not cellar.locked, "doors inside a home never lock the player in")

local wild = door(cell("Bandit Cave", true, { npc("bandit") }), { from = cell(nil, false, {}, nil) })
check(activate(wild) == nil and not wild.locked, "wilderness interiors aren't anyone's home")
''')


def test_evening_locks_follow_intruder():
    # Intruder turns the people inside hostile where it calls entering trespassing; those doors now lock
    run(r'''
local core = require("mwcriminal.core")
local rule = { blacklist = { ["Vivec, Guild Tower"] = true }, startTrespass = 23, endTrespass = 6 }
core.intruder = { match = function(id) return id:find("Tower", 1, true) ~= nil end, config = rule }

local hallTower = door(cell("Vivec, Hall Tower", true, { npc("mage") }))   -- "hall": public to mwcriminal alone
hour(23)
check(activate(hallTower) == nil and not hallTower.locked,
  "passthrough off: a public-named place stays open even if Intruder would call it private")

config.useIntruderHours = true
hour(21)
check(activate(hallTower) == nil and not hallTower.locked, "before Intruder's hours a public-named place stays open")
hour(23)
check(activate(hallTower) == false and hallTower.locked,
  "passthrough on: locked exactly when Intruder would call entering trespassing")
hour(9)
check(activate(hallTower) == nil and not hallTower.locked, "and opened again by day")

hour(23)
local guild = door(cell("Vivec, Guild Tower", true, { npc("g") }))
check(activate(guild) == nil and not guild.locked, "Intruder's blacklist keeps a place open")
local inner = door(cell("Vivec, Mage Tower", true, { npc("m") }), { from = cell("Vivec, Home", true) })
check(activate(inner) == nil and not inner.locked, "never locks the player in a home, even where Intruder would")
local owner = npc("ra'virr")
local mine = door(cell("Vivec, Ra'Virr Tower", true, { owner }), { owner = owner.object, access = true })
check(activate(mine) == false and mine.locked, "passthrough on: access does not override Intruder's trespass lock")
config.useIntruderHours = false
local accessOff = door(cell("Vivec, Ra'Virr Tower Two", true, { owner }), { owner = owner.object, access = true })
check(activate(accessOff) == nil and not accessOff.locked, "passthrough off: access still opens it")

-- "Lock doors on Intruder's hours": its trespass hours replace ours (23-6 locks 23:00 to 07:00)
config.openHour, config.closeHour = 7, 19
local o, c = core.lockHours()
check(o == 7 and c == 19 and core.isEvening(20), "switch off: mwcriminal's own hours")
config.useIntruderHours = true
o, c = core.lockHours()
check(o == 7 and c == 23 and not core.isEvening(20) and core.isEvening(23) and core.isEvening(6.5)
  and not core.isEvening(7), "switch on: locked from Intruder's start until the hour after its end")
rule.endTrespass = 5
check((core.lockHours()) == 6, "its live settings: a changed end applies at once")
rule.endTrespass = 6

core.intruder = false                                 -- Intruder not installed: mwcriminal's own rule only
o, c = core.lockHours()
check(o == 7 and c == 19 and not core.usingIntruderHours(), "switch on but no Intruder: mwcriminal's own hours")
config.useIntruderHours = false
local plain = door(cell("Vivec, Hall Tower Two", true, { npc("x") }))
check(activate(plain) == nil and not plain.locked, "without Intruder a public-named place is left open")
hour(9)
''')


def test_lock_blacklist_refresh_and_intruder_passthrough():
    run(r"""
local core = require("mwcriminal.core")
local function blacklistKey(ref)
  tes3.getPlayerTarget = function() return ref end
  handlers.keyDown({ keyCode = tes3.scanCode.k, isShiftDown = true })
end
config.knocking = false

-- a blacklisted unowned shop door is not locked at night (it would lock without the blacklist)
local shop = cell("Balmora, Unowned Shop", true, { npc("clerk") })
local shopDoor = door(shop)
hour(23)
check(activate(shopDoor) == false and shopDoor.locked and shopDoor.data.mwcriminalLocked,
  "fallback: an unowned occupied shop locks at night")
blacklistKey(shopDoor)
check(not shopDoor.locked and not shopDoor.data.mwcriminalLocked,
  "adding to the blacklist unlocks a lock mwcriminal placed, at once")
local refKey
for k in pairs(config.blacklist) do if k:find("^ref:") then refKey = k end end
check(refKey ~= nil, "the shop door was stored under a ref: key")

-- already flagged, then listed under an obj: key: the cell-load path unlocks it
local flagged = door(shop)
flagged.object.id = "Ex_De_Shack_Door"
flagged.locked = true
flagged.data.mwcriminalLocked = true
config.blacklist["obj:ex_de_shack_door"] = "Door"
town.actors = { flagged }
tes3.getActiveCells = function() return { town } end
tes3.player.cell = town
handlers.cellChanged({ cell = town })
check(not flagged.locked and not flagged.data.mwcriminalLocked,
  "cell-load path: a saved mwcriminalLocked blacklisted door unlocks and the flag clears")

-- an ESP lock without the flag stays locked (and is not made legal to pick)
local esp = door(shop, { locked = true })
esp.object.id = "Ex_De_Shack_Door"
check(core.isBlacklisted(esp), "the obj: key also matches this placed door")
hour(23)
activate(esp)
check(esp.locked and not esp.data.mwcriminalLocked, "an ESP lock without the flag stays locked")
check(activate(esp) == false, "a blacklisted ESP lock is not made legal to pick")
sneak(true)
check(activate(esp) == nil and esp.locked, "sneaking still reaches lockpicking on a blacklisted ESP lock")
sneak(false)

-- removing the entry relocks the shop door if the rule still says lock
config.blacklist[refKey] = nil
core.refreshLoadedCellLocks()
-- shopDoor is not in town.actors; apply the door itself after the list change
core.applyEveningDoor(shopDoor, tes3.worldController.hour.value)
check(shopDoor.locked and shopDoor.data.mwcriminalLocked,
  "removing the blacklist entry relocks the door if the evening rule still says lock")
town.actors = { shopDoor }
config.blacklist[refKey] = "shop"
core.refreshLoadedCellLocks()
check(not shopDoor.locked and not shopDoor.data.mwcriminalLocked,
  "refresh on the loaded cells unlocks a blacklisted door we had locked")
config.blacklist = {}
tes3.getActiveCells = nil
tes3.player.cell = town

-- Intruder present, passthrough on: lock exactly when trespass is true
local rule = { blacklist = {}, startTrespass = 23, endTrespass = 6 }
core.intruder = { match = function(id) return id:find("Shack", 1, true) ~= nil end, config = rule }
config.useIntruderHours = true
local mineShack = cell("Abaesen-Pulu Egg Mine, Shack", true)
local shackDoor = door(mineShack)
shackDoor.object.id = "Ex_De_Shack_Door"
hour(23)
check(core.intruderTrespass(mineShack, 23) == true, "Intruder's check calls entering the mine shack trespassing")
check(activate(shackDoor) == false and shackDoor.locked and shackDoor.data.mwcriminalLocked,
  "passthrough on: trespassing true locks, even when SKIP_NAMES would have left a mine open")
hour(12)
check(core.intruderTrespass(mineShack, 12) == false, "by day Intruder does not call it trespassing")
core.applyEveningDoor(shackDoor, 12)
check(not shackDoor.locked and not shackDoor.data.mwcriminalLocked, "passthrough on: trespassing false unlocks our lock")
hour(23)
core.applyEveningDoor(shackDoor, 23)
check(shackDoor.locked, "night again: trespassing true locks")
blacklistKey(shackDoor)
check(not shackDoor.locked and not shackDoor.data.mwcriminalLocked,
  "a blacklisted door does not lock even if Intruder would call entering trespassing")

-- passthrough off, Intruder still present: own SKIP_NAMES rule, no trespass overlay
config.useIntruderHours = false
config.blacklist = {}
local mine2 = door(cell("Abaesen-Pulu Egg Mine, Shack Two", true))
hour(23)
check(activate(mine2) == nil and not mine2.locked,
  "passthrough off: SKIP_NAMES mine is not locked, even if Intruder would match Shack")
local home = door(cell("Balmora, Some House", true, { npc("owner") }))
check(activate(home) == false and home.locked, "passthrough off: mwcriminal's own evening rule still locks a home")

-- Intruder absent: same own-rule fallback
core.intruder = false
config.useIntruderHours = true   -- switch on but no rule to read
check(core.usingIntruderHours() == false, "the switch does nothing without Intruder's rule")
local home2 = door(cell("Balmora, Other House", true, { npc("owner2") }))
check(activate(home2) == false and home2.locked, "Intruder absent: the previous evening-lock rules apply")
config.useIntruderHours = false
""")




def test_dead_owner_does_not_night_lock():
    run(r"""
local core = require("mwcriminal.core")
config.knocking = false

-- Intruder passthrough on: a Shack still must not lock if the household is dead (Foryn Gilnith)
local rule = { blacklist = {}, startTrespass = 23, endTrespass = 6 }
core.intruder = { match = function(id) return id:find("Shack", 1, true) ~= nil end, config = rule }
config.useIntruderHours = true
local foryn = npc("foryn gilnith", { dead = true })
local shack = cell("Seyda Neen, Foryn Gilnith's Shack", true, { foryn })
local shackDoor = door(shack)
shackDoor.object.id = "Ex_De_Shack_Door"
hour(23)
check(core.intruderTrespass(shack, 23) == true, "Intruder would call entering the shack trespassing")
check(core.nightLockOwnerGone(shackDoor) == true, "the unowned door's destination household is dead")
check(activate(shackDoor) == nil and not shackDoor.locked,
  "passthrough on: a dead household is not night-locked, even when Intruder would match Shack")
local flagged = door(shack, { locked = true })
flagged.data.mwcriminalLocked = true
check(activate(flagged) == nil and not flagged.locked and not flagged.data.mwcriminalLocked,
  "passthrough on: a lock we placed is removed when the owner is dead")
local esp = door(shack, { locked = true })
activate(esp)
check(esp.locked and not esp.data.mwcriminalLocked, "passthrough on: an ESP lock is left alone")

-- living resident still locks under Intruder
local living = npc("fine-mouth")
local liveShack = cell("Seyda Neen, Fine-Mouth's Shack", true, { living })
local liveDoor = door(liveShack)
hour(23)
check(activate(liveDoor) == false and liveDoor.locked and liveDoor.data.mwcriminalLocked,
  "passthrough on: a living resident's shack still locks when Intruder would call it trespassing")

-- door-owned NPC: disabled or deleted counts as gone
config.useIntruderHours = false
local gone = npc("gone_owner")
gone.disabled = true
local disabledDoor = door(cell("Balmora, Disabled House", true, { gone }), { owner = gone.object })
hour(23)
check(activate(disabledDoor) == nil and not disabledDoor.locked, "a disabled owner does not night-lock the door")
gone.disabled = false
gone.deleted = true
local deletedDoor = door(cell("Balmora, Deleted House", true, { gone }), { owner = gone.object })
check(activate(deletedDoor) == nil and not deletedDoor.locked, "a deleted owner does not night-lock the door")
gone.deleted = false

-- faction: skip only when no living member is in the loaded destination
local guild = { objectType = tes3.objectType.faction }
local deadMember = npc("dead_member", { dead = true })
deadMember.object.faction = guild
local liveMember = npc("live_member")
liveMember.object.faction = guild
local hallLive = cell("Balmora, Fighter Storage", true, { liveMember, deadMember })
tes3.getActiveCells = function() return { town, hallLive } end
local hallDoor = door(hallLive, { owner = guild })
hour(23)
check(activate(hallDoor) == false and hallDoor.locked, "a faction door still locks while a living member is inside")
local hallDead = cell("Balmora, Fighter Storage Two", true, { deadMember })
tes3.getActiveCells = function() return { town, hallDead } end
local vacant = door(hallDead, { owner = guild })
check(activate(vacant) == nil and not vacant.locked, "a faction door is not night-locked when no living member is in the loaded dest")

-- death event: refresh loaded cells and drop our lock
local host = npc("soon_dead")
local house = cell("Balmora, Soon Dead House", true, { host })
local houseDoor = door(house, { owner = host.object })
hour(23)
check(activate(houseDoor) == false and houseDoor.data.mwcriminalLocked, "the door is night-locked while the owner lives")
town.actors = { houseDoor }
tes3.player.cell = town
tes3.getActiveCells = function() return { town } end
host.isDead = true
handlers.death({ reference = host })
check(not houseDoor.locked and not houseDoor.data.mwcriminalLocked,
  "a death event unlocks a lock we placed on a door in a loaded cell")
tes3.getActiveCells = nil
tes3.player.cell = town
config.useIntruderHours = false
core.intruder = false
""")




def test_evening_locks_interior_to_interior():
    run(r'''
local keeper = npc("jobasha")
local shop = cell("Vivec, Jobasha's Rare Books", true, { keeper })
local hall = cell("Vivec, Foreign Quarter Lower Waistworks", true)
local shopDoor = door(shop, { from = hall })
hour(21)
check(activate(shopDoor) == false and shopDoor.locked, "a waistworks shop door locks after hours")
fireKnock()
hour(8)
check(activate(shopDoor) == nil and not shopDoor.locked, "the same door unlocks in the morning")

local saved = config.publicNames
config.publicNames = { "tavern", "inn" }
local canal = cell("Vivec, St. Delyn Canalworks", true)
local canalDoor = door(cell("Vivec, St. Delyn Trader", true, { npc("trader") }), { from = canal })
hour(21)
check(activate(canalDoor) == false and canalDoor.locked, "a canalworks shop door locks even if the word is missing from publicNames")
fireKnock()
config.publicNames = saved

local exitDoor = door(hall, { from = shop })
hour(21)
check(activate(exitDoor) == nil and not exitDoor.locked, "the door back to the waistworks is not locked")

-- Never locked inside: a plain lock opens, a key or scripted (jail, quest) lock stays
local inside = cell("Balmora, Some Cellar", true)
local plainExit = door(town, { from = inside, locked = true })
activate(plainExit)
check(not plainExit.locked, "a plain locked exit opens from inside")
local jail = door(town, { from = inside, locked = true, key = "jail_key" })
activate(jail)
check(jail.locked, "an exit that needs a key stays locked")
local scripted = door(town, { from = inside, locked = true, script = { id = "questDoor" } })
activate(scripted)
check(scripted.locked, "an exit with its own script stays locked")

local unseen = cell("Vivec, Unvisited Shop", true)
local unseenDoor = door(unseen, { from = hall })
tes3.getActiveCells = function() return { hall } end
tes3.player.cell = hall
hour(21)
check(activate(unseenDoor) == false and unseenDoor.locked, "an unowned shop whose NPCs are not loaded still locks after hours")
fireKnock()
tes3.getActiveCells = nil
tes3.player.cell = town

local keeper2 = npc("simine")
local scanShop = cell("Vivec, Simine Fralinie: Bookeller", true, { keeper2 })
local scanDoor = door(scanShop, { from = hall })
hall.actors = { scanDoor }
tes3.player.cell = hall
hour(21)
handlers.cellChanged({ cell = hall })
check(scanDoor.locked and scanDoor.data.mwcriminalLocked, "entering the waistworks locks shop doors without activating them")

local back = door(hall, { from = scanShop })
scanShop.actors = { back }
tes3.player.cell = scanShop
handlers.cellChanged({ cell = scanShop })
check(not back.locked, "entering the shop does not lock the door back to the hall")
tes3.player.cell = town

local under = cell("Vivec, Telvanni Underworks", true)
local canalHall = cell("Vivec, Telvanni Canalworks", true, { npc("beggar") })
local trap = door(canalHall, { from = under })
trap.object.id = "Velothi_Sewer_Door"
trap.object.name = "Trapdoor"
trap.object.mesh = "f\\Velothi_Sewer_Door.NIF"
hour(21)
check(activate(trap) == nil and not trap.locked, "underworks trapdoors to the canalworks stay unlocked")

local hallDoor = door(canalHall, { from = under })
hallDoor.object.id = "in_velothismall_ndoor_01"
hallDoor.object.name = "Wooden Door"
check(activate(hallDoor) == nil and not hallDoor.locked, "a plain door into a canalworks is not evening-locked")

local leftover = door(canalHall, { from = under, locked = true })
leftover.object.id = "Velothi_Sewer_Door"
leftover.object.name = "Trapdoor"
leftover.data.mwcriminalLocked = true
under.actors = { leftover }
tes3.player.cell = under
handlers.cellChanged({ cell = under })
check(not leftover.locked and not leftover.data.mwcriminalLocked, "mwcriminal releases its own lock on a trapdoor it no longer manages")

local pluginTrap = door(canalHall, { from = under, locked = true })
pluginTrap.object.id = "Velothi_Sewer_Door"
pluginTrap.object.name = "Trapdoor"
under.actors = { pluginTrap }
handlers.cellChanged({ cell = under })
check(pluginTrap.locked and not pluginTrap.data.mwcriminalLocked, "a plugin lock on a trapdoor is left alone")

local homeDest = cell("Vivec, Some House", true, { npc("resident") })
local ladder = door(homeDest, { from = hall })
ladder.object.id = "in_redoran_ladder_01"
ladder.object.name = "Ladder"
ladder.object.mesh = "i\\In_redoran_ladder_01.NIF"
check(activate(ladder) == nil and not ladder.locked, "a ladder is never evening-locked, even into a home")
tes3.player.cell = town
''')


def test_knocking_moves_the_opener():
    run(r'''
local host = npc("host", { name = "Host" })
local house = door(cell("Balmora, Host House", true, { host }))
host.object.disposition = 50
hour(20)
check(activate(house) == false and house.locked, "the knock waits before anyone opens")
check(sounds[1] == "mwcKnock" and soundAt[1] == house, "the mwcriminal knock plays at the door at once")
check(#notices == 0 and #boxes == 0, "no answer yet")
check(timers[#timers].duration == 3 and timers[#timers].type == timer.simulate, "the wait is 3 s of game time")
fireKnock()
check(not house.locked, "a willing resident opens the door")
check(notices[1] == "Host opens the door.", "the opener is named")
check(host.position.y == 192 and math.abs(host.facing) > 3, "the opener stands back from the door, facing the player")
check(tes3.player.cell == house.destination.cell, "a successful knock takes the player inside")
check(tes3.player.position.x == 0 and tes3.player.position.y == 0, "the player arrives at the destination marker")
local core = require("mwcriminal.core")
check(core.invitedCell == "Balmora, Host House", "let in by a knock: a guest Intruder leaves alone")
handlers.cellChanged({ cell = house.destination.cell, previousCell = town })
check(core.invitedCell == "Balmora, Host House", "still a guest once inside")
handlers.cellChanged({ cell = town, previousCell = house.destination.cell })
check(core.invitedCell == nil, "a guest no more after leaving")
check(core.isKnockOpened(house), "back outside: the knocked door is still open for one more use")
handlers.cellChanged({ cell = cell("Balmora, Elsewhere", true, {}), previousCell = town })
check(not core.isKnockOpened(house), "gone somewhere else: the knock no longer keeps the door open")
local street = town.actors
town.actors = { house }
tes3.player.cell = town
handlers.cellChanged({ cell = town, previousCell = {} })
check(house.locked, "back in town later: evening locking applies to it again")
town.actors = street
tes3.player.cell = town
tes3.player.position = vec(10, 10, 0)
check(host.position.x == 100 and host.position.y == 0, "the opener goes back when the player leaves")
house.locked = true; reset()
hour(23)
check(activate(house) == false and sounds[1] == "mwcKnock", "the knock still plays late at night")
check(house.locked and #boxes == 0, "no response yet")
local waiting = #timers
activate(house)
check(#timers == waiting and #sounds == 1, "a second knock is ignored while one is waiting")
fireKnock()
check(house.locked and boxes[1] == "There is no response.", "after 3 s, nobody answers late at night")
check(tes3.player.cell == town, "a refused knock does not take the player inside")
local rude = npc("rude", { disposition = 10 })
local cold = door(cell("Balmora, Rude House", true, { rude }), { locked = true })
hour(20); reset()
check(activate(cold) == false and #notices == 0, "an unfriendly resident does not open at once")
fireKnock()
check(cold.locked and #notices == 0 and boxes[1] == "There is no response.", "an unfriendly resident does not open")
check(tes3.player.cell == town, "an unfriendly refusal also leaves the player outside")
house.locked = true; reset()
hour(20)
activate(house)
handlers.loaded()
check(house.locked and #notices == 0 and #boxes == 0, "a load cancels a waiting knock")
house.locked = true; reset()
activate(house)
handlers.cellChanged({ previousCell = house.cell })
check(house.locked and #notices == 0 and #boxes == 0, "leaving the cell cancels a waiting knock")
''')


def test_knock_answer_chance_uses_disposition_and_respects_the_cap():
    run(r'''
core = require("mwcriminal.core")
local host = npc("host", { name = "Host", disposition = 50 })
hour(12)
local chance, p = core.knockChance(host, 12)
check(math.abs(chance - 0.50) < 1e-9, "disp 50, no bonuses, no lateness: mid-range 50%")
check(p.disposition == 50 and p.late == 0, "parts record disposition and lateness")
tes3.mobilePlayer.speechcraft.current = 100
tes3.mobilePlayer.personality.current = 100
tes3.player.object.reputation = 100
host.object.faction = { playerJoined = true }
host.object.disposition = 100
chance = core.knockChance(host, 12)
check(chance == 0.80, "high disposition and skills are capped at 80%")
config.knockAnswerCap = 70
chance = core.knockChance(host, 12)
check(chance == 0.70, "the MCM cap is applied")
config.knockAnswerCap = 80
host.object.disposition = 0
tes3.mobilePlayer.speechcraft.current = 0
tes3.mobilePlayer.personality.current = 0
tes3.player.object.reputation = 0
tes3.mobilePlayer.bounty = 1000
chance, p = core.knockChance(host, 23)
check(chance == 0.20 and p.late == 1, "a poor, late, bounty-heavy roll is floored at 20%")
config.knockAnswerFloor = 10
chance = core.knockChance(host, 23)
check(chance == 0.10, "the MCM floor is applied")
''')


def test_knock_failed_roll_is_no_response_and_reused_in_the_same_hour():
    run(r'''
local host = npc("host", { name = "Host", disposition = 80 })
local house = door(cell("Balmora, Host House", true, { host }), { locked = true })
hour(20)
setRand(0.99)
check(activate(house) == false, "the knock starts")
fireKnock()
check(house.locked and boxes[1] == "There is no response.", "a failed roll does not open")
check(#notices == 0, "the opener is not named")
check(tes3.player.cell == town, "a failed roll does not take the player inside")
reset()
setRand(0)
check(activate(house) == false, "a second knock in the same hour starts")
fireKnock()
check(house.locked and boxes[1] == "There is no response.", "the same hour reuses the refusal")
check(tes3.player.cell == town, "a reused refusal still leaves the player outside")
hour(21); reset()
check(activate(house) == false, "the next hour knocks again")
fireKnock()
check(not house.locked and notices[1] == "Host opens the door.", "a new hour may roll again")
check(tes3.player.cell == house.destination.cell, "a later successful roll also takes the player inside")
''')


def test_knock_opener_stands_back_from_a_blocked_doorway():
    run(r"""
local host = npc("host", { name = "Host", disposition = 80 })
local house = door(cell("Balmora, Host House", true, { host }))
-- a wall 120 units inward of the marker; the opener should stop short of it
local wallY = 120
tes3.rayTest = function(p)
  local dir, pos = p.direction, p.position
  if dir.z and dir.z < -0.9 then
    return { intersection = vec(pos.x, pos.y, 0), normal = vec(0, 0, 1), distance = pos.z }
  end
  if dir.z and dir.z > 0.9 then return nil end
  if dir.y and dir.y > 0.5 then
    local dist = wallY - pos.y
    if dist > 0 and dist <= (p.maxDistance or 1e9) then
      return { intersection = vec(pos.x, wallY, pos.z), distance = dist, normal = vec(0, -1, 0) }
    end
  end
  return nil
end
hour(20)
activate(house)
fireKnock()
check(not house.locked, "the door still opens")
check(tes3.player.cell == house.destination.cell, "the player still goes in")
check(math.abs(host.position.y - 80) < 1e-9, "a wall 120 units in leaves the opener at 80 (40-unit pad)")
check(math.abs(host.facing) > 3, "they still face the arriving player")
""")


def test_theft_books_and_paper():
    run(r'''
local who = npc("owner")
local cup = item(tes3.objectType.miscItem, { owner = who.object })
check(activate(cup) == false, "owned item can't be taken standing")
sneak(true)
check(activate(cup) == nil, "sneaking lets the theft through")
sneak(false)

local book = item(tes3.objectType.book, { owner = who.object, bookType = 0, text = "Words" })
check(activate(book) == nil, "owned book opens standing")
local take = { color = nil, children = { {} } }
local menu = { findChild = function(_, id) return id == "MenuBook_button_take" and take or nil end, updateLayout = function() end }
handlers.uiActivatedMenuBook({ element = menu })
check(take.color == "red" and take.children[1].color == "red", "the Take button is red")

local sheet = item(tes3.objectType.book, { bookType = 1, text = "<BR>  " })
check(activate(sheet) == false and added[1] and added[1].itemData == "data" and sheet.deleted, "blank sheet goes to the inventory")
check(sheet.itemData == nil, "item data is unhooked before the world object is deleted")
reset()
local stack = item(tes3.objectType.book, { bookType = 1, text = "<BR>  " })
stack.stackSize = 3
local realAdd = tes3.addItem
tes3.addItem = function(p) added[#added + 1] = p; return 1 end      -- only one of three fits
check(activate(stack) == false and not stack.deleted and stack.stackSize == 2, "a partial take leaves the rest")
tes3.addItem = realAdd
reset()
local owned = item(tes3.objectType.book, { bookType = 1, text = "", owner = who.object })
check(activate(owned) == false and #added == 0, "owned blank sheet can't be taken standing")
sneak(true)
check(activate(owned) == false and #added == 1 and crimes[1], "sneaking takes it as theft")
sneak(false)
local map = item(tes3.objectType.book, { bookType = 1, text = '<IMG SRC="map.tga">' })
check(activate(map) == nil, "a picture-only scroll still opens")
config.plainPaperRequireSneak = false
config.sneakToSteal = false
reset()
local freelyTaken = item(tes3.objectType.book, { bookType = 1, text = "", owner = who.object })
check(activate(freelyTaken) == false and #added == 1 and crimes[1], "the legacy opt-out allows owned paper theft")
config.sneakToSteal = true
reset()
local protected = item(tes3.objectType.book, { bookType = 1, text = "", owner = who.object })
check(activate(protected) == false and #added == 0, "the theft protection still takes precedence")
reset()
local onShelf = item(tes3.objectType.miscItem, { id = "cup_high", owner = who.object })
local stolen = "not activated"
tes3.getPlayerTarget = function() return onShelf end
tes3.player.activate = function(_, ref) stolen = activate(ref) end
handlers.keyDown({ keyCode = tes3.scanCode.k })            -- press the key while standing, looking at it
check(stolen == nil, "pressing the steal-standing key takes the owned item looked at")
tes3.getPlayerTarget = function() return nil end
reset()
check(activate(item(tes3.objectType.miscItem, { id = "cup_high2", owner = who.object })) == false,
  "without it, sneaking is still needed")
local inspector = require("mwcriminal.inspectorUI")
local opened, closed = 0, 0
inspector.open = function() opened = opened + 1 end
inspector.close = function() closed = closed + 1 end
handlers.keyDown({ keyCode = tes3.scanCode.k })
check(opened == 0, "shared key does not open the inspector while standing")
sneak(true)
handlers.keyDown({ keyCode = tes3.scanCode.k })
check(opened == 1, "shared key opens the inspector while sneaking")
tes3ui.findMenu = function(id) if id == "mwcriminal:DetectionInspector" then return {} end end
sneak(false)
handlers.keyDown({ keyCode = tes3.scanCode.k })
check(closed == 1, "the key still closes an open inspector")
tes3ui.findMenu = function() return nil end
config.inspectorKey.keyCode = 31
handlers.keyDown({ keyCode = 31 })
check(opened == 2, "a separately bound inspector still works while standing")
''')


def test_blacklist_and_master_switch():
    run(r'''
local who = npc("owner")
local cup = item(tes3.objectType.miscItem, { id = "cup", owner = who.object })
local function blacklistKey(ref, shift)
  tes3.getPlayerTarget = function() return ref end
  handlers.keyDown({ keyCode = tes3.scanCode.k, isShiftDown = shift ~= false })
end
blacklistKey(cup)
check(next(config.blacklist) == nil and #boxes == 0, "only what locks goes on the blacklist: a cup doesn't")
local chest = door(cell("Balmora, Shop", true), { locked = true })
setShift(true); activate(chest); setShift(false)
check(next(config.blacklist) == nil, "Shift (the run key) with activate no longer blacklists")
blacklistKey(chest, false)
check(next(config.blacklist) == nil, "K alone is not the blacklist key")
-- an entry made before that rule (a lantern) is taken off once the objects are loaded; doors and containers stay
local core = require("mwcriminal.core")
tes3.objects.lantern = { id = "lantern", objectType = tes3.objectType.miscItem }
tes3.objects.chest = { id = "chest", objectType = tes3.objectType.container }
config.blacklist["obj:lantern"], config.blacklist["obj:chest"], config.blacklist["obj:gone"] = "L", "C", "G"
check(core.scrubUnlockableBlacklist() == 1 and not config.blacklist["obj:lantern"] and config.blacklist["obj:chest"]
    and config.blacklist["obj:gone"], "scrub takes off only loaded objects that don't lock")
config.blacklist = {}
local d = door(cell("Balmora, Tomb", true), { locked = true })
blacklistKey(d)
local key = next(config.blacklist, nil)
local refKey
for k in pairs(config.blacklist) do if k:find("^ref:") then refKey = k end end
check(refKey == "ref:balmora|door|0,0", "doors are listed per placed object: " .. tostring(refKey))
config.enabled = false
local other = item(tes3.objectType.miscItem, { id = "plate", owner = who.object })
check(activate(other) == nil, "nothing happens while the master switch is off")
''')


def test_detection():
    run(r'''
check(config.blacklistAllCreatures == true, "blacklistAllCreatures defaults on")
local function mobile(opts)
  -- as in MWSE: isGuard is on the actor's instance, never on the base record
  local objectType = opts.creature and tes3.objectType.creature or tes3.objectType.npc
  local base = { id = opts.id or "x", objectType = objectType, aiConfig = { fight = opts.fight or 30 } }
  local ref = { baseObject = base, object = setmetatable({ isGuard = opts.guard }, { __index = base }), data = {} }
  return { reference = ref, actorType = opts.creature and tes3.actorType.creature or tes3.actorType.npc,
    fight = opts.fight or 30,
    isPlayerDetected = true, isPlayerHidden = false,
    hostileActors = opts.hostile and { { reference = tes3.player } } or {},
    inCombat = opts.hostile,
    aiPlanner = opts.follow and { getActivePackage = function() return { type = tes3.aiPackage.follow, targetActor = tes3.mobilePlayer } end } or nil }
end
local function detect(m)
  m.isPlayerDetected, m.isPlayerHidden = true, false
  local e = { target = tes3.mobilePlayer, detector = m, isDetected = true }
  return handlers.detectSneak(e), e
end
local function unsullied(m, e)
  return e.isDetected == true and m.isPlayerDetected == true and m.isPlayerHidden == false
end
local r, e = detect(mobile({ creature = true, fight = 90, id = "centurion_steam" }))
check(r == nil and unsullied(e.detector, e), "a wild hostile creature still detects")
r, e = detect(mobile({ follow = true }))
check(r == false and e.isDetected == false, "followers don't detect")
r, e = detect(mobile({ creature = true, hostile = true, fight = 90 }))
check(r == nil and unsullied(e.detector, e), "an attacker still detects")
r, e = detect(mobile({ guard = true, follow = true }))
check(r == nil and e.isDetected, "guards still detect")
r, e = detect(mobile({}))
check(r == nil and e.isDetected, "ordinary NPCs still detect")

-- default blacklistAllCreatures=true covers farm animals and other passive creatures (fight 30 or less), never hostiles
local core = require("mwcriminal.core")
check(core.PASSIVE_FIGHT == 30 and core.HOSTILE_FIGHT == 50, "passive cutoff 30, hostile cutoff 50")
r, e = detect(mobile({ creature = true, fight = 20, id = "_goat" }))
check(r == false and e.isDetected == false, "a wild goat is sneak-witness protected")
r, e = detect(mobile({ creature = true, fight = 31, id = "wild31" }))
check(r == nil and unsullied(e.detector, e), "a wild creature just above the passive cutoff still detects")
r, e = detect(mobile({ creature = true, fight = 40, id = "wild40" }))
check(r == nil and unsullied(e.detector, e), "a wild fight-40 creature still detects")
r, e = detect(mobile({ creature = true, follow = true, fight = 40, id = "guar40" }))
check(r == false and e.isDetected == false, "a fight-40 creature follower stays protected")
r, e = detect(mobile({ creature = true, fight = 10, id = "_pig_stationary" }))
check(r == false and e.isDetected == false, "a wild farm animal is sneak-witness protected")
r, e = detect(mobile({ creature = true, fight = 30, id = "_chicken2" }))
check(r == false and e.isDetected == false, "a wild chicken is sneak-witness protected")
r, e = detect(mobile({ creature = true, fight = 0, id = "scrib" }))
check(r == false and e.isDetected == false, "a wild low-fight creature is sneak-witness protected")
r, e = detect(mobile({ creature = true, fight = 10, hostile = true, id = "_pig_stationary" }))
check(r == nil and unsullied(e.detector, e), "a farm animal already in combat with the player still detects")
local steam = mobile({ creature = true, fight = 90, id = "centurion_steam" })
r, e = detect(steam)
check(r == nil and unsullied(steam, e), "blacklistAllCreatures still lets a wild steam centurion detect")
r, e = detect(mobile({ creature = true, follow = true, fight = 90 }))
check(r == nil and unsullied(e.detector, e), "a hostile creature follower still detects")

config.includeCreatures = false
r, e = detect(mobile({ creature = true, follow = true, fight = 30 }))
check(r == false and e.isDetected == false, "blacklistAllCreatures protects creature followers when includeCreatures is off")
r, e = detect(mobile({ creature = true, follow = true, fight = 45 }))
check(r == false and e.isDetected == false, "blacklistAllCreatures protects a fight-45 creature follower when includeCreatures is off")
config.blacklistAllCreatures = false
r, e = detect(mobile({ creature = true, fight = 10, id = "_pig_stationary" }))
check(r == nil and unsullied(e.detector, e), "a wild farm animal detects when the switch is off")
r, e = detect(mobile({ creature = true, follow = true, fight = 30 }))
check(r == nil and unsullied(e.detector, e), "creature followers can be excluded from companion handling")
config.includeCreatures = true
r, e = detect(mobile({ creature = true, follow = true, fight = 30 }))
check(r == false and not e.isDetected, "creature followers can be included")

config.includeEscorts = false
local escortRef = { object = { id = "escort" }, data = {} }
local escort = { reference = escortRef, actorType = tes3.actorType.npc, hostileActors = {},
  aiPlanner = { getActivePackage = function() return { type = tes3.aiPackage.escort, targetActor = tes3.mobilePlayer } end } }
r, e = detect(escort)
check(r == nil and e.isDetected, "escort quest targets can be excluded")
config.includeEscorts = true
r, e = detect(escort)
check(r == false and not e.isDetected, "escort quest targets can be included")

local attendMe = mobile({})
attendMe.reference.data.attendMe = true
r, e = detect(attendMe)
check(r == false and not e.isDetected, "Attend Me interop recognizes recruited actors")

config.companionBlacklist["custom_npc"] = true
r, e = detect(mobile({ id = "CUSTOM_NPC" }))
check(r == false and not e.isDetected, "custom blacklist IDs are case-insensitive")

config.companionBlacklist["_pig_stationary"] = true
r, e = detect(mobile({ creature = true, fight = 10, id = "_pig_stationary" }))
check(r == false and not e.isDetected, "a listed farm animal is still protected when the switch is off")
config.companionBlacklist["wild40"] = true
r, e = detect(mobile({ creature = true, fight = 40, id = "wild40" }))
check(r == false and not e.isDetected, "a listed fight-40 creature is protected")
config.companionBlacklist["centurion_steam"] = true
r, e = detect(mobile({ creature = true, fight = 90, id = "centurion_steam" }))
check(r == nil and unsullied(e.detector, e), "a listed hostile creature still detects")

local follower = mobile({ follow = true })
tes3.mobilePlayer.isSneaking = true
tes3.mobilePlayer.friendlyActors = { follower }
handlers.loaded()
local sweep
for _, t in ipairs(timers) do
  if t.duration == 0.35 and t.iterations == -1 then sweep = t end
end
check(sweep, "sweep repeats every 0.35 seconds")
sweep.callback()
check(follower.isPlayerHidden and not follower.isPlayerDetected, "sweep keeps followers hidden while sneaking")
''')


def _plugin_bytes(creatures):
    """a minimal plugin: TES3 header, one STAT (skipped) and one CREA per id"""
    import struct

    def sub(tag, data):
        return tag + struct.pack("<I", len(data)) + data

    def rec(tag, body):
        return tag + struct.pack("<I", len(body)) + b"\0" * 8 + body

    out = rec(b"TES3", sub(b"HEDR", b"\0" * 300))
    out += rec(b"STAT", sub(b"NAME", b"ab01rock\0") + sub(b"MODL", b"x.nif\0"))
    for cid in creatures:
        out += rec(b"CREA", sub(b"NAME", cid.encode() + b"\0") + sub(b"FNAM", b"Critter\0"))
    return out


def test_detection_plugins_cover_whole_mods(tmp_path):
    """MWS-43 follow-up (2026-11-29): abot's water life crabs (fight 40, 60 after a failed catch) and parrotfish
    (fight 50) spotted a sneaking player. A listed plugin covers every creature it defines, spawned ones by their
    base id, up to pluginFightCap; combat with the player and fight above the cap still detect."""
    data = tmp_path / "Data Files"
    data.mkdir()
    (data / "abotWaterLife.esm").write_bytes(_plugin_bytes(["ab01hermitcrab", "AB01RedParrot", "ab01shark"]))
    run(r'''
tes3.installDirectory = [[INSTALL]]
local active = { ["abotWaterLife.esm"] = true }
tes3.isModActive = function(name) return active[name] == true end
local cleared = {}
package.loaded["StormAtronach.SO.interop"] = {
  isEnabled = function() return true end,
  clearSuspicion = function(ref) cleared[#cleared + 1] = ref end,
  getSuspicion = function(ref) return ref.suspicion or 0 end,
}
local core = require("mwcriminal.core")
check(config.pluginFightCap == 70 and core.pluginFightCap() == 70, "plugin fight cap defaults to 70")
for _, name in ipairs({ "abotWaterLife.esm", "abotWaterLifeTRaddon.esp", "abotWhereAreAllBirdsGoing.esp",
    "Clean_Waterfowl_Of_Morrowind_Expanded.esp", "Cait's Critters Unleashed 2.0.esp" }) do
  check(config.detectionPlugins[name] == true, name .. " is listed to begin with")
end
check(config.detectionPlugins["Creatures and Critters.ESP"] == nil, "Creatures and Critters is not preset")
local ids = core.creatureIdsOf([[INSTALL]] .. "\\Data Files\\abotWaterLife.esm")
check(ids and #ids == 3 and ids[2] == "ab01redparrot", "CREA ids read from the plugin file, other records skipped")
logs = {}
check(core.rebuildDetectionPlugins() == 3, "three creatures from one listed plugin")
check(logs[1]:find("3 creature", 1, true), "the suite log says how many")

local function creature(id, fight, opts)
  opts = opts or {}
  local base = { id = id, objectType = tes3.objectType.creature, aiConfig = { fight = opts.baseFight or fight } }
  -- created in game: its own reference id, a creature instance whose id is the base id
  local ref = { id = id .. "00000005", baseObject = base, object = setmetatable({}, { __index = base }), data = {},
    suspicion = opts.suspicion }
  return { reference = ref, actorType = tes3.actorType.creature, fight = fight,
    isPlayerDetected = true, isPlayerHidden = false, isDead = opts.dead,
    hostileActors = opts.hostile and { { reference = tes3.player } } or {}, inCombat = opts.hostile }
end
local function detect(m)
  m.isPlayerDetected, m.isPlayerHidden = true, false
  local e = { target = tes3.mobilePlayer, detector = m, isDetected = true }
  return handlers.detectSneak(e), e
end
local r, e = detect(creature("ab01hermitcrab", 60, { baseFight = 40 }))
check(r == false and e.isDetected == false, "a spawned hermit crab at fight 60 is ignored")
r, e = detect(creature("ab01redparrot", 50))
check(r == false and e.isDetected == false, "a red parrotfish (fight 50, id case differs) is ignored")
r, e = detect(creature("ab01shark", 83))
check(r == nil and e.isDetected == true, "a shark above the cap still detects")
r, e = detect(creature("ab01hermitcrab", 60, { hostile = true }))
check(r == nil and e.isDetected == true, "a listed crab fighting the player still detects")
r, e = detect(creature("mudcrab", 60))
check(r == nil and e.isDetected == true, "an unlisted fight-60 creature still detects")
config.pluginFightCap = 50
r, e = detect(creature("ab01hermitcrab", 60))
check(r == nil and e.isDetected == true, "the cap is read from the config")
config.pluginFightCap = 70
local interop = require("mwcriminal.interop")
check(interop.isBlacklisted(creature("ab01redparrot", 50)) == true, "interop sees the plugin creature as listed")

active["abotWaterLife.esm"] = nil
core.rebuildDetectionPlugins()
r, e = detect(creature("ab01redparrot", 50))
check(r == nil and e.isDetected == true, "an inactive plugin covers nothing")
active["abotWaterLife.esm"] = true
config.detectionPlugins["abotWaterLife.esm"] = false
core.rebuildDetectionPlugins()
r, e = detect(creature("ab01redparrot", 50))
check(r == nil and e.isDetected == true, "a plugin moved off the list covers nothing")

-- a dead detector never detects, and its Stealth Overhaul suspicion is cleared (stale sneak crosshair)
cleared = {}
local corpse = creature("ab01hermitcrab", 60, { dead = true })
r, e = detect(corpse)
check(r == false and e.isDetected == false and corpse.isPlayerHidden == true, "a dead detector does not detect")
check(cleared[1] == corpse.reference, "a dead detector's suspicion is cleared")
check(interop.getSuspicion(creature("ab01shark", 83, { suspicion = 0.4 }).reference) == 0.4,
  "the inspector reads Stealth Overhaul's suspicion")
'''.replace("INSTALL", str(tmp_path)))


def test_companion_sweep_does_not_allocate_proximity_lists():
    """The 0.35 s sweep must not build a nearby-actor table: that lined up with 1+ GiB Lua storms."""
    run(r'''
local proximityCalls = 0
tes3.findActorsInProximity = function() proximityCalls = proximityCalls + 1; return {} end
local follower = { reference = { object = { id = "f" }, data = {} }, actorType = tes3.actorType.npc, hostileActors = {},
  aiPlanner = { getActivePackage = function() return { type = tes3.aiPackage.follow, targetActor = tes3.mobilePlayer } end } }
tes3.mobilePlayer.isSneaking = true
tes3.mobilePlayer.friendlyActors = { follower }
handlers.loaded()
local sweep
for _, t in ipairs(timers) do
  if t.duration == 0.35 and t.iterations == -1 then sweep = t.callback end
end
check(sweep, "sweep repeats every 0.35 seconds")
for _ = 1, 1000 do sweep() end
check(proximityCalls == 0, "sweep called findActorsInProximity " .. proximityCalls .. " times")
check(follower.isPlayerHidden and not follower.isPlayerDetected, "followers are still kept hidden")

-- cost guard: a sweep while standing returns before touching any actor list and allocates nothing
tes3.mobilePlayer.isSneaking = false
collectgarbage("collect")
collectgarbage("collect")
collectgarbage("stop")
local before = collectgarbage("count")
for _ = 1, 10000 do sweep() end
local grown = collectgarbage("count") - before
collectgarbage("restart")
-- LuaJIT compiling the loop allocates a little at random times; one table per sweep would be hundreds of KB
check(grown < 64, string.format("10000 standing sweeps allocated %.1f KB", grown))
check(proximityCalls == 0, "no proximity scan at all")

-- an explicitly listed NPC stranger (not a friendly actor) is still suppressed through detectSneak
config.companionBlacklist["listed_npc"] = true
local stranger = { reference = { id = "listed00", object = { id = "listed_npc", objectType = tes3.objectType.npc }, data = {} },
  actorType = tes3.actorType.npc, fight = 30, hostileActors = {}, isPlayerDetected = true, isPlayerHidden = false }
local e = { target = tes3.mobilePlayer, detector = stranger, isDetected = true }
check(handlers.detectSneak(e) == false and not e.isDetected and stranger.isPlayerHidden,
  "listed strangers are suppressed per detection event")

-- a wild farm animal is suppressed when the all-creatures switch is on; a hostile is not
config.blacklistAllCreatures = true
local chicken = { reference = { id = "chick00", object = { id = "_chicken2", objectType = tes3.objectType.creature,
    aiConfig = { fight = 30 } }, data = {} },
  actorType = tes3.actorType.creature, fight = 30, hostileActors = {}, isPlayerDetected = true, isPlayerHidden = false }
e = { target = tes3.mobilePlayer, detector = chicken, isDetected = true }
check(handlers.detectSneak(e) == false and not e.isDetected and chicken.isPlayerHidden,
  "a wild farm animal is suppressed when the switch is on")
local kagouti = { reference = { id = "kag00", object = { id = "wild40", objectType = tes3.objectType.creature,
    aiConfig = { fight = 40 } }, data = {} },
  actorType = tes3.actorType.creature, fight = 40, hostileActors = {}, isPlayerDetected = true, isPlayerHidden = false }
e = { target = tes3.mobilePlayer, detector = kagouti, isDetected = true }
check(handlers.detectSneak(e) == nil and e.isDetected == true and kagouti.isPlayerHidden == false,
  "an unlisted wild fight-40 creature is not suppressed by the switch")
-- interop on a bare reference (no mobile) follows the same passive cutoff
local core = require("mwcriminal.core")
check(core.isStealthBlacklisted({ object = { id = "_pig_stationary", objectType = tes3.objectType.creature, aiConfig = { fight = 10 } } }) == true,
  "a bare passive creature reference is blacklisted by the switch")
check(core.isStealthBlacklisted({ object = { id = "wild40", objectType = tes3.objectType.creature, aiConfig = { fight = 40 } } }) == false,
  "a bare fight-40 creature reference is not blacklisted by the switch")
local steam = { reference = { id = "steam00", object = { id = "centurion_steam", objectType = tes3.objectType.creature,
    aiConfig = { fight = 90 } }, data = {} },
  actorType = tes3.actorType.creature, fight = 90, hostileActors = {}, isPlayerDetected = true, isPlayerHidden = false }
e = { target = tes3.mobilePlayer, detector = steam, isDetected = true }
check(handlers.detectSneak(e) == nil and e.isDetected == true and steam.isPlayerDetected == true
    and steam.isPlayerHidden == false, "a hostile creature is not suppressed as a listed stranger")
''')



def test_hostile_creatures_are_scrubbed_from_the_saved_blacklist():
    run(r'''
tes3.objects = {
  _pig_stationary = { id = "_pig_stationary", objectType = tes3.objectType.creature, aiConfig = { fight = 10 } },
  centurion_steam = { id = "centurion_steam", objectType = tes3.objectType.creature, aiConfig = { fight = 90 } },
  custom_npc = { id = "custom_npc", objectType = tes3.objectType.npc, aiConfig = { fight = 80 } },
}
config.companionBlacklist["_pig_stationary"] = true
config.companionBlacklist["centurion_steam"] = true
config.companionBlacklist["centurion_steam00000000"] = true
config.companionBlacklist["custom_npc"] = true
local core = require("mwcriminal.core")
local n = core.scrubHostileCompanionBlacklist()
check(n == 2, "hostile creature ids are dropped, including instance suffixes: " .. tostring(n))
check(config.companionBlacklist["_pig_stationary"] == true, "farm animals stay on the list")
check(config.companionBlacklist["custom_npc"] == true, "listed NPCs are not scrubbed")
check(not config.companionBlacklist["centurion_steam"], "base hostile creature id is removed")
check(not config.companionBlacklist["centurion_steam00000000"], "instance hostile creature id is removed")
check(saved and saved.companionBlacklist and not saved.companionBlacklist["centurion_steam"], "the scrub is saved")
''')


def test_blacklist_entity_refuses_hostile_creatures():
    run(r'''
tes3.objects = {
  _chicken2 = { id = "_chicken2", objectType = tes3.objectType.creature, aiConfig = { fight = 30 } },
  centurion_steam = { id = "centurion_steam", objectType = tes3.objectType.creature, aiConfig = { fight = 90 } },
}
local interop = require("mwcriminal.interop")
check(interop.blacklistEntity("_chicken2") == true, "farm animals can be listed")
check(config.companionBlacklist["_chicken2"] == true, "farm animal id is saved")
check(interop.blacklistEntity("centurion_steam") == false, "hostile creatures are refused")
check(not config.companionBlacklist["centurion_steam"], "hostile id is not added")
''')


def test_plain_paper_settings_migrate_without_overriding_existing_choices():
    run_config(r'''
local config = require("mwcriminal.config")
check(config.enabled and config.plainPaper and not config.plainPaperRequireSneak,
    "enabled legacy paper and its owned-paper preference migrate")
check(config.plainPaperSettingsImported and saved, "migration is saved once")
''', "nil", "{ enabled = true, requireSneakForOwned = false }")
    run_config(r'''
local config = require("mwcriminal.config")
check(not config.enabled and not config.plainPaper and config.plainPaperRequireSneak,
    "existing choices take precedence over legacy settings")
''', "{ enabled = false, plainPaper = false, plainPaperRequireSneak = true }",
        "{ enabled = true, requireSneakForOwned = false }")
    run_config(r'''
local config = require("mwcriminal.config")
check(not config.plainPaper and config.plainPaperRequireSneak, "completed migration is not repeated")
''', "{ enabled = false, plainPaper = false, plainPaperRequireSneak = true, plainPaperSettingsImported = true }",
        "{ enabled = true, requireSneakForOwned = false }")


def test_book_fix_migration_respects_existing_choices():
    legacy = "{ enabled = true, noAccidentalTheftBookFixEnabled = true }"
    run_config(r'''
local config = require("mwcriminal.config")
check(config.enabled and config.readStanding and config.bookFixSettingsImported, "enabled book fix migrates")
''', "nil", patches_config=legacy)
    run_config(r'''
local config = require("mwcriminal.config")
check(not config.enabled and not config.readStanding, "existing off settings are preserved")
''', "{ enabled = false, readStanding = false }", patches_config=legacy)
    run_config(r'''
local config = require("mwcriminal.config")
check(not config.readStanding, "disabled patch does not migrate")
''', "nil", patches_config="{ enabled = false, noAccidentalTheftBookFixEnabled = true }")


def test_companionsneak_settings_migrate_without_cross_enabling_objects():
    run_config(r'''
local config = require("mwcriminal.config")
check(config.enabled and config.companionDetection, "an enabled legacy detector enables the absorbed feature")
check(not config.includeCreatures and not config.includeEscorts and not config.blacklistAllCreatures,
  "legacy detector options are preserved")
check(config.companionBlacklist.custom_npc, "legacy IDs are imported into the companion blacklist")
check(config.blacklist["obj:custom_npc"] == nil, "sneak exclusions don't blacklist objects for other features")
check(config.inspectorKey.keyCode == 12 and config.debugMode, "legacy inspector and debug settings are preserved")
''', "nil")


def test_saved_mwcriminal_master_off_is_not_overridden_by_legacy_enable():
    run_config(r'''
local config = require("mwcriminal.config")
check(not config.enabled and not config.companionDetection, "an existing master-off choice takes precedence")
check(config.companionSettingsImported, "legacy options still migrate into an existing config")
''', '{ enabled = false, companionDetection = false, imported = true }')


def test_locked_crosshair_tint():
    run(r'''
local function isWhite()
  return eiColor == "mwcriminal" and eiRgb[1] == 1 and eiRgb[2] == 1 and eiRgb[3] == 1 and eiRgb[4] == 1
end
local function isStealRed()
  return eiColor == "mwcriminal" and eiRgb[1] == 1.0 and eiRgb[2] == 0.1 and eiRgb[3] == 0.1 and eiRgb[4] == 1.0
end
config.lockedCrosshair = true
local locked = door(cell("Balmora, Tomb", true), { locked = true })
handlers.activationTargetChanged({ current = locked })
check(isWhite(), "a locked door that is not a crime to open stays white")
handlers.activationTargetChanged({ current = nil })
check(eiColor == nil, "tint removed when looking away")
local owned = door(cell("Balmora, Tomb", true), { locked = true, owner = npc("chest_owner") })
handlers.activationTargetChanged({ current = owned })
check(isStealRed(), "a locked door that is a crime to open uses the steal red")
legacyConfigs["Essential Indicators"] = { ownershipColor = { r = 0.8, g = 0.0, b = 0.2, a = 1 } }
handlers.loaded()                               -- the color is read once per load
handlers.activationTargetChanged({ current = owned })
check(eiColor == "mwcriminal" and eiRgb[1] == 0.8 and eiRgb[2] == 0.0 and eiRgb[3] == 0.2 and eiRgb[4] == 1,
  "the steal red follows Essential Indicators' ownership color")
legacyConfigs["Essential Indicators"] = nil
handlers.loaded()
local keyedOwned = door(cell("Balmora, Tomb", true), { locked = true, owner = npc("key_owner"), key = "k" })
inventory.k = true
handlers.activationTargetChanged({ current = keyedOwned })
check(isWhite(), "an owned lock stays white when the player has the key")
inventory.k = false
handlers.activationTargetChanged({ current = keyedOwned })
check(isStealRed(), "the same owned lock is steal red again without the key")
inventory.k = true
local keyedLegal = door(cell("Balmora, Tomb", true), { locked = true, key = "k" })
handlers.activationTargetChanged({ current = keyedLegal })
check(isWhite(), "a legal lock stays white even when the player has the key")
local allowed = door(cell("Balmora, Tomb", true), { locked = true, owner = npc("my_landlord"), access = true })
handlers.activationTargetChanged({ current = allowed })
check(isWhite(), "an owned lock the player has access to stays white")
handlers.activationTargetChanged({ current = owned })
owned.locked = false
tes3.getPlayerTarget = function() return owned end
handlers.menuExit()
check(eiColor == nil, "tint cleared after the lock is picked in a menu")
config.lockedCrosshair = false
owned.locked = true
handlers.activationTargetChanged({ current = owned })
check(eiColor == nil, "switch off: no override")
''')


def test_blacklist_window_has_visible_close_button():
    script = r'''
local order, buttons = {}, {}
local activeMenu
local function element()
  local e = { handlers = {} }
  function e:createBlock() return element() end
  function e:createLabel() return element() end
  function e:createThinBorder() return element() end
  function e:createTextInput() return element() end
  function e:createVerticalScrollPane()
    order[#order + 1] = "scroll"
    return element()
  end
  function e:createButton(args)
    order[#order + 1] = "button:" .. args.text
    local button = element()
    button.text = args.text
    buttons[args.text] = button
    return button
  end
  function e:getContentElement() return self end
  function e:updateLayout() end
  function e:register(name, callback) self.handlers[name] = callback end
  function e:destroy() self.destroyed = true end
  return e
end
package.preload["mwcriminal.config"] = function()
  return { companionBlacklist = {}, blacklistAllCreatures = false }
end
package.preload["mwcriminal.interop"] = function() return {} end
tes3 = {
  getObject = function() return nil end,
  player = {},
  mobilePlayer = {},
  messageBox = function() end,
  event = { menuExit = "menuExit", load = "load", keyDown = "keyDown" },
  scanCode = { escape = 1 },
}
event = { register = function() end, unregister = function() end }
mwse = { log = function() end, saveConfig = function() end }
local inMenuMode, leaveCount = false, 0
tes3ui = {
  registerID = function(id) return id end,
  createMenu = function(args)
    activeMenu = element()
    activeMenu.id = args.id
    return activeMenu
  end,
  findMenu = function(id)
    if activeMenu and activeMenu.id == id and not activeMenu.destroyed then return activeMenu end
  end,
  getPalette = function() return "palette" end,
  menuMode = function() return inMenuMode end,
  enterMenuMode = function() inMenuMode = true end,
  leaveMenuMode = function() leaveCount = leaveCount + 1; inMenuMode = false end,
}
package.path = [[MODS\?.lua;]] .. package.path
function check(ok, message) if not ok then error(message, 2) end end
local inspectorUI = require("mwcriminal.inspectorUI")
inspectorUI.openBlacklist()
local closeIndex, scrollIndex
for index, action in ipairs(order) do
  if action == "button:Close" then closeIndex = index end
  if action == "scroll" then scrollIndex = index end
end
check(closeIndex and scrollIndex and closeIndex < scrollIndex,
  "the close button is built before scrollable blacklist content")
buttons.Close.handlers.mouseClick()
check(leaveCount == 1 and activeMenu.destroyed, "the visible close button exits the blacklist menu")
print("ok")
'''
    script = script.replace("MODS", MODS)
    out = subprocess.run([LUAJIT, "-"], input=script, capture_output=True, text=True, cwd=ROOT)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr


def test_a_lock_the_player_opened_stays_open():
    run(r'''
local owner = npc("indrele rathryon", { disposition = 10 })
local shack = cell("Balmora, Indrele Rathryon's Shack", true, {})      -- the owner is out
local picked = door(shack, { owner = owner.object, locked = true })
picked.lockNode = { level = 15 }
sneak(true); activate(picked)
check(picked.locked and picked.lockNode.level == 15, "its own lock is left as it is")
picked.locked = false                                                  -- the minigame opens it
activate(picked)
check(not picked.locked, "a picked door stays unlocked")
check(picked.lockNode.level == 15, "and never takes mwcriminal's level")

local ours = door(shack, { owner = owner.object })
activate(ours)
check(ours.locked and ours.level == config.lockLevel, "an empty home with no lock gets mwcriminal's")
ours.locked = false                                                    -- picked
activate(ours)
check(not ours.locked, "mwcriminal's own lock stays picked too")

local host = npc("host", { disposition = 80 })
local home = cell("Balmora, Host's House", true, { host })
local theirs = door(home, { owner = host.object })
hour(20); sneak(false); activate(theirs)                               -- locked for the evening, knocked open
fireKnock()
check(not theirs.locked, "knocked open")
check(activate(theirs) == nil and not theirs.locked, "a standing use after a knock does not lock the door again")
sneak(true); activate(theirs)
check(theirs.locked, "what mwcriminal opened itself may lock again")

local low = door(home, { owner = host.object })
low.lockNode, low.data.mwcriminalUnlocked = { level = 10 }, true
activate(low)
check(low.locked and low.lockNode.level == 10, "relocking keeps the door's own level")
''')


def test_suppressions_go_to_its_own_log():
    run(r'''
local written = {}
lfs.mkdir = function() end
io.open = function(path)
  check(path == "Data Files\\MWSE\\logs\\mwcriminal.log", "the log's path: " .. path)
  return { write = function(_, ...) written[#written + 1] = table.concat({ ... }) end, flush = function() end }
end
config.debugMode = true
handlers.detectSneak({ target = tes3.mobilePlayer, isDetected = true, detector = {
  reference = { id = "follower00", object = { id = "follower", objectType = tes3.objectType.npc }, data = {} },
  actorType = tes3.actorType.npc, fight = 30, hostileActors = {},
  aiPlanner = { getActivePackage = function() return { type = tes3.aiPackage.follow, targetActor = tes3.mobilePlayer } end } } })
check(#logs == 0, "suppressions must stay out of MWSE.log")
check(table.concat(written):find("follower00", 1, true), "the suppression is not in mwcriminal.log")
''')


FACTION = r'''
-- tes3.getOwner and tes3.hasOwnershipAccess as MWSE has them: owner and rank from the item data, and a player
-- rank of -1 outside the faction compared with the requirement
tes3.getOwner = function(p)
  local d = p.reference.itemData
  if type(d) ~= "table" or not d.owner then return nil end
  return d.owner, d.requirement
end
tes3.hasOwnershipAccess = function(p)
  local d = p.target.itemData
  if type(d) ~= "table" or not d.owner then return true end
  if d.owner.objectType == tes3.objectType.faction then
    return (d.owner.playerJoined and d.owner.playerRank or -1) >= d.requirement
  end
  return false
end
function faction(joined, rank) return { id = "Fighters Guild", name = "Fighters Guild", objectType = tes3.objectType.faction, playerJoined = joined, playerRank = joined and rank or -1 } end
function factionThing(type, guild, required)
  local t = item(type)
  t.itemData = { owner = guild, requirement = required }
  return t
end
local factionTarget
local register = event.register
event.register = function(name, fn, opts)
  if name == "activationTargetChanged" and opts and opts.priority == 1000 then factionTarget = fn end
  return register(name, fn, opts)
end
handlers.initialized()
function look(ref) factionTarget({ current = ref }) end
config.factionOwnership = true
'''


def test_faction_goods_at_rank_minus_one_are_owned_for_outsiders():
    run(FACTION + r'''
local outsider = faction(false)
local potion = factionThing(tes3.objectType.miscItem, outsider, -1)
check(tes3.hasOwnershipAccess({ target = potion }), "MWSE itself lets a stranger take it (the bug)")
check(activate(potion) == false, "standing, a stranger can't take a faction's rank -1 thing")
check(potion.itemData.requirement == 0, "activating it fixes the rank for the engine's own theft check")
check(not tes3.hasOwnershipAccess({ target = potion }), "so the engine now sees the take as theft")
sneak(true)
check(activate(potion) == nil, "sneaking, it can be stolen")
sneak(false)
local member = faction(true, 0)
check(activate(factionThing(tes3.objectType.miscItem, member, -1)) == nil, "any member takes it freely")
check(activate(factionThing(tes3.objectType.miscItem, member, 0)) == nil, "rank 0 requirement, rank 0 member: vanilla access")
check(activate(factionThing(tes3.objectType.miscItem, faction(true, 2), 3)) == false, "below the required rank it is theft")
check(activate(factionThing(tes3.objectType.miscItem, faction(true, 4), 3)) == nil, "at or above it, it is the member's")
check(activate(factionThing(tes3.objectType.miscItem, outsider, 0)) == false, "an outsider with a set rank: theft, as before")
config.factionOwnership = false
local left = factionThing(tes3.objectType.miscItem, outsider, -1)
check(activate(left) == false and left.itemData.requirement == -1,
  "with the switch off the data is left alone, and must-sneak still counts it as owned")
''')


def test_faction_containers_own_their_contents():
    run(FACTION + r'''
local chest = factionThing(tes3.objectType.container, faction(false), -1)
look(chest)
check(chest.itemData.requirement == 0, "looking at it fixes the rank before Quick Loot reads the owner")
check(not tes3.hasOwnershipAccess({ target = chest }),
  "Quick Loot, UI Expansion and the engine's contents menu now see its contents as the faction's")
check(activate(chest) == false, "standing, a faction chest doesn't open for a stranger")
sneak(true)
check(activate(chest) == nil, "sneaking, it opens to be robbed")
sneak(false)
local guildChest = factionThing(tes3.objectType.container, faction(true, 1), -1)
look(guildChest)
check(activate(guildChest) == nil and tes3.hasOwnershipAccess({ target = guildChest }), "a member opens it freely")
local npcChest = item(tes3.objectType.container)
npcChest.itemData = { owner = npc("arrille").object }
look(npcChest)
check(npcChest.itemData.requirement == nil and activate(npcChest) == false, "NPC owners are untouched")
look(nil)
config.enabled = false
local off = factionThing(tes3.objectType.container, faction(false), -1)
look(off)
check(off.itemData.requirement == -1, "nothing is changed while mwcriminal is off")
''')


def test_faction_doors_at_rank_minus_one_stay_locked_for_outsiders():
    run(FACTION + r'''
config.knocking = false
hour(22)
local hall = cell("Balmora, Redoran Quarters", true, { npc("guildguard") })
local quarters = door(hall, { locked = true })
quarters.itemData = { owner = faction(false), requirement = -1 }
quarters.owner = nil
config.factionOwnership = false
check(activate(quarters) == false and quarters.locked, "a stranger's guild door isn't opened for them")
local mine = door(hall, { locked = true })
mine.itemData = { owner = faction(true, 0), requirement = -1 }
check(activate(mine) == nil and not mine.locked, "a member's guild door opens")
''')


def test_faction_ownership_follows_must_sneak_to_steal_until_set():
    run_config(r'''
local config = require("mwcriminal.config")
check(config.factionOwnership == true, "an install with must-sneak on gets it on")
''', "{ sneakToSteal = true, imported = true, plainPaperSettingsImported = true, bookFixSettingsImported = true, companionSettingsImported = true }")
    run_config(r'''
local config = require("mwcriminal.config")
check(config.factionOwnership == false, "a fresh install starts off")
''', "nil")
    run_config(r'''
local config = require("mwcriminal.config")
check(config.factionOwnership == false, "a choice made in the MCM is kept")
''', "{ sneakToSteal = true, factionOwnership = false, imported = true }")


def test_luajit_loadfile_mwcriminal():
    for name in ("config.lua", "core.lua", "main.lua", "mcm.lua", "inspectorUI.lua", "interop.lua"):
        path = os.path.join(MODS, "mwcriminal", name)
        out = subprocess.run([LUAJIT, "-e", "assert(loadfile([[%s]]))" % path.replace("\\", "/")],
                             capture_output=True, text=True, cwd=ROOT)
        assert out.returncode == 0, name + "\n" + out.stdout + out.stderr


def test_knock_uses_the_disposition_dialogue_shows():
    # an NPC behind a door is usually not loaded: no instance, so no MWSE .disposition; it was read as the raw base
    # disposition and a 30-in-dialogue NPC (50 base) answered nearly every knock. Now worked out as the engine does.
    run(r'''
local core = require("mwcriminal.core")
local G = { fDispRaceMod = 5, fDispPersonalityBase = 50, fDispPersonalityMult = 0.5, fDispFactionRankMult = 0.5,
  fDispFactionRankBase = 1, fDispFactionMod = 3, fDispCrimeMod = 0.02, fDispDiseaseMod = -10 }
tes3.gmst = {}
for k in pairs(G) do tes3.gmst[k] = k end
tes3.findGMST = function(k) return { value = G[k] } end
local dunmer = {}
tes3.player.object.race = dunmer
tes3.player.object.spells = { { isCommonDisease = true } }
tes3.mobilePlayer.personality.current = 30
tes3.mobilePlayer.bounty = 100
local hlaalu = { playerJoined = false, getLowestJoinedReaction = function() return -2, { playerRank = 0 } end }
local function unloaded(r) r.object.disposition = nil; r.object.baseDisposition = 50; r.object.race = dunmer
  r.object.faction = hlaalu; return r end
local nolar = unloaded(npc("nolar"))
check(core.effectiveDisposition(nolar) == 27, "50 base +5 race -10 personality -6 faction -2 bounty -10 disease")
check(core.effectiveDisposition({ object = { disposition = 64, baseDisposition = 50 } }) == 64,
  "a loaded NPC: MWSE's own effective value")

local house = door(cell("Balmora, Nolar House", true, { nolar }))
check(core.opener(house, 20) == nil, "at 27 to the player, not willing to open (the raw 50 was)")
tes3.mobilePlayer.personality.current = 100
check(core.effectiveDisposition(nolar) == 62 and core.opener(house, 20) == nolar, "a likeable player is let in")
local low = core.knockChance(nolar, 20)
tes3.mobilePlayer.personality.current = 30
check(core.knockChance(nolar, 20) < low, "the knock chance follows the same disposition")

local guild = { playerJoined = true, playerRank = 2 }
guild.reactions = { { faction = guild, reputation = 3 } }
tes3.player.object.spells = {}; tes3.mobilePlayer.bounty = 0; tes3.mobilePlayer.personality.current = 50
check(core.effectiveDisposition({ object = { baseDisposition = 40, faction = guild } }) == 40 + (0.5 * 2 + 1) * 3 * 3,
  "a member: the faction's reaction to itself, at the player's rank")
guild.playerExpelled = true
check(core.effectiveDisposition({ object = { baseDisposition = 40, faction = guild } }) == 40, "expelled: no faction term")
check(core.effectiveDisposition({ object = { baseDisposition = 95 } }) == 95, "nothing else applies: the base")
tes3.mobilePlayer.personality.current = 0
check(core.effectiveDisposition({ object = { baseDisposition = 10 } }) == 0, "never below 0")
''')
