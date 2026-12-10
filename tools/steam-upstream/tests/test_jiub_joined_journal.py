"""Friends & Frens: Jiub's stage 1 journal entry is shown as 'joined' once his companion variable is 1, through
textFixes.addJournalSwap: the journal book page is rewritten as it is drawn, the quest stage is not touched, and the
join is remembered in the player's data (it survives Jiub being unloaded; a new game starts without it)."""
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
MOD = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite", "mwpluginpatches").replace("\\", "/")
SUITE = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite").replace("\\", "/")
pytestmark = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")

SCRIPT = r"""
package.path = [[SUITE/?.lua;]] .. package.path
local handlers = {}
package.loaded["suitelog"] = { info = function() end }
event = {
  register = function(n, f) handlers[n] = handlers[n] or {} table.insert(handlers[n], f) end,
  unregister = function(n, f) for i, g in ipairs(handlers[n] or {}) do if g == f then table.remove(handlers[n], i) return end end end,
}
local function fire(n, e) for _, f in ipairs({ unpack(handlers[n] or {}) }) do f(e or {}) end end
mwse = { log = function() end }
package.loaded["mwpluginpatches.config"] = { textFixesEnabled = false }   -- the swap works with typo fixes off
tes3ui = { registerID = function(n) return n end }
local jiub
tes3 = { event = setmetatable({}, { __index = function(_, k) return k end }),
  player = { data = {} },
  getReference = function(id) return id == "aa_comp_jiub" and jiub or nil end }
local function makeJiub(companion)
  jiub = { attachments = { variables = { script = {}, scriptVariables = {} } }, context = { companion = companion } }
end
package.loaded["mwpluginpatches.patches.textFixes"] = assert(loadfile("MOD/patches/textFixes.lua"))()
local T = package.loaded["mwpluginpatches.patches.textFixes"]
assert(T.init() == false, "typo fixes are off")
local J = assert(loadfile("MOD/patches/jiubJoinedJournal.lua"))()
assert(J.init())
assert(handlers.uiActivated and #handlers.uiActivated == 1, "the journal hook is registered by the swap")

-- the stored entry as the journal book shows it: topic links and a wrap
local STORED = "I was told @Jiub# was looking for me in @Seyda Neen#. I should talk to him if I want company on\nmy journeys."
local function draw()
  local hyper = { id = "MenuBook_hypertext", text = STORED }
  local layouts = 0
  local page = { children = { hyper }, updateLayout = function() layouts = layouts + 1 end }
  local menu = { findChild = function(_, id) return id == "MenuBook_page_1" and page or nil end }
  local after
  handlers.uiActivated[1]({ newlyCreated = true, element = { registerAfter = function(_, n, f) after = f end } })
  after({ source = { getTopLevelMenu = function() return menu end } })
  return hyper.text, layouts
end

fire("loaded")
assert(#(handlers.menuExit or {}) == 1, "watching for the join")
makeJiub(0)
local text, layouts = draw()
assert(text == STORED and layouts == 0, "not joined: the entry is left as it is")

makeJiub(1)                       -- he joins in dialogue; leaving the menu sees it
fire("menuExit")
assert(tes3.player.data.mwpluginpatches_jiubJoined == true)
assert(#handlers.menuExit == 0, "the menu check comes off once the join is seen")
text, layouts = draw()
assert(text == J.JOINED_TEXT and layouts == 1, text)

jiub = nil                        -- unloaded, or his script not attached: the join is remembered
assert(draw() == J.JOINED_TEXT)
makeJiub(0)                       -- told to wait
assert(draw() == J.JOINED_TEXT)
assert(T.fixJournalText("Jiub left. He promised we'd meet again, sooner or later.") == nil, "other entries untouched")

tes3.player = { data = {} }       -- a new game
jiub = { context = { companion = 1 } }   -- a script with no instance attached is never read
fire("loaded")
assert(draw() == STORED and #handlers.menuExit == 1)
print("ok")
"""


def test_jiub_entry_swaps_once_he_joins_and_stays():
    script = SCRIPT.replace("SUITE", SUITE).replace("MOD", MOD)
    out = subprocess.run([LUAJIT, "-"], input=script, capture_output=True, text=True, cwd=ROOT)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr
