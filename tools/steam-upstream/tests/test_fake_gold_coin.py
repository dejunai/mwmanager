"""Replace the placed counterfeit with an owned miscellaneous item."""
import os
from pathlib import Path
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[1]
LUAJIT = Path(os.environ.get("MWMANAGER_LUAJIT", ROOT / "tools/luajit/luajit.exe"))
PATCH = ROOT / "lua tools/MWSE/mods/mwsuite/mwpluginpatches/patches/fakeGoldCoin.lua"


@pytest.mark.skipif(not LUAJIT.is_file(), reason="LuaJIT not available")
def test_fake_coin_avoids_currency_id_and_preserves_ownership(tmp_path):
    script = r"""
local handlers, queued, created = {}, {}, {}
local config = { enabled = true, fakeGoldCoinEnabled = true }
package.loaded["suitelog"] = { info = function() end }
package.loaded["mwpluginpatches.config"] = config
local coin = { objectType = 1, name = "Fake Gold Coin", mesh = "gold.nif", icon = "gold.tga", value = 1, weight = 0 }
local owner, requirement = {}, {}
local cell = { id = "Underground Velothi Mansion, Upper Level" }
local ref = { object = coin, cell = cell, position = {}, orientation = {}, scale = 1, stackSize = 1 }
function ref:disable() self.disabled = true; return true end
function cell:iterateReferences() return ipairs({ ref }) end
event = { register = function(name, fn) handlers[name] = fn end }
timer = { delayOneFrame = function(fn) queued[#queued + 1] = fn end }
mwse = { log = function() end }
tes3 = {
    event = { referenceActivated = "activated", loaded = "loaded" },
    objectType = { miscItem = 1 },
    isModActive = function(name) return name == "Quests for Clans and Vampire Legends.ESP" end,
    getObject = function(id) if id == "Gold_001_Fornicius_Elayne_U" then return coin end end,
    makeSafeObjectHandle = function(r)
        return { valid = function() return true end, getObject = function() return r end }
    end,
    getOwner = function(opts) assert(opts.reference == ref); return owner, requirement end,
    createObject = function(opts)
        assert(not opts.id:lower():match("^gold_"))
        assert(opts.name == coin.name and opts.mesh == coin.mesh and opts.icon == coin.icon)
        assert(opts.weight == coin.weight and opts.value == coin.value)
        return opts
    end,
    createReference = function(opts)
        assert(opts.position == ref.position and opts.orientation == ref.orientation and opts.cell == cell)
        if not tes3.creationAllowed then return nil end
        created[#created + 1] = opts
        return opts
    end,
    setOwner = function(opts)
        assert(opts.owner == owner and opts.requiredGlobal == requirement)
        opts.reference.owner = opts.owner
    end,
}
local patch = assert(loadfile([[PATCH_FILE]]))()
patch.init()
handlers.activated({ reference = { object = { id = "gold_001" }, cell = cell } })
assert(#queued == 0, "real gold is untouched")
config.fakeGoldCoinEnabled = false
handlers.activated({ reference = ref })
assert(#queued == 0)
config.fakeGoldCoinEnabled = true
handlers.activated({ reference = ref })
table.remove(queued, 1)()
assert(not ref.disabled and #created == 0, "creation failure preserves the original")
tes3.creationAllowed = true
handlers.activated({ reference = ref })
handlers.activated({ reference = ref })
for _, callback in ipairs(queued) do callback() end
assert(ref.disabled and #created == 1, "the original can only be replaced once")
assert(created[1].stackSize == ref.stackSize and created[1].owner == owner)
print("ok")
""".replace("PATCH_FILE", PATCH.as_posix())
    result = subprocess.run([str(LUAJIT), "-"], input=script, text=True,
                            capture_output=True, cwd=tmp_path, timeout=30)
    assert result.returncode == 0 and result.stdout.strip() == "ok", result.stderr
