local suiteScript = require("suitescript")
local logInfo = require("suitelog").info
-- Shrine blessing boxes ("What blessing do you ask for?") from any mod's shrine script:
--   * a box with no Cancel gets one; it closes the box and sets the shrine's QuestionState back to 0, the
--     variable every shrine script made from the vanilla template waits on (no QuestionState: no Cancel, since
--     the shrine could not be asked again);
--   * every blessing button shows that blessing's spell tooltip on hover. The spell comes from the shrine
--     script's Cast or AddSpell for that choice, or, if the script is missing, from the button's name, id,
--     or a small alias table (Cure Disease, Cure Blight, Cure Poison). A choice that casts more than one
--     spell lists them all. Yes, No, OK, Cancel and a choice that only opens another box get no tooltip.
-- No mod's files are edited. By MW Conflict Tools Team.

local config = require("mwpluginpatches.config")

local this = {}
local idMessage = tes3ui.registerID("MenuMessage_message")
-- the engine's ids (read from Morrowind.exe): the button row is MenuMessage_button_layout, each button is MenuMessage_button;
-- there is no MenuMessage_button_0
local idLayout = tes3ui.registerID("MenuMessage_button_layout")
local idButton = tes3ui.registerID("MenuMessage_button")
local idCancel = tes3ui.registerID("MenuMessage_CancelButton")   -- Right Click Menu Exit presses this one
local lastActivated
local spellsByName
local parsedByScript = {}

-- button labels that never grant a blessing (a way out, a confirmation, or "I cannot pay")
local exitLabel = {
    cancel = true, no = true, yes = true, ok = true, okay = true, nevermind = true,
}

-- when the shrine script cannot be read, these short labels still resolve to the vanilla shrine spells
local aliases = {
    ["cure disease"] = "Cure Common Disease Other",
    ["cure blight"] = "Cure Blight Disease",
    ["cure poison"] = "Cure Poison Touch",
    ["cure common disease"] = "Cure Common Disease Other",
    ["cure infection"] = "Cure Common Disease Other",
    ["cleanse poison"] = "Cure Poison Touch",
}

local function patEsc(s)
    return (s:gsub("(%p)", "%%%1"))
end

local function stripComment(line)
    local out, inq = {}, false
    for i = 1, #line do
        local c = line:sub(i, i)
        if inq then
            out[#out + 1] = c
            if c == '"' then inq = false end
        elseif c == '"' then
            inq = true
            out[#out + 1] = c
        elseif c == ";" then
            break
        else
            out[#out + 1] = c
        end
    end
    return (table.concat(out):match("^%s*(.-)%s*$")) or ""
end

local function scriptLines(text)
    local lines = {}
    for line in (text .. "\n"):gmatch("([^\r\n]*)\r?\n") do
        line = stripComment(line)
        if line ~= "" then lines[#lines + 1] = line end
    end
    return lines
end

local function quoted(s)
    local r = {}
    for q in s:gmatch('"([^"]*)"') do r[#r + 1] = q end
    return r
end

local function spellIdsIn(line)
    local ids, pos, low = {}, 1, line:lower()
    while true do
        local a, b = low:find("cast%s*,?%s*", pos)
        local c, d = low:find("addspell%s*,?%s*", pos)
        local s, e
        if a and (not c or a < c) then s, e = a, b
        elseif c then s, e = c, d
        else break end
        local rest = line:sub(e + 1)
        local id
        local q = rest:sub(1, 1)
        if q == '"' then
            id = rest:match('^"([^"]+)"')
        elseif q == "'" then
            id = rest:match("^'([^']+)'")
        else
            id = rest:match("^([%a_][%w_]*)")
            if id and id:lower() == "player" then id = nil end
        end
        if id then ids[#ids + 1] = id end
        pos = e + 1
    end
    return ids
end

local function buttonIndex(line, btnVar)
    local low = line:lower()
    local v = patEsc(btnVar:lower())
    return low:match("^%s*if%s*%(%s*" .. v .. "%s*==%s*(%d+)%s*%)")
        or low:match("^%s*elseif%s*%(%s*" .. v .. "%s*==%s*(%d+)%s*%)")
end

local function isStateIf(line, stateVar)
    return line:lower():match("^%s*if%s*%(%s*" .. patEsc(stateVar:lower()) .. "%s*==")
end

-- walk one shrine script into { { buttons = {...}, spells = { [0] = {ids}, ... } }, ... }
local function parseBoxes(text)
    local ls = scriptLines(text)
    local boxes = {}
    for i, line in ipairs(ls) do
        if line:lower():find("messagebox", 1, true) then
            local qs = quoted(line)
            if #qs >= 2 then
                local buttons = {}
                for n = 2, #qs do buttons[#buttons + 1] = qs[n] end
                local stateVar, stateVal
                for j = i + 1, math.min(i + 8, #ls) do
                    local v, n = ls[j]:match("^[Ss]et%s+([%a_][%w_]*)%s+[Tt]o%s+(%-?%d+)")
                    if v then
                        if tonumber(n) ~= 0 then stateVar, stateVal = v, n end
                        break
                    end
                    local low = ls[j]:lower()
                    if low:match("^%s*if%f[%s%(]") or low:match("^%s*elseif%f[%s%(]")
                        or low:match("^%s*endif%f[%s%c]") or low:match("^%s*return%f[%s%c]")
                        or low == "endif" or low == "return" then
                        break
                    end
                end
                local start
                if stateVar then
                    local pat = "^%s*if%s*%(%s*" .. patEsc(stateVar:lower()) .. "%s*==%s*" .. patEsc(stateVal) .. "%s*%)"
                    for j = i + 1, #ls do
                        if ls[j]:lower():match(pat) then start = j; break end
                    end
                end
                if not start then
                    for j = i + 1, #ls do
                        if ls[j]:lower():find("getbuttonpressed", 1, true) then start = j; break end
                    end
                end
                local spells = {}
                if start then
                    local btnVar, gbp = "button", nil
                    for j = start, #ls do
                        local v = ls[j]:match("^[Ss]et%s+([%a_][%w_]*)%s+[Tt]o%s+[Gg]et[Bb]utton[Pp]ressed")
                        if v then btnVar, gbp = v, j; break end
                        if j > start and ls[j]:lower():find("getbuttonpressed", 1, true) then
                            gbp = j; break
                        end
                    end
                    if not gbp and ls[start]:lower():find("getbuttonpressed", 1, true) then gbp = start end
                    if gbp then
                        local j = gbp + 1
                        while j <= #ls do
                            if ls[j]:lower():find("getbuttonpressed", 1, true) then break end
                            if stateVar and isStateIf(ls[j], stateVar) then break end
                            local idx = buttonIndex(ls[j], btnVar)
                            if idx then
                                local ids = {}
                                local k = j + 1
                                while k <= #ls do
                                    if buttonIndex(ls[k], btnVar)
                                        or ls[k]:lower():find("getbuttonpressed", 1, true)
                                        or (stateVar and isStateIf(ls[k], stateVar)) then
                                        break
                                    end
                                    local found = spellIdsIn(ls[k])
                                    for _, id in ipairs(found) do ids[#ids + 1] = id end
                                    k = k + 1
                                end
                                spells[tonumber(idx)] = ids
                                j = k
                            else
                                j = j + 1
                            end
                        end
                    end
                end
                boxes[#boxes + 1] = { message = qs[1], buttons = buttons, spells = spells }
            end
        end
    end
    return boxes
end

local function buttonsMatch(scriptButtons, uiButtons)
    if #uiButtons < #scriptButtons then return false end
    for i = 1, #scriptButtons do
        if scriptButtons[i]:lower() ~= uiButtons[i]:lower() then return false end
    end
    for i = #scriptButtons + 1, #uiButtons do
        if uiButtons[i]:lower() ~= "cancel" then return false end
    end
    return true
end

-- ids granted by each UI button, in order (empty table if that choice casts nothing)
function this.spellsFromScript(text, uiButtons)
    if not (text and uiButtons) then return end
    local found
    for _, box in ipairs(parseBoxes(text)) do
        if buttonsMatch(box.buttons, uiButtons) then
            found = box
            -- prefer the blessing-choice box if several share a prefix (donation Yes/No vs a later box)
            if box.message and box.message:lower():find("what blessing", 1, true) then break end
        end
    end
    if not found then return end
    local out = {}
    for i = 1, #uiButtons do
        out[i] = found.spells[i - 1] or {}
    end
    return out
end

local function asSpell(obj)
    if obj and obj.objectType == tes3.objectType.spell then return obj end
end

function this.spellFor(text)
    if not (text and text ~= "") then return end
    local obj = asSpell(tes3.getObject(text))
    if obj then return obj end
    if not spellsByName then
        spellsByName = {}
        for spell in tes3.iterateObjects(tes3.objectType.spell) do
            if spell.name then
                local key = spell.name:lower()
                spellsByName[key] = spellsByName[key] or spell
            end
        end
    end
    obj = spellsByName[text:lower()]
    if obj then return obj end
    local alias = aliases[text:lower()]
    if alias then
        return asSpell(tes3.getObject(alias)) or spellsByName[alias:lower()]
    end
end

local function resolveIds(ids)
    local spells = {}
    if not ids then return spells end
    for _, id in ipairs(ids) do
        local obj = this.spellFor(id)
        if obj then spells[#spells + 1] = obj end
    end
    return spells
end

local function effectText(eff)
    if not eff or eff.id == nil or eff.id == -1 then return end
    local ok, me = pcall(function() return tes3.getMagicEffect(eff.id) end)
    local name = (ok and me and me.name) or ("effect " .. tostring(eff.id))
    local bits = { name }
    if eff.min or eff.max then
        local a, b = eff.min or 0, eff.max or eff.min or 0
        if a == b then bits[#bits + 1] = tostring(a)
        else bits[#bits + 1] = tostring(a) .. "-" .. tostring(b) end
    end
    if eff.duration and eff.duration ~= 0 then
        bits[#bits + 1] = "for " .. tostring(eff.duration) .. "s"
    end
    return table.concat(bits, " ")
end

local function showSpells(spells)
    if #spells == 1 then
        tes3ui.createTooltipMenu({ spell = spells[1] })
        return
    end
    local tip = tes3ui.createTooltipMenu()
    if not (tip and tip.createLabel) then
        tes3ui.createTooltipMenu({ spell = spells[1] })
        return
    end
    for i, spell in ipairs(spells) do
        if i > 1 and tip.createDivider then tip:createDivider() end
        tip:createLabel({ text = spell.name or spell.id })
        if spell.effects then
            for _, eff in ipairs(spell.effects) do
                local t = effectText(eff)
                if t then tip:createLabel({ text = t }) end
            end
        end
    end
    if tip.updateLayout then tip:updateLayout() end
end

local function scriptText(ref)
    if not ref then return end
    local ok, script = pcall(function() return ref.object and ref.object.script end)
    if not (ok and script) then return end
    local id = script.id or tostring(script)
    local cached = parsedByScript[id]
    if cached ~= nil then
        if cached == false then return end
        return cached, id
    end
    local okText, text = pcall(function() return script.text end)
    if not (okText and text and text ~= "") then
        parsedByScript[id] = false
        return
    end
    parsedByScript[id] = text
    return text, id
end

local function shrineState(ref)
    local ok, ctx = pcall(suiteScript.context, ref)
    if ok and ctx then
        local ok2, v = pcall(function() return ctx.QuestionState end)
        if ok2 and v ~= nil then return ctx end
    end
end

function this.onActivate(e)
    if e.activator == tes3.player then lastActivated = e.target end
end

function this.onMenuMessage(e)
    if not e.newlyCreated then return end
    local menu = e.element
    local msg = menu:findChild(idMessage)
    if not (msg and msg.text and msg.text:lower():find("blessing")) then return end
    local row = menu:findChild(idLayout)
    if not row then
        local first = menu:findChild(idButton)
        row = first and first.parent
    end
    if not row then return end
    local labels, buttons = {}, {}
    local hasCancel = false
    for _, b in ipairs(row.children) do
        local text = b.text
        if text and text ~= "" then
            labels[#labels + 1] = text
            buttons[#buttons + 1] = b
            if text:lower() == "cancel" or text:lower() == "no" then hasCancel = true end
        end
    end
    local fromScript
    local text = scriptText(lastActivated)
    if text then fromScript = this.spellsFromScript(text, labels) end
    for i, b in ipairs(buttons) do
        local label = labels[i]
        if not exitLabel[label:lower()] then
            local spells = resolveIds(fromScript and fromScript[i])
            if #spells == 0 then
                local one = this.spellFor(label)
                if one then spells = { one } end
            end
            if #spells > 0 then
                b:register(tes3.uiEvent.help, function() showSpells(spells) end)
            end
        end
    end
    local ref = lastActivated
    local ctx = ref and shrineState(ref)
    if not hasCancel and ctx then
        local cancel = row:createButton({ id = idCancel, text = "Cancel" })
        cancel:register(tes3.uiEvent.mouseClick, function()
            local c = shrineState(ref)
            if c then c.QuestionState = 0 end
            menu:destroy()
            tes3ui.leaveMenuMode()
        end)
    end
    menu:updateLayout()
end

function this.init()
    if not (config.enabled and config.shrineMenusEnabled) then return false end
    event.register(tes3.event.activate, this.onActivate, { priority = -1000 })
    event.register(tes3.event.uiActivated, this.onMenuMessage, { filter = "MenuMessage" })
    return true
end

return this
