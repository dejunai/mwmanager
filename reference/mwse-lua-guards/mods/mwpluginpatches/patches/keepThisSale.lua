
local logInfo = require("suitelog").info
-- Keep This (Greguru / Diablo0987) marks inventory items so they are not dropped or sold, but its
-- barterOffer hook only treats an item as marked when the charge and condition in the offer tile
-- match the mark exactly. Offer tiles often have no itemData, or slightly different values, so a
-- marked item can still be sold and no message is shown. Dropping, which uses the world reference's
-- itemData, can still be blocked.
-- Here, Keep This's files are not edited. Marks are read from tes3.player.data.KeepThis_markedItems
-- and its MCM (enabled, preventSelling, showMessages) is honoured. An item is marked if any stored
-- key is its lowercased id, or starts with that id and a pipe; soul is compared only when both the
-- key and the item have one, and charge, condition and owner are ignored. A barterOffer handler at
-- priority 100 refuses an offer that already includes a marked item, and a registerBefore mouseClick
-- on player inventory tiles (MenuInventory, not already in the offer) stops a marked item being
-- placed in the offer. Merchant-side tiles and items being bought are left alone, and dropping is
-- untouched. By MW Conflict Tools Team.

local config = require("mwpluginpatches.config")

local this = {}
local active = false

this.DATA_KEY = "KeepThis_markedItems"
this.PRIORITY = 100
this.MESSAGE = "Keep This\n%s is marked. Remove it from the offer first."
this.FILE = "KeepThis/main.lua"

local hooked = setmetatable({}, { __mode = "k" })
local tileState = setmetatable({}, { __mode = "k" })

local function get(t, k)
    if t == nil then return nil end
    local ok, v = pcall(function() return t[k] end)
    if ok then return v end
    return nil
end

local function keepThisConfig()
    local ok, mod = pcall(require, "KeepThis.config")
    if ok and type(mod) == "table" and type(mod.config) == "table" then
        return mod.config
    end
    if mwse and type(mwse.loadConfig) == "function" then
        local loaded = mwse.loadConfig("KeepThis")
        if type(loaded) == "table" then return loaded end
    end
    return nil
end

local function keepThisAllowsSaleGuard()
    local cfg = keepThisConfig()
    if type(cfg) ~= "table" then return true end
    if cfg.enabled == false then return false end
    if cfg.preventSelling == false then return false end
    return true
end

local function showMessages()
    local cfg = keepThisConfig()
    if type(cfg) == "table" and cfg.showMessages == false then return false end
    return true
end

function this.saleGuardActive()
    return config.enabled == true
        and config.keepThisSaleEnabled == true
        and config.isKeepThisInstalled() == true
        and keepThisAllowsSaleGuard()
end

local function marks()
    local player = tes3 and tes3.player
    local data = get(player, "data")
    local marked = get(data, this.DATA_KEY)
    if type(marked) == "table" then return marked end
    return nil
end

local function itemSoul(itemData)
    local soul = get(itemData, "soul")
    local id = get(soul, "id")
    if id == nil then return nil end
    return string.lower(tostring(id))
end

local function keySoul(key)
    if type(key) ~= "string" then return nil end
    local s = key:match("|soul:([^|]+)")
    if s == nil or s == "" then return nil end
    return string.lower(s)
end

local function objectKey(object)
    if object == nil then return nil end
    local id = get(object, "id")
    if id == nil then return nil end
    return string.lower(tostring(id))
end

function this.isMarked(object, itemData)
    local markedItems = marks()
    local baseId = objectKey(object)
    if not markedItems or not baseId then return false end
    if markedItems[baseId] == true then return true end
    local prefix = baseId .. "|"
    local soul = itemSoul(itemData)
    for key, value in pairs(markedItems) do
        if value == true and type(key) == "string" then
            if key == baseId or key:sub(1, #prefix) == prefix then
                local stored = keySoul(key)
                if not (soul and stored and soul ~= stored) then
                    return true
                end
            end
        end
    end
    return false
end

local function objectName(object)
    local name = get(object, "name")
    if type(name) == "string" and name ~= "" then return name end
    local id = get(object, "id")
    if id ~= nil then return tostring(id) end
    return "Unknown item"
end

local function notify(object)
    if not showMessages() then return end
    if tes3 and type(tes3.messageBox) == "function" then
        tes3.messageBox(this.MESSAGE, objectName(object))
    end
end

function this.onBarterOffer(e)
    if not this.saleGuardActive() then return end
    if type(e) ~= "table" or e.selling == nil then return end
    for _, tile in ipairs(e.selling) do
        local object = get(tile, "item")
        if object and this.isMarked(object, get(tile, "itemData")) then
            notify(object)
            e.success = false
            e.block = true
            return false
        end
    end
end

local function menuName(menu)
    local name = get(menu, "name")
    if type(name) == "string" then return name end
    return nil
end

local function barterOpen()
    if not (tes3ui and type(tes3ui.findMenu) == "function") then return false end
    local ok, menu = pcall(tes3ui.findMenu, "MenuBarter")
    return ok and menu ~= nil
end

function this.onTileClick(e)
    if not this.saleGuardActive() then return end
    if not barterOpen() then return end
    local el = e and (e.source or e.target or e.element)
    local info = el and (tileState[el] or (el.parent and tileState[el.parent]))
    if not info then return end
    if info.menu ~= "MenuInventory" then return end
    if info.isBartered == true then return end
    if not this.isMarked(info.item, info.itemData) then return end
    notify(info.item)
    return false
end

local function hookElement(el)
    if el == nil or hooked[el] then return end
    if type(el.registerBefore) ~= "function" then return end
    hooked[el] = true
    el:registerBefore("mouseClick", this.onTileClick)
end

function this.onItemTileUpdated(e)
    if type(e) ~= "table" or e.element == nil or e.item == nil then return end
    local info = {
        item = e.item,
        itemData = e.itemData,
        isBartered = get(e.tile, "isBartered") == true,
        menu = menuName(e.menu),
    }
    tileState[e.element] = info
    hookElement(e.element)
    local icon = nil
    if type(e.element.findChild) == "function" then
        local ok, child = pcall(function() return e.element:findChild("itemTile_icon") end)
        if ok then icon = child end
    end
    if icon ~= nil then
        tileState[icon] = info
        hookElement(icon)
    end
end

function this.init()
    if active then return true end
    if not (config.enabled and config.keepThisSaleEnabled and config.isKeepThisInstalled()) then
        return false
    end
    if type(event) ~= "table" or type(event.register) ~= "function" then return false end
    local ev = (tes3 and tes3.event) or {}
    event.register(ev.barterOffer or "barterOffer", this.onBarterOffer, { priority = this.PRIORITY })
    event.register(ev.itemTileUpdated or "itemTileUpdated", this.onItemTileUpdated)
    active = true
    logInfo("[mwpluginpatches] Keep This: marked items stay out of the barter offer, and an offer that already has one is blocked.")
    return true
end

return this
