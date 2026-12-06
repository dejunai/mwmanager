"""mwpluginpatches: Store Entrance Chimes exit ring (patches/storeEntranceChimesExit.lua).

R-Zero's Store Entrance Chimes Alternative version rings on entry and when the
chime is activated, but not when leaving. This intercept does not edit that
mod: when the player leaves a chimed cell through a nearby door, it rings one
of the same four chime sounds once, the way the chime does: the engine's
PlaySound3D on a placed object (the door they came out of) in the new cell.
Loads and teleports without a door stay quiet.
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
math.random = function() return 1 end
local logs, sounds, clock, handlers = {}, {}, 10, {}
local scriptWorks = true
event = {
  register = function(name, fn, options)
    local n = tostring(name)
    handlers[n] = handlers[n] or {}
    handlers[n][#handlers[n] + 1] = { fn = fn, priority = type(options) == "table" and options.priority or 0 }
  end,
}
function fire(name, e)
  local list = handlers[tostring(name)] or {}
  table.sort(list, function(a, b) return a.priority > b.priority end)
  for _, h in ipairs(list) do h.fn(e) end
end
mwse = { log = function(fmt, ...) logs[#logs + 1] = string.format(fmt, ...) end,
  Logger = { new = function() return { outputFile = true, info = function(_, ...) mwse.log(...) end } end },
         loadConfig = function() return nil end }
function logged(text) for _, l in ipairs(logs) do if l:find(text, 1, true) then return true end end return false end
local function vec(x, y, z)
  local v = { x = x, y = y, z = z }
  function v:distance(other)
    local dx, dy, dz = self.x - other.x, self.y - other.y, self.z - other.z
    return math.sqrt(dx * dx + dy * dy + dz * dz)
  end
  return v
end
local function cellWith(refs)
  local c = {}
  function c:iterateReferences()
    local i = 0
    return function()
      i = i + 1
      return refs[i]
    end
  end
  return c
end
local chime = { object = { id = "R0_furn_com_doorchime_03" }, position = vec(0, 0, 0) }
local shop = cellWith({ chime })
local marker = { disabled = false }
local door = { object = { objectType = "door" }, destination = { marker = marker } }
local exitDoor = { object = { objectType = "door" }, destination = { cell = shop }, sceneNode = {},
  position = vec(300, 0, 0), disabled = false }
local otherDoor = { object = { objectType = "door" }, destination = { cell = {} }, sceneNode = {},
  position = vec(10, 0, 0), disabled = false }
local farDoor = { object = { objectType = "door" }, destination = { cell = shop }, sceneNode = {},
  position = vec(5000, 0, 0), disabled = false }
local outside = cellWith({ otherDoor, farDoor, exitDoor })
local swinging = { object = { objectType = "door" } }
local player = { cell = shop, position = vec(10, 0, 0) }
tes3 = {
  event = setmetatable({}, { __index = function(_, k) return k end }),
  objectType = { activator = "activator", door = "door" },
  isModActive = function(name)
    return name == "Store Entrance Chimes - Alt Ver.ESP"
  end,
  isInitialized = function() return false end,
  findGlobal = function() return nil end, getScript = function() return nil end,
  getObject = function(id) return id == "R0_furn_com_doorchime_01" and true or nil end,
  findDialogue = function() return nil end,
  getSound = function(id) return tostring(id):find("R0_snd_doorchime_", 1, true) and true or nil end,
  getSimulationTimestamp = function() return clock end,
  playSound = function(opts) opts.via = "playSound"; sounds[#sounds + 1] = opts end,
  runLegacyScript = function(opts)
    local id = opts.command:match('^PlaySound3D "([^"]+)"$')
    assert(id, "PlaySound3D with a quoted sound id: " .. tostring(opts.command))
    if not scriptWorks then return false end
    sounds[#sounds + 1] = { sound = id, reference = opts.reference, via = "script" }
    return true
  end,
  player = player,
}
local timers = {}
timer = { real = "real", start = function(opts)
  assert(opts.type == timer.real and opts.duration == 0.75, "wait 0.75 real-time seconds")
  timers[#timers + 1] = opts.callback
end }
tes3.makeSafeObjectHandle = function(ref)
  return { valid = function() return true end, getObject = function() return ref end }
end
local function finishTimer()
  assert(#timers == 1, "one pending timer")
  table.remove(timers, 1)()
end
package.path = [[SUITE/?.lua;]] .. package.path
lfs = { fileexists = function() return false end }

package.loaded["mwpluginpatches.config"] = nil
package.loaded["mwpluginpatches.patches.storeEntranceChimesExit"] = nil
local cfg = require("mwpluginpatches.config")
cfg.enabled = true
cfg.storeEntranceChimesExitEnabled = true
assert(cfg.isStoreEntranceChimesActive() == true, "chimes should be detected")
assert(cfg.storeEntranceChimesExitEnabled == true, "default on when installed")

local patch = require("mwpluginpatches.patches.storeEntranceChimesExit")
assert(patch.init() == true, "init")
assert(logged("Store Entrance Chimes: leaving a chimed shop"), "init log")

-- 1. leave through a nearby door: one chime at the destination door
clock = 10
player.cell = shop
player.position = vec(10, 0, 0)
fire("activate", { activator = player, target = door })
clock = 10.2
fire("cellChanged", { cell = outside, previousCell = shop })
assert(#sounds == 0, "nothing plays inside cellChanged")
player.cell = outside
player.position = vec(310, 0, 0)
finishTimer()
assert(#sounds == 1, "exit through a door rings once")
assert(sounds[1].sound == "R0_snd_doorchime_01", "one of the four chime sounds")
assert(sounds[1].command == nil and sounds[1].via == "script")
assert(sounds[1].via == "script", "rung with the engine's PlaySound3D, as the chime does")
assert(sounds[1].reference == exitDoor, "on the door they came out of, the nearest one back to the shop")
assert(logged("exit ring R0_snd_doorchime_01 on door (started)"), "ring is logged")

-- 2. a later cell change without a new door activate stays quiet
fire("cellChanged", { cell = shop, previousCell = outside })
assert(#sounds == 1, "no second ring without a door")

-- 3. entering from outside does not add an exit ring
player.cell = outside
player.position = vec(0, 0, 0)
fire("activate", { activator = player, target = door })
clock = 11
fire("cellChanged", { cell = shop, previousCell = outside })
assert(#sounds == 1, "entry does not play an extra chime")

-- 4. load then cellChanged does not ring, even from a chimed cell
player.cell = shop
player.position = vec(10, 0, 0)
fire("activate", { activator = player, target = door })
fire("loaded", {})
clock = 12
fire("cellChanged", { cell = outside, previousCell = shop })
assert(#sounds == 1, "a load does not ring")

-- 5. teleport / fast travel: cell change with no door activate
player.cell = shop
clock = 13
fire("cellChanged", { cell = outside, previousCell = shop })
assert(#sounds == 1, "a teleport does not ring")

-- 6. a door too far from the chime does not arm the exit ring
player.cell = shop
player.position = vec(400, 0, 0)
clock = 14
fire("activate", { activator = player, target = door })
clock = 14.1
fire("cellChanged", { cell = outside, previousCell = shop })
assert(#sounds == 1, "a distant door does not ring")

-- 7. a swinging door with no destination does not arm it
player.position = vec(10, 0, 0)
clock = 15
fire("activate", { activator = player, target = swinging })
clock = 15.1
fire("cellChanged", { cell = outside, previousCell = shop })
assert(#sounds == 1, "a non-load door does not ring")

-- 8. a blocked activate does not arm it
clock = 16
fire("activate", { activator = player, target = door, block = true })
clock = 16.1
fire("cellChanged", { cell = outside, previousCell = shop })
assert(#sounds == 1, "a blocked door does not ring")

-- 9. no door back to the shop in the arrival cell: ring on the player
clock = 17
local noDoor = cellWith({ otherDoor, farDoor })
player.cell = shop
player.position = vec(10, 0, 0)
fire("activate", { activator = player, target = door })
clock = 17.1
fire("cellChanged", { cell = noDoor, previousCell = shop })
assert(#sounds == 1, "nothing plays inside cellChanged")
player.cell = noDoor
finishTimer()
assert(#sounds == 2, "exit still rings without a matching door")
assert(sounds[2].reference == player and sounds[2].via == "script", "rung on the player")
assert(logged("exit ring R0_snd_doorchime_01 on player (started)"), "player ring is logged")
player.cell = shop

-- 10. a delayed cell change after the window expires stays quiet
clock = 18
fire("activate", { activator = player, target = door })
clock = 21
fire("cellChanged", { cell = outside, previousCell = shop })
assert(#sounds == 2, "a stale door activate does not ring")

-- A door that is disabled, or has no 3D model, is not used; the player is.
local function scheduleExit(at)
  clock = at
  player.cell = shop
  player.position = vec(10, 0, 0)
  fire("activate", { activator = player, target = door })
  clock = at + 0.1
  fire("cellChanged", { cell = outside, previousCell = shop })
  player.cell = outside
  player.position = vec(310, 0, 0)
  assert(#timers == 1, "exactly one exit chime scheduled")
end
scheduleExit(30)
exitDoor.disabled = true
finishTimer()
assert(#sounds == 3 and sounds[3].reference == player, "a disabled door rings on the player")
exitDoor.disabled = false
scheduleExit(33)
local model = exitDoor.sceneNode
exitDoor.sceneNode = nil
finishTimer()
assert(#sounds == 4 and sounds[4].reference == player, "a door with no model rings on the player")
exitDoor.sceneNode = model

-- If the engine will not run the script, tes3.playSound on the same object is the fallback (once).
scriptWorks = false
scheduleExit(34)
finishTimer()
assert(#sounds == 5 and sounds[5].via == "playSound" and sounds[5].reference == exitDoor, "fallback plays once on the door")
scriptWorks = true

-- A second transition or loading a save invalidates a queued bell.
scheduleExit(31)
fire("cellChanged", { cell = shop, previousCell = outside })
finishTimer()
assert(#sounds == 5, "an exit chime does not follow the player to a later cell")
scheduleExit(32)
fire("loaded", {})
finishTimer()
assert(#sounds == 5, "a queued exit chime stays quiet after a save load")

-- 11. toggle off / missing plugin defaults off
package.loaded["mwpluginpatches.config"] = nil
package.loaded["mwpluginpatches.patches.storeEntranceChimesExit"] = nil
tes3.isModActive = function() return false end
tes3.getObject = function() return nil end
tes3.getSound = function() return nil end
tes3.getScript = function() return nil end
local off = require("mwpluginpatches.config")
assert(off.isStoreEntranceChimesActive() == false and off.storeEntranceChimesExitEnabled == false, "default off when missing")

print("ok")
""".replace("SUITE", SUITE)


def test_store_entrance_chimes_exit_ring(tmp_path):
    out = subprocess.run([LUAJIT, "-"], input=BOOT, capture_output=True, text=True, cwd=str(tmp_path), timeout=60)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr


def test_wired_into_main_mcm_and_metadata():
    def read(*parts):
        with open(os.path.join(*parts), encoding="utf-8") as f:
            return f.read()
    main = read(MOD, "main.lua")
    assert 'require("mwpluginpatches.patches.storeEntranceChimesExit")' in main
    assert "storeEntranceChimesExit" in main
    assert 'id = "storeEntranceChimesExitEnabled"' in read(MOD, "mcm.lua")
    assert "isStoreEntranceChimesActive" in read(MOD, "config.lua")
    meta = read(ROOT, "lua tools", "mwpluginpatches-metadata.toml")
    assert "Store Entrance Chimes rings the shop bell once when you leave" in meta
    assert "storeEntranceChimesExit" in read(ROOT, "docs", "MORE_INFO.md")


def test_files_are_utf8_lf_without_bom():
    for rel in ("patches/storeEntranceChimesExit.lua", "config.lua", "main.lua", "mcm.lua"):
        with open(os.path.join(MOD, rel), "rb") as f:
            data = f.read()
        assert not data.startswith(b"\xef\xbb\xbf") and b"\r\n" not in data, rel
        data.decode("utf-8")
    for rel in (os.path.join(ROOT, "lua tools", "mwpluginpatches-metadata.toml"),
                os.path.join(ROOT, "docs", "MORE_INFO.md")):
        with open(rel, "rb") as f:
            data = f.read()
        assert not data.startswith(b"\xef\xbb\xbf") and b"\r\n" not in data, rel


def test_luajit_loadfile_patch():
    path = os.path.join(MOD, "patches", "storeEntranceChimesExit.lua")
    out = subprocess.run([LUAJIT, "-e", "assert(loadfile([[%s]]))" % path.replace("\\", "/")],
                         capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stdout + out.stderr