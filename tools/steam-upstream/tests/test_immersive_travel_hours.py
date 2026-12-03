"""mwpluginpatches: Immersive Travel refuses like vanilla Travel
(patches/immersiveTravelHours.lua).

Immersive Travel (rfuzzo) adds a Take me to... button on MenuDialog
whenever the speaker has travel destinations, even when a Service Refusal
info would block vanilla travel (Sorry We're Closed night hours, vanilla
Blatta Hateria, etc.). The button is never removed. A click on it asks the
engine's Travel service check; when that refuses, Immersive Travel is not
started and the click goes to the vanilla Travel button, so the engine shows
the NPC's own refusal (a generic line in the dialogue without that button).
Immersive Travel's files are not edited.

The refusal info's text is never read: reading it raises infoGetText, and
Hide the Skooma answers that event for 16 Service Refusal infos by taking
the player's skooma. The stub infos count every .text read.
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
local handlers, logs, boxes, mods, files, destroyed = {}, {}, {}, {}, {}, 0
event = {
  register = function(name, fn, opts)
    local n = tostring(name)
    handlers[n] = handlers[n] or {}
    for _, row in ipairs(handlers[n]) do if row.fn == fn then return end end
    handlers[n][#handlers[n] + 1] = { fn = fn, opts = opts }
  end,
}
function fire(name, e)
  e = e or {}
  for _, row in ipairs(handlers[tostring(name)] or {}) do row.fn(e) end
  return e
end
mwse = { log = function(fmt, ...) logs[#logs + 1] = string.format(fmt, ...) end, loadConfig = function() return nil end }
lfs = { fileexists = function(p) return files[p] == true end }

-- every .text read is counted: the patch must never read one (Hide the Skooma, see the module docstring)
local textReads = 0
local function trapped(t)
  return setmetatable({}, {
    __index = function(_, k)
      if k == "text" then textReads = textReads + 1 end
      return t[k]
    end,
    __newindex = t,
  })
end

local closedNight = trapped({
  id = "swc-night",
  sourceMod = "Sorry We're Closed.ESP",
  text = "My sailing schedule doesn't include night departures. Come back at dawn.",
  lastContext = nil,
  filter = function(self, actor, reference, source, dialogue)
    self.lastContext = source
    self.lastActor = actor
    return self.passes == true
  end,
})
closedNight.passes = true

local blattaRefusal = trapped({
  id = "12930289901453217560",
  sourceMod = "Morrowind.esm",
  text = "I'm sorry. There must be some mistake. I'm a fisherwoman -- not a gondolier.",
  filter = function(self, actor, reference, source, dialogue)
    self.lastContext = source
    return self.passes == true
  end,
})
blattaRefusal.passes = false

local orphanRefusal = trapped({
  id = "no-source",
  -- sourceMod deliberately missing: the old plugin-name gate would skip this
  text = "I will not deal with criminals.",
  filter = function(self)
    return self.passes == true
  end,
})
orphanRefusal.passes = false

local dialogue = { info = { blattaRefusal, closedNight, orphanRefusal } }
function dialogue:getInfo(params)
  self.lastGetInfo = params
  for _, info in ipairs(self.info) do
    if info.passes == true then return info end
  end
  return nil
end

tes3 = {
  event = setmetatable({}, { __index = function(_, k) return k end }),
  dialogueFilterContext = { serviceTravel = 14 },
  dialogueType = { service = 3 },
  dialoguePage = { service = { serviceRefusal = 7 } },
  isModActive = function(name) return mods[name] == true end,
  findDialogue = function(p)
    if p and p.topic == "Service Refusal" then return dialogue end
  end,
  messageBox = function(text) boxes[#boxes + 1] = text end,
  isInitialized = function() return false end,
  findGlobal = function() return nil end,
  getObject = function() return nil end,
  getScript = function() return nil end,
}

package.path = [[SUITE/?.lua;]] .. package.path

local function check(ok, what) if not ok then error(what, 2) end end

files["Data Files/MWSE/mods/rfuzzo/ImmersiveTravel/main.lua"] = true
-- Sorry We're Closed is deliberately not marked active: the intercept
-- must run from Immersive Travel alone.

package.loaded["mwpluginpatches.config"] = nil
package.loaded["mwpluginpatches.patches.immersiveTravelHours"] = nil
local cfg = require("mwpluginpatches.config")
check(cfg.isImmersiveTravelInstalled() == true, "Immersive Travel detected")
check(cfg.immersiveTravelHoursEnabled == true, "hours default on when Immersive Travel is present")
cfg.enabled = true

local patch = require("mwpluginpatches.patches.immersiveTravelHours")
check(patch.BUTTON_ID == "rf_id_travel_button", "hooks IT's Take me to... button")
check(patch.serviceTravelContext() == 14, "uses serviceTravel filter context")
check(patch.init() == true, "init without Sorry We're Closed")
local rows = handlers["uiActivated"] or {}
check(#rows == 1, "one MenuDialog hook")
check(rows[1].opts and rows[1].opts.filter == "MenuDialog", "filtered to MenuDialog")
check(rows[1].opts.priority == -100, "runs after Immersive Travel's button is created")

local function makeMenu(mobile, withVanilla)
  local hookFlag, clicks = false, {}
  local button = {
    visible = true,
    disabled = false,
    getPropertyBool = function(_, key) return hookFlag and key == patch.HOOK_PROPERTY end,
    setPropertyBool = function(_, key, value)
      if key == patch.HOOK_PROPERTY then hookFlag = value and true or false end
    end,
    registerBefore = function(_, ev, fn)
      check(ev == "mouseClick", "hooks mouseClick")
      clicks[#clicks + 1] = fn
    end,
    destroy = function(self)
      destroyed = destroyed + 1
      self.destroyed = true
      self.visible = false
    end,
  }
  local vanilla = {
    visible = true,
    triggered = {},
    triggerEvent = function(self, ev) self.triggered[#self.triggered + 1] = ev end,
  }
  local menu = {
    findChild = function(_, id)
      if id == "rf_id_travel_button" and not button.destroyed then return button end
      if id == "MenuDialog_service_travel" and withVanilla ~= false then return vanilla end
    end,
    getPropertyObject = function(_, key)
      if key == "PartHyperText_actor" then return mobile end
    end,
    updateLayout = function() menu.laidOut = true end,
    button = button,
    vanilla = vanilla,
    clicks = clicks,
  }
  return menu
end

local npc = { id = "nevosi hlan", name = "Nevosi Hlan", class = { id = "Shipmaster" } }
local mobile = { reference = { baseObject = npc, object = npc }, object = npc, actorType = 1 }

local dialogueLines = {}
tes3ui = { showDialogueMessage = function(p) dialogueLines[#dialogueLines + 1] = p.text end }
local function reset() boxes, destroyed, dialogueLines = {}, 0, {} end

-- SWC shipmaster night line: button stays; the click is handed to vanilla Travel, which refuses
closedNight.passes = true
blattaRefusal.passes = false
orphanRefusal.passes = false
reset()
local menu = makeMenu(mobile)
fire("uiActivated", { element = menu })
check(destroyed == 0 and menu.button.visible == true, "Take me to... is never removed")
check(dialogue.lastGetInfo == nil, "nothing is looked up when the menu opens, only on a click")
check(#menu.clicks == 1, "click hook installed")
local blocked = menu.clicks[1]()
check(blocked == false, "Immersive Travel is not started when a refusal matches")
check(dialogue.lastGetInfo and dialogue.lastGetInfo.context == 14, "getInfo used the travel service context")
check(#menu.vanilla.triggered == 1 and menu.vanilla.triggered[1] == "mouseClick",
  "the click goes to vanilla Travel, so the engine shows the NPC's own refusal")
check(#boxes == 0 and #dialogueLines == 0, "no extra line on top of the engine's refusal")
fire("uiActivated", { element = menu })
check(#menu.clicks == 1, "a second MenuDialog update does not hook twice")

-- Vanilla Blatta: Morrowind.esm info is enough; plugin name is not required
reset()
closedNight.passes = false
blattaRefusal.passes = true
local blatta = { id = "blatta hateria", name = "Blatta Hateria" }
menu = makeMenu({ reference = { baseObject = blatta, object = blatta } })
fire("uiActivated", { element = menu })
check(destroyed == 0, "Blatta: button kept")
check(menu.clicks[1]() == false and #menu.vanilla.triggered == 1, "Blatta: vanilla refusal shown")

-- No vanilla Travel button: generic line in the dialogue, with the speaker's name
reset()
menu = makeMenu({ reference = { baseObject = blatta, object = blatta } }, false)
fire("uiActivated", { element = menu })
check(menu.clicks[1]() == false, "no vanilla button: Immersive Travel still not started")
check(dialogueLines[1] == "Blatta Hateria won't take you anywhere right now." and #boxes == 0,
  "no vanilla button: generic line in the dialogue, her fisherwoman text is not read")
-- and without tes3ui.showDialogueMessage, a message box
local savedUi = tes3ui
tes3ui = nil
reset()
check(menu.clicks[1]() == false and boxes[1] == "Blatta Hateria won't take you anywhere right now.",
  "without showDialogueMessage: message box")
tes3ui = savedUi

-- An info with no sourceMod still counts (the old name-gate would miss it)
reset()
blattaRefusal.passes = false
orphanRefusal.passes = true
menu = makeMenu(mobile)
fire("uiActivated", { element = menu })
check(menu.clicks[1]() == false and #menu.vanilla.triggered == 1, "sourceMod-less refusal: vanilla refusal")

-- No matching refusal: click is left alone, vanilla Travel untouched
reset()
orphanRefusal.passes = false
menu = makeMenu(mobile)
fire("uiActivated", { element = menu })
check(menu.clicks[1]() == nil and #menu.vanilla.triggered == 0 and #boxes == 0 and #dialogueLines == 0,
  "click is left alone when service is allowed")

-- Toggle off
cfg.immersiveTravelHoursEnabled = false
reset()
closedNight.passes = true
menu = makeMenu(mobile)
fire("uiActivated", { element = menu })
check(destroyed == 0 and #menu.clicks == 0, "toggle off leaves the travel button alone")
cfg.immersiveTravelHoursEnabled = true

-- Fallback walk when getInfo is missing still blocks
dialogue.getInfo = nil
reset()
closedNight.passes = true
menu = makeMenu(mobile)
fire("uiActivated", { element = menu })
check(menu.clicks[1]() == false and closedNight.lastContext == 14, "filter walk fallback uses serviceTravel")

-- a speaker without a name: the nameless generic line
reset()
check(patch.onTravelClick(nil) == nil, "no speaker: nothing to look up")
check(patch.refusalText(nil) == patch.FALLBACK_TEXT, "nameless speaker gets the fallback line")
check(patch.refusalText({ reference = { baseObject = {}, object = {} } }) == patch.FALLBACK_TEXT,
  "speaker object without a name gets the fallback line")

-- The engine's Travel service check wins over the bare topic filter (2026-11-29: Take me to...
-- went missing in daylight). Daylight: the engine serves travel, so the click goes to Immersive Travel.
dialogue.getInfo = function(self, params)
  self.lastGetInfo = params
  for _, info in ipairs(self.info) do
    if info.passes == true then return info end
  end
  return nil
end
tes3.merchantService = { spells = 0x800, training = 0x4000 }   -- the real table: no travel flag
local engineAnswer = { true, nil }
local lastServiceCheck
tes3.checkMerchantOffersService = function(p)
  lastServiceCheck = p
  return engineAnswer[1], engineAnswer[2]
end
reset()
closedNight.passes = true
dialogue.lastGetInfo = nil
menu = makeMenu(mobile)
fire("uiActivated", { element = menu })
check(menu.clicks[1]() == nil and #menu.vanilla.triggered == 0, "engine serves travel: click left alone")
check(dialogue.lastGetInfo == nil, "the bare getInfo filter is not consulted when the engine check exists")
check(lastServiceCheck and lastServiceCheck.service == nil and lastServiceCheck.context == 14
  and lastServiceCheck.reference == mobile.reference, "engine check: no service flag, travel context, the speaker")

-- Night (Sorry We're Closed) or any refusal the engine itself makes: vanilla refusal
engineAnswer = { false, closedNight }
reset()
menu = makeMenu(mobile)
fire("uiActivated", { element = menu })
check(destroyed == 0, "engine refuses: button still kept")
check(menu.clicks[1]() == false and #menu.vanilla.triggered == 1, "engine refusal: the NPC's own refusal via vanilla Travel")

-- No vanilla travel service and no reply (an Immersive Travel-only guide): click goes through
engineAnswer = { false, nil }
reset()
menu = makeMenu(mobile)
fire("uiActivated", { element = menu })
check(menu.clicks[1]() == nil and #menu.vanilla.triggered == 0, "no service and no refusal reply: Immersive Travel runs")

-- The engine check raising an error falls back to the filter
tes3.checkMerchantOffersService = function() error("boom") end
closedNight.passes = true
reset()
menu = makeMenu(mobile)
fire("uiActivated", { element = menu })
check(menu.clicks[1]() == false, "engine check error: falls back to the topic filter")
tes3.checkMerchantOffersService = nil
tes3.merchantService = nil

check(destroyed == 0, "nothing ever destroyed the button")
check(textReads == 0, "the patch read a Service Refusal info's text " .. textReads .. " time(s)")

local src = assert(io.open([[MOD/patches/immersiveTravelHours.lua]], "r")):read("*a")
check(not src:find("GameHour", 1, true), "does not hardcode GameHour")
check(not src:find("isFromSorryWereClosed", 1, true), "does not gate infos on Sorry We're Closed")
check(src:find("getInfo", 1, true) and src:find(":filter(", 1, true), "uses the engine dialogue filter")
check(src:find("checkMerchantOffersService", 1, true), "asks the engine's Travel service check first")
check(src:find("rf_id_travel_button", 1, true), "targets IT's button id")
check(not src:find("destroy", 1, true) and not src:find("visible = false", 1, true), "never removes or hides the button")
check(src:find("MenuDialog_service_travel", 1, true) and src:find("triggerEvent", 1, true), "hands a refused click to vanilla Travel")
check(not src:find("info.text", 1, true) and not src:find("list.text", 1, true), "never reads an info's text")

print("ok")
"""


def test_immersive_travel_hours(tmp_path):
    script = BOOT.replace("SUITE", SUITE).replace("MOD", MOD)
    out = subprocess.run([LUAJIT, "-"], input=script, capture_output=True, text=True, cwd=str(tmp_path), timeout=60)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr


def test_wired_into_main_mcm_and_metadata():
    def read(*parts):
        with open(os.path.join(*parts), encoding="utf-8") as f:
            return f.read()
    main = read(MOD, "main.lua")
    before, after = main.split("local function onInitialized", 1)
    assert 'require("mwpluginpatches.patches.immersiveTravelHours")' in before
    assert "immersiveTravelHours.init" in after
    assert "isSorryWereClosedActive" not in after.split("immersiveTravelHours.init")[0][-400:]
    early_loop = before.split("for _, patch in ipairs", 1)[1]
    assert "immersiveTravelHours" not in early_loop
    assert "immersiveTravelAutosave" in early_loop
    mcm = read(MOD, "mcm.lua")
    assert 'id = "immersiveTravelHoursEnabled"' in mcm
    assert "Service Refusal" in mcm
    assert "Blatta Hateria" in mcm
    assert "isSorryWereClosedActive" not in mcm.split("immersiveTravelHoursEnabled")[0][-300:]
    assert "isImmersiveTravelInstalled" in read(MOD, "config.lua")
    meta = read(ROOT, "lua tools", "mwpluginpatches-metadata.toml")
    assert "Service Refusal" in meta
    assert "Take me to" in meta
    more = read(ROOT, "docs", "MORE_INFO.md")
    assert "immersiveTravelHours" in more
    assert "Service Refusal" in more


def test_files_are_utf8_lf_without_bom():
    for rel in ("patches/immersiveTravelHours.lua", "config.lua", "main.lua", "mcm.lua"):
        with open(os.path.join(MOD, rel), "rb") as f:
            data = f.read()
        assert not data.startswith(b"\xef\xbb\xbf") and b"\r\n" not in data, rel
        data.decode("utf-8")
    for rel in (os.path.join(ROOT, "lua tools", "mwpluginpatches-metadata.toml"),
                os.path.join(ROOT, "docs", "MORE_INFO.md"),
                os.path.join(ROOT, "tests", "test_immersive_travel_hours.py")):
        with open(rel, "rb") as f:
            data = f.read()
        assert not data.startswith(b"\xef\xbb\xbf") and b"\r\n" not in data, rel


def test_luajit_loadfile_patch():
    path = os.path.join(MOD, "patches", "immersiveTravelHours.lua")
    out = subprocess.run([LUAJIT, "-e", "assert(loadfile([[%s]]))" % path.replace("\\", "/")],
                         capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stdout + out.stderr