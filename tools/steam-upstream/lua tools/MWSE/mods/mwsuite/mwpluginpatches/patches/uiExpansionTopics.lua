--[[
UI Expansion colours the dialogue topics once, on MenuDialog's first preUpdate, and from there on only when one of
the rows it coloured is clicked. MenuDialog's uiActivated comes before the game has built any topic row: a mod that
lays the menu out right there (ImmersiveTravel does, for NPCs who offer travel) spends that one shot on an empty
list, and every topic stays amber for the whole conversation. Which handler runs first changes with the number of
handlers, as MWSE's sort doesn't keep the order of equal priorities.

So the handlers after this one on preUpdate wait until a topic row exists. The engine ignores what preUpdate
returns, and its own handler has already run by then. This handler never unregisters itself: two handlers doing
that inside one event is a crash (see RESUME).

UI Expansion also keeps, on each topic row, the response the topic gave when it first coloured it
(MenuDialog_UIEXP_info), and greys the row only once that response has been heard. A conversation that moves a
quest on (Caius Cosades's orders) changes which response a topic gives, so the row kept asking about one never
heard: asked topics stayed amber, while those whose response hadn't changed greyed as usual. The kept response is
cleared on every preUpdate here, between clicks, so each refresh looks up the one the topic gives now.
]]

local logInfo = require("suitelog").info

local this = {}

local FIRST = 1000000                       -- the element's preUpdate: before any painter
local FIRST_EVENT = 9999                    -- uiActivated: before any mod can lay the menu out

local TOPIC = "MenuDialog_a_topic"
local KEPT_INFO = "MenuDialog_UIEXP_info"

local function forgetKeptResponses(menu)
    local pane = menu:findChild("MenuDialog_topics_pane")
    pane = pane and pane:findChild("PartScrollPane_pane")
    if not pane then return end
    for _, row in ipairs(pane.children) do
        if row.name == TOPIC and row:getPropertyObject(KEPT_INFO) ~= nil then row:removeProperty(KEPT_INFO) end
    end
end

local function waitForTopics(e)
    if not e.source:findChild(TOPIC) then return false end
    forgetKeptResponses(e.source)
end

function this.init()
    event.register(tes3.event.uiActivated, function(e)
        if e.newlyCreated then e.element:registerAfter("preUpdate", waitForTopics, FIRST) end
    end, { filter = "MenuDialog", priority = FIRST_EVENT })
    logInfo("[mwpluginpatches] UI Expansion: topic colours wait until the topic list exists.")
end

return this
