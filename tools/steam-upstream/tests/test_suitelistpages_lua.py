"""mwsuite's suitelistpages: the read-only Mod Config pages that list the --cell-conflicts data files.
mwfloatfix, mwcollide and mwstranded group by plugin (header), cell (bulleted, indented) and object (indented
further, no bullet); mwperformers groups by cell (header) with each performer bulleted under it and its plugin
after it, under a note that one bard per place is picked at random each playthrough. 100 objects to a page with
Previous/Next and Page X of Y, as mwscriptfix's page does. The file is read only when the page is opened, and
the parse is kept until the file changes.
Every string is ASCII: the indents are label borders (borderLeft), never no-break spaces, whose UTF-8 lead byte
the game's fonts draw as a letter. test_mwsuite_ui_strings_are_ascii checks the whole suite."""
import os
import subprocess

import pytest

import mwdialog_lua

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
SUITE = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite")
HELPER = os.path.join(SUITE, "suitelistpages.lua")
need_lua = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")

# stubs for the MCM: pages, categories and infos that keep what is created, and render() to read a header's
# body back as "border|text" lines (the border is the label's borderLeft, set by the info's postCreate)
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
  for _, k in ipairs({ "createOnOffButton", "createSlider", "createKeyBinder", "createExclusionsPage", "createYesNoButton" }) do
    p[k] = function() end
  end
  if pages then pages[#pages + 1] = p end
  return p
end
function newTemplate(pages)
  local t = { pages = pages, saveOnClose = function() end, register = function() end }
  function t:createPage(o) return newPage(o, pages) end
  function t:createSideBarPage(o) return newPage(o, pages) end
  function t:createExclusionsPage() end
  return t
end
-- a header category's body: { "16|- Cell (2)", "40|object", ... } ("" for a blank line)
function render(cat)
  local out = {}
  for _, i in ipairs(cat.infos) do
    if i.postCreate then i:postCreate() end
    local border = i.elements.info.borderLeft or 0
    for line in (i.text .. "\n"):gmatch("(.-)\n") do
      out[#out + 1] = (line == "") and "" or (border .. "|" .. line)
    end
  end
  -- a trailing "\n" on the last info is the blank line before the next header
  if out[#out] == "" then table.remove(out) end
  return out
end
function joined(cat) return table.concat(render(cat), "\n") end
"""


def run_lua(body, tmp_path):
    f = tmp_path / "t.lua"
    suite = SUITE.replace("\\", "/")
    f.write_text((PRELUDE + body).replace("SUITE", suite), encoding="utf-8")
    r = subprocess.run([LUAJIT, str(f)], capture_output=True, text=True)
    assert r.returncode == 0 and r.stdout.strip().endswith("ok"), r.stderr + r.stdout


@need_lua
def test_paginate_boundaries(tmp_path):
    run_lua(r"""
local m = require("suitelistpages")
assert(m.PAGE_SIZE == 100)
local function check(total, page, want)
  local n = m.paginate(total, page)
  for k, v in pairs(want) do
    assert(n[k] == v, string.format("%s: total=%s page=%s got %s want %s", k, total, page, tostring(n[k]), tostring(v)))
  end
end
check(0, 1, { page = 1, pages = 1, first = 0, last = 0, hasPrev = false, hasNext = false, label = "Page 1 of 1" })
check(100, 1, { pages = 1, first = 1, last = 100, hasNext = false })
check(101, 1, { pages = 2, first = 1, last = 100, hasNext = true, label = "Page 1 of 2" })
check(101, 2, { page = 2, first = 101, last = 101, hasPrev = true, hasNext = false, label = "Page 2 of 2" })
check(101, 0, { page = 1 })
check(101, 99, { page = 2 })
print("ok")
""", tmp_path)


@need_lua
def test_groups_plugin_header_bulleted_cell_and_indented_objects(tmp_path):
    run_lua(r"""
local m = require("suitelistpages")
assert(m.BULLET == "- " and m.SUB_BORDER == 16 and m.ITEM_BORDER == 40 and m.ITEM_BORDER > m.SUB_BORDER)
local cells = {
  ["balmora, guild"] = { { id = "b_book", from = "B.esp" }, { id = "a_cup", from = "B.esp" } },
  ["#-2,-9"] = { { id = "crate", from = "A.esp" }, { id = "lamp", from = "B.esp" } },
  bad = { "not a table", { pos = { 1, 2, 3 } } },
}
local entries, nMods, nCells = m.collect(cells, function(e) return e.id end,
  function(k) return k == "#-2,-9" and "Seyda Neen (-2, -9)" or "Balmora, Guild" end)
assert(#entries == 4 and nMods == 2 and nCells == 2, #entries .. " " .. nMods .. " " .. nCells)
local g = m.pageGroups(entries, m.paginate(#entries, 1))
assert(#g == 2 and g[1].title == "A.esp (1)" and g[2].title == "B.esp (3)")
local b = g[2].blocks
assert(b[1].kind == "sub" and b[1].text == "- Balmora, Guild (2)", b[1].text)
assert(b[2].kind == "items" and b[2].lines[1] == "a_cup" and b[2].lines[2] == "b_book", "objects: no bullet")
assert(b[3].kind == "sub" and b[3].text == "- Seyda Neen (-2, -9) (1)" and b[4].lines[1] == "lamp")
local text = m.formatPageText(entries, m.paginate(#entries, 1))
local want = table.concat({
  "A.esp (1)",
  "  - Seyda Neen (-2, -9) (1)",
  "      crate",
  "",
  "B.esp (3)",
  "  - Balmora, Guild (2)",
  "      a_cup",
  "      b_book",
  "  - Seyda Neen (-2, -9) (1)",
  "      lamp",
}, "\n")
assert(text == want, "got:\n" .. text)
assert(not text:find("[\128-\255]"), "ASCII only")
-- a describe or cell name that fails falls back to the id / key
local e2 = m.collect({ k = { { id = "x", from = "P.esp" } } }, function() error("boom") end, function() error("boom") end)
assert(e2[1].line == "x" and e2[1].sub == "k")
assert(m.position({ pos = { 1.6, -2.4, 3 } }) == "  [2, -2, 3]")
assert(m.position({}) == "")
local e3 = m.collect({ k = { { id = "x" } } })
assert(e3[1].group == "(unknown plugin)")
print("ok")
""", tmp_path)


@need_lua
def test_by_cell_groups_cell_header_with_bulleted_objects(tmp_path):
    run_lua(r"""
local m = require("suitelistpages")
local cells = { inn = { { id = "b2", from = "Z.esp" }, { id = "b1", from = "A.esp" } }, hut = { { id = "d", from = "A.esp" } } }
local entries, nMods, nCells = m.collect(cells, function(e) return e.id .. " - " .. e.from end,
  function(k) return k == "inn" and "Balmora, Eight Plates" or "Hut" end, true)
assert(#entries == 3 and nMods == 2 and nCells == 2)
local g = m.pageGroups(entries, m.paginate(#entries, 1))
assert(#g == 2 and g[1].title == "Balmora, Eight Plates (2)" and g[2].title == "Hut (1)", g[1].title)
assert(#g[1].blocks == 1 and g[1].blocks[1].kind == "bullets")
assert(g[1].blocks[1].lines[1] == "- b1 - A.esp" and g[1].blocks[1].lines[2] == "- b2 - Z.esp", g[1].blocks[1].lines[1])
-- paging and (cont.)
local list = {}
for i = 1, 150 do list[i] = { id = string.format("p%03d", i), from = "X.esp" } end
local big = m.collect({ hall = list }, function(e) return e.id end, function() return "Hall" end, true)
local p1 = m.pageGroups(big, m.paginate(#big, 1))
assert(#p1 == 1 and p1[1].title == "Hall (150)" and #p1[1].blocks[1].lines == 100)
local p2 = m.pageGroups(big, m.paginate(#big, 2))
assert(p2[1].title == "Hall (cont.)" and p2[1].continued and p2[1].blocks[1].lines[1] == "- p101")
print("ok")
""", tmp_path)


@need_lua
def test_continued_plugin_and_cell_across_pages(tmp_path):
    run_lua(r"""
local m = require("suitelistpages")
local list = {}
for i = 1, 150 do list[i] = { id = string.format("obj%03d", i), from = "Big.esp" } end
local entries = m.collect({ hall = list, ["#1,1"] = { { id = "z", from = "Zed.esp" } } }, function(e) return e.id end,
  function(k) return k == "hall" and "Hall" or "Out (1, 1)" end)
local g1 = m.pageGroups(entries, m.paginate(#entries, 1))
assert(#g1 == 1 and g1[1].title == "Big.esp (150)" and not g1[1].continued)
assert(g1[1].blocks[1].text == "- Hall (150)" and #g1[1].blocks[2].lines == 100, "100 objects, headers don't count")
local g2 = m.pageGroups(entries, m.paginate(#entries, 2))
assert(#g2 == 2 and g2[1].title == "Big.esp (cont.)" and g2[1].continued, g2[1].title)
assert(g2[1].blocks[1].text == "- Hall (cont.)", g2[1].blocks[1].text)
assert(g2[1].blocks[2].lines[1] == "obj101")
assert(g2[2].title == "Zed.esp (1)" and g2[2].blocks[1].text == "- Out (1, 1) (1)")
print("ok")
""", tmp_path)


MCM = r"""
local reads = 0
STAMP = 1
lfs = { attributes = function(path)
  assert(path == "Data Files\\MWSE\\config\\thing_data.json", path)
  if DATA == nil then return nil end
  return { modification = STAMP, size = 10 }
end }
mwse = { log = function() end, loadConfig = function(name) assert(name == "thing_data"); reads = reads + 1; return DATA end }
tes3 = { palette = { headerColor = "hc" },
  getCell = function(o) if o.id then return { id = "Real " .. o.id } end return { name = "", region = { name = "Bitter Coast Region" } } end,
  getObject = function(id) if id == "named" then return { name = "A Name" } end end }
tes3ui = { getPalette = function(p) return p end }
local pages = {}
local m = require("suitelistpages")
local _, state = m.createListPage(newTemplate(pages), { label = "Things", configName = "thing_data", noun = "things",
  summary = function(data, total, nMods, nCells) return string.format("%d in %d cells from %d", total, nCells, nMods) end,
  missing = "MISSING", empty = "EMPTY" })
local page = pages[1]
local buttons = page.buttons
local function open() page.cats[1]:postCreate() end
local function summary() return page.infos[1].elements.info.text end
local function label() return page.infos[2].elements.info.text end
local function groups() return page.cats[1].components end
"""


@need_lua
def test_page_reads_lazily_caches_and_pages(tmp_path):
    run_lua(r"""
local list = {}
for i = 1, 101 do list[i] = { id = string.format("o%03d", i), pos = { i, 0, 0 }, from = "P.esp" } end
list[#list + 1] = { id = "named", pos = { 0, 0, 0 }, from = "A.esp" }
DATA = { generated = "now", cells = { ["inside"] = list, ["#3,-4"] = { { id = "rock", pos = { 1, 1, 1 }, from = "A.esp" } } } }
""" + MCM + r"""
assert(page.label == "Things")
assert(reads == 0, "nothing is read until the page is opened")
open()
assert(reads == 1)
assert(summary() == "103 in 2 cells from 2", summary())
assert(label() == "Page 1 of 2")
assert(buttons.Previous.disabled and not buttons.Next.disabled)
local g = groups()
assert(#g == 2 and g[1].label == "A.esp (2)" and g[2].label == "P.esp (101)", g[1].label)
g[1]:postCreate()
assert(g[1].elements.label.font == m.HEADER_FONT and g[1].elements.label.color == "hc", "header colour, font 1")
local want = table.concat({
  "16|- Bitter Coast Region (3, -4) (1)",
  "40|rock  [1, 1, 1]",
  "16|- Real inside (1)",
  "40|A Name (named)  [0, 0, 0]",
}, "\n")
assert(joined(g[1]) == want, joined(g[1]))
assert(g[1].infos[#g[1].infos].text:sub(-1) == "\n", "blank line before the next plugin")
assert(g[2].infos[#g[2].infos].text:sub(-1) ~= "\n", "none after the last")
buttons.Next.callback()
assert(label() == "Page 2 of 2" and not buttons.Previous.disabled and buttons.Next.disabled)
g = groups()
assert(#g == 1 and g[1].label == "P.esp (cont.)")
local r = render(g[1])
assert(#r == 4 and r[1] == "16|- Real inside (cont.)" and r[2] == "40|o099  [99, 0, 0]" and r[4] == "40|o101  [101, 0, 0]",
  table.concat(r, "\n"))
buttons.Next.callback()
assert(label() == "Page 2 of 2", "next on the last page does nothing")
open()
assert(reads == 1 and label() == "Page 2 of 2", "opened again: the kept parse and page")
STAMP = 2
open()
assert(reads == 2 and label() == "Page 1 of 2", "the file changed: read again, back to page one")
print("ok")
""", tmp_path)


@need_lua
@pytest.mark.parametrize("data, want", [("nil", "MISSING"), ("{ cells = {} }", "EMPTY"), ("{ nocells = 1 }", "MISSING")])
def test_page_without_a_list(tmp_path, data, want):
    run_lua(f"DATA = {data}\n" + MCM + r"""
open()
assert(summary() == "WANT", summary())
assert(label() == "" and #groups() == 0)
assert(buttons.Previous.disabled and buttons.Next.disabled)
print("ok")
""".replace("WANT", want), tmp_path)


# a suite mod's main.lua with its Mod Config menu built; DATA_NAME / DATA set by the test
GAME = r"""
local handlers, pages = {}, {}
event = { register = function(n, f) handlers[n] = f end }
lfs = { attributes = function() return { modification = 1, size = 1 } end, mkdir = function() end }
local reads = 0
mwse = { log = function() end,
  loadConfig = function(name, d) if name == DATA_NAME then reads = reads + 1; return DATA end return d end,
  saveConfig = function() end,
  mcm = { createTemplate = function() return newTemplate(pages) end, createTableVariable = function() return {} end } }
local any = {}
setmetatable(any, { __index = function() return any end, __call = function() return any end })
tes3 = { event = setmetatable({}, { __index = function(_, k) return k end }), palette = { headerColor = "hc" },
  getCell = function(o) if o.id then return { id = o.id:gsub("^%l", string.upper) } end end,
  getObject = function(id) if id == "hlora_id" then return { name = "Hlora" } end end }
setmetatable(tes3, { __index = function() return any end })
tes3ui = { getPalette = function(p) return p end }
setmetatable(_G, { __index = function() return any end })
assert(loadfile("MAIN"))()
local readsAtLoad = reads
handlers.modConfigReady()
assert(reads == readsAtLoad, "building the menu doesn't read the list")
local p = pages[#pages]
for _, q in ipairs(pages) do if q.label == rawget(_G, "PAGE_LABEL") then p = q end end
p.cats[1]:postCreate()
assert(reads == readsAtLoad + 1, "opening the page reads it once")
local g = p.cats[1].components
"""


def game(leaf, data_name, data, checks, page=None):
    main = os.path.join(SUITE, leaf, "main.lua").replace("\\", "/")
    pick = f'PAGE_LABEL = "{page}"\n' if page else ""
    return pick + f'DATA_NAME = "{data_name}"\nDATA = {data}\n' + GAME.replace("MAIN", main) + checks


@need_lua
def test_collide_page_describes_the_kept_copy(tmp_path):
    run_lua(game("mwcollide", "mwcollide_data", r"""{ generated = "g", cells = { hall = {
  { id = "crate", pos = { 1, 2, 3 }, from = "Early.esp", kept = "Late.esp", keptObject = "Crate" },
  { id = "ivy", pos = { 1, 2, 3 }, from = "Early.esp", kept = "Late.esp", keptObject = "lantern" },
  { id = "helm", pos = { 7, 8, 9 }, from = "Early.esp", kept = "Late.esp", keptObject = "helm" } } },
  spread = { hall = { { id = "helm", pos = { 7, 8, 9 }, from = "Early.esp", near = "anvil", nearPos = { 0, 0, 0 },
    nearFrom = "Smith.esp" } } } }""", r"""
assert(p.label == "Doubled Objects List")
assert(p.infos[1].text:find("2 doubled object%(s%) in 1 cell%(s%), from 1 plugin%(s%)"), p.infos[1].text)
assert(g[1].label == "Early.esp (2)")
local want = table.concat({
  "16|- Hall (2)",
  "40|crate  -  doubled with Late.esp  [1, 2, 3]",
  "40|ivy  -  doubled with Late.esp's lantern  [1, 2, 3]",
}, "\n")
assert(joined(g[1]) == want, joined(g[1]))
print("ok")
""", "Doubled Objects List"), tmp_path)


@need_lua
def test_collide_clipping_page_lists_the_nudged_items_apart(tmp_path):
    run_lua(game("mwcollide", "mwcollide_data", r"""{ generated = "g", cells = { hall = {
  { id = "crate", pos = { 1, 2, 3 }, from = "Early.esp", kept = "Late.esp", keptObject = "Crate" } } },
  spread = { hall = { { id = "helm", pos = { 7, 8, 9 }, from = "Early.esp", near = "anvil", nearPos = { 0, 0, 0 },
    nearFrom = "Smith.esp" } } } }""", r"""
assert(p.label == "Clipping Items List")
assert(p.infos[1].text:find("1 item%(s%) in 1 cell%(s%), from 1 plugin%(s%)"), p.infos[1].text)
assert(p.infos[2].text == "Page 1 of 1", "paged like the doubled list")
assert(joined(g[1]) == "16|- Hall (1)\n40|helm  -  near Smith.esp's anvil  [7, 8, 9]", joined(g[1]))
print("ok")
""", "Clipping Items List"), tmp_path)


@need_lua
def test_performers_page_by_cell_lists_only_shared_places(tmp_path):
    with open(os.path.join(SUITE, "mwperformers", "main.lua"), encoding="utf-8") as f:
        src = f.read()
    assert "picked at random" in src and "playthrough" in src and "byCell = true" in src
    run_lua(game("mwperformers", "mwperformers_data", r"""{ generated = "g", cells = {
  ["balmora, eight plates"] = { { id = "hlora_id", pos = { 1, 2, 3 }, from = "animated_morrowind - danaes edits - vv.esp" },
                                { id = "merthierry", pos = { 4, 5, 6 }, from = "morrowind.esm" } },
  ["hut"] = { { id = "drummer", pos = { 0, 0, 0 }, from = "A.esp" } } } }""", r"""
assert(p.label == "Listed Performers")
assert(p.infos[1].text:find("picked at random", 1, true) and p.infos[1].text:find("playthrough", 1, true),
  "the note is the first thing on the page")
assert(p.infos[2].text:find("2 performer%(s%) in 1 place%(s%) with more than one, from 2 plugin%(s%)"), p.infos[2].text)
assert(p.infos[3].text == "Page 1 of 1")
assert(#g == 1 and g[1].label == "Balmora, eight plates (2)", "the hut has one performer: not listed")
local want = table.concat({
  "16|- Hlora (hlora_id) - animated_morrowind - danaes edits - vv.esp",
  "16|- merthierry - morrowind.esm",
}, "\n")
assert(joined(g[1]) == want, joined(g[1]))
print("ok")
"""), tmp_path)


@need_lua
def test_stranded_page_lists_objects_by_plugin_and_interior(tmp_path):
    run_lua(game("mwstranded", "mwstranded_data", r"""{ version = 1, generated = "g", cells = {
  ["old keep"] = { arrival = { 1, 2, 3, 0 }, objects = {
    { id = "guard", pos = { 10, 20, 30 }, from = "Early.esp", type = "NPC_", action = "move" },
    { id = "wall", pos = { 1, 1, 1 }, from = "Early.esp", type = "STAT", action = "hide" },
    { id = "odd", pos = { 2, 2, 2 }, from = "Other.esp", type = "XXXX", action = "leave" } } },
  ["no list"] = { arrival = nil } } }""", r"""
assert(p.label == "Listed Objects")
assert(p.infos[1].text:find("3 stranded object%(s%) in 1 rebuilt interior%(s%), from 2 plugin%(s%)"), p.infos[1].text)
assert(p.infos[1].text:find("1 to bring into the rebuilt layout, 1 to hide, 1 left", 1, true), p.infos[1].text)
assert(p.infos[2].text == "Page 1 of 1")
assert(#g == 2 and g[1].label == "Early.esp (2)" and g[2].label == "Other.esp (1)", g[1].label)
local want = table.concat({
  "16|- Old keep (2)",
  "40|guard  -  person, brought into the rebuilt layout  [10, 20, 30]",
  "40|wall  -  scenery, hidden  [1, 1, 1]",
}, "\n")
assert(joined(g[1]) == want, joined(g[1]))
assert(joined(g[2]) == "16|- Old keep (1)\n40|odd  -  xxxx, left where it is (no way into the rebuilt layout)  [2, 2, 2]",
  joined(g[2]))
print("ok")
"""), tmp_path)


def test_list_pages_are_added_by_their_mods():
    for leaf, cfg, label in (("mwfloatfix", "mwfloatfix_data", "Listed Items"),
                             ("mwcollide", "mwcollide_data", "Doubled Objects List"),
                             ("mwperformers", "mwperformers_data", "Listed Performers"),
                             ("mwstranded", "mwstranded_data", "Listed Objects"),
                             ("mwscriptfix", "mwconditionals_data", "Conditionals")):
        with open(os.path.join(SUITE, leaf, "main.lua"), encoding="utf-8") as f:
            src = f.read()
        assert 'pcall(require, "suitelistpages")' in src, leaf
        assert f'configName = "{cfg}"' in src and f'label = "{label}"' in src, leaf
        assert src.index("createListPage") < src.rindex("template:register()"), leaf


def test_helper_is_lf_utf8_without_bom():
    with open(HELPER, "rb") as f:
        raw = f.read()
    assert not raw.startswith(b"\xef\xbb\xbf") and b"\r\n" not in raw
    raw.decode("utf-8")


# Strings the suite shows in game. The game's fonts draw each byte of a UTF-8 character as its own letter
# (a no-break space showed as a run of "A-circumflex"), so every string literal in mwsuite Lua must be ASCII,
# escapes included ("\194\160" is a no-break space too).
ASCII_EXCEPTIONS = set()   # none left: every mwsuite string literal is plain ASCII


def test_mwsuite_ui_strings_are_ascii():
    found = []
    for base, _dirs, files in os.walk(SUITE):
        for name in files:
            if not name.endswith(".lua"):
                continue
            path = os.path.join(base, name)
            rel = os.path.relpath(path, SUITE).replace("\\", "/")
            with open(path, encoding="utf-8") as f:
                toks = mwdialog_lua.tokenize(f.read())
            for t in toks:
                if t.t != "str":
                    continue
                value = mwdialog_lua.string_value(t.v)
                if value is None:
                    continue
                bad = {c for c in value if ord(c) > 127}
                bad -= {c for (r, c) in ASCII_EXCEPTIONS if r == rel}
                if bad:
                    found.append(f"{rel}:{t.line}: {sorted(bad)!r}")
    assert not found, found
