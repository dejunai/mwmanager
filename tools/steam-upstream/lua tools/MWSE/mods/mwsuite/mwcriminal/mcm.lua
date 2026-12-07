local config = require("mwcriminal.config")
local core = require("mwcriminal.core")
local inspectorUI = require("mwcriminal.inspectorUI")

local function save()
    mwse.saveConfig("mwcriminal", config)
    event.trigger("mwcriminal:changed")   -- the listed plugins are re-read (main.lua)
end

local template = mwse.mcm.createTemplate({ name = "mwcriminal", onClose = save })
local page = template:createSideBarPage({
    label = "Settings",
    description = "Sneaking, theft and door locks in one mod. Before turning a switch on, turn off the original mod "
        .. "it replaces (named in each description). The Blacklist key (Shift+K) on a door or container under the "
        .. "crosshair adds it to the Blacklist so it is not night-locked. That does not make opening it legal: an "
        .. "ESP or script lock is left in place, and picking or entering still follows the usual crime rules.",
})

local function yesNo(parent, id, label, description)
    parent:createYesNoButton({ label = label, description = description,
        variable = mwse.mcm.createTableVariable({ id = id, table = config }) })
end

page:createYesNoButton({ label = "Enable crime and lock changes", description = "Master switch. While it is off, none of the options below (or the inspector key) do anything.",
    variable = mwse.mcm.createTableVariable({ id = "enabled", table = config }) })

page:createKeyBinder({
    label = "Blacklist key",
    description = "Look at a door or container and press this to add it to the Blacklist, so it is not night-locked "
        .. "(remove it on the Blacklist tab). This does not make opening it legal. Default: Shift+K.",
    allowCombinations = true,
    variable = mwse.mcm.createTableVariable({ id = "blacklistKey", table = config }),
})

local theft = page:createCategory("Theft")
yesNo(theft, "sneakToSteal", "Must sneak to steal",
    "Things that belong to someone (items, containers) can only be taken or opened while sneaking, so a stray click is never a theft. Replaces Accidental Theft Protection.")
theft:createKeyBinder({
    label = "Steal standing: press this key",
    description = "With 'Must sneak to steal' on, press this key while standing and looking at something owned to "
        .. "take or open it (a theft, as when sneaking). "
        .. "Default: K. When this key is shared with the detection inspector, the inspector opens while you sneak.",
    variable = mwse.mcm.createTableVariable({ id = "standingStealKey", table = config }),
})
yesNo(theft, "factionOwnership", "Faction goods are owned for outsiders",
    "Some plugins (Tamriel Rebuilt most of all) give a faction's things no rank, and the game then lets anyone take them, or anything in a container like that, as if nobody owned them. With this on they belong to the faction: members of any rank take them freely, everyone else steals them (sneak first with 'Must sneak to steal'), in the inventory and in Quick Loot alike. Rank requirements a plugin does set work as in vanilla.")
yesNo(theft, "readStanding", "Read owned books standing (Take is red)",
    "Owned books and scrolls open for reading without sneaking; the Take button turns red because taking them is a crime. Replaces the mwpluginpatches book fix.")
yesNo(theft, "plainPaper", "Plain paper skips the scroll window",
    "Picking up a blank sheet of paper puts it straight in your inventory instead of opening it like a scroll. Replaces mwplainpaperfix.")
yesNo(theft, "plainPaperRequireSneak", "Require sneaking for owned plain paper",
    "Blank paper that belongs to someone can only be picked up while sneaking. ('Must sneak to steal' already does this when it is on.)")

local sneak = page:createCategory("Detection")
yesNo(sneak, "companionDetection", "Ignore detections from followers and listed actors",
    "Sneak-witness protection: followers and actors on the companion detection list do not spot you. Hostile creatures (fight 50 or more, or already in combat with you) still detect you and can attack. Use the switches below for escorts, creature followers, and passive creatures such as farm animals.")
yesNo(sneak, "includeCreatures", "Include creature followers",
    "Counts creature followers (pack guars, pets) as followers for sneak-witness protection.")
yesNo(sneak, "includeEscorts", "Include escort quest targets",
    "Counts NPCs you are escorting on a quest as followers for the option above.")
yesNo(sneak, "blacklistAllCreatures", "Protect creature followers and passive creatures",
    "Sneak-witness protection for every creature that is following you, and for passive creatures (fight 30 or less and not in combat with you), even if 'Include creature followers' is off. Farm animals such as pigs, goats and chickens are covered. Other creatures that are not following you still detect you unless you list them, and hostile creatures (fight 50 or more) always detect you, so this cannot turn off combat.")
yesNo(sneak, "debugMode", "Log detection suppressions",
    "For troubleshooting: writes a line to MWSE\\logs\\mwcriminal.log each time a follower or blacklisted actor is stopped from noticing you.")
sneak:createKeyBinder({
    label = "Detection inspector hotkey",
    description = "Shows who can see you right now. Default: K. If the same key is used for standing theft, "
        .. "tap it while sneaking to open the inspector.",
    allowCombinations = true,
    variable = mwse.mcm.createTableVariable({ id = "inspectorKey", table = config }),
})
sneak:createButton({
    label = "Detection inspector",
    description = "Shows who is noticing you or getting suspicious right now, and how far away they are.",
    buttonText = "Open inspector",
    callback = function() inspectorUI.open() end,
})
sneak:createButton({
    label = "Companion blacklist",
    description = "Open the list of actors ignored by detection protection. This list is separate from the object Blacklist tab.",
    buttonText = "Manage blacklist",
    callback = function() inspectorUI.openBlacklist() end,
})
sneak:createButton({
    label = "Clear companion blacklist",
    description = "Immediately clears the companion detection list. The separate object blacklist is unaffected.",
    buttonText = "Clear blacklist",
    callback = function()
        config.companionBlacklist = {}
        save()
        tes3.messageBox("Companion detection blacklist cleared.")
    end,
})

sneak:createSlider({
    label = "Highest fight for creatures from listed plugins",
    description = "Creatures from a plugin on the Detection Plugins tab do not spot you while they are not fighting "
        .. "you and their fight is at most this. abot's water life gives its crabs fight 40 (60 for a while after a "
        .. "failed attempt to catch one) and its parrotfish 50; its sharks and killer whales (80 or more) and the "
        .. "monsters of most creature packs (mostly 80 to 90) stay above it, so they still detect you. Default 70.",
    min = 30, max = 100, step = 1, jump = 10,
    variable = mwse.mcm.createTableVariable({ id = "pluginFightCap", table = config }),
})

local locks = page:createCategory("Locks and doors")
yesNo(locks, "interiorExit", "Never locked inside",
    "A door leading from inside a building to the outside is unlocked when you use it, so you can never be locked in. "
        .. "A door that needs a key or has its own script (a jail, a quest) stays locked.")
yesNo(locks, "sneakToPick", "Must sneak to pick locks",
    "A locked door or container you have no key for only rattles unless you sneak; sneaking starts lockpicking (Modern Lockpicking). "
        .. "If you have the key (also on a supported keyring), it opens normally without sneaking, even if it is owned.")
yesNo(locks, "noLoadDoorOnPick", "Picking a loading door only unlocks it",
    "Modern Lockpicking opens a door the moment you pick it. With this on, a door that leads somewhere else is "
        .. "only unlocked, so you choose when to go through. Other doors and containers open as before.")
yesNo(locks, "lockedNotification", "Show a notice for locked things",
    "Shows a 'Locked' message when something you try is locked. The locked door or chest sound always plays, "
        .. "whether this is on or off; the notice is there if you play without sound.")
yesNo(locks, "lockedCrosshair", "Tint the crosshair on locked things",
    "With Essential Indicators installed, a locked door or container that is a crime to open uses the same red as stealing. "
        .. "A lock that is not a crime to open stays white, including one you have the key for, even if it is owned.")
yesNo(locks, "eveningLocks", "Owned homes lock in the evening",
    "Homes and shops lock outside opening hours (set below) and whenever their owner is away, including doors from a public interior such as a Vivec waistworks or canalworks. Ladders, trapdoors, hatches and other doors into a public hall or the exterior are not locked. Public places never lock, guild halls stay open to members, a dead owner's home is unlocked, and empty unowned rooms stay open. The door back out of a shop or home is never locked by this, so you are not trapped inside. Replaces abot Door Locks.")
yesNo(locks, "knocking", "Knock on locked doors",
    "Using a locked door without sneaking knocks on it and waits a few seconds. If someone willing inside answers, they open the door and you go in; they stand back from the doorway to let you through. If not, a brief message says there is no response. The chance is mainly their disposition toward you, plus a little for Speechcraft, Personality, reputation and a shared faction, and a little against lateness in the knock window and a bounty. It never goes above the cap or below the floor below. A second knock on the same door in the same hour gets the same answer. Replaces abot Door Locks knocking.")
local hourSliders = {}
locks:createYesNoButton({ label = "Lock doors on Intruder's hours",
    description = "With Intruder installed: a door is night-locked exactly when going through it would be trespassing "
        .. "under Intruder's own check (its cell keywords, blacklist and hours, set in Intruder's settings). "
        .. "mwcriminal's own public-name and interior-type rules are not used while this is on. Doors open again when "
        .. "that check says no. The two sliders for when doors lock and open are greyed out while this is on. Greyed "
        .. "out without Intruder.",
    variable = mwse.mcm.createTableVariable({ id = "useIntruderHours", table = config }),
    checkDisabled = function() return core.intruderRule() == nil end,
    callback = function()
        for _, s in ipairs(hourSliders) do if core.usingIntruderHours() then s:disable() else s:enable() end end
    end,
})
for _, s in ipairs({
    { "openHour", "Doors open at", 5, 10, "The hour homes unlock in the morning (with 'Owned homes lock in the evening')." },
    { "closeHour", "Doors lock at", 16, 23, "The hour homes lock for the night (with 'Owned homes lock in the evening')." },
    { "knockUntilHour", "Nobody answers knocks after", 18, 24, "After this hour, until doors open in the morning, only members of a faction you have joined answer your knock." },
}) do
    local slider = locks:createSlider({ label = s[2] .. " %s:00", description = s[5], min = s[3], max = s[4], step = 1,
        jump = 1, variable = mwse.mcm.createTableVariable({ id = s[1], table = config }),
        checkDisabled = s[1] ~= "knockUntilHour" and function() return core.usingIntruderHours() end or nil })
    if s[1] ~= "knockUntilHour" then hourSliders[#hourSliders + 1] = slider end
end
locks:createSlider({
    label = "Highest chance a knock is answered %s%%",
    description = "No knock is more likely than this, even with high disposition and skills. Default 80%.",
    min = 10, max = 100, step = 1, jump = 5,
    variable = mwse.mcm.createTableVariable({ id = "knockAnswerCap", table = config }),
})
locks:createSlider({
    label = "Lowest chance a knock is answered %s%%",
    description = "A willing NPC is never less likely than this, even with a bounty or a late hour. Default 20%.",
    min = 0, max = 80, step = 1, jump = 5,
    variable = mwse.mcm.createTableVariable({ id = "knockAnswerFloor", table = config }),
})

-- built each time the page opens, so entries added in game show up
local blacklist = template:createPage({ label = "Blacklist" })
blacklist:createInfo({ text = "Click Remove to take an entry off the list, so it can be night-locked again if the evening rule says so." })
blacklist:createCategory({
    label = "Doors and containers that are never night-locked (the Blacklist key, Shift+K, adds one)",
    postCreate = function(self)
        local box = self.elements.subcomponentsContainer
        local keys = {}
        for key in pairs(config.blacklist) do keys[#keys + 1] = key end
        table.sort(keys, function(a, b) return tostring(config.blacklist[a]) < tostring(config.blacklist[b]) end)
        if #keys == 0 then box:createLabel({ text = "The blacklist is empty." }) end
        for _, key in ipairs(keys) do
            local row = box:createBlock()
            row.flowDirection = tes3.flowDirection.leftToRight
            row.widthProportional = 1.0
            row.autoHeight = true
            row:createButton({ text = "Remove" }):register("mouseClick", function()
                config.blacklist[key] = nil
                save()
                if config.eveningLocks then core.refreshLoadedCellLocks() end
                row:destroy()
                box:getTopLevelMenu():updateLayout()
            end)
            local label = row:createLabel({ text = tostring(config.blacklist[key]) })
            label.borderLeft = 8
            label.borderTop = 4
        end
    end,
})

template:createExclusionsPage({
    label = "Detection Plugins",
    description = "Every creature a plugin on the left defines (read from the plugin file, so creatures it only edits "
        .. "from another plugin count too, and creatures spawned in game count by their base record) does not spot "
        .. "you sneaking while it is not fighting you and its fight is at most the cap on the Settings tab. Needs "
        .. "'Ignore detections from followers and listed actors'. abot's water life, its TR add-on, abot's birds, "
        .. "Clean Waterfowl and Cait's Critters are listed to begin with. Creatures and Critters is not: it redefines "
        .. "vanilla creatures, so listing it also covers vanilla actors under the cap, such as Gothren's dremora "
        .. "guards and diseased rats and scribs. The list is re-read "
        .. "when the game starts and when this menu closes (MWSE.log says how many). Click a name to move it.",
    leftListLabel = "Listed Plugins",
    rightListLabel = "Plugins",
    variable = mwse.mcm.createTableVariable({ id = "detectionPlugins", table = config }),
    filters = { { label = "Plugins", type = "Plugin" } },
})

-- Credits: the mods whose ideas mwcriminal borrows (listed with their authors and pages)
local CREDITS = {
    { mod = "Accidental Theft Protection", author = "Merlord",
      idea = "Owned items and containers can only be taken or opened while sneaking, with a list of things that may be taken standing.",
      url = "https://www.nexusmods.com/morrowind/mods/48264" },
    { mod = "Door Locks (abotDoorLocks)", author = "abot",
      idea = "Homes lock by time of day, place, faction and owner while public places stay open; knocking on a locked door and someone answering it; opening doors with keys kept on a keyring.",
      url = "https://www.nexusmods.com/morrowind/mods/54754" },
    { mod = "mwcompanionsneak", author = "MW Conflict Tools Team",
      idea = "Companion and creature sneak detection: followers, escorts and blacklisted actors never notice you sneaking (inspector, blacklist and settings), now part of mwcriminal." },
}
local credits = template:createPage({ label = "Credits" })
credits:createInfo({ text = "mwcriminal is by MW Conflict Tools Team. It borrows ideas from the mods below. Each link opens the original mod's page; please support their authors." })
for _, c in ipairs(CREDITS) do
    local cat = credits:createCategory(c.mod .. " - by " .. c.author)
    cat:createInfo({ text = c.idea })
    if c.url then cat:createHyperlink({ text = c.url, url = c.url }) end
end
credits:createInfo({ text = "Knock sound by abot, used with permission. The shipped Sound\\mwcriminal\\knock.wav is his door knock from Door Locks (abotDoorLocks)." })

template:register()
