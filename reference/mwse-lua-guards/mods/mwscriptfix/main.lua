--[[
    mwscriptfix - the MWSE side of mwdialog_check --scriptfix.

    --scriptfix rewrites the scripts that started a sound only while GetSoundPlaying said it wasn't playing (this
    engine answers 0 for object sounds, so they restarted it every frame) into 'mwdialog_check - MWScriptFix.esp':
    each loop now starts once and keeps a flag (mwsfOn<n>), each one-shot a timer (mwsfT<n>). This helper does the
    two things MWScript can't:
      * on every game load (and a new game) it bumps the MWSF_Epoch global, so each patched script re-arms once:
        nothing it started survives a load;
      * in flag mode, when a reference with a patched script becomes active again (its cell loads), it zeroes that
        script's loop flags, so the loop the engine stopped when the cell unloaded starts again.
      * player-targeted loops (repairs that say "on player", e.g. TawernAmbient01 on the player in an inn): if that
        loop is already playing on the player, the flag is left set (or set back to 1) so the script does not start a
        second copy. On a game load, a player-targeted loop that is already playing is stopped, then MWSF_Epoch is
        bumped, so the script re-arms and starts one fresh copy.
    Which scripts and flags: Data Files\MWSE\config\mwscriptfix_data.json, written by --scriptfix.
    Idle (nothing registered) when the patch isn't active. It never blocks a sound and saves nothing of its own.

    The MCM's third tab, Conditionals, lists MWSE\config\mwconditionals_data.json: scripts whose elseif was
    rewritten to if, an elseif after an endif that is reported only, and scripts left as they are. That file is
    read only when the tab is opened. By MW Conflict Tools Team.
]]
local suiteScript = require("suitescript")

local logInfo = require("suitelog").info

local PATCH = "mwdialog_check - MWScriptFix.esp"
local flagsByScript = {}
local flagsByRawId = {}                          -- script id as spelled -> its loop flags, or false
local errors = 0
local PAGE_SIZE = 100
-- the bullet only, ASCII: the indent is the label's left border (styleSoundList). The game's fonts draw a UTF-8
-- no-break space's lead byte as a letter, so no NBSPs.
local SOUND_INDENT = "- "
-- tes3ui font 1 is Century Gothic, distinct from font 0 (Magic Cards) used for body Info text
local HEADER_FONT = 1

local function guarded(fn)
    return function(e)
        local ok, err = pcall(fn, e)
        if not ok then
            errors = errors + 1
            if errors == 1 then mwse.log("[mwscriptfix] error (ignored): %s", tostring(err)) end
        end
    end
end

-- script id (lower) -> { flag name -> sound id (lower) } for loops repaired as "on player"
local playerSoundsByScript = {}

-- "loop: tawernambient01 (on player)" -> "tawernambient01"
local function playerSoundFromRepair(text)
    if type(text) ~= "string" then return nil end
    local sound = text:match("^[Ll]oop:%s*(.-)%s*%([Oo]n [Pp]layer%)%s*$")
    if sound and sound ~= "" then return sound:lower() end
    return nil
end

local function playingOnPlayer(soundId)
    local player = tes3.player
    if not player or type(soundId) ~= "string" then return false end
    local snd = soundId
    if tes3.getSound then
        local ok, obj = pcall(tes3.getSound, soundId)
        if ok and obj then snd = obj end
    end
    local ok, playing = pcall(tes3.getSoundPlaying, { sound = snd, reference = player })
    return ok and playing == true
end

-- stop player-targeted loops that are already playing (before a load re-arm starts a fresh copy)
local function stopPlayerTargetedLoops()
    local player = tes3.player
    if not player or not tes3.removeSound then return end
    local seen = {}
    for _, sounds in pairs(playerSoundsByScript) do
        for _, soundId in pairs(sounds) do
            if not seen[soundId] then
                seen[soundId] = true
                if playingOnPlayer(soundId) then
                    pcall(tes3.removeSound, { sound = soundId, reference = player })
                end
            end
        end
    end
end

local function onLoaded()
    local epoch = tes3.findGlobal("MWSF_Epoch")
    if not epoch then return end
    -- a script may already have started a player-targeted loop before this runs; stop it, then
    -- bump the epoch so the script re-arms and starts one copy
    stopPlayerTargetedLoops()
    epoch.value = (epoch.value % 32000) + 1
end

local function onReferenceActivated(e)
    local ref = e.reference
    local script = ref and ref.object and ref.object.script
    if not script then return end
    local sid = script.id
    local flags = flagsByRawId[sid]              -- by the id as the game spells it: lowered once per script, not per activation
    if flags == nil then
        flags = flagsByScript[sid:lower()] or false
        flagsByRawId[sid] = flags
    end
    if not flags then return end
    local context = suiteScript.context(ref)     -- nil until the reference's script has run with variables
    if not context then return end
    local sounds = playerSoundsByScript[sid:lower()]
    local changed = false
    for _, name in ipairs(flags) do
        local soundId = sounds and sounds[name]
        if soundId and playingOnPlayer(soundId) then
            if context[name] ~= 1 then
                context[name] = 1                -- already playing: keep the flag set so the script does not start another copy
                changed = true
            end
        elseif context[name] ~= 0 then
            context[name] = 0
            changed = true
        end
    end
    if changed then ref.modified = true end
end

local function start()
    if not tes3.findGlobal("MWSF_Epoch") then
        logInfo("[mwscriptfix] idle: %s is not active", PATCH)
        return
    end
    flagsByRawId = {}
    playerSoundsByScript = {}
    local ok, data = pcall(mwse.loadConfig, "mwscriptfix_data")
    local count = 0
    if ok and type(data) == "table" and data.version == 1 and type(data.scripts) == "table" then
        for id, info in pairs(data.scripts) do
            if type(id) == "string" and type(info) == "table" and type(info.loopFlags) == "table" and #info.loopFlags > 0 then
                flagsByScript[id:lower()] = info.loopFlags
                count = count + 1
                -- loopFlags holds one flag per "loop: ..." repair, in the same order: the n-th loop repair
                -- (on the player or not) owns the n-th flag
                local map, fi = {}, 0
                for _, repair in ipairs(type(info.repairs) == "table" and info.repairs or {}) do
                    if type(repair) == "string" and repair:match("^[Ll]oop:") then
                        fi = fi + 1
                        local soundId = playerSoundFromRepair(repair)
                        if soundId and info.loopFlags[fi] then map[info.loopFlags[fi]] = soundId end
                    end
                end
                if next(map) then playerSoundsByScript[id:lower()] = map end
            end
        end
    else
        logInfo("[mwscriptfix] mwscriptfix_data.json missing or unreadable: loops re-arm on loads only")
    end
    event.register(tes3.event.loaded, guarded(onLoaded))
    if count > 0 and not (type(data) == "table" and data.loopMode == "restart") then
        event.register(tes3.event.referenceActivated, guarded(onReferenceActivated))
    end
    logInfo("[mwscriptfix] ready: %d script(s) with loop flags", count)
end

event.register(tes3.event.initialized, start)

-- page the long repaired-script list: 100 script entries at a time (headers do not count), Previous / Next, "Page X of Y"
local function paginate(total, page, size)
    size = size or PAGE_SIZE
    total = tonumber(total) or 0
    if total < 0 then total = 0 end
    local pages = 1
    if total > 0 then pages = math.ceil(total / size) end
    page = math.floor(tonumber(page) or 1)
    if page < 1 then page = 1 end
    if page > pages then page = pages end
    local first, last = 0, 0
    if total > 0 then
        first = (page - 1) * size + 1
        last = math.min(total, page * size)
    end
    return {
        page = page,
        pages = pages,
        first = first,
        last = last,
        total = total,
        hasPrev = page > 1,
        hasNext = page < pages,
        label = string.format("Page %d of %d", page, pages),
    }
end

-- the MCM's tabs, one per kind of repair: which of a script's repairs (the strings --scriptfix writes) it shows
local KINDS = {
    { label = "Sound Fix", keep = function(r) return not r:find("AddItem/RemoveItem", 1, true) end,
      intro = "These scripts used to restart their sound every frame; %s keeps their own state instead." },
    { label = "Recursion Loop: Add/Remove Item", keep = function(r) return r:find("AddItem/RemoveItem", 1, true) ~= nil end,
      intro = "These scripts named their own object in AddItem/RemoveItem. On a container that had no instance of "
          .. "its own yet, the engine added to every copy of it, found the same container again and ran out of stack "
          .. "(a crash); %s makes the line act on the running object instead." },
}

-- keep(repair) -> true for the repairs to show; a script with none of them is left out (nil: all)
local function collectEntries(data, keep)
    local byPlugin, plugins, entries = {}, {}, {}
    for id, info in pairs(data.scripts) do
        local list = {}
        for _, r in ipairs(type(info) == "table" and type(info.repairs) == "table" and info.repairs or {}) do
            if not keep or keep(tostring(r)) then list[#list + 1] = tostring(r) end
        end
        if not keep or #list > 0 then
            local owner = type(info) == "table" and info.owner or "?"
            if not byPlugin[owner] then byPlugin[owner] = {}; plugins[#plugins + 1] = owner end
            local repairs = table.concat(list, "; ")
            table.insert(byPlugin[owner], id .. (repairs ~= "" and ("  -  " .. repairs) or ""))
        end
    end
    table.sort(plugins, function(a, b) return a:lower() < b:lower() end)
    for _, owner in ipairs(plugins) do
        table.sort(byPlugin[owner])
        for _, line in ipairs(byPlugin[owner]) do
            entries[#entries + 1] = { owner = owner, line = line }
        end
    end
    return entries, plugins
end

local function pluginCounts(entries)
    local n = {}
    for _, e in ipairs(entries) do
        n[e.owner] = (n[e.owner] or 0) + 1
    end
    return n
end

-- one group per plugin visible on this page; headers do not count toward PAGE_SIZE
-- a plugin that started on an earlier page repeats its title as "Name (cont.)"
local function pageGroups(entries, nav)
    local groups, counts = {}, pluginCounts(entries)
    if nav.total == 0 or nav.first == 0 then return groups end
    local current
    for i = nav.first, nav.last do
        local e = entries[i]
        if not current or current.owner ~= e.owner then
            local continued = i > 1 and entries[i - 1].owner == e.owner
            current = {
                owner = e.owner,
                continued = continued and true or false,
                title = continued and (e.owner .. " (cont.)")
                    or string.format("%s (%d)", e.owner, counts[e.owner] or 0),
                lines = {},
            }
            groups[#groups + 1] = current
        end
        current.lines[#current.lines + 1] = SOUND_INDENT .. e.line
    end
    return groups
end

local function formatPageText(entries, nav)
    local groups = pageGroups(entries, nav)
    local parts = {}
    for i, g in ipairs(groups) do
        if i > 1 then parts[#parts + 1] = "" end
        parts[#parts + 1] = g.title
        for _, line in ipairs(g.lines) do
            parts[#parts + 1] = line
        end
    end
    return table.concat(parts, "\n")
end

local function setInfoText(comp, text)
    if not comp then return end
    comp.text = text
    local el = comp.elements and comp.elements.info
    if el then
        el.text = text
        pcall(function()
            local menu = el.getTopLevelMenu and el:getTopLevelMenu()
            if menu and menu.updateLayout then menu:updateLayout() end
        end)
    end
end

local function setButtonOn(btn, on)
    if not btn then return end
    if on then
        pcall(function() if btn.enable then btn:enable() end end)
    else
        pcall(function() if btn.disable then btn:disable() end end)
    end
end

local function styleHeader(self)
    local label = self.elements and self.elements.label
    if not label then return end
    pcall(function()
        -- Category:enable already uses headerColor; set it again after a rebuild, and use font 1
        if tes3ui and tes3ui.getPalette then
            local pal = tes3.palette and tes3.palette.headerColor or "header_color"
            label.color = tes3ui.getPalette(pal)
        end
        label.font = HEADER_FONT
    end)
end

local function styleSoundList(self)
    local el = self.elements and self.elements.info
    if not el then return end
    -- the indent: a left border (the text itself is ASCII, bullet only)
    el.borderLeft = 16
    el.wrapText = true
end

local function destroyChildren(box)
    if not (box and box.children) then return end
    for i = #box.children, 1, -1 do
        local child = box.children[i]
        if child and child.destroy then pcall(function() child:destroy() end) end
    end
end

-- a read-only MCM page: the scripts the patch repaired, by plugin (nothing to set)
-- Plugin names are MCM Category headers again (headerColor + font 1), as they were before paging,
-- so they stay distinct from the body Info used for the sound/script lines.
local function addPage(template, data, kind)
    local page = template:createPage({ label = kind.label })
    local entries, plugins = collectEntries(data, kind.keep)
    local total = #entries
    local currentPage = 1
    local pageInfo, prevBtn, nextBtn, listHost

    local function nav()
        return paginate(total, currentPage, PAGE_SIZE)
    end

    local function apply()
        local n = nav()
        currentPage = n.page
        setInfoText(pageInfo, n.label)
        setButtonOn(prevBtn, n.hasPrev)
        setButtonOn(nextBtn, n.hasNext)
        if not listHost then return end
        local box = listHost.elements and listHost.elements.subcomponentsContainer
        destroyChildren(box)
        listHost.components = {}
        local groups = pageGroups(entries, n)
        for i, g in ipairs(groups) do
            local cat = listHost:createCategory({
                label = g.title,
                postCreate = styleHeader,
            })
            local text = table.concat(g.lines, "\n")
            if i < #groups then text = text .. "\n" end   -- blank line before the next mod header, not after the last
            cat:createInfo({ text = text, postCreate = styleSoundList })
            if box then pcall(function() cat:create(box) end) end
        end
        pcall(function()
            local root = box or (listHost.elements and listHost.elements.outerContainer)
            local menu = root and root.getTopLevelMenu and root:getTopLevelMenu()
            if menu and menu.updateLayout then menu:updateLayout() end
        end)
    end

    page:createInfo({ text = string.format("%d script(s) in %d plugin(s), built %s. " .. kind.intro .. " %s", total,
        #plugins, tostring(data.built or "?"), PATCH,
        tes3.findGlobal("MWSF_Epoch") and "The patch is active." or "The patch is NOT active in this game.") })
    pageInfo = page:createInfo({ text = nav().label })
    prevBtn = page:createButton({
        buttonText = "Previous",
        description = "Go back one page of repaired scripts (up to 100 per page). Available after page one.",
        callback = function()
            if currentPage > 1 then currentPage = currentPage - 1; apply() end
        end,
    })
    nextBtn = page:createButton({
        buttonText = "Next",
        description = "Show the next 100 repaired scripts. Disabled on the last page.",
        callback = function()
            local n = nav()
            if currentPage < n.pages then currentPage = currentPage + 1; apply() end
        end,
    })
    -- unlabeled host: each visible plugin is a Category (header font/color) with the sound lines under it
    listHost = page:createCategory({
        postCreate = function() apply() end,
    })
    apply()
end


-- "line 32" or "lines 12, 40" (1-based source lines, already ascending)
local function formatConditionalLines(lines)
    local nums = {}
    if type(lines) == "table" then
        for _, n in ipairs(lines) do
            local v = tonumber(n)
            if v then nums[#nums + 1] = tostring(math.floor(v)) end
        end
    end
    if #nums == 0 then
        return "line ?"
    elseif #nums == 1 then
        return "line " .. nums[1]
    end
    return "lines " .. table.concat(nums, ", ")
end

-- "ScriptId (Plugin.esp)  -  line N: why" (ASCII spaces only; the plugin after the script)
local function formatConditionalRow(entry)
    entry = type(entry) == "table" and entry or {}
    local script = (type(entry.script) == "string" and entry.script ~= "") and entry.script or "?"
    local plugin = (type(entry.plugin) == "string" and entry.plugin ~= "") and entry.plugin or "?"
    local why = type(entry.why) == "string" and entry.why or ""
    return string.format("%s (%s)  -  %s: %s", script, plugin, formatConditionalLines(entry.lines), why)
end

-- Fixed, then Reported, then Left as is; each section keeps the file's order (not grouped by plugin)
-- An older file with no reported key is treated as an empty Reported section.
local function collectConditionalEntries(data)
    local out = {}
    local function add(section, list)
        if type(list) ~= "table" then return end
        for _, entry in ipairs(list) do
            if type(entry) == "table" then
                out[#out + 1] = { group = section, line = formatConditionalRow(entry) }
            end
        end
    end
    if type(data) == "table" then
        add("Fixed", data.fixed)
        add("Reported", data.reported)
        add("Left as is", data.left)
    end
    return out
end

local function countConditionalList(list)
    local n = 0
    if type(list) == "table" then
        for _ in ipairs(list) do n = n + 1 end
    end
    return n
end

-- read-only Conditionals tab; the data file is read only when the tab is opened
local function addConditionalsPage(template)
    local okList, listPages = pcall(require, "suitelistpages")
    if not okList then
        mwse.log("[mwscriptfix] the Conditionals list page is unavailable: %s", tostring(listPages))
        return
    end
    listPages.createListPage(template, {
        label = "Conditionals",
        configName = "mwconditionals_data",
        noun = "scripts",
        entries = collectConditionalEntries,
        summary = function(data)
            local counts = type(data.counts) == "table" and data.counts or {}
            local fixed = tonumber(counts.fixed) or countConditionalList(data.fixed)
            local reported = tonumber(counts.reported) or countConditionalList(data.reported)
            local left = tonumber(counts.left) or countConditionalList(data.left)
            return string.format("%d script(s) fixed, %d reported, %d left as is, listed %s. --scriptfix changes an "
                .. "elseif to if only when that elseif opens a conditional; an elseif that follows an endif is "
                .. "reported only and is not rewritten.",
                fixed, reported, left, tostring(data.generated or "?"))
        end,
        missing = "There is no MWSE\\config\\mwconditionals_data.json yet. Run conflict-tools --fix "
            .. "(or --scriptfix) to write it, and this page lists the scripts it fixed, reported or left as is.",
        empty = "mwconditionals_data.json lists no scripts: nothing was fixed, reported or left as is.",
    })
end

local function registerMcm()
    local template = mwse.mcm.createTemplate({ name = "MW Suite: Script Fix" })
    local ok, data = pcall(mwse.loadConfig, "mwscriptfix_data")
    if ok and type(data) == "table" and type(data.scripts) == "table" then
        for _, kind in ipairs(KINDS) do addPage(template, data, kind) end
    else
        for _, kind in ipairs(KINDS) do
            template:createPage({ label = kind.label }):createInfo({ text = "No scripts are repaired yet. "
                .. "mwdialog_check --scriptfix (or --fix) builds " .. PATCH
                .. ", and these pages list what it repaired." })
        end
    end
    addConditionalsPage(template)
    template:register()
end

event.register(tes3.event.modConfigReady, registerMcm)

return {
    onLoaded = onLoaded,
    onReferenceActivated = onReferenceActivated,
    flagsByScript = flagsByScript,
    playerSoundsByScript = function() return playerSoundsByScript end,
    PAGE_SIZE = PAGE_SIZE,
    HEADER_FONT = HEADER_FONT,
    SOUND_INDENT = SOUND_INDENT,
    paginate = paginate,
    collectEntries = collectEntries,
    KINDS = KINDS,
    pageGroups = pageGroups,
    formatPageText = formatPageText,
    formatConditionalLines = formatConditionalLines,
    formatConditionalRow = formatConditionalRow,
    collectConditionalEntries = collectConditionalEntries,
}
