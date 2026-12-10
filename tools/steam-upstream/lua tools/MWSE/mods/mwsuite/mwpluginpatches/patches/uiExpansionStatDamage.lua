--[[
UI Expansion's attribute and skill tooltips list the active spells that raise or lower the stat, and hide that part
(base value and list) when there are none. Damage (Damage Attribute or Skill from a disease, trap or creature) stays
after its spell has ended, so a damaged stat showed red with nothing listed. After UI Expansion has built its part,
any difference between the stat and its base that the listed spells don't account for is added as a "Damaged" line
(or "Other" when it raises the stat), and the part is shown. UI Expansion's files are not edited.
]]

local this = {}

local LAST = -1000                              -- the element's help: after UI Expansion's handler (priority 0)
-- negative_color and positive_color read flat grey (0.5) in game though Morrowind.ini sets them (traced
-- 2026-12-08); health_color and header_color load, with the same defaults (200,60,30 and 223,201,159)
local function negative() return tes3ui.getPalette("health_color") end
local function positive() return tes3ui.getPalette("header_color") end

local SKILL_ROWS = { MenuStat_misc_layout = true, MenuStat_minor_layout = true, MenuStat_major_layout = true }
local ATTRIBUTES = { "agility", "endurance", "intellegence", "luck", "personality", "speed", "strength", "willpower" }

-- UI Expansion's part: the last child of the tooltip, its first label "Base value: N" or "Raw value: N"
local function uieBlock(tooltip)
    local block = tooltip.children[#tooltip.children]
    local first = block and block.children[1]
    if first and first.text and first.text:find("%d") then return block end
end

-- what the listed rows add up to: UI Expansion writes each as "+N" or "-N" in its last label
local function listed(block)
    local sum = 0
    for _, row in ipairs(block.children) do
        local last = row.children[#row.children]
        local n = last and last.text and tonumber(last.text:match("^([+-]%d+)$"))
        if n and #row.children >= 2 then sum = sum + n end
    end
    return sum
end

function this.addDamage(tooltip, stat)
    local block = tooltip and uieBlock(tooltip)
    if not (block and stat) then return false end
    local missing = math.floor(stat.current - stat.base - listed(block) + 0.5)
    if missing == 0 then return false end
    local row = block:createBlock()
    row.flowDirection = "left_to_right"
    row.widthProportional = 1.0
    row.autoWidth = true
    row.autoHeight = true
    row.borderLeft = 10
    row.borderRight = 10
    row.borderTop = 4
    row:createLabel({ text = missing < 0 and "Damaged" or "Other" })
    local amount = row:createLabel({ text = string.format("%+d", missing) })
    amount.color = missing < 0 and negative() or positive()
    amount.borderLeft = 2
    amount.absolutePosAlignX = 1.0
    block.visible = true
    tooltip:updateLayout()
    return true
end

local function onHelp(kind, property)
    return function(e)
        local mobile = tes3.mobilePlayer
        local id = e.source:getPropertyInt(property)
        local stat = mobile and mobile[kind] and mobile[kind][id + 1]
        this.addDamage(tes3ui.findHelpLayerMenu("HelpMenu"), stat)
    end
end

local onAttribute = onHelp("attributes", "MenuStat_attribute_strength")
local onSkill = onHelp("skills", "MenuStat_message")

function this.init()
    event.register(tes3.event.uiActivated, function(e)
        if not e.newlyCreated then return end
        for _, part in ipairs(ATTRIBUTES) do
            local row = e.element:findChild("MenuStat_attribute_layout_" .. part)
            if row then row:registerAfter("help", onAttribute, LAST) end
        end
    end, { filter = "MenuStat" })
    event.register(tes3.event.uiRefreshed, function(e)
        local pane = e.element:findChild("PartScrollPane_pane")
        if not pane then return end
        for _, row in ipairs(pane.children) do
            if SKILL_ROWS[row.name] then row:registerAfter("help", onSkill, LAST) end
        end
    end, { filter = "MenuStat_scroll_pane" })
end

return this
