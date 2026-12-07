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
-- L24: an apostrophe inside a word does not open a quote
name, args = parser.split("additem fargoth's_ring 2")
assert(#args == 2 and args[1] == "fargoth's_ring" and args[2] == "2", tostring(args[1]))
print("ok")
""")


def test_ordinary_lua_that_starts_with_a_command_word_is_not_dispatched():
    # L11: "killall = 0" and "max(a, b) + max(c, d)" are lua, not the killall and max commands
    run_lua(r"""
local ran = {}
for _, n in ipairs({ "killall", "max", "gold", "alias" }) do
  assert(registry.register({ name = n, callback = function(argv) ran[#ran + 1] = n end }, { kind = "builtin" }))
end
for _, line in ipairs({ "killall = 0", "killall=0", "killall.x = 1", "killall:go()", "killall[1] = 2",
                        "max(a, b) + max(c, d)", "max == nil", "gold .. 'x'", "gold - 5", "max(a, b" }) do
  assert(registry.dispatch(line, "lua", {}) == false, line)
end
assert(#ran == 0, table.concat(ran, ","))
for _, line in ipairs({ "killall", "killall()", "max(1, 2)", "gold -100", "gold(50);", "alias --override x" }) do
  assert(registry.dispatch(line, "lua", {}) == true, line)
end
assert(#ran == 6, #ran)
-- the call rewrite needs balanced parentheses inside
assert(parser.clean("max(a, b) + max(c, d)") == "max(a, b) + max(c, d)")
assert(parser.clean("max(1, 2)") == "max 1  2")
print("ok")
""")


def test_plain_console_follows_the_mwscript_mode_option():
    # L12: the plain console runs mwscript: lua-only user scripts stay out, and the option decides for the rest
    src = (SUITE / "mwconsole" / "main.lua").read_text(encoding="utf-8")
    assert 'registry.dispatch(text, "mwscript", {' in src
    assert "inMwscript = config.commands.inMwscript, vanillaConsole = true" in src
    run_lua(r"""
local ran = 0
assert(registry.register({ name = "showeffects", callback = function() ran = ran + 1 end }, { kind = "builtin" }))
assert(registry.register({ name = "myluaonly", callback = function() ran = ran + 1 end }, { kind = "user" }))
assert(registry.dispatch("showeffects", "mwscript", { vanillaConsole = true, inMwscript = true }) == true)
assert(registry.dispatch("showeffects", "mwscript", { vanillaConsole = true, inMwscript = false }) == false)
assert(registry.dispatch("myluaonly", "mwscript", { vanillaConsole = true, inMwscript = true }) == false)
assert(ran == 1, ran)
print("ok")
""")
