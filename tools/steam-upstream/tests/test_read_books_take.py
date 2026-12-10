"""Read books go to the inventory without their window; notes join Book Worm's read list."""
import os
from pathlib import Path
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[1]
LUAJIT = Path(os.environ.get("MWMANAGER_LUAJIT", ROOT / "tools/luajit/luajit.exe"))
SUITE = ROOT / "lua tools/MWSE/mods/mwsuite"
PATCH = SUITE / "mwpluginpatches/patches/readBooksTake.lua"
INTEROP = SUITE / "mwcriminal/interop.lua"
CORE = SUITE / "mwcriminal/core.lua"
PLAIN = SUITE / "plainpaper.lua"


def run(script):
    result = subprocess.run([str(LUAJIT), "-", ], input=script, text=True, capture_output=True, timeout=30)
    assert result.returncode == 0 and result.stdout.strip() == "ok", result.stdout + result.stderr


STUBS = r"""
local handlers, taken, allow, keyDown = {}, {}, true, false
package.path = [[SUITE]] .. "/?.lua;" .. package.path
package.loaded["suitelog"] = { info = function() end }
package.loaded["mwpluginpatches.config"] = { enabled = true, readBooksTakeEnabled = true, readBooksOpenKey = { keyCode = 42 } }
package.loaded["mwcriminal.interop"] = { takeAsPaper = function(ref) if allow then taken[#taken + 1] = ref end return allow end }
lfs = { fileexists = function() return true end }
mwse = { log = function() end, loadConfig = function() return { prefixReadSkillBook = true } end }
event = { register = function(name, fn, opts) handlers[name .. (opts and opts.filter or "")] = fn end }
tes3ui = { registerID = function(id) return id end, findMenu = function() return nil end }
tes3 = {
    event = { activate = "activate", bookGetText = "bookGetText", uiActivated = "uiActivated", menuExit = "menuExit" },
    objectType = { book = 1, miscItem = 2 }, bookType = { book = 0, scroll = 1 },
    worldController = { inputController = { isKeyDown = function(_, k) return keyDown and k == 42 end } },
    objects = {},
    getObject = function(id) return tes3.objects[id] end,
    iterateObjects = function(kind)
        local list, i = {}, 0
        for _, obj in pairs(tes3.objects) do
            if not kind or obj.objectType == kind then list[#list + 1] = obj end
        end
        return function() i = i + 1; return list[i] end
    end,
}
tes3.player = { data = { bookIndicator = { booksRead = { { id = "bk_read", name = "Read" } } } } }
"""


@pytest.mark.skipif(not LUAJIT.is_file(), reason="LuaJIT not available")
def test_read_book_is_taken_and_notes_are_recorded():
    run((STUBS + r"""
local patch = assert(loadfile([[PATCH]]))()
assert(patch.init())
local function book(id, extra)
    local b = { objectType = 1, id = id, name = id, type = 0 }
    for k, v in pairs(extra or {}) do b[k] = v end
    return { object = b }
end
local act = handlers.activate
local function activate(ref) return act({ activator = tes3.player, target = ref }) end

assert(activate(book("bk_read")) == false and #taken == 1, "a book on Book Worm's list is taken")
assert(activate(book("bk_new")) == nil and #taken == 1, "an unread book opens")
assert(activate(book("bk_skill", { name = "*Sithis" })) == false and #taken == 2, "abot's marker counts as read")
keyDown = true
assert(activate(book("bk_read")) == nil and #taken == 2, "the open key opens it")
keyDown = false
assert(activate(book("bk_read", { script = {} })) == nil, "a scripted book always opens")
assert(activate(book("bk_read", { enchantment = {} })) == nil, "a magic scroll always opens")
assert(act({ activator = {}, target = book("bk_read") }) == nil, "only the player")
allow = false
assert(activate(book("bk_read")) == nil, "not allowed to take it: it opens as usual")

local list = tes3.player.data.bookIndicator.booksRead
handlers.bookGetText({ book = { id = "note_a", name = "A Note", type = 1, text = "Dear friend," } })
handlers.uiActivatedMenuScroll({})
handlers.uiActivatedMenuScroll({})
assert(#list == 2 and list[2].id == "note_a" and list[2].name == "A Note", "a note joins the list once")
handlers.bookGetText({ book = { id = "sc_magic", name = "Magic", type = 1, enchantment = {} } })
handlers.uiActivatedMenuScroll({})
handlers.bookGetText({ book = { id = "bk_long", name = "Long", type = 0 } })
handlers.uiActivatedMenuScroll({})
assert(#list == 2, "magic scrolls and books are not recorded from the scroll window")

-- MenuScroll can activate before bookGetText; currentBook is still empty then
function tes3ui.findMenu(name) return name == "MenuScroll" and { name = "MenuScroll" } or nil end
handlers.uiActivatedMenuScroll({})
assert(#list == 2, "opening the scroll window alone does not record a leftover book")
local elone = { id = "bk_a1_1_elone_to_Balmora", name = "Elone's Directions to Balmora", type = 1,
    text = "<DIV ALIGN=\"LEFT\"><FONT COLOR=\"000000\" SIZE=\"3\" FACE=\"Magic Cards\"><BR>\r\nFrom Seyda Neen to Balmora by Road<BR>\r\n" }
handlers.bookGetText({ book = elone })
assert(#list == 3 and list[3].id == "bk_a1_1_elone_to_Balmora" and list[3].name == "Elone's Directions to Balmora",
    "a note is recorded when the scroll menu opens first")
handlers.bookGetText({ book = { id = "note_other", name = "Other", type = 1, text = "Looked up by a mod." } })
assert(#list == 3, "audit L6: another book's text asked for while the window stays open is not a read")
handlers.uiActivatedMenuScroll({})
assert(#list == 3, "the same note is not added twice")
function tes3ui.findMenu() return nil end
-- a lookup with no scroll window (another mod's preview) is not a read
handlers.bookGetText({ book = { id = "note_peek", name = "Peeked", type = 1, text = "Not opened." } })
assert(#list == 3, "text asked for without the scroll window is not a read")
-- preview A, then the player opens B: only B is recorded
handlers.bookGetText({ book = { id = "note_solo", name = "A Letter", type = 1, text = "Meet me at the silt strider." } })
handlers.uiActivatedMenuScroll({})
assert(#list == 4 and list[4].id == "note_solo" and list[4].name == "A Letter",
    "the note shown in the scroll window is recorded")
handlers.uiActivatedMenuScroll({})
assert(#list == 4, "a later scroll window does not add a second copy")
handlers.bookGetText({ book = { id = "sc_blank_now", name = "Sheet", type = 1, text = "<BR>  " } })
assert(#list == 4, "plain paper still stays off the list")
print("ok")
""").replace("[[PATCH]]", "[[" + PATCH.as_posix() + "]]").replace("[[SUITE]]", "[[" + SUITE.as_posix() + "]]"))


@pytest.mark.skipif(not LUAJIT.is_file(), reason="LuaJIT not available")
def test_plain_paper_never_gets_the_read_suffix():
    run((STUBS + r"""
local paper = require("plainpaper")
local function sheet(extra)
    local b = { objectType = tes3.objectType.book, type = tes3.bookType.scroll, id = "sc_paper", name = "Sheet of Paper", text = "" }
    for k, v in pairs(extra or {}) do b[k] = v end
    return b
end
assert(paper.isBlankSheet(sheet({ id = "sc_empty" })) == true, "empty scroll is paper")
assert(paper.isBlankSheet(sheet({ id = "sc_tags", text = "<BR>  \n\t" })) == true, "tags and whitespace only is paper")
assert(paper.isBlankSheet(sheet({ id = "sc_html", text = "<div align=\"left\"><BR><BR></div>" })) == true, "html wrapper only is paper")
assert(paper.isBlankSheet(sheet({ id = "sc_nil", text = nil })) == true, "missing text is paper")
assert(paper.isBlankSheet(sheet({ id = "sc_note", text = "A warning." })) == false, "a note with words is not paper")
assert(paper.isBlankSheet(sheet({ id = "sc_img", text = "<img src=\"paper.tga\">" })) == false, "an image is not paper")
assert(paper.isBlankSheet(sheet({ id = "bk_empty", type = tes3.bookType.book, text = "" })) == false, "a book is not paper")
assert(paper.isBlankSheet({ type = tes3.bookType.scroll, text = "x" }) == false, "text remains after tags")
assert(not paper.isBlankSheet(nil) and not paper.isBlankSheet({}), "missing book")

local patch = assert(loadfile([[PATCH]]))()
assert(patch.init())
local list = tes3.player.data.bookIndicator.booksRead

handlers.bookGetText({ book = sheet({ id = "sc_paper_plain", name = "Plain Paper" }) })
handlers.uiActivatedMenuScroll({})
handlers.bookGetText({ book = sheet({ id = "sc_paper_br", name = "Paper", text = "<BR>  " }) })
handlers.uiActivatedMenuScroll({})
handlers.bookGetText({ book = sheet({ id = "sc_paper_html", name = "Paper", text = "<div align=\"left\"></div>" }) })
handlers.uiActivatedMenuScroll({})
assert(#list == 1 and list[1].id == "bk_read", "plain paper in every form is not added to the list")

handlers.bookGetText({ book = sheet({ id = "note_keep", name = "A Note", text = "Meet me at dusk." }) })
handlers.uiActivatedMenuScroll({})
assert(#list == 2 and list[2].id == "note_keep", "a note with words still joins the list")

-- already on the list, and a renamed name still showing the suffix
local leftover = sheet({ id = "sc_paper_old", name = "Sheet of Paper (Read)", text = "  " })
tes3.objects["sc_paper_old"] = leftover
table.insert(list, { id = "sc_paper_old", name = leftover.name })
local other = { objectType = tes3.objectType.book, type = tes3.bookType.book, id = "bk_keep", name = "Sithis (Read)" }
tes3.objects["bk_keep"] = other
handlers.loaded()
assert(#list == 2 and list[1].id == "bk_read" and list[2].id == "note_keep", "leftover paper is dropped from the list")
assert(leftover.name == "Sheet of Paper", "a renamed paper name loses the suffix")
assert(other.name == "Sithis (Read)", "a real book's name is left alone")

local tipName = { name = "HelpMenu_name", text = "Sheet of Paper (Read)", children = {} }
function tipName:findChild() return nil end
local tip = { children = { tipName } }
function tip:findChild(id) if id == "HelpMenu_name" then return tipName end end
local shown = sheet({ id = "sc_paper_tip", name = "Sheet of Paper", text = "" })
handlers.uiObjectTooltip({ object = shown, tooltip = tip })
assert(tipName.text == "Sheet of Paper", "the tooltip suffix is stripped")

local renamed = sheet({ id = "sc_paper_ren", name = "Scrap (read)", text = "" })
handlers.uiObjectTooltip({ object = renamed, tooltip = { findChild = function() return nil end, text = "Scrap (read)", children = {} } })
assert(renamed.name == "Scrap", "a cached lowercase suffix is stripped from the name")

local tileName = { text = "Sheet of Paper (Read)", children = {} }
local tile = { text = nil, children = { tileName } }
handlers.itemTileUpdated({ item = sheet({ id = "sc_paper_tile", name = "Sheet of Paper", text = "" }), element = tile })
assert(tileName.text == "Sheet of Paper", "an inventory tile suffix is stripped")

-- a note's tooltip is not touched
local noteTip = { text = "A Note (Read)" }
function noteTip:findChild() return noteTip end
handlers.uiObjectTooltip({ object = { objectType = 1, type = 1, id = "note_keep", name = "A Note", text = "Meet me at dusk." }, tooltip = noteTip })
assert(noteTip.text == "A Note (Read)", "a real note keeps the suffix")
print("ok")
""").replace("[[PATCH]]", "[[" + PATCH.as_posix() + "]]").replace("[[SUITE]]", "[[" + SUITE.as_posix() + "]]"))


@pytest.mark.skipif(not LUAJIT.is_file(), reason="LuaJIT not available")
def test_mwcriminal_interop_take_keeps_ownership():
    run(r"""
local cfg = { enabled = true, plainPaperRequireSneak = true, sneakToSteal = true }
package.path = [[SUITE]] .. "/?.lua;" .. package.path
package.loaded["suitelog"] = { info = function() end }
package.loaded["mwcriminal.config"] = cfg
mwse = { log = function() end }
local owner, sneaking, added, crimes, stolen = { objectType = 9 }, false, {}, {}, {}
tes3 = {
    objectType = { faction = 8 }, crimeType = { theft = 5 },
    player = {}, mobilePlayer = {},
    hasOwnershipAccess = function(o) return o.target.owner == nil end,
    getOwner = function(o) return o.reference.owner end,
    addItem = function(o) added[#added + 1] = o; if addFails then return 0 end return o.count end,
    setItemIsStolen = function(o) stolen[#stolen + 1] = o end,
    triggerCrime = function(o) crimes[#crimes + 1] = o end,
}
local core = assert(loadfile([[CORE]]))()
core.isSneaking = function() return sneaking end
package.loaded["mwcriminal.core"] = core
local interop = assert(loadfile([[INTEROP]]))()
local function ref(owner)
    local r = { object = { value = 10 }, owner = owner, stackSize = 2, itemData = "data" }
    function r:delete() self.deleted = true end
    return r
end
local free = ref(nil)
assert(interop.takeAsPaper(free) == true and free.deleted and added[1].itemData == "data" and added[1].count == 2)
assert(free.itemData == nil and #crimes == 0, "an unowned book is taken quietly")
local owned = ref(owner)
assert(interop.takeAsPaper(owned) == false and not owned.deleted and #added == 1, "owned: must sneak")
sneaking = true
assert(interop.takeAsPaper(owned) == true and crimes[1].value == 20 and stolen[1].from == owner, "theft when sneaking")
cfg.enabled, sneaking = false, false
assert(interop.takeAsPaper(ref(owner)) == true and #crimes == 2, "mwcriminal off: vanilla theft rules")
-- L19: an add that puts nothing in the inventory leaves the world book, its item data and the crime alone
addFails = true
local kept = ref(owner)
assert(interop.takeAsPaper(kept) == false and not kept.deleted and kept.itemData == "data" and #crimes == 2)
addFails = false
-- audit L5: a partial take leaves the books still in the world owned
local owners = {}
tes3.setOwner = function(o) owners[#owners + 1] = o end
tes3.addItem = function(o) added[#added + 1] = o; o.itemData.requirement = nil; return 1 end
sneaking, cfg.enabled = true, true
local part = ref(owner)
part.itemData = { requirement = 4 }
assert(interop.takeAsPaper(part) == true and not part.deleted and part.stackSize == 1)
assert(owners[1] and owners[1].reference == part and owners[1].owner == owner, "the rest stays owned")
assert(owners[1].requiredRank == 4, "the world stack keeps the requirement read before the move")
print("ok")
""".replace("[[CORE]]", "[[" + CORE.as_posix() + "]]").replace("[[INTEROP]]", "[[" + INTEROP.as_posix() + "]]").replace("[[SUITE]]", "[[" + SUITE.as_posix() + "]]"))


@pytest.mark.skipif(not LUAJIT.is_file(), reason="LuaJIT not available")
def test_real_read_of_a_note_reaches_book_worm_and_keeps_its_suffix():
    """The engine's bookGetText has no `text`: reading a note must not file it as plain paper (Elone's directions)."""
    run(r"""
local handlerList, handlers = {}, {}
package.path = [[SUITE]] .. "/?.lua;" .. package.path
event = {
    register = function(name, fn, opts)
        local key = name .. (opts and opts.filter or "")
        handlerList[key] = handlerList[key] or {}
        handlerList[key][#handlerList[key] + 1] = { fn = fn, priority = (opts and opts.priority) or 0 }
        table.sort(handlerList[key], function(a, b) return a.priority > b.priority end)
        handlers[key] = function(e)
            for _, h in ipairs(handlerList[key]) do
                h.fn(e)
                if e and e.claim then break end
            end
        end
    end,
}
tes3 = {
    event = { bookGetText = "bookGetText", activate = "activate", uiActivated = "uiActivated", menuExit = "menuExit" },
    objectType = { book = 1 }, bookType = { book = 0, scroll = 1 },
    objects = {}, getObject = function(id) return tes3.objects[id] end,
    iterateObjects = function() return function() end end,
    worldController = { inputController = { isKeyDown = function() return false end } },
}
tes3ui = { registerID = function(id) return id end, findMenu = function() return nil end }
package.loaded["suitelog"] = { info = function() end }
package.loaded["mwpluginpatches.config"] = { enabled = true, readBooksTakeEnabled = true, readBooksOpenKey = { keyCode = 42 } }
package.loaded["mwcriminal.interop"] = { takeAsPaper = function() return true end }
lfs = { fileexists = function() return false end }
mwse = { log = function() end, loadConfig = function() return {} end }
tes3.player = { data = { bookIndicator = { booksRead = {} } } }
local list = tes3.player.data.bookIndicator.booksRead

local paper = require("plainpaper")
local patch = assert(loadfile([[PATCH]]))()
assert(patch.init())

local ELONE = '<DIV ALIGN="LEFT"><FONT COLOR="000000" SIZE="3" FACE="Magic Cards"><BR>\r\nFrom Seyda Neen to Balmora by Road<BR>\r\n'
local function scroll(id, name)
    return { objectType = 1, type = 1, id = id, name = name }
end
-- what the engine fires: book and loadOriginalText only, never text
local function realRead(book, raw)
    handlers.bookGetText({ book = book, loadOriginalText = function() return raw end })
    handlers.uiActivatedMenuScroll({})
end

local elone = scroll("bk_a1_1_elone_to_Balmora", "Elone's Directions to Balmora")
realRead(elone, ELONE)
assert(paper.isBlankSheet(elone) == false, "a note that was read is not plain paper")
assert(#list == 1 and list[1].id == "bk_a1_1_elone_to_Balmora", "the note joins Book Worm's list")
-- Book Worm adds the suffix to the tooltip; our paper cleanup must leave it on a note
local tipName = { name = "HelpMenu_name", text = "Elone's Directions to Balmora (Read)", children = {} }
local tip = { children = { tipName } }
function tip:findChild(id) if id == "HelpMenu_name" then return tipName end end
handlers.uiObjectTooltip({ object = elone, tooltip = tip })
assert(tipName.text == "Elone's Directions to Balmora (Read)", "the (Read) tag stays on a note")
elone.name = "Elone's Directions to Balmora (Read)"
patch.cleanPlainPaper()
assert(elone.name == "Elone's Directions to Balmora (Read)", "a note's name keeps the suffix")

-- plain paper read the same way stays off the list
local blank = scroll("sc_blank_real", "Sheet of Paper")
realRead(blank, "<BR>  ")
assert(paper.isBlankSheet(blank) == true and #list == 1, "a blank sheet is still paper")
-- an event that cannot give its text files nothing
local odd = scroll("sc_odd", "Odd")
handlers.bookGetText({ book = odd })
handlers.uiActivatedMenuScroll({})
assert(#list == 1, "an unreadable text is not recorded")
print("ok")
""".replace("[[PATCH]]", "[[" + PATCH.as_posix() + "]]").replace("[[SUITE]]", "[[" + SUITE.as_posix() + "]]"))


@pytest.mark.skipif(not LUAJIT.is_file(), reason="LuaJIT not available")
def test_luajit_loadfile_read_books_and_plainpaper():
    for path in (PLAIN, PATCH, CORE, INTEROP):
        out = subprocess.run(
            [str(LUAJIT), "-e", "assert(loadfile([[%s]]))" % path.as_posix()],
            capture_output=True, text=True, cwd=ROOT, timeout=30,
        )
        assert out.returncode == 0, path.name + "\n" + out.stdout + out.stderr


@pytest.mark.skipif(not LUAJIT.is_file(), reason="LuaJIT not available")
def test_blank_sheet_scan_does_not_fire_book_get_text():
    """isBlankSheet must not let other mods see bookGetText during a scan or load cleanup."""
    run(r"""
local handlers, handlerList, textReads, quests, lastEvent = {}, {}, 0, {}, nil
package.path = [[SUITE]] .. "/?.lua;" .. package.path
event = {
    register = function(name, fn, opts)
        local f = opts and opts.filter
        local key = name .. (type(f) == "table" and f.id or f or "")
        handlerList[key] = handlerList[key] or {}
        handlerList[key][#handlerList[key] + 1] = { fn = fn, priority = (opts and opts.priority) or 0 }
        table.sort(handlerList[key], function(a, b) return a.priority > b.priority end)
        handlers[key] = function(e)
            local result
            for _, h in ipairs(handlerList[key]) do
                result = h.fn(e)
                if e and e.claim then break end
            end
            return result
        end
    end,
    unregister = function(name, fn, opts)
        local f = opts and opts.filter
        local list = handlerList[name .. (type(f) == "table" and f.id or f or "")] or {}
        for i = #list, 1, -1 do if list[i].fn == fn then table.remove(list, i) end end
    end,
}
tes3 = {
    event = { bookGetText = "bookGetText", activate = "activate", uiActivated = "uiActivated" },
    objectType = { book = 1 }, bookType = { book = 0, scroll = 1 },
    objects = {},
    getObject = function(id) return tes3.objects[id] end,
    iterateObjects = function(kind)
        local list, i = {}, 0
        for _, obj in pairs(tes3.objects) do
            if not kind or obj.objectType == kind then list[#list + 1] = obj end
        end
        return function() i = i + 1; return list[i] end
    end,
}
package.loaded["suitelog"] = { info = function() end }
package.loaded["mwpluginpatches.config"] = { enabled = true, readBooksTakeEnabled = true, readBooksOpenKey = { keyCode = 42 } }
package.loaded["mwcriminal.interop"] = { takeAsPaper = function() return true end }
lfs = { fileexists = function() return false end }
mwse = { log = function() end, loadConfig = function() return {} end }
tes3.player = { data = { bookIndicator = { booksRead = { { id = "bk_read", name = "Read" } } } } }

local paper = require("plainpaper")
event.register("bookGetText", function(e)
    quests[#quests + 1] = e.book and e.book.id
end, { priority = 1000 })
event.register("bookGetText", function(e)   -- a mod's handler for one note (Astral Pocket's Nelas note)
    quests[#quests + 1] = "filtered:" .. e.book.id
end, { filter = { id = "sc_scan" } })

local function sheet(id, extra)
    local b = { objectType = tes3.objectType.book, type = tes3.bookType.scroll, id = id, name = id, text = "" }
    for k, v in pairs(extra or {}) do b[k] = v end
    return b
end

local function arm(book, raw)
    raw = raw or book.text or ""
    book.text = nil
    return setmetatable(book, {
        __index = function(t, k)
            if k == "text" then
                textReads = textReads + 1
                lastEvent = { book = t, loadOriginalText = function() return raw end }   -- the real event has no text
                -- MWSE runs handlers filtered on the book first, then unfiltered ones unless claimed
                local own = handlers["bookGetText" .. t.id]
                if own then own(lastEvent) end
                if not lastEvent.claim and handlers.bookGetText then handlers.bookGetText(lastEvent) end
                return lastEvent.text or raw
            end
        end,
    })
end

-- existing blank-sheet cases still hold when text is a plain field (no event)
assert(paper.isBlankSheet(sheet("sc_plain")) == true, "empty scroll is paper")
assert(paper.isBlankSheet(sheet("sc_tags", { text = "<BR>  \n\t" })) == true, "tags and whitespace only is paper")
assert(paper.isBlankSheet(sheet("sc_html", { text = "<div align=\"left\"><BR><BR></div>" })) == true, "html wrapper only is paper")
assert(paper.isBlankSheet(sheet("sc_nil", { text = nil })) == true, "missing text is paper")
assert(paper.isBlankSheet(sheet("sc_note", { text = "A warning." })) == false, "a note with words is not paper")
assert(paper.isBlankSheet(sheet("sc_img", { text = "<img src=\"paper.tga\">" })) == false, "an image is not paper")
assert(paper.isBlankSheet(sheet("bk_empty", { type = tes3.bookType.book, text = "" })) == false, "a book is not paper")
assert(#quests == 0, "a plain-field test must not notify other mods")

-- a scan reads book.text once, claims bookGetText, and does not notify other mods
local blank = arm(sheet("sc_scan", { name = "Sheet of Paper" }), "")
assert(paper.isBlankSheet(blank) == true, "armed empty scroll is paper")
assert(textReads == 1 and lastEvent and lastEvent.claim == true, "scan claims bookGetText")
assert(#quests == 0, "scan must not notify other bookGetText handlers")
assert(paper.isBlankSheet(blank) == true and textReads == 1, "a second check uses the cache")

local note = arm(sheet("sc_words", { name = "A Note" }), "Meet me at dusk.")
assert(paper.isBlankSheet(note) == false, "armed note with words is not paper")
assert(textReads == 2 and lastEvent.claim == true and #quests == 0, "a note scan is also claimed")

-- a real read (the engine opening the book) still reaches other mods and fills the cache
local mage = sheet("bk_mage", { name = "A Mage", text = nil })
lastEvent = { book = mage, loadOriginalText = function() return "A mage is trapped in the pocket." end }
handlers.bookGetText(lastEvent)
assert(not lastEvent.claim and #quests == 1 and quests[1] == "bk_mage", "a real read is not claimed")
local farmers = sheet("bk_farmers", { name = "Evidence", text = nil })
lastEvent = { book = farmers, loadOriginalText = function() return "planted evidence among the farmers" end }
handlers.bookGetText(lastEvent)
assert(not lastEvent.claim and #quests == 2 and quests[2] == "bk_farmers", "another real read is not claimed")

-- cache from that real read means isBlankSheet does not read book.text again
local mageArmed = arm(sheet("bk_mage", { name = "A Mage" }), "A mage is trapped in the pocket.")
local readsBefore = textReads
assert(paper.isBlankSheet(mageArmed) == false and textReads == readsBefore, "cache from the real read skips book.text")
assert(#quests == 2, "a cache hit must not fire bookGetText")

-- load cleanup still strips leftover paper, without notifying other mods
local patch = assert(loadfile([[PATCH]]))()
assert(patch.init())
local leftover = arm(sheet("sc_paper_old", { name = "Sheet of Paper (Read)" }), "  ")
tes3.objects["sc_paper_old"] = leftover
local list = tes3.player.data.bookIndicator.booksRead
table.insert(list, { id = "sc_paper_old", name = leftover.name })
local other = { objectType = tes3.objectType.book, type = tes3.bookType.book, id = "bk_keep", name = "Sithis (Read)" }
tes3.objects["bk_keep"] = other
local questsBefore = #quests
handlers.loaded()
assert(#list == 1 and list[1].id == "bk_read", "leftover paper is dropped from the list")
assert(leftover.name == "Sheet of Paper", "a renamed paper name loses the suffix")
assert(other.name == "Sithis (Read)", "a real book's name is left alone")
assert(#quests == questsBefore, "load cleanup must not notify other bookGetText handlers")

-- tooltip and inventory tile scans are claimed too
local shown = arm(sheet("sc_tip", { name = "Sheet of Paper (Read)" }), "")
local tipName = { name = "HelpMenu_name", text = "Sheet of Paper (Read)", children = {} }
local tip = { children = { tipName } }
function tip:findChild(id) if id == "HelpMenu_name" then return tipName end end
handlers.uiObjectTooltip({ object = shown, tooltip = tip })
assert(shown.name == "Sheet of Paper" and tipName.text == "Sheet of Paper", "tooltip suffix is stripped")
assert(#quests == questsBefore, "a tooltip scan must not notify other bookGetText handlers")

print("ok")
""".replace("[[PATCH]]", "[[" + PATCH.as_posix() + "]]").replace("[[SUITE]]", "[[" + SUITE.as_posix() + "]]"))
