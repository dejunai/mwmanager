
local logInfo = require("suitelog").info
-- Glow in the Dahrk (Melchior Dahrk / NullCascade) attaches a dynamic light to
-- interior windows. If the Light attachment is cleared while the scene node is
-- kept (a cell left and re-entered while it is still in memory),
-- getOrCreateAttachedDynamicLight attachChilds a new niPointLight under
-- AttachLight and leaves the old one, so the window and its sunrays get
-- brighter on every visit. Glow in the Dahrk's files are not edited.
-- resetConfigurableState is wrapped on GlowInTheDahrk.interop (the module
-- table only). tes3reference.getOrCreateAttachedDynamicLight is wrapped the
-- same way, so GITD's mid-cell update still reuses an existing light without
-- a per-frame simulate handler. A pre-pass on referenceActivated (priority 10)
-- and a post-pass (priority -10) cover activation; cellChanged dedupes windows
-- still in an active cell and only cleans up a window whose cell has left the
-- active set, or on an interior transition. Extra lights are unlinked from
-- the nodes they light before they are detached. deleteDynamicLightAttachment
-- is never called with true: MWSE dereferences light->parentNode with no null
-- check, and pcall cannot catch that access violation. By MW Conflict Tools Team.

local config = require("mwpluginpatches.config")

local this = {}
local active = false

this.PRIO_BEFORE = 10
this.PRIO_AFTER = -10
this.FILE = "GlowInTheDahrk/interop.lua"

local function get(t, k)
    if t == nil then return nil end
    local ok, v = pcall(function() return t[k] end)
    if ok then return v end
    return nil
end

local function isLive(obj)
    if obj == nil then return false end
    local ok = pcall(function()
        return get(obj, "parent") or get(obj, "parentNode") or get(obj, "name") or get(obj, "children") or obj
    end)
    return ok == true
end

function this.activeNow()
    return active == true
        and config.enabled == true
        and config.gitdWindowLightsEnabled == true
end

function this.loadGitd()
    local ok, interop = pcall(require, "GlowInTheDahrk.interop")
    if ok and type(interop) == "table" then
        this.gitd = interop
        return interop
    end
    this.gitd = nil
    return nil
end

function this.isGitdWindow(ref)
    if ref == nil then return false end
    local gitd = this.gitd
    if type(gitd) ~= "table" then return false end
    local tracked = get(gitd, "trackedReferences")
    local data = tracked and tracked[ref]
    if data and data ~= false then return true end
    if type(gitd.checkSupport) == "function" then
        local ok, supported = pcall(gitd.checkSupport, ref)
        if ok and supported then return true end
    end
    return false
end

local function isNiLight(node)
    if node == nil then return false end
    local niType = tes3 and tes3.niType
    local typ = niType and (niType.NiLight or niType.NiPointLight)
    if typ and type(node.isInstanceOfType) == "function" then
        local ok, yes = pcall(function() return node:isInstanceOfType(typ) end)
        if ok and yes then return true end
    end
    if typ and type(node.isOfType) == "function" then
        local ok, yes = pcall(function() return node:isOfType(typ) end)
        if ok and yes then return true end
    end
    if get(node, "diffuse") ~= nil and (get(node, "dimmer") ~= nil or type(node.setRadius) == "function") then
        return true
    end
    return false
end

local function namedChild(node, name)
    if node == nil or type(name) ~= "string" then return nil end
    if type(node.getObjectByName) == "function" then
        local ok, found = pcall(function() return node:getObjectByName(name) end)
        if ok and found then return found end
    end
    local children = get(node, "children")
    if type(children) ~= "table" then return nil end
    local want = name:lower()
    for i = 1, #children do
        local child = children[i]
        local childName = get(child, "name")
        if type(childName) == "string" and childName:lower() == want then
            return child
        end
    end
    return nil
end

function this.attachLightNode(ref)
    local scene = get(ref, "sceneNode")
    if scene == nil then return nil end
    return namedChild(scene, "AttachLight")
end

local function lightChildren(node)
    local found = {}
    local children = get(node, "children")
    if type(children) ~= "table" then return found end
    for i = 1, #children do
        local child = children[i]
        if isNiLight(child) then
            found[#found + 1] = child
        end
    end
    return found
end

local function collectAffected(light)
    local nodes = {}
    local list = get(light, "affectedNodes")
    if list == nil then return nodes end
    if type(list.iterate) == "function" then
        pcall(function()
            for node in list:iterate() do
                nodes[#nodes + 1] = node
            end
        end)
        if #nodes > 0 then return nodes end
    end
    local n = get(list, "head") or get(list, "front") or list[1]
    local guard = 0
    while n ~= nil and guard < 1024 do
        guard = guard + 1
        local node = get(n, "node") or get(n, "data") or n
        if node ~= nil then nodes[#nodes + 1] = node end
        n = get(n, "next") or get(n, "forward")
    end
    if #nodes == 0 and type(list) == "table" then
        for _, node in pairs(list) do
            if node ~= nil and (type(node) == "table" or type(node) == "userdata") then
                if get(node, "updateEffects") ~= nil or get(node, "children") ~= nil or type(node.updateEffects) == "function" then
                    nodes[#nodes + 1] = node
                end
            end
        end
    end
    return nodes
end

-- Unlink a light from the nodes it illuminates before it is removed from the graph.
-- Leaving a stale effect pointer is what UpdateEffectsDownward walks into.
function this.unlinkLight(light)
    if light == nil then return end
    if type(light.detachAll) == "function" then
        pcall(function() light:detachAll() end)
    end
    local nodes = collectAffected(light)
    for i = 1, #nodes do
        local node = nodes[i]
        if type(light.detachAffectedNode) == "function" then
            pcall(function() light:detachAffectedNode(node) end)
        end
        if type(node) == "table" or type(node) == "userdata" then
            if type(node.detachEffect) == "function" then
                pcall(function() node:detachEffect(light) end)
            end
            if type(node.updateEffects) == "function" then
                pcall(function() node:updateEffects() end)
            end
        end
    end
end

local function detachChild(parent, child)
    if parent == nil or child == nil then return end
    if type(parent.detachChild) == "function" then
        pcall(function() parent:detachChild(child) end)
        return
    end
    local children = get(parent, "children")
    if type(children) ~= "table" then return end
    for i = #children, 1, -1 do
        if children[i] == child then
            table.remove(children, i)
            if type(child) == "table" then child.parentNode = nil; child.parent = nil end
        end
    end
end

function this.lightParent(light)
    if light == nil then return nil end
    return get(light, "parent") or get(light, "parentNode")
end

function this.attachedLight(ref)
    if ref == nil then return nil end
    if type(ref.getAttachedDynamicLight) == "function" then
        local ok, att = pcall(function() return ref:getAttachedDynamicLight() end)
        if ok and att then
            return get(att, "light") or att
        end
    end
    return get(ref, "light")
end

local function chooseKeep(lights, current)
    if current then
        for i = 1, #lights do
            if lights[i] == current then return current end
        end
    end
    return lights[1]
end

local function rebind(ref, light)
    if ref == nil or light == nil then return end
    -- the saved original: the wrapped one would run prepareLight again, and that would rebind again
    local getOrCreate = this.originalGetOrCreate or ref.getOrCreateAttachedDynamicLight
    if type(getOrCreate) == "function" then
        pcall(getOrCreate, ref, light)
    end
end

function this.removeLight(light)
    if light == nil then return end
    this.unlinkLight(light)
    local parent = this.lightParent(light)
    if isLive(parent) then
        detachChild(parent, light)
    end
end

-- Never pass true: MWSE does light->parentNode->detachChild with no null check.
function this.safeDeleteAttachment(ref)
    if ref == nil then return end
    local light = this.attachedLight(ref)
    if light ~= nil then
        this.removeLight(light)
    end
    if type(ref.detachDynamicLightFromAffectedNodes) == "function" then
        pcall(function() ref:detachDynamicLightFromAffectedNodes() end)
    end
    if type(ref.deleteDynamicLightAttachment) == "function" then
        pcall(function() ref:deleteDynamicLightAttachment(false) end)
    end
end

-- Leave zero lights alone (GITD will create the first). If any exist, keep one
-- and put the attachment on it so a later getOrCreate does not attach another.
function this.prepareLight(ref)
    if not this.activeNow() or not this.isGitdWindow(ref) then return end
    local attach = this.attachLightNode(ref)
    if attach == nil then return end
    local lights = lightChildren(attach)
    if #lights == 0 then return end
    local keep = chooseKeep(lights, this.attachedLight(ref))
    for i = 1, #lights do
        if lights[i] ~= keep then this.removeLight(lights[i]) end
    end
    if this.attachedLight(ref) ~= keep then
        rebind(ref, keep)
    end
end

function this.dedupeLights(ref)
    this.prepareLight(ref)
end

function this.cleanup(ref)
    if ref == nil then return end
    this.safeDeleteAttachment(ref)
    local attach = this.attachLightNode(ref)
    if attach == nil then return end
    local leftover = lightChildren(attach)
    for i = 1, #leftover do
        this.removeLight(leftover[i])
    end
end

function this.forTracked(fn)
    if type(fn) ~= "function" then return end
    local tracked = this.gitd and get(this.gitd, "trackedReferences")
    if type(tracked) ~= "table" then return end
    for ref, data in pairs(tracked) do
        if data and data ~= false then
            fn(ref)
        end
    end
end

function this.isInteriorCell(cell)
    if cell == nil then return false end
    if get(cell, "isInterior") == true and get(cell, "behavesAsExterior") ~= true then
        return true
    end
    return false
end

function this.isCellActive(cell)
    if cell == nil then return false end
    if type(tes3.getActiveCells) == "function" then
        local ok, cells = pcall(tes3.getActiveCells)
        if ok and type(cells) == "table" then
            for i = 1, #cells do
                if cells[i] == cell then return true end
            end
            return false
        end
    end
    local playerCell = tes3.getPlayerCell and tes3.getPlayerCell()
    return playerCell ~= nil and playerCell == cell
end

function this.wrapReset()
    local gitd = this.gitd
    if type(gitd) ~= "table" or type(gitd.resetConfigurableState) ~= "function" then
        return false
    end
    if this.wrappedReset and gitd.resetConfigurableState == this.wrappedReset then
        return true
    end
    local original = gitd.resetConfigurableState
    this.originalReset = original
    this.wrappedReset = function(reference)
        this.prepareLight(reference)
        local a, b, c, d, e = original(reference)
        this.dedupeLights(reference)
        return a, b, c, d, e
    end
    gitd.resetConfigurableState = this.wrappedReset
    return true
end

-- Covers GITD's mid-cell getOrCreate (dawn / index switch) without a simulate handler.
function this.wrapGetOrCreate()
    local typ = rawget(_G, "tes3reference")
    if type(typ) ~= "table" or type(typ.getOrCreateAttachedDynamicLight) ~= "function" then
        return false
    end
    if this.wrappedGetOrCreate and typ.getOrCreateAttachedDynamicLight == this.wrappedGetOrCreate then
        return true
    end
    local original = typ.getOrCreateAttachedDynamicLight
    this.originalGetOrCreate = original
    this.wrappedGetOrCreate = function(ref, light, phase)
        local guarded = this.activeNow() and this.isGitdWindow(ref)
        if guarded then this.prepareLight(ref) end
        local result = original(ref, light, phase)
        if guarded then this.dedupeLights(ref) end
        return result
    end
    typ.getOrCreateAttachedDynamicLight = this.wrappedGetOrCreate
    return true
end

function this.onReferenceActivated(e)
    if not this.activeNow() then return end
    this.prepareLight(e and e.reference)
end

function this.onReferenceActivatedAfter(e)
    if not this.activeNow() then return end
    this.dedupeLights(e and e.reference)
end

function this.onReferenceDeactivated(e)
    if not this.activeNow() then return end
    local ref = e and e.reference
    -- Higher priority than GITD's own deactivate, so trackedReferences still names the window.
    if this.isGitdWindow(ref) then
        this.cleanup(ref)
    end
end

function this.onCellChanged(e)
    if not this.activeNow() then return end
    local newCell = e and e.cell
    local prev = e and e.previousCell
    local interiorTransition = this.isInteriorCell(newCell) or this.isInteriorCell(prev)
    this.forTracked(function(ref)
        local cell = get(ref, "cell")
        local leftBehind
        if interiorTransition then
            leftBehind = newCell ~= nil and cell ~= nil and cell ~= newCell
        else
            -- Exteriors keep eight neighbours loaded; only clean up a window whose cell left the active set.
            leftBehind = cell ~= nil and not this.isCellActive(cell)
        end
        if leftBehind then
            this.cleanup(ref)
        else
            this.dedupeLights(ref)
        end
    end)
end

function this.init()
    if active then return true end
    if not (config.enabled and config.gitdWindowLightsEnabled and config.isGlowInTheDahrkInstalled()) then
        return false
    end
    if not this.loadGitd() then return false end
    this.wrapReset()
    this.wrapGetOrCreate()
    if type(event) ~= "table" or type(event.register) ~= "function" then return false end
    local ev = (tes3 and tes3.event) or {}
    event.register(ev.referenceActivated or "referenceActivated", this.onReferenceActivated, { priority = this.PRIO_BEFORE })
    event.register(ev.referenceActivated or "referenceActivated", this.onReferenceActivatedAfter, { priority = this.PRIO_AFTER })
    event.register(ev.referenceDeactivated or "referenceDeactivated", this.onReferenceDeactivated, { priority = this.PRIO_BEFORE })
    event.register(ev.cellChanged or "cellChanged", this.onCellChanged, { priority = this.PRIO_AFTER })
    active = true
    logInfo("[mwpluginpatches] Glow in the Dahrk: interior window lights are kept to one per window. Glow in the Dahrk's files are not edited.")
    return true
end

return this
