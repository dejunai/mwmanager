"""mwpluginpatches Abot's Water Life / Where Are All Birds Going / Creatures and Critters
+ More QuickLoot: a dead creature that turns into an ingredient and carries nothing
gets no More QuickLoot menu, so a normal activation reaches the plugin's script.
Creatures with loot keep the menu. Done by blocking and claiming More QuickLoot's
pick_container event at a higher priority. No third-party files are edited."""
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
MOD = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite", "mwpluginpatches").replace("\\", "/")
pytestmark = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")

BOOT = r"""
registered, logs = {}, {}
package.loaded["suitelog"] = { info = function(fmt, ...) logs[#logs + 1] = string.format(fmt, ...) end }
cfg = {
  enabled = true, abotFishQuickLootEnabled = true,
  abot = true, birds = true, critters = true, mql = true,
  isAbotWaterLifeActive = function() return cfg.abot end,
  isAbotBirdsActive = function() return cfg.birds end,
  isCreaturesAndCrittersActive = function() return cfg.critters end,
  isMoreQuickLootInstalled = function() return cfg.mql end,
  isAbotFishQuickLootActive = function() return cfg.mql and (cfg.abot or cfg.birds or cfg.critters) end,
}
package.loaded["mwpluginpatches.config"] = cfg
tes3 = { objectType = { creature = 1, npc = 2 } }
event = {
  register = function(name, fn, opts)
    registered[name] = registered[name] or {}
    local list = registered[name]
    list[#list + 1] = { fn = fn, priority = (opts and opts.priority) or 0, filter = opts and opts.filter }
    table.sort(list, function(a, b) return a.priority > b.priority end)
  end,
}
function trigger(name, payload, opts)
  for _, h in ipairs(registered[name] or {}) do
    if h.filter == nil or (opts and opts.filter == h.filter) then h.fn(payload) end
  end
  return payload
end
deadPicked = 0
event.register("herbert:MQL.pick_container", function(e)
  if e.claim or e.container_cls or e.is_organic or e.ref.isDead ~= true then return end
  e.container_cls = "Dead"
  deadPicked = deadPicked + 1
end, { filter = 1 })
function ref(script, dead, baseOnly, opts)
  opts = opts or {}
  local obj = { id = opts.id or "x", script = script and { id = script } or nil, sourceMod = opts.sourceMod,
                inventory = opts.inventory }
  local r = { isDead = dead }
  if baseOnly then r.baseObject = obj else r.baseObject = obj; r.object = obj end
  return r
end
function pick(r)
  local e = { ref = r, is_organic = false, block = false, claim = false }
  trigger("herbert:MQL.pick_container", e, { filter = 1 })
  return e
end
local patch = assert(loadfile([[@@MOD@@/patches/abotFishQuickLoot.lua]]))()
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
    for rel in ("patches/abotFishQuickLoot.lua", "main.lua", "mcm.lua", "config.lua"):
        path = os.path.join(MOD, rel)
        out = subprocess.run(
            [LUAJIT, "-e", "assert(loadfile([[%s]]))" % path.replace("\\", "/")],
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert out.returncode == 0, rel + out.stdout + out.stderr


def test_init_registers_when_quickloot_and_any_of_the_three_mods_are_on():
    run(r"""
cfg.abot, cfg.birds, cfg.critters, cfg.mql = false, false, false, true
assert(patch.init() == false and not patch.isRegistered())
cfg.mql = false
cfg.abot = true
assert(patch.init() == false and not patch.isRegistered())
cfg.mql, cfg.abot = true, false
cfg.birds = true
assert(patch.init() == true and patch.isRegistered())
local list = registered["herbert:MQL.pick_container"]
assert(list[1].fn == patch.onPickContainer and list[1].priority > 0 and list[1].filter == 1)
local n = #list
patch.init()
assert(#registered["herbert:MQL.pick_container"] == n)
print("ok")
""")


def test_empty_ingredient_corpses_get_no_quickloot_container():
    run(r"""
assert(patch.init())
-- Water Life fish, crabs and snails with an empty inventory (the OnActivate-ingredient scripts)
for _, script in ipairs({ "ab01wlcrFishFreshScript", "ab01wlcrFishSaltScript", "ab01wlcrSlaughterFishScript",
                          "AB01WLCRFISHFRESHSCRIPT", "ab01wlcrCrabScript", "ab01wlcrSnailScript" }) do
  local e = pick(ref(script, true, false, { inventory = {} }))
  assert(e.block == true and e.claim == true and e.container_cls == nil, script)
end
assert(deadPicked == 0)
-- only the base object carries the script, empty inventory still matches
local e = pick(ref("ab01wlcrFishSaltScript", true, true, { inventory = {} }))
assert(e.block and e.claim and e.container_cls == nil)
-- TR addon scripts, empty inventory
e = pick(ref("ab01wlcrEyestarScript", true, false, { inventory = {} }))
assert(e.block and e.claim and e.container_cls == nil)
e = pick(ref("ab01wlcrMoleCrabScript", true, false, { inventory = {} }))
assert(e.block and e.claim and e.container_cls == nil)
print("ok")
""")


def test_creatures_with_loot_keep_the_quickloot_menu():
    run(r"""
assert(patch.init())
local loot = { { object = "ingred_scales_01", count = 2 } }
-- a live empty fish
local e = pick(ref("ab01wlcrFishFreshScript", false, false, { inventory = {} }))
assert(e.block == false and e.claim == false)
-- ingredient script, but the corpse already has loot (slaughterfish scales, a fish with an added stack)
e = pick(ref("ab01wlcrSlaughterFishScript", true, false, { id = "slaughterfish", inventory = loot }))
assert(e.block == false and e.claim == false and e.container_cls == "Dead")
e = pick(ref("ab01wlcrFishFreshScript", true, false, { inventory = loot }))
assert(e.block == false and e.claim == false and e.container_cls == "Dead")
-- Water Life creatures that keep inventory and just activate: dreugh wax, shark loot, a duck
e = pick(ref("ab01wlcrDreughScript", true, false, { id = "dreugh", inventory = { { object = "random_dreugh_wax", count = 1 } } }))
assert(e.block == false and e.claim == false and e.container_cls == "Dead")
e = pick(ref("ab01wlcrPredatorScript", true, false, { id = "ab01shark", inventory = loot }))
assert(e.block == false and e.claim == false)
-- a duck that got feathers on death (AddItem at GetHealth, then activate)
e = pick(ref("ab01wlcrDuckScript", true, false, { inventory = { { object = "FKA_feathers", count = 1 } } }))
assert(e.block == false and e.claim == false)
-- empty inventory but not an ingredient-on-activate script (empty duck / gondolier)
e = pick(ref("ab01wlcrDuckScript", true, false, { inventory = {} }))
assert(e.block == false and e.claim == false)
e = pick(ref("ab01wlcrGondolierScript", true, false, { inventory = {} }))
assert(e.block == false and e.claim == false)
-- birds: AddItem on death, then activate; never skipped, empty or not
e = pick(ref("ab01bird01Script", true, false, { id = "ab01bird01", inventory = {} }))
assert(e.block == false and e.claim == false)
e = pick(ref("ab01bird01Script", true, false, { inventory = { { object = "ab01ingred_bird_meat", count = 1 } } }))
assert(e.block == false and e.claim == false)
-- Creatures and Critters: loot stays in QuickLoot; an empty moth is not an ingredient script
e = pick(ref("ho_DayDisable", true, false, { id = "aa_cr_Moth02", inventory = {} }))
assert(e.block == false and e.claim == false)
e = pick(ref(nil, true, false, { id = "aa_cr_butterfly01", inventory = loot }))
assert(e.block == false and e.claim == false)
-- Water Life detector off: a dead empty fish is left alone
cfg.abot = false
e = pick(ref("ab01wlcrFishFreshScript", true, false, { inventory = {} }))
assert(e.block == false and e.claim == false)
cfg.abot = true
-- unknown isDead, no script, a nil inventory cannot be read so it is not skipped
e = pick(ref("ab01wlcrFishFreshScript", nil, false, { inventory = {} }))
assert(e.block == false and e.claim == false)
e = pick(ref(nil, true, false, { inventory = {} }))
assert(e.block == false and e.claim == false)
e = pick(ref("ab01wlcrFishFreshScript", true)) -- inventory nil
assert(e.block == false and e.claim == false)
assert(deadPicked >= 10)
patch.onPickContainer(nil)
patch.onPickContainer({})
patch.onPickContainer({ ref = setmetatable({}, { __index = function() error("dead ref") end }) })
print("ok")
""")


def test_toggle_is_read_at_event_time_and_nothing_is_logged_while_playing():
    run(r"""
assert(patch.init())
cfg.abotFishQuickLootEnabled = false
local e = pick(ref("ab01wlcrFishFreshScript", true, false, { inventory = {} }))
assert(e.block == false and e.claim == false and e.container_cls == "Dead")
cfg.abotFishQuickLootEnabled = true
e = pick(ref("ab01wlcrFishFreshScript", true, false, { inventory = {} }))
assert(e.block == true and e.container_cls == nil)
assert(#logs == 0)
cfg.abotFishQuickLootEnabled = false
package.loaded["mwpluginpatches.patches.abotFishQuickLoot"] = nil
registered = {}
local p2 = assert(loadfile([[@@MOD@@/patches/abotFishQuickLoot.lua]]))()
assert(p2.init() == false and p2.isRegistered())
print("ok")
""")


def read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as f:
        return f.read()


def test_wired_into_main_mcm_config_and_docs():
    main = read(MOD, "main.lua")
    assert 'require("mwpluginpatches.patches.abotFishQuickLoot")' in main
    assert "abotFishQuickLoot.init()" in main
    assert 'id = "abotFishQuickLootEnabled"' in read(MOD, "mcm.lua")
    config = read(MOD, "config.lua")
    assert "abotFishQuickLootEnabled = config.isAbotFishQuickLootActive()" in config
    assert 'tes3.isModActive("abotWaterLife.esm")' in config
    assert 'tes3.isModActive("abotWhereAreAllBirdsGoing.esp")' in config
    assert 'tes3.isModActive("Creatures and Critters.ESP")' in config
    assert "herbert100/more quickloot/main.lua" in config
    assert "turns into ingredients and carries nothing" in read(ROOT, "docs", "MORE_INFO.md")
    assert "Abot's Water Life: Dead Creatures and QuickLoot" in read(ROOT, "docs", "MWSUITE-README.md")
    assert "abotFishQuickLoot" in read(ROOT, "docs", "dev", "CHANGELOG.md")
    chg = read(ROOT, "docs", "dev", "CHANGELOG.md")
    assert "When Abot's Water Life and More QuickLoot are detected" in chg
    assert "creatures with loot still use it" in chg
    assert "More QuickLoot" in read(ROOT, "lua tools", "mwpluginpatches-metadata.toml")


def test_files_are_utf8_lf_without_bom():
    for rel in ("patches/abotFishQuickLoot.lua",):
        with open(os.path.join(MOD, rel), "rb") as f:
            data = f.read()
        assert not data.startswith(b"\xef\xbb\xbf") and b"\r\n" not in data
        data.decode("ascii")
