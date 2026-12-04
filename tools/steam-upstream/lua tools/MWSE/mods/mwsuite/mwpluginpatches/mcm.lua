local config = require("mwpluginpatches.config")
local potionDrinkSound = require("mwpluginpatches.patches.potionDrinkSound")

local template = mwse.mcm.createTemplate("Plugin Compatibility Patches")
template.onClose = function() config.save() end   -- not saveOnClose: config holds functions

local page = template:createSideBarPage({
    label = "Patches",
})

page:createOnOffButton({
    label = "Enabled",
    description = "Master switch for patches on all tabs. Off: no patch is applied. Restart the game after changing this or turning any patch on or off.",
    variable = mwse.mcm.createTableVariable({ id = "enabled", table = config }),
})

local function getStatusText(isActive)
    return isActive and " [Detected]" or " [Not detected]"
end

page.sidebar:createInfo({
    label = "Before changing patches",
    text = "Each patch works with the mod named in its heading.\n\n"
        .. "- Detected: the target mod was found.\n"
        .. "- Not detected: the target mod is missing or inactive.\n"
        .. "- Restart Morrowind after changing patch settings.",
})

local function patchPage(label, description)
    return template:createSideBarPage({ label = label, description = description })
end

local quests = patchPage("Quests", "Dialogue, quest timing and starting equipment changes. Restart after changing settings.")
local setups = patchPage("Startup", "Automatic answers and startup message fixes. Restart after changing settings.")
local interface = patchPage("Interface", "Changes to topics, indicators, menus and console output. Restart after changing settings.")
local behavior = patchPage("Gameplay", "Harvesting, combat, followers and interactions. Restart after changing settings.")
local performance = patchPage("Performance", "Reduces repeated work from other mods. Restart after changing settings.")

-- SECTION 1: FRIENDS & FRENS (JIUB COMPANION DELAY)
local fnfCategory = quests:createCategory(string.format("Friends & Frens: Jiub Delayer%s", getStatusText(config.isFriendsAndFrensActive())))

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

local fnfLoreCategory = quests:createCategory(string.format("Friends & Frens: Dialogue%s",
    getStatusText(config.isFriendsAndFrensActive())))

fnfLoreCategory:createYesNoButton({
    label = "Restore Generic Dialogue for Converted NPCs",
    description = "Friends & Frens stops the original NPCs it turns into companions (Fargoth, for one) from answering "
        .. "everyday topics. This gives those topics back. Its own new companions, and NPCs who never had those topics, "
        .. "are left alone. Restored topics stay in your save. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "friendsAndFrensLoreEnabled", table = config }),
})

-- SECTION 2: THE LOST HEIR
local lostHeirCategory = quests:createCategory(string.format("The Lost Heir: Delayer%s", getStatusText(config.isLostHeirActive())))

lostHeirCategory:createYesNoButton({
    label = "Enable The Lost Heir Delayer",
    description = "Keeps The Lost Heir's people and creatures out of the world until the main quest reaches Mehra Milo's disappearance, so its story doesn't start too early. Its buildings and containers stay put. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "lostHeirDelayEnabled", table = config }),
})

-- SECTION 3: PRIVILEGES & SERVICES
local psCategory = interface:createCategory(string.format("Privileges & Services: Guard & Topic Fixes%s", getStatusText(config.isPAndSActive())))

psCategory:createYesNoButton({
    label = "Enable Privileges & Services Fixes",
    description = "Fixes the screen getting stuck black when Privileges & Services' guards act inside interiors added by other mods, and hides the stray '(target)' topic on ordinary NPCs. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "pAndSFixesEnabled", table = config }),
})

-- SECTION 4: YARR - YSMIR COMBAT SHIELD
local ysmirCategory = behavior:createCategory(string.format("YARR: Ysmir Combat Shield Fix%s", getStatusText(config.isYsmirActive())))

ysmirCategory:createYesNoButton({
    label = "Enable Dynamic Combat-Only Shield",
    description = "Nord NPCs no longer glow with a blue shield bubble all the time. They get a shield only while fighting, and it goes away afterwards. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "ysmirShieldEnabled", table = config }),
})

-- SECTION 5: MORROWIND COMES ALIVE (MCA)
local mcaCategory = setups:createCategory(string.format("Morrowind Comes Alive: AutoStartup%s", getStatusText(config.isMcaActive())))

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
local mcaSittersCategory = behavior:createCategory(string.format("Morrowind Comes Alive: Bar Sitters%s",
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

-- SECTION 6: EBONHEART UNDERWORKS
local euCategory = setups:createCategory(string.format("Ebonheart Underworks: AutoStartup%s", getStatusText(config.isEbonheartUnderworksActive())))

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
local mabrCategory = setups:createCategory(string.format("Mabrigash Distribution: Popup Suppression%s", getStatusText(config.isMabrDistActive())))

mabrCategory:createYesNoButton({
    label = "Suppress 'Distributing Mabrigash' Popup",
    description = "Hides the 'Distributing Mabrigash' message box that pops up when the game starts or you enter an area. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "mabrDistSuppressionEnabled", table = config }),
})

-- SECTION 11: QUEST TIDY
local questTidyCategory = quests:createCategory("Quest Tidy (all quest plugins)")

questTidyCategory:createYesNoButton({
    label = "Hide Finished Quests' Topics, Close Quests No One Can Finish",
    description = "A topic that only one quest teaches and talks about stops being offered once that quest is "
        .. "finished. A started quest that only named people can finish is closed when all of them are dead, "
        .. "or have been taken out of the world for three game days (another plugin removed them); it opens "
        .. "again if one of them comes back. Both lists come from MWSE\\config\\mwpluginpatches_quests.json, "
        .. "which mwdialog_check --fix writes from your load order. No plugin is edited. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "questTidyEnabled", table = config }),
})

local typoCategory = quests:createCategory("Typo Fixes (all plugins)")

typoCategory:createYesNoButton({
    label = "Fix Dialogue and Journal Typos",
    description = "Corrects misspelled dialogue and journal lines as the game shows them; no plugin is edited. "
        .. "The suite's fixes are in Data Files\\MWSE\\mods\\mwsuite\\mwpluginpatches\\typos.txt (replaced when the "
        .. "suite is updated). Add your own to Data Files\\MWSE\\config\\mwpluginpatches_typos.txt, one per line: "
        .. "plugin | topic | wrong text | right text (the file explains it, and is never overwritten). A fix only "
        .. "changes a line that still comes from that plugin and still holds the wrong text. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "textFixesEnabled", table = config }),
})

-- SECTION 11c: GUILD OF VAMPIRE HUNTERS
local mertaCategory = quests:createCategory(string.format("Guild of Vampire Hunters: Kill Merta%s",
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

-- New Patches: a new patch starts here, on the first page, until it is tested in game; then it moves to its page
local newPatches = page:createCategory("New Patches")

local ssqnCategory = newPatches:createCategory(string.format("Skyrim Style Quest Notifications: Missing Icons%s",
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

local animatedDialogueCategory = newPatches:createCategory(string.format("Animated Dialogue: Blocked Close-Up%s",
    getStatusText(config.isAnimatedDialogueActive())))
animatedDialogueCategory:createOnOffButton({
    label = "Keep the camera out of the speaker",
    description = "In a cramped room the dialogue close-up can be blocked by furniture or other people and end up "
        .. "inside the speaker's head. When that happens the camera stays at your own view and turns to the speaker. "
        .. "Restart after changing this setting.",
    variable = mwse.mcm.createTableVariable({ id = "animatedDialogueCameraEnabled", table = config }),
})

-- SECTION 12: TRAINER LOG
local trainerCategory = quests:createCategory(string.format("Trainer Log: Auto-Unlock Topics%s",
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
local graphicHerbalismCategory = behavior:createCategory(string.format("Graphic Herbalism: Respawn Delay%s",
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

-- Glow in the Dahrk: window lights
local gitdLightsCategory = behavior:createCategory(string.format("Glow in the Dahrk: Window Lights%s",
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
local ltbdCategory = behavior:createCategory(string.format("Let There Be Darkness: Rebuilt Interiors%s",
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
local chimesCategory = behavior:createCategory(string.format("Store Entrance Chimes: Exit Ring%s",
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
local affreshLogCategory = behavior:createCategory(string.format("AFFresh: Warehouse Shipping Log%s",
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
local itSaveCategory = behavior:createCategory(string.format("Immersive Travel: Saving While Travelling%s",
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
local itHoursCategory = behavior:createCategory(string.format("Immersive Travel: Service Refusal%s",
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

-- Immersive Travel: no fights reach the player during a trip
local fakeCoinCategory = behavior:createCategory("Quests for Clans and Vampire Legends")
fakeCoinCategory:createYesNoButton({
    label = "Prevent the Fake Gold Coin warning",
    description = "Gives the uncollected Fake Gold Coin a non-currency ID while preserving its appearance, "
        .. "value and ownership. Copies already picked up keep their original ID.",
    variable = mwse.mcm.createTableVariable({ id = "fakeGoldCoinEnabled", table = config }),
})

local erCategory = behavior:createCategory("Enchanting Realism: No Paralysis From Enchanters")

erCategory:createYesNoButton({
    label = "Take Back Spells That Act Just by Being Had",
    description = "To fill the enchanting menu, Enchanting Realism gives you every Magicka Expanded spell while you "
        .. "ask an enchanter, including ones that aren't cast: the Weather Magic pack's Ash Shell Paralysis is a "
        .. "disease, and it froze the player after the conversation. With this on, any disease, ability, curse or "
        .. "blight it gives is taken back at once; the castable spells stay for the menu. Its files are not edited. "
        .. "Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "enchantingRealismSpellsEnabled", table = config }),
})

local rnhCategory = behavior:createCategory("Robe-n-Hood: Keep Given Helmets")

rnhCategory:createYesNoButton({
    label = "Never Remove a Helmet That Isn't Robe-n-Hood's",
    description = "Robe-n-Hood removes, and so deletes, whatever helmet an NPC wears when it decides the NPC "
        .. "never owned one, then puts on a hood or weather hat. A helmet you gave a companion vanished that way. "
        .. "With this on, an NPC wearing a helmet that isn't one of Robe-n-Hood's hoods or weather hats is marked as "
        .. "owning it, so Robe-n-Hood leaves it on (and adds no hat over it). Robe-n-Hood's files are not edited. "
        .. "Helmets already lost don't come back. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "robenHoodHelmetsEnabled", table = config }),
})

local itBubbleCategory = behavior:createCategory(string.format("Immersive Travel: Safe Trips%s",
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

-- Potion drinking sound: gulp samples, or the game's Drink sound
local potionDrinkStatus = potionDrinkSound.hasGulpSamples() and " [Gulp samples detected]" or " [Vanilla Drink]"
local potionDrinkCategory = behavior:createCategory("Potion Drinking Sound" .. potionDrinkStatus)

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
local emptyBarterCategory = behavior:createCategory("Empty Merchant Barter")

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

-- SECTION 14: SEYDA NEEN COAST GUARD: CONTRABAND
local cgCategory = quests:createCategory(string.format("Seyda Neen Coast Guard: Contraband%s",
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


local topicsCategory = interface:createCategory(string.format("UI Expansion: Dialogue Topic Colours%s",
    getStatusText(config.isUIExpansionActive())))

topicsCategory:createYesNoButton({
    label = "Wait for the Topic List Before Colouring",
    description = "UI Expansion colours dialogue topics only once, when the window first opens. If another mod builds "
        .. "the window early (Immersive Travel, with travel NPCs), every topic stays amber. This makes the colouring "
        .. "wait until the topic list is ready. Neither mod is edited. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "uiExpansionTopicsEnabled", table = config }),
})

local personalEffectsCategory = quests:createCategory(string.format("Personal Effects: Census and Excise%s",
    getStatusText(config.isPersonalEffectsActive())))

personalEffectsCategory:createYesNoButton({
    label = "Run Its Census Scripts in Lua",
    description = "Runs Personal Effects' Census and Excise Office scripts in Lua instead (its plugin is still needed): "
        .. "your class's starting chest is unlocked and filled once, Sellus Gravius and the door guard keep facing the "
        .. "right way, and duplicate chests or copies of your character are cleaned up. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "personalEffectsEnabled", table = config }),
})

local mwcaCategory = behavior:createCategory(string.format("Animated Containers: MWCA Interop%s",
    getStatusText(config.isMwcaConsumerActive())))

mwcaCategory:createYesNoButton({
    label = "Enable MWCA Interop Stub",
    description = "Puts an empty MWCA.interop table on the MWSE load path so Animated Containers Rewritten can import "
        .. "mesh replacements from the OAAB and Garden of Dreams container addons. Those addons write into that table "
        .. "when they load; without it they do nothing. Official MWCA's own animator is not used, and a real "
        .. "MWCA/interop.lua already in Data Files is left alone. Off unless one of those mods is installed. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "mwcaInteropEnabled", table = config }),
})

local wtsCategory = setups:createCategory(string.format("Watch the Skies: Missing Metadata%s",
    getStatusText(config.isWatchTheSkiesInstalled())))

wtsCategory:createYesNoButton({
    label = "Log Missing-Metadata Error Instead of Stopping",
    description = "If Watch the Skies can't find its Watch the Skies-metadata.toml, it shows a message and then "
        .. "throws a Lua error that stops it starting. With this on, you still see the message, but the error is "
        .. "written to MWSE.log and the rest of the mod keeps going. Its files are not edited. Off unless Watch the "
        .. "Skies is installed. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "wtsMetadataLogEnabled", table = config }),
})

local partyAlchemyCategory = setups:createCategory(string.format("Party Alchemy: Module Message%s",
    getStatusText(config.isPartyAlchemyInstalled())))

partyAlchemyCategory:createYesNoButton({
    label = "Hide 'Switched to module' Message",
    description = "Party Alchemy shows a 'Switched to module: [...]' debug message at the main menu every time the "
        .. "game starts. This hides only that message, and only when it comes from Party Alchemy; its other messages "
        .. "and its log line are kept. Its files are not edited. Off unless Party Alchemy is installed. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "partyAlchemyModuleBoxEnabled", table = config }),
})

local kegDripCategory = performance:createCategory(string.format("Keg Drip: Refresh Cadence%s",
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

local essentialCategory = interface:createCategory(string.format("Essential Indicators: Prophecy Warning%s",
    getStatusText(config.isEssentialIndicatorsInstalled())))

essentialCategory:createYesNoButton({
    label = "Warn Only for Your Own Hits",
    description = "Essential Indicators shows its 'thread of prophecy' warning whenever an essential character is "
        .. "hurt, even by guards or creatures. With this on, it shows only when the hit came from you, a creature you "
        .. "summoned, or your arrow, bolt, thrown weapon or spell. Essential characters are still protected as before. "
        .. "Its files are not edited. Off unless Essential Indicators is installed. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "essentialAttackerFilterEnabled", table = config }),
})

local magicantCategory = performance:createCategory(string.format("Magican't: Menu Pause%s",
    getStatusText(config.isMagicantInstalled())))

magicantCategory:createYesNoButton({
    label = "Skip Fill-Bar Check While a Menu Is Open",
    description = "Magican't checks every frame whether you can afford your selected spell and greys the HUD "
        .. "magic bar if not. With this on, it doesn't check while a menu is open, so if you pick a new spell in "
        .. "the magic menu the bar updates when the menu closes. Its files are not edited. Off unless Magican't is "
        .. "installed. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "magicantMenuGuardEnabled", table = config }),
})

local aotcCategory = quests:createCategory(string.format("Ahead of the Classes: Starting Gear%s",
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

local attendMeCategory = performance:createCategory(string.format("Attend Me: Fewer Eye Rays%s",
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

local g7Category = performance:createCategory(string.format("MWSE Containers Extended: Linked Containers%s",
    getStatusText(config.isG7ContainersInstalled())))

g7Category:createYesNoButton({
    label = "Find Each Linked Container Once",
    description = "MWSE Containers Extended searches every cell for an item's linked container on each inventory "
        .. "tile, tooltip and equip. With this on, the container is found once and kept, and looked up again only "
        .. "if it is gone or was deleted (and after loading a save). Stands down by itself if its main.lua still has "
        .. "the old luafix KP4 edit. Its files are not edited. Off unless the mod is installed. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "g7ContainersLinkCacheEnabled", table = config }),
})

local ruinesCategory = quests:createCategory(string.format("Ruins'n'Relics: Old Journal%s",
    getStatusText(config.isRuinesRelicsInstalled())))

ruinesCategory:createYesNoButton({
    label = "Old Journal on a Table, No Pop-up",
    description = "Ruins'n'Relics gives you an Old Journal as soon as a game loads and shows a message about it, "
        .. "which on a new game lands in the middle of character creation. With this on, there is no message and the "
        .. "journal isn't added to your inventory: a new character finds it lying on the table in Seyda Neen's Census "
        .. "and Excise Office, in front of the release papers. A character already past character creation gets it "
        .. "in the inventory with no message. It is placed once per character. Its files are not edited. Off unless "
        .. "Ruins'n'Relics is installed. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "ruinesRelicsJournalEnabled", table = config }),
})

local hudCategory = behavior:createCategory(string.format("HUD Companion Health Bar: Same Blacklist as mwcompanions%s",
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

local keepThisCategory = interface:createCategory(string.format("Keep This: Marked Sales%s",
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

-- Mechanics Remastered and Improved Global Map Markers: world-map fast travel
local mrTravelCategory = interface:createCategory(string.format("Mechanics Remastered: Map Fast Travel%s",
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

local igmmTravelCategory = interface:createCategory(string.format("Improved Global Map Markers: Fast Travel from Icons%s",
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

local voicesCategory = interface:createCategory(string.format("Voices of Vvardenfell: Console%s",
    getStatusText(config.isAiVoicesActive())))

voicesCategory:createYesNoButton({
    label = "Hide Voice-Line Console Messages",
    description = "Keeps Voices of Vvardenfell's 'Playing Line' and 'Missing Line' messages out of the console. "
        .. "Other console messages are untouched, and that mod's files are not edited. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "aiVoicesConsoleEnabled", table = config }),
})

local instrumentCategory = behavior:createCategory(string.format("Bardic Inspiration: Musical Instruments%s",
    getStatusText(config.isBardicInspirationActive())))

instrumentCategory:createYesNoButton({
    label = "Enable Musical Instrument Whitelist",
    description = "Lets the items on the Musical Instruments page (drums, flutes, lyres...) be played with Bardic "
        .. "Inspiration, which otherwise only knows lutes. Use one from your inventory or a quick key to play; outdoors, "
        .. "use it again to stop. The songs are Bardic Inspiration's own. Needs a restart.",
    variable = mwse.mcm.createTableVariable({ id = "musicalInstrumentsEnabled", table = config }),
})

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
