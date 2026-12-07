"""mwpluginpatches: AFFresh Warehouse Shipping Log aliases (patches/affreshShippingLog.lua).

Raflod's fetch-a-book quest only accepts bk_Warehouse_log. Books named exactly
Warehouse Shipping Log under another id (AM_Warehouse_log) are converted to that
id and counted together, including the two-copy bonus.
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
local handlers, inventory, stage, logs, mods = {}, {}, 0, {}, { ["AFFresh.esm"] = true }
event = {
  register = function(name, fn)
    local n = tostring(name)
    handlers[n] = handlers[n] or {}
    handlers[n][#handlers[n] + 1] = fn
  end,
  unregister = function(name, fn)
    local list = handlers[tostring(name)] or {}
    for i = #list, 1, -1 do if list[i] == fn then table.remove(list, i) end end
  end,
}
function fire(name, e)
  e = e or {}
  for _, fn in ipairs(handlers[tostring(name)] or {}) do fn(e) end
  return e
end
mwse = { log = function() error("routine shipping log messages must stay out of MWSE.log") end,
  Logger = { new = function()
    return { outputFile = true, info = function(_, fmt, ...) logs[#logs + 1] = string.format(fmt, ...) end }
  end }, loadConfig = function() return nil end }
local books = {
  { id = "bk_Warehouse_log", name = "Warehouse Shipping Log" },
  { id = "AM_Warehouse_log", name = "Warehouse Shipping Log" },
  { id = "T_BkGen_ShippingLog_02", name = "Shipping Log" },
}
local function countOf(id)
  local key = tostring(id):lower()
  local n = 0
  for k, v in pairs(inventory) do if k:lower() == key then n = n + (v or 0) end end
  return n
end
tes3 = {
  event = setmetatable({}, { __index = function(_, k) return k end }),
  objectType = { book = "book" },
  player = {},
  isModActive = function(name) return mods[name] == true end,
  findDialogue = function() return { id = "fetch a book" } end,
  getJournalIndex = function() return stage end,
  iterateObjects = function(typ)
    local i = 0
    return function()
      if typ ~= "book" then return nil end
      i = i + 1
      return books[i]
    end
  end,
  getObject = function(id)
    if not id then return nil end
    local key = tostring(id):lower()
    for _, b in ipairs(books) do if b.id:lower() == key then return b end end
    return nil
  end,
  getItemCount = function(p) return countOf(p.item) end,
  removeItem = function(p)
    local key = tostring(p.item):lower()
    for k, v in pairs(inventory) do
      if k:lower() == key then
        inventory[k] = (v or 0) - (p.count or 1)
        if inventory[k] <= 0 then inventory[k] = nil end
        return
      end
    end
  end,
  addItem = function(p)
    local id = p.item
    for k, v in pairs(inventory) do
      if k:lower() == tostring(id):lower() then
        inventory[k] = (v or 0) + (p.count or 1)
        return
      end
    end
    inventory[id] = (p.count or 1)
  end,
  isInitialized = function() return false end,
  findGlobal = function() return nil end,
  getScript = function() return nil end,
  getSound = function() return nil end,
}
package.path = [[SUITE/?.lua;]] .. package.path
lfs = { fileexists = function() return false end }

local function check(ok, what) if not ok then error(what, 2) end end

package.loaded["mwpluginpatches.config"] = nil
package.loaded["mwpluginpatches.patches.affreshShippingLog"] = nil
local cfg = require("mwpluginpatches.config")
check(cfg.isAFFreshActive() == true and cfg.affreshShippingLogEnabled == true, "default on when AFFresh.esm is active")

local patch = require("mwpluginpatches.patches.affreshShippingLog")
check(patch.init() == true, "init with AFFresh")
check(#(handlers["infoFilter"] or {}) == 1 and #(handlers["infoResponse"] or {}) == 1, "hooks registered")

-- real infos load text and result from the plugin when read; any such read here is the bug that made
-- greetings and Choice answers run "Journal AF_BraggingRights 10"
local forbidden, idReads = 0, 0
local function info(id)
  return setmetatable({}, { __index = function(_, k)
    if k == "id" then idReads = idReads + 1; return id end
    if k == "text" or k == "result" or k == "command" or k == "script" then forbidden = forbidden + 1 end
    return nil
  end })
end
local prompt = info("2088928468298011999")
local fallback = info("40558370926511824")
local give2 = info("118519011561118105")
local give1 = info("1344432387246429689")
local start = info("918103312084326409")
local raflod = { baseObject = { id = "raflod the braggart" } }
local other = { baseObject = { id = "fargoth" } }
local topic = { id = "fetch a book" }

stage = 10
inventory["AM_Warehouse_log"] = 1
local e = fire("infoFilter", { dialogue = topic, info = prompt, passes = false, reference = raflod })
check(e.passes == true, "prompt offered for the office AM copy")
check(inventory["AM_Warehouse_log"] == 1 and inventory["bk_Warehouse_log"] == nil, "nothing converted while the prompt is only filtered")

inventory = { ["AM_Warehouse_log"] = 1 }
stage = 0
e = fire("infoFilter", { dialogue = topic, info = prompt, passes = false, reference = raflod })
check(e.passes ~= true, "prompt not forced before the quest is at 10")
check(inventory["AM_Warehouse_log"] == 1, "no convert before stage 10")

stage = 10
inventory = { ["T_BkGen_ShippingLog_02"] = 1 }
e = fire("infoFilter", { dialogue = topic, info = prompt, passes = false, reference = raflod })
check(e.passes ~= true, "a generic Shipping Log does not count")
check(inventory["T_BkGen_ShippingLog_02"] == 1, "generic log left alone")

inventory = { ["AM_Warehouse_log"] = 2 }
e = fire("infoFilter", { dialogue = topic, info = give2, passes = false })
check(e.passes ~= true, "give-two is not forced (it still needs Choice == 1)")
check((inventory["bk_Warehouse_log"] or 0) == 2 and inventory["AM_Warehouse_log"] == nil, "two AM copies become two canonical logs")
check(patch.combinedCount() == 2, "combined count is 2 after convert")

inventory = { ["AM_Warehouse_log"] = 1, ["bk_Warehouse_log"] = 1 }
fire("infoResponse", { dialogue = topic, info = give1 })
check((inventory["bk_Warehouse_log"] or 0) == 2 and inventory["AM_Warehouse_log"] == nil, "canonical plus alias become two for the bonus")

inventory = { ["AM_Warehouse_log"] = 1 }
e = fire("infoFilter", { dialogue = { id = "Greeting 1" }, info = prompt, passes = false })
check(e.passes ~= true, "other topics untouched")
check(inventory["AM_Warehouse_log"] == 1, "no convert on another topic")

e = fire("infoFilter", { dialogue = topic, info = fallback, passes = false, reference = raflod })
check(e.passes ~= true, "the fallback Did you find it? line is not forced")

inventory = { ["AM_Warehouse_log"] = 1 }
e = fire("infoFilter", { dialogue = topic, info = prompt, passes = false, reference = other })
check(e.passes ~= true, "the prompt is not forced for another speaker")

-- outside stage 10 the info is not even asked for its id; nothing ever reads text or result
stage = 20
local ids0 = idReads
for _, inf in ipairs({ prompt, give1, give2, start, fallback }) do
  fire("infoFilter", { dialogue = topic, info = inf, passes = true, reference = raflod })
  fire("infoResponse", { dialogue = topic, info = inf, command = "Journal AF_BraggingRights 10" })
end
check(idReads == ids0, "info.id read outside stage 10")
e = fire("infoFilter", { dialogue = { id = "Greeting 0" }, info = start, passes = true })
check(e.passes == true and idReads == ids0, "other topics: the info is not touched")
check(forbidden == 0, "an info's text or result was read: " .. forbidden)

-- one MWSE.log line per change of what Raflod's prompt is judged on: stage and copies carried
logs = {}
stage = 0
inventory = { ["bk_Warehouse_log"] = 1 }
fire("infoFilter", { dialogue = topic, info = start, passes = true, reference = raflod })
fire("infoFilter", { dialogue = topic, info = prompt, passes = false, reference = raflod })
check(#logs == 1 and logs[1]:find("AF_BraggingRights 0", 1, true) and logs[1]:find("bk_Warehouse_log x1", 1, true),
  "the stage and the copies carried are logged once: " .. tostring(logs[1]))
stage = 10
fire("infoFilter", { dialogue = topic, info = prompt, passes = false, reference = raflod })
check(#logs == 2 and logs[2]:find("AF_BraggingRights 10", 1, true), "a new stage is logged again")
fire("infoFilter", { dialogue = topic, info = prompt, passes = false, reference = other })
check(#logs == 2, "another speaker is not reported")
check(forbidden == 0, "the report read an info's text or result")

-- the display name is matched without regard to case: Morrowind.esm calls it "Warehouse shipping log"
package.loaded["mwpluginpatches.patches.affreshShippingLog"] = nil
books[1].name = "Warehouse shipping log"
books[2].name = " WAREHOUSE SHIPPING LOG "
handlers["infoFilter"], handlers["infoResponse"], handlers["loaded"] = nil, nil, nil
local again = require("mwpluginpatches.patches.affreshShippingLog")
check(again.init() == true, "init again")
inventory = { ["AM_Warehouse_log"] = 1 }
check(again.combinedCount() == 1, "an alias named in another case still counts")

package.loaded["mwpluginpatches.config"] = nil
package.loaded["mwpluginpatches.patches.affreshShippingLog"] = nil
mods["AFFresh.esm"] = false
tes3.findDialogue = function() return nil end
local off = require("mwpluginpatches.config")
check(off.isAFFreshActive() == false and off.affreshShippingLogEnabled == false, "default off when AFFresh is missing")
print("ok")
"""


def test_affresh_shipping_log_aliases(tmp_path):
    script = BOOT.replace("SUITE", SUITE)
    out = subprocess.run([LUAJIT, "-"], input=script, capture_output=True, text=True, cwd=str(tmp_path), timeout=60)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr


def test_wired_into_main_mcm_and_metadata():
    def read(*parts):
        with open(os.path.join(*parts), encoding="utf-8") as f:
            return f.read()
    main = read(MOD, "main.lua")
    assert 'require("mwpluginpatches.patches.affreshShippingLog")' in main
    assert "affreshShippingLog" in main
    assert 'id = "affreshShippingLogEnabled"' in read(MOD, "mcm.lua")
    assert "isAFFreshActive" in read(MOD, "config.lua")
    assert "Gameplay" in read(MOD, "mcm.lua")
    meta = read(ROOT, "lua tools", "mwpluginpatches-metadata.toml")
    assert "Warehouse Shipping Log" in meta
    assert "affreshShippingLog" in read(ROOT, "docs", "MORE_INFO.md")


def test_files_are_utf8_lf_without_bom():
    for rel in ("patches/affreshShippingLog.lua", "config.lua", "main.lua", "mcm.lua"):
        with open(os.path.join(MOD, rel), "rb") as f:
            data = f.read()
        assert not data.startswith(b"\xef\xbb\xbf") and b"\r\n" not in data, rel
        data.decode("utf-8")
    for rel in (os.path.join(ROOT, "lua tools", "mwpluginpatches-metadata.toml"),
                os.path.join(ROOT, "docs", "MORE_INFO.md")):
        with open(rel, "rb") as f:
            data = f.read()
        assert not data.startswith(b"\xef\xbb\xbf") and b"\r\n" not in data, rel


def test_luajit_loadfile_patch():
    path = os.path.join(MOD, "patches", "affreshShippingLog.lua")
    out = subprocess.run([LUAJIT, "-e", "assert(loadfile([[%s]]))" % path.replace("\\", "/")],
                         capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stdout + out.stderr
