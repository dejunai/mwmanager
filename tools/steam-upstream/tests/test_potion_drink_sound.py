"""mwpluginpatches: potion drinking sound (patches/potionDrinkSound.lua).

Drinking a potion from the inventory paper doll, inventory use, or a quick key
plays a gulp from Character Sound Overhaul or Impact Sounds when those files
are present, or the game's Drink sound if they are not. Consume-and-alchemy
is claimed on playItemSound at priority 1000 so CSO and Impact Sounds do not
play the pickup/put-down clink. A following addSound Drink is blocked so the
gulp is not doubled. Ingredients, pickup, and drop are left alone.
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
local handlers, logs, plays, files, frame, lastOwnDrink = {}, {}, {}, {}, nil, nil
event = {
  register = function(name, fn, opts)
    local n = tostring(name)
    handlers[n] = handlers[n] or {}
    handlers[n][#handlers[n] + 1] = { fn = fn, priority = (opts and opts.priority) or 0 }
  end,
}
function fire(name, e)
  e = e or {}
  local list = handlers[tostring(name)] or {}
  table.sort(list, function(a, b) return a.priority > b.priority end)
  for _, rec in ipairs(list) do
    rec.fn(e)
    if e.claim then break end
  end
  return e
end
mwse = { log = function(fmt, ...) logs[#logs + 1] = string.format(fmt, ...) end, loadConfig = function() return nil end }
tes3 = {
  event = setmetatable({}, { __index = function(_, k) return k end }),
  objectType = { alchemy = 4, ingredient = 5 },
  itemSoundState = { up = 0, down = 1, direct = 2, consume = 3 },
  player = { id = "player" },
  isModActive = function() return false end,
  isInitialized = function() return false end,
  findGlobal = function() return nil end,
  getObject = function() return nil end,
  getScript = function() return nil end,
  getSound = function() return nil end,
  findDialogue = function() return nil end,
  getFileExists = function(path) return files[path] == true end,
  playSound = function(p)
    plays[#plays + 1] = p
    if p.sound == "Drink" then
      lastOwnDrink = fire("addSound", { sound = "Drink" })
    end
  end,
}
setmetatable(tes3, { __index = function() return function() return nil end end })
timer = { delayOneFrame = function(fn) frame = fn end }
package.path = [[SUITE/?.lua;]] .. package.path
lfs = { fileexists = function() return false end }

local function check(ok, what) if not ok then error(what, 2) end end
local potion = { objectType = tes3.objectType.alchemy, id = "p_restore_health_e" }
local food = { objectType = tes3.objectType.ingredient, id = "ingred_bread_01" }

package.loaded["mwpluginpatches.config"] = nil
package.loaded["mwpluginpatches.patches.potionDrinkSound"] = nil
local cfg = require("mwpluginpatches.config")
check(cfg.potionDrinkSoundEnabled == true, "default on even with no sound overhaul")
cfg.enabled = true

local patch = require("mwpluginpatches.patches.potionDrinkSound")
check(patch.ITEM_SOUND_PRIORITY == 1000, "priority is above CSO and Impact Sounds")
check(patch.init() == true, "init with master switch on")
check(patch.init() == true, "init is idempotent")
check(handlers["playItemSound"] and handlers["playItemSound"][1].priority == 1000, "playItemSound registered at 1000")
check(handlers["addSound"] and handlers["addSound"][1].priority == 1000, "addSound registered at 1000")

-- no gulp files: fallback to Drink; own playSound Drink is not blocked
plays = {}
local e = fire("playItemSound", { item = potion, state = tes3.itemSoundState.consume, reference = tes3.player })
check(e.block == true and e.claim == true, "consume alchemy is blocked and claimed")
check(#plays == 1 and plays[1].sound == "Drink" and plays[1].reference == tes3.player, "fallback is Drink")
check(lastOwnDrink == nil or lastOwnDrink.block == nil, "own Drink addSound during playSound was allowed")
local later = fire("addSound", { sound = "Drink" })
check(later.block == true and later.claim == true, "engine Drink after consume is blocked")
if frame then frame() end
local after = fire("addSound", { sound = "Drink" })
check(after.block == nil, "Drink is not blocked on the next frame")

-- pickup and drop are left alone
plays = {}
local up = fire("playItemSound", { item = potion, state = tes3.itemSoundState.up, reference = tes3.player })
check(up.block == nil and up.claim == nil and #plays == 0, "pickup is left alone")
local down = fire("playItemSound", { item = potion, state = tes3.itemSoundState.down, reference = tes3.player })
check(down.block == nil and down.claim == nil and #plays == 0, "drop is left alone")

-- ingredients are left alone even on consume
plays = {}
local eat = fire("playItemSound", { item = food, state = tes3.itemSoundState.consume, reference = tes3.player })
check(eat.block == nil and eat.claim == nil and #plays == 0, "ingredient consume is left alone")

-- CSO-only gulp
files["Sound\\CSO\\items\\potions\\us\\1.wav"] = true
files["Sound\\CSO\\items\\potions\\us\\2.wav"] = true
check(patch.hasGulpSamples() == true, "CSO us files count as gulp samples")
local found = patch.collectGulpPaths()
check(#found == 2, "both CSO us files are collected")
plays = {}
e = fire("playItemSound", { item = potion, state = 3, reference = tes3.player })
check(e.block == true and e.claim == true, "claimed when CSO samples exist")
check(#plays == 1 and plays[1].soundPath ~= nil and plays[1].sound == nil, "plays a gulp path, not Drink")
check(plays[1].soundPath == patch.playPath(found[1]) or plays[1].soundPath == patch.playPath(found[2]), "gulp is one of the CSO files")
check(plays[1].soundPath:sub(1, 6):lower() ~= "sound\\", "soundPath starts in Data Files/Sound: no Sound prefix")
check(plays[1].soundPath:find("^CSO\\items\\potions\\us\\%d%.wav$") ~= nil, "soundPath keeps the folder and the .wav")
local snd = newproxy(true)   -- the game passes a tes3sound userdata, not a table
getmetatable(snd).__index = { id = "Drink" }
local dbl = fire("addSound", { sound = snd })
check(dbl.block == true, "addSound Drink tes3sound is blocked after a gulp")
if frame then frame() end

-- Impact Sounds only
files["Sound\\CSO\\items\\potions\\us\\1.wav"] = nil
files["Sound\\CSO\\items\\potions\\us\\2.wav"] = nil
files["Sound\\4NM\\PotionDrink\\itm_potionuse_01.wav"] = true
found = patch.collectGulpPaths()
check(#found == 1 and found[1]:find("PotionDrink", 1, true), "Impact Sounds gulp is collected")
plays = {}
e = fire("playItemSound", { item = potion, state = tes3.itemSoundState.consume })
check(#plays == 1 and plays[1].soundPath == "4NM\\PotionDrink\\itm_potionuse_01.wav", "plays the Impact Sounds gulp")
check(plays[1].reference == tes3.player, "defaults reference to the player")
if frame then frame() end

-- both packs present: any of the four files is valid
files["Sound\\4NM\\PotionDrink\\itm_potionuse_02.wav"] = true
files["Sound\\CSO\\items\\potions\\us\\1.wav"] = true
files["Sound\\CSO\\items\\potions\\us\\2.wav"] = true
found = patch.collectGulpPaths()
check(#found == 4, "all four gulp files are pooled")
plays = {}
e = fire("playItemSound", { item = potion, state = tes3.itemSoundState.consume, reference = tes3.player })
local okPath = false
for _, p in ipairs(found) do if plays[1] and plays[1].soundPath == patch.playPath(p) then okPath = true end end
check(#plays == 1 and okPath, "random gulp is one of the present files")
if frame then frame() end

-- toggle off: no intercept
cfg.potionDrinkSoundEnabled = false
plays = {}
e = fire("playItemSound", { item = potion, state = tes3.itemSoundState.consume, reference = tes3.player })
check(e.block == nil and #plays == 0, "toggle off leaves consume alone")
cfg.potionDrinkSoundEnabled = true

-- lfs fallback when tes3.getFileExists is missing
local savedExists = tes3.getFileExists
tes3.getFileExists = nil
lfs.fileexists = function(path)
  return path == "Data Files/Sound/4NM/PotionDrink/itm_potionuse_01.wav"
end
check(patch.fileExists("Sound\\4NM\\PotionDrink\\itm_potionuse_01.wav") == true, "lfs Data Files path is accepted")
tes3.getFileExists = savedExists

print("ok")
"""

def test_potion_drink_sound(tmp_path):
    script = BOOT.replace("SUITE", SUITE)
    out = subprocess.run([LUAJIT, "-"], input=script, capture_output=True, text=True, cwd=str(tmp_path), timeout=60)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr


def test_wired_into_main_mcm_and_metadata():
    def read(*parts):
        with open(os.path.join(*parts), encoding="utf-8") as f:
            return f.read()
    main = read(MOD, "main.lua")
    assert 'require("mwpluginpatches.patches.potionDrinkSound")' in main
    assert "potionDrinkSound" in main
    assert "ITEM_SOUND_PRIORITY" in read(MOD, "patches", "potionDrinkSound.lua") or "1000" in read(MOD, "patches", "potionDrinkSound.lua")
    assert 'id = "potionDrinkSoundEnabled"' in read(MOD, "mcm.lua")
    assert "potionDrinkSoundEnabled = true" in read(MOD, "config.lua")
    assert "Gameplay" in read(MOD, "mcm.lua")
    meta = read(ROOT, "lua tools", "mwpluginpatches-metadata.toml")
    assert "Drinking a potion" in meta
    assert "potionDrinkSound" in read(ROOT, "docs", "MORE_INFO.md")


def test_files_are_utf8_lf_without_bom():
    for rel in ("patches/potionDrinkSound.lua", "config.lua", "main.lua", "mcm.lua"):
        with open(os.path.join(MOD, rel), "rb") as f:
            data = f.read()
        assert not data.startswith(b"\xef\xbb\xbf") and b"\r\n" not in data, rel
        data.decode("utf-8")
    for rel in (os.path.join(ROOT, "lua tools", "mwpluginpatches-metadata.toml"),
                os.path.join(ROOT, "docs", "MORE_INFO.md"),
                os.path.join(ROOT, "tests", "test_potion_drink_sound.py")):
        with open(rel, "rb") as f:
            data = f.read()
        assert not data.startswith(b"\xef\xbb\xbf") and b"\r\n" not in data, rel


def test_luajit_loadfile_patch():
    path = os.path.join(MOD, "patches", "potionDrinkSound.lua")
    out = subprocess.run([LUAJIT, "-e", "assert(loadfile([[%s]]))" % path.replace("\\", "/")],
                         capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stdout + out.stderr
