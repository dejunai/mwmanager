"""mwpluginpatches Visible Alchemy Success Chance: the success chance
shown in the Alchemy menu is refreshed when Alchemy, Intelligence or Luck
changes while the menu is open. The other mod writes the label only when
the menu is first created. refreshAlchemyChance() updates that existing
label with the same formula and spacing, and never creates a second one.
Visible Alchemy Success Chance is not edited."""
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
MOD = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite", "mwpluginpatches").replace("\\", "/")
pytestmark = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")

BOOT = r"""
registered, logs, labelsCreated, layouts = {}, {}, 0, 0
package.loaded["suitelog"] = { info = function(fmt, ...) logs[#logs + 1] = string.format(fmt, ...) end }
cfg = {
  enabled = true, alchemyChanceRefreshEnabled = true, installed = true,
  isVisibleAlchemySuccessChanceInstalled = function() return cfg.installed end,
}
package.loaded["mwpluginpatches.config"] = cfg
math.round = function(n, d)
  local m = 10 ^ (d or 0)
  if n >= 0 then return math.floor(n * m + 0.5) / m end
  return math.ceil(n * m - 0.5) / m
end
tes3 = {
  skill = { alchemy = 16, destruction = 10 },
  attribute = { intelligence = 1, luck = 7, willpower = 2 },
  effect = {
    drainAttribute = 17, drainSkill = 21,
    fortifyAttribute = 79, fortifySkill = 83,
    absorbAttribute = 85, absorbSkill = 89,
    fortifyHealth = 80,
  },
  player = { id = "player" },
  mobilePlayer = {
    alchemy = { current = 40 },
    intelligence = { current = 50 },
    luck = { current = 30 },
    reference = nil,
  },
}
tes3.mobilePlayer.reference = tes3.player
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
menuOpen, menu = false, nil
function makeLabel(text)
  return { text = text, children = {} }
end
function makeMenu(chanceText)
  local label = chanceText and makeLabel(chanceText) or nil
  local children = {}
  if label then children[1] = { children = { label } } end
  local m = {
    children = children,
    label = label,
    createLabel = function(self, args)
      labelsCreated = labelsCreated + 1
      local lab = makeLabel(args and args.text or "")
      self.children[#self.children + 1] = lab
      self.label = lab
      return lab
    end,
    updateLayout = function(self) layouts = layouts + 1 end,
  }
  menu = m
  menuOpen = true
  return m
end
tes3ui = {
  findMenu = function(id)
    if menuOpen and id == "MenuAlchemy" then return menu end
    return nil
  end,
}
-- Visible Alchemy Success Chance: create the label only when the menu is new
event.register("uiActivated", function(e)
  if e and e.newlyCreated and e.element then
    local v = tes3.mobilePlayer.alchemy.current
      + tes3.mobilePlayer.intelligence.current / 10
      + tes3.mobilePlayer.luck.current / 10
    e.element:createLabel({ text = "Chance   " .. math.round(v, 2) })
    e.element:updateLayout()
  end
end, { filter = "MenuAlchemy" })
function openNew()
  local m = makeMenu(nil)
  trigger("uiActivated", { newlyCreated = true, element = m }, { filter = "MenuAlchemy" })
  return m
end
function openExisting(text)
  return makeMenu(text or "Chance   0")
end
local patch = assert(loadfile([[@@MOD@@/patches/alchemyChanceRefresh.lua]]))()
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
    for rel in ("patches/alchemyChanceRefresh.lua", "main.lua", "mcm.lua", "config.lua"):
        path = os.path.join(MOD, rel)
        out = subprocess.run(
            [LUAJIT, "-e", "assert(loadfile([[%s]]))" % path.replace("\\", "/")],
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert out.returncode == 0, rel + out.stdout + out.stderr


def test_init_registers_only_with_the_mod_and_the_suite_on():
    run(r"""
cfg.installed = false
assert(patch.init() == false and not patch.isRegistered())
cfg.installed = true
cfg.enabled = false
assert(patch.init() == false and not patch.isRegistered())
cfg.enabled = true
assert(patch.init() == true and patch.isRegistered())
local ui = registered["uiActivated"]
local ours
for _, h in ipairs(ui) do
  if h.fn == patch.onUiActivated then ours = h end
end
assert(ours and ours.priority == -10 and ours.filter == "MenuAlchemy")
-- higher priority runs first, so the other mod (0) creates the label before we refresh (-10)
assert(ui[1].fn ~= patch.onUiActivated and ui[1].priority > ours.priority)
assert(registered["skillRaised"] and registered["potionBrewed"])
assert(registered["magicEffectAdded"] and registered["magicEffectRemoved"])
assert(registered["equipped"] and registered["unequipped"])
local n = #ui
patch.init()
assert(#registered["uiActivated"] == n)
print("ok")
""")


def test_formula_and_spacing_match_visible_alchemy():
    run(r"""
-- 40 + 50/10 + 30/10 = 48
assert(patch.chanceValue() == 48)
assert(patch.chanceText(48) == "Chance   48")
assert(patch.chanceText(48.16) == "Chance   48.16")
assert(patch.chanceText(12.345) == "Chance   12.35")
-- three spaces after Chance, as in Visible Alchemy Success Chance
assert(patch.CHANCE_PREFIX == "Chance   ")
assert(#patch.CHANCE_PREFIX == 9)
tes3.mobilePlayer.alchemy.current = 16
tes3.mobilePlayer.intelligence.current = 33
tes3.mobilePlayer.luck.current = 41
-- 16 + 3.3 + 4.1 = 23.4
assert(patch.chanceValue() == 23.4)
assert(patch.chanceText(patch.chanceValue()) == "Chance   23.4")
print("ok")
""")


def test_refresh_updates_the_existing_label_and_never_creates_one():
    run(r"""
assert(patch.init())
local m = openExisting("Chance   12")
labelsCreated = 0
layouts = 0
tes3.mobilePlayer.alchemy.current = 40
tes3.mobilePlayer.intelligence.current = 50
tes3.mobilePlayer.luck.current = 30
assert(patch.refreshAlchemyChance() == true)
assert(m.label.text == "Chance   48")
assert(labelsCreated == 0)
assert(layouts == 1)
-- a second label is never added
assert(#m.children == 1 and m.children[1].children[1] == m.label)
print("ok")
""")


def test_ui_activated_refreshes_after_the_other_mod_creates_the_label():
    run(r"""
assert(patch.init())
labelsCreated = 0
local m = openNew()
assert(labelsCreated == 1)
assert(m.label and m.label.text == "Chance   48")
-- the figure rose after the menu was first created, then the menu is shown again
tes3.mobilePlayer.alchemy.current = 50
trigger("uiActivated", { newlyCreated = false, element = m }, { filter = "MenuAlchemy" })
assert(m.label.text == "Chance   58")
assert(labelsCreated == 1)
print("ok")
""")


def test_does_nothing_without_the_menu_or_the_label():
    run(r"""
assert(patch.init())
menuOpen = false
menu = nil
assert(patch.refreshAlchemyChance() == false)
local m = makeMenu(nil)
assert(m.label == nil)
assert(patch.refreshAlchemyChance() == false)
assert(labelsCreated == 0)
-- a closed menu after one was open
openExisting("Chance   1")
menuOpen = false
assert(patch.refreshAlchemyChance() == false)
print("ok")
""")


def test_skill_raised_and_potion_brewed_refresh_only_when_open():
    run(r"""
assert(patch.init())
local m = openExisting("Chance   0")
tes3.mobilePlayer.alchemy.current = 40
trigger("skillRaised", { skill = tes3.skill.destruction })
assert(m.label.text == "Chance   0")
trigger("skillRaised", { skill = tes3.skill.alchemy })
assert(m.label.text == "Chance   48")
tes3.mobilePlayer.alchemy.current = 50
trigger("potionBrewed", {})
assert(m.label.text == "Chance   58")
menuOpen = false
tes3.mobilePlayer.alchemy.current = 60
trigger("skillRaised", { skill = tes3.skill.alchemy })
trigger("potionBrewed", {})
assert(m.label.text == "Chance   58")
print("ok")
""")


def test_magic_effects_and_equip_refresh_only_for_the_player_and_those_stats():
    run(r"""
assert(patch.init())
local m = openExisting("Chance   0")
tes3.mobilePlayer.alchemy.current = 40
local function fire(name, ev)
  trigger(name, ev)
end
local other = { id = "npc" }
-- wrong target, wrong effect, or wrong skill/attribute: no refresh
fire("magicEffectAdded", { target = other, effectId = tes3.effect.fortifySkill, effect = { skill = tes3.skill.alchemy } })
assert(m.label.text == "Chance   0")
fire("magicEffectAdded", { target = tes3.player, effectId = tes3.effect.fortifyHealth })
assert(m.label.text == "Chance   0")
fire("magicEffectAdded", { target = tes3.player, effectId = tes3.effect.fortifySkill, effect = { skill = tes3.skill.destruction } })
assert(m.label.text == "Chance   0")
fire("magicEffectAdded", { target = tes3.player, effectId = tes3.effect.fortifyAttribute, effect = { attribute = tes3.attribute.willpower } })
assert(m.label.text == "Chance   0")
fire("equipped", { mobile = "someone", reference = other })
assert(m.label.text == "Chance   0")
-- fortify / drain / absorb alchemy, intelligence or luck on the player
fire("magicEffectAdded", { target = tes3.player, effectId = tes3.effect.fortifySkill, effect = { skill = tes3.skill.alchemy } })
assert(m.label.text == "Chance   48")
m.label.text = "Chance   0"
tes3.mobilePlayer.intelligence.current = 60
fire("magicEffectRemoved", { target = tes3.player, effectId = tes3.effect.drainAttribute, effect = { attribute = tes3.attribute.intelligence } })
assert(m.label.text == "Chance   49")
m.label.text = "Chance   0"
tes3.mobilePlayer.luck.current = 40
fire("magicEffectAdded", { target = tes3.player, effectId = tes3.effect.absorbAttribute, effect = { attribute = tes3.attribute.luck } })
assert(m.label.text == "Chance   50")
m.label.text = "Chance   0"
fire("magicEffectAdded", { target = tes3.player, effectId = tes3.effect.absorbSkill, effect = { skill = tes3.skill.alchemy } })
assert(m.label.text == "Chance   50")
m.label.text = "Chance   0"
fire("equipped", { mobile = tes3.mobilePlayer })
assert(m.label.text == "Chance   50")
m.label.text = "Chance   0"
fire("unequipped", { reference = tes3.player })
assert(m.label.text == "Chance   50")
-- a bad payload never raises
patch.onMagicEffect(nil)
patch.onMagicEffect({})
patch.onEquipped(nil)
patch.refreshAlchemyChance()
print("ok")
""")


def test_toggle_is_read_at_event_time_and_nothing_is_logged_while_playing():
    run(r"""
assert(patch.init())
local m = openExisting("Chance   0")
cfg.alchemyChanceRefreshEnabled = false
tes3.mobilePlayer.alchemy.current = 40
assert(patch.refreshAlchemyChance() == false)
assert(m.label.text == "Chance   0")
trigger("potionBrewed", {})
assert(m.label.text == "Chance   0")
cfg.alchemyChanceRefreshEnabled = true
assert(patch.refreshAlchemyChance() == true)
assert(m.label.text == "Chance   48")
assert(#logs == 0)
cfg.alchemyChanceRefreshEnabled = false
package.loaded["mwpluginpatches.patches.alchemyChanceRefresh"] = nil
registered = {}
local p2 = assert(loadfile([[@@MOD@@/patches/alchemyChanceRefresh.lua]]))()
assert(p2.init() == false and p2.isRegistered())
print("ok")
""")


def read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as f:
        return f.read()


def test_wired_into_main_mcm_config_and_docs():
    main = read(MOD, "main.lua")
    assert 'require("mwpluginpatches.patches.alchemyChanceRefresh")' in main
    assert "alchemyChanceRefresh.init()" in main
    assert 'id = "alchemyChanceRefreshEnabled"' in read(MOD, "mcm.lua")
    config = read(MOD, "config.lua")
    assert "alchemyChanceRefreshEnabled = config.isVisibleAlchemySuccessChanceInstalled()" in config
    assert "Visible Alchemy Success Chance/main.lua" in config
    assert "alchemyChanceRefresh" in read(ROOT, "docs", "MORE_INFO.md")
    assert "Visible Alchemy: Refresh Chance" in read(ROOT, "docs", "MWSUITE-README.md")
    assert "alchemyChanceRefresh" in read(ROOT, "docs", "dev", "CHANGELOG.md")
    assert "Visible Alchemy Success Chance" in read(ROOT, "lua tools", "mwpluginpatches-metadata.toml")


def test_files_are_utf8_lf_without_bom():
    for rel in ("patches/alchemyChanceRefresh.lua",):
        with open(os.path.join(MOD, rel), "rb") as f:
            data = f.read()
        assert not data.startswith(b"\xef\xbb\xbf") and b"\r\n" not in data
        data.decode("ascii")
