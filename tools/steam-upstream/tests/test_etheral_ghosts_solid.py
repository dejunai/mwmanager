"""mwpluginpatches Etheral Ghosts: a ghost turns solid at low health and when it dies.
Etheral Ghosts sets movementCollision = false on every creature in its ghost list when the creature's mobile
activates. A ghost killed that way sinks through the wall or floor it died in. This patch sets movementCollision =
true once a ghost's health is below a share of its base health (default 15%, a slider; 0 means only at death) and
when it dies (a one-hit kill too), and false again if it heals above the share. Above the share it stays ethereal,
in combat as well. A hurt, living ghost inside a wall waits (checked once a second) until it is in the open; a dead
one is made solid at once. Event driven: damaged, death, combatStarted, and mobileActivated at a priority below the
mod's own handler. No third-party file is edited."""
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
SUITE = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite").replace("\\", "/")
MOD = SUITE + "/mwpluginpatches"
needs_luajit = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")

BOOT = r"""
registered, logs = {}, {}
package.loaded["suitelog"] = { info = function(fmt, ...) logs[#logs + 1] = string.format(fmt, ...) end }
cfg = { enabled = true, etheralGhostsSolidEnabled = true, etheralGhostsSolidPercent = 15, detected = true,
  isEtheralGhostsActive = function() return cfg.detected end }
package.loaded["mwpluginpatches.config"] = cfg
-- the Etheral Ghosts config module, as the mod loads it
package.loaded["etheralghosts.config"] = { modEnabled = true, ghosts = { ["ancestor_ghost"] = true, ["bm_ghost"] = true } }

event = {
  register = function(name, fn, opts)
    registered[name] = registered[name] or {}
    table.insert(registered[name], { fn = fn, priority = (opts and opts.priority) or 0 })
    table.sort(registered[name], function(a, b) return a.priority > b.priority end)
  end,
}
function count(name) return #(registered[name] or {}) end
function fire(name, e) for _, h in ipairs(registered[name] or {}) do h.fn(e) end end

-- Etheral Ghosts' own handler, registered at the default priority
function modActivate(e)
  if package.loaded["etheralghosts.config"].ghosts[e.reference.baseObject.id:lower()] then
    e.mobile.movementCollision = false
  end
end
event.register("mobileActivated", modActivate)

timers = {}
timer = { simulate = 1, start = function(p)
  local t = { params = p, cancelled = false }
  t.cancel = function(self) self.cancelled = true end
  timers[#timers + 1] = t
  return t
end }
function liveTimers() local n = 0 for _, t in ipairs(timers) do if not t.cancelled then n = n + 1 end end return n end
function tickTimers() for _, t in ipairs(timers) do if not t.cancelled then t.params.callback() end end end

tes3vector3 = { new = function(x, y, z) return { x = x, y = y, z = z } end }
rays = { inside = false, calls = 0 }
tes3 = {
  makeSafeObjectHandle = function(ref) return { valid = function() return ref.alive ~= false end, getObject = function() return ref end } end,
  -- inside a mesh the first surface is a back triangle: only the back-triangle ray hits
  rayTest = function(p)
    rays.calls = rays.calls + 1
    if rays.inside and p.useBackTriangles then return { distance = 10 } end
    return nil
  end,
}

function ghost(id, current, base)
  local ref = { id = id, baseObject = { id = id }, position = { x = 0, y = 0, z = 0 }, alive = true }
  ref.mobile = { reference = ref, isDead = false, height = 128, movementCollision = true,
                 health = { current = current, base = base } }
  return ref
end
-- the game activates it: the mod makes it ethereal, then ours runs
function activate(ref) fire("mobileActivated", { reference = ref, mobile = ref.mobile }) end
function hit(ref, hp, killing)
  ref.mobile.health.current = hp
  fire("damaged", { reference = ref, mobile = ref.mobile, damage = 1, killingBlow = killing })
end

local patch = assert(loadfile([[@@MOD@@/patches/etheralGhostsSolid.lua]]))()
assert(patch.init())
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


def read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as f:
        return f.read()


@needs_luajit
def test_luajit_loadfile_patch_and_wiring_files():
    for rel in ("patches/etheralGhostsSolid.lua", "main.lua", "mcm.lua", "config.lua"):
        path = MOD + "/" + rel
        out = subprocess.run([LUAJIT, "-e", "assert(loadfile([[%s]]))" % path], capture_output=True, text=True, timeout=30)
        assert out.returncode == 0, rel + out.stdout + out.stderr


@needs_luajit
def test_registers_events_only_and_ours_runs_after_the_mods_mobile_activated_handler():
    run(r"""
assert(count("damaged") == 1 and count("death") == 1 and count("combatStarted") == 1 and count("load") == 1)
assert(count("mobileActivated") == 2)
-- sorted by priority, highest first: the mod's handler (0) then ours (-1000)
assert(registered["mobileActivated"][1].fn == modActivate and registered["mobileActivated"][2].priority == -1000)
assert(count("enterFrame") == 0 and count("simulate") == 0 and count("cellChanged") == 0)
assert(liveTimers() == 0)
print("ok")
""")


@needs_luajit
def test_not_detected_registers_nothing():
    run(r"""
registered = {}
cfg.detected = false
local p = assert(loadfile([[@@MOD@@/patches/etheralGhostsSolid.lua]]))()
assert(p.init() == false and count("damaged") == 0 and not p.isRegistered())
print("ok")
""")


@needs_luajit
def test_a_healthy_ghost_stays_ethereal_in_and_out_of_combat():
    run(r"""
local g = ghost("ancestor_ghost", 40, 50)
activate(g)
assert(g.mobile.movementCollision == false)
fire("combatStarted", { actor = g.mobile })
hit(g, 35)
assert(g.mobile.movementCollision == false and liveTimers() == 0 and #logs == 0 and rays.calls == 0)
print("ok")
""")


@needs_luajit
def test_solid_below_the_share_not_at_it_and_the_slider_moves_it():
    run(r"""
local g = ghost("ancestor_ghost", 50, 100)
activate(g)
hit(g, 15)                                    -- exactly 15%: not below
assert(g.mobile.movementCollision == false)
hit(g, 14)
assert(g.mobile.movementCollision == true)
assert(#logs == 1 and logs[1]:find("ancestor_ghost") and logs[1]:find("15%%"))
local h = ghost("bm_ghost", 50, 100)
activate(h)
cfg.etheralGhostsSolidPercent = 30
hit(h, 29)
assert(h.mobile.movementCollision == true)
cfg.etheralGhostsSolidPercent = 0             -- 0: only at death
local k = ghost("ancestor_ghost", 50, 100)
activate(k)
hit(k, 1)
assert(k.mobile.movementCollision == false)
hit(k, 0, true)
assert(k.mobile.movementCollision == true)
print("ok")
""")


@needs_luajit
def test_one_hit_kill_and_death_event_make_a_ghost_solid_even_inside_a_wall():
    run(r"""
local g = ghost("ancestor_ghost", 100, 100)
activate(g)
hit(g, 0, true)                               -- killed from full health in one hit
assert(g.mobile.movementCollision == true)
local d = ghost("bm_ghost", 100, 100)
activate(d)
rays.inside = true                            -- a dead ghost does not wait for a clear spot
d.mobile.isDead = true
fire("death", { reference = d, mobile = d.mobile })
assert(d.mobile.movementCollision == true and rays.calls == 0 and liveTimers() == 0)
print("ok")
""")


@needs_luajit
def test_mods_activation_cannot_make_a_hurt_or_dead_ghost_ethereal_again():
    run(r"""
local g = ghost("ancestor_ghost", 10, 100)
activate(g)                                   -- a load or cell re-entry: the mod sets false, ours sets true
assert(g.mobile.movementCollision == true)
local d = ghost("bm_ghost", 0, 100)
d.mobile.isDead = true
activate(d)
assert(d.mobile.movementCollision == true)
local ok = ghost("ancestor_ghost", 90, 100)
activate(ok)
assert(ok.mobile.movementCollision == false)
print("ok")
""")


@needs_luajit
def test_a_ghost_inside_a_wall_waits_then_turns_solid_once_it_is_in_the_open():
    run(r"""
local g = ghost("ancestor_ghost", 100, 100)
activate(g)
rays.inside = true
hit(g, 10)
assert(g.mobile.movementCollision == false and liveTimers() == 1 and #logs == 0)
tickTimers()                                  -- still in the wall
assert(g.mobile.movementCollision == false and liveTimers() == 1)
rays.inside = false                           -- it chased the player out into the open
tickTimers()
assert(g.mobile.movementCollision == true)
assert(liveTimers() == 1)                     -- solid and alive: kept watching in case it heals
-- killed while waiting in a wall: solid at once, the timer is gone
local w = ghost("bm_ghost", 100, 100)
activate(w)
rays.inside = true
hit(w, 5)
assert(w.mobile.movementCollision == false)
w.mobile.health.current = 0
w.mobile.isDead = true
tickTimers()
assert(w.mobile.movementCollision == true)
print("ok")
""")


@needs_luajit
def test_a_front_face_hit_is_not_inside_geometry_and_a_ray_error_is_not_a_block():
    run(r"""
-- a ghost beside a wall: both rays hit the same front face, so it is not inside
tes3.rayTest = function(p) return { distance = 30 } end
local g = ghost("ancestor_ghost", 10, 100)
activate(g)
assert(g.mobile.movementCollision == true)
-- a failing ray test is treated as clear
tes3.rayTest = function(p) error("boom") end
local h = ghost("bm_ghost", 10, 100)
activate(h)
assert(h.mobile.movementCollision == true)
print("ok")
""")


@needs_luajit
def test_healing_above_the_share_makes_it_ethereal_again_and_the_timer_stops():
    run(r"""
local g = ghost("ancestor_ghost", 10, 100)
activate(g)
assert(g.mobile.movementCollision == true and liveTimers() == 1)
tickTimers()                                  -- still hurt: stays solid
assert(g.mobile.movementCollision == true)
g.mobile.health.current = 60                  -- healed
tickTimers()
assert(g.mobile.movementCollision == false and liveTimers() == 0)
print("ok")
""")


@needs_luajit
def test_a_solid_ghost_is_not_probed_again_and_one_no_longer_ours_is_released():
    run(r"""
local g = ghost("ancestor_ghost", 10, 100)
activate(g)
assert(g.mobile.movementCollision == true and liveTimers() == 1)
local calls = rays.calls
tickTimers() tickTimers()
assert(rays.calls == calls, "already solid: no wall probe per tick")
cfg.etheralGhostsSolidEnabled = false         -- our switch off while it is watched
tickTimers()
assert(g.mobile.movementCollision == false and liveTimers() == 0, "ethereal again, as Etheral Ghosts made it")
cfg.etheralGhostsSolidEnabled = true
local h = ghost("bm_ghost", 10, 100)
activate(h)
package.loaded["etheralghosts.config"].ghosts["bm_ghost"] = nil   -- taken off Etheral Ghosts' list
tickTimers()
assert(h.mobile.movementCollision == true and liveTimers() == 0, "not a ghost any more: left solid, timer gone")
print("ok")
""")


@needs_luajit
def test_other_actors_and_a_switched_off_mod_are_left_alone():
    run(r"""
local n = ghost("scamp", 1, 100)
activate(n)
hit(n, 1)
assert(n.mobile.movementCollision == true and #logs == 0)    -- not a ghost: untouched (never set false either)
package.loaded["etheralghosts.config"].modEnabled = false
local g = ghost("ancestor_ghost", 1, 100)
g.mobile.movementCollision = false
hit(g, 1)
assert(g.mobile.movementCollision == false and #logs == 0)
package.loaded["etheralghosts.config"].modEnabled = true
cfg.etheralGhostsSolidEnabled = false                        -- our switch off
hit(g, 1)
assert(g.mobile.movementCollision == false and #logs == 0 and liveTimers() == 0)
print("ok")
""")


@needs_luajit
def test_follows_the_mods_ghost_list_and_has_a_default_match_before_it_loads():
    run(r"""
package.loaded["etheralghosts.config"].ghosts["my_wisp"] = true
local w = ghost("my_wisp", 1, 100)
assert(patch.isGhost(w) and patch.isGhost(ghost("ancestor_ghost", 1, 1)))
package.loaded["etheralghosts.config"].ghosts["ancestor_ghost"] = nil
assert(not patch.isGhost(ghost("ancestor_ghost", 1, 1)))
package.loaded["etheralghosts.config"] = nil                 -- its config module is not loaded yet
mwse = { loadConfig = function() return nil end }
local p = assert(loadfile([[@@MOD@@/patches/etheralGhostsSolid.lua]]))()
for _, id in ipairs({ "ancestor_ghost", "Ancestor_Guardian_Fake", "spectre_x", "welkspr_y", "und_ghst_z", "und_wrth_1", "bm_ghost" }) do
  assert(p.isGhost(ghost(id, 1, 1)), id)
end
assert(not p.isGhost(ghost("scamp", 1, 1)))
print("ok")
""")


@needs_luajit
def test_a_load_clears_the_state_and_the_timer():
    run(r"""
local g = ghost("ancestor_ghost", 10, 100)
activate(g)
assert(liveTimers() == 1)
fire("load", {})
assert(liveTimers() == 0 and not patch.isTimerRunning())
print("ok")
""")


def test_wiring_config_main_mcm_and_header():
    cfg = read(MOD, "config.lua")
    assert "function config.isEtheralGhostsInstalled()" in cfg
    assert "Data Files/MWSE/mods/etheralGhosts/main.lua" in cfg
    assert "etheralGhostsSolidEnabled = config.isEtheralGhostsActive()" in cfg
    assert "etheralGhostsSolidPercent = 15" in cfg
    main = read(MOD, "main.lua")
    assert 'require("mwpluginpatches.patches.etheralGhostsSolid")' in main
    assert 'safeInit("etheralGhostsSolid"' in main
    mcm = read(MOD, "mcm.lua")
    assert 'subTab(behavior, "Etheral Ghosts"' in mcm
    assert 'id = "etheralGhostsSolidEnabled"' in mcm and 'id = "etheralGhostsSolidPercent"' in mcm
    src = read(MOD, "patches", "etheralGhostsSolid.lua")
    assert "MW Conflict Tools Team" in src
    # event driven: no per-frame handler, no edit of the mod
    assert "enterFrame" not in src.replace("Nothing runs every frame", "")
    assert 'event.register("enterFrame"' not in src and "simulate" in src
    assert "io.open" not in src and "etheralGhosts/main.lua" not in src


def test_docs_say_when_etheral_ghosts_is_detected():
    assert "when etheral ghosts is detected" in read(ROOT, "lua tools", "mwpluginpatches-metadata.toml").lower()
    assert "when etheral ghosts is detected" in read(ROOT, "docs", "MWSUITE-README.md").lower()
    assert "When Etheral Ghosts is detected, mwpluginpatches `etheralGhostsSolid`" in read(ROOT, "docs", "dev", "CHANGELOG.md")


def test_files_are_plain_ascii_without_a_bom():
    for path in (os.path.join(MOD, "patches", "etheralGhostsSolid.lua"), os.path.abspath(__file__)):
        data = open(path, "rb").read()
        assert not data.startswith(b"\xef\xbb\xbf")
        data.decode("ascii")