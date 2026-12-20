"""mwpluginpatches: Glow in the Dahrk window-light intercept (patches/gitdWindowLights.lua).

Glow in the Dahrk can attach a new interior window light on each visit if the Light
attachment is gone but the scene node is kept. This intercept does not edit GITD:
it rebinds an existing niLight under AttachLight, unlinks extras from the nodes they
light before detaching them, and removes the light with the attachment when the
reference is deactivated or its cell leaves the active set (or on an interior
transition). There is no per-frame simulate walk; work runs on activation, GITD
reset/update, and cell load.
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
local logs, handlers = {}, {}
event = {
  register = function(name, fn, options)
    local n = tostring(name)
    handlers[n] = handlers[n] or {}
    handlers[n][#handlers[n] + 1] = { fn = fn, priority = type(options) == "table" and options.priority or 0 }
  end,
  registered = handlers,
}
function fire(name, e)
  local list = handlers[tostring(name)] or {}
  table.sort(list, function(a, b) return a.priority > b.priority end)
  for _, h in ipairs(list) do h.fn(e) end
end
mwse = { log = function(fmt, ...) logs[#logs + 1] = string.format(fmt, ...) end,
  Logger = { new = function() return { outputFile = true, info = function(_, ...) mwse.log(...) end } end },
         loadConfig = function() return nil end }
function logged(text) for _, l in ipairs(logs) do if l:find(text, 1, true) then return true end end return false end
tes3 = {
  event = setmetatable({}, { __index = function(_, k) return k end }),
  niType = { NiLight = "NiLight", NiPointLight = "NiPointLight" },
  isModActive = function() return false end, isInitialized = function() return false end,
  findGlobal = function() return nil end, getScript = function() return nil end,
  getObject = function() return nil end, findDialogue = function() return nil end,
  getActiveCells = function() return tes3._activeCells or {} end,
  getPlayerCell = function() return tes3._playerCell end,
}
package.path = [[SUITE/?.lua;]] .. package.path
lfs = { fileexists = function(path)
  return path:gsub("\\", "/") == "Data Files/MWSE/mods/GlowInTheDahrk/interop.lua"
end }

local function makeNode(name)
  return {
    name = name,
    effectsUnlinked = 0,
    updateEffects = function(self) self.effectsUnlinked = self.effectsUnlinked + 1 end,
  }
end

local function makeLight(id, lit)
  local light = {
    id = id,
    diffuse = { r = 1, g = 1, b = 1 },
    dimmer = 1,
    parentNode = nil,
    parent = nil,
    detachedNodes = {},
    setRadius = function() end,
    isInstanceOfType = function(_, typ) return typ == "NiLight" or typ == "NiPointLight" end,
  }
  light.affectedNodes = lit and { lit } or {}
  function light:detachAffectedNode(node)
    self.detachedNodes[#self.detachedNodes + 1] = node
    if type(node) == "table" and type(node.updateEffects) == "function" then
      node:updateEffects()
    end
  end
  return light
end

tes3reference = {}
function tes3reference:getAttachedDynamicLight()
  return self.attachment
end
function tes3reference:getOrCreateAttachedDynamicLight(light)
  if self.attachment then return self.attachment end
  if light and light.parentNode == nil and light.parent == nil then
    local attach = self.sceneNode and self.sceneNode:getObjectByName("AttachLight")
    light.parentNode = attach
    light.parent = attach
    attach.children[#attach.children + 1] = light
  end
  self.attachment = { light = light }
  self.light = light
  return self.attachment
end
function tes3reference:deleteDynamicLightAttachment(removeFromParent)
  -- MWSE dereferences light->parentNode with no null check when this is true.
  assert(removeFromParent ~= true, "deleteDynamicLightAttachment(true) is unsafe")
  self.attachment = nil
  self.light = nil
end
function tes3reference:detachDynamicLightFromAffectedNodes()
  self.detachedFromAffected = true
end

local function makeRef(lightIds, cell)
  local attach = { name = "AttachLight", children = {} }
  function attach:detachChild(child)
    for i, c in ipairs(self.children) do
      if c == child then
        table.remove(self.children, i)
        child.parentNode = nil
        child.parent = nil
        return
      end
    end
  end
  local ref = setmetatable({
    sceneNode = {
      children = { attach },
      getObjectByName = function(_, name)
        if name == "AttachLight" then return attach end
      end,
    },
    attachment = nil,
    light = nil,
    cell = cell or "Tradehouse",
  }, { __index = tes3reference })
  for _, id in ipairs(lightIds or {}) do
    local light = makeLight(id)
    light.parentNode = attach
    light.parent = attach
    attach.children[#attach.children + 1] = light
  end
  return ref, attach
end

local gitd = {
  trackedReferences = {},
  checkSupport = function(ref) return gitd.trackedReferences[ref] and gitd.trackedReferences[ref] ~= false end,
  resetConfigurableState = function(ref)
    -- GITD always passes a fresh unparented clone, as in interop.lua / main.lua
    local clone = makeLight("gitd-clone")
    ref:getOrCreateAttachedDynamicLight(clone)
  end,
}
package.preload["GlowInTheDahrk.interop"] = function() return gitd end

package.loaded["mwpluginpatches.config"] = nil
package.loaded["mwpluginpatches.patches.gitdWindowLights"] = nil
local cfg = require("mwpluginpatches.config")
cfg.enabled = true
cfg.gitdWindowLightsEnabled = true
assert(cfg.isGlowInTheDahrkInstalled() == true, "GITD should be detected")
assert(cfg.gitdWindowLightsEnabled == true, "default on when installed")

local patch = require("mwpluginpatches.patches.gitdWindowLights")
assert(patch.init() == true, "init")
assert(logged("Glow in the Dahrk: interior window lights"), "init log")
assert(gitd.resetConfigurableState == patch.wrappedReset, "interop table wrapped")
assert(tes3reference.getOrCreateAttachedDynamicLight == patch.wrappedGetOrCreate, "getOrCreate wrapped")
assert(handlers.simulate == nil or #handlers.simulate == 0, "no per-frame simulate handler")

-- 1. leftover light, no attachment: rebind, GITD must not attach a second light
local ref1, att1 = makeRef({ "old" })
gitd.trackedReferences[ref1] = { supportsLight = true }
gitd.resetConfigurableState(ref1)
assert(#att1.children == 1, "still one light after reset")
assert(att1.children[1].id == "old", "reused the existing light, not a new clone")
assert(ref1.attachment and ref1.attachment.light == att1.children[1], "attachment rebound")

-- 2. two leftover lights: keep one, unlink and detach the extra, do not add a third
local lit = makeNode("window-mesh")
local ref2, att2 = makeRef({ "keep" })
gitd.trackedReferences[ref2] = { supportsLight = true }
local extra = makeLight("extra", lit)
extra.parentNode = att2
extra.parent = att2
att2.children[#att2.children + 1] = extra
patch.prepareLight(ref2)
assert(#att2.children == 1, "extras detached")
assert(att2.children[1].id == "keep", "first light kept")
assert(ref2.attachment and ref2.attachment.light.id == "keep", "kept light rebound")
assert(extra.detachedNodes[1] == lit, "extra unlinked from affected node before detach")
assert(lit.effectsUnlinked >= 1, "affected node had updateEffects after unlink")
assert(extra.parentNode == nil and extra.parent == nil, "extra detached from AttachLight")

-- 3. no lights yet: do not create one (GITD still may)
local ref3, att3 = makeRef({})
gitd.trackedReferences[ref3] = { supportsLight = true }
patch.prepareLight(ref3)
assert(#att3.children == 0 and ref3.attachment == nil, "no light invented")
gitd.resetConfigurableState(ref3)
assert(#att3.children == 1 and att3.children[1].id == "gitd-clone", "GITD may still add the first light")

-- 4. deactivate cleans attachment and leftover children
local ref4, att4 = makeRef({ "a", "b" })
gitd.trackedReferences[ref4] = { supportsLight = true }
ref4.attachment = { light = att4.children[1] }
ref4.light = att4.children[1]
fire("referenceDeactivated", { reference = ref4 })
assert(ref4.attachment == nil and #att4.children == 0, "deactivate removed lights")

-- 5a. interior transition cleans a window left in the previous interior
local oldInt = { name = "Old Interior", isInterior = true, behavesAsExterior = false }
local newInt = { name = "Vivec, St. Olms", isInterior = true, behavesAsExterior = false }
local ref5, att5 = makeRef({ "left" }, oldInt)
gitd.trackedReferences[ref5] = { supportsLight = true }
ref5.attachment = { light = att5.children[1] }
ref5.light = att5.children[1]
tes3._activeCells = { newInt }
tes3._playerCell = newInt
fire("cellChanged", { cell = newInt, previousCell = oldInt })
assert(ref5.attachment == nil and #att5.children == 0, "left-behind interior window cleaned")

-- 5b. exterior neighbours stay loaded: do not clean a window still in an active cell
local here = { name = "here", isInterior = false }
local neighbor = { name = "neighbor", isInterior = false }
local far = { name = "far", isInterior = false }
local refN, attN = makeRef({ "neighbor-light" }, neighbor)
gitd.trackedReferences[refN] = { supportsLight = true }
refN.attachment = { light = attN.children[1] }
refN.light = attN.children[1]
tes3._activeCells = { here, neighbor }
tes3._playerCell = here
fire("cellChanged", { cell = here, previousCell = far })
assert(refN.attachment and #attN.children == 1, "exterior neighbour window left in place")

-- 5c. exterior cell that left the active set is cleaned
local refF, attF = makeRef({ "far-light" }, far)
gitd.trackedReferences[refF] = { supportsLight = true }
refF.attachment = { light = attF.children[1] }
refF.light = attF.children[1]
fire("cellChanged", { cell = here, previousCell = far })
assert(refF.attachment == nil and #attF.children == 0, "unloaded exterior window cleaned")

-- 6. mid-cell GITD getOrCreate rebinds without a simulate walk
local ref6, att6 = makeRef({ "session" })
gitd.trackedReferences[ref6] = { supportsLight = true }
local clone = makeLight("gitd-clone")
ref6:getOrCreateAttachedDynamicLight(clone)
assert(ref6.attachment and ref6.attachment.light.id == "session", "getOrCreate rebound")
assert(#att6.children == 1, "getOrCreate did not add a second light")
assert(clone.parentNode == nil, "fresh clone was not attached")

-- 6b. an attachment on another light: the rebind calls the engine's getOrCreate, not the wrapper again
local ref6b = makeRef({ "session" })
gitd.trackedReferences[ref6b] = { supportsLight = true }
ref6b.attachment = { light = makeLight("elsewhere") }
local prep, calls = patch.prepareLight, 0
patch.prepareLight = function(r) calls = calls + 1; return prep(r) end
ref6b:getOrCreateAttachedDynamicLight(makeLight("gitd-clone-2"))
patch.prepareLight = prep
assert(calls <= 2, "prepareLight ran " .. calls .. " times for one getOrCreate")

-- 7. deleteDynamicLightAttachment(true) is never used, even with no parent
local ref7, att7 = makeRef({})
local orphan = makeLight("orphan")
orphan.parentNode = nil
orphan.parent = nil
ref7.attachment = { light = orphan }
ref7.light = orphan
gitd.trackedReferences[ref7] = { supportsLight = true }
patch.cleanup(ref7)
assert(ref7.attachment == nil, "orphan attachment cleared without calling delete(true)")
assert(#att7.children == 0, "no leftover children")

-- 8. toggle off does not start, and missing GITD defaults off
package.loaded["mwpluginpatches.config"] = nil
package.loaded["mwpluginpatches.patches.gitdWindowLights"] = nil
lfs.fileexists = function() return false end
local off = require("mwpluginpatches.config")
assert(off.isGlowInTheDahrkInstalled() == false and off.gitdWindowLightsEnabled == false, "default off when missing")

print("ok")
""".replace("SUITE", SUITE)


def test_gitd_window_lights_dedupe(tmp_path):
    out = subprocess.run([LUAJIT, "-"], input=BOOT, capture_output=True, text=True, cwd=str(tmp_path), timeout=60)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr


def test_wired_into_main_mcm_and_metadata():
    def read(*parts):
        with open(os.path.join(*parts), encoding="utf-8") as f:
            return f.read()
    main = read(MOD, "main.lua")
    assert 'require("mwpluginpatches.patches.gitdWindowLights")' in main
    assert "gitdWindowLights" in main
    assert 'id = "gitdWindowLightsEnabled"' in read(MOD, "mcm.lua")
    assert "isGlowInTheDahrkInstalled" in read(MOD, "config.lua")
    meta = read(ROOT, "lua tools", "mwpluginpatches-metadata.toml")
    assert "Glow in the Dahrk interior window lights" in meta
    assert "gitdWindowLights" in read(ROOT, "docs", "MORE_INFO.md")


def test_files_are_utf8_lf_without_bom():
    for rel in ("patches/gitdWindowLights.lua", "config.lua", "main.lua", "mcm.lua"):
        with open(os.path.join(MOD, rel), "rb") as f:
            data = f.read()
        assert not data.startswith(b"\xef\xbb\xbf") and b"\r\n" not in data, rel
        data.decode("utf-8")
    for rel in (os.path.join(ROOT, "lua tools", "mwpluginpatches-metadata.toml"),
                os.path.join(ROOT, "docs", "MORE_INFO.md")):
        with open(rel, "rb") as f:
            data = f.read()
        assert not data.startswith(b"\xef\xbb\xbf") and b"\r\n" not in data, rel


def test_luajit_loadfile_patch():
    path = os.path.join(MOD, "patches", "gitdWindowLights.lua")
    out = subprocess.run([LUAJIT, "-e", "assert(loadfile([[%s]]))" % path.replace("\\", "/")],
                         capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stdout + out.stderr
