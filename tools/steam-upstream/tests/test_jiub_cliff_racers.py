r"""mwpluginpatches Friends & Frens: every kind of cliff racer counts toward Jiub's twenty. A racer (model
r\CliffRacer.nif in any case or path, or "cliff racer"/"cliffracer" in its id or name) killed by the player or Jiub
while aa_FF_jiub is below 10 adds one to the kill count of the plain "cliff racer" id, which his own script reads.
The plain id is not counted twice; aacliffkilled follows the kill count after each racer death."""
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
MOD = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite", "mwpluginpatches").replace("\\", "/")
pytestmark = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")

BOOT = r"""
handlers, logs, timers = {}, {}, {}
package.loaded["suitelog"] = { info = function(fmt, ...) logs[#logs + 1] = string.format(fmt, ...) end }
cfg = { enabled = true, jiubCliffRacersEnabled = true, fnf = true,
  isFriendsAndFrensActive = function() return cfg.fnf end }
package.loaded["mwpluginpatches.config"] = cfg
event = { register = function(n, f) handlers[n] = f end }
kills, globals, index = {}, {}, 1
objects = {}
playerMobile = { reference = { baseObject = { id = "player" } } }
tes3 = {
  event = setmetatable({}, { __index = function(_, k) return k end }),
  player = { data = {} },
  mobilePlayer = playerMobile,
  getJournalIndex = function(p) return index end,
  getKillCount = function(p) return kills[p.actor] or 0 end,
  getKillCounts = function() local t = {} for k, v in pairs(kills) do t[k] = v end return t end,
  incrementKillCount = function(p) kills[p.actor] = (kills[p.actor] or 0) + 1 end,
  setGlobal = function(id, v) globals[id] = v end,
  getObject = function(id) return objects[id] end,
}
timer = { simulate = 1, start = function(p) timers[#timers + 1] = p.callback end }
function runTimers() local t = timers timers = {} for _, f in ipairs(t) do f() end end
function crea(id, name, mesh) local o = { id = id, name = name, mesh = mesh } objects[id] = o return o end
function died(obj, killer)
  local ref = { baseObject = obj }
  handlers.death({ reference = ref, killer = killer })
  return ref
end
jiubMobile = { reference = { baseObject = { id = "aa_comp_jiub" } } }
guard = { reference = { baseObject = { id = "ordinator" } } }
local patch = assert(loadfile([[@@MOD@@/patches/jiubCliffRacers.lua]]))()
"""


def run(script):
    out = subprocess.run([LUAJIT, "-"], input=(BOOT + script).replace("@@MOD@@", MOD), capture_output=True,
                         text=True, cwd=ROOT, timeout=30)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr


def test_luajit_loadfile_patch_and_wiring_files():
    for rel in ("patches/jiubCliffRacers.lua", "main.lua", "mcm.lua", "config.lua"):
        path = os.path.join(MOD, rel)
        out = subprocess.run([LUAJIT, "-e", "assert(loadfile([[%s]]))" % path.replace("\\", "/")],
                             capture_output=True, text=True, timeout=30)
        assert out.returncode == 0, rel + out.stdout + out.stderr


def test_classify_matches_the_whole_load_order_list():
    run(r"""
local function c(id, name, mesh) return patch.classify({ id = id, name = name, mesh = mesh }) end
-- the matched kinds found in the Steam load order
for _, r in ipairs({
  { "_rr_cliff racer", "Cliff Racer", "r\\CliffRacer.NIF" }, { "aa_ff_other", "x", "R/CLIFFRACER.nif" },
  { "aa_racer1", "Young Cliff Racer", "r\\CliffRacer.NIF" }, { "aa_racer5", "Cliff Racer Broodmother", "r\\CliffRacer.NIF" },
  { "AF_bloated_racer", "Bloated Cliff Racer", "r\\CliffRacer.NIF" }, { "AF_leading_racer", "Bloated Cliff Racer", "r\\CliffRacer.NIF" },
  { "cliff racer_blighted", "Blighted Cliff Racer", "plx_crt\\CliffRacer_B.nif" },
  { "cliff racer_diseased", "Diseased Cliff Racer", "plx_crt\\CliffRacer_D.nif" },
  { "cliff racer_girdle_tail", "Girdle-tailed Cliff Racer", "r\\CliffRacer.NIF" },
  { "cliff racer_long_tail", "Long-tailed Cliff Racer", "r\\CliffRacer.NIF" },
  { "DN_cliff racer_diseased", "Diseased Cliff Racer", "r\\CliffRacer.NIF" },
  { "MwG_PiP_05CR1", "Cliff Racer", "r\\CliffRacer.NIF" }, { "TR_m2_q_IL_cliffracer", "Cliff Racer", "r\\CliffRacer.NIF" },
  { "TR_m3_HI_G1_cliffracer", "Cliff Racer", "r\\CliffRacer.NIF" }, { "TR_m4_FG_CliffRacer_01", "Thieving Cliff Racer", "r\\CliffRacer.NIF" },
  { "newbird", "Strange Bird", "somewhere/cliffracer.nif" }, { "x", "Cliff-Racer Drake", "m\\foo.nif" },
}) do assert(c(r[1], r[2], r[3]) == "extra", r[1]) end
-- the id the game counts itself
assert(c("cliff racer", "Cliff Racer", "r\\CliffRacer.NIF") == "counted")
assert(c("Cliff Racer", "Cliff Racer", "r\\CliffRacer.NIF") == "counted")
-- never counted: Dak, the quest's own racer; not racers at all
assert(c("aa_cm_cliff_racer", "Dak", "r\\CliffRacer.NIF") == nil)
assert(c("aa_ff_jiub_cliffracer", "Cliff Racer", "r\\CliffRacer.NIF") == nil)
for _, r in ipairs({ { "aa_beak1", "Razor Beak", "_Dan\\racers\\RazorBeak.nif" }, { "aa_cr_snake_RM01", "Black Racer", "x.nif" },
                     { "guar", "Guar", "r\\Guar.nif" }, { "", "", "" } }) do
  assert(c(r[1], r[2], r[3]) == nil, r[1])
end
assert(patch.classify(nil) == nil and patch.classify({}) == nil)
print("ok")
""")


def test_player_and_jiub_kills_of_other_racers_add_to_the_counted_id():
    run(r"""
assert(patch.init() == true and patch.isRegistered())
local diseased = crea("cliff racer_diseased", "Diseased Cliff Racer", "plx_crt\\CliffRacer_D.nif")
local tr = crea("TR_m3_HI_G1_cliffracer", "Cliff Racer", "r\\CliffRacer.NIF")
died(diseased, playerMobile)
died(tr, jiubMobile)
assert(kills["cliff racer"] == 2, "both counted")
runTimers()
assert(globals.aacliffkilled == 2, "the global follows the kill count")
-- someone else's kill, or no killer at all: not counted
died(crea("aa_racer1", "Young Cliff Racer", "r\\CliffRacer.NIF"), guard)
died(crea("aa_racer3", "Greater Cliff Racer", "r\\CliffRacer.NIF"), nil)
assert(kills["cliff racer"] == 2)
-- a kill reaches 20 the way the vanilla count does: the game's own kills of the plain id plus ours
kills["cliff racer"] = 18
died(crea("aa_racer4", "Mature Cliff Racer", "r\\CliffRacer.NIF"), playerMobile)
died(crea("aa_racer5", "Cliff Racer Broodmother", "r\\CliffRacer.NIF"), jiubMobile)
runTimers()
assert(kills["cliff racer"] == 20 and globals.aacliffkilled == 20)
assert(#logs == 0, "nothing is logged while playing")
print("ok")
""")


def test_the_plain_id_is_not_counted_twice_and_each_death_counts_once():
    run(r"""
assert(patch.init())
local plain = crea("cliff racer", "Cliff Racer", "r\\CliffRacer.NIF")
died(plain, playerMobile)
assert((kills["cliff racer"] or 0) == 0, "the game counts the plain id itself")
kills["cliff racer"] = 5   -- the game's own increment
runTimers()
assert(globals.aacliffkilled == 5, "the global is refreshed after a plain death too")
local d = crea("cliff racer_blighted", "Blighted Cliff Racer", "plx_crt\\CliffRacer_B.nif")
local ref = died(d, playerMobile)
handlers.death({ reference = ref, killer = playerMobile })
assert(kills["cliff racer"] == 6, "one death, one count")
-- Dak and the quest's racer never count
died(crea("aa_cm_cliff_racer", "Dak", "r\\CliffRacer.NIF"), playerMobile)
died(crea("aa_ff_jiub_cliffracer", "Cliff Racer", "r\\CliffRacer.NIF"), playerMobile)
-- a creature that is not a racer
died(crea("guar", "Guar", "r\\Guar.nif"), playerMobile)
assert(kills["cliff racer"] == 6)
print("ok")
""")


def test_nothing_counts_once_the_quest_is_finished_or_the_toggle_is_off():
    run(r"""
assert(patch.init())
local d = crea("cliff racer_diseased", "Diseased Cliff Racer", "plx_crt\\CliffRacer_D.nif")
index = 0
died(d, playerMobile)
assert(kills["cliff racer"] == 1, "kills before the rumor count too, as GetDeadCount does")
index = 10
died(d, playerMobile)
runTimers()
assert(kills["cliff racer"] == 1 and globals.aacliffkilled == nil, "finished: left alone")
index = 1
cfg.jiubCliffRacersEnabled = false
died(d, playerMobile)
assert(kills["cliff racer"] == 1)
cfg.jiubCliffRacersEnabled = true
died(d, playerMobile)
assert(kills["cliff racer"] == 2)
handlers.death(nil)
handlers.death({})
print("ok")
""")


def test_init_needs_friends_and_frens_and_the_suite_on():
    run(r"""
cfg.fnf = false
assert(patch.init() == false and not patch.isRegistered())
cfg.fnf = true
cfg.enabled = false
assert(patch.init() == false and not patch.isRegistered())
cfg.enabled = true
cfg.jiubCliffRacersEnabled = false
assert(patch.init() == false and patch.isRegistered(), "registered, toggle read at event time")
assert(handlers.death and handlers.loaded)
print("ok")
""")


def test_earlier_kills_are_added_once_per_save():
    run(r"""
assert(patch.init())
crea("cliff racer_diseased", "Diseased Cliff Racer", "plx_crt\\CliffRacer_D.nif")
crea("TR_m3_HI_G1_cliffracer", "Cliff Racer", "r\\CliffRacer.NIF")
crea("cliff racer", "Cliff Racer", "r\\CliffRacer.NIF")
crea("aa_cm_cliff_racer", "Dak", "r\\CliffRacer.NIF")
crea("guar", "Guar", "r\\Guar.nif")
kills = { ["cliff racer_diseased"] = 3, ["TR_m3_HI_G1_cliffracer"] = 4, ["cliff racer"] = 7,
          ["aa_cm_cliff_racer"] = 1, guar = 9, gone_mod_id = 5 }
handlers.loaded()
assert(kills["cliff racer"] == 14, kills["cliff racer"])
assert(globals.aacliffkilled == 14)
assert(tes3.player.data[patch.DATA].seeded == true and #logs == 1)
handlers.loaded()
assert(kills["cliff racer"] == 14, "once per save")
-- a new save, quest already finished: marked, nothing added
tes3.player.data = {}
index = 10
handlers.loaded()
assert(kills["cliff racer"] == 14 and tes3.player.data[patch.DATA].seeded == true)
-- toggle off: nothing is seeded
tes3.player.data = {}
index = 1
cfg.jiubCliffRacersEnabled = false
handlers.loaded()
assert(kills["cliff racer"] == 14 and tes3.player.data[patch.DATA] == nil)
print("ok")
""")


def read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as f:
        return f.read()


def test_no_quest_or_journal_text_is_touched():
    code = read(MOD, "patches", "jiubCliffRacers.lua")
    code = code.split("]]", 1)[1]  # the header comment talks about the quest; the code must not touch it
    for call in ("addJournalEntry", "updateJournal", "infoGetText", "infoFilter", "setText", ".text ="):
        assert call not in code
    assert "journal" not in code.lower().replace("getjournalindex", "")


def test_wired_into_main_mcm_config_and_docs():
    assert 'require("mwpluginpatches.patches.jiubCliffRacers")' in read(MOD, "main.lua")
    assert "jiubCliffRacers.init()" in read(MOD, "main.lua")
    assert 'id = "jiubCliffRacersEnabled"' in read(MOD, "mcm.lua")
    assert "jiubCliffRacersEnabled = fnf" in read(MOD, "config.lua")
    assert "jiubCliffRacers" in read(ROOT, "docs", "dev", "CHANGELOG.md")
    assert "Every Cliff Racer Counts" in read(ROOT, "docs", "MWSUITE-README.md")
    assert "jiubCliffRacers" in read(ROOT, "docs", "MORE_INFO.md")


def test_files_are_utf8_lf_without_bom():
    for rel in ("patches/jiubCliffRacers.lua",):
        with open(os.path.join(MOD, rel), "rb") as f:
            data = f.read()
        assert not data.startswith(b"\xef\xbb\xbf") and b"\r\n" not in data
        data.decode("ascii")
