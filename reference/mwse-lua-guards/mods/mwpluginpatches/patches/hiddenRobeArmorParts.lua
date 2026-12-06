local logInfo = require("suitelog").info
-- Hidden Robe Armor (Merlord) hides pauldrons and bracers under a robe by body-part slot: only parts placed on the
-- pauldron and wrist slots. 138 pauldrons in a large load order (Tamriel_Data, MCA, OAAB rebalances...) draw the
-- shoulder on the upper-arm and forearm slots instead, so they still showed; and it hides them on the player only.
-- Here, following Hidden Robe Armor's switches and blacklist, every part a pauldron or bracer draws is hidden,
-- whatever slot it is on, on anyone wearing a robe (NPCs too: a modded pauldron given to Jiub showed through his
-- robe). Hidden Robe Armor's files are not edited. By MW Conflict Tools Team.

local config = require("mwpluginpatches.config")

local this = {}
local hra                     -- Hidden Robe Armor's settings, reread when a menu closes (its MCM saves them)

local function settings()
    if not hra then
        hra = mwse.loadConfig("hiddenArmorRobes", { hidePauldrons = true, hideBracers = true, blacklist = {} })
        hra.blacklist = hra.blacklist or {}
    end
    return hra
end

function this.switchFor(slot)
    if slot == tes3.armorSlot.leftPauldron or slot == tes3.armorSlot.rightPauldron then return "hidePauldrons" end
    if slot == tes3.armorSlot.leftBracer or slot == tes3.armorSlot.rightBracer then return "hideBracers" end
end

function this.onBodyPartAssigned(e)
    if not e.reference or not e.object or e.object.objectType ~= tes3.objectType.armor then return end
    local switch = this.switchFor(e.object.slot)
    local s = settings()
    -- Hidden Robe Armor is on unless saved off
    if not switch or s.enabled == false or s[switch] == false or s.blacklist[e.object.id:lower()] then return end
    local ok, robe = pcall(tes3.getEquippedItem, { actor = e.reference, objectType = tes3.objectType.clothing,
        slot = tes3.clothingSlot.robe })
    robe = ok and robe or nil
    if robe and not s.blacklist[robe.object.id:lower()] then return false end
end

function this.installed()
    return (lfs and lfs.fileexists and lfs.fileexists("Data Files/MWSE/mods/mer/hiddenRobeArmor/main.lua")) or false
end

function this.init()
    if not (config.enabled and config.hiddenRobeArmorPartsEnabled and this.installed()) then return false end
    event.register(tes3.event.bodyPartAssigned, this.onBodyPartAssigned)
    event.register(tes3.event.menuExit, function() hra = nil end)
    logInfo("[mwpluginpatches] Hidden Robe Armor: every part of a pauldron or bracer is hidden under a robe.")
    return true
end

return this
