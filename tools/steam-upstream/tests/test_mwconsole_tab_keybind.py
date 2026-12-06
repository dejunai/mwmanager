"""mwconsole: while the console is open and completion is on, a game action bound to Tab is not run."""
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
MOD = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite").replace("\\", "/")
pytestmark = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")

SCRIPT = r"""
package.path = "@@MOD@@/?.lua;" .. package.path
local cfg = { enabled = true, complete = { on = true } }
package.loaded["mwconsole.config"] = cfg
package.loaded["mwconsole.console_ui"] = {}
package.loaded["mwconsole.complete.engine"] = {}
package.loaded["mwconsole.complete.index"] = {}
local handlers = {}
event = { register = function(n, f) handlers[n] = f end }
local console = { visible = true }
local bindings = { [1] = { device = 0, code = 15 }, [2] = { device = 0, code = 17 } }
tes3ui = { findMenu = function(id) if id == "MenuConsole" then return console end end }
tes3 = { scanCode = { tab = 15 }, getInputBinding = function(k) return bindings[k] end }
require("mwconsole.complete.ui")
local function try(k) local e = { keybind = k, result = true } handlers.keybindTested(e) return e.result end
assert(not try(1), "Tab-bound action blocked while the console is open")
assert(try(2), "other keys untouched")
console.visible = false
assert(try(1), "console closed: Tab works as bound")
console.visible = true cfg.complete.on = false
assert(try(1), "completion off: Tab works as bound")
print("ok")
"""


def test_tab_bound_action_blocked_while_console_open():
    out = subprocess.run([LUAJIT, "-"], input=SCRIPT.replace("@@MOD@@", MOD), capture_output=True, text=True, cwd=ROOT)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr
