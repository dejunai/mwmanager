-- Drinking a potion (paper doll, inventory, or a quick key) should play a gulp,
-- not the same glass clink used when you pick the bottle up. Character Sound
-- Overhaul and Impact Sounds 2.x already ship gulp samples, but their
-- playItemSound hooks treat consume as a pickup or put-down and block the
-- game's Drink sound. Here those mods' files are not edited. This intercept
-- claims consume-and-alchemy first, plays a random installed gulp when the
-- file is present, and falls back to Drink when it is not. Works with CSO,
-- Impact Sounds, both, or neither. By MW Conflict Tools Team.

local config = require("mwpluginpatches.config")

local this = {}
local active = false
local drinkBlocksLeft = 0
local playingOwnDrink = false

this.ITEM_SOUND_PRIORITY = 1000
this.DRINK_SOUND = "Drink"

this.GULP_PATHS = {
    "Sound\\4NM\\PotionDrink\\itm_potionuse_01.wav",
    "Sound\\4NM\\PotionDrink\\itm_potionuse_02.wav",
    "Sound\\CSO\\items\\potions\\us\\1.wav",
    "Sound\\CSO\\items\\potions\\us\\2.wav",
}

function this.activeNow()
    return config.enabled == true and config.potionDrinkSoundEnabled == true
end

function this.fileExists(path)
    if type(path) ~= "string" or path == "" then
        return false
    end
    if tes3 and tes3.getFileExists and tes3.getFileExists(path) then
        return true
    end
    if lfs and lfs.fileexists then
        if lfs.fileexists(path) then
            return true
        end
        local slash = path:gsub("\\", "/")
        if lfs.fileexists("Data Files/" .. slash) then
            return true
        end
        if lfs.fileexists("Data Files\\" .. path) then
            return true
        end
    end
    return false
end

function this.collectGulpPaths()
    local found = {}
    for _, path in ipairs(this.GULP_PATHS) do
        if this.fileExists(path) then
            found[#found + 1] = path
        end
    end
    return found
end

function this.hasGulpSamples()
    return #this.collectGulpPaths() > 0
end

local function isAlchemy(item)
    if item == nil then
        return false
    end
    local alchemy = tes3 and tes3.objectType and tes3.objectType.alchemy
    return alchemy ~= nil and item.objectType == alchemy
end

local function isConsume(state)
    local consume = tes3 and tes3.itemSoundState and tes3.itemSoundState.consume
    if consume ~= nil then
        return state == consume
    end
    return state == 3
end

local function soundId(e)
    if e == nil then
        return ""
    end
    local sound = e.sound
    if type(sound) == "string" then
        return sound:lower()
    end
    if sound ~= nil then   -- a tes3sound is userdata, not a table
        local ok, id = pcall(function() return sound.id end)
        if ok and type(id) == "string" then
            return id:lower()
        end
    end
    if type(e.soundId) == "string" then
        return e.soundId:lower()
    end
    return ""
end

local function armDrinkBlock()
    drinkBlocksLeft = 2
    if timer and timer.delayOneFrame then
        timer.delayOneFrame(function()
            drinkBlocksLeft = 0
        end)
    end
end

-- GULP_PATHS are from Data Files (the file check); tes3.playSound's soundPath starts in
-- Data Files\Sound, so the leading Sound\ goes (kept, the engine looked in Sound\Sound\).
function this.playPath(path)
    return (path:gsub("^[Ss][Oo][Uu][Nn][Dd][\\/]", ""))
end

function this.pickGulpPath()
    local found = this.collectGulpPaths()
    if #found == 0 then
        return nil
    end
    return found[math.random(1, #found)]
end

function this.playGulpOrDrink(reference)
    local path = this.pickGulpPath()
    if path and tes3 and tes3.playSound then
        tes3.playSound({ reference = reference, soundPath = this.playPath(path) })
        return "gulp", path
    end
    if tes3 and tes3.playSound then
        playingOwnDrink = true
        tes3.playSound({ reference = reference, sound = this.DRINK_SOUND })
        playingOwnDrink = false
    end
    return "drink", this.DRINK_SOUND
end

function this.onPlayItemSound(e)
    if not this.activeNow() or e == nil then
        return
    end
    if not isConsume(e.state) then
        return
    end
    if not isAlchemy(e.item) then
        return
    end
    e.block = true
    e.claim = true
    armDrinkBlock()
    local ref = e.reference
    if ref == nil and tes3 then
        ref = tes3.player
    end
    this.playGulpOrDrink(ref)
end

function this.onAddSound(e)
    if not this.activeNow() or e == nil then
        return
    end
    if playingOwnDrink then
        return
    end
    if drinkBlocksLeft < 1 then
        return
    end
    if soundId(e) ~= "drink" then
        return
    end
    e.block = true
    e.claim = true
    drinkBlocksLeft = drinkBlocksLeft - 1
end

function this.init()
    if active then
        return true
    end
    if not this.activeNow() then
        return false
    end
    if type(event) ~= "table" or type(event.register) ~= "function" then
        return false
    end
    local ev = (tes3 and tes3.event) or {}
    local opts = { priority = this.ITEM_SOUND_PRIORITY }
    event.register(ev.playItemSound or "playItemSound", this.onPlayItemSound, opts)
    event.register(ev.addSound or "addSound", this.onAddSound, opts)
    active = true
    return true
end

return this
