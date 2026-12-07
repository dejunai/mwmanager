"""mwpluginpatches Clean Tales den_dazagh: after den_russula reaches 15 he is
disabled once he is out of sight, or at once if his cell is not loaded. Not
while his dialogue is open or he is in combat. Once per save. The plugin is
not edited."""
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
MOD = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite", "mwpluginpatches").replace("\\", "/")
pytestmark = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")

BOOT = r"""
calls, handlers, timers, logs = {}, {}, {}, {}
local function rec(s) calls[#calls + 1] = s end
package.loaded["suitelog"] = { info = function(fmt, ...) logs[#logs + 1] = string.format(fmt, ...) end }
package.loaded["mwpluginpatches.config"] = {
  enabled = true, cleanTalesDazaghEnabled = true,
  isCleanTalesActive = function() return true end,
}
event = {
  register = function(n, f)
    handlers[n] = handlers[n] or {}
    handlers[n][#handlers[n] + 1] = f
  end,
  unregister = function(n, f)
    local list = handlers[n]
    if not list then return end
    if f == nil then handlers[n] = {} return end
    local keep = {}
    for _, h in ipairs(list) do if h ~= f then keep[#keep + 1] = h end end
    handlers[n] = keep
  end,
}
function fire(name, e)
  for _, h in ipairs(handlers[name] or {}) do h(e) end
end
function live()
  local n = 0
  for _, t in ipairs(timers) do if t.live then n = n + 1 end end
  return n
end
function tick()
  for _, t in ipairs(timers) do if t.live then t.p.callback() end end
end
function logHas(text)
  for _, l in ipairs(logs) do if l:find(text, 1, true) then return true end end
  return false
end
function logCount(text)
  local n = 0
  for _, l in ipairs(logs) do if l:find(text, 1, true) then n = n + 1 end end
  return n
end
timer = { simulate = 1, start = function(p)
  local t = { p = p, live = true }
  function t:cancel() self.live = false end
  timers[#timers + 1] = t
  return t
end }
local function vec(x, y, z)
  return {
    x = x or 0, y = y or 0, z = z or 0,
    distance = function(a, b)
      local dx, dy, dz = a.x - b.x, a.y - b.y, a.z - (b.z or 0)
      return math.sqrt(dx * dx + dy * dy + dz * dz)
    end,
  }
end
journal, los, disabledFlag = 15, true, false
dazaghCell = { id = "dazaghCell" }
playerCell = { id = "playerCell" }
activeCells = { dazaghCell, playerCell }
speaker = nil
dazagh = {
  disabled = false, deleted = false, cell = dazaghCell,
  position = vec(2000, 0, 0),
  mobile = { inCombat = false },
  object = { id = "den_dazagh" },
  disable = function(s) s.disabled = true rec("disable") end,
}
tes3ui = {
  findMenu = function(id) return speaker and id == "MenuDialog" and { id = id } or nil end,
  getServiceActor = function() return speaker end,
}
tes3 = {
  event = setmetatable({}, { __index = function(_, k) return k end }),
  getJournalIndex = function(p) if p and p.id == "den_russula" then return journal end end,
  getReference = function(id) if id == "den_dazagh" then return dazagh end end,
  getActiveCells = function() return activeCells end,
  testLineOfSight = function() return los end,
  player = { position = vec(0, 0, 0), data = {} },
}
local patch = assert(loadfile([[@@MOD@@/patches/cleanTalesDazagh.lua]]))()
function seq() return table.concat(calls, ",") end
function flag() return tes3.player.data.mwpluginpatches_cleanTalesDazaghDisabled == true end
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


def test_luajit_loadfile_patch():
    path = os.path.join(MOD, "patches", "cleanTalesDazagh.lua")
    out = subprocess.run(
        [LUAJIT, "-e", "assert(loadfile([[%s]]))" % path.replace("\\", "/")],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert out.returncode == 0, out.stdout + out.stderr


def test_init_stays_quiet_until_the_mod_and_toggle_allow_it():
    run(r"""
package.loaded["mwpluginpatches.config"].isCleanTalesActive = function() return false end
local quiet = assert(loadfile([[@@MOD@@/patches/cleanTalesDazagh.lua]]))()
assert(quiet.init() == false)
assert(handlers.loaded == nil or #handlers.loaded == 0)
assert(live() == 0)

package.loaded["mwpluginpatches.config"].isCleanTalesActive = function() return true end
package.loaded["mwpluginpatches.config"].cleanTalesDazaghEnabled = false
package.loaded["mwpluginpatches.patches.cleanTalesDazagh"] = nil
local off = assert(loadfile([[@@MOD@@/patches/cleanTalesDazagh.lua]]))()
-- switched off in the MCM: the handlers go in (the switch is read at run time), nothing is armed
assert(off.init() == true)
assert(live() == 0 and not off.isArmed())
print("ok")
""")


def test_journal_15_arms_and_10_does_not():
    run(r"""
journal = 10
assert(patch.init())
assert(live() == 0)
fire("journal", { topic = { id = "den_russula" }, index = 10 })
assert(live() == 0 and not flag() and not dazagh.disabled)
fire("journal", { topic = { id = "other_quest" }, index = 15 })
assert(live() == 0 and not dazagh.disabled)
fire("journal", { topic = { id = "DEN_RUSSULA" }, index = 15 })
assert(patch.isArmed() and live() == 1)
-- still in sight at 2000 with LOS, so he stays
assert(not dazagh.disabled and not flag() and not logHas("den_dazagh is gone"))
print("ok")
""")


def test_loaded_past_15_arms_unless_he_is_already_disabled_or_flagged():
    run(r"""
assert(patch.init())
fire("loaded")
assert(patch.isArmed() and live() == 1 and not flag())

-- already disabled on another save: flag, no timer
dazagh.disabled = true
tes3.player.data = {}
timers, handlers.cellChanged = {}, {}
-- re-load path: disarm then see he is already gone
patch.onLoaded()
assert(flag() and live() == 0 and not patch.isArmed())
assert(not logHas("den_dazagh is gone"), "already disabled is not a firing")

-- flag already set: nothing armed
dazagh.disabled = false
tes3.player.data.mwpluginpatches_cleanTalesDazaghDisabled = true
patch.onLoaded()
assert(live() == 0 and not patch.isArmed() and seq() == "")
print("ok")
""")


def test_skip_while_his_dialogue_is_open_or_he_is_in_combat():
    run(r"""
assert(patch.init())
los = false
dazagh.position.x = 2000
speaker = dazagh.mobile
fire("journal", { topic = { id = "den_russula" }, index = 15 })
tick()
assert(not dazagh.disabled and patch.isArmed(), "talking: wait")
speaker = { object = { id = "arrille" } }
tick()
assert(dazagh.disabled and flag() and seq() == "disable")

dazagh.disabled = false
tes3.player.data = {}
calls, logs = {}, {}
dazagh.mobile.inCombat = true
speaker = nil
-- re-arm after a fresh pending state
patch.arm()
tick()
assert(not dazagh.disabled, "in combat: wait")
dazagh.mobile.inCombat = false
tick()
assert(dazagh.disabled and seq() == "disable")
print("ok")
""")


def test_disable_at_once_if_his_cell_is_not_loaded():
    run(r"""
assert(patch.init())
activeCells = { playerCell }
dazagh.position.x = 100
los = true
fire("journal", { topic = { id = "den_russula" }, index = 15 })
assert(seq() == "disable" and flag() and dazagh.disabled and live() == 0)
assert(logCount("den_dazagh is gone after the russula quest") == 1)
print("ok")
""")


def test_los_and_distance_rules_and_adjacent_loaded_cell_is_not_enough():
    run(r"""
assert(patch.init())
-- adjacent/other loaded cell, close, no LOS: stay (need > 1024)
activeCells = { dazaghCell, playerCell }
los = false
dazagh.position.x = 1024
fire("journal", { topic = { id = "den_russula" }, index = 15 })
tick()
assert(not dazagh.disabled, "no LOS but not beyond 1024")

dazagh.position.x = 1025
tick()
assert(dazagh.disabled and seq() == "disable" and live() == 0)
assert(logCount("den_dazagh is gone after the russula quest") == 1)

-- far even with LOS
dazagh.disabled = false
tes3.player.data = {}
calls, logs = {}, {}
los = true
dazagh.position.x = 4096
patch.arm()
tick()
assert(not dazagh.disabled, "exactly 4096 with LOS stays")
dazagh.position.x = 4097
tick()
assert(dazagh.disabled and seq() == "disable")

-- mid range with LOS stays (adjacent cell is loaded)
dazagh.disabled = false
tes3.player.data = {}
calls, logs = {}, {}
los = true
dazagh.position.x = 2000
patch.arm()
tick()
assert(not dazagh.disabled and patch.isArmed(), "LOS at 2000 in a loaded cell")
print("ok")
""")


def test_toggle_off_skips_and_one_log_line_then_handlers_come_off():
    run(r"""
assert(patch.init())
los = true
dazagh.position.x = 2000
fire("journal", { topic = { id = "den_russula" }, index = 15 })
assert(patch.isArmed() and live() == 1 and not dazagh.disabled)
package.loaded["mwpluginpatches.config"].cleanTalesDazaghEnabled = false
los = false
tick()
assert(not dazagh.disabled and live() == 0 and not patch.isArmed(), "toggle off: no disable, the poll stops")
-- toggled on again mid-game (the MCM callback): armed again without a restart
package.loaded["mwpluginpatches.config"].cleanTalesDazaghEnabled = true
patch.onToggle()
assert(dazagh.disabled and flag() and live() == 0 and not patch.isArmed())
assert(logCount("den_dazagh is gone after the russula quest") == 1)
tick()
assert(logCount("den_dazagh is gone after the russula quest") == 1)
assert(#(handlers.cellChanged or {}) == 0, "pending cellChanged comes off")
-- loaded stays so another save can arm again
assert(handlers.loaded and #handlers.loaded == 1)
tes3.player.data = {}
dazagh.disabled = false
los = true
dazagh.position.x = 500
journal = 10
fire("loaded")
assert(live() == 0)
journal = 15
fire("loaded")
assert(patch.isArmed() and live() == 1 and not dazagh.disabled)
print("ok")
""")


def test_wired_into_main_mcm_config_and_docs():
    def read(*parts):
        with open(os.path.join(*parts), encoding="utf-8") as f:
            return f.read()

    main = read(MOD, "main.lua")
    assert 'require("mwpluginpatches.patches.cleanTalesDazagh")' in main
    assert "cleanTalesDazagh" in main
    assert 'id = "cleanTalesDazaghEnabled"' in read(MOD, "mcm.lua")
    assert "patch.onToggle" in read(MOD, "mcm.lua"), "the switch works without a restart (L16)"
    config = read(MOD, "config.lua")
    assert "isCleanTalesActive" in config
    assert "cleanTalesDazaghEnabled" in config
    assert 'tes3.isModActive("Clean Tales of Seyda Neen.esp")' in config
    meta = read(ROOT, "lua tools", "mwpluginpatches-metadata.toml")
    assert "den_dazagh" in meta
    more = read(ROOT, "docs", "MORE_INFO.md")
    assert "cleanTalesDazagh" in more
    readme = read(ROOT, "docs", "MWSUITE-README.md")
    assert "den_dazagh" in readme
    changelog = read(ROOT, "docs", "dev", "CHANGELOG.md")
    assert "cleanTalesDazagh" in changelog


def test_files_are_utf8_lf_without_bom():
    path = os.path.join(MOD, "patches", "cleanTalesDazagh.lua")
    with open(path, "rb") as f:
        data = f.read()
    assert not data.startswith(b"\xef\xbb\xbf") and b"\r\n" not in data
    data.decode("utf-8")
