local logInfo = require("suitelog").info
-- Clean Tales of Seyda Neen: den_dazagh stands on the Seyda Neen-Pelagiad road
-- after the russula quest is done and has nothing left to say. Once den_russula
-- reaches 15, he is disabled when he is out of the player's sight, or at once
-- if his cell is not loaded. He is not disabled while his dialogue is open or
-- while he is in combat. A save already past that stage is caught on load.
-- The MCM switch is read at run time: off stops the poll at once, on arms it again (mcm.lua calls onToggle).
-- The plugin is not edited. By MW Conflict Tools Team.

local config = require("mwpluginpatches.config")

local this = {}

this.NPC = "den_dazagh"
this.QUEST = "den_russula"
this.DONE = 15
this.FLAG = "mwpluginpatches_cleanTalesDazaghDisabled"
this.TICK = 2
this.LOS_DISTANCE = 1024
this.FAR_DISTANCE = 4096

local ready, armed, poll = false, false, nil

local function evName(name)
    local ev = tes3 and tes3.event
    if type(ev) == "table" and ev[name] then return ev[name] end
    return name
end

function this.flagSet()
    local data = tes3.player and tes3.player.data
    return type(data) == "table" and data[this.FLAG] == true
end

function this.setFlag()
    if not tes3.player then return end
    if type(tes3.player.data) ~= "table" then
        tes3.player.data = {}
    end
    tes3.player.data[this.FLAG] = true
end

function this.journalIndex()
    if type(tes3.getJournalIndex) ~= "function" then return 0 end
    return tes3.getJournalIndex({ id = this.QUEST }) or 0
end

function this.cellIsLoaded(cell)
    if not cell then return false end
    if type(tes3.getActiveCells) ~= "function" then return true end
    local ok, cells = pcall(tes3.getActiveCells)
    if not ok or type(cells) ~= "table" then return true end
    for _, active in ipairs(cells) do
        if active == cell then return true end
    end
    return false
end

function this.distance(ref)
    local a = tes3.player and tes3.player.position
    local b = ref and ref.position
    if not a or not b then return nil end
    if type(a.distance) == "function" then
        return a:distance(b)
    end
    local dx = (a.x or 0) - (b.x or 0)
    local dy = (a.y or 0) - (b.y or 0)
    local dz = (a.z or 0) - (b.z or 0)
    return math.sqrt(dx * dx + dy * dy + dz * dz)
end

function this.hasLineOfSight(ref)
    if type(tes3.testLineOfSight) ~= "function" then return nil end
    local ok, seen = pcall(tes3.testLineOfSight, { reference1 = tes3.player, reference2 = ref })
    if not ok then return nil end
    return seen
end

function this.isTalkingTo(ref)
    if not ref or not (tes3ui and tes3ui.findMenu) then return false end
    local menu = tes3ui.findMenu("MenuDialog")
    if not menu then return false end
    local actor = tes3ui.getServiceActor and tes3ui.getServiceActor()
    if not actor and menu.getPropertyObject then
        actor = menu:getPropertyObject("PartHyperText_actor")
    end
    if not actor then return false end
    if ref.mobile and actor == ref.mobile then return true end
    local aref = actor.reference
    if aref == ref then return true end
    local obj = (aref and aref.object) or actor.object
    local id = obj and obj.id
    if type(id) == "string" and id:lower() == this.NPC then return true end
    return false
end

function this.inCombat(ref)
    return ref and ref.mobile and ref.mobile.inCombat == true
end

-- "unloaded", "far", "hidden", or nil (keep him).
function this.shouldDisable(ref)
    if not ref or ref.disabled or ref.deleted then return nil end
    if this.isTalkingTo(ref) or this.inCombat(ref) then return nil end
    if not this.cellIsLoaded(ref.cell) then return "unloaded" end
    local dist = this.distance(ref)
    if dist == nil then return nil end
    if dist > this.FAR_DISTANCE then return "far" end
    if dist > this.LOS_DISTANCE and this.hasLineOfSight(ref) == false then
        return "hidden"
    end
    return nil
end

function this.disarmPending()
    if poll then
        poll:cancel()
        poll = nil
    end
    if armed and type(event) == "table" and type(event.unregister) == "function" then
        event.unregister(evName("cellChanged"), this.check)
    end
    armed = false
end

function this.disableHim(ref)
    if not ref or ref.disabled then
        this.setFlag()
        this.disarmPending()
        return false
    end
    ref:disable()
    this.setFlag()
    this.disarmPending()
    logInfo("[mwpluginpatches] Clean Tales: den_dazagh is gone after the russula quest, once he was out of sight.")
    return true
end

local function switchedOn()
    return config.enabled == true and config.cleanTalesDazaghEnabled == true
end

function this.check()
    if this.flagSet() then
        this.disarmPending()
        return
    end
    if not switchedOn() then
        this.disarmPending()
        return
    end
    if this.journalIndex() < this.DONE then
        return
    end
    local ref = tes3.getReference(this.NPC)
    if not ref then return end
    if ref.disabled then
        this.setFlag()
        this.disarmPending()
        return
    end
    if this.shouldDisable(ref) then
        this.disableHim(ref)
    end
end

function this.arm()
    if armed or this.flagSet() then
        this.check()
        return
    end
    armed = true
    if type(event) == "table" and type(event.register) == "function" then
        event.register(evName("cellChanged"), this.check)
    end
    if timer and timer.start then
        poll = timer.start({
            type = timer.simulate,
            duration = this.TICK,
            iterations = -1,
            callback = this.check,
        })
    end
    this.check()
end

function this.onJournal(e)
    if this.flagSet() or not switchedOn() then return end
    local id = e and e.topic and e.topic.id
    if type(id) ~= "string" or id:lower() ~= this.QUEST then return end
    if (e.index or 0) >= this.DONE then
        this.arm()
    end
end

function this.onLoaded()
    this.disarmPending()
    if this.flagSet() or not switchedOn() then return end
    if this.journalIndex() < this.DONE then return end
    local ref = tes3.getReference(this.NPC)
    if ref and ref.disabled then
        this.setFlag()
        return
    end
    this.arm()
end

function this.isArmed()
    return armed == true
end

--- the MCM switch changed mid-game: off disarms, on checks the current save as a load would
function this.onToggle()
    if not ready then return end
    if not tes3.player then return end
    this.onLoaded()
end

function this.init()
    if ready then return true end
    if not config.enabled then
        return false
    end
    if type(config.isCleanTalesActive) == "function" and not config.isCleanTalesActive() then
        return false
    end
    if type(event) ~= "table" or type(event.register) ~= "function" then
        return false
    end
    event.register(evName("loaded"), this.onLoaded)
    event.register(evName("journal"), this.onJournal)
    ready = true
    if tes3.player then this.onLoaded() end
    return true
end

return this
