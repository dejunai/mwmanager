
local logInfo = require("suitelog").info
local CONFIG_NAME = "mwpluginpatches"

local config = {}

-- Dynamic plugin active / installed checks
function config.isMcaActive()
    return tes3.isModActive("MCA.esm") or tes3.findGlobal("MCA_Loaded") ~= nil or tes3.getScript("MCA_setup") ~= nil
end

function config.isEbonheartUnderworksActive()
    return tes3.isModActive("Ebonheart_Underworks.esp") or tes3.findGlobal("dd19rebirthConfig") ~= nil or tes3.getScript("dd19_rebirthConfigScript") ~= nil
end

function config.isPsGuardActive()
    return tes3.isModActive("Privileges and Services.esp")
        or tes3.isModActive("Privileges&Services 1.1.esp")
        or tes3.isModActive("Privileges&Services - Improvement Patch.esp")
        or tes3.findGlobal("ABM_ll_GuardCallCell") ~= nil
        or tes3.getScript("ABM_ll_DetectPCCrimeScript") ~= nil
end
config.isPAndSActive = config.isPsGuardActive

function config.isTrainerLogActive()
    return tes3.isModActive("Trainer Log.esp")
        or tes3.isModActive("Trainer Log - AEA.esp")
        or tes3.isModActive("Trainer Log - AEA.ESP")
        or tes3.findDialogue("Training - Block") ~= nil
end

function config.isYsmirActive()
    return tes3.isModActive("YARR - yet another race revamp v1.2.ESP")
        or tes3.isModActive("YARR.esp")
        or tes3.getObject("exo_nord_ysmirshield") ~= nil
end

-- the load order can't change while the game runs, so once the game is initialized the answer is kept
local friendsAndFrensActive
function config.isFriendsAndFrensActive()
    if friendsAndFrensActive ~= nil then return friendsAndFrensActive end
    local active = tes3.isModActive("Friends & Frens - base.esm")
        or tes3.isModActive("Friends & Frens - Vvardenfell.ESP")
        or tes3.isModActive("Friends & Frens - TR.ESP")
        or tes3.isModActive("Friends and Frens.ESP")
        or tes3.isModActive("Friends and Frens - Jiub.esp")
        or tes3.getObject("aa_comp_jiub") ~= nil
    if tes3.isInitialized and tes3.isInitialized() then friendsAndFrensActive = active end
    return active
end

function config.isUIExpansionActive()
    return (lfs and lfs.fileexists and lfs.fileexists("Data Files/MWSE/mods/UI Expansion/MenuDialog.lua")) or false
end

function config.isLostHeirActive()
    return tes3.isModActive("t_lostheir.esp")
        or tes3.isModActive("LostHeir.esp")
end

function config.isMabrDistActive()
    return tes3.isModActive("MabrDist.esp")
        or tes3.findGlobal("gv_mabrDist") ~= nil
        or tes3.getScript("mabDist") ~= nil
end

function config.isCoastGuardContrabandActive()
    return tes3.isModActive("Vvardenfell Distribution - Seyda Neen Coast Guard.ESP")
        or tes3.findDialogue("contraband") ~= nil
end

function config.isAiVoicesActive()
    return (lfs and lfs.fileexists and lfs.fileexists("Data Files/MWSE/mods/AI Voices/main.lua")) or false
end

function config.isPersonalEffectsActive()
    return tes3.isModActive("Personal Effects_MWSE.ESP")
        or tes3.isModActive("Personal Effects.ESP")
        or tes3.getObject("R0_pe_basecont") ~= nil
        or tes3.getScript("R0_pe_init_scr") ~= nil
end

function config.isBardicInspirationActive()
    return tes3.isModActive("BardicInspiration.esp") == true
end


-- Resolve dynamic defaults based on whether target plugin is active in load order
function config.isGraphicHerbalismActive()
    return (lfs and lfs.fileexists and lfs.fileexists("Data Files/MWSE/mods/graphicHerbalism/main.lua"))
        or (tes3.isModActive and (tes3.isModActive("Graphic Herbalism.esp") or tes3.isModActive("Graphic Herbalism Extra.esp")))
        or false
end

function config.isMwcaConsumerActive()
    return (lfs and lfs.fileexists and (
        lfs.fileexists("Data Files/MWSE/mods/herbert100/animated containers/main.lua")
        or lfs.fileexists("Data Files/MWSE/mods/oaab/mwca/main.lua")
        or lfs.fileexists("Data Files/MWSE/mods/x32/mwca/main.lua")
    )) or false
end

-- Intercepts for tweaks that used to be hand edits (patches/: wtsMetadataLog, partyAlchemyModuleBox, kegDripCadence, essentialAttackerFilter, magicantMenuGuard, aheadOfTheClassesEquip). These run when
-- mwpluginpatches loads, before the load order is readable, so they look for the mod's own Lua file.
function config.isWatchTheSkiesInstalled()
    return (lfs and lfs.fileexists and lfs.fileexists("Data Files/MWSE/mods/tew/Watch the Skies/util.lua")) or false
end

function config.isPartyAlchemyInstalled()
    return (lfs and lfs.fileexists and lfs.fileexists("Data Files/MWSE/mods/partyAlchemy/main.lua")) or false
end

function config.isKegDripInstalled()
    return (lfs and lfs.fileexists and lfs.fileexists("Data Files/MWSE/mods/KegDrip/main.lua")) or false
end

function config.isEssentialIndicatorsInstalled()
    return (lfs and lfs.fileexists and lfs.fileexists("Data Files/MWSE/mods/Essential Indicators/main.lua")) or false
end

function config.isMagicantInstalled()
    return (lfs and lfs.fileexists and lfs.fileexists("Data Files/MWSE/mods/tew/Magican't/main.lua")) or false
end

function config.isCompanionLevelerInstalled()
    return (lfs and lfs.fileexists and lfs.fileexists("Data Files/MWSE/mods/companionLeveler/main.lua")) or false
end

function config.isNpcBirthsignsInstalled()
    return (lfs and lfs.fileexists and lfs.fileexists("Data Files/MWSE/mods/abot/npc birthsigns/main.lua")) or false
end

function config.isBuyingGameInstalled()
    return (lfs and lfs.fileexists and lfs.fileexists("Data Files/MWSE/mods/buyingGame/main.lua")) or false
end

function config.isAheadOfTheClassesInstalled()
    return (lfs and lfs.fileexists and lfs.fileexists("Data Files/MWSE/mods/Danae/Classes/main.lua")) or false
end

-- the intercepts that took over luafix KP1, KP2 and KP4 (patches/: attendMeRays, attendMeRecruitLabel, g7ContainersLinkCache)
function config.isAttendMeInstalled()
    return (lfs and lfs.fileexists and lfs.fileexists("Data Files/MWSE/mods/AttendMeMWSE/main.lua")) or false
end

function config.isG7ContainersInstalled()
    return (lfs and lfs.fileexists and lfs.fileexists("Data Files/MWSE/mods/Spammer/G7 Containers/main.lua")) or false
end

-- Ruins'n'Relics (patches/ruinesRelicsJournal): its Old Journal goes on a table instead of arriving with a pop-up
function config.isRuinesRelicsInstalled()
    return (lfs and lfs.fileexists and lfs.fileexists("Data Files/MWSE/mods/Ruines'n'relics/main.lua")) or false
end

function config.isHudCompanionInstalled()
    return (lfs and lfs.fileexists and lfs.fileexists("Data Files/MWSE/mods/Pirate/HUD Companion Health Bar/main.lua"))
        or false
end

-- Keep This (patches/keepThisSale): marked items stay out of a barter offer
function config.isKeepThisInstalled()
    return (lfs and lfs.fileexists and lfs.fileexists("Data Files/MWSE/mods/KeepThis/main.lua")) or false
end

-- Book Worm (patches/readBooksTake): a read book goes to the inventory without its window
function config.isBookWormInstalled()
    return (lfs and lfs.fileexists and lfs.fileexists("Data Files/MWSE/mods/mer/BookWorm/main.lua")) or false
end

-- ST Alchemy + Dynamic Object Replacer (patches/stAlchemyMossWebs): hanging moss and spider webs always become ingredients
function config.isStAlchemyDorInstalled()
    if not (lfs and lfs.fileexists) then return false end
    local dor = lfs.fileexists("Data Files/MWSE/lib/DOR/GPObjectReplacer.lua")
        or lfs.fileexists("Data Files/MWSE/mods/GPObjectReplace/main.lua")
    local sta = lfs.fileexists("Data Files/MWSE/mods/_OR_/_OR_STAlchemy.lua")
    return (dor and sta) or false
end

-- Glow in the Dahrk (patches/gitdWindowLights): interior window lights are kept to one per window
function config.isGlowInTheDahrkInstalled()
    return (lfs and lfs.fileexists and lfs.fileexists("Data Files/MWSE/mods/GlowInTheDahrk/interop.lua")) or false
end

-- Let There Be Darkness (patches/ltbdRebuiltCells): interiors Cell Fixes rebuilt keep their own lighting
function config.isLetThereBeDarknessInstalled()
    return (lfs and lfs.fileexists and lfs.fileexists("Data Files/MWSE/mods/RFD/LetThereBeDarkness/main.lua")) or false
end

-- Mechanics Remastered (patches/mapFastTravel): world-map fast travel only to places visited
function config.isMechanicsRemasteredInstalled()
    return (lfs and lfs.fileexists and lfs.fileexists("Data Files/MWSE/mods/MechanicsRemastered/mechanics/fasttravel.lua"))
        or false
end

-- Improved Global Map Markers on mapMarkerLib (patches/mapFastTravel): a click on its map icon reaches map fast travel
function config.isImprovedGlobalMapMarkersInstalled()
    return (lfs and lfs.fileexists and lfs.fileexists("Data Files/MWSE/mods/Improved Global Map Markers/main.lua")
        and lfs.fileexists("Data Files/MWSE/mods/diject/mapMarkerLib/interop.lua")) or false
end

-- Store Entrance Chimes (patches/storeEntranceChimesExit): leaving a chimed shop through a door rings the chime
function config.isStoreEntranceChimesActive()
    return tes3.isModActive("Store Entrance Chimes - Alt Ver.ESP")
        or tes3.isModActive("Store Entrance Chimes - TR Mainland.ESP")
        or tes3.isModActive("Store Entrance Chimes - Cyrodiil.ESP")
        or tes3.getObject("R0_furn_com_doorchime_01") ~= nil
        or tes3.getObject("R0_furn_com_doorchime_02") ~= nil
        or tes3.getObject("R0_furn_com_doorchime_03") ~= nil
        or tes3.getScript("R0_doorchime_scr") ~= nil
        or (tes3.getSound and tes3.getSound("R0_snd_doorchime_01") ~= nil)
end

-- AFFresh (patches/affreshShippingLog): any Warehouse Shipping Log counts for Raflod's book fetch
function config.isAFFreshActive()
    return tes3.isModActive("AFFresh.esm")
        or tes3.isModActive("AFFresh.ESP")
        or tes3.findDialogue("fetch a book") ~= nil
end

function config.isQcvlActive()
    return tes3.isModActive("Quests for Clans and Vampire Legends.ESP")
end

-- Clean Tales of Seyda Neen (patches/cleanTalesDazagh): den_dazagh leaves once the russula quest is done and he is out of sight
function config.isCleanTalesActive()
    return tes3.isModActive("Clean Tales of Seyda Neen.esp")
        or tes3.isModActive("Clean Tales of Seyda Neen.ESP")
end

-- More QuickLoot (patches/quickLootScriptedCorpses): the QuickLoot menu stays off a dead creature that carries
-- nothing and whose script has an OnActivate block. Any plugin's creatures; only More QuickLoot is detected.
function config.isMoreQuickLootInstalled()
    return (lfs and lfs.fileexists and lfs.fileexists("Data Files/MWSE/mods/herbert100/more quickloot/main.lua")) or false
end

function config.isQuickLootScriptedCorpsesActive()
    return config.isMoreQuickLootInstalled()
end

-- Seph's Enemy Bars and HUD Companion Health Bar (patches/koCompanionBars): a knocked-out companion's bar shows 1
-- health instead of mwcompanions' 10000. On when either bar mod is installed.
function config.isSephEnemyBarsInstalled()
    return (lfs and lfs.fileexists and lfs.fileexists("Data Files/MWSE/mods/Seph/EnemyBars/main.lua")) or false
end

function config.isKoCompanionBarsActive()
    return config.isSephEnemyBarsInstalled() or config.isHudCompanionInstalled()
end

-- Etheral Ghosts (patches/etheralGhostsSolid): a ghost from its list turns solid below a share of its health and when it
-- dies, so its corpse does not sink through a wall. Detected by the mod's main.lua.
function config.isEtheralGhostsInstalled()
    return (lfs and lfs.fileexists and lfs.fileexists("Data Files/MWSE/mods/etheralGhosts/main.lua")) or false
end

function config.isEtheralGhostsActive()
    return config.isEtheralGhostsInstalled()
end

-- Abot's Water Life fishing rod (patches/abotFishingRod): detected by the weapon ab01wlFishingRod itself, not by a file name
function config.isAbotFishingRodPresent()
    if not (tes3 and tes3.getObject) then return false end
    local ok, obj = pcall(tes3.getObject, "ab01wlFishingRod")
    if not ok or obj == nil then return false end
    return not (tes3.objectType and obj.objectType ~= tes3.objectType.weapon)
end


-- Visible Alchemy Success Chance (patches/alchemyChanceRefresh): the shown chance
-- updates when Alchemy, Intelligence or Luck changes while the Alchemy menu is open
function config.isVisibleAlchemySuccessChanceInstalled()
    return (lfs and lfs.fileexists and lfs.fileexists("Data Files/MWSE/mods/Visible Alchemy Success Chance/main.lua")) or false
end

function config.isAnimatedDialogueActive()
    return (lfs and lfs.fileexists and lfs.fileexists("Data Files/MWSE/mods/tauer/animated-dialogue/main.lua")) or false
end

function config.isSsqnActive()
    return (lfs and lfs.fileexists and lfs.fileexists("Data Files/MWSE/mods/ssqn/main.lua")) or false
end

-- Guild of Vampire Hunters (patches/killMertaFix): Kill Merta rumor is not finished; Ordinators do not tell it
function config.isGuildOfVampireHuntersActive()
    return tes3.isModActive("Guild of Vampire Hunters.ESP")
        or tes3.isModActive("Guild of Vampire Hunters.esp")
        or tes3.getObject("AAA_Daydrasi_Douvas") ~= nil
        or tes3.getScript("GoVH_disableIminda") ~= nil
end

-- Immersive Travel (patches/immersiveTravelAutosave, immersiveTravelHours): hide its mid-travel save warning for autosaves,
-- and hide Take me to... when any Service Refusal info matches the speaker
function config.isImmersiveTravelInstalled()
    return (lfs and lfs.fileexists and lfs.fileexists("Data Files/MWSE/mods/rfuzzo/ImmersiveTravel/main.lua")) or false
end

-- Sorry We're Closed (Povuh): night-time Service Refusal dialogue, including its Tamriel_Data add-on
function config.isSorryWereClosedActive()
    if tes3.isModActive and (
        tes3.isModActive("Sorry We're Closed.ESP")
        or tes3.isModActive("Sorry We're Closed.esp")
    ) then
        return true
    end
    local data = tes3.dataHandler
    local list = data and data.nonDynamicData and (data.nonDynamicData.activeMods or data.nonDynamicData.plugins)
    if type(list) == "table" then
        for _, plugin in ipairs(list) do
            local name = plugin.filename or plugin.name or plugin
            if type(name) == "string" and string.find(string.lower(name), "sorry we're closed", 1, true) then
                return true
            end
        end
    end
    return (lfs and lfs.fileexists and (
        lfs.fileexists("Data Files/Sorry We're Closed.ESP")
        or lfs.fileexists("Data Files/Sorry We're Closed.esp")
    )) or false
end

-- true when a mod's Lua file (path under Data Files/MWSE/mods) contains text; used to see an old luafix edit
-- ("-- local fix (KPn)") so an intercept doing the same job stands down. Read only, once per intercept at start.
function config.modFileHas(relativePath, text)
    if type(relativePath) ~= "string" or type(text) ~= "string" or not io or not io.open then return false end
    local f = io.open("Data Files/MWSE/mods/" .. relativePath, "rb")
    if not f then return false end
    local ok, data = pcall(f.read, f, "*a")
    f:close()
    return ok and type(data) == "string" and data:find(text, 1, true) ~= nil
end

local function getDynamicDefaults()
    local mca = config.isMcaActive()
    local eu = config.isEbonheartUnderworksActive()
    local ps = config.isPAndSActive()
    local ysmir = config.isYsmirActive()
    local fnf = config.isFriendsAndFrensActive()
    local lostHeir = config.isLostHeirActive()
    local mabr = config.isMabrDistActive()
    local trainerLog = config.isTrainerLogActive()
    local coastGuard = config.isCoastGuardContrabandActive()
    local bardic = config.isBardicInspirationActive()

    return {
        enabled = false,          -- the whole mod

        -- Coast Guard Contraband Bulk Turn-In & Filter
        coastGuardContrabandEnabled = coastGuard,
        coastGuardBulkTurnIn = true,
        coastGuardHideExhausted = true,
        coastGuardTurnInSkooma = true,
        coastGuardTurnInRawEbony = true,
        coastGuardTurnInRawGlass = true,
        coastGuardTurnInMoonSugar = true,
        coastGuardTurnInAshStatues = true,
        coastGuardTurnInVampireDust = false,

        -- AutoStartup: Morrowind Comes Alive
        mcaEnabled = mca,
        mcaCompanions = false,
        mcaCourtesans = "none",
        mcaHostileDrunks = false,
        mcaRespawnCaves = false,
        mcaBanditAttacksTowns = false,
        mcaHostileAshlanders = false,
        mcaCrossroadBandits = false,
        mcaPartySize = 0,

        -- AutoStartup: Ebonheart Underworks
        euEnabled = eu,
        euRebirth = false,
        euThiefBranch = false,

        -- Privileges & Services Fixes
        pAndSFixesEnabled = ps,

        -- Quest tidy: quest topics hidden after their quest; quests off the journal's quest lists while no one can finish them
        questTidyEnabled = true,
        questListHideEnabled = true,
        fakeGoldCoinEnabled = true,
        textFixesEnabled = true,

        -- Trainer Log: Auto-Unlock Training Topics
        trainerLogUnlockEnabled = trainerLog,
        trainerLogAutoUnlockOnLoad = true,

        -- Ysmir Combat Shield (YARR)
        ysmirShieldEnabled = ysmir,

        -- Friends & Frens Jiub Companion Delay
        jiubDelayEnabled = fnf,
        jiubDelayMinutes = 5,
        jiubSyncAppearance = true,
        jiubExcludeCensusOffice = true,

        -- Friends & Frens: converted vanilla NPCs keep their generic dialogue
        friendsAndFrensLoreEnabled = fnf,

        -- Friends & Frens: Jiub's stage 1 journal entry says he joined, once he has
        jiubJoinedJournalEnabled = fnf,

        -- UI Expansion: topic colours wait until the topic list exists
        uiExpansionTopicsEnabled = config.isUIExpansionActive(),

        -- The Lost Heir Delayer
        lostHeirDelayEnabled = lostHeir,

        -- Mabrigash Distribution Popup Suppression
        mabrDistSuppressionEnabled = mabr,

        -- Personal Effects: its Census and Excise scripts run in Lua
        personalEffectsEnabled = config.isPersonalEffectsActive(),

        -- Voices of Vvardenfell: its routine lines in the player's console
        aiVoicesConsoleEnabled = config.isAiVoicesActive(),

        -- Bardic Inspiration: items that count as instruments besides its lutes (lower-case ids)
        musicalInstrumentsEnabled = bardic,
        musicalInstruments = {
            misc_de_drum_01 = true, misc_de_drum_02 = true,
            t_imp_drum_01 = true, t_imp_drum_02 = true, t_imp_drum_03 = true, t_imp_drum_04 = true,
            t_nor_deerskindrum_01 = true, t_nor_music_drum_01 = true, t_nor_music_drum_02 = true,
            t_nor_music_drum_03 = true, t_nor_music_drum_04 = true, t_orc_drum_01 = true, t_rga_drum_01 = true,
            t_de_music_lyre_01 = true, t_de_music_panflute_01 = true, t_nor_music_flute_01 = true,
            t_nor_music_lyre_01 = true, t_nor_music_lyre_02 = true, t_nor_music_warhorn_01 = true,
            t_rga_flute_01 = true,
            ab_misc_6thflute = true, ab_misc_ashlflute = true, ab_mus_6thflute = true, ab_mus_ashlflute = true,
            ab_mus_ashllyre = true, ab_mus_deharp = true, ab_mus_delyre = true,
        },

        -- Graphic Herbalism Respawn Delay (days)
        graphicHerbalismRespawnEnabled = config.isGraphicHerbalismActive(),
        herbRespawnDays = 3,

        -- MWCA interop stub for Animated Containers Rewritten and OAAB / Garden of Dreams addons
        mwcaInteropEnabled = config.isMwcaConsumerActive(),

        -- Intercepts that replace old hand edits (patches/: wtsMetadataLog, partyAlchemyModuleBox, kegDripCadence, essentialAttackerFilter, magicantMenuGuard)
        wtsMetadataLogEnabled = config.isWatchTheSkiesInstalled(),
        partyAlchemyModuleBoxEnabled = config.isPartyAlchemyInstalled(),
        kegDripCadenceEnabled = config.isKegDripInstalled(),
        kegDripIntervalSeconds = 3,
        essentialAttackerFilterEnabled = config.isEssentialIndicatorsInstalled(),
        magicantMenuGuardEnabled = config.isMagicantInstalled(),

        -- Companion Leveler: its Ability List also shows the companion's own abilities and powers
        companionLevelerInnateEnabled = config.isCompanionLevelerInstalled(),

        -- NPC Birthsigns: its companion check skips an NPC whose script has no instance yet (engine crash)
        npcBirthsignsContextGuardEnabled = config.isNpcBirthsignsInstalled(),

        -- Item transfers: unequipped handlers see no item data while tes3.transferItem, removeItem or addItem runs (crash)
        transferUnequipGuardEnabled = true,

        -- Ahead of the Classes: its post-chargen equip pass fills each slot with at most one item
        aotcEquipOnceEnabled = config.isAheadOfTheClassesInstalled(),

        -- Attend Me and MWSE Containers Extended: the per-frame work luafix KP1, KP2 and KP4 used to cut by editing them
        attendMeRaysEnabled = config.isAttendMeInstalled(),
        attendMeRecruitLabelEnabled = config.isAttendMeInstalled(),
        g7ContainersLinkCacheEnabled = config.isG7ContainersInstalled(),

        -- Ruins'n'Relics: no "old journal" pop-up at new game; the book lies on the table in the Census and Excise Office
        ruinesRelicsJournalEnabled = config.isRuinesRelicsInstalled(),

        -- HUD Companion Health Bar: its blacklist and mwcompanions' never-followers list kept the same
        hudCompanionMirrorEnabled = config.isHudCompanionInstalled(),

        -- Keep This: marked items cannot be placed in a barter offer, and an offer that already has one is blocked
        keepThisSaleEnabled = config.isKeepThisInstalled(),

        -- Book Worm: a book on its read list goes to the inventory without its window; notes join the list
        readBooksTakeEnabled = config.isBookWormInstalled(),
        -- Left Shift: Alt never reaches the game (Windows takes it); Ctrl is sneak, mwcriminal's steal mode
        readBooksOpenKey = { keyCode = 42, isShiftDown = false, isAltDown = false, isControlDown = false },

        -- Glow in the Dahrk: interior window lights are kept to one per window so they do not stack
        gitdWindowLightsEnabled = config.isGlowInTheDahrkInstalled(),

        -- Mechanics Remastered and Improved Global Map Markers: map fast travel only to visited places,
        -- and a click on a map icon reaches it (where both are installed: places that show an icon)
        mrMapTravelVisitedEnabled = config.isMechanicsRemasteredInstalled(),
        igmmIconTravelEnabled = config.isImprovedGlobalMapMarkersInstalled(),
        mapTravelIconOnlyEnabled = true,

        -- Store Entrance Chimes: leaving a chimed shop through a door rings the same chime once
        storeEntranceChimesExitEnabled = config.isStoreEntranceChimesActive(),

        -- AFFresh: any book named Warehouse Shipping Log counts for Raflod's fetch-a-book quest
        affreshShippingLogEnabled = config.isAFFreshActive(),

        -- Guild of Vampire Hunters: the Kill Merta rumor does not finish the quest; Ordinators do not tell it
        killMertaFixEnabled = config.isGuildOfVampireHuntersActive(),
        ssqnIconsEnabled = config.isSsqnActive(),
        ssqnGuessEnabled = false,
        -- Animated Dialogue: a blocked close-up keeps the player's view instead of ending inside the speaker
        animatedDialogueCameraEnabled = config.isAnimatedDialogueActive(),
        -- Animated Dialogue: cached particle controllers and flicker lights that left the scene are dropped
        animatedDialogueGuardEnabled = config.isAnimatedDialogueActive(),
        -- Quests for Clans and Vampire Legends: Semperio Elayne says his Hello (which removes the fallen tree) on approach
        qcvlSemperioHelloEnabled = config.isQcvlActive(),
        -- Intruder: carrying a key to a door in a cell means you are not a trespasser there
        intruderKeyholderEnabled = true,
        -- Graphic Herbalism: a glowing plant group's light dims with each plant picked (replaces Harvest Lights)
        plantLightsEnabled = config.isGraphicHerbalismActive(),

        -- Clean Tales of Seyda Neen: den_dazagh is disabled after the russula quest, once he is out of sight
        cleanTalesDazaghEnabled = config.isCleanTalesActive(),
        -- More QuickLoot: no QuickLoot menu on an empty dead creature whose script has an OnActivate block
        quickLootScriptedCorpsesEnabled = config.isQuickLootScriptedCorpsesActive(),
        -- Seph's Enemy Bars / HUD Companion Health Bar: a knocked-out companion's bar shows 1 health, not 10000
        koCompanionBarsEnabled = config.isKoCompanionBarsActive(),
        -- Etheral Ghosts: a ghost turns solid once its health is below this share of its base health (0: only when
        -- it dies), stays solid when it dies, and is ethereal again if it heals back above the share
        etheralGhostsSolidEnabled = config.isEtheralGhostsActive(),
        etheralGhostsSolidPercent = 15,
        -- Abot's Water Life: a fishing pole that comes into the player's inventory becomes ab01wlFishingRod (one rod only)
        abotFishingRodEnabled = config.isAbotFishingRodPresent(),
        -- Any creature: one that drifted into the ceiling or off the floor goes to the nearest path grid point;
        -- flagged a second time it is disabled
        stuckCreatureGuardEnabled = true,
        -- Visible Alchemy Success Chance: the shown chance updates while the Alchemy menu is open
        alchemyChanceRefreshEnabled = config.isVisibleAlchemySuccessChanceInstalled(),
        -- ST Alchemy: hanging moss and spider webs always become ingredient containers
        stAlchemyMossWebsEnabled = config.isStAlchemyDorInstalled(),
        -- Shrines from any mod: a Cancel on blessing boxes that lack one, spell tooltips on blessing buttons
        shrineMenusEnabled = true,
        -- UI Expansion: ingredient search matches only known effects and keeps its text between slots
        alchemySearchEnabled = config.isUIExpansionActive(),
        -- Carried items whose script has no variables drop their empty item data, so they stack
        scriptedItemStacksEnabled = true,
        -- Hidden Robe Armor: every part of a pauldron or bracer is hidden under a robe, not only the pauldron/wrist slots
        hiddenRobeArmorPartsEnabled = true,
        -- Command spells: an actor a script took over while commanded is not sent back when the command ends
        commandHandOffEnabled = true,
        -- Diseases Restored: a diseased creature's attribute bonus is given once, not again on every cell change
        diseasesRestoredStatsEnabled = true,
        -- Shipyards of Vvardenfell: the kidnap quest's Thelas tomb door is taken away once the quest is done (90)
        shipyardsTombDoorEnabled = true,
        -- Friends & Frens: every kind of cliff racer (other mods', diseased, blighted) counts toward Jiub's twenty
        jiubCliffRacersEnabled = fnf,
        -- UI Expansion: stat tooltips list damage no active spell accounts for
        uiExpansionStatDamageEnabled = config.isUIExpansionActive(),

        -- Immersive Travel: hide "You cannot save the game while travelling" for autosaves only
        immersiveTravelAutosaveEnabled = config.isImmersiveTravelInstalled(),

        -- Immersive Travel: hide Take me to... when a Service Refusal info matches
        immersiveTravelHoursEnabled = config.isImmersiveTravelInstalled(),

        -- Immersive Travel: actors near the mount, or hostile to the player, get Fight 0 for the trip
        immersiveTravelBubbleEnabled = config.isImmersiveTravelInstalled(),

        -- Immersive Travel: dead, disabled and deleted actors are never picked as passengers
        immersiveTravelPassengersEnabled = config.isImmersiveTravelInstalled(),

        -- Buying Game: contraband the merchant would report is marked in your inventory while bartering
        contrabandIconEnabled = config.isBuyingGameInstalled(),

        -- Robe-n-Hood: a helmet that isn't one of its hoods or weather hats is never removed
        robenHoodHelmetsEnabled = true,

        -- Robe-n-Hood: an NPC whose 'companion' is 1 is left alone (no hood put on, no helmet deleted)
        robenHoodCompanionsEnabled = true,

        -- Enchanting Realism: diseases/abilities it hands out for the enchanting menu are taken back at once
        enchantingRealismSpellsEnabled = true,

        -- Potion drinking sound: gulp from CSO or Impact Sounds when present, else Drink
        potionDrinkSoundEnabled = true,

        -- Hide Barter when the speaker has no barter gold and nothing the engine would currently sell
        emptyBarterHideEnabled = true,

        -- Morrowind Comes Alive sitters (patches/mcaSitters): keep posed NPCs' facing on activate;
        -- lift MCA eaters onto their seat when a seat-rooted AM\\xAM_Eater.kf wins
        mcaSitterFacingEnabled = config.isMcaActive(),
        mcaSitterSeatEnabled = config.isMcaActive(),
        -- any NPC with its own animation sitting on nothing is moved onto the nearest free seat (patches/mcaSitters)
        posedSittersEnabled = true,

        -- Let There Be Darkness: interiors Cell Fixes rebuilt keep their own lighting, not LTBD's table
        ltbdRebuiltCellsEnabled = config.isLetThereBeDarknessInstalled(),
    }
end

local loadedConfig = mwse.loadConfig(CONFIG_NAME)
local dynamicDefaults = getDynamicDefaults()

if loadedConfig == nil then
    loadedConfig = {}
    -- Migrate settings from legacy configs if they existed
    local oldAuto = mwse.loadConfig("AutoStartupConfig")
    if oldAuto then
        for k, v in pairs(oldAuto) do
            loadedConfig[k] = v
        end
    end
    local oldFnf = mwse.loadConfig("FriendsAndFrensJiubDelay")
    if oldFnf then
        if oldFnf.enabled ~= nil then loadedConfig.jiubDelayEnabled = oldFnf.enabled end
        if oldFnf.delayMinutes ~= nil then loadedConfig.jiubDelayMinutes = oldFnf.delayMinutes end
        if oldFnf.syncAppearance ~= nil then loadedConfig.jiubSyncAppearance = oldFnf.syncAppearance end
        if oldFnf.excludeCensusOffice ~= nil then loadedConfig.jiubExcludeCensusOffice = oldFnf.excludeCensusOffice end
    end
end

local needsSave = loadedConfig.doorLockCompatibilityEnabled ~= nil
    or loadedConfig.doorLockedNotification ~= nil
    or loadedConfig.arrilleInnCompatibilityEnabled ~= nil
loadedConfig.arrilleInnCompatibilityEnabled = nil
loadedConfig.doorLockCompatibilityEnabled = nil
loadedConfig.doorLockedNotification = nil
-- the Water Life fish QuickLoot skip became the scripted-corpse one: an old "off" stays off, a new choice wins
if loadedConfig.abotFishQuickLootEnabled ~= nil then
    if loadedConfig.quickLootScriptedCorpsesEnabled == nil and loadedConfig.abotFishQuickLootEnabled == false then
        loadedConfig.quickLootScriptedCorpsesEnabled = false
    end
    loadedConfig.abotFishQuickLootEnabled = nil
    needsSave = true
end

-- Merge with dynamic defaults so newly active plugins default on
local defaulted = {}
for k, v in pairs(dynamicDefaults) do
    if loadedConfig[k] == nil then
        loadedConfig[k] = v
        defaulted[k] = true
    end
end

-- Copy into config table
for k, v in pairs(loadedConfig) do
    config[k] = v
end

-- a setting still at its "is that mod installed?" default is not saved, so it follows the default when the mod
-- is installed or removed later; one the player changed in the MCM (it differs from the default) is saved
local currentDefaults = dynamicDefaults
function config.save()
    local toSave = {}
    for k, v in pairs(config) do
        if type(v) ~= "function" then
            if defaulted[k] and v ~= currentDefaults[k] then defaulted[k] = nil end
            if not defaulted[k] then toSave[k] = v end
        end
    end
    mwse.saveConfig(CONFIG_NAME, toSave)
end

if config.mcaPartySize == 3 then
    config.mcaPartySize = 2
    logInfo("[mwpluginpatches] MCA party size 3 was invalid; changed it to MCA's largest option (2-20).")
    needsSave = true
end
if needsSave then
    config.save()
end

-- This file runs before the game data is loaded, when plugin and object checks (MCA, Ysmir, Friends & Frens...)
-- can still say no, so a save until now leaves those defaults out. Refill them once the checks can answer,
-- before any patch starts; they stay unsaved until the player changes them (config.save).
if event and event.register then
    event.register(tes3.event.initialized, function()
        currentDefaults = getDynamicDefaults()
        for k, v in pairs(currentDefaults) do
            if defaulted[k] then config[k] = v end
        end
    end, { priority = 100000 })
end

return config
