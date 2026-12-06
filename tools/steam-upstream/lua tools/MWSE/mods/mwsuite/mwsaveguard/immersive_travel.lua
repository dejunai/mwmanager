-- Shared Immersive Travel (rfuzzo) travel-state and autosave detection for
-- mwpluginpatches (silent block of mid-travel autosaves) and mwsaveguard
-- (no retry or notice when that block is the cause). Immersive Travel has
-- no public interop for "is travelling"; isTraveling is a local in main.lua,
-- closed over by the save handler it registers only while a trip is running.
-- This module finds that function on the save-handler list (or a wrapper of
-- it) and calls it. By MW Conflict Tools Team.

local this = {}

this.MESSAGE = "You cannot save the game while travelling"
this.SOURCE = "immersivetravel/main.lua"

-- tests set this to true, false, or a function; it is checked first
this.travelingOverride = nil

-- cached isTraveling from Immersive Travel, once its save handler is seen
this._isTraveling = nil

function this.isMenuSaveOpen()
    if tes3ui and type(tes3ui.findMenu) == "function" then
        local ok, menu = pcall(tes3ui.findMenu, "MenuSave")
        if ok and menu ~= nil then
            return true
        end
    end
    return false
end

-- True for an autosave-mod (or engine autosave) request, not a menu save,
-- a quicksave, or Sophisticated Save System's Alt+quicksave ("f") forced save.
-- SSS calls tes3.saveGame({ file = "autosave" }) and renames it to sss_a_<time>
-- at priority 0; a high-priority handler still sees "autosave".
function this.isAutosaveRequest(e)
    if this.isMenuSaveOpen() then
        return false
    end
    local file = e
    if type(e) == "table" then
        file = e.filename
    end
    if type(file) ~= "string" then
        return false
    end
    local lower = file:lower()
    if lower == "autosave" then
        return true
    end
    if lower:match("^sss_a_") then
        return true
    end
    return false
end

local function upvalue(fn, want)
    if type(fn) ~= "function" then
        return nil
    end
    for i = 1, 200 do
        local n, v = debug.getupvalue(fn, i)
        if n == nil then
            return nil
        end
        if n == want then
            return v
        end
    end
    return nil
end

-- Breadth-first among function upvalues: Immersive Travel's saveCallback
-- closes over isTraveling; our wrapHandlers wrapper closes over original.
function this.findIsTraveling(startFn)
    local queue, seen, head = { startFn }, {}, 1
    while head <= #queue and head <= 64 do
        local fn = queue[head]
        head = head + 1
        if type(fn) == "function" and not seen[fn] then
            seen[fn] = true
            local named = upvalue(fn, "isTraveling")
            if type(named) == "function" then
                return named
            end
            for i = 1, 200 do
                local n, v = debug.getupvalue(fn, i)
                if n == nil then
                    break
                end
                if type(v) == "function" and not seen[v] then
                    queue[#queue + 1] = v
                end
            end
        end
    end
    return nil
end

function this.noteTraveling(fn)
    local found = this.findIsTraveling(fn)
    if type(found) == "function" then
        this._isTraveling = found
        return found
    end
    return nil
end

local function callIsTraveling(fn)
    if type(fn) ~= "function" then
        return nil
    end
    local ok, result = pcall(fn)
    if ok then
        return result == true
    end
    return nil
end

-- handlers is the optional { { fn = ..., priority = ... }, ... } list from
-- mwsaveguard's event table walk, or a list of functions.
function this.isImmersiveTraveling(handlers)
    if this.travelingOverride ~= nil then
        if type(this.travelingOverride) == "function" then
            local ok, result = pcall(this.travelingOverride)
            return ok and result == true
        end
        return this.travelingOverride == true
    end
    local cached = callIsTraveling(this._isTraveling)
    if cached ~= nil then
        return cached
    end
    if type(handlers) == "table" then
        for i = 1, #handlers do
            local h = handlers[i]
            local fn = h
            if type(h) == "table" then
                fn = h.fn or h[1]
            end
            local found = this.noteTraveling(fn)
            local result = callIsTraveling(found)
            if result ~= nil then
                return result
            end
        end
    end
    return false
end

return this
