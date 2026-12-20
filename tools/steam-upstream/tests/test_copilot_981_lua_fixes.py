"""0.98.1 audit fixes in mwsuite Lua that have no test file of their own: The Lost Heir delayer enables only the
actors it disabled, Trainer Log never reads a refusal's text, mwpluginpatches starts every patch through a pcall,
the dead psGuardFixEnabled key is gone, mwwarnsuppression prunes "N - " lines only inside the shutdown dump, and
the Intruder keyholder and HUD Companion mirror read their switch / write their state only when needed."""
import os
import re
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
SUITE = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite").replace("\\", "/")
PP = SUITE + "/mwpluginpatches"
needs_luajit = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def run(script, cwd=ROOT):
    out = subprocess.run([LUAJIT, "-"], input=script, capture_output=True, text=True, cwd=cwd, timeout=30)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr


@needs_luajit
def test_lost_heir_delayer_enables_only_the_actors_it_disabled():
    run(r"""
package.loaded["suitelog"] = { info = function() end }
package.loaded["mwpluginpatches.config"] = { lostHeirDelayEnabled = true, isLostHeirActive = function() return true end }
local handlers = {}
event = { register = function(name, fn) handlers[name] = fn end }
local function handler(e) handlers.referenceActivated(e) end
local stage = 0
local here = {}
tes3 = { objectType = { npc = 1, creature = 2 }, getJournalIndex = function() return stage end,
  getActiveCells = function() return { { iterateReferences = function(_, kind)
    local i = 0
    return function() i = i + 1; while here[i] and here[i].object.objectType ~= kind do i = i + 1 end; return here[i] end
  end } } end }
local function actor(disabled)
  local r = { object = { objectType = 1 }, sourceMod = "t_lostheir.esp", supportsLuaData = true, data = {}, disabled = disabled }
  function r:disable() self.disabled = true end
  function r:enable() self.disabled = false end
  return r
end
assert(loadfile([[@@PP@@/patches/lostHeirDelay.lua]]))().init()
local waiting, modOff = actor(false), actor(true)
handler({ reference = waiting }); handler({ reference = modOff })
assert(waiting.disabled and waiting.data.mwpp_lostHeirDisabled == true)
assert(modOff.disabled and modOff.data.mwpp_lostHeirDisabled == nil, "already disabled by the plugin: not ours")
stage = 1
handler({ reference = waiting }); handler({ reference = modOff })
assert(not waiting.disabled and waiting.data.mwpp_lostHeirDisabled == nil)
assert(modOff.disabled, "the plugin's own disabled actor stays disabled")
-- the plugin disables one later (11A_Flandhau): the delayer leaves it
waiting:disable()
handler({ reference = waiting })
assert(waiting.disabled)
-- disabled in the cell the player stands in when the quest moves on: back on the journal update, no reload
stage = 0
local inCell = actor(false)
handler({ reference = inCell })
here = { inCell, modOff }
assert(inCell.disabled)
stage = 1
handlers.journal({ topic = { id = "a2_4_MiloGone" } })
assert(not inCell.disabled and inCell.data.mwpp_lostHeirDisabled == nil, "enabled on the journal update")
assert(modOff.disabled, "still not ours")
print("ok")
""".replace("@@PP@@", PP))


def test_trainer_log_never_reads_the_refusal_text():
    src = read(PP + "/patches/trainerLogUnlock.lua")
    assert "refusal.text" not in src
    assert "refusalId(refusal)" in src and "refusal.sourceMod" in src


def test_every_patch_init_goes_through_safe_init():
    main = read(PP + "/main.lua")
    body = main.split("local function onInitialized()", 1)[1].split("event.register(tes3.event.initialized", 1)[0]
    assert "local function safeInit(name, fn)" in main
    bare = [m.group(0) for m in re.finditer(r"(?<!return )(?<!pcall\()\b\w+\.init\((config)?\)", body)]
    assert bare == [], bare


def test_the_dead_ps_guard_key_is_gone_and_attend_me_is_guarded():
    assert "psGuardFixEnabled" not in read(PP + "/main.lua") + read(PP + "/config.lua")
    ps = read(PP + "/patches/pandsfixes.lua")
    assert 'type(core.attendMeHandlesWarping) == "function"' in ps and "pcall(core.attendMeHandlesWarping)" in ps


def test_intruder_keyholder_reads_its_switch_at_check_time():
    src = read(PP + "/patches/intruderKeyholder.lua")
    check = src.split("function this.check()", 1)[1].split("\nend", 1)[0]
    assert "config.intruderKeyholderEnabled" in check


@needs_luajit
def test_hud_mirror_writes_its_state_only_when_something_changed():
    run(r"""
package.loaded["suitelog"] = { info = function() end }
local saved, stored = 0, nil
mwse = { log = function() end, loadConfig = function() return stored end,
         saveConfig = function(name, t) if name == "mwpluginpatches_hudmirror" then saved = saved + 1; stored = t end end }
tes3 = { getObject = function(id) return { id = id } end }
package.loaded["Pirate.HUD Companion Health Bar.config"] = { mcm = { blackList = { ab01fish = true } } }
local M = { ab01fish = true }
package.loaded["mwcompanions.core"] = { neverFollowers = function() return M end, exclude = function() end,
  include = function() end, saveLists = function() end }
local mirror = assert(loadfile([[@@PP@@/patches/hudCompanionMirror.lua]]))()
mirror.sync()
assert(saved == 1, "the first sync writes the state")
mirror.sync(); mirror.sync()
assert(saved == 1, "a menu close with nothing changed writes nothing")
M = { ab01fish = true, ab01bird = true }
mirror.sync()
assert(saved == 2)
print("ok")
""".replace("@@PP@@", PP))


@needs_luajit
def test_warnings_prune_keeps_numbered_lines_outside_the_shutdown_dump(tmp_path):
    (tmp_path / "Warnings.txt").write_text(
        "Missing mesh meshes\\x.nif\n"
        "  3 - a real numbered warning\n"
        'Texture "tx_a.dds" count 2.\n'
        "  1 - tx_a.dds\n"
        "ModelList still has 2 nif files.\n"
        "  0 - meshes\\a.nif\n"
        "  1 - meshes\\b.nif\n", encoding="utf-8")
    run(r"""
package.path = [[@@SUITE@@]] .. "/?.lua;" .. package.path
package.loaded["suitelog"] = { info = function() end }
package.loaded["mwwarnsuppression.locate"] = { sections = function() return {} end, find = function() return {} end }
local handlers = {}
mwse = { log = function() end, loadConfig = function(_, d)
  return { enabled = true, suppressBodyPartWarnings = false, suppressShutdownWarnings = true } end }
event = { register = function(name, fn) handlers[name] = fn end }
tes3 = { event = { modConfigReady = "modConfigReady" } }
assert(loadfile([[@@SUITE@@/mwwarnsuppression/main.lua]]))()
handlers.initialized()
local f = assert(io.open("Warnings.txt", "r")); local text = f:read("*a"); f:close()
assert(text == "Missing mesh meshes\\x.nif\n  3 - a real numbered warning\n", text)
assert(io.open("Warnings.txt.mwws.tmp", "r") == nil, "no temporary file left")
print("ok")
""".replace("@@SUITE@@", SUITE), cwd=str(tmp_path))
