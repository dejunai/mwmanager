"""mwpluginpatches transferUnequipGuard: while tes3.transferItem, removeItem or addItem changes what an actor wears, unequipped
handlers see no itemData (it can already be moved: Static Set Bonus crashed reading it); outside a transfer the
event is unchanged, and an error in the transfer still reaches the caller."""
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.path.join(ROOT, "tools", "luajit", "luajit.exe")
MODS = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite")

SCRIPT = r"""
package.path = [[MODS\?.lua;]] .. package.path
package.loaded["suitelog"] = { info = function() end }
package.loaded["mwpluginpatches.config"] = { enabled = true, transferUnequipGuardEnabled = true }
local handlers = {}
event = { register = function(name, fn, opt) handlers[#handlers + 1] = { name = name, fn = fn, opt = opt } end }
local seen, n = {}, 0
local function fire(e)
  for _, h in ipairs(handlers) do if h.name == "unequipped" then h.fn(e) end end
  n = n + 1; seen[n] = e.itemData or false
end
tes3 = { event = { unequipped = "unequipped" } }
function tes3.transferItem(p)
  if p.fail then error("boom") end
  fire({ item = p.item, itemData = "moved data" })   -- the engine unequips the worn piece mid-transfer
  return p.count
end
function tes3.removeItem(p)
  fire({ item = p.item, itemData = "freed data" })   -- a merchant restock removes a piece the merchant wears
  return p.count
end
function tes3.addItem(p)
  fire({ item = "worn boots", itemData = "freed data" })   -- adding to an actor re-equips: everything worn is unequipped
  return p.count
end
local guard = dofile([[MODS\mwpluginpatches\patches\transferUnequipGuard.lua]])
assert(guard.init() == true)
assert(handlers[1].opt.priority >= 1000000, "runs before every other handler")
fire({ item = "helm", itemData = "live data" })
assert(seen[1] == "live data", "outside a transfer the item data stays")
assert(tes3.transferItem({ item = "helm", count = 2 }) == 2, "the transfer's result comes back")
assert(seen[2] == false, "during a transfer no handler sees the item data")
local ok, err = pcall(tes3.transferItem, { fail = true })
assert(not ok and tostring(err):find("boom"), "an error still reaches the caller")
fire({ item = "helm", itemData = "live data" })
assert(seen[3] == "live data", "after a failed transfer the guard is off again")
assert(tes3.removeItem({ item = "cuirass", count = 1 }) == 1, "the removal's result comes back")
assert(seen[4] == false, "during a removal no handler sees the item data")
assert(tes3.addItem({ item = "drip sword", count = 1 }) == 1, "the addition's result comes back")
assert(seen[5] == false, "during an addition no handler sees the item data")
print("ok")
"""


@pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")
def test_transfer_unequip_guard():
    out = subprocess.run([LUAJIT, "-"], input=SCRIPT.replace("MODS", MODS), capture_output=True, text=True,
                         timeout=60)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stderr + out.stdout
