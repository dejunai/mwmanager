"""mwconsole snippet keys: a saved user snippet can carry a key. It runs on an exact match in a loaded game, never in
a menu, and keyDown is registered only while a loaded snippet has a key."""
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
MOD = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite", "mwconsole").replace("\\", "/")
pytestmark = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")

BOOT = r"""
ran, handlers, menu, loadedGame = {}, {}, false, true
config = { enabled = true, userScripts = { on = true, allowOverride = false } }
local saved = { version = 1, commands = {
  hello = { code = "x()", on = true, key = { keyCode = 35, isShiftDown = false, isAltDown = true, isControlDown = false } },
  plain = { code = "y()", on = true },
} }
local function stub(t) return setmetatable(t or {}, { __index = function() return function() end end }) end
package.loaded["mwconsole.config"] = config
package.loaded["mwconsole.log"] = stub()
package.loaded["mwconsole.guard"] = stub({ isGameLoaded = function() return loadedGame end,
  run = function(_, fn, ...) return fn(...) end })
package.loaded["mwconsole.registry"] = stub({ RESERVED = {}, register = function() return true, {} end,
  dispatch = function(name) ran[#ran + 1] = name return true end })
package.loaded["mwconsole.complete.mwscript_sigs"] = stub({ isVanilla = function() return false end })
package.loaded["mwconsole.user.runner"] = stub()
local store = { data = saved }
function store.load() store.data = saved return true end
function store.get(n) return store.data.commands[n] end
function store.put(n, e) store.data.commands[n] = e end
function store.save() return true end
package.loaded["mwconsole.user.store"] = store
event = { register = function(n, f) handlers[n] = f end, unregister = function(n) handlers[n] = nil end }
tes3 = { menuMode = function() return menu end, messageBox = function() end,
  isKeyEqual = function(p) local a, x = p.actual, p.expected
    return a.keyCode == x.keyCode and (a.isAltDown or false) == x.isAltDown and (a.isShiftDown or false) == x.isShiftDown
       and (a.isControlDown or false) == x.isControlDown end }
user = assert(loadfile([[@@MOD@@/user/commands.lua]]))()
function press(alt) if handlers.keyDown then handlers.keyDown({ keyCode = 35, isAltDown = alt }) end end
function seq() return table.concat(ran, ",") end
"""


def run(script):
    out = subprocess.run([LUAJIT, "-"], input=BOOT.replace("@@MOD@@", MOD) + script, capture_output=True, text=True,
                         cwd=ROOT)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr


def test_a_keyed_snippet_runs_on_its_exact_key_only_in_the_world():
    run(r"""
user.loadAll()
assert(user.keysRegistered() and handlers.keyDown)
press(true)                 -- Alt+H
press(false)                -- H without Alt: not this key
menu = true press(true)     -- in a menu (console open, typing): never
menu, loadedGame = false, false press(true)
assert(seq() == "hello", seq())
print("ok")
""")


def test_keydown_is_registered_only_while_a_loaded_snippet_has_a_key():
    run(r"""
user.loadAll()
assert(user.setKey("hello", {}))              -- cleared
assert(not user.keysRegistered() and not handlers.keyDown and user.isLoaded("hello"))
assert(user.setKey("plain", { keyCode = 36, isAltDown = true }))
assert(user.keysRegistered() and handlers.keyDown)
assert(package.loaded["mwconsole.user.store"].get("plain").key.isShiftDown == false)   -- stored with every field
config.userScripts.on = false
user.loadAll()                                -- scripts off: nothing loaded, no key handler
assert(not user.keysRegistered() and not handlers.keyDown)
print("ok")
""")
