"""mwpluginpatches stuckCreatureGuard: a creature that drifted into the ceiling or off the floor is moved to the
nearest clear path grid point, then disabled if flagged a second time. Event driven only; no mod is edited."""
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
cfg = { enabled = true, stuckCreatureGuardEnabled = true }
package.loaded["mwpluginpatches.config"] = cfg

local V = {}
V.__index = V
function V.new(x, y, z) return setmetatable({ x = x, y = y, z = z }, V) end
function V:copy() return V.new(self.x, self.y, self.z) end
tes3vector3 = { new = V.new }

registered = {}
event = { register = function(name, fn, opts) registered[#registered + 1] = { name = name, fn = fn } end }
function fire(name, payload)
  for _, h in ipairs(registered) do if h.name == name then h.fn(payload) end end
end

timers = {}
timer = { simulate = 1, real = 2, start = function(t) timers[#timers + 1] = t; return t end }
function runTimers()
  local list = timers
  timers = {}
  for _, t in ipairs(list) do t.callback() end
  return #list
end

clock = 100
os.clock = function() return clock end

world = { ceiling = function(x, y) return nil end, floor = function(x, y) return 0 end }
rays = 0
tes3 = {
  objectType = { creature = 2 },
  actorType = { creature = 0, npc = 1 },
  aiPackage = { follow = 3, escort = 4, wander = 0 },
  event = { mobileActivated = "mobileActivated", cellChanged = "cellChanged", combatStarted = "combatStarted",
            combatStopped = "combatStopped", loaded = "loaded" },
  game = { worldLandscapeRoot = "land", worldObjectRoot = "objects" },
  rayTest = function(p)
    rays = rays + 1
    assert(p.ignore and p.ignore[1], "the creature itself is ignored")
    local pos, dir = p.position, p.direction
    if dir.z > 0 then
      local c = world.ceiling(pos.x, pos.y)
      if c and c >= pos.z and c - pos.z <= p.maxDistance then return { distance = c - pos.z } end
    else
      local f = world.floor(pos.x, pos.y)
      if f and f <= pos.z and pos.z - f <= p.maxDistance then return { distance = pos.z - f } end
    end
    return nil
  end,
  setEnabled = function(p) p.reference.disabled = (p.enabled == false); return true end,
  positionCell = function(p) p.reference.position = p.position; return true end,
  getCurrentAIPackageId = function(p) return p.reference.package end,
  getActiveCells = function() return { cellA } end,
}

local function mkCell(name, nodes)
  local c = { editorName = name, staticObjectsRoot = "statics", refs = {} }
  if nodes then
    local list = {}
    for i, p in ipairs(nodes) do list[i] = { position = V.new(p[1], p[2], p[3]) } end
    c.pathGrid = { isLoaded = true, nodes = list }
  end
  function c:iterateReferences(t)
    local i = 0
    return function() i = i + 1; return self.refs[i] end
  end
  return c
end
cellA = mkCell("Abaesen-Pulu Egg Mine", { { 50, 0, 0 }, { 300, 0, 0 }, { 900, 0, 0 } })
mkCell_ = mkCell

function creature(o)
  o = o or {}
  local pos = V.new(o.x or 20, o.y or 0, o.z or 0)
  local r = { id = o.id or "kwama_forager", position = pos, orientation = V.new(0, 0, 0), cell = o.cell or cellA,
              data = {}, package = o.package, disabled = false }
  r.startingPosition = o.start or V.new(500, 0, 0)   -- where its plugin put it: clear ground
  r.object = { objectType = 2, flies = o.flies, swims = o.swims, walks = (o.walks == nil) and true or o.walks,
               essential = o.essential }
  r.mobile = { actorType = 0, isDead = o.dead, height = o.height, inCombat = o.inCombat,
               isSwimming = o.inWater, isFalling = o.falling, isFlying = o.flying, levitate = o.levitate }
  r.mobile.reference = r
  r.cellRefs = nil
  local list = (o.cell or cellA).refs
  list[#list + 1] = r
  return r
end
-- a low ceiling over the west part of the cell (x below 100)
function lowCeiling(z) world.ceiling = function(x, y) if x < 100 then return z end end end

local patch = assert(loadfile([[@@MOD@@/patches/stuckCreatureGuard.lua]]))()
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


def test_luajit_loadfile_patch_and_wiring_files():
    for rel in ("patches/stuckCreatureGuard.lua", "main.lua", "mcm.lua", "config.lua"):
        path = os.path.join(MOD, rel)
        out = subprocess.run(
            [LUAJIT, "-e", "assert(loadfile([[%s]]))" % path.replace("\\", "/")],
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert out.returncode == 0, rel + out.stdout + out.stderr


def test_init_registers_the_five_events_once_and_only_with_the_suite_on():
    run(r"""
cfg.enabled = false
assert(patch.init() == false and not patch.isRegistered() and #registered == 0)
cfg.enabled = true
assert(patch.init() == true and patch.isRegistered())
local names = {}
for _, h in ipairs(registered) do names[h.name] = true end
for _, n in ipairs({ "mobileActivated", "cellChanged", "combatStarted", "combatStopped", "loaded" }) do assert(names[n], n) end
assert(#registered == 5)
patch.init()
assert(#registered == 5)
-- nothing is scheduled by registering
assert(#timers == 0)
print("ok")
""")


def test_creature_in_the_ceiling_goes_to_the_nearest_clear_path_grid_point():
    run(r"""
lowCeiling(30)
local r = creature({ x = 20 })
assert(patch.check(r) == "moved")
-- node 0 (50,0,0) is under the same low ceiling, so the next nearest, node 1, is taken
assert(r.position.x == 300 and r.position.y == 0 and r.position.z == 0)
assert(r.data.mwStuckFlags == 1 and r.disabled == false)
assert(#logs == 1)
assert(logs[1]:find("kwama_forager", 1, true) and logs[1]:find("Abaesen-Pulu Egg Mine", 1, true))
assert(logs[1]:find("moved to path grid point 1 (300, 0, 0)", 1, true), logs[1])
print("ok")
""")


def test_the_example_spot_from_the_egg_mine_is_picked_by_index_and_coordinates():
    run(r"""
local nodes = {}
for i = 1, 12 do nodes[i] = { 5000 + i * 10, 5000, 5000 } end
nodes[13] = { 852, 1398, -2933 }
cellB = mkCell_("Abaesen-Pulu Egg Mine", nodes)
world.ceiling = function(x, y) if y > 1399.5 then return -2870 end end
world.floor = function(x, y) return -2933 end
local r = creature({ x = 850, y = 1400, z = -2900, cell = cellB, start = V.new(852, 1398, -2933) })
assert(patch.check(r) == "moved")
assert(r.position.x == 852 and r.position.y == 1398 and r.position.z == -2933)
assert(logs[1]:find("path grid point 12 (852, 1398, -2933)", 1, true), logs[1])
print("ok")
""")


def test_no_floor_within_reach_flags_a_creature_drifted_into_solid_geometry():
    run(r"""
-- inside a slab: nothing above that the ray can see, and the floor is 300 units down
world.floor = function(x, y) if x < 100 then return -300 end return 0 end
local r = creature({ x = 20 })
assert(patch.check(r) == "moved")
assert(r.position.x == 300)
-- a floor 90 below is within reach (the creature stands on a ledge): not flagged
world.floor = function(x, y) return -80 end
local r2 = creature({ x = 20 })
assert(patch.check(r2) == nil and r2.data.mwStuckFlags == nil)
print("ok")
""")


def test_a_normal_creature_costs_two_rays_and_logs_nothing():
    run(r"""
local r = creature()
assert(patch.check(r) == nil)
assert(rays == 2 and #logs == 0 and r.data.mwStuckFlags == nil)
print("ok")
""")


def test_second_flag_disables_it_after_the_settle_time():
    run(r"""
lowCeiling(30)
local r = creature({ x = 20 })
assert(patch.check(r) == "moved")
-- it is back in the ceiling right away (it settled badly): not checked again for a few seconds
r.position = V.new(20, 0, 0)
assert(patch.check(r) == nil and r.disabled == false)
clock = clock + 2
assert(patch.check(r) == nil)
clock = clock + 2
assert(patch.check(r) == "disabled")
assert(r.disabled == true and r.data.mwStuckFlags == 2)
assert(#logs == 2 and logs[2]:find("second time", 1, true) and logs[2]:find("disabled", 1, true), logs[2])
-- a disabled creature is not touched again
assert(patch.check(r) == nil)
print("ok")
""")


def test_no_path_grid_point_leaves_it_in_place_and_the_next_flag_disables_it():
    run(r"""
lowCeiling(30)
local bare = mkCell_("Bare", nil)
local r = creature({ x = 20, cell = bare })
assert(patch.check(r) == "left" and r.position.x == 20 and r.data.mwStuckFlags == 1)
assert(#logs == 1 and logs[1]:find("no free path grid point", 1, true))
clock = clock + 5
assert(patch.check(r) == "disabled")
-- points all in the same low ceiling: none is clear
local allBad = mkCell_("AllBad", { { 10, 0, 0 }, { 60, 0, 0 } })
local r2 = creature({ x = 20, cell = allBad })
assert(patch.check(r2) == "left" and r2.position.x == 20)
-- points beyond 4096 units are not used
local far = mkCell_("Far", { { 9000, 0, 0 } })
local r3 = creature({ x = 20, cell = far })
assert(patch.check(r3) == "left")
print("ok")
""")


def test_creatures_that_should_be_left_alone():
    run(r"""
lowCeiling(30)
local cases = {
  creature({ flies = true }), creature({ swims = true, walks = false }), creature({ inWater = true }),
  creature({ levitate = 20 }), creature({ flying = true }), creature({ falling = true }), creature({ dead = true }),
  creature({ package = tes3.aiPackage.follow }), creature({ package = tes3.aiPackage.escort }),
}
local marked = creature(); marked.data.mwStuckIgnore = true
cases[#cases + 1] = marked
local gone = creature(); gone.disabled = true
cases[#cases + 1] = gone
local nomobile = creature(); nomobile.mobile = nil
cases[#cases + 1] = nomobile
for i, r in ipairs(cases) do
  assert(patch.check(r) == nil, "case " .. i)
  assert(r.position.x == 20 and r.data.mwStuckFlags == nil, "case " .. i)
end
assert(#logs == 0)
-- a creature that both swims and walks (a mudcrab) is checked
local crab = creature({ swims = true, walks = true })
assert(patch.check(crab) == "moved")
print("ok")
""")


def test_a_creature_its_plugin_placed_in_the_ceiling_is_left_alone():
    run(r"""
lowCeiling(30)
local r = creature({ x = 20, start = V.new(25, 0, 0) })
assert(patch.check(r) == nil and r.position.x == 20 and #logs == 0)
-- remembered: no more rays for it this session
local before = rays
assert(patch.check(r) == nil and rays == before)
-- one that started on clear ground and drifted is moved
local d = creature({ x = 20, start = V.new(500, 0, 0) })
assert(patch.check(d) == "moved")
print("ok")
""")


def test_an_essential_creature_is_never_disabled():
    run(r"""
lowCeiling(30)
local r = creature({ x = 20, essential = true })
assert(patch.check(r) == "moved")
clock = clock + 5
r.position = V.new(20, 0, 0)
assert(patch.check(r) == "left" and r.disabled == false)
assert(logs[2]:find("essential", 1, true))
assert(patch.check(r) == nil and #logs == 2)
print("ok")
""")


def test_a_small_creature_is_flagged_by_a_share_of_its_height():
    run(r"""
-- 40 units tall: the limit is 0.8 of that, 32; a ceiling 45 above the origin is room to spare
lowCeiling(47)
local r = creature({ x = 20, height = 40 })
assert(patch.ceilingLimit(r) == 32 and patch.check(r) == nil)
lowCeiling(30)
assert(patch.check(r) == "moved")
-- a tall creature uses the full 60; a ceiling 58 above is flagged, 70 is not
lowCeiling(60)
local t = creature({ x = 20, height = 200 })
assert(patch.ceilingLimit(t) == 60 and patch.check(t) == "moved")
lowCeiling(75)
local t2 = creature({ x = 20, height = 200 })
assert(patch.check(t2) == nil)
print("ok")
""")


def test_turned_off_nothing_runs_and_no_timer_starts():
    run(r"""
assert(patch.init())
lowCeiling(30)
cfg.stuckCreatureGuardEnabled = false
local r = creature({ x = 20 })
patch.check(r)
assert(r.position.x == 20)
fire("combatStarted", { actor = r.mobile })
fire("mobileActivated", { reference = r })
fire("cellChanged", {})
assert(#timers == 0 and rays == 0 and #logs == 0)
-- turned back on without a restart
cfg.stuckCreatureGuardEnabled = true
fire("mobileActivated", { reference = r })
assert(#timers == 1)
runTimers()
assert(r.position.x == 300)
print("ok")
""")


def test_mobile_activated_checks_a_creature_a_tick_later_and_ignores_npcs():
    run(r"""
assert(patch.init())
lowCeiling(30)
local r = creature({ x = 20 })
local npc = creature({ x = 20 }); npc.mobile.actorType = 1
fire("mobileActivated", { reference = npc })
assert(#timers == 0)
fire("mobileActivated", { reference = r })
assert(r.position.x == 20 and #timers == 1)
runTimers()
assert(r.position.x == 300 and #logs == 1)
-- the same creature queued twice is checked once
local r2 = creature({ x = 20 })
fire("mobileActivated", { reference = r2 }); fire("mobileActivated", { reference = r2 })
runTimers()
assert(#logs == 2)
print("ok")
""")


def test_cell_change_checks_every_creature_six_a_tick_and_skips_recent_ones():
    run(r"""
assert(patch.init())
lowCeiling(30)
local all = {}
for i = 1, 14 do all[i] = creature({ x = 20 }) end
fire("cellChanged", {})
assert(#timers == 1)
runTimers()
local moved = 0
for _, r in ipairs(all) do if r.position.x == 300 then moved = moved + 1 end end
assert(moved == 6, moved)
runTimers(); runTimers()
moved = 0
for _, r in ipairs(all) do if r.position.x == 300 then moved = moved + 1 end end
assert(moved == 14 and #timers == 0)
-- crossing back right away checks nobody again
local before = rays
fire("cellChanged", {})
assert(#timers == 0 and rays == before)
clock = clock + 6
fire("cellChanged", {})
assert(#timers == 1)
print("ok")
""")


def test_combat_sweep_runs_once_a_second_only_while_a_creature_fights():
    run(r"""
assert(patch.init())
local r = creature({ inCombat = true })
-- no fight, no timer
assert(#timers == 0)
fire("combatStarted", { actor = r.mobile })
assert(#timers == 1 and timers[1].duration == 1)
-- a second creature joining does not start a second timer
local r2 = creature({ inCombat = true })
fire("combatStarted", { actor = r2.mobile })
assert(#timers == 1)
-- the sweep checks both and sets the next one
runTimers()
assert(rays == 4 and #timers == 1)
-- the fight in the ceiling is caught by the sweep
lowCeiling(30)
r.position = V.new(20, 0, 0)
clock = clock + 5
runTimers()
assert(r.position.x == 300)
-- fighting stops: the next sweep finds nobody and sets no more timers
fire("combatStopped", { actor = r.mobile })
fire("combatStopped", { actor = r2.mobile })
runTimers()
assert(#timers == 0)
-- an NPC's fight starts nothing
local npc = creature(); npc.mobile.actorType = 1
fire("combatStarted", { actor = npc.mobile })
assert(#timers == 0)
-- a dead fighter drops out
local d = creature({ inCombat = true })
fire("combatStarted", { actor = d.mobile })
d.mobile.isDead = true
runTimers()
assert(#timers == 0)
print("ok")
""")


def test_a_loaded_save_forgets_the_queue_and_the_fights():
    run(r"""
assert(patch.init())
local other = mkCell_("Other", nil)
local r = creature({ x = 500, inCombat = true })   -- on clear ground in the active cell
fire("combatStarted", { actor = r.mobile })
lowCeiling(30)
fire("mobileActivated", { reference = creature({ x = 20, cell = other }) })
timers = {}                 -- MWSE cancels every timer right before `loaded`
fire("loaded", {})
runTimers()
-- the stale queue entry (a creature in a cell no longer active) is gone, the fight is forgotten
assert(#logs == 0 and #timers == 0)
print("ok")
""")


def read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as f:
        return f.read()


def test_wired_into_main_mcm_config_and_docs():
    main = read(MOD, "main.lua")
    assert 'require("mwpluginpatches.patches.stuckCreatureGuard")' in main
    assert "stuckCreatureGuard.init()" in main
    mcm = read(MOD, "mcm.lua")
    assert 'id = "stuckCreatureGuardEnabled"' in mcm
    assert "stuckCreatureGuardEnabled = true" in read(MOD, "config.lua")
    assert "stuckCreatureGuard" in read(ROOT, "docs", "MORE_INFO.md")
    assert "Stuck Creatures" in read(ROOT, "docs", "MWSUITE-README.md")
    assert "stuckCreatureGuard" in read(ROOT, "docs", "dev", "CHANGELOG.md")


def test_files_are_utf8_lf_without_bom():
    for rel in ("patches/stuckCreatureGuard.lua",):
        with open(os.path.join(MOD, rel), "rb") as f:
            data = f.read()
        assert not data.startswith(b"\xef\xbb\xbf") and b"\r\n" not in data
        data.decode("ascii")


def test_a_load_while_a_tick_or_sweep_is_pending_starts_timers_again():
    # L4: MWSE cancels every timer right before `loaded`; the guard must not stay stopped for the session
    run(r"""
assert(patch.init())
lowCeiling(30)
local r = creature({ x = 20 })
fire("mobileActivated", { reference = r })
assert(#timers == 1)
local c = creature({ x = 500 }); c.mobile.inCombat = true
fire("combatStarted", { actor = c.mobile })
assert(#timers == 2)
timers = {}                 -- the engine drops both pending timers at load
fire("loaded", {})
assert(#timers == 1, "the active cell is queued again at load")
runTimers()
assert(r.position.x == 300)
local r2 = creature({ x = 20 })
fire("mobileActivated", { reference = r2 })
assert(#timers == 1)
runTimers()
assert(r2.position.x == 300)
fire("combatStarted", { actor = c.mobile })
assert(#timers == 1, "the combat sweep starts again after a load")
print("ok")
""")


def test_a_refused_move_or_disable_is_not_a_strike():
    # L27: tes3.positionCell and tes3.setEnabled return false when refused; only a completed one counts
    run(r"""
lowCeiling(30)
local r = creature({ x = 20 })
local realMove = tes3.positionCell
tes3.positionCell = function() return false end
assert(patch.check(r) == "left" and r.position.x == 20 and r.data.mwStuckFlags == nil)
assert(logs[#logs]:find("refused", 1, true))
tes3.positionCell = realMove
clock = clock + 5
assert(patch.check(r) == "moved" and r.data.mwStuckFlags == 1)
r.position = V.new(20, 0, 0)
clock = clock + 5
local realEnable = tes3.setEnabled
tes3.setEnabled = function() return false end
assert(patch.check(r) == "left" and r.disabled == false and r.data.mwStuckFlags == 1)
tes3.setEnabled = realEnable
clock = clock + 5
assert(patch.check(r) == "disabled" and r.disabled == true and r.data.mwStuckFlags == 2)
print("ok")
""")


def test_a_strike_is_forgotten_once_the_creature_is_free():
    run(r"""
lowCeiling(30)
local r = creature({ x = 20 })
assert(patch.check(r) == "moved")
assert(r.data.mwStuckFlags == 1)
clock = clock + 10
lowCeiling(nil)
assert(patch.check(r) == nil and r.data.mwStuckFlags == nil, "free now: the strike is cleared")
clock = clock + 10
lowCeiling(30)
r.position = V.new(20, 0, 0)
assert(patch.check(r) == "moved", "flagged again later: moved, not disabled")
print("ok")
""")
