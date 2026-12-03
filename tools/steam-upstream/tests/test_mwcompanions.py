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
}
tes3.mobilePlayer = { levitate = 0, waterWalking = 0, isSneaking = false, friendlyActors = {} }
tes3.player = { position = vec(0, 0, 0), facing = 0, orientation = vec(0, 0, 0), cell = town, mobile = tes3.mobilePlayer }
tes3.mobilePlayer.reference = tes3.player
event = { register = function(name, fn) handlers[name] = fn end, trigger = function() end }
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
package.loaded["celediel.MoreAttentiveGuards.interop"] = { getGuardFollower = function() return magged end }
check(core.followerKind(magged) == 0, "the guard More Attentive Guards has following a sneaking player")
package.loaded["celediel.MoreAttentiveGuards.interop"] = { getGuardFollower = function() return nil end }
check(core.followerKind(magged) == 1, "once it lets go (no follower), the same NPC is judged as any other")
package.loaded["celediel.MoreAttentiveGuards.interop"] = nil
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
party(near, far, away, fighter, ally, waiter, crew)
on("warp")
check(#timers == 1 and timers[1].p.duration == 1, "one 1 s timer")
tick()
local moved = {}
for _, p in ipairs(positioned) do moved[p.reference.id] = true end
check(moved.far and moved.away and moved.ally, "far, other-cell and fighting plain followers warp")
check(not moved.near, "within the distance: stays")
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
package.loaded["AttendMeMWSE.followers"] = {}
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
package.loaded["AttendMeMWSE.followers"] = {}
package.loaded["AttendMeMWSE.teleport"] = { process = function() end }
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


def test_collapse_instead_of_death():
    run(r'''
on("resilient")
local f = actor("f", { package = "follow" })
local enemy = actor("enemy"); enemy.actionData.target = f
local e = { mobile = f, attacker = enemy, damage = 150 }
handlers.damage(e)
check(e.damage == 0, "the killing blow is blocked")
check(f.fatigue.currentRaw < 0 and f.health.current == 150 and f.package.type == tes3.aiPackage.wander, "knocked out, waiting")
check(enemy.actionData.target == tes3.mobilePlayer, "the attacker turns to the player")
check(f.reference.data.mwcompanionsCollapsed, "flagged")
e = { mobile = f, attacker = enemy, damage = 50 }
handlers.damage(e)
check(e.damage == 0, "no damage while collapsed")
local t = timers[#timers]
check(t.p.callback == "mwcompanions:recover" and t.p.duration == 90, "a persistent recovery timer")
handlers["timer:mwcompanions:recover"]({ timer = { data = t.p.data } })
check(f.package.type == tes3.aiPackage.follow and f.fatigue.currentRaw == 300 and not f.reference.data.mwcompanionsCollapsed,
  "wakes up and follows again")
local foe = actor("foe")
e = { mobile = foe, attacker = tes3.mobilePlayer, damage = 150 }
handlers.damage(e)
check(e.damage == 150, "enemies die")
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
      createSideBarPage = function() return { createYesNoButton = function() end, createCategory = function() return { createYesNoButton = function() end, createSlider = function() end } end } end,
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
package.loaded["AttendMeMWSE.actions"] = { isOpen = function() return true end }
handlers.mouseButtonDown({ button = 0 })
check(not blocked(jiub, rat), "an order clicked in Attend Me's action menu goes through")
for _, fn in ipairs(delayed) do fn() end
delayed = {}
check(blocked(jiub, rat), "only in that frame")
package.loaded["AttendMeMWSE.actions"].isOpen = function() return false end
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
package.loaded["AttendMeMWSE.actions"] = nil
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
rat.reference.cell = { id = "elsewhere" }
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
