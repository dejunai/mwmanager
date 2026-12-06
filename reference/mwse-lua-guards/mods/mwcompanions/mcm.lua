local config = require("mwcompanions.config")

local function save()
    mwse.saveConfig("mwcompanions", config)
    event.trigger("mwcompanions:changed")
end

local template = mwse.mcm.createTemplate({ name = "mwcompanions", onClose = save })
local page = template:createSideBarPage({
    label = "Settings",
    description = "Followers, warping and follower combat in one mod. Before turning a switch on here, turn off the "
        .. "matching option in Smart Companions (or Attend Me's teleport); if both are on, a warning is logged.",
})

local function yesNo(parent, id, label, description)
    parent:createYesNoButton({ label = label, description = description,
        variable = mwse.mcm.createTableVariable({ id = id, table = config }) })
end

local function slider(parent, id, label, description, min, max, step)
    parent:createSlider({ label = label, description = description, min = min, max = max, step = step, jump = step * 10,
        variable = mwse.mcm.createTableVariable({ id = id, table = config }) })
end

page:createYesNoButton({ label = "Enable follower changes", description = "Master switch. While it is off, none of the options below do anything.",
    variable = mwse.mcm.createTableVariable({ id = "enabled", table = config }) })

local move = page:createCategory("Following")
yesNo(move, "warp", "Warp followers to the player",
    "Followers who fall farther behind than the distance below, or get left in another nearby area, appear right behind you. Followers in a fight stay in it. Replaces Smart Companions' warp; if Attend Me's auto-teleport is on, Attend Me does the warping instead.")
slider(move, "warpDistance", "Warp distance: %s",
    "How far a follower can fall behind before being warped to you (1000 is about 14 metres). Lower it to keep followers closer; raise it if they warp too often.", 500, 8000, 100)
move:createButton({ buttonText = "Warp Now", label = "Bring companions to you", inGameOnly = true,
    description = "When you close this menu, every companion following you who is in another area or farther than the warp distance appears right behind you, knocked out or not. For a companion left somewhere you can't get back to.",
    callback = function()
        event.trigger("mwcompanions:warpNow")
        tes3.messageBox("Your companions will be brought to you when you close this menu.")
    end })
yesNo(move, "levitateWater", "Followers levitate and water walk with the player",
    "While you levitate or walk on water, your followers do too, so they don't get left behind or sink. It ends when yours does.")
yesNo(move, "followerTraits", "Follower traits",
    "Followers never report your crimes, and NPC followers can breathe underwater and get Acrobatics 150 and Athletics 220 so they keep up with you.")
yesNo(move, "muteOnCellChange", "Quiet followers after a cell change",
    "Followers skip their attack and greeting lines for 3 seconds after you go through a door, so they don't all talk at once.")
yesNo(move, "noSneakActivate", "Don't activate followers while sneaking",
    "Pressing activate on a follower while sneaking does nothing, so you don't pickpocket a companion by accident. More QuickLoot's pickpocket menu doesn't open on them either.")

yesNo(move, "noHoods", "Companions wear no hoods",
    "Your companions never put on a hood, and take one off if they wear it. Robe-n-Hood gives robed NPCs a hood now "
        .. "and then, over a companion's helmet too. A Robe-n-Hood hood is taken away, so their helmet goes back on.")
yesNo(move, "noRobes", "Companions wear no robes",
    "Your companions never put on a robe, and take one off if they wear it.")
yesNo(move, "shareEquipped", "Show what companions wear in their inventory",
    "In a companion's inventory (Companion Share), what they wear gets the same frame your own equipped items "
        .. "have, so under a robe you can tell which of several cuirasses they chose. An armor tooltip there shows "
        .. "the armor rating from their Armor skill, not yours.")

local fight = page:createCategory("Combat")
yesNo(fight, "noFriendlyFire", "No friendly fire",
    "You and your followers can't hurt each other with weapons or harmful spells, and a stray hit won't turn them against you. You can still soul-trap a follower who isn't a companion.")
yesNo(fight, "resilient", "Followers collapse instead of dying",
    "A killing blow knocks a follower out instead of killing them; they get up after the time set below and follow you again. A companion you told to wait is knocked out too, and goes on waiting when they get up.")
slider(fight, "collapseSeconds", "Collapse time: %s s",
    "How long a knocked-out follower stays down before getting up. Used by 'Followers collapse instead of dying'.", 10, 300, 5)
slider(fight, "collapseHealth", "Health after a collapse: %s%%",
    "How much health a knocked-out follower is left with, as a share of their full health.", 10, 100, 5)
yesNo(fight, "sheatheAfterCombat", "Companions put their weapon away after a fight",
    "Sometimes a companion keeps their weapon out after a fight. With this on, about a second after the fighting stops "
        .. "(and once your own weapon and spell are put away), they put theirs away too.")
yesNo(fight, "assist", "Companions defend the player",
    "Companions attack anyone who starts a fight with you. NPCs you are escorting never join in.")
yesNo(fight, "escortSelfDefense", "Escorted NPCs only defend themselves",
    "An NPC you are escorting only fights someone who attacks them, and never jumps into your fights.")
yesNo(fight, "escortProtection", "Escorted NPCs can't die",
    "An NPC you are escorting can't be killed: a killing blow knocks them down instead, and they get up once the fight is over.")

-- companion combat controls (dej (dejunai), MWS-33)
local picky = page:createCategory("Companion Aggression")
slider(picky, "detectionPercent", "Companion enemy detection: %s%%",
    "How far away your companions and other followers will pick a fight on their own, as a share of the game's AI "
        .. "Distance option. 100 leaves it as it is. Lower it and they only go after enemies that come closer; with "
        .. "'Companions defend the player' on, they join your fight once the enemy is within range. Anyone who attacks "
        .. "a follower is always fought back.", 10, 100, 5)
yesNo(picky, "ignorePassive", "Companions leave passive creatures and NPCs alone",
    "Your companions and other followers don't attack anyone who isn't fighting you or one of them, such as "
        .. "harmless wildlife walking by. Anything that attacks you or a follower, or that you attack yourself, is "
        .. "still fair game.")
yesNo(picky, "waitForPlayer", "Companions wait for you to fight first",
    "Your companions and other followers don't start a fight until you are in combat. If something attacks you or "
        .. "them, they still fight back. Attack orders you give through Attend Me always go through.")
yesNo(picky, "backOff", "Companions back off from fights that go nowhere",
    "A companion or other follower doesn't start a fight with something that is far above them (a bird or cliff racer "
        .. "circling high up, a firefly) or that they have started against three times in 10 seconds without a hit "
        .. "either way, and keeps quiet about it, for 30 seconds. Fixes a companion shouting combat lines over and over "
        .. "while nothing is fighting. If the thing hits them, or they hit it, they fight it at once. Attack orders you "
        .. "give through Attend Me always go through.")
yesNo(picky, "debugLog", "Log companion aggression decisions",
    "Writes a line to MWSE.log each time one of the three settings above stops a follower from starting a fight "
        .. "(at most once every 5 seconds for the same pair), and when a follower joins your fight once an enemy is in "
        .. "range. For troubleshooting; leave it off otherwise.")

local function getFollowers()
    local list = {}
    local seen = {}
    local player = tes3.mobilePlayer
    if player and player.friendlyActors then
        for actor in tes3.iterate(player.friendlyActors) do
            if actor ~= player and actor.reference then
                local ref = actor.reference
                local base = ref.baseObject or ref.object
                local id = base and base.id or ref.id
                if id and not seen[id] then
                    seen[id] = true
                    table.insert(list, id)
                end
            end
        end
    end
    table.sort(list)
    return list
end

template:createExclusionsPage({
    label = "Excluded Plugins",
    description = "Every creature a plugin on the left defines is never treated as a follower: abot's water life and "
        .. "birds give theirs follow and escort orders of their own, so they are listed to begin with. The creatures are "
        .. "read from the plugin files when the game starts and when this menu closes (MWSE.log says how many). A "
        .. "creature on the Whitelist page is still a follower. Click a name to move it to the other list.",
    leftListLabel = "Excluded Plugins",
    rightListLabel = "Plugins",
    variable = mwse.mcm.createTableVariable({ id = "excludedPlugins", table = config }),
    filters = { { label = "Plugins", type = "Plugin" } },
})

template:createExclusionsPage({
    label = "Blacklist",
    description = "Actors on the left are never treated as followers by this mod: no warping, no combat protection, no other changes. A name on the Whitelist page wins. Click a name to move it to the other list.",
    leftListLabel = "Never Followers (Blacklisted)",
    rightListLabel = "Available Actors",
    showAllBlocked = true,
    variable = mwse.mcm.createTableVariable({ id = "blacklist", table = config }),
    filters = {
        { label = "Followers", callback = getFollowers },
        { label = "NPCs", type = "Object", objectType = tes3.objectType.npc },
        { label = "Creatures", type = "Object", objectType = tes3.objectType.creature },
    },
})

template:createExclusionsPage({
    label = "Whitelist",
    description = "Actors on the left are always treated as followers when they follow you, even when they are on the "
        .. "Blacklist or come from an excluded plugin (a tamed creature from abot's water life, say). Click a name to "
        .. "move it to the other list.",
    leftListLabel = "Always Followers (Whitelisted)",
    rightListLabel = "Available Actors",
    showAllBlocked = true,
    variable = mwse.mcm.createTableVariable({ id = "whitelist", table = config }),
    filters = {
        { label = "Followers", callback = getFollowers },
        { label = "NPCs", type = "Object", objectType = tes3.objectType.npc },
        { label = "Creatures", type = "Object", objectType = tes3.objectType.creature },
    },
})

-- Credits: the mods whose ideas mwcompanions borrows (listed with their authors and pages)
local CREDITS = {
    { mod = "Smart Companions", author = "abot",
      idea = "Who counts as a follower; warping followers to you and moving them with you through doors; levitating and water walking with you; follower traits; no friendly fire; followers who collapse instead of dying; companions who join your fights; quiet followers after a cell change; not activating a follower while sneaking.",
      url = "https://www.nexusmods.com/morrowind/mods/49848" },
    { mod = "Easy Escort", author = "NullCascade",
      idea = "Warping followers who fall far behind or get left in another cell, and the list of actors that are never followers (its ignore list was imported).",
      url = "https://www.nexusmods.com/morrowind/mods/45712" },
    { mod = "Attend Me Expanded MWSE", author = "drekar51 (MWSE port of Attend Me by urm)",
      idea = "Spreading warped followers in an arc behind you, and reading the companion variable safely so it cannot crash the game.",
      url = "https://www.nexusmods.com/morrowind/mods/60810" },
}
local credits = template:createPage({ label = "Credits" })
credits:createInfo({ text = "mwcompanions is by MW Conflict Tools Team. It borrows ideas from the mods below. Each link opens the original mod's page; please support their authors." })
for _, c in ipairs(CREDITS) do
    local cat = credits:createCategory(c.mod .. " - by " .. c.author)
    cat:createInfo({ text = c.idea })
    if c.url then cat:createHyperlink({ text = c.url, url = c.url }) end
end

template:register()
