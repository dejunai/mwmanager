local logInfo = require("suitelog").info
-- Dialogue and journal typo fixes, applied through infoGetText (and, for a journal quest, to the journal's pages
-- as they are shown, and to abot's Smart Journal All Quests hover): no plugin is edited.
-- The fixes are plain text, one per line:   plugin | topic | wrong text | right text
--   typos.txt beside this mod: the suite's own list (replaced when the suite is updated);
--   MWSE\config\mwpluginpatches_typos.txt: yours, made with these notes the first time, never shipped or
--   overwritten. The topic is the dialogue topic, greeting or service-refusal group, or the quest id of a
--   journal entry; * matches any. A fix only touches a line that still comes from that plugin and still holds
--   the wrong text exactly, so a mod update that fixes or rewrites the line leaves it alone.
-- Switched off with "Fix dialogue and journal typos" (Plugin Patches, Typos page, which also lists every known fix by
-- mod, read from these two files when the page opens). By MW Conflict Tools Team.

local config = require("mwpluginpatches.config")

local textFixes = {}

textFixes.SHIPPED = "Data Files\\MWSE\\mods\\mwsuite\\mwpluginpatches\\typos.txt"
textFixes.USER = "Data Files\\MWSE\\config\\mwpluginpatches_typos.txt"
textFixes.USER_NOTES = [[
# Your own dialogue and journal typo fixes, read by the suite's Plugin Patches (mwpluginpatches) at startup.
# One fix per line:   plugin | topic | wrong text | right text
#   plugin      the plugin the line comes from, e.g. Service_Requirements.esp
#   topic       its dialogue topic, greeting or service-refusal group (e.g. Service Refusal), or the quest id
#               of a journal entry; * for any
#   wrong text  the exact passage as the game shows it (case matters); keep it long enough to be unique
#   right text  what it should say
# Lines starting with # are notes. Restart the game after editing. The suite never overwrites this file.
# Example:
# Service_Requirements.esp | Service Refusal | obligated to server you | obligated to serve you
]]

local byPlugin = {}         -- plugin (lower case) -> { { topic (lower case or "*"), wrong, right } }
local count = 0
local dialogueCache = {}    -- topic (lower case) -> dialogue or false
local journalMissLogged = false

local function trim(s) return (s:gsub("^%s+", ""):gsub("%s+$", "")) end

--- adds every fix in `text` (the file format above); returns how many, and the line numbers it couldn't read
function textFixes.parse(text)
    local added, bad, n = 0, {}, 0
    for line in (text .. "\n"):gmatch("([^\n]*)\n") do
        n = n + 1
        local t = trim(line)
        if t ~= "" and t:sub(1, 1) ~= "#" then
            local plugin, topic, wrong, right = t:match("^([^|]+)|([^|]+)|([^|]+)|(.*)$")
            if plugin and trim(wrong) ~= "" then
                local key = trim(plugin):lower()
                byPlugin[key] = byPlugin[key] or {}
                table.insert(byPlugin[key], { trim(topic):lower(), trim(wrong), trim(right) })
                added = added + 1
            else
                bad[#bad + 1] = n
            end
        end
    end
    count = count + added
    return added, bad
end

local function readFile(path)
    local f = io.open(path, "rb")
    if not f then return nil end
    local text = f:read("*a")
    f:close()
    return text
end

--- (re)reads both lists; the user's file is created with its notes when it isn't there. Returns the count.
function textFixes.load()
    byPlugin, count, dialogueCache, journalMissLogged = {}, 0, {}, false
    for _, path in ipairs({ textFixes.SHIPPED, textFixes.USER }) do
        local text = readFile(path)
        if text == nil and path == textFixes.USER then
            local f = io.open(path, "wb")
            if f then f:write(textFixes.USER_NOTES); f:close() end
        elseif text then
            local _, bad = textFixes.parse(text)
            if #bad > 0 then
                mwse.log("[mwpluginpatches] typo fixes: %s: line(s) %s are not 'plugin | topic | wrong text | right "
                    .. "text'; left out", path, table.concat(bad, ", "))
            end
        end
    end
    return count
end

--- the fixes as the Typos page lists them, read from both files now (not kept): { plugin, topic, wrong, right,
--- yours } in file order, shipped list first. found is false when neither file could be read.
function textFixes.listEntries()
    local rows, found = {}, false
    for _, source in ipairs({ { textFixes.SHIPPED, false }, { textFixes.USER, true } }) do
        local text = readFile(source[1])
        if text then
            found = true
            for line in (text .. "\n"):gmatch("([^\n]*)\n") do
                local t = trim(line)
                if t ~= "" and t:sub(1, 1) ~= "#" then
                    local plugin, topic, wrong, right = t:match("^([^|]+)|([^|]+)|([^|]+)|(.*)$")
                    if plugin and trim(wrong) ~= "" then
                        rows[#rows + 1] = { trim(plugin), trim(topic), trim(wrong), trim(right), source[2] }
                    end
                end
            end
        end
    end
    return rows, found
end

--- listEntries() rows as suitelistpages rows { group = plugin, sub = topic, line = "wrong" -> "right" }, by plugin,
--- then topic, then wrong text. isActive(plugin lower case) -> false marks a plugin that is not in the load order.
function textFixes.pageRows(rows, isActive)
    local list, topicLabel = {}, {}
    for i, r in ipairs(rows) do
        local tkey = r[1]:lower() .. "\0" .. r[2]:lower()
        topicLabel[tkey] = topicLabel[tkey] or (r[2] == "*" and "Any topic" or r[2])
        list[i] = { plugin = r[1], tkey = tkey, wrong = r[3], right = r[4], yours = r[5], n = i }
    end
    table.sort(list, function(a, b)
        local ap, bp = a.plugin:lower(), b.plugin:lower()
        if ap ~= bp then return ap < bp end
        if a.tkey ~= b.tkey then return a.tkey < b.tkey end
        local aw, bw = a.wrong:lower(), b.wrong:lower()
        if aw ~= bw then return aw < bw end
        return a.n < b.n
    end)
    local out, groupName = {}, {}
    for _, e in ipairs(list) do
        local key = e.plugin:lower()
        if not groupName[key] then
            local suffix = ""
            if isActive and isActive(key) == false then suffix = " [Not detected]" end
            groupName[key] = e.plugin .. suffix
        end
        out[#out + 1] = {
            group = groupName[key],
            sub = topicLabel[e.tkey],
            line = string.format('"%s" -> "%s"%s', e.wrong, e.right, e.yours and "  (yours)" or ""),
        }
    end
    return out
end

--- changes when either list file does (the Typos page keeps what it read until then)
function textFixes.stamp()
    local parts = {}
    for _, path in ipairs({ textFixes.SHIPPED, textFixes.USER }) do
        local ok, attr = pcall(function() return lfs and lfs.attributes(path) end)
        parts[#parts + 1] = (ok and type(attr) == "table") and (tostring(attr.modification) .. ":" .. tostring(attr.size)) or "none"
    end
    return table.concat(parts, "|")
end

local function dialogueForTopic(topic)
    local cached = dialogueCache[topic]
    if cached == false then return nil end
    if cached ~= nil then return cached end
    if not (tes3 and tes3.findDialogue) then
        dialogueCache[topic] = false
        return nil
    end
    local d = tes3.findDialogue({ topic = topic })
    dialogueCache[topic] = d or false
    return d
end

-- For a journal quest, compare the info to that quest's infos by identity (info:findDialogue() can
-- miss a journal INFO). For a dialogue topic, keep the findDialogue() id.
function textFixes.infoBelongsToTopic(info, topic)
    if not info or not topic then return false end
    if topic == "*" then return true end
    local d = dialogueForTopic(topic)
    if d and tes3.dialogueType and d.type == tes3.dialogueType.journal then
        if d.info then
            for _, inf in ipairs(d.info) do
                if inf == info then return true end
            end
        end
        if d.getJournalInfo and info.journalIndex then
            local ok, inf = pcall(function() return d:getJournalInfo(info.journalIndex) end)
            if ok and inf == info then return true end
        end
        return false
    end
    local found = info.findDialogue and info:findDialogue()
    local id = found and found.id and found.id:lower() or ""
    return id == topic
end

function textFixes.onInfoGetText(e)
    local info = e.info
    local mod = info and info.sourceMod
    local list = mod and byPlugin[mod:lower()]
    if not list then return end
    local topic, text, changed
    for _, fix in ipairs(list) do
        local apply
        if fix[1] == "*" then
            apply = true
        else
            local d = dialogueForTopic(fix[1])
            if d and tes3.dialogueType and d.type == tes3.dialogueType.journal then
                apply = textFixes.infoBelongsToTopic(info, fix[1])
                if not apply and not journalMissLogged then
                    text = text or e.text or (e.loadOriginalText and e:loadOriginalText())
                    if text and text:find(fix[2], 1, true) then
                        journalMissLogged = true
                        mwse.log("[mwpluginpatches] typo fixes: journal topic '%s' did not match this info (plugin %s); first miss",
                            fix[1], mod)
                    end
                end
            else
                if topic == nil then
                    local found = info.findDialogue and info:findDialogue()
                    topic = found and found.id and found.id:lower() or ""
                end
                apply = (fix[1] == topic)
            end
        end
        if apply then
            text = text or e.text or e:loadOriginalText()
            local s, f = text:find(fix[2], 1, true)
            if s then
                text = text:sub(1, s - 1) .. fix[3] .. text:sub(f + 1)
                changed = true
            end
        end
    end
    if changed then e.text = text end
end

-- The journal book shows the journal text the game stored when each entry was added, not the info's text, so
-- infoGetText never reaches it: fixes for a journal quest are also applied to the journal's pages as they are
-- shown. Only the part that differs is replaced, and a link's @ or #, or a wrap's space or newline, may stand
-- around words.
local journalFixes = {}     -- { pattern with two position captures around the wrong part, right part }
local journalSwaps = {}     -- the same, plus [3] = when(): applied only while it returns true (textFixes.addJournalSwap)

local function loose(s)     -- s as a pattern, letting @, #, or whitespace stand between any two characters
    return (s:gsub(".", function(c)
        if c:match("%s") then
            return "%s*"
        end
        return (c:gsub("%p", "%%%0")) .. "[@#%s]*"
    end))
end

function textFixes.journalPattern(wrong, right)
    local p = 0
    while p < #wrong and p < #right and wrong:byte(p + 1) == right:byte(p + 1) do p = p + 1 end
    local s = 0
    while s < #wrong - p and s < #right - p and wrong:byte(#wrong - s) == right:byte(#right - s) do s = s + 1 end
    local pat = loose(wrong:sub(1, p)) .. "()" .. loose(wrong:sub(p + 1, #wrong - s)) .. "()"
        .. loose(wrong:sub(#wrong - s + 1))
    return { pat, right:sub(p + 1, #right - s) }
end

function textFixes.fixJournalText(text)
    local changed = false
    local function apply(jf)
        local a, _b, p1, p2 = text:find(jf[1])
        if a then
            text = text:sub(1, p1 - 1) .. jf[2] .. text:sub(p2)
            changed = true
        end
    end
    for _, jf in ipairs(journalFixes) do apply(jf) end
    for _, jf in ipairs(journalSwaps) do
        local ok, on = pcall(jf[3])
        if ok and on then apply(jf) end
    end
    return changed and text or nil
end

-- abot's Smart Journal All Quests hover (getHint) reads info.text and caches the built string in
-- questsByName[...].hint, so a typo can stick after the first hover. After its 'help' handler, the
-- tooltip label is rewritten from the same journal typo list, on every hover, to work around that cache.
-- Smart Journal's files are not edited; if it is absent, the wrap finds no help handlers and does nothing.
function textFixes.afterQuestHelp()
    if not tes3ui or type(tes3ui.findHelpLayerMenu) ~= "function" then return end
    local help = tes3ui.findHelpLayerMenu("HelpMenu")
    if not help then return end
    local changed = false
    local function walk(el)
        if el and type(el.text) == "string" then
            local fixed = textFixes.fixJournalText(el.text)
            if fixed then
                el.text = fixed
                changed = true
            end
        end
        for _, child in ipairs(el.children or {}) do
            walk(child)
        end
    end
    walk(help)
    if changed and help.updateLayout then
        help:updateLayout()
    end
end

local idPages, idHypertext, idBookmark, idScroll, idPane
local updating = false
local WRAP = "mwpp_tfh"

local function wrapQuestRows(menu)
    if not menu or not menu.findChild then return end
    local bookmark = menu:findChild(idBookmark)
    if not bookmark then return end
    local scroll = bookmark.findChild and bookmark:findChild(idScroll)
    local pane = scroll and scroll.findChild and scroll:findChild(idPane)
    if not pane and bookmark.findChild then
        pane = bookmark:findChild(idPane)
    end
    for _, el in ipairs(pane and pane.children or {}) do
        local dialog = el.getPropertyObject and el:getPropertyObject("PartHyperText_dialog")
        local already = el.getPropertyBool and el:getPropertyBool(WRAP)
        if dialog and not already then
            if el.setPropertyBool then el:setPropertyBool(WRAP, true) end
            if el.registerAfter then el:registerAfter("help", textFixes.afterQuestHelp) end
        end
    end
end

local function onJournalUpdate(e)
    local menu = e.source:getTopLevelMenu()
    local changed = false
    for _, id in ipairs(idPages) do
        local page = menu:findChild(id)
        for _, el in ipairs(page and page.children or {}) do
            if el.id == idHypertext and el.text then
                local fixed = textFixes.fixJournalText(el.text)
                if fixed then
                    el.text = fixed
                    changed = true
                end
            end
        end
    end
    -- Layout the pages only, not the journal menu, so vanilla and Smart Journal are not run again
    -- (their update would restore the stored typo). The re-entry guard covers a nested update.
    if changed and not updating then
        updating = true
        for _, id in ipairs(idPages) do
            local page = menu:findChild(id)
            if page and page.updateLayout then
                page:updateLayout()
            end
        end
        updating = false
    end
    wrapQuestRows(menu)
end

local function onJournalMenu(e)
    if e.newlyCreated then
        e.element:registerAfter("update", onJournalUpdate)
        -- Rows are tagged when All Quests is shown; wrap on mouseOver so 'help' is hooked before the tooltip.
        local bookmark = e.element.findChild and e.element:findChild(idBookmark)
        if bookmark and bookmark.registerAfter then
            bookmark:registerAfter("mouseOver", function()
                wrapQuestRows(e.element)
            end)
        end
    end
    wrapQuestRows(e.element)
end

local function buildJournalFixes()
    journalFixes = {}
    local active = {}
    for _, m in ipairs(tes3.getModList()) do active[m:lower()] = true end
    for plugin, list in pairs(byPlugin) do
        if active[plugin] then
            for _, fix in ipairs(list) do
                local d = fix[1] ~= "*" and tes3.findDialogue({ topic = fix[1] })
                if d and d.type == tes3.dialogueType.journal then
                    journalFixes[#journalFixes + 1] = textFixes.journalPattern(fix[2], fix[3])
                end
            end
        end
    end
    return #journalFixes
end

local journalHooked = false

-- The journal book hook (pages rewritten as they are shown), registered once for typo fixes and swaps alike.
local function hookJournal()
    if journalHooked then return end
    journalHooked = true
    idPages = { tes3ui.registerID("MenuBook_page_1"), tes3ui.registerID("MenuBook_page_2") }
    idHypertext = tes3ui.registerID("MenuBook_hypertext")
    idBookmark = tes3ui.registerID("MenuJournal_bookmark")
    idScroll = tes3ui.registerID("MenuJournal_topicscroll")
    idPane = tes3ui.registerID("PartScrollPane_pane")
    event.register("uiActivated", onJournalMenu, { filter = "MenuJournal" })
end

--- A journal text replaced in the journal book (and Smart Journal's hover) only while when() returns true: the
--- quest stage and the stored entry are not changed, the text is swapped each time the pages are drawn. Works
--- with typo fixes switched off.
function textFixes.addJournalSwap(wrong, right, when)
    local jf = textFixes.journalPattern(wrong, right)
    jf[3] = when
    journalSwaps[#journalSwaps + 1] = jf
    hookJournal()
end

function textFixes.init()
    if config.textFixesEnabled == false then return false end
    local n = textFixes.load()
    event.register("infoGetText", textFixes.onInfoGetText)
    local j = buildJournalFixes()
    if j > 0 then
        hookJournal()
    end
    logInfo("[mwpluginpatches] typo fixes: %d loaded (typos.txt, and yours in MWSE\\config\\mwpluginpatches_typos.txt), %d for the journal book", n, j)
    return true
end

return textFixes
