local NAME = "mwcompanions"

-- abot's water life and birds give their creatures follow/escort packages of their own: never followers
local DEFAULT_PLUGINS = {
    ["abotWaterLife.esm"] = true,
    ["abotWaterLifeTRaddon.esp"] = true,
    ["abotWhereAreAllBirdsGoing.esp"] = true,
}

-- every switch defaults off (tests\test_guards_default_off.py): the mod does nothing until turned on in its MCM
local defaults = {
    enabled = false,
    warp = false,              -- followers far away or left in another cell warp behind the player (Smart Companions autoWarp)
    warpDistance = 2000,
    levitateWater = false,     -- followers levitate / water walk while the player does (Smart Companions warpLevitate/WaterWalk)
    followerTraits = false,    -- 0 alarm; NPCs: water breathing, acrobatics 150, athletics 220 (Smart Companions fixes)
    noFriendlyFire = false,    -- the player and followers can't hurt each other (Smart Companions, any follower, no aggro)
    resilient = false,         -- a follower collapses instead of dying (Smart Companions followersResiliency)
    collapseSeconds = 90,
    collapseHealth = 75,       -- percent of base health after the collapse
    assist = false,            -- companions attack whoever fights the player (Smart Companions autoAttack, companions only)
    escortSelfDefense = false, -- escorted NPCs fight only who attacks them, never in the player's defense
    escortProtection = false,  -- escorted NPCs can't die: fatigue drains to zero instead, they get up after the fight
    sheatheAfterCombat = false, -- companions put their weapon away once neither they nor the player fight
    muteOnCellChange = false,  -- followers' Attack/Hello lines are muted right after a cell change (Smart Companions muteCC)
    noSneakActivate = false,   -- activating a follower while sneaking does nothing (Smart Companions)
    noHoods = false,           -- companions wear no hood (Robe-n-Hood hoods robed NPCs, over a companion's helmet too)
    noRobes = false,           -- companions wear no robe
    shareEquipped = false,     -- Companion Share frames what they wear; armor tooltips use their armor skill
    -- companion combat controls (dej (dejunai), MWS-33): followers that pick fights on their own; self-defense always
    detectionPercent = 100,    -- followers start fights only within this share of the game's AI distance; 100 = unchanged
    ignorePassive = false,     -- followers don't attack actors that aren't fighting the player or a follower
    waitForPlayer = false,     -- followers don't start fights until the player is in combat (or they are attacked)
    backOff = true,            -- a follower doesn't start or restart a fight with a flier far above it, or one it has started
                               -- three times in 10 s without a hit either way, for 30 s (dej (dejunai), t370u). On by default:
                               -- a fix for combat lines looping, not a feature; still needs the master switch.
    debugLog = false,          -- MWSE.log a line for each fight the controls above stop (at most one per pair per 5 s)
    -- who is never a follower: every creature a listed plugin defines, and each actor on the blacklist; the whitelist
    -- wins over both. (listsVersion is not a default: a config without it is an older one, migrated below.)
    excludedPlugins = DEFAULT_PLUGINS,   -- plugin file name -> true
    blacklist = {},            -- lower-case base id -> true
    whitelist = {},            -- lower-case base id -> true: never excluded
}

local config = mwse.loadConfig(NAME, defaults)

-- version 1 took Easy Escort's / Attend Me's ignore list (170 ids, nearly all abot's water life and birds) into the
-- blacklist; the plugin list does that job now, so that copy goes, once
if config.listsVersion == nil then
    config.blacklist = {}
    config.whitelist = config.whitelist or {}
    if type(config.excludedPlugins) ~= "table" or next(config.excludedPlugins) == nil then
        config.excludedPlugins = {}
        for k, v in pairs(DEFAULT_PLUGINS) do config.excludedPlugins[k] = v end
    end
    config.imported = nil
    config.listsVersion = 2
    mwse.saveConfig(NAME, config)
end

return config
