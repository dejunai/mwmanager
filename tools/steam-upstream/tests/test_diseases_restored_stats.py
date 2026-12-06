"""mwpluginpatches Diseases Restored stats: a diseased h11_dr_ creature keeps at most one attribute bonus over its
record; a bonus piled up by many cell changes (a Decayed Skeleton at 895 Agility) is found."""
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
MOD = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite", "mwpluginpatches").replace("\\", "/")
pytestmark = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")

SCRIPT = r"""
package.loaded["suitelog"] = { info = function() end }
local patch = assert(loadfile([[@@MOD@@/patches/diseasesRestoredStats.lua]]))()
local function stats(...) local t = {} for i, v in ipairs({ ... }) do t[i] = { base = v } end return t end
local record = { 40, 40, 40, 40, 50, 40, 40, 40 }
assert(patch.excess(record, stats(40, 40, 40, 40, 50, 40, 40, 40)) == nil, "untouched")
assert(patch.excess(record, stats(40, 55, 55, 55, 50, 40, 40, 40)) == nil, "one bonus is kept")
local over = assert(patch.excess(record, stats(40, 895, 895, 895, 50, 40, 40, 40)), "piled up")
assert(over[2] == 835 and over[3] == 835 and over[4] == 835 and over[1] == nil, "back to one bonus over the record")
print("ok")
"""


def test_piled_up_bonus_is_found_and_one_bonus_kept():
    out = subprocess.run([LUAJIT, "-"], input=SCRIPT.replace("@@MOD@@", MOD), capture_output=True, text=True, cwd=ROOT)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr
