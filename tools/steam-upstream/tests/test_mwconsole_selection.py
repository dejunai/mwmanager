"""mwconsole selection details: collapsed script variables, an actor's combat target, and attached animation files."""
import os
import subprocess
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
LUAJIT = Path(os.environ.get("MWMANAGER_LUAJIT", ROOT / "tools" / "luajit" / "luajit.exe"))
MOD = ROOT / "lua tools" / "MWSE" / "mods" / "mwsuite" / "mwconsole"
pytestmark = pytest.mark.skipif(not LUAJIT.is_file(), reason="LuaJIT not available")


def run_lua(script):
    result = subprocess.run([str(LUAJIT), "-", str(MOD)], input=script, capture_output=True, text=True, cwd=ROOT)
    assert result.returncode == 0, result.stderr + result.stdout


COLLECT = r"""
local MOD = arg[1]
package.path = MOD .. "/?.lua;" .. MOD .. "/?/init.lua;" .. package.path
tes3 = {
    objectType = { creature = 0, npc = 1, faction = 2 },
    actorType = { creature = 0, npc = 1, player = 2 },
    getOwner = function() return nil end,
    getFileSource = function() return nil end,
    player = { id = "player" },
    mobilePlayer = nil,
}
event = { trigger = function() end }
json = { encode = function() return "{}" end }
package.preload["mwconsole.effects.collect"] = function()
    return {
        active = function() return {} end,
        isDead = function() return false end,
        isValid = function() return true end,
        isActor = function() return true end,
    }
end
local collect = assert(loadfile(MOD .. "/selection/collect.lua"))()

local function vec(x, y, z)
    local v = { x = x, y = y, z = z }
    function v:distance(other)
        local dx, dy, dz = self.x - other.x, self.y - other.y, self.z - other.z
        return math.sqrt(dx * dx + dy * dy + dz * dz)
    end
    return v
end

local cell = { id = "Seyda Neen", editorName = "Seyda Neen" }

local function actor(opts)
    opts = opts or {}
    local objectType = opts.creature and tes3.objectType.creature or tes3.objectType.npc
    local actorType = opts.player and tes3.actorType.player or (opts.creature and tes3.actorType.creature or tes3.actorType.npc)
    local obj = {
        id = opts.baseId or opts.id or "actor",
        name = opts.name or opts.baseId or opts.id or "actor",
        objectType = objectType,
        sourceMod = opts.sourceMod or "test.esp",
    }
    local ref = {
        id = opts.id or "actor00000000",
        object = obj,
        baseObject = obj,
        sourceMod = opts.sourceMod or "test.esp",
        cell = opts.cell or cell,
        position = vec(opts.x or 0, opts.y or 0, opts.z or 0),
        orientation = { x = 0, y = 0, z = 0 },
        scale = 1,
        data = {},
        tempData = {},
        attachments = opts.attachments,
        context = opts.context or {},
    }
    if opts.script then
        obj.script = opts.script
    end
    local mobile = {
        reference = ref,
        object = obj,
        actorType = actorType,
        inCombat = opts.inCombat or false,
        actionData = opts.actionData or {},
        hostileActors = opts.hostileActors or {},
        health = { current = opts.health or 50, base = 50 },
        magicka = { current = 10, base = 10 },
        fatigue = { current = 20, base = 20 },
    }
    ref.mobile = mobile
    if opts.player then
        tes3.player = ref
        tes3.mobilePlayer = mobile
    end
    return ref, mobile
end
"""


def test_out_of_combat_is_none():
    run_lua(COLLECT + r"""
local ref, mobile = actor({ id = "aa_comp_jiub00000000", baseId = "aa_comp_jiub", name = "Jiub" })
local rows = collect.combatRows(mobile)
assert(#rows == 1 and rows[1].label == "Combat" and rows[1].value == "none", "out of combat is none, got " .. tostring(rows[1] and rows[1].value))
""")


def test_combat_target_includes_name_id_kind_and_distance():
    run_lua(COLLECT + r"""
local jiub = actor({ id = "aa_comp_jiub00000000", baseId = "aa_comp_jiub", name = "Jiub", x = 0, y = 0, z = 0 })
local mothRef, moth = actor({ id = "moth00000001", baseId = "moth", name = "Moth", creature = true, x = 30, y = 40, z = 0 })
jiub.mobile.inCombat = true
jiub.mobile.actionData.target = moth
local rows = collect.combatRows(jiub.mobile)
assert(#rows == 1, "one combat row when the only hostile is the current target")
assert(rows[1].label == "Combat")
local v = rows[1].value
assert(v:find("Moth", 1, true), "name: " .. v)
assert(v:find("moth00000001", 1, true), "unique id: " .. v)
assert(v:find("creature", 1, true), "kind: " .. v)
assert(v:find("50 units", 1, true), "distance 30-40-0 is 50 units: " .. v)
""")


def test_a_tiny_unseen_creature_is_still_listed():
    run_lua(COLLECT + r"""
local jiub = actor({ id = "aa_comp_jiub00000000", name = "Jiub", x = 0, y = 0, z = 0 })
local _, bat = actor({ id = "bat00000000", baseId = "bat", name = "Cave Bat", creature = true, x = 3, y = 4, z = 0 })
jiub.mobile.inCombat = true
jiub.mobile.actionData.target = bat
local v = collect.combatRows(jiub.mobile)[1].value
assert(v:find("Cave Bat", 1, true) and v:find("bat00000000", 1, true) and v:find("5 units", 1, true), v)
""")


def test_other_hostiles_are_listed_without_repeating_the_target():
    run_lua(COLLECT + r"""
local jiub = actor({ id = "aa_comp_jiub00000000", name = "Jiub", x = 0, y = 0, z = 0 })
local _, moth = actor({ id = "moth00000001", baseId = "moth", name = "Moth", creature = true, x = 10, y = 0, z = 0 })
local _, rat = actor({ id = "rat00000002", baseId = "rat", name = "Rat", creature = true, x = 0, y = 80, z = 0 })
jiub.mobile.inCombat = true
jiub.mobile.actionData.target = moth
jiub.mobile.hostileActors = { moth, rat }
local rows = collect.combatRows(jiub.mobile)
assert(rows[1].value:find("Moth", 1, true) and rows[1].value:find("moth00000001", 1, true), rows[1].value)
assert(#rows == 2 and rows[2].label == "Hostiles", "other hostiles get their own brief line")
assert(rows[2].value:find("Rat", 1, true) and rows[2].value:find("rat00000002", 1, true), rows[2].value)
assert(not rows[2].value:find("moth00000001", 1, true), "the current target is not repeated in Hostiles")
""")


def test_in_combat_with_hostiles_but_no_current_target():
    run_lua(COLLECT + r"""
local jiub = actor({ id = "aa_comp_jiub00000000", name = "Jiub", x = 0, y = 0, z = 0 })
local _, moth = actor({ id = "moth00000001", name = "Moth", creature = true, x = 10, y = 0, z = 0 })
jiub.mobile.inCombat = true
jiub.mobile.actionData = {}
jiub.mobile.hostileActors = { moth }
local rows = collect.combatRows(jiub.mobile)
assert(rows[1].value == "no current target", rows[1].value)
assert(rows[2] and rows[2].label == "Hostiles" and rows[2].value:find("moth00000001", 1, true), "hostiles still listed")
""")


def test_combat_rows_nil_check_missing_action_data_and_positions():
    run_lua(COLLECT + r"""
local jiub = actor({ id = "aa_comp_jiub00000000", name = "Jiub" })
jiub.mobile.inCombat = true
jiub.mobile.actionData = nil
jiub.mobile.hostileActors = nil
local rows = collect.combatRows(jiub.mobile)
assert(rows[1].value == "in combat (no target)", rows[1].value)

local broken = {
    inCombat = true,
    actionData = setmetatable({}, { __index = function() error("actionData boom") end }),
    hostileActors = setmetatable({}, { __index = function() error("hostile boom") end }),
}
local ok, rows2 = pcall(collect.combatRows, broken)
assert(ok, "pcall-guarded accessors must not raise")
assert(rows2[1].label == "Combat")

assert(#collect.combatRows(nil) == 0, "no mobile, no rows")
""")


def test_a_non_actor_has_no_combat_row():
    run_lua(COLLECT + r"""
local crate = {
    id = "crate00000000",
    object = { id = "crate", name = "Crate", objectType = tes3.objectType.npc and 99 or 99, sourceMod = "Morrowind.esm" },
    sourceMod = "Morrowind.esm",
    cell = { id = "Seyda Neen", editorName = "Seyda Neen" },
    position = vec(0, 0, 0),
    orientation = { x = 0, y = 0, z = 0 },
    scale = 1,
    data = {},
    tempData = {},
}
crate.baseObject = crate.object
local rows = collect.rows(crate, { noEvent = true })
for _, r in ipairs(rows) do
    assert(r.label ~= "Combat" and r.label ~= "Hostiles", "non-actors have no combat line")
end
""")


def test_ai_settings_fight_alarm_hello_flee_are_listed():
    """MWS-47 follow-up (2026-11-29): the panel showed no aggro. A spawned hermit crab's fight is raised to 60 by
    its script (base 40); both are shown, and an unchanged value is shown once."""
    run_lua(COLLECT + r"""
local ref, mobile = actor({ id = "ab01hermitcrab00000005", baseId = "ab01hermitcrab", name = "Hermit Crab", creature = true })
ref.object.aiConfig = { fight = 40, alarm = 70, hello = 0, flee = 50 }
mobile.fight, mobile.alarm, mobile.hello, mobile.flee = 60, 70, 0, 50
local rows = collect.rows(ref, { noEvent = true })
local got = {}
for _, r in ipairs(rows) do if r.section == "Actor" then got[r.label] = r.value end end
assert(got.Fight == "60 (base 40)", tostring(got.Fight))
assert(got.Alarm == "70" and got.Hello == "0" and got.Flee == "50", "unchanged values shown once")
local order = {}
for _, r in ipairs(rows) do if r.section == "Actor" then order[#order + 1] = r.label end end
assert(order[1] == "Combat" and order[2] == "Fight" and order[3] == "Alarm", table.concat(order, ","))
-- no live value: the base record's, marked; neither: no row
local ref2, mobile2 = actor({ id = "x00000000", baseId = "x" })
ref2.object.aiConfig = { fight = 30 }
local ai = collect.aiRows(mobile2, ref2.object)
assert(#ai == 1 and ai[1].label == "Fight" and ai[1].value == "30 (base)", tostring(ai[1] and ai[1].value))
assert(#collect.aiRows(nil, ref2.object) == 0, "no mobile, no rows")
local broken = setmetatable({}, { __index = function() error("boom") end })
assert(#collect.aiRows(broken, nil) == 0, "a mobile that raises gives no rows")
""")


def test_player_target_is_labelled_player():
    run_lua(COLLECT + r"""
local bandit = actor({ id = "bandit00000000", name = "Bandit", x = 0, y = 0, z = 0 })
local playerRef, playerMob = actor({ id = "player", baseId = "player", name = "Player", player = true, x = 100, y = 0, z = 0 })
bandit.mobile.inCombat = true
bandit.mobile.actionData.target = playerMob
local v = collect.combatRows(bandit.mobile)[1].value
assert(v:find("player", 1, true) and v:find("100 units", 1, true), v)
""")


def test_script_variables_are_tagged_and_copy_all_still_includes_them():
    run_lua(COLLECT + r"""
local script = {
    id = "aa_partnerStealth",
    sourceMod = "Friends & Foes - base.esm",
    getVariableData = function()
        return {
            friend = { type = "s" },
            sneak = { type = "f" },
        }
    end,
}
local ref = actor({
    id = "aa_comp_jiub00000000",
    baseId = "aa_comp_jiub",
    name = "Jiub",
    script = script,
    attachments = { variables = {} },
    context = { friend = 1, sneak = 0.5 },
})
local rows = collect.rows(ref, { noEvent = true })
local scriptRow, vars = nil, {}
for _, r in ipairs(rows) do
    if r.section == "Script" and r.label == "Script" then
        scriptRow = r
        assert(r.group == nil, "the Script line is not a variable")
    elseif r.group == "variables" then
        vars[#vars + 1] = r
    end
end
assert(scriptRow, "Script line present")
assert(#vars == 2, "both locals are tagged as variables")
table.sort(vars, function(a, b) return a.label < b.label end)
assert(vars[1].label:find("friend", 1, true) and vars[1].value == "1")
assert(vars[2].label:find("sneak", 1, true) and vars[2].value == "0.50")
local text = table.concat(collect.asText(rows), "\n")
assert(text:find("friend", 1, true) and text:find("sneak", 1, true), "Copy all / asText includes every variable")
""")



def test_no_animation_data_adds_no_animation_rows():
    run_lua(COLLECT + r"""
local ref = actor({ id = "aa_comp_jiub00000000", name = "Jiub" })
assert(#collect.animationFiles(ref) == 0, "no animation data, no files")
local rows = collect.rows(ref, { noEvent = true })
for _, r in ipairs(rows) do
    assert(r.label ~= "Animation" and r.label ~= "Keyframe", "no animation lines: " .. r.label)
end
""")


def test_base_animation_nif_and_kf_are_listed_with_their_source():
    run_lua(COLLECT + r"""
local present = {
    ["meshes\\base_anim.nif"] = "bsa",
    ["meshes\\xbase_anim.nif"] = "bsa",
    ["meshes\\xbase_anim.kf"] = "bsa",
}
tes3.getFileSource = function(path)
    if type(path) ~= "string" then return nil end
    return present[path:lower():gsub("/", "\\")]
end
local function seq(name) return { filename = name } end
local ref = actor({ id = "aa_comp_jiub00000000", name = "Jiub" })
ref.animationData = {
    keyframeLayers = {
        { upper = seq("xbase_anim.kf"), lower = seq("xbase_anim.kf"), leftArm = seq("xbase_anim.kf") },
    },
}
local files = collect.animationFiles(ref)
local paths = {}
for _, f in ipairs(files) do paths[#paths + 1] = f.label .. ": " .. f.path end
local joined = table.concat(paths, "\n")
assert(#files == 3, "nif, x-nif and kf, not a row per body section:\n" .. joined)
local byPath = {}
for _, f in ipairs(files) do byPath[f.path:lower()] = f end
assert(byPath["meshes\\base_anim.nif"] and byPath["meshes\\base_anim.nif"].label == "Animation", joined)
assert(byPath["meshes\\xbase_anim.nif"] and byPath["meshes\\xbase_anim.nif"].label == "Animation", joined)
assert(byPath["meshes\\xbase_anim.kf"] and byPath["meshes\\xbase_anim.kf"].label == "Keyframe", joined)
local rows = collect.rows(ref, { noEvent = true })
local values = {}
for _, r in ipairs(rows) do
    if r.section == "Files" and (r.label == "Animation" or r.label == "Keyframe") then
        values[#values + 1] = r.label .. ": " .. r.value
        assert(r.action == "copy")
    end
end
local text = table.concat(values, "\n")
assert(text:find("Meshes\\base_anim.nif [BSA]", 1, true), text)
assert(text:find("Meshes\\xbase_anim.nif [BSA]", 1, true), text)
assert(text:find("Meshes\\xbase_anim.kf [BSA]", 1, true), text)
""")


def test_a_custom_loaded_animation_and_its_loose_kf_are_listed():
    run_lua(COLLECT + r"""
local present = {
    ["meshes\\base_anim.nif"] = "bsa",
    ["meshes\\xbase_anim.kf"] = "bsa",
    ["meshes\\mca\\barsit.nif"] = "file",
    ["meshes\\mca\\xbarsit.kf"] = "file",
}
tes3.getFileSource = function(path)
    if type(path) ~= "string" then return nil end
    return present[path:lower():gsub("/", "\\")]
end
local function seq(name) return { filename = name } end
local ref = actor({ id = "bar_sitter00000000", name = "Bar Sitter" })
ref.animationData = {
    hasOverrideAnimations = true,
    keyframeLayers = {
        [0] = { upper = seq("xbase_anim.kf"), lower = seq("xbase_anim.kf"), leftArm = seq("xbase_anim.kf") },
        [2] = { upper = seq("MCA\\xbarsit.kf"), lower = seq("MCA\\xbarsit.kf"), leftArm = seq("MCA\\xbarsit.kf") },
    },
}
local files = collect.animationFiles(ref)
local byPath = {}
for _, f in ipairs(files) do byPath[f.path:lower()] = f end
assert(byPath["meshes\\mca\\barsit.nif"] and byPath["meshes\\mca\\barsit.nif"].label == "Animation")
assert(byPath["meshes\\mca\\xbarsit.kf"] and byPath["meshes\\mca\\xbarsit.kf"].label == "Keyframe")
assert(byPath["meshes\\base_anim.nif"], "base anim still listed")
assert(not byPath["meshes\\mca\\xbarsit.nif"], "missing companion x-nif is omitted")
local rows = collect.rows(ref, { noEvent = true })
local text = table.concat(collect.asText(rows), "\n")
assert(text:find("Meshes\\MCA\\barsit.nif [loose]", 1, true) or text:find("Meshes\\mca\\barsit.nif [loose]", 1, true), text)
assert(text:find("Meshes\\MCA\\xbarsit.kf [loose]", 1, true) or text:find("Meshes\\mca\\xbarsit.kf [loose]", 1, true), text)
""")


def test_animation_files_from_the_controller_or_manager_and_nil_checks():
    run_lua(COLLECT + r"""
tes3.getFileSource = function(path)
    if type(path) == "string" and path:lower():find("extra", 1, true) then return "file" end
    if type(path) == "string" and path:lower():find("xbase_anim.kf", 1, true) then return "bsa" end
    if type(path) == "string" and path:lower():find("base_anim.nif", 1, true) then return "bsa" end
    return nil
end
assert(#collect.animationFiles(nil) == 0)
assert(#collect.animationFiles({}) == 0)
local boom = actor({ id = "broken" })
boom.animationData = setmetatable({}, { __index = function() error("anim boom") end })
local ok, files = pcall(collect.animationFiles, boom)
assert(ok and type(files) == "table", "exploding animationData must not raise")

-- attachments.animation and mobile.animationController.animationData are accepted
local ref = actor({ id = "via_controller" })
ref.animationData = nil
ref.attachments = {
    animation = {
        manager = { sequences = { { filename = "extra\\wave.kf" } } },
    },
}
local found = collect.animationFiles(ref)
local saw = false
for _, f in ipairs(found) do
    if f.path:lower():find("extra\\wave.kf", 1, true) then saw = true end
end
assert(saw, "manager sequences are included")

local ref2 = actor({ id = "via_mobile" })
ref2.animationData = nil
ref2.mobile.animationController = {
    animationData = {
        keyframeLayers = { { upper = { filename = "xbase_anim.kf" } } },
    },
}
local paths = {}
for _, f in ipairs(collect.animationFiles(ref2)) do paths[f.path:lower()] = true end
assert(paths["meshes\\xbase_anim.kf"], "controller animationData is used")
""")


def test_sequence_name_is_used_when_filename_is_empty_and_only_kf_names_count():
    run_lua(COLLECT + r"""
tes3.getFileSource = function(path)
    local p = path:lower()
    if p == "meshes\\mca\\xbarsit.kf" or p == "meshes\\mca\\barsit.nif" then return "file" end
    return nil
end
local ref = actor({ id = "bar_sitter00000001" })
ref.animationData = { keyframeLayers = {
    { upper = { filename = "", name = "MCA\\xbarsit.kf" }, lower = { filename = nil, name = "Idle8" } },
} }
local byPath = {}
for _, f in ipairs(collect.animationFiles(ref)) do byPath[f.path:lower()] = f end
assert(byPath["meshes\\mca\\xbarsit.kf"] and byPath["meshes\\mca\\xbarsit.kf"].label == "Keyframe", "name used")
assert(byPath["meshes\\mca\\barsit.nif"], "companion of the named kf")
for p in pairs(byPath) do assert(not p:find("idle8", 1, true), "a group name is not a file: " .. p) end
""")


def test_in_game_empty_sequences_fall_back_to_naming_rules():
    # in game niSequence.filename and .name can be empty or a group name: Farys (Danae's Edits eater, a Breton
    # woman with AM\AM_Eater.nif) showed no animation line at 11:2x PT
    run_lua(COLLECT + r"""
local present = {
    ["meshes\\base_anim.nif"] = "bsa", ["meshes\\xbase_anim.kf"] = "bsa", ["meshes\\xbase_anim.nif"] = "bsa",
    ["meshes\\base_anim_female.nif"] = "bsa", ["meshes\\xbase_anim_female.kf"] = "bsa",
    ["meshes\\base_animkna.nif"] = "bsa", ["meshes\\xbase_animkna.kf"] = "bsa",
    ["meshes\\am\\am_eater.nif"] = "file", ["meshes\\am\\xam_eater.nif"] = "file", ["meshes\\am\\xam_eater.kf"] = "file",
}
tes3.getFileSource = function(path) return present[path:lower():gsub("/", "\\")] end
local function labels(ref)
    local out = {}
    for _, f in ipairs(collect.animationFiles(ref)) do out[f.path:lower()] = f.label end
    return out
end
local empty = { upper = { filename = "", name = "" }, lower = { name = "Idle2" } }
local farys = actor({ id = "AM_EaterNight07" })
farys.object.mesh = "AM\\AM_Eater.nif"
farys.object.female = true
farys.object.race = { id = "Breton", isBeast = false }
farys.animationData = { hasOverrideAnimations = true, keyframeLayers = { empty, empty, empty } }
local got = labels(farys)
assert(got["meshes\\xbase_anim.kf"] == "Keyframe", "base kf")
assert(got["meshes\\xbase_anim_female.kf"] == "Keyframe", "female kf")
assert(got["meshes\\am\\xam_eater.kf"] == "Keyframe", "custom kf from the mesh")
assert(got["meshes\\am\\xam_eater.nif"] == "Animation", "custom x-nif from the mesh")
assert(not got["meshes\\xbase_animkna.kf"], "not a beast")

-- a beast race uses the kna file instead; a derived file the game cannot find is left out
local khajiit = actor({ id = "khajiit_eater" })
khajiit.object.mesh = "AM\\AM_Missing.nif"
khajiit.object.race = { id = "Khajiit", isBeast = true }
khajiit.animationData = { keyframeLayers = { empty } }
got = labels(khajiit)
assert(got["meshes\\xbase_animkna.kf"] == "Keyframe" and not got["meshes\\xbase_anim.kf"], "beast base kf")
for p in pairs(got) do assert(not p:find("missing", 1, true), "missing file listed: " .. p) end

-- a vanilla NPC (no animation mesh) gets only the base files; nil pieces do not raise
local plain = actor({ id = "fargoth" })
plain.animationData = { keyframeLayers = {} }
got = labels(plain)
assert(got["meshes\\xbase_anim.kf"] and not got["meshes\\am\\xam_eater.kf"], "plain NPC")
local odd = actor({ id = "odd" })
odd.object.race = setmetatable({}, { __index = function() error("race boom") end })
odd.object.mesh = 42
odd.animationData = {}
local ok = pcall(collect.animationFiles, odd)
assert(ok, "odd object raised")
""")


def test_the_objects_own_mesh_is_not_repeated_as_an_animation_row():
    run_lua(COLLECT + r"""
tes3.getFileSource = function(path)
    if type(path) == "string" and path:lower():find("base_anim", 1, true) then return "bsa" end
    return nil
end
local ref = actor({ id = "skel" })
ref.object.mesh = "base_anim.nif"
ref.baseObject.mesh = "base_anim.nif"
ref.animationData = { keyframeLayers = { { upper = { filename = "xbase_anim.kf" } } } }
local rows = collect.rows(ref, { noEvent = true })
local mesh, animNif, kf = 0, 0, 0
for _, r in ipairs(rows) do
    if r.section == "Files" then
        if r.label == "Mesh" and r.value:lower():find("meshes\\base_anim.nif", 1, true) then mesh = mesh + 1 end
        if r.label == "Animation" and r.value:lower():find("meshes\\base_anim.nif", 1, true) then animNif = animNif + 1 end
        if r.label == "Keyframe" then kf = kf + 1 end
    end
end
assert(mesh == 1, "listed once as Mesh")
assert(animNif == 0, "the same path is not repeated as Animation")
assert(kf >= 1, "the kf is still listed")
""")



PANEL = r"""
local MOD = arg[1]
local function stubModule(fields)
    return setmetatable(fields or {}, { __index = function() return function() end end })
end
local function element()
    local e = { children = {} }
    function e:createBlock() local c = element(); self.children[#self.children+1] = c; return c end
    function e:createLabel(p) local c = element(); c.text = p and p.text; self.children[#self.children+1] = c; return c end
    function e:createButton(p)
        local c = element()
        c.text = p and p.text
        c.handlers = {}
        function c:register(ev, fn) self.handlers[ev] = fn end
        self.children[#self.children+1] = c
        return c
    end
    function e:createTextSelect(p)
        local c = element()
        c.text = p and p.text
        c.handlers = {}
        function c:register(ev, fn) self.handlers[ev] = fn end
        self.children[#self.children+1] = c
        return c
    end
    function e:createVerticalScrollPane()
        local c = element()
        local body = element()
        function c:getContentElement() return body end
        c.body = body
        self.scroll = c
        return c
    end
    function e:register() end
    function e:updateLayout() end
    function e:destroyChildren() self.children = {}; self.scroll = nil end
    function e:destroy() end
    function e:findChild() end
    return e
end
local function allText(e, acc)
    acc = acc or {}
    if e.text then acc[#acc + 1] = e.text end
    for _, c in ipairs(e.children or {}) do allText(c, acc) end
    if e.scroll then allText(e.scroll, acc) end
    if e.body then allText(e.body, acc) end
    return acc
end
local function findText(win, needle)
    for _, t in ipairs(allText(win.menu)) do
        if tostring(t):find(needle, 1, true) then return t end
    end
end
local function findSelect(e, needle)
    if e.text and e.handlers and e.handlers.mouseClick and tostring(e.text):find(needle, 1, true) then return e end
    local found
    for _, c in ipairs(e.children or {}) do
        found = findSelect(c, needle)
        if found then return found end
    end
    if e.scroll then
        found = findSelect(e.scroll, needle)
        if found then return found end
    end
    if e.body then
        found = findSelect(e.body, needle)
        if found then return found end
    end
end
tes3 = { player = {}, mobilePlayer = {}, menuMode = function() return false end, getPlayerTarget = function() return nil end, messageBox = function() end }
tes3ui = {
    getViewportSize = function() return 1000, 800 end,
    getPalette = function() return {1,1,1} end,
    log = function() end,
    findMenu = function() return { visible = true } end,
    getConsoleReference = function() return { id = "aa_comp_jiub00000000" } end,
    createTooltipMenu = function() return element() end,
    enterMenuMode = function() end,
    leaveMenuMode = function() end,
    acquireTextInput = function() end,
    menuMode = function() return true end,
    moveMenuToFront = function() end,
    createMenu = function(p) local m = element(); m.id = p.id; return m end,
}
copied = nil
os = { setClipboardText = function(t) copied = t; return true end }
mwse = { loadConfig = function(_, d) d.enabled = true; d.panel.on = true; return d end, saveConfig = function() end, log = function() end }
event = { register = function() end, unregister = function() end }
package.preload["mwconsole.config"] = function() return assert(loadfile(MOD .. "/config.lua"))() end
package.preload["mwconsole.log"] = function() return stubModule() end
package.preload["mwconsole.guard"] = function()
    local windows = {}
    local guard = stubModule({
        isGameLoaded = function() return true end,
        needGame = function() return nil end,
        run = function(_, fn, ...) return true, fn(...) end,
        focusConsole = function() end,
        getWindow = function(id) return windows[id] end,
    })
    function guard.openWindow(spec)
        local existing = windows[spec.id]
        if existing and existing.menu then
            existing.menu:destroyChildren()
            existing.build = spec.build or existing.build
            existing.build(existing.menu, existing)
            return existing
        end
        local menu = tes3ui.createMenu({ id = spec.id })
        local win = { id = spec.id, menu = menu, build = spec.build }
        windows[spec.id] = win
        spec.build(menu, win)
        return win
    end
    return guard
end
package.preload["mwconsole.effects.collect"] = function()
    return { isValid = function() return true end, isActor = function() return true end }
end
package.preload["mwconsole.effects.window"] = function() return stubModule() end
local varRows = {}
for i = 1, 57 do
    varRows[i] = { section = "Script", label = string.format("var%d (short)", i), value = tostring(i), group = "variables" }
end
package.preload["mwconsole.selection.collect"] = function()
    return {
        rows = function()
            local rows = {
                { section = "Object", label = "Reference", value = "aa_comp_jiub00000000", action = "copy" },
                { section = "Script", label = "Script", value = "aa_partnerStealth (Friends & Foes - base.esm)", action = "copy" },
            }
            for _, r in ipairs(varRows) do rows[#rows + 1] = r end
            rows[#rows + 1] = { section = "Actor", label = "Combat", value = "Moth (moth00000001, creature, 50 units)" }
            return rows
        end,
        asText = function(rows)
            local lines = {}
            for _, r in ipairs(rows) do
                lines[#lines + 1] = string.format("%s: %s", r.label, r.value)
            end
            return lines
        end,
    }
end
local panel = assert(loadfile(MOD .. "/selection/panel.lua"))()
"""


def test_variables_start_collapsed_with_a_count_and_the_script_line_stays_visible():
    run_lua(PANEL + r"""
local win = panel.refresh()
assert(findText(win, "Script: aa_partnerStealth"), "Script line stays visible")
assert(findText(win, "Variables (57) [+]"), "collapsed header shows the count, got texts:\n" .. table.concat(allText(win.menu), "\n"))
assert(not findText(win, "var1 (short)"), "variable rows are hidden while collapsed")
assert(findText(win, "Combat: Moth (moth00000001, creature, 50 units)"), "combat line is shown")
""")


def test_clicking_the_variables_header_expands_them_and_remembers_the_state():
    run_lua(PANEL + r"""
local win = panel.refresh()
local header = findSelect(win.menu, "Variables (57) [+]")
assert(header, "clickable variables header")
header.handlers.mouseClick()
assert(findText(win, "Variables (57) [-]"), "header flips to expanded")
assert(findText(win, "var1 (short): 1"), "first variable is visible")
assert(findText(win, "var57 (short): 57"), "last variable is visible")
assert(findText(win, "Script: aa_partnerStealth"), "Script line still visible")
local again = panel.refresh()
assert(again == win, "same window")
assert(findText(win, "Variables (57) [-]"), "expanded state is kept for the session")
assert(findText(win, "var1 (short): 1"), "variables stay visible after a refresh")
""")


def test_copy_all_includes_variables_while_the_list_is_collapsed():
    run_lua(PANEL + r"""
local win = panel.refresh()
assert(findText(win, "Variables (57) [+]"), "starts collapsed")
assert(not findText(win, "var1 (short)"), "hidden in the panel")
assert(win.copyAllButton and win.copyAllButton.handlers.mouseClick, "Copy all button")
win.copyAllButton.handlers.mouseClick()
assert(type(copied) == "string" and copied:find("var1 (short): 1", 1, true), "Copy all has var1:\n" .. tostring(copied))
assert(copied:find("var57 (short): 57", 1, true), "Copy all has var57")
assert(copied:find("Script: aa_partnerStealth", 1, true), "Copy all has the Script line")
""")


def test_selection_modules_register_no_per_frame_handlers():
    panel = (MOD / "selection" / "panel.lua").read_text(encoding="utf-8")
    collect = (MOD / "selection" / "collect.lua").read_text(encoding="utf-8")
    text = panel + "\n" + collect
    for ev in ("enterFrame", "simulate", "rendered"):
        assert ev not in text, f"{ev} must not appear in the selection modules"


def test_npc_class_row_and_missing_class():
    run_lua(COLLECT + r"""
local function classRow(ref)
    for _, r in ipairs(collect.rows(ref, { noEvent = true })) do
        if r.section == "Actor" and r.label == "Class" then return r.value end
    end
end
local ref = actor({ id = "fisher00000000", name = "Mad Fisherman" })
assert(classRow(ref) == "none", "no loaded class: none, got " .. tostring(classRow(ref)))
ref.object.class = { id = "T_Glb_Fisherman", name = "Fisherman", sourceMod = "Tamriel_Data.esm" }
assert(classRow(ref) == "Fisherman (T_Glb_Fisherman, Tamriel_Data.esm)", tostring(classRow(ref)))
local crab = actor({ id = "crab00000000", name = "Crab", creature = true })
for _, r in ipairs(collect.rows(crab, { noEvent = true })) do
    assert(r.label ~= "Class", "creatures have no class row")
end
""")
