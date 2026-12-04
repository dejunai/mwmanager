import json
import os
from pathlib import Path
import subprocess

import pytest

from conftest import SRC, m, plugin, rec, sub, z
from test_record_diagnostics import cell, door


def test_door_data_preserves_actual_mod_attribution(tmp_path):
    names = ("Base.esm", "Door.esp", "Removes.esp", m.CELL_WINNER_PATCH)
    records = [
        [rec("DOOR", sub("NAME", z("portal"))), cell("Entrance", door(1, "Removed")), cell("Removed")],
        [cell("Entrance", door(0x1000001, "Removed"))],
        [cell("Removed", deleted=True)],
        [cell("Removed", deleted=True)],
    ]
    world = m.World(m.Report())
    world.file_sizes = {}
    for i, (name, objects) in enumerate(zip(names, records)):
        path = tmp_path / name
        plugin(path, [(names[0], 0)] if i else [], objects)
        world.load_plugin(str(path), name)
    m.write_missing_door_data(str(tmp_path), world)
    data = json.loads((tmp_path / "MWSE/config/mwteleportguard_doors.json").read_text())
    assert data["plugins"] == [n.lower() for n in names[:3]]
    assert len(data["doors"]) == 1
    finding = data["doors"][0]
    assert (finding["source"], finding["form"], finding["doorMod"], finding["destinationMod"]) == (
        "Base.esm", 1, "Base.esm", "Removes.esp")
    assert m.CELL_WINNER_PATCH not in finding.values()


def test_a_destination_with_a_trailing_space_is_found(tmp_path):
    """Mods name cells "Impenni " and their doors lead to "Impenni ": the engine matches the exact name, so does
    the check (it stripped the door's side only, and listed 46 working doors as leading nowhere)."""
    world = m.World(m.Report())
    world.file_sizes = {}
    path = tmp_path / "Mod.esp"
    plugin(path, [], [rec("DOOR", sub("NAME", z("portal"))), cell("Entrance", door(1, "Impenni ")),
                      cell("Impenni "), cell("Hall", door(2, "Nowhere "))])
    world.load_plugin(str(path), "Mod.esp")
    assert [d["destination"] for d in world.missing_door_destinations()] == ["Nowhere "]


def test_missing_doors_lua():
    root = Path(SRC)
    lua = Path(os.environ.get("MWMANAGER_LUAJIT", root / "tools/luajit/luajit.exe"))
    if not lua.is_file():
        pytest.skip("LuaJIT not available")
    source = root / "lua tools/MWSE/mods/mwsuite/mwteleportguard/missingDoors.lua"
    body = r'''
local callbacks, globalLogs, suiteLogs, notices = {}, {}, {}, {}
local activeMods = {"A.esp", "B.esp", "Generated.esp"}
local destinationRestored = false
local refs = {}
local room = { id = "Door room", isInterior = true }
function room:iterateReferences()
    local i = 0
    return function() i = i + 1; return refs[i] end
end
package.preload.suitelog = function()
    return { info = function(fmt, ...) suiteLogs[#suiteLogs+1] = string.format(fmt, ...) end }
end
local config = {}
package.preload["mwteleportguard.config"] = function() return config end
event = { register = function(name, fn) callbacks[name] = fn end }
timer = { delayOneFrame = function(fn) fn() end }
tes3 = {
    event = { loaded="loaded", cellChanged="cellChanged", activate="activate" },
    objectType = { door=1, static=2, activator=3 },
    player = { data = {} },
    getActiveCells = function() return { room } end,
    getModList = function() return activeMods end,
    isModActive = function(name) return name == "B.esp" end,
    getCell = function() return { isInterior = true, deleted = not destinationRestored } end,
    lock = function(x)
        x.reference.lockNode = { level = x.level, locked = true }
    end,
    unlock = function(x) x.reference.lockNode.locked = false end,
    messageBox = function(x) notices[#notices+1] = x end,
}
local function ref(id, form, kind, x, radius)
    local position = { x=x, y=0, z=100 }
    local out = { object = { id=id, objectType=kind }, sourceMod="A.esp", sourceFormId=form,
        position=position, sceneNode={ worldBoundOrigin=position, worldBoundRadius=radius },
        cell=room, data={} }
    function out:disable() self.disabled = true end
    function out:enable() self.disabled = false end
    refs[#refs+1] = out
    return out
end
local freestanding = ref("isolated", 1, 1, 0, 45)
local jamb = ref("in_door_jamb_01", 2, 2, 40, 20)
local builtIn = ref("built_in", 3, 1, 800, 45)
local wall = ref("wall", 4, 2, 850, 120)
local misdirected = ref("wrong_object", 5, 1, 1200, 45)
ref("no_data", 6, 2, 5000, 10).data = nil              -- MWSE gives some references no data table
builtIn.lockNode = { level=12, locked=true }
local function row(id, form)
    return { id=id, form=form, source="A.esp", doorMod="A.esp", destinationMod="B.esp",
        destination="Missing", cell="door room", label="Door room" }
end
mwse = {
    log = function(msg) globalLogs[#globalLogs+1] = msg end,
    loadConfig = function()
        return { version=1, doors={ row("isolated", 1), row("built_in", 3), row("another", 5) },
            plugins={"a.esp", "b.esp"}, generated={"generated.esp"} }
    end
}
assert(loadfile(SOURCE))()
callbacks.loaded()
assert(freestanding.disabled and jamb.disabled)
assert(not builtIn.disabled and not wall.disabled and builtIn.lockNode.level == 32767)
assert(not misdirected.disabled and not misdirected.lockNode)
local seen = tes3.player.data.mwsuiteMissingDoors          -- what the MCM's Doors list shows
assert(seen["a.esp|1"] == "removed" and seen["a.esp|3"]:find("^blocked: .*hole"))
config.missingDoors = false                                -- switched off: every door put back
callbacks.cellChanged()
assert(not freestanding.disabled and not jamb.disabled and builtIn.lockNode.level == 12)
assert(callbacks.activate({ target=builtIn, activator=tes3.player }) == nil)
config.missingDoors = nil
callbacks.cellChanged()
assert(freestanding.disabled and builtIn.lockNode.level == 32767)
callbacks.cellChanged()
local activation = { target=builtIn, activator=tes3.player }
assert(callbacks.activate(activation) == false and activation.block and #notices == 1)
assert(#globalLogs == 2 and #suiteLogs == 2)
assert(globalLogs[1]:find("mwsuite.log", 1, true) and not globalLogs[1]:find("A.esp", 1, true))
assert(suiteLogs[2]:find("'A.esp'", 1, true) and suiteLogs[2]:find("'B.esp'", 1, true)
    and suiteLogs[2]:find("Missing", 1, true) and suiteLogs[2]:find("hole", 1, true))
destinationRestored = true
callbacks.cellChanged()
assert(not freestanding.disabled and not jamb.disabled and builtIn.lockNode.level == 12)
destinationRestored = false
activeMods = {"B.esp", "A.esp"}
callbacks.loaded()
assert(not freestanding.disabled and not jamb.disabled and builtIn.lockNode.level == 12)
'''
    result = subprocess.run([str(lua), "-"],
                            input=f"SOURCE = [[{source.as_posix()}]]\n{body}",
                            text=True, capture_output=True, timeout=30)
    assert result.returncode == 0, result.stderr


def test_doors_list_page_lines():
    """The Doors tab: the plugin that placed the door as the header, the door under it, then which plugin removed
    its destination and what was done with the door (from the status the game saved)."""
    root = Path(SRC)
    lua = Path(os.environ.get("MWMANAGER_LUAJIT", root / "tools/luajit/luajit.exe"))
    if not lua.is_file():
        pytest.skip("LuaJIT not available")
    mods = root / "lua tools/MWSE/mods/mwsuite"
    body = r'''
local any = {}                                   -- every MCM call and field: itself
setmetatable(any, { __index = function() return any end, __call = function() return any end })
local captured
package.preload["mwteleportguard.config"] = function() return { save = function() end } end
package.preload.suitelistpages = function()
    return { createListPage = function(_t, opts) captured = opts end,
             objectName = function(id) return "Door (" .. id .. ")" end }
end
mwse = { mcm = { createTemplate = function() return any end, createTableVariable = function() end } }
tes3 = { player = { data = { mwsuiteMissingDoors = { ["a.esp|1"] = "blocked: the door is scripted",
                                                     ["a.esp|3"] = "removed" } } } }
assert(loadfile(MCM))()
local cells = captured.cells({ doors = {
    { id = "d1", source = "A.esp", form = 1, destination = "Gone Room", destinationMod = "B.esp" },
    { id = "d2", source = "A.esp", form = 2, destination = "Lost" },
    { id = "d3", source = "A.esp", form = 3, destination = "Gone Room", destinationMod = "B.esp" } } })
assert(cells["Door (d3)"] == nil, "a removed door isn't a remaining one")
assert(captured.note:find("remaining", 1, true) and captured.note:find("architecture", 1, true))
local e1, e2 = cells["Door (d1)"][1], cells["Door (d2)"][1]
assert(e1.from == "A.esp" and captured.fresh)
assert(captured.describe(e1) == 'B.esp removed "Gone Room" (blocked: the door is scripted)', captured.describe(e1))
assert(captured.describe(e2) == '"Lost" is missing (no plugin removes it) (not seen in this game yet)')
'''
    result = subprocess.run([str(lua), "-"], input=f"MCM = [[{(mods / 'mwteleportguard/mcm.lua').as_posix()}]]\n{body}",
                            text=True, capture_output=True, timeout=30)
    assert result.returncode == 0, result.stderr
