"""mwpluginpatches: ST Alchemy moss and spider-web replace rate (patches/stAlchemyMossWebs.lua).

ST Alchemy's Dynamic Object Replacer table hardcodes replaceChance (0.25, or
0.5 / 0.75 in the other packs). This intercept does not edit those files: after
DOR merges its tables it sets hanging moss and spider webs to 100%, leaves kelp,
coal and burnt ashtrees alone, and clears attemptedReplace on already-seen
statics that were not actually replaced so they roll again at 100%.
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
function logCount(text)
  local n = 0
  for _, l in ipairs(logs) do if l:find(text, 1, true) then n = n + 1 end end
  return n
end
tes3 = {
  event = setmetatable({}, { __index = function(_, k) return k end }),
  isModActive = function() return false end, isInitialized = function() return false end,
  findGlobal = function() return nil end, getScript = function() return nil end,
  getObject = function() return nil end, findDialogue = function() return nil end,
  getSound = function() return nil end,
}
package.path = [[SUITE/?.lua;]] .. package.path

local dorPath = "Data Files/MWSE/lib/DOR/GPObjectReplacer.lua"
local staPath = "Data Files/MWSE/mods/_OR_/_OR_STAlchemy.lua"
local present = { [dorPath] = true, [staPath] = true }
lfs = { fileexists = function(path)
  path = path:gsub("\\", "/")
  return present[path] == true
end }

local function entry(oldId, newId, chance)
  return { oldObject = oldId, newObjects = { { newObject = newId, replaceChance = chance } } }
end

local function fullTable(mossChance, otherChance)
  local t = {
    entry("flora_ashtree_01", "ST_flora_burnt_stump_01", otherChance),
    entry("flora_ashtree_02", "ST_flora_burnt_stump_02", otherChance),
    entry("furn_coalpile00", "ST_coalpile_cont", otherChance),
    entry("Flora_kelp_01", "ST_flora_kelp_cont_01", otherChance),
    entry("Flora_kelp_02", "ST_flora_kelp_cont_02", otherChance),
    entry("Flora_kelp_03", "ST_flora_kelp_cont_03", otherChance),
    entry("Flora_kelp_04", "ST_flora_kelp_cont_04", otherChance),
    entry("furn_web00", "st_spiderweb_cont_01", mossChance),
    entry("furn_web10", "st_spiderweb_cont_02", mossChance),
  }
  for i = 1, 21 do
    t[#t + 1] = entry(string.format("flora_bc_moss_%02d", i), string.format("ST_flora_moss_cont_%02d", i), mossChance)
  end
  -- Mixed case should still be recognized as hanging moss
  t[#t + 1] = entry("FLORA_BC_MOSS_01", "ST_flora_moss_cont_01b", mossChance)
  return t
end

local function chanceOf(objects, oldId)
  for _, obj in ipairs(objects) do
    if obj.oldObject == oldId then return obj.newObjects[1].replaceChance end
  end
end

local function allMossWebsAreOne(objects)
  local n = 0
  for _, obj in ipairs(objects) do
    local id = obj.oldObject:lower()
    if id:find("^flora_bc_moss_%d%d$") or id == "furn_web00" or id == "furn_web10" then
      if obj.newObjects[1].replaceChance ~= 1 then
        return false, obj.oldObject, obj.newObjects[1].replaceChance
      end
      n = n + 1
    end
  end
  return n >= 23, n
end

local function othersUntouched(objects, expected)
  for _, id in ipairs({
    "flora_ashtree_01", "flora_ashtree_02", "furn_coalpile00",
    "Flora_kelp_01", "Flora_kelp_02", "Flora_kelp_03", "Flora_kelp_04",
  }) do
    local c = chanceOf(objects, id)
    if c ~= expected then return false, id, c end
  end
  return true
end

-- 1. Defaults when the files are present
package.loaded["mwpluginpatches.config"] = nil
package.loaded["mwpluginpatches.patches.stAlchemyMossWebs"] = nil
package.loaded["DOR.GPObjectReplacer"] = nil
local cfg = require("mwpluginpatches.config")
cfg.enabled = true
assert(cfg.isStAlchemyDorInstalled() == true, "ST Alchemy + DOR should be detected")
assert(cfg.stAlchemyMossWebsEnabled == true, "default on when installed")

local mergeCalls, loadCalls, fileCalls = 0, 0, 0
local OR = { mergedObjects = fullTable(0.25, 0.5) }
function OR.mergeReplacers() mergeCalls = mergeCalls + 1 end
function OR.loadORFiles()
  loadCalls = loadCalls + 1
  OR.mergedObjects = fullTable(0.25, 0.75)
  OR.mergeReplacers()
end
function OR.loadORFile()
  fileCalls = fileCalls + 1
  OR.mergedObjects = fullTable(0.25, 0.25)
  OR.mergeReplacers()
end
package.loaded["DOR.GPObjectReplacer"] = OR

local patch = require("mwpluginpatches.patches.stAlchemyMossWebs")
assert(patch.init() == true, "init")
assert(logged("hanging moss and spider webs always become ingredients"), "init log")
assert(logCount("hanging moss and spider webs always become ingredients") == 1, "one startup line")
assert(patch.init() == true, "init is idempotent")
assert(logCount("hanging moss and spider webs always become ingredients") == 1, "still one startup line")

local okMoss, mossCount = allMossWebsAreOne(OR.mergedObjects)
assert(okMoss, "already-loaded moss and webs are 1, count=" .. tostring(mossCount))
local okOther, otherId, otherChance = othersUntouched(OR.mergedObjects, 0.5)
assert(okOther, "kelp/coal/ashtree left at 0.5: " .. tostring(otherId) .. "=" .. tostring(otherChance))
assert(chanceOf(OR.mergedObjects, "FLORA_BC_MOSS_01") == 1, "mixed-case moss id is raised")

-- 2. Loaders wrapped: a later DOR load still gets 100%
OR.mergedObjects = fullTable(0.25, 0.75)
OR.loadORFiles()
assert(loadCalls == 1, "original loadORFiles still runs")
okMoss = allMossWebsAreOne(OR.mergedObjects)
assert(okMoss, "chances applied after loadORFiles")
okOther, otherId, otherChance = othersUntouched(OR.mergedObjects, 0.75)
assert(okOther, "0.75 pack others left alone after loadORFiles: " .. tostring(otherId) .. "=" .. tostring(otherChance))

OR.mergedObjects = fullTable(0.25, 0.25)
OR.loadORFile("data files\\\\mwse\\\\mods\\\\_OR_\\\\_OR_STAlchemy")
assert(fileCalls == 1, "original loadORFile still runs")
okMoss = allMossWebsAreOne(OR.mergedObjects)
assert(okMoss, "chances applied after loadORFile")
okOther, otherId, otherChance = othersUntouched(OR.mergedObjects, 0.25)
assert(okOther, "0.25 others left alone after loadORFile: " .. tostring(otherId) .. "=" .. tostring(otherChance))

-- 3. Late initialized also applies (DOR may load after our file-scope init).
-- Call the handler directly: fire("initialized") would also run config.lua's
-- priority-100000 refill, which puts defaulted keys (including enabled=false) back.
OR.mergedObjects = fullTable(0.25, 0.5)
patch.onInitialized()
okMoss = allMossWebsAreOne(OR.mergedObjects)
assert(okMoss, "chances applied on late initialized")
local initList = handlers["initialized"]
local foundLate = false
for _, h in ipairs(initList) do
  if h.fn == patch.onInitialized then
    foundLate = true
    assert(h.priority == -100, "initialized priority is after DOR's default 0")
  end
end
assert(foundLate, "late initialized handler registered")

-- 4. referenceActivated reroll, before DOR, only for unreplaced targets
local dorSaw = {}
event.register("referenceActivated", function(e)
  local g = e.reference.data and e.reference.data.GPDOR
  dorSaw[#dorSaw + 1] = g and g.attemptedReplace
end, { priority = 0 })

local actList = handlers["referenceActivated"]
local foundBefore = false
for _, h in ipairs(actList) do
  if h.fn == patch.onReferenceActivated then
    foundBefore = true
    assert(h.priority == 10, "referenceActivated priority is before DOR's default 0")
  end
end
assert(foundBefore, "referenceActivated handler registered")

local moss = {
  baseObject = { id = "flora_bc_moss_07" },
  data = { GPDOR = { attemptedReplace = true } },
}
fire("referenceActivated", { reference = moss })
assert(moss.data.GPDOR.attemptedReplace == false, "unreplaced moss is rolled again")
assert(moss.data.GPDOR.actuallyReplaced == nil, "did not mark it replaced")
assert(dorSaw[#dorSaw] == false, "DOR sees the cleared flag")

local web = {
  baseObject = { id = "FURN_WEB00" },
  data = { GPDOR = { attemptedReplace = true } },
}
fire("referenceActivated", { reference = web })
assert(web.data.GPDOR.attemptedReplace == false, "mixed-case web is rolled again")

local already = {
  baseObject = { id = "flora_bc_moss_03" },
  data = { GPDOR = { attemptedReplace = true, actuallyReplaced = true } },
}
fire("referenceActivated", { reference = already })
assert(already.data.GPDOR.attemptedReplace == true, "already-replaced moss is left alone")
assert(already.data.GPDOR.actuallyReplaced == true, "actuallyReplaced stays set")

local kelp = {
  baseObject = { id = "Flora_kelp_01" },
  data = { GPDOR = { attemptedReplace = true } },
}
fire("referenceActivated", { reference = kelp })
assert(kelp.data.GPDOR.attemptedReplace == true, "kelp is not rerolled")

local bare = { baseObject = { id = "flora_bc_moss_01" } }
fire("referenceActivated", { reference = bare })
assert(bare.data == nil, "a moss with no GPDOR data is not given any")

local coal = {
  object = { id = "furn_coalpile00" },
  data = { GPDOR = { attemptedReplace = true } },
}
fire("referenceActivated", { reference = coal })
assert(coal.data.GPDOR.attemptedReplace == true, "coal is not rerolled")

-- Lazy apply on activation if the table was reset
OR.mergedObjects = fullTable(0.25, 0.5)
fire("referenceActivated", { reference = { baseObject = { id = "furn_web10" }, data = {} } })
okMoss = allMossWebsAreOne(OR.mergedObjects)
assert(okMoss, "chances applied lazily on referenceActivated")

local function resetLogsAndHandlers()
  for i = #logs, 1, -1 do logs[i] = nil end
  for k in pairs(handlers) do handlers[k] = nil end
end

-- 5. Missing DOR / ST Alchemy: do nothing quietly
package.loaded["mwpluginpatches.config"] = nil
package.loaded["mwpluginpatches.patches.stAlchemyMossWebs"] = nil
package.loaded["DOR.GPObjectReplacer"] = nil
present[dorPath] = nil
present[staPath] = nil
resetLogsAndHandlers()
local missing = require("mwpluginpatches.config")
assert(missing.isStAlchemyDorInstalled() == false, "missing files are not detected")
assert(missing.stAlchemyMossWebsEnabled == false, "default off when missing")
missing.enabled = true
missing.stAlchemyMossWebsEnabled = true
local quiet = require("mwpluginpatches.patches.stAlchemyMossWebs")
assert(quiet.init() == false, "init stays off when files are missing")
assert(#logs == 0, "no log when DOR is missing")
assert(handlers["referenceActivated"] == nil, "no handler when DOR is missing")

-- 6. Toggle off
package.loaded["mwpluginpatches.config"] = nil
package.loaded["mwpluginpatches.patches.stAlchemyMossWebs"] = nil
package.loaded["DOR.GPObjectReplacer"] = { mergedObjects = fullTable(0.25, 0.25) }
present[dorPath] = true
present[staPath] = true
resetLogsAndHandlers()
local toggled = require("mwpluginpatches.config")
toggled.enabled = true
toggled.stAlchemyMossWebsEnabled = false
local offPatch = require("mwpluginpatches.patches.stAlchemyMossWebs")
assert(offPatch.init() == false, "init stays off when the toggle is off")
assert(#logs == 0, "no log when the toggle is off")
assert(chanceOf(package.loaded["DOR.GPObjectReplacer"].mergedObjects, "furn_web00") == 0.25, "toggle off does not change chances")

-- 7. Target set
local nTargets = 0
for _ in pairs(offPatch.TARGETS) do nTargets = nTargets + 1 end
assert(nTargets == 23, "21 moss + 2 webs")
assert(offPatch.isTargetId("flora_bc_moss_01") and offPatch.isTargetId("flora_bc_moss_21"))
assert(offPatch.isTargetId("furn_web00") and offPatch.isTargetId("furn_web10"))
assert(not offPatch.isTargetId("flora_bc_moss_22") and not offPatch.isTargetId("Flora_kelp_01"))
assert(not offPatch.isTargetId("furn_coalpile00") and not offPatch.isTargetId("flora_ashtree_01"))

print("ok")
""".replace("SUITE", SUITE)


def test_st_alchemy_moss_webs_rate(tmp_path):
    out = subprocess.run([LUAJIT, "-"], input=BOOT, capture_output=True, text=True, cwd=str(tmp_path), timeout=60)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr


def test_wired_into_main_mcm_and_metadata():
    def read(*parts):
        with open(os.path.join(*parts), encoding="utf-8") as f:
            return f.read()
    main = read(MOD, "main.lua")
    assert 'require("mwpluginpatches.patches.stAlchemyMossWebs")' in main
    assert "stAlchemyMossWebs" in main
    assert 'id = "stAlchemyMossWebsEnabled"' in read(MOD, "mcm.lua")
    assert "isStAlchemyDorInstalled" in read(MOD, "config.lua")
    meta = read(ROOT, "lua tools", "mwpluginpatches-metadata.toml")
    assert "ST Alchemy hanging moss and spider webs always become ingredient containers" in meta
    assert "stAlchemyMossWebs" in read(ROOT, "docs", "MORE_INFO.md")


def test_files_are_utf8_lf_without_bom():
    for rel in ("patches/stAlchemyMossWebs.lua", "config.lua", "main.lua", "mcm.lua"):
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
    path = os.path.join(MOD, "patches", "stAlchemyMossWebs.lua")
    out = subprocess.run([LUAJIT, "-e", "assert(loadfile([[%s]]))" % path.replace("\\", "/")],
                         capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stdout + out.stderr
