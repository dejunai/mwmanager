-- Blank sheets of paper: any scroll whose text has no words or images once HTML tags and
-- whitespace are removed. The skip-to-inventory take and the Book Worm "(Read)" exception
-- both use this test, so every form of plain paper is decided the same way.
--
-- Reading book.text fires bookGetText, which other mods use as a "the player opened this"
-- trigger. The result is cached per book id and filled on the player's own read. When a
-- scan is still needed (load cleanup, a tooltip, a tile, or taking a sheet), the text is
-- read only while a top-priority handler claims the event, so those mods never see it.
local this = {}

local cache = {}
local scanning = 0
local registered = false
local captured

local SCAN_PRIORITY = 1000000000

local function isBlankText(raw)
    raw = raw or ""
    return #raw:gsub("<[^>]*>", ""):gsub("%s+", "") == 0 and not raw:lower():find("<img", 1, true)
end

local function remember(book, raw)
    local blank = book.type == tes3.bookType.scroll and isBlankText(raw)
    if book.id then cache[book.id] = blank end
    return blank
end

-- A bookGetText event carries only `book` and `loadOriginalText`; `text` is nil unless a handler sets one.
-- So a real read asks for the original text itself (with the event switched off, so nobody sees that call).
-- A read that cannot be answered is left out of the cache: an unknown text is never filed as paper.
local function onBookGetText(e)
    if scanning > 0 then
        captured = e.text
        e.claim = true
        return
    end
    local book = e.book
    if not book or book.type ~= tes3.bookType.scroll then return end
    if book.id and cache[book.id] ~= nil then return end
    local ok, raw = pcall(function()
        if e.text ~= nil then return e.text end
        if type(e.loadOriginalText) == "function" then return e:loadOriginalText() end
    end)
    if ok and type(raw) == "string" then remember(book, raw) end
end

local function ensureBlocker()
    if registered then return end
    if not (event and event.register) then return end
    event.register(
        (tes3 and tes3.event and tes3.event.bookGetText) or "bookGetText",
        onBookGetText,
        { priority = SCAN_PRIORITY }
    )
    registered = true
end

function this.isBlankSheet(book)
    if not book or book.type ~= tes3.bookType.scroll then return false end
    if book.id and cache[book.id] ~= nil then return cache[book.id] end
    ensureBlocker()
    -- MWSE runs handlers filtered on this book before unfiltered ones (Astral Pocket's Nelas note
    -- updated the journal at new-game load), so the blocker also claims the event under this book's filter.
    local ev = (tes3.event and tes3.event.bookGetText) or "bookGetText"
    local filtered = event and event.register
        and pcall(event.register, ev, onBookGetText, { filter = book, priority = SCAN_PRIORITY })
    scanning = scanning + 1
    captured = nil
    local ok, raw = pcall(function()
        return book.text
    end)
    if captured ~= nil then raw = captured end
    scanning = scanning - 1
    if filtered then pcall(event.unregister, ev, onBookGetText, { filter = book, priority = SCAN_PRIORITY }) end
    if not ok then error(raw) end
    return remember(book, raw or "")
end

ensureBlocker()

return this
