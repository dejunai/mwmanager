local config = require("mwpluginpatches.config")
local potionDrinkSound = require("mwpluginpatches.patches.potionDrinkSound")

local template = mwse.mcm.createTemplate("MW Suite: Plugin Patches")
template.onClose = function() config.save() end   -- not saveOnClose: config holds functions

-- The suite's own fixes, not tied to another mod, get their own menu; their settings stay in this config.
local fixes = mwse.mcm.createTemplate("MW Suite: Suite Fixes")
fixes.onClose = function() config.save() end

local page = template:createSideBarPage({
    label = "Patches",
})

page:createOnOffButton({
    label = "Enabled",
    description = "Master switch for the patches on all pages of this menu and for the fixes in MW Suite: Suite Fixes. "
        .. "Off: no patch and no fix is applied. Restart the game after changing this or turning any patch on or off.",
    variable = mwse.mcm.createTableVariable({ id = "enabled", table = config }),
})

local function getStatusText(isActive)
    return isActive and " [Detected]" or " [Not detected]"
end

page.sidebar:createInfo({
    label = "Before changing patches",
    text = "Each patch works with the mod named in its heading. On the Quests, Startup, Interface, Gameplay and "
        .. "Performance pages, the tabs along the top pick the mod. Fixes that are not tied to one mod are in "
        .. "MW Suite: Suite Fixes. The Typos page has the typo switch; Known Typos lists every known typo fix, by mod.\n\n"
        .. "- Detected: the target mod was found.\n"
        .. "- Not detected: the target mod is missing or inactive.\n"
        .. "- Restart Morrowind after changing patch settings.",
})

local function patchPage(label, description)
    return template:createSideBarPage({ label = label, description = description })
end

local quests = patchPage("Quests", "Dialogue, quest timing and starting equipment changes. Restart after changing settings.")
local typos = patchPage("Typos", "Corrects misspelled dialogue and journal lines as the game shows them. Every "
    .. "known fix is listed on the Known Typos page. Restart after changing settings.")
local knownTypos = patchPage("Known Typos", "Every known typo fix, by mod, 100 to a page.")
local setups = patchPage("Startup", "Automatic answers and startup message fixes. Restart after changing settings.")
local interface = patchPage("Interface", "Changes to topics, indicators, menus and console output. Restart after changing settings.")
local behavior = patchPage("Gameplay", "Harvesting, combat, followers and interactions. Restart after changing settings.")
local performance = patchPage("Performance", "Reduces repeated work from other mods. Restart after changing settings.")

local fixGameplay = fixes:createSideBarPage({ label = "Gameplay",
    description = "The suite's own gameplay fixes, for any load order. Restart after changing settings." })
fixGameplay:createOnOffButton({
    label = "Enabled",
    description = "The same master switch as on the Patches page of MW Suite: Plugin Patches. Off: no patch and no "
        .. "fix in either menu is applied. Restart the game after changing this.",
    variable = mwse.mcm.createTableVariable({ id = "enabled", table = config }),
})
local fixQuests = fixes:createSideBarPage({ label = "Quests",
    description = "The suite's own quest fixes, for any quest plugin. Restart after changing settings." })
local fixInterface = fixes:createSideBarPage({ label = "Interface",
    description = "The suite's own menu fixes. Restart after changing settings." })

-- SUB TABS
-- Each patch page shows a row of tabs, one per mod its patches fix, so a patch is found under the mod it belongs to.
-- Only what is shown changes: every category keeps its own settings, and a mod that is not installed keeps its tab,
-- just as its patches were always listed.
local TAB_ROW_CHARACTERS = 40           -- tabs share a row until their names add up to this many characters
local tabbedPages = {}                  -- page -> { order = { tab names }, groups = { tab name -> categories } }
local pickedTab = {}                    -- page label -> the tab shown last, kept until the game closes

local function subTab(page, tab, label)
    local category = page:createCategory(label)
    local info = tabbedPages[page]
    if not info then
        info = { order = {}, groups = {} }
        tabbedPages[page] = info
    end
    if not info.groups[tab] then
        info.groups[tab] = {}
        info.order[#info.order + 1] = tab
    end
    table.insert(info.groups[tab], category)
    return category
end

local function tabSortKey(name)
    return (name:lower():gsub("^the ", ""))
end

local function showSubTabs(page)
    local info = tabbedPages[page]
    local container = page.elements and page.elements.subcomponentsContainer
    if not (info and container) then return end

    local names = {}
    for _, name in ipairs(info.order) do names[#names + 1] = name end
    table.sort(names, function(a, b) return tabSortKey(a) < tabSortKey(b) end)

    local function setShown(tab, shown)
        for _, category in ipairs(info.groups[tab]) do
            local outer = category.elements and category.elements.outerContainer
            if outer then outer.visible = shown end
        end
    end

    local ok, err = pcall(function()
        local buttons = {}
        local function show(name)
            for _, tab in ipairs(names) do
                setShown(tab, tab == name)
                local button = buttons[tab]
                if button then
                    button.widget.state = (tab == name) and tes3.uiState.active or tes3.uiState.normal
                end
            end
            pickedTab[page.label] = name
            pcall(function()
                container:getTopLevelMenu():updateLayout()
                local node = container
                while node do
                    if node.widget and node.widget.contentsChanged then
                        node.widget.positionY = 0
                        node.widget:contentsChanged()
                        break
                    end
                    node = node.parent
                end
            end)
        end

        local first = container.children[1]
        local bar = container:createBlock({ id = tes3ui.registerID("mwpluginpatches_SubTabs") })
        bar.flowDirection = tes3.flowDirection.topToBottom
        bar.widthProportional = 1.0
        bar.autoHeight = true
        bar.borderBottom = 8
        if first then bar:reorder({ before = first }) end

        local row, used = nil, 0
        for _, name in ipairs(names) do
            if not row or used + #name + 4 > TAB_ROW_CHARACTERS then
                row = bar:createBlock({})
                row.flowDirection = tes3.flowDirection.leftToRight
                row.widthProportional = 1.0
                row.autoHeight = true
                used = 0
            end
            used = used + #name + 4
            local button = row:createButton({ text = name })
            button.font = 1
            button:register(tes3.uiEvent.mouseClick, function() show(name) end)
            buttons[name] = button
        end

        local picked = pickedTab[page.label]
        local valid = false
        for _, name in ipairs(names) do
            if name == picked then valid = true end
        end
        show(valid and picked or names[1])
    end)
    if not ok then
        -- never leave a patch out of reach: on any failure every category is shown
        mwse.log("[mwpluginpatches] Tabs on the %s page failed, showing every patch: %s", tostring(page.label), tostring(err))
        for _, name in ipairs(names) do setShown(name, true) end
    end
end
-- SECTION 1: FRIENDS & FRENS (JIUB COMPANION DELAY)
local fnfCategory = subTab(quests, "Friends & Frens", string.format("Friends & Frens: Jiub Delayer%s", getStatusText(config.isFriendsAndFrensActive())))

fnfCategory:createYesNoButton({
    label = "Enable Jiub Companion Delayer",
    description = "With Friends & Frens, people don't start talking about Jiub as a possible companion until you have finished making your character and spent some time exploring. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "jiubDelayEnabled", table = config }),
})

fnfCategory:createSlider({
    label = "Delay After Census (Minutes)",
    description = "How many minutes of play after leaving the Census and Excise Office before the Jiub rumor can come up.",
    min = 0,
    max = 30,
    step = 1,
    jump = 5,
    variable = mwse.mcm.createTableVariable({ id = "jiubDelayMinutes", table = config }),
})

fnfCategory:createYesNoButton({
    label = "Exclude Census & Excise Office NPCs",
    description = "People inside the Census and Excise Office never bring up the Jiub rumor.",
    variable = mwse.mcm.createTableVariable({ id = "jiubExcludeCensusOffice", table = config }),
})

fnfCategory:createYesNoButton({
    label = "Synchronize Jiub Head & Hair with Intro",
    description = "Companion Jiub gets the same head and hair as the Jiub on the prison ship, so he matches any head or hair replacer you use.",
    variable = mwse.mcm.createTableVariable({ id = "jiubSyncAppearance", table = config }),
})

local fnfLoreCategory = subTab(quests, "Friends & Frens", string.format("Friends & Frens: Dialogue%s",
    getStatusText(config.isFriendsAndFrensActive())))

fnfLoreCategory:createYesNoButton({
    label = "Restore Generic Dialogue for Converted NPCs",
    description = "Friends & Frens stops the original NPCs it turns into companions (Fargoth, for one) from answering "
        .. "everyday topics. This gives those topics back. Its own new companions, and NPCs who never had those topics, "
        .. "are left alone. Restored topics stay in your save. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "friendsAndFrensLoreEnabled", table = config }),
})

-- Friends & Frens: every cliff racer counts for Jiub
local fnfCliffCategory = subTab(quests, "Friends & Frens", string.format("Friends & Frens: Every Cliff Racer Counts%s",
    getStatusText(config.isFriendsAndFrensActive())))

fnfCliffCategory:createYesNoButton({
    label = string.format("Friends & Frens: every cliff racer counts for Jiub%s",
        getStatusText(config.isFriendsAndFrensActive())),
    description = "Jiub's quest waits until twenty cliff racers are dead, but the game only counts the plain "
        .. "\"cliff racer\" id. With this on, while his quest is not finished, a cliff racer you or Jiub kill that is "
        .. "another kind (diseased, blighted, or added by a mod: any creature that uses the cliff racer model or has "
        .. "cliff racer in its id or name) is added to the count his own dialogue reads, so the twenty are reached "
        .. "the way they are without this patch. The plain cliff racer is not counted twice. Kills from before are "
        .. "added once per save. Friends & Frens' files are not edited. Off unless Friends & Frens is installed. "
        .. "Can be changed without a restart.",
    variable = mwse.mcm.createTableVariable({ id = "jiubCliffRacersEnabled", table = config }),
})

local fnfJournalCategory = subTab(quests, "Friends & Frens", string.format("Friends & Frens: Jiub's Journal Entry%s",
    getStatusText(config.isFriendsAndFrensActive())))

fnfJournalCategory:createYesNoButton({
    label = string.format("Friends & Frens: Jiub's journal entry says he joined%s",
        getStatusText(config.isFriendsAndFrensActive())),
    description = "Jiub's quest stays at its first entry (\"I was told Jiub was looking for me in Seyda Neen...\") "
        .. "until the cliff racer hunt is done. Once he has joined you, the journal shows that he travels with "
        .. "you and hates cliff racers instead. The quest stage is not changed; the text is swapped as the journal "
        .. "is drawn, like a typo fix. Friends & Frens' files are not edited. Restart after changing.",
    variable = mwse.mcm.createTableVariable({ id = "jiubJoinedJournalEnabled", table = config }),
})

-- SECTION 2: THE LOST HEIR
local lostHeirCategory = subTab(quests, "The Lost Heir", string.format("The Lost Heir: Delayer%s", getStatusText(config.isLostHeirActive())))

lostHeirCategory:createYesNoButton({
    label = "Enable The Lost Heir Delayer",
    description = "Keeps The Lost Heir's people and creatures out of the world until the main quest reaches Mehra Milo's disappearance, so its story doesn't start too early. Its buildings and containers stay put. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "lostHeirDelayEnabled", table = config }),
})

-- SECTION 3: PRIVILEGES & SERVICES
local psCategory = subTab(interface, "Privileges & Services", string.format("Privileges & Services: Guard & Topic Fixes%s", getStatusText(config.isPAndSActive())))

psCategory:createYesNoButton({
    label = "Enable Privileges & Services Fixes",
    description = "Fixes the screen getting stuck black when Privileges & Services' guards act inside interiors added by other mods, and hides the stray '(target)' topic on ordinary NPCs. While companions warp to you (Companions tab, or Attend Me), the 'scout's services' topic, P&S's way of taking a companion along on a scout's trip, is hidden too. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "pAndSFixesEnabled", table = config }),
})

-- SECTION 4: YARR - YSMIR COMBAT SHIELD
local ysmirCategory = subTab(behavior, "YARR", string.format("YARR: Ysmir Combat Shield Fix%s", getStatusText(config.isYsmirActive())))

ysmirCategory:createYesNoButton({
    label = "Enable Dynamic Combat-Only Shield",
    description = "Nord NPCs no longer glow with a blue shield bubble all the time. They get a shield only while fighting, and it goes away afterwards. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "ysmirShieldEnabled", table = config }),
})

-- Diseases Restored: creature bonus once
local diseasesRestoredCategory = subTab(behavior, "Diseases Restored", "Diseases Restored: Creature Bonus Once")
diseasesRestoredCategory:createOnOffButton({
    label = "Give a diseased creature its attribute bonus once",
    description = "Diseases Restored gives a diseased creature +15 or +20 to some attributes every time you change "
        .. "cells, so the bonus piles up: a Decayed Skeleton reached 895 Agility and could not be hit. With this "
        .. "on, such a creature keeps at most one bonus over its own record, and creatures already piled up are "
        .. "brought back. No mod's files are edited. "
        .. "Restart after changing this setting.",
    variable = mwse.mcm.createTableVariable({ id = "diseasesRestoredStatsEnabled", table = config }),
})

-- Stuck creatures: out of the ceiling
local stuckCreatureCategory = fixGameplay:createCategory("Stuck Creatures: Out of the Ceiling")

stuckCreatureCategory:createYesNoButton({
    label = "Stuck creatures: out of the ceiling",
    description = "A creature can drift into the ceiling or off the floor while the game runs (a kwama forager in Abaesen-Pulu Egg Mine did, and a companion kept trying to kill it). With this on, a creature with a ceiling less than about 60 units above its origin (less for a small creature), or no floor within about 100 units below, is moved to the nearest path grid point of its cell that is clear; flagged a second time, it is disabled (never deleted). Checked when a creature appears, when you change cell, and once a second while a creature is in combat; nothing runs every frame. Fliers, swimmers, levitating creatures, companions, creatures falling or in water, essential creatures (never disabled) and creatures placed that way by their plugin are left alone. Each move or disable is one line in mwsuite.log. No mod's files are edited. Can be changed without a restart.",
    variable = mwse.mcm.createTableVariable({ id = "stuckCreatureGuardEnabled", table = config }),
})

-- SECTION 5: MORROWIND COMES ALIVE (MCA)
local mcaCategory = subTab(setups, "Morrowind Comes Alive", string.format("Morrowind Comes Alive: AutoStartup%s", getStatusText(config.isMcaActive())))

mcaCategory:createInfo({
    text = "These answers are used, instead of MCA's questions, the first time MCA starts in a save. Changing them "
        .. "later doesn't change a save where MCA has already started.",
})

mcaCategory:createYesNoButton({
    label = "Enable Silent AutoStartup for MCA",
    description = "Starts Morrowind Comes Alive quietly with the answers below, instead of asking its questions in pop-ups. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "mcaEnabled", table = config }),
})

mcaCategory:createYesNoButton({
    label = "Enable companions?",
    description = "Lets MCA's recruitable companions (and Ordinator Shareel) appear.",
    variable = mwse.mcm.createTableVariable({ id = "mcaCompanions", table = config }),
})

mcaCategory:createDropdown({
    label = "Enable courtesans?",
    description = "Choose which courtesans appear in MCA taverns.\n\n- Enable: all.\n- Disable: none.\n- Disable male only: female courtesans only.\n- Disable female only: male courtesans only.",
    options = {
        { label = "Enable", value = "all" },
        { label = "Disable", value = "none" },
        { label = "Disable male only", value = "female" },
        { label = "Disable female only", value = "male" },
    },
    variable = mwse.mcm.createTableVariable({ id = "mcaCourtesans", table = config }),
})

mcaCategory:createYesNoButton({
    label = "Enable hostile drunks in taverns?",
    description = "Lets rowdy drunks who may start fights appear in taverns.",
    variable = mwse.mcm.createTableVariable({ id = "mcaHostileDrunks", table = config }),
})

mcaCategory:createYesNoButton({
    label = "Enable respawning hostile NPCs in caves and ruins?",
    description = "Lets hostile bandits, witches and Daedra worshippers come back to caves and ruins after you clear them.",
    variable = mwse.mcm.createTableVariable({ id = "mcaRespawnCaves", table = config }),
})

mcaCategory:createYesNoButton({
    label = "Enable bandit attacks in towns?",
    description = "Lets bandits raid towns now and then.",
    variable = mwse.mcm.createTableVariable({ id = "mcaBanditAttacksTowns", table = config }),
})

mcaCategory:createYesNoButton({
    label = "Enable hostile Ashlanders at outcast Ashlander campsites?",
    description = "Lets hostile outcast Ashlanders and Mabrigash appear at outcast camps.",
    variable = mwse.mcm.createTableVariable({ id = "mcaHostileAshlanders", table = config }),
})

mcaCategory:createYesNoButton({
    label = "Enable Brigands and Highwaymen at crossroads?",
    description = "Lets highwaymen ambush travelers at crossroads.",
    variable = mwse.mcm.createTableVariable({ id = "mcaCrossroadBandits", table = config }),
})

mcaCategory:createDropdown({
    label = "Preferred size of hostile NPC parties",
    description = "How big MCA's hostile groups (bandits, outcasts, deserters, smugglers) can get. Bigger groups mean "
        .. "harder fights.",
    options = {
        { label = "2-5", value = 0 },
        { label = "2-10", value = 1 },
        { label = "2-20", value = 2 },
    },
    variable = mwse.mcm.createTableVariable({ id = "mcaPartySize", table = config }),
})

-- Morrowind Comes Alive: bar sitters (patches/mcaSitters)
local mcaSittersCategory = subTab(behavior, "Morrowind Comes Alive", string.format("Morrowind Comes Alive: Bar Sitters%s",
    getStatusText(config.isMcaActive())))

mcaSittersCategory:createYesNoButton({
    label = "Seated NPCs Keep Their Facing When Clicked",
    description = "Small QoL Improvements turns any NPC you click to face you. A seated NPC's pose is "
        .. "set off from its centre, so the turn swings it off its stool, and the new facing stays. "
        .. "With this on, the facing is put back right after the click (and again when a menu "
        .. "closes) for MCA's bar sitters and any NPC with its own animation that stays in place "
        .. "(Wander distance 0). Others still turn. The click itself is not blocked, so "
        .. "pickpocketing still works. Neither mod's files are edited. Off unless MCA is active. "
        .. "Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "mcaSitterFacingEnabled", table = config }),
})

mcaSittersCategory:createYesNoButton({
    label = "Lift MCA Eaters onto Their Stool",
    description = "Eaters (AM\\AM_Eater.nif: MCA's, and Animated Morrowind - Danae's Edits' own, such "
        .. "as Farys in Pelagiad) are placed on the floor next to a stool or bench, for the original "
        .. "Animated Morrowind eating pose, which raises the body onto the seat. Danae's Edits and "
        .. "Repopulated Morrowind also ship another xAM_Eater.kf under the same name that sits at the "
        .. "actor's own height, so when it wins those eaters sit on the floor with the stool through "
        .. "them. Which file is deployed is read from the file itself. With this on and that version "
        .. "deployed, an eater is moved up onto the top of the nearest stool or bench within 16 units, "
        .. "once, and plays only its seated idle; Repopulated's own eaters are left alone. If MCA's own "
        .. "eater animation is deployed, nothing changes. MCA's bar drinkers, whose animation has no "
        .. "resting pose and so stand up between drinks, keep their seated drink as their resting pose "
        .. "until a fight starts. No mod's files are edited. Off unless MCA is active. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "mcaSitterSeatEnabled", table = config }),
})

-- Seated NPCs: onto a free seat
local posedSittersCategory = fixGameplay:createCategory("Seated NPCs: Onto a Free Seat")
posedSittersCategory:createOnOffButton({
    label = "Move seated NPCs off thin air",
    description = "An NPC with its own animation (Animated Morrowind's hand-placed sitters, for example) whose pose "
        .. "is sitting on a chair, with no seat under it because a layout mod or a rebuilt interior moved the "
        .. "stools, is moved onto the nearest free stool, chair or bench on its floor, facing the seat's way. "
        .. "Morrowind Comes Alive's own sitters are handled by its Bar Sitters patch. No mod's files are edited. "
        .. "Restart after changing this setting.",
    variable = mwse.mcm.createTableVariable({ id = "posedSittersEnabled", table = config }),
})

-- SECTION 6: EBONHEART UNDERWORKS
local euCategory = subTab(setups, "Ebonheart Underworks", string.format("Ebonheart Underworks: AutoStartup%s", getStatusText(config.isEbonheartUnderworksActive())))

euCategory:createYesNoButton({
    label = "Enable Silent AutoStartup for Ebonheart Underworks",
    description = "Sets up Ebonheart Underworks quietly with the choices below, instead of asking you in pop-ups. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "euEnabled", table = config }),
})

euCategory:createYesNoButton({
    label = "Morrowind Rebirth Mode",
    description = "Turn on if you use Morrowind Rebirth, so Ebonheart Underworks is set up to match it.",
    variable = mwse.mcm.createTableVariable({ id = "euRebirth", table = config }),
})

euCategory:createYesNoButton({
    label = "Thief Branch Content",
    description = "Adds the extra thief questline in the Underworks.",
    variable = mwse.mcm.createTableVariable({ id = "euThiefBranch", table = config }),
})

-- SECTION 7: MABRIGASH DISTRIBUTION
local mabrCategory = subTab(setups, "Mabrigash Distribution", string.format("Mabrigash Distribution: Popup Suppression%s", getStatusText(config.isMabrDistActive())))

mabrCategory:createYesNoButton({
    label = "Suppress 'Distributing Mabrigash' Popup",
    description = "Hides the 'Distributing Mabrigash' message box that pops up when the game starts or you enter an area. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "mabrDistSuppressionEnabled", table = config }),
})

-- SECTION 11: QUEST TIDY
local questTidyCategory = fixQuests:createCategory("Quest Tidy (all quest plugins)")

questTidyCategory:createYesNoButton({
    label = "Hide Finished Quests' Topics",
    description = "A topic that only one quest teaches and talks about stops being offered once that quest is "
        .. "finished. The list comes from MWSE\\config\\mwpluginpatches_quests.json, which mwdialog_check --fix "
        .. "writes from your load order. No plugin is edited. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "questTidyEnabled", table = config }),
})

questTidyCategory:createYesNoButton({
    label = "Hide Quests Whose People Are Gone From the Quest Lists",
    description = "A started quest that only named people can finish (the person who gave it, usually) is left "
        .. "off the journal's Active and All quest lists while all of them are dead, deleted, or disabled by "
        .. "another plugin (Note to Hrisskar while Hrisskar is gone, for example). It is listed again the moment "
        .. "one of them is back. The quest itself and the journal pages are not changed. A person only counts as "
        .. "disabled when a script in your load order disables them for good, or this save has already seen "
        .. "them; someone a quest switches on later does not hide their quest. Works with abot's Smart Journal "
        .. "and Better Questlist. Takes effect the next time the journal opens or a quest list is picked.",
    variable = mwse.mcm.createTableVariable({ id = "questListHideEnabled", table = config }),
})

-- TYPOS: its own page (the setting is unchanged); the known fixes are listed on the next page
local typoCategory = typos:createCategory("Typo Fixes (all plugins)")

typoCategory:createYesNoButton({
    label = "Fix Dialogue and Journal Typos",
    description = "Corrects misspelled dialogue and journal lines as the game shows them; no plugin is edited. "
        .. "The suite's fixes are in Data Files\\MWSE\\mods\\mwsuite\\mwpluginpatches\\typos.txt (replaced when the "
        .. "suite is updated). Add your own to Data Files\\MWSE\\config\\mwpluginpatches_typos.txt, one per line: "
        .. "plugin | topic | wrong text | right text (the file explains it, and is never overwritten). A fix only "
        .. "changes a line that still comes from that plugin and still holds the wrong text. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "textFixesEnabled", table = config }),
})

-- The Known Typos page: every fix in typos.txt and the user's file, grouped by plugin then topic, 100 to a
-- page. Nothing is read until the page is opened (suitelistpages), and the parse is kept until a file changes.
local function typoModule()
    local ok, mod = pcall(require, "mwpluginpatches.patches.textFixes")
    return ok and type(mod) == "table" and mod or nil
end

local function typoPluginActive(lowerName)
    local ok, list = pcall(function() return tes3.getModList() end)
    if not (ok and type(list) == "table") then return nil end
    for _, name in ipairs(list) do
        if tostring(name):lower() == lowerName then return true end
    end
    return false
end

local okTypoList, typoListPages = pcall(require, "suitelistpages")
if okTypoList then
    local okAdd, errAdd = pcall(typoListPages.createListPage, template, {
        page = knownTypos,
        label = "Known Typos",
        noun = "typo fixes",
        note = "Known typo fixes, by mod: the suite's typos.txt and your own mwpluginpatches_typos.txt.",
        read = function()
            local mod = typoModule()
            if not mod then return nil end
            local rows, found = mod.listEntries()
            return found and { rows = rows } or nil
        end,
        stamp = function()
            local mod = typoModule()
            return mod and mod.stamp() or "none"
        end,
        entries = function(data)
            local mod = typoModule()
            return mod and mod.pageRows(data.rows, typoPluginActive) or {}
        end,
        summary = function(data, total, nMods)
            local off = config.textFixesEnabled == false
            return string.format("%s%d typo fix(es) from %d plugin(s). Each line is the wrong text, then what it says "
                .. "instead; (yours) marks your own, and [Not detected] a plugin that is not in your load order.",
                off and "Fix Dialogue and Journal Typos is off, so none of these are applied. " or "", total, nMods)
        end,
        missing = "typos.txt was not found in Data Files\\MWSE\\mods\\mwsuite\\mwpluginpatches, so no typo fixes are listed.",
        empty = "No typo fixes are listed in typos.txt or mwpluginpatches_typos.txt.",
    })
    if not okAdd then mwse.log("[mwpluginpatches] the typo list is unavailable: %s", tostring(errAdd)) end
else
    mwse.log("[mwpluginpatches] the typo list is unavailable: %s", tostring(typoListPages))
end

-- SECTION 11c: GUILD OF VAMPIRE HUNTERS
local mertaCategory = subTab(quests, "Guild of Vampire Hunters", string.format("Guild of Vampire Hunters: Kill Merta%s",
    getStatusText(config.isGuildOfVampireHuntersActive())))

mertaCategory:createYesNoButton({
    label = "Don't Complete 'Kill Merta' From the Rumor, and Hide It From Ordinators and NoLore Speakers",
    description = "Guild of Vampire Hunters flags the rumor stage of Vampire Hunters: Kill Merta as "
        .. "Finished, so hearing that a hunter guild is opening in Vivec completes the quest. With this "
        .. "on, the rumor's Journal VH_Merta 1 is run as SetJournalIndex VH_Merta 1: the quest moves on "
        .. "so the rumor is not repeated, but no journal entry is added and nothing announces the quest "
        .. "as started or finished. The quest starts properly when Daydrasi gives it. The same rumor is "
        .. "also hidden from Ordinators (the plugin only checks class Ordinator, so YAGD's Guard-class "
        .. "ordinators such as SP_ordinator wan could tell it; speakers are matched by name and by id) "
        .. "and from speakers whose script has a NoLore local, as vanilla rumors are. Guild of Vampire "
        .. "Hunters' files are not edited. Off unless that plugin is installed. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "killMertaFixEnabled", table = config }),
})

local shipyardsDoorCategory = subTab(quests, "Shipyards of Vvardenfell", "Shipyards of Vvardenfell: Thelas Tomb Door")
shipyardsDoorCategory:createOnOffButton({
    label = "Take the quest's tomb door away once the kidnap quest is done",
    description = "Shipyards of Vvardenfell puts its own door over Thelas Ancestral Tomb's, leading to the quest's "
        .. "copy of the tomb, and leaves it there for good. With this on, the quest door is disabled once Lalaine "
        .. "is gone (journal 90), so the door leads into the real tomb again. No mod's files are edited. "
        .. "Restart after changing this setting.",
    variable = mwse.mcm.createTableVariable({ id = "shipyardsTombDoorEnabled", table = config }),
})

-- SECTION 12: TRAINER LOG
local trainerCategory = subTab(quests, "Trainer Log", string.format("Trainer Log: Auto-Unlock Topics%s",
    getStatusText(config.isTrainerLogActive())))

trainerCategory:createYesNoButton({
    label = "Enable Training Topic Auto-Unlock",
    description = "Gives you all 27 'Training - <skill>' topics the first time you talk to any trainer, without needing to talk to Caius Cosades or Socucius Ergalla first. Trainers added by other mods, which Trainer Log has no lines for, answer the topics of the skills they train in Trainer Log's wording. A trainer who would refuse you training does not answer them. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "trainerLogUnlockEnabled", table = config }),
})

trainerCategory:createYesNoButton({
    label = "Unlock Immediately on Load",
    description = "Gives the training topics as soon as you load a save, instead of waiting until you talk to a trainer.",
    variable = mwse.mcm.createTableVariable({ id = "trainerLogAutoUnlockOnLoad", table = config }),
})

-- SECTION 13: GRAPHIC HERBALISM
local graphicHerbalismCategory = subTab(behavior, "Graphic Herbalism", string.format("Graphic Herbalism: Respawn Delay%s",
    getStatusText(config.isGraphicHerbalismActive())))

graphicHerbalismCategory:createYesNoButton({
    label = "Enable Harvested Flora Respawn Delay",
    description = "With Graphic Herbalism, plants you have picked stay picked for the number of days set below, instead "
        .. "of growing back the next day. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "graphicHerbalismRespawnEnabled", table = config }),
})

graphicHerbalismCategory:createSlider({
    label = "Harvested Flora Respawn Delay (Days)",
    description = "How many in-game days a picked plant stays picked before it grows back. Default: 3 days.",
    min = 1,
    max = 90,
    step = 1,
    jump = 5,
    variable = mwse.mcm.createTableVariable({ id = "herbRespawnDays", table = config }),
})

-- Graphic Herbalism: plant lights dim as you pick
local plantLightsCategory = subTab(behavior, "Graphic Herbalism", string.format("Graphic Herbalism: Plant Lights Dim as You Pick%s",
    getStatusText(config.isGraphicHerbalismActive())))
plantLightsCategory:createOnOffButton({
    label = "Dim a glowing group's light with each pick",
    description = "Glowing mushrooms, kwama eggs and other glowing plants are lit by one hidden light per group. "
        .. "In a cell with up to 40 of them, each plant gets its own small light instead, in the group light's "
        .. "colour: pick it and its light goes out, and it comes back when the plant grows again. In a busier cell "
        .. "(egg mines, crowded caves) each plant you pick dims the group light by its share: pick 1 of 3 and it "
        .. "keeps 2/3, pick them all and it goes out. Which plants glow is worked out in game from the hidden lights "
        .. "near them. Replaces Harvest Lights: turn Harvest Lights off, or this stays off. "
        .. "Restart after changing this setting.",
    variable = mwse.mcm.createTableVariable({ id = "plantLightsEnabled", table = config }),
})

-- ST Alchemy hanging moss and spider webs always become ingredients
local stAlchemyMossWebsCategory = subTab(behavior, "ST Alchemy", string.format("ST Alchemy: Moss and Webs Always Become Ingredients%s",
    getStatusText(config.isStAlchemyDorInstalled())))

stAlchemyMossWebsCategory:createYesNoButton({
    label = string.format("ST Alchemy hanging moss and spider webs always become ingredients%s",
        getStatusText(config.isStAlchemyDorInstalled())),
    description = "ST Alchemy's Dynamic Object Replacer tables turn hanging moss and spider webs into ingredient "
        .. "containers about a quarter of the time (or half or three quarters, if you installed that pack). "
        .. "With this on, those mosses (flora_bc_moss_01 to flora_bc_moss_21) and webs (furn_web00, furn_web10) "
        .. "always become containers. Kelp, coal piles and burnt ashtrees keep the pack's usual chance. "
        .. "Moss and webs you have already walked past, and that were left as statics, get a fresh roll too. "
        .. "ST Alchemy's and Dynamic Object Replacer's files are not edited. Off unless both are installed. "
        .. "Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "stAlchemyMossWebsEnabled", table = config }),
})

-- Glow in the Dahrk: window lights
local gitdLightsCategory = subTab(behavior, "Glow in the Dahrk", string.format("Glow in the Dahrk: Window Lights%s",
    getStatusText(config.isGlowInTheDahrkInstalled())))

gitdLightsCategory:createYesNoButton({
    label = "Keep Interior Window Lights from Stacking",
    description = "Glow in the Dahrk adds a light to interior windows. If you leave a building and come back while "
        .. "it is still in memory, that light can be added again on top of the last one, so the window (and its "
        .. "sunrays) get brighter on each visit. With this on, each window keeps a single light: an existing light "
        .. "is reused, extras are removed, and the light is taken off the window when you leave. The look of a single "
        .. "window light is unchanged. Glow in the Dahrk's files are not edited. Off unless Glow in the Dahrk is "
        .. "installed. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "gitdWindowLightsEnabled", table = config }),
})

-- Let There Be Darkness: rebuilt interiors (patches/ltbdRebuiltCells)
local ltbdCategory = subTab(behavior, "Let There Be Darkness", string.format("Let There Be Darkness: Rebuilt Interiors%s",
    getStatusText(config.isLetThereBeDarknessInstalled())))

ltbdCategory:createYesNoButton({
    label = "Rebuilt Interiors Keep Their Own Lighting",
    description = "Let There Be Darkness sets each interior's ambient, fog and sun colour from its own table "
        .. "by place name, made for the place as the original game builds it. Where mwdialog_check's Cell "
        .. "Fixes uses another mod's rebuilt version of a place, those colours light a different room, so "
        .. "parts of it go too dark and its lamps glare. With this on, those places are taken out of the "
        .. "table and Let There Be Darkness scales the rebuilt room's own colours with its sliders, as it "
        .. "does for any place not in its table. Let There Be Darkness's files are not edited. Off unless "
        .. "Let There Be Darkness is installed. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "ltbdRebuiltCellsEnabled", table = config }),
})

-- Store Entrance Chimes: ring on exit
local chimesCategory = subTab(behavior, "Store Entrance Chimes", string.format("Store Entrance Chimes: Exit Ring%s",
    getStatusText(config.isStoreEntranceChimesActive())))

chimesCategory:createYesNoButton({
    label = "Ring Store Entrance Chimes When Leaving",
    description = "Store Entrance Chimes (R-Zero) rings a shop bell when you walk into a tradehouse or tavern, "
        .. "and when you activate the chime by hand. The Alternative version no longer rings when you leave. "
        .. "With this on, walking out through a door near a chime plays one of the same four chime sounds once, "
        .. "at the door you came out of or beside you. Loads, recall, intervention, and fast travel do not ring it, "
        .. "and walking in still uses the original chime. Store Entrance Chimes' files are not edited. Off unless "
        .. "that mod is installed. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "storeEntranceChimesExitEnabled", table = config }),
})

-- AFFresh: Warehouse Shipping Log aliases
local affreshLogCategory = subTab(behavior, "AFFresh", string.format("AFFresh: Warehouse Shipping Log%s",
    getStatusText(config.isAFFreshActive())))

affreshLogCategory:createYesNoButton({
    label = "Any Warehouse Shipping Log Counts for Raflod's Book Fetch",
    description = "AFFresh's fetch-a-book quest from Raflod the Braggart only accepts the vanilla "
        .. "Warehouse Shipping Log (bk_Warehouse_log). Other mods put a book of the same name in the "
        .. "Census and Excise Office or the warehouse under a different id, so that copy does not count. "
        .. "With this on, any book named exactly Warehouse Shipping Log is accepted: the turn-in line is "
        .. "offered at journal stage 10, and those copies are treated as bk_Warehouse_log so RemoveItem "
        .. "and the two-copy bonus use the combined count. AFFresh's files are not edited. Off unless "
        .. "AFFresh is installed. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "affreshShippingLogEnabled", table = config }),
})

-- Immersive Travel: hide mid-travel save warning for autosaves
local itSaveCategory = subTab(behavior, "Immersive Travel", string.format("Immersive Travel: Saving While Travelling%s",
    getStatusText(config.isImmersiveTravelInstalled())))

itSaveCategory:createYesNoButton({
    label = "Hide the Travel Save Warning for Autosaves",
    description = "Immersive Travel (rfuzzo) blocks saving while you are on a gondola, silt strider, or other "
        .. "mount, and shows 'You cannot save the game while travelling'. An autosave from Sophisticated Save "
        .. "System, or the engine autosave, can fire mid-trip and bring that box up on its own. With this on, "
        .. "an autosave during a trip is still blocked, but the message is hidden. A save from the menu or a "
        .. "quicksave still shows it. Immersive Travel's files are not edited. Off unless Immersive Travel is "
        .. "installed. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "immersiveTravelAutosaveEnabled", table = config }),
})

-- Immersive Travel: Take me to... refuses like vanilla Travel when a Service Refusal applies
local itHoursCategory = subTab(behavior, "Immersive Travel", string.format("Immersive Travel: Service Refusal%s",
    getStatusText(config.isImmersiveTravelInstalled())))

itHoursCategory:createYesNoButton({
    label = "Take me to... Refuses When Travel is Refused",
    description = "Immersive Travel (rfuzzo) adds a Take me to... option whenever the speaker has "
        .. "travel destinations, even when a Service Refusal line would block vanilla travel: Sorry "
        .. "We're Closed night hours, or vanilla cases such as Blatta Hateria before the Holamayan trip. "
        .. "With this on, both Travel and Take me to... always stay in the menu. Clicking Take me to... "
        .. "asks the engine's own Travel service check (the one the vanilla Travel button makes, Service "
        .. "Refusal lines from any plugin included). If it refuses, Immersive Travel is not started and "
        .. "the NPC gives the same refusal reply in the dialogue that the vanilla Travel button gives. "
        .. "With no vanilla Travel button, a short generic refusal is shown in the dialogue instead. "
        .. "Nothing is checked when the menu opens, and this patch never reads a refusal's text itself, "
        .. "so Hide the Skooma reacts only as it does to a vanilla Travel click. "
        .. "Vanilla Travel, mid-trip saving, and the Saving While Travelling option above are left "
        .. "alone. Immersive Travel's files are not edited. Off unless Immersive Travel is "
        .. "installed. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "immersiveTravelHoursEnabled", table = config }),
})

-- Animated Dialogue: blocked close-up
local animatedDialogueCategory = subTab(behavior, "Animated Dialogue", string.format("Animated Dialogue: Blocked Close-Up%s",
    getStatusText(config.isAnimatedDialogueActive())))
animatedDialogueCategory:createOnOffButton({
    label = "Keep the camera out of the speaker",
    description = "In a cramped room the dialogue close-up can be blocked by furniture or other people and end up "
        .. "inside the speaker's head. When that happens the camera stays at your own view and turns to the speaker. "
        .. "Restart after changing this setting.",
    variable = mwse.mcm.createTableVariable({ id = "animatedDialogueCameraEnabled", table = config }),
})
animatedDialogueCategory:createOnOffButton({
    label = "Guard its particles and flickering lights",
    description = "When Animated Dialogue is detected: while the dialogue menu is open, a particle effect or a "
        .. "flickering light that has left the scene since the dialogue started (a torch flame put away when the "
        .. "speaker's greeting starts a fight) is dropped from Animated Dialogue's list before it is updated, "
        .. "instead of crashing the game. Lets you keep its lighting and particle options on. One mwsuite.log line "
        .. "per item dropped. Animated Dialogue's files are not edited. Restart after changing this setting.",
    variable = mwse.mcm.createTableVariable({ id = "animatedDialogueGuardEnabled", table = config }),
})

-- Immersive Travel: no fights reach the player during a trip
local fakeCoinCategory = subTab(behavior, "Quests for Clans and Vampire Legends", "Quests for Clans and Vampire Legends")
fakeCoinCategory:createYesNoButton({
    label = "Prevent the Fake Gold Coin warning",
    description = "Gives the uncollected Fake Gold Coin a non-currency ID while preserving its appearance, "
        .. "value and ownership. Copies already picked up keep their original ID.",
    variable = mwse.mcm.createTableVariable({ id = "fakeGoldCoinEnabled", table = config }),
})

local erCategory = subTab(behavior, "Enchanting Realism", "Enchanting Realism: No Paralysis From Enchanters")

erCategory:createYesNoButton({
    label = "Take Back Spells That Act Just by Being Had",
    description = "To fill the enchanting menu, Enchanting Realism gives you every Magicka Expanded spell while you "
        .. "ask an enchanter, including ones that aren't cast: the Weather Magic pack's Ash Shell Paralysis is a "
        .. "disease, and it froze the player after the conversation. With this on, any disease, ability, curse or "
        .. "blight it gives is taken back at once; the castable spells stay for the menu. Its files are not edited. "
        .. "Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "enchantingRealismSpellsEnabled", table = config }),
})

local rnhCategory = subTab(behavior, "Robe-n-Hood", "Robe-n-Hood: Keep Given Helmets")

rnhCategory:createYesNoButton({
    label = "Never Remove a Helmet That Isn't Robe-n-Hood's",
    description = "Robe-n-Hood removes, and so deletes, whatever helmet an NPC wears when it decides the NPC "
        .. "never owned one, then puts on a hood or weather hat. A helmet you gave a companion vanished that way. "
        .. "With this on, an NPC wearing a helmet that isn't one of Robe-n-Hood's hoods or weather hats is marked as "
        .. "owning it, so Robe-n-Hood leaves it on (and adds no hat over it). Robe-n-Hood's files are not edited. "
        .. "Helmets already lost don't come back. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "robenHoodHelmetsEnabled", table = config }),
})

local rnhCompanionsCategory = subTab(behavior, "Robe-n-Hood", "Robe-n-Hood: Companions Left Alone")

rnhCompanionsCategory:createYesNoButton({
    label = "Robe-n-Hood: leaves companions alone",
    description = "Robe-n-Hood puts hoods and weather hats on NPCs and deletes a helmet it takes for one of its own. "
        .. "It means to spare followers but misses one that isn't following right then, so a hood you gave a "
        .. "companion disappeared. With this on, Robe-n-Hood skips every NPC whose 'companion' is 1; everyone else "
        .. "is handled as before. Its files are not edited. Does nothing without Robe-n-Hood. Restart after changing.",
    variable = mwse.mcm.createTableVariable({ id = "robenHoodCompanionsEnabled", table = config }),
})

local npcBirthsignsCategory = subTab(behavior, "NPC Birthsigns", string.format("NPC Birthsigns: Script Instance Guard%s",
    getStatusText(config.isNpcBirthsignsInstalled())))

npcBirthsignsCategory:createYesNoButton({
    label = string.format("NPC Birthsigns: no crash on an NPC whose script isn't attached%s",
        getStatusText(config.isNpcBirthsignsInstalled())),
    description = "NPC Birthsigns reads the 'companion' variable of an NPC you activate. When that NPC's script "
        .. "has no instance yet (a clone another mod is still setting up, or stale data in a save), the game "
        .. "crashes. With this on, NPC Birthsigns skips that one activation; every other activation runs as "
        .. "before. Its files are not edited. Off unless NPC Birthsigns is installed. Restart after changing.",
    variable = mwse.mcm.createTableVariable({ id = "npcBirthsignsContextGuardEnabled", table = config }),
})

local hiddenRobeArmorCategory = subTab(behavior, "Hidden Robe Armor", "Hidden Robe Armor: All Pauldron Parts")
hiddenRobeArmorCategory:createOnOffButton({
    label = "Hide every part of a pauldron or bracer under a robe",
    description = "Hidden Robe Armor hides only the parts on the pauldron and wrist slots. Many pauldrons (Tamriel "
        .. "Data, MCA, OAAB rebalances...) draw the shoulder on the upper-arm slots, so they still showed through "
        .. "a robe. With this on, all of a pauldron's or bracer's parts are hidden, following Hidden Robe Armor's "
        .. "own switches and blacklist, on you and on NPCs (Hidden Robe Armor itself only covers you). No mod's "
        .. "files are edited. "
        .. "Restart after changing this setting.",
    variable = mwse.mcm.createTableVariable({ id = "hiddenRobeArmorPartsEnabled", table = config }),
})

local scriptedItemStacksCategory = fixGameplay:createCategory("Scripted Items: Stack in Inventory")
scriptedItemStacksCategory:createOnOffButton({
    label = "Stack carried items whose script keeps nothing",
    description = "An item with a script carries its own data, and items with data never stack (Bitter and "
        .. "Blighted's empty vials, for one). When the script has no variables, that data holds nothing, so it is "
        .. "dropped from items you carry and they stack. Items with a soul, wear, charge or other data are left "
        .. "alone. No mod's files are edited.",
    variable = mwse.mcm.createTableVariable({ id = "scriptedItemStacksEnabled", table = config }),
})

local itBubbleCategory = subTab(behavior, "Immersive Travel", string.format("Immersive Travel: Safe Trips%s",
    getStatusText(config.isImmersiveTravelInstalled())))

itBubbleCategory:createYesNoButton({
    label = "Calm Hostile Actors Near the Mount",
    description = "Immersive Travel (rfuzzo) takes away fighting and activating while you ride a silt strider, "
        .. "boat, or other mount, but an actor that is already fighting (a cliff racer, say) can still attack you. "
        .. "With this on, while a trip is in progress any actor within about half a cell of you, or hostile to "
        .. "you, gets Fight 0 and its combat stopped. Its own Fight comes back when the trip ends or it is left "
        .. "behind. Your companions and Immersive Travel's own crew and passengers are left alone. Immersive "
        .. "Travel's files are not edited. Off unless Immersive Travel is installed. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "immersiveTravelBubbleEnabled", table = config }),
})

-- Immersive Travel: no dead, disabled or deleted actors as passengers
local itPassengersCategory = subTab(behavior, "Immersive Travel", string.format("Immersive Travel: No Corpses as Passengers%s",
    getStatusText(config.isImmersiveTravelInstalled())))

itPassengersCategory:createYesNoButton({
    label = string.format("Immersive Travel: no corpses as passengers%s", getStatusText(config.isImmersiveTravelInstalled())),
    description = "Immersive Travel copies random NPCs from nearby cells as passengers, and dead ones were in that "
        .. "pool (a pre-placed corpse, a murdered tax collector). With this on, dead, disabled and deleted actors are "
        .. "never picked; with no one left the trip runs without passengers. Immersive Travel's files are not "
        .. "edited. Off unless Immersive Travel is installed. Restart after changing.",
    variable = mwse.mcm.createTableVariable({ id = "immersiveTravelPassengersEnabled", table = config }),
})

-- Potion drinking sound: gulp samples, or the game's Drink sound
local potionDrinkStatus = potionDrinkSound.hasGulpSamples() and " [Gulp samples detected]" or " [Vanilla Drink]"
local potionDrinkCategory = fixGameplay:createCategory("Potion Drinking Sound" .. potionDrinkStatus)

potionDrinkCategory:createYesNoButton({
    label = "Play a Gulp When Drinking a Potion",
    description = "Drinking a potion from the inventory paper doll, by using it in the inventory, or with a "
        .. "quick key should play a gulp, not the same glass clink used when you pick the bottle up. "
        .. "Character Sound Overhaul and Impact Sounds already include gulp samples, but they play the "
        .. "pickup or put-down clink on that path and stop the game's Drink sound. With this on, that "
        .. "consume is claimed first and a random gulp is played from Sound\\4NM\\PotionDrink or "
        .. "Sound\\CSO\\items\\potions\\us when those files are present. If they are not, the "
        .. "game's Drink sound is used instead. Ingredients, pickup, and drop are left alone. Works "
        .. "with Character Sound Overhaul, Impact Sounds, both, or neither. Those mods' files are not "
        .. "edited. On by default. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "potionDrinkSoundEnabled", table = config }),
})

-- Hide Barter when the speaker has no gold and nothing to sell
local emptyBarterCategory = fixGameplay:createCategory("Empty Merchant Barter")

emptyBarterCategory:createYesNoButton({
    label = "Hide Barter When the Merchant Has Nothing to Trade",
    description = "Some NPCs offer Barter with no gold and nothing the game would put in the buy "
        .. "list, so the menu opens empty. With this on, Barter is hidden when the speaker's "
        .. "barter gold is 0 and they have no items the engine would currently sell: unequipped "
        .. "items in their inventory, and items in containers they own in the same cell, of types "
        .. "they trade. Equipped items, gold coins, bound items, and sold-out restock slots do "
        .. "not count. A merchant with gold but no stock, or stock but no gold, still offers "
        .. "Barter. Rechecked when the dialogue menu opens or its service list is rebuilt, not "
        .. "every frame. On by default. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "emptyBarterHideEnabled", table = config }),
})

-- Item transfers: the unequip event carries no moved or freed item data during a transfer
local transferGuardCategory = fixGameplay:createCategory("Item Transfers: Guard General Unequip Listeners")

transferGuardCategory:createYesNoButton({
    label = "Item transfers: guard general unequip listeners",
    description = "Taking or removing an item a companion or other actor is wearing (UI Expansion's take, More "
        .. "QuickLoot, Buying Game's merchant restock) unequips it first, and adding an item to an actor (Drip's loot) "
        .. "unequips everything it wears to re-equip. The unequip event can carry item data that has already been moved or freed. A mod that "
        .. "reads it can crash the game. This guard clears item data for later general listeners during a "
        .. "wrapped transfer, removal or addition. Item-filtered listeners run earlier. Restart after changing.",
    variable = mwse.mcm.createTableVariable({ id = "transferUnequipGuardEnabled", table = config }),
})

-- No QuickLoot menu on an empty corpse whose script runs when it is activated
local quickLootCorpsesCategory = subTab(behavior, "More QuickLoot", string.format("More QuickLoot: Empty Scripted Corpses%s",
    getStatusText(config.isQuickLootScriptedCorpsesActive())))

quickLootCorpsesCategory:createYesNoButton({
    label = string.format("No QuickLoot menu on empty corpses whose script runs on activation%s",
        getStatusText(config.isQuickLootScriptedCorpsesActive())),
    description = "When More QuickLoot is detected, a dead creature that carries nothing and whose script has an "
        .. "OnActivate block does not open More QuickLoot's empty menu, so a normal activation reaches its script. "
        .. "This covers any plugin's creatures, with nothing listed by name; Abot's Water Life fish, crabs and "
        .. "snails are the common case (their script adds the ingredient only when you activate the corpse). "
        .. "Whether a script has an OnActivate block is read once from its compiled code and remembered. A "
        .. "creature with anything in its inventory, a restocking stack included, still uses QuickLoot, as do live "
        .. "creatures and dead ones with no such script. No mod's files are edited. Off unless More QuickLoot is "
        .. "installed. Can be changed without a restart.",
    variable = mwse.mcm.createTableVariable({ id = "quickLootScriptedCorpsesEnabled", table = config }),
})

-- Abot's Water Life: fishing poles you pick up become Abot's fishing rod
local abotFishingRodCategory = subTab(behavior, "Abot's Water Life", string.format("Abot's Water Life: Fishing Rod%s",
    getStatusText(config.isAbotFishingRodPresent())))

abotFishingRodCategory:createYesNoButton({
    label = string.format("Abot's Water Life: fishing poles you pick up become Abot's fishing rod%s",
        getStatusText(config.isAbotFishingRodPresent())),
    description = "Abot's Water Life fish only react to its own fishing rod (ab01wlFishingRod), so the plain "
        .. "fishing pole (the vanilla one, and the one at the Gnisis docks) catches nothing. When Abot's Water Life "
        .. "is detected, a pole that comes into your inventory (picked up, bought, taken from a container or a "
        .. "companion, or added by a script) becomes the rod, and a pole you were holding is held as the rod. You "
        .. "carry one rod at most (Abot's own script refuses a second), so with a rod already in your pack the "
        .. "poles stay poles. Poles from Cyr_Main.esm (Cyrodiil, where the Anvil quests ask for the plain pole), "
        .. "the quest and mod poles AF_galyn_fishing_pole, TR_m4_q_grumpole, PC_m1_Anv_WorkOrc_Pole and "
        .. "AM_FishingPole are never changed, and nothing is swapped while you are in a Cyr_Main.esm cell or "
        .. "during character creation. Poles lying in the world and in NPC, container and leveled-list records are "
        .. "left as they are, and merchants are not touched. A stolen pole makes a stolen rod. No mod's files are "
        .. "edited. Off unless Abot's Water Life's rod is in the load order. Can be changed without a restart.",
    variable = mwse.mcm.createTableVariable({ id = "abotFishingRodEnabled", table = config }),
})

-- Intruder: keyholders are welcome
local intruderKeyholderCategory = subTab(behavior, "Intruder", "Intruder: Keyholders Are Welcome")
intruderKeyholderCategory:createOnOffButton({
    label = "No trespassing where you hold a key",
    description = "Intruder makes anyone in a house, shop or quarters at night a trespasser, even with a key the "
        .. "owner gave you. While you carry a key that opens a door in the room you are in, Intruder leaves you alone "
        .. "there. The room is not added to Intruder's saved blacklist. Intruder's files are not edited. "
        .. "Restart after changing this setting.",
    variable = mwse.mcm.createTableVariable({ id = "intruderKeyholderEnabled", table = config }),
})

-- SECTION 14: SEYDA NEEN COAST GUARD: CONTRABAND
local cgCategory = subTab(quests, "Seyda Neen Coast Guard", string.format("Seyda Neen Coast Guard: Contraband%s",
    getStatusText(config.isCoastGuardContrabandActive())))

cgCategory:createYesNoButton({
    label = "Enable Coast Guard Contraband Changes",
    description = "Turns on the changes below for the Seyda Neen Coast Guard 'contraband' topic. Off: the topic works as the plugin made it. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "coastGuardContrabandEnabled", table = config }),
})

cgCategory:createYesNoButton({
    label = "Enable Bulk Contraband Turn-In",
    description = "Hands in all your contraband of one kind at once, instead of one at a time, for the full reward "
        .. "(10% of its value per item).",
    variable = mwse.mcm.createTableVariable({ id = "coastGuardBulkTurnIn", table = config }),
})

cgCategory:createYesNoButton({
    label = "Hide Topic When All Contraband Surrendered",
    description = "Removes the 'contraband' topic once you have nothing left to hand in.",
    variable = mwse.mcm.createTableVariable({ id = "coastGuardHideExhausted", table = config }),
})

cgCategory:createYesNoButton({
    label = "Turn In: Skooma (50 gold/bottle)",
    description = "Hand in skooma for 50 gold a bottle. Off: you keep it, and the guard asks about the next kind.",
    variable = mwse.mcm.createTableVariable({ id = "coastGuardTurnInSkooma", table = config }),
})

cgCategory:createYesNoButton({
    label = "Turn In: Raw Ebony (20 gold/chunk)",
    description = "Hand in raw ebony for 20 gold a chunk. Off: you keep it.",
    variable = mwse.mcm.createTableVariable({ id = "coastGuardTurnInRawEbony", table = config }),
})

cgCategory:createYesNoButton({
    label = "Turn In: Raw Glass (20 gold/piece)",
    description = "Hand in raw glass for 20 gold a piece. Off: you keep it.",
    variable = mwse.mcm.createTableVariable({ id = "coastGuardTurnInRawGlass", table = config }),
})

cgCategory:createYesNoButton({
    label = "Turn In: Moon Sugar (5 gold/portion)",
    description = "Hand in moon sugar for 5 gold a portion. Off: you keep it.",
    variable = mwse.mcm.createTableVariable({ id = "coastGuardTurnInMoonSugar", table = config }),
})

cgCategory:createYesNoButton({
    label = "Turn In: 6th House Ash Statues (25 gold/statue)",
    description = "Hand in Sixth House ash statues for 25 gold each. Off: you keep them.",
    variable = mwse.mcm.createTableVariable({ id = "coastGuardTurnInAshStatues", table = config }),
})

cgCategory:createYesNoButton({
    label = "Turn In: Vampire Dust (50 gold/portion) [Lore Addition]",
    description = "Extra, lore-friendly: you can also hand in vampire dust, for 50 gold a portion.",
    variable = mwse.mcm.createTableVariable({ id = "coastGuardTurnInVampireDust", table = config }),
})

-- Clean Tales: Dazagh leaves after the russula quest
local cleanTalesCategory = subTab(quests, "Clean Tales of Seyda Neen", string.format("Clean Tales of Seyda Neen: Dazagh%s",
    getStatusText(config.isCleanTalesActive())))

cleanTalesCategory:createYesNoButton({
    label = string.format("Clean Tales: Dazagh leaves after the russula quest%s",
        getStatusText(config.isCleanTalesActive())),
    description = "Clean Tales of Seyda Neen's den_dazagh stands on the Seyda Neen-Pelagiad road after you bring him "
        .. "his mushrooms, and has nothing left to say. Once that quest is finished (den_russula 15), he is disabled "
        .. "when he is out of your sight, or as soon as his cell is not loaded. He is not disabled while you are talking "
        .. "to him or while he is in combat. The plugin is not edited. Off unless Clean Tales of Seyda Neen is installed. "
        .. "Can be changed without a restart.",
    variable = mwse.mcm.createTableVariable({ id = "cleanTalesDazaghEnabled", table = config }),
    callback = function()
        local ok, patch = pcall(require, "mwpluginpatches.patches.cleanTalesDazagh")
        if ok and type(patch) == "table" and patch.onToggle then pcall(patch.onToggle) end
    end,
})

local topicsCategory = subTab(interface, "UI Expansion", string.format("UI Expansion: Dialogue Topic Colours%s",
    getStatusText(config.isUIExpansionActive())))

topicsCategory:createYesNoButton({
    label = "Wait for the Topic List Before Colouring",
    description = "UI Expansion colours dialogue topics only once, when the window first opens. If another mod builds "
        .. "the window early (Immersive Travel, with travel NPCs), every topic stays amber. This makes the colouring "
        .. "wait until the topic list is ready. Neither mod is edited. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "uiExpansionTopicsEnabled", table = config }),
})

local alchemySearchCategory = subTab(interface, "UI Expansion", string.format("UI Expansion: Ingredient Search%s",
    getStatusText(config.isUIExpansionActive())))
alchemySearchCategory:createOnOffButton({
    label = "Search only known effects, keep the search",
    description = "When picking an ingredient in the alchemy menu, the search matches an ingredient's name or an "
        .. "effect you have discovered, not one still shown as \"?\". With Alchemical Knowledge's effect filter "
        .. "set, only effects of that kind count (Fortify Attribute + \"intelligence\" finds Fortify "
        .. "Intelligence). The search text stays for the next slot until you leave the alchemy menu. "
        .. "No mod's files are edited. Restart after changing this setting.",
    variable = mwse.mcm.createTableVariable({ id = "alchemySearchEnabled", table = config }),
})

local statDamageCategory = subTab(interface, "UI Expansion", string.format("UI Expansion: Damaged Stats in Tooltips%s",
    getStatusText(config.isUIExpansionActive())))
statDamageCategory:createOnOffButton({
    label = "List damage in attribute and skill tooltips",
    description = "UI Expansion's tooltip for an attribute or skill lists the spells raising or lowering it, and "
        .. "shows nothing when none are active. Damage (from a disease, trap or creature) stays after its spell "
        .. "ends, so a red stat showed no reason. Any difference the listed spells don't explain is added as a "
        .. "Damaged line. UI Expansion's files are not edited. Restart after changing this setting.",
    variable = mwse.mcm.createTableVariable({ id = "uiExpansionStatDamageEnabled", table = config }),
})

-- Visible Alchemy: refresh the success chance while the menu is open
local alchemyChanceCategory = subTab(interface, "Visible Alchemy", string.format("Visible Alchemy: Refresh Chance%s",
    getStatusText(config.isVisibleAlchemySuccessChanceInstalled())))

alchemyChanceCategory:createYesNoButton({
    label = string.format("Visible Alchemy: refresh the success chance while the menu is open%s",
        getStatusText(config.isVisibleAlchemySuccessChanceInstalled())),
    description = "Visible Alchemy Success Chance writes the success chance only when the Alchemy menu is first "
        .. "created, so the figure stays the same if your Alchemy skill, Intelligence or Luck changes while the "
        .. "menu is still open. With this on, that existing label is updated with the same formula and spacing "
        .. '("Chance   " plus the rounded chance) after a skill-up, a brewed potion, a fortify, drain or absorb '
        .. "effect on those stats, or when you equip or unequip something. A second label is never added. "
        .. "Visible Alchemy Success Chance's files are not edited. Off unless that mod is installed. "
        .. "Can be changed without a restart.",
    variable = mwse.mcm.createTableVariable({ id = "alchemyChanceRefreshEnabled", table = config }),
})

-- Read books go straight to the inventory
local readBooksCategory = subTab(interface, "Book Worm", string.format("Book Worm: Read Books Go Straight to the Inventory%s",
    getStatusText(config.isBookWormInstalled())))

readBooksCategory:createYesNoButton({
    label = "Read books go straight to the inventory",
    description = "Activating a book you have read (on Book Worm's \"(Read)\" list, or a skill book abot's Tooltip marked "
        .. "with *) takes it like plain paper, without opening it. Ownership counts: an owned book is taken as theft, "
        .. "and where mwcriminal asks you to sneak to steal, it opens as usual instead. Books with a script always "
        .. "open. Notes and letters you open are added to Book Worm's list too (magic scrolls are not). "
        .. "Plain paper never gets the (Read) suffix and is not added to the list. Hold the key "
        .. "below to open a read book anyway. Neither mod's files are edited. Off unless Book Worm is installed. "
        .. "Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "readBooksTakeEnabled", table = config }),
})

readBooksCategory:createKeyBinder({
    label = "Key to open a read book anyway",
    description = "Hold it while activating a read book to open it instead of taking it. Default Left Shift. Alt doesn't "
        .. "work (Windows takes it before the game sees it), and Ctrl is sneak, which mwcriminal uses for stealing. Run on "
        .. "the same key is fine: you stand still to activate.",
    variable = mwse.mcm.createTableVariable({ id = "readBooksOpenKey", table = config }),
})

local personalEffectsCategory = subTab(quests, "Personal Effects", string.format("Personal Effects: Census and Excise%s",
    getStatusText(config.isPersonalEffectsActive())))

personalEffectsCategory:createYesNoButton({
    label = "Run Its Census Scripts in Lua",
    description = "Runs Personal Effects' Census and Excise Office scripts in Lua instead (its plugin is still needed): "
        .. "your class's starting chest is unlocked and filled once, Sellus Gravius and the door guard keep facing the "
        .. "right way, and duplicate chests or copies of your character are cleaned up. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "personalEffectsEnabled", table = config }),
})

local mwcaCategory = subTab(behavior, "Animated Containers", string.format("Animated Containers: MWCA Interop%s",
    getStatusText(config.isMwcaConsumerActive())))

mwcaCategory:createYesNoButton({
    label = "Enable MWCA Interop Stub",
    description = "Puts an empty MWCA.interop table on the MWSE load path so Animated Containers Rewritten can import "
        .. "mesh replacements from the OAAB and Garden of Dreams container addons. Those addons write into that table "
        .. "when they load; without it they do nothing. Official MWCA's own animator is not used, and a real "
        .. "MWCA/interop.lua already in Data Files is left alone. Off unless one of those mods is installed. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "mwcaInteropEnabled", table = config }),
})

local wtsCategory = subTab(setups, "Watch the Skies", string.format("Watch the Skies: Missing Metadata%s",
    getStatusText(config.isWatchTheSkiesInstalled())))

wtsCategory:createYesNoButton({
    label = "Log Missing-Metadata Error Instead of Stopping",
    description = "If Watch the Skies can't find its Watch the Skies-metadata.toml, it shows a message and then "
        .. "throws a Lua error that stops it starting. With this on, you still see the message, but the error is "
        .. "written to MWSE.log and the rest of the mod keeps going. Its files are not edited. Off unless Watch the "
        .. "Skies is installed. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "wtsMetadataLogEnabled", table = config }),
})

local partyAlchemyCategory = subTab(setups, "Party Alchemy", string.format("Party Alchemy: Module Message%s",
    getStatusText(config.isPartyAlchemyInstalled())))

partyAlchemyCategory:createYesNoButton({
    label = "Hide 'Switched to module' Message",
    description = "Party Alchemy shows a 'Switched to module: [...]' debug message at the main menu every time the "
        .. "game starts. This hides only that message, and only when it comes from Party Alchemy; its other messages "
        .. "and its log line are kept. Its files are not edited. Off unless Party Alchemy is installed. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "partyAlchemyModuleBoxEnabled", table = config }),
})

local kegDripCategory = subTab(performance, "Keg Drip", string.format("Keg Drip: Refresh Cadence%s",
    getStatusText(config.isKegDripInstalled())))

kegDripCategory:createYesNoButton({
    label = "Refresh Drips and Puddles Less Often",
    description = "Keg Drip checks every active cell for drips and puddles once a second. With this on, it checks "
        .. "once per the interval below instead, and puddles grow by the time that passed, so they look the same "
        .. "over time. Its files are not edited. Off unless Keg Drip is installed. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "kegDripCadenceEnabled", table = config }),
})

kegDripCategory:createSlider({
    label = "Refresh Interval (Seconds)",
    description = "How often Keg Drip refreshes while the setting above is on. Default 3.",
    min = 1,
    max = 10,
    step = 1,
    jump = 2,
    variable = mwse.mcm.createTableVariable({ id = "kegDripIntervalSeconds", table = config }),
})

local companionLevelerCategory = subTab(interface, "Companion Leveler", string.format("Companion Leveler: Innate Abilities%s",
    getStatusText(config.isCompanionLevelerInstalled())))

companionLevelerCategory:createYesNoButton({
    label = string.format("Companion Leveler: show innate abilities and powers%s",
        getStatusText(config.isCompanionLevelerInstalled())),
    description = "Companion Leveler's Ability List shows only the class abilities it teaches, so a companion "
        .. "whose own record already carries powers and abilities shows none there. With this on, the list also "
        .. "shows the companion's own abilities and powers under an \"Innate\" heading, for every companion. "
        .. "They are listed only: they can't be forgotten from that menu. Companion Leveler's files are not "
        .. "edited. Off unless Companion Leveler is installed. Restart after changing.",
    variable = mwse.mcm.createTableVariable({ id = "companionLevelerInnateEnabled", table = config }),
})

local essentialCategory = subTab(interface, "Essential Indicators", string.format("Essential Indicators: Prophecy Warning%s",
    getStatusText(config.isEssentialIndicatorsInstalled())))

essentialCategory:createYesNoButton({
    label = "Warn Only for Your Own Hits",
    description = "Essential Indicators shows its 'thread of prophecy' warning whenever an essential character is "
        .. "hurt, even by guards or creatures. With this on, it shows only when the hit came from you, a creature you "
        .. "summoned, or your arrow, bolt, thrown weapon or spell. Essential characters are still protected as before. "
        .. "Its files are not edited. Off unless Essential Indicators is installed. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "essentialAttackerFilterEnabled", table = config }),
})

local ssqnCategory = subTab(interface, "Skyrim Style Quest Notifications", string.format("Skyrim Style Quest Notifications: Missing Icons%s",
    getStatusText(config.isSsqnActive())))
ssqnCategory:createOnOffButton({
    label = "Skip missing SSQN quest icons",
    description = "Uses SSQN's normal fallback icon when a configured quest icon is missing. "
        .. "Icons supplied as loose files or in archives still work. Restart after changing this setting.",
    variable = mwse.mcm.createTableVariable({ id = "ssqnIconsEnabled", table = config }),
})
local ssqnGuessButton
ssqnCategory:createOnOffButton({
    label = "Guess icons for quests SSQN does not know",
    description = "Quest mods that never added SSQN icons show SSQN's default icon. When this is on, the button below "
        .. "goes through those quests and gives one of SSQN's own generic icons to a quest whose name plainly says "
        .. "what it is about (Vampire, Bounty, Ring, Map, Letter...). Anything else keeps the default icon.",
    variable = mwse.mcm.createTableVariable({ id = "ssqnGuessEnabled", table = config }),
    callback = function()
        if ssqnGuessButton then
            pcall(function() if config.ssqnGuessEnabled then ssqnGuessButton:enable() else ssqnGuessButton:disable() end end)
        end
    end,
})
ssqnGuessButton = ssqnCategory:createButton({
    buttonText = "Guess icons now",
    label = "Quests without an SSQN icon",
    description = "Goes through every quest SSQN has no icon for and saves the guesses; they are used from now on. "
        .. "Run it again after adding quest mods.",
    checkDisabled = function() return not config.ssqnGuessEnabled end,
    callback = function()
        local guessed, unlisted = require("mwpluginpatches.patches.ssqnIcons").generate()
        tes3.messageBox("SSQN: %d of %d quests without an icon got a guessed icon. The rest keep the default.",
            guessed, unlisted)
    end,
})

local magicantCategory = subTab(performance, "Magican't", string.format("Magican't: Menu Pause%s",
    getStatusText(config.isMagicantInstalled())))

magicantCategory:createYesNoButton({
    label = "Skip Fill-Bar Check While a Menu Is Open",
    description = "Magican't checks every frame whether you can afford your selected spell and greys the HUD "
        .. "magic bar if not. With this on, it doesn't check while a menu is open, so if you pick a new spell in "
        .. "the magic menu the bar updates when the menu closes. Its files are not edited. Off unless Magican't is "
        .. "installed. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "magicantMenuGuardEnabled", table = config }),
})

local aotcCategory = subTab(quests, "Ahead of the Classes", string.format("Ahead of the Classes: Starting Gear%s",
    getStatusText(config.isAheadOfTheClassesInstalled())))

aotcCategory:createYesNoButton({
    label = "Equip One Item Per Slot",
    description = "When a new game leaves character creation, Ahead of the Classes adds your class gear and then tries to "
        .. "equip every armor, weapon and clothing item it finds, over and over as the inventory changes, so items for the "
        .. "same slot swap in and out. With this on, each slot gets at most one item: a slot that is already filled is left "
        .. "alone. Adding the gear is unchanged, you can equip anything yourself afterwards, and its files are not edited. "
        .. "Off unless Ahead of the Classes is installed. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "aotcEquipOnceEnabled", table = config }),
})

local attendMeCategory = subTab(performance, "Attend Me", string.format("Attend Me: Fewer Eye Rays%s",
    getStatusText(config.isAttendMeInstalled())))

attendMeCategory:createYesNoButton({
    label = "Command Wheel: One Eye Ray Per Frame",
    description = "While Attend Me's command wheel is open, its labels and target display cast the same long eye ray "
        .. "up to four times in one frame. With this on, a repeat of the same ray in that frame reuses the first "
        .. "answer, so what the wheel shows is unchanged. Stands down by itself if Attend Me's actions.lua still has "
        .. "the old luafix KP1 edit. Its files are not edited. Off unless Attend Me is installed. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "attendMeRaysEnabled", table = config }),
})

attendMeCategory:createYesNoButton({
    label = "Recruit Mode: Aim Label Every 3rd Frame",
    description = "In recruitment mode Attend Me casts an eye ray every frame just to name the NPC under the "
        .. "crosshair. With this on, that label refreshes every 3rd frame, like the command wheel's target display. "
        .. "Clicking still checks who you aim at, so who is recruited or dismissed is unchanged. Stands down by itself "
        .. "if recruit.lua still has the old luafix KP2 edit. Its files are not edited. Off unless Attend Me is "
        .. "installed. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "attendMeRecruitLabelEnabled", table = config }),
})

local g7Category = subTab(performance, "MWSE Containers Extended", string.format("MWSE Containers Extended: Linked Containers%s",
    getStatusText(config.isG7ContainersInstalled())))

g7Category:createYesNoButton({
    label = "Find Each Linked Container Once",
    description = "MWSE Containers Extended searches every cell for an item's linked container on each inventory "
        .. "tile, tooltip and equip. With this on, the container is found once and kept, and looked up again only "
        .. "if it is gone or was deleted (and after loading a save). Stands down by itself if its main.lua still has "
        .. "the old luafix KP4 edit. Its files are not edited. Off unless the mod is installed. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "g7ContainersLinkCacheEnabled", table = config }),
})

local ruinesCategory = subTab(quests, "Ruins'n'Relics", string.format("Ruins'n'Relics: Old Journal%s",
    getStatusText(config.isRuinesRelicsInstalled())))

ruinesCategory:createYesNoButton({
    label = "Old Journal on Oris Palius, No Pop-up",
    description = "Ruins'n'Relics gives you an Old Journal as soon as a game loads and shows a message about it, "
        .. "which on a new game lands in the middle of character creation. With this on, there is no message and the "
        .. "journal isn't added to your inventory: a new character finds it on Oris Palius, the dead man just north of "
        .. "Seyda Neen, whose journal it is (on the Census and Excise Office table if he is not in your load order). "
        .. "A character already past character creation gets it "
        .. "in the inventory with no message. It is placed once per character. Its files are not edited. Off unless "
        .. "Ruins'n'Relics is installed. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "ruinesRelicsJournalEnabled", table = config }),
})

local qcvlCategory = subTab(quests, "Quests for Clans and Vampire Legends", string.format("Quests for Clans and Vampire Legends: Semperio's Hello%s",
    getStatusText(config.isQcvlActive())))
qcvlCategory:createOnOffButton({
    label = "Semperio speaks when you come near",
    description = "Semperio Elayne in Seyda Neen's Census and Excise Office has to say his Hello line for the fallen "
        .. "tree blocking an entrance to be removed, and the game only says a Hello when its greeting timer comes round, "
        .. "so it is easy to walk past him. With this on, he says it as soon as you are in his greeting range; if that "
        .. "does not start his talk, his dialogue opens. Does nothing once you have heard him. Its files are not edited. "
        .. "Off unless the mod is active. Restart after changing this setting.",
    variable = mwse.mcm.createTableVariable({ id = "qcvlSemperioHelloEnabled", table = config }),
})

local hudCategory = subTab(behavior, "HUD Companion Health Bar", string.format("HUD Companion Health Bar: Same Blacklist as mwcompanions%s",
    getStatusText(config.isHudCompanionInstalled())))

hudCategory:createYesNoButton({
    label = "Mirror mwcompanions' Never-Followers List",
    description = "abot's water life and birds follow you on scripts of their own, so HUD Companion Health Bar shows "
        .. "a health bar for them; mwcompanions already knows they are never followers. With this on, the two lists stay "
        .. "the same: what you add to or take off HUD Companion Health Bar's blacklist is added to or taken off "
        .. "mwcompanions' list, and what mwcompanions excludes (its Excluded Plugins, Blacklist and Whitelist pages) is "
        .. "put on or taken off HUD Companion Health Bar's blacklist. They sync when a game loads and when you leave the "
        .. "menus. Its files are not edited. Off unless HUD Companion Health Bar is installed. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "hudCompanionMirrorEnabled", table = config }),
})

local etheralGhostsCategory = subTab(behavior, "Etheral Ghosts", string.format("Etheral Ghosts: Ghosts Turn Solid at Low Health%s",
    getStatusText(config.isEtheralGhostsActive())))

etheralGhostsCategory:createYesNoButton({
    label = "Make a Nearly Dead Ghost Solid",
    description = "When Etheral Ghosts is detected, a ghost from its list that drops below the health share set "
        .. "below, or dies, becomes solid, so its corpse does not sink through the wall or floor it died in. A "
        .. "ghost above that share is left as Etheral Ghosts made it, and still passes through walls to chase you, "
        .. "in combat too. A ghost that heals back above the share is ethereal again. A hurt ghost caught inside "
        .. "a wall stays ethereal until it is in the open, so it is not trapped; a dead one turns solid at once. "
        .. "It follows Etheral Ghosts' own list and switch. Nothing runs every frame: it checks when a ghost is "
        .. "damaged, dies, loads into the world or starts a fight, and a once-a-second check runs only while a hurt "
        .. "ghost exists. Etheral Ghosts' files are not edited. Off unless Etheral Ghosts is installed. Restart "
        .. "after changing this setting.",
    variable = mwse.mcm.createTableVariable({ id = "etheralGhostsSolidEnabled", table = config }),
})

etheralGhostsCategory:createSlider({
    label = "Solid Below (% of Health)",
    description = "A ghost turns solid once its current health is below this share of its full health. 15 is the "
        .. "default; 0 means a ghost turns solid only when it dies.",
    min = 0,
    max = 50,
    step = 1,
    jump = 5,
    variable = mwse.mcm.createTableVariable({ id = "etheralGhostsSolidPercent", table = config }),
})

local sephBarsCategory = subTab(interface, "Seph's Enemy Bars", string.format("Seph's Enemy Bars: Knocked-Out Companions Show 1 Health%s",
    getStatusText(config.isKoCompanionBarsActive())))

sephBarsCategory:createYesNoButton({
    label = "Show 1 Health on a Knocked-Out Companion's Bar",
    description = "When Seph's Enemy Bars or HUD Companion Health Bar is detected, the bar of a companion that "
        .. "mwcompanions has knocked out (Followers collapse instead of dying) shows 1 health instead of 10000. "
        .. "mwcompanions keeps a knocked-out companion at 10000 health while it is down so a splash or lingering spell "
        .. "that cannot be blocked does not kill it; that health is not changed, only what the bars draw. While a "
        .. "companion is down, a small check after each frame fixes the bar if the bar mod just wrote 10000; nothing "
        .. "runs when no one is knocked out. The bar mods' files are not edited. Off unless one of them is installed. "
        .. "Restart after changing this setting.",
    variable = mwse.mcm.createTableVariable({ id = "koCompanionBarsEnabled", table = config }),
})

local keepThisCategory = subTab(interface, "Keep This", string.format("Keep This: Marked Sales%s",
    getStatusText(config.isKeepThisInstalled())))

keepThisCategory:createYesNoButton({
    label = "Block Selling Marked Items",
    description = "Keep This marks items so you don't drop or sell them, but its own sale block often misses an item "
        .. "once it is in the offer, because it looks for an exact charge and condition. With this on, a marked item "
        .. "cannot be put into a barter offer, and an offer that already includes one is refused. Marks are Keep This's "
        .. "own (the star and the mark key). Buying from a merchant is untouched, and so is dropping. Keep This's files "
        .. "are not edited. Off unless Keep This is installed. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "keepThisSaleEnabled", table = config }),
})

-- Shrines: cancel and blessing tooltips
local shrineMenusCategory = fixInterface:createCategory("Shrines: Cancel and Blessing Tooltips")
shrineMenusCategory:createOnOffButton({
    label = "Cancel and tooltips on every shrine's blessing box",
    description = "Any shrine's \"What blessing do you ask for?\" box (shrines added by mods too) gets a Cancel "
        .. "button when it has none, and hovering a blessing named after a spell shows what that spell does. "
        .. "Cancel is only added to shrines built from the vanilla shrine script, so the shrine can be asked "
        .. "again. No mod's files are edited. Restart after changing this setting.",
    variable = mwse.mcm.createTableVariable({ id = "shrineMenusEnabled", table = config }),
})

-- Mechanics Remastered and Improved Global Map Markers: world-map fast travel
local mrTravelCategory = subTab(interface, "Mechanics Remastered", string.format("Mechanics Remastered: Map Fast Travel%s",
    getStatusText(config.isMechanicsRemasteredInstalled())))

mrTravelCategory:createYesNoButton({
    label = "Fast Travel Only to Places You Have Visited",
    description = "Mechanics Remastered lets you click a place on the world map to fast travel there. Its 'Require "
        .. "Visited' check also passes for places you only heard about or saw revealed on the map, so it offers travel to "
        .. "places you have never been. With this on, every outdoor place you walk into is remembered (and the places "
        .. "Improved Global Map Markers already lists as visited), and travel is only offered to those. Anywhere else gets "
        .. "'You have not visited this location yet.' Turning off Require Visited in Mechanics Remastered still lets you "
        .. "travel anywhere. Its files are not edited. Off unless Mechanics Remastered is installed. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "mrMapTravelVisitedEnabled", table = config }),
})

local igmmTravelCategory = subTab(interface, "Improved Global Map Markers", string.format("Improved Global Map Markers: Fast Travel from Icons%s",
    getStatusText(config.isImprovedGlobalMapMarkersInstalled())))

igmmTravelCategory:createYesNoButton({
    label = "Clicking a Map Icon Fast Travels",
    description = "Improved Global Map Markers puts an icon over each place you have visited on the world map. The icon "
        .. "takes the mouse click, so a map fast-travel mod such as Mechanics Remastered never sees it and the place "
        .. "cannot be travelled to. With this on, a click on the icon (not a drag) is passed on to the map, as if the "
        .. "place under it had been clicked. The icons look the same and keep their own tooltip. If Improved Global Map "
        .. "Markers' own 'Fast travel' option is on, its icon asks instead, and places you have not visited are refused. "
        .. "Its files are not edited. Off unless Improved Global Map Markers is installed. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "igmmIconTravelEnabled", table = config }),
})

igmmTravelCategory:createYesNoButton({
    label = "Only Fast Travel to Places with a Map Icon",
    description = "With both Mechanics Remastered and Improved Global Map Markers, fast travel is allowed exactly where "
        .. "an icon is shown: a visited place that has one. Off: any place you have visited, icon or not (a region you "
        .. "have walked through, for example). Used only while the icon option above is on. Default: on.",
    variable = mwse.mcm.createTableVariable({ id = "mapTravelIconOnlyEnabled", table = config }),
})

local voicesCategory = subTab(interface, "Voices of Vvardenfell", string.format("Voices of Vvardenfell: Console%s",
    getStatusText(config.isAiVoicesActive())))

voicesCategory:createYesNoButton({
    label = "Hide Voice-Line Console Messages",
    description = "Keeps Voices of Vvardenfell's 'Playing Line' and 'Missing Line' messages out of the console. "
        .. "Other console messages are untouched, and that mod's files are not edited. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "aiVoicesConsoleEnabled", table = config }),
})

local instrumentCategory = subTab(behavior, "Bardic Inspiration", string.format("Bardic Inspiration: Musical Instruments%s",
    getStatusText(config.isBardicInspirationActive())))

instrumentCategory:createYesNoButton({
    label = "Enable Musical Instrument Whitelist",
    description = "Lets the items on the Musical Instruments page (drums, flutes, lyres...) be played with Bardic "
        .. "Inspiration, which otherwise only knows lutes. Use one from your inventory or a quick key to play; outdoors, "
        .. "use it again to stop. The songs are Bardic Inspiration's own. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "musicalInstrumentsEnabled", table = config }),
})

-- Buying Game: contraband this merchant would report is marked while bartering
local buyingGameCategory = subTab(behavior, "Buying Game", string.format("Buying Game: Contraband Marked While Bartering%s",
    getStatusText(config.isBuyingGameInstalled())))

buyingGameCategory:createYesNoButton({
    label = string.format("Buying Game: mark contraband this merchant would report%s", getStatusText(config.isBuyingGameInstalled())),
    description = "Offering contraband (Dwemer items, skooma, moon sugar...) to a merchant who enforces the ban ends "
        .. "the talk and adds a bounty, and Buying Game's Contraband tooltip shows only at higher Mercantile. With "
        .. "this on, while you barter, each item in your inventory that this merchant would report gets a small red "
        .. "mark, like UI Expansion's stolen-from-this-vendor mark. Smugglers and Khajiit with moon sugar are left "
        .. "unmarked, as Buying Game exempts them. Its files are not edited. Restart after changing.",
    variable = mwse.mcm.createTableVariable({ id = "contrabandIconEnabled", table = config }),
})

for tabbedPage in pairs(tabbedPages) do tabbedPage.postCreate = showSubTabs end

template:createExclusionsPage({
    label = "Musical Instruments",
    description = "Items on the left count as instruments for Bardic Inspiration. Click an item to move it to the "
        .. "other list. Lutes don't need to be listed.",
    leftListLabel = "Instruments",
    rightListLabel = "Other items",
    showAllBlocked = true,
    variable = mwse.mcm.createTableVariable({ id = "musicalInstruments", table = config }),
    filters = { { label = "Miscellaneous items", type = "Object", objectType = tes3.objectType.miscItem } },
})

template:register()
fixes:register()
