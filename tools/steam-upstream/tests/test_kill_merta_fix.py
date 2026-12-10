"""mwpluginpatches: Guild of Vampire Hunters Kill Merta fix (patches/killMertaFix.lua).

VH_Merta index 1 is flagged Finished, so the Vivec rumor's "Journal VH_Merta 1"
completes the quest. The rumor's result is rewritten on infoResponse to
"SetJournalIndex VH_Merta 1" (blocked, then run again with runLegacyScript), and
the one journal event from that call is stopped before other mods see it. The
journal info keeps its Finished flag. The rumor INFO is also blocked when the
speaker is an Ordinator matched by name or by id (YAGD Guard-class ids such as
SP_ordinator wan slip past NotClass Ordinator), or when the speaker's script
declares a NoLore local (vanilla rumors use NotLocal NoLore; this one does not).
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
local handlers, logs, mods, ran = {}, {}, { ["Guild of Vampire Hunters.ESP"] = true }, {}
local downstream = {}
package.preload["suitescript"] = function() return { context = function(ref) return ref and ref.context end } end  -- script instances are suitescript's test (test_fnf_lore)
event = {
  register = function(name, fn, opts)
    local n = tostring(name)
    handlers[n] = handlers[n] or {}
    for _, h in ipairs(handlers[n]) do if h.fn == fn then return end end
    local h = { fn = fn, priority = (opts and opts.priority) or 0 }
    local list = handlers[n]
    local pos = #list + 1
    for i, other in ipairs(list) do if h.priority > other.priority then pos = i break end end
    table.insert(list, pos, h)
  end,
  unregister = function(name, fn)
    local list = handlers[tostring(name)] or {}
    for i = #list, 1, -1 do if list[i].fn == fn then table.remove(list, i) end end
  end,
}
-- mirrors MWSE event.trigger: a callback returning false stops the rest
function fire(name, e)
  e = e or {}
  for _, h in ipairs(handlers[tostring(name)] or {}) do
    if h.fn(e) == false then e.claim = true break end
  end
  return e
end
mwse = { log = function(fmt, ...) logs[#logs + 1] = string.format(fmt, ...) end, loadConfig = function() return nil end }
tes3 = {
  event = setmetatable({}, { __index = function(_, k) return k end }),
  player = { id = "player" },
  isModActive = function(name) return mods[name] == true end,
  getScript = function() return nil end,
  getObject = function() return nil end,
  findDialogue = function() return nil end,
  getDialogueInfo = function() return nil end,
  findQuest = function() return nil end,
  getJournalIndex = function() return 0 end,
  isInitialized = function() return false end,
  findGlobal = function() return nil end,
  getSound = function() return nil end,
  runLegacyScript = function(p)
    ran[#ran + 1] = p
    if p.command:find("SetJournalIndex VH_Merta 1", 1, true) then
      fire("journal", { topic = { id = "VH_Merta" }, index = 1, new = true, info = { isQuestFinished = true } })
    end
    return true
  end,
}
package.path = [[SUITE/?.lua;]] .. package.path
lfs = { fileexists = function() return false end }

local function check(ok, what) if not ok then error(what, 2) end end
local RUMOR = { id = "2752622354292611467" }
local function offer(speaker, info, passes, ref)
  return fire("infoFilter", { info = info or RUMOR, passes = passes ~= false, actor = speaker,
    reference = ref or (speaker and { object = speaker, baseObject = speaker }) })
end
local function script(vars)
  return { getVariableData = function() return vars end }
end

package.loaded["mwpluginpatches.config"] = nil
package.loaded["mwpluginpatches.patches.killMertaFix"] = nil
local cfg = require("mwpluginpatches.config")
check(cfg.isGuildOfVampireHuntersActive() == true and cfg.killMertaFixEnabled == true, "default on when the ESP is active")

local patch = require("mwpluginpatches.patches.killMertaFix")
-- a notification mod (SSQN) listening at default priority
event.register("journal", function(e) downstream[#downstream + 1] = e end)
check(patch.init() == true, "init with the plugin")
check(#(handlers["infoResponse"] or {}) == 1 and #(handlers["infoFilter"] or {}) == 1, "infoFilter and infoResponse hooks")
check(#(handlers["loaded"] or {}) == 0, "no loaded hook: saves are not repaired")
check(handlers["journal"][1].priority > 0, "journal guard runs before other mods")
check(patch.init() == true and #(handlers["infoResponse"]) == 1, "init is idempotent")

-- command rewrite
check(patch.rewriteCommand("Journal VH_Merta 1") == "SetJournalIndex VH_Merta 1", "plain rewrite")
check(patch.rewriteCommand('journal, "VH_Merta", 1\r\n') == "SetJournalIndex VH_Merta 1", "quoted, comma, CRLF")
check(patch.rewriteCommand("ModDisposition 5\r\nJournal VH_Merta 1 ; rumor\r\nAddTopic \"x\"") ==
  "ModDisposition 5\r\nSetJournalIndex VH_Merta 1\r\nAddTopic \"x\"", "other lines kept in order")
check(patch.rewriteCommand("Journal VH_Merta 10") == nil, "index 10 untouched")
check(patch.rewriteCommand("Journal VH_Merta 100") == nil, "index 100 untouched")
check(patch.rewriteCommand("Journal VH_Other 1") == nil, "other quests untouched")
check(patch.rewriteCommand("") == nil and patch.rewriteCommand(nil) == nil, "empty is nil")

-- infoResponse: rumor is blocked and re-run, journal event is stopped
local e = fire("infoResponse", { command = "Journal VH_Merta 1", info = RUMOR, reference = { id = "meril" }, dialogue = { id = "latest rumors" } })
check(e.block == true, "rumor result blocked")
check(#ran == 1 and ran[1].command == "SetJournalIndex VH_Merta 1", "rewritten command run")
check(ran[1].reference.id == "meril", "run on the speaker")
check(#downstream == 0, "notification mods do not see the rewritten journal set")

-- a later real journal update still reaches other mods
fire("journal", { topic = { id = "VH_Merta" }, index = 10, new = false })
fire("journal", { topic = { id = "VH_Merta" }, index = 1, new = true })
check(#downstream == 2, "journal events outside the rewrite pass through")

-- other infos with a Merta command are left alone
e = fire("infoResponse", { command = "Journal VH_Merta 1", info = { id = "999" }, reference = {} })
check(e.block ~= true and #ran == 1, "only the rumor INFO is rewritten")
e = fire("infoResponse", { command = 'Journal "VH_Merta" 10', info = RUMOR, reference = {} })
check(e.block ~= true and #ran == 1, "no Journal VH_Merta 1 line, nothing done")
e = fire("infoResponse", { command = "Journal VH_Merta 1", info = RUMOR, reference = {}, block = true })
check(#ran == 1, "already blocked by another mod: left alone")
e = fire("infoResponse", { command = "", info = RUMOR })
check(e.block ~= true, "empty command")

-- runLegacyScript error is logged, flag is cleared
local realRun = tes3.runLegacyScript
tes3.runLegacyScript = function() error("boom") end
e = fire("infoResponse", { command = "Journal VH_Merta 1", info = RUMOR, reference = {} })
check(e.block == true and logs[#logs]:find("boom", 1, true), "failure logged")
tes3.runLegacyScript = realRun
fire("journal", { topic = { id = "VH_Merta" }, index = 1 })
check(#downstream == 3, "guard does not stay armed after a failure")

-- Ordinator rumor filter: id, name, and a regular citizen
e = offer({ id = "SP_ordinator wan", name = "Ordinator Wan", class = "Guard" })
check(e.passes == false, "YAGD Guard-class ordinator blocked by id")
e = offer({ id = "yagd_guard_01", name = "Ordinator", class = "Guard" })
check(e.passes == false, "ordinator blocked by name")
e = offer({ id = "meril hlaano", name = "Meril Hlaano", class = "Noble" })
check(e.passes == true, "a regular citizen still tells the rumor")
e = offer({ id = "SP_ordinator wan", name = "Ordinator Wan" }, { id = "19688155412090520273" })
check(e.passes == true, "other rumor lines from an ordinator are left alone")
e = offer({ id = "SP_ordinator wan", name = "Ordinator Wan" }, RUMOR, false)
check(e.passes == false, "an already-failing filter stays failing")

-- NoLore filter
e = offer({ id = "IEO_augustus_severinus", name = "Augustus Severinus", script = script({ NoLore = { type = "s" }, state = {} }) })
check(e.passes == false, "NoLore speaker blocked")
e = offer({ id = "td_npc", name = "Someone", script = script({ T_Local_NoLore = {} }) })
check(e.passes == false, "T_Local_NoLore speaker blocked")
e = offer({ id = "x", name = "Scripted Citizen", script = script({ doOnce = {} }) })
check(e.passes == true, "script without NoLore still tells it")
e = offer({ id = "x", name = "Scripted Citizen", script = script({ nolore = {} }) }, { id = "19688155412090520273" })
check(e.passes == true, "NoLore check only for the GoVH rumor")
local ctxRef = { context = setmetatable({}, { __index = function(_, k) if k == "NoLore" then return 0 end end }) }
e = offer({ id = "y", name = "Context Only" }, RUMOR, true, ctxRef)
check(e.passes == false, "context fallback finds NoLore")
check(patch.isNoLoreSpeaker({ actor = { id = "z" } }) == false, "no script, no context")

package.loaded["mwpluginpatches.config"] = nil
package.loaded["mwpluginpatches.patches.killMertaFix"] = nil
mods["Guild of Vampire Hunters.ESP"] = false
local off = require("mwpluginpatches.config")
check(off.isGuildOfVampireHuntersActive() == false and off.killMertaFixEnabled == false, "default off when the plugin is missing")
print("ok")
"""


def test_kill_merta_fix(tmp_path):
    script = BOOT.replace("SUITE", SUITE)
    out = subprocess.run([LUAJIT, "-"], input=script, capture_output=True, text=True, cwd=str(tmp_path), timeout=60)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr


def test_no_per_frame_or_flag_writes():
    with open(os.path.join(MOD, "patches", "killMertaFix.lua"), encoding="utf-8") as f:
        src = f.read()
    for banned in ("simulate", "enterFrame", "timer.", "writeBytes", "isQuestFinished = false", "tes3.event.loaded"):
        assert banned not in src, banned
    assert "runLegacyScript" in src and "SetJournalIndex VH_Merta 1" in src


def test_wired_into_main_mcm_and_metadata():
    def read(*parts):
        with open(os.path.join(*parts), encoding="utf-8") as f:
            return f.read()
    main = read(MOD, "main.lua")
    assert 'require("mwpluginpatches.patches.killMertaFix")' in main
    assert "killMertaFix" in main
    assert 'id = "killMertaFixEnabled"' in read(MOD, "mcm.lua")
    assert "isGuildOfVampireHuntersActive" in read(MOD, "config.lua")
    assert "Quests" in read(MOD, "mcm.lua")
    meta = read(ROOT, "lua tools", "mwpluginpatches-metadata.toml")
    assert "Kill Merta" in meta
    assert "killMertaFix" in read(ROOT, "docs", "MORE_INFO.md")


def test_files_are_utf8_lf_without_bom():
    for rel in ("patches/killMertaFix.lua", "config.lua", "main.lua", "mcm.lua"):
        with open(os.path.join(MOD, rel), "rb") as f:
            data = f.read()
        assert not data.startswith(b"\xef\xbb\xbf") and b"\r\n" not in data, rel
        data.decode("utf-8")
    for rel in (os.path.join(ROOT, "lua tools", "mwpluginpatches-metadata.toml"),
                os.path.join(ROOT, "docs", "MORE_INFO.md"),
                os.path.join(ROOT, "tests", "test_kill_merta_fix.py")):
        with open(rel, "rb") as f:
            data = f.read()
        assert not data.startswith(b"\xef\xbb\xbf") and b"\r\n" not in data, rel


def test_luajit_loadfile_patch():
    path = os.path.join(MOD, "patches", "killMertaFix.lua")
    out = subprocess.run([LUAJIT, "-e", "assert(loadfile([[%s]]))" % path.replace("\\", "/")],
                         capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stdout + out.stderr
