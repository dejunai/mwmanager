-- Read books: a world book already read (on Book Worm's list, or carrying abot Tooltip's read-skill-book marker)
-- goes straight into the inventory like plain paper, through mwcriminal's take (ownership and theft kept). Hold the
-- open key to read it anyway. Notes and letters (scroll window, not enchanted) are added to Book Worm's list when
-- opened, since Book Worm only watches the book window. Plain paper never joins that list and never keeps the
-- "(Read)" suffix Book Worm adds (name, tooltip, inventory tile). Neither mod's files are edited.
local logInfo = require("suitelog").info
local config = require("mwpluginpatches.config")
local plainpaper = require("plainpaper")

local this = {}

local interop
local abotMarker            -- "*" prefix or suffix as abot Tooltip is set, or nil when it isn't installed
local currentBook

local function readList()
    local data = tes3.player and tes3.player.data.bookIndicator
    return data and data.booksRead
end

local function onList(list, id)
    for _, book in ipairs(list) do
        if book.id == id then return true end                   -- exact, as Book Worm compares
    end
    return false
end

function this.isRead(book)
    local list = readList()
    if list and onList(list, book.id) then return true end
    local name = book.name or ""
    if abotMarker == "prefix" then return name:sub(1, 1) == "*" end
    if abotMarker == "suffix" then return name:sub(-1) == "*" end
    return false
end

local function openKeyDown()
    local key = config.readBooksOpenKey
    return key and key.keyCode and tes3.worldController.inputController:isKeyDown(key.keyCode) or false
end

function this.onActivate(e)
    if e.activator ~= tes3.player then return end
    local ref = e.target
    local book = ref and ref.object
    -- a script may want the window (a note that starts a quest); a magic scroll is never "read"
    if not book or book.objectType ~= tes3.objectType.book or book.script or book.enchantment then return end
    if not this.isRead(book) or openKeyDown() then return end
    if interop.takeAsPaper(ref) then return false end           -- not allowed to take it now: it opens as usual
end

local function scrollMenuOpen()
    return tes3ui and tes3ui.findMenu and tes3ui.findMenu("MenuScroll") ~= nil
end

-- Book Worm's own format; either bookGetText or MenuScroll can arrive first
local function recordScroll(book)
    local list = readList()
    if not (book and list) or book.type ~= tes3.bookType.scroll or book.enchantment then return end
    if plainpaper.isBlankSheet(book) then return end            -- plain paper never joins the list
    if not onList(list, book.id) then
        table.insert(list, { id = book.id, name = book.name })
        logInfo("[mwpluginpatches] Read books: '%s' (%s) added to Book Worm's list.", tostring(book.name), tostring(book.id))
    end
end

-- A note counts as read when the scroll window shows it, not when its text is merely asked for (another mod's
-- preview or lookup fires bookGetText too). The text can be asked for just before the window opens or while it is
-- open: the book asked for last is kept for PENDING_SECONDS and recorded when MenuScroll opens. Menu mode ending
-- doesn't drop it (picking a note from the inventory closes that menu before the scroll window opens).
this.PENDING_SECONDS = 1
local pendingAt
local awaiting = false      -- the scroll window is open and its book isn't known yet: the next text asked for is it
                            -- (later ones, while it stays open, are other mods' lookups of other books)

function this.onBookGetText(e)
    if scrollMenuOpen() then
        if awaiting then
            awaiting = false
            recordScroll(e.book)
        end
        currentBook = nil
        return
    end
    currentBook, pendingAt = e.book, os.clock()
end

local function recordPending()
    if currentBook and pendingAt and os.clock() - pendingAt <= this.PENDING_SECONDS then
        awaiting = false
        recordScroll(currentBook)
    end
    currentBook = nil
end

function this.onScrollMenu()
    awaiting = true
    if currentBook then return recordPending() end
    if not (timer and timer.delayOneFrame) then return end
    timer.delayOneFrame(function()
        if currentBook then recordPending() end
    end)
end

-- drop trailing " (Read)" Book Worm appends; case and extra spaces allowed
local function stripReadSuffix(text)
    if type(text) ~= "string" then return text, false end
    local new = text:gsub("%s*%([Rr][Ee][Aa][Dd]%)%s*$", "")
    return new, new ~= text
end

local function stripElement(el)
    if not el then return end
    local new, changed = stripReadSuffix(el.text)
    if changed then el.text = new end
    for _, child in ipairs(el.children or {}) do
        stripElement(child)
    end
end

function this.stripPlainPaperName(book)
    if not (book and plainpaper.isBlankSheet(book)) then return end
    local new, changed = stripReadSuffix(book.name)
    if changed then book.name = new end
end

function this.cleanPlainPaper()
    local list = readList()
    if list then
        for i = #list, 1, -1 do
            local obj = tes3.getObject and tes3.getObject(list[i].id)
            if obj and plainpaper.isBlankSheet(obj) then
                table.remove(list, i)
            end
        end
    end
    if tes3.iterateObjects then
        for obj in tes3.iterateObjects(tes3.objectType.book) do
            this.stripPlainPaperName(obj)
        end
    end
end

function this.onTooltip(e)
    local book = e.object
    if not book or book.objectType ~= tes3.objectType.book or not plainpaper.isBlankSheet(book) then return end
    this.stripPlainPaperName(book)
    local tip = e.tooltip
    if not tip then return end
    local id = tes3ui and tes3ui.registerID and tes3ui.registerID("HelpMenu_name")
    local label = id and tip.findChild and tip:findChild(id)
    if label then
        local new, changed = stripReadSuffix(label.text)
        if changed then label.text = new end
    else
        stripElement(tip)
    end
end

function this.onTileUpdated(e)
    local book = e.item
    if not book or book.objectType ~= tes3.objectType.book or not plainpaper.isBlankSheet(book) then return end
    this.stripPlainPaperName(book)
    stripElement(e.element)
end

function this.init()
    if not config.enabled then return false end

    -- the (Read) exception is always on with the suite: leftover list entries and renamed names still get cleaned
    event.register(tes3.event.uiObjectTooltip or "uiObjectTooltip", this.onTooltip, { priority = -50 })
    event.register(tes3.event.itemTileUpdated or "itemTileUpdated", this.onTileUpdated)
    event.register(tes3.event.loaded or "loaded", this.cleanPlainPaper)

    if not config.readBooksTakeEnabled then return true end
    -- notes join Book Worm's list whether or not the take below can run
    event.register(tes3.event.bookGetText, this.onBookGetText, { priority = 1000 })
    event.register(tes3.event.uiActivated, this.onScrollMenu, { filter = "MenuScroll" })
    local ok, mod = pcall(require, "mwcriminal.interop")
    if not ok or type(mod) ~= "table" or type(mod.takeAsPaper) ~= "function" then
        mwse.log("[mwpluginpatches] Read books: mwcriminal's interop is missing, the take is off (notes still join the list).")
        return true
    end
    interop = mod
    -- shortcut: abot's prefix/suffix setting is read once, a change in its MCM counts after a restart
    if lfs.fileexists("Data Files/MWSE/mods/abot/Tooltip/main.lua") then
        local abot = mwse.loadConfig("abotTooltip") or {}
        if abot.prefixReadSkillBook ~= false then abotMarker = "prefix"
        elseif abot.suffixReadSkillBook then abotMarker = "suffix" end
    end
    event.register(tes3.event.activate, this.onActivate, { priority = 9400 })   -- before mwcriminal (9300)
    logInfo("[mwpluginpatches] Read books: a read book goes to the inventory without its window.")
    return true
end

return this
