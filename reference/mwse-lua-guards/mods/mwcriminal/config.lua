local NAME = "mwcriminal"

-- every switch defaults off (tests\test_guards_default_off.py): the mod does nothing until turned on in its MCM
local defaults = {
    enabled = false,
    sneakToSteal = false,       -- owned things need sneaking (Accidental Theft Protection)
    -- factionOwnership: a faction's things left at rank -1 count as owned for non-members (engine and other mods
    -- too); unset until first load, then it follows sneakToSteal (below), so a fresh install still starts off
    readStanding = false,       -- owned books open standing, Take is red (NAT book fix)
    plainPaper = false,         -- blank sheets skip the scroll window (mwplainpaperfix)
    plainPaperRequireSneak = true,
    companionDetection = false, -- followers, listed actors, and (when the switch is on) creature followers and passive creatures; never hostiles
    includeCreatures = true,
    includeEscorts = true,
    blacklistAllCreatures = true, -- creature followers and passive creatures (fight 30 or less, not in combat); inert until companionDetection is on
    companionBlacklist = {},
    -- whole plugins on the sneak-witness list: every creature a listed plugin defines (spawned ones too) does not spot
    -- you while it is not fighting you and its fight is at most pluginFightCap. Inert until companionDetection is on.
    -- Creatures and Critters.ESP is not listed to begin with: it redefines vanilla creatures, so listing it would also
    -- cover Gothren's dremora guards, diseased rats and scribs and other vanilla actors at or under the cap.
    detectionPlugins = {
        ["abotWaterLife.esm"] = true,
        ["abotWaterLifeTRaddon.esp"] = true,
        ["abotWhereAreAllBirdsGoing.esp"] = true,
        ["Clean_Waterfowl_Of_Morrowind_Expanded.esp"] = true,
        ["Cait's Critters Unleashed 2.0.esp"] = true,
    },
    pluginFightCap = 70,
    standingStealKey = {       -- pressed standing: takes or opens the owned thing looked at (sneaking hides it)
        keyCode = tes3.scanCode.k,
        isShiftDown = false,
        isAltDown = false,
        isControlDown = false,
    },
    inspectorKey = {
        keyCode = tes3.scanCode.k,
        isShiftDown = false,
        isAltDown = false,
        isControlDown = false,
    },
    blacklistKey = {           -- adds the door or container under the crosshair to the Blacklist
        keyCode = tes3.scanCode.k,
        isShiftDown = true,
        isAltDown = false,
        isControlDown = false,
    },
    debugMode = false,
    interiorExit = false,       -- doors out to an exterior are never locked
    sneakToPick = false,        -- locked doors/containers need sneaking to pick
    noLoadDoorOnPick = false,   -- a picked loading door is only unlocked (Modern Lockpicking would open it)
    lockedNotification = false, -- "Locked" notice next to the locked sound
    lockedCrosshair = false,    -- crime-to-open locks use the steal red; legal locks and keyed locks stay white
    eveningLocks = false,       -- owned/occupied homes lock in the evening (abot Door Locks)
    knocking = false,           -- a standing activation of a locked door knocks (abot Door Locks)
    openHour = 7,
    closeHour = 19,
    useIntruderHours = false,   -- with Intruder installed: lock exactly when Intruder would call entering trespassing
    knockUntilHour = 22,
    knockAnswerCap = 80,        -- percent; a knock is never more likely than this (MCM)
    knockAnswerFloor = 20,      -- percent; a willing NPC is never less likely than this
    lockLevel = 38,
    highLockLevel = 58,
    publicNames = { "tavern", "inn", "club", "cornerclub", "temple", "shrine", "chapel", "guild", "plaza",
        "district", "market", "waistworks", "underworks", "canalworks", "canton", "council", "hall", "fort" },
    highSecurityNames = { "bank", "vault" },
    blacklist = {},             -- key -> label; "obj:<id>" or "ref:<cell>|<id>|<x>,<y>"
    imported = false,
}

local config = mwse.loadConfig(NAME, defaults) or defaults
local storedConfig = mwse.loadConfig(NAME)
local hasStoredConfig = storedConfig ~= nil
if lfs and lfs.fileexists then
    hasStoredConfig = lfs.fileexists("Data Files\\MWSE\\config\\mwcriminal.json")
end
for key, value in pairs(defaults) do
    if config[key] == nil then config[key] = value end
end
if config.factionOwnership == nil then config.factionOwnership = config.sneakToSteal == true end
config.companionBlacklist = config.companionBlacklist or {}
if type(config.detectionPlugins) ~= "table" then
    config.detectionPlugins = {}
    for k, v in pairs(defaults.detectionPlugins) do config.detectionPlugins[k] = v end
end
config.blacklist = config.blacklist or {}
config.inspectorKey = config.inspectorKey or defaults.inspectorKey
config.blacklistKey = config.blacklistKey or defaults.blacklistKey

local shouldSave = false
if not config.plainPaperSettingsImported then
    config.plainPaperSettingsImported = true
    local paper = mwse.loadConfig("mwplainpaperfix")
    if paper then
        if not storedConfig or storedConfig.plainPaper == nil then
            config.plainPaper = paper.enabled == true
        end
        if not storedConfig or storedConfig.plainPaperRequireSneak == nil then
            config.plainPaperRequireSneak = paper.requireSneakForOwned ~= false
        end
        if not hasStoredConfig and paper.enabled == true then
            config.enabled = paper.enabled == true
        end
    end
    shouldSave = true
end

if not config.bookFixSettingsImported then
    config.bookFixSettingsImported = true
    local patches = mwse.loadConfig("mwpluginpatches")
    if patches and patches.enabled == true and patches.noAccidentalTheftBookFixEnabled == true then
        if not storedConfig or storedConfig.readStanding == nil then
            config.readStanding = true
        end
        if not hasStoredConfig then config.enabled = patches.enabled == true end
    end
    shouldSave = true
end

if not config.imported then
    config.imported = true
    local atp = mwse.loadConfig("noAccidentalTheft")
    for id, on in pairs(atp and atp.blacklist or {}) do
        if on then config.blacklist["obj:" .. tostring(id):lower()] = tostring(id) end
    end
    shouldSave = true
end

if not config.companionSettingsImported then
    config.companionSettingsImported = true
    local sneak = mwse.loadConfig("mwcompanionsneak")
    if sneak then
        local importedAny = false
        -- seed or import sneak-witness IDs; hostile creatures are never added (and any that
        -- were saved earlier are dropped once tes3 is ready, in core.scrubHostileCompanionBlacklist)
        local function importId(id)
            id = tostring(id):lower()
            if tes3 and type(tes3.getObject) == "function" then
                local obj = tes3.getObject(id)
                if not obj then
                    local base = id:match("^(.-)%d+$")
                    if base and base ~= "" then obj = tes3.getObject(base) end
                end
                if obj and obj.objectType == tes3.objectType.creature then
                    local fight = obj.aiConfig and obj.aiConfig.fight
                    if type(fight) == "table" then fight = tonumber(fight.current or fight.base) end
                    if type(fight) == "number" and fight >= 50 then return false end
                end
            end
            config.companionBlacklist[id] = true
            return true
        end
        for id, on in pairs(sneak.blacklist or {}) do
            if on and importId(id) then
                importedAny = true
            end
        end
        if not importedAny then
            importId("_rooster300000000")
            importId("_chicken_stationary00000000")
            local so = mwse.loadConfig("Stealth_Overhaul")
            for id, on in pairs(so and so.blacklist or {}) do
                if on then importId(id) end
            end
        end
        config.includeCreatures = sneak.includeCreatures ~= false
        config.includeEscorts = sneak.includeEscorts ~= false
        config.blacklistAllCreatures = sneak.blacklistAllCreatures ~= false
        config.inspectorKey = sneak.inspectorKey or config.inspectorKey
        config.debugMode = sneak.debugMode == true
        if not hasStoredConfig and sneak.enabled == true then
            config.enabled = sneak.enabled == true
            config.companionDetection = true
        end
    end
    shouldSave = true
end

-- a saved word list is kept, and any new default words are added
local function mergeNames(key)
    local have = {}
    config[key] = config[key] or {}
    for _, w in ipairs(config[key]) do have[w] = true end
    local added = false
    for _, w in ipairs(defaults[key]) do
        if not have[w] then
            config[key][#config[key] + 1] = w
            added = true
        end
    end
    return added
end
if mergeNames("publicNames") or mergeNames("highSecurityNames") then
    shouldSave = true
end

if shouldSave then
    mwse.saveConfig(NAME, config)
end

return config
