"""Animated Dialogue guard (patches/animatedDialogueGuard.lua): while MenuDialog is open, a render handler that runs
before Animated Dialogue's drops cached particle controllers whose target left the scene (the Samarys Tomb Guard's torch
flame, put away when his greeting starts a fight), particle entries whose reference is no longer live, and flicker lights
with no parent. It registers only while the dialogue menu is open and does nothing if Animated Dialogue's tables are
missing."""
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
SUITE = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite").replace("\\", "/")
pytestmark = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")

BOOT = r"""
package.path = SUITE .. "/?.lua;" .. package.path
logs = {}
package.preload["suitelog"] = function() return { info = function(fmt, ...) logs[#logs + 1] = string.format(fmt, ...) end } end
cfg = { animatedDialogueGuardEnabled = true, isAnimatedDialogueActive = function() return true end }
package.preload["mwpluginpatches.config"] = function() return cfg end
handlers = {}
event = {
  register = function(name, fn, opts) handlers[name] = handlers[name] or {} handlers[name][fn] = opts or {} end,
  unregister = function(name, fn) if handlers[name] then handlers[name][fn] = nil end end,
}
function count(name) local n = 0 for _ in pairs(handlers[name] or {}) do n = n + 1 end return n end
function fire(name, e) for fn in pairs(handlers[name] or {}) do fn(e) end end
tes3 = { event = setmetatable({}, { __index = function(_, k) return k end }), uiEvent = { destroy = "destroy" } }
function menu()
  local m = { after = {} }
  function m:registerAfter(ev, fn) self.after[ev] = fn end
  return m
end
function node(parent, name) return { parent = parent, name = name } end
function ref(id) local r = { id = id, sceneNode = node({}, id) } return r end
-- a dead tes3reference: any read raises, as sol does for a freed one
function dead() return setmetatable({}, { __index = function() error("invalid reference") end }) end
guard = ref("KJS_tomb_guard00000000")
sconce = ref("light_sconce00_128")
flame = node(guard.sceneNode, "SuperSpray")
fire2 = node(sconce.sceneNode, "Flame")
particles = { entries = {
  { reference = guard, sceneNode = guard.sceneNode, controllers = { { target = flame } } },
  { reference = sconce, sceneNode = sconce.sceneNode, controllers = { { target = fire2 } } },
} }
storms = { stormControllers = { { target = node({}, "Storm") } } }
torchLight = { parent = guard.sceneNode }
flicker = { lights = { { reference = guard, light = torchLight }, { reference = sconce, light = { parent = {} } } } }
-- MWSE's require stores modules under the lowercased name (core\initialize.lua convertModuleName)
package.loaded["tauer.animated-dialogue.services.particles.particlecontroller"] = particles
package.loaded["tauer.animated-dialogue.services.weather.weatherstormcontroller"] = storms
package.loaded["tauer.animated-dialogue.services.lights.lightflickercontroller"] = flicker
removed = 0
fill = { light = { name = "AnimatedDialogue:FillLight" }, parentNode = guard.sceneNode }
function fill.removeLight() removed = removed + 1 fill.light = nil fill.parentNode = nil end
package.loaded["tauer.animated-dialogue.services.lights.lightfillcontroller"] = fill
function hasLog(s) for _, l in ipairs(logs) do if l:find(s, 1, true) then return l end end return nil end
patch = assert(loadfile(SUITE .. "/mwpluginpatches/patches/animatedDialogueGuard.lua"))()
"""


def run(script):
    src = "local SUITE = [[" + SUITE + "]]\n" + BOOT + script
    out = subprocess.run([LUAJIT, "-"], input=src, capture_output=True, text=True, cwd=ROOT)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr


def test_a_torch_flame_taken_out_of_the_scene_is_dropped_before_the_update():
    run(r"""
assert(patch.init())
assert(count("render") == 0, "nothing per frame before the dialogue menu opens")
local m = menu()
fire("uiActivated", { newlyCreated = true, element = m })
assert(count("render") == 1 and handlers.render[patch.onRender].priority > 0, "before Animated Dialogue's render (0)")
fire("render")
assert(#particles.entries == 2 and #flicker.lights == 2, "all in the scene: nothing dropped")
-- the greeting starts a fight: the engine takes the torch flame and its light out of the scene
flame.parent = nil
torchLight.parent = nil
fire("render")
assert(#particles.entries == 1 and particles.entries[1].reference == sconce, "the orphaned flame's entry is gone")
assert(#flicker.lights == 1 and flicker.lights[1].reference == sconce, "the torch light is gone")
assert(#storms.stormControllers == 1, "the storm is in the scene: kept")
assert(patch.dropped == 2 and #logs >= 3, "one line per drop")
m.after.destroy()
assert(count("render") == 0, "unregistered when the menu closes")
print("ok")
""")


def test_dead_references_and_detached_storms_are_dropped_and_a_changed_scene_node_is_left_to_animated_dialogue():
    run(r"""
assert(patch.init())
particles.entries[1].reference = dead()
storms.stormControllers[1].target.parent = nil
local newNode = node({}, "rebuilt")
sconce.sceneNode = newNode                 -- Animated Dialogue resolves again from the live node itself
fire2.parent = nil
flicker.lights[2].reference = dead()
fire("tauer.animatedDialogue.dialogueStarted")
assert(#particles.entries == 1 and particles.entries[1].reference == sconce, "the dead ref's entry is gone")
assert(#particles.entries[1].controllers == 1, "a changed scene node is not second-guessed")
assert(#storms.stormControllers == 0, "a detached storm controller is gone")
assert(#flicker.lights == 1 and flicker.lights[1].reference == guard, "the dead ref's light is gone")
print("ok")
""")


def test_missing_tables_log_once_and_the_guard_does_nothing():
    run(r"""
particles.entries = "not a table"
assert(patch.init())
fire("uiActivated", { newlyCreated = true, element = menu() })
fire("render")
fire("render")
local n = 0
for _, l in ipairs(logs) do if l:find("were not found", 1, true) then n = n + 1 end end
assert(n == 1, "one line, not one per frame: " .. n)
assert(hasLog("(particleController.entries is not a table)"), "the line names what is missing")
assert(count("render") == 0, "the render handler is gone")
fire("uiActivated", { newlyCreated = true, element = menu() })
assert(count("render") == 0, "and is not registered again")
print("ok")
""")


def test_off_or_without_animated_dialogue_nothing_is_registered():
    run(r"""
cfg.animatedDialogueGuardEnabled = false
assert(not patch.init())
assert(count("uiActivated") == 0 and count("render") == 0)
cfg.animatedDialogueGuardEnabled = true
cfg.isAnimatedDialogueActive = function() return false end
assert(not patch.init())
assert(count("uiActivated") == 0)
print("ok")
""")


def test_drop_lines_are_capped():
    run(r"""
patch.LOG_CAP = 3
assert(patch.init())
fire("uiActivated", { newlyCreated = true, element = menu() })
for i = 1, 10 do
  particles.entries = { { reference = guard, sceneNode = guard.sceneNode, controllers = { { target = node(nil, "x" .. i) } } } }
  fire("render")
end
assert(patch.dropped == 10 and #logs == 1 + 3, "three drop lines after the start line: " .. #logs)
print("ok")
""")


def test_modules_under_the_lowercased_require_key_are_found_and_the_guard_keeps_running():
    """In game the guard fail-safed on its first frame: it looked up the exact-case module name, but MWSE's
    require stores every module lowercased, so none of the three was found."""
    run(r"""
assert(patch.init())
fire("uiActivated", { newlyCreated = true, element = menu() })
fire("render")
assert(not hasLog("were not found"), "found under the lowercased key")
assert(count("render") == 1, "still guarding")
flame.parent = nil
fire("render")
assert(#particles.entries == 1 and patch.dropped == 1)
print("ok")
""")


def test_nothing_under_either_key_is_reported_as_missing_modules():
    run(r"""
for k in pairs(package.loaded) do if k:find("tauer.animated-dialogue", 1, true) then package.loaded[k] = nil end end
assert(patch.init())
fire("uiActivated", { newlyCreated = true, element = menu() })
fire("render")
assert(hasLog("(none of its particle, storm or flicker modules is in package.loaded)"))
assert(count("render") == 0)
print("ok")
""")


def test_an_error_on_one_entry_skips_only_that_entry():
    run(r"""
assert(patch.init())
fire("uiActivated", { newlyCreated = true, element = menu() })
-- an entry that raises while it is checked (its node name is not a string, so the drop line can't be built)
flame.name = {}
flame.parent = nil
torchLight.parent = nil
fire("render")
fire("render")
assert(count("render") == 1, "not a missing table: still guarding")
assert(#flicker.lights == 1 and flicker.lights[1].reference == sconce, "the other lists were still checked")
local n = 0
for _, l in ipairs(logs) do if l:find("skipped a", 1, true) then n = n + 1 end end
assert(n == 1, "one skip line: " .. n)
assert(not hasLog("were not found"))
print("ok")
""")


def test_on_load_the_fill_light_is_taken_off_and_the_caches_are_emptied():
    run(r"""
assert(patch.init())
assert(handlers.load[patch.onLoad].priority == 1000, "before the old cell is unloaded")
fire("uiActivated", { newlyCreated = true, element = menu() })
assert(count("render") == 1)
fire("load")
assert(removed == 1, "Animated Dialogue's own removeLight took the fill light off")
assert(#particles.entries == 0 and #flicker.lights == 0 and #storms.stormControllers == 0, "caches emptied")
assert(count("render") == 0, "our render handler is gone")
local l = hasLog("on load: fill light attached (AnimatedDialogue:FillLight on KJS_tomb_guard00000000), taken off through its controller; flicker lights 2, particle entries 2, storm controllers 1 emptied.")
assert(l, table.concat(logs, "\n"))
fire("load")
assert(removed == 1, "nothing to take off the second time")
assert(hasLog("on load: fill light not attached (nil on nil), nothing to take off; flicker lights 0, particle entries 0, storm controllers 0 emptied."))
fire("loaded")
-- after the load the guard still works for the next dialogue
particles.entries = { { reference = guard, sceneNode = guard.sceneNode, controllers = { { target = node(nil, "y") } } } }
fire("uiActivated", { newlyCreated = true, element = menu() })
fire("render")
assert(#particles.entries == 0 and count("render") == 1)
print("ok")
""")


def test_on_load_a_failing_teardown_is_logged_and_the_caches_are_still_emptied():
    run(r"""
function fill.removeLight() error("detach failed") end
assert(patch.init())
fire("load")
assert(hasLog("could not be taken off:"), table.concat(logs, "\n"))
assert(#particles.entries == 0 and #flicker.lights == 0)
print("ok")
""")
