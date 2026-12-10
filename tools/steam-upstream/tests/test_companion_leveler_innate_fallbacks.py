"""Companion Leveler's Ability List after an update: the hook finds the list by Companion Leveler's named elements
(kl_abList_block, kl_abList_listItem_<n>) instead of a fixed child path, falls back to uiActivated when
createWindow cannot be wrapped, logs once and switches off for the session when the layout is unknown, and never
adds the "Innate:" heading twice."""
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
PATCHES = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite", "mwpluginpatches", "patches")
pytestmark = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")

# SHAPE picks how Companion Leveler's menu is built:
#   normal       kl_abList_block > thin border > scroll pane (as released)
#   wrapper      an update put another block between kl_abList_block and the border (fixed child path breaks)
#   no_scroll_api  the scroll pane has no getContentElement; the list entries kl_abList_listItem_<n> are still named
#   unknown      nothing recognisable under kl_abList_block
# HOOK: wrap (createWindow exists) | uiactivated (the module has no createWindow) | missing (no module)
HARNESS = r"""
local function check(ok, what) if not ok then error(what, 2) end end
local cfg = { enabled = true, companionLevelerInnateEnabled = true, isCompanionLevelerInstalled = function() return true end }
package.preload["mwpluginpatches.config"] = function() return cfg end
local logs = {}
package.preload["suitelog"] = function() return { info = function(m, ...) logs[#logs + 1] = string.format(m, ...) end } end
package.preload["companionLeveler.tables"] = function() return { version = 3.41 } end

local SHAPE = "SHAPE_VALUE"
local function node(name)
  local e = { name = name, children = {}, ids = {} }
  function e:add(child) self.children[#self.children + 1] = child; child.parent = self; return child end
  function e:findChild(id)
    if self.ids[id] then return self.ids[id] end
    for _, c in ipairs(self.children) do local f = c:findChild(id); if f then return f end end
  end
  return e
end
local function contentElement()
  local c = node("content")
  function c:createLabel(t) local l = node("label"); l.text = t.text; self:add(l); return l end
  return c
end

local menu, content
local function buildMenu()
  menu = node("menu"); menu.id = "kl_abList_menu"
  local block = menu:add(node("block")); menu.ids["kl_abList_block"] = block
  content = contentElement()
  if SHAPE == "normal" or SHAPE == "no_scroll_api" then
    local border = block:add(node("border"))
    local pane = border:add(node("pane"))
    if SHAPE == "normal" then pane.getContentElement = function() return content end end
  elseif SHAPE == "wrapper" then
    local wrapper = block:add(node("wrapper"))
    local border = wrapper:add(node("border"))
    local pane = border:add(node("pane"))
    pane.getContentElement = function() return content end
  elseif SHAPE == "index_only" then
    -- the scroll pane is the border's first child by position, but it is not reachable through the children list
    local border = { children = {} }
    local pane = { getContentElement = function() return content end }
    border.children[1] = pane
    block.children[1] = border
    block.children = setmetatable({ [1] = border }, { __index = function() return nil end, __len = function() return 0 end })
  end
  if SHAPE == "no_scroll_api" then
    block.children[1].children[1]:add(content)       -- the pane holds the content, but has no getContentElement
    for i = 1, 3 do
      local item = content:add(node("item")); item.text = "Ability " .. i
      block.ids["kl_abList_listItem_" .. i] = item   -- entries sit under kl_abList_block
    end
  end
  menu.updateLayout = function() end
end

local open = false
tes3ui = { registerID = function(s) return s end, getPalette = function() return {} end,
           findMenu = function(id) return open and id == "kl_abList_menu" and menu or nil end }
tes3 = { objectType = { npc = 1, creature = 2 }, spellType = { spell = 0, ability = 1, power = 5 }, palette = { headerColor = "h", disabledColor = "d" } }

local handlers = {}
event = { register = function(name, fn) handlers[name] = fn end }
local HOOK = "HOOK_VALUE"
local abList = {}
if HOOK ~= "uiactivated" then
  abList.createWindow = function(ref) abList.reference = ref; buildMenu(); open = true; return "made" end
end
if HOOK == "missing" then
  package.preload["companionLeveler.menus.abilityList"] = function() error("no companionLeveler") end
else
  package.preload["companionLeveler.menus.abilityList"] = function() return abList end
end

package.path = [[PATCHES\?.lua;]] .. package.path
local patch = require("companionLevelerInnate")
local juib = { object = { objectType = tes3.objectType.npc, spells = { { id = "racial_ab", name = "Eye of Night", castType = 5 },
                                     { id = "res_x", name = "Resist Disease", castType = 1 } } } }

local function openList(ref)
  if HOOK == "uiactivated" then
    abList.reference = ref; buildMenu(); open = true
    handlers.uiActivated({ element = menu })
  else
    abList.createWindow(ref)
  end
end
local function texts()
  local out = {}
  for _, l in ipairs(content.children) do if l.name == "label" then out[#out + 1] = l.text end end
  return table.concat(out, "|")
end
local function countLogs(part)
  local n = 0
  for _, l in ipairs(logs) do if l:find(part, 1, true) then n = n + 1 end end
  return n
end
BODY
print("ok")
"""


def run(body, shape="normal", hook="wrap"):
    script = (HARNESS.replace("PATCHES", PATCHES).replace("SHAPE_VALUE", shape).replace("HOOK_VALUE", hook)
              .replace("BODY", body))
    out = subprocess.run([LUAJIT, "-"], input=script, capture_output=True, text=True, cwd=ROOT, timeout=60)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr


EXPECTED = "Innate:|Eye of Night (Power)|Resist Disease (Ability)"


@pytest.mark.parametrize("shape", ["normal", "wrapper"])
def test_the_list_is_found_by_the_named_block_whatever_sits_between(shape):
    run(r"""
check(patch.init() == true, "the hook installs")
openList(juib)
check(texts() == "EXPECTED", texts())
check(countLogs("layout is not") == 0, table.concat(logs, "\n"))
""".replace("EXPECTED", EXPECTED), shape=shape)


def test_without_a_scroll_pane_api_the_parent_of_a_list_entry_is_used():
    run(r"""
check(patch.init() == true, "the hook installs")
openList(juib)
check(texts() == "EXPECTED", texts())
""".replace("EXPECTED", EXPECTED), shape="no_scroll_api")


def test_the_old_index_path_is_the_last_resort():
    run(r"""
check(patch.init() == true, "the hook installs")
openList(juib)
check(texts() == "EXPECTED", texts())
""".replace("EXPECTED", EXPECTED), shape="index_only")


def test_ui_activated_fallback_when_create_window_cannot_be_wrapped():
    run(r"""
check(patch.init() == true, "the uiActivated fallback installs")
check(handlers.uiActivated ~= nil, "uiActivated registered")
handlers.uiActivated({ element = { id = "MenuDialog" } })
openList(juib)
check(texts() == "EXPECTED", texts())
check(countLogs("through uiActivated") == 1, table.concat(logs, "\n"))
""".replace("EXPECTED", EXPECTED), hook="uiactivated")


def test_no_ability_list_module_logs_once_and_does_not_hook():
    run(r"""
check(patch.init() == false, "nothing to hook")
check(patch.init() == false, "again")
check(handlers.uiActivated == nil, "no uiActivated without the module")
check(countLogs("Ability List not found") == 1, table.concat(logs, "\n"))
""", hook="missing")


def test_unknown_layout_logs_once_and_switches_off_for_the_session():
    run(r"""
check(patch.init() == true, "the hook installs")
openList(juib)
openList(juib)
openList(juib)
local want = "[mwpluginpatches] Companion Leveler (Companion Leveler 3.41): the Ability List layout is not the one"
check(countLogs(want) == 1, "logged once: " .. table.concat(logs, "\n"))
check(countLogs("innate abilities not shown:") == 0, "no error log: " .. table.concat(logs, "\n"))
""", shape="unknown")


def test_the_innate_heading_is_never_added_twice():
    run(r"""
check(patch.init() == true, "the hook installs")
openList(juib)
-- a second pass over the same open menu (as the uiActivated fallback would do)
patch.addSection(juib)
check(texts() == "EXPECTED", texts())
-- reopened: Companion Leveler builds the menu anew, so the heading is added again, once
openList(juib)
check(texts() == "EXPECTED", texts())
""".replace("EXPECTED", EXPECTED))
