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

A response whose result runs ClearInfoActor (Djangos Dialogue does it on Background, so the line stays out of the
journal's topic list) wipes its own heard mark, firstHeardFrom, so UI Expansion kept its row amber for good. Such a
response is remembered here once heard (its id and the speaker's base id, in the save:
tes3.player.data.mwpluginpatches_clearedHeardBy; only these responses, so the list stays small), and its row is
greyed a frame after UI Expansion colours it, on the NPC it was heard from only: Background is one response for many
speakers, and each tells it separately. ClearInfoActor still
does its job: the journal is not changed.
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

local function clearedHeard()
    local data = tes3.player and tes3.player.data
    if not data then return {} end
    data.mwpluginpatches_clearedHeardBy = data.mwpluginpatches_clearedHeardBy or {}
    return data.mwpluginpatches_clearedHeardBy
end

-- the speaker's record id, lower case: every copy of an NPC tells the same things
local function speakerOf(ref)
    local base = ref and (ref.baseObject or ref.object)
    local id = base and base.id
    return type(id) == "string" and id:lower() or nil
end

-- a response heard that wipes its own heard mark
function this.onInfoResponse(e)
    local command = e.command and e.command:lower()
    if not (e.info and command and command:find("clearinfoactor", 1, true)) then return end
    local who = speakerOf(e.reference)
    if not who then
        local mobile = tes3ui and tes3ui.getServiceActor and tes3ui.getServiceActor()
        who = speakerOf(mobile and mobile.reference)
    end
    if not who then return end
    local heard = clearedHeard()
    heard[e.info.id] = heard[e.info.id] or {}
    heard[e.info.id][who] = true
end

-- grey the rows UI Expansion left new or unique whose response is one of those
function this.greyClearedRows(e)
    local pane = e.source:findChild("MenuDialog_topics_pane")
    pane = pane and pane:findChild("PartScrollPane_pane")
    local mobile = e.source:getPropertyObject("PartHyperText_actor")
    if not (pane and mobile) then return end
    local heard = clearedHeard()
    local who = speakerOf(mobile.reference)
    if not who then return end
    for _, row in ipairs(pane.children) do
        local state = row.name == TOPIC and row.widget and row.widget.state
        if state == 1 or state == 4 then
            local dialogue = row:getPropertyObject("PartHyperText_dialog")
            local info = row:getPropertyObject(KEPT_INFO) or (dialogue and dialogue:getInfo({ actor = mobile }))
            local by = info and heard[info.id]
            if by and info.firstHeardFrom == nil and by[who] then
                row.widget.state = 2
                row:triggerEvent("mouseLeave")
            end
        end
    end
end

-- greyed a frame later, once UI Expansion has coloured the rows: a preUpdate handler after its self-removing painter
-- would be a crash (see the top). Real time, as the game is paused in a menu.
local pending = false
local function greyNextFrame()
    if pending or next(clearedHeard()) == nil then return end
    pending = true
    timer.delayOneFrame(function()
        pending = false
        local menu = tes3ui.findMenu("MenuDialog")
        if menu then this.greyClearedRows({ source = menu }) end
    end, timer.real)
end

local function waitForTopics(e)
    if not e.source:findChild(TOPIC) then return false end
    forgetKeptResponses(e.source)
    greyNextFrame()
end

function this.init()
    event.register(tes3.event.uiActivated, function(e)
        if e.newlyCreated then e.element:registerAfter("preUpdate", waitForTopics, FIRST) end
    end, { filter = "MenuDialog", priority = FIRST_EVENT })
    event.register(tes3.event.infoResponse, this.onInfoResponse)
    logInfo("[mwpluginpatches] UI Expansion: topic colours wait until the topic list exists.")
end

return this
