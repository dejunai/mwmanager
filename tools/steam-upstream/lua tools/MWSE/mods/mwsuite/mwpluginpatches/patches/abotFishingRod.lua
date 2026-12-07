local logInfo = require("suitelog").info
-- Abot's Water Life: its fish only answer the item id ab01wlFishingRod (the fish scripts test
-- HitAttemptOnMe "ab01wlFishingRod"), so the vanilla fishing pole (misc_de_fishing_pole, and the Gnisis Docks
-- *misc_de_fishing_pole_DOCK) never catches anything. When Abot's Water Life is detected (the weapon
-- ab01wlFishingRod exists), a pole that comes into the player's inventory becomes that rod. Placed poles,
-- NPC, container and leveled-list records and merchants are never touched.
--
-- MWSE has no itemAdded event, so the inventory is looked at, once, right after each thing that can put an item
-- in it: the player activating a pole in the world (one-shot next-frame timer), a container or contents menu
-- closing, leaving or entering menu mode (barter, companion share, inventory), a dialogue result that runs
-- AddItem, a cell change, and loading a save (which also covers poles already carried). Nothing runs per frame.
-- Only a rise in the pole count since the previous look counts as a pole the player just got. On the first look
-- after a load every pole counts, except the ones held back for Cyr_Main.esm (below).
--   * One rod only: Abot's rod script refuses a second rod, so one pole becomes a rod only when the player has
--     no rod; the rest of the stack stays poles.
--   * Never swapped: AF_galyn_fishing_pole, TR_m4_q_grumpole, PC_m1_Anv_WorkOrc_Pole, AM_FishingPole.
--   * Cyr_Main.esm: nothing is swapped while the player is in a Cyr_Main.esm cell, or when the pole came from a
--     reference, container or NPC that Cyr_Main.esm placed (the Anvil quests ask for the plain pole). How many
--     poles were held back this way is kept in the save (tes3.player.data.mwpp_cyrPoles), so such a pole stays a
--     pole when the player leaves and after a reload. The count only goes down when the player has fewer poles.
--   * The stolen mark and any item owner of the pole go on to the rod. If adding the rod fails or throws, the
--     pole is put back with its item data.
--   * Not during character creation. A guard keeps the patch's own remove and add from running it again.
-- No mod's files are edited and nothing in the plugins is changed. By MW Conflict Tools Team.

local config = require("mwpluginpatches.config")

local this = {}
local registered = false
local busy = false          -- re-entrancy guard around a swap
local snapshot = nil        -- lower-case pole id -> count at the previous look; nil until the first look after a load
local lastCyr = false       -- the last thing the player activated, or a container or speaker just dealt with, came from Cyr_Main.esm

this.ROD_ID = "ab01wlFishingRod"
this.CYRODIIL = "cyr_main.esm"
this.POLE_ID = "misc_de_fishing_pole"
this.POLE_DOCK_SUFFIX = "misc_de_fishing_pole_dock"
this.EXCLUDED = {
    af_galyn_fishing_pole = true,
    tr_m4_q_grumpole = true,
    pc_m1_anv_workorc_pole = true,
    am_fishingpole = true,
}

local function get(t, k)
    if t == nil then return nil end
    local ok, v = pcall(function() return t[k] end)
    if ok then return v end
    return nil
end

--- true for the ids that become the rod (case-insensitive), never for the excluded quest and mod poles
function this.isPoleId(id)
    if type(id) ~= "string" then return false end
    local l = id:lower()
    if this.EXCLUDED[l] then return false end
    if l == this.POLE_ID then return true end
    local n = #this.POLE_DOCK_SUFFIX
    return #l >= n and l:sub(-n) == this.POLE_DOCK_SUFFIX
end

--- the ab01wlFishingRod weapon, or nil when Abot's Water Life is not in the load order
function this.rodObject()
    if not (tes3 and tes3.getObject) then return nil end
    local ok, obj = pcall(tes3.getObject, this.ROD_ID)
    if not ok or obj == nil then return nil end
    local weapon = tes3.objectType and tes3.objectType.weapon
    if weapon ~= nil and get(obj, "objectType") ~= weapon then return nil end
    return obj
end

function this.activeNow()
    return config.enabled == true and config.abotFishingRodEnabled == true
end

local function charGenPending()
    local g = tes3.findGlobal and tes3.findGlobal("CharGenState")
    local v = get(g, "value")
    return v ~= nil and v ~= -1
end

local function isCyrMod(name)
    return type(name) == "string" and name:lower() == this.CYRODIIL
end

--- true when a reference, container or NPC was placed by (or its record belongs to) Cyr_Main.esm
function this.fromCyrodiil(ref)
    if ref == nil then return false end
    if isCyrMod(get(ref, "sourceMod")) then return true end
    return isCyrMod(get(get(ref, "baseObject"), "sourceMod"))
end

local function inCyrodiilCell()
    local cell = tes3.getPlayerCell and tes3.getPlayerCell()
    return isCyrMod(get(cell, "sourceMod"))
end

local function firstData(stack)
    local vars = get(stack, "variables")
    if vars == nil then return nil end
    local ok, first = pcall(function()
        for _, d in pairs(vars) do return d end
        return nil
    end)
    if ok then return first end
    return nil
end

--- Everything the player carries that counts: pole stacks (with their counts) and how many rods.
local function look(player, rod)
    local poles, counts, rods = {}, {}, 0
    for _, stack in pairs(player.object.inventory) do
        local item = stack.object
        local id = get(item, "id")
        if type(id) == "string" and id:lower() == this.ROD_ID:lower() then
            rods = rods + (stack.count or 0)
        elseif this.isPoleId(id) then
            local n = stack.count or 0
            if n > 0 then
                local key = id:lower()
                counts[key] = (counts[key] or 0) + n
                poles[#poles + 1] = { item = item, key = key, stack = stack }
            end
        end
    end
    return poles, counts, rods
end

--- how many copies in a stack carry item data (0 when none or unreadable)
local function dataCount(stack)
    local vars = get(stack, "variables")
    if vars == nil then return 0 end
    local ok, n = pcall(function()
        local c = 0
        for _ in pairs(vars) do c = c + 1 end
        return c
    end)
    if ok then return n end
    return 0
end

--- the persistent table of held-back Cyr_Main.esm poles (lower-case pole id -> count), created on demand
function this.protectedPoles(player)
    local data = get(player, "data")
    if type(data) ~= "table" then return {} end
    if type(data.mwpp_cyrPoles) ~= "table" then data.mwpp_cyrPoles = {} end
    return data.mwpp_cyrPoles
end

local function putBack(player, pole, data)
    pcall(tes3.addItem, { reference = player, item = pole, itemData = data, count = 1, playSound = false,
        updateGUI = false })
    pcall(tes3ui.forcePlayerInventoryUpdate)
end

--- One pole becomes one rod. Returns true when it did; on any failure the pole is put back.
local function swapOne(player, rod, entry)
    local pole = entry.item
    local isStolen, stolenFrom = false, nil
    local okS, a, b = pcall(tes3.getItemIsStolen, { item = pole })
    if okS then isStolen, stolenFrom = a, b end

    -- tes3.removeItem takes copies without item data first. When every copy carries item data, name the copy
    -- to remove, and read its owner before it is gone.
    local data = nil
    local count = get(entry.stack, "count") or 0
    if dataCount(entry.stack) >= count then
        data = firstData(entry.stack)
        if data == nil then return false end
    end
    local owner, requirement = get(data, "owner"), get(data, "requirement")
    local okR, removed = pcall(tes3.removeItem, { reference = player, item = pole, itemData = data, count = 1,
        playSound = false, updateGUI = false })
    if not okR or (removed or 0) < 1 then return false end

    local okA, added = pcall(tes3.addItem, { reference = player, item = rod, count = 1, playSound = false,
        updateGUI = false })
    if not okA or (added or 0) < 1 then
        putBack(player, pole, data)
        return false
    end

    if isStolen and type(stolenFrom) == "table" then
        for _, who in ipairs(stolenFrom) do
            pcall(tes3.setItemIsStolen, { item = rod, from = who, stolen = true })
        end
    end
    if owner ~= nil then
        local okD, created = pcall(tes3.addItemData, { to = player, item = rod, updateGUI = false })
        if okD and created then
            created.owner = owner
            if requirement ~= nil then created.requirement = requirement end
        end
    end
    tes3ui.forcePlayerInventoryUpdate()
    return true
end

local function run(player, rod)
    local poles, counts, rods = look(player, rod)
    local cyr = lastCyr or inCyrodiilCell()
    local held = this.protectedPoles(player)
    local function base(key)
        if snapshot then return snapshot[key] or 0 end
        return held[key] or 0
    end
    local swapped = 0
    if cyr then
        for key, n in pairs(counts) do
            local rise = n - base(key)
            if rise > 0 then held[key] = (held[key] or 0) + rise end
        end
    elseif rods == 0 then
        for _, entry in ipairs(poles) do
            local rise = counts[entry.key] - base(entry.key)
            if rise > 0 and swapOne(player, rod, entry) then
                counts[entry.key] = counts[entry.key] - 1
                swapped = 1
                logInfo("[mwpluginpatches] Abot's Water Life: a fishing pole (%s) became the fishing rod.", entry.item.id)
                break
            end
        end
    end
    for key, n in pairs(held) do
        local have = counts[key] or 0
        if type(n) ~= "number" or have <= 0 then
            held[key] = nil
        elseif n > have then
            held[key] = have
        end
    end
    snapshot = counts
    return swapped
end

--- Looks at the player's inventory once and applies the rules. Returns how many poles became a rod (0 or 1).
function this.check()
    if busy or not this.activeNow() then return 0 end
    if not (tes3 and tes3.player and tes3.mobilePlayer) then return 0 end
    if charGenPending() then return 0 end
    local rod = this.rodObject()
    if not rod then return 0 end
    busy = true
    local ok, result = pcall(run, tes3.player, rod)
    busy = false
    if not ok then
        mwse.log("[mwpluginpatches] Abot's Water Life fishing rod: %s", tostring(result))
        return 0
    end
    return result
end

-- Handlers never return a value: that would claim the event and hide it from every later handler.
function this.onLoaded()
    snapshot, lastCyr, busy = nil, false, false
    this.check()
end

function this.onLook()
    this.check()
end

function this.onCellChanged()
    lastCyr = false
    this.check()
end

function this.onContainerClosed(e)
    lastCyr = this.fromCyrodiil(get(e, "reference"))
    this.check()
end

function this.onPostInfoResponse(e)
    local command = get(e, "command")
    if type(command) ~= "string" or not command:lower():find("additem", 1, true) then return end
    local ref = get(e, "reference")
    if ref ~= nil then lastCyr = this.fromCyrodiil(ref) end
    this.check()
end

function this.onActivate(e)
    if get(e, "activator") ~= tes3.player then return end
    local target = get(e, "target")
    if target == nil then return end
    lastCyr = this.fromCyrodiil(target)
    if this.isPoleId(get(get(target, "baseObject"), "id")) and this.activeNow() then
        timer.delayOneFrame(function() this.check() end)
    end
end

function this.isRegistered()
    return registered
end

function this.init()
    if registered then return this.activeNow() end
    if not config.enabled then return false end
    if not this.rodObject() then return false end
    if type(event) ~= "table" or type(event.register) ~= "function" then return false end
    event.register(tes3.event.loaded, this.onLoaded)
    event.register(tes3.event.activate, this.onActivate, { priority = -1000 })
    event.register(tes3.event.containerClosed, this.onContainerClosed)
    event.register(tes3.event.menuEnter, this.onLook)
    event.register(tes3.event.menuExit, this.onLook)
    event.register(tes3.event.cellChanged, this.onCellChanged)
    event.register(tes3.event.postInfoResponse, this.onPostInfoResponse)
    registered = true
    if tes3.player then this.check() end
    return this.activeNow()
end

return this