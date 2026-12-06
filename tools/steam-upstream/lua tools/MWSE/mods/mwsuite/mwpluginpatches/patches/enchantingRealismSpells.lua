
local logInfo = require("suitelog").info
-- Enchanting Realism (Expansion): asking an enchanter "- to enchant" or "Variety of Enchantments" gives the player
-- every spell Magicka Expanded tracks, so the enchanting menu offers every effect, and takes them back on menu exit.
-- That list also holds spells that aren't cast: the Weather Magic pack's "Ash Shell Paralysis" is a disease with a
-- Paralyze effect. Given to the player, it paralysed them as the conversation ended: frozen, while Modernized 1st
-- Person Experience's view roll built up into a slow lean (Galbedir, 2026-12-02). Magicka Expanded's own "add every
-- spell" helper skips diseases for this reason.
-- Here, around Enchanting Realism's handler (same event, one priority on each side), any spell it gave that isn't
-- cast (a disease, ability, curse or blight takes effect just by being had) is taken back at once, before it can
-- act. The castable ones stay for the menu, as Enchanting Realism means. Its files are not edited. By MW Conflict Tools Team.

local config = require("mwpluginpatches.config")

local this = {}
local ready = false
local TOPICS = { ["variety of enchantments"] = true, ["- to enchant"] = true }
local before                                  -- spell ids the player had when the answer started

--- a spell that takes effect just by being had, rather than being cast
function this.passive(spell)
    local t = spell and spell.castType
    return t ~= nil and t ~= tes3.spellType.spell and t ~= tes3.spellType.power
end

local function tracked()
    local ok, common = pcall(require, "OperatorJack.MagickaExpanded.common")
    return ok and type(common) == "table" and common.spells or {}
end

local function onBefore(e)
    before = nil
    local id = e.dialogue and e.dialogue.id
    if not (id and TOPICS[id:lower()] and tes3.player) then return end
    before = {}
    for _, spell in ipairs(tracked()) do
        if this.passive(spell) and tes3.player.object.spells:contains(spell) then before[spell.id] = true end
    end
end

local function onAfter()
    if not before then return end
    local had = before
    before = nil
    local taken = {}
    for _, spell in ipairs(tracked()) do
        if this.passive(spell) and not had[spell.id] and tes3.player.object.spells:contains(spell) then
            tes3.removeSpell({ reference = tes3.player, spell = spell })
            taken[#taken + 1] = spell.id
        end
    end
    if #taken > 0 then
        logInfo("[mwpluginpatches] Enchanting Realism: took back %d spell(s) that act just by being had: %s",
            #taken, table.concat(taken, ", "))
    end
end

function this.installed()
    return (lfs and lfs.fileexists
        and lfs.fileexists("Data Files/MWSE/mods/Enchanting Realism Expansion/main.lua")) or false
end

function this.init()
    if ready then return true end
    if config.enchantingRealismSpellsEnabled == false or not this.installed() then return false end
    event.register(tes3.event.postInfoResponse, onBefore, { priority = 1 })     -- Enchanting Realism: priority 0
    event.register(tes3.event.postInfoResponse, onAfter, { priority = -1 })
    ready = true
    logInfo("[mwpluginpatches] Enchanting Realism: diseases, abilities and curses it hands out for the enchanting "
        .. "menu are taken back at once.")
    return true
end

return this
