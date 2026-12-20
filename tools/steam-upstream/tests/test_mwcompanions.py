"""mwcompanions: following, warping and follower combat, run under LuaJIT against stubbed MWSE."""
import os
import struct
import subprocess
import tempfile

import pytest


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
MODS = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite")
ATTEND_ME = os.path.dirname(MODS)
pytestmark = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")

# a stand-in for abot's water life: one plugin file with one creature, read the way mwcompanions reads it
GAME = tempfile.mkdtemp(prefix="mwcompanions-test-")
os.makedirs(os.path.join(GAME, "Data Files"))


def _crea(id_):
    name = id_.encode() + b"\0"
    body = b"NAME" + struct.pack("<I", len(name)) + name
    return b"CREA" + struct.pack("<III", len(body), 0, 0) + body


with open(os.path.join(GAME, "Data Files", "abotWaterLife.esm"), "wb") as f:
    f.write(b"TES3" + struct.pack("<III", 0, 0, 0) + _crea("ab01trout9") + _crea("Dreugh"))

HARNESS = r'''
handlers, timers, positioned, logs, delayed = {}, {}, {}, {}, {}
installed = false
lfs = { fileexists = function() return installed end }
userConfigs = { ["Easy Escort"] = { ignoreList = { ["ab01bluegill"] = true, ["imperial guard"] = true } } }  -- no longer read
mwse = {
  loadConfig = function(name, defaults)
    if name ~= "mwcompanions" then return userConfigs[name] end
    local c = {}
    for k, v in pairs(defaults) do c[k] = v end
    c.blacklist = {}
    return c
  end,
  saveConfig = function() end,
  log = function(fmt, ...) logs[#logs + 1] = string.format(fmt, ...) end,
  Logger = { new = function() return { outputFile = true, info = function(_, ...) mwse.log(...) end } end },
}
local V = {}
V.__index = V
function vec(x, y, z) return setmetatable({ x = x, y = y, z = z }, V) end
function V:copy() return vec(self.x, self.y, self.z) end
function V:distance(o) return math.sqrt((self.x - o.x) ^ 2 + (self.y - o.y) ^ 2 + (self.z - o.z) ^ 2) end
tes3vector3 = { new = vec }
timer = {
  simulate = 1,
  start = function(p) local t = { p = p, cancel = function(self) self.cancelled = true end }; timers[#timers + 1] = t; return t end,
  register = function(name, fn) handlers["timer:" .. name] = fn end,
  delayOneFrame = function(fn) delayed[#delayed + 1] = fn end,
}
local town = { id = "Balmora", isInterior = false }
tes3 = {
  objectType = { npc = 2, creature = 6 },
  actorType = { creature = 0, npc = 1 },
  aiPackage = { none = -1, wander = 0, travel = 1, escort = 2, follow = 3 },
  effect = { soultrap = 58 },
  event = setmetatable({}, { __index = function(_, k) return k end }),
  refs = {},
  menuMode = function() return false end,
  getReference = function(id) return tes3.refs[id] end,
  getActiveCells = function() return activeCells or {} end,
  positionCell = function(p) positioned[#positioned + 1] = p; p.reference.position = p.position; p.reference.cell = p.cell end,
  setAIWander = function(p) p.reference.mobile.package = { type = tes3.aiPackage.wander } end,
  setAIFollow = function(p) p.reference.mobile.package = { type = tes3.aiPackage.follow, targetActor = tes3.mobilePlayer } end,
  isAffectedBy = function(p) return p.reference.soulTrapped == true end,
  makeSafeObjectHandle = function(r) return { valid = function() return not r.unloaded end, getObject = function() return r end } end,
  installDirectory = [[GAMEDIR]],
  isModActive = function(name) return name == "abotWaterLife.esm" end,
  messageBox = function() end,
}
tes3.mobilePlayer = { levitate = 0, waterWalking = 0, isSneaking = false, friendlyActors = {} }
tes3.player = { position = vec(0, 0, 0), facing = 0, orientation = vec(0, 0, 0), cell = town, mobile = tes3.mobilePlayer, data = {} }
tes3.mobilePlayer.reference = tes3.player
event = { register = function(name, fn) local prev = handlers[name] handlers[name] = prev and function(...) prev(...) return fn(...) end or fn end, trigger = function() end }   -- every handler runs, as in MWSE
package.path = [[MODS\?.lua;ATTENDME_PATH\?.lua;]] .. package.path
require("mwcompanions.main")
handlers.initialized()
config = require("mwcompanions.config")
core = require("mwcompanions.core")

-- an actor; opts.package = "follow" | "escort" | "wander" | nil, opts.companion = 1 puts the local on its script
function actor(id, opts)
  opts = opts or {}
  local script
  if opts.companion then script = { id = "s", context = { companion = 0 } } end
  local obj = { id = id, objectType = opts.creature and tes3.objectType.creature or tes3.objectType.npc,
    script = opts.script or script }
  -- as in MWSE: isGuard is on the actor's instance (ref.object, mobile.object), never on the base record
  local inst = setmetatable({ isGuard = opts.guard }, { __index = obj })
  local ref = { id = id, baseObject = obj, object = inst, data = opts.data or {}, cell = opts.cell or town,
    position = opts.position or vec(100, 0, 0), attachments = { variables = { script = script and {} or nil } } }
  if script then
    if opts.creature then
      ref.context = setmetatable({}, { __index = function() error("context read on a creature") end })
    else
      ref.context = { companion = opts.companion }
    end
  end
  local mob = { reference = ref, canMove = true, canAct = true, inCombat = false, isDead = false, alarm = 50,
    actorType = opts.creature and tes3.actorType.creature or tes3.actorType.npc, levitate = 0, waterBreathing = 0,
    waterWalking = 0, friendlyFireHitCount = 2, actionData = {},
    acrobatics = { current = 30 }, athletics = { current = 30 },
    health = { current = 100, base = 200, normalized = 0.5 }, fatigue = { current = 100, currentRaw = 100, base = 300 } }
  if opts.package then
    mob.package = { type = tes3.aiPackage[opts.package], targetActor = opts.target or tes3.mobilePlayer }
  end
  mob.aiPlanner = { getActivePackage = function() return mob.package end }
  function mob:stopCombat() self.inCombat = false; self.stopped = true end
  function mob:startCombat(t) self.inCombat = true; self.fighting = t end
  mob.object = inst
  ref.mobile = mob
  tes3.refs[id] = ref
  return mob
end
function party(...) tes3.mobilePlayer.friendlyActors = { ... } end
function on(...) config.enabled = true; for _, k in ipairs({ ... }) do config[k] = true end; handlers["mwcompanions:changed"]() end
function tick() for _, t in ipairs(timers) do if not t.cancelled and t.p.iterations == -1 then t.p.callback() end end end
function check(ok, message) if not ok then error(message, 2) end end
'''


def run(body):
    script = (HARNESS.replace("MODS", MODS).replace("ATTENDME_PATH", ATTEND_ME).replace("GAMEDIR", GAME)
              + body + '\nprint("ok")\n')
    out = subprocess.run([LUAJIT, "-"], input=script, capture_output=True, text=True, cwd=ROOT)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr


def test_who_is_a_follower():
    run(r'''
check(not config.blacklist["ab01bluegill"], "Easy Escort's old ignore list is no longer taken over")
check(config.excludedPlugins["abotWaterLife.esm"] and config.excludedPlugins["abotWhereAreAllBirdsGoing.esp"],
      "abot's water life and birds are excluded plugins to begin with")
config.blacklist["imperial guard"] = true
check(core.followerKind(actor("hired", { package = "follow" })) == 1, "follow package on the player: follower")
check(core.followerKind(actor("julan", { package = "follow", companion = 1 })) == 2, "with companion = 1: companion")
check(core.followerKind(actor("waiting", { package = "wander", companion = 1 })) == 0, "told to wait: not followed up")
check(core.followerKind(actor("between", { companion = 1 })) == 2, "companion between packages")
check(core.followerKind(actor("pilgrim", { package = "escort" })) == 0, "escort quest NPC is not a follower")
check(core.isEscort(tes3.refs.pilgrim.mobile), "but is an escort")
check(core.followerKind(actor("other", { package = "follow", target = {} })) == 0, "following someone else")
check(core.followerKind(actor("watch", { package = "follow", guard = true })) == 0, "guards on a temporary follow")
local magged = actor("magged", { package = "follow" })     -- More Attentive Guards' interop names its follower
package.loaded["celediel.moreattentiveguards.interop"] = { getGuardFollower = function() return magged end }
check(core.followerKind(magged) == 0, "the guard More Attentive Guards has following a sneaking player")
package.loaded["celediel.moreattentiveguards.interop"] = { getGuardFollower = function() return nil end }
check(core.followerKind(magged) == 1, "once it lets go (no follower), the same NPC is judged as any other")
package.loaded["celediel.moreattentiveguards.interop"] = nil
check(core.followerKind(actor("imperial guard", { package = "follow" })) == 0, "blacklisted id")
check(core.followerKind(actor("ab01trout9", { package = "follow", creature = true })) == 0,
      "a creature the excluded plugin defines (read from the file)")
check(core.followerKind(actor("dreugh", { package = "follow", creature = true })) == 0, "ids match in any case")
check(core.followerKind(actor("ab01guguarpackmount", { package = "follow", creature = true })) == 1,
      "a creature no excluded plugin defines follows (abotGuars.esp's pack guar)")
config.whitelist["ab01trout9"] = true
check(core.followerKind(actor("ab01trout9", { package = "follow", creature = true })) == 1, "the whitelist wins")
config.whitelist["ab01trout9"] = nil
config.excludedPlugins["abotWaterLife.esm"] = nil
handlers["mwcompanions:changed"]()
check(core.followerKind(actor("ab01trout9", { package = "follow", creature = true })) == 1,
      "a plugin taken off the list: its creatures follow again once the menu closes")
config.excludedPlugins["abotWaterLife.esm"] = true
handlers["mwcompanions:changed"]()
local fish = actor("fish", { package = "follow", creature = true, companion = 1 })
check(core.followerKind(fish) == 1, "a creature's companion local is never read (crash)")
local seat = actor("rider", { package = "follow", companion = 1, data = { rfuzzo_noscript = true } })
check(core.followerKind(seat) == 1, "a script-stripped Immersive Travel passenger is never read")
local stripped = actor("stripped", { companion = 1 })
stripped.reference.attachments.variables.script = nil
check(core.followerKind(stripped) == 0, "an instance whose script was removed is never read")
''')


def test_nothing_happens_while_off():
    run(r'''
local far = actor("far", { package = "follow", position = vec(5000, 0, 0) })
party(far)
handlers.loaded()
check(#timers == 0, "no timer while the mod is off")
config.warp = true
handlers.loaded()
check(#timers == 0, "no timer while only a switch is on")
local e = { mobile = far, attacker = tes3.mobilePlayer, damage = 10 }
config.noFriendlyFire = true
handlers.damage(e)
check(e.damage == 10, "no handler acts while the master switch is off")
''')


def test_warp():
    run(r'''
local near = actor("near", { package = "follow", position = vec(500, 0, 0) })
local far = actor("far", { package = "follow", position = vec(5000, 0, 0) })
local away = actor("away", { package = "follow", cell = { id = "Balmora, Inn", isInterior = true } })
local fighter = actor("fighter", { package = "follow", companion = 1, position = vec(9000, 0, 0) }); fighter.inCombat = true
local ally = actor("ally", { package = "follow", position = vec(9000, 0, 0) }); ally.inCombat = true
local waiter = actor("waiter", { package = "wander", companion = 1, position = vec(9000, 0, 0) })
local crew = actor("crew", { package = "follow", position = vec(9000, 0, 0), data = { rfuzzo_invincible = true } })
local border = actor("border", { package = "follow", position = vec(300, 0, 0), cell = { id = "Balmora 2", isInterior = false } })
party(near, far, away, fighter, ally, waiter, crew, border)
on("warp")
check(#timers == 1 and timers[1].p.duration == 1, "one 1 s timer")
tick()
local moved = {}
for _, p in ipairs(positioned) do moved[p.reference.id] = true end
check(moved.far and moved.away and moved.ally, "far, other-cell and fighting plain followers warp")
check(not moved.near, "within the distance: stays")
check(not moved.border, "a few steps away across an outdoor cell border: stays")
check(not moved.fighter, "a companion in a fight stays in it")
check(not moved.waiter, "a waiting companion stays")
check(not moved.crew, "Immersive Travel actors stay")
for _, p in ipairs(positioned) do
  check(p.cell == town and p.position:distance(tes3.player.position) < 100, "behind the player, in the player's cell")
end
''')


def test_attend_me_recruits_are_followers_but_wait_and_move_commands_are_respected():
    run(r'''
local recruit = actor("recruit", { package = "wander", data = { attendMeCompanion = true },
  position = vec(5000, 0, 0) })
package.loaded["attendmemwse.followers"] = {}
check(core.followerKind(recruit) == 2 and core.isFollower(recruit), "Attend Me recruits count as companions")
check(not core.shouldWarp(recruit, 2, 2000), "Attend Me wait/wander commands are not overridden by warping")
on("assist")
party(recruit)
local bandit = actor("bandit")
handlers.combatStarted({ actor = bandit, target = tes3.mobilePlayer })
check(not recruit.inCombat, "Attend Me wait orders are not overridden by automatic assist")
recruit.package = { type = tes3.aiPackage.follow, targetActor = tes3.mobilePlayer }
check(core.shouldWarp(recruit, 2, 2000), "an actively-following Attend Me recruit can be warped")
handlers.combatStarted({ actor = bandit, target = tes3.mobilePlayer })
check(recruit.inCombat, "actively-following Attend Me companions can still assist")
''')


def test_attend_me_auto_teleport_takes_precedence_over_mwcompanions_warp():
    run(r'''
userConfigs.AttendMeMWSE = { teleportFollowers = true }
package.loaded["attendmemwse.followers"] = {}
package.loaded["attendmemwse.teleport"] = { process = function() end }
local far = actor("recruit", { package = "follow", data = { attendMeCompanion = true },
  position = vec(5000, 0, 0) })
party(far)
on("warp")
tick()
check(#positioned == 0, "Attend Me owns automatic teleportation while it is enabled")
''')


def test_levitate_and_traits():
    run(r'''
local f = actor("f", { package = "follow" })
party(f)
on("levitateWater", "followerTraits")
tes3.mobilePlayer.levitate = 1
tick()
check(f.levitate == 1 and f.isFlying and f.reference.data.mwcompanionsLevitate, "levitates with the player")
check(f.alarm == 0 and f.waterBreathing == 1 and f.acrobatics.current == 150 and f.athletics.current == 220, "traits")
tes3.mobilePlayer.levitate = 0
tick()
check(f.levitate == 0 and not f.isFlying and not f.reference.data.mwcompanionsLevitate, "and lands with the player")
local own = actor("own", { package = "follow" }); own.waterWalking = 1
party(own)
tick()
check(own.waterWalking == 1, "an effect the follower has of its own is left alone")
''')


def test_friendly_fire():
    run(r'''
on("noFriendlyFire")
local f = actor("f", { package = "follow" })
local e = { mobile = f, attacker = tes3.mobilePlayer, damage = 10 }
handlers.damage(e)
check(e.damage == 0 and f.friendlyFireHitCount == 0, "the player's hit on a follower does nothing")
local foe = actor("foe")
e = { mobile = foe, attacker = tes3.mobilePlayer, damage = 10 }
handlers.damage(e)
check(e.damage == 10, "enemies are hurt")
local trapped = actor("trapped", { package = "follow" }); trapped.reference.soulTrapped = true
e = { mobile = trapped, attacker = tes3.mobilePlayer, damage = 10 }
handlers.damage(e)
check(e.damage == 10, "soul-trapping a follower still works")
local s = { caster = tes3.player, target = f.reference, effect = { object = { isHarmful = true, id = 14 } }, resistedPercent = 0 }
handlers.spellResist(s)
check(s.resistedPercent == 100, "harmful spells between friends are resisted")
s = { caster = tes3.player, target = f.reference, effect = { object = { isHarmful = false, id = 75 } }, resistedPercent = 0 }
handlers.spellResist(s)
check(s.resistedPercent == 0, "healing still lands")
''')


def test_warp_now_brings_known_companions_from_other_cells():
    run(r'''
on("warp")
local j = actor("jiub", { companion = 1, package = "follow" })
local near = actor("near", { companion = 1, package = "follow" })
local w = actor("waits", { companion = 1, package = "follow" })
party(j, near, w)
tick()
check(tes3.player.data.mwcompanionsKnown.jiub and tes3.player.data.mwcompanionsKnown.waits, "followers kept in the save")
w.package = { type = tes3.aiPackage.wander }          -- told to wait
party(j, near)
tick()
check(not (tes3.player.data.mwcompanionsWaiting or {}).waits, "a moment off its package is not enough")
for _, t in ipairs(timers) do t.cancelled = true end  -- MWSE cancels the timers on a load
handlers.loaded()                                     -- another save: the sweep count starts over
for _ = 1, 9 do tick() end
check(not (tes3.player.data.mwcompanionsWaiting or {}).waits, "a load doesn't carry the sweep count over")
tick()                                                -- the tenth sweep in a row
check(tes3.player.data.mwcompanionsKnown.waits and tes3.player.data.mwcompanionsWaiting.waits,
    "one told to wait stays on the roster, marked waiting")
w.reference.context.companion = 0                     -- dismissed, or a mod's script clears it
tick()
check(w.reference.context.companion == 0 and not tes3.player.data.mwcompanionsKnown.waits,
    "companion set to 0: it leaves the roster, and the value is left as set")
j.reference.data.mwcompanionsCollapsed = true         -- knocked out in a cave the player left
j.reference.cell = { id = "cave", isInterior = true }
j.reference.mobile = nil
local ag = actor("ag", { companion = 1, package = "wander" })  -- unhired: companion = 1 but never followed
ag.reference.cell = { id = "cave", isInterior = true }
tes3.player.data.mwcompanionsKnown.ag = "ag"
party(near)
tick()
check(tes3.player.data.mwcompanionsKnown.jiub, "an unloaded one is kept")
check(ag.reference.cell.id == "cave", "the left-behind warp never brings an NPC that has not followed")
positioned = {}
handlers["mwcompanions:warpNow"]()
check(#positioned == 0, "nothing moves until the menu closes")
handlers.menuExit()
check(#positioned == 1 and positioned[1].reference == j.reference and j.reference.cell == tes3.player.cell,
  "only the one in another cell is brought to the player, never one that has not followed")
''')


def test_collapsed_companion_gets_up_after_a_load_without_its_timer():
    run(r'''
on("resilient")
local j = actor("jiub", { package = "wander", data = { mwcompanionsCollapsed = true } })
activeCells = { { iterateReferences = function()
  local done = false
  return function() if not done then done = true; return j.reference end end
end } }
timers = {}
handlers.loaded()                                   -- the save kept the mark, not the timer
local t = timers[#timers]
check(t and t.p.callback == "mwcompanions:recover" and t.p.data.id == "jiub", "a loaded save re-arms the recovery")
handlers["timer:mwcompanions:recover"]({ timer = { data = t.p.data } })
check(j.package.type == tes3.aiPackage.follow and not j.reference.data.mwcompanionsCollapsed, "and he follows again")
activeCells = nil
j.reference.data.mwcompanionsCollapsed = true
timers = {}
handlers.mobileActivated({ reference = j.reference })
check(#timers == 1 and timers[1].p.callback == "mwcompanions:recover", "so does coming into a loaded cell")
timers = {}
handlers.mobileActivated({ reference = actor("other").reference })
check(#timers == 0, "nothing for an actor that is not collapsed")
''')


def test_a_companion_with_no_ai_package_follows_again():
    run(r'''
on()
local seen = { mwcompanionsFollowed = true }               -- seen following the player before
local lost = actor("jiub", { companion = 1, data = seen })  -- companion = 1, no active package at all
local waiting = actor("waits", { companion = 1, package = "wander", data = { mwcompanionsFollowed = true } })
local stranger = actor("stranger")
local unhired = actor("_arh_comp_ag", { companion = 1 })   -- Companions of Morrowind: companion = 1 before hiring
local list = { lost.reference, waiting.reference, stranger.reference, unhired.reference }
activeCells = { { iterateReferences = function()
  local i = 0
  return function() i = i + 1; return list[i] end
end } }
delayed = {}
handlers.loaded()
for _, fn in ipairs(delayed) do fn() end
check(lost.package and lost.package.type == tes3.aiPackage.follow, "the lost companion follows the player again")
check(waiting.package.type == tes3.aiPackage.wander, "one told to wait keeps waiting")
check(stranger.package == nil, "not a companion: left alone")
check(unhired.package == nil, "companion = 1 but never seen following: not recruited")
lost.package = nil
delayed = {}
handlers.menuExit()
for _, fn in ipairs(delayed) do fn() end
check(lost.package and lost.package.type == tes3.aiPackage.follow, "and again after a dialogue")

-- runs every one-frame callback and every one-second check until none is left (not the repeating sweep)
local function settle()
  local busy = true
  while busy do
    busy = false
    local i = 1
    while delayed[i] ~= nil do
      local fn = delayed[i]; delayed[i] = false
      if fn then fn(); busy = true end
      i = i + 1
    end
    for _, t in ipairs(timers) do
      if not t.ran and t.p.iterations ~= -1 and t.p.duration == 1 and type(t.p.callback) == "function" then
        t.ran = true; t.p.callback(); busy = true
      end
    end
  end
end
local realFollow = tes3.setAIFollow

-- AI running but the planner takes nothing: the reference is disabled and enabled once
local dead = actor("deadplanner", { companion = 1, data = { mwcompanionsFollowed = true } })
local r = dead.reference
local rebuiltOnce = false
r.disable = function(self) self.disabled = true end
r.enable = function(self) self.disabled = false; rebuiltOnce = true end
local distanceChecks = 0
local pm = { allMobileActors = { dead } }
function pm.checkPlayerDistance() distanceChecks = distanceChecks + 1 end
tes3.worldController = { mobManager = { processManager = pm } }
tes3.setAIFollow = function(p) if rebuiltOnce then realFollow(p) end end
list = { r }
delayed, timers = {}, {}
handlers.loaded()
settle()
check(rebuiltOnce and not r.disabled, "disabled and enabled once")
check(dead.package and dead.package.type == tes3.aiPackage.follow, "follows after the rebuild")
check(distanceChecks == 0, "its AI was running: no distance check")
dead.package, rebuiltOnce = nil, false
delayed, timers = {}, {}
handlers.menuExit()
settle()
check(not rebuiltOnce, "not rebuilt twice in one load")

-- AI not running at all: the engine's AI distance check is forced, and then it follows
local idle = actor("idle", { companion = 1, data = { mwcompanionsFollowed = true } })
pm.allMobileActors = {}
tes3.setAIFollow = function(p) if distanceChecks > 0 then realFollow(p) end end
list = { idle.reference }
delayed, timers = {}, {}
handlers.loaded()
settle()
check(distanceChecks == 1, "the distance check is forced once")
check(idle.package and idle.package.type == tes3.aiPackage.follow, "and then it follows")
tes3.setAIFollow = realFollow
tes3.worldController = nil
activeCells = nil
''')


def test_a_companion_losing_its_package_is_logged_with_what_happened_before():
    run(r'''
on("warp")
local j = actor("jiub", { companion = 1, package = "follow" })
party(j)
tes3.worldController = { mobManager = { processManager = { allMobileActors = { j }, allPlanners = {} } } }
tick()                                                  -- seen following: watched
check(j.reference.data.mwcompanionsFollowed, "seen following: marked in its saved data, so it may be repaired")
handlers.infoResponse({ reference = j.reference, command = "AiWander 0 0 0 0", info = { id = "123" },
  dialogue = { id = "meet somewhere" } })
j.package = nil                                         -- the order is gone
logs = {}
tick()
local found
for _, l in ipairs(logs) do if l:find("now has no AI package", 1, true) then found = l end end
check(found, "the loss is logged")
check(found:find("meet somewhere", 1, true) and found:find("AiWander 0 0 0 0", 1, true), "with the dialogue before it")
logs = {}
tick()
local again = false
for _, l in ipairs(logs) do if l:find("now has no AI package", 1, true) then again = true end end
check(not again, "logged once")
tes3.worldController = nil
''')


def test_a_companion_whose_cell_unloads_is_not_reported():
    run(r'''
on("warp")
local j = actor("jiub", { companion = 1, package = "follow" })
party(j)
tick()                                                  -- seen following: watched
j.package = nil
j.aiPlanner = nil                                       -- its cell is unloading: the planner is gone
logs = {}
tick()
for _, l in ipairs(logs) do check(not l:find("no AI package", 1, true), "not reported: " .. l) end
check(j.package == nil, "not given a follow while it is taken down")
''')


def test_collapse_instead_of_death():
    run(r'''
on("resilient")
local f = actor("f", { package = "follow" })
local enemy = actor("enemy"); enemy.actionData.target = f
local ghost = actor("ghost"); ghost.actionData.target = f
f.hostileActors = { enemy, ghost }
local e = { mobile = f, attacker = enemy, damage = 150 }
handlers.damage(e)
check(e.damage == 0, "the killing blow is blocked")
check(ghost.actionData.target == tes3.mobilePlayer, "a second enemy on it turns to the player too")
check(f.fatigue.currentRaw < 0 and f.health.current == 10000 and f.package.type == tes3.aiPackage.wander, "knocked out, waiting, out of reach")
check(enemy.actionData.target == tes3.mobilePlayer, "the attacker turns to the player")
check(f.reference.data.mwcompanionsCollapsed, "flagged")
e = { mobile = f, attacker = enemy, damage = 50 }
handlers.damage(e)
check(e.damage == 0 and e.block, "no damage while collapsed")
e = { mobile = f, attacker = enemy, damage = -40, magicSourceInstance = {} }
handlers.damage(e)
check(e.damage == 0 and e.block, "a spell's splash, whatever its sign, is blocked while collapsed")
local t = timers[#timers]
check(t.p.callback == "mwcompanions:recover" and t.p.duration == 90, "a persistent recovery timer")
tes3.mobilePlayer.inCombat = true
handlers["timer:mwcompanions:recover"]({ timer = { data = t.p.data } })
check(not f.reference.data.mwcompanionsCollapsed, "a combat flag with no enemy listed doesn't hold the recovery")
f.reference.data.mwcompanionsCollapsed = true
tes3.mobilePlayer.hostileActors = { enemy }
handlers["timer:mwcompanions:recover"]({ timer = { data = t.p.data } })
check(f.reference.data.mwcompanionsCollapsed and timers[#timers].p.duration == 3, "stays down while the fight goes on")
tes3.mobilePlayer.inCombat = false
tes3.mobilePlayer.hostileActors = nil
handlers["timer:mwcompanions:recover"]({ timer = { data = t.p.data } })
check(f.package.type == tes3.aiPackage.follow and f.fatigue.currentRaw == 300 and f.health.current == 150 and not f.reference.data.mwcompanionsCollapsed,
  "wakes up and follows again")
local foe = actor("foe")
e = { mobile = foe, attacker = tes3.mobilePlayer, damage = 150 }
handlers.damage(e)
check(e.damage == 150, "enemies die")
-- a companion told to wait is knocked out too, and goes on waiting when it gets up
local w = actor("w", { package = "wander", companion = 1 })
e = { mobile = w, attacker = enemy, damage = 150 }
handlers.damage(e)
check(e.damage == 0 and w.reference.data.mwcompanionsCollapsed, "a waiting companion collapses")
t = timers[#timers]
handlers["timer:mwcompanions:recover"]({ timer = { data = t.p.data } })
check(w.package.type == tes3.aiPackage.wander and not w.reference.data.mwcompanionsCollapsed, "gets up, still waiting")
local hireling = actor("hireling", { package = "wander" })
e = { mobile = hireling, attacker = enemy, damage = 150 }
handlers.damage(e)
check(e.damage == 150, "a non-companion told to wander is not protected")
-- a magic tick that wouldn't kill leaves a companion under half health standing (Jiub, saved at 23.7/48)
local hurt = actor("hurt", { package = "follow" })
hurt.health.current = 20 hurt.health.normalized = 20 / 150
e = { mobile = hurt, attacker = enemy, damage = -1, magicSourceInstance = {} }
handlers.damage(e)
check(not hurt.reference.data.mwcompanionsCollapsed and hurt.package.type == tes3.aiPackage.follow,
  "a small magic hit under half health is no collapse")
e = { mobile = hurt, attacker = enemy, damage = -25, magicSourceInstance = {} }
handlers.damage(e)
check(hurt.reference.data.mwcompanionsCollapsed, "a lethal magic hit collapses")
''')


def test_assist_and_escort_self_defense():
    run(r'''
on("assist", "escortSelfDefense")
local julan = actor("julan", { package = "follow", companion = 1 })
local hired = actor("hired", { package = "follow" })
local pilgrim = actor("pilgrim", { package = "escort", companion = 1 })
party(julan, hired, pilgrim)
local bandit = actor("bandit")
handlers.combatStarted({ actor = bandit, target = tes3.mobilePlayer })
check(julan.fighting == bandit, "a companion joins the player's fight")
check(not hired.fighting, "plain followers don't (companions only)")
check(not pilgrim.fighting, "an escort isn't sent in")
bandit.actionData.target = tes3.mobilePlayer
pilgrim.inCombat = true
handlers.combatStarted({ actor = pilgrim, target = bandit })
for _, fn in ipairs(delayed) do fn() end
check(pilgrim.stopped and not pilgrim.inCombat, "an escort that joins on its own is pulled out")
delayed = {}; pilgrim.stopped = nil
bandit.actionData.target = pilgrim
pilgrim.inCombat = true
handlers.combatStarted({ actor = pilgrim, target = bandit })
for _, fn in ipairs(delayed) do fn() end
check(not pilgrim.stopped and pilgrim.inCombat, "an escort attacked itself defends itself")
''')


def test_mute_and_sneak_activate():
    run(r'''
on("muteOnCellChange", "noSneakActivate")
local f = actor("f", { package = "follow" })
local stranger = actor("stranger")
handlers.cellChanged({ cell = town, previousCell = {} })
local e = { passes = true, dialogue = { id = "Hello" }, reference = f.reference }
handlers.infoFilter(e)
check(e.passes == false, "a follower's greeting right after a cell change is muted")
e = { passes = true, dialogue = { id = "Hello" }, reference = stranger.reference }
handlers.infoFilter(e)
check(e.passes == true, "others still greet")
tes3.mobilePlayer.isSneaking = true
check(handlers.activate({ activator = tes3.player, target = f.reference }) == false, "no pickpocketing a follower by accident")
check(handlers.activate({ activator = tes3.player, target = stranger.reference }) == nil, "others can be activated")
''')


def test_overlap_warning():
    run(r'''
userConfigs.abotSmart_Companions = { autoWarp = 2, followersResiliency = 0 }
config.enabled = true; config.warp = true; config.resilient = true
local function warnings() local n = 0 for _, l in ipairs(logs) do if l:find("Warning", 1, true) then n = n + 1 end end return n end
logs = {}
handlers.initialized()
check(warnings() == 0, "orphaned configuration must not produce a warning")
installed = true
handlers.initialized()
local text = table.concat(logs, "\n")
check(text:find("Smart Companions warp", 1, true), "warns about the overlapping warp")
check(not text:find("Attend Me teleport", 1, true), "Attend Me teleport is coordinated, not treated as a conflict")
check(not text:find("resilient", 1, true), "no warning for an option that is off")
logs = {}; userConfigs.abotSmart_Companions.autoWarp = 0
handlers.initialized()
check(warnings() == 0, "disabled installed options must not warn")
''')


def test_escorts_cannot_die():
    run(r'''
on("escortProtection")
local pilgrim = actor("pilgrim", { package = "escort" })
local bandit = actor("bandit"); bandit.actionData.target = pilgrim
pilgrim.hostileActors = { bandit }
local e = { mobile = pilgrim, attacker = bandit, damage = 150 }
handlers.damage(e)
check(e.damage == 0 and pilgrim.health.current == 100 and pilgrim.fatigue.currentRaw == 0, "fatigue drains instead of death")
check(bandit.actionData.target == tes3.mobilePlayer, "the attacker turns to the player")
e = { mobile = pilgrim, attacker = bandit, damage = 5 }
handlers.damage(e)
check(e.damage == 0, "no damage while down")
pilgrim.fatigue.currentRaw = 40
tick()
check(pilgrim.fatigue.currentRaw == 0, "stays down while the fight lasts")
bandit.isDead = true
tick()
check(pilgrim.fatigue.currentRaw == 300, "gets up when the fight is over")
e = { mobile = pilgrim, attacker = bandit, damage = 5 }
handlers.damage(e)
check(e.damage == 5, "takes normal hits again")
local hired = actor("hired", { package = "follow" })
e = { mobile = hired, attacker = bandit, damage = 150 }
handlers.damage(e)
check(e.damage == 150, "only escorts are protected by this switch")
''')


def test_a_downed_escort_whose_cell_unloads_is_dropped_without_touching_its_mobile():
    run(r'''
on("escortProtection")
local pilgrim = actor("pilgrim", { package = "escort" })
local bandit = actor("bandit"); bandit.actionData.target = pilgrim
pilgrim.hostileActors = { bandit }
handlers.damage({ mobile = pilgrim, attacker = bandit, damage = 150 })
check(pilgrim.fatigue.currentRaw == 0, "knocked down")
-- the cell unloads: the reference's handle is no longer valid and the old mobile must not be read
pilgrim.reference.unloaded = true
for k in pairs(pilgrim) do pilgrim[k] = nil end
setmetatable(pilgrim, { __index = function(_, k) error("stale mobile read: " .. tostring(k)) end })
tick()
local alive = 0
for _, t in ipairs(timers) do if not t.cancelled and t.p.iterations == -1 and t.p.duration == 0.5 then alive = alive + 1 end end
check(alive == 0, "nothing left to hold down: the timer stops")
''')


def test_companions_put_their_weapon_away_after_the_fight():
    run(r'''
local function armed(id, opts)
  local mob = actor(id, opts)
  mob.weaponReady = true
  return mob
end
local jiub = armed("jiub", { package = "follow", companion = 1 })
local fighter = armed("fighter", { package = "follow", companion = 1 }); fighter.inCombat = true
local hired = armed("hired", { package = "follow" })
party(jiub, fighter, hired)
local me = tes3.mobilePlayer
on("sheatheAfterCombat")
check(#timers == 1, "the 1 s timer runs for this switch")
me.weaponReady = true; tick()
check(jiub.weaponReady, "left alone while the player's weapon is out")
me.weaponReady, me.castReady = false, true; tick()
check(jiub.weaponReady, "left alone while the player's spell is readied")
me.castReady, me.inCombat = false, true; tick()
check(jiub.weaponReady, "left alone while the player fights")
me.inCombat = false; tick()
check(not jiub.weaponReady, "put away once nobody fights")
check(fighter.weaponReady, "a companion still fighting keeps it out")
check(hired.weaponReady, "only companions")
''')


def test_mcm_exclusions_page():
    run(r'''
local registeredPage, pages = nil, {}
mwse.mcm = {
  createTemplate = function(p)
    return {
      createSideBarPage = function() return { createYesNoButton = function() end, createCategory = function() return { createYesNoButton = function() end, createSlider = function() end, createButton = function() end } end } end,
      createPage = function() local c = { createInfo = function() end, createHyperlink = function() end }; c.createCategory = function() return c end; return c end,
      createExclusionsPage = function(_, p) pages[#pages + 1] = p; if p.label == "Blacklist" then registeredPage = p end; return p end,
      register = function() end,
    }
  end,
  createTableVariable = function(p) return p end,
}
tes3.iterate = function(t)
  local i = 0
  return function()
    i = i + 1
    return t[i]
  end
end

require("mwcompanions.mcm")
check(registeredPage ~= nil, "exclusions page created")
check(#pages == 3 and pages[1].label == "Excluded Plugins" and pages[3].label == "Whitelist", "three pages")
check(pages[1].filters[1].type == "Plugin" and pages[1].variable.id == "excludedPlugins", "plugins, by the core page")
check(pages[3].variable.id == "whitelist" and pages[3].filters[1].label == "Followers", "the whitelist page")
check(registeredPage.label == "Blacklist", "exclusions page label")
check(registeredPage.leftListLabel == "Never Followers (Blacklisted)", "left list label")
check(registeredPage.rightListLabel == "Available Actors", "right list label")
check(registeredPage.showAllBlocked == true, "showAllBlocked is true")
check(#registeredPage.filters == 3, "has 3 filters")
check(registeredPage.filters[1].label == "Followers", "first filter is Followers")
check(type(registeredPage.filters[1].callback) == "function", "Followers filter has callback")

local me = tes3.mobilePlayer
local f1 = actor("jiub_follower", { package = "follow", companion = 1 })
party(f1)
local list = registeredPage.filters[1].callback()
check(#list == 1 and list[1] == "jiub_follower", "custom exclusion list returns active follower")

-- Case sensitivity test: check both lowercase and preserved case
config.blacklist["MixedCaseActor"] = true
local mixedActor = actor("MixedCaseActor", { package = "follow" })
check(core.isBlacklisted(mixedActor.reference), "isBlacklisted matches preserved casing from MCM")
''')



def test_quick_loot_pickpocket_menu_is_blocked_on_a_follower_while_sneaking():
    run(r'''
local pick, reactivate = handlers["herbert:MQL.pick_container"], handlers["herbert:MQL.reactivate_container"]
check(pick and reactivate, "both More QuickLoot menu events are hooked")
local f = actor("f", { package = "follow" })
local stranger = actor("stranger")
local function picked(ref) local e = { ref = ref, block = false, claim = false }; pick(e); return e.block end
tes3.mobilePlayer.isSneaking = true
check(not picked(f.reference), "nothing is blocked while the switch is off")
on("noSneakActivate")
check(picked(f.reference), "no pickpocket menu on a follower while sneaking")
check(not picked(stranger.reference), "strangers can still be pickpocketed")
tes3.mobilePlayer.isSneaking = false
check(not picked(f.reference), "standing, the follower's other menus (services) are left to Quick Loot")
tes3.mobilePlayer.isSneaking = true
local e = { container = { handle = { getObject = function() return f.reference end } }, block = false }
reactivate(e)
check(e.block, "a pickpocket menu kept from before isn't shown again on a follower")
e = { container = { handle = { getObject = function() return stranger.reference end } }, block = false }
reactivate(e)
check(not e.block, "a kept menu on a stranger comes back as before")
for _, bad in ipairs({ {}, { ref = {} }, { container = {} }, { container = { handle = { getObject = function() error("gone") end } } } }) do
  pick(bad); reactivate(bad)
  check(not bad.block, "a payload Quick Loot changed or emptied is left alone")
end
''')

def test_companion_aggression_controls_default_to_unchanged():
    run(r'''
check(config.detectionPercent == 100, "detection at 100 percent: unchanged")
check(config.ignorePassive == false and config.waitForPlayer == false and config.debugLog == false, "switches off")
local jiub = actor("jiub", { package = "follow", companion = 1, position = vec(0, 0, 0) })
party(jiub)
local rat = actor("rat", { creature = true, position = vec(5000, 0, 0) })
config.enabled = true
local e = { actor = jiub, target = rat }
check(handlers.combatStart(e) == nil and not e.block, "nothing is blocked at the defaults")
config.enabled = false
config.ignorePassive = true
e = { actor = jiub, target = rat }
check(handlers.combatStart(e) == nil and not e.block, "nothing is blocked while the master switch is off")
''')


def test_companion_aggression_controls():
    run(r'''
local jiub = actor("jiub", { package = "follow", companion = 1, position = vec(0, 0, 0) })
local hired = actor("hired", { package = "follow", position = vec(0, 0, 0) })
local pilgrim = actor("pilgrim", { package = "escort" })
party(jiub, hired, pilgrim)
local rat = actor("rat", { creature = true, position = vec(500, 0, 0) })
local racer = actor("cliffracer", { creature = true, position = vec(5000, 0, 0) })
local me = tes3.mobilePlayer
local function blocked(a, t)
  local e = { actor = a, target = t }
  local r = handlers.combatStart(e)
  check((r == false) == (e.block == true), "block and the return value agree")
  return e.block == true
end
config.enabled = true
config.backOff = false     -- this test starts the same fights over and over by design; the back-off has its own tests

-- companions leave passive creatures and NPCs alone
config.ignorePassive = true
check(blocked(jiub, rat), "a creature that isn't fighting anyone of ours is left alone")
check(blocked(hired, rat), "plain followers too")
rat.actionData.target = jiub
check(not blocked(jiub, rat), "a follower who is attacked fights back")
rat.actionData.target = hired
check(not blocked(jiub, rat), "a companion defends another follower")
rat.actionData.target = me
check(not blocked(jiub, rat), "a companion defends the player")
rat.actionData.target = nil
me.hostileActors = { rat }
check(not blocked(jiub, rat), "an actor in the player's fight")
me.hostileActors = {}
jiub.hostileActors = { rat }
check(not blocked(jiub, rat), "an actor already fighting the companion")
jiub.hostileActors = nil
me.actionData = { target = rat }
check(not blocked(jiub, rat), "whatever the player attacks")
me.actionData = nil
check(not blocked(pilgrim, rat), "escorts are left to escortSelfDefense")
check(not blocked(rat, jiub), "a creature starting a fight is not touched")
check(not blocked(jiub, me) and not blocked(jiub, hired), "fights with the player or a follower are not touched")
local stranger = actor("stranger", { position = vec(0, 0, 0) })
check(not blocked(stranger, rat), "actors who don't follow the player are not touched")

-- an Attend Me Attack order is the player's own, for that frame only
package.loaded["attendmemwse.actions"] = { isOpen = function() return true end }
handlers.mouseButtonDown({ button = 0 })
check(not blocked(jiub, rat), "an order clicked in Attend Me's action menu goes through")
for _, fn in ipairs(delayed) do fn() end
delayed = {}
check(blocked(jiub, rat), "only in that frame")
package.loaded["attendmemwse.actions"].isOpen = function() return false end
handlers.mouseButtonDown({ button = 0 })
check(blocked(jiub, rat), "a click with Attend Me's menu closed is an ordinary click")
userConfigs["AttendMeMWSE"] = { attendHotkey = { keyCode = 24 } }
tes3.isKeyEqual = function(p) return p.expected.keyCode == p.actual.keyCode end
handlers["mwcompanions:changed"]()
handlers.keyUp({ keyCode = 25 })
check(blocked(jiub, rat), "another key is not an order")
handlers.keyUp({ keyCode = 24 })
check(not blocked(jiub, rat), "Attend Me's command key released on a target goes through")
for _, fn in ipairs(delayed) do fn() end
delayed = {}
package.loaded["attendmemwse.actions"] = nil
config.ignorePassive = false

-- companions wait for the player to fight first
config.waitForPlayer = true
check(blocked(jiub, rat), "no fight of their own while the player isn't fighting")
rat.actionData.target = jiub
check(not blocked(jiub, rat), "attacked while waiting: they fight back")
rat.actionData.target = nil
me.inCombat = true
check(not blocked(jiub, rat), "once the player is in combat, they may")
me.inCombat = false
config.waitForPlayer = false

-- detection range: a share of the AI distance (7168 when it can't be read)
config.detectionPercent = 50
check(not blocked(jiub, rat), "within 3584 units")
check(blocked(jiub, racer), "beyond it")
racer.actionData.target = jiub
check(not blocked(jiub, racer), "attacked from any distance, they fight back")
racer.actionData.target = nil
tes3.worldController = { mobManager = { processManager = { aiDistance = 12000 } } }
check(not blocked(jiub, racer), "the range follows the game's AI Distance option")
tes3.worldController = nil
rat.reference.cell = { id = "elsewhere", isInterior = true }
check(blocked(jiub, rat), "an actor in another cell is out of range")
rat.reference.cell = jiub.reference.cell

-- debug lines, one per pair every 5 seconds
local n = #logs
blocked(jiub, racer)
check(#logs == n, "nothing is logged while debugLog is off")
config.debugLog = true
blocked(jiub, racer); blocked(jiub, racer)
check(#logs == n + 1 and logs[#logs]:find("jiub does not start a fight with cliffracer", 1, true)
  and logs[#logs]:find("out of detection range", 1, true), "one line naming the pair and the reason")

-- with assist on, a companion joins the player's fight once the enemy comes within range
on("assist")
local bandit = actor("bandit", { position = vec(6000, 0, 0) })
bandit.actionData.target = me
handlers.combatStarted({ actor = bandit, target = me })
check(not jiub.fighting, "an attacker beyond the range isn't run at")
me.inCombat = true
me.hostileActors = { bandit }
handlers.loaded()
check(#timers > 0, "the 1 s check runs while assist and a control are on")
tick()
check(not jiub.inCombat, "still out of range")
bandit.reference.position = vec(1000, 0, 0)
tick()
check(jiub.fighting == bandit, "joins once the enemy is within range")
check(not hired.fighting, "companions only, as assist")
check(logs[#logs]:find("jiub joins the player's fight against bandit", 1, true), "logged")
''')


def test_friendly_fire_is_cancelled_before_a_collapse():
    run(r'''
on("noFriendlyFire", "resilient")
local f = actor("f", { package = "follow" })
local e = { mobile = f, attacker = tes3.mobilePlayer, damage = 500 }
handlers.damage(e)
check(e.damage == 0 and not f.reference.data.mwcompanionsCollapsed, "a lethal hit from the player is cancelled, no collapse")
''')


def test_getting_up_gives_back_the_escort_order():
    run(r'''
on("resilient")
config.escortProtection = false   -- else an escort is only knocked down for the fight
local escorts = {}
tes3.setAIEscort = function(p) escorts[#escorts + 1] = p; p.reference.mobile.package = { type = tes3.aiPackage.escort } end
local guide = actor("guide", { package = "escort", companion = 1 })
guide.package.destination = vec(1000, 2000, 30)
guide.package.duration = 24
guide.package.destinationCell = { id = "Ald'ruhn" }
local enemy = actor("enemy"); enemy.actionData.target = guide
local e = { mobile = guide, attacker = enemy, damage = 500 }
handlers.damage(e)
check(guide.reference.data.mwcompanionsCollapsed, "collapsed")
local t = timers[#timers]
handlers["timer:mwcompanions:recover"]({ timer = { data = t.p.data } })
local p = escorts[1]
check(p and p.destination[1] == 1000 and p.destination[2] == 2000 and p.duration == 24 and p.cell == "Ald'ruhn",
  "the escort goes on to its destination, not a plain follow")
check(guide.reference.data.mwcompanionsCollapsedOrder == nil, "the kept order is cleared")
''')


# ---- t370u: a follower does not restart a fight with something out of reach, and keeps quiet about it ----------------

BACKOFF_SETUP = r'''
local clock = 1000
os.clock = function() return clock end
function advance(s) clock = clock + s end
handlers.loaded()
local jiub = actor("aa_comp_jiub", { package = "follow", companion = 1, position = vec(0, 0, 0) })
party(jiub)
local me = tes3.mobilePlayer
on("assist", "waitForPlayer")
me.inCombat = true
function fires(id)
  local e = { passes = true, dialogue = { id = id }, reference = jiub.reference }
  handlers.infoFilter(e)
  return e.passes == false
end
function backOffLines()
  local n = 0
  for _, l in ipairs(logs) do if l:find("backs off", 1, true) then n = n + 1 end end
  return n
end
'''


def test_back_off_defaults_on_with_a_switch():
    run(r'''
check(config.backOff == true, "the back-off is on by default (a fix, not a feature)")
''')


def test_a_flier_far_above_is_not_fought_and_logged_once():
    run(BACKOFF_SETUP + r'''
local bat = actor("ab01bat0200000000", { creature = true, position = vec(0, 0, 715) })
bat.isFlying = true
bat.actionData.target = me
me.hostileActors = { bat }
for _ = 1, 8 do tick(); advance(1) end
check(not jiub.fighting, "no fight with a flier 715 units above")
check(backOffLines() == 1, "one log line for the back-off, not one per second: " .. backOffLines())
local named = false
for _, l in ipairs(logs) do if l:find("aa_comp_jiub backs off ab01bat0200000000", 1, true) and l:find("a flier 715 units above it", 1, true) then named = true end end
check(named, "the line names the companion, the target and the reason")
check(not fires("Attack") and not fires("Hit"), "no combat line was muted: none was started")
-- the engine's own attempt is blocked too, with no combat-controls switch involved
local e = { actor = jiub, target = bat }
check(handlers.combatStart(e) == false and e.block == true, "the engine's own start is blocked during the back-off")
-- it dives and hits him: he defends at once, whatever the back-off says
handlers.damage({ mobile = jiub, attacker = bat, damage = 4 })
bat.reference.position = vec(0, 0, 100)
tick()
check(jiub.fighting == bat, "a hit on him ends the back-off")
-- back-off over, still far above: another back-off (and another line), not a fight
jiub.fighting, jiub.inCombat = nil, false
bat.reference.position = vec(0, 0, 900)
advance(60)
tick()
check(not jiub.fighting, "far above again after the hit window: backs off again")
check(backOffLines() == 2, "one line per back-off")
-- once it comes down within reach after the back-off, he fights it
advance(60)
bat.reference.position = vec(0, 0, 120)
tick()
check(jiub.fighting == bat, "within reach again: fights")
''')


def test_a_reachable_target_is_still_fought_and_a_swimmer_below_is_not_a_reason():
    run(BACKOFF_SETUP + r'''
local rat = actor("rat", { creature = true, position = vec(300, 0, 200) })
me.hostileActors = { rat }
tick()
check(jiub.fighting == rat, "200 units up is within reach")
jiub.fighting, jiub.inCombat = nil, false
advance(20)
local fish = actor("ab01fish", { creature = true, position = vec(300, 0, -900) })
me.hostileActors = { fish }
tick()
check(jiub.fighting == fish, "something far below that doesn't fly is not turned away on height alone")
''')


def test_repeated_starts_without_a_hit_mute_the_lines_then_back_off():
    run(BACKOFF_SETUP + r'''
local racer = actor("cliff racer", { creature = true, position = vec(400, 0, 0) })
me.hostileActors = { racer }
tick()
check(jiub.fighting == racer and not fires("Attack"), "the first start plays his line")
for _ = 2, 3 do
  jiub.inCombat, jiub.fighting = false, nil
  advance(1)
  tick()
  check(jiub.fighting == racer, "start " .. _)
  check(fires("Attack") and fires("Hit"), "his Attack and Hit lines are muted on a repeat start")
end
check(fires("Hello") == false, "Hello is not part of this")
check(backOffLines() == 1, "the third start in 10 s begins a back-off, one line")
jiub.inCombat, jiub.fighting = false, nil
for _ = 1, 5 do advance(1); tick() end
check(not jiub.fighting, "no more starts while backed off")
check(backOffLines() == 1, "and no more lines")
advance(3)
check(not fires("Attack"), "the mute ends after a few seconds")
-- he is hit: he fights back, and a Hit line of his is no longer muted
handlers.damage({ mobile = jiub, attacker = racer, damage = 3 })
check(not fires("Hit"), "a real hit lifts the mute")
tick()
check(jiub.fighting == racer, "and the back-off")
-- a slow rhythm (a start every 11 s) is not a repeat
local slow = actor("slowpoke", { creature = true, position = vec(400, 0, 0) })
me.hostileActors = { slow }
for _ = 1, 4 do
  jiub.inCombat, jiub.fighting = false, nil
  advance(11)
  tick()
  check(jiub.fighting == slow and not fires("Attack"), "starts 11 s apart are not repeats")
end
check(backOffLines() == 1, "and cause no back-off")
''')


def test_back_off_off_leaves_the_old_behaviour_and_attend_me_orders_pass():
    run(BACKOFF_SETUP + r'''
config.backOff = false
local bat = actor("ab01bat0200000000", { creature = true, position = vec(0, 0, 715) })
me.hostileActors = { bat }
tick()
check(jiub.fighting == bat, "with the switch off the fight starts as before")
check(backOffLines() == 0 and not fires("Attack"), "no lines muted, none logged")
config.backOff = true
jiub.fighting, jiub.inCombat = nil, false
-- the player's own order (Attend Me) is never turned away
local e = { actor = jiub, target = bat }
local am = { isOpen = function() return true end }
package.loaded["attendmemwse.actions"] = am
handlers.mouseButtonDown({ button = 0 })
check(handlers.combatStart(e) == nil and not e.block, "an Attend Me order goes through")
''')


def test_a_companion_left_behind_in_a_fight_is_brought_to_the_player():
    run(r"""
on("warp")
local tomb = { id = "Thelas Ancestral Tomb", isInterior = true }
local j = actor("jiub", { companion = 1, package = "follow" })
local ko = actor("ko", { companion = 1, package = "follow" })
local w = actor("waits", { companion = 1, package = "follow" })
party(j, ko, w)
tick()                                                  -- seen following: kept in the save
w.package = { type = tes3.aiPackage.wander }            -- told to wait
party(j, ko)
for _ = 1, 10 do tick() end                              -- ten sweeps not following: marked waiting
-- the player takes a door while Jiub is in a fight: he is not carried through, his cell unloads
j.inCombat = true
j.package = nil                                         -- the engine clears the package as the cell is taken down
ko.reference.data.mwcompanionsCollapsed = true
local jm, km = j.reference.mobile, ko.reference.mobile
j.reference.mobile, ko.reference.mobile = nil, nil
tes3.player.cell = tomb
party()
positioned, delayed = {}, {}
tick()
check(#positioned == 0, "not at once: a companion carried through late is not warped")
tick()
check(#positioned == 1 and positioned[1].reference == j.reference, "apart for two sweeps: Jiub is brought, the knocked out one is not")
check(j.reference.cell == tomb and positioned[1].position:distance(tes3.player.position) < 100, "behind the player")
j.reference.mobile = jm                                 -- rebuilt in the player's cell
for _, fn in ipairs(delayed) do fn() end
check(jm.stopped and not jm.inCombat, "the fight he left is ended")
check(jm.package and jm.package.type == tes3.aiPackage.follow, "and he follows the player again")
local logged
for _, l in ipairs(logs) do if l:find("left behind", 1, true) then logged = true end end
check(logged, "logged")
positioned = {}
tick(); tick()
check(#positioned == 0, "once brought, not again")
""")


def test_a_stale_fight_with_no_package_far_from_the_player_is_ended_and_warped():
    run(r"""
on("warp")
tes3.worldController = { mobManager = { processManager = { allMobileActors = {}, allPlanners = {} } } }
local j = actor("jiub", { companion = 1, package = "follow" })
party(j)
tick()                                                  -- seen following, near
j.package = nil
j.inCombat = true
j.reference.position = vec(9000, 0, 0)                  -- he stayed behind
positioned = {}
tick()
check(j.stopped, "a fight with no package, far away, is ended")
check(j.package and j.package.type == tes3.aiPackage.follow, "the follow order is given back")
tick()
local moved
for _, p in ipairs(positioned) do if p.reference == j.reference then moved = true end end
check(moved, "and he warps to the player")
-- a real fight (a package) far away is left alone
local k = actor("k", { companion = 1, package = "follow", position = vec(9000, 0, 0) })
k.inCombat = true
positioned = {}
party(k)
tick()
check(not k.stopped and #positioned == 0, "a companion fighting with a package is left alone")
tes3.worldController = nil
""")


def test_a_knocked_out_companion_counts_as_the_players_side():
    run(r"""
on("noFriendlyFire", "resilient")
local j = actor("jiub", { package = "follow", companion = 1 })
local foe = actor("foe"); foe.actionData.target = j
j.hostileActors = { foe }
handlers.damage({ mobile = j, attacker = foe, damage = 500 })
check(j.reference.data.mwcompanionsCollapsed and j.package.type == tes3.aiPackage.wander, "knocked out, on a wander package")
check(core.followerKind(j) == 0 and core.isCollapsed(j) and core.isPartySide(j), "not a follower, but still the player's side")
check(core.areFriends(tes3.mobilePlayer, j), "friends with the player while down")
-- the player's hit and splash on him while he is down are friendly fire, not a reason to turn on the player
j.friendlyFireHitCount = 3
local e = { mobile = j, attacker = tes3.mobilePlayer, damage = 10 }
handlers.damage(e)
check(e.damage == 0 and j.friendlyFireHitCount == 0, "the player's hit on a knocked-out companion is cancelled and not counted")
local s = { caster = tes3.player, target = j.reference, effect = { object = { isHarmful = true, id = 14 } }, resistedPercent = 0 }
handlers.spellResist(s)
check(s.resistedPercent == 100, "harmful spells from the player are resisted")
""")


def test_no_combat_between_the_player_and_their_own_people():
    run(r"""
local j = actor("jiub", { package = "follow", companion = 1 })
local hired = actor("hired", { package = "follow" })
local down = actor("down", { package = "wander", data = { mwcompanionsCollapsed = true } })
local waiting = actor("waiting", { package = "wander", companion = 1 })
local foe = actor("foe")
local me = tes3.mobilePlayer
party(j, hired)
config.enabled = true
local function blocked(a, t)
  local e = { actor = a, target = t }
  local r = handlers.combatStart(e)
  check((r == false) == (e.block == true), "block and the return value agree")
  return e.block == true
end
check(not blocked(j, me), "off with the switch: the engine decides, as before")
config.noFriendlyFire = true
check(blocked(j, me), "a follower does not start a fight with the player")
check(blocked(me, j), "nor the player with a follower")
check(blocked(down, me), "a knocked-out companion does not turn on the player")
check(blocked(me, down), "nor the player on him")
check(blocked(j, hired), "followers don't fight each other")
check(blocked(hired, down), "nor a follower a knocked-out companion")
check(not blocked(j, foe), "a follower still fights an enemy")
check(not blocked(foe, me), "an enemy still fights the player")
check(not blocked(waiting, me), "a companion told to wait is not covered")
-- one that gets past combatStart is ended, and the others do not join in
config.assist = true
local other = actor("other", { package = "follow", companion = 1 })
party(j, other)
down.hostileActors = {}
me.hostileActors = { down }
me.inCombat = true
down.actionData.target = me
local n = #delayed
handlers.combatStarted({ actor = down, target = me })
check(not other.fighting, "nobody is called to join a fight against a knocked-out companion")
for i = n + 1, #delayed do delayed[i]() end
check(down.stopped, "the fight is ended on the next frame")
""")


def test_a_knocked_out_companion_the_player_is_in_combat_with_still_gets_up():
    run(r"""
on("resilient", "noFriendlyFire")
local me = tes3.mobilePlayer
local j = actor("jiub", { package = "follow", companion = 1 })
local enemy = actor("enemy"); enemy.actionData.target = j
j.hostileActors = { enemy }
handlers.damage({ mobile = j, attacker = enemy, damage = 500 })
check(j.reference.data.mwcompanionsCollapsed, "knocked out")
local t = timers[#timers]
-- the fight is over, but he is the only one on the player's list and the player counts as in combat (t305u)
enemy.isDead = true
j.stopped = false
j.hostileActors = { me }
me.hostileActors = { j }
me.inCombat = true
function me:stopCombat() self.inCombat = false; self.hostileActors = {}; self.stopped = true end
handlers["timer:mwcompanions:recover"]({ timer = { data = t.p.data } })
check(not j.reference.data.mwcompanionsCollapsed and j.package.type == tes3.aiPackage.follow, "he gets up")
check(j.stopped and me.stopped and not me.inCombat, "his fight with the player is ended and the player is out of combat")
-- a real enemy still on the list keeps him down
j.reference.data.mwcompanionsCollapsed = true
local skeleton = actor("skeleton")
me.hostileActors = { j, skeleton }
me.inCombat = true
me.stopped = false
handlers["timer:mwcompanions:recover"]({ timer = { data = t.p.data } })
check(j.reference.data.mwcompanionsCollapsed and timers[#timers].p.duration == 3, "a living enemy keeps him down")
check(not me.stopped, "and the player's own fight with it is not ended")
-- a dead enemy does not
skeleton.isDead = true
handlers["timer:mwcompanions:recover"]({ timer = { data = t.p.data } })
check(not j.reference.data.mwcompanionsCollapsed, "a dead one does not")
""")


WAIT_SETUP = r"""
on("warp")
local cave = { id = "cave", isInterior = true }
local function waiting() return tes3.player.data.mwcompanionsWaiting or {} end
local function mk(id)
  return actor(id, { companion = 1, package = "follow", data = { mwcompanionsFollowed = true } })
end
local waits, unseen, torn, follows = mk("waits"), mk("unseen"), mk("torn"), mk("follows")
party(waits, unseen, torn, follows)
tick()                                                -- all seen following: on the roster
check(tes3.player.data.mwcompanionsKnown.waits and tes3.player.data.mwcompanionsKnown.torn, "roster")
waits.package = { type = tes3.aiPackage.wander }      -- told to wait
torn.package = { type = tes3.aiPackage.wander }
tick(); tick()                                        -- two sweeps: seen not following twice
unseen.package = { type = tes3.aiPackage.wander }     -- told to wait after the last sweep
check(not waiting().waits and not waiting().unseen, "not marked yet: far fewer than ten sweeps")
"""


def test_a_companion_told_to_wait_is_not_fetched_when_the_player_leaves_at_once():
    run(WAIT_SETUP + r"""
-- the player leaves for an interior; the cell goes: each mobile deactivates, then its reference has none
tes3.player.cell = cave
torn.aiPlanner = nil                                  -- an actor being taken down has no planner left to read
for _, m in ipairs({ waits, unseen, torn, follows }) do
  handlers.mobileDeactivated({ reference = m.reference, mobile = m })
end
check(waiting().waits, "told to wait and seen not following: marked as it is left behind")
check(waiting().unseen, "told to wait since the last sweep: its package is read as it deactivates")
check(waiting().torn, "no planner to read: the last sweep's reading counts")
check(not waiting().follows, "one that was following is not marked")
for _, m in ipairs({ waits, unseen, torn, follows }) do m.reference.mobile = nil end
party()                                               -- nobody is in the player's cell
positioned = {}
tick(); tick()
check(#positioned == 1 and positioned[1].reference == follows.reference, "only the follower is brought, " .. #positioned)
check(waits.reference.cell.id == "Balmora" and unseen.reference.cell.id == "Balmora" and torn.reference.cell.id == "Balmora",
  "the ones told to wait stay where they were")
""")


def test_cell_change_marks_a_waiter_that_deactivation_missed_and_following_clears_it():
    run(WAIT_SETUP + r"""
tes3.player.cell = cave
waits.reference.mobile = nil                          -- gone with its cell, no deactivation seen
torn.reference.mobile = nil
handlers.cellChanged({ previousCell = { id = "Balmora" }, cell = cave })
check(waiting().waits and waiting().torn, "seen not following and no longer loaded: marked on the cell change")
check(not waiting().unseen and not waiting().follows, "the others are loaded, or were following")
-- back in its cell, told to follow again: between packages nothing clears, a follow package does
tes3.player.cell = waits.reference.cell
waits.reference.mobile = waits
waits.package = nil
tick()
check(waiting().waits, "no package yet is not positive evidence")
tick()
check(waits.package and waits.package.type == tes3.aiPackage.follow and not waiting().waits, "following again clears it")
-- and it is marked again after another wait followed by a departure
waits.package = { type = tes3.aiPackage.wander }
tick()
handlers.mobileDeactivated({ reference = waits.reference, mobile = waits })
check(waiting().waits, "marked again")
""")


def test_waiting_count_is_sweeps_not_clock_time_and_menus_do_not_count():
    run(r"""
on("warp")
os.clock = function() error("the waiting count must not read the clock") end
local w = actor("waits", { companion = 1, package = "follow", data = { mwcompanionsFollowed = true } })
party(w)
tick()
w.package = { type = tes3.aiPackage.wander }
tes3.menuMode = function() return true end
for _ = 1, 30 do tick() end
check(not (tes3.player.data.mwcompanionsWaiting or {}).waits, "sweeps skipped in a menu are not counted")
tes3.menuMode = function() return false end
for _ = 1, 9 do tick() end
check(not (tes3.player.data.mwcompanionsWaiting or {}).waits, "nine sweeps are not enough")
tick()
check(tes3.player.data.mwcompanionsWaiting.waits, "ten sweeps are")
""")


def test_one_sweep_off_then_a_cell_change_is_left_behind_not_waiting():
    run(WAIT_SETUP.replace("tick(); tick()                                        -- two sweeps", "tick()  -- one sweep") + r"""
tes3.player.cell = cave
waits.reference.mobile = nil                          -- gone with its cell, no deactivation seen
handlers.cellChanged({ previousCell = { id = "Balmora" }, cell = cave })
check(not waiting().waits, "one sweep on a catch-up package is not an order to wait")
""")
