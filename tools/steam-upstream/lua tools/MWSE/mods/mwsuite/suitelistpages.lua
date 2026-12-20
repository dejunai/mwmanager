--[[
    suitelistpages - a read-only Mod Config page that lists a --cell-conflicts data file (credit: MW Conflict Tools Team).

    mwfloatfix, mwcollide, mwperformers and mwstranded each add one: the objects their MWSE\config\<name>.json lists, grouped as
        Plugin.esp (objects)                     <- header (header colour, font 1), the plugin that placed them
            - Cell name (objects)                <- bulleted, indented
                  object id  -  why  [x, y, z]   <- indented further, no bullet
    or, with byCell (mwperformers), the cell as the header and each object bulleted under it.
    mwscriptfix's Conditionals tab passes entries(): Fixed, Reported and Left as is as the headers, one
        script row under them (not grouped by plugin).
    Indents are label borders and every string is ASCII (the game's fonts can't draw a no-break space).
    100 objects to a page (headers don't count), Previous / Next and "Page X of Y", as on mwscriptfix's page.
    A group or cell that runs on from the page before repeats its line as "Name (cont.)".

    The file is read only when the page is opened, never while playing, and the result is kept: opening the
    page again costs one file-attribute check (it is read again only if mwdialog_check rewrote it).
    It is not a mod of its own (no main.lua): the suite root main.lua puts this folder on package.path.

    createEntryPage is the editable kind: a list the player adds to in game (a hide key, a blacklist key) shown as
    the standard exclusions page. Listed entries are on the left; a click takes one off (it moves right) or, for one
    taken off this session, puts it back.
]]

local M = {}

M.PAGE_SIZE = 100
-- ASCII only: Morrowind's fonts draw the lead byte of a UTF-8 character (a no-break space's C2) as a letter.
-- Indents are each label's own left border (borderLeft), not characters.
M.BULLET = "- "
M.SUB_BORDER = 16                  -- the bulleted second level (cells; performers under their cell)
M.ITEM_BORDER = 40                 -- objects under a cell, no bullet
M.HEADER_FONT = 1                  -- as mwscriptfix: plugin headers in font 1 and the header colour

-- Page X of Y for `total` objects, `size` to a page (page clamped to 1..pages)
function M.paginate(total, page, size)
    size = size or M.PAGE_SIZE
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
        page = page, pages = pages, first = first, last = last, total = total,
        hasPrev = page > 1, hasNext = page < pages,
        label = string.format("Page %d of %d", page, pages),
    }
end

local function lower(s) return string.lower(tostring(s or "")) end

-- cells: { cellKey = { { id =, pos =, from =, ... }, ... } } -> entries, sorted, each { group, sub, line, n }:
--   by plugin (default): group = the plugin, sub = the cell's display name
--   byCell:              group = the cell's display name, sub = nil (the plugin goes in the line)
-- plus how many plugins and how many cells. describe(e, cellKey, cellList) -> the object's line;
-- cellName(key) -> the cell's display name (both optional)
function M.collect(cells, describe, cellName, byCell)
    local entries, mods, cellSet = {}, {}, {}
    if type(cells) ~= "table" then return entries, 0, 0 end
    local names = {}
    for key, list in pairs(cells) do
        if type(key) == "string" and type(list) == "table" then
            local name = names[key]
            if not name then
                local ok, n = true, key
                if cellName then ok, n = pcall(cellName, key) end
                name = (ok and type(n) == "string" and n ~= "") and n or key
                names[key] = name
            end
            for _, e in ipairs(list) do
                if type(e) == "table" and type(e.id) == "string" then
                    local mod = (type(e.from) == "string" and e.from ~= "") and e.from or "(unknown plugin)"
                    local ok, line = true, e.id
                    if describe then ok, line = pcall(describe, e, key, list) end
                    if not ok or type(line) ~= "string" or line == "" then line = e.id end
                    local n = #entries + 1
                    if byCell then
                        entries[n] = { group = name, line = line, n = n }
                    else
                        entries[n] = { group = mod, sub = name, line = line, n = n }
                    end
                    mods[lower(mod)] = true
                    cellSet[lower(key)] = true
                end
            end
        end
    end
    table.sort(entries, function(a, b)
        local ag, bg = lower(a.group), lower(b.group)
        if ag ~= bg then return ag < bg end
        local as, bs = lower(a.sub), lower(b.sub)
        if as ~= bs then return as < bs end
        local al, bl = lower(a.line), lower(b.line)
        if al ~= bl then return al < bl end
        return a.n < b.n
    end)
    local nMods, nCells = 0, 0
    for _ in pairs(mods) do nMods = nMods + 1 end
    for _ in pairs(cellSet) do nCells = nCells + 1 end
    return entries, nMods, nCells
end

local function counts(entries)
    local byGroup, bySub = {}, {}
    for _, e in ipairs(entries) do
        byGroup[e.group] = (byGroup[e.group] or 0) + 1
        if e.sub then
            local k = e.group .. "\0" .. e.sub
            bySub[k] = (bySub[k] or 0) + 1
        end
    end
    return byGroup, bySub
end
M.counts = counts

-- the groups on one page: { group, title, continued, blocks }. A group's header is its title; its blocks are
--   { kind = "sub", text = "- Cell (n)" }      bulleted, at SUB_BORDER
--   { kind = "items", lines = { ... } }        no bullet, at ITEM_BORDER (under a sub), or
--   { kind = "bullets", lines = { "- ..." } }  bulleted, at SUB_BORDER (byCell: the group has no subs)
-- Headers don't count toward the page size; one that runs on from the page before says "(cont.)".
function M.pageGroups(entries, nav)
    local groups = {}
    if nav.total == 0 or nav.first == 0 then return groups end
    local byGroup, bySub = entries.byGroup, entries.bySub
    if not byGroup then byGroup, bySub = counts(entries) end
    local current, lastSub, block
    for i = nav.first, nav.last do
        local e = entries[i]
        local prev = entries[i - 1]
        if not current or current.group ~= e.group then
            local continued = prev ~= nil and prev.group == e.group
            current = {
                group = e.group,
                continued = continued,
                title = continued and (e.group .. " (cont.)") or string.format("%s (%d)", e.group, byGroup[e.group] or 0),
                blocks = {},
            }
            groups[#groups + 1] = current
            lastSub, block = nil, nil
        end
        if e.sub then
            if lastSub ~= e.sub then
                local continued = prev ~= nil and prev.group == e.group and prev.sub == e.sub
                current.blocks[#current.blocks + 1] = { kind = "sub", text = M.BULLET .. (continued
                    and (e.sub .. " (cont.)") or string.format("%s (%d)", e.sub, bySub[e.group .. "\0" .. e.sub] or 0)) }
                block = { kind = "items", lines = {} }
                current.blocks[#current.blocks + 1] = block
                lastSub = e.sub
            end
            block.lines[#block.lines + 1] = e.line
        else
            if not block then
                block = { kind = "bullets", lines = {} }
                current.blocks[#current.blocks + 1] = block
            end
            block.lines[#block.lines + 1] = M.BULLET .. e.line
        end
    end
    return groups
end

-- the page as plain text (tests, logs): ASCII spaces stand in for the label borders
function M.formatPageText(entries, nav)
    local parts = {}
    for i, g in ipairs(M.pageGroups(entries, nav)) do
        if i > 1 then parts[#parts + 1] = "" end
        parts[#parts + 1] = g.title
        for _, b in ipairs(g.blocks) do
            if b.kind == "sub" then
                parts[#parts + 1] = "  " .. b.text
            else
                local pad = b.kind == "items" and "      " or "  "
                for _, line in ipairs(b.lines) do parts[#parts + 1] = pad .. line end
            end
        end
    end
    return table.concat(parts, "\n")
end

-- names, for the game; each guarded (the page falls back to ids) -------------------------------------
-- "#x,y" -> "Seyda Neen (-2, -9)" (or the region's name, or Wilderness); an interior key -> its real id
function M.cellName(key)
    local x, y = string.match(key, "^#(%-?%d+),(%-?%d+)$")
    if x then
        x, y = tonumber(x), tonumber(y)
        local name
        local cell = tes3.getCell({ x = x, y = y })
        if cell then
            name = cell.displayName
            if (not name or name == "") and cell.region then name = cell.region.name end
        end
        if not name or name == "" then name = "Wilderness" end
        return string.format("%s (%d, %d)", name, x, y)
    end
    local cell = tes3.getCell({ id = key })
    return cell and cell.id or key
end

-- "Basket (misc_com_basket_01)", or the id alone when the object has no name (or isn't loaded)
function M.objectName(id)
    local ok, obj = pcall(tes3.getObject, id)
    local name = ok and obj and obj.name
    if type(name) == "string" and name ~= "" then
        if lower(name) == lower(id) then return name end      -- an id that is the name: its proper case
        return string.format("%s (%s)", name, id)
    end
    return id
end

function M.position(e)
    local p = e.pos
    if type(p) == "table" and #p >= 3 then
        return string.format("  [%d, %d, %d]", math.floor(p[1] + 0.5), math.floor(p[2] + 0.5), math.floor(p[3] + 0.5))
    end
    return ""
end

-- the data file, read when the page opens and kept until mwdialog_check rewrites it ---------------------
local function fileStamp(name)
    local path = "Data Files\\MWSE\\config\\" .. name .. ".json"
    local ok, attr = pcall(function() return lfs and lfs.attributes(path) end)
    if ok and type(attr) == "table" then
        return tostring(attr.modification) .. ":" .. tostring(attr.size)
    end
    return "none"
end
M.fileStamp = fileStamp

-- MCM helpers, as mwscriptfix's ------------------------------------------------------------------------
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
        if tes3ui and tes3ui.getPalette then
            local pal = tes3.palette and tes3.palette.headerColor or "header_color"
            label.color = tes3ui.getPalette(pal)
        end
        label.font = M.HEADER_FONT
    end)
end

local function styleNote(self)
    local el = self.elements and self.elements.info
    if not el then return end
    pcall(function()
        if tes3ui and tes3ui.getPalette then
            el.color = tes3ui.getPalette(tes3.palette and tes3.palette.headerColor or "header_color")
        end
        el.wrapText = true
    end)
end

-- the indent is the label's own left border (no characters: see BULLET above)
local function indented(border)
    return function(self)
        local el = self.elements and self.elements.info
        if not el then return end
        el.borderLeft = border
        el.wrapText = true
    end
end
local styleSub, styleItems = indented(M.SUB_BORDER), indented(M.ITEM_BORDER)

local function destroyChildren(box)
    if not (box and box.children) then return end
    for i = #box.children, 1, -1 do
        local child = box.children[i]
        if child and child.destroy then pcall(function() child:destroy() end) end
    end
end

--[[ adds the list page to `template`. opts:
    label       the page's tab label
    configName  the data file in MWSE\config, without .json
    byCell      group by cell (the cell is the header, its objects bulleted under it) instead of by plugin
    cells       optional function(data) -> { cellKey = { entry, ... } } when data.cells isn't that already
                (or the file has no cells table at all)
    entries     optional function(data) -> { { group, line, sub? }, ... } when the file is not a cells map
                (rows stay in the order given; group is the section header)
    fresh       read the file every time the page opens (the lines show state that changes while playing)
    describe    function(entry, cellKey, cellList) -> the object's line (default: its name and id)
    note        optional text shown first, at the top of the page (a header for the list)
    summary     function(data, total, nMods, nCells) -> the text above the list
    page        an existing page to put the list on (the Typos page, under its setting) instead of making one
    read        optional function() -> the data table (nil: missing) for a source that is not a JSON file; the
                parse is kept until stamp() changes
    stamp       optional function() -> a string that changes when that source does (with read)
    missing     text when the file isn't there or can't be read
    empty       text when it lists nothing
    noun        what an object is called on the buttons ("objects")
]]
function M.createListPage(template, opts)
    local page = opts.page or template:createPage({ label = opts.label })
    local noun = opts.noun or "objects"
    local state = { page = 1, stamp = nil, entries = {}, data = nil, nMods = 0, nCells = 0 }
    local summaryInfo, pageInfo, prevBtn, nextBtn, listHost

    local function load()
        local stamp = opts.stamp and tostring(opts.stamp()) or fileStamp(opts.configName)
        if not opts.fresh and state.stamp ~= nil and state.stamp == stamp then return end
        state.stamp, state.page = stamp, 1
        local ok, data
        if opts.read then
            ok, data = pcall(opts.read)
        else
            ok, data = pcall(mwse.loadConfig, opts.configName)
        end
        if not (ok and type(data) == "table" and (type(data.cells) == "table" or opts.cells or opts.entries)) then
            state.data, state.entries, state.nMods, state.nCells = nil, {}, 0, 0
            if not ok then mwse.log("[suitelistpages] %s could not be read: %s", tostring(opts.configName or opts.label), tostring(data)) end
            return
        end
        local entries, nMods, nCells
        if opts.entries then
            local okE, rows = pcall(opts.entries, data)
            entries, nMods, nCells = {}, 0, 0
            if okE and type(rows) == "table" then
                local groups, subs = {}, {}
                for _, row in ipairs(rows) do
                    if type(row) == "table" and type(row.group) == "string" and row.group ~= ""
                        and type(row.line) == "string" and row.line ~= "" then
                        local item = { group = row.group, line = row.line, n = #entries + 1 }
                        if type(row.sub) == "string" and row.sub ~= "" then item.sub = row.sub end
                        entries[#entries + 1] = item
                        groups[row.group] = true
                        if item.sub then subs[item.sub] = true end
                    end
                end
                for _ in pairs(groups) do nMods = nMods + 1 end
                for _ in pairs(subs) do nCells = nCells + 1 end
            end
        else
            local describe = opts.describe or function(e) return M.objectName(e.id) .. M.position(e) end
            local cells = data.cells
            if opts.cells then                 -- a file whose cells aren't plain lists (mwstranded: { objects = {...} })
                local okCells, c = pcall(opts.cells, data)
                cells = (okCells and type(c) == "table") and c or {}
            end
            entries, nMods, nCells = M.collect(cells, describe, M.cellName, opts.byCell)
        end
        entries.byGroup, entries.bySub = counts(entries)
        state.data, state.entries, state.nMods, state.nCells = data, entries, nMods, nCells
    end

    local function nav()
        return M.paginate(#state.entries, state.page, M.PAGE_SIZE)
    end

    local function apply()
        local n = nav()
        state.page = n.page
        local text
        if not state.data then
            text = opts.missing
        elseif n.total == 0 then
            text = opts.empty
        else
            local ok, s = pcall(opts.summary, state.data, n.total, state.nMods, state.nCells)
            text = ok and s or string.format("%d object(s) in %d cell(s), from %d plugin(s).", n.total, state.nCells,
                state.nMods)
        end
        setInfoText(summaryInfo, text or "")
        setInfoText(pageInfo, n.total > 0 and n.label or "")
        setButtonOn(prevBtn, n.hasPrev)
        setButtonOn(nextBtn, n.hasNext)
        if not listHost then return end
        local box = listHost.elements and listHost.elements.subcomponentsContainer
        destroyChildren(box)
        listHost.components = {}
        local groups = M.pageGroups(state.entries, n)
        for i, g in ipairs(groups) do
            local cat = listHost:createCategory({ label = g.title, postCreate = styleHeader })
            for j, b in ipairs(g.blocks) do
                local text = b.text or table.concat(b.lines, "\n")
                if j == #g.blocks and i < #groups then text = text .. "\n" end   -- a blank line before the next header
                cat:createInfo({ text = text, postCreate = b.kind == "items" and styleItems or styleSub })
            end
            if box then pcall(function() cat:create(box) end) end
        end
        pcall(function()
            local root = box or (listHost.elements and listHost.elements.outerContainer)
            local menu = root and root.getTopLevelMenu and root:getTopLevelMenu()
            if menu and menu.updateLayout then menu:updateLayout() end
        end)
    end

    if opts.note then                -- an Info (it wraps, a Category label doesn't), in the header colour
        page:createInfo({ text = opts.note, postCreate = styleNote })
    end
    summaryInfo = page:createInfo({ text = "" })
    pageInfo = page:createInfo({ text = "" })
    prevBtn = page:createButton({
        buttonText = "Previous",
        description = string.format("Go back one page (up to %d %s per page). Available after page one.", M.PAGE_SIZE,
            noun),
        callback = function()
            if state.page > 1 then state.page = state.page - 1; apply() end
        end,
    })
    nextBtn = page:createButton({
        buttonText = "Next",
        description = string.format("Show the next %d %s. Disabled on the last page.", M.PAGE_SIZE, noun),
        callback = function()
            if state.page < nav().pages then state.page = state.page + 1; apply() end
        end,
    })
    -- unlabeled host: each plugin on the page is a Category (header colour, font 1) with its cells and objects
    -- under it. The file is read here, when the page is opened.
    listHost = page:createCategory({
        postCreate = function()
            local ok, err = pcall(load)
            if not ok then
                mwse.log("[suitelistpages] reading %s failed: %s", tostring(opts.configName or opts.label), tostring(err))
                state.data, state.entries = nil, {}
            end
            apply()
        end,
    })
    return page, state
end

-- The right-hand list only holds entries taken off while this game runs (known, below): added to every entry page.
M.SESSION_NOTE = "The list on the right only shows entries taken off during this game session. After a restart it is empty."

-- opts: label, description, leftListLabel, rightListLabel,
--   items()        -> { [display label] = item } for what is listed now (read each time the page asks)
--   apply(changes) -> carry out { { item = item, listed = true/false }, ... }: one call per click
function M.createEntryPage(template, opts)
    local known = {}                     -- label -> item, listed or taken off this session
    local function listed()
        local map = {}
        local ok, items = pcall(opts.items)
        if not (ok and type(items) == "table") then
            if not ok then mwse.log("[suitelistpages] %s could not be listed: %s", tostring(opts.label), tostring(items)) end
            return map
        end
        for label, item in pairs(items) do
            known[label] = item
            map[label] = true
        end
        return map
    end
    local description = opts.description or ""
    if description ~= "" and not description:match("\n$") then description = description .. "\n\n" end
    description = description .. M.SESSION_NOTE
    return template:createExclusionsPage({
        label = opts.label,
        description = description,
        leftListLabel = opts.leftListLabel,
        rightListLabel = opts.rightListLabel,
        showAllBlocked = true,
        variable = mwse.mcm.createCustom({
            getter = function() return listed() end,
            setter = function(_, map)
                local now, changes = listed(), {}
                for label, item in pairs(known) do
                    local want = type(map) == "table" and map[label] == true
                    if want ~= (now[label] == true) then changes[#changes + 1] = { item = item, listed = want } end
                end
                if #changes == 0 then return end
                local ok, err = pcall(opts.apply, changes)
                if not ok then mwse.log("[suitelistpages] changing %s failed: %s", tostring(opts.label), tostring(err)) end
            end,
        }),
        filters = { { label = opts.label, callback = function()
            listed()
            local list = {}
            for label in pairs(known) do list[#list + 1] = label end
            table.sort(list)
            return list
        end } },
    })
end

return M
