
local logInfo = require("suitelog").info
local config = require("mwpluginpatches.config")

local autoStartup = require("mwpluginpatches.patches.autoStartup")
local pandsfixes = require("mwpluginpatches.patches.pandsfixes")
local ysmirShield = require("mwpluginpatches.patches.ysmirShield")
local jiubDelay = require("mwpluginpatches.patches.jiubDelay")
local friendsAndFrensLore = require("mwpluginpatches.patches.friendsAndFrensLore")
local jiubJoinedJournal = require("mwpluginpatches.patches.jiubJoinedJournal")
local lostHeirDelay = require("mwpluginpatches.patches.lostHeirDelay")
local mabrDist = require("mwpluginpatches.patches.mabrDist")
local questTidy = require("mwpluginpatches.patches.questTidy")
local trainerLogUnlock = require("mwpluginpatches.patches.trainerLogUnlock")
local coastGuardContraband = require("mwpluginpatches.patches.coastGuardContraband")
local graphicHerbalismRespawn = require("mwpluginpatches.patches.graphicHerbalismRespawn")
local companionLevelerInnate = require("mwpluginpatches.patches.companionLevelerInnate")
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
local npcBirthsignsContextGuard = require("mwpluginpatches.patches.npcBirthsignsContextGuard")
local transferUnequipGuard = require("mwpluginpatches.patches.transferUnequipGuard")
local robenHoodCompanions = require("mwpluginpatches.patches.robenHoodCompanions")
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
local immersiveTravelPassengers = require("mwpluginpatches.patches.immersiveTravelPassengers")
local contrabandIcon = require("mwpluginpatches.patches.contrabandIcon")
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
local animatedDialogueGuard = require("mwpluginpatches.patches.animatedDialogueGuard")
local fakeGoldCoin = require("mwpluginpatches.patches.fakeGoldCoin")
local readBooksTake = require("mwpluginpatches.patches.readBooksTake")
local stAlchemyMossWebs = require("mwpluginpatches.patches.stAlchemyMossWebs")
local cleanTalesDazagh = require("mwpluginpatches.patches.cleanTalesDazagh")
local quickLootScriptedCorpses = require("mwpluginpatches.patches.quickLootScriptedCorpses")
local stuckCreatureGuard = require("mwpluginpatches.patches.stuckCreatureGuard")
local jiubCliffRacers = require("mwpluginpatches.patches.jiubCliffRacers")
local alchemyChanceRefresh = require("mwpluginpatches.patches.alchemyChanceRefresh")
local abotFishingRod = require("mwpluginpatches.patches.abotFishingRod")
local koCompanionBars = require("mwpluginpatches.patches.koCompanionBars")
local etheralGhostsSolid = require("mwpluginpatches.patches.etheralGhostsSolid")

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
    attendMeRays, attendMeRecruitLabel, g7ContainersLinkCache, ruinesRelicsJournal, keepThisSale, gitdWindowLights, immersiveTravelAutosave, potionDrinkSound, stAlchemyMossWebs,
    npcBirthsignsContextGuard, robenHoodCompanions, contrabandIcon }) do
    local ok, err = pcall(patch.init)
    if not ok then
        mwse.log("[mwpluginpatches] An intercept failed to start: %s", tostring(err))
    end
end

-- One patch that throws while starting must not stop the patches after it: every init below goes through here.
local function safeInit(name, fn)
    local ok, result = pcall(fn)
    if not ok then
        mwse.log("[mwpluginpatches] %s failed to start: %s", name, tostring(result))
        return false
    end
    return result
end

local function onInitialized()
    if not config.enabled then
        logInfo("[mwpluginpatches] Off: no patch is applied (turn it on in its MCM, then restart).")
        return
    end
    logInfo("[mwpluginpatches] Initializing unified plugin compatibility patches...")

    -- 1. AutoStartup (MCA & Ebonheart Underworks)
    if (config.mcaEnabled and config.isMcaActive()) or (config.euEnabled and config.isEbonheartUnderworksActive()) then
        safeInit("autoStartup", function() return autoStartup.init() end)
    end

    -- 2. Privileges & Services Fixes (Guard Cell Black Screen & Target Topic Filter)
    if config.pAndSFixesEnabled and config.isPAndSActive() then
        safeInit("pandsfixes", function() return pandsfixes.init() end)
    end

    -- 3. Ysmir Combat Shield (YARR)
    if config.ysmirShieldEnabled and config.isYsmirActive() then
        safeInit("ysmirShield", function() return ysmirShield.init() end)
    end

    -- 4. Friends & Frens Jiub Companion Delayer
    if config.jiubDelayEnabled and config.isFriendsAndFrensActive() then
        safeInit("jiubDelay", function() return jiubDelay.init() end)
    end
    if config.friendsAndFrensLoreEnabled and config.isFriendsAndFrensActive() then
        safeInit("friendsAndFrensLore", function() return friendsAndFrensLore.init() end)
    end
    if config.jiubJoinedJournalEnabled and config.isFriendsAndFrensActive() then
        safeInit("jiubJoinedJournal", function() return jiubJoinedJournal.init() end)
    end

    -- 5. The Lost Heir Delayer
    if config.lostHeirDelayEnabled and config.isLostHeirActive() then
        safeInit("lostHeirDelay", function() return lostHeirDelay.init() end)
    end

    -- 6. Mabrigash Distribution Popup Suppression
    if config.mabrDistSuppressionEnabled and config.isMabrDistActive() then
        safeInit("mabrDist", function() return mabrDist.init() end)
    end

    -- Looping sound scripts (Cave Drips, Yet Another Better Sounds Patch, Expanded Sounds) are left to
    -- conflict-tools --scriptfix, which rewrites every GetSoundPlaying-guarded loop at its root.

    -- 10. Quest tidy (every quest plugin, from mwdialog_check's quest data)
    if config.questTidyEnabled or config.questListHideEnabled then
        safeInit("questTidy", function() return questTidy.init(config) end)
    end

    -- 11. Trainer Log: Auto-Unlock Training Topics
    if config.trainerLogUnlockEnabled and config.isTrainerLogActive() then
        safeInit("trainerLogUnlock", function() return trainerLogUnlock.init() end)
    end

    if config.coastGuardContrabandEnabled then
        safeInit("coastGuardContraband", function() return coastGuardContraband.init() end)
    end
    if config.graphicHerbalismRespawnEnabled and config.isGraphicHerbalismActive() then
        safeInit("graphicHerbalismRespawn", function() return graphicHerbalismRespawn.init() end)
    end
    if config.companionLevelerInnateEnabled and config.isCompanionLevelerInstalled() then
        safeInit("companionLevelerInnate", function() return companionLevelerInnate.init() end)
    end
    if config.musicalInstrumentsEnabled and config.isBardicInspirationActive() then
        safeInit("bardicInstruments", function() return bardicInstruments.init() end)
    end
    if config.aiVoicesConsoleEnabled and config.isAiVoicesActive() then
        safeInit("aiVoicesConsole", function() return aiVoicesConsole.init() end)
    end
    if config.uiExpansionTopicsEnabled and config.isUIExpansionActive() then
        safeInit("uiExpansionTopics", function() return uiExpansionTopics.init() end)
    end
    if config.personalEffectsEnabled and config.isPersonalEffectsActive() then
        safeInit("personalEffects", function() return personalEffects.init() end)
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
        safeInit("storeEntranceChimesExit", function() return storeEntranceChimesExit.init() end)
    end
    if config.affreshShippingLogEnabled and config.isAFFreshActive() then
        safeInit("affreshShippingLog", function() return affreshShippingLog.init() end)
    end
    if config.killMertaFixEnabled and config.isGuildOfVampireHuntersActive() then
        safeInit("killMertaFix", function() return killMertaFix.init() end)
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
    safeInit("immersiveTravelPassengers", function() return immersiveTravelPassengers.init() end)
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
    safeInit("textFixes", function() return textFixes.init() end)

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

    safeInit("ssqnIcons", function() return ssqnIcons.init() end)
    safeInit("animatedDialogueCamera", function() return animatedDialogueCamera.init() end)
    safeInit("animatedDialogueGuard", function() return animatedDialogueGuard.init() end)
    safeInit("qcvlSemperioHello", function() return qcvlSemperioHello.init() end)
    if safeInit("intruderKeyholder", function() return intruderKeyholder.init() end) then
        logInfo("[mwpluginpatches] Intruder: a key you carry to a door in a cell makes you no trespasser there.")
    end
    if safeInit("plantLights", function() return plantLights.init() end) then
        logInfo("[mwpluginpatches] Plant lights: a glowing plant group's light dims with each plant picked.")
    end
    safeInit("alchemySearch", function() return alchemySearch.init() end)
    safeInit("scriptedItemStacks", function() return scriptedItemStacks.init() end)
    safeInit("hiddenRobeArmorParts", function() return hiddenRobeArmorParts.init() end)
    if config.diseasesRestoredStatsEnabled and safeInit("diseasesRestoredStats", function() return diseasesRestoredStats.init() end) then
        logInfo("[mwpluginpatches] Diseases Restored: a diseased creature's attribute bonus does not pile up.")
    end
    if config.shipyardsTombDoorEnabled and safeInit("shipyardsTombDoor", function() return shipyardsTombDoor.init() end) then
        logInfo("[mwpluginpatches] Shipyards: the quest's Thelas tomb door goes once the kidnap quest is done.")
    end
    if safeInit("commandHandOff", function() return commandHandOff.init() end) then
        logInfo("[mwpluginpatches] Command spells: an actor a script took over stays put when the command ends.")
    end
    if safeInit("shrineMenus", function() return shrineMenus.init() end) then
        logInfo("[mwpluginpatches] Shrines: blessing boxes get a Cancel and spell tooltips.")
    end
    if safeInit("cleanTalesDazagh", function() return cleanTalesDazagh.init() end) then
        logInfo("[mwpluginpatches] Clean Tales: den_dazagh leaves after the russula quest, once he is out of sight.")
    end
    if safeInit("quickLootScriptedCorpses", function() return quickLootScriptedCorpses.init() end) then
        logInfo("[mwpluginpatches] More QuickLoot stays off an empty dead creature whose script has an OnActivate block, so a normal activation reaches its script.")
    end
    if safeInit("stuckCreatureGuard", function() return stuckCreatureGuard.init() end) then
        logInfo("[mwpluginpatches] Stuck creatures: one in the ceiling or off the floor is moved to the nearest path grid point, then disabled if it happens again.")
    end
    if safeInit("jiubCliffRacers", function() return jiubCliffRacers.init() end) then
        logInfo("[mwpluginpatches] Friends & Frens: every kind of cliff racer counts toward Jiub's twenty.")
    end
    if safeInit("alchemyChanceRefresh", function() return alchemyChanceRefresh.init() end) then
        logInfo("[mwpluginpatches] Visible Alchemy: the success chance updates while the Alchemy menu is open.")
    end
    if safeInit("abotFishingRod", function() return abotFishingRod.init() end) then
        logInfo("[mwpluginpatches] Abot's Water Life: a fishing pole that comes into your inventory becomes Abot's fishing rod (one rod only).")
    end
    if safeInit("koCompanionBars", function() return koCompanionBars.init() end) then
        logInfo("[mwpluginpatches] Seph's Enemy Bars / HUD Companion Health Bar: a knocked-out companion's bar shows 1 health, not mwcompanions' 10000.")
    end
    if safeInit("etheralGhostsSolid", function() return etheralGhostsSolid.init() end) then
        logInfo("[mwpluginpatches] Etheral Ghosts: a ghost turns solid once its health is low or it dies, so its corpse stays inside the walls.")
    end
    if config.uiExpansionStatDamageEnabled and config.isUIExpansionActive() then
        safeInit("uiExpansionStatDamage", function() return uiExpansionStatDamage.init() end)
        logInfo("[mwpluginpatches] UI Expansion: stat tooltips list damage left after its spell ended.")
    end
    safeInit("fakeGoldCoin", function() return fakeGoldCoin.init() end)
    safeInit("readBooksTake", function() return readBooksTake.init() end)
    safeInit("transferUnequipGuard", function() return transferUnequipGuard.init() end)
    logInfo("[mwpluginpatches] Unified plugin compatibility patches initialized.")
end

event.register(tes3.event.initialized, onInitialized)

local function registerModConfig()
    require("mwpluginpatches.mcm")
end
event.register(tes3.event.modConfigReady, registerModConfig)
