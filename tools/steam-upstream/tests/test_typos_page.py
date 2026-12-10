"""Plugin Patches' Typos page: Typo Fixes has its own page after Quests (setting, key and default unchanged), with
the known fixes listed on the Known Typos page after it, by mod, then topic, 100 to a page with Previous/Next. The two list files
(typos.txt and the user's mwpluginpatches_typos.txt) are read only when the page is opened, and the parse is kept
until a file's stamp changes."""
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
SUITE = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite")
MCM = os.path.join(SUITE, "mwpluginpatches", "mcm.lua")
SHIPPED = os.path.join(SUITE, "mwpluginpatches", "typos.txt")
need_lua = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")

PRELUDE = r"""
package.path = "SUITE/?.lua;" .. package.path
local function noops(t)
  return setmetatable(t, { __index = function(_, k) if type(k) == "string" and k:match("^create") then return function() end end end })
end
function newInfo(o)
  return { text = o.text, postCreate = o.postCreate, elements = { info = { text = o.text } } }
end
function newCategory(d)
  d = type(d) == "table" and d or { label = d }
  local cat = noops({ label = d.label, postCreate = d.postCreate, components = {}, infos = {},
    elements = { label = {}, subcomponentsContainer = { children = {} } } })
  function cat:createInfo(o) local c = newInfo(o); self.infos[#self.infos + 1] = c; return c end
  function cat:createCategory(o) local c = newCategory(o); self.components[#self.components + 1] = c; return c end
  function cat:create()
    if self.postCreate then self:postCreate() end
    for _, c in ipairs(self.infos) do if c.postCreate then c:postCreate() end end
  end
  return cat
end
function newPage(o, pages)
  local p = noops({ label = o.label, description = o.description, infos = {}, cats = {}, buttons = {}, sidebar = newCategory() })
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
  pages[#pages + 1] = p
  return p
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
local pages, logs = {}, {}
local config = setmetatable({ save = function() end }, { __index = function(_, k)
  if k:match("^is") then return function() return false end end
end })
package.preload["mwpluginpatches.config"] = function() return config end
package.preload["mwpluginpatches.patches.potionDrinkSound"] = function() return { hasGulpSamples = function() return false end } end
tes3 = { palette = { headerColor = "hc" }, flowDirection = {}, uiState = {}, uiEvent = {}, objectType = { miscItem = 1 },
  getModList = function() return MODS_ACTIVE end }
tes3ui = { getPalette = function(p) return p end, registerID = function(s) return s end }
local stamp, reads = 1, 0
lfs = { attributes = function(path) return { modification = stamp, size = 10 } end }
local realOpen = io.open
local typoFiles = {}
io.open = function(path, mode)
  if typoFiles[path] then reads = reads + 1 end
  return realOpen(path, mode)
end
mwse = { log = function(m, ...) logs[#logs + 1] = string.format(m, ...) end,
  mcm = {
    createTemplate = function()
      local t = { createSideBarPage = function(_, o) return newPage(o, pages) end, createExclusionsPage = function() end,
        register = function() end }
      return t
    end,
    createTableVariable = function(d) return d end,
  } }
local T = require("mwpluginpatches.patches.textFixes")
T.SHIPPED = "SHIPPEDFILE"
T.USER = "USERFILE"
typoFiles[T.SHIPPED], typoFiles[T.USER] = true, true
assert(loadfile("MCMFILE"))()
assert(#logs == 0, table.concat(logs, "\n"))
local function pageNamed(label)
  for _, q in ipairs(pages) do if q.label == label then return q end end
end
local typos = pageNamed("Typos")
assert(typos, "no Typos page")
local known = pageNamed("Known Typos")
assert(known, "no Known Typos page")
"""


def run_lua(body, tmp_path, shipped=None, user=None):
    f = tmp_path / "t.lua"
    shipped_path = tmp_path / "typos_shipped.txt"
    user_path = tmp_path / "typos_user.txt"
    shipped_path.write_bytes(open(SHIPPED, "rb").read() if shipped is None else shipped.encode("ascii"))
    if user is not None:
        user_path.write_bytes(user.encode("ascii"))
    fwd = lambda p: str(p).replace("\\", "/")
    text = PRELUDE + GAME + body
    text = (text.replace("SUITE", fwd(SUITE)).replace("MCMFILE", fwd(MCM))
            .replace("SHIPPEDFILE", fwd(shipped_path) if shipped != "MISSING" else fwd(tmp_path / "none_a.txt"))
            .replace("USERFILE", fwd(user_path) if user is not None else fwd(tmp_path / "none_b.txt")))
    f.write_text(text, encoding="utf-8")
    r = subprocess.run([LUAJIT, str(f)], capture_output=True, text=True)
    assert r.returncode == 0 and r.stdout.strip().endswith("ok"), r.stderr + r.stdout


@need_lua
def test_typos_page_follows_quests_and_keeps_the_setting(tmp_path):
    run_lua(r"""
local order = {}
for _, q in ipairs(pages) do order[#order + 1] = q.label end
local joinedOrder = table.concat(order, ",")
assert(joinedOrder:find("Quests,Typos,Known Typos,Startup", 1, true), joinedOrder)
assert(#typos.cats == 1, "only the switch is on the Typos page")
local quests = pageNamed("Quests")
for _, c in ipairs(quests.cats) do assert(not tostring(c.label):find("Typo"), "no typo category left on Quests") end
assert(typos.cats[1].label == "Typo Fixes (all plugins)", tostring(typos.cats[1].label))
assert(not typos.postCreate, "the Typos page has no tab row")
print("ok")
""", tmp_path)
    text = open(MCM, encoding="utf-8").read()
    assert text.count('label = "Fix Dialogue and Journal Typos"') == 1
    assert text.count('id = "textFixesEnabled", table = config') == 1


@need_lua
def test_list_is_read_lazily_grouped_by_mod_then_topic(tmp_path):
    run_lua(r"""
MODS_ACTIVE = { "Morrowind.esm", "AFFresh.esm", "Service_Requirements.esp" }
assert(reads == 0, "building the menu reads no typo file")
local host = known.cats[1]
host:postCreate()
assert(reads == 2, "opening the page reads typos.txt and the user's file once: " .. reads)
assert(known.infos[1].text:find("typos.txt", 1, true) and known.infos[1].text:find("mwpluginpatches_typos.txt", 1, true))
local summary = known.infos[2].elements.info.text
assert(summary:find("^4 typo fix%(es%) from 3 plugin%(s%)"), summary)
assert(not summary:find("is off", 1, true))
assert(known.infos[3].elements.info.text == "Page 1 of 1")
assert(known.buttons.Previous.disabled and known.buttons.Next.disabled)
local g = host.components
assert(#g == 3, #g)
assert(g[1].label == "AFFresh.esm (2)" and g[2].label == "Clean Tales of Seyda Neen.esp [Not detected] (1)"
  and g[3].label == "Service_Requirements.esp (1)", g[1].label .. " / " .. g[2].label .. " / " .. g[3].label)
g[1]:postCreate(); g[2]:postCreate()
assert(g[1].elements.label.font == 1 and g[1].elements.label.color == "hc")
local affresh = joined(g[1])
assert(affresh == '16|- AF_NotSoGreatEscape (1)\n40|"his fried, Sky-Crest" -> "his friend, Sky-Crest"\n'
  .. '16|- Sky-Crest (1)\n40|"He is true friend of" -> "He is a true friend of"', affresh)
assert(joined(g[2]):find('"loved the mea thatl I cooked" -> "loved the meat that I cooked"', 1, true))
assert(joined(g[2]):find("16|- those eggs (1)", 1, true))
assert(joined(g[3]):find("16|- Service Refusal (1)", 1, true))
host:postCreate()
assert(reads == 2, "opened again: the kept parse")
stamp = 2
host:postCreate()
assert(reads == 4, "a file changed: read again")
print("ok")
""", tmp_path)


@need_lua
def test_user_fixes_are_listed_and_marked_and_any_topic_is_named(tmp_path):
    run_lua(r"""
MODS_ACTIVE = { "Morrowind.esm" }
local host = known.cats[1]
host:postCreate()
local g = host.components
assert(#g == 5, #g)
local names = {}
for _, c in ipairs(g) do names[#names + 1] = c.label end
-- plugin names sort without regard to case: AFFresh, Clean Tales, my.esp, Service_Requirements, Zed.esp
assert(names[3] == "my.esp [Not detected] (2)" and names[5] == "Zed.esp [Not detected] (1)", table.concat(names, " / "))
g[3]:postCreate()
local mine = joined(g[3])
assert(mine == '16|- Any topic (2)\n40|"aa" -> "bb"  (yours)\n40|"cc" -> ""  (yours)', mine)
print("ok")
""", tmp_path, user="# mine\nmy.esp | * | cc | \nmy.esp | * | aa | bb\nZed.esp | t | x | y\nnot a fix line\n")


@need_lua
def test_pages_of_100_with_previous_and_next(tmp_path):
    user = "".join("Big.esp | T%d | wrong%03d | right%03d\n" % (i % 3, i, i) for i in range(230))
    run_lua(r"""
MODS_ACTIVE = { "Big.esp" }
local host = known.cats[1]
host:postCreate()
local summary = known.infos[2].elements.info.text
assert(summary:find("^234 typo fix%(es%) from 4 plugin%(s%)"), summary)
local function itemCount()
  local n, titles = 0, {}
  for _, c in ipairs(host.components) do
    titles[#titles + 1] = c.label
    for _, line in ipairs(render(c)) do if line:find("^40|", 1) then n = n + 1 end end
  end
  return n, table.concat(titles, " / ")
end
assert(known.infos[3].elements.info.text == "Page 1 of 3")
assert(known.buttons.Previous.disabled == true and known.buttons.Next.disabled == false)
local n, titles = itemCount()
assert(n == 100, n)
assert(titles == "AFFresh.esm [Not detected] (2) / Big.esp (230)", titles)
known.buttons.Next.callback()
assert(known.infos[3].elements.info.text == "Page 2 of 3")
assert(known.buttons.Previous.disabled == false and known.buttons.Next.disabled == false)
n, titles = itemCount()
assert(n == 100 and titles == "Big.esp (cont.)", n .. " " .. titles)
known.buttons.Next.callback()
assert(known.infos[3].elements.info.text == "Page 3 of 3" and known.buttons.Next.disabled == true)
n, titles = itemCount()
assert(n == 34, n)
assert(titles:find("Big.esp (cont.) / Clean Tales of Seyda Neen.esp [Not detected] (1) / Service_Requirements.esp [Not detected] (1)", 1, true), titles)
known.buttons.Next.callback()
assert(known.infos[3].elements.info.text == "Page 3 of 3", "Next stops on the last page")
known.buttons.Previous.callback(); known.buttons.Previous.callback(); known.buttons.Previous.callback()
assert(known.infos[3].elements.info.text == "Page 1 of 3", "Previous stops on page one")
print("ok")
""", tmp_path, user=user)


@need_lua
def test_missing_empty_and_switched_off_say_so_in_one_line(tmp_path):
    run_lua(r"""
local host = known.cats[1]
host:postCreate()
local text = known.infos[2].elements.info.text
assert(text:find("typos.txt was not found", 1, true) and not text:find("\n"), text)
assert(known.infos[3].elements.info.text == "" and #host.components == 0)
assert(known.buttons.Previous.disabled and known.buttons.Next.disabled)
print("ok")
""", tmp_path, shipped="MISSING")
    run_lua(r"""
local host = known.cats[1]
host:postCreate()
local text = known.infos[2].elements.info.text
assert(text:find("No typo fixes are listed", 1, true), text)
print("ok")
""", tmp_path, shipped="# nothing yet\n")
    run_lua(r"""
config.textFixesEnabled = false
local host = known.cats[1]
host:postCreate()
local text = known.infos[2].elements.info.text
assert(text:find("^Fix Dialogue and Journal Typos is off, so none of these are applied%. 4 typo fix"), text)
assert(#host.components == 3, "still listed")
print("ok")
""", tmp_path)


def test_every_typo_page_string_is_ascii():
    for path in (MCM, os.path.join(SUITE, "suitelistpages.lua"),
                 os.path.join(SUITE, "mwpluginpatches", "patches", "textFixes.lua"), SHIPPED):
        raw = open(path, "rb").read()
        assert not raw.startswith(b"\xef\xbb\xbf"), path
        assert b"\r" not in raw, path
