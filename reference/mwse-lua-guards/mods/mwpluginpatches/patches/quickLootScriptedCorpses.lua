local logInfo = require("suitelog").info
-- More QuickLoot: a dead creature whose script runs when it is activated, and which carries nothing,
-- gets no QuickLoot menu, so a normal activation reaches its script.
-- Some creatures turn into something only when the corpse is activated normally (Abot's Water Life
-- fish, crabs and snails add their ingredient from OnActivate, and other mods do the same). More
-- QuickLoot's menu is built from the inventory as it stands, so it shows those corpses empty and the
-- script never runs. A handler at a higher priority than More QuickLoot's own sets block and claim
-- when all of these hold: the reference is a dead creature; its script has an OnActivate block; its
-- live inventory is empty. Works for every plugin, nothing is listed by name; only More QuickLoot
-- must be present. A creature that carries anything keeps the QuickLoot menu.
-- How a script is known to handle OnActivate: tes3script.byteCode is the compiled script, and the
-- OnActivate function compiles to the 16-bit opcode 0x1018 (bytes 0x18 0x10 in that order). The scan
-- runs once per script id on first use and the answer is cached; scripts are fixed after startup.
-- (Checked against 17,000 scripts in the Morrowind data: every script that really tests OnActivate
-- has the pair, and none without one does; a local variable named OnActivate or code after an early
-- "end" is not counted, which reading the source text would get wrong.) If the bytecode cannot be
-- read, the creature is not skipped. Event driven only (nothing per frame, no logging while
-- playing); no third-party files are edited. By MW Conflict Tools Team.

local config = require("mwpluginpatches.config")

local this = {}
local registered = false

this.EVENT = "herbert:MQL.pick_container"
this.PRIORITY = 1000

-- OnActivate compiles to opcode 0x1018, stored little-endian
this.ON_ACTIVATE_LO = 0x18
this.ON_ACTIVATE_HI = 0x10

local handlesActivateById = {}

local function get(t, k)
    if t == nil then return nil end
    local ok, v = pcall(function() return t[k] end)
    if ok then return v end
    return nil
end

local function lower(s)
    if type(s) ~= "string" then return nil end
    return s:lower()
end

-- true / false once the bytecode was read; nil when it could not be (not cached, not skipped)
function this.codeHasOnActivate(code)
    if code == nil then return nil end
    local ok, found = pcall(function()
        local n = #code
        if type(n) ~= "number" or n < 2 then return false end
        local lo, hi = this.ON_ACTIVATE_LO, this.ON_ACTIVATE_HI
        local prev = code[1]
        for i = 2, n do
            local b = code[i]
            if prev == lo and b == hi then return true end
            prev = b
        end
        return false
    end)
    if ok and type(found) == "boolean" then return found end
    return nil
end

function this.scriptHandlesActivate(script)
    local id = lower(get(script, "id"))
    if not id then return false end
    local cached = handlesActivateById[id]
    if cached ~= nil then return cached end
    local found = this.codeHasOnActivate(get(script, "byteCode"))
    if found == nil then return false end
    handlesActivateById[id] = found
    return found
end

function this.clearCache()
    handlesActivateById = {}
end

function this.hasActivateScript(obj)
    local script = get(obj, "script")
    if script == nil then return false end
    return this.scriptHandlesActivate(script)
end

-- Prefer the live reference inventory (resolved leveled lists included). If it cannot be read,
-- treat it as not empty so a corpse with loot is never skipped. Matches how More QuickLoot
-- itself walks ref.object.inventory / inventory.items, and mwsuite's pairs(inventory) loops.
function this.inventoryIsEmpty(ref)
    local obj = get(ref, "object") or get(ref, "baseObject")
    local inv = get(obj, "inventory")
    if inv == nil then return false end
    local items = get(inv, "items")
    if type(items) == "table" then
        local ok, empty = pcall(function()
            if #items == 0 then return true end
            for _, stack in ipairs(items) do
                local count = get(stack, "count")
                -- a negative count is a restocking stack, still loot; an unreadable count is not empty
                if type(count) ~= "number" or count ~= 0 then return false end
            end
            return true
        end)
        if ok then return empty == true end
        return false
    end
    local ok, empty = pcall(function()
        for _, stack in pairs(inv) do
            local count = stack and stack.count
            if type(count) ~= "number" or count ~= 0 then return false end
        end
        return true
    end)
    if not ok then return false end
    return empty == true
end

function this.shouldSkipQuickLoot(ref)
    if get(ref, "isDead") ~= true then return false end
    -- the inventory is read first: it is the cheaper check and the one that keeps a corpse with loot
    if not this.inventoryIsEmpty(ref) then return false end
    return this.hasActivateScript(get(ref, "baseObject")) or this.hasActivateScript(get(ref, "object"))
end

function this.activeNow()
    return config.enabled == true and config.quickLootScriptedCorpsesEnabled == true
end

function this.onPickContainer(e)
    if not this.activeNow() then return end
    if not e or not this.shouldSkipQuickLoot(e.ref) then return end
    e.block = true
    e.claim = true
end

function this.isRegistered()
    return registered
end

function this.init()
    if registered then return this.activeNow() end
    if not config.enabled then return false end
    if type(config.isQuickLootScriptedCorpsesActive) == "function" and not config.isQuickLootScriptedCorpsesActive() then
        return false
    end
    if type(event) ~= "table" or type(event.register) ~= "function" then
        return false
    end
    local filter = tes3 and tes3.objectType and tes3.objectType.creature
    event.register(this.EVENT, this.onPickContainer, { filter = filter, priority = this.PRIORITY })
    registered = true
    return this.activeNow()
end

return this