--[[
Friends & Frens: Jiub's cliff racer hunt. His quest (aa_FF_jiub) waits at stage 1 until twenty cliff racers are dead and
he is asked about cliff racers; his dialogue then runs `set aacliffkilled to ( GetDeadCount "cliff racer" )` and the
"cliff racer" topic answers (global aacliffkilled >= 20, journal aa_FF_jiub < 10) by moving the quest to 10. GetDeadCount
only reads the player's kill count of the one id "cliff racer", so a racer added by a mod, or the diseased and blighted
ones, never counted.

While the quest is not finished (journal below 10), a racer killed by the player or by Jiub that is not the plain "cliff
racer" adds one to the kill count of "cliff racer" (tes3.incrementKillCount), which is the number his own script reads, so
it advances the way the vanilla path does. The plain "cliff racer" is left alone (the game counts it already), so nothing
is counted twice. After each racer death the global aacliffkilled is set from the same kill count, so the 20th kill
answers the first time he is asked, not the second. A racer is any creature whose model is r\CliffRacer.nif (any case,
slashes or folder) or whose id or name has "cliff racer" or "cliffracer" in it. Dak (the companion) and the racer the
quest itself sends (aa_ff_jiub_cliffracer) are never counted. Racers already killed before this patch (of the matched
kinds, from the kill counts in the save) are added once per save.

Event driven only: creature death and game loaded; nothing per frame. Friends & Frens' files are not edited.
By MW Conflict Tools Team.
]]

local logInfo = require("suitelog").info
local config = require("mwpluginpatches.config")

local this = {}
local registered = false

this.QUEST = "aa_FF_jiub"
this.DONE_STAGE = 10
this.JIUB = "aa_comp_jiub"
this.COUNTED = "cliff racer"        -- the one id GetDeadCount "cliff racer" reads; the game counts it itself
this.GLOBAL = "aacliffkilled"
this.DATA = "mwpluginpatches_jiubCliffRacers"
this.SEED_CAP = 1000
this.NEVER = {
    aa_cm_cliff_racer = true,       -- Dak, a companion
    aa_ff_jiub_cliffracer = true,   -- the racer the quest itself sends at stage 10
}

local handled = setmetatable({}, { __mode = "k" })

local function get(t, k)
    if t == nil then return nil end
    local ok, v = pcall(function() return t[k] end)
    if ok then return v end
    return nil
end

local function lowerString(v)
    if type(v) == "string" then return v:lower() end
    return ""
end

-- "extra" for a racer that needs counting, "counted" for the id the game counts itself, nil for everything else
function this.classify(obj)
    if obj == nil then return nil end
    local id = lowerString(get(obj, "id"))
    if id == "" or this.NEVER[id] then return nil end
    local mesh = lowerString(get(obj, "mesh")):gsub("\\", "/")
    local base = mesh:match("([^/]*)$") or mesh
    local text = id .. "|" .. lowerString(get(obj, "name"))
    local plain = text:gsub("[%s_%-]", "")
    local racer = base == "cliffracer.nif" or text:find("cliff racer", 1, true) ~= nil
        or plain:find("cliffracer", 1, true) ~= nil
    if not racer then return nil end
    if id == this.COUNTED then return "counted" end
    return "extra"
end

local function baseOf(ref)
    return get(ref, "baseObject") or get(ref, "object")
end

function this.activeNow()
    return config.enabled == true and config.jiubCliffRacersEnabled == true
end

function this.questOpen()
    local index = tes3.getJournalIndex({ id = this.QUEST })
    return (tonumber(index) or 0) < this.DONE_STAGE
end

local function killedByUs(killer)
    if killer == nil then return false end
    if tes3.mobilePlayer ~= nil and killer == tes3.mobilePlayer then return true end
    local base = baseOf(get(killer, "reference"))
    return lowerString(get(base, "id")) == this.JIUB
end

function this.refreshGlobal()
    if not this.activeNow() or not this.questOpen() then return end
    local count = tes3.getKillCount({ actor = this.COUNTED })
    if type(count) == "number" then tes3.setGlobal(this.GLOBAL, count) end
end

local function refreshSoon()
    if type(timer) == "table" and type(timer.start) == "function" and timer.simulate ~= nil then
        timer.start({ duration = 0.1, type = timer.simulate, iterations = 1, callback = this.refreshGlobal })
    else
        this.refreshGlobal()
    end
end

function this.onDeath(e)
    if not this.activeNow() or not e then return end
    local ref = e.reference
    if ref == nil or handled[ref] then return end
    local kind = this.classify(baseOf(ref))
    if not kind or not this.questOpen() then return end
    handled[ref] = true
    if kind == "extra" and killedByUs(e.killer) then
        tes3.incrementKillCount({ actor = this.COUNTED })
    end
    refreshSoon()
end

-- racers killed before this patch: the player's kill counts of the matched ids, added once per save
function this.seed()
    local player = tes3.player
    local data = player and player.data
    if not data or data[this.DATA] then return end
    local added = 0
    if this.questOpen() then
        local counts = tes3.getKillCounts() or {}
        for key, n in pairs(counts) do
            local id = type(key) == "string" and key or get(key, "id")
            local obj = type(id) == "string" and tes3.getObject(id) or nil
            if obj and this.classify(obj) == "extra" and type(n) == "number" then added = added + n end
        end
        if added > this.SEED_CAP then added = this.SEED_CAP end
        for _ = 1, added do tes3.incrementKillCount({ actor = this.COUNTED }) end
    end
    data[this.DATA] = { seeded = true, added = added }
    if added > 0 then
        logInfo("[mwpluginpatches] Friends & Frens: %d earlier cliff racer kills of other kinds added to Jiub's count.", added)
    end
end

function this.onLoaded()
    if not this.activeNow() then return end
    this.seed()
    this.refreshGlobal()
end

function this.isRegistered()
    return registered
end

function this.init()
    if registered then return this.activeNow() end
    if not config.enabled then return false end
    if type(config.isFriendsAndFrensActive) == "function" and not config.isFriendsAndFrensActive() then
        return false
    end
    if type(event) ~= "table" or type(event.register) ~= "function" then return false end
    event.register(tes3.event.death, this.onDeath)
    event.register(tes3.event.loaded, this.onLoaded)
    registered = true
    return this.activeNow()
end

return this