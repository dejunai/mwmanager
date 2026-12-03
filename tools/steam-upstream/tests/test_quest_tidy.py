"""Quest tidy: mwdialog_quests' rules on made-up dialogue, and mwpluginpatches' questTidy in a stub game."""
import os
import subprocess

import pytest

import mwdialog_quests as Q

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
MODS = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite")


def info(topic, kind=0, plugin="Quest.esp", actor="", conds=(), result="", text="", index=None, finished=False):
    return {"plugin": plugin, "topic": topic, "kind": kind, "actor": actor, "conds": list(conds), "result": result,
            "text": text, "index": index, "finished": finished, "restart": False}


def journal(quest, index, finished=False):
    return info(quest, kind=4, index=index, finished=finished)


BASE = [journal("q_note", 10), journal("q_note", 100, finished=True), journal("q_note", 110, finished=True)]


def test_a_topic_only_its_quest_teaches_is_stale():
    infos = BASE + [
        info("something odd", actor="giver", text="Here, the note has illegible scrawl on it.",
             result='Journal "q_note" 10'),
        info("illegible scrawl", text="Ugly writing."),
        info("illegible scrawl", conds=["04JX3q_note"], text="Ask the clerk."),
    ]
    assert Q.quest_rules(infos, [])["topics"] == {"illegible scrawl": "q_note"}


def test_a_topic_taught_outside_the_quest_is_kept():
    infos = BASE + [
        info("something odd", actor="giver", text="Go to the shrine.", result="Journal q_note 10"),
        info("shrine", conds=["04JX3q_note"], text="The shrine is old."),
        info("latest rumors", text="People pray at the shrine."),           # anyone says it, no quest
    ]
    assert Q.quest_rules(infos, [])["topics"] == {}


def test_a_topic_another_plugin_also_answers_is_kept():
    infos = BASE + [
        info("something odd", actor="giver", text="Read the scrawl.", result="Journal q_note 10"),
        info("scrawl", conds=["04JX3q_note"]),
        info("scrawl", plugin="Other.esp"),
    ]
    assert Q.quest_rules(infos, [])["topics"] == {}


def test_a_quest_only_a_named_speaker_finishes_is_listed():
    infos = BASE + [info("take revenge", actor="hrisskar", result="Journal NTH_X 105"),
                    info("take revenge", actor="hrisskar", result="Journal NTH_X 110"),
                    journal("nth_x", 105, finished=True), journal("nth_x", 110, finished=True)]
    assert Q.quest_rules(infos, [])["stuck"] == {"nth_x": ["hrisskar"]}


def test_a_quest_a_script_or_anyone_can_finish_is_not_listed():
    infos = BASE + [info("help", actor="a", result="Journal q_note 100"),
                    journal("q_two", 50, finished=True), info("help", actor="b", result="Journal q_two 50"),
                    info("latest rumors", result="Journal q_two 50")]
    scripts = [("Quest.esp", "begin s\n Journal \"q_note\" 110 ; done\nend")]
    assert Q.quest_rules(infos, scripts)["stuck"] == {}


def test_a_commented_out_journal_line_does_not_count():
    assert Q.journal_sets('; Journal q 10\nJournal, "q two", 20') == [("q two", 20)]


LUA = r"""
local lists = {}
local function list(n) lists[n] = lists[n] or {} return lists[n] end
event = { register = function(n, fn) table.insert(list(n), fn) end }
local function fire(n, e) e = e or {} for _, f in ipairs(list(n)) do f(e) end return e end
local logs, boxes = {}, 0
mwse = { log = function(...) logs[#logs + 1] = string.format(...) end,
         loadConfig = function() return { topics = { scrawl = "q_note", lost = "q_missing" },
                                          stuck = { nth_x = { "hrisskar" }, q_note = { "nobody" } } } end }
local function quest(id, finishedAt)
  local d = { id = id, journalIndex = 0 }
  function d:getJournalInfo(i) return { isQuestFinished = finishedAt[i] == true } end
  return d
end
local note, nth = quest("q_note", { [100] = true }), quest("NTH_X", { [105] = true })
local scrawl = { id = "scrawl" }
local q = { dialogue = { nth }, isFinished = false, isActive = true }
local now, refs = 0, { hrisskar = { disabled = false } }
tes3 = { event = setmetatable({}, { __index = function(_, k) return k end }),
         dialogueType = { journal = 4, topic = 0 },
         findDialogue = function(p) return ({ q_note = note, nth_x = nth, scrawl = scrawl })[p.topic] end,
         getReference = function(id) return refs[id] end,
         getSimulationTimestamp = function() return now end,
         worldController = { quests = { q } },
         player = { data = {} },
         messageBox = function() boxes = boxes + 1 end }
package.path = [[MODS\?.lua;]] .. package.path
local tidy = require("mwpluginpatches.patches.questTidy")
local function check(ok, what) if not ok then error(what, 2) end end
check(tidy.init(), "init")
local t, s = tidy.counts()
check(t == 1 and s == 2, "a quest that doesn't exist is skipped: " .. t .. " " .. s)
local function offered() local e = { dialogue = scrawl, passes = true } fire("infoFilter", e) return e.passes end

note.journalIndex = 10
check(offered(), "offered while the quest runs")
note.journalIndex = 100
check(not offered(), "hidden once the quest is finished")

nth.journalIndex = 15
fire("loaded")
check(not q.isFinished, "speaker here: open")
refs.hrisskar.disabled = true
fire("cellChanged")
now = 71; fire("cellChanged")
check(not q.isFinished, "disabled under three days: open")
now = 72; fire("cellChanged")
check(q.isFinished and not q.isActive and boxes == 1, "disabled three days: closed")
fire("loaded")
check(q.isFinished and boxes == 1, "stays closed after a reload, no second box")
refs.hrisskar.disabled = false
fire("cellChanged")
check(not q.isFinished and q.isActive, "speaker back: open again")
refs.hrisskar.isDead = true
fire("cellChanged")
check(q.isFinished, "dead: closed at once")
refs.hrisskar = nil
q.isFinished = false
tes3.player.data = {}
fire("cellChanged")
check(not q.isFinished, "no such reference: unknown, left open")
print("ok")
"""


@pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")
def test_quest_tidy_in_the_game():
    out = subprocess.run([LUAJIT, "-"], input=LUA.replace("MODS", MODS), capture_output=True, text=True, timeout=60)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stderr + out.stdout
