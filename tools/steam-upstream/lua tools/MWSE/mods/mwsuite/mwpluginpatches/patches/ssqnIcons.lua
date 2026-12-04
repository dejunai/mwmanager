-- SSQN already has a fallback icon; remove missing entries before it tries to create an image.
-- Icon guesses (off by default): a quest SSQN has no icon for gets one of SSQN's generic icons when a plain word in
-- its quest name says what it is about ("Vampire", "Bounty", "Ring"...). No match keeps SSQN's default icon.
local config = require("mwpluginpatches.config")
local logInfo = require("suitelog").info
local this = {}

local GUESSES_FILE = "mwpluginpatches_ssqnGuesses"

-- First match wins; whole words only (a trailing "s" is allowed).
local WORDS = {
    { "Icons\\SSQN\\vamp.dds", "vampire", "vampiric", "vampirism" },
    { "Icons\\SSQN\\necro.dds", "necromancer", "necromancy", "lich" },
    { "Icons\\SSQN\\daedric.dds", "daedra", "daedric", "daedroth" },
    { "Icons\\SSQN\\IC11_ghost.dds", "ghost", "haunting", "haunted" },
    { "Icons\\SSQN\\FG_Bounty.dds", "bounty" },
    { "Icons\\SSQN\\M_Dwemer.dds", "dwemer", "dwarven" },
    { "Icons\\SSQN\\M_Ring.dds", "ring" },
    { "Icons\\SSQN\\M_Amulet.dds", "amulet" },
    { "Icons\\SSQN\\M_Potion.dds", "potion", "elixir" },
    { "Icons\\SSQN\\M_Key.dds", "key" },
    { "Icons\\SSQN\\M_map.dds", "map" },
    { "Icons\\SSQN\\M_book.dds", "book", "tome" },
    { "Icons\\SSQN\\M_Scroll.dds", "letter", "scroll", "note", "message" },
    { "Icons\\SSQN\\M_money.dds", "debt", "gold", "payment", "money" },
}

function this.guess(questName)
    local name = " " .. tostring(questName or ""):lower() .. " "
    for _, row in ipairs(WORDS) do
        for i = 2, #row do
            if name:find("%f[%a]" .. row[i] .. "s?%f[%A]") then return row[1] end
        end
    end
end

-- SSQN looks up the full quest ID, then the ID up to its last "_".
local function listed(icons, id)
    if icons[id] ~= nil then return true end
    local prefix = id:match("^(.*)_[^_]*$")
    return prefix ~= nil and icons[prefix] ~= nil
end

local function iconList()
    local ok, icons = pcall(require, "SSQN.iconlist")
    if ok and type(icons) == "table" then return icons end
end

local function questName(dialogue)
    for _, info in pairs(dialogue.info) do
        if info.isQuestName then return info.text end
    end
end

-- Goes through every quest SSQN has no icon for and saves the guesses. Returns guessed, unlisted.
function this.generate()
    local icons = iconList()
    if not icons then return 0, 0 end
    local guesses, guessed, unlisted = {}, 0, 0
    for _, dialogue in pairs(tes3.dataHandler.nonDynamicData.dialogues) do
        if dialogue.type == tes3.dialogueType.journal and not listed(icons, dialogue.id) then
            unlisted = unlisted + 1
            local icon = this.guess(questName(dialogue))
            if icon and tes3.getFileExists(icon) then
                guesses[dialogue.id] = "\\" .. icon
                guessed = guessed + 1
            end
        end
    end
    mwse.saveConfig(GUESSES_FILE, guesses)
    this.register(icons, guesses)
    logInfo("[mwpluginpatches] SSQN: guessed icons for %d of %d quests without one.", guessed, unlisted)
    return guessed, unlisted
end

function this.register(icons, guesses)
    for id, icon in pairs(guesses or {}) do
        if not listed(icons, id) then icons[id] = icon end
    end
end

local function removeMissing(icons, exists)
    local checked, removed = {}, 0
    for quest, icon in pairs(icons) do
        if type(icon) == "string" then
            local path = icon:gsub("^[\\/]+", "")
            if checked[path] == nil then checked[path] = exists(path) == true end
            if not checked[path] then
                icons[quest] = nil
                removed = removed + 1
            end
        end
    end
    if removed > 0 then logInfo("[mwpluginpatches] SSQN: %d missing quest icons use the fallback.", removed) end
end

function this.init()
    if not (config.ssqnIconsEnabled or config.ssqnGuessEnabled) or not config.isSsqnActive() then return end
    local exists = tes3.getFileExists
    if type(exists) ~= "function" or not exists("Icons\\SSQN\\DEFAULT.dds") then return end
    local icons = iconList()
    if not icons then return end
    if config.ssqnIconsEnabled then removeMissing(icons, exists) end
    if config.ssqnGuessEnabled then this.register(icons, mwse.loadConfig(GUESSES_FILE, {})) end
end

return this
