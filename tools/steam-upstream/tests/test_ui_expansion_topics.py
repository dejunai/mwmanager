"""UI Expansion's one-shot topic painter waits for the topic rows, whoever lays the dialogue menu out early."""
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
MOD = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite", "mwpluginpatches").replace("\\", "/")
pytestmark = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")

SCRIPT = r"""
local handlers, startup = {}, nil
event = { register = function(name, fn, o)
  if name == "initialized" then startup = fn end
  if name ~= "uiActivated" then return end
  local at, p = #handlers + 1, o and o.priority or 0
  for i, h in ipairs(handlers) do if h.p < p then at = i break end end
  table.insert(handlers, at, { f = fn, p = p })
end }
mwse = { log = function() end }
tes3 = { event = setmetatable({}, { __index = function(_, k) return k end }) }
local config = setmetatable({ enabled = true, uiExpansionTopicsEnabled = ENABLED, isUIExpansionActive = function() return true end },
  { __index = function(_, k) if k:match("^is") then return function() return false end end end })
table.insert(package.loaders, 2, function(name)
  if name == "mwpluginpatches.config" then return function() return config end end
  if name == "mwpluginpatches.patches.uiExpansionTopics" then return assert(loadfile("MOD/patches/uiExpansionTopics.lua")) end
  if name:match("^mwpluginpatches%.patches%.") then return function() return { init = function() end } end end
end)
assert(loadfile("MOD/main.lua"))()

-- MWSE's after-event loop: priorities, a boolean result ends it, the end is taken once, an erase leaves a dead slot
local function newMenu()
  local list, count = {}, 0
  local menu = { id = "MenuDialog", rows = 0, laidOut = 0, paints = {} }
  function menu:findChild(id) if id == "MenuDialog_a_topic" and self.rows > 0 then return {} end end
  function menu:registerAfter(ev, fn, p)
    assert(ev == "preUpdate")
    p = p or 0
    local at = count + 1
    for i = 1, count do if list[i].p < p then at = i break end end
    for i = count, at, -1 do list[i + 1] = list[i] end
    list[at], count = { f = fn, p = p }, count + 1
  end
  function menu:unregisterAfter(ev, fn)
    for i = 1, count do if list[i].f == fn then
      for j = i, count - 1 do list[j] = list[j + 1] end
      list[count], count = "dead", count - 1
      return true
    end end
  end
  function menu:updateLayout()
    self.laidOut = self.laidOut + 1                           -- the engine's own handler runs first
    local last = count
    for i = 1, last do
      assert(list[i] ~= "dead", "MWSE would call a moved-from function: crash")
      local result = list[i].f({ source = self })
      if type(result) == "boolean" then return end
    end
  end
  return menu
end
local function painter(e)                                    -- as UI Expansion's MenuDialog.lua registers it
  if not e.newlyCreated then return end
  local function first()
    assert(e.element:unregisterAfter("preUpdate", first))
    table.insert(e.element.paints, e.element.rows)
  end
  e.element:registerAfter("preUpdate", first)
end
local function earlyLayout(e) e.element:updateLayout() end   -- as ImmersiveTravel, for NPCs who offer travel

local function conversation(...)
  handlers = {}
  startup()                                                  -- the patch, through mwpluginpatches' own main
  for _, f in ipairs({ ... }) do event.register("uiActivated", f) end
  local menu = newMenu()
  for _, h in ipairs(handlers) do h.f({ newlyCreated = true, element = menu }) end
  menu:updateLayout()                                        -- a layout before the greeting has built the list
  menu.rows = 3
  menu:updateLayout()
  menu:updateLayout()
  return menu
end
local orders = { painterFirst = { painter, earlyLayout }, layoutFirst = { earlyLayout, painter }, alone = { painter } }
for name, order in pairs(orders) do
  local menu = conversation(unpack(order))
  if ENABLED then
    assert(#menu.paints == 1 and menu.paints[1] == 3, name .. ": painted with rows " .. tostring(menu.paints[1]))
  else
    assert(menu.paints[1] == 0, name .. ": left alone when switched off")
  end
  assert(menu.laidOut >= 3, "the engine's own layout always runs")
end
"""


@pytest.mark.parametrize("enabled", [True, False])
def test_the_painter_runs_once_and_only_with_rows(enabled):
    script = SCRIPT.replace("MOD", MOD).replace("ENABLED", str(enabled).lower())
    got = subprocess.run([LUAJIT, "-"], input=script, capture_output=True, text=True)
    assert got.returncode == 0, got.stderr


KEPT = r"""
local registered = {}
event = { register = function(name, fn) registered[name] = fn end }
mwse = { log = function() end }
tes3 = { event = setmetatable({}, { __index = function(_, k) return k end }) }
local P = assert(loadfile("MOD/patches/uiExpansionTopics.lua"))()
P.init()
local function row(info)
  local r = { name = "MenuDialog_a_topic", props = { MenuDialog_UIEXP_info = info } }
  function r:getPropertyObject(k) return self.props[k] end
  function r:removeProperty(k) self.props[k] = nil end
  return r
end
local orders, other = row({ id = "first response" }), { name = "PartScrollBar", getPropertyObject = function() end }
local pane = { children = { orders, other } }
local menu = {}
function menu:findChild(id)
  if id == "MenuDialog_a_topic" then return orders end
  if id == "MenuDialog_topics_pane" then return { findChild = function(_, c) return c == "PartScrollPane_pane" and pane or nil end } end
end
local preUpdate = {}
function menu:registerAfter(ev, fn, p) preUpdate.first = fn end
registered.uiActivated({ newlyCreated = true, element = menu })
preUpdate.first({ source = menu })
assert(orders.props.MenuDialog_UIEXP_info == nil, "the response UI Expansion kept is forgotten before its next refresh")
print("OK")
"""


def test_the_kept_response_is_forgotten_between_refreshes():
    """Caius Cosades: asking one topic moves his orders on, so another topic gives a new response; UI Expansion kept
    the old one on the row, never heard, and the row stayed amber after it was asked."""
    got = subprocess.run([LUAJIT, "-"], input=KEPT.replace("MOD", MOD), capture_output=True, text=True)
    assert got.returncode == 0 and got.stdout.strip().endswith("OK"), got.stdout + got.stderr


CLEARED = r"""
local registered = {}
event = { register = function(name, fn) registered[name] = fn end }
mwse = { log = function() end }
tes3 = { event = setmetatable({}, { __index = function(_, k) return k end }), player = { data = {} } }
local frame = {}
timer = { real = "real", delayOneFrame = function(f, kind) assert(kind == "real", "menus pause game time") table.insert(frame, f) end }
local P = assert(loadfile("MOD/patches/uiExpansionTopics.lua"))()
P.init()
local function row(info)
  local r = { name = "MenuDialog_a_topic", widget = { state = 1 }, left = 0,
    props = { PartHyperText_dialog = { getInfo = function() return info end } } }
  function r:getPropertyObject(k) return self.props[k] end
  function r:triggerEvent(ev) if ev == "mouseLeave" then self.left = self.left + 1 end end
  return r
end
local bg = row({ id = "bg1" })                                -- Background: its result runs ClearInfoActor
local function who(id) return { reference = { baseObject = { id = id } } } end
local other = row({ id = "o1" })                              -- never asked
local pane = { children = { bg, other } }
local menu = { props = { PartHyperText_actor = who("Caius") } }
function menu:getPropertyObject(k) return self.props[k] end
function menu:findChild(id)
  if id == "MenuDialog_a_topic" then return bg end
  if id == "MenuDialog_topics_pane" then return { findChild = function(_, c) return c == "PartScrollPane_pane" and pane or nil end } end
end
P.greyClearedRows({ source = menu })
assert(bg.widget.state == 1, "not greyed before it is heard")
registered.infoResponse({ info = { id = "o1" }, command = "Journal X 10", reference = who("Caius").reference })
registered.infoResponse({ info = { id = "bg1" }, command = "ClearInfoActor ; keeps it out of the journal", reference = who("Caius").reference })
local heard = tes3.player.data.mwpluginpatches_clearedHeardBy
assert(heard.bg1.caius and not heard.o1, "kept by response and speaker")
tes3ui = { findMenu = function(id) return id == "MenuDialog" and menu or nil end }
local preUpdate
function menu:registerAfter(ev, fn) preUpdate = fn end
registered.uiActivated({ newlyCreated = true, element = menu })
preUpdate({ source = menu }) preUpdate({ source = menu })
assert(#frame == 1, "one grey pass per frame")
assert(bg.widget.state == 1, "UI Expansion colours first")
frame[1]()
assert(bg.widget.state == 2 and bg.left == 1, "heard Background greys a frame later")
assert(other.widget.state == 1, "a topic whose response keeps its heard mark is left to UI Expansion")
-- the same response on an NPC it was never heard from stays amber, and greys once heard from that one
bg.widget.state, bg.left = 1, 0
menu.props.PartHyperText_actor = who("Fargoth")
P.greyClearedRows({ source = menu })
assert(bg.widget.state == 1 and bg.left == 0, "Background not heard from Fargoth stays amber")
registered.infoResponse({ info = { id = "bg1" }, command = "clearinfoactor", reference = who("Fargoth").reference })
P.greyClearedRows({ source = menu })
assert(bg.widget.state == 2, "greyed once heard from him")
bg.widget.state = 1
menu.props.PartHyperText_actor = who("CAIUS")
P.greyClearedRows({ source = menu })
assert(bg.widget.state == 2, "speaker ids compare without case")
tes3ui.getServiceActor = function() return { reference = who("Sellus").reference } end
registered.infoResponse({ info = { id = "bg1" }, command = "ClearInfoActor" })
assert(heard.bg1.sellus, "the service actor stands in when the event has no reference")
print("OK")
"""


def test_a_response_that_clears_its_heard_mark_still_greys():
    """Djangos Dialogue's Background responses run ClearInfoActor, which wipes firstHeardFrom; UI Expansion kept the
    row amber for good."""
    got = subprocess.run([LUAJIT, "-"], input=CLEARED.replace("MOD", MOD), capture_output=True, text=True)
    assert got.returncode == 0 and got.stdout.strip().endswith("OK"), got.stdout + got.stderr
