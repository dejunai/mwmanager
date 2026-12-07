
local logInfo = require("suitelog").info
-- Hide the dialogue Barter button when the speaker has no barter
-- gold and nothing the engine would currently put in the buy list.
-- Equipped items, gold coins and bound items are skipped, matching
-- the vanilla barter list. Items in containers (and loose items)
-- the speaker owns in the same cell are included. Sold-out restock
-- slots do not count; stock is judged as it stands now, so a later
-- restock can bring the button back. A merchant with gold but no
-- stock, or stock but no gold, still offers Barter. Only NPCs whose
-- AI services offer Barter are touched. The button belongs to the
-- engine, which shows and hides it whenever the topic list is rebuilt,
-- so it is only ever hidden (visible = false), never destroyed. The
-- decision is made once each time MenuDialog is activated; later
-- updates of that menu only re-hide the button from the cached
-- decision, with no container scan. When a topic click rebuilds the
-- menu, the engine shows the button again and lays it out; hiding it
-- after that layout leaves it drawn but dead (2026-11-29, 5:36 PM PT),
-- so a re-hide asks for one menu layout on the next frame. That layout
-- finds the button already hidden and asks for nothing more. Nothing
-- runs every frame.
-- By MW Conflict Tools Team.

local config = require("mwpluginpatches.config")

local this = {}
local active = false

this.BUTTON_ID = "MenuDialog_service_barter"
this.HOOK_PROPERTY = "mwpluginpatches_emptyBarterHooked"
this.MENU_PRIORITY = -100

this.ITEM_TYPES = {
    alchemy = true,
    ammunition = true,
    apparatus = true,
    armor = true,
    book = true,
    clothing = true,
    ingredient = true,
    leveledItem = true,
    light = true,
    lockpick = true,
    miscItem = true,
    probe = true,
    repairItem = true,
    weapon = true,
}

function this.activeNow()
    return config.enabled == true and config.emptyBarterHideEnabled == true
end

local function buttonId()
    if tes3ui and type(tes3ui.registerID) == "function" then
        local ok, id = pcall(tes3ui.registerID, this.BUTTON_ID)
        if ok and id ~= nil then return id end
    end
    return this.BUTTON_ID
end

local function objectId(obj)
    if type(obj) == "string" then return obj end
    return obj and obj.id or nil
end

local function idsEqual(a, b)
    local ia, ib = objectId(a), objectId(b)
    if not ia or not ib then return a ~= nil and a == b end
    return string.lower(tostring(ia)) == string.lower(tostring(ib))
end

function this.actorFrom(mobileOrRef)
    if not mobileOrRef then return nil, nil end
    if mobileOrRef.reference then
        local ref = mobileOrRef.reference
        local actor = mobileOrRef.object or ref.object or ref.baseObject
        return actor, ref, mobileOrRef
    end
    if mobileOrRef.object or mobileOrRef.baseObject or mobileOrRef.inventory then
        local actor = mobileOrRef.object or mobileOrRef.baseObject or mobileOrRef
        return actor, mobileOrRef, nil
    end
    return mobileOrRef, mobileOrRef, nil
end

function this.currentBarterGold(mobileOrRef)
    if not mobileOrRef then return nil end
    local gold = mobileOrRef.barterGold
    if type(gold) == "number" then return gold end
    local actor = mobileOrRef.object
        or (mobileOrRef.reference and (mobileOrRef.reference.object or mobileOrRef.reference.baseObject))
        or mobileOrRef.baseObject
    gold = actor and actor.barterGold
    if type(gold) == "number" then return gold end
    return nil
end

function this.hasBarterGold(mobileOrRef)
    local gold = this.currentBarterGold(mobileOrRef)
    return type(gold) == "number" and gold > 0
end

function this.isGoldItem(item)
    if not item then return false end
    if item.isGold == true then return true end
    local id = objectId(item)
    if type(id) ~= "string" then return false end
    id = string.lower(id)
    return id == "gold_001" or string.match(id, "^gold_%d") ~= nil or string.match(id, "^gold_dae") ~= nil
end

function this.isBoundItem(item)
    if not item then return false end
    if item.isBound == true or item.isBoundItem == true then return true end
    local id = objectId(item)
    if type(id) ~= "string" then return false end
    id = string.lower(id)
    return string.match(id, "^bound[_%s%-]") ~= nil
end

function this.isItemType(item)
    if not item then return false end
    if item.objectType == nil then return true end
    local types = tes3 and tes3.objectType
    if type(types) == "table" then
        for name in pairs(this.ITEM_TYPES) do
            if types[name] ~= nil and item.objectType == types[name] then
                return true
            end
        end
        return false
    end
    return this.ITEM_TYPES[item.objectType] == true
end

-- Test real items only. A leveled list with mixed stock can produce a sellable item
-- even when its first entry cannot be sold. Unresolved or recursive stock keeps Barter visible.
function this.tradesItem(actor, reference, item, depth)
    if not item then return false end
    local leveled = tes3 and tes3.objectType and tes3.objectType.leveledItem
    if leveled and item.objectType == leveled then
        depth = depth or 0
        local list = item.list
        if depth >= 8 or not list or #list == 0 then return true end
        for _, node in ipairs(list) do
            if not node.object or this.tradesItem(actor, reference, node.object, depth + 1) then return true end
        end
        return false
    end
    if tes3 and type(tes3.checkMerchantTradesItem) == "function" then
        local ok, trades = pcall(tes3.checkMerchantTradesItem, {
            item = item,
            reference = reference or actor,
        })
        if ok and trades ~= nil then return trades == true end
    end
    if actor and type(actor.tradesItemType) == "function" and item.objectType ~= nil then
        local ok, trades = pcall(actor.tradesItemType, actor, item.objectType)
        if ok and trades ~= nil then return trades == true end
    end
    -- If the engine cannot be asked, treat the item as tradeable so
    -- Barter is not hidden by a missing API.
    return true
end

-- Current stock in one stack. Count 0 is sold out. A negative count
-- on an uninstanced record is the plugin restock amount (full stock
-- that has not been opened yet). Instances use the live count.
function this.stackCount(stack, instanced)
    if not stack then return 0 end
    local count = stack.count
    if type(count) ~= "number" then return 1 end
    if count > 0 then return count end
    if count < 0 and instanced ~= true then return math.abs(count) end
    return 0
end

local function eachStack(inventory, fn)
    if not inventory then return end
    if type(inventory) == "table" or type(inventory) == "userdata" then
        local ok = pcall(function()
            for _, stack in pairs(inventory) do
                if stack and fn(stack) then return true end
            end
        end)
        if ok then return end
    end
    if type(inventory.iterator) == "function" then
        pcall(function()
            for stack in inventory:iterator() do
                if stack and fn(stack) then return end
            end
        end)
    end
end

function this.equippedCount(actor, mobile, item)
    if not item then return 0 end
    local count = 0
    local equipment = actor and actor.equipment
    if equipment then
        local ok = pcall(function()
            for _, eq in pairs(equipment) do
                local eqItem = eq and (eq.object or eq.item or eq)
                if eqItem and (eqItem == item or idsEqual(eqItem, item)) then
                    count = count + 1
                end
            end
        end)
        if not ok then count = 0 end
    end
    if mobile then
        local function ready(stack, extra)
            local readyItem = stack and (stack.object or stack.item or stack)
            if readyItem and (readyItem == item or idsEqual(readyItem, item)) then
                local n = extra
                if type(n) ~= "number" or n < 1 then n = 1 end
                if count < n then count = n end
            end
        end
        ready(mobile.readiedWeapon)
        ready(mobile.readiedShield)
        ready(mobile.readiedAmmo, mobile.readiedAmmoCount)
    end
    return count
end

function this.stackIsSellable(stack, actor, reference, mobile, instanced)
    if not stack then return false end
    local item = stack.object or stack.item
    if not item then return false end
    if this.isGoldItem(item) or this.isBoundItem(item) then return false end
    if item.isCarriable == false then return false end
    if not this.isItemType(item) then return false end
    local qty = this.stackCount(stack, instanced)
    if qty <= 0 then return false end
    qty = qty - this.equippedCount(actor, mobile, item)
    if qty <= 0 then return false end
    return this.tradesItem(actor, reference, item) == true
end

function this.inventoryHasSellable(inventory, actor, reference, mobile, instanced)
    if not inventory then return false end
    local found = false
    eachStack(inventory, function(stack)
        if this.stackIsSellable(stack, actor, reference, mobile, instanced) then
            found = true
            return true
        end
    end)
    return found
end

local function isInstanceObject(obj)
    if not obj then return false end
    if obj.isInstance == true then return true end
    if obj.isInstance == false then return false end
    return obj.baseObject ~= nil and obj.baseObject ~= obj
end

function this.ownerIsActor(owner, actor, reference)
    if not owner then return false end
    if actor and (owner == actor or owner == actor.baseObject) then return true end
    if reference then
        if owner == reference then return true end
        if reference.baseObject and owner == reference.baseObject then return true end
        if reference.object and owner == reference.object then return true end
    end
    local actorId = objectId(actor) or objectId(reference and (reference.baseObject or reference.object or reference))
    return actorId ~= nil and idsEqual(owner, actorId)
end

function this.isOwnedByActor(ref, actor, speaker)
    if not ref then return false end
    local owner
    if tes3 and type(tes3.getOwner) == "function" then
        local ok, got = pcall(tes3.getOwner, { reference = ref })
        if ok then owner = got end
    end
    if owner == nil then
        owner = ref.owner or (ref.attachments and ref.attachments.variables and ref.attachments.variables.owner)
    end
    -- Faction ownership is not merchant stock; only this NPC/creature.
    if owner and owner.objectType ~= nil and tes3 and tes3.objectType and tes3.objectType.faction
        and owner.objectType == tes3.objectType.faction then
        return false
    end
    if owner and owner.isFaction == true then return false end
    return this.ownerIsActor(owner, actor, speaker)
end

local function objectTypeValue(name)
    local types = tes3 and tes3.objectType
    return type(types) == "table" and types[name] or nil
end

function this.speakerCell(mobile, reference)
    if reference and reference.cell then return reference.cell end
    if mobile and mobile.cell then return mobile.cell end
    if tes3 and tes3.player and tes3.player.cell then return tes3.player.cell end
    return nil
end

local function eachReference(cell, typeFilter, fn)
    if not cell then return false end
    local iter = cell.iterateReferences
    if type(iter) ~= "function" then return false end
    local ok, scanned = pcall(function()
        if typeFilter ~= nil then
            for ref in cell:iterateReferences(typeFilter) do
                if ref and fn(ref) then return true end
            end
        else
            for ref in cell:iterateReferences() do
                if ref and fn(ref) then return true end
            end
        end
        return false
    end)
    if not ok then return false end
    return true, scanned
end

function this.ownedStockInCell(actor, reference, mobile)
    local cell = this.speakerCell(mobile, reference)
    if not cell then return false, false end
    local containerType = objectTypeValue("container")
    local found = false
    local scanned, hit = eachReference(cell, containerType, function(ref)
        if ref.disabled or ref.deleted then return false end
        if not this.isOwnedByActor(ref, actor, reference) then return false end
        local obj = ref.object or ref.baseObject
        local inv = obj and obj.inventory
        if this.inventoryHasSellable(inv, actor, reference, mobile, isInstanceObject(obj)) then
            found = true
            return true
        end
    end)
    if found then return true, true end
    if scanned ~= true then return false, false end

    -- Vanilla also puts loose items the merchant owns in the same cell
    -- into the buy list (OpenMW TradeWindow getItemsOwnedBy).
    local looseScanned = eachReference(cell, nil, function(ref)
        if ref.disabled or ref.deleted then return false end
        local obj = ref.object or ref.baseObject
        if obj and obj.inventory then return false end
        if not this.isOwnedByActor(ref, actor, reference) then return false end
        local fake = { object = obj, count = (ref.stackCount or ref.count or 1) }
        if this.stackIsSellable(fake, actor, reference, mobile, true) then
            found = true
            return true
        end
    end)
    if looseScanned ~= true then
        -- Container scan succeeded; failing the loose-item walk should
        -- not hide a chest we already know is empty, so still "scanned".
        return found, true
    end
    return found, true
end

function this.hasSellableItems(mobileOrRef)
    local actor, reference, mobile = this.actorFrom(mobileOrRef)
    if not actor and not reference then
        return false, false
    end
    local inventory, instanced
    if mobile and mobile.inventory then
        inventory, instanced = mobile.inventory, true
    elseif actor and actor.inventory then
        inventory, instanced = actor.inventory, isInstanceObject(actor)
    elseif reference and reference.object and reference.object.inventory then
        inventory, instanced = reference.object.inventory, isInstanceObject(reference.object)
    end
    if this.inventoryHasSellable(inventory, actor, reference, mobile or mobileOrRef, instanced) then
        return true, true
    end
    return this.ownedStockInCell(actor, reference, mobile or mobileOrRef)
end

function this.shouldHideBarter(mobileOrRef)
    if not this.activeNow() then return false end
    local gold = this.currentBarterGold(mobileOrRef)
    if type(gold) ~= "number" or gold > 0 then return false end
    local has, scanned = this.hasSellableItems(mobileOrRef)
    if has then return false end
    if scanned ~= true then return false end
    return true
end

-- Every AI merchant flag that puts an item type in the barter list:
-- weapons 0x1 .. misc items 0x400, magic items 0x1000, potions 0x2000.
-- Spells, training, spellmaking, enchanting and repair are not barter.
this.BARTER_MASK = 0x37FF
this.BARTER_FLAGS = {
    "bartersAlchemy", "bartersApparatus", "bartersArmor", "bartersBooks",
    "bartersClothing", "bartersEnchantedItems", "bartersIngredients",
    "bartersLights", "bartersLockpicks", "bartersMiscItems", "bartersProbes",
    "bartersRepairTools", "bartersWeapons",
}

local function readField(obj, key)
    if obj == nil then return nil end
    local ok, v = pcall(function() return obj[key] end)
    if ok then return v end
    return nil
end

local function bandMask(flags, mask)
    if bit and type(bit.band) == "function" then return bit.band(flags, mask) end
    local result, place = 0, 1
    while flags > 0 and mask > 0 do
        if flags % 2 == 1 and mask % 2 == 1 then result = result + place end
        flags, mask, place = math.floor(flags / 2), math.floor(mask / 2), place * 2
    end
    return result
end

-- true or false from the speaker's AI services, or nil when no AI
-- config can be read.
function this.aiOffersBarter(mobileOrRef)
    if not mobileOrRef then return nil end
    local actor, reference = this.actorFrom(mobileOrRef)
    local candidates = {
        actor,
        readField(actor, "baseObject"),
        reference and readField(reference, "baseObject"),
    }
    for _, obj in ipairs(candidates) do
        local ai = readField(obj, "aiConfig")
        if ai ~= nil then
            local known = false
            for _, key in ipairs(this.BARTER_FLAGS) do
                local v = readField(ai, key)
                if type(v) == "boolean" then
                    known = true
                    if v then return true end
                end
            end
            if known then return false end
            local flags = readField(ai, "merchantFlags")
            if type(flags) == "number" then
                return bandMask(flags, this.BARTER_MASK) ~= 0
            end
        end
    end
    return nil
end

-- The AI config decides when it can be read; otherwise the engine's
-- own visibility of the button is used.
function this.offersBarter(mobileOrRef, button)
    local ai = this.aiOffersBarter(mobileOrRef)
    if ai ~= nil then return ai end
    return button ~= nil and readField(button, "visible") == true
end

-- Hide only. The engine owns MenuDialog_service_barter and sets its
-- visibility while rebuilding the topic list; a destroyed button makes
-- that engine code crash on a missing element.
-- Returns hidden, changed: changed is true only when the button was showing.
local function hideButton(button)
    if not button then return false, false end
    if readField(button, "visible") ~= false then
        pcall(function() button.visible = false end)
        return true, true
    end
    return true, false
end

-- One menu layout on the next frame, never from inside the engine's own update or layout pass
-- (the button may not be laid out again in the middle of ui_updateDialogueTopics). Skipped when
-- the dialogue menu has closed or been replaced by then. One request at a time.
local layoutPending = false
this.layouts = 0   -- deferred layouts run, for the tests

function this.requestLayout(menu)
    if layoutPending or not menu or type(menu.updateLayout) ~= "function" then return false end
    if not (timer and type(timer.delayOneFrame) == "function") then return false end
    layoutPending = true
    local ok = pcall(timer.delayOneFrame, function()
        layoutPending = false
        if tes3ui and type(tes3ui.findMenu) == "function" then
            local found, current = pcall(tes3ui.findMenu, "MenuDialog")
            if not found or current ~= menu then return end
        end
        this.layouts = this.layouts + 1
        pcall(function() menu:updateLayout() end)
    end, timer.real)
    if not ok then layoutPending = false end
    return ok
end

function this.findBarterButton(menu)
    if not menu or type(menu.findChild) ~= "function" then return nil end
    local ok, button = pcall(function() return menu:findChild(buttonId()) end)
    if ok and button then return button end
    ok, button = pcall(function() return menu:findChild(this.BUTTON_ID) end)
    if ok then return button end
    return nil
end

-- One decision per MenuDialog activation: { mobile = speaker, hide = bool }.
-- Only one dialogue menu exists at a time.
local decision = nil
this.scans = 0   -- number of full stock checks, for the tests

function this.resetDecision()
    decision = nil
end

function this.currentDecision()
    return decision
end

local function speakerOf(menu, mobile)
    if mobile == nil and type(menu.getPropertyObject) == "function" then
        local ok, got = pcall(function() return menu:getPropertyObject("PartHyperText_actor") end)
        if ok then mobile = got end
    end
    return mobile
end

function this.hideBarterIfEmpty(menu, mobile)
    if not this.activeNow() then return false end
    if not menu then return false end
    mobile = speakerOf(menu, mobile)
    local button = this.findBarterButton(menu)
    if not button then return false end
    if decision == nil or decision.mobile ~= mobile then
        local hide = false
        if this.offersBarter(mobile, button) then
            this.scans = this.scans + 1
            hide = this.shouldHideBarter(mobile) == true
        end
        decision = { mobile = mobile, hide = hide }
    end
    if not decision.hide then return false end
    local hidden, changed = hideButton(button)
    if changed then this.requestLayout(menu) end
    return hidden
end

function this.onMenuDialog(e)
    if not this.activeNow() then return end
    if not e or not e.element then return end
    local menu = e.element
    decision = nil   -- a fresh decision for each activation
    this.hideBarterIfEmpty(menu)
    if type(menu.registerAfter) == "function" then
        local hooked = false
        if type(menu.getPropertyBool) == "function" then
            hooked = menu:getPropertyBool(this.HOOK_PROPERTY) == true
        end
        if not hooked then
            menu:registerAfter("update", function()
                this.hideBarterIfEmpty(menu)
            end)
            if type(menu.setPropertyBool) == "function" then
                pcall(function() menu:setPropertyBool(this.HOOK_PROPERTY, true) end)
            end
        end
    end
end

function this.init()
    if active then
        return true
    end
    if not this.activeNow() then
        return false
    end
    if type(event) ~= "table" or type(event.register) ~= "function" then
        return false
    end
    event.register("uiActivated", this.onMenuDialog, { filter = "MenuDialog", priority = this.MENU_PRIORITY })
    active = true
    logInfo("[mwpluginpatches] Barter is hidden when the speaker has no barter gold and nothing the engine would currently sell.")
    return true
end

return this
