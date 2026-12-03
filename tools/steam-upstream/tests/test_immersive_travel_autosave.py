"""mwpluginpatches: hide Immersive Travel's mid-travel save warning for autosaves only
(patches/immersiveTravelAutosave.lua).

Immersive Travel (rfuzzo) shows "You cannot save the game while travelling" and
returns false from the save event. Sophisticated Save System queues autosaves as
file "autosave" (later remamed to sss_a_*). This intercept blocks those silently.
A menu save or a quicksave still gets the warning. Immersive Travel is not edited.
"""
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
MOD = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite", "mwpluginpatches").replace("\\", "/")
SUITE = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite").replace("\\", "/")
pytestmark = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")

BOOT = r"""
local logs, boxes, handlers, menuSave = {}, {}, {}, nil
event = {
  register = function(name, fn, options)
    local n = tostring(name)
    handlers[n] = handlers[n] or {}
    handlers[n][#handlers[n] + 1] = { fn = fn, priority = type(options) == "table" and options.priority or 0 }
  end,
}
function fire(name, e)
  local list = handlers[tostring(name)] or {}
  table.sort(list, function(a, b) return a.priority > b.priority end)
  for _, h in ipairs(list) do
    local result = h.fn(e)
    if result == false then return false end
  end
end
mwse = { log = function(fmt, ...) logs[#logs + 1] = string.format(fmt, ...) end,
  Logger = { new = function() return { outputFile = true, info = function(_, ...) mwse.log(...) end } end },
         loadConfig = function() return nil end, saveConfig = function() end }
function logged(text) for _, l in ipairs(logs) do if l:find(text, 1, true) then return true end end return false end
tes3ui = { findMenu = function(id) return id == "MenuSave" and menuSave or nil end }
tes3 = {
  event = setmetatable({}, { __index = function(_, k) return k end }),
  isModActive = function() return false end,
  isInitialized = function() return false end,
  findGlobal = function() return nil end, getScript = function() return nil end,
  getObject = function() return nil end, findDialogue = function() return nil end,
  getSound = function() return nil end,
  messageBox = function(msg) boxes[#boxes + 1] = type(msg) == "table" and msg.message or msg end,
}
package.path = [[SUITE/?.lua;]] .. package.path
lfs = { fileexists = function(p)
  return tostring(p):lower():find("immersivetravel", 1, true) ~= nil
end }

package.loaded["mwpluginpatches.config"] = nil
package.loaded["mwpluginpatches.patches.immersiveTravelAutosave"] = nil
package.loaded["mwsaveguard.immersive_travel"] = nil
local cfg = require("mwpluginpatches.config")
cfg.enabled = true
cfg.immersiveTravelAutosaveEnabled = true
assert(cfg.isImmersiveTravelInstalled() == true, "Immersive Travel should be detected")
assert(cfg.immersiveTravelAutosaveEnabled == true, "default on when installed")

local travel = require("mwsaveguard.immersive_travel")
assert(travel.isAutosaveRequest({ filename = "autosave" }) == true, "vanilla autosave")
assert(travel.isAutosaveRequest({ filename = "sss_a_1733000000" }) == true, "SSS autosave name")
assert(travel.isAutosaveRequest({ filename = "quiksave" }) == false, "quicksave is a player save")
assert(travel.isAutosaveRequest({ filename = "quicksave" }) == false, "quicksave spelling")
assert(travel.isAutosaveRequest({ filename = "sss_q_1733000000" }) == false, "SSS quicksave")
assert(travel.isAutosaveRequest({ filename = "sss_f_1733000000" }) == false, "SSS forced save")
assert(travel.isAutosaveRequest({ filename = "my trip" }) == false, "menu save name")
menuSave = { visible = true }
assert(travel.isAutosaveRequest({ filename = "autosave" }) == false, "MenuSave is a player save")
menuSave = nil

-- isTraveling closed over by a stand-in for Immersive Travel's saveCallback
local travelling = true
local function isTraveling() return travelling end
local function itSave(e)
  if isTraveling() then
    tes3.messageBox("You cannot save the game while travelling")
    return false
  end
end
travel.noteTraveling(itSave)
assert(travel.isImmersiveTraveling() == true, "cached isTraveling")

local patch = require("mwpluginpatches.patches.immersiveTravelAutosave")
assert(patch.init() == true, "init")
assert(logged("cannot-save-while-travelling message is hidden for autosaves"), "init log")
assert(patch.SAVE_PRIORITY == 100, "runs before IT at priority 0")

-- 1. autosave during travel: blocked, no box
boxes = {}
assert(fire("save", { filename = "autosave", name = "Autosave" }) == false, "autosave blocked")
assert(#boxes == 0, "no modal for an autosave")

-- 2. SSS remamed autosave: also silent
assert(fire("save", { filename = "sss_a_1733000000", name = "Autosave (date)" }) == false, "sss_a blocked")
assert(#boxes == 0, "no modal for sss_a_")

-- 3. quicksave during travel: our handler lets it through; IT would show the box
assert(fire("save", { filename = "quiksave", name = "Quicksave" }) == nil, "quicksave not pre-empted")
itSave({ filename = "quiksave" })
assert(#boxes == 1 and boxes[1] == travel.MESSAGE, "quicksave still gets the travel warning")

-- 4. menu save: same
boxes = {}
menuSave = { visible = true }
assert(fire("save", { filename = "manual", name = "Manual" }) == nil, "menu save not pre-empted")
itSave({ filename = "manual" })
assert(#boxes == 1, "menu save still gets the travel warning")
menuSave = nil

-- 5. SSS forced / alt-quicksave
boxes = {}
assert(fire("save", { filename = "sss_f_1", name = "Forced" }) == nil, "forced save not pre-empted")

-- 6. not travelling: autosave is left alone
travelling = false
assert(travel.isImmersiveTraveling() == false, "off the mount")
assert(fire("save", { filename = "autosave", name = "Autosave" }) == nil, "autosave proceeds when not travelling")

-- 7. toggle off: autosave during travel is not pre-empted (IT would show the box)
travelling = true
cfg.immersiveTravelAutosaveEnabled = false
assert(fire("save", { filename = "autosave", name = "Autosave" }) == nil, "toggle off leaves the save to IT")

-- 8. missing plugin defaults off
package.loaded["mwpluginpatches.config"] = nil
package.loaded["mwpluginpatches.patches.immersiveTravelAutosave"] = nil
package.loaded["mwsaveguard.immersive_travel"] = nil
lfs.fileexists = function() return false end
local off = require("mwpluginpatches.config")
assert(off.isImmersiveTravelInstalled() == false and off.immersiveTravelAutosaveEnabled == false, "default off when missing")

print("ok")
""".replace("SUITE", SUITE)


def test_immersive_travel_autosave_silence(tmp_path):
    out = subprocess.run([LUAJIT, "-"], input=BOOT, capture_output=True, text=True, cwd=str(tmp_path), timeout=60)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr


def test_wired_into_main_mcm_and_metadata():
    def read(*parts):
        with open(os.path.join(*parts), encoding="utf-8") as f:
            return f.read()
    main = read(MOD, "main.lua")
    assert 'require("mwpluginpatches.patches.immersiveTravelAutosave")' in main
    assert "immersiveTravelAutosave" in main
    assert 'id = "immersiveTravelAutosaveEnabled"' in read(MOD, "mcm.lua")
    assert "isImmersiveTravelInstalled" in read(MOD, "config.lua")
    meta = read(ROOT, "lua tools", "mwpluginpatches-metadata.toml")
    assert "Immersive Travel" in meta and "autosave" in meta.lower()
    info = read(ROOT, "docs", "MORE_INFO.md")
    assert "immersiveTravelAutosave" in info


def test_files_are_utf8_lf_without_bom():
    files = [
        os.path.join(MOD, "patches", "immersiveTravelAutosave.lua"),
        os.path.join(MOD, "config.lua"),
        os.path.join(MOD, "main.lua"),
        os.path.join(MOD, "mcm.lua"),
        os.path.join(SUITE, "mwsaveguard", "immersive_travel.lua"),
        os.path.join(SUITE, "mwsaveguard", "main.lua"),
        os.path.join(ROOT, "lua tools", "mwpluginpatches-metadata.toml"),
        os.path.join(ROOT, "lua tools", "mwsaveguard-metadata.toml"),
        os.path.join(ROOT, "docs", "MORE_INFO.md"),
    ]
    for path in files:
        with open(path, "rb") as f:
            data = f.read()
        assert not data.startswith(b"\xef\xbb\xbf") and b"\r\n" not in data, path
        data.decode("utf-8")


def test_luajit_loadfile_patch():
    paths = [
        os.path.join(MOD, "patches", "immersiveTravelAutosave.lua"),
        os.path.join(SUITE, "mwsaveguard", "immersive_travel.lua"),
        os.path.join(SUITE, "mwsaveguard", "main.lua"),
    ]
    for path in paths:
        out = subprocess.run([LUAJIT, "-e", "assert(loadfile([[%s]]))" % path.replace("\\", "/")],
                             capture_output=True, text=True, timeout=30)
        assert out.returncode == 0, path + "\n" + out.stdout + out.stderr
