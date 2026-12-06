"""mwconsole: the plain console (no UI Expansion) leaves vanilla function names to the game, and the
"word(a, b)" rewrite keeps a comma inside quotes."""
import os
import subprocess
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
LUAJIT = Path(os.environ.get("MWMANAGER_LUAJIT", ROOT / "tools" / "luajit" / "luajit.exe"))
SUITE = ROOT / "lua tools" / "MWSE" / "mods" / "mwsuite"
pytestmark = pytest.mark.skipif(not LUAJIT.is_file(), reason="LuaJIT not available")

BOOT = r"""
package.path = arg[1] .. "/?.lua;" .. package.path
package.preload["mwconsole.log"] = function()
    return setmetatable({}, { __index = function() return function() end end })
end
package.preload["mwconsole.guard"] = function()
    return { isGameLoaded = function() return true end, reportError = function() end }
end
local registry = require("mwconsole.registry")
local parser = require("mwconsole.parser")
"""


def run_lua(script):
    r = subprocess.run([str(LUAJIT), "-", SUITE.as_posix()], input=BOOT + script, capture_output=True, text=True,
                       cwd=ROOT)
    assert r.returncode == 0 and r.stdout.strip().endswith("ok"), r.stdout + r.stderr


def test_plain_console_leaves_vanilla_names_to_the_game():
    run_lua(r"""
local ran = 0
assert(registry.register({ name = "coc", callback = function() ran = ran + 1 end }, { kind = "builtin" }))
assert(registry.register({ name = "showeffects", callback = function() ran = ran + 1 end }, { kind = "builtin" }))
assert(registry.dispatch("coc balmora", "lua", { vanillaConsole = true }) == false, "vanilla coc goes to the game")
assert(registry.dispatch("set x to 5", "lua", { vanillaConsole = true }) == false)
assert(registry.dispatch("showeffects", "lua", { vanillaConsole = true }) == true, "suite-only names still run")
assert(registry.dispatch("coc balmora", "lua", {}) == true, "the lua console keeps the suite's coc")
assert(ran == 2, ran)
print("ok")
""")


def test_comma_inside_quotes_survives_the_call_rewrite():
    run_lua(r"""
local name, args = parser.split('coc("Balmora, Guild of Mages")')
assert(name == "coc" and #args == 1 and args[1] == "Balmora, Guild of Mages", tostring(args[1]))
name, args = parser.split("additem(gold_001, 50)")
assert(#args == 2 and args[1] == "gold_001" and args[2] == "50")
print("ok")
""")
