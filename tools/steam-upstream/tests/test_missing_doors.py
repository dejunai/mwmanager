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
event = { register = function(name, fn) callbacks[name] = fn end }
timer = { delayOneFrame = function(fn) fn() end }
tes3 = {
    event = { loaded="loaded", cellChanged="cellChanged", activate="activate" },
    objectType = { door=1, static=2, activator=3 },
    player = {},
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
