local logInfo = require("suitelog").info
-- Abot's Water Life, Abot's Where Are All Birds Going, and Creatures and Critters, with More QuickLoot:
-- some Water Life corpses (fish, crabs, snails) have no death inventory; Abot's script hands out the
-- ingredient only when the corpse is activated normally. More QuickLoot's menu is built from the
-- inventory as it stands, so it shows those corpses empty. A handler at a higher priority than
-- More QuickLoot's own sets block and claim only when the dead creature's script is one of those
-- ingredient-on-activate scripts (pinned from the plugin data) AND the reference inventory is
-- actually empty, so a normal activation reaches Abot's script. Creatures that already carry loot
-- (vanilla slaughterfish and dreugh, sharks, the TR addon's sea life, drowned corpses, and the
-- rest) keep the QuickLoot menu, as do Water Life ducks, geese and similar, which AddItem onto
-- the corpse when they die. Where Are All Birds Going (abot) and Creatures and Critters
-- (Danae et al.) were checked the same way: their creatures already carry loot or put it on the
-- corpse when they die, so nothing from those plugins is skipped. Each plugin is gated by its
-- own is-detected check; More QuickLoot must also be present. Event driven only (nothing per
-- frame, no logging while playing); no third-party files are edited. By MW Conflict Tools Team.

local config = require("mwpluginpatches.config")

local this = {}
local registered = false

this.EVENT = "herbert:MQL.pick_container"
this.PRIORITY = 1000

-- Water Life scripts that AddItem an ingredient on OnActivate of a dead corpse, not when it dies.
-- Slaughterfish, eyestar, molecrab and muck leech also have NPCO loot; they are skipped only
-- when the reference inventory is empty at event time.
this.WATER_LIFE_SCRIPTS = {
    ab01wlcrfishfreshscript = true,
    ab01wlcrfishsaltscript = true,
    ab01wlcrslaughterfishscript = true,
    ab01wlcrcrabscript = true,
    ab01wlcrsnailscript = true,
    ab01wlcreyestarscript = true,
    ab01wlcrmolecrabscript = true,
    ab01wlcrmuckleechscript = true,
}

-- Where Are All Birds Going and Creatures and Critters have no ingredient-on-activate scripts:
-- birds AddItem on death, then activate; Creatures and Critters almost all ship with NPCO loot.
this.BIRDS_SCRIPTS = {}
this.CRITTERS_SCRIPTS = {}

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

local function scriptId(obj)
    local id = get(get(obj, "script"), "id")
    return lower(id)
end

local function pluginOn(name)
    local fn = config[name]
    if type(fn) ~= "function" then return false end
    return fn() == true
end

function this.isIngredientScript(obj)
    local sid = scriptId(obj)
    if not sid then return false end
    if this.WATER_LIFE_SCRIPTS[sid] == true and pluginOn("isAbotWaterLifeActive") then return true end
    if this.BIRDS_SCRIPTS[sid] == true and pluginOn("isAbotBirdsActive") then return true end
    if this.CRITTERS_SCRIPTS[sid] == true and pluginOn("isCreaturesAndCrittersActive") then return true end
    return false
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
                if type(count) == "number" and count > 0 then return false end
            end
            return true
        end)
        if ok then return empty == true end
        return false
    end
    local ok, empty = pcall(function()
        for _, stack in pairs(inv) do
            local count = stack and stack.count
            if type(count) == "number" and count > 0 then return false end
        end
        return true
    end)
    if not ok then return false end
    return empty == true
end

function this.shouldSkipQuickLoot(ref)
    if get(ref, "isDead") ~= true then return false end
    if not (this.isIngredientScript(get(ref, "baseObject")) or this.isIngredientScript(get(ref, "object"))) then
        return false
    end
    return this.inventoryIsEmpty(ref)
end

function this.activeNow()
    return config.enabled == true and config.abotFishQuickLootEnabled == true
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
    if type(config.isAbotFishQuickLootActive) == "function" and not config.isAbotFishQuickLootActive() then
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
