-- Routine suite output goes to its own native MWSE log file.
local logger

local function info(fmt, ...)
    if logger == nil then
        local ok, result = pcall(function()
            return mwse.Logger.new({
                modName = "MW Conflict Tools",
                modDir = "mwsuite",
                outputFile = "mwsuite.log",
                includeTimestamp = true,
            })
        end)
        logger = ok and result or false
    end
    -- Native loggers fall back to the global log if opening their file fails.
    if logger and logger.outputFile then
        pcall(logger.info, logger, fmt, ...)
    end
end

return { info = info }
