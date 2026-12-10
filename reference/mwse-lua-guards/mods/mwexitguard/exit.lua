--[[
    mwexitguard / exit - ends the Morrowind process without running any DLL's shutdown code.

    Why not ExitProcess: ExitProcess stops every other thread, then calls each DLL's DLL_PROCESS_DETACH and runs its
    C runtime atexit list. MGE XE's d3d8.dll keeps a static std::thread (its fixed-function / per-pixel shader worker)
    that is still joinable at that point, so its destructor calls std::terminate -> abort, which ucrtbase raises as a
    fail-fast (0xc0000409, FAST_FAIL_FATAL_APP_EXIT). Every Exit Guard exit on 2026-11-28/29 crashed that way.

    TerminateProcess(GetCurrentProcess(), 0) runs no DLL detach and no atexit handlers. Before calling it this module
    flushes what ExitProcess would have flushed for us: the C runtime's buffered FILE streams (Lua io files, logs).
    MWSE.log needs nothing: mwse.log writes each line through at once. Saves and mwse.saveConfig() are synchronous
    and finished long before the Exit button can be clicked.

    If TerminateProcess is turned off (skipDllTeardown) or fails, it falls back to ExitProcess(0), the old behaviour.
]]--

local M = {}

local ffi = require("ffi")

-- one declaration per pcall: another mod (mwconsole's qqq) may already have declared ExitProcess
pcall(ffi.cdef, "void* __stdcall GetCurrentProcess(void);")
pcall(ffi.cdef, "int __stdcall TerminateProcess(void* hProcess, unsigned int uExitCode);")
pcall(ffi.cdef, "void __stdcall ExitProcess(unsigned int uExitCode);")
pcall(ffi.cdef, "int _flushall(void);")

-- both C runtimes in the process: the universal CRT (lua51, MGE XE, MWSE) and the old msvcrt some DLLs still use
M.CRT_LIBRARIES = { "ucrtbase", "msvcrt" }

local function getConfig()
    local ok, config = pcall(require, "mwexitguard.config")
    if ok and type(config) == "table" then
        return config
    end
    return {}
end

-- the exit notice goes to MWSE.log (user, 2026-12-08), so the session's last line there says it ended cleanly
local function log(config, fmt, ...)
    if config.logToMWSE ~= false then
        mwse.log(fmt, ...)
    end
end

-- Flushes every buffered C stdio stream; returns how many runtimes were flushed.
function M.flush()
    pcall(function() io.stdout:flush() end)
    pcall(function() io.stderr:flush() end)
    local flushed = 0
    for _, name in ipairs(M.CRT_LIBRARIES) do
        local ok = pcall(function()
            local lib = ffi.load(name)
            lib._flushall()
        end)
        if ok then
            flushed = flushed + 1
        end
    end
    return flushed
end

-- Ends the process now. `reason` is only for the log line. Does not return.
function M.now(reason)
    local config = getConfig()
    local skip = config.skipDllTeardown ~= false
    if skip then
        log(config, "[mwexitguard] Closing Morrowind (%s) via TerminateProcess(0), skipping DLL teardown.",
            tostring(reason or "exit"))
    else
        log(config, "[mwexitguard] Closing Morrowind (%s) via ExitProcess(0).", tostring(reason or "exit"))
    end
    M.flush()

    if skip then
        local ok, err = pcall(function()
            return ffi.C.TerminateProcess(ffi.C.GetCurrentProcess(), 0)
        end)
        -- TerminateProcess on our own process only comes back if it failed
        mwse.log("[mwexitguard] TerminateProcess did not end the game (%s); falling back to ExitProcess(0).",
            ok and "returned" or tostring(err))
        M.flush()
    end
    ffi.C.ExitProcess(0)
end

return M
