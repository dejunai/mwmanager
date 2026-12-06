"""mwpluginpatches Shipyards tomb door: the kidnap quest's door over Thelas Ancestral Tomb is disabled once
ShipyardMOD3 reaches 90 (on the journal update itself, and on a load past it), not before."""
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
MOD = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite", "mwpluginpatches").replace("\\", "/")
pytestmark = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")

SCRIPT = r"""
package.loaded["suitelog"] = { info = function() end }
local index = 80
local door = { disabled = false, disable = function(s) s.disabled = true end }
local handlers = {}
tes3 = { event = { loaded = "loaded", journal = "journal" },
  getJournalIndex = function() return index end,
  getReference = function(id) return id == "in_velothismall_ndoor_01_shipy" and door or nil end,
  getObject = function() return {} end }
event = { register = function(name, f) handlers[name] = f end }
local patch = assert(loadfile([[@@MOD@@/patches/shipyardsTombDoor.lua]]))()
assert(patch.init())
handlers.loaded()
assert(not door.disabled, "quest still going: the door stays")
handlers.journal({ topic = { id = "shipyardmod3" }, index = 90 })
assert(door.disabled, "Lalaine gone: the door goes")
door.disabled = false index = 100
handlers.loaded()
assert(door.disabled, "a save past 90: gone on load")
print("ok")
"""


def test_quest_door_goes_at_90():
    out = subprocess.run([LUAJIT, "-"], input=SCRIPT.replace("@@MOD@@", MOD), capture_output=True, text=True, cwd=ROOT)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr
