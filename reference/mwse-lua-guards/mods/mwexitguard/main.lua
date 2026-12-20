--[[
    mwexitguard - Clean Fast Exit & Anti-Hang Suite Tool
    Part of the mwsuite.

    Eliminates Morrowind's notorious on-exit freeze and d3d8.dll / MGE XE renderer unloading crash.
    Intercepts MenuOptions exit, MenuMessage exit confirmation, and Alt+F4 to end the process immediately
    (exit.lua: TerminateProcess, so no DLL's shutdown code runs; ExitProcess still ran MGE XE's and crashed).

    newgame.lua (own switch, blockNewGameInSession, independent of enabled): once a game has been loaded in this
    session, New Game is blocked until Morrowind is restarted, because MGE XE does not reset in-session.
]]--

local logInfo = require("suitelog").info

local config = require("mwexitguard.config")
local exit = require("mwexitguard.exit")

-- each exit save gets its own time-stamped file, so earlier ones are kept (user, 2026-12-04)
local function exitSaveFile() return os.date("exitsave_%Y%m%d-%H%M%S") end
local function exitSaveName() return os.date("Exit Save (%m/%d/%y %H:%M:%S)") end

-- Keep the newest config.exitSaveKeep exit saves; only exitsave_YYYYMMDD-HHMMSS.ess (the name exitSaveFile gives),
-- never other saves, even one named exitsave_<something else> by hand.
-- The YYYYMMDD-HHMMSS stamp sorts by name in time order.
local function pruneExitSaves()
    local keep = math.max(1, math.floor(tonumber(config.exitSaveKeep) or 35))
    local names = {}
    local ok, err = pcall(function()
        for name in lfs.dir("Saves") do
            if name:lower():match("^exitsave_%d%d%d%d%d%d%d%d%-%d%d%d%d%d%d%.ess$") then names[#names + 1] = name end
        end
    end)
    if not ok then logInfo("[mwexitguard] Could not list Saves to prune exit saves: %s", tostring(err)) return end
    table.sort(names)
    for i = 1, #names - keep do
        local removed, rmErr = os.remove("Saves\\" .. names[i])
        logInfo(removed and "[mwexitguard] Old exit save deleted: %s" or "[mwexitguard] Could not delete %s: %s",
            names[i], rmErr)
    end
end

-- A game the player could save: loaded, not the main menu, player alive.
local function canExitSave()
    local mp = tes3.mobilePlayer
    return tes3.player ~= nil and mp ~= nil and not tes3.onMainMenu() and not mp.isDead
end

-- The game refuses saves until character creation ends (CharGenState -1, leaving the census office).
local function inCharGen()
    local g = tes3.findGlobal and tes3.findGlobal("CharGenState")
    return g ~= nil and g.value ~= -1
end

local function fastExit()
    if config.exitSave and canExitSave() and inCharGen() then
        mwse.log("[mwexitguard] Exit save skipped: character creation is not finished.")
    elseif config.exitSave and canExitSave() then
        -- tes3.saveGame writes the file before it returns; false: a save handler (Save Guard while the world
        -- settles, WBSR during a song, ...) held or blocked it, so nothing was written
        local file = exitSaveFile()
        local ok, saved = pcall(tes3.saveGame, { file = file, name = exitSaveName() })
        if not (ok and saved) then
            mwse.log("[mwexitguard] Exit save did not go through (%s); asking before exiting.",
                ok and "held or blocked by a save handler" or tostring(saved))
            tes3.messageBox({
                message = "The exit save did not go through (another mod or Save Guard is holding saves right now).",
                buttons = { "Exit without saving", "Cancel" },
                callback = function(e)
                    if e.button == 0 then exit.now("Exit Guard, exit save skipped") end
                end,
            })
            return
        end
        mwse.log("[mwexitguard] Exit save written: %s.ess", file)
        pruneExitSaves()
    end
    exit.now("Exit Guard")
end

local ownPrompt = false                  -- the next message box is Exit Guard's own: its callback handles Yes

local function promptExit()
    if not config.enabled then
        return
    end

    if config.skipConfirmation then
        fastExit()
        return
    end

    local prompt = tes3.findGMST(tes3.gmst.sExitGame)
    local yes = tes3.findGMST(tes3.gmst.sYes)
    local no = tes3.findGMST(tes3.gmst.sNo)

    ownPrompt = true
    tes3.messageBox({
        message = prompt and prompt.value or "Are you sure you want to exit?",
        buttons = { yes and yes.value or "Yes", no and no.value or "No" },
        callback = function(e)
            if e.button == 0 then
                fastExit()
            end
        end
    })
end

local function onMenuOptionsActivated(e)
    if not e.newlyCreated or not config.enabled then
        return
    end

    local exitBtn = e.element:findChild(tes3ui.registerID("MenuOptions_Exit_container"))
    if exitBtn then
        exitBtn:register("mouseClick", function()
            tes3.worldController.menuClickSound:play()
            promptExit()
        end)
    end
end

local function onMenuMessage(e)
    if not config.enabled then
        return
    end
    if ownPrompt then                     -- our own confirmation: its callback runs fastExit once
        ownPrompt = false
        return
    end

    local exitPrompt = tes3.findGMST(tes3.gmst.sExitGame)
    local targetText = exitPrompt and type(exitPrompt.value) == "string" and exitPrompt.value:lower() or "exit"

    local msgElem = e.element:findChild(tes3ui.registerID("MenuMessage_message"))
    local text = msgElem and msgElem.text or ""
    if text == "" then
        for _, child in ipairs(e.element.children) do
            if child.text and child.text ~= "" then
                text = child.text
                break
            end
        end
    end

    -- an empty sExitGame would match every message box: then only the vanilla wording counts
    if (targetText ~= "" and text:lower():find(targetText, 1, true)) or text:lower():find("sure you want to exit", 1, true) then
        local btn0 = e.element:findChild(tes3ui.registerID("MenuMessage_button_0"))
        if btn0 then
            local menu = e.element
            btn0:register("mouseClick", function()
                -- the click replaces the box's own handler, so close it first: a failed exit save asks in a box
                -- of its own, not on top of this one
                pcall(function() menu:destroy() end)
                fastExit()
            end)
        end
    end
end

local function onKeyDown(e)
    if config.enabled and config.enableAltF4 and e.keyCode == tes3.scanCode.F4 and e.isAltDown then
        promptExit()
        return false
    end
end

local function onInitialized()
    event.register("uiActivated", onMenuOptionsActivated, { filter = "MenuOptions" })
    event.register("uiActivated", onMenuMessage, { filter = "MenuMessage" })
    event.register("keyDown", onKeyDown, { filter = tes3.scanCode.F4 })   -- only F4 presses reach it

    local ok, err = pcall(function() require("mwexitguard.newgame").init() end)
    if not ok then mwse.log("[mwexitguard] New Game block did not start: %s", tostring(err)) end

    logInfo("[mwexitguard] Initialized clean fast exit protection suite tool.")
end

event.register("initialized", onInitialized)

event.register("modConfigReady", function()
    require("mwexitguard.mcm")
end)
