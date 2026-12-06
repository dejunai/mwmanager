local logInfo = require("suitelog").info
-- UI Expansion's ingredient search (alchemy menu, picking an ingredient) matches all four effects of an
-- ingredient, so an effect you have not discovered yet still keeps it listed. Here an ingredient stays only when
-- its name or an effect you know matches; with Alchemical Knowledge's effect filter set, only effects of that
-- kind count (Fortify Attribute + "intelligence" = Fortify Intelligence). The search text is also kept for the
-- next ingredient slot until the alchemy menu closes. No mod's files are edited. By MW Conflict Tools Team.

local config = require("mwpluginpatches.config")

local this = {}
local lastSearch

local function searchFilter()
    local ok, common = pcall(require, "UI Expansion.common")
    local map = ok and type(common) == "table" and common.inventorySelectTypeFilterMap
    return map and map.ingredient
end

local function akFilteredEffect()
    local ok, ak = pcall(require, "alchemicalKnowledge.common")
    return ok and type(ak) == "table" and ak.filteredEffect or nil
end

-- Effects the player can see: the first floor(alchemy / fWortChanceValue), plus any Alchemical Knowledge learned.
function this.known(ingredient, i)
    local shown = math.floor(tes3.mobilePlayer.alchemy.current / tes3.findGMST(tes3.gmst.fWortChanceValue).value)
    if i <= shown then return true end
    local learned = tes3.player.data.alchemyKnowledge and tes3.player.data.alchemyKnowledge[ingredient.id]
    return learned ~= nil and learned[i] == true
end

function this.onFilter(e)
    if e.type ~= "ingredient" or e.filter == false or not e.item or e.item.objectType ~= tes3.objectType.ingredient then
        return
    end
    local filter = searchFilter()
    local text = filter and filter.searchBlock and filter:getSearchText()   -- the box shown now, not a stale value
    if not text then return end
    text = string.lower(text)
    if string.find(string.lower(e.item.name or ""), text, 1, true) then return end
    local only = akFilteredEffect()
    local item = e.item
    for i, id in ipairs(item.effects) do
        if id >= 0 and (not only or only.id == id) and this.known(item, i) then
            local name = tes3.getMagicEffectName({ effect = id, attribute = item.effectAttributeIds[i],
                skill = item.effectSkillIds[i] })
            if name and string.find(string.lower(name), text, 1, true) then return end
        end
    end
    e.filter = false
end

function this.onSelectMenu(e)
    if not e.newlyCreated or tes3ui.getInventorySelectType() ~= "ingredient" or not tes3ui.findMenu("MenuAlchemy") then
        return
    end
    local filter = searchFilter()
    if not filter then return end
    e.element:registerBefore("destroy", function()
        lastSearch = filter.searchBlock and filter:getSearchText() or nil
    end)
    if lastSearch and filter.searchBlock then
        filter.searchBlock.input.text = lastSearch
        filter.searchBlock.input.color = filter.searchTextColor or tes3ui.getPalette("normal_color")
        filter:setFilterText(string.lower(lastSearch))
    end
end

function this.onAlchemyMenu(e)
    lastSearch = nil
    if e.newlyCreated then e.element:registerBefore("destroy", function() lastSearch = nil end) end
end

function this.init()
    if not (config.enabled and config.alchemySearchEnabled and config.isUIExpansionActive()) then return false end
    event.register(tes3.event.filterInventorySelect, this.onFilter, { priority = -100 })
    event.register(tes3.event.uiActivated, this.onSelectMenu, { filter = "MenuInventorySelect", priority = -100 })
    event.register(tes3.event.uiActivated, this.onAlchemyMenu, { filter = "MenuAlchemy" })
    logInfo("[mwpluginpatches] UI Expansion: ingredient search uses only known effects and keeps its text.")
    return true
end

return this
