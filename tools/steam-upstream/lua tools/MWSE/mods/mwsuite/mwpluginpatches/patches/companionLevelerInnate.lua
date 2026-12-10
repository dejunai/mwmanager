local logInfo = require("suitelog").info
-- Companion Leveler's Ability List shows only the class abilities it teaches (kl_ab_* spells it tracks in its own
-- data), so a companion whose NPC or creature record already carries powers and abilities shows none. This wraps
-- the menu from outside (companionLeveler\menus\abilityList.lua stays as released) and lists the actor's own
-- abilities and powers under an "Innate" heading below Companion Leveler's list, for every companion. Read only:
-- the entries can't be forgotten from this menu.
-- Updates to Companion Leveler: the section is added after the wrapped createWindow, or, if that function is
-- gone, when the Ability List menu (kl_abList_menu) opens (uiActivated). The list is found by Companion
-- Leveler's named parts (kl_abList_block, kl_abList_listItem_<n>), not by child position. If the layout is not
-- recognised, one log line is written and the patch stays off for the session. By MW Conflict Tools Team.

local config = require("mwpluginpatches.config")

local this = {}
local MENU = "kl_abList_menu"
local wrapped = false

--- The actor's own abilities and powers (not Companion Leveler's kl_* spells), sorted by name.
function this.innate(reference)
    local out = {}
    local obj = reference and reference.object
    if not obj then return out end
    local kinds = { [tes3.spellType.ability] = "Ability", [tes3.spellType.power] = "Power" }
    local seen = {}
    local ok, err = pcall(function()
        -- its own spells, then its race's abilities (an NPC's race gives them; they aren't in its spell list)
        local race = obj.objectType == tes3.objectType.npc and obj.race or nil
        for _, list in ipairs({ obj.spells or false, race and race.abilities or false }) do
            if list then
                for _, spell in pairs(list) do
                    local kind = spell and kinds[spell.castType]
                    if kind and not seen[spell.id] and not spell.id:lower():find("^kl_") then
                        seen[spell.id] = true
                        out[#out + 1] = { name = spell.name or spell.id, kind = kind }
                    end
                end
            end
        end
    end)
    if not ok then logInfo("[Companion Leveler innate] reading %s's spells failed: %s", tostring(obj.id), tostring(err)) end
    table.sort(out, function(a, b) return a.name < b.name end)
    return out
end

local BLOCK = "kl_abList_block"
local LIST_ITEM = "kl_abList_listItem_"
local HEADING = "Innate:"
local MAX_LIST_ITEMS = 1000
local disabled = false      -- the Ability List no longer has the shape this patch knows: off for the rest of the session
local abList                -- companionLeveler.menus.abilityList, when it loads
local warned = {}

-- Logs a message the first time only.
local function warnOnce(key, message, ...)
    if warned[key] then return end
    warned[key] = true
    logInfo(message, ...)
end

-- Companion Leveler's own version number (tables.version), for the log only: it says nothing about the menu's layout.
local function versionInfo()
    local ok, tables = pcall(require, "companionLeveler.tables")
    if ok and type(tables) == "table" and tables.version ~= nil then
        return " (Companion Leveler " .. tostring(tables.version) .. ")"
    end
    return ""
end

local function id(name)
    local ok, value = pcall(tes3ui.registerID, name)
    return ok and value or nil
end

local function findChild(element, name)
    if not element or type(element.findChild) ~= "function" then return nil end
    local key = id(name)
    if key == nil then return nil end
    local ok, child = pcall(element.findChild, element, key)
    return ok and child or nil
end

local function childrenOf(element)
    local ok, children = pcall(function()
        local children = element.children
        if children == nil then return nil end
        local n = #children          -- must be a list
        return n >= 0 and children or nil
    end)
    return ok and children or nil
end

-- Depth-first over an element's descendants.
local function walk(element, visit, depth)
    local children = childrenOf(element)
    if not children or depth > 12 then return nil end
    for _, child in ipairs(children) do
        local found = visit(child) or walk(child, visit, depth + 1)
        if found then return found end
    end
    return nil
end

local function scrollContent(pane)
    local okHas, has = pcall(function() return type(pane.getContentElement) == "function" end)
    if not (okHas and has) then return nil end
    local ok, content = pcall(pane.getContentElement, pane)
    -- a plain element returns itself: only a real scroll pane has a separate content element
    return ok and content and content ~= pane and content or nil
end

-- The scroll pane's content element, where Companion Leveler puts its ability list. Found by Companion Leveler's
-- named elements, not by position, so an added wrapper does not break it:
--   1. the scroll pane inside kl_abList_block (the element with getContentElement),
--   2. the parent of a list entry kl_abList_listItem_<n>,
--   3. the old fixed path block > thin border > scroll pane.
function this.findContent(menu)
    local block = findChild(menu, BLOCK) or menu
    local content = walk(block, scrollContent, 0)
    if content then return content, "scroll pane" end

    for i = 1, MAX_LIST_ITEMS do
        local item = findChild(block, LIST_ITEM .. i)
        if item then
            local ok, parent = pcall(function() return item.parent end)
            if ok and parent then return parent, "list item" end
        end
    end

    local children = childrenOf(block)
    local border = children and children[1]
    local inner = border and childrenOf(border)
    local pane = inner and inner[1]
    content = pane and scrollContent(pane)
    if content then return content, "index" end
    return nil
end

local function hasHeading(content)
    return walk(content, function(child)
        local ok, text = pcall(function() return child.text end)
        return ok and text == HEADING or nil
    end, 0) ~= nil
end

-- Adds the Innate section to the open Ability List. The menu is rebuilt each time it opens; the heading check keeps
-- a second call (the uiActivated fallback after the wrap) from adding it twice.
function this.addSection(reference)
    if disabled then return false end
    local menu = tes3ui.findMenu(id(MENU))
    if not menu then return false end
    local content = this.findContent(menu)
    local usable = false
    if content then
        local ok, has = pcall(function() return type(content.createLabel) == "function" end)
        usable = ok and has
    end
    if not usable then
        disabled = true
        warnOnce("shape", "[mwpluginpatches] Companion Leveler%s: the Ability List layout is not the one this patch "
            .. "knows, innate abilities not shown for this session.", versionInfo())
        return false
    end
    if hasHeading(content) then return true end

    local spells = this.innate(reference)
    local heading = content:createLabel({ text = HEADING })
    heading.color = tes3ui.getPalette(tes3.palette.headerColor)
    heading.borderTop = 8
    if #spells == 0 then
        content:createLabel({ text = "None" }).color = tes3ui.getPalette(tes3.palette.disabledColor)
    end
    for _, s in ipairs(spells) do
        content:createLabel({ text = string.format("%s (%s)", s.name, s.kind) })
    end
    menu:updateLayout()
    return true
end

local function addSafely(reference)
    local ok, err = pcall(this.addSection, reference)
    if not ok then
        warnOnce("error", "[mwpluginpatches] Companion Leveler: innate abilities not shown: %s", tostring(err))
    end
end

-- Fallback when abilityList.createWindow cannot be wrapped: every menu that opens, filtered to kl_abList_menu.
local function onUiActivated(e)
    local ok, isList = pcall(function() return e and e.element and e.element.id == id(MENU) end)
    if not (ok and isList) then return end
    local reference
    if type(abList) == "table" then
        local okRef, ref = pcall(function() return abList.reference end)
        reference = okRef and ref or nil
    end
    addSafely(reference)
end

function this.init()
    if wrapped then return true end
    if not (config.enabled and config.companionLevelerInnateEnabled and config.isCompanionLevelerInstalled()) then
        return false
    end
    local ok, loaded = pcall(require, "companionLeveler.menus.abilityList")
    abList = ok and type(loaded) == "table" and loaded or nil

    if abList and type(abList.createWindow) == "function" then
        local original = abList.createWindow
        abList.createWindow = function(reference, ...)
            local results = { original(reference, ...) }
            local actor = reference
            if actor == nil then
                local okRef, ref = pcall(function() return abList.reference end)
                actor = okRef and ref or nil
            end
            addSafely(actor)
            return unpack(results)
        end
        wrapped = true
        logInfo("[mwpluginpatches] Companion Leveler: Ability List also shows innate abilities and powers.")
        return true
    end

    if abList and event and type(event.register) == "function" then
        local registered = pcall(event.register, "uiActivated", onUiActivated)
        if registered then
            wrapped = true
            logInfo("[mwpluginpatches] Companion Leveler: Ability List also shows innate abilities and powers "
                .. "(through uiActivated: createWindow not found).")
            return true
        end
    end

    warnOnce("missing", "[mwpluginpatches] Companion Leveler: Ability List not found, innate abilities not shown.")
    return false
end

return this
