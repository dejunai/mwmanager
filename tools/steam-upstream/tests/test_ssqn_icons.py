"""Stand-in for SSQN's icon table and MWSE's loose/archived asset lookup."""
from pathlib import Path
import os
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[1]
LUAJIT = Path(os.environ.get("MWMANAGER_LUAJIT", ROOT / "tools/luajit/luajit.exe"))
MOD = ROOT / "lua tools/MWSE/mods/mwsuite/mwpluginpatches/patches/ssqnIcons.lua"


@pytest.mark.skipif(not LUAJIT.is_file(), reason="LuaJIT not available")
def test_ssqn_uses_its_fallback_without_attempting_a_missing_icon():
    lua = r"""
local icons = { a = "\\Icons\\SSQN\\Missing.dds", b = "\\Icons\\SSQN\\Archive.dds",
    c = "\\Icons\\SSQN\\Missing.dds" }
local exists, calls = {
    ["Icons\\SSQN\\DEFAULT.dds"] = true, ["Icons\\SSQN\\Archive.dds"] = true
}, {}
tes3 = { getFileExists = function(path)
    calls[path] = (calls[path] or 0) + 1
    return exists[path] == true
end }
mwse = { log = function() error("routine repair should not log to MWSE.log") end }
local config = { ssqnIconsEnabled = false, isSsqnActive = function() return true end }
package.loaded["mwpluginpatches.config"] = config
package.loaded["SSQN.iconlist"] = icons
local patch = dofile([[MOD]])
patch.init()
assert(icons.a and not next(calls))
config.ssqnIconsEnabled = true
patch.init()
assert(icons.a == nil and icons.c == nil and icons.b)
assert(calls["Icons\\SSQN\\Missing.dds"] == 1)
"""
    result = subprocess.run([LUAJIT, "-"], input=lua.replace("MOD", MOD.as_posix()), text=True, capture_output=True)
    assert result.returncode == 0, result.stderr


@pytest.mark.skipif(not LUAJIT.is_file(), reason="LuaJIT not available")
def test_ssqn_guesses_only_from_plain_words_in_the_quest_name():
    lua = r"""
local icons = { MS_Listed = "\\Icons\\SSQN\\MW.dds", TR_m1 = "\\Icons\\SSQN\\TR.dds" }
local saved
tes3 = { getFileExists = function() return true end, dialogueType = { journal = 4 },
    dataHandler = { nonDynamicData = { dialogues = {} } } }
mwse = { log = function() end, saveConfig = function(_, t) saved = t end, loadConfig = function() return saved end }
local config = { ssqnIconsEnabled = false, ssqnGuessEnabled = true, isSsqnActive = function() return true end }
package.loaded["mwpluginpatches.config"] = config
package.loaded["suitelog"] = { info = function() end }
package.loaded["SSQN.iconlist"] = icons
local patch = dofile([[MOD]])
assert(patch.guess("The Vampire's Lair") == "Icons\\SSQN\\vamp.dds")
assert(patch.guess("Bounties of Gnisis") == nil, "only the plain word or its plural")
assert(patch.guess("Lost Rings") == "Icons\\SSQN\\M_Ring.dds")
assert(patch.guess("Bring It Home") == nil, "no match inside a word")
assert(patch.guess("A Favour for Fargoth") == nil)
local function quest(id, name)
    return { id = id, type = 4, info = { { isQuestName = true, text = name }, { text = "stage" } } }
end
tes3.dataHandler.nonDynamicData.dialogues = {
    quest("XX_Ring", "The Lost Ring"), quest("MS_Listed", "Some Map"), quest("TR_m1_Other", "A Map"),
    quest("XX_Plain", "A Favour"), { id = "Greeting 1", type = 2, info = {} },
}
local guessed, unlisted = patch.generate()
assert(guessed == 1 and unlisted == 2, guessed .. " " .. unlisted)
assert(icons.XX_Ring == "\\Icons\\SSQN\\M_Ring.dds" and icons.XX_Plain == nil)
assert(icons.MS_Listed == "\\Icons\\SSQN\\MW.dds" and icons.TR_m1_Other == nil, "SSQN's own entries win")
icons.XX_Ring = nil
patch.init()
assert(icons.XX_Ring == "\\Icons\\SSQN\\M_Ring.dds", "saved guesses come back at start-up")
"""
    result = subprocess.run([LUAJIT, "-"], input=lua.replace("MOD", MOD.as_posix()), text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
