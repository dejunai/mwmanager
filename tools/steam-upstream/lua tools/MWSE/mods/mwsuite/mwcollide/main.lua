--[[
    mwcollide - doubled objects, hidden as cells load (interiors and exteriors)

    mwdialog_check --cell-conflicts writes MWSE\config\mwcollide_data.json: for each interior, the objects
    two plugins that don't know about each other both put in the same spot (the same object or the same
    model, within 64 units), leaving out pairs a patch covers, people and creatures. The copy from the
    plugin that loads earlier is listed; the later one stays.

    As each cell loads (exterior cells are listed as "#x,y"), the listed copies are hidden (disabled, never deleted). Change your mods, run
    --cell-conflicts (or --full) again, and the next visit follows the new list: anything no longer
    listed is shown again. The Mod Config menu turns it off (everything shows again) or re-applies it to
    where you are; its Doubled Objects List page shows the list by plugin and cell. What it does goes to
    Data Files\MWSE\logs\mwcollide.log.

    --fix now deletes most of these in "mwdialog_check Cell Fixes.esp" (listed in mwdialog_doubled_deleted.txt);
    this mod is left for the ones it can't (another mod changes that copy) and to show again, in older saves,
    what it hid before.
]]

local CONFIG_NAME = "mwcollide"
local config = mwse.loadConfig(CONFIG_NAME, { enabled = false, log = true })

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
local function loadData()
    lists = {}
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
    log("list from %s: %d object(s) in %d cell(s)", tostring(data.generated), n, table.size(lists))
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
    return hid, shown
end

local function settleActive()
    local hid, shown = 0, 0
    for _, cell in ipairs(tes3.getActiveCells()) do
        local ok, h, s = pcall(settleCell, cell)
        if ok then
            hid, shown = hid + (h or 0), shown + (s or 0)
        else
            log("error in %s: %s", tostring(cell.id), tostring(h))
        end
    end
    return hid, shown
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
                local h, s = settleActive()
                tes3.messageBox("Doubled objects here: %d hidden, %d shown again.", h, s)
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
        })
    else
        mwse.log("[mwcollide] the list page is unavailable: %s", tostring(listPages))
    end
    template:register()
end)
