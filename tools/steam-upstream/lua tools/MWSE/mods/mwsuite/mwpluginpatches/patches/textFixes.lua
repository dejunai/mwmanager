
local logInfo = require("suitelog").info
-- Dialogue and journal typo fixes, applied through infoGetText: no plugin is edited.
-- The fixes are plain text, one per line:   plugin | topic | wrong text | right text
--   typos.txt beside this mod: the suite's own list (replaced when the suite is updated);
--   MWSE\config\mwpluginpatches_typos.txt: yours, made with these notes the first time, never shipped or
--   overwritten. The topic is the dialogue topic, greeting or service-refusal group, or the quest id of a
--   journal entry; * matches any. A fix only touches a line that still comes from that plugin and still holds
--   the wrong text exactly, so a mod update that fixes or rewrites the line leaves it alone.
-- Switched off with "Fix dialogue and journal typos" (Plugin Patches, Quests page). By dej (dejunai).

local config = require("mwpluginpatches.config")

local textFixes = {}

textFixes.SHIPPED = "Data Files\\MWSE\\mods\\mwsuite\\mwpluginpatches\\typos.txt"
textFixes.USER = "Data Files\\MWSE\\config\\mwpluginpatches_typos.txt"
textFixes.USER_NOTES = [[
# Your own dialogue and journal typo fixes, read by the suite's Plugin Patches (mwpluginpatches) at startup.
# One fix per line:   plugin | topic | wrong text | right text
#   plugin      the plugin the line comes from, e.g. Service_Requirements.esp
#   topic       its dialogue topic, greeting or service-refusal group (e.g. Service Refusal), or the quest id
#               of a journal entry; * for any
#   wrong text  the exact passage as the game shows it (case matters); keep it long enough to be unique
#   right text  what it should say
# Lines starting with # are notes. Restart the game after editing. The suite never overwrites this file.
# Example:
# Service_Requirements.esp | Service Refusal | obligated to server you | obligated to serve you
]]

local byPlugin = {}         -- plugin (lower case) -> { { topic (lower case or "*"), wrong, right } }
local count = 0

local function trim(s) return (s:gsub("^%s+", ""):gsub("%s+$", "")) end

--- adds every fix in `text` (the file format above); returns how many, and the line numbers it couldn't read
function textFixes.parse(text)
    local added, bad, n = 0, {}, 0
    for line in (text .. "\n"):gmatch("([^\n]*)\n") do
        n = n + 1
        local t = trim(line)
        if t ~= "" and t:sub(1, 1) ~= "#" then
            local plugin, topic, wrong, right = t:match("^([^|]+)|([^|]+)|([^|]+)|(.*)$")
            if plugin and trim(wrong) ~= "" then
                local key = trim(plugin):lower()
                byPlugin[key] = byPlugin[key] or {}
                table.insert(byPlugin[key], { trim(topic):lower(), trim(wrong), trim(right) })
                added = added + 1
            else
                bad[#bad + 1] = n
            end
        end
    end
    count = count + added
    return added, bad
end

local function readFile(path)
    local f = io.open(path, "rb")
    if not f then return nil end
    local text = f:read("*a")
    f:close()
    return text
end

--- (re)reads both lists; the user's file is created with its notes when it isn't there. Returns the count.
function textFixes.load()
    byPlugin, count = {}, 0
    for _, path in ipairs({ textFixes.SHIPPED, textFixes.USER }) do
        local text = readFile(path)
        if text == nil and path == textFixes.USER then
            local f = io.open(path, "wb")
            if f then f:write(textFixes.USER_NOTES); f:close() end
        elseif text then
            local _, bad = textFixes.parse(text)
            if #bad > 0 then
                mwse.log("[mwpluginpatches] typo fixes: %s: line(s) %s are not 'plugin | topic | wrong text | right "
                    .. "text'; left out", path, table.concat(bad, ", "))
            end
        end
    end
    return count
end

function textFixes.onInfoGetText(e)
    local info = e.info
    local mod = info and info.sourceMod
    local list = mod and byPlugin[mod:lower()]
    if not list then return end
    local topic, text, changed
    for _, fix in ipairs(list) do
        if fix[1] ~= "*" and topic == nil then
            local d = info:findDialogue()
            topic = d and d.id and d.id:lower() or ""
        end
        if fix[1] == "*" or fix[1] == topic then
            text = text or e.text or e:loadOriginalText()
            local s, f = text:find(fix[2], 1, true)
            if s then
                text = text:sub(1, s - 1) .. fix[3] .. text:sub(f + 1)
                changed = true
            end
        end
    end
    if changed then e.text = text end
end

function textFixes.init()
    if config.textFixesEnabled == false then return false end
    local n = textFixes.load()
    event.register("infoGetText", textFixes.onInfoGetText)
    logInfo("[mwpluginpatches] typo fixes: %d loaded (typos.txt, and yours in MWSE\\config\\mwpluginpatches_typos.txt)", n)
    return true
end

return textFixes
