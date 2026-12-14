"""mwpluginpatches: no fights reach the player during an Immersive Travel trip
(patches/immersiveTravelBubble.lua).

While Immersive Travel's own isTraveling says a trip is running, actors near the
player or hostile to the player get Fight 0 and combat stopped; their Fight comes
back when the trip ends or they are left behind. Companions and Immersive
Travel's crew (ref.data.rfuzzo_invincible / rfuzzo_noscript) are left alone.
"""
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
MOD = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite", "mwpluginpatches").replace("\\", "/")
SUITE = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite").replace("\\", "/")
pytestmark = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")

BOOT = r"""
local handlers, timers = {}, {}
event = { register = function(name, fn) handlers[tostring(name)] = fn end }
mwse = { log = function() end, loadConfig = function() return nil end, saveConfig = function() end }
timer = { simulate = "simulate", start = function(t) timers[#timers + 1] = t end }
lfs = { fileexists = function(p) return tostring(p):lower():find("immersivetravel", 1, true) ~= nil end }
local V = {}
V.__index = V
function V:distance(o) return math.abs(self.x - o.x) end
local function vec(x) return setmetatable({ x = x }, V) end

local function actor(id, x, fight, data)
  local m = { id = id, fight = fight, inCombat = true, isDead = false, stops = 0 }
  m.reference = { id = id, data = data or {}, position = vec(x), mobile = m }
  function m.stopCombat(self, force) assert(force == true) self.inCombat = false self.stops = self.stops + 1 end
  return m
end

local racer = actor("cliff racer", 3000, 90)              -- near, hostile
local farFoe = actor("far bandit", 20000, 70)             -- far, but on the player's hostile list
local crew = actor("guide", 100, 30, { rfuzzo_invincible = true })
local passenger = actor("passenger", 120, 30, { rfuzzo_noscript = true })
local buddy = actor("companion", 150, 50)
local near = { racer, crew, passenger, buddy }
local player = { reference = nil, isDead = false, friendlyActors = { buddy }, hostileActors = { farFoe } }
tes3 = {
  event = setmetatable({}, { __index = function(_, k) return k end }),
  isModActive = function() return false end,
  isInitialized = function() return false end,
  findGlobal = function() return nil end, getScript = function() return nil end,
  getObject = function() return nil end, findDialogue = function() return nil end,
  getSound = function() return nil end,
  mobilePlayer = player,
  player = { position = vec(0) },
  findActorsInProximity = function(p) assert(p.range == 4096) return near end,
}
package.path = [[SUITE/?.lua;]] .. package.path

local cfg = require("mwpluginpatches.config")
cfg.enabled = true
assert(cfg.immersiveTravelBubbleEnabled == true, "default on when Immersive Travel is installed")

-- Immersive Travel's save handler closes over its isTraveling
local travelling = true
local function isTraveling() return travelling end
local function itSave() if isTraveling() then return false end end
local travel = require("mwsaveguard.immersive_travel")
travel.noteTraveling(itSave)

local patch = require("mwpluginpatches.patches.immersiveTravelBubble")
assert(patch.init() == true, "init")
assert(handlers.loaded and handlers.mobileActivated and handlers.load, "events registered")
handlers.loaded()
assert(timers[1] and timers[1].iterations == -1 and timers[1].type == "simulate", "repeating tick")
assert(patch.traveling() == true, "trip read from Immersive Travel's isTraveling")

-- 1. during a trip: near and hostile actors are calmed, crew and companions are not
patch.tick()
assert(racer.fight == 0 and not racer.inCombat, "near racer calmed")
assert(racer.reference.data[patch.KEY] == 90, "racer's Fight kept in ref.data")
assert(farFoe.fight == 0 and not farFoe.inCombat, "hostile actor calmed wherever it is")
assert(crew.fight == 30 and crew.inCombat and crew.reference.data[patch.KEY] == nil, "crew left alone")
assert(passenger.fight == 30 and passenger.stops == 0, "passenger left alone")
assert(buddy.fight == 50 and buddy.stops == 0, "companion left alone")
assert(patch.heldCount() == 2, "two held")

-- 2. a second tick keeps the first saved Fight
racer.fight = 40   -- something else raised it mid-trip
patch.tick()
assert(racer.fight == 0 and racer.reference.data[patch.KEY] == 90, "original Fight not overwritten")

-- 3. the far foe stops being hostile and is past the leave distance: its Fight comes back
player.hostileActors = {}
patch.tick()
assert(farFoe.fight == 70 and farFoe.reference.data[patch.KEY] == nil, "left behind: Fight restored")
assert(racer.fight == 0, "racer still near")

-- 4. a held actor that drifts out of range but stays within the leave distance stays held
near = { crew, passenger, buddy }
racer.reference.position = vec(5000)
patch.tick()
assert(racer.fight == 0, "still within leave distance")

-- 5. trip ends: everything held gets its Fight back
travelling = false
patch.tick()
assert(racer.fight == 90 and racer.reference.data[patch.KEY] == nil, "trip over: Fight restored")
assert(patch.heldCount() == 0, "nothing held")

-- 6. a save or cell unload mid-trip: the key in ref.data is restored once the actor is active again off-trip
local saved = actor("saved racer", 100, 0, { [patch.KEY] = 85 })
patch.onLoad()
handlers.mobileActivated({ reference = saved.reference })
assert(saved.fight == 85 and saved.reference.data[patch.KEY] == nil, "restored on activation")

-- 7. toggle off mid-trip: held actors are released
travelling = true
near = { racer }
racer.reference.position = vec(100)
patch.tick()
assert(racer.fight == 0, "held again")
cfg.immersiveTravelBubbleEnabled = false
patch.tick()
assert(racer.fight == 90, "toggle off releases")

-- 8. right after a load the player has no position yet: the tick keeps the held actor and doesn't error
cfg.immersiveTravelBubbleEnabled = true
patch.tick()
assert(racer.fight == 0, "held again")
near = {}
local pos = tes3.player.position
tes3.player.position = nil
patch.tick()
assert(racer.fight == 0, "no position: still held")
tes3.player.position = pos

print("ok")
""".replace("SUITE", SUITE)


def test_immersive_travel_bubble(tmp_path):
    out = subprocess.run([LUAJIT, "-"], input=BOOT, capture_output=True, text=True, cwd=str(tmp_path), timeout=60)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr


def test_wired_into_main_mcm_and_docs():
    def read(*parts):
        with open(os.path.join(*parts), encoding="utf-8") as f:
            return f.read()
    assert 'require("mwpluginpatches.patches.immersiveTravelBubble")' in read(MOD, "main.lua")
    assert 'id = "immersiveTravelBubbleEnabled"' in read(MOD, "mcm.lua")
    assert "immersiveTravelBubbleEnabled = config.isImmersiveTravelInstalled()" in read(MOD, "config.lua")
    assert "immersiveTravelBubble" in read(ROOT, "docs", "MORE_INFO.md")


def test_luajit_loadfile_and_lf():
    path = os.path.join(MOD, "patches", "immersiveTravelBubble.lua")
    with open(path, "rb") as f:
        data = f.read()
    assert not data.startswith(b"\xef\xbb\xbf") and b"\r\n" not in data
    out = subprocess.run([LUAJIT, "-e", "assert(loadfile([[%s]]))" % path.replace("\\", "/")],
                         capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stdout + out.stderr
