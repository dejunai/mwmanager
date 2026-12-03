"""mwpluginpatches: world-map fast travel intercept (patches/mapFastTravel.lua).

Mechanics Remastered offers fast travel from a click on the world map, but its
visited check is cell.modified. Improved Global Map Markers (on mapMarkerLib)
draws icons that take the click, so it never reaches MenuMap_world. Neither mod
is edited: priority-100 handlers on MenuMap_world refuse places not visited,
icon clicks are passed on to the map with the icon's place in the tooltip, and
with both installed travel is allowed where an icon is shown.
"""
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
SUITE = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite").replace("\\", "/")
pytestmark = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")

BOOT = r"""
local logs, handlers, messages = {}, {}, {}
event = {
  register = function(name, fn, options)
    local n = tostring(name)
    handlers[n] = handlers[n] or {}
    handlers[n][#handlers[n] + 1] = { fn = fn, filter = type(options) == "table" and options.filter or nil }
  end,
}
function fire(name, e)
  for _, h in ipairs(handlers[tostring(name)] or {}) do h.fn(e) end
end
local savedIgmm = {}
mwse = { log = function(fmt, ...) logs[#logs + 1] = string.format(fmt, ...) end,
  Logger = { new = function() return { outputFile = true, info = function(_, ...) mwse.log(...) end } end },
         loadConfig = function(name) if name == "Improved Global Map Markers" then return savedIgmm end return nil end }
function logged(text) for _, l in ipairs(logs) do if l:find(text, 1, true) then return true end end return false end

-- UI elements with MWSE's dispatch order: before-callbacks by priority, a boolean result ends the chain.
local function element(name, parent)
  local el = { name = name, children = {}, before = {}, lua = {}, parent = parent, text = "", original = {} }
  if parent then parent.children[#parent.children + 1] = el end
  function el:findChild(n)
    for _, c in ipairs(self.children) do
      if c.name == n then return c end
      local f = c:findChild(n)
      if f then return f end
    end
  end
  function el:registerBefore(id, fn, prio)
    self.before[id] = self.before[id] or {}
    prio = prio or 0
    for _, s in ipairs(self.before[id]) do if s.fn == fn and s.prio == prio then return end end
    table.insert(self.before[id], { fn = fn, prio = prio })
    table.sort(self.before[id], function(a, b) return a.prio > b.prio end)
  end
  function el:registerAfter(id, fn) self.after = self.after or {}; self.after[id] = fn end
  function el:getLuaData(k) return self.lua[k] end
  function el:setLuaData(k, v) self.lua[k] = v end
  function el:getTopLevelMenu() local t = self while t.parent do t = t.parent end return t end
  function el:createLabel(p) local l = element("label", self) l.text = p and p.text or "" return l end
  function el:destroy()
    local p = self.parent
    if not p then return end
    for i, c in ipairs(p.children) do if c == self then table.remove(p.children, i) break end end
    self.parent = nil
  end
  function el:dispatch(id, data0, data1)
    local e = { source = self, data0 = data0, data1 = data1 }
    for _, s in ipairs(self.before[id] or {}) do
      local r = s.fn(e)
      if type(r) == "boolean" then return r end
    end
    if self.original[id] then self.original[id](e) end
    return true
  end
  function el:triggerEvent(id) return self:dispatch(id, 0, 0) end
  return el
end

-- world map menu
local menu = element("MenuMap")
local world = element("MenuMap_world", menu)
local panel = element("MenuMap_world_panel", world)
local pane = element("MenuMap_world_pane", panel)
local markers = element("null", pane)
local vanillaClicks = 0
world.original.mouseClick = function() vanillaClicks = vanillaClicks + 1 end
world.original.mouseDown = function() vanillaClicks = vanillaClicks + 1 end

-- tooltip
local help, helpMain, helpFirst
local function tooltip(text)
  help = element("HelpMenu")
  helpMain = element("PartHelpMenu_main", help)
  helpFirst = element("block", helpMain)
  helpFirst.text = text
end
local function noTooltip() help = nil end

-- cells
local cells = {
  { id = "Seyda Neen", name = "Seyda Neen", displayName = "Seyda Neen", gridX = -2, gridY = -9 },
  { id = "Balmora", name = "Balmora", displayName = "Balmora", gridX = -3, gridY = -2 },
  { id = "Bitter Coast Region", name = nil, displayName = "Bitter Coast Region", gridX = -5, gridY = -5 },
  { id = "Pelagiad", name = "Pelagiad", displayName = "Pelagiad", gridX = 0, gridY = -7 },
}
local interior = { id = "Arrille's Tradehouse", name = "Arrille's Tradehouse", displayName = "Arrille's Tradehouse", isInterior = true }
local function cellAt(x, y) for _, c in ipairs(cells) do if c.gridX == x and c.gridY == y then return c end end end

tes3 = {
  event = setmetatable({}, { __index = function(_, k) return k end }),
  uiEvent = setmetatable({}, { __index = function(_, k) return k end }),
  gmst = { sOK = "sOK" },
  findGMST = function() return { value = "OK" } end,
  isModActive = function() return false end, isInitialized = function() return false end,
  findGlobal = function() return nil end, getScript = function() return nil end,
  getObject = function() return nil end, findDialogue = function() return nil end,
  getCell = function(p) return cellAt(p.x, p.y) end,
  player = { data = {}, cell = cells[1] },
  messageBox = function(t) messages[#messages + 1] = t end,
}
tes3ui = {
  findMenu = function(n) if n == "MenuMap" then return menu end end,
  findHelpLayerMenu = function(n) if n == "HelpMenu" then return help end end,
  showMessageMenu = function(p) messages[#messages + 1] = p.message end,
  createTooltipMenu = function() tooltip("") return helpMain end,
}
package.path = [[SUITE/?.lua;]] .. package.path
local installed = {
  ["Data Files/MWSE/mods/MechanicsRemastered/mechanics/fasttravel.lua"] = true,
  ["Data Files/MWSE/mods/Improved Global Map Markers/main.lua"] = true,
  ["Data Files/MWSE/mods/diject/mapMarkerLib/interop.lua"] = true,
}
lfs = { fileexists = function(path) return installed[path:gsub("\\", "/")] == true end }

-- Mechanics Remastered, as in its fasttravel.lua: tooltip on mouseDown, offer on mouseClick.
local mr = { FastTravelEnabled = true, FastTravelRequireVisited = true }
package.preload["MechanicsRemastered.config"] = function() return mr end
local modified = { ["pelagiad"] = true, ["seyda neen"] = true }  -- Pelagiad only revealed, never entered
local mrDest
world:registerBefore("mouseDown", function()
  local h = tes3ui.findHelpLayerMenu("HelpMenu")
  if h then local b = h:findChild("PartHelpMenu_main") if b and #b.children > 0 then mrDest = b.children[1].text end end
end)
world:registerBefore("mouseClick", function()
  if mrDest then
    if mr.FastTravelRequireVisited == true and not modified[mrDest:lower()] then
      messages[#messages + 1] = "MR: You have not visited this location yet."
    else
      messages[#messages + 1] = "Travel to " .. mrDest .. "?"
    end
  end
end)
package.preload["Improved Global Map Markers.allExtCells"] = function()
  return { extCells = { ["seyda neen"] = "Town", ["balmora"] = "City", ["pelagiad"] = "Town" } }
end

local function click(text)
  messages = {}
  if text then tooltip(text) else noTooltip() end
  world:dispatch("mouseDown", 100, 100)
  world:dispatch("mouseClick", 100, 100)
  return messages[1]
end

package.loaded["mwpluginpatches.config"] = nil
local cfg = require("mwpluginpatches.config")
cfg.enabled = true
assert(cfg.isMechanicsRemasteredInstalled() and cfg.isImprovedGlobalMapMarkersInstalled(), "both detected")
assert(cfg.mrMapTravelVisitedEnabled == true and cfg.igmmIconTravelEnabled == true and cfg.mapTravelIconOnlyEnabled == true,
  "default on when installed")

local patch = require("mwpluginpatches.patches.mapFastTravel")
assert(patch.init() == true, "init")
assert(logged("Mechanics Remastered: map fast travel only to places you have visited"), "mr log")
assert(logged("Improved Global Map Markers: a click on a map icon"), "igmm log")

-- seed from Improved Global Map Markers' visited list, plus the current cell
tes3.player.data.listMarkersOpenCells = { ["balmora"] = { cell = "balmora", pos = { x = -3, y = -2 } } }
fire("loaded", {})
local v = tes3.player.data.mwpluginpatches_mapVisited
assert(v.names["balmora"] and v.names["seyda neen"], "seeded")
fire("cellChanged", { cell = interior })
assert(v.names["arrille's tradehouse"] == nil, "interiors are not map places")

fire("uiActivated", { newlyCreated = true, element = menu })
assert(menu.after.preUpdate, "preUpdate hooked")
menu.after.preUpdate({ source = menu })

-- 1. Seyda Neen visited: travel offered, MR's own check switched off for the click only
assert(click("Seyda Neen") == "Travel to Seyda Neen?", "visited place offered")
assert(mr.FastTravelRequireVisited == true, "MR setting restored")
-- Balmora visited but MR's cell.modified says no: still offered
assert(click("Balmora") == "Travel to Balmora?", "visited place offered even when cell.modified is false")
-- 2. Pelagiad only revealed: refused, MR never asked
assert(click("Pelagiad") == patch.MSG_NOT_VISITED and #messages == 1, "unvisited refused")
-- a click with no tooltip now must not offer MR's stale Pelagiad
assert(click(nil) == nil, "stale destination not offered")
assert(vanillaClicks == 6, "vanilla handlers run except for the refused and stale clicks")

-- 3. icon-only: a visited region with no icon is refused while both are installed
fire("cellChanged", { cell = cells[3] })
assert(click("Bitter Coast Region") == patch.MSG_NO_ICON, "no icon, no travel")
cfg.mapTravelIconOnlyEnabled = false
assert(click("Bitter Coast Region") == "Travel to Bitter Coast Region?", "any visited place when icon-only is off")
cfg.mapTravelIconOnlyEnabled = true

-- 4. a click on an Improved Global Map Markers icon reaches MR with the place's name
local icon = element("MarkerLib_Image", markers)
icon:setLuaData("imageRecord", { name = "Seyda Neen (Town)", userData = { pos = { x = -16384, y = -73728 }, cell = cells[1] } })
local libClicks = 0
icon:registerBefore("mouseClick", function() libClicks = libClicks + 1 end)
menu.after.preUpdate({ source = menu })
assert(icon:getLuaData("mwppMapTravel") == true, "icon hooked")
messages, vanillaClicks = {}, 0
tooltip("")   -- mapMarkerLib's tooltip: a block, not the place name
local block = helpFirst
icon:dispatch("mouseDown", 200, 200)
icon:dispatch("mouseClick", 202, 201)
assert(messages[1] == "Travel to Seyda Neen?", "icon click forwarded: " .. tostring(messages[1]))
assert(block.text == "", "tooltip text restored")
assert(vanillaClicks == 0, "forwarded events do not reach the vanilla map handler")
assert(libClicks == 1, "mapMarkerLib still gets its click")
-- a tooltip with nothing in its main block: a label is added for the moment, then removed
messages = {}
help = element("HelpMenu")
helpMain = element("PartHelpMenu_main", help)
icon:dispatch("mouseDown", 200, 200)
icon:dispatch("mouseClick", 200, 200)
assert(messages[1] == "Travel to Seyda Neen?", "forwarded through an empty tooltip")
assert(#helpMain.children == 0, "temporary label removed")
-- an unvisited icon (Show all markers) is refused
local icon2 = element("MarkerLib_Image", markers)
icon2:setLuaData("imageRecord", { name = "Pelagiad (Town)", userData = { pos = { x = 0, y = 0 }, cell = cells[4] } })
menu.after.preUpdate({ source = menu })
messages = {}
tooltip("")
icon2:dispatch("mouseDown", 10, 10)
icon2:dispatch("mouseClick", 10, 10)
assert(messages[1] == patch.MSG_NOT_VISITED and #messages == 1, "unvisited icon refused")
-- a drag across an icon is not a click
messages = {}
icon:dispatch("mouseDown", 200, 200)
icon:dispatch("mouseClick", 260, 200)
assert(#messages == 0, "drag not forwarded")

-- 5. Improved Global Map Markers' own fast travel on: the icon answers, unvisited refused
savedIgmm.FastTravel = true
messages = {}
icon2:dispatch("mouseDown", 10, 10)
assert(icon2:dispatch("mouseClick", 10, 10) == false and messages[1] == patch.MSG_NOT_VISITED, "own travel gated")
messages = {}
icon:dispatch("mouseDown", 10, 10)
icon:dispatch("mouseClick", 10, 10)
assert(#messages == 0, "own travel left to Improved Global Map Markers, nothing forwarded")
savedIgmm.FastTravel = nil

-- 6. MR's Require Visited off: anywhere
mr.FastTravelRequireVisited = false
assert(click("Pelagiad") == "Travel to Pelagiad?", "MR setting respected")
mr.FastTravelRequireVisited = true

-- 7. neither installed: defaults off, no start
package.loaded["mwpluginpatches.config"] = nil
package.loaded["mwpluginpatches.patches.mapFastTravel"] = nil
installed = {}
local off = require("mwpluginpatches.config")
assert(off.mrMapTravelVisitedEnabled == false and off.igmmIconTravelEnabled == false, "default off when missing")
off.enabled = true
assert(require("mwpluginpatches.patches.mapFastTravel").init() == false, "inert when absent")

print("ok")
""".replace("SUITE", SUITE)


def test_map_fast_travel(tmp_path):
    out = subprocess.run([LUAJIT, "-"], input=BOOT, capture_output=True, text=True, cwd=str(tmp_path), timeout=60)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr
