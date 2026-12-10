"""mwpluginpatches: Let There Be Darkness in interiors Cell Fixes rebuilt (patches/ltbdRebuiltCells.lua).

LTBD sets an interior's ambient/fog/sun from a table by cell name tuned for the original layout. Balmora,
South Wall Cornerclub as South Wall_TG_Hideout.esp builds it (ambient 55,35,35, no sun) got ambient 20,20,20
and a blue sun. The interiors --fix lists in MWSE\\config\\mwpluginpatches_rebuilt.json are taken out of
LTBD's TLaD and DL tables (the module table, not its files), so LTBD scales their own colours instead.
"""
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
SUITE = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite").replace("\\", "/")
pytestmark = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")

BOOT = r"""
local logs, data = {}, nil
mwse = { log = function(fmt, ...) logs[#logs + 1] = string.format(fmt, ...) end,
  Logger = { new = function() return { outputFile = true, info = function(_, ...) mwse.log(...) end } end },
         loadConfig = function(name) if name == "mwpluginpatches_rebuilt" then return data end return nil end,
         saveConfig = function() end }
event = { register = function() end }
tes3 = { event = {}, isModActive = function() return false end, isInitialized = function() return false end,
         findGlobal = function() return nil end, getScript = function() return nil end,
         getObject = function() return nil end, findDialogue = function() return nil end }
lfs = { fileexists = function(p) return p == "Data Files/MWSE/mods/RFD/LetThereBeDarkness/main.lua" end }
package.path = [[SUITE/?.lua;]] .. package.path
local overrides = {
  overrideTableTLaD = { ["balmora, south wall cornerclub"] = { ambientColor = 20 }, ["balmora, temple"] = {} },
  overrideTableDL = { ["balmora, south wall cornerclub"] = { ambientColor = 15 } },
  overrideLightTLaD = { ["light_de_lamp_01_128"] = {} },
}
package.preload["RFD.LetThereBeDarkness.overrides"] = function() return overrides end
local cfg = require("mwpluginpatches.config")
cfg.enabled = true
assert(cfg.ltbdRebuiltCellsEnabled == true, "on by default when LTBD is installed")
local patch = require("mwpluginpatches.patches.ltbdRebuiltCells")

-- no list yet (--fix not run): nothing changes
assert(patch.init() == false and overrides.overrideTableTLaD["balmora, south wall cornerclub"], "no data")

data = { version = 1, cells = { "Balmora, South Wall Cornerclub", "Not In The Table" } }
cfg.ltbdRebuiltCellsEnabled = false
assert(patch.init() == false and overrides.overrideTableTLaD["balmora, south wall cornerclub"], "toggle off")
cfg.ltbdRebuiltCellsEnabled = true
assert(patch.init() == true, "applied")
assert(overrides.overrideTableTLaD["balmora, south wall cornerclub"] == nil, "TLaD entry gone")
assert(overrides.overrideTableDL["balmora, south wall cornerclub"] == nil, "DL entry gone")
assert(overrides.overrideTableTLaD["balmora, temple"] ~= nil, "other places keep LTBD's values")
assert(overrides.overrideLightTLaD["light_de_lamp_01_128"] ~= nil, "light table untouched")
local applied = {}
for _, l in ipairs(logs) do if not l:find("LTBD trace", 1, true) then applied[#applied + 1] = l end end
assert(#applied == 1 and applied[1]:find("1 interior(s)", 1, true) and applied[1]:find("Balmora, South Wall Cornerclub", 1, true),
  table.concat(logs, " | "))

-- LTBD not installed: require fails, nothing breaks
package.loaded["RFD.LetThereBeDarkness.overrides"] = nil
package.preload["RFD.LetThereBeDarkness.overrides"] = nil
assert(patch.init() == false, "no LTBD")
print("ok")
""".replace("SUITE", SUITE)


def test_ltbd_rebuilt_cells_behaviour(tmp_path):
    out = subprocess.run([LUAJIT, "-"], input=BOOT, capture_output=True, text=True, cwd=str(tmp_path), timeout=60)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr


def test_wired_in_and_no_ltbd_file_touched():
    mod = os.path.join(SUITE, "mwpluginpatches")
    main = open(os.path.join(mod, "main.lua"), encoding="utf-8").read()
    assert 'require("mwpluginpatches.patches.ltbdRebuiltCells")' in main and "pcall(ltbdRebuiltCells.init)" in main
    assert 'id = "ltbdRebuiltCellsEnabled"' in open(os.path.join(mod, "mcm.lua"), encoding="utf-8").read()
    src = open(os.path.join(mod, "patches", "ltbdRebuiltCells.lua"), "rb").read()
    assert b"io.open" not in src and b"os.remove" not in src and b"\r\n" not in src
