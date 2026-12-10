"""mwpluginpatches: Robe-n-Hood's handlers skip every NPC whose script's `companion` is 1 (Jiub lost a hood).

The mod is faked with a small stand-in written for the test; nothing of theirs is copied.
"""
import os
import subprocess

import pytest


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
MOD = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite", "mwpluginpatches").replace("\\", "/")
SUITE = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite").replace("\\", "/")
pytestmark = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")

# like the real mod: one per-NPC update, run from mobileActivated and for every NPC on a weather change,
# registered when the game is initialized
FAKE = r"""local function updateNPC(npc) touched[#touched + 1] = npc.id end
local function onWeather(e)
    for _, cell in pairs(tes3.getActiveCells()) do
        for npc in cell:iterateReferences(tes3.objectType.npc) do updateNPC(npc) end
    end
end
event.register("initialized", function()
    event.register("weatherTransitionFinished", onWeather)
    event.register("weatherChangedImmediate", onWeather)
    event.register("mobileActivated", function(e) updateNPC(e.reference) end, { priority = -10 })
end)
"""


@pytest.fixture()
def mods(tmp_path):
    p = tmp_path / "mods" / "RobenHood" / "main.lua"
    p.parent.mkdir(parents=True)
    p.write_text(FAKE, encoding="utf-8")
    return str(tmp_path / "mods").replace("\\", "/")


BOOT = r"""
package.path = [[SUITE/?.lua;]] .. package.path
touched = {}
local handlers = {}
event = {
  register = function(name, fn) handlers[name] = handlers[name] or {} table.insert(handlers[name], fn) end,
  unregister = function() end, isRegistered = function() return false end,
}
function trigger(name, e) for _, f in ipairs(handlers[name] or {}) do f(e) end end
mwse = { log = function() end }
lfs = { fileexists = function() return true end }
local function npc(id, companion, script)
  local ref = { id = id, baseObject = { objectType = 1, script = script ~= false and { id = "s" } or nil } }
  if companion ~= nil then
    ref.attachments = { variables = { script = ref.baseObject.script, scriptVariables = {} } }
    ref.context = { companion = companion }
  end
  return ref
end
jiub, guard, plain, wait = npc("jiub", 1), npc("guard", 0), npc("plain", nil, false), npc("fresh", nil)
local cell = { iterateReferences = function()
  local list, i = { jiub, guard, plain, wait }, 0
  return function() i = i + 1 return list[i] end
end }
tes3 = { event = setmetatable({}, { __index = function(_, k) return k end }), objectType = { npc = 1 },
  getActiveCells = function() return { cell } end }
local config = setmetatable({ enabled = true, robenHoodCompanionsEnabled = FLAG },
  { __index = function(_, k) if k:match("^is") then return function() return false end end end })
table.insert(package.loaders, 2, function(name)
  if name == "mwpluginpatches.config" then return function() return config end end
  if name == "mwpluginpatches.intercept" then return assert(loadfile("MOD/intercept.lua")) end
  if name == "mwpluginpatches.patches.robenHoodCompanions" then
    return assert(loadfile("MOD/patches/robenHoodCompanions.lua")) end
  if name:match("^mwpluginpatches%.patches%.") then return function() return { init = function() end } end end
end)
assert(loadfile("MOD/main.lua"))()
assert(loadfile("MODS/RobenHood/main.lua"))()
trigger("initialized", {})
function seen() return table.concat(touched, ",") end
"""


def run(script, mods, flag=True):
    script = (BOOT + script).replace("MODS", mods).replace("SUITE", SUITE).replace("MOD", MOD) \
        .replace("FLAG", str(flag).lower())
    out = subprocess.run([LUAJIT, "-"], input=script, capture_output=True, text=True, cwd=ROOT)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr


def test_a_companion_is_skipped_and_everyone_else_handled(mods):
    run(r"""
trigger("mobileActivated", { reference = jiub })
assert(seen() == "", "a companion is not touched when loaded")
trigger("mobileActivated", { reference = guard })
assert(seen() == "guard")
touched = {}
trigger("weatherTransitionFinished", { to = {} })
assert(seen() == "guard,plain,fresh", seen())
touched = {}
trigger("weatherChangedImmediate", { to = {} })
assert(seen() == "guard,plain,fresh", seen())
print("ok")
""", mods)


def test_off_leaves_the_handlers_alone(mods):
    run(r"""
trigger("mobileActivated", { reference = jiub })
trigger("weatherTransitionFinished", { to = {} })
assert(seen() == "jiub,jiub,guard,plain,fresh", seen())
print("ok")
""", mods, flag=False)
