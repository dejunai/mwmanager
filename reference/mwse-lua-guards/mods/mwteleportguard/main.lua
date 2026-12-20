--[[
    mwteleportguard - Mod-Agnostic Safe Dialogue Teleportation Suite Tool
    
    In Morrowind, authors sometimes script `Player->PositionCell` directly inside dialogue result
    scripts. Teleporting the player while the dialogue menu (`MenuDialog`) is still active causes
    severe engine issues: camera lockups, dialogue UI freezes, actor pointer corruption, companion
    abandonment, and crashes to desktop.

    mwteleportguard is completely mod-agnostic. It detects any script attempting to teleport the player
    during an active dialogue conversation, executes any accompanying quest updates (journal, items,
    variables) immediately, defers the physical cell transition until the dialogue window cleanly closes,
    and teleports the player along with their companions accompanied by a smooth visual fade.
]]

local logInfo = require("suitelog").info

local config = require("mwteleportguard.config")

local pendingTeleport = nil

local function logMsg(fmt, ...)
    if config.logToMWSE then
        logInfo("[mwteleportguard] " .. fmt, ...)
    end
end

-- a ; starts a comment, except inside quotes ("Wait; then go")
local function stripComments(cmd)
    return (cmd:gsub("[^\r\n]+", function(line)
        local quoted = false
        for i = 1, #line do
            local c = line:sub(i, i)
            if c == '"' then quoted = not quoted end
            if c == ";" and not quoted then return line:sub(1, i - 1) end
        end
    end))
end

local POSITIONAL = { "placeatpc", "placeatme", "movetopc", "setpos", "position", "positioncell", "placeitem",
    "placeitemcell", "getpos", "getdistance", "setangle" }

--- Parses PositionCell from a legacy script command string.
--- Returns parsed table and the remaining script command string without the teleport.
local function extractTeleport(cmd)
    if not cmd or cmd == "" then
        return nil, cmd
    end
    -- a conditional teleport ("if ... PositionCell ... endif") must stay in the script: run here, it would
    -- happen every time. Comments (after ;) don't count.
    local uncommented = stripComments(cmd)
    local code = uncommented:gsub('"[^"\r\n]*"', '""'):lower()
    for _, word in ipairs({ "if", "elseif", "else", "while" }) do
        if code:find("%f[%w]" .. word .. "%f[%W]") then
            return nil, cmd
        end
    end

    local pattern = "[Pp][Ll][Aa][Yy][Ee][Rr]%s*->%s*[Pp][Oo][Ss][Ii][Tt][Ii][Oo][Nn][Cc][Ee][Ll][Ll]%s+([%-%d%.]+)[%s,]+([%-%d%.]+)[%s,]+([%-%d%.]+)[%s,]+([%-%d%.]+)[%s,]+([^\r\n;]+)"
    -- every PositionCell comes out below; the player ends up at the last one, so that is the one kept.
    -- The search runs on a copy whose quoted text is masked (same length), so a MessageBox "Player->PositionCell
    -- ..." is never taken for a command; the values and the cut are read from the real text at the same offsets.
    local masked = uncommented:gsub('"([^"\r\n]*)"', function(inner) return '"' .. string.rep("x", #inner) .. '"' end)
    local x, y, z, rot, rawCell
    local spans = {}
    for from, _, _, _, _, _, to in masked:gmatch("()" .. pattern .. "()") do
        -- "Player" must be the whole name: FakePlayer->PositionCell or MyPlayer->... moves someone else
        if from == 1 or not masked:sub(from - 1, from - 1):match("[%w_]") then
            spans[#spans + 1] = { from, to }
        end
    end
    for _, span in ipairs(spans) do
        local line = uncommented:sub(span[1]):match("^[^\r\n]*")
        local a, b, c, d, f = line:match("^" .. pattern)
        if a then x, y, z, rot, rawCell = a, b, c, d, f end
    end

    if not (x and y and z and rot and rawCell) then
        return nil, cmd
    end

    -- Clean cell name: strip quotes and leading/trailing whitespace
    local cleanCell = (rawCell:match("^%s*[\"]?([^\"\r\n;]+)[\"]?%s*$") or rawCell:gsub("[\"]", "")):match("^%s*(.-)%s*$")

    local tp = {
        x = tonumber(x) or 0,
        y = tonumber(y) or 0,
        z = tonumber(z) or 0,
        rot = tonumber(rot) or 0,
        cell = cleanCell,
    }

    -- Remove the PositionCell commands (only the real ones) so the rest can run immediately
    local pieces, at = {}, 1
    for _, span in ipairs(spans) do
        pieces[#pieces + 1] = uncommented:sub(at, span[1] - 1)
        at = span[2]
    end
    -- what follows the last teleport and places or moves something by where the player is (PlaceAtPC, MoveToPC,
    -- SetPos...) is meant for the new place: it runs after the move, not now at the old one
    local tail = uncommented:sub(at)
    local tailCode = tail:gsub('"[^"\r\n]*"', '""'):lower()
    for _, word in ipairs(POSITIONAL) do
        if tailCode:find("%f[%w_]" .. word .. "%f[^%w_]") then
            tp.after = tail:gsub("^%s+", ""):gsub("%s+$", "")
            tail = ""
            break
        end
    end
    pieces[#pieces + 1] = tail
    local remaining = table.concat(pieces):gsub("^%s+", ""):gsub("%s+$", "")

    return tp, remaining
end

local function executePendingTeleport()
    if not pendingTeleport then
        return
    end

    local tp = pendingTeleport
    pendingTeleport = nil

    logMsg("Dialogue window closed. Executing deferred teleport to '%s' (pos: %0.1f, %0.1f, %0.1f; rot: %0.1f)",
        tp.cell, tp.x, tp.y, tp.z, tp.rot)

    timer.frame.delayOneFrame(function()
        local duration = config.fadeTransition and math.max(0, config.fadeDuration or 0.5) or 0

        if duration > 0 then
            tes3.fadeOut({ duration = duration })
        end

        local function teleport()
            local rotZ = math.rad((tp.rot or 0) % 360)
            tes3.positionCell({
                reference = tes3.player,
                cell = tp.cell,
                position = tes3vector3.new(tp.x, tp.y, tp.z),
                orientation = tes3vector3.new(0, 0, rotZ),
                teleportCompanions = config.teleportCompanions,
            })

            if tp.after and tp.after:match("%S") then
                logMsg("Executing the commands after the teleport at the new place: %s", tp.after:gsub("[\r\n]+", " "))
                pcall(tes3.runLegacyScript, { command = tp.after, reference = tp.actor or tes3.player })
            end

            if duration > 0 then
                tes3.fadeIn({ duration = duration })
            end
        end

        if duration > 0 then
            timer.start({ type = timer.simulate, duration = duration, callback = teleport })
        else
            timer.delayOneFrame(teleport, timer.simulate)   -- no fade: the shortest wait there is (a timer of 0 never fires)
        end
    end)
end

--- @param e infoResponseEventData
local function onInfoResponse(e)
    if not config.enabled then
        return
    end

    local dialogMenu = tes3ui.findMenu("MenuDialog")
    if not dialogMenu then
        return
    end

    local tp, remainingCmds = extractTeleport(e.command)
    if not tp then
        return
    end
    -- a cell the game doesn't know: leave the command to the engine rather than fade out to nowhere
    local okCell, target = pcall(tes3.getCell, { id = tp.cell })
    if not (okCell and target) then
        logMsg("Cell '%s' not found: the teleport is left to the game.", tp.cell)
        return
    end

    local actor = e.reference
    local actorName = (actor and actor.object and actor.object.name) or (actor and actor.id) or "Unknown Speaker"

    logMsg("Intercepted Player->PositionCell during dialogue with '%s' to '%s'. Deferring until dialogue exit.",
        actorName, tp.cell)

    -- If the dialogue script had other commands (Journal updates, AddItem, Set, etc.),
    -- run them immediately so quest progress is never lost
    -- the engine's teleport is blocked first: an error in the commands below must not let it run in dialogue
    tp.actor = actor
    pendingTeleport = tp
    e.block = true

    if remainingCmds and remainingCmds:match("%S") then
        logMsg("Executing non-teleport dialogue commands immediately: %s", remainingCmds:gsub("[\r\n]+", " "))
        local ok, err = pcall(tes3.runLegacyScript, { command = remainingCmds, reference = actor or tes3.player })
        if not ok then logMsg("The dialogue commands failed: %s", tostring(err)) end
    end

    -- Force dialogue session into Goodbye mode so the player can conclude the dialogue cleanly
    if config.forceGoodbye then
        pcall(tes3.runLegacyScript, { command = "goodbye", reference = actor or tes3.player })
    end
end

local function onMenuDialogActivated(e)
    e.element:register(tes3.uiEvent.destroy, function()
        executePendingTeleport()
    end)
end

local function onMenuExit(e)
    if pendingTeleport then
        executePendingTeleport()
    end
end

local function onInitialized()
    require("mwteleportguard.missingDoors")
    event.register(tes3.event.infoResponse, onInfoResponse)
    event.register(tes3.event.uiActivated, onMenuDialogActivated, { filter = "MenuDialog" })
    event.register(tes3.event.menuExit, onMenuExit)
    event.register(tes3.event.loaded, function()
        pendingTeleport = nil
    end)

    logInfo("[mwteleportguard] Initialized mod-agnostic dialogue teleport protection.")
end

event.register(tes3.event.initialized, onInitialized)

event.register(tes3.event.modConfigReady, function()
    require("mwteleportguard.mcm")
end)
