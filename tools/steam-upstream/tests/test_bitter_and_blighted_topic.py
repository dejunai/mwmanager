"""mwpluginpatches' Bitter and Blighted filter: the Abaesen-Pulu Egg Mine topic is
hidden once MW_BittercoastMine is finished (100 cured, 110 killed, 120 declined),
not while it is still running (10, 50, 70)."""
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
MODS = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite")
PATCH = os.path.join(MODS, "mwpluginpatches", "patches", "bitterAndBlightedTopicFix.lua")
pytestmark = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")

SCRIPT = r"""
local lists, stage = {}, 0
local function list(n) lists[n] = lists[n] or {} return lists[n] end
event = {
  register = function(n, fn) local l = list(n) for _, f in ipairs(l) do if f == fn then return end end l[#l + 1] = fn end,
  unregister = function(n, fn) local l = list(n) for i = #l, 1, -1 do if l[i] == fn then table.remove(l, i) end end end,
}
local function fire(n, e) e = e or {} for _, f in ipairs({ unpack(list(n)) }) do f(e) end return e end
mwse = { log = function() end }
tes3 = { event = setmetatable({}, { __index = function(_, k) return k end }),
         getJournalIndex = function() return stage end }
package.loaded["mwpluginpatches.config"] = { bitterAndBlightedTopicFixEnabled = true,
                                             isBitterAndBlightedActive = function() return true end }
package.path = [[MODS\?.lua;]] .. package.path
local patch = require("mwpluginpatches.patches.bitterAndBlightedTopicFix")
patch.init()
local function offered(topic)
  local e = { dialogue = { id = topic or "Abaesen-Pulu Egg Mine" }, passes = true }
  fire("infoFilter", e)
  return e.passes
end
local function check(ok, what) if not ok then error(what, 2) end end

check(#list("loaded") == 1 and #list("journal") == 0 and #list("infoFilter") == 0, "only loaded before a game")
fire("loaded")
check(#list("journal") == 1 and #list("infoFilter") == 0, "quest not finished: journal hook only, no filter")
check(offered(), "stage 0: topic still offered before the quest starts")
fire("journal", { topic = { id = "MW_BittercoastMine" }, index = 10 })
stage = 10
check(offered(), "stage 10 accepted")
stage = 50
check(offered(), "stage 50 cured, not yet reported")
stage = 70
check(offered(), "stage 70 killed, not yet reported")
stage = 100
fire("journal", { topic = { id = "MW_BittercoastMine" }, index = 100 })
check(not offered(), "gone once the quest is finished at 100")
check(offered("kwama mine"), "other topics untouched")
check(#list("journal") == 0 and #list("infoFilter") == 1, "after the quest: the journal hook is gone, the filter stays")

stage = 10; fire("loaded")
check(#list("journal") == 1 and #list("infoFilter") == 0, "an earlier save: back to the journal hook, no filter")
check(offered(), "an earlier save still offers it")
stage = 110; fire("loaded")
check(not offered(), "gone at 110 after killing the queen and reporting")
check(#list("journal") == 0 and #list("infoFilter") == 1, "a finished save at 110: filter only")
stage = 120; fire("loaded")
check(not offered(), "gone at 120 after turning Arrille down")
check(#list("journal") == 0 and #list("infoFilter") == 1, "a finished save at 120: filter only")
stage = 0; fire("loaded")
check(offered(), "stage 0 after a reload: offered again")
stage = 100
fire("journal", { topic = { id = "MW_BittercoastMine" }, index = 100 })
check(not offered(), "gone as soon as the quest finishes mid-session")
fire("journal", { topic = { id = "other_quest" }, index = 10 })
check(#list("journal") == 0 and #list("infoFilter") == 1, "finished mid-session: journal hook comes off, filter stays")
print("ok")
"""

def test_the_topic_goes_away_when_the_quest_is_finished():
    out = subprocess.run([LUAJIT, "-"], input=SCRIPT.replace("MODS", MODS), capture_output=True, text=True, timeout=60)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stderr + out.stdout

def test_luajit_loadfile_patch():
    out = subprocess.run([LUAJIT, "-e", "assert(loadfile([[%s]]))" % PATCH.replace("\\", "/")],
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr + out.stdout
