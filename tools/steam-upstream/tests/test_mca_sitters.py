"""mwpluginpatches: Morrowind Comes Alive bar sitters (patches/mcaSitters.lua).

1. Facing: Small QoL Improvements turns any clicked NPC toward the player in a
   default-priority activate handler. For MCA sitters (script MCA_sitters) and
   NPCs held in place by their own animation (Wander distance 0), the facing is
   saved at priority 10000 and put back at -10000, and once more on menuExit.
2. Seat height: MCA and Danae's Edits place eaters (AM\\AM_Eater.nif) at floor
   height for the original Animated Morrowind eater pose (Idle2-Idle4, pelvis about
   53 units up). Danae's Edits / Repopulated Morrowind ship a seat-rooted
   xAM_Eater.kf with only Idle and Idle2. Which one is deployed is read from the
   file's own text keys (the actor's animation layers also carry the base idles,
   which gave a false "MCA's is deployed" at 10:53 PT). With the seat-rooted one,
   an eater (not Repopulated's own) is lifted onto the top of the nearest stool or
   bench within 16 units, once, and its Wander idles are set to Idle2 only. With
   MCA's own eater (Idle3/Idle4 present) or an unreadable file nothing changes.
3. Drinkers (MCA\\MCA_AM_SitBar.nif, Idle8/Idle9 and no Idle) loop Idle8 as their
   resting pose, once per load; combat hands the AI back.
Nothing runs per frame.
"""
import os
import re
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
}
function fire(name, e)
  local list = handlers[tostring(name)] or {}
  table.sort(list, function(a, b) return a.priority > b.priority end)
  for _, h in ipairs(list) do h.fn(e) end
end
mwse = { log = function(fmt, ...) logs[#logs + 1] = string.format(fmt, ...) end,
  Logger = { new = function() return { outputFile = true, info = function(_, ...) mwse.log(...) end } end },
         loadConfig = function() return nil end, saveConfig = function() end }
function logged(text) for _, l in ipairs(logs) do if l:find(text, 1, true) then return true end end return false end
local wanders = {}
tes3 = {
  event = setmetatable({}, { __index = function(_, k) return k end }),
  objectType = { npc = "NPC", creature = "CREA", static = "STAT", activator = "ACTI" },
  aiPackage = { wander = 0, travel = 1 },
  animationGroup = { idle = 0, idle2 = 1, idle3 = 2, idle4 = 3, idle8 = 7 },
  animationStartFlag = { immediate = 0, normal = 1 },
  activeMods = { ["MCA.esm"] = true },
  isModActive = function(name) return tes3.activeMods[name] == true end,
  isInitialized = function() return false end,
  findGlobal = function() return nil end, getScript = function() return nil end,
  getObject = function() return nil end, findDialogue = function() return nil end,
  getActiveCells = function() return tes3._cells or {} end,
  setAIWander = function(p) wanders[#wanders + 1] = p end,
  playAnimation = function(p) plays[#plays + 1] = p end,
  getFileSource = function(rel)
    local f = kfFiles[string.lower(rel)]
    if f == nil then return nil end
    if f == "bsa" then return "bsa", rel end
    return "file", f
  end,
}
plays = {}
-- the deployed .kf files: lower-case Data Files path -> a real temporary file (or "bsa")
kfFiles = {}
local tmpFiles = {}
local function kfFile(size, keys)
  local body = table.concat(keys, "\0") .. "\0"
  body = body .. string.rep("\1", size - #body)
  local path = os.tmpname()
  local fh = assert(io.open(path, "wb")); fh:write(body); fh:close()
  tmpFiles[#tmpFiles + 1] = path
  return path
end
local MCA_EATER = kfFile(22183, { "Idle: Start", "Idle: Stop", "Idle2: Start", "Idle3: Start", "Idle4: Start" })
local SEAT_EATER = kfFile(28571, { "Idle: Start", "Idle: Stop", "Idle2: Start", "Idle2: Stop" })
local MCA_DRINKER = kfFile(9000, { "Idle8: Start", "Idle8: Stop", "Idle9: Start", "Idle9: Stop" })
local RESTING_DRINKER = kfFile(9000, { "Idle: Start", "Idle8: Start", "Idle9: Start" })
local EATER_KEY, DRINKER_KEY = "meshes\\am\\xam_eater.kf", "meshes\\mca\\xmca_am_sitbar.kf"
kfFiles[EATER_KEY], kfFiles[DRINKER_KEY] = SEAT_EATER, MCA_DRINKER
tes3vector3 = { new = function(x, y, z) return { x = x, y = y, z = z } end }
timer = { delayOneFrame = function(fn) fn() end,
          start = function(p) p.callback() end }
lfs = { fileexists = function() return false end }
package.path = [[SUITE/?.lua;]] .. package.path

local sitterScript = { id = "MCA_sitters" }
local function npc(id, opts)
  opts = opts or {}
  local base = { id = id, objectType = tes3.objectType.npc, mesh = opts.mesh or "", script = opts.script }
  if type(opts.script) == "string" then base.script = { id = opts.script } end
  local pkg = opts.pkg
  local ref = {
    id = id, object = base, baseObject = base, facing = opts.facing or 1.0,
    position = { x = opts.x or 0, y = opts.y or 0, z = opts.z or 0 }, cell = opts.cell,
    mobile = { isDead = false, aiPlanner = { getActivePackage = function() return pkg end } },
    animationData = opts.layers and { animGroupLayerIndices = opts.layers } or nil,
  }
  ref.mobile.reference = ref
  return ref
end
local function stat(id, x, y, z, top)
  return { id = id, object = { id = id, boundingBox = { max = { z = top } } }, position = { x = x, y = y, z = z }, scale = 1 }
end
local function cell(refs)
  return { iterateReferences = function(_, filter)
    local i = 0
    return function()
      while true do
        i = i + 1
        local r = refs[i]
        if not r then return nil end
        local t = r.object.objectType or tes3.objectType.static
        local ok = false
        if type(filter) == "table" then
          for _, f in ipairs(filter) do if f == t then ok = true end end
        else ok = (filter == t) end
        if ok then return r end
      end
    end
  end }
end

package.loaded["mwpluginpatches.config"] = nil
package.loaded["mwpluginpatches.patches.mcaSitters"] = nil
local cfg = require("mwpluginpatches.config")
cfg.enabled = true
assert(cfg.isMcaActive() == true, "MCA detected")
assert(cfg.mcaSitterFacingEnabled == true and cfg.mcaSitterSeatEnabled == true, "both default on with MCA")

local patch = require("mwpluginpatches.patches.mcaSitters")
assert(patch.init() == true, "init")
assert(logged("Sitters: MCA facing kept"), "init log")
assert(handlers.simulate == nil and handlers.enterFrame == nil, "nothing per frame")
local pr = {}
for _, h in ipairs(handlers.activate) do pr[#pr + 1] = h.priority end
table.sort(pr)
assert(pr[1] == -10000 and pr[2] == 10000, "activate save/restore at +10000 / -10000")

-- Small QoL Improvements' faceMe, default priority
tes3.player = { facing = 0.25 }
tes3.mobilePlayer = { isSneaking = false }
event.register("activate", function(e)
  if e.activator ~= tes3.player then return end
  if e.target and e.target.mobile and not e.target.mobile.isDead then
    e.target.facing = tes3.player.facing - math.pi
  end
end)

local wander0 = { type = tes3.aiPackage.wander, distance = 0, duration = 5 }
local wander512 = { type = tes3.aiPackage.wander, distance = 512, duration = 5 }

-- 1. MCA sitter keeps its facing
local sitter = npc("_mca_sitbar_dunmer_m1", { mesh = "MCA\\MCA_AM_SitBar.nif", script = sitterScript, pkg = wander0, facing = 1.57 })
fire("activate", { activator = tes3.player, target = sitter })
assert(sitter.facing == 1.57, "MCA sitter facing restored: " .. tostring(sitter.facing))
assert(logged("put a seated NPC's facing back"), "restore logged")

-- 2. other posed NPC (own animation, wander 0) keeps facing; walker, vanilla NPC still turn
local reader = npc("am_reader01", { mesh = "AM\\AM_Reader2.nif", pkg = wander0, facing = 2.0 })
fire("activate", { activator = tes3.player, target = reader })
assert(reader.facing == 2.0, "posed NPC facing restored")
local walker = npc("am_walker", { mesh = "AM\\AM_Walk.nif", pkg = wander512, facing = 2.0 })
fire("activate", { activator = tes3.player, target = walker })
assert(walker.facing ~= 2.0, "walker with wander distance still turns")
local vanilla = npc("fargoth", { mesh = "", pkg = wander0, facing = 2.0 })
fire("activate", { activator = tes3.player, target = vanilla })
assert(vanilla.facing ~= 2.0, "vanilla NPC still turns")
local crea = { id = "rat", object = { objectType = tes3.objectType.creature, mesh = "r\\rat.nif" }, facing = 2.0,
               position = { x = 0, y = 0, z = 0 }, mobile = { isDead = false } }
fire("activate", { activator = tes3.player, target = crea })
assert(crea.facing ~= 2.0, "creatures not covered")

-- 3. a turn during the menu is undone when the menu closes; only the last clicked NPC is tracked
local talker = npc("am_eater_talk", { mesh = "AM\\AM_Eater.nif", pkg = wander0, facing = 0.5 })
fire("activate", { activator = tes3.player, target = talker })
talker.facing = 3.0   -- engine dialogue turn
sitter.facing = 0.9   -- unrelated later change to an earlier click
fire("menuExit", {})
assert(talker.facing == 0.5, "menuExit restored the speaker")
assert(sitter.facing == 0.9, "earlier click not touched")

-- 4. seat-rooted (Danae's / Repopulated's) kf deployed: an MCA eater is lifted onto the nearest seat top,
-- idles set to Idle2 only. The actor's layers say Idle3/Idle4 come from the custom layer, as the base
-- animation's idles made them look at 10:53 PT; the file decides, not the layers.
local stool = stat("furn_de_p_stool_01_mca", 5, 0, 15, 30)   -- top at z 45
local farStool = stat("furn_de_p_stool_02_mca", 20, 0, 15, 30)
local tbl = stat("furn_de_p_table_01", 2, 0, 0, 60)
local tavern = cell({ farStool, tbl, stool })
local eater = npc("_mca_sitbar_dunmer_m2", { mesh = "AM\\AM_Eater.nif", script = sitterScript, pkg = wander0,
                  z = 0, cell = tavern, layers = { 2, 2, 2, 2 } })
tavern.refs = { eater }
fire("mobileActivated", { reference = eater })
assert(eater.position.z == 45, "eater lifted to seat top: " .. tostring(eater.position.z))
assert(#wanders == 1 and wanders[1].reference == eater and wanders[1].idles[1] == 100 and wanders[1].idles[3] == 0
  and wanders[1].range == 0, "idles set to Idle2 only")
assert(logged("seat-rooted version"), "seat log")
assert(logged("xAM_Eater.kf is seat (28571 bytes, Animated Morrowind - Danae's Edits / Repopulated Morrowind, "
  .. "idles: idle, idle2); eaters are lifted onto their seat"), "detection logged with what was found")
assert(patch.fixSeat(eater) == "done", "once per actor")

-- 5. reloaded eater already on its seat is not raised again
local eater2 = npc("_mca_sitbar_dunmer_m3", { mesh = "AM\\AM_Eater.nif", script = sitterScript, pkg = wander0,
                   z = 45, cell = tavern })
assert(patch.fixSeat(eater2) == "already seated", "idempotent")

-- 5b. Farys (AM_EaterNight07, Danae's Edits - Vv.esp, Pelagiad Halfway Tavern at 201,324,3, script
-- AM_Eater1_Script, Wander 0 with Idle2 40 / Idle3 20 / Idle4 60) next to the vanilla bar stool
-- furn_com_rm_barstool at 203.1,324.6,21.7: lifted onto it, idles Idle2 only.
local barstool = stat("furn_com_rm_barstool", 203.1, 324.6, 21.7, 25)
local chair = stat("furn_com_rm_chair_03", 231.6, 265.9, 36.0, 40)
local table3 = stat("furn_com_rm_table_03", 230.2, 208.8, 28.0, 30)
local bar = stat("Furn_Com_RM_Bar_04", 192.0, 374.1, 32.0, 60)
local halfway = cell({ chair, table3, bar, barstool })
local farys = npc("AM_EaterNight07", { mesh = "AM\\AM_Eater.nif", script = "AM_Eater1_Script",
                  pkg = { type = tes3.aiPackage.wander, distance = 0, duration = 5 }, x = 201, y = 324, z = 3,
                  cell = halfway })
local w0 = #wanders
fire("mobileActivated", { reference = farys })
assert(math.abs(farys.position.z - 46.7) < 0.001, "Farys lifted onto the bar stool: " .. tostring(farys.position.z))
assert(farys.position.x == 201 and farys.position.y == 324, "only the height changes")
assert(#wanders == w0 + 1 and wanders[#wanders].reference == farys and wanders[#wanders].idles[1] == 100
  and wanders[#wanders].idles[2] == 0 and wanders[#wanders].idles[3] == 0, "Farys plays Idle2 only")
assert(patch.fixSeat(farys) == "done", "Farys once")

-- 5c. Repopulated's own eaters are built for the seat-rooted file and left alone
local repop = npc("GVRM_eater_01", { mesh = "AM\\AM_Eater.nif", script = "GVRM_Night_NPC_Delete_Eat",
                  pkg = wander0, z = 0, cell = tavern })
assert(patch.fixSeat(repop) == "not an eater" and repop.position.z == 0, "Repopulated's eater untouched")

-- 6. MCA's own eater deployed (Idle3/Idle4 in the file): nothing changes, whatever the layers say
patch.kfCache = {}
kfFiles[EATER_KEY] = MCA_EATER
local mcaEater = npc("_mca_sitbar_imperial_m2", { mesh = "AM\\AM_Eater.nif", script = sitterScript, pkg = wander0,
                     z = 0, cell = tavern, layers = { 0, 2, 0, 0 } })
local before = #wanders
assert(patch.fixSeat(mcaEater) == "MCA eater animation", "MCA's eater left alone")
assert(mcaEater.position.z == 0 and #wanders == before, "no move, no AI change")
assert(logged("xAM_Eater.kf is floor (22183 bytes, Morrowind Comes Alive / Resources - Animated Morrowind, "
  .. "idles: idle, idle2, idle3, idle4); MCA's own eater animation is deployed"), "floor detection logged")
local farys2 = npc("AM_EaterNight07", { mesh = "AM\\AM_Eater.nif", script = "AM_Eater1_Script", pkg = wander0,
                   x = 201, y = 324, z = 3, cell = halfway })
assert(patch.fixSeat(farys2) == "MCA eater animation" and farys2.position.z == 3, "Danae's eater left on MCA's kf")

-- 6b. a kf in a BSA, or none at all: not recognised, nothing changes
for _, deployed in ipairs({ "bsa", false }) do
  patch.kfCache = {}
  kfFiles[EATER_KEY] = deployed or nil
  local e = npc("_mca_sitbar_unknown", { mesh = "AM\\AM_Eater.nif", script = sitterScript, pkg = wander0,
                z = 0, cell = tavern })
  assert(patch.fixSeat(e) == "unknown eater animation" and e.position.z == 0, "unknown kf: nothing changes")
end
patch.kfCache = {}
kfFiles[EATER_KEY] = SEAT_EATER

-- 7. drinkers are not eaters; eaters with no seat nearby are left alone
assert(patch.fixSeat(sitter) == "not an eater", "drinker is not an eater")
local lonely = npc("_mca_sitbar_nord_m2", { mesh = "AM\\AM_Eater.nif", script = sitterScript, pkg = wander0,
                   z = 0, x = 500, cell = tavern })
assert(patch.fixSeat(lonely) == "no seat" and lonely.position.z == 0, "no seat within radius")

-- 7b. drinkers: Idle8 loops as the resting pose, once per load; combat gives the AI back
local drinker = npc("_mca_sitbar_altmer_f1", { mesh = "MCA\\MCA_AM_SitBar.nif", script = sitterScript, pkg = wander0 })
fire("mobileActivated", { reference = drinker })
assert(#plays == 1 and plays[1].reference == drinker and plays[1].group == 7 and plays[1].loopCount == -1
  and plays[1].startFlag == 0, "drinker loops Idle8")
assert(logged("xMCA_AM_SitBar.kf is noRest"), "drinker detection logged")
assert(logged("bar drinkers keep their seated drink"), "drinker log")
fire("mobileActivated", { reference = drinker })
assert(#plays == 1 and patch.fixDrinker(drinker) == "done", "once while loaded")
fire("mobileDeactivated", { reference = drinker })
fire("mobileActivated", { reference = drinker })
assert(#plays == 2, "posed again when loaded again")
fire("combatStarted", { actor = drinker.mobile })
assert(#plays == 3 and plays[3].group == 0 and plays[3].reference == drinker, "combat hands the AI back")
fire("combatStarted", { actor = drinker.mobile })
fire("combatStarted", { actor = sitter.mobile })
fire("combatStarted", {})
assert(#plays == 3, "only a posed drinker, once")
assert(patch.fixDrinker(eater) == "not an MCA drinker", "eaters are not drinkers")
patch.kfCache = {}
kfFiles[DRINKER_KEY] = RESTING_DRINKER
local d2 = npc("_mca_sitbar_nord_f1", { mesh = "MCA\\MCA_AM_SitBar.nif", script = sitterScript, pkg = wander0 })
assert(patch.fixDrinker(d2) == "has a resting idle" and #plays == 3, "a drinker file with its own Idle is left alone")
patch.kfCache = {}
kfFiles[DRINKER_KEY] = MCA_DRINKER

-- 7c. lost seats (Balmora, South Wall Cornerclub after South Wall_TG_Hideout's layout won: MCA's drinker
-- 126 units from the nearest stool, in mid-air): a sitter with no seat where it was placed is moved onto
-- the nearest free one on its floor, facing the seat's way, one per seat; none free: left and logged.
local function seat(id, x, y, z, top, low, rz)
  return { id = id, object = { id = id, mesh = "f\\" .. id .. ".nif", boundingBox = { max = { z = top }, min = { z = low } } },
           position = { x = x, y = y, z = z }, orientation = { x = 0, y = 0, z = rz or 0 }, scale = 1 }
end
local stoolA = seat("furn_de_p_stool_01", 100, 0, 10, 20, -10, math.pi / 2)   -- floor 0, top 30
local benchB = seat("furn_de_ex_bench_01", 0, 150, 10, 20, -10, 0)
local upstairs = seat("furn_de_p_stool_02", 30, 0, 310, 20, -10, 0)            -- next floor up
local plant = seat("flora_plant_01", 5, 5, 0, 40, 0, 0)
local clubRefs = { plant, upstairs, benchB, stoolA }
local club = cell(clubRefs)
local floater = npc("_mca_sitbar_dunmer_f9", { mesh = "MCA\\MCA_AM_SitBar.nif", script = sitterScript, pkg = wander0,
                    x = 0, y = 0, z = 20, cell = club })
table.insert(clubRefs, 1, floater)
fire("mobileActivated", { reference = floater })
assert(math.abs(floater.position.x - 124) < 1e-6 and math.abs(floater.position.y) < 1e-6 and floater.position.z == 0,
  "drinker 24 units in front of the stool, on the floor: " .. floater.position.x .. "," .. floater.position.y .. "," .. floater.position.z)
assert(floater.facing == math.pi / 2, "facing the stool's way")
assert(logged("_mca_sitbar_dunmer_f9 had no seat where it was placed (0,0,20); moved onto furn_de_p_stool_01 100 units"),
  "latch logged")
local floatEater = npc("_mca_sitbar_dunmer_m9", { mesh = "AM\\AM_Eater.nif", script = sitterScript, pkg = wander0,
                       x = 0, y = 40, z = 20, cell = club })
table.insert(clubRefs, 1, floatEater)
assert(patch.fixSeat(floatEater) == "latched", "eater latched")
assert(floatEater.position.x == 0 and floatEater.position.y == 150 and floatEater.position.z == 30,
  "the stool is taken: onto the bench's top (seat-rooted eater)")
local third = npc("_mca_sitbar_dunmer_m8", { mesh = "AM\\AM_Eater.nif", script = sitterScript, pkg = wander0,
                  x = 10, y = 10, z = 20, cell = club })
assert(patch.fixSeat(third) == "no seat" and third.position.x == 10 and third.position.z == 20,
  "no free seat on its floor (the one upstairs does not count): left where it is")
assert(logged("_mca_sitbar_dunmer_m8 has no seat where it was placed and no free one within 192 units"), "logged")
patch.drinkerDone[floater] = nil
patch.fixDrinker(floater)
assert(math.abs(floater.position.x - 124) < 1e-6, "latched drinker stays put when loaded again")
-- a seat another sitter already uses is not free
local stoolC = seat("furn_de_p_stool_01", 0, 0, 10, 20, -10, 0)
local seated = npc("_mca_sitbar_nord_m9", { mesh = "MCA\\MCA_AM_SitBar.nif", script = sitterScript, pkg = wander0,
                   x = 0, y = 20, z = 0 })
local lost = npc("_mca_sitbar_nord_m7", { mesh = "AM\\AM_Eater.nif", script = sitterScript, pkg = wander0,
                 x = 100, y = 0, z = 0 })
seated.cell = cell({ seated, lost, stoolC })
lost.cell = seated.cell
assert(patch.fixSeat(lost) == "no seat" and lost.position.x == 100, "an occupied seat is not taken")

-- 8. nil pieces do not error
local bare = npc("_mca_sitbar_orc_m2", { mesh = "AM\\AM_Eater.nif", script = sitterScript, pkg = wander0 })
bare.cell = nil
assert(patch.fixSeat(bare) == "no seat", "no cell handled")
local ghost = npc("_mca_sitbar_orc_m3", { mesh = "MCA\\MCA_AM_SitBar.nif", script = sitterScript })
ghost.mobile = nil
assert(patch.fixDrinker(ghost) == "invalid" and patch.fixDrinker(nil) == "invalid", "drinker nil checks")
patch.onCombatStarted(nil)
patch.onMobileDeactivated(nil)
assert(patch.fixSeat(nil) == "invalid", "nil ref")
fire("activate", { activator = tes3.player, target = nil })
patch.onActivateSave(nil)
patch.onActivateRestore(nil)
patch.onMobileActivated(nil)
fire("mobileActivated", {})

-- 9. loaded walks active cells once, and poses drinkers again
local eater3 = npc("_mca_sitbar_breton_f2", { mesh = "AM\\AM_Eater.nif", script = sitterScript, pkg = wander0,
                   z = 0, cell = tavern })
local p0 = #plays
tes3._cells = { cell({ eater3, drinker }) }
fire("loaded", {})
assert(eater3.position.z == 45, "loaded handler lifted an eater already in the cell")
assert(#plays == p0 + 1 and plays[#plays].reference == drinker, "loaded re-poses a drinker in the cell")

-- 10. toggles off
cfg.mcaSitterFacingEnabled = false
local s2 = npc("_mca_sitbar_x", { mesh = "MCA\\MCA_AM_SitBar.nif", script = sitterScript, pkg = wander0, facing = 1.0 })
fire("activate", { activator = tes3.player, target = s2 })
assert(s2.facing ~= 1.0, "facing toggle off: Small QoL turn stays")
cfg.mcaSitterSeatEnabled = false
assert(patch.fixSeat(eater3) == "off", "seat toggle off")

-- 10b. any NPC with its own animation, seated on nothing, goes onto a free seat
assert(cfg.posedSittersEnabled == true, "seated NPCs default on")
local function posed(id, pelvis, fwd, knee, opts)
  local r = npc(id, { mesh = "am\\xam_sitting.nif", x = opts.x, y = opts.y, z = 0, facing = 0, pkg = wander0 })
  r.cell = opts.cell
  local bones = {
    ["Bip01 Pelvis"] = function() return r.position.x, r.position.y + fwd, r.position.z + pelvis end,
    ["Bip01 L Calf"] = function() return r.position.x, r.position.y + fwd + 20, r.position.z + knee end,
  }
  r.sceneNode = { getObjectByName = function(_, name)
    local b = bones[name]
    if not b then return nil end
    local x, y, z = b()
    return { worldTransform = { translation = { x = x, y = y, z = z } } }
  end }
  return r
end
local hall = {}
local stoolFar = stat("furn_de_stool_01", 150, 0, 0, 30)
local stoolHere = stat("furn_com_stool_02", 0, 500, 0, 30)
local midAir = posed("am_hand_placed_a", 45, -20, 47, { x = 0, y = 0, cell = nil })
local onStool = posed("am_hand_placed_b", 45, 0, 46, { x = 0, y = 500 })
local standing = posed("am_stander", 70, 0, 35, { x = 50, y = 0 })
local kneeling = posed("am_kneeler", 40, 0, 5, { x = 60, y = 0 })
local second = posed("am_hand_placed_c", 45, -20, 47, { x = 10, y = 0 })
local hallCell = cell({ stoolFar, stoolHere, midAir, onStool, standing, kneeling, second })
for _, r in ipairs({ midAir, onStool, standing, kneeling, second }) do r.cell = hallCell end
assert(patch.fixPosed(standing) == "not seated" and patch.fixPosed(kneeling) == "not seated", "standing and kneeling")
assert(patch.fixPosed(onStool) == "on a seat" and onStool.position.y == 500, "already on a stool")
assert(patch.fixPosed(midAir) == "latched", "mid-air sitter latched")
assert(midAir.position.x == 150 and math.abs(midAir.position.y - 20) < 1e-6 and midAir.position.z == 0,
  "origin 20 units ahead of the stool, so the pelvis (20 behind) lands on it")
assert(patch.fixPosed(midAir) == "done", "once")
assert(patch.fixPosed(second) == "no seat" and second.position.x == 10, "a taken seat is not shared")
local mcaOne = npc("_mca_sitbar_y", { mesh = "MCA\\MCA_AM_SitBar.nif", script = sitterScript, pkg = wander0 })
assert(patch.fixPosed(mcaOne) == "not posed", "MCA sitters are left to the MCA part")
local lateOne = posed("am_hand_placed_d", 45, -20, 47, { x = 0, y = 0 })
lateOne.cell = cell({ stat("furn_de_bench_01", 0, 150, 0, 30), lateOne })
fire("mobileActivated", { reference = lateOne })
assert(lateOne.position.y ~= 0, "mobileActivated schedules the pose check")
cfg.posedSittersEnabled = false
assert(patch.fixPosed(posed("am_x", 45, -20, 47, { x = 0, y = 0 })) == "off", "toggle off")

-- 10c. someone placed squarely on a chair is left exactly as placed (Seyda Neen census office, AM_Writer): the
-- chair's model top is its back, far above the pelvis; its base is at the sitter's origin height
cfg.posedSittersEnabled = true
local chair = seat("t_imp_furnr_chair_05", 184, -272, 238, 42, -48, math.pi)       -- base 190, back top 280
local writer = posed("am_writer", 35, 5, 36, { x = 181, y = -271 })
writer.position.z, writer.facing = 190, 0
writer.cell = cell({ chair, writer })
local before = { writer.position.x, writer.position.y, writer.position.z, writer.facing }
assert(patch.fixPosed(writer) == "on a seat", "seated on a chair, whatever its back reaches")
assert(writer.position.x == before[1] and writer.position.y == before[2] and writer.position.z == before[3]
  and writer.facing == before[4], "left exactly as placed")
-- his saved game (facing 180 from the old latch, placed 360, origin 194): still on the chair, so nothing is changed,
-- not even the facing; a turned save is the player's to fix (SetAngle), not this patch's
local saved = posed("am_writer", 35, 5, 36, { x = 180.5, y = -270.8 })
saved.position.z, saved.facing = 194, math.pi
saved.startingOrientation = { x = 0, y = 0, z = 2 * math.pi }
saved.startingPosition = { x = 180.5, y = -270.8, z = 190.4 }
saved.cell = cell({ chair, saved })
local was = { saved.position.x, saved.position.y, saved.position.z, saved.facing }
assert(patch.fixPosed(saved) == "on a seat", "a turned save is still seated on the chair")
assert(saved.position.x == was[1] and saved.position.y == was[2] and saved.position.z == was[3]
  and saved.facing == was[4], "nothing changed: position and facing as saved")
assert(not logged("am_writer"), "nothing logged for him")
-- a posed sitter that does need a seat keeps its own facing (the chair's is not taken)
local lost2 = posed("am_lost", 45, -20, 47, { x = 0, y = 0 })
lost2.facing = 1.0
local chair2 = seat("furn_de_bench_01", 0, 150, 10, 20, -10, 2.5)
lost2.cell = cell({ chair2, lost2 })
assert(patch.fixPosed(lost2) == "latched" and lost2.facing == 1.0, "own facing kept: " .. tostring(lost2.facing))
assert(logged("keeping its own facing"), "logged as keeping its facing")
-- posed on a crate (no seat word): the ray finds it just under the pelvis, so the NPC stays where it was placed
tes3.rayTest = function(p) return { distance = 6 } end
local onCrate = posed("am_on_crate", 45, -20, 47, { x = 0, y = 0 })
onCrate.cell = cell({ chair2, onCrate })
assert(patch.fixPosed(onCrate) == "on something" and onCrate.position.x == 0 and onCrate.position.y == 0, "on a crate")
tes3.rayTest = function(p) return { distance = p.maxDistance - 1 } end      -- only the floor below
local onFloor = posed("am_floating", 45, -20, 47, { x = 0, y = 0 })
onFloor.cell = cell({ chair2, onFloor })
assert(patch.fixPosed(onFloor) == "latched", "nothing but the floor: still latched")
tes3.rayTest = nil
local eater4 = npc("_mca_sitbar_f", { mesh = "AM\\AM_Eater.nif", script = sitterScript, pkg = wander0, x = 0, y = 40, z = 20,
                   facing = 0.5 })
eater4.cell = cell({ chair2, eater4 })
assert(patch.latch(eater4, 0, true) == "latched" and eater4.facing == 2.5, "MCA sitters still face the seat's way")

-- 11. MCA not active: defaults off and init does nothing
package.loaded["mwpluginpatches.config"] = nil
package.loaded["mwpluginpatches.patches.mcaSitters"] = nil
tes3.activeMods = {}
local off = require("mwpluginpatches.config")
assert(off.isMcaActive() == false and off.mcaSitterFacingEnabled == false and off.mcaSitterSeatEnabled == false,
  "default off without MCA")
off.posedSittersEnabled = false
assert(require("mwpluginpatches.patches.mcaSitters").init() == false, "init gated on MCA or seated NPCs")
off.posedSittersEnabled, off.enabled = true, true
assert(require("mwpluginpatches.patches.mcaSitters").init() == true, "seated NPCs start it without MCA")

for _, p in ipairs(tmpFiles) do os.remove(p) end
print("ok")
""".replace("SUITE", SUITE)


def test_mca_sitters_behaviour(tmp_path):
    out = subprocess.run([LUAJIT, "-"], input=BOOT, capture_output=True, text=True, cwd=str(tmp_path), timeout=60)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr


def read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as f:
        return f.read()


def test_wired_into_main_mcm_config_and_metadata():
    main = read(MOD, "main.lua")
    assert 'require("mwpluginpatches.patches.mcaSitters")' in main
    assert "pcall(mcaSitters.init)" in main and "config.isMcaActive()" in main
    mcm = read(MOD, "mcm.lua")
    assert 'id = "mcaSitterFacingEnabled"' in mcm and 'id = "mcaSitterSeatEnabled"' in mcm
    cfg = read(MOD, "config.lua")
    assert "mcaSitterFacingEnabled = config.isMcaActive()" in cfg
    assert "mcaSitterSeatEnabled = config.isMcaActive()" in cfg
    assert "Morrowind Comes Alive bar sitters" in read(ROOT, "lua tools", "mwpluginpatches-metadata.toml")
    assert "`mcaSitters`" in read(ROOT, "docs", "MORE_INFO.md")


def test_patch_is_event_driven_and_edits_no_third_party_file():
    src = read(MOD, "patches", "mcaSitters.lua")
    for frame_event in ("simulate", "enterFrame", "tes3.event.simulate"):
        assert "event.register(tes3.event.%s" % frame_event not in src
    assert "priority = this.PRIORITY_SAVE" in src and "priority = this.PRIORITY_RESTORE" in src
    assert "e.block =" not in src and "e.claim =" not in src, "activation is never blocked"
    # the two .kf files are read once ("rb"); nothing is ever written, moved or deleted
    assert re.findall(r"io\.open\(([^)]*)\)", src) == ['p, "rb"'], re.findall(r"io\.open\(([^)]*)\)", src)
    assert "os.remove" not in src and "os.rename" not in src and "io.write" not in src
    for ev in ("mobileActivated", "mobileDeactivated", "combatStarted", "loaded", "menuExit"):
        assert "tes3.event.%s" % ev in src, ev


def test_files_are_utf8_lf_without_bom():
    for rel in ("patches/mcaSitters.lua", "config.lua", "main.lua", "mcm.lua"):
        with open(os.path.join(MOD, rel), "rb") as f:
            data = f.read()
        assert not data.startswith(b"\xef\xbb\xbf") and b"\r\n" not in data, rel
        data.decode("utf-8")
    for rel in (os.path.join(ROOT, "lua tools", "mwpluginpatches-metadata.toml"),
                os.path.join(ROOT, "docs", "MORE_INFO.md"),
                os.path.abspath(__file__)):
        with open(rel, "rb") as f:
            data = f.read()
        assert not data.startswith(b"\xef\xbb\xbf") and b"\r\n" not in data, rel


def test_luajit_loadfile_patch():
    path = os.path.join(MOD, "patches", "mcaSitters.lua")
    out = subprocess.run([LUAJIT, "-e", "assert(loadfile([[%s]]))" % path.replace("\\", "/")],
                         capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stdout + out.stderr
