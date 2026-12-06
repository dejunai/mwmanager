--[[
    mwcollide - doubled objects, hidden as cells load (interiors and exteriors)

    mwdialog_check --cell-conflicts writes MWSE\config\mwcollide_data.json: for each interior, the objects
    two plugins that don't know about each other both put in the same spot (the same object or the same
    model, within 64 units), leaving out pairs a patch covers, people and creatures. The copy from the
    plugin that loads earlier is listed; the later one stays.

    As each cell loads (exterior cells are listed as "#x,y"), the listed copies are hidden (disabled, never deleted). Change your mods, run
    --cell-conflicts (or --full) again, and the next visit follows the new list: anything no longer
    listed is shown again. The Mod Config menu turns it off (everything shows again) or re-applies it to
    where you are; its Doubled Objects List page shows the list by plugin and cell, and its Clipping Items List
    page the items "Move clipping items aside" works on (below), apart from it. What it does goes to
    Data Files\MWSE\logs\mwcollide.log.

    --fix now deletes most of these in "mwdialog_check Cell Fixes.esp" (listed in mwdialog_doubled_deleted.txt);
    this mod is left for the ones it can't (another mod changes that copy) and to show again, in older saves,
    what it hid before.

    Unrelated objects are never hidden. The list's "spread" part names loose items one mod put near something
    another, unrelated mod put there (a helm on an anvil, a book where a vase stands). With "Move clipping items
    aside" on, each such item whose bounding box really clips into the other's is moved a little (at most 48
    units, onto the same surface, clear of everything near it: mwcollide.spread); with no such spot it stays.
    An item already moved from where its mod put it (by you or another mod) is left alone. Switched off, or no
    longer listed, a moved item goes back where its mod put it, unless it was moved again since.
]]

local spreadMath = require("mwcollide.spread")

local CONFIG_NAME = "mwcollide"
local config = mwse.loadConfig(CONFIG_NAME, { enabled = false, spread = false, log = true })

local LOG_DIR = "Data Files\\MWSE\\logs"
local logFile
local function log(fmt, ...)
    if not config.log then return end
    if not logFile then
        pcall(function() lfs.mkdir(LOG_DIR) end)
        logFile = io.open(LOG_DIR .. "\\mwcollide.log", "w")
        if not logFile then return end
        logFile:write(os.date("mwcollide log, started %Y-%m-%d %H:%M:%S"), "\n")
    end
    local ok, line = pcall(string.format, fmt, ...)
    logFile:write(os.date("[%H:%M:%S] "), ok and line or tostring(fmt), "\n")
    logFile:flush()
end

-- the list from mwdialog_check: cell -> { byKey = { "id|x|y|z" = entry }, ids = { id = true } } -------
-- (reviewed: ids lets a cell's references be skipped without building a key string for each one)
local lists = {}
-- cells settled in full while they stayed loaded (cell -> the switches it was settled under), one table per kind of
-- work: not scanned again until they unload, a switch changes or the list is read again. A cell with an item whose
-- model was not there yet is not marked, so it is looked at again on the next visit.
local function fresh() return setmetatable({}, { __mode = "k" }) end
local settledHide, settledSpread = fresh(), fresh()
local function loadData()
    lists = {}
    settledHide, settledSpread = fresh(), fresh()
    local data = mwse.loadConfig("mwcollide_data")
    if not data or not data.cells then
        log("no MWSE\\config\\mwcollide_data.json yet: run mwdialog_check.bat --cell-conflicts")
        return
    end
    local n = 0
    for cellId, entries in pairs(data.cells) do
        local set = { byKey = {}, ids = {} }
        for _, e in ipairs(entries) do
            if type(e.id) == "string" and type(e.pos) == "table" and #e.pos >= 3 then
                local id = e.id:lower()
                set.byKey[string.format("%s|%d|%d|%d", id, e.pos[1], e.pos[2], e.pos[3])] = e
                set.ids[id] = true
                n = n + 1
            end
        end
        lists[cellId:lower()] = set
    end
    local ns = 0
    for cellId, entries in pairs(type(data.spread) == "table" and data.spread or {}) do
        local set = lists[cellId:lower()] or { byKey = {}, ids = {} }
        set.spread = {}
        for _, e in ipairs(entries) do
            if type(e.id) == "string" and type(e.near) == "string" and type(e.pos) == "table" and #e.pos >= 3
                    and type(e.nearPos) == "table" and #e.nearPos >= 3 then
                set.spread[#set.spread + 1] = e
                ns = ns + 1
            end
        end
        lists[cellId:lower()] = set
    end
    log("list from %s: %d object(s) in %d cell(s), %d item(s) to check for clipping", tostring(data.generated), n,
        table.size(lists), ns)
end

local function round(v) return math.floor(v + 0.5) end

local function refKey(ref)
    local p = ref.position
    return string.format("%s|%d|%d|%d", ref.object.id:lower(), round(p.x), round(p.y), round(p.z))
end

-- one interior --------------------------------------------------------------------------------------
-- what this mod hid is kept with the player (in the save), not on each object: reading ref.data would
-- give every object in the cell its own saved data
-- reviewed: created only when something is hidden (the original added an empty table to the save for
-- every cell ever visited, exteriors included)
local function hiddenIn(cellId, create)
    local all = tes3.player.data.mwcollide
    if not all then
        if not create then return nil end
        all = {}
        tes3.player.data.mwcollide = all
    end
    local mine = all[cellId]
    if not mine and create then
        mine = {}
        all[cellId] = mine
    end
    return mine
end

local function cellKey(cell)
    if cell.isInterior then return cell.id:lower() end
    return string.format("#%d,%d", cell.gridX, cell.gridY)
end

local function settleCell(cell)
    if not cell or not tes3.player then return 0, 0 end
    local cellId = cellKey(cell)
    local set = config.enabled and lists[cellId] or nil
    local mine = hiddenIn(cellId, false)
    if not set and (not mine or next(mine) == nil) then return 0, 0 end
    local sig = tostring(config.enabled)
    if settledHide[cell] == sig then return 0, 0 end
    mine = mine or hiddenIn(cellId, true)
    local anyHidden = next(mine) ~= nil
    local hid, shown = 0, 0
    for ref in cell:iterateReferences() do
        local obj = ref.object
        if obj and not ref.deleted and ((set and set.ids[obj.id:lower()]) or (anyHidden and ref.disabled)) then
            local k = refKey(ref)
            local listed = set and set.byKey[k]
            if listed and not mine[k] and not ref.disabled then
                mine[k] = true
                anyHidden = true
                ref:disable()
                hid = hid + 1
                log("%s: hid %s from %s (%s's %s is in the same spot)", cell.editorName, ref.object.id,
                    listed.from, listed.kept, listed.keptObject)
            elseif mine[k] and not listed then
                mine[k] = nil
                ref:enable()
                shown = shown + 1
                log("%s: %s shown again (%s)", cell.editorName, ref.object.id,
                    config.enabled and "no longer on the list" or "switched off")
            end
        end
    end
    settledHide[cell] = sig
    return hid, shown
end

-- unrelated items that clip: moved aside (spread) ---------------------------------------------------------
local DOWN = tes3vector3.new(0, 0, -1)
local UP = tes3vector3.new(0, 0, 1)
local NEAR = 160                                   -- boxes this far from the item count as in the way

local function startKey(id, p)
    return string.format("%s|%d|%d|%d", id:lower(), round(p.x or p[1]), round(p.y or p[2]), round(p.z or p[3]))
end

-- where this mod moved items, kept with the player: cell -> { start key -> { x, y, z } it was moved to }
local function movedIn(cellId, create)
    local all = tes3.player.data.mwcollideSpread
    if not all then
        if not create then return nil end
        all = {}
        tes3.player.data.mwcollideSpread = all
    end
    local mine = all[cellId]
    if not mine and create then
        mine = {}
        all[cellId] = mine
    end
    return mine
end

local function worldBox(ref)
    local node = ref.sceneNode
    if not node then return nil end
    local bb = (node.createBoundingBox and node:createBoundingBox()) or (ref.object and ref.object.boundingBox)
    local t = node.worldTransform
    if not (bb and bb.min and bb.max and t and t.rotation and t.scale and t.translation) then return nil end
    local corners = {}
    for _, x in ipairs({ bb.min.x, bb.max.x }) do
        for _, y in ipairs({ bb.min.y, bb.max.y }) do
            for _, z in ipairs({ bb.min.z, bb.max.z }) do
                corners[#corners + 1] = t.rotation * tes3vector3.new(x, y, z) * t.scale + t.translation
            end
        end
    end
    return spreadMath.boxOf(corners)
end

local function seen(ref)                           -- something with a model you can see, not a person or a marker
    local obj = ref.object
    if not obj or ref.disabled or ref.deleted or not ref.sceneNode then return false end
    local t = obj.objectType
    if t == tes3.objectType.npc or t == tes3.objectType.creature then return false end
    local id = obj.id:lower()
    return not (id:find("marker", 1, true) or (obj.mesh and obj.mesh:lower():find("marker", 1, true)))
end

local function settleSpread(cell)
    if not cell or not tes3.player then return 0, 0 end
    local cellId = cellKey(cell)
    local set = lists[cellId]
    local entries = config.enabled and config.spread and set and set.spread or nil
    local mine = movedIn(cellId, false)
    if not entries and (not mine or next(mine) == nil) then return 0, 0 end
    local sig = tostring(config.enabled) .. tostring(config.spread)
    if settledSpread[cell] == sig then return 0, 0 end
    local complete = true                          -- false: something was not there to judge yet
    local want = {}                                -- start key -> true: the refs to find in this cell
    for _, e in ipairs(entries or {}) do
        want[startKey(e.id, e.pos)] = true
        want[startKey(e.near, e.nearPos)] = true
    end
    for k in pairs(mine or {}) do want[k] = true end
    local byStart, all = {}, {}
    for ref in cell:iterateReferences() do
        if ref.object and not ref.deleted then
            local sp = ref.startingPosition
            if sp then
                local k = startKey(ref.object.id, sp)
                if want[k] then byStart[k] = ref end
            end
            all[#all + 1] = ref
        end
    end
    local listed, moved, back = {}, 0, 0
    for _, e in ipairs(entries or {}) do
        local k = startKey(e.id, e.pos)
        listed[k] = true
        local item, other = byStart[k], byStart[startKey(e.near, e.nearPos)]
        local at = item and item.position
        local untouched = at and math.abs(at.x - item.startingPosition.x) < 1 and math.abs(at.y - item.startingPosition.y) < 1
            and math.abs(at.z - item.startingPosition.z) < 1
        if not (item and other) then
            complete = false
        elseif not (mine and mine[k]) and untouched and not (seen(item) and seen(other)) then
            complete = false
        end
        if item and other and not (mine and mine[k]) and untouched and seen(item) and seen(other) then
            local box, otherBox = worldBox(item), worldBox(other)
            if not (box and otherBox) then complete = false end
            if box and otherBox and spreadMath.clips(box, otherBox) then
                local near = {}
                for _, r in ipairs(all) do
                    if r ~= item and r ~= other and seen(r) and r.position:distance(item.position) <= NEAR then
                        local b = worldBox(r)
                        if b then near[#near + 1] = b end
                    end
                end
                local ignore = { item, tes3.player }
                local function surfaceAt(x, y, zTop)
                    local hit = tes3.rayTest({ position = tes3vector3.new(x, y, zTop), direction = DOWN,
                        maxDistance = 256, ignore = ignore, returnNormal = true })
                    if not hit or not hit.intersection then return nil end
                    if hit.normal and hit.normal.z < 0.7 then return nil end      -- a slope or a wall
                    return hit.intersection.z
                end
                local function roomAt(x, y, z, height)
                    return tes3.rayTest({ position = tes3vector3.new(x, y, z + 1), direction = UP,
                        maxDistance = math.max(height, 1), ignore = ignore }) == nil
                end
                local dx, dy, dz = spreadMath.findSpot(box, otherBox, near, surfaceAt, roomAt)
                if dx then
                    local to = tes3vector3.new(at.x + dx, at.y + dy, at.z + dz)
                    item.position = to                       -- sets the reference as modified (kept in the save)
                    mine = mine or movedIn(cellId, true)
                    mine[k] = { to.x, to.y, to.z }
                    moved = moved + 1
                    log("%s: moved %s (%s) %.0f units aside: it clipped into %s (%s)", cell.editorName,
                        item.object.id, e.from, math.sqrt(dx * dx + dy * dy), other.object.id, e.nearFrom)
                else
                    log("%s: %s (%s) clips into %s (%s), but there is no clear spot within %d units: left as it is",
                        cell.editorName, item.object.id, e.from, other.object.id, e.nearFrom, spreadMath.MAX_SHIFT)
                end
            end
        end
    end
    for k, to in pairs(mine or {}) do                -- moved before, and now switched off or no longer listed
        if not listed[k] then
            local item = byStart[k]
            local p = item and item.position
            if p and math.abs(p.x - to[1]) < 1 and math.abs(p.y - to[2]) < 1 and math.abs(p.z - to[3]) < 1 then
                item.position = item.startingPosition:copy()
                back = back + 1
                log("%s: %s put back where its mod placed it (%s)", cell.editorName, item.object.id,
                    (config.enabled and config.spread) and "no longer on the list" or "switched off")
            end
            if p then mine[k] = nil else complete = false end   -- put back, or moved again since: no longer ours
        end
    end
    if complete then settledSpread[cell] = sig end
    return moved, back
end

local function settleActive()
    local hid, shown, moved, back = 0, 0, 0, 0
    local active = {}
    for _, cell in ipairs(tes3.getActiveCells()) do active[cell] = true end
    for _, done in ipairs({ settledHide, settledSpread }) do
        for cell in pairs(done) do                 -- a cell that unloaded is looked at again when it loads
            if not active[cell] then done[cell] = nil end
        end
    end
    for _, cell in ipairs(tes3.getActiveCells()) do
        local ok, h, s = pcall(settleCell, cell)
        if ok then
            hid, shown = hid + (h or 0), shown + (s or 0)
        else
            log("error in %s: %s", tostring(cell.id), tostring(h))
        end
        local ok2, mv, bk = pcall(settleSpread, cell)
        if ok2 then
            moved, back = moved + (mv or 0), back + (bk or 0)
        else
            log("error moving items in %s: %s", tostring(cell.id), tostring(mv))
        end
    end
    return hid, shown, moved, back
end

event.register(tes3.event.initialized, loadData)
event.register(tes3.event.loaded, function()
    loadData()                                  -- pick up a list rewritten since the game started
    timer.delayOneFrame(settleActive)
end)
event.register(tes3.event.cellChanged, function()
    timer.delayOneFrame(settleActive)
end)

-- Mod Config menu -----------------------------------------------------------------------------------
event.register(tes3.event.modConfigReady, function()
    local template = mwse.mcm.createTemplate({ name = "Doubled Objects (mwcollide)" })
    template:saveOnClose(CONFIG_NAME, config)
    local page = template:createSideBarPage({
        label = "Settings",
        description = "Sometimes two mods put the same object in the same spot, so you see it doubled (two crates "
            .. "inside each other, flickering walls). As each place loads, this hides the copy from the mod that "
            .. "loads first and keeps the later one. Nothing is deleted, only hidden. The list comes from "
            .. "mwdialog_check --cell-conflicts (MWSE\\config\\mwcollide_data.json).",
    })
    page:createOnOffButton({
        label = "Hide doubled objects",
        description = "Hides the doubled copies as you visit each place. Off: everything it hid comes back as you "
            .. "visit each place again.",
        variable = mwse.mcm.createTableVariable({ id = "enabled", table = config }),
        callback = function() if tes3.player then settleActive() end end,
    })
    page:createOnOffButton({
        label = "Move clipping items aside",
        description = "Some mods put a loose item where another, unrelated mod has something else (a helm inside an "
            .. "anvil, a book inside a vase). Those are never hidden; with this on, an item whose shape really "
            .. "clips into the other is moved a little (at most 48 units, onto the same surface, clear of "
            .. "everything near it). If there is no such spot it stays. Items you or another mod already moved "
            .. "are left alone. Off: the items it moved go back as you visit each place again. Needs \"Hide "
            .. "doubled objects\" on as well.",
        variable = mwse.mcm.createTableVariable({ id = "spread", table = config }),
        callback = function() if tes3.player then settleActive() end end,
    })
    page:createButton({
        buttonText = "Re-read the list and apply it here now",
        description = "Use after running mwdialog_check again, or to apply the switch above to the place you are in "
            .. "without leaving.",
        callback = function()
            local ok, err = pcall(function()
                loadData()
                if not (tes3.player and tes3.mobilePlayer) then
                    tes3.messageBox("List re-read. It is applied once you load a game.")
                    return
                end
                local h, s, mv, bk = settleActive()
                tes3.messageBox("Doubled objects here: %d hidden, %d shown again. Clipping items: %d moved aside, "
                    .. "%d put back.", h, s, mv, bk)
            end)
            if not ok then
                mwse.log("[mwcollide] re-reading the list failed: %s", tostring(err))
                tes3.messageBox("mwcollide: that didn't work. The reason is in MWSE.log.")
            end
        end,
    })
    page:createOnOffButton({
        label = "Write what it does to MWSE\\logs\\mwcollide.log",
        description = "Logs each duplicate that is hidden or restored. Turn off if you "
            .. "don't need it.",
        variable = mwse.mcm.createTableVariable({ id = "log", table = config }),
    })
    -- the list itself, by plugin and cell (read from the file only when the page is opened)
    local okList, listPages = pcall(require, "suitelistpages")
    if okList then
        listPages.createListPage(template, {
            label = "Doubled Objects List",
            configName = "mwcollide_data",
            noun = "doubled objects",
            describe = function(e)
                local with = tostring(e.kept or "?")
                if type(e.keptObject) == "string" and e.keptObject:lower() ~= e.id:lower() then
                    with = with .. "'s " .. e.keptObject
                end
                return listPages.objectName(e.id) .. "  -  doubled with " .. with .. listPages.position(e)
            end,
            summary = function(data, total, nMods, nCells)
                return string.format("%d doubled object(s) in %d cell(s), from %d plugin(s), listed %s. Each plugin "
                    .. "below placed a copy that another, later plugin also put in the same spot; that copy is the "
                    .. "one hidden, and the later plugin's stays (named after each object). Hiding them is %s "
                    .. "(Settings page).", total, nCells, nMods, tostring(data.generated or "?"),
                    config.enabled and "on" or "off")
            end,
            missing = "There is no MWSE\\config\\mwcollide_data.json yet. mwdialog_check --cell-conflicts (or --full) "
                .. "writes it, and this page lists what it found.",
            empty = "mwcollide_data.json lists no doubled objects: nothing is hidden.",
            cells = function(data) return (spreadMath.splitLists(data)) end,
        })
        listPages.createListPage(template, {
            label = "Clipping Items List",
            configName = "mwcollide_data",
            noun = "clipping items",
            describe = function(e)
                return listPages.objectName(e.id) .. "  -  near " .. tostring(e.nearFrom or "?") .. "'s "
                    .. listPages.objectName(e.near) .. listPages.position(e)
            end,
            summary = function(data, total, nMods, nCells)
                return string.format("%d item(s) in %d cell(s), from %d plugin(s), listed %s. Each plugin below put a "
                    .. "loose item beside another, unrelated mod's object (named after each item). These are never "
                    .. "hidden: with \"Move clipping items aside\" %s, an item that really clips into the other is "
                    .. "moved a little as you visit; one that only touches it, or has no clear spot, stays.",
                    total, nCells, nMods, tostring(data.generated or "?"),
                    (config.enabled and config.spread) and "on" or "off (Settings page)")
            end,
            missing = "There is no MWSE\\config\\mwcollide_data.json yet. mwdialog_check --cell-conflicts (or --full) "
                .. "writes it, and this page lists what it found.",
            empty = "mwcollide_data.json lists no loose items beside an unrelated mod's object.",
            cells = function(data) return select(2, spreadMath.splitLists(data)) end,
        })
    else
        mwse.log("[mwcollide] the list page is unavailable: %s", tostring(listPages))
    end
    template:register()
end)
