"""mwpluginpatches: Keep This sale-block intercept (patches/keepThisSale.lua).

Keep This's own barterOffer hook misses marked items when the offer tile's charge or
condition does not match the stored mark exactly. This intercept does not edit Keep This:
it reads tes3.player.data.KeepThis_markedItems, honours Keep This's MCM, blocks a
barterOffer that already includes a marked item, and stops marked player-inventory tiles
being clicked into the offer. Merchant-side tiles and items being bought are left alone.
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
local logs, boxes, handlers, barterOpen = {}, {}, {}, true
local function key(name, options)
  local prio = type(options) == "table" and options.priority or 0
  return tostring(name), prio
end
event = {
  register = function(name, fn, options)
    local n = tostring(name)
    handlers[n] = handlers[n] or {}
    handlers[n][#handlers[n] + 1] = { fn = fn, priority = type(options) == "table" and options.priority or 0 }
  end,
  registered = handlers,
}
mwse = { log = function(fmt, ...) logs[#logs + 1] = string.format(fmt, ...) end,
  Logger = { new = function() return { outputFile = true, info = function(_, ...) mwse.log(...) end } end },
         loadConfig = function() return nil end }
function logged(text) for _, l in ipairs(logs) do if l:find(text, 1, true) then return true end end return false end
tes3 = { event = setmetatable({}, { __index = function(_, k) return k end }), player = { data = {} },
         messageBox = function(fmt, ...) boxes[#boxes + 1] = string.format(fmt, ...) end,
         isModActive = function() return false end, isInitialized = function() return false end,
         findGlobal = function() return nil end, getScript = function() return nil end,
         getObject = function() return nil end, findDialogue = function() return nil end }
tes3ui = { findMenu = function(name) if barterOpen and name == "MenuBarter" then return { name = "MenuBarter" } end end }
function setBarterOpen(v) barterOpen = v and true or false end
function lastBox() return boxes[#boxes] end
function boxesCount() return #boxes end
function clearBoxes() boxes = {} end

local function element(name)
  local el = { name = name, befores = {}, children = {} }
  function el:registerBefore(ev, fn)
    self.befores[ev] = self.befores[ev] or {}
    self.befores[ev][#self.befores[ev] + 1] = fn
  end
  function el:findChild(childName)
    return self.children[childName]
  end
  function el:click()
    for _, fn in ipairs(self.befores.mouseClick or {}) do
      local r = fn({ source = self })
      if r == false then return false end
    end
    return true
  end
  return el
end
function makeTile(name)
  return element(name)
end

keepCfg = { enabled = true, preventSelling = true, showMessages = true }
package.preload["KeepThis.config"] = function() return { config = keepCfg } end
package.path = [[SUITE/?.lua;]] .. package.path
lfs = { fileexists = function(path)
  return path:gsub("\\", "/") == "Data Files/MWSE/mods/KeepThis/main.lua"
end }
package.loaded["mwpluginpatches.config"] = nil
local cfg = require("mwpluginpatches.config")
cfg.enabled = true
cfg.keepThisSaleEnabled = true
assert(cfg.isKeepThisInstalled() == true, "Keep This should be detected")
local patch = require("mwpluginpatches.patches.keepThisSale")
assert(patch.init() == true, "init should start")
assert(event.registered.barterOffer and event.registered.barterOffer[1].priority == 100, "barterOffer priority 100")
assert(logged("marked items stay out of the barter offer"), "init log")

local function mark(tbl)
  tes3.player.data[patch.DATA_KEY] = tbl
end
local function sword(id, name) return { id = id or "iron longsword", name = name or "Iron Longsword" } end
local function soulgem(id, soul)
  return { id = id or "misc_soulgem_grand", name = "Grand Soul Gem" }, { soul = soul and { id = soul } or nil }
end

-- 1. base-id mark, and a fingerprint with different charge/condition still matches
mark({ ["iron longsword"] = true })
assert(patch.isMarked(sword(), nil) == true, "bare id mark")
mark({ ["iron longsword|charge:1.000000|condition:400"] = true })
assert(patch.isMarked(sword(), { charge = 0, condition = 600 }) == true, "charge and condition are ignored")
assert(patch.isMarked({ id = "steel longsword", name = "Steel Longsword" }, nil) == false, "other id is not marked")

-- 2. soul compared only when both the key and the item have one
mark({ ["misc_soulgem_grand|soul:golden saint|charge:0.000000"] = true })
local gem, data = soulgem(nil, "golden saint")
assert(patch.isMarked(gem, data) == true, "same soul matches")
gem, data = soulgem(nil, "ancestor ghost")
assert(patch.isMarked(gem, data) == false, "different soul does not match")
gem, data = soulgem(nil, nil)
assert(patch.isMarked(gem, data) == true, "item without a soul still matches a souled key")
mark({ ["misc_soulgem_grand|charge:0.000000|condition:0"] = true })
gem, data = soulgem(nil, "golden saint")
assert(patch.isMarked(gem, data) == true, "souled item matches a key with no soul")

-- 3. barterOffer blocks a marked item already in the offer
mark({ ["iron longsword|charge:9.000000|condition:1"] = true })
clearBoxes()
local e = { success = true, selling = { { item = sword(), itemData = { charge = 0, condition = 600 } } } }
local blocked = patch.onBarterOffer(e)
assert(blocked == false and e.block == true and e.success == false, "offer is blocked")
assert(lastBox() == "Keep This\nIron Longsword is marked. Remove it from the offer first.", "offer message")

-- 4. an unmarked offer, or an empty selling list, is left alone
clearBoxes()
e = { success = true, selling = { { item = { id = "ingred_bread_01", name = "Bread" } } } }
assert(patch.onBarterOffer(e) == nil and e.block == nil and e.success == true and boxesCount() == 0, "unmarked offer")
e = { success = true, selling = {} }
assert(patch.onBarterOffer(e) == nil and e.success == true, "empty selling")

-- 5. Keep This MCM: preventSelling / enabled / showMessages
keepCfg.preventSelling = false
clearBoxes()
e = { success = true, selling = { { item = sword(), itemData = { charge = 0 } } } }
assert(patch.onBarterOffer(e) == nil and e.block == nil and e.success == true, "preventSelling off")
keepCfg.preventSelling = true
keepCfg.enabled = false
assert(patch.onBarterOffer(e) == nil and e.success == true, "Keep This disabled")
keepCfg.enabled = true
keepCfg.showMessages = false
clearBoxes()
blocked = patch.onBarterOffer(e)
assert(blocked == false and e.block == true and boxesCount() == 0, "blocked with messages off")
keepCfg.showMessages = true

-- 6. player inventory tile click is blocked; merchant-side and buy-back are not
local inv = { name = "MenuInventory" }
local barter = { name = "MenuBarter" }
local playerTile = makeTile("player")
local playerIcon = makeTile("itemTile_icon")
playerIcon.parent = playerTile
playerTile.children["itemTile_icon"] = playerIcon
patch.onItemTileUpdated({
  element = playerTile, item = sword(), itemData = { charge = 0, condition = 600 },
  menu = inv, tile = { isBartered = false },
})
clearBoxes()
assert(playerTile:click() == false, "adding a marked item to the offer is blocked")
assert(lastBox():find("Iron Longsword", 1, true), "tile-click message")
clearBoxes()
assert(playerIcon:click() == false, "the icon click is blocked too")

local bought = makeTile("bought")
patch.onItemTileUpdated({
  element = bought, item = sword(), itemData = nil, menu = inv, tile = { isBartered = true },
})
clearBoxes()
assert(bought:click() == true and boxesCount() == 0, "buying / buy-back is not blocked")

local merchant = makeTile("merchant")
patch.onItemTileUpdated({
  element = merchant, item = sword(), itemData = nil, menu = barter, tile = { isBartered = false },
})
assert(merchant:click() == true, "merchant stock is not blocked")

local offered = makeTile("offered")
patch.onItemTileUpdated({
  element = offered, item = sword(), itemData = nil, menu = barter, tile = { isBartered = true },
})
assert(offered:click() == true, "removing a sold item from the offer is not blocked")

setBarterOpen(false)
clearBoxes()
assert(playerTile:click() == true and boxesCount() == 0, "no block when the barter menu is closed")
setBarterOpen(true)

-- 7. our MCM off, or Keep This missing, does not start
package.loaded["mwpluginpatches.config"] = nil
package.loaded["mwpluginpatches.patches.keepThisSale"] = nil
lfs.fileexists = function() return false end
local off = require("mwpluginpatches.config")
assert(off.isKeepThisInstalled() == false and off.keepThisSaleEnabled == false, "default off when missing")

print("ok")
""".replace("SUITE", SUITE)


def test_keepthis_sale_guard(tmp_path):
    out = subprocess.run([LUAJIT, "-"], input=BOOT, capture_output=True, text=True, cwd=str(tmp_path), timeout=60)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr


def test_wired_into_main_mcm_and_metadata():
    def read(*parts):
        with open(os.path.join(*parts), encoding="utf-8") as f:
            return f.read()
    main = read(MOD, "main.lua")
    assert 'require("mwpluginpatches.patches.keepThisSale")' in main
    assert 'keepThisSale,' in main or 'keepThisSale }' in main
    assert 'id = "keepThisSaleEnabled"' in read(MOD, "mcm.lua")
    assert "Keep This" in read(ROOT, "lua tools", "mwpluginpatches-metadata.toml")
    assert "keepThisSale" in read(ROOT, "docs", "MORE_INFO.md")


def test_files_are_utf8_lf_without_bom():
    for rel in ("patches/keepThisSale.lua", "config.lua", "main.lua", "mcm.lua"):
        with open(os.path.join(MOD, rel), "rb") as f:
            data = f.read()
        assert not data.startswith(b"\xef\xbb\xbf") and b"\r\n" not in data, rel
        data.decode("utf-8")
    for rel in (os.path.join(ROOT, "lua tools", "mwpluginpatches-metadata.toml"),
                os.path.join(ROOT, "docs", "MORE_INFO.md")):
        with open(rel, "rb") as f:
            data = f.read()
        assert not data.startswith(b"\xef\xbb\xbf") and b"\r\n" not in data, rel
