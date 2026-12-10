local config = require("mwteleportguard.config")

local template = mwse.mcm.createTemplate({ name = "MW Suite: Teleport Guard" })
template.onClose = function()                     -- not saveOnClose: config holds functions
    config.save()
    local ok, doors = pcall(require, "mwteleportguard.missingDoors")
    if ok and type(doors) == "table" and doors.refresh then
        timer.delayOneFrame(doors.refresh, timer.simulate)   -- the doors switch applies when the game resumes
    end
end

local page = template:createSideBarPage({
    label = "Settings",
})

page.sidebar:createInfo({
    text = [[Teleport Guard delays moves triggered by dialogue until the conversation closes.

- Journal updates and item rewards still happen during the conversation.
- Leave the conversation to finish the move.
- Enable the companion option if your followers should travel with you.

Doors that lead nowhere: --fix lists doors whose destination interior another plugin removed. Those doors are
removed with their frame, or locked in place (blocked) where removing them could leave a hole. The Doors page
lists them.]],
})

local category = page:createCategory("Dialogue teleports")

category:createYesNoButton({
    label = "Enable Safe Dialogue Teleportation",
    description = "Turns the protection on: a move during a conversation waits until the conversation is over.",
    variable = mwse.mcm.createTableVariable({ id = "enabled", table = config }),
})

category:createYesNoButton({
    label = "Teleport Active Companions",
    description = "Brings your companions along to wherever you are sent.",
    variable = mwse.mcm.createTableVariable({ id = "teleportCompanions", table = config }),
})

category:createYesNoButton({
    label = "Offer only Goodbye when a move is waiting",
    description = "Ends the conversation (only Goodbye is left) as soon as a move is waiting, so you can leave cleanly.",
    variable = mwse.mcm.createTableVariable({ id = "forceGoodbye", table = config }),
})

category:createYesNoButton({
    label = "Fade the screen during a teleport",
    description = "Fades the screen to black and back when you are moved.",
    variable = mwse.mcm.createTableVariable({ id = "fadeTransition", table = config }),
})

category:createSlider({
    label = "Fade Transition Duration (Seconds)",
    description = "How long the fade to black lasts, in seconds (with the fade above on).",
    min = 0,
    max = 2,
    step = 0.1,
    jump = 0.5,
    variable = mwse.mcm.createTableVariable({ id = "fadeDuration", table = config }),
})

category:createYesNoButton({
    label = "Log interceptions",
    description = "Writes each caught move to MWSE\\logs\\mwsuite.log.",
    variable = mwse.mcm.createTableVariable({ id = "logToMWSE", table = config }),
})

local doors = page:createCategory("Doors that lead nowhere")

doors:createYesNoButton({
    label = "Remove or block doors that lead nowhere",
    description = "Doors whose destination interior another plugin removed (the list --fix writes): a freestanding "
        .. "door is removed with its frame or jamb; a door built into a wall, or one whose surroundings can't be "
        .. "checked, is locked in place and says it is blocked when used. Turn it off to put every such door back "
        .. "as its plugin made it (when the game resumes); using one then loads nothing or a void. The Doors page "
        .. "lists them.",
    variable = mwse.mcm.createTableVariable({ id = "missingDoors", table = config }),
})

local okList, listPages = pcall(require, "suitelistpages")
if okList then
    local function status(row)
        if config.missingDoors == false then return "switched off: left as the plugin made it" end
        local data = tes3.player and tes3.player.data
        if not data then return nil end
        local seen = data.mwsuiteMissingDoors
        return type(seen) == "table" and seen[row.source:lower() .. "|" .. row.form] or "not seen in this game yet"
    end
    listPages.createListPage(template, {
        label = "Doors",
        configName = "mwteleportguard_doors",
        noun = "doors",
        fresh = true,                -- each door's status changes while playing
        -- the plugin that placed the door is the header; the door is the bulleted line under it (its name and id
        -- as the "cell" key, which no cell matches, so the list shows it as given)
        cells = function(data)
            local out = {}
            for _, row in ipairs(type(data.doors) == "table" and data.doors or {}) do
                if type(row) == "table" and type(row.id) == "string" and type(row.source) == "string"
                    and status(row) ~= "removed" then          -- the remaining doors only
                    local key = listPages.objectName(row.id)
                    out[key] = out[key] or {}
                    table.insert(out[key], setmetatable({ from = row.source }, { __index = row }))
                end
            end
            return out
        end,
        describe = function(e)
            local what = e.destinationMod and string.format('%s removed "%s"', e.destinationMod, e.destination)
                or string.format('"%s" is missing (no plugin removes it)', e.destination)
            local s = status(e)
            return s and string.format("%s (%s)", what, s) or what
        end,
        summary = function(_data, total, nMods)
            return string.format("%d door(s), placed by %d plugin(s). Under each door: the plugin that removed its "
                .. "destination, and why the door was left in.", total, nMods)
        end,
        note = "These are the remaining doors that lead nowhere: left in place (locked, and they say they are "
            .. "blocked) because removing them would have fouled the architecture around them, leaving a hole in a "
            .. "wall or a doorway with no door. Freestanding ones were removed with their frame and aren't listed. "
            .. "A door not visited yet in this game shows as not seen.",
        missing = "No list yet: mwdialog_check --fix writes it.",
        empty = "No door leads to a missing interior.",
    })
end

template:register()
