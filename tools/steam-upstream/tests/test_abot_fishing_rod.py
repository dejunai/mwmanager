"""mwpluginpatches abotFishingRod: when Abot's Water Life is detected (the weapon ab01wlFishingRod exists), a
fishing pole that comes into the player's inventory becomes that rod. MWSE has no itemAdded event, so the
inventory is looked at once after each event that can add an item; nothing runs per frame."""
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
MOD = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite", "mwpluginpatches").replace("\\", "/")
pytestmark = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")

BOOT = r"""
logs = {}
package.loaded["suitelog"] = { info = function(fmt, ...) logs[#logs + 1] = string.format(fmt, ...) end }
mwse = { log = function(fmt, ...) logs[#logs + 1] = string.format(fmt, ...) end }
cfg = { enabled = true, abotFishingRodEnabled = true }
package.loaded["mwpluginpatches.config"] = cfg

registered = {}
event = { register = function(name, fn, opts)
  registered[name] = registered[name] or {}
  table.insert(registered[name], { fn = fn, priority = opts and opts.priority or 0 })
end }
function trigger(name, payload)
  for _, h in ipairs(registered[name] or {}) do h.fn(payload) end
end
timers = {}
timer = { delayOneFrame = function(fn) timers[#timers + 1] = fn end }
function flush()
  local list = timers
  timers = {}
  for _, fn in ipairs(list) do fn({}) end
end

weapon = 7
objects = {}
function mk(id, kind, extra)
  local o = { id = id, objectType = kind or 5, sourceMod = "Morrowind.esm" }
  for k, v in pairs(extra or {}) do o[k] = v end
  objects[id:lower()] = o
  return o
end
rod = mk("ab01wlFishingRod", weapon)
pole = mk("misc_de_fishing_pole")
dock = mk("*misc_de_fishing_pole_DOCK")
galyn = mk("AF_galyn_fishing_pole")
grump = mk("TR_m4_q_grumpole")
orcpole = mk("PC_m1_Anv_WorkOrc_Pole")
amrod = mk("AM_FishingPole")

inv = {}
equipped = nil
stolenMarks = {}
globalsv = { CharGenState = { value = -1 } }
playerCell = { sourceMod = "Morrowind.esm" }
player = { object = { inventory = inv }, data = {} }
equips = {}
removeHook = nil
tes3 = {
  objectType = { weapon = weapon, misc = 5 },
  event = setmetatable({}, { __index = function(_, k) return k end }),
  player = player,
  mobilePlayer = { equip = function(_, p) equips[#equips + 1] = p.item.id; return true end },
  getObject = function(id) return objects[id:lower()] end,
  findGlobal = function(id) return globalsv[id] end,
  getPlayerCell = function() return playerCell end,
  getEquippedItem = function() return equipped end,
  getItemIsStolen = function(p)
    local m = stolenMarks[p.item]
    if m then return true, m end
    return false, {}
  end,
  setItemIsStolen = function(p) stolenMarks[p.item] = stolenMarks[p.item] or {}; table.insert(stolenMarks[p.item], p.from) end,
  removeItem = function(p)
    if removeHook then removeHook() end
    for i, s in ipairs(inv) do
      if s.object == p.item then
        s.count = s.count - p.count
        if s.count <= 0 then table.remove(inv, i) end
        return p.count
      end
    end
    return 0
  end,
  addItem = function(p)
    for _, s in ipairs(inv) do
      if s.object == p.item then s.count = s.count + p.count; return p.count end
    end
    inv[#inv + 1] = { object = p.item, count = p.count }
    return p.count
  end,
}
tes3ui = { forcePlayerInventoryUpdate = function() end }
function give(obj, n) tes3.addItem({ item = obj, count = n }) end
function count(obj)
  for _, s in ipairs(inv) do if s.object == obj then return s.count end end
  return 0
end
function pickup(obj, sourceMod)
  give(obj, 1)
  trigger("activate", { activator = player, target = { baseObject = obj, sourceMod = sourceMod } })
  flush()
end
local patch = assert(loadfile([[@@MOD@@/patches/abotFishingRod.lua]]))()
trigger("loaded", {})
"""


def run(script):
    out = subprocess.run(
        [LUAJIT, "-"],
        input=(BOOT + script).replace("@@MOD@@", MOD),
        capture_output=True,
        text=True,
        cwd=ROOT,
        timeout=30,
    )
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr


def run_uninit(script):
    # BOOT has already loaded the patch; init is done by each test, so register first
    run("assert(patch.init())\n" + script)


def test_luajit_loadfile_patch_and_wiring_files():
    for rel in ("patches/abotFishingRod.lua", "main.lua", "mcm.lua", "config.lua"):
        path = os.path.join(MOD, rel)
        out = subprocess.run(
            [LUAJIT, "-e", "assert(loadfile([[%s]]))" % path.replace("\\", "/")],
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert out.returncode == 0, rel + out.stdout + out.stderr


def test_registers_only_when_the_rod_exists_and_never_per_frame():
    run(r"""
objects["ab01wlfishingrod"] = nil
assert(patch.init() == false and not patch.isRegistered() and next(registered) == nil)
objects["ab01wlfishingrod"] = mk("ab01wlFishingRod", 5)     -- a record with that id that is not a weapon
assert(patch.init() == false and next(registered) == nil)
objects["ab01wlfishingrod"] = rod
cfg.enabled = false
assert(patch.init() == false and next(registered) == nil)
cfg.enabled = true
assert(patch.init() == true and patch.isRegistered())
for _, name in ipairs({ "simulate", "simulated", "enterFrame", "itemAdded" }) do assert(registered[name] == nil, name) end
for _, name in ipairs({ "loaded", "activate", "containerClosed", "menuEnter", "menuExit", "cellChanged", "postInfoResponse" }) do
  assert(registered[name] and #registered[name] == 1, name)
end
local n = #registered.loaded
patch.init()
assert(#registered.loaded == n)
print("ok")
""")


def test_a_picked_up_pole_becomes_the_rod_and_ids_match_case_insensitively():
    run_uninit(r"""
pickup(pole)
assert(count(pole) == 0 and count(rod) == 1)
-- the rod is already carried: the next pole stays a pole
pickup(pole)
assert(count(pole) == 1 and count(rod) == 1)
-- rod gone (dropped or sold): the next one swaps again
inv[1].count = 0; for i = #inv, 1, -1 do if inv[i].count <= 0 then table.remove(inv, i) end end
pickup(dock)
assert(count(dock) == 0 and count(rod) == 1 and count(pole) == 1)
-- an upper-case id from another plugin
local upper = mk("MISC_DE_FISHING_POLE", 5)
objects["misc_de_fishing_pole"] = upper
assert(patch.isPoleId("MISC_DE_FISHING_POLE") and patch.isPoleId("*Misc_De_Fishing_Pole_DOCK") and patch.isPoleId("x_misc_de_fishing_pole_dock"))
assert(#logs == 2)
print("ok")
""")


def test_quest_and_mod_poles_and_other_items_are_never_swapped():
    run_uninit(r"""
for _, o in ipairs({ galyn, grump, orcpole, amrod }) do
  pickup(o)
  assert(count(o) == 1 and count(rod) == 0, o.id)
end
local other = mk("misc_fishing_pole_fancy", 5)
pickup(other)
assert(count(other) == 1 and count(rod) == 0)
assert(not patch.isPoleId("AF_GALYN_FISHING_POLE") and not patch.isPoleId("am_fishingpole") and not patch.isPoleId(nil))
print("ok")
""")


def test_only_one_count_of_a_stack_becomes_the_rod():
    run_uninit(r"""
give(pole, 3)
trigger("menuExit", {})
assert(count(rod) == 1 and count(pole) == 2)
trigger("menuExit", {})
assert(count(rod) == 1 and count(pole) == 2)
print("ok")
""")


def test_cyrodiil_sources_and_cells_keep_the_plain_pole():
    run_uninit(r"""
-- a placed Cyr_Main.esm reference
pickup(pole, "Cyr_Main.ESM")
assert(count(pole) == 1 and count(rod) == 0)
-- the pole stays a pole when the player is back in Vvardenfell: only a rise counts
trigger("cellChanged", {})
trigger("menuExit", {})
assert(count(pole) == 1 and count(rod) == 0)
-- a Cyr_Main.esm NPC or container (reference or base object)
give(pole, 1)
trigger("containerClosed", { reference = { sourceMod = "cyr_main.esm" } })
assert(count(pole) == 2 and count(rod) == 0)
give(pole, 1)
trigger("containerClosed", { reference = { baseObject = { sourceMod = "Cyr_Main.esm" } } })
assert(count(pole) == 3 and count(rod) == 0)
-- the same pole bought in Vvardenfell swaps
give(pole, 1)
trigger("containerClosed", { reference = { sourceMod = "Morrowind.esm" } })
assert(count(pole) == 3 and count(rod) == 1)
-- a Cyr_Main.esm cell is a backstop: nothing swaps there
inv[#inv].count = 0; table.remove(inv)
playerCell.sourceMod = "Cyr_Main.esm"
give(pole, 1)
trigger("menuExit", {})
assert(count(rod) == 0)
playerCell.sourceMod = "Morrowind.esm"
print("ok")
""")


def test_loaded_scan_stolen_mark_and_owner_are_carried_and_no_equip_call():
    run_uninit(r"""
-- a pole already in the pack when a save loads
give(pole, 2)
stolenMarks[pole] = { "fargoth" }
equipped = { object = pole }
trigger("loaded", {})
assert(count(rod) == 1 and count(pole) == 1)
assert(stolenMarks[rod] and stolenMarks[rod][1] == "fargoth")
-- poles are misc items with no equip slot: the patch never calls equip
assert(#equips == 0)
-- item data owner and requirement go on to the rod
inv[#inv].count = 0
for i = #inv, 1, -1 do if inv[i].count <= 0 then table.remove(inv, i) end end
equipped = nil
local data = { owner = "someone", requirement = 3 }
inv[#inv + 1] = { object = dock, count = 1, variables = { data } }
local createdData = {}
tes3.addItemData = function() return createdData end
local realRemove = tes3.removeItem
tes3.removeItem = function(p) if not p.itemData then return 0 end return realRemove(p) end
trigger("loaded", {})
assert(count(dock) == 0 and count(rod) == 1)
assert(createdData.owner == "someone" and createdData.requirement == 3)
print("ok")
""")


def test_not_during_chargen_toggle_and_reentrancy():
    run_uninit(r"""
globalsv.CharGenState.value = 10
pickup(pole)
assert(count(pole) == 1 and count(rod) == 0)
globalsv.CharGenState.value = -1
trigger("loaded", {})
assert(count(rod) == 1)
-- toggle off: nothing, read at event time
inv[#inv].count = 0; table.remove(inv)
cfg.abotFishingRodEnabled = false
pickup(pole)
assert(count(pole) == 1 and count(rod) == 0)
cfg.abotFishingRodEnabled = true
-- the patch's own removal does not start a second swap
local seen = 0
removeHook = function() seen = seen + 1; assert(patch.check() == 0) end
trigger("loaded", {})
removeHook = nil
assert(seen == 1 and count(rod) == 1)
-- a failed add puts the pole back
inv[#inv].count = 0; table.remove(inv)
give(pole, 1)
local before = count(pole)
local realAdd = tes3.addItem
tes3.addItem = function(p) if p.item == rod then return 0 end return realAdd(p) end
trigger("loaded", {})
tes3.addItem = realAdd
assert(count(pole) == before and count(rod) == 0)
print("ok")
""")


def read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as f:
        return f.read()


def test_wired_into_main_mcm_config_and_docs():
    main = read(MOD, "main.lua")
    assert 'require("mwpluginpatches.patches.abotFishingRod")' in main
    assert "abotFishingRod.init()" in main
    assert 'id = "abotFishingRodEnabled"' in read(MOD, "mcm.lua")
    config = read(MOD, "config.lua")
    assert "abotFishingRodEnabled = config.isAbotFishingRodPresent()" in config
    assert 'tes3.getObject, "ab01wlFishingRod"' in config
    assert "when Abot's Water Life is detected" in read(ROOT, "docs", "MWSUITE-README.md")
    assert "When Abot's Water Life is detected" in read(ROOT, "docs", "dev", "CHANGELOG.md")
    assert "ab01wlFishingRod" in read(ROOT, "lua tools", "mwpluginpatches-metadata.toml")


def test_files_are_utf8_lf_without_bom():
    with open(os.path.join(MOD, "patches/abotFishingRod.lua"), "rb") as f:
        data = f.read()
    assert not data.startswith(b"\xef\xbb\xbf") and b"\r\n" not in data
    data.decode("ascii")

def test_cyrodiil_pole_stays_a_pole_after_a_reload():
    # L1: the held-back count is kept in tes3.player.data, so a reload does not turn it into the rod
    run_uninit(r"""
pickup(pole, "Cyr_Main.esm")
assert(count(pole) == 1 and count(rod) == 0)
assert(player.data.mwpp_cyrPoles.misc_de_fishing_pole == 1)
trigger("cellChanged", {})
trigger("loaded", {})
assert(count(pole) == 1 and count(rod) == 0)
-- a second pole from Vvardenfell after the reload still swaps, the Cyr_Main one stays
trigger("loaded", {})
pickup(pole, "Morrowind.esm")
assert(count(pole) == 1 and count(rod) == 1)
assert(player.data.mwpp_cyrPoles.misc_de_fishing_pole == 1)
-- the held-back count only goes down when the player has fewer poles
for i = #inv, 1, -1 do if inv[i].object == pole then table.remove(inv, i) end end
trigger("menuExit", {})
assert(player.data.mwpp_cyrPoles.misc_de_fishing_pole == nil)
print("ok")
""")


def test_a_throwing_add_puts_the_pole_back_with_its_item_data():
    # L2(a): tes3.addItem is wrapped; a throw after the removal re-adds the pole
    run_uninit(r"""
local data = { owner = "someone" }
inv[#inv + 1] = { object = pole, count = 1, variables = { data } }
local realAdd = tes3.addItem
local readded = nil
tes3.addItem = function(p)
  if p.item == rod then error("boom") end
  if p.item == pole then readded = p.itemData end
  return realAdd(p)
end
trigger("loaded", {})
tes3.addItem = realAdd
assert(count(pole) == 1 and count(rod) == 0)
assert(readded == data)
print("ok")
""")


def test_a_lone_owned_copy_is_removed_by_its_item_data_and_the_owner_moves():
    # L2(b): when every copy carries item data, the copy is named in removeItem and its owner read first
    run_uninit(r"""
local data = { owner = "someone", requirement = 2 }
inv[#inv + 1] = { object = pole, count = 1, variables = { data } }
local createdData = {}
tes3.addItemData = function() return createdData end
local passed = "unset"
local realRemove = tes3.removeItem
tes3.removeItem = function(p) passed = p.itemData; return realRemove(p) end
trigger("loaded", {})
tes3.removeItem = realRemove
assert(passed == data)
assert(count(rod) == 1 and createdData.owner == "someone" and createdData.requirement == 2)
-- a stack with a plain copy: the generic removal takes the plain one and no owner is copied
inv[1].count = 0; for i = #inv, 1, -1 do if inv[i].count <= 0 then table.remove(inv, i) end end
for i = #inv, 1, -1 do table.remove(inv, i) end
createdData = {}
inv[#inv + 1] = { object = pole, count = 2, variables = { { owner = "x" } } }
tes3.removeItem = function(p) passed = p.itemData; return realRemove(p) end
trigger("loaded", {})
tes3.removeItem = realRemove
assert(passed == nil and count(rod) == 1 and createdData.owner == nil)
print("ok")
""")
