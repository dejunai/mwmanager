"""Dialogue and journal typo fixes: read from the suite's typos.txt and the user's own file (made with notes the
first time, never overwritten), applied through infoGetText only to a line that still comes from that plugin,
under that topic, holding the wrong text."""
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
MOD = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite", "mwpluginpatches").replace("\\", "/")

SCRIPT = r"""
local handlers, logged = {}, {}
event = { register = function(n, f) handlers[n] = f end }
mwse = { log = function(fmt, ...) logged[#logged + 1] = string.format(fmt, ...) end }
package.loaded["mwpluginpatches.config"] = {}
local T = assert(loadfile("MOD/patches/textFixes.lua"))()
T.SHIPPED = "MOD/typos.txt"
T.USER = "@USERFILE@"
assert(T.init())
local f = assert(io.open("@USERFILE@", "rb")); local notes = f:read("*a"); f:close()
assert(notes:find("plugin | topic | wrong text | right text", 1, true), "the user's file is made with its notes")

local function get(mod, topic, original, preset)
  local e = { text = preset, info = { id = "1", sourceMod = mod, findDialogue = function() return { id = topic } end } }
  function e:loadOriginalText() return original end
  handlers.infoGetText(e)
  return e.text
end
local EGG = "My master loved the mea thatl I cooked for him, %PCName."
assert(get("Clean Tales of Seyda Neen.esp", "those eggs", EGG) == "My master loved the meat that I cooked for him, %PCName.")
assert(get("clean tales of seyda neen.esp", "Those Eggs", EGG):find("the meat that", 1, true), "case of plugin and topic")
assert(get("Other.esp", "those eggs", EGG) == nil, "the line now comes from another plugin")
assert(get("Clean Tales of Seyda Neen.esp", "eggs", EGG) == nil, "another topic")
assert(get("Clean Tales of Seyda Neen.esp", "those eggs", "My master loved the meat.") == nil, "a fixed or rewritten line")
assert(get("Clean Tales of Seyda Neen.esp", "those eggs", "x", "Ed: loved the mea thatl I cooked") ==
  "Ed: loved the meat that I cooked", "text another handler set is used, not the original")
assert(get("AFFresh.esm", "AF_NotSoGreatEscape", "asked me to find his fried, Sky-Crest, who") ==
  "asked me to find his friend, Sky-Crest, who", "a journal entry, by its quest id")
assert(get("Service_Requirements.esp", "Service Refusal",
  "I do not feel obligated to server you unless you were a member.") ==
  "I do not feel obligated to serve you unless you were a member.")

-- the user's own fixes, with any topic, and a line that can't be read
f = assert(io.open("@USERFILE@", "ab"))
f:write("My Mod.esp | * | teh | the\nnot a fix line\n")
f:close()
logged = {}
T.load()
assert(get("My Mod.esp", "Greeting 5", "I saw teh guard.") == "I saw the guard.", "a user fix, any topic")
assert(#logged == 1 and logged[1]:find("left out", 1, true), "an unreadable line is logged")
print("OK")
"""


@pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")
def test_typo_fixes_come_from_both_files_and_only_touch_their_line(tmp_path):
    user = (tmp_path / "mwpluginpatches_typos.txt").as_posix()
    got = subprocess.run([LUAJIT, "-"], input=SCRIPT.replace("MOD", MOD).replace("@USERFILE@", user),
                         capture_output=True, text=True)
    assert got.returncode == 0 and got.stdout.strip().endswith("OK"), got.stdout + got.stderr
