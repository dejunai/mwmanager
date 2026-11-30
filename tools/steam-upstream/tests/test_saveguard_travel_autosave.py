"""mwsaveguard: a save blocked because Immersive Travel is in progress is logged
with a travel note and is not retried. Autosaves get no notice; a player save
also gets no recovery modal (Immersive Travel already shows its own)."""
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
MODS = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite")
pytestmark = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")

STUBS = r"""
local function stub()
  return setmetatable({}, { __index = function() return stub() end, __call = function() return nil end })
end
logged, ownlog, boxes, handlers, frames, menuSave = {}, {}, {}, {}, {}, nil
mwse = setmetatable({
  log = function(fmt, ...) logged[#logged + 1] = string.format(fmt, ...) end,
  loadConfig = function(_, d)
    local c = {}
    if type(d) == "table" then for k, v in pairs(d) do c[k] = v end end
    c.enabled = true
    c.retrySwallowedSaves = true
    c.settleWindow = 0
    return c
  end,
  saveConfig = function() end,
}, { __index = function() return stub() end })
event = setmetatable({
  register = function(name, fn, options)
    local n = tostring(name)
    handlers[n] = handlers[n] or {}
    handlers[n][#handlers[n] + 1] = { fn = fn, priority = type(options) == "table" and options.priority or 0 }
  end,
}, { __index = function() return stub() end })
function fireSave(e)
  local list = handlers["save"] or {}
  table.sort(list, function(a, b) return (a.priority or 0) > (b.priority or 0) end)
  for _, h in ipairs(list) do
    local result = h.fn(e)
    if result == false then return false end
  end
end
function flushFrames()
  local list = frames
  frames = {}
  for _, fn in ipairs(list) do fn() end
end
tes3 = setmetatable({
  onMainMenu = function() return false end,
  player = { cell = { displayName = "Test Cell" } },
  messageBox = function(msg) boxes[#boxes + 1] = type(msg) == "table" and msg.message or msg end,
  dataHandler = { backgroundThreadRunning = false, nonDynamicData = { isSavingOrLoading = false } },
}, { __index = function() return stub() end })
tes3ui = setmetatable({
  menuMode = function() return false end,
  findMenu = function(id) return id == "MenuSave" and menuSave or nil end,
  registerID = function(id) return id end,
}, { __index = function() return stub() end })
timer = setmetatable({
  real = "real",
  delayOneFrame = function(fn) frames[#frames + 1] = fn; return true end,
  start = function() return { cancel = function() end } end,
}, { __index = function() return stub() end })
lfs = { mkdir = function(p) os.execute('mkdir "' .. p .. '" 2>nul') end, fileexists = function() return false end }
io_open = io.open
io.open = function(path, mode)
  if type(path) == "string" and path:find("mwsaveguard.log", 1, true) then
    local inner = io_open(path, mode)
    if not inner then return nil end
    return setmetatable({
      write = function(self, ...)
        ownlog[#ownlog + 1] = table.concat({...})
        return inner:write(...)
      end,
      flush = function(self) return inner:flush() end,
      close = function(self) return inner:close() end,
    }, { __index = inner })
  end
  return io_open(path, mode)
end
"""


def run(tmp_path, body):
    script = (
        STUBS
        + "\npackage.path = [[" + MODS + "\\?.lua;" + MODS + "\\?\\init.lua;]] .. package.path\n"
        + 'dofile([[' + os.path.join(MODS, "mwsaveguard", "main.lua") + ']])\n'
        + "local travel = require('mwsaveguard.immersive_travel')\n"
        + body
        + "\nfor _, l in ipairs(logged) do print('MWSE.log: ' .. l) end\n"
        + "for _, l in ipairs(ownlog) do print('OWN: ' .. l) end\n"
        + "for _, l in ipairs(boxes) do print('BOX: ' .. tostring(l)) end\n"
        + "print('ok')\n"
    )
    out = subprocess.run([LUAJIT, "-"], input=script, capture_output=True, text=True, timeout=60, cwd=tmp_path)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stderr + out.stdout
    return out.stdout


def test_autosave_during_travel_is_logged_and_not_retried(tmp_path):
    stdout = run(tmp_path, r"""
travel.travelingOverride = true
event.register("save", function()
  return false
end, { priority = 0 })
boxes = {}
fireSave({ filename = "autosave", name = "Autosave" })
flushFrames()
""")
    assert "Save swallowed by another mod" in stdout or "was swallowed by another mod" in stdout
    assert "Immersive Travel was in progress" in stdout
    assert "autosave during travel" in stdout
    assert "the save did not go through" not in stdout
    assert "another mod is holding saves back" not in stdout
    assert "BOX:" not in stdout


def test_player_save_during_travel_has_no_recovery_modal(tmp_path):
    stdout = run(tmp_path, r"""
travel.travelingOverride = true
event.register("save", function()
  tes3.messageBox("You cannot save the game while travelling")
  return false
end, { priority = 0 })
boxes = {}
fireSave({ filename = "quiksave", name = "Quicksave" })
flushFrames()
""")
    assert "Immersive Travel was in progress" in stdout
    assert "player save during travel" in stdout
    # Immersive Travel's own modal is allowed; mwsaveguard's recovery texts are not
    assert "the save did not go through" not in stdout
    assert "another mod is holding saves back" not in stdout
    assert "You cannot save the game while travelling" in stdout


def test_swallowed_autosave_without_travel_still_retries_silently_at_start(tmp_path):
    # existing behaviour: an autosave starts a retry without the first notice
    stdout = run(tmp_path, r"""
travel.travelingOverride = false
event.register("save", function() return false end, { priority = 0 })
boxes = {}
fireSave({ filename = "autosave", name = "Autosave" })
flushFrames()
""")
    assert "Immersive Travel was in progress" not in stdout
    assert "Save swallowed by another mod" in stdout or "was swallowed by another mod" in stdout
    assert "another mod is holding saves back" not in stdout
