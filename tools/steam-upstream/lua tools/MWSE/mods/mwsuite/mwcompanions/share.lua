--[[
mwcompanions share: in a living NPC's inventory (Companion Share), what it wears is framed the way your own
inventory frames your equipped items (menu_icon_equip / menu_icon_magic_equip), so under a robe you can still tell
which cuirass of several it chose. An armor tooltip there gives the rating from the NPC's armor skill, not yours.
Pickpocketing is left alone.
]]
local config = require("mwcompanions.config")

local this = {}

-- the engine's own .tga paths: a direct .dds load got Kezyma's UI Remastered grey frame, and the player's tiles then showed it too
local EQUIP = "Textures\\menu_icon_equip.tga"
local MAGIC_EQUIP = "Textures\\menu_icon_magic_equip.tga"

-- the share's owner objects are looked up once per opening, not once per tile (a bag has hundreds): the menu and the
-- NPC found for it. Only a found owner is kept, so a menu whose properties are not set yet is asked again, and
-- the menu being opened or closed drops it.
local cachedMenu, cachedRef

--- the NPC whose inventory the menu shows, if it's a living actor's share
function this.owner(menu)
    if not (config.enabled and config.shareEquipped and menu) then return nil end
    if menu:getPropertyInt("MenuContents_PickPocket") == 1 then return nil end
    if cachedRef and cachedMenu == menu then
        local mob = cachedRef.mobile
        if mob and not mob.isDead then return cachedRef end
        cachedMenu, cachedRef = nil, nil
        return nil
    end
    local ref = menu:getPropertyObject("MenuContents_ObjectRefr")
    if not (ref and ref.mobile) then          -- an actor's share also names its mobile (Party Alchemy reads this one)
        local actor = menu:getPropertyObject("MenuContents_Actor")
        ref = actor and actor.reference
    end
    local mob = ref and ref.mobile
    if not mob or mob.isDead then return nil end
    cachedMenu, cachedRef = menu, ref
    return ref
end

function this.forget()
    cachedMenu, cachedRef = nil, nil
end

local function find(el, prefix)
    if el.text and el.text:sub(1, #prefix) == prefix then return el end
    for _, child in ipairs(el.children or {}) do
        local hit = find(child, prefix)
        if hit then return hit end
    end
end

--- rewrites the tooltip's armor rating with the owner's; returns the rating written
function this.rateFor(tooltip, item, owner)
    if not (tooltip and item.objectType == tes3.objectType.armor) then return nil end
    local prefix = tes3.findGMST(tes3.gmst.sArmorRating).value
    local label = find(tooltip, prefix)
    if not label then return nil end
    local rating = math.floor(item:calculateArmorRating(owner.mobile))
    label.text = string.format("%s: %d", prefix, rating)
    return rating
end

function this.onTileUpdated(e)
    local owner = this.owner(e.menu)
    local worn = owner and owner.object:hasItemEquipped(e.item, e.itemData)
    if not owner then return end
    if worn then
        e.element.contentPath = e.item.enchantment and MAGIC_EQUIP or EQUIP
    end
    if e.item.objectType == tes3.objectType.armor then
        local item = e.item
        e.element:registerAfter("help", function()
            local menu = tes3ui.findMenu("MenuContents")
            local who = this.owner(menu)
            if who then pcall(this.rateFor, tes3ui.findHelpLayerMenu("HelpMenu"), item, who) end
        end)
    end
end

function this.register()
    event.register(tes3.event.itemTileUpdated, this.onTileUpdated, { filter = "MenuContents" })
    event.register(tes3.event.uiActivated, this.forget, { filter = "MenuContents", priority = 100 })
    event.register(tes3.event.menuExit, this.forget)
end

return this
