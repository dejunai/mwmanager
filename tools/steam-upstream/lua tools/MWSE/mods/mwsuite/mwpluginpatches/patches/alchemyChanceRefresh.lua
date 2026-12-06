require("suitelog")
-- Visible Alchemy Success Chance writes the success-chance label only when the
-- Alchemy menu is first created, so a later change to Alchemy, Intelligence or
-- Luck leaves the old figure on screen. refreshAlchemyChance() finds that
-- existing label (its text starts with "Chance") and writes the same formula
-- and spacing the other mod uses:
--   "Chance   " .. math.round(alchemy.current + intelligence.current/10 + luck.current/10, 2)
-- It never creates a second label, and does nothing when the menu is closed or
-- the label is missing. Events (only while the menu is open, nothing per frame):
-- uiActivated MenuAlchemy at priority -10 (after the other mod's create), 
-- skillRaised for alchemy, potionBrewed, magicEffectAdded and magicEffectRemoved
-- for a fortify, drain or absorb of alchemy, intelligence or luck on the player,
-- and equipped / unequipped on the player. Visible Alchemy Success Chance's
-- files are not edited. By MW Conflict Tools Team.

local config = require("mwpluginpatches.config")

local this = {}
local registered = false

this.MENU_ID = "MenuAlchemy"
this.LABEL_PREFIX = "Chance"
this.CHANCE_PREFIX = "Chance   "
this.UI_PRIORITY = -10

-- tes3.effect / tes3.skill / tes3.attribute values, with the MWSE numeric
-- fallbacks from Data Files/MWSE/core/lib/tes3/{effect,skill,attribute}.lua
this.EFFECT_FORTIFY_ATTRIBUTE = 79
this.EFFECT_DRAIN_ATTRIBUTE = 17
this.EFFECT_ABSORB_ATTRIBUTE = 85
this.EFFECT_FORTIFY_SKILL = 83
this.EFFECT_DRAIN_SKILL = 21
this.EFFECT_ABSORB_SKILL = 89
this.SKILL_ALCHEMY = 16
this.ATTR_INTELLIGENCE = 1
this.ATTR_LUCK = 7

local function const(group, name, fallback)
    local t = tes3 and tes3[group]
    local v = t and t[name]
    if type(v) == "number" then return v end
    return fallback
end

function this.effectIds()
    return {
        [const("effect", "fortifyAttribute", this.EFFECT_FORTIFY_ATTRIBUTE)] = "attribute",
        [const("effect", "drainAttribute", this.EFFECT_DRAIN_ATTRIBUTE)] = "attribute",
        [const("effect", "absorbAttribute", this.EFFECT_ABSORB_ATTRIBUTE)] = "attribute",
        [const("effect", "fortifySkill", this.EFFECT_FORTIFY_SKILL)] = "skill",
        [const("effect", "drainSkill", this.EFFECT_DRAIN_SKILL)] = "skill",
        [const("effect", "absorbSkill", this.EFFECT_ABSORB_SKILL)] = "skill",
    }
end

function this.alchemySkill()
    return const("skill", "alchemy", this.SKILL_ALCHEMY)
end

function this.intelligenceAttr()
    return const("attribute", "intelligence", this.ATTR_INTELLIGENCE)
end

function this.luckAttr()
    return const("attribute", "luck", this.ATTR_LUCK)
end

function this.activeNow()
    return config.enabled == true and config.alchemyChanceRefreshEnabled == true
end

function this.isRegistered()
    return registered
end

local function get(t, k)
    if type(t) ~= "table" and type(t) ~= "userdata" then return nil end
    local ok, v = pcall(function() return t[k] end)
    if ok then return v end
    return nil
end

function this.chanceValue()
    local mp = tes3 and tes3.mobilePlayer
    if not mp then return nil end
    local alc = get(get(mp, "alchemy"), "current")
    local int = get(get(mp, "intelligence"), "current")
    local luck = get(get(mp, "luck"), "current")
    if type(alc) ~= "number" or type(int) ~= "number" or type(luck) ~= "number" then
        return nil
    end
    return alc + int / 10 + luck / 10
end

function this.chanceText(value)
    return this.CHANCE_PREFIX .. math.round(value, 2)
end

function this.findChanceLabel(root)
    if root == nil then return nil end
    local text = get(root, "text")
    if type(text) == "string" and text:sub(1, #this.LABEL_PREFIX) == this.LABEL_PREFIX then
        return root
    end
    local children = get(root, "children")
    if type(children) == "table" then
        local n = #children
        if n > 0 then
            for i = 1, n do
                local found = this.findChanceLabel(children[i])
                if found then return found end
            end
        else
            for _, child in pairs(children) do
                if type(child) == "table" or type(child) == "userdata" then
                    local found = this.findChanceLabel(child)
                    if found then return found end
                end
            end
        end
    end
    return nil
end

function this.refreshAlchemyChance()
    if not this.activeNow() then return false end
    local findMenu = tes3ui and tes3ui.findMenu
    if type(findMenu) ~= "function" then return false end
    local ok, menu = pcall(findMenu, this.MENU_ID)
    if not ok or menu == nil then return false end
    local label = this.findChanceLabel(menu)
    if not label then return false end
    local value = this.chanceValue()
    if value == nil then return false end
    label.text = this.chanceText(value)
    local update = get(menu, "updateLayout")
    if type(update) == "function" then
        pcall(update, menu)
    end
    return true
end

function this.isPlayerRef(ref)
    if ref == nil then return false end
    local player = tes3 and tes3.player
    if player and ref == player then return true end
    local mp = tes3 and tes3.mobilePlayer
    local pref = mp and get(mp, "reference")
    if pref and ref == pref then return true end
    return false
end

function this.isPlayerActor(e)
    if not e then return false end
    local mp = tes3 and tes3.mobilePlayer
    if mp and get(e, "mobile") == mp then return true end
    if this.isPlayerRef(get(e, "reference")) then return true end
    if this.isPlayerRef(get(e, "target")) then return true end
    return false
end

local function effectField(e, key)
    if not e then return nil end
    local effect = get(e, "effect")
    local v = get(effect, key)
    if v ~= nil then return v end
    v = get(e, key)
    if v ~= nil then return v end
    return get(get(e, "effectInstance"), key)
end

function this.effectTouchesChance(e)
    if not e then return false end
    if not this.isPlayerActor(e) then return false end
    local effectId = get(e, "effectId")
    if effectId == nil then
        effectId = get(get(e, "effect"), "id")
    end
    local kind = this.effectIds()[effectId]
    if kind == "skill" then
        return effectField(e, "skill") == this.alchemySkill()
    end
    if kind == "attribute" then
        local attr = effectField(e, "attribute")
        return attr == this.intelligenceAttr() or attr == this.luckAttr()
    end
    return false
end

function this.onUiActivated()
    this.refreshAlchemyChance()
end

function this.onSkillRaised(e)
    if not e then return end
    if get(e, "skill") ~= this.alchemySkill() then return end
    this.refreshAlchemyChance()
end

function this.onPotionBrewed()
    this.refreshAlchemyChance()
end

function this.onMagicEffect(e)
    if this.effectTouchesChance(e) then
        this.refreshAlchemyChance()
    end
end

function this.onEquipped(e)
    if this.isPlayerActor(e) then
        this.refreshAlchemyChance()
    end
end

function this.init()
    if registered then return this.activeNow() end
    if not config.enabled then return false end
    if type(config.isVisibleAlchemySuccessChanceInstalled) == "function"
        and not config.isVisibleAlchemySuccessChanceInstalled() then
        return false
    end
    if type(event) ~= "table" or type(event.register) ~= "function" then
        return false
    end
    event.register("uiActivated", this.onUiActivated, { filter = this.MENU_ID, priority = this.UI_PRIORITY })
    event.register("skillRaised", this.onSkillRaised)
    event.register("potionBrewed", this.onPotionBrewed)
    event.register("magicEffectAdded", this.onMagicEffect)
    event.register("magicEffectRemoved", this.onMagicEffect)
    event.register("equipped", this.onEquipped)
    event.register("unequipped", this.onEquipped)
    registered = true
    return this.activeNow()
end

return this
