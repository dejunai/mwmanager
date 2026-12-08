"""mwpluginpatches More QuickLoot: Empty Scripted Corpses. With More QuickLoot, a dead creature that
carries nothing and whose script has an OnActivate block (any plugin's, nothing listed by name) gets no
More QuickLoot menu, so a normal activation reaches its script. Creatures with loot keep the menu.
Done by blocking and claiming More QuickLoot's pick_container event at a higher priority. The script
is recognised from tes3script.byteCode: OnActivate compiles to the 16-bit opcode 0x1018. No
third-party files are edited."""
import os
import re
import struct
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
MOD = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite", "mwpluginpatches").replace("\\", "/")
needs_luajit = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")

BOOT = r"""
registered, logs = {}, {}
package.loaded["suitelog"] = { info = function(fmt, ...) logs[#logs + 1] = string.format(fmt, ...) end }
cfg = {
  enabled = true, quickLootScriptedCorpsesEnabled = true, mql = true,
  isMoreQuickLootInstalled = function() return cfg.mql end,
  isQuickLootScriptedCorpsesActive = function() return cfg.mql end,
}
package.loaded["mwpluginpatches.config"] = cfg
tes3 = { objectType = { creature = 1, npc = 2 } }
event = {
  register = function(name, fn, opts)
    registered[name] = registered[name] or {}
    local list = registered[name]
    list[#list + 1] = { fn = fn, priority = (opts and opts.priority) or 0, filter = opts and opts.filter }
    table.sort(list, function(a, b) return a.priority > b.priority end)
  end,
}
function trigger(name, payload, opts)
  for _, h in ipairs(registered[name] or {}) do
    if h.filter == nil or (opts and opts.filter == h.filter) then h.fn(payload) end
  end
  return payload
end
-- More QuickLoot's own handler, below ours: a dead creature gets its container menu
deadPicked = 0
event.register("herbert:MQL.pick_container", function(e)
  if e.claim or e.container_cls or e.is_organic or e.ref.isDead ~= true then return end
  e.container_cls = "Dead"
  deadPicked = deadPicked + 1
end, { filter = 1 })

-- compiled code: filler, then the OnActivate function (0x1018, little-endian) when asked
ACTIVATE = { 0x06, 0x01, 0x01, 0x0a, 0x20, 0x58, 0x18, 0x10, 0x20, 0x3d, 0x3d, 0x20, 0x31, 0x24, 0x01 }
PLAIN = { 0x06, 0x01, 0x01, 0x0a, 0x20, 0x58, 0x19, 0x10, 0x20, 0x3d, 0x3d, 0x20, 0x31, 0x24, 0x01 }
reads = {}
function script(id, code)
  local s = { id = id }
  return setmetatable(s, { __index = function(_, k)
    if k == "byteCode" then reads[id] = (reads[id] or 0) + 1; return code end
  end })
end
function ref(sc, dead, baseOnly, opts)
  opts = opts or {}
  local obj = { id = opts.id or "x", script = sc, sourceMod = opts.sourceMod, inventory = opts.inventory }
  local r = { isDead = dead }
  if baseOnly then r.baseObject = obj else r.baseObject = obj; r.object = obj end
  return r
end
function pick(r)
  local e = { ref = r, is_organic = false, block = false, claim = false }
  trigger("herbert:MQL.pick_container", e, { filter = 1 })
  return e
end
local patch = assert(loadfile([[@@MOD@@/patches/quickLootScriptedCorpses.lua]]))()
"""


def run(script):
    out = subprocess.run(
        [LUAJIT, "-"],
        input=(BOOT + script).replace("@@MOD@@", MOD),
        capture_output=True,
        text=True,
        cwd=ROOT,
        timeout=30,
    )
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr


def read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as f:
        return f.read()


@needs_luajit
def test_luajit_loadfile_patch_and_wiring_files():
    for rel in ("patches/quickLootScriptedCorpses.lua", "main.lua", "mcm.lua", "config.lua"):
        path = os.path.join(MOD, rel)
        out = subprocess.run(
            [LUAJIT, "-e", "assert(loadfile([[%s]]))" % path.replace("\\", "/")],
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert out.returncode == 0, rel + out.stdout + out.stderr


@needs_luajit
def test_init_registers_only_when_more_quickloot_is_detected():
    run(r"""
cfg.mql = false
assert(patch.init() == false and not patch.isRegistered())
cfg.mql = true
assert(patch.init() == true and patch.isRegistered())
local list = registered["herbert:MQL.pick_container"]
assert(list[1].fn == patch.onPickContainer and list[1].priority > 0 and list[1].filter == 1)
local n = #list
patch.init()
assert(#registered["herbert:MQL.pick_container"] == n)
print("ok")
""")


@needs_luajit
def test_any_mods_empty_dead_creature_with_an_onactivate_script_gets_no_quickloot_menu():
    run(r"""
assert(patch.init())
-- nothing is named: any script id, any plugin
for i, id in ipairs({ "ab01wlcrFishFreshScript", "AB01WLCRCRABSCRIPT", "tr_m3_hh_gm_veloth_reset_scr",
                      "t_sccrea_butterflycyr_01", "x32_crabscript", "anyModScript" }) do
  local e = pick(ref(script(id, ACTIVATE), true, false, { inventory = {} }))
  assert(e.block == true and e.claim == true and e.container_cls == nil, id)
end
assert(deadPicked == 0)
-- only the base object carries the script, empty inventory still matches
local e = pick(ref(script("baseOnly", ACTIVATE), true, true, { inventory = {} }))
assert(e.block and e.claim and e.container_cls == nil)
-- the pair at the very start and the very end of the code
e = pick(ref(script("first", { 0x18, 0x10, 0x01 }), true, false, { inventory = {} }))
assert(e.block and e.claim)
e = pick(ref(script("last", { 0x01, 0x18, 0x10 }), true, false, { inventory = {} }))
assert(e.block and e.claim)
-- an inventory of only zero-count stacks is empty
e = pick(ref(script("zero", ACTIVATE), true, false, { inventory = { { object = "x", count = 0 } } }))
assert(e.block and e.claim)
print("ok")
""")


@needs_luajit
def test_creatures_with_loot_or_no_onactivate_keep_the_quickloot_menu():
    run(r"""
assert(patch.init())
local loot = { { object = "ingred_scales_01", count = 2 } }
-- loot on the corpse keeps the menu, even with an OnActivate script
local e = pick(ref(script("a", ACTIVATE), true, false, { inventory = loot }))
assert(e.block == false and e.claim == false and e.container_cls == "Dead")
-- a live empty creature
e = pick(ref(script("b", ACTIVATE), false, false, { inventory = {} }))
assert(e.block == false and e.claim == false)
-- empty, but the script has no OnActivate block (death-only or timer scripts, an unscripted creature)
e = pick(ref(script("c", PLAIN), true, false, { inventory = {} }))
assert(e.block == false and e.claim == false and e.container_cls == "Dead")
e = pick(ref(nil, true, false, { inventory = {} }))
assert(e.block == false and e.claim == false)
e = pick(ref(script("d", {}), true, false, { inventory = {} }))
assert(e.block == false and e.claim == false)
-- a pair split across the end is not the opcode
e = pick(ref(script("e", { 0x01, 0x18 }), true, false, { inventory = {} }))
assert(e.block == false and e.claim == false)
-- unknown isDead, a nil inventory (cannot be read)
e = pick(ref(script("f", ACTIVATE), nil, false, { inventory = {} }))
assert(e.block == false and e.claim == false)
e = pick(ref(script("g", ACTIVATE), true))
assert(e.block == false and e.claim == false)
-- a restocking (negative) or unreadable count is loot
e = pick(ref(script("h", ACTIVATE), true, false, { inventory = { { object = "x", count = -1 } } }))
assert(e.block == false and e.claim == false)
e = pick(ref(script("i", ACTIVATE), true, false, { inventory = { { object = "x", count = "x" } } }))
assert(e.block == false and e.claim == false)
assert(deadPicked >= 6)
patch.onPickContainer(nil)
patch.onPickContainer({})
patch.onPickContainer({ ref = setmetatable({}, { __index = function() error("dead ref") end }) })
print("ok")
""")


@needs_luajit
def test_script_is_scanned_once_and_an_unreadable_one_is_not_skipped_or_cached():
    run(r"""
assert(patch.init())
local s = script("scanOnce", ACTIVATE)
for i = 1, 4 do
  local e = pick(ref(s, true, false, { inventory = {} }))
  assert(e.block and e.claim)
end
assert(reads.scanOnce == 1, reads.scanOnce)
-- a script without the opcode is cached as well, and the answer is per script id (case-insensitive)
local p = script("plainOnce", PLAIN)
for i = 1, 3 do assert(pick(ref(p, true, false, { inventory = {} })).block == false) end
assert(reads.plainOnce == 1)
assert(pick(ref(script("SCANONCE", PLAIN), true, false, { inventory = {} })).block == true)
assert(reads.SCANONCE == nil)
-- bytecode that cannot be read: not skipped, and tried again next time
local bad = setmetatable({ id = "bad" }, { __index = function(_, k)
  if k == "byteCode" then error("freed") end
end })
assert(pick(ref(bad, true, false, { inventory = {} })).block == false)
local broken = setmetatable({ id = "broken" }, { __index = function(_, k)
  if k == "byteCode" then return setmetatable({}, { __len = function() error("x") end, __index = function() error("y") end }) end
end })
assert(pick(ref(broken, true, false, { inventory = {} })).block == false)
assert(pick(ref({ id = "noCode" }, true, false, { inventory = {} })).block == false)
assert(pick(ref({}, true, false, { inventory = {} })).block == false)
patch.clearCache()
assert(pick(ref(s, true, false, { inventory = {} })).block == true)
assert(reads.scanOnce == 2)
print("ok")
""")


@needs_luajit
def test_toggle_is_read_at_event_time_and_nothing_is_logged_while_playing():
    run(r"""
assert(patch.init())
local s = script("t", ACTIVATE)
cfg.quickLootScriptedCorpsesEnabled = false
local e = pick(ref(s, true, false, { inventory = {} }))
assert(e.block == false and e.claim == false and e.container_cls == "Dead")
cfg.quickLootScriptedCorpsesEnabled = true
e = pick(ref(s, true, false, { inventory = {} }))
assert(e.block == true and e.container_cls == nil)
assert(#logs == 0)
cfg.quickLootScriptedCorpsesEnabled = false
package.loaded["mwpluginpatches.patches.quickLootScriptedCorpses"] = nil
registered = {}
local p2 = assert(loadfile([[@@MOD@@/patches/quickLootScriptedCorpses.lua]]))()
assert(p2.init() == false and p2.isRegistered())
print("ok")
""")


def test_wired_into_main_mcm_config_and_docs():
    main = read(MOD, "main.lua")
    assert 'require("mwpluginpatches.patches.quickLootScriptedCorpses")' in main
    assert "quickLootScriptedCorpses.init()" in main
    assert "abotFishQuickLoot" not in main
    mcm = read(MOD, "mcm.lua")
    assert 'id = "quickLootScriptedCorpsesEnabled"' in mcm
    assert 'subTab(behavior, "More QuickLoot", ' in mcm
    assert "More QuickLoot: Empty Scripted Corpses" in mcm and "Abot's Water Life\", string.format(\"QuickLoot" not in mcm
    config = read(MOD, "config.lua")
    assert "quickLootScriptedCorpsesEnabled = config.isQuickLootScriptedCorpsesActive()" in config
    assert "herbert100/more quickloot/main.lua" in config
    for gone in ("isAbotWaterLifeActive", "isAbotBirdsActive", "isCreaturesAndCrittersActive"):
        assert gone not in config, gone
    # the retired switch is only read to carry an old "off" over, then dropped
    assert all("loadedConfig.abotFishQuickLootEnabled" in line
               for line in config.splitlines() if "abotFishQuickLoot" in line)
    gating = config[config.index("function config.isQuickLootScriptedCorpsesActive()"):]
    assert gating.split("end", 1)[0].strip().endswith("return config.isMoreQuickLootInstalled()")
    assert "OnActivate" in read(ROOT, "docs", "MORE_INFO.md")
    assert "More QuickLoot: Empty Scripted Corpses" in read(ROOT, "docs", "MWSUITE-README.md")
    chg = read(ROOT, "docs", "dev", "CHANGELOG.md")
    unreleased = chg[chg.index("## [0.98.2-beta]"):chg.index("## [0.98.1-beta]")]
    assert "When More QuickLoot is detected, a dead creature that carries nothing and whose script has an OnActivate block" in unreleased.replace("\r\n", "\n").replace("\n  ", " ")
    toml = read(ROOT, "lua tools", "mwpluginpatches-metadata.toml")
    assert "When More QuickLoot is detected, a dead creature that carries nothing and whose script has an OnActivate block" in toml
    assert "70 of its creatures" not in toml


def test_no_plugin_or_script_is_named_in_the_patch():
    src = read(MOD, "patches", "quickLootScriptedCorpses.lua")
    code = "\n".join(line for line in src.splitlines() if not line.lstrip().startswith("--")).lower()
    for name in ("ab01", "abotwaterlife", "birds", "critters", ".esm", ".esp", "water_life"):
        assert name not in code, name


def test_files_are_utf8_lf_without_bom():
    for rel in ("patches/quickLootScriptedCorpses.lua",):
        with open(os.path.join(MOD, rel), "rb") as f:
            data = f.read()
        assert not data.startswith(b"\xef\xbb\xbf") and b"\r\n" not in data
        data.decode("ascii")
        assert "MW Conflict Tools Team" in data.decode("ascii")


# ---- the opcode itself, against the game's own scripts (skipped without the Morrowind install) ----

DATA_DIRS = [os.environ.get("MORROWIND_DATA", ""), r"G:\Program Files\Steam\steamapps\common\Morrowind\Data Files"]
DATA = next((d for d in DATA_DIRS if d and os.path.isdir(d)), None)
OPCODE = b"\x18\x10"  # 0x1018, what the patch scans for


def compiled_scripts(path):
    with open(path, "rb") as f:
        b = f.read()
    p = 0
    while p + 16 <= len(b):
        kind, size = b[p:p + 4], struct.unpack("<I", b[p + 4:p + 8])[0]
        body = b[p + 16:p + 16 + size]
        p += 16 + size
        if kind != b"SCPT":
            continue
        q, name, code, text = 0, None, None, ""
        while q + 8 <= len(body):
            sub, ssize = body[q:q + 4], struct.unpack("<I", body[q + 4:q + 8])[0]
            data = body[q + 8:q + 8 + ssize]
            q += 8 + ssize
            if sub == b"SCHD":
                name = data[:32].split(b"\0")[0].decode("latin1")
            elif sub == b"SCDT":
                code = data
            elif sub == b"SCTX":
                text = data.decode("latin1")
        if name and code is not None:
            yield name, code, text


@pytest.mark.skipif(DATA is None, reason="Morrowind Data Files not available")
def test_onactivate_opcode_matches_the_scripts_of_the_base_game():
    seen = hits = 0
    wrong = []
    missed = []
    for esm in ("Morrowind.esm", "Tribunal.esm", "Bloodmoon.esm"):
        path = os.path.join(DATA, esm)
        if not os.path.isfile(path):
            continue
        for name, code, text in compiled_scripts(path):
            stripped = re.sub(r";[^\r\n]*", "", text)
            wants = re.search(r"\bonactivate\b", stripped, re.I) is not None
            has = OPCODE in code
            seen += 1
            hits += wants
            if has and not wants:
                wrong.append(name)
            if wants and not has:
                missed.append(name)
    assert seen > 1000 and hits > 200
    assert not wrong, wrong  # the opcode never shows up in a script that has no OnActivate
    assert len(missed) <= 2, missed  # a local variable named OnActivate or code after a stray "end"
