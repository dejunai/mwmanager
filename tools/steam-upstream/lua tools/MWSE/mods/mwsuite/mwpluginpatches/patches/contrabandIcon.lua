local logInfo = require("suitelog").info
-- Buying Game refuses contraband offered to a merchant who enforces the ban, ends the conversation and adds a
-- bounty. Its "Contraband" tooltip shows only above its Mercantile thresholds, so the offer could be made with no
-- warning. While bartering, every item in your inventory that this merchant would report gets a small red mark,
-- like UI Expansion's stolen-from-this-vendor mark (same icon, tinted, on the other side of the tile). The check
-- is Buying Game's own: its forbidden list, its Khajiit moon sugar exemption, its smugglers and merchants with
-- Alarm 0. Buying Game's files are not edited. By MW Conflict Tools Team.

local config = require("mwpluginpatches.config")

local this = {}
local active = false

this.ICON = "icons/ui_exp/ownership_indicator.dds"
this.NAME = "mwpp_contraband"   -- the mark's element id: found again on the next tile update, never added twice
this.COLOR = { 1.0, 0.2, 0.2 }

--- Would offering this item to this merchant set off Buying Game's contraband crime? (as its onBarterOffer)
function this.reported(item, merchant, bg)
    if not (item and merchant and bg and bg.forbidden) then return false end
    if not bg.forbidden[item.id] then return false end
    local obj = merchant.object
    -- only an NPC has a race (a creature merchant has none)
    if obj and obj.objectType == tes3.objectType.npc and obj.race and obj.race.id == "Khajiit"
        and item.id == "ingred_moon_sugar_01" then
        return false
    end
    local base = obj and obj.baseObject
    if bg.smuggler and base and bg.smuggler[base.id] then return false end
    if merchant.alarm == 0 then return false end
    return true
end

function this.onItemTileUpdated(e)
    -- our mark from an earlier update of this tile goes first: a tile is rebuilt in place, so the item may no longer
    -- be contraband (or the barter may be over), and marks must not pile up
    local old = e.element:findChild(this.NAME)
    if old then old:destroy() end
    local merchant = tes3ui.getServiceActor()
    if not merchant or not tes3ui.findMenu("MenuBarter") then return end
    local ok, common = pcall(require, "buyingGame.common")
    if not (ok and type(common) == "table" and this.reported(e.item, merchant, common.config)) then return end
    local icon = e.element:createImage({ id = this.NAME, path = this.ICON })
    icon.consumeMouseEvents = false
    icon.width = 16
    icon.height = 16
    icon.scaleMode = true
    icon.color = this.COLOR
    icon.absolutePosAlignX = 0.8
    icon.absolutePosAlignY = 0.75
end

function this.init()
    if active then return true end
    if not (config.enabled and config.contrabandIconEnabled and config.isBuyingGameInstalled()) then return false end
    event.register(tes3.event.itemTileUpdated, this.onItemTileUpdated, { filter = "MenuInventory" })
    active = true
    logInfo("[mwpluginpatches] Buying Game: contraband this merchant would report is marked in your inventory while bartering.")
    return true
end

return this
