local CONFIG_NAME = "mwexitguard"

local defaultConfig = {
    enabled = false,
    skipConfirmation = false,
    exitSave = false,               -- save to a time-stamped "exitsave_<date-time>" before every Exit Guard exit (main.lua fastExit)
    exitSaveKeep = 35,              -- after each exit save, delete the oldest exitsave_*.ess past this many (1-100)
    enableAltF4 = true,
    blockNewGameInSession = true,   -- no second New Game in one session (newgame.lua); separate from `enabled`
    logToMWSE = true,
    skipDllTeardown = true,         -- exit.lua: TerminateProcess (no DLL teardown); false = ExitProcess
}

local config = mwse.loadConfig(CONFIG_NAME, defaultConfig)

function config.save()
    local plain = {}
    for k, v in pairs(config) do
        if type(v) ~= "function" then
            plain[k] = v
        end
    end
    mwse.saveConfig(CONFIG_NAME, plain)
end

return config
