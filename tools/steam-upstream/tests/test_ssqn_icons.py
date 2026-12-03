"""Stand-in for SSQN's icon table and MWSE's loose/archived asset lookup."""
from pathlib import Path
import os
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[1]
LUAJIT = Path(os.environ.get("MWMANAGER_LUAJIT", ROOT / "tools/luajit/luajit.exe"))
MOD = ROOT / "lua tools/MWSE/mods/mwsuite/mwpluginpatches/patches/ssqnIcons.lua"


@pytest.mark.skipif(not LUAJIT.is_file(), reason="LuaJIT not available")
def test_ssqn_uses_its_fallback_without_attempting_a_missing_icon():
    lua = r"""
local icons = { a = "\\Icons\\SSQN\\Missing.dds", b = "\\Icons\\SSQN\\Archive.dds",
    c = "\\Icons\\SSQN\\Missing.dds" }
local exists, calls = {
    ["Icons\\SSQN\\DEFAULT.dds"] = true, ["Icons\\SSQN\\Archive.dds"] = true
}, {}
tes3 = { getFileExists = function(path)
    calls[path] = (calls[path] or 0) + 1
    return exists[path] == true
end }
mwse = { log = function() error("routine repair should not log to MWSE.log") end }
local config = { ssqnIconsEnabled = false, isSsqnActive = function() return true end }
package.loaded["mwpluginpatches.config"] = config
package.loaded["SSQN.iconlist"] = icons
local patch = dofile([[MOD]])
patch.init()
assert(icons.a and not next(calls))
config.ssqnIconsEnabled = true
patch.init()
assert(icons.a == nil and icons.c == nil and icons.b)
assert(calls["Icons\\SSQN\\Missing.dds"] == 1)
"""
    result = subprocess.run([LUAJIT, "-"], input=lua.replace("MOD", MOD.as_posix()), text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
