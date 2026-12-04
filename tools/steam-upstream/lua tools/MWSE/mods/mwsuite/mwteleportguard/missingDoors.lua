local log = require("suitelog").info
local config = require("mwteleportguard.config")
local stateKey = "mwsuiteMissingDoor"
local statusKey = "mwsuiteMissingDoors"   -- tes3.player.data: row key -> what was done, for the MCM list
local blockedLevel = 32767
local rows, logged = {}, {}

local function refKey(ref)
    local source, form = ref.sourceMod, ref.sourceFormId
    if source and form and form > 0 then
        return source:lower() .. "|" .. form
    end
end

local function cellKey(cell)
    return cell.isInterior and cell.id:lower() or string.format("#%d,%d", cell.gridX, cell.gridY)
end

local function rowFor(ref)
    if config.missingDoors == false then return end   -- switched off: every door is put back as it was
    local row = rows[refKey(ref)]
    if not row or not ref.object or ref.object.id:lower() ~= row.id:lower()
        or not ref.cell or cellKey(ref.cell) ~= row.cell:lower() then return end
    if row.destinationMod and not tes3.isModActive(row.destinationMod) then return end
    local actual = ref.destination and ref.destination.cell
    if actual and (not actual.isInterior or actual.id:lower() ~= row.destination:lower()) then return end
    local restored = tes3.getCell({ id = row.destination })
    if not restored or not restored.isInterior or restored.deleted then return row end
end

local function bounds(ref)
    local node = ref.sceneNode
    local center, radius = node and node.worldBoundOrigin, node and node.worldBoundRadius
    if center and radius and radius > 0 then return center, radius end
end

local function near(a, b, distance)
    if not a or not b then return false end
    return (a.x - b.x)^2 + (a.y - b.y)^2 + (a.z - b.z)^2 <= distance^2
end

local function decoration(ref)
    local id = ref.object.id:lower():gsub("[^%w]", "")
    return id:find("doorframe", 1, true) or id:find("doorjamb", 1, true)
        or id:find("doorcasing", 1, true) or id:find("doortrim", 1, true)
end

local function classify(door, refs)
    if door.object.script then return "the door is scripted" end
    local center, radius = bounds(door)
    if not center then return "the doorway geometry could not be verified" end
    local trim = {}
    for _, ref in ipairs(refs) do
        local object = ref.object
        if not ref.disabled and object and ref ~= door
            and (object.objectType == tes3.objectType.static or object.objectType == tes3.objectType.activator) then
            local pos, size = bounds(ref)
            if not pos then
                if near(center, ref.position, radius + 160) then
                    return "nearby architecture could not be verified"
                end
            elseif pos.z + size > center.z - radius + 8 and near(center, pos, radius + size + 12) then
                if object.objectType ~= tes3.objectType.static or not decoration(ref) or object.script
                    or ref.cell ~= door.cell or not ref.sourceMod or not door.sourceMod
                    or ref.sourceMod:lower() ~= door.sourceMod:lower() or not refKey(ref) then
                    return "it meets nearby architecture and removing it could leave a hole"
                end
                for _, other in ipairs(refs) do
                    if other ~= door and not other.disabled and other.object
                        and other.object.objectType == tes3.objectType.door then
                        local otherCenter, otherSize = bounds(other)
                        if near(pos, otherCenter or other.position, size + (otherSize or 100) + 12) then
                            return "its casing or jamb may be shared by another door"
                        end
                    end
                end
                trim[#trim + 1] = ref
            end
        end
    end
    return nil, trim
end

local function note(row, reason, trim)
    local data = tes3.player and tes3.player.data
    if data then
        data[statusKey] = data[statusKey] or {}
        data[statusKey][row.source:lower() .. "|" .. row.form] = reason and ("blocked: " .. reason) or "removed"
    end
    local key = row.source:lower() .. "|" .. row.form .. "|" .. row.destination:lower()
    if logged[key] then return end
    logged[key] = true
    mwse.log("[mwteleportguard] Door led nowhere. See mwsuite.log for details.")
    local destination = row.destinationMod and ("deleted by '" .. row.destinationMod .. "'")
        or "missing (no authored deletion identified)"
    local action = reason and ("left in place and blocked because " .. reason)
        or string.format("disabled as freestanding with %d matching casing or jamb reference(s)", trim or 0)
    log("[mwteleportguard] Door '%s' from '%s' (placed by '%s', reference #%d in '%s') led to '%s', %s. %s.",
        row.id, row.doorMod, row.source, row.form, row.label, row.destination, destination, action)
end

local function lock(ref)
    local node = ref.lockNode
    ref.data[stateKey] = { kind = "lock", level = node and node.level, locked = node and node.locked }
    tes3.lock({ reference = ref, level = blockedLevel })
end

local function restore(ref, saved)
    if saved.kind == "disable" or saved.kind == "trim" then
        if ref.disabled then ref:enable() end
    elseif ref.lockNode and ref.lockNode.level == blockedLevel then
        if saved.locked then
            tes3.lock({ reference = ref, level = saved.level })
        else
            tes3.unlock({ reference = ref })
            if saved.level and ref.lockNode then ref.lockNode.level = saved.level end
        end
    end
    ref.data[stateKey] = nil
end

local function refresh()
    if not tes3.player then return end
    local refs, wanted, disabled = {}, {}, {}
    local types = tes3.objectType
    local relevant = { types.door, types.static, types.activator }
    for _, cell in ipairs(tes3.getActiveCells()) do
        for ref in cell:iterateReferences(relevant, true) do
            refs[#refs + 1] = ref
        end
    end
    for _, ref in ipairs(refs) do
        if ref.object and ref.object.objectType == tes3.objectType.door then
            local row = rowFor(ref)
            if row and not ref.data then row = nil end   -- can't remember what it changed: left alone
            local saved = row and ref.data[stateKey]
            if saved and saved.kind == "disable" then
                wanted[ref] = true
                disabled[refKey(ref)] = true
            elseif row and not ref.disabled then
                wanted[ref] = true
                if saved and saved.kind == "lock" then
                    if not ref.lockNode or ref.lockNode.level ~= blockedLevel then
                        tes3.lock({ reference = ref, level = blockedLevel })
                    end
                else
                    local reason, trim = classify(ref, refs)
                    if reason then
                        lock(ref)
                        note(row, reason)
                    else
                        local key = refKey(ref)
                        ref:disable()
                        if ref.disabled then
                            ref.data[stateKey] = { kind = "disable" }
                            disabled[key] = true
                            local hidden = 0
                            for _, casing in ipairs(trim) do
                                if casing.data then casing:disable() end
                                if casing.disabled and casing.data then
                                    casing.data[stateKey] = { kind = "trim", door = key }
                                    hidden = hidden + 1
                                end
                            end
                            note(row, nil, hidden)
                        else
                            lock(ref)
                            note(row, "the engine could not disable the reference")
                        end
                    end
                end
            end
        end
    end
    for _, ref in ipairs(refs) do
        local saved = ref.data and ref.data[stateKey]   -- MWSE gives some references no data table
        if saved and not wanted[ref] and not (saved.kind == "trim" and disabled[saved.door]) then
            restore(ref, saved)
        end
    end
end

local function activated(e)
    local ref = e.target
    if not ref or not ref.object or ref.object.objectType ~= tes3.objectType.door then return end
    local row = rowFor(ref)
    if not row then return end
    if e.activator == tes3.player then
        tes3.messageBox("This door is blocked.")
    end
    if not ref.disabled and ref.data and not ref.data[stateKey] then
        lock(ref)
        note(row, "an activation arrived before the doorway could be inspected")
    end
    e.block = true
    return false
end

local function matchesLoadOrder(data)
    if type(data.plugins) ~= "table" or type(data.generated) ~= "table" then return false end
    local skip = {}
    for _, name in ipairs(data.generated) do skip[name] = true end
    local i = 0
    for _, name in ipairs(tes3.getModList()) do
        name = name:lower()
        if not skip[name] then
            i = i + 1
            if data.plugins[i] ~= name then return false end
        end
    end
    return i == #data.plugins
end

local function load()
    local data = mwse.loadConfig("mwteleportguard_doors")
    rows = {}
    if type(data) == "table" and data.version == 1 and type(data.doors) == "table"
        and matchesLoadOrder(data) then
        for _, row in ipairs(data.doors) do
            if type(row.source) == "string" and type(row.form) == "number"
                and type(row.cell) == "string" and type(row.id) == "string"
                and type(row.destination) == "string" and type(row.doorMod) == "string"
                and type(row.label) == "string" then
                rows[row.source:lower() .. "|" .. row.form] = row
            end
        end
    end
    timer.delayOneFrame(refresh, timer.simulate)
end

local function onCellChanged()
    timer.delayOneFrame(refresh, timer.simulate)
end

event.register(tes3.event.loaded, load)
event.register(tes3.event.cellChanged, onCellChanged)
event.register(tes3.event.activate, activated, { priority = 2000 })

return { refresh = refresh, statusKey = statusKey }
