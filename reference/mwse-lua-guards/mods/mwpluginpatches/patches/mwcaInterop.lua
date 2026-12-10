--[[
    MWCA interop stub for Animated Containers addons.

    Official MW Containers Animated ships an empty MWCA.interop table, but parks it
    off the MWSE load path. After the old MWCA Lua was removed, include("MWCA.interop")
    returned nil, so the OAAB and Garden of Dreams container addons did nothing, and
    Animated Containers Rewritten had no old-style rows to import.

    When this patch is on and one of those mods is present, an empty table is put in
    package.loaded["MWCA.interop"] (and package.preload) as soon as mwpluginpatches
    loads. That has to be now, not on initialized: the OAAB and Garden of Dreams
    addons call include("MWCA.interop") at file scope. Herbert reads the same table
    later, on initialized.

    A real Data Files\MWSE\mods\MWCA\interop.lua is left alone. By MW Conflict Tools Team.

    Animated Containers Rewritten 0.6.2 reads config.log_settings.log_add_interop_data
    for every imported row, but its config never defines log_settings: with any row
    its initialize stops there and no container gets animation info. While the stub
    is active, an empty log_settings is added (before its initialized handler) when
    the config lacks one.
]]

local logInfo = require("suitelog").info

local this = {}
local stub

local function fileExists(rel)
    return lfs and lfs.fileexists and lfs.fileexists(rel) or false
end

function this.realInteropPresent()
    return fileExists("Data Files/MWSE/mods/MWCA/interop.lua")
end

--- Gives Animated Containers' config the log_settings table its interop import reads.
function this.guardAnimatedContainersConfig()
    if not fileExists("Data Files/MWSE/mods/herbert100/animated containers/config.lua") then return end
    local ok, acConfig = pcall(require, "herbert100.animated containers.config")
    if ok and type(acConfig) == "table" and acConfig.log_settings == nil then
        acConfig.log_settings = {}
        logInfo("[mwpluginpatches] Animated Containers: added the missing log_settings its MWCA import reads.")
    end
end

function this.init()
    if stub then
        return stub
    end
    if this.realInteropPresent() then
        logInfo("[mwpluginpatches] MWCA interop file already present; not injecting a stub.")
        return nil
    end
    stub = {}
    package.preload["mwca.interop"] = function()
        return stub
    end
    package.loaded["mwca.interop"] = stub   -- MWSE's include looks both up by lower-case name
    pcall(event.register, "initialized", this.guardAnimatedContainersConfig, { priority = 1000 })
    logInfo("[mwpluginpatches] MWCA interop stub active (Animated Containers addons can register meshes).")
    return stub
end

return this
