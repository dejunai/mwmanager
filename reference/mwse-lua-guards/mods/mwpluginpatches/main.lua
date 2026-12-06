
local logInfo = require("suitelog").info
local config = require("mwpluginpatches.config")

local autoStartup = require("mwpluginpatches.patches.autoStartup")
local pandsfixes = require("mwpluginpatches.patches.pandsfixes")
local ysmirShield = require("mwpluginpatches.patches.ysmirShield")
local jiubDelay = require("mwpluginpatches.patches.jiubDelay")
local friendsAndFrensLore = require("mwpluginpatches.patches.friendsAndFrensLore")
local lostHeirDelay = require("mwpluginpatches.patches.lostHeirDelay")
local mabrDist = require("mwpluginpatches.patches.mabrDist")
local questTidy = require("mwpluginpatches.patches.questTidy")
local trainerLogUnlock = require("mwpluginpatches.patches.trainerLogUnlock")
local coastGuardContraband = require("mwpluginpatches.patches.coastGuardContraband")
local graphicHerbalismRespawn = require("mwpluginpatches.patches.graphicHerbalismRespawn")
local bardicInstruments = require("mwpluginpatches.patches.bardicInstruments")
local aiVoicesConsole = require("mwpluginpatches.patches.aiVoicesConsole")
local uiExpansionTopics = require("mwpluginpatches.patches.uiExpansionTopics")
local personalEffects = require("mwpluginpatches.patches.personalEffects")
local mwcaInterop = require("mwpluginpatches.patches.mwcaInterop")
local wtsMetadataLog = require("mwpluginpatches.patches.wtsMetadataLog")
local partyAlchemyModuleBox = require("mwpluginpatches.patches.partyAlchemyModuleBox")
local kegDripCadence = require("mwpluginpatches.patches.kegDripCadence")
local essentialAttackerFilter = require("mwpluginpatches.patches.essentialAttackerFilter")
local magicantMenuGuard = require("mwpluginpatches.patches.magicantMenuGuard")
local aheadOfTheClassesEquip = require("mwpluginpatches.patches.aheadOfTheClassesEquip")
local attendMeRays = require("mwpluginpatches.patches.attendMeRays")
local attendMeRecruitLabel = require("mwpluginpatches.patches.attendMeRecruitLabel")
local g7ContainersLinkCache = require("mwpluginpatches.patches.g7ContainersLinkCache")
local ruinesRelicsJournal = require("mwpluginpatches.patches.ruinesRelicsJournal")
local qcvlSemperioHello = require("mwpluginpatches.patches.qcvlSemperioHello")
local intruderKeyholder = require("mwpluginpatches.patches.intruderKeyholder")
local plantLights = require("mwpluginpatches.patches.plantLights")
local shrineMenus = require("mwpluginpatches.patches.shrineMenus")
local alchemySearch = require("mwpluginpatches.patches.alchemySearch")
local scriptedItemStacks = require("mwpluginpatches.patches.scriptedItemStacks")
local hiddenRobeArmorParts = require("mwpluginpatches.patches.hiddenRobeArmorParts")
local diseasesRestoredStats = require("mwpluginpatches.patches.diseasesRestoredStats")
local shipyardsTombDoor = require("mwpluginpatches.patches.shipyardsTombDoor")
local commandHandOff = require("mwpluginpatches.patches.commandHandOff")
local uiExpansionStatDamage = require("mwpluginpatches.patches.uiExpansionStatDamage")
local hudCompanionMirror = require("mwpluginpatches.patches.hudCompanionMirror")
local keepThisSale = require("mwpluginpatches.patches.keepThisSale")
local gitdWindowLights = require("mwpluginpatches.patches.gitdWindowLights")
local mapFastTravel = require("mwpluginpatches.patches.mapFastTravel")
local storeEntranceChimesExit = require("mwpluginpatches.patches.storeEntranceChimesExit")
local affreshShippingLog = require("mwpluginpatches.patches.affreshShippingLog")
local killMertaFix = require("mwpluginpatches.patches.killMertaFix")
local immersiveTravelAutosave = require("mwpluginpatches.patches.immersiveTravelAutosave")
local immersiveTravelHours = require("mwpluginpatches.patches.immersiveTravelHours")
local immersiveTravelBubble = require("mwpluginpatches.patches.immersiveTravelBubble")
local robenHoodHelmets = require("mwpluginpatches.patches.robenHoodHelmets")
local enchantingRealismSpells = require("mwpluginpatches.patches.enchantingRealismSpells")
local mcaSitters = require("mwpluginpatches.patches.mcaSitters")
local ltbdRebuiltCells = require("mwpluginpatches.patches.ltbdRebuiltCells")
local potionDrinkSound = require("mwpluginpatches.patches.potionDrinkSound")
local emptyBarterHide = require("mwpluginpatches.patches.emptyBarterHide")
local textFixes = require("mwpluginpatches.patches.textFixes")
local ssqnIcons = require("mwpluginpatches.patches.ssqnIcons")
local animatedDialogueCamera = require("mwpluginpatches.patches.animatedDialogueCamera")
local fakeGoldCoin = require("mwpluginpatches.patches.fakeGoldCoin")
local readBooksTake = require("mwpluginpatches.patches.readBooksTake")
local stAlchemyMossWebs = require("mwpluginpatches.patches.stAlchemyMossWebs")
local cleanTalesDazagh = require("mwpluginpatches.patches.cleanTalesDazagh")
local abotFishQuickLoot = require("mwpluginpatches.patches.abotFishQuickLoot")
local stuckCreatureGuard = require("mwpluginpatches.patches.stuckCreatureGuard")
local jiubCliffRacers = require("mwpluginpatches.patches.jiubCliffRacers")
local alchemyChanceRefresh = require("mwpluginpatches.patches.alchemyChanceRefresh")
local abotFishingRod = require("mwpluginpatches.patches.abotFishingRod")

-- OAAB and Garden of Dreams call include("MWCA.interop") at file scope when their
-- main.lua is loaded. That is after this file (load-priority 4500) and before
-- initialized, so the stub has to be in package.loaded now, not in onInitialized.
if config.enabled and config.mwcaInteropEnabled and config.isMwcaConsumerActive() then
    mwcaInterop.init()
end

-- Watch the Skies requires its util module, and Party Alchemy shows its module message on
-- initialized. Keg Drip registers its simulate handler at file scope, Essential Indicators its
-- damage handler and Magican't its enterFrame handler on initialized. Attend Me registers its command-wheel
-- simulate handler at file scope and its recruit one when recruiting starts; MWSE Containers Extended registers
-- its handlers at file scope. Ruins'n'Relics registers its loaded handler (the Old Journal hand-out) at file scope
-- too. Keep This registers its own barterOffer and inventory tile-click hooks here, so they are in place when
-- a barter menu opens. Glow in the Dahrk registers its reference and simulate handlers at file scope; the
-- window-light intercept wraps its interop table at start and registers before and after those events.
-- Dynamic Object Replacer loads its _OR_ tables on initialized and rolls each
-- reference on first activation; the ST Alchemy moss and web intercept wraps those
-- loaders at start and registers before DOR's referenceActivated.
-- Immersive Travel registers its save block when a trip starts; the wrap and the priority-100
-- autosave silence are in place from the start so they see that register.
-- Potion drinking registers playItemSound and addSound at priority 1000 so they
-- run before Character Sound Overhaul and Impact Sounds (default priority 0).
-- All of that happens after this file loads, so the intercepts go in now and see every one.
for _, patch in ipairs({ wtsMetadataLog, partyAlchemyModuleBox, kegDripCadence, essentialAttackerFilter, magicantMenuGuard,
    attendMeRays, attendMeRecruitLabel, g7ContainersLinkCache, ruinesRelicsJournal, keepThisSale, gitdWindowLights, immersiveTravelAutosave, potionDrinkSound, stAlchemyMossWebs }) do
    local ok, err = pcall(patch.init)
    if not ok then
        mwse.log("[mwpluginpatches] An intercept failed to start: %s", tostring(err))
    end
end

local function onInitialized()
    if not config.enabled then
        logInfo("[mwpluginpatches] Off: no patch is applied (turn it on in its MCM, then restart).")
        return
    end
    logInfo("[mwpluginpatches] Initializing unified plugin compatibility patches...")

    -- 1. AutoStartup (MCA & Ebonheart Underworks)
    if (config.mcaEnabled and config.isMcaActive()) or (config.euEnabled and config.isEbonheartUnderworksActive()) then
        autoStartup.init()
    end

    -- 2. Privileges & Services Fixes (Guard Cell Black Screen & Target Topic Filter)
    if (config.pAndSFixesEnabled or config.psGuardFixEnabled) and config.isPAndSActive() then
        pandsfixes.init()
    end

    -- 3. Ysmir Combat Shield (YARR)
    if config.ysmirShieldEnabled and config.isYsmirActive() then
        ysmirShield.init()
    end

    -- 4. Friends & Frens Jiub Companion Delayer
    if config.jiubDelayEnabled and config.isFriendsAndFrensActive() then
        jiubDelay.init()
    end
    if config.friendsAndFrensLoreEnabled and config.isFriendsAndFrensActive() then
        friendsAndFrensLore.init()
    end

    -- 5. The Lost Heir Delayer
    if config.lostHeirDelayEnabled and config.isLostHeirActive() then
        lostHeirDelay.init()
    end

    -- 6. Mabrigash Distribution Popup Suppression
    if config.mabrDistSuppressionEnabled and config.isMabrDistActive() then
        mabrDist.init()
    end

    -- Looping sound scripts (Cave Drips, Yet Another Better Sounds Patch, Expanded Sounds) are left to
    -- conflict-tools --scriptfix, which rewrites every GetSoundPlaying-guarded loop at its root.

    -- 10. Quest tidy (every quest plugin, from mwdialog_check's quest data)
    if config.questTidyEnabled or config.questListHideEnabled then
        questTidy.init(config)
    end

    -- 11. Trainer Log: Auto-Unlock Training Topics
    if config.trainerLogUnlockEnabled and config.isTrainerLogActive() then
        trainerLogUnlock.init()
    end

    if config.coastGuardContrabandEnabled then
        coastGuardContraband.init()
    end
    if config.graphicHerbalismRespawnEnabled and config.isGraphicHerbalismActive() then
        graphicHerbalismRespawn.init()
    end
    if config.musicalInstrumentsEnabled and config.isBardicInspirationActive() then
        bardicInstruments.init()
    end
    if config.aiVoicesConsoleEnabled and config.isAiVoicesActive() then
        aiVoicesConsole.init()
    end
    if config.uiExpansionTopicsEnabled and config.isUIExpansionActive() then
        uiExpansionTopics.init()
    end
    if config.personalEffectsEnabled and config.isPersonalEffectsActive() then
        personalEffects.init()
    end
    if config.aotcEquipOnceEnabled and config.isAheadOfTheClassesInstalled() then
        local ok, err = pcall(aheadOfTheClassesEquip.init)
        if not ok then mwse.log("[mwpluginpatches] Ahead of the Classes intercept failed to start: %s", tostring(err)) end
    end
    if config.hudCompanionMirrorEnabled and config.isHudCompanionInstalled() then
        local ok, err = pcall(hudCompanionMirror.init)
        if not ok then mwse.log("[mwpluginpatches] HUD Companion Health Bar mirror failed to start: %s", tostring(err)) end
    end
    if config.storeEntranceChimesExitEnabled and config.isStoreEntranceChimesActive() then
        storeEntranceChimesExit.init()
    end
    if config.affreshShippingLogEnabled and config.isAFFreshActive() then
        affreshShippingLog.init()
    end
    if config.killMertaFixEnabled and config.isGuildOfVampireHuntersActive() then
        killMertaFix.init()
    end
    -- Immersive Travel creates its Take me to... button in a default-priority
    -- MenuDialog hook; this registers afterward at priority -100 so the button exists.
    if config.immersiveTravelHoursEnabled and config.isImmersiveTravelInstalled() then
        local ok, err = pcall(immersiveTravelHours.init)
        if not ok then mwse.log("[mwpluginpatches] Immersive Travel hours intercept failed to start: %s", tostring(err)) end
    end
    if config.immersiveTravelBubbleEnabled and config.isImmersiveTravelInstalled() then
        local ok, err = pcall(immersiveTravelBubble.init)
        if not ok then mwse.log("[mwpluginpatches] Immersive Travel bubble failed to start: %s", tostring(err)) end
    end
    if config.robenHoodHelmetsEnabled and robenHoodHelmets.installed() then
        local ok, err = pcall(robenHoodHelmets.init)
        if not ok then mwse.log("[mwpluginpatches] Robe-n-Hood helmet guard failed to start: %s", tostring(err)) end
    end
    if config.enchantingRealismSpellsEnabled and enchantingRealismSpells.installed() then
        local ok, err = pcall(enchantingRealismSpells.init)
        if not ok then mwse.log("[mwpluginpatches] Enchanting Realism spell guard failed to start: %s", tostring(err)) end
    end

    if (config.mrMapTravelVisitedEnabled and config.isMechanicsRemasteredInstalled())
        or (config.igmmIconTravelEnabled and config.isImprovedGlobalMapMarkersInstalled()) then
        local ok, err = pcall(mapFastTravel.init)
        if not ok then mwse.log("[mwpluginpatches] Map fast travel intercept failed to start: %s", tostring(err)) end
    end

    -- Ungated: hide Barter when the speaker has no gold and no current stock.
    if config.emptyBarterHideEnabled then
        local ok, err = pcall(emptyBarterHide.init)
        if not ok then mwse.log("[mwpluginpatches] Empty barter hide failed to start: %s", tostring(err)) end
    end

    -- Dialogue typo fixes: each is tied to its plugin, topic, info id and broken passage.
    textFixes.init()

    -- Morrowind Comes Alive sitters: facing kept around Small QoL's activate turn
    -- (priority 10000 / -10000) and MCA eaters lifted onto their seat once per actor.
    if ((config.mcaSitterFacingEnabled or config.mcaSitterSeatEnabled) and config.isMcaActive())
        or config.posedSittersEnabled then
        local ok, err = pcall(mcaSitters.init)
        if not ok then mwse.log("[mwpluginpatches] MCA sitters intercept failed to start: %s", tostring(err)) end
    end

    -- Let There Be Darkness: interiors Cell Fixes rebuilt keep their own lighting, not LTBD's table for the
    -- original layout (its table is read on each cellChanged, so before the first one is soon enough).
    local okLtbd, errLtbd = pcall(ltbdRebuiltCells.init)
    if not okLtbd then mwse.log("[mwpluginpatches] Let There Be Darkness patch failed to start: %s", tostring(errLtbd)) end

    ssqnIcons.init()
    animatedDialogueCamera.init()
    qcvlSemperioHello.init()
    if intruderKeyholder.init() then
        logInfo("[mwpluginpatches] Intruder: a key you carry to a door in a cell makes you no trespasser there.")
    end
    if plantLights.init() then
        logInfo("[mwpluginpatches] Plant lights: a glowing plant group's light dims with each plant picked.")
    end
    alchemySearch.init()
    scriptedItemStacks.init()
    hiddenRobeArmorParts.init()
    if config.diseasesRestoredStatsEnabled and diseasesRestoredStats.init() then
        logInfo("[mwpluginpatches] Diseases Restored: a diseased creature's attribute bonus does not pile up.")
    end
    if config.shipyardsTombDoorEnabled and shipyardsTombDoor.init() then
        logInfo("[mwpluginpatches] Shipyards: the quest's Thelas tomb door goes once the kidnap quest is done.")
    end
    if commandHandOff.init() then
        logInfo("[mwpluginpatches] Command spells: an actor a script took over stays put when the command ends.")
    end
    if shrineMenus.init() then
        logInfo("[mwpluginpatches] Shrines: blessing boxes get a Cancel and spell tooltips.")
    end
    if cleanTalesDazagh.init() then
        logInfo("[mwpluginpatches] Clean Tales: den_dazagh leaves after the russula quest, once he is out of sight.")
    end
    if abotFishQuickLoot.init() then
        logInfo("[mwpluginpatches] More QuickLoot stays off dead Abot's Water Life fish, so a normal activation takes the fish.")
    end
    if stuckCreatureGuard.init() then
        logInfo("[mwpluginpatches] Stuck creatures: one in the ceiling or off the floor is moved to the nearest path grid point, then disabled if it happens again.")
    end
    if jiubCliffRacers.init() then
        logInfo("[mwpluginpatches] Friends & Frens: every kind of cliff racer counts toward Jiub's twenty.")
    end
    if alchemyChanceRefresh.init() then
        logInfo("[mwpluginpatches] Visible Alchemy: the success chance updates while the Alchemy menu is open.")
    end
    if abotFishingRod.init() then
        logInfo("[mwpluginpatches] Abot's Water Life: a fishing pole that comes into your inventory becomes Abot's fishing rod (one rod only).")
    end
    if config.uiExpansionStatDamageEnabled and config.isUIExpansionActive() then
        uiExpansionStatDamage.init()
        logInfo("[mwpluginpatches] UI Expansion: stat tooltips list damage left after its spell ended.")
    end
    fakeGoldCoin.init()
    readBooksTake.init()
    logInfo("[mwpluginpatches] Unified plugin compatibility patches initialized.")
end

event.register(tes3.event.initialized, onInitialized)

local function registerModConfig()
    require("mwpluginpatches.mcm")
end
event.register(tes3.event.modConfigReady, registerModConfig)
