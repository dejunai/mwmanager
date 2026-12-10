"""mwcriminal reads Intruder's trespass rule from Intruder's own detectSneak handler (isMatchingCell and its live
config are private to Intruder's main.lua), through mwsaveguard.events, and switches the hook off with one
MWSE.log line when Intruder is installed but its rule can't be read."""
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
SUITE = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite").replace("\\", "/")

# Intruder's shape: a private keyword list, isMatchingCell and config, used by its detectSneak handler
FAKE_INTRUDER = r"""
local config = { blacklist = { ["Balmora, Caius Cosades' House"] = true }, startTrespass = 23, endTrespass = 6 }
local cellKeywords = { "House", "Smith" }
local function isMatchingCell(id)
  for _, k in ipairs(cellKeywords) do if id:find(k) then return true end end
  return false
end
local function detectSneak(e)
  if config.blacklist[e] then return end
  return isMatchingCell(e)
end
event.register("detectSneak", detectSneak, { priority = 5 })
INTRUDER_HANDLER = detectSneak
INTRUDER_CALLS = 0
local function onActivate(e) INTRUDER_CALLS = INTRUDER_CALLS + 1; return false end
local function onShowRestMenu(e) INTRUDER_CALLS = INTRUDER_CALLS + 1; e.block = true end
event.register("activate", onActivate)
event.register("uiShowRestMenu", onShowRestMenu)
"""

# MWSE's event library keeps its tables in upvalues of event.register: getEventTable and eventPriorities
PRELUDE = r"""
local generalEvents, eventPriorities = {}, {}
local function getEventTable(name) generalEvents[name] = generalEvents[name] or {}; return generalEvents[name] end
event = {
  register = function(name, fn, opts)
    local t = getEventTable(name); t[#t + 1] = fn; eventPriorities[fn] = opts and opts.priority or 0
  end,
  unregister = function(name, fn)
    local t = getEventTable(name)
    for i = #t, 1, -1 do if t[i] == fn then table.remove(t, i) end end
  end,
}
local logged = {}
mwse = {
  log = function() error("unsupported Intruder versions must stay out of MWSE.log") end,
  Logger = { new = function()
    return { outputFile = true, info = function(_, fmt, ...) logged[#logged + 1] = string.format(fmt, ...) end }
  end },
}
local installed = false
lfs = { fileexists = function(p) return installed and p:lower():find("syanide\\intruder\\main.lua", 1, true) ~= nil end }
tes3 = { objectType = {} }
package.path = [[SUITE/?.lua;]] .. package.path
package.loaded["mwcriminal.config"] = {}
local core = require("mwcriminal.core")

check = function(c, m) if not c then error("FAIL: " .. m, 2) end end
"""

SCRIPT = PRELUDE + r"""check(core.intruderRule() == nil and #logged == 0, "Intruder not loaded and not installed: no hook, no log")
core.intruder = nil
dofile([[@INTRUDER_MAIN@]])
local r = core.intruderRule()
check(r and type(r.match) == "function" and r.config.startTrespass == 23, "rule read from Intruder's own handler")
check(core.intruderTrespass({ id = "Balmora, Hlaalo House" }, 23), "a keyword place in its hours is trespassing")
check(not core.intruderTrespass({ id = "Balmora, Hlaalo House" }, 12), "not outside its hours")
check(not core.intruderTrespass({ id = "Balmora, Caius Cosades' House" }, 23), "its blacklist is honoured")
check(not core.intruderTrespass({ id = "Balmora, Eight Plates" }, 23), "a place without its keywords is not")
r.config.startTrespass = 20
check(core.intruderTrespass({ id = "Balmora, Hlaalo House" }, 21), "its live config: a changed hour applies at once")

event.unregister("detectSneak", INTRUDER_HANDLER)    -- another Intruder version: the rule can't be found
core.intruder, installed = nil, true
check(core.intruderRule() == nil and not core.intruderTrespass({ id = "Balmora, Hlaalo House" }, 23),
  "unreadable rule: the hook is off")
check(#logged == 1 and logged[1]:find("could not be read", 1, true), "one suite log line says so")
core.intruderRule()
check(#logged == 1, "and only once")
print("OK")
"""

SCRIPT_WRAP = PRELUDE + r"""local here = { id = "Balmora, Hlaalo House" }
tes3.getPlayerCell = function() return here end
dofile([[@INTRUDER_MAIN@]])
local function fire(name, e)
  local out
  for _, fn in ipairs(generalEvents[name] or {}) do out = fn(e) end
  return out
end
check(core.wrapIntruder() == 3, "Intruder's three handlers are wrapped")
check(core.intruderRule() and core.intruderRule().config.startTrespass == 23, "its rule was read before wrapping")
check(eventPriorities[generalEvents.detectSneak[1]] == 5, "a wrapped handler keeps its priority")
check(core.wrapIntruder() == 3 and #generalEvents.activate == 1, "wrapped only once")
fire("activate", {}); fire("uiShowRestMenu", {})
check(INTRUDER_CALLS == 2, "not invited: Intruder runs as before")
core.invitedCell = "Balmora, Hlaalo House"
local rest = {}
check(fire("activate", {}) == nil and not fire("uiShowRestMenu", rest) and not rest.block and INTRUDER_CALLS == 2,
  "invited in this cell: Intruder neither stops a talk nor forbids rest")
here = { id = "Balmora, Next Door House" }
fire("activate", {})
check(INTRUDER_CALLS == 3, "in any other cell Intruder runs")
local function shack(npcs)
  return { id = "Seyda Neen, Foryn Gilnith's Shack", isInterior = true,
    iterateReferences = function() local i = 0; return function() i = i + 1; return npcs[i] end end }
end
here = shack({ { isDead = true } })
rest = {}
fire("uiShowRestMenu", rest)
check(not rest.block and INTRUDER_CALLS == 3, "a home whose household is all dead: Intruder doesn't forbid rest")
here = shack({ { isDead = true }, {} })
fire("uiShowRestMenu", rest)
check(rest.block and INTRUDER_CALLS == 4, "someone still lives there: Intruder runs")
print("OK")
"""


@pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")
def test_intruder_rule_is_read_from_its_handler(tmp_path):
    main = tmp_path / "Syanide" / "Intruder" / "main.lua"
    main.parent.mkdir(parents=True)
    main.write_text(FAKE_INTRUDER, encoding="utf-8")
    run(SCRIPT, main)


def run(script, main):
    script = script.replace("SUITE", SUITE).replace("@INTRUDER_MAIN@", main.as_posix())
    r = subprocess.run([LUAJIT, "-"], input=script, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and r.stdout.strip().endswith("OK"), r.stdout + r.stderr


@pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")
def test_an_invited_guest_is_not_an_intruder(tmp_path):
    main = tmp_path / "Syanide" / "Intruder" / "main.lua"
    main.parent.mkdir(parents=True)
    main.write_text(FAKE_INTRUDER, encoding="utf-8")
    run(SCRIPT_WRAP, main)


# mwcriminal's menu against a stand-in EasyMCM that records every component it is given
MCM_SCRIPT = r"""
local created = {}
local function comp(data)
  if type(data) ~= "table" then data = { label = data } end
  created[#created + 1] = data
  data.disable = function(self) self.disabled = true end
  data.enable = function(self) self.disabled = false end
  return setmetatable(data, { __index = function(_, k) return function(_, d) return comp(d) end end })
end
mwse = { saveConfig = function() end, log = function() end,
  mcm = setmetatable({ createTableVariable = function(d) return d end },
    { __index = function(_, k) return function(d) return comp(d) end end }) }
event = { trigger = function() end }
tes3 = { flowDirection = {} }
package.path = [[SUITE/?.lua;]] .. package.path
local state = { rule = nil, using = false }
package.preload["mwcriminal.core"] = function() return {
  intruderRule = function() return state.rule end, usingIntruderHours = function() return state.using end } end
package.preload["mwcriminal.inspectorUI"] = function() return {} end
package.preload["mwcriminal.config"] = function() return { publicNames = {}, highSecurityNames = {} } end
dofile([[SUITE/mwcriminal/mcm.lua]])
check = function(c, m) if not c then error("FAIL: " .. m, 2) end end
local switch, sliders = nil, {}
for _, c in ipairs(created) do
  if rawget(c, "label") == "Lock doors on Intruder's hours" then switch = c end
  local v = rawget(c, "variable")
  if type(v) == "table" and v.id then sliders[v.id] = c end
end
check(switch and switch.variable.id == "useIntruderHours", "the switch is on the page")
check(switch.checkDisabled() == true, "greyed without Intruder")
state.rule = {}
check(switch.checkDisabled() == false, "usable with Intruder")
check(sliders.openHour.checkDisabled() == false and sliders.closeHour.checkDisabled() == false, "sliders usable while off")
check(rawget(sliders.knockUntilHour, "checkDisabled") == nil, "the knock cutoff slider is never greyed by it")
state.using = true
check(sliders.openHour.checkDisabled() and sliders.closeHour.checkDisabled(), "drawn greyed while on")
switch.callback()
check(rawget(sliders.openHour, "disabled") and rawget(sliders.closeHour, "disabled") and not rawget(sliders.knockUntilHour, "disabled"),
  "turning it on greys the two lock-hour sliders at once")
state.using = false
switch.callback()
check(not rawget(sliders.openHour, "disabled") and not rawget(sliders.closeHour, "disabled"), "turning it off enables them again")
print("OK")
"""


@pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")
def test_menu_greys_the_lock_hour_sliders_on_intruders_hours():
    r = subprocess.run([LUAJIT, "-"], input=MCM_SCRIPT.replace("SUITE", SUITE), capture_output=True, text=True,
                       timeout=60)
    assert r.returncode == 0 and r.stdout.strip().endswith("OK"), r.stdout + r.stderr


# mwcriminal's Blacklist page: labels always carry the key, so two doors with one name stay two entries
CRIMINAL = r"""
local pages = {}
local function node()
  return setmetatable({}, { __index = function(_, k)
    if k == "createExclusionsPage" then return function(_, d) pages[d.label] = d; return node() end end
    return function() return node() end
  end })
end
mwse = mwse or {}
mwse.mcm = { createTemplate = function() return node() end, createTableVariable = function(d) return d end,
  createCustom = function(v)
    function v:get() return self:getter() end
    function v:set(value) self:setter(value) end
    return v
  end }
mwse.registerModConfig = function() end
mwse.log = mwse.log or function() end
local function check(ok, what) if not ok then error("FAIL: " .. what, 2) end end
local function keys(t) local out = {} for k in pairs(t) do out[#out + 1] = k end table.sort(out) return out end
package.path = "SUITE/?.lua;" .. package.path
event = { trigger = function() end }
tes3 = { flowDirection = {} }
local config = { blacklist = {
  ["ref:balmora|door_a|1,2"] = "Door (Balmora)",
  ["ref:balmora|door_b|5,6"] = "Door (Balmora)",
} }
package.preload["mwcriminal.config"] = function() return config end
package.preload["mwcriminal.core"] = function() return {} end
package.preload["mwcriminal.inspectorUI"] = function() return {} end
dofile("SUITE/mwcriminal/mcm.lua")
local page = pages["Blacklist"]
check(page, "Blacklist page created")
local a = keys(page.variable:get())
check(#a == 2, "two doors with the same name are two entries: " .. #a)
check(a[1] == "Door (Balmora) [ref:balmora|door_a|1,2]" and a[2] == "Door (Balmora) [ref:balmora|door_b|5,6]",
  "each label carries its key: " .. table.concat(a, " | "))
-- take the second off: it moves right, the first stays left
local map = page.variable:get()
map[a[2]] = false
page.variable:set(map)
check(config.blacklist["ref:balmora|door_b|5,6"] == nil and config.blacklist["ref:balmora|door_a|1,2"], "only that door is taken off")
local left = keys(page.variable:get())
check(#left == 1 and left[1] == a[1], "the left list keeps the other door")
local all = page.filters[1].callback()
check(#all == 2, "the taken-off door is on the right for this session")
check(page.description:find("right only shows entries taken off during this game session", 1, true), "session note on the page")
print("ok")
"""




@pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")
def test_criminal_blacklist_labels_carry_the_key_and_never_collide():
    r = subprocess.run([LUAJIT, "-"], input=CRIMINAL.replace("SUITE", SUITE), capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and r.stdout.strip().endswith("ok"), r.stdout + r.stderr
