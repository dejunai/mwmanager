"""mwpluginpatches: NPC Birthsigns' activate handler is skipped for a target whose script has no instance yet.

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

# reads ref.context like the real mod; the fake context errors where the engine would crash
FAKE = r"""local function activate(e)
    if e.target.object.script then reads[#reads + 1] = e.target.context.companion end
end
event.register("activate", activate)
"""
OTHER = r"""event.register("activate", function(e) other = (other or 0) + 1 end)
"""


@pytest.fixture()
def mods(tmp_path):
    root = tmp_path / "mods"
    for rel, text in (("abot/npc birthsigns/main.lua", FAKE), ("someOtherMod/main.lua", OTHER)):
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return str(root).replace("\\", "/")


BOOT = r"""
package.path = [[SUITE/?.lua;]] .. package.path
reads = {}
local handlers = {}
event = {
  register = function(name, fn) handlers[name] = handlers[name] or {} table.insert(handlers[name], fn) end,
  unregister = function() end, isRegistered = function() return false end,
}
local function trigger(name, e) for _, f in ipairs(handlers[name] or {}) do f(e) end end
mwse = { log = function() end }
tes3 = { event = setmetatable({}, { __index = function(_, k) return k end }) }
local config = setmetatable({ enabled = true, npcBirthsignsContextGuardEnabled = FLAG,
  isNpcBirthsignsInstalled = function() return true end },
  { __index = function(_, k) if k:match("^is") then return function() return false end end end })
table.insert(package.loaders, 2, function(name)
  if name == "mwpluginpatches.config" then return function() return config end end
  if name == "mwpluginpatches.intercept" then return assert(loadfile("MOD/intercept.lua")) end
  if name == "mwpluginpatches.patches.npcBirthsignsContextGuard" then
    return assert(loadfile("MOD/patches/npcBirthsignsContextGuard.lua")) end
  if name:match("^mwpluginpatches%.patches%.") then return function() return { init = function() end } end end
end)
assert(loadfile("MOD/main.lua"))()
assert(loadfile("MODS/abot/npc birthsigns/main.lua"))()
assert(loadfile("MODS/someOtherMod/main.lua"))()
local crash = setmetatable({}, { __index = function() error("engine crash: no script instance") end })
local function npc(attached)
  local ref = { object = { script = { id = "s" } } }
  if attached then
    ref.attachments = { variables = { script = ref.object.script, scriptVariables = {} } }
    ref.context = { companion = 1 }
  else
    ref.context = crash
  end
  return ref
end
"""


def run(script, mods, flag=True):
    script = (BOOT + script).replace("MODS", mods).replace("SUITE", SUITE).replace("MOD", MOD) \
        .replace("FLAG", str(flag).lower())
    out = subprocess.run([LUAJIT, "-"], input=script, capture_output=True, text=True, cwd=ROOT)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr


def test_skipped_only_for_a_script_without_an_instance(mods):
    run(r"""
trigger("activate", { target = npc(false) })
assert(#reads == 0, "no context read on a script with no instance")
trigger("activate", { target = npc(true) })
assert(#reads == 1 and reads[1] == 1, "an attached script is read as before")
trigger("activate", { target = { object = {} } })
assert(#reads == 1)
assert(other == 3, "another mod's activate handler always runs")
print("ok")
""", mods)


def test_off_leaves_the_handler_alone(mods):
    run(r"""
assert(not pcall(trigger, "activate", { target = npc(false) }), "without the guard the read reaches the engine")
print("ok")
""", mods, flag=False)
