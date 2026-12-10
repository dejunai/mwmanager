"""mwscriptfix's Conditionals tab: the report --scriptfix (and --fix) writes to mwconditionals_data.json.
The third tab in Script Fixes (after Sound Fix and Recursion Loop: Add/Remove Item), with Fixed, Reported
and Left as is sections, 100 scripts to a page (headers do not count), each row
'ScriptId (Plugin.esp)  -  line N: why' (or 'lines 12, 40'), listed by entry and not grouped by plugin.
The file is read only when the tab is opened. If it is missing, the tab says to run conflict-tools --fix.
An older file with no reported list is treated as an empty Reported section.
Every string is ASCII: no no-break spaces. test_mwsuite_ui_strings_are_ascii covers the whole suite."""
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
SUITE = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite")
MAIN = os.path.join(SUITE, "mwscriptfix", "main.lua")
need_lua = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")

# why texts as --scriptfix writes them (mwdialog_scriptfix.COND_WHY)
WHY_OPENS = "an elseif opens the conditional (no if before it): made if"
WHY_REPORTED = ("an elseif follows an endif that closed an earlier conditional: the endif breaks it, "
                "reported only")

# Steam load-order sample (1 fixed, 17 reported, 0 left) in the schema --scriptfix writes
LIVE = r'''{
  version = 1, generated = "2026-12-06 13:30:03", plugin = "mwdialog_check - MWScriptFix.esp",
  counts = { fixed = 1, reported = 17, left = 0 }, code = "deadbeefcafe",
  fixed = { { script = "ArranVoScript", plugin = "MCA_voiceovers.ESP", status = "fixed", reason = "opens",
    why = "WHY_OPENS", lines = { 32 } } },
  left = {},
  reported = {
    { script = "_DA_doorjourn_01", plugin = "DA_Sobitur_Quest_Part_1 Clean.esp", status = "reported",
      reason = "after_endif", why = "WHY_REPORTED", lines = { 15 } },
    { script = "_df_EborDwrecolourhelm", plugin = "DA_Sobitur_Facility_Clean.ESP", status = "reported",
      reason = "after_endif", why = "WHY_REPORTED", lines = { 31 } },
    { script = "aa_partnerStealth", plugin = "Friends & Frens - base.esm", status = "reported",
      reason = "after_endif", why = "WHY_REPORTED", lines = { 437 } },
    { script = "ABM_TargetCellTemple1", plugin = "Privileges&Services 1.1.esp", status = "reported",
      reason = "after_endif", why = "WHY_REPORTED",
      lines = { 189, 191, 193, 195, 197, 199, 201, 203, 205, 207 } },
    { script = "ABM_TargetMessTemple1", plugin = "Privileges&Services 1.1.esp", status = "reported",
      reason = "after_endif", why = "WHY_REPORTED",
      lines = { 167, 169, 171, 173, 175, 177, 179, 181, 183, 185 } },
    { script = "BKU_CompleteVolsTR", plugin = "UL_3.5_TR_26.08_Add-on.esp", status = "reported",
      reason = "after_endif", why = "WHY_REPORTED", lines = { 36 } },
    { script = "cattleScript", plugin = "Join All Vampire Clans.esp", status = "reported",
      reason = "after_endif", why = "WHY_REPORTED", lines = { 74 } },
    { script = "ek_rm_ent_comedian_sc", plugin = "OAAB Odai Plateau.esp", status = "reported",
      reason = "after_endif", why = "WHY_REPORTED", lines = { 97, 101, 105, 109, 113, 117 } },
    { script = "HentusTravel", plugin = "Morrowind.esm", status = "reported",
      reason = "after_endif", why = "WHY_REPORTED", lines = { 47, 53 } },
    { script = "KS_Jul_BMHuntscript", plugin = "KS_Julan_Ashlander Companion_3.0_beta.esp", status = "reported",
      reason = "after_endif", why = "WHY_REPORTED", lines = { 73, 79, 93 } },
    { script = "LLCS_bard_lute", plugin = "Tel_Aruhn_Chronicles.ESP", status = "reported",
      reason = "after_endif", why = "WHY_REPORTED", lines = { 93 } },
    { script = "MwG_PiP_07Trader", plugin = "Pilgrims in Peril.esp", status = "reported",
      reason = "after_endif", why = "WHY_REPORTED", lines = { 59 } },
    { script = "Thaum_II_VonoraDeathCheck", plugin = "The Imperial Indoril.esp", status = "reported",
      reason = "after_endif", why = "WHY_REPORTED", lines = { 27, 35, 44, 52, 60, 69 } },
    { script = "VD_SoldBard_script", plugin = "Bards of Bardenfell.esp", status = "reported",
      reason = "after_endif", why = "WHY_REPORTED", lines = { 110, 114, 118, 121 } },
    { script = "VD_TappiusBard_script", plugin = "Bards of Bardenfell.esp", status = "reported",
      reason = "after_endif", why = "WHY_REPORTED", lines = { 110, 114, 117 } },
    { script = "werewolf_connor", plugin = "Bloodmoon.esm", status = "reported",
      reason = "after_endif", why = "WHY_REPORTED", lines = { 52 } },
    { script = "Werewolfwilderness", plugin = "Bloodmoon.esm", status = "reported",
      reason = "after_endif", why = "WHY_REPORTED", lines = { 53 } },
  }
}'''.replace("WHY_OPENS", WHY_OPENS).replace("WHY_REPORTED", WHY_REPORTED)

PRELUDE = r"""
package.path = "SUITE/?.lua;" .. package.path
function newInfo(o)
  return { text = o.text, postCreate = o.postCreate, elements = { info = { text = o.text } } }
end
function newCategory(d)
  d = d or {}
  local cat = { label = d.label, postCreate = d.postCreate, components = {}, infos = {},
    elements = { label = {}, subcomponentsContainer = { children = {} } } }
  function cat:createInfo(o) local c = newInfo(o); self.infos[#self.infos + 1] = c; return c end
  function cat:createCategory(o) local c = newCategory(o); self.components[#self.components + 1] = c; return c end
  function cat:create()
    if self.postCreate then self:postCreate() end
    for _, c in ipairs(self.infos) do if c.postCreate then c:postCreate() end end
  end
  return cat
end
function newPage(o, pages)
  local p = { label = o.label, infos = {}, cats = {}, buttons = {} }
  function p:createInfo(x) local c = newInfo(x); self.infos[#self.infos + 1] = c; return c end
  function p:createCategory(x) local c = newCategory(x); self.cats[#self.cats + 1] = c; return c end
  function p:createButton(x)
    assert(x.description and x.description ~= "", "every button explains itself")
    local b = { buttonText = x.buttonText, callback = x.callback }
    function b:enable() self.disabled = false end
    function b:disable() self.disabled = true end
    self.buttons[x.buttonText] = b
    return b
  end
  if pages then pages[#pages + 1] = p end
  return p
end
function newTemplate(pages)
  local t = { pages = pages, saveOnClose = function() end, register = function() end }
  function t:createPage(o) return newPage(o, pages) end
  function t:createSideBarPage(o) return newPage(o, pages) end
  return t
end
function render(cat)
  local out = {}
  for _, i in ipairs(cat.infos) do
    if i.postCreate then i:postCreate() end
    local border = i.elements.info.borderLeft or 0
    for line in (i.text .. "\n"):gmatch("(.-)\n") do
      out[#out + 1] = (line == "") and "" or (border .. "|" .. line)
    end
  end
  if out[#out] == "" then table.remove(out) end
  return out
end
function joined(cat) return table.concat(render(cat), "\n") end
"""

GAME = r"""
local handlers, pages, registered = {}, {}, false
event = { register = function(n, f) handlers[n] = f end }
lfs = { attributes = function(path)
  assert(path == "Data Files\\MWSE\\config\\mwconditionals_data.json", path)
  if DATA == nil then return nil end
  return { modification = STAMP or 1, size = 10 }
end }
local reads = 0
mwse = { log = function() end,
  loadConfig = function(name, d)
    if name == "mwconditionals_data" then reads = reads + 1; return DATA end
    return d
  end,
  mcm = { createTemplate = function(o)
    local t = newTemplate(pages)
    t.name = o and o.name
    local _register = t.register
    function t:register() registered = self.name or true; _register(self) end
    return t
  end } }
tes3 = { event = setmetatable({}, { __index = function(_, k) return k end }), palette = { headerColor = "hc" },
  findGlobal = function() return nil end }
tes3ui = { getPalette = function(p) return p end }
assert(loadfile("MAIN"))()
local readsAtLoad = reads
handlers.modConfigReady()
assert(registered == "MW Suite: Script Fix", tostring(registered))
assert(reads == readsAtLoad, "building the menu does not read the file")
local p
for _, q in ipairs(pages) do if q.label == "Conditionals" then p = q end end
assert(p, "no Conditionals tab")
assert(p.label == "Conditionals", p.label)
assert(#pages >= 3 and pages[3] == p, "Conditionals is the third tab")
"""


def run_lua(body, tmp_path):
    f = tmp_path / "t.lua"
    suite = SUITE.replace("\\", "/")
    main = MAIN.replace("\\", "/")
    text = (PRELUDE + body).replace("SUITE", suite).replace("MAIN", main)
    f.write_text(text, encoding="utf-8")
    r = subprocess.run([LUAJIT, str(f)], capture_output=True, text=True)
    assert r.returncode == 0 and r.stdout.strip().endswith("ok"), r.stderr + r.stdout
    return r.stdout


@need_lua
def test_format_row_lines_and_sections(tmp_path):
    run_lua(r"""
event = { register = function() end }
tes3 = { event = { modConfigReady = "modConfigReady" } }
mwse = {}
local M = assert(loadfile("MAIN"))()
assert(M.formatConditionalLines({ 32 }) == "line 32")
assert(M.formatConditionalLines({ 12, 40 }) == "lines 12, 40")
assert(M.formatConditionalLines({ 189, 191, 193, 195, 197, 199, 201, 203, 205, 207 })
  == "lines 189, 191, 193, 195, 197, 199, 201, 203, 205, 207")
assert(M.formatConditionalLines({}) == "line ?")
local row = M.formatConditionalRow({ script = "ArranVoScript", plugin = "MCA_voiceovers.ESP", lines = { 32 },
  why = "an elseif opens the conditional (no if before it): made if" })
assert(row == "ArranVoScript (MCA_voiceovers.ESP)  -  line 32: an elseif opens the conditional (no if before it): made if", row)
assert(row:find("  -  ", 1, true) and not row:find("[\128-\255]"), "two ASCII spaces around the dash")
local multi = M.formatConditionalRow({ script = "HentusTravel", plugin = "Morrowind.esm", lines = { 47, 53 }, why = "left as is" })
assert(multi == "HentusTravel (Morrowind.esm)  -  lines 47, 53: left as is", multi)
-- same plugin twice stays in file order; sections are Fixed, Reported, Left as is, not grouped by plugin
local data = { fixed = { { script = "Zebra", plugin = "Bards of Bardenfell.esp", lines = { 1 }, why = "made if" } },
  reported = {
    { script = "VD_SoldBard_script", plugin = "Bards of Bardenfell.esp", lines = { 110 }, why = "reported only" },
    { script = "Alpha", plugin = "Other.esp", lines = { 2 }, why = "reported only" },
    { script = "VD_TappiusBard_script", plugin = "Bards of Bardenfell.esp", lines = { 117 }, why = "reported only" },
  },
  left = { { script = "OddScript", plugin = "Other.esp", lines = { 10 }, why = "did not recompile" } } }
local e = M.collectConditionalEntries(data)
assert(#e == 5 and e[1].group == "Fixed" and e[2].group == "Reported" and e[5].group == "Left as is")
assert(e[1].line:find("Zebra %(Bards of Bardenfell%.esp%)", 1))
assert(e[2].line:find("VD_SoldBard_script", 1, true) and e[3].line:find("Alpha %(Other%.esp%)", 1)
  and e[4].line:find("VD_TappiusBard_script", 1, true), "not grouped by plugin")
assert(e[5].line:find("OddScript %(Other%.esp%)", 1))
-- an older file with no reported key: empty Reported, left stays under Left as is
local old = M.collectConditionalEntries({ fixed = { { script = "A", plugin = "A.esp", lines = { 1 }, why = "x" } },
  left = { { script = "B", plugin = "B.esp", lines = { 2 }, why = "y" } } })
assert(#old == 2 and old[1].group == "Fixed" and old[2].group == "Left as is")
print("ok")
""", tmp_path)


@need_lua
def test_live_report_sections_and_lazy_read(tmp_path):
    run_lua("DATA = " + LIVE + "\nSTAMP = 1\n" + GAME + r"""
assert(readsAtLoad == 0)
p.cats[1]:postCreate()
assert(reads == 1, "opening the page reads the file once")
assert(p.infos[1].elements.info.text:find("1 script%(s%) fixed, 17 reported, 0 left as is, listed 2026%-12%-06 13:30:03", 1),
  p.infos[1].elements.info.text)
assert(p.infos[2].elements.info.text == "Page 1 of 1")
assert(p.buttons.Previous.disabled and p.buttons.Next.disabled)
local g = p.cats[1].components
assert(#g == 2 and g[1].label == "Fixed (1)" and g[2].label == "Reported (17)", g[1].label .. " / " .. (g[2] and g[2].label or "?"))
g[1]:postCreate(); g[2]:postCreate()
assert(g[1].elements.label.font == 1 and g[1].elements.label.color == "hc")
local fixed = joined(g[1])
assert(fixed == "16|- ArranVoScript (MCA_voiceovers.ESP)  -  line 32: an elseif opens the conditional (no if before it): made if",
  fixed)
local reported = joined(g[2])
assert(reported:find("16|- _DA_doorjourn_01 (DA_Sobitur_Quest_Part_1 Clean.esp)  -  line 15:", 1, true), reported)
assert(reported:find("16|- ABM_TargetCellTemple1 (Privileges&Services 1.1.esp)  -  lines 189, 191, 193, 195, 197, 199, 201, 203, 205, 207:", 1, true), reported)
assert(reported:find("16|- HentusTravel (Morrowind.esm)  -  lines 47, 53:", 1, true), reported)
assert(reported:find("reported only", 1, true), "new why text")
assert(reported:find("16|- VD_SoldBard_script (Bards of Bardenfell.esp)", 1, true)
  and reported:find("16|- VD_TappiusBard_script (Bards of Bardenfell.esp)", 1, true), "same plugin stays in entry order")
assert(not reported:find("Bards of Bardenfell.esp (", 1, true), "no plugin section header")
assert(not reported:find("[\128-\255]") and not fixed:find("[\128-\255]"), "ASCII only")
p.cats[1]:postCreate()
assert(reads == 1, "opened again: the kept parse")
STAMP = 2
p.cats[1]:postCreate()
assert(reads == 2, "the file changed: read again")
print("ok")
""", tmp_path)


@need_lua
def test_missing_file_says_to_run_fix(tmp_path):
    run_lua("DATA = nil\nSTAMP = 1\n" + GAME + r"""
p.cats[1]:postCreate()
local text = p.infos[1].elements.info.text
assert(text:find("conflict%-tools %-%-fix", 1), text)
assert(text:find("mwconditionals_data%.json", 1), text)
assert(p.infos[2].elements.info.text == "" and #p.cats[1].components == 0)
assert(p.buttons.Previous.disabled and p.buttons.Next.disabled)
print("ok")
""", tmp_path)


@need_lua
def test_empty_file_and_paging_across_sections(tmp_path):
    run_lua(r"""
local fixed, reported, left = {}, {}, {}
for i = 1, 101 do
  fixed[i] = { script = string.format("Fix%03d", i), plugin = "A.esp", lines = { i }, why = "made if" }
end
reported = {
  { script = "RepOne", plugin = "A.esp", lines = { 9 }, why = "reported only" },
  { script = "RepTwo", plugin = "B.esp", lines = { 12, 40 }, why = "reported only" },
}
left[1] = { script = "LeftOne", plugin = "C.esp", lines = { 8 }, why = "did not recompile" }
DATA = { version = 1, generated = "now", counts = { fixed = 101, reported = 2, left = 1 },
  fixed = fixed, reported = reported, left = left }
STAMP = 1
""" + GAME + r"""
p.cats[1]:postCreate()
assert(p.infos[1].elements.info.text:find("101 script%(s%) fixed, 2 reported, 1 left as is, listed now", 1),
  p.infos[1].elements.info.text)
assert(p.infos[2].elements.info.text == "Page 1 of 2")
assert(p.buttons.Previous.disabled and not p.buttons.Next.disabled)
local g = p.cats[1].components
assert(#g == 1 and g[1].label == "Fixed (101)", g[1].label)
assert(#(render(g[1])) == 100, "100 rows, headers do not count")
p.buttons.Next.callback()
assert(p.infos[2].elements.info.text == "Page 2 of 2")
assert(not p.buttons.Previous.disabled and p.buttons.Next.disabled)
g = p.cats[1].components
assert(#g == 3 and g[1].label == "Fixed (cont.)" and g[2].label == "Reported (2)"
  and g[3].label == "Left as is (1)", tostring(g[1].label) .. " / " .. tostring(g[2] and g[2].label))
assert(joined(g[1]) == "16|- Fix101 (A.esp)  -  line 101: made if", joined(g[1]))
assert(joined(g[2]) == "16|- RepOne (A.esp)  -  line 9: reported only\n16|- RepTwo (B.esp)  -  lines 12, 40: reported only",
  joined(g[2]))
assert(joined(g[3]) == "16|- LeftOne (C.esp)  -  line 8: did not recompile", joined(g[3]))
DATA = { version = 1, generated = "now", counts = { fixed = 0, reported = 0, left = 0 },
  fixed = {}, reported = {}, left = {} }
STAMP = 2
p.cats[1]:postCreate()
assert(p.infos[1].elements.info.text == "mwconditionals_data.json lists no scripts: nothing was fixed, reported or left as is.",
  p.infos[1].elements.info.text)
assert(p.infos[2].elements.info.text == "" and #p.cats[1].components == 0)
print("ok")
""", tmp_path)


@need_lua
def test_three_sections_and_older_file_without_reported(tmp_path):
    run_lua(r"""
DATA = { version = 1, generated = "now",
  counts = { fixed = 1, reported = 2, left = 1 },
  fixed = { { script = "ArranVoScript", plugin = "MCA_voiceovers.ESP", status = "fixed", reason = "opens",
    why = "made if", lines = { 32 } } },
  reported = {
    { script = "HentusTravel", plugin = "Morrowind.esm", status = "reported", reason = "after_endif",
      why = "reported only", lines = { 47, 53 } },
    { script = "werewolf_connor", plugin = "Bloodmoon.esm", status = "reported", reason = "after_endif",
      why = "reported only", lines = { 52 } },
  },
  left = { { script = "OddScript", plugin = "Other.esp", status = "left", reason = "gate",
    why = "did not recompile", lines = { 10 } } } }
STAMP = 1
""" + GAME + r"""
p.cats[1]:postCreate()
assert(p.infos[1].elements.info.text:find("1 script%(s%) fixed, 2 reported, 1 left as is, listed now", 1),
  p.infos[1].elements.info.text)
local g = p.cats[1].components
assert(#g == 3 and g[1].label == "Fixed (1)" and g[2].label == "Reported (2)"
  and g[3].label == "Left as is (1)", tostring(g[2] and g[2].label) .. " / " .. tostring(g[3] and g[3].label))
assert(joined(g[2]) == "16|- HentusTravel (Morrowind.esm)  -  lines 47, 53: reported only\n"
  .. "16|- werewolf_connor (Bloodmoon.esm)  -  line 52: reported only", joined(g[2]))
assert(joined(g[3]) == "16|- OddScript (Other.esp)  -  line 10: did not recompile", joined(g[3]))
DATA = { version = 1, generated = "old", counts = { fixed = 1, left = 2 },
  fixed = { { script = "ArranVoScript", plugin = "MCA_voiceovers.ESP", lines = { 32 }, why = "made if" } },
  left = {
    { script = "HentusTravel", plugin = "Morrowind.esm", lines = { 47, 53 }, why = "left as is" },
    { script = "OddScript", plugin = "Other.esp", lines = { 10 }, why = "did not recompile" },
  } }
STAMP = 2
p.cats[1]:postCreate()
assert(p.infos[1].elements.info.text:find("1 script%(s%) fixed, 0 reported, 2 left as is, listed old", 1),
  p.infos[1].elements.info.text)
g = p.cats[1].components
assert(#g == 2 and g[1].label == "Fixed (1)" and g[2].label == "Left as is (2)", g[2].label)
assert(joined(g[2]):find("HentusTravel (Morrowind.esm)  -  lines 47, 53: left as is", 1, true), joined(g[2]))
print("ok")
""", tmp_path)


def test_page_is_registered_with_suitelistpages():
    with open(MAIN, encoding="utf-8") as f:
        src = f.read()
    assert 'pcall(require, "suitelistpages")' in src
    assert 'configName = "mwconditionals_data"' in src
    assert 'label = "Conditionals"' in src
    assert 'name = "MW Suite: Script Fix"' in src
    assert src.index("createListPage") < src.rindex("template:register()")
    assert "entries = collectConditionalEntries" in src
    assert 'add("Reported", data.reported)' in src
    assert src.index('label = "Sound Fix"') < src.index('label = "Conditionals"')
    assert "addConditionalsPage(template)" in src
    raw = open(MAIN, "rb").read()
    assert not raw.startswith(b"\xef\xbb\xbf") and b"\r\n" not in raw
    raw.decode("utf-8")
    assert "\u00a0" not in src and "\\194\\160" not in src
