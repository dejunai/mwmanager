"""mwpluginpatches Intruder keyholder: while the player carries a key that opens a door in the interior they are in,
that cell is on Intruder's cell blacklist in memory; it is taken out while a menu is open and when the player leaves,
and the player's own blacklist entry is never touched."""
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
MOD = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite", "mwpluginpatches").replace("\\", "/")
pytestmark = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")

BOOT = r"""
handlers = {}
logs = 0
package.loaded["suitelog"] = { info = function() logs = logs + 1 end }
package.loaded["mwpluginpatches.config"] = { enabled = true, intruderKeyholderEnabled = true }
intruder = { blacklist = { ["Balmora, Guild of Mages"] = true } }
package.loaded["Syanide.Intruder.config"] = intruder
event = { register = function(n, f) handlers[n] = f end }
attic = { id = "attic_key", name = "Attic Key" }
other = { id = "other_key", name = "" }
carried = {}
local function room(id, key)
  return { id = id, isInterior = true, iterateReferences = function()
    local done = false
    return function() if done then return nil end done = true return { lockNode = { key = key } } end
  end }
end
quarters = room("Seyda Neen, Coast Guard Quarters", attic)
shop = room("Seyda Neen, Arrille's Tradehouse", other)
tes3 = {
  event = setmetatable({}, { __index = function(_, k) return k end }),
  objectType = { door = 1 },
  getPlayerCell = function() return cell end,
  getItemCount = function(p) return carried[p.item] and 1 or 0 end,
}
tes3.player = {}
local patch = assert(loadfile([[@@MOD@@/patches/intruderKeyholder.lua]]))()
assert(patch.init())
"""


def run(script):
    out = subprocess.run([LUAJIT, "-"], input=BOOT.replace("@@MOD@@", MOD) + script, capture_output=True, text=True,
                         cwd=ROOT)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr


def test_a_key_to_a_door_here_makes_the_player_welcome_until_they_leave():
    run(r"""
cell = quarters
handlers.cellChanged()
assert(not intruder.blacklist[quarters.id], "no key yet: still a trespasser")
carried[attic] = true                                  -- the captain hands it over in dialogue
handlers.menuExit()
assert(intruder.blacklist[quarters.id], "welcome once the dialogue closes")
cell = shop
handlers.cellChanged()
assert(not intruder.blacklist[quarters.id] and not intruder.blacklist[shop.id], "taken out on leaving; no key here")
print("ok")
""")


def test_never_saved_by_intruders_menu_and_the_players_own_entry_is_kept():
    run(r"""
carried[attic] = true
cell = quarters
handlers.loaded()
assert(intruder.blacklist[quarters.id])
handlers.menuEnter()
assert(not intruder.blacklist[quarters.id], "out while a menu (Intruder's MCM) is open")
handlers.menuExit()
assert(intruder.blacklist[quarters.id], "back when it closes")
intruder.blacklist[quarters.id] = true                 -- the player blacklists it in Intruder's MCM
handlers.cellChanged()
handlers.menuEnter()
assert(intruder.blacklist[quarters.id] == true, "the player's own entry is never taken out")
assert(intruder.blacklist["Balmora, Guild of Mages"] == true)
print("ok")
""")


def test_the_key_line_is_logged_once_per_cell_not_on_every_menu_close():
    run(r"""
carried[attic] = true
cell = quarters
handlers.cellChanged()
for _ = 1, 5 do handlers.menuEnter() handlers.menuExit() end
assert(logs == 1, "logged " .. logs .. " times")
assert(intruder.blacklist[quarters.id], "still welcome")
cell = shop
handlers.cellChanged()
cell = quarters
handlers.cellChanged()
assert(logs == 2, "back in the cell after leaving: logged again")
print("ok")
""")
