local logInfo = require("suitelog").info
-- Plant lights: the level designers lit groups of glowing plants (bc mushrooms, kwama eggs, TR's glowshrooms, ...)
-- with one invisible light each. Graphic Herbalism (GH) shows a picked plant as picked but leaves that light on.
-- Harvest Lights turns a light off only once every plant within 160 units of it is picked, so picking 1 of 3
-- changes nothing, and a plant that can't be reached (inside a big tree) keeps it on for good.
--
-- Here, in every exterior cell, and in an interior with at most PLANT_LIMIT such plants, each unpicked plant gets its
-- own small light (the colour of the designers' light over it, which is turned off); picking it puts that light out,
-- regrowing brings it back. A busier interior (egg mines, crowded caves: hundreds of plants, too many lights) keeps
-- the designers' lights, each dimmed by the share of its plants still unpicked: 1 of 3 picked leaves it at 2/3, all
-- picked turns it off. Lights are attached and dimmed in memory only: nothing goes into the save.
--
-- A plant ref in a cell that has since unloaded is dead: touching it raises an error. Walking through exterior cells
-- unloads them all the time, so every plant we had lit is checked inside pcall, or the rebuild stops at the first dead
-- one, never pairs the new cells and leaves the designers' lights on (2026-12-06: the glow stayed in the Bitter Coast).
--
-- Which lights belong to plants is worked out in the loaded cells, not from a list: a light with no mesh and a
-- radius under 512 (the designers' kind; the big region lights, 512 and up, are left alone) goes with the organic
-- containers Graphic Herbalism treats as herbs (unscripted, or scripted and on GH's whitelist: AbaPulu_egg_blight)
-- within 160 units of it. (Judging plant kinds once over every cell found none:
-- a cell's herbs aren't loaded until the cell is.) GH harvests on activate and blocks it, so no container opens:
-- a light is dimmed again one frame after one of its plants is activated. Harvest Lights should be off: while it
-- is on, this patch doesn't start. A plant's own light is taken off with deleteDynamicLightAttachment(false)
-- after it is unlinked from the nodes it lights, taken off its parent, and updateEffects is called.
-- deleteDynamicLightAttachment(true) is never used: MWSE dereferences light->parentNode with no null check,
-- and pcall cannot catch that access violation (the same rule as gitdWindowLights). No mod's files are edited.
-- By MW Conflict Tools Team.

local config = require("mwpluginpatches.config")

local this = {}
this.RADIUS = 160
this.MAX_LIGHT_RADIUS = 511   -- under the coast lights (512, 1024); lighting mods raise bc mushrooms' 256 to 300
this.ACTIVATE_PRIORITY = 300                         -- before GH's activate (200), which blocks the event
this.CELL_PRIORITY = -110    -- after GH (0) and the respawn delay patch (-100)
this.PLANT_LIMIT = 40     -- most lit plants in an interior for one light each (84% of cells in an 833-plugin load order)
this.MIN_PLANT_RADIUS = 65    -- was 72; 10% down from the 1.5x values

local lightsOf = setmetatable({}, { __mode = "k" }) -- plant ref -> { light ref, ... } in the loaded cells
local plantsOf = setmetatable({}, { __mode = "k" }) -- light ref -> { plant ref, ... }
local baseDimmer = setmetatable({}, { __mode = "k" }) -- light ref -> its dimmer before we touched it
local perPlant = setmetatable({}, { __mode = "k" })   -- light ref -> true in a quiet cell: its plants carry lights
local lit = setmetatable({}, { __mode = "k" })        -- plant ref -> true while it carries our light
local wanted = setmetatable({}, { __mode = "k" })     -- plant ref -> true when this pairing wants it lit
local generation = 0                                  -- counts rebuilds: a retry timer from an older one gives up
local active = false

local function log(fmt, ...) logInfo("[mwpluginpatches] " .. fmt, ...) end

-- Graphic Herbalism's rule (main.lua isHerb): organic, not on its blacklist, and either unscripted or on its
-- whitelist. AbaPulu_egg_blight is scripted (a blight-disease chance) and whitelisted, so GH harvests it; a
-- scripted egg crate is not. ref.data.GH means GH already treated it as a herb. The lists are read from GH's
-- own config; its files are not edited.
local ghLists

local function graphicHerbalismLists()
    if ghLists == nil then
        local cfg = mwse.loadConfig and mwse.loadConfig("graphicHerbalism")
        ghLists = {
            blacklist = (cfg and cfg.blacklist) or {},
            whitelist = (cfg and cfg.whitelist) or {},
        }
    end
    return ghLists
end

local function isHerb(ref)
    local obj = ref.object
    if not (obj.objectType == tes3.objectType.container and obj.organic == true) then
        return false
    end
    if ref.data and ref.data.GH ~= nil then return true end
    local id = ((ref.baseObject or obj).id or ""):lower()
    local lists = graphicHerbalismLists()
    if lists.blacklist[id] then return false end
    if lists.whitelist[id] then return true end
    return obj.script == nil
end

function this.isClusterLight(ref)
    local obj = ref.object
    return obj.objectType == tes3.objectType.light and (obj.mesh == nil or obj.mesh == "")
        and (obj.radius or 0) <= this.MAX_LIGHT_RADIUS and not obj.isNegative and not obj.canCarry
end

-- GH clears ref.data.GH when the engine restocks a plant (the next day, or the first
-- time the cell is updated that day). The respawn delay patch puts GH back later
-- (priority -100), so a rebuild at -10 would see the plant as unpicked and light it
-- while the mesh is about to be (or already is) shown harvested. Until the cooldown
-- ends, GH_harvestDay means it is still picked.
local function stillOnCooldown(ref)
    if not config.graphicHerbalismRespawnEnabled then return false end
    local data = ref.data
    local day = data and data.GH_harvestDay
    if not day then return false end
    local days = tonumber(config.herbRespawnDays) or 3
    days = math.max(1, math.min(90, math.floor(days)))
    local today = (tes3.getGlobal and tes3.getGlobal("DaysPassed")) or 0
    return today - day < days
end

local function picked(ref)
    return ref.disabled or ref.deleted or (ref.data and ref.data.GH ~= nil) or stillOnCooldown(ref) or false
end

-- false when something wasn't there to light yet (the light's node, a plant's scene node)
function this.dim(light, why)
    local plants = plantsOf[light]
    local node = light.light
    if not (plants and node) then
        -- diagnostic (2026-12-05: the glow didn't fade in game): a light we can't change says so
        if why then log("Plant lights: %s %s: no light node to dim", why, tostring(light.id)) end
        return false
    end
    local left, complete = 0, true
    for _, p in ipairs(plants) do
        if not picked(p) then left = left + 1 end
    end
    if baseDimmer[light] == nil then baseDimmer[light] = node.dimmer end
    local before = node.dimmer
    if perPlant[light] then
        node.dimmer = 0
        for _, p in ipairs(plants) do
            if not this.plantLight(p, light, not picked(p)) then complete = false end
        end
    else
        node.dimmer = baseDimmer[light] * left / #plants
    end
    if why then
        log("Plant lights: %s %s: %d of %d plants left, dimmer %.2f -> %.2f (radius %s)", why, tostring(light.id), left, #plants,
            before, node.dimmer, tostring(light.object.radius))
    end
    return complete
end

local function get(t, k)
    if t == nil then return nil end
    local ok, v = pcall(function() return t[k] end)
    if ok then return v end
    return nil
end

local function call(obj, method, ...)
    if obj == nil or type(obj[method]) ~= "function" then return end
    local a, b = ...
    pcall(function() obj[method](obj, a, b) end)
end

local function updateEffects(node)
    call(node, "updateEffects")
end

-- The nodes a light still illuminates: MWSE exposes affectedNodes as a linked list
-- (iterate, or head/next) or as a table of nodes.
local function affectedNodes(light)
    local nodes, list = {}, get(light, "affectedNodes")
    if list == nil then return nodes end
    if type(list.iterate) == "function" then
        pcall(function()
            for node in list:iterate() do nodes[#nodes + 1] = node end
        end)
        if #nodes > 0 then return nodes end
    end
    local n = get(list, "head") or get(list, "front") or list[1]
    local guard = 0
    while n ~= nil and guard < 1024 do
        guard = guard + 1
        local node = get(n, "node") or get(n, "data") or n
        if node ~= nil then nodes[#nodes + 1] = node end
        n = get(n, "next") or get(n, "forward")
    end
    if #nodes == 0 and type(list) == "table" then
        for _, node in pairs(list) do
            if node ~= nil and (type(node) == "table" or type(node) == "userdata") then
                if get(node, "updateEffects") ~= nil or get(node, "children") ~= nil
                    or type(node.updateEffects) == "function" then
                    nodes[#nodes + 1] = node
                end
            end
        end
    end
    return nodes
end

-- Unlink a light from the nodes it illuminates before it is removed from the graph.
-- Leaving a stale effect pointer is what UpdateEffectsDownward walks into.
function this.unlinkLight(light)
    if light == nil then return end
    call(light, "detachAll")
    for _, node in ipairs(affectedNodes(light)) do
        call(light, "detachAffectedNode", node)
        if type(node) == "table" or type(node) == "userdata" then
            call(node, "detachEffect", light)
            updateEffects(node)
        end
    end
end

-- Never pass true: MWSE does light->parentNode->detachChild with no null check,
-- and pcall cannot catch that access violation (the same rule as gitdWindowLights).
function this.dropLight(plant)
    if plant == nil then return end
    local att
    if type(plant.getAttachedDynamicLight) == "function" then
        local ok, got = pcall(function() return plant:getAttachedDynamicLight() end)
        if ok then att = got end
    end
    local light = att and (get(att, "light") or att) or nil
    if light ~= nil then
        this.unlinkLight(light)
        local parent = get(light, "parent") or get(light, "parentNode")
        if parent ~= nil and type(parent.detachChild) == "function" then
            pcall(function() parent:detachChild(light) end)
        end
        updateEffects(parent)
    end
    updateEffects(get(plant, "sceneNode"))
    call(plant, "detachDynamicLightFromAffectedNodes")
    if type(plant.deleteDynamicLightAttachment) == "function" then
        pcall(function() plant:deleteDynamicLightAttachment(false) end)
    end
end

local function stillLit(plant)
    return plant.sceneNode ~= nil and plant:getAttachedDynamicLight() ~= nil
end

-- a plant's own light: the designers' light's colour, 0.675 of its reach (10% down from the 1.5x values)
-- returns false when the light is wanted but couldn't be attached yet
function this.plantLight(plant, light, on)
    if not on then
        wanted[plant] = nil
        if lit[plant] then
            lit[plant] = nil
            pcall(this.dropLight, plant)               -- the plant may be a dead ref
        end
        return true
    end
    wanted[plant] = true
    if lit[plant] then return true end
    local src = light.light
    if not (plant.sceneNode and src) then return false end
    local node = niPointLight.new()
    node.diffuse = src.diffuse
    node.ambient = src.ambient
    node:setRadius(math.max(this.MIN_PLANT_RADIUS, (light.object.radius or 128) * 0.675))
    node.dimmer = baseDimmer[light] or 1
    plant:getOrCreateAttachedDynamicLight(node)
    updateEffects(plant.sceneNode)
    lit[plant] = true
    return true
end

-- pair every cluster light in the loaded cells with the glowing plants near it, then dim each
function this.rebuild()
    generation = generation + 1
    for k in pairs(wanted) do wanted[k] = nil end
    for p in pairs(lit) do                          -- a plant whose cell unloaded took its light along (or is dead)
        local ok, attached = pcall(stillLit, p)
        if not (ok and attached) then lit[p] = nil end
    end
    for k in pairs(lightsOf) do lightsOf[k] = nil end
    for k in pairs(plantsOf) do plantsOf[k] = nil end
    for k in pairs(perPlant) do perPlant[k] = nil end
    local lights, herbs, cellOf = {}, {}, {}
    for _, cell in ipairs(tes3.getActiveCells()) do
        for ref in cell:iterateReferences({ tes3.objectType.container, tes3.objectType.light }) do
            if not ref.deleted then
                if isHerb(ref) then
                    herbs[#herbs + 1] = ref
                    cellOf[ref] = cell
                elseif this.isClusterLight(ref) and not ref.disabled then
                    lights[#lights + 1] = ref
                    cellOf[ref] = cell
                end
            end
        end
    end
    -- herbs in grid squares as wide as the radius, so a light looks only at the nine squares around it
    -- (the same pairs as testing every light against every herb, without the product of the two counts)
    local R = this.RADIUS
    local grid = {}
    for _, h in ipairs(herbs) do
        local p = h.position
        local gx, gy = math.floor(p.x / R), math.floor(p.y / R)
        local row = grid[gx]
        if not row then row = {} grid[gx] = row end
        local sq = row[gy]
        if not sq then sq = {} row[gy] = sq end
        sq[#sq + 1] = h
    end
    for _, l in ipairs(lights) do
        local lp = l.position
        local gx, gy = math.floor(lp.x / R), math.floor(lp.y / R)
        for ax = gx - 1, gx + 1 do
            local row = grid[ax]
            if row then
                for ay = gy - 1, gy + 1 do
                    for _, h in ipairs(row[ay] or {}) do
                        if lp:distance(h.position) <= R then
                            plantsOf[l] = plantsOf[l] or {}
                            table.insert(plantsOf[l], h)
                            lightsOf[h] = lightsOf[h] or {}
                            table.insert(lightsOf[h], l)
                        end
                    end
                end
            end
        end
    end
    -- lit plants per cell: an exterior's plants, and a quiet interior's, carry their own lights
    local count = {}
    for h in pairs(lightsOf) do count[cellOf[h]] = (count[cellOf[h]] or 0) + 1 end
    local paired, plants, quiet, incomplete = 0, 0, 0, false
    for l in pairs(plantsOf) do
        local cell = cellOf[l]
        if cell.isInterior == false or (count[cell] or 0) <= this.PLANT_LIMIT then
            perPlant[l] = true
            quiet = quiet + 1
        end
        if this.dim(l) == false then incomplete = true end
        paired, plants = paired + 1, plants + #plantsOf[l]
    end
    for p in pairs(lit) do                          -- lit before, not wanted now (cell left, plant picked, no longer paired)
        if not wanted[p] then
            lit[p] = nil
            pcall(this.dropLight, p)
        end
    end
    if incomplete then this.retry(1) end
    if not this.pairingLogged then                 -- the same line on every cell change fills the log: once a session
        this.pairingLogged = true
        log("Plant lights: %d cluster light(s) and %d herb(s) in the loaded cells; %d light(s) paired with %d plant(s); "
            .. "%d in exteriors and quiet interiors give each plant its own light (further pairings are not logged)",
            #lights, #herbs, paired, plants, quiet)
    end
end

-- a rest or wait: the pairing of the loaded cells has not changed (it is rebuilt when the cells do), only which
-- plants are picked or regrown, so each paired light is dimmed again from the cached pairs
local function dimAll()
    local complete = true
    for l in pairs(plantsOf) do
        if this.dim(l) == false then complete = false end
    end
    return complete
end

function this.redim()
    dimAll()
end

-- a plant or light that had no scene node when its cell was paired (an exterior still loading in): look again a few
-- times, a second and a half apart, then give up. One timer at a time, none once the cells have changed again.
this.RETRY_SECONDS = 1.5
this.RETRY_TRIES = 3
function this.retry(try)
    local gen = generation
    timer.start({ duration = this.RETRY_SECONDS, type = timer.simulate, iterations = 1, callback = function()
        if gen ~= generation then return end          -- the cells changed: that rebuild has its own retry
        if dimAll() then return end
        if try < this.RETRY_TRIES then
            this.retry(try + 1)
        else
            log("Plant lights: some plants in the loaded cells still had no scene node after %d tries", try)
        end
    end })
end

function this.onPicked(e)
    for _, l in ipairs(lightsOf[e.reference] or {}) do this.dim(l, "picked " .. tostring(e.reference.id) .. ":") end
end

-- GH picks on activate (and blocks it): look again once its state is set
function this.onActivate(e)
    if lightsOf[e.target] then
        local ref = e.target
        timer.delayOneFrame(function() this.onPicked({ reference = ref }) end)
    end
end

function this.harvestLightsOn()
    if not (lfs and lfs.fileexists and lfs.fileexists("Data Files/MWSE/mods/HarvestLights/main.lua")) then
        return false
    end
    local hl = mwse.loadConfig("HarvestLights")
    return hl == nil or hl.enabled ~= false
end

function this.init()
    if active or not (config.enabled and config.plantLightsEnabled) or not config.isGraphicHerbalismActive() then
        return false
    end
    if this.harvestLightsOn() then
        log("Plant lights: not started, as Harvest Lights is on (turn it off in its Mod Config page, then restart).")
        return false
    end
    active = true
    -- after GH (priority 0) and the respawn delay patch (-100), which restores a
    -- restocked plant that is still in its harvest cooldown
    event.register(tes3.event.cellChanged, this.rebuild, { priority = this.CELL_PRIORITY })
    event.register(tes3.event.loaded, this.rebuild, { priority = this.CELL_PRIORITY })
    event.register(tes3.event.calcRestInterrupt, this.redim, { priority = this.CELL_PRIORITY })
    event.register(tes3.event.containerClosed, this.onPicked, { priority = -10 })
    event.register(tes3.event.activate, this.onActivate, { priority = this.ACTIVATE_PRIORITY })
    return true
end

return this
