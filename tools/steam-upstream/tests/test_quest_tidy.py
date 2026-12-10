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


def test_people_a_script_disables_and_nothing_enables_are_listed():
    infos = [info("fargoth's hiding place", actor="fargoth",
                  result='Journal "MS_Lookout" 55\r\n"hrisskar flat-foot"->Disable\r\nPlayer->Disable'),
             info("hello", result='"Tmp Guy"->Disable')]
    scripts = [("Other.esp", 'begin s\n ; "ghost"->Disable\n \"Tmp Guy\"->Enable\n "Old Man"->disable\nend')]
    assert Q.disabled_for_good(infos, scripts) == ["hrisskar flat-foot", "old man"]
    assert Q.quest_rules(infos, scripts)["disables"] == ["hrisskar flat-foot", "old man"]


LUA = r"""
local lists = {}
local function list(n) lists[n] = lists[n] or {} return lists[n] end
event = { register = function(n, fn) table.insert(list(n), fn) end }
local function fire(n, e) e = e or {} for _, f in ipairs(list(n)) do f(e) end return e end
local logs, boxes = {}, 0
local json = { topics = { scrawl = "q_note", lost = "q_missing" },
               stuck = { nth_x = { "hrisskar" }, q_note = { "nobody" }, q_two = { "a", "b" }, q_late = { "ghost" } },
               disables = { "hrisskar", "a" } }
mwse = { log = function(...) logs[#logs + 1] = string.format(...) end,
         loadConfig = function() return json end }
local function quest(id, name, finishedAt)
  local d = { id = id, journalIndex = 0 }
  function d:getJournalInfo(i) return { isQuestFinished = finishedAt[i] == true } end
  function d:loadQuestName() return name end
  return d
end
local note, nth = quest("q_note", "Note", { [100] = true }), quest("NTH_X", "Note to X: X's Story", { [105] = true })
local two, late = quest("q_two", "Two", {}), quest("q_late", "Late", {})
local scrawl = { id = "scrawl" }
local q = { dialogue = { nth }, isFinished = false, isActive = true }
local refs = { hrisskar = { disabled = false }, a = { disabled = false }, b = { disabled = false },
               ghost = { disabled = true } }
tes3 = { event = setmetatable({}, { __index = function(_, k) return k end }),
         dialogueType = { journal = 4, topic = 0 },
         findDialogue = function(p) return ({ q_note = note, nth_x = nth, scrawl = scrawl, q_two = two,
                                              q_late = late })[p.topic] end,
         getReference = function(id) return refs[id] end,
         worldController = { quests = { q } },
         player = { data = {} },
         messageBox = function() boxes = boxes + 1 end }

-- a stub journal: a scroll pane of quest entries
local ids = {}
local function el(text, dialogue)
  local e = { text = text, children = {}, dialogue = dialogue }
  function e:getPropertyObject() return self.dialogue end
  function e:destroy() local p = self.parent for i, c in ipairs(p.children) do if c == self then table.remove(p.children, i) break end end end
  return e
end
local pane = { children = {}, layouts = 0 }
function pane:updateLayout() self.layouts = self.layouts + 1 end
local changed = 0
local scroll = { widget = { contentsChanged = function() changed = changed + 1 end } }
function scroll:findChild(id) if id == "PartScrollPane_pane" then return pane end end
local clicked = {}
local buttons = {}
for _, n in ipairs({ "MenuJournal_button_bookmark_quests", "MenuJournal_button_bookmark_quests_active",
                     "MenuJournal_button_bookmark_quests_all" }) do
  local b = { name = n }
  function b:registerAfter(ev, fn) clicked[n] = ev == "mouseClick" and fn or nil end
  function b:getTopLevelMenu() return self.menu end
  buttons[n] = b
end
local menu = {}
local menuUpdate
function menu:registerAfter(ev, fn) if ev == "update" then menuUpdate = fn end end
function menu:findChild(id)
  if id == "MenuJournal_topicscroll" then return scroll end
  return buttons[id]
end
for _, b in pairs(buttons) do b.menu = menu end
tes3ui = { registerID = function(s) return s end }
local function fill(...)
  pane.children = {}
  for _, e in ipairs({ ... }) do e.parent = pane table.insert(pane.children, e) end
end
local function texts() local t = {} for _, e in ipairs(pane.children) do t[#t + 1] = e.text end return table.concat(t, "|") end

package.path = [[MODS\?.lua;]] .. package.path
local tidy = require("mwpluginpatches.patches.questTidy")
local function check(ok, what) if not ok then error(what, 2) end end
local cfg = { enabled = true, questTidyEnabled = true, questListHideEnabled = true }
check(tidy.init(cfg), "init")
local t, s = tidy.counts()
-- q_missing doesn't exist; nth_x (also KNOWN as nth_hrisskar, which has no dialogue here) q_note q_two q_late
check(t == 1 and s == 4, "a quest that doesn't exist is skipped: " .. t .. " " .. s)
local function offered() local e = { dialogue = scrawl, passes = true } fire("infoFilter", e) return e.passes end
local function open(newly) fire("uiActivated", { element = menu, newlyCreated = newly }) end
local function lists_now()
  fill(el("0711 > Note to X: X's Story", nth), el("0001 > Two", two), el("0002 > Other", { id = "q_other" }),
       el("Late", nil))
end

note.journalIndex = 10
check(offered(), "offered while the quest runs")
note.journalIndex = 100
check(not offered(), "hidden once the quest is finished")
cfg.questTidyEnabled = false
check(offered(), "topic switch off")
cfg.questTidyEnabled = true

-- Hrisskar present: the quest stays listed, whatever the journal list shows
nth.journalIndex = 15
fire("loaded")
lists_now()
open(true)
check(texts() == "0711 > Note to X: X's Story|0001 > Two|0002 > Other|Late", "speaker here: listed " .. texts())
check(clicked["MenuJournal_button_bookmark_quests_all"] and clicked["MenuJournal_button_bookmark_quests_active"]
      and clicked["MenuJournal_button_bookmark_quests"], "the three quest bookmarks are hooked")

-- disabled by a plugin: off the list at once, no waiting, nothing closed
refs.hrisskar.disabled = true
lists_now()
clicked["MenuJournal_button_bookmark_quests_all"]({ source = buttons["MenuJournal_button_bookmark_quests_all"] })
check(texts() == "0001 > Two|0002 > Other|Late", "disabled: off the list " .. texts())
check(not q.isFinished and q.isActive and boxes == 0, "the quest itself is not touched")
check(pane.layouts > 0 and changed > 0, "the list is laid out again")
lists_now()
open(false)
check(texts() == "0001 > Two|0002 > Other|Late", "off again when the journal opens")
-- another journal mod rebuilds the list after ours ran: the next journal update takes it off again
check(menuUpdate, "the journal's update is hooked")
lists_now()
menuUpdate({ source = menu })
check(texts() == "0001 > Two|0002 > Other|Late", "off again after a rebuild " .. texts())
pane.children[2].text = "Note to X: X's Story"
menuUpdate({ source = menu })
check(texts() == "0001 > Two|Late", "same-size rebuild of a later row is detected " .. texts())
local layouts = pane.layouts
menuUpdate({ source = menu })
check(pane.layouts == layouts, "an unchanged list is left alone")

-- a reload and a cell change keep it, even when the reference is gone (deleted)
fire("loaded")
refs.hrisskar = nil
fire("cellChanged")
lists_now()
open(false)
check(texts() == "0001 > Two|0002 > Other|Late", "deleted: still off the list")

-- back: listed again
refs.hrisskar = { disabled = false }
lists_now()
open(false)
check(texts():find("Note to X", 1, true), "speaker back: listed again")
refs.hrisskar.isDead = true
lists_now()
open(false)
check(not texts():find("Note to X", 1, true), "dead: off the list")

-- the entry is found by its dialogue id alone, and by its plain name
refs.hrisskar.isDead = nil
refs.hrisskar.disabled = true
fill(el("renamed", { id = "NTH_X" }), el("Note to X: X's Story", nil))
open(false)
check(#pane.children == 0, "found by dialogue id and by plain name")

-- several finishers: all of them must be gone
two.journalIndex = 20
refs.a.disabled = true
lists_now()
open(false)
check(texts():find("Two", 1, true), "one of two still here: listed")
refs.b.isDead = true
lists_now()
open(false)
check(not texts():find("Two", 1, true), "both gone: off the list")

-- a person a quest switches on later starts disabled and never seen: the quest stays listed
late.journalIndex = 10
lists_now()
open(false)
check(texts():find("Late", 1, true), "never seen in the world: still listed")
refs.ghost.disabled = false
open(false)                                    -- seen in the world
refs.ghost.disabled = true
lists_now()
open(false)
check(not texts():find("Late", 1, true), "seen, then disabled: off the list")

-- a finished quest stays listed, whoever is gone
nth.journalIndex = 105
lists_now()
open(false)
check(texts():find("Note to X", 1, true), "finished: listed")
nth.journalIndex = 15

-- switch off: nothing is trimmed
cfg.questListHideEnabled = false
lists_now()
open(false)
check(#pane.children == 4, "switch off: everything listed")
cfg.questListHideEnabled = true

-- a quest an older version closed is opened again
nth.journalIndex = 15
refs.hrisskar.disabled = false
tes3.player.data.mwpluginpatches_questTidy = { closed = { nth_x = true }, since = {} }
q.isFinished, q.isActive = true, false
fire("cellChanged")
check(not q.isFinished and q.isActive, "closed by the old version: opened again")
check(tes3.player.data.mwpluginpatches_questTidy.closed == nil, "old state dropped")
print("ok")
"""


@pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")
def test_quest_tidy_in_the_game():
    out = subprocess.run([LUAJIT, "-"], input=LUA.replace("MODS", MODS), capture_output=True, text=True, timeout=60)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stderr + out.stdout
