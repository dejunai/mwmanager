"""mwpluginpatches command hand-off: the engine sends a commanded actor back to the exact spot the command found it
(when the command ends, or later when a script's follow package goes). An actor a script took over meanwhile (a
quest's AiFollowCell / AiWander) is put back where it stood and left standing; a command no script touched ends as
in vanilla."""
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
MOD = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite", "mwpluginpatches").replace("\\", "/")
pytestmark = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")

SCRIPT = r"""
package.loaded["suitelog"] = { info = function() end }
package.loaded["mwpluginpatches.config"] = { enabled = true, commandHandOffEnabled = true }
local function vec(x) return { x = x, copy = function(s) return vec(s.x) end,
  distance = function(a, b) return math.abs(a.x - b.x) end } end
local frames = {}
timer = { simulate = 1, start = function() return { cancel = function() end } end,
  delayOneFrame = function(f) frames[#frames + 1] = f end }
local stood = 0
tes3 = { effect = { commandHumanoid = 119, commandCreature = 118 }, aiPackage = { wander = 0, follow = 3 },
  positionCell = function(p) p.reference.cell = p.cell p.reference.position = p.position end,
  setAIWander = function() stood = stood + 1 end }
local patch = assert(loadfile([[@@MOD@@/patches/commandHandOff.lua]]))()
local home, tomb = { id = "home" }, { id = "tomb" }
local player = { mobile = {} }
local commandFollow = { type = 3, targetActor = player.mobile }
local pkg = commandFollow
local wife = { id = "lalaine", cell = home, position = vec(1), orientation = vec(0),
  mobile = { aiPlanner = { getActivePackage = function() return pkg end } } }
local function run() for _, f in ipairs(frames) do f() end frames = {} end
local function sentHome() wife.cell = home wife.position = vec(1) end

-- untouched command: vanilla end
patch.onActivated({ effectId = 119, target = wife, caster = player })
wife.cell = tomb  wife.position = vec(5)  patch.record()
patch.onDeactivated({ effectId = 119, target = wife })
sentHome()  patch.record()  run()
assert(wife.cell == home and stood == 0, "a command no script touched ends as in vanilla")

-- her own AiFollowCell takes over; the command ends; later the kidnapper's AiWander drops the follow and the
-- engine sends her back: she is kept in the tomb, and her new wander is left as it is
patch.onActivated({ effectId = 119, target = wife, caster = player })
pkg = { type = 3, targetActor = player.mobile, destinationCell = tomb }
wife.cell = tomb  wife.position = vec(5)  patch.record()
patch.onDeactivated({ effectId = 119, target = wife })
patch.record()  patch.record()
assert(wife.cell == tomb, "nothing yet")
pkg = { type = 0 }
sentHome()  patch.record()  run()
assert(wife.cell == tomb and wife.position.x == 5 and stood == 0, "kept in the tomb, still wandering")

-- moved home by a script to some other spot: left alone
sentHome()  pkg = commandFollow
patch.onActivated({ effectId = 119, target = wife, caster = player })
pkg = { type = 3, targetActor = player.mobile, destinationCell = tomb }
wife.cell = tomb  wife.position = vec(5)  patch.record()
wife.cell = home  wife.position = vec(40)  patch.record()  run()
assert(wife.cell == home and wife.position.x == 40, "not the command's return")

-- sent back with no package left: stands where she was put back
patch.onDeactivated({ effectId = 119, target = wife })
wife.cell = tomb  wife.position = vec(5)  patch.record()
pkg = nil  sentHome()  patch.record()  run()
assert(wife.cell == tomb and stood == 1, "stands in the tomb")
-- the Scroll of Lost Souls' command is padded to 480 s
local scroll = { effects = { { id = 39, duration = 120 }, { id = 119, duration = 240 }, { id = 46, duration = 120 } } }
tes3.getObject = function(id) return id == "shipyardmod kidnapspell" and scroll or nil end
patch.padScroll()
assert(scroll.effects[2].duration == 480 and scroll.effects[1].duration == 120)
print("ok")
"""


def test_command_return_undone_for_an_actor_a_script_took_over():
    out = subprocess.run([LUAJIT, "-"], input=SCRIPT.replace("@@MOD@@", MOD), capture_output=True, text=True, cwd=ROOT)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr
