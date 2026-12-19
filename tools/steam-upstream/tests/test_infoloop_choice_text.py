"""mwinfoloop: the Settings text for the Choice-loop switch names the real limit (choiceLoopLimit), never a stale number."""
import os
import subprocess

import pytest


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
MODS = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite").replace("\\", "/")
pytestmark = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")

SCRIPT = r'''
package.path = MODS .. "/?.lua;" .. package.path
package.loaded["suitelog"] = { info = function() end }
local handlers, descriptions, limit = {}, {}, nil
event = { register = function(name, fn) handlers[name] = fn end }
mwse = {
  loadConfig = function(_, d) if limit then d.choiceLoopLimit = limit end return d end,
  saveConfig = function() end,
  log = function() end,
  mcm = { createTemplate = function()
    local page = {}
    function page:createOnOffButton(d) descriptions[d.configKey] = d.description end
    function page:createButton() end
    local template = { saveOnClose = function() end, register = function() end }
    function template:createSideBarPage() return page end
    return template
  end },
}
lfs = { mkdir = function() end }
timer = { real = 1, start = function() return { cancel = function() end } end, frame = { delayOneFrame = function() end } }
tes3ui = { registerID = function(id) return id end, findMenu = function() end }
tes3 = { event = setmetatable({}, { __index = function(_, k) return k end }), dataHandler = { nonDynamicData = { dialogues = {} } } }
local M = require("mwinfoloop.main")
assert(M.config.choiceLoopLimit == 3 and M.config.breakChoiceLoops == false, "defaults: limit 3, switch off")
handlers.modConfigReady()
local text = descriptions.breakChoiceLoops
assert(text:find("3 times in a row", 1, true) and not text:find("8", 1, true), text)
package.loaded["mwinfoloop.main"] = nil
limit = 5
descriptions = {}
require("mwinfoloop.main")
handlers.modConfigReady()
assert(descriptions.breakChoiceLoops:find("5 times in a row", 1, true), descriptions.breakChoiceLoops)
print("OK")
'''


def test_choice_loop_text_is_built_from_the_limit(tmp_path):
    program = tmp_path / "text.lua"
    program.write_text(f"MODS = [[{MODS}]]\n" + SCRIPT, encoding="utf-8")
    result = subprocess.run([LUAJIT, str(program)], cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert result.returncode == 0 and result.stdout.strip().endswith("OK"), result.stdout + result.stderr
