-- SSQN already has a fallback icon; remove missing entries before it tries to create an image.
local config = require("mwpluginpatches.config")
local logInfo = require("suitelog").info
local this = {}

function this.init()
    if not config.ssqnIconsEnabled or not config.isSsqnActive() then return end
    local exists = tes3.getFileExists
    if type(exists) ~= "function" or not exists("Icons\\SSQN\\DEFAULT.dds") then return end
    local ok, icons = pcall(require, "SSQN.iconlist")
    if not ok or type(icons) ~= "table" then return end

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

return this
