"""mwdialogtrace: the read-only dialogue trace (lua tools/MWSE/mods/mwsuite/mwdialogtrace/main.lua).

Off by default and silent while off (only its settings page is registered). While on it logs every dialogue
lookup (why, topic, INFO id, plugin, and the Lua file that asked), each reply's result at the highest and the
lowest infoResponse priority, whether the game ran it (postInfoResponse), the choice-button count after each
dialogue menu update, and one verdict per choice click: its reply's result ran, was stopped, was blocked, or
never reached infoResponse. It never reads an info's text and never sets passes, block or claim.
"""
import io
import json
import os
import re
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
SUITE = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite")
MAIN = os.path.join(SUITE, "mwdialogtrace", "main.lua")
need_lua = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")

# Stands in for MWSE's core\lib\event.lua: the trace skips this file when it looks for the Lua caller, as it
# skips the real one. Handlers run highest priority first; a handler returning false stops the rest.
EVENT_LIB = r"""
local rows = {}
event = {}
local function key(name, opts) return tostring(name) .. "|" .. tostring(opts and opts.filter or "") end
function event.register(name, fn, opts)
  local k = key(name, opts)
  rows[k] = rows[k] or {}
  rows[k][#rows[k] + 1] = { fn = fn, p = opts and opts.priority or 0 }
  table.sort(rows[k], function(a, b) return a.p > b.p end)
end
function event.unregister(name, fn, opts)
  local list = rows[key(name, opts)] or {}
  for i = #list, 1, -1 do if list[i].fn == fn then table.remove(list, i) end end
end
function event.isRegistered(name, fn, opts)
  for _, row in ipairs(rows[key(name, opts)] or {}) do if row.fn == fn then return true end end
  return false
end
function event.count()
  local n, names = 0, {}
  for k, list in pairs(rows) do
    if #list > 0 then n = n + #list; names[#names + 1] = k end
  end
  table.sort(names)
  return n, table.concat(names, ",")
end
function event.add(name, fn, p, filter) event.register(name, fn, { priority = p, filter = filter }) end
function fire(name, e, filter)
  for _, row in ipairs(rows[key(name, filter and { filter = filter })] or {}) do
    if row.fn(e) == false then e.block = true; break end   -- as MWSE: false blocks and stops the rest
  end
  return e
end
"""

BOOT = r"""
dofile(LIBDIR .. "/core/lib/event.lua")
CFG = CFG or {}
saved = nil
mwse = {
  buildNumber = 1,
  loadConfig = function(name, defaults)
    local t = {}
    for k, v in pairs(defaults) do t[k] = v end
    for k, v in pairs(CFG) do t[k] = v end
    return t
  end,
  saveConfig = function(name, t) saved = t end,
  mcm = {},
}
INIT = INIT or false
timers = {}
timer = { real = "real", start = function(o) timers[#timers + 1] = o; return o end }
function runTimers() local list = timers; timers = {}; for _, o in ipairs(list) do o.callback() end end

local textReads, idReads = 0, 0
function textCount() return textReads end
function idCount() return idReads end
local function info(id, mod)
  return setmetatable({}, { __index = function(_, k)
    if k == "text" then textReads = textReads + 1; return "some words" end
    if k == "id" then idReads = idReads + 1; return id end
    if k == "sourceMod" then return mod end
  end })
end
skoomaPrice = info("823125861218767791", "sell_skooma_v1.0.ESP")
skoomaAsk = info("30476207012247620830", "sell_skooma_v1.0.ESP")
register = info("97804943224158099", "Imperial Employment Office (MD edits).esp")
merta = info("1111", "GoVH.esp")
topicInfo = info("2222", "Morrowind.esm")
dialSkooma = { id = "skooma" }
dialRegister = { id = "register at the Imperial Employment Office" }
dialOther = { id = "latest rumors" }
raril = { id = "raril giral" }

tes3 = {
  dialogueFilterContext = { unknown = 0, clickAnswer = 1, clickTopic = 2, clickTopicFallback = 3, greeting = 4,
    hyperlinkParser = 5, persuasion = 6, script = 7, serviceBarter = 8, serviceTravel = 14, topicPopulation = 15 },
  isInitialized = function() return INIT end,
  getDialogueInfo = function(p)
    if p.id == "823125861218767791" then return skoomaPrice end
    if p.id == "97804943224158099" then return register end
  end,
}
tes3ui = { getServiceActor = function() return { reference = raril } end }

-- a dialogue menu whose scroll pane holds answer blocks
function block(text)
  local b = { name = "MenuDialog_answer_block", text = text, props = {}, before = {}, after = {} }
  function b:getPropertyBool(k) return self.props[k] == true end
  function b:setPropertyBool(k, v) self.props[k] = v end
  function b:registerBefore(ev, fn) self.before[ev] = fn end
  function b:registerAfter(ev, fn) self.after[ev] = fn end
  return b
end
content = { children = {} }
menu = { after = {} }
function menu:findChild(id)
  if id == "MenuDialog_scroll_pane" then return { getContentElement = function() return content end } end
end
function menu:registerAfter(ev, fn) self.after[ev] = fn end
function update() menu.after.update({ source = menu }) end
-- a choice click as the game runs it: our before-hook, the game's own work, our after-hook
function clickOn(b, work)
  if b.before.mouseClick then b.before.mouseClick({ source = b }) end
  work()
  if b.after.mouseClick then b.after.mouseClick({ source = b }) end
end
-- the engine raises events from C, with no Lua caller above MWSE's dispatcher
function engine(name, e, filter) return coroutine.wrap(fire)(name, e, filter) end

function lookup(ctx, dial, inf) return engine("dialogueFiltered", { context = tes3.dialogueFilterContext[ctx],
  dialogue = dial, info = inf, reference = raril }) end
function respond(inf, dial, cmd, ran)
  local e = engine("infoResponse", { info = inf, dialogue = dial, command = cmd, reference = raril })
  if ran and not e.block then engine("postInfoResponse", { info = inf, dialogue = dial, reference = raril }) end
  return e
end

-- count flushes of the trace's log file
flushes = 0
do
  local realOpen = io.open
  io.open = function(p, m)
    local f, err = realOpen(p, m)
    if not f then return f, err end
    local proxy = {}
    function proxy.write(_, ...) return f:write(...) end
    function proxy.flush(_) flushes = flushes + 1; return f:flush() end
    function proxy.close(_) return f:close() end
    return proxy
  end
end

T = dofile(MAIN)
"""


def run(tmp_path, script, cfg="", init=True):
    (tmp_path / "Data Files" / "MWSE" / "logs").mkdir(parents=True, exist_ok=True)
    (tmp_path / "core" / "lib").mkdir(parents=True, exist_ok=True)
    (tmp_path / "core" / "lib" / "event.lua").write_text(EVENT_LIB, encoding="utf-8")
    uiexp = tmp_path / "UI Expansion"
    uiexp.mkdir(exist_ok=True)
    (uiexp / "MenuDialog.lua").write_text(
        "-- stands in for UI Expansion's topic recolour after a click\n"
        "return function(dial, inf)\n"
        "  fire('dialogueFiltered', { context = 7, dialogue = dial, info = inf, reference = raril })\n"
        "end\n", encoding="utf-8")
    head = (f"LIBDIR = [[{tmp_path.as_posix()}]]\nMAIN = [[{MAIN}]]\nCFG = {{ {cfg} }}\n"
            f"INIT = {'true' if init else 'false'}\n")
    program = tmp_path / "t.lua"
    program.write_text(head + BOOT + script, encoding="utf-8")
    r = subprocess.run([LUAJIT, str(program)], cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and r.stdout.strip().endswith("OK"), r.stdout + r.stderr
    return r.stdout


def trace_log(tmp_path):
    for p in (tmp_path / "Data Files" / "MWSE" / "logs" / "mwdialogtrace.log",
              tmp_path / "Data Files\\MWSE\\logs\\mwdialogtrace.log"):
        if p.exists():                           # the Lua writes a Windows path: one file name elsewhere
            return p.read_text(encoding="utf-8")
    return ""


@need_lua
def test_off_registers_only_the_settings_page_and_writes_no_log(tmp_path):
    out = run(tmp_path, r"""
local n, names = event.count()
print(n, names)
assert(n == 1 and names == "modConfigReady|", names)
assert(not T.isActive())
print("OK")
""")
    assert trace_log(tmp_path) == ""


@need_lua
def test_enabled_before_initialized_waits_for_it_then_registers(tmp_path):
    run(tmp_path, r"""
assert(not T.isActive())
local n = event.count()
assert(n == 2, n)                       -- modConfigReady + initialized
fire("initialized", {})
assert(T.isActive())
local n2, names = event.count()
assert(names:find("infoResponse|", 1, true) and names:find("uiActivated|MenuDialog", 1, true), names)
assert(not names:find("initialized", 1, true), names)
print("OK")
""", cfg="enabled = true", init=False)


@need_lua
def test_toggle_live_registers_and_unregisters_everything(tmp_path):
    run(tmp_path, r"""
T.config.enabled = true; T.apply()
assert(T.isActive())
local n = event.count()
assert(n == 9, n)                       -- modConfigReady + 8 trace hooks (infoResponse twice)
T.config.enabled = false; T.apply()
assert(not T.isActive())
local n2, names = event.count()
assert(n2 == 1 and names == "modConfigReady|", names)
print("OK")
""")
    log = trace_log(tmp_path)
    assert "mwdialogtrace 1.0.3 on" in log and "mwdialogtrace off" in log
    assert "WATCH sell skooma" in log and "INFO 823125861218767791 (sell_skooma_v1.0.ESP)" in log


@need_lua
def test_lookup_line_has_reason_topic_info_and_plugin(tmp_path):
    run(tmp_path, r"""
lookup("clickTopic", dialOther, topicInfo)
lookup("serviceTravel", dialOther, nil)
assert(textCount() == 0, "the trace read an info's text")
print("OK")
""", cfg="enabled = true")
    log = trace_log(tmp_path)
    assert "LOOKUP clickTopic topic 'latest rumors' -> 2222 (Morrowind.esm) speaker raril giral" in log
    assert "LOOKUP serviceTravel topic 'latest rumors' -> none (-)" in log
    assert "asked by" not in log                # the engine asked, not Lua


@need_lua
@pytest.mark.parametrize("capture_population", [False, True])
def test_routine_topic_population_requires_its_own_switch(tmp_path, capture_population):
    run(tmp_path, r"""
lookup("topicPopulation", dialOther, topicInfo)
lookup("topicPopulation", dialSkooma, skoomaPrice)
print("OK")
""", cfg="enabled = true, logTopicPopulation = " + str(capture_population).lower())
    log = trace_log(tmp_path)
    assert ("LOOKUP topicPopulation topic 'latest rumors' -> 2222" in log) is capture_population
    assert "LOOKUP topicPopulation topic 'skooma' -> 823125861218767791" in log


@need_lua
def test_lookup_from_lua_names_the_file_and_line(tmp_path):
    run(tmp_path, r"""
local recolour = dofile(LIBDIR .. "/UI Expansion/MenuDialog.lua")
recolour(dialOther, topicInfo)
print("OK")
""", cfg="enabled = true")
    log = trace_log(tmp_path)
    assert re.search(r"LOOKUP script topic 'latest rumors' -> 2222 \(Morrowind\.esm\) speaker raril giral, "
                     r"asked by .*UI Expansion[\\/]MenuDialog\.lua:3", log), log


@need_lua
def test_plain_result_ran(tmp_path):
    run(tmp_path, r"""
respond(merta, dialOther, "Journal VH_Merta 1", true)
fire("menuExit", {})
print("OK")
""", cfg="enabled = true")
    log = trace_log(tmp_path)
    assert "RESULT> 1111 (GoVH.esp) topic 'latest rumors' speaker raril giral block=false: Journal VH_Merta 1" in log
    assert "RESULT< 1111 block=false" in log and "RESULT RAN 1111 (GoVH.esp)" in log
    assert "!!" not in log


@need_lua
def test_result_stopped_between_priorities_and_blocked(tmp_path):
    run(tmp_path, r"""
event.add("infoResponse", function(e) if e.info == merta then return false end end, 50)
respond(merta, dialOther, "Journal VH_Merta 1", true)
event.add("infoResponse", function(e) if e.info == topicInfo then e.block = true end end, 40)
respond(topicInfo, dialOther, "Goodbye", true)
fire("menuExit", {})
print("OK")
""", cfg="enabled = true")
    log = trace_log(tmp_path)
    assert "!! RESULT STOPPED 1111" in log
    assert "RESULT< 2222 block=true" in log and "!! RESULT BLOCKED 2222" in log


@need_lua
def test_watched_choice_reply_whose_result_never_came_is_skipped(tmp_path):
    run(tmp_path, r"""
fire("uiActivated", { element = menu, newlyCreated = true }, "MenuDialog")
content.children = { block("How much?"), block("No") }
update()
local how = content.children[1]
assert(how.before.mouseClick and how.after.mouseClick, "answer block not hooked")
clickOn(how, function()
  lookup("clickAnswer", dialSkooma, skoomaPrice)
  engine("infoGetText", { info = skoomaPrice })
  local recolour = dofile(LIBDIR .. "/UI Expansion/MenuDialog.lua")
  recolour(dialOther, topicInfo)
  -- no infoResponse: the engine never handed the result to Lua
end)
content.children = { block("Yes"), block("No") }
update()
runTimers()
assert(textCount() == 0, "the trace read an info's text")
print("OK")
""", cfg="enabled = true")
    log = trace_log(tmp_path)
    assert "DIALOGUE OPEN with raril giral" in log
    assert "BUTTONS 2: 'How much?', 'No'" in log
    assert "CLICK #1 choice 'How much?'" in log
    assert ("LOOKUP clickAnswer topic 'skooma' -> 823125861218767791 (sell_skooma_v1.0.ESP) speaker raril giral "
            "WATCHED: sell skooma: price reply (Choice 1) [click #1, before its result]") in log
    assert "TEXT 823125861218767791 (sell_skooma_v1.0.ESP) WATCHED" in log
    assert re.search(r"LOOKUP script .*asked by .*MenuDialog\.lua:3 \[click #1, before its result\]", log), log
    assert "CLICK DONE #1" in log and "result not yet started" in log
    assert "BUTTONS 2: 'Yes', 'No'" in log
    assert ("VERDICT click #1 'How much?': picked 823125861218767791 (sell_skooma_v1.0.ESP) (watched: sell skooma: "
            "price reply (Choice 1)) but its result never reached infoResponse although it has one: SKIPPED; "
            "lookups during it: 2, from Lua: 1") in log


@need_lua
def test_choice_reply_result_ran_gets_a_ran_verdict(tmp_path):
    run(tmp_path, r"""
fire("uiActivated", { element = menu, newlyCreated = true }, "MenuDialog")
content.children = { block("Yes"), block("No") }
update()
clickOn(content.children[1], function()
  lookup("clickAnswer", dialRegister, register)
  respond(register, dialRegister, "PCRaiseRank\nModDisposition 5\nJournal \"IEO_JoinIEO\" 20", true)
  local recolour = dofile(LIBDIR .. "/UI Expansion/MenuDialog.lua")
  recolour(dialOther, topicInfo)
end)
content.children = {}
update()
fire("menuExit", {})
print("OK")
""", cfg="enabled = true")
    log = trace_log(tmp_path)
    assert "RESULT> 97804943224158099" in log and "PCRaiseRank | ModDisposition 5 | Journal" in log
    assert re.search(r"LOOKUP script .*MenuDialog\.lua:3 \[click #1, after its result\]", log), log
    assert "BUTTONS 0" in log
    assert re.search(r"VERDICT click #1 'Yes': picked 97804943224158099 .*\(watched: Imperial Employment Office: "
                     r"register \(Choice 1\)\), result RAN", log), log
    assert "DIALOGUE CLOSED" in log


@need_lua
def test_another_infos_text_read_by_lua_in_a_click_is_named_and_flagged(tmp_path):
    run(tmp_path, r"""
fire("uiActivated", { element = menu, newlyCreated = true }, "MenuDialog")
content.children = { block("Yes"), block("No") }
update()
-- stands in for the old AFFresh patch: an infoFilter handler that loads every candidate's text
local reader = load([[
  fire("infoGetText", { info = topicInfo })
]], "@C:/Morrowind/Data Files/MWSE/mods/mwsuite/mwpluginpatches/patches/affreshShippingLog.lua")
clickOn(content.children[1], function()
  lookup("clickAnswer", dialRegister, register)
  engine("infoGetText", { info = register })          -- the game shows the picked reply: fine
  reader()
  respond(register, dialRegister, "Journal AF_BraggingRights 10", true)
end)
fire("menuExit", {})
assert(textCount() == 0, "the trace read an info's text")
print("OK")
""", cfg="enabled = true")
    log = trace_log(tmp_path)
    assert re.search(r"TEXT 97804943224158099 .*\[click #1, before its result\], read by engine", log), log
    assert re.search(r"TEXT 2222 \(Morrowind\.esm\) \[click #1, before its result\], read by "
                     r"mwsuite\\mwpluginpatches\\patches\\affreshShippingLog\.lua:1", log), log
    assert re.search(r"VERDICT click #1 'Yes': picked 97804943224158099 .*result RAN; .*WARNING: Lua read another "
                     r"INFO's text during the click before its result \(2222 by mwsuite\\mwpluginpatches"
                     r"\\patches\\affreshShippingLog\.lua:1\)", log), log


@need_lua
def test_a_result_command_another_info_already_ran_is_flagged(tmp_path):
    run(tmp_path, r"""
respond(topicInfo, dialOther, "Journal AF_BraggingRights 10", true)    -- a greeting, say
respond(topicInfo, dialOther, "Journal AF_BraggingRights 10", true)    -- the same INFO again: fine
respond(merta, dialOther, "Goodbye", true)
fire("uiActivated", { element = menu, newlyCreated = true }, "MenuDialog")
content.children = { block("Yes") }
update()
clickOn(content.children[1], function()
  lookup("clickAnswer", dialRegister, register)
  respond(register, dialRegister, "Journal AF_BraggingRights 10\n", true)
end)
fire("menuExit", {})
-- a fresh session forgets the commands
T.config.enabled = false; T.apply(); T.config.enabled = true; T.apply()
respond(merta, dialOther, "Journal AF_BraggingRights 10", true)
fire("menuExit", {})
print("OK")
""", cfg="enabled = true")
    log = trace_log(tmp_path)
    assert log.count("(same command as INFO") == 1, log
    assert "RESULT> 97804943224158099" in log and "(same command as INFO 2222)" in log
    assert re.search(r"VERDICT click #1 'Yes': .*result RAN; .*WARNING: its result command is the same as "
                     r"INFO 2222's", log), log


@need_lua
def test_watched_filter_verdicts_and_lua_walk_summary(tmp_path):
    run(tmp_path, r"""
local walker = load([[
  for _, inf in ipairs({ skoomaAsk, skoomaPrice }) do
    fire("infoFilter", { dialogue = dialSkooma, info = inf, reference = raril, passes = inf == skoomaPrice })
  end
  fire("dialogueFiltered", { context = 7, dialogue = dialSkooma, info = skoomaPrice, reference = raril })
]], "@C:/Morrowind/Data Files/MWSE/mods/SomeMod/main.lua")
walker()
print("OK")
""", cfg="enabled = true")
    log = trace_log(tmp_path)
    assert "WATCH filter 823125861218767791 (sell skooma: price reply (Choice 1)) for raril giral: passes=true" in log
    assert "WALK topic 'skooma' speaker raril giral: 2 candidate(s) tried, asked by SomeMod\\main.lua:2" in log


@need_lua
def test_text_only_in_a_click_or_for_watched_infos_and_quiet_lines_are_buffered(tmp_path):
    run(tmp_path, r"""
-- a save load: thousands of unrelated text fetches outside any click
local ids0 = idCount()
for i = 1, 2000 do engine("infoGetText", { info = topicInfo }) end
assert(idCount() == ids0, "read info.id for unrelated text fetches")
-- unrelated lookups outside a click are written but not flushed one by one
local f0 = flushes
for i = 1, 50 do lookup("script", dialOther, topicInfo) end
assert(flushes == f0, "flushed quiet lines one by one: " .. (flushes - f0))
-- a watched info's text is logged (and flushed) even outside a click
engine("infoGetText", { info = skoomaPrice })
assert(flushes == f0 + 1, "watched line not flushed")
-- inside a choice click every text fetch is logged and flushed
fire("uiActivated", { element = menu, newlyCreated = true }, "MenuDialog")
content.children = { block("How much?") }
update()
local f1 = flushes
clickOn(content.children[1], function()
  lookup("clickAnswer", dialSkooma, skoomaPrice)
  engine("infoGetText", { info = merta })
end)
assert(flushes >= f1 + 3, "click lines not flushed")
runTimers()
-- leaving the menu flushes whatever is buffered
local f2 = flushes
lookup("script", dialOther, topicInfo)
fire("menuExit", {})
assert(flushes > f2, "menuExit did not flush")
assert(textCount() == 0, "the trace read an info's text")
print("OK")
""", cfg="enabled = true")
    log = trace_log(tmp_path)
    assert log.count("TEXT 2222") == 0, "unrelated text outside a click was logged"
    assert "TEXT 823125861218767791 (sell_skooma_v1.0.ESP) WATCHED" in log
    assert "TEXT 1111 (GoVH.esp) [click #1, before its result]" in log
    assert log.count("LOOKUP script topic 'latest rumors'") == 51


def test_files_are_utf8_lf_without_bom():
    for p in (MAIN, os.path.join(ROOT, "lua tools", "mwdialogtrace-metadata.toml"), __file__):
        data = open(p, "rb").read()
        assert not data.startswith(b"\xef\xbb\xbf"), p
        assert b"\r" not in data, p
        data.decode("utf-8")


def test_never_touches_text_or_changes_a_conversation():
    text = io.open(MAIN, encoding="utf-8").read()
    code = re.sub(r"--\[\[.*?\]\]|--[^\n]*", "", text, flags=re.S)
    assert not re.search(r"\b(info|inf|chosen|e\.info|w\.info|list)\.text\b|\be\.text\b", code), "reads info text"
    assert not re.search(r"\be\.(passes|block|claim|text)\s*=[^=]", code), "changes a conversation"
    for bad in ("loadOriginalText", ":destroy(", "visible ="):
        assert bad not in code, bad


def test_registered_with_the_suite():
    own = json.load(io.open(os.path.join(SUITE, "ownmods.json"), encoding="utf-8"))["ownMods"]
    assert "mwdialogtrace" in own
    menu = io.open(os.path.join(SUITE, "mwmanagermenu", "main.lua"), encoding="utf-8").read()
    names = re.findall(r'"([^"]+)"', re.search(r"local SUITE = \{(.*?)\}", menu, re.S).group(1))
    assert "mwdialogtrace" in names
    assert 'mwdialogtrace = "Dialogue Trace"' in menu


@need_lua
def test_luajit_loads_the_module():
    path = MAIN.replace("\\", "/")
    r = subprocess.run([LUAJIT, "-e", f"assert(loadfile([[{path}]]))"], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr


@need_lua
def test_result_script_stopped_or_blocked_in_script_execute(tmp_path):
    # Raflod the Braggart (2026-11-30): his result passed infoResponse and postInfoResponse came, so the trace
    # said RESULT RAN, but mwperformers held his script in scriptExecute and Journal AF_BraggingRights 10 never ran
    run(tmp_path, r"""
tes3.event = { scriptExecute = "scriptExecute" }
local function respondRun(inf, cmd)
  local e = engine("infoResponse", { info = inf, dialogue = dialOther, command = cmd, reference = raril })
  if not e.block then
    engine("scriptExecute", { info = inf, reference = raril })
    engine("postInfoResponse", { info = inf, dialogue = dialOther, reference = raril })
  end
end
local function traceHooks()
  local n = 0
  for _, fn in ipairs({ "scriptExecute|" }) do
    local _, names = event.count()
    if names:find(fn, 1, true) then n = n + 1 end
  end
  return n
end
respondRun(merta, "Journal VH_Merta 1")
assert(traceHooks() == 0, "the scriptExecute observers stay only while a result is pending")
event.add("scriptExecute", function(e) if e.info == topicInfo then return false end end, 50)
respondRun(topicInfo, "Journal AF_BraggingRights 10")
event.add("scriptExecute", function(e) if e.info == register then e.block = true end end, 40)
respondRun(register, "Goodbye")
fire("menuExit", {})
print("OK")
""", cfg="enabled = true")
    log = trace_log(tmp_path)
    assert "RESULT RAN 1111 (GoVH.esp), its script ran" in log
    assert "!! RESULT SCRIPT STOPPED 2222" in log and "RESULT RAN 2222" not in log
    assert "!! RESULT SCRIPT BLOCKED 97804943224158099" in log


@need_lua
def test_settings_save_keeps_topic_population_switch(tmp_path):
    run(tmp_path, r"""
local function stub() return setmetatable({}, { __index = function() return function() return stub() end end }) end
local tpl
mwse.mcm.createTemplate = function() tpl = stub() return tpl end
fire("modConfigReady", {})
T.config.logTopicPopulation = true
tpl.onClose()
assert(saved and saved.logTopicPopulation == true, "logTopicPopulation not saved")
print("OK")
""")
