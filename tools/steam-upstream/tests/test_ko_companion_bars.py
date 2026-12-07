"""mwpluginpatches Seph's Enemy Bars / HUD Companion Health Bar: a knocked-out companion's bar shows 1 health.
mwcompanions leaves a companion it knocked out at 10000 health while its fatigue is negative; the bars drew that
number. The 10000 stays. mwcompanions fires mwcompanions:collapsed and mwcompanions:recovered; while someone is down,
enterFrame and activationTargetChanged handlers at a low priority set a bar whose current and maximum equal that
companion's health and base health to 1, and fix the "(10000/48)" in Seph's name label. No third-party file is
edited and nothing is registered while no one is knocked out."""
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
cfg = { enabled = true, koCompanionBarsEnabled = true, detected = true,
  isKoCompanionBarsActive = function() return cfg.detected end }
package.loaded["mwpluginpatches.config"] = cfg

event = {
  register = function(name, fn, opts)
    registered[name] = registered[name] or {}
    table.insert(registered[name], { fn = fn, priority = (opts and opts.priority) or 0 })
    table.sort(registered[name], function(a, b) return a.priority > b.priority end)
  end,
  unregister = function(name, fn)
    local list = registered[name] or {}
    for i = #list, 1, -1 do if list[i].fn == fn then table.remove(list, i) end end
  end,
}
function count(name) return #(registered[name] or {}) end
function fire(name, e) for _, h in ipairs(registered[name] or {}) do h.fn(e) end end

-- a UI element: visible flag, children by id, widget (fill bars), text (labels), updateLayout counter
function el(t)
  t = t or {}
  t.visible = (t.visible == nil) and true or t.visible
  t.kids = t.kids or {}
  t.layouts = 0
  t.findChild = function(self, id) return self.kids[id] end
  t.updateLayout = function(self) self.layouts = self.layouts + 1 end
  return t
end
function bar(current, max) return el({ widget = { current = current, max = max } }) end
helpMenus, menus, inMenuMode = {}, {}, false
tes3ui = {
  registerID = function(name) return name end,
  findHelpLayerMenu = function(id) return helpMenus[id] end,
  findMenu = function(id) return menus[id] end,
  menuMode = function() return inMenuMode end,
}
tes3 = { makeSafeObjectHandle = function(ref)
  return { valid = function() return ref.alive ~= false end, getObject = function() return ref end }
end }

function actor(id, health, base)
  return { id = id, alive = true, data = { mwcompanionsCollapsed = true },
           mobile = { isDead = false, health = { current = health, base = base } } }
end

local patch = assert(loadfile([[@@MOD@@/patches/koCompanionBars.lua]]))()
assert(patch.init())
function seph(current, max, name)
  local fill = bar(current, max)
  local label = el({ text = name })
  helpMenus["SephsEnemyBars:BarMenu"] = el({ kids = { ["SephsEnemyBars:HealthBarFill"] = fill,
                                                      ["SephsEnemyBars:HealthBarLabel"] = label } })
  return fill, label, helpMenus["SephsEnemyBars:BarMenu"]
end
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
    for rel in ("patches/koCompanionBars.lua", "main.lua", "mcm.lua", "config.lua"):
        path = MOD + "/" + rel
        out = subprocess.run([LUAJIT, "-e", "assert(loadfile([[%s]]))" % path], capture_output=True, text=True, timeout=30)
        assert out.returncode == 0, rel + out.stdout + out.stderr
    out = subprocess.run([LUAJIT, "-e", "assert(loadfile([[%s/mwcompanions/main.lua]]))" % SUITE],
                         capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stdout + out.stderr


@needs_luajit
def test_init_registers_only_the_two_announcements_and_load_never_a_frame_handler():
    run(r"""
assert(count("mwcompanions:collapsed") == 1 and count("mwcompanions:recovered") == 1 and count("load") == 1)
assert(count("enterFrame") == 0 and count("activationTargetChanged") == 0)
assert(not patch.isRunning())
print("ok")
""")


@needs_luajit
def test_not_detected_or_switched_off_registers_nothing():
    run(r"""
registered = {}
cfg.detected = false
local p = assert(loadfile([[@@MOD@@/patches/koCompanionBars.lua]]))()
assert(p.init() == false and count("mwcompanions:collapsed") == 0 and not p.isRegistered())
cfg.detected = true
cfg.koCompanionBarsEnabled = false
-- registered (detected) but the switch is off: a knock-out starts nothing
local q = assert(loadfile([[@@MOD@@/patches/koCompanionBars.lua]]))()
q.init()
q.onCollapsed({ reference = actor("jiub", 10000, 48) })
assert(not q.isRunning() and count("enterFrame") == 0)
print("ok")
""")


@needs_luajit
def test_frame_handlers_exist_only_while_someone_is_down():
    run(r"""
local jiub = actor("jiub", 10000, 48)
patch.onCollapsed({ reference = jiub })
assert(patch.isRunning() and count("enterFrame") == 1 and count("activationTargetChanged") == 1)
assert(registered["enterFrame"][1].priority < 0, "low priority: after the bar mods")
patch.onCollapsed({ reference = jiub })                  -- announced again after a cell change: still one handler
assert(count("enterFrame") == 1)
patch.onRecovered({ reference = jiub })
assert(not patch.isRunning() and count("enterFrame") == 0 and count("activationTargetChanged") == 0)

patch.onCollapsed({ reference = jiub })
patch.onLoad()                                            -- a load drops everyone and the handlers
assert(not patch.isRunning() and count("enterFrame") == 0)
-- a handler that finds nobody left removes itself
patch.onCollapsed({ reference = jiub })
jiub.data.mwcompanionsCollapsed = nil
fire("enterFrame", {})
assert(not patch.isRunning() and count("enterFrame") == 0)
print("ok")
""")


@needs_luajit
def test_seph_enemy_bar_shows_one_health_for_the_knocked_out_companion_only():
    run(r"""
local jiub = actor("jiub", 10000, 48)
patch.onCollapsed({ reference = jiub })

local fill, label, menu = seph(10000, 48, "Jiub (10000/48)")
fire("enterFrame", {})
assert(fill.widget.current == 1 and fill.widget.max == 48, "bar reads 1 / base")
assert(label.text == "Jiub (1/48)", label.text)
assert(menu.layouts == 1)

-- a monster at 30/48, and one with 10000 but another maximum, are not the companion's bar
fill, label, menu = seph(30, 48, "Mudcrab (30/48)")
fire("enterFrame", {})
assert(fill.widget.current == 30 and label.text == "Mudcrab (30/48)" and menu.layouts == 0)
fill, label = seph(10000, 9999, "Boss (10000/9999)")
fire("activationTargetChanged", {})
assert(fill.widget.current == 10000 and label.text == "Boss (10000/9999)")

-- the companion took a little splash damage: the bar follows the real health
jiub.mobile.health.current = 9990
fill, label = seph(9990, 48, "Jiub (9990/48)")
fire("enterFrame", {})
assert(fill.widget.current == 1 and label.text == "Jiub (1/48)")

-- no name values shown: the label has no numbers, only the bar changes
jiub.mobile.health.current = 10000
fill, label = seph(10000, 48, "Jiub")
fire("enterFrame", {})
assert(fill.widget.current == 1 and label.text == "Jiub")

-- the bar is hidden (menu mode, or Seph hid it): left alone
fill, label, menu = seph(10000, 48, "Jiub (10000/48)")
menu.visible = false
fire("enterFrame", {})
assert(fill.widget.current == 10000)
menu.visible = true
inMenuMode = true
fire("enterFrame", {})
assert(fill.widget.current == 10000)
inMenuMode = false

-- the real health is never written
assert(jiub.mobile.health.current == 10000 and jiub.mobile.health.base == 48)
print("ok")
""")


@needs_luajit
def test_hud_companion_health_bar_both_bars_of_the_knocked_out_companion():
    run(r"""
local jiub, mara = actor("jiub", 10000, 48), actor("mara", 60, 60)
patch.onCollapsed({ reference = jiub })
local combined, separate, other = bar(10000, 48), bar(10000, 48), bar(60, 60)
local hud = el({ kids = { ["CompanionHealthBars:jiub.bar"] = combined, ["CompanionHealthBars:jiub.bar0"] = separate,
                          ["CompanionHealthBars:mara.bar"] = other } })
menus["MenuMulti"] = el({ kids = { ["CompanionHealthBars:Menu"] = hud } })
fire("enterFrame", {})
assert(combined.widget.current == 1 and separate.widget.current == 1 and other.widget.current == 60)
assert(combined.widget.max == 48 and hud.layouts == 1)
fire("enterFrame", {})                                    -- nothing new to fix: no further layout work
assert(hud.layouts == 1)
-- the companion is not collapsed any more: its entry is dropped, the bar mod's own value is left alone
jiub.data.mwcompanionsCollapsed = nil
combined.widget.current = 48
fire("enterFrame", {})
assert(combined.widget.current == 48 and not patch.isRunning())
print("ok")
""")


@needs_luajit
def test_no_callback_returns_a_value_so_no_event_is_ever_claimed():
    run(r"""
local jiub = actor("jiub", 10000, 48)
local function nothing(...) assert(select("#", ...) == 0 or (...) == nil, "returned a value") end
nothing(patch.onCollapsed({ reference = jiub }))
nothing(patch.onCollapsed(nil))
nothing(patch.onCollapsed({}))
seph(10000, 48, "Jiub (10000/48)")
for _, name in ipairs({ "enterFrame", "activationTargetChanged" }) do
  for _, h in ipairs(registered[name]) do nothing(h.fn({})) end
end
inMenuMode = true
nothing(patch.onFrame({}))
inMenuMode = false
nothing(patch.onRecovered({ reference = jiub }))
nothing(patch.onRecovered(nil))
nothing(patch.onLoad())
-- the frame handlers never claim: a lower-priority handler registered after ours still runs
assert(count("enterFrame") == 0)
print("ok")
""")


@needs_luajit
def test_a_handle_that_raises_never_escapes_the_frame_handler():
    run(r"""
local jiub = actor("jiub", 10000, 48)
patch.onCollapsed({ reference = jiub })
patch.onLoad()
-- a stored handle whose valid() raises
tes3.makeSafeObjectHandle = function() return { valid = function() error("stale") end, getObject = function() end } end
patch.onCollapsed({ reference = jiub })
assert(patch.isRunning())
fire("enterFrame", {})                                    -- must not raise, and drops the entry and itself
assert(not patch.isRunning() and count("enterFrame") == 0)
fire("activationTargetChanged", {})
-- a failing handle factory never starts anything
patch.onLoad()
tes3.makeSafeObjectHandle = function() error("no handle") end
patch.onCollapsed({ reference = jiub })
assert(not patch.isRunning())
print("ok")
""")


@needs_luajit
def test_an_unloaded_or_dead_companion_is_dropped_without_error():
    run(r"""
local a, b = actor("a", 10000, 48), actor("b", 10000, 48)
patch.onCollapsed({ reference = a })
patch.onCollapsed({ reference = b })
a.alive = false
b.mobile.isDead = true
fire("enterFrame", {})
assert(not patch.isRunning())
-- a broken menu never raises out of the frame handler
local c = actor("c", 10000, 48)
patch.onCollapsed({ reference = c })
helpMenus["SephsEnemyBars:BarMenu"] = setmetatable({}, { __index = function() error("boom") end })
fire("enterFrame", {})
print("ok")
""")


def test_wiring_config_mcm_main_and_mwcompanions_events():
    cfg = read(MOD, "config.lua")
    assert "function config.isSephEnemyBarsInstalled()" in cfg
    assert "Data Files/MWSE/mods/Seph/EnemyBars/main.lua" in cfg
    assert "isHudCompanionInstalled()" in cfg.split("function config.isKoCompanionBarsActive()")[1].split("end")[0]
    assert "koCompanionBarsEnabled = config.isKoCompanionBarsActive()" in cfg
    main = read(MOD, "main.lua")
    assert 'require("mwpluginpatches.patches.koCompanionBars")' in main
    assert 'safeInit("koCompanionBars"' in main
    mcm = read(MOD, "mcm.lua")
    assert 'subTab(interface, "Seph\'s Enemy Bars"' in mcm
    assert 'id = "koCompanionBarsEnabled"' in mcm
    comp = read(SUITE, "mwcompanions", "main.lua")
    assert comp.count('event.trigger("mwcompanions:collapsed"') == 2
    assert comp.count('event.trigger("mwcompanions:recovered"') == 1
    # the soak itself is untouched
    assert "mob.health.current = DOWN_HEALTH" in comp and "local DOWN_HEALTH = 10000" in comp


def test_no_third_party_file_is_named_or_edited_and_nothing_runs_per_frame_at_start():
    src = read(MOD, "patches", "koCompanionBars.lua")
    code = "\n".join(line for line in src.splitlines() if not line.lstrip().startswith("--"))
    assert "io.open" not in code and "mwse.saveConfig" not in code
    assert "health.current =" not in code and "health.base =" not in code
    init = code.split("function this.init()")[1]
    assert "enterFrame" not in init and "simulate" not in init


def test_files_are_utf8_lf_without_bom():
    for path in (os.path.join(MOD, "patches", "koCompanionBars.lua"), os.path.abspath(__file__)):
        with open(path, "rb") as f:
            data = f.read()
        assert not data.startswith(b"\xef\xbb\xbf") and b"\r\n" not in data
        data.decode("ascii")
    assert "MW Conflict Tools Team" in read(MOD, "patches", "koCompanionBars.lua")