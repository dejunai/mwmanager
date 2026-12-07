"""mwpluginpatches: hide Barter when the speaker has no gold and no stock
(patches/emptyBarterHide.lua).

Some NPCs offer Barter with no barter gold and nothing the engine would
put in the buy list, so the menu opens empty. This intercept hides
the Barter button in that case, without editing third-party Lua. The
button belongs to the engine, so it is only hidden, never destroyed
(destroying it crashed ui_updateDialogueTopics on a missing element).
"""
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
MOD = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite", "mwpluginpatches").replace("\\", "/")
SUITE = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite").replace("\\", "/")
pytestmark = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")

BOOT = r"""
local handlers, logs, destroyed, destroyCalls, cellRefs = {}, {}, 0, 0, {}
event = {
  register = function(name, fn, opts)
    local n = tostring(name)
    handlers[n] = handlers[n] or {}
    for _, row in ipairs(handlers[n]) do if row.fn == fn then return end end
    handlers[n][#handlers[n] + 1] = { fn = fn, opts = opts }
  end,
}
function fire(name, e)
  e = e or {}
  for _, row in ipairs(handlers[tostring(name)] or {}) do row.fn(e) end
  return e
end
mwse = { log = function(fmt, ...) logs[#logs + 1] = string.format(fmt, ...) end, loadConfig = function() return nil end }
lfs = { fileexists = function() return false end }
tes3ui = { registerID = function(id) return id end }

local function iterateRefs(self, typ)
  local i, list = 0, self.refs or cellRefs
  return function()
    i = i + 1
    while list[i] do
      local ref = list[i]
      local obj = ref.object or ref.baseObject
      if typ == nil then return ref end
      local t = obj and obj.objectType
      if type(typ) == "table" and typ[1] == nil then
        if typ[t] then return ref end
      elseif type(typ) == "table" then
        for _, wanted in ipairs(typ) do if t == wanted then return ref end end
      elseif t == typ then
        return ref
      end
      i = i + 1
    end
  end
end

local OT = {
  npc = 1, creature = 2, container = 3, faction = 4,
  alchemy = 10, ammunition = 11, apparatus = 12, armor = 13, book = 14,
  clothing = 15, ingredient = 16, leveledItem = 17, light = 18,
  lockpick = 19, miscItem = 20, probe = 21, repairItem = 22, weapon = 23,
}

tes3 = {
  event = setmetatable({}, { __index = function(_, k) return k end }),
  objectType = OT,
  isModActive = function() return false end,
  isInitialized = function() return false end,
  findGlobal = function() return nil end,
  findDialogue = function() return nil end,
  getObject = function() return nil end,
  getSound = function() return nil end,
  getScript = function() return nil end,
  getOwner = function(p)
    return p and p.reference and p.reference.owner or nil
  end,
  checkMerchantTradesItem = function(p)
    local item, ref = p.item, p.reference
    if item and item.objectType == OT.leveledItem then LIST_ASKED = (LIST_ASKED or 0) + 1; error("Invalid item parameter provided: Can't be nil.") end
    local actor = ref and (ref.object or ref.baseObject or ref) or p.actor
    if actor and actor.tradesItemType and item and item.objectType then
      return actor:tradesItemType(item.objectType)
    end
    return true
  end,
  player = { cell = nil },
}

package.path = [[SUITE/?.lua;]] .. package.path

local function check(ok, what) if not ok then error(what, 2) end end

package.loaded["mwpluginpatches.config"] = nil
package.loaded["mwpluginpatches.patches.emptyBarterHide"] = nil
local cfg = require("mwpluginpatches.config")
check(cfg.emptyBarterHideEnabled == true, "default on, not gated on a plugin")
cfg.enabled = true

local patch = require("mwpluginpatches.patches.emptyBarterHide")
check(patch.BUTTON_ID == "MenuDialog_service_barter", "hooks the vanilla Barter button")
check(patch.init() == true, "init")
local rows = handlers["uiActivated"] or {}
check(#rows == 1, "one MenuDialog hook")
check(rows[1].opts and rows[1].opts.filter == "MenuDialog", "filtered to MenuDialog")
check(rows[1].opts.priority == patch.MENU_PRIORITY, "runs after the button exists")
check(patch.init() == true and #(handlers["uiActivated"] or {}) == 1, "init is once-only")

-- tes3.objectType names arrows and bolts "ammunition" (not "ammo"): they count as stock
check(patch.isItemType({ id = "iron arrow", objectType = OT.ammunition }), "ammunition is a sellable item type")
check(patch.ITEM_TYPES.ammo == nil, "no 'ammo' key: tes3.objectType has none")
local potion = { id = "p_restore_health_s", objectType = OT.alchemy, name = "Restore Health" }
local shirt = { id = "common_shirt_01", objectType = OT.clothing, name = "Common Shirt" }
local gold = { id = "gold_001", objectType = OT.miscItem, isGold = true, name = "Gold" }
local goldLoose = { id = "gold_100", objectType = OT.miscItem, name = "100 Gold" }
local boundSword = { id = "bound_longsword", objectType = OT.weapon, name = "Bound Longsword" }
local sword = { id = "iron longsword", objectType = OT.weapon, name = "Iron Longsword" }
local potion = { id = "p_restore_health_s", objectType = OT.alchemy, name = "Potion" }
local leveled = { id = "l_m_potion", objectType = OT.leveledItem, name = "Potion list", list = { { object = potion } } }

local function trader(opts)
  opts = opts or {}
  local actor = {
    id = opts.id or "saralis golmis",
    name = opts.name or "Saralis Golmis",
    inventory = opts.inventory or {},
    equipment = opts.equipment or {},
    barterGold = opts.baseGold,
    aiConfig = opts.aiConfig,
    isInstance = opts.isInstance,
    tradesItemType = function(_, typ)
      local allow = opts.trades or { [OT.alchemy] = true, [OT.clothing] = true, [OT.miscItem] = true, [OT.weapon] = true, [OT.leveledItem] = true }
      return allow[typ] == true
    end,
  }
  if opts.baseObject then actor.baseObject = opts.baseObject end
  local cell = {
    refs = opts.cellRefs or {},
    iterateReferences = iterateRefs,
  }
  local ref = { object = actor, baseObject = opts.baseObject or actor, cell = cell, id = actor.id }
  local mobile = {
    reference = ref,
    object = actor,
    barterGold = opts.gold,
    inventory = opts.mobileInventory,
    readiedWeapon = opts.readiedWeapon,
    readiedShield = opts.readiedShield,
    readiedAmmo = opts.readiedAmmo,
    readiedAmmoCount = opts.readiedAmmoCount,
  }
  tes3.player.cell = cell
  return mobile, actor, ref, cell
end

local function makeMenu(mobile, existing)
  local updates, hookFlag = {}, existing and existing.hookFlag or false
  local button = existing and existing.button or {
    visible = true,
    disabled = false,
    destroy = function(self)
      destroyed = destroyed + 1
      destroyCalls = destroyCalls + 1
      self.destroyed = true
      self.visible = false
    end,
  }
  if existing and existing.resetButton then
    button.destroyed = nil
    button.visible = true
    button.disabled = false
  end
  local menu = {
    findChild = function(_, id)
      if (id == "MenuDialog_service_barter") and not button.destroyed then return button end
    end,
    getPropertyObject = function(_, key)
      if key == "PartHyperText_actor" then return mobile end
    end,
    getPropertyBool = function(_, key) return hookFlag and key == patch.HOOK_PROPERTY end,
    setPropertyBool = function(_, key, value)
      if key == patch.HOOK_PROPERTY then hookFlag = value and true or false end
    end,
    registerAfter = function(_, ev, fn)
      check(ev == "update", "hooks menu update")
      updates[#updates + 1] = fn
    end,
    updateLayout = function(self) self.laidOut = true end,
    button = button,
    updates = updates,
    hookFlag = function() return hookFlag end,
  }
  return menu
end

local function hid(m) return m.button.visible == false and not m.button.destroyed end

-- Empty like Saralis: no gold, no stock, only (or no) equipped clothes.
local mobile = trader({ gold = 0, inventory = {}, equipment = { { object = shirt } } })
-- The shirt is not also sitting as an unequipped stack.
local menu = makeMenu(mobile)
destroyed = 0
fire("uiActivated", { element = menu })
check(hid(menu), "hides Barter when gold and stock are both zero")
check(destroyed == 0 and menu.button.destroyed ~= true, "the engine's Barter button is never destroyed")
check(menu.laidOut ~= true, "no updateLayout from this patch")
check(#menu.updates == 1, "update hook installed")
check(menu.hookFlag() == true, "update hook marked")

-- Gold but no items: keep Barter (the player can sell).
destroyed = 0
mobile = trader({ gold = 50, inventory = {} })
menu = makeMenu(mobile)
fire("uiActivated", { element = menu })
check(not hid(menu) and menu.button.visible == true, "keeps Barter when the merchant has gold but no stock")

-- Items but no gold: keep Barter (the player can buy).
destroyed = 0
mobile = trader({ gold = 0, inventory = { { object = potion, count = 3 } } })
menu = makeMenu(mobile)
fire("uiActivated", { element = menu })
check(not hid(menu), "keeps Barter when there is stock but no gold")

-- Both: keep.
destroyed = 0
mobile = trader({ gold = 10, inventory = { { object = potion, count = 1 } } })
menu = makeMenu(mobile)
fire("uiActivated", { element = menu })
check(not hid(menu), "keeps Barter when both gold and stock are present")

-- Equipped-only copy is not sold; extras beyond the equipped one are.
destroyed = 0
mobile = trader({
  gold = 0,
  inventory = { { object = shirt, count = 1 } },
  equipment = { { object = shirt } },
})
menu = makeMenu(mobile)
fire("uiActivated", { element = menu })
check(hid(menu), "hides Barter when the only item is equipped")

destroyed = 0
mobile = trader({
  gold = 0,
  inventory = { { object = shirt, count = 2 } },
  equipment = { { object = shirt } },
})
menu = makeMenu(mobile)
fire("uiActivated", { element = menu })
check(not hid(menu), "keeps Barter when an extra unequipped copy exists")

-- Gold coins are currency, not stock.
destroyed = 0
mobile = trader({ gold = 0, inventory = { { object = gold, count = 12 } } })
menu = makeMenu(mobile)
fire("uiActivated", { element = menu })
check(hid(menu), "gold_001 does not count as stock")

destroyed = 0
mobile = trader({ gold = 0, inventory = { { object = goldLoose, count = 1 } } })
menu = makeMenu(mobile)
fire("uiActivated", { element = menu })
check(hid(menu) and patch.isGoldItem(goldLoose) == true, "gold_100 does not count as stock")

-- Bound items are not bought.
destroyed = 0
mobile = trader({ gold = 0, inventory = { { object = boundSword, count = 1 } } })
menu = makeMenu(mobile)
fire("uiActivated", { element = menu })
check(hid(menu), "bound items do not count as stock")

-- A type the merchant does not trade is skipped.
destroyed = 0
mobile = trader({
  gold = 0,
  inventory = { { object = sword, count = 1 } },
  trades = { [OT.alchemy] = true },
})
menu = makeMenu(mobile)
fire("uiActivated", { element = menu })
check(hid(menu), "items of a type the merchant does not trade are skipped")

-- Sold-out restock slot (count 0) is not current stock.
destroyed = 0
mobile = trader({
  gold = 0,
  inventory = { { object = potion, count = 0 } },
  isInstance = true,
})
menu = makeMenu(mobile)
fire("uiActivated", { element = menu })
check(hid(menu), "a sold-out restock slot is not current stock")

-- Unopened (uninstanced) chest with a negative restock count is full stock.
destroyed = 0
local chestObj = { objectType = OT.container, inventory = { { object = potion, count = -5 } }, isInstance = false }
local chestRef = { object = chestObj, owner = { id = "saralis golmis" } }
mobile = trader({ gold = 0, inventory = {}, cellRefs = { chestRef } })
menu = makeMenu(mobile)
fire("uiActivated", { element = menu })
check(not hid(menu), "an unopened owned chest with restock counts as stock")

-- Instanced owned chest that is empty does not count; same-cell only.
destroyed = 0
local emptyChest = { objectType = OT.container, inventory = { { object = potion, count = 0 } }, isInstance = true }
chestRef = { object = emptyChest, owner = { id = "saralis golmis" } }
mobile = trader({ gold = 0, inventory = {}, cellRefs = { chestRef } })
menu = makeMenu(mobile)
fire("uiActivated", { element = menu })
check(hid(menu), "an empty instanced owned chest is not stock")

-- A chest in another cell is ignored.
destroyed = 0
local otherChestObj = { objectType = OT.container, inventory = { { object = potion, count = 4 } }, isInstance = true }
local foreign = { object = otherChestObj, owner = { id = "saralis golmis" }, foreign = true }
mobile = trader({ gold = 0, inventory = {}, cellRefs = {} })
-- The foreign chest is not in this cell's refs.
menu = makeMenu(mobile)
fire("uiActivated", { element = menu })
check(hid(menu), "stock in another cell does not keep Barter")

-- Faction-owned container is not this merchant's stock.
destroyed = 0
local facChest = {
  objectType = OT.container,
  inventory = { { object = potion, count = 4 } },
  isInstance = true,
}
chestRef = { object = facChest, owner = { id = "hlaalu", objectType = OT.faction, isFaction = true } }
mobile = trader({ gold = 0, inventory = {}, cellRefs = { chestRef } })
menu = makeMenu(mobile)
fire("uiActivated", { element = menu })
check(hid(menu), "a faction-owned container is not this merchant's stock")

-- A loose owned item in the same cell counts.
destroyed = 0
local loose = { object = potion, owner = { id = "saralis golmis" }, count = 1 }
mobile = trader({ gold = 0, inventory = {}, cellRefs = { loose } })
menu = makeMenu(mobile)
fire("uiActivated", { element = menu })
check(not hid(menu), "a loose owned item in the same cell counts as stock")

-- A leveled item in current inventory counts (unresolved merchant stock).
destroyed = 0
mobile = trader({ gold = 0, inventory = { { object = leveled, count = 1 } } })
menu = makeMenu(mobile)
fire("uiActivated", { element = menu })
check(not hid(menu), "a leveled item counts as current stock")

-- The engine takes real items only. Keep Barter if any entry can be sold.
destroyed = 0
mobile = trader({ gold = 0, inventory = { { object = leveled, count = 1 } }, trades = { [OT.clothing] = true } })
menu = makeMenu(mobile)
fire("uiActivated", { element = menu })
check(hid(menu), "a leveled list of potions is no stock for a merchant who trades no potions")
local stock = { objectType = OT.leveledItem, list = { { object = potion }, { object = leveled } } }
stock.list[2].object = { objectType = OT.leveledItem, list = { { object = { id = "robe", objectType = OT.clothing } } } }
mobile = trader({ gold = 0, inventory = { { object = stock, count = 1 } }, trades = { [OT.clothing] = true } })
menu = makeMenu(mobile)
fire("uiActivated", { element = menu })
check(not hid(menu), "a later nested tradeable entry keeps Barter visible")
check(LIST_ASKED == nil, "the engine is never asked about a leveled list (it logs an error each time)")

-- Nil gold is not treated as zero: keep Barter.
destroyed = 0
mobile = trader({ gold = nil, inventory = {} })
menu = makeMenu(mobile)
fire("uiActivated", { element = menu })
check(not hid(menu), "missing barterGold does not hide Barter")

-- Toggle off leaves the button.
cfg.emptyBarterHideEnabled = false
destroyed = 0
mobile = trader({ gold = 0, inventory = {} })
menu = makeMenu(mobile)
fire("uiActivated", { element = menu })
check(not hid(menu) and #menu.updates == 0, "toggle off leaves the Barter button alone")
cfg.emptyBarterHideEnabled = true

-- The decision is made once per activation; later updates of the same
-- menu use it without scanning stock again.
mobile = trader({ gold = 20, inventory = {} })
menu = makeMenu(mobile)
local scans0 = patch.scans
fire("uiActivated", { element = menu })
check(not hid(menu), "button kept while the merchant still has gold")
check(patch.scans == scans0 + 1, "one stock check on activation")
check(#menu.updates == 1, "update hook is in place")
mobile.barterGold = 0
menu.updates[1]()
menu.updates[1]()
check(not hid(menu), "updates in the same activation keep the cached decision")
check(patch.scans == scans0 + 1, "updates do not scan stock again")
-- A new activation (dialogue reopened or returned to) decides again.
fire("uiActivated", { element = menu })
check(hid(menu), "a new activation hides Barter once gold and stock are both zero")
check(patch.scans == scans0 + 2, "one more stock check for the new activation")
-- The engine shows the button again while rebuilding topics; the update
-- hook re-hides it from the cached decision, without destroying it.
menu.button.visible = true
menu.updates[1]()
check(hid(menu), "the update hook re-hides the button the engine showed again")
check(patch.scans == scans0 + 2, "re-hiding uses the cached decision")
check(patch.currentDecision() and patch.currentDecision().hide == true, "decision cached as hide")

-- NPCs that do not offer Barter are never touched.
local scans1 = patch.scans
mobile = trader({ gold = 0, inventory = {}, aiConfig = {
  bartersAlchemy = false, bartersApparatus = false, bartersArmor = false, bartersBooks = false,
  bartersClothing = false, bartersEnchantedItems = false, bartersIngredients = false,
  bartersLights = false, bartersLockpicks = false, bartersMiscItems = false, bartersProbes = false,
  bartersRepairTools = false, bartersWeapons = false, merchantFlags = 0x4000,
} })
menu = makeMenu(mobile)
fire("uiActivated", { element = menu })
menu.updates[1]()
check(menu.button.visible == true and not menu.button.destroyed, "a non-barter NPC's button is left alone")
check(patch.scans == scans1, "no stock scan for an NPC that does not barter")
check(patch.offersBarter(mobile, menu.button) == false, "AI config without barter flags is not barter")

-- Only merchantFlags readable: training only (0x4000) is not barter, potions (0x2000) is.
mobile = trader({ gold = 0, inventory = {}, aiConfig = { merchantFlags = 0x4000 } })
check(patch.aiOffersBarter(mobile) == false, "training-only merchant flags are not barter")
mobile = trader({ gold = 0, inventory = {}, aiConfig = { merchantFlags = 0x2000 } })
check(patch.aiOffersBarter(mobile) == true, "potion merchant flags are barter")
menu = makeMenu(mobile)
fire("uiActivated", { element = menu })
check(hid(menu), "a barter NPC with no gold and no stock is hidden")

-- AI config offering barter decides even when the engine has the button hidden for now.
mobile = trader({ gold = 0, inventory = {}, aiConfig = { bartersAlchemy = true } })
menu = makeMenu(mobile)
menu.button.visible = false
fire("uiActivated", { element = menu })
check(patch.currentDecision().hide == true, "AI barter flags decide when they can be read")

-- No AI config readable and the button already hidden by the engine: untouched, no scan.
local scans2 = patch.scans
mobile = trader({ gold = 0, inventory = {} })
menu = makeMenu(mobile)
menu.button.visible = false
fire("uiActivated", { element = menu })
check(patch.scans == scans2 and patch.currentDecision().hide == false, "a hidden button with no AI config is not treated as barter")

-- A second update does not hook twice.
local hooksBefore = #menu.updates
fire("uiActivated", { element = menu })
check(#menu.updates == hooksBefore, "the update hook is not registered twice")

-- Nil-safe on a half-built menu.
patch.onMenuDialog(nil)
patch.onMenuDialog({})
patch.onMenuDialog({ element = { findChild = function() return nil end } })
check(patch.shouldHideBarter(nil) == false, "nil speaker does not hide")
check(patch.hasSellableItems(nil) == false, "nil speaker has no stock")

-- Use the instance inventory, not a restocking base, for current stock.
destroyed = 0
local base = { inventory = { { object = potion, count = -5 } }, isInstance = false }
mobile = trader({
  gold = 0,
  inventory = { { object = potion, count = 0 } },
  isInstance = true,
  baseObject = base,
})
menu = makeMenu(mobile)
fire("uiActivated", { element = menu })
check(hid(menu), "sold-out instance stock is used instead of the base restock amount")

-- A topic click rebuilds the menu: the engine shows and lays out the button, then the update
-- hook hides it. Without a fresh layout it stays drawn but dead (Dej, 5:36 PM PT), so one layout
-- is asked for on the next frame, never from inside the update itself.
local frames = {}
timer = { real = 1, delayOneFrame = function(fn, kind) frames[#frames + 1] = { fn = fn, kind = kind } end }
local openMenu
tes3ui.findMenu = function(id) if id == "MenuDialog" then return openMenu end end
mobile = trader({ gold = 0, inventory = {} , aiConfig = { bartersAlchemy = true } })
menu = makeMenu(mobile)
openMenu = menu
fire("uiActivated", { element = menu })
check(hid(menu), "hidden on open")
local function runFrames()
  local now = frames
  frames = {}
  for _, f in ipairs(now) do f.fn() end
end
runFrames()
local layouts0 = patch.layouts
menu.laidOut = nil
-- topic click: the engine shows it again, then fires update
menu.button.visible = true
menu.updates[1]()
check(hid(menu), "re-hidden after the topic refresh")
check(menu.laidOut ~= true, "no layout from inside the engine's update")
check(#frames == 1 and frames[1].kind == timer.real, "one real-time next-frame layout requested")
menu.button.visible = true
menu.updates[1]()
check(#frames == 1, "only one layout pending at a time")
runFrames()
check(menu.laidOut == true and patch.layouts == layouts0 + 1, "the menu is laid out on the next frame")
-- the layout fires update again: already hidden, so nothing more is asked for
menu.updates[1]()
check(#frames == 0, "a layout that finds the button hidden asks for nothing more")
-- several refreshes in a row each stay hidden
for _ = 1, 3 do
  menu.button.visible = true
  menu.updates[1]()
  runFrames()
  check(hid(menu), "stays hidden across every refresh")
end
-- dialogue closed before the frame: no layout on a dead menu
menu.laidOut = nil
menu.button.visible = true
menu.updates[1]()
openMenu = nil
runFrames()
check(menu.laidOut ~= true, "no layout once the dialogue menu has closed")
-- a merchant who keeps Barter never gets a layout request
mobile = trader({ gold = 50, inventory = {}, aiConfig = { bartersAlchemy = true } })
menu = makeMenu(mobile)
openMenu = menu
fire("uiActivated", { element = menu })
menu.updates[1]()
check(not hid(menu) and #frames == 0, "Barter kept: no layout requested")
timer = nil
tes3ui.findMenu = nil

local src = assert(io.open([[MOD/patches/emptyBarterHide.lua]], "r")):read("*a")
check(not src:find("simulate", 1, true), "no per-frame simulate handler")
check(src:find("MenuDialog_service_barter", 1, true), "targets the vanilla Barter button")
check(src:find("barterGold", 1, true) and src:find("getOwner", 1, true), "uses barter gold and owned containers")
check(src:find("registerAfter", 1, true) and src:find("update", 1, true), "rechecks on a dialogue update")
check(src:find("emptyBarterHideEnabled", 1, true), "respects the MCM toggle")
check(not src:find(":destroy(", 1, true), "never destroys the button")
check(src:find("delayOneFrame", 1, true), "the only layout is deferred to the next frame")
check(destroyCalls == 0, "destroy was never called in any case")

print("ok")
"""


def test_empty_barter_hide(tmp_path):
    script = BOOT.replace("SUITE", SUITE).replace("MOD", MOD)
    out = subprocess.run([LUAJIT, "-"], input=script, capture_output=True, text=True, cwd=str(tmp_path), timeout=60)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr


def test_wired_into_main_mcm_and_metadata():
    def read(*parts):
        with open(os.path.join(*parts), encoding="utf-8") as f:
            return f.read()
    main = read(MOD, "main.lua")
    before, after = main.split("local function onInitialized", 1)
    assert 'require("mwpluginpatches.patches.emptyBarterHide")' in before
    assert "emptyBarterHide.init" in after
    early_loop = before.split("for _, patch in ipairs", 1)[1]
    assert "emptyBarterHide" not in early_loop
    mcm = read(MOD, "mcm.lua")
    assert 'id = "emptyBarterHideEnabled"' in mcm
    assert "Barter" in mcm
    assert "emptyBarterHideEnabled = true" in read(MOD, "config.lua")
    meta = read(ROOT, "lua tools", "mwpluginpatches-metadata.toml")
    assert "emptyBarterHide" in meta or "no barter gold" in meta
    more = read(ROOT, "docs", "MORE_INFO.md")
    assert "emptyBarterHide" in more


def test_files_are_utf8_lf_without_bom():
    for rel in ("patches/emptyBarterHide.lua", "config.lua", "main.lua", "mcm.lua"):
        with open(os.path.join(MOD, rel), "rb") as f:
            data = f.read()
        assert not data.startswith(b"\xef\xbb\xbf") and b"\r\n" not in data, rel
        data.decode("utf-8")
    for rel in (os.path.join(ROOT, "lua tools", "mwpluginpatches-metadata.toml"),
                os.path.join(ROOT, "docs", "MORE_INFO.md"),
                os.path.join(ROOT, "tests", "test_empty_barter_hide.py")):
        with open(rel, "rb") as f:
            data = f.read()
        assert not data.startswith(b"\xef\xbb\xbf") and b"\r\n" not in data, rel


def test_luajit_loadfile_patch():
    path = os.path.join(MOD, "patches", "emptyBarterHide.lua")
    out = subprocess.run([LUAJIT, "-e", "assert(loadfile([[%s]]))" % path.replace("\\", "/")],
                         capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stdout + out.stderr
