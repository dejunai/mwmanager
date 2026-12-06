
local logInfo = require("suitelog").info
-- World-map fast travel: Mechanics Remastered (map-click fast travel) and Improved
-- Global Map Markers (Gerotaritor, on diject's mapMarkerLib: icons over visited
-- places on the world map). Neither mod's files are edited. By MW Conflict Tools Team.
--
-- Mechanics Remastered reads the world-map tooltip on mouseDown and offers travel on
-- mouseClick, both as registerBefore handlers on MenuMap_world. Its "visited" check
-- is cell.modified, which is also true for cells that were only revealed or touched
-- by a script, so travel is offered to places never visited.
-- Improved Global Map Markers draws its icons as images with consumeMouseEvents and
-- their own mouseDown and mouseClick handlers (mapMarkerLib marker.lua). A UI event
-- goes to the first element that has a handler, so a click on an icon never reaches
-- MenuMap_world and Mechanics Remastered never sees it. At size 35 the icon covers
-- the whole yellow square, so the place cannot be clicked at all.
--
-- 1. Visited places: every exterior cell the player enters is recorded in
--    tes3.player.data.mwpluginpatches_mapVisited, seeded from Improved Global Map
--    Markers' own list (player.data.listMarkersOpenCells) when it is there, so the
--    two agree.
-- 2. Mechanics Remastered hook: priority-100 handlers on MenuMap_world run before
--    its own. A click on a place not visited is refused with its own message and
--    the event is stopped; a visited place is let through with its cell.modified
--    check switched off for that one click. Only while its "Require Visited" is on.
-- 3. Improved Global Map Markers hook: a click on one of its world-map icons (not a
--    drag) is passed on to MenuMap_world as a mouseDown and mouseClick, with the
--    tooltip text set to the icon's place for that moment, so a map-click travel
--    mod gets it. If its own Fast travel option is on, the click is left to it and
--    only refused when the place has not been visited.
-- 4. Both installed: travel is allowed where an icon is shown (visited places that
--    have an icon), unless "Only Places with a Map Icon" is turned off.

local config = require("mwpluginpatches.config")

local this = {}
local active = false

this.PRIO_FIRST = 100
this.PRIO_LAST = -100
this.DRAG_PIXELS = 25
this.DATA_KEY = "mwpluginpatches_mapVisited"
this.MSG_NOT_VISITED = "You have not visited this location yet."
this.MSG_NO_ICON = "You can only fast travel to places marked with a map icon."
this.IGMM_CONFIG = "Improved Global Map Markers"

this.pendingName = nil
this.forwarding = nil
this.staleRisk = false
this.override = nil
this.iconDown = nil
this.lastScanCount = -1
this.scanTick = 0

local function get(t, k)
    if t == nil then return nil end
    local ok, v = pcall(function() return t[k] end)
    if ok then return v end
    return nil
end

local function lower(s)
    if type(s) ~= "string" then return nil end
    s = s:lower()
    if s == "" then return nil end
    return s
end

local function uiEvent(name)
    local ev = tes3 and tes3.uiEvent
    return (ev and ev[name]) or name
end

function this.mrHookOn()
    return active and config.enabled == true and config.mrMapTravelVisitedEnabled == true
        and config.isMechanicsRemasteredInstalled()
end

function this.igmmHookOn()
    return active and config.enabled == true and config.igmmIconTravelEnabled == true
        and config.isImprovedGlobalMapMarkersInstalled()
end

-- Mechanics Remastered's config table (the one its fast-travel module reads).
function this.mrConfig()
    local ok, cfg = pcall(require, "MechanicsRemastered.config")
    if ok and type(cfg) == "table" then return cfg end
    return nil
end

function this.igmmConfig()
    local ok, cfg = pcall(mwse.loadConfig, this.IGMM_CONFIG)
    if ok and type(cfg) == "table" then return cfg end
    return {}
end

function this.igmmExtCells()
    local ok, mod = pcall(require, "Improved Global Map Markers.allExtCells")
    if ok and type(mod) == "table" and type(mod.extCells) == "table" then return mod.extCells end
    return nil
end

local function playerData()
    local player = tes3 and tes3.player
    local data = get(player, "data")
    if type(data) ~= "table" then return nil end
    return data
end

function this.visitedData()
    local data = playerData()
    if not data then return nil end
    local v = data[this.DATA_KEY]
    if type(v) ~= "table" then
        v = {}
        data[this.DATA_KEY] = v
    end
    if type(v.names) ~= "table" then v.names = {} end
    if type(v.cells) ~= "table" then v.cells = {} end
    return v
end

local function isExterior(cell)
    if cell == nil then return false end
    return get(cell, "isInterior") ~= true
end

function this.recordCell(cell)
    if not isExterior(cell) then return false end
    local v = this.visitedData()
    if not v then return false end
    local id = lower(get(cell, "id")) or lower(get(cell, "editorName"))
    local x, y = get(cell, "gridX"), get(cell, "gridY")
    if id and type(x) == "number" and type(y) == "number" then
        v.cells[id] = { x = x, y = y }
    end
    local name = lower(get(cell, "displayName")) or lower(get(cell, "name"))
    if name then v.names[name] = true end
    local plain = lower(get(cell, "name"))
    if plain then v.names[plain] = true end
    return true
end

local function cellAt(x, y)
    if type(x) ~= "number" or type(y) ~= "number" then return nil end
    if not (tes3 and type(tes3.getCell) == "function") then return nil end
    local ok, cell = pcall(tes3.getCell, { x = x, y = y })
    if ok then return cell end
    return nil
end

-- Improved Global Map Markers' visited list: editorName -> { cell = id, pos = { x, y } }
function this.igmmOpenCells()
    local data = playerData()
    local list = data and data.listMarkersOpenCells
    if type(list) == "table" then return list end
    return nil
end

function this.seed()
    local list = this.igmmOpenCells()
    if list then
        for _, entry in pairs(list) do
            local pos = type(entry) == "table" and entry.pos
            if type(pos) == "table" then
                this.recordCell(cellAt(pos.x, pos.y))
            end
        end
    end
    local cell = tes3 and (get(tes3, "player") and get(tes3.player, "cell"))
    if cell then this.recordCell(cell) end
end

-- Visited places that show an Improved Global Map Markers icon (a place type in its
-- allExtCells list, or a cell marked Cleared).
function this.iconNames()
    local names = {}
    local extCells = this.igmmExtCells() or {}
    local data = playerData()
    local cleared = data and type(data.listClearedExtCells) == "table" and data.listClearedExtCells or {}
    local function add(id, x, y)
        if not id then return end
        local kind = extCells[id]
        if not ((type(kind) == "string" and kind ~= "") or cleared[id]) then return end
        local cell = cellAt(x, y)
        local name = cell and (lower(get(cell, "displayName")) or lower(get(cell, "name")))
        if name then names[name] = true end
    end
    local list = this.igmmOpenCells()
    if list then
        for _, entry in pairs(list) do
            if type(entry) == "table" and type(entry.pos) == "table" then
                add(lower(entry.cell), entry.pos.x, entry.pos.y)
            end
        end
    end
    local v = this.visitedData()
    if v then
        for id, pos in pairs(v.cells) do
            add(id, pos.x, pos.y)
        end
    end
    return names
end

function this.iconOnly()
    return this.igmmHookOn() and config.mapTravelIconOnlyEnabled == true
end

-- Returns allowed, message.
function this.isAllowed(name)
    local key = lower(name)
    if not key then return false, this.MSG_NOT_VISITED end
    local v = this.visitedData()
    local visited = v and v.names[key] == true
    if not visited then return false, this.MSG_NOT_VISITED end
    if this.iconOnly() and not this.iconNames()[key] then
        return false, this.MSG_NO_ICON
    end
    return true
end

local function okText()
    local ok, text = pcall(function() return tes3.findGMST(tes3.gmst.sOK).value end)
    if ok and type(text) == "string" and text ~= "" then return text end
    return "OK"
end

function this.showMessage(text)
    if tes3ui and type(tes3ui.showMessageMenu) == "function" then
        local ok = pcall(tes3ui.showMessageMenu, { message = text, buttons = { { text = okText() } } })
        if ok then return end
    end
    if tes3 and type(tes3.messageBox) == "function" then tes3.messageBox(text) end
end

local function helpBody()
    if not (tes3ui and type(tes3ui.findHelpLayerMenu) == "function") then return nil end
    local help = tes3ui.findHelpLayerMenu("HelpMenu")
    if not help then return nil end
    return help:findChild("PartHelpMenu_main")
end

-- The text Mechanics Remastered reads: PartHelpMenu_main's first child.
function this.readHelpName()
    local body = helpBody()
    local children = body and get(body, "children")
    local first = type(children) == "table" and children[1] or nil
    local text = first and get(first, "text")
    if type(text) == "string" and text ~= "" then return text end
    return nil
end

local function restoreOverride()
    local o = this.override
    if o then
        this.override = nil
        pcall(function() o.cfg.FastTravelRequireVisited = o.value end)
    end
end
this.restoreOverride = restoreOverride

-- MenuMap_world, before Mechanics Remastered (priority 100).
function this.onWorldMouseDown(e)
    restoreOverride()
    if this.forwarding then
        this.pendingName = this.forwarding
    else
        this.pendingName = this.readHelpName()
    end
end

function this.onWorldMouseClick(e)
    restoreOverride()
    if not this.mrHookOn() then return end
    local mr = this.mrConfig()
    if not (mr and mr.FastTravelEnabled == true and mr.FastTravelRequireVisited == true) then return end
    local name = this.pendingName
    if name == nil then
        -- Mechanics Remastered may still hold a place refused earlier.
        if this.staleRisk then return false end
        return
    end
    local ok, msg = this.isAllowed(name)
    if ok then
        this.staleRisk = false
        this.override = { cfg = mr, value = mr.FastTravelRequireVisited }
        mr.FastTravelRequireVisited = false
        return
    end
    this.staleRisk = true
    this.showMessage(msg)
    return false
end

-- MenuMap_world, after Mechanics Remastered (priority -100).
function this.onWorldMouseDownLast(e)
    if this.forwarding then return false end
end

function this.onWorldMouseClickLast(e)
    restoreOverride()
    if this.forwarding then return false end
end

function this.worldMap(menu)
    menu = menu or (tes3ui and tes3ui.findMenu and tes3ui.findMenu("MenuMap"))
    if not menu then return nil end
    return menu:findChild("MenuMap_world")
end

function this.markerPane(world)
    local panel = world and world:findChild("MenuMap_world_panel")
    local pane = panel and panel:findChild("MenuMap_world_pane")
    return pane and pane:findChild("null")
end

-- An Improved Global Map Markers world icon: its record carries userData = { pos, cell }.
function this.iconCell(element)
    if element == nil or type(element.getLuaData) ~= "function" then return nil end
    local ok, rec = pcall(element.getLuaData, element, "imageRecord")
    if not ok or type(rec) ~= "table" then return nil end
    local ud = rec.userData
    if type(ud) ~= "table" or type(ud.pos) ~= "table" or ud.cell == nil then return nil end
    return ud.cell
end

-- Puts name where Mechanics Remastered reads it (PartHelpMenu_main's first child) and
-- returns a function that puts back what was there. Nothing is drawn in between.
local function swapHelpText(name)
    local body = helpBody()
    local created = false
    if not body and tes3ui and type(tes3ui.createTooltipMenu) == "function" then
        created = pcall(tes3ui.createTooltipMenu)
        body = helpBody()
    end
    if not body then return function() end end
    local children = get(body, "children")
    local first = type(children) == "table" and children[1] or nil
    if first then
        local old = get(first, "text")
        if pcall(function() first.text = name end) and get(first, "text") == name then
            return function() pcall(function() first.text = old end) end
        end
        return function() end
    end
    local ok, label = pcall(function() return body:createLabel({ text = name }) end)
    return function()
        if ok and label and type(label.destroy) == "function" then pcall(label.destroy, label) end
        if created then
            local help = tes3ui.findHelpLayerMenu("HelpMenu")
            if help and type(help.destroy) == "function" then pcall(help.destroy, help) end
        end
    end
end

-- Pass an icon click on to MenuMap_world as if the place itself had been clicked.
function this.forward(name, world)
    world = world or this.worldMap()
    if not world or type(name) ~= "string" then return false end
    local restore = swapHelpText(name)
    this.forwarding = name
    pcall(world.triggerEvent, world, uiEvent("mouseDown"))
    pcall(world.triggerEvent, world, uiEvent("mouseClick"))
    this.forwarding = nil
    restore()
    return true
end

function this.onIconMouseDown(e)
    this.iconDown = { source = e and e.source, x = e and e.data0, y = e and e.data1 }
end

function this.onIconMouseClick(e)
    if not this.igmmHookOn() then return end
    local source = e and e.source
    local cell = this.iconCell(source)
    if not cell then return end
    local down = this.iconDown
    this.iconDown = nil
    if down and down.source == source and type(down.x) == "number" and type(e.data0) == "number" then
        local moved = math.abs(e.data0 - down.x) + math.abs((e.data1 or 0) - (down.y or 0))
        if moved >= this.DRAG_PIXELS then return end
    end
    local name = get(cell, "displayName") or get(cell, "name")
    if this.igmmConfig().FastTravel == true then
        -- Its own fast travel answers the click; only an unvisited place is refused.
        local ok, msg = this.isAllowed(name)
        if not ok then
            this.showMessage(msg)
            return false
        end
        return
    end
    this.forward(name)
end

function this.hookWorld(world)
    local ok, done = pcall(world.getLuaData, world, "mwppMapTravel")   -- once per map, not on every update
    if ok and done then return end
    pcall(world.setLuaData, world, "mwppMapTravel", true)
    world:registerBefore(uiEvent("mouseDown"), this.onWorldMouseDown, this.PRIO_FIRST)
    world:registerBefore(uiEvent("mouseClick"), this.onWorldMouseClick, this.PRIO_FIRST)
    world:registerBefore(uiEvent("mouseDown"), this.onWorldMouseDownLast, this.PRIO_LAST)
    world:registerBefore(uiEvent("mouseClick"), this.onWorldMouseClickLast, this.PRIO_LAST)
end

function this.hookIcons(world, force)
    local pane = this.markerPane(world)
    local children = pane and get(pane, "children")
    if type(children) ~= "table" then return 0 end
    this.scanTick = this.scanTick + 1
    if not force and #children == this.lastScanCount and this.scanTick % 30 ~= 0 then return 0 end
    this.lastScanCount = #children
    local hooked = 0
    for i = 1, #children do
        local image = children[i]
        if this.iconCell(image) then
            local ok, done = pcall(image.getLuaData, image, "mwppMapTravel")
            if not (ok and done) then
                image:registerBefore(uiEvent("mouseDown"), this.onIconMouseDown, this.PRIO_FIRST)
                image:registerBefore(uiEvent("mouseClick"), this.onIconMouseClick, this.PRIO_FIRST)
                pcall(image.setLuaData, image, "mwppMapTravel", true)
                hooked = hooked + 1
            end
        end
    end
    return hooked
end

function this.onMapPreUpdate(e)
    if not active then return end
    local menu = e and e.source and e.source:getTopLevelMenu() or nil
    local world = this.worldMap(menu)
    if not world then return end
    this.hookWorld(world)
    if this.igmmHookOn() then this.hookIcons(world) end
end

function this.onMenuMapActivated(e)
    if e and e.newlyCreated and e.element then
        this.lastScanCount = -1
        e.element:registerAfter(uiEvent("preUpdate"), this.onMapPreUpdate)
    end
end

function this.onCellChanged(e)
    if e and e.cell then this.recordCell(e.cell) end
end

function this.onLoaded()
    this.pendingName, this.staleRisk, this.forwarding = nil, false, nil
    restoreOverride()
    this.seed()
end

function this.onMenuExit()
    restoreOverride()
end

function this.init()
    if active then return true end
    if not config.enabled then return false end
    local mrOn = config.mrMapTravelVisitedEnabled == true and config.isMechanicsRemasteredInstalled()
    local igmmOn = config.igmmIconTravelEnabled == true and config.isImprovedGlobalMapMarkersInstalled()
    if not (mrOn or igmmOn) then return false end
    if type(event) ~= "table" or type(event.register) ~= "function" then return false end
    local ev = (tes3 and tes3.event) or {}
    event.register(ev.uiActivated or "uiActivated", this.onMenuMapActivated, { filter = "MenuMap" })
    event.register(ev.cellChanged or "cellChanged", this.onCellChanged)
    event.register(ev.loaded or "loaded", this.onLoaded)
    event.register(ev.menuExit or "menuExit", this.onMenuExit)
    active = true
    if mrOn then
        logInfo("[mwpluginpatches] Mechanics Remastered: map fast travel only to places you have visited. Its files are not edited.")
    end
    if igmmOn then
        logInfo("[mwpluginpatches] Improved Global Map Markers: a click on a map icon reaches map fast travel. Its files are not edited.")
    end
    return true
end

return this
