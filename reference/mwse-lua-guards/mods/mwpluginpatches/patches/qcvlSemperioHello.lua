local logInfo = require("suitelog").info
-- Quests for Clans and Vampire Legends: Semperio Elayne (Semperio_Elayne_U), in Seyda Neen's Census and Excise Office,
-- must speak his Hello line ("It wasn't my fault...") for the fallen tree to go. That Hello sets QCVL_PlayerSexVar and
-- ForceGreets; his first greeting then disables the log, rock and grass blocking an entrance. The engine says a Hello
-- only when its own greeting timer comes round, so a player who walks past him never hears it and the tree stays.
--
-- Here, while the player is in the office and QCVL_PlayerSexVar is still 0, a 0.25 s timer checks his distance. Once
-- the player is inside his greeting range (his Hello AI value x iGreetDistanceMultiplier, as the engine measures it)
-- and no menu is open, he is made to say his Hello at once (tes3.playVoiceover, the engine's own Hello path). If the
-- global is still 0 two seconds later, the Hello's result is done here: the global is set (1 male, 2 female, as the
-- mod does) and his dialogue opens (tes3.showDialogueMenu, the same as ForceGreeting). Once the
-- global is not 0 the timer stops; only the cellChanged / loaded checks stay. If the player already talked to him
-- without the Hello, the mod's own conditions no longer match and the tree is not removed. The mod's files are not edited. By MW Conflict Tools Team.

local config = require("mwpluginpatches.config")

local this = {}
local NPC = "semperio_elayne_u"
local CELL = "seyda neen, census and excise office"
local GLOBAL = "QCVL_PlayerSexVar"
local TICK, FALLBACK = 0.25, 2

local poll, firedAt, active = nil, nil, false

local function log(fmt, ...) logInfo("[mwpluginpatches] " .. fmt, ...) end

local function globalValue()
    local g = tes3.findGlobal(GLOBAL)
    return g and g.value
end

local function stop()
    if poll then poll:cancel() poll = nil end
end

local function inRange(ref, mob)
    local gmst = tes3.findGMST(tes3.gmst.iGreetDistanceMultiplier)
    local reach = (mob.hello or 0) * (gmst and gmst.value or 6)
    return reach > 0 and ref.position:distance(tes3.player.position) <= reach
end

function this.tick()
    local v = globalValue()
    if v == nil or v ~= 0 then return stop() end
    if tes3.menuMode() then return end
    local ref = tes3.getReference(NPC)
    local mob = ref and ref.mobile
    if not mob or ref.disabled or ref.deleted or mob.isDead then return end
    if not firedAt then
        if inRange(ref, mob) then
            firedAt = os.clock()
            tes3.playVoiceover({ actor = mob, voiceover = tes3.voiceover.hello })
            log("QCVL: Semperio Elayne was made to say his Hello.")
        end
    elseif os.clock() - firedAt >= FALLBACK then
        tes3.findGlobal(GLOBAL).value = tes3.player.object.female and 2 or 1
        tes3.showDialogueMenu({ reference = ref })
        log("QCVL: Semperio Elayne's Hello did not run its result; set %s and opened his dialogue.", GLOBAL)
        stop()
    end
end

function this.check()
    stop()
    firedAt = nil
    local v = globalValue()
    if v == nil or v ~= 0 then return stop() end
    local cell = tes3.getPlayerCell()
    if cell and cell.id:lower() == CELL then
        poll = timer.start({ type = timer.simulate, duration = TICK, iterations = -1, callback = this.tick })
    end
end

function this.init()
    if active or not (config.enabled and config.qcvlSemperioHelloEnabled) then return false end
    active = true
    event.register(tes3.event.cellChanged, this.check)
    event.register(tes3.event.loaded, this.check)
    return true
end

return this
