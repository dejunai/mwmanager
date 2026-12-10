local config = require("mwexitguard.config")

local template = mwse.mcm.createTemplate({ name = "MW Suite: Exit Guard" })
template.onClose = function() config.save() end

local page = template:createSideBarPage({
    label = "Settings",
})

page.sidebar:createInfo({
    label = "Save before quitting",
    text = [[Exit Guard skips the slow shutdown that can freeze a heavily modded game.

- Exit Guard closes the game without saving, unless Save Before Exiting is on.
- Restart Morrowind after changing the Exit Guard or New Game switch.
- The New Game switch works independently. You can still load saves in the same session.

The New Game block builds on Petethegoat's Continue.]],
})

page.sidebar:createHyperlink({
    text = "Continue by Petethegoat (Nexus Mods)",
    url = "https://www.nexusmods.com/morrowind/mods/45952",
})

page:createYesNoButton({
    label = "Enable Exit Guard",
    description = "Closes the game instantly when you confirm Exit, skipping the freeze and crash. Restart the game after turning it on.",
    variable = mwse.mcm.createTableVariable({
        id = "enabled",
        table = config,
    }),
})

page:createYesNoButton({
    label = "Block New Game Once a Game Is Loaded",
    description = "After a save has been loaded, or a New Game started, in this Morrowind session, New Game is blocked (the button is dimmed, and the game also refuses it from the console or another mod) until you restart Morrowind. MGE XE does not reset in-session, so a second New Game cannot be trusted to work. Loading a save is never blocked, and the first New Game after launch works. Works even when Exit Guard is off. Restart the game after changing it.",
    variable = mwse.mcm.createTableVariable({
        id = "blockNewGameInSession",
        table = config,
    }),
})

page:createYesNoButton({
    label = "Save Before Exiting",
    description = "Saves the game as \"Exit Save (date time)\" (exitsave_<date-time>.ess, a new file each time; the slider below sets how many are kept) before every Exit Guard exit: the Exit button and Alt+F4. Nothing is saved from the main menu, when the player is dead, or before character creation ends (the game allows no saves until you leave the census office). If the save can't be made right then (Save Guard holds saves while the world settles, and some mods block saving), you are asked whether to exit without saving.",
    variable = mwse.mcm.createTableVariable({
        id = "exitSave",
        table = config,
    }),
})

page:createSlider({
    label = "Exit saves to keep: %s",
    description = "After each exit save is written, the oldest exit saves (exitsave_*.ess) past this many are deleted. Your other saves are never touched, but a save you name yourself like an exit save (exitsave_ followed by a date and time) counts as one and is deleted along with them.",
    min = 1, max = 100, step = 1, jump = 10,
    variable = mwse.mcm.createTableVariable({
        id = "exitSaveKeep",
        table = config,
    }),
})

page:createYesNoButton({
    label = "Skip Confirmation Dialog",
    description = "On: clicking Exit closes Morrowind immediately. Save first. Off: Exit still asks you to confirm.",
    variable = mwse.mcm.createTableVariable({
        id = "skipConfirmation",
        table = config,
    }),
})

page:createYesNoButton({
    label = "Enable Clean Alt+F4",
    description = "Pressing Alt+F4 also closes the game instantly, instead of freezing.",
    variable = mwse.mcm.createTableVariable({
        id = "enableAltF4",
        table = config,
    }),
})

page:createYesNoButton({
    label = "Skip Renderer Shutdown on Exit",
    description = "On (recommended): Exit Guard ends the game without running any DLL's shutdown code, so MGE XE's shutdown can't crash it on the way out. Off: the older way, which still runs that shutdown and can leave a crash report behind.",
    variable = mwse.mcm.createTableVariable({
        id = "skipDllTeardown",
        table = config,
    }),
})

page:createYesNoButton({
    label = "Log exits",
    description = "Writes an exit notice to MWSE.log. Exit saves are always noted there.",
    variable = mwse.mcm.createTableVariable({
        id = "logToMWSE",
        table = config,
    }),
})

template:register()
