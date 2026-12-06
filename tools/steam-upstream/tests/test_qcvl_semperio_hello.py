"""mwpluginpatches QCVL Semperio's Hello: in the census office, while QCVL_PlayerSexVar is 0, Semperio Elayne says his
Hello once the player is in his greeting range; if the global is still 0 two seconds later the Hello's result is done
here (global set, dialogue opened). Never in a menu, never once the global is set."""
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
MOD = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite", "mwpluginpatches").replace("\\", "/")
pytestmark = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")

BOOT = r"""
calls, handlers, timers, clock = {}, {}, {}, 0
local function rec(s) calls[#calls + 1] = s end
os.clock = function() return clock end
package.loaded["suitelog"] = { info = function() end }
package.loaded["mwpluginpatches.config"] = { enabled = true, qcvlSemperioHelloEnabled = true }
event = { register = function(n, f) handlers[n] = f end, unregister = function(n) handlers[n] = nil end }
timer = { simulate = 1, start = function(p)
  local t = { p = p, live = true } function t:cancel() self.live = false end timers[#timers + 1] = t return t end }
local function vec(x) return { x = x, distance = function(a, b) return math.abs(a.x - b.x) end } end
global = { value = 0 }
menu, female = false, true
npc = { position = vec(0), mobile = { hello = 100 } }
tes3 = {
  event = setmetatable({}, { __index = function(_, k) return k end }),
  gmst = { iGreetDistanceMultiplier = 1 }, voiceover = { hello = 5 },
  findGMST = function() return { value = 6 } end,
  findGlobal = function(id) if id == "QCVL_PlayerSexVar" then return global end end,
  menuMode = function() return menu end,
  getReference = function(id) if id == "semperio_elayne_u" then return npc end end,
  getPlayerCell = function() return cell end,
  playVoiceover = function(p) rec("hello:" .. p.voiceover) end,
  showDialogueMenu = function(p) rec("dialogue") end,
}
tes3.player = { position = vec(1000), object = { female = true } }
cell = { id = "Seyda Neen, Census and Excise Office" }
local patch = assert(loadfile([[@@MOD@@/patches/qcvlSemperioHello.lua]]))()
assert(patch.init())
function live() local n = 0 for _, t in ipairs(timers) do if t.live then n = n + 1 end end return n end
function tick() for _, t in ipairs(timers) do if t.live then t.p.callback() end end end
function seq() return table.concat(calls, ",") end
"""


def run(script):
    out = subprocess.run([LUAJIT, "-"], input=BOOT.replace("@@MOD@@", MOD) + script, capture_output=True, text=True,
                         cwd=ROOT)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr


def test_hello_once_in_range_and_never_in_a_menu():
    run(r"""
handlers.cellChanged()
assert(live() == 1)
tick() assert(seq() == "", seq())                 -- 1000 units away, range is 600
tes3.player.position.x = 500
menu = true tick() assert(seq() == "")
menu = false tick() tick()
assert(seq() == "hello:5", seq())                 -- once
global.value = 2 tick()                           -- the Hello's result ran: timer stops
assert(live() == 0 and seq() == "hello:5")
print("ok")
""")


def test_hello_without_its_result_falls_back_after_two_seconds():
    run(r"""
handlers.cellChanged()
tes3.player.position.x = 100
tick() clock = 1.9 tick()
assert(seq() == "hello:5", seq())
clock = 2 tick()
assert(seq() == "hello:5,dialogue" and global.value == 2 and live() == 0, seq())
print("ok")
""")


def test_nothing_outside_the_office_or_once_the_global_is_set():
    run(r"""
cell = { id = "Seyda Neen" }
handlers.cellChanged()
assert(live() == 0)
cell = { id = "Seyda Neen, Census and Excise Office" }
global.value = 1
handlers.loaded()
assert(live() == 0)
global.value = 0
handlers.loaded()                                 -- another save, still unheard
assert(live() == 1)
handlers.cellChanged()                            -- re-check replaces the old timer
assert(live() == 1)
print("ok")
""")
