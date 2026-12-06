--[[
    mwconsole selection data (no UI): rows describing one reference.
    row = { section, label, value, action = nil | "copy" | "copyjson", group = nil | "variables" }
    Sections, in order: Object, Files, Owner, Spawned from, Script, Lock, Lua data, Actor, Placement.
    Script variable rows have group = "variables" so the panel can collapse them; asText still includes them all.
    Files also lists animation nifs and keyframe files attached to the actor, when there are any.
    Actor lists the AI settings Fight, Alarm, Hello and Flee (live, with the base value when it differs).
    Other mods may append rows through the event "mwconsole:selectionRows" { reference, rows }.
]]
local effects = require("mwconsole.effects.collect")

local collect = {}

local function safe(fn, ...)
    local ok, v = pcall(fn, ...)
    if ok then return v end
    return nil
end

local typeNames
local function typeName(t)
    if not typeNames then
        typeNames = {}
        for name, v in pairs(tes3.objectType) do typeNames[v] = name end
    end
    return typeNames[t] or tostring(t)
end
collect.typeName = typeName

--- where a data file comes from: "loose" or the archive name (or "missing")
function collect.fileSource(path)
    if not path or path == "" then return "none" end
    local ok, src = pcall(tes3.getFileSource, path)
    if not ok or not src then return "missing" end
    if src == "file" then return "loose" end
    if src == "bsa" then
        local archive = safe(function()
            local archive = tes3.bsaLoader:findFile(path)
            return archive and archive.path
        end)
        if type(archive) == "string" then return (archive:match("[^\\/]+$") or archive) end
        return "BSA"
    end
    return tostring(src)
end

--- every texture file in a scene graph, case-insensitively deduplicated, sorted
function collect.textures(root)
    local seen, list = {}, {}
    if not root then return list end
    local visited = 0
    local function walk(node)
        if not node or visited > 5000 then return end
        visited = visited + 1
        local prop = safe(function() return node.texturingProperty end)
        if prop then
            safe(function()
                for _, map in ipairs(prop.maps) do
                    local tex = map and map.texture
                    local file = tex and tex.fileName
                    if type(file) == "string" and file ~= "" then
                        local low = file:lower()
                        if not seen[low] then seen[low] = true list[#list + 1] = file end
                    end
                end
            end)
        end
        local children = safe(function() return node.children end)
        if children then for _, c in ipairs(children) do walk(c) end end
    end
    walk(root)
    table.sort(list, function(a, b) return a:lower() < b:lower() end)
    return list
end

--- animation nifs and keyframe files on this reference, if any
--- Names come from niSequence.filename (or, when that is empty, as it is in game, niSequence.name) on
--- animationData.keyframeLayers and the keyframe manager; only names ending in .kf are taken.
--- animationData is taken from the reference, its animation attachment, or the mobile's animationController.
--- For each loaded .kf, companion .nif / x*.nif / .kf files that actually exist are included too.
--- The game's naming rules fill in what the sequences do not name: an NPC's base animation (xbase_anim.kf,
--- plus xbase_anim_female.kf for a woman or xbase_animkna.kf for a beast race), and, for an actor with its
--- own animation (hasOverrideAnimations, an NPC animation mesh, or a creature's mesh), dir\xname.kf and
--- dir\xname.nif from the object's mesh. Every derived file is listed only if the game can find it.
function collect.animationFiles(ref)
    local seen, list = {}, {}
    if not ref then return list end

    local function meshPath(file)
        if type(file) ~= "string" or file == "" then return nil end
        local p = file:gsub("/", "\\"):gsub("^\\+", "")
        p = p:gsub("^[Dd]ata [Ff]iles\\", "")
        if not p:lower():find("^meshes\\", 1) then
            p = "Meshes\\" .. p
        end
        return p
    end

    local function exists(path)
        local src = collect.fileSource(path)
        return src ~= "missing" and src ~= "none"
    end

    local function addPath(path, onlyIfPresent)
        path = meshPath(path)
        if not path then return end
        local low = path:lower()
        if seen[low] then return end
        if onlyIfPresent and not exists(path) then return end
        seen[low] = true
        local ext = low:match("%.([^%.]+)$") or ""
        list[#list + 1] = { path = path, label = (ext == "kf") and "Keyframe" or "Animation" }
    end

    local function addLoaded(file)
        local path = meshPath(file)
        if not path then return end
        addPath(path, false)
        local low = path:lower()
        if not low:find("%.kf$") then return end
        local dir, name = path:match("^(.*)[\\/]([^\\/]+)$")
        if not name then return end
        local stem = name:gsub("%.[Kk][Ff]$", "")
        local unx = stem:match("^[Xx](.+)$") or stem
        addPath(dir .. "\\" .. unx .. ".nif", true)
        addPath(dir .. "\\x" .. unx .. ".nif", true)
        addPath(dir .. "\\" .. unx .. ".kf", true)
        addPath(dir .. "\\x" .. unx .. ".kf", true)
    end

    local function kfName(v)
        if type(v) ~= "string" then return nil end
        v = v:gsub("^%s+", ""):gsub("%s+$", "")
        if v:lower():find("%.kf$") then return v end
        return nil
    end

    local function addSeq(seq)
        if not seq then return end
        local name = kfName(safe(function() return seq.filename end))
            or kfName(safe(function() return seq.name end))
        if name then addLoaded(name) end
    end

    local function each(list, fn)
        if not list then return end
        local n = 0
        safe(function()
            for _, item in ipairs(list) do
                if item then fn(item); n = n + 1 end
            end
        end)
        if n == 0 then
            safe(function()
                for _, item in pairs(list) do
                    local ty = type(item)
                    if (ty == "table" or ty == "userdata") and item ~= list then fn(item) end
                end
            end)
        end
    end

    local function addGroup(group)
        if not group then return end
        addSeq(safe(function() return group.upper end))
        addSeq(safe(function() return group.lower end))
        addSeq(safe(function() return group.leftArm end))
    end

    local anim = safe(function() return ref.animationData end)
        or safe(function() return ref.attachments and ref.attachments.animation end)
        or safe(function()
            local mob = ref.mobile
            local ctrl = mob and mob.animationController
            return ctrl and ctrl.animationData
        end)
    if not anim then return list end

    each(safe(function() return anim.keyframeLayers end), addGroup)
    -- some bindings are 0-based; ipairs may miss layer 0
    safe(function()
        local layers = anim.keyframeLayers
        if layers then
            for i = 0, 4 do addGroup(layers[i]) end
        end
    end)
    each(safe(function()
        local mgr = anim.manager
        return mgr and mgr.sequences
    end), addSeq)

    -- naming rules, for what the sequences did not name
    local obj = safe(function() return ref.baseObject end) or safe(function() return ref.object end)
    local isNpc = safe(function() return obj.objectType == tes3.objectType.npc end) == true
    if isNpc then
        local beast = safe(function() return obj.race.isBeast end) == true
        local female = safe(function() return obj.female end) == true
        local function addIfPresent(kf)
            if exists(meshPath(kf)) then addLoaded(kf) end
        end
        if beast then
            addIfPresent("xbase_animkna.kf")
        else
            addIfPresent("xbase_anim.kf")
            if female then addIfPresent("xbase_anim_female.kf") end
        end
    end
    local mesh = safe(function() return obj.mesh end)
    if (type(mesh) ~= "string" or mesh == "") then mesh = safe(function() return ref.object.mesh end) end
    if type(mesh) == "string" and mesh ~= "" then
        local custom = safe(function() return anim.hasOverrideAnimations end) == true
        local lowMesh = mesh:lower():gsub("/", "\\")
        local baseMesh = lowMesh:find("^base_anim") or lowMesh:find("\\base_anim")
        -- an NPC with an animation mesh, a creature (its mesh is its own skeleton), or an override
        if custom or not baseMesh then
            local p = meshPath(mesh)
            local dir, name = p:match("^(.*)\\([^\\]+)$")
            local stem = name and name:gsub("%.[Nn][Ii][Ff]$", "")
            if stem and stem ~= name then
                local unx = stem:match("^[Xx](.+)$") or stem
                local kf = dir .. "\\x" .. unx .. ".kf"
                if exists(kf) then addLoaded(kf) end
                addPath(dir .. "\\x" .. unx .. ".nif", true)
            end
        end
    end

    table.sort(list, function(a, b)
        local function key(path)
            local p = path:lower():gsub("/", "\\")
            local dir, file = p:match("^(.*)[\\/]([^\\/]+)$")
            if not file then dir, file = "", p end
            local ext = file:match("%.([^%.]+)$") or ""
            local stem = file:gsub("%.[^%.]+$", "")
            local unx = stem:match("^x(.+)$") or stem
            return string.format("%s\0%s\0%d\0%d\0%s", dir, unx, (ext == "kf") and 1 or 0, stem:find("^x") and 1 or 0, stem)
        end
        return key(a.path) < key(b.path)
    end)
    return list
end

local function fmtNum(v)
    if type(v) ~= "number" then return tostring(v) end
    if v == math.floor(v) then return string.format("%d", v) end
    return string.format("%.2f", v)
end

--- the script's local variables, read only when the reference really has script variables attached
function collect.scriptVars(ref, script)
    local vars = {}
    local live = safe(function()
        local att = ref.attachments
        return att and att.variables ~= nil
    end)
    if not live then return vars end
    local data = safe(function() return script:getVariableData() end)    -- names and types
    if type(data) ~= "table" then return vars end
    for name, v in pairs(data) do
        local t = ({ s = "short", l = "long", f = "float" })[v.type] or tostring(v.type)
        local value = safe(function() return ref.context[name] end)          -- this reference's value
        vars[#vars + 1] = { name = name, type = t, value = value }
    end
    table.sort(vars, function(a, b) return a.name:lower() < b.name:lower() end)
    return vars
end

local function actorKind(mobile)
    local t = safe(function() return mobile.actorType end)
    if tes3.actorType then
        if t == tes3.actorType.creature then return "creature" end
        if tes3.actorType.player and t == tes3.actorType.player then return "player" end
        if t == tes3.actorType.npc then return "NPC" end
    end
    if tes3.mobilePlayer and mobile == tes3.mobilePlayer then return "player" end
    if tes3.player and safe(function() return mobile.reference == tes3.player end) then return "player" end
    local ot = safe(function()
        local ref = mobile.reference
        local obj = ref and (ref.baseObject or ref.object)
        return obj and obj.objectType
    end)
    if tes3.objectType then
        if ot == tes3.objectType.creature then return "creature" end
        if ot == tes3.objectType.npc then return "NPC" end
    end
    return "actor"
end

local function actorId(mobile)
    return safe(function() return mobile.reference and mobile.reference.id end)
        or safe(function()
            local obj = mobile.object
            return obj and obj.id
        end)
        or safe(function()
            local ref = mobile.reference
            local obj = ref and (ref.baseObject or ref.object)
            return obj and obj.id
        end)
end

local function actorName(mobile)
    return safe(function()
        local obj = mobile.object
        local name = obj and obj.name
        if type(name) == "string" and name ~= "" then return name end
        local ref = mobile.reference
        obj = ref and (ref.object or ref.baseObject)
        name = obj and obj.name
        if type(name) == "string" and name ~= "" then return name end
        obj = ref and ref.baseObject
        name = obj and obj.name
        if type(name) == "string" and name ~= "" then return name end
        return nil
    end)
end

local function distanceTo(fromMobile, toMobile)
    return safe(function()
        local ra = fromMobile.reference
        local rb = toMobile.reference
        local a = ra and ra.position
        local b = rb and rb.position
        if not a or not b then return nil end
        local ac, bc = ra.cell, rb.cell
        if ac and bc and ac ~= bc then return "other cell" end
        if type(a.distance) == "function" then
            local d = a:distance(b)
            if type(d) == "number" then return d end
        end
        local dx = (a.x or 0) - (b.x or 0)
        local dy = (a.y or 0) - (b.y or 0)
        local dz = (a.z or 0) - (b.z or 0)
        return math.sqrt(dx * dx + dy * dy + dz * dz)
    end)
end

local function fmtDistance(d)
    if type(d) == "string" then return d end
    if type(d) ~= "number" then return "distance unknown" end
    return string.format("%d units", math.floor(d + 0.5))
end

--- one compact description of a combatant, relative to fromMobile: "Name (id, kind, 42 units)"
function collect.describeCombatant(mobile, fromMobile)
    if not mobile then return nil end
    local id = actorId(mobile) or "?"
    local kind = actorKind(mobile)
    local dist = fmtDistance(fromMobile and distanceTo(fromMobile, mobile) or nil)
    local name = actorName(mobile)
    if type(name) == "string" and name ~= "" and name ~= id then
        return string.format("%s (%s, %s, %s)", name, id, kind, dist)
    end
    return string.format("%s (%s, %s)", id, kind, dist)
end

local function listMobiles(list)
    local out = {}
    if not list then return out end
    safe(function()
        for _, a in ipairs(list) do
            if a then out[#out + 1] = a end
        end
    end)
    if #out == 0 then
        safe(function()
            for _, a in pairs(list) do
                local ty = type(a)
                if (ty == "table" or ty == "userdata") and a ~= list then
                    out[#out + 1] = a
                end
            end
        end)
    end
    return out
end

local function sameActor(a, b)
    if not a or not b then return false end
    if a == b then return true end
    local ra = safe(function() return a.reference end)
    local rb = safe(function() return b.reference end)
    return ra ~= nil and ra == rb
end

--- Combat and Hostiles rows for an NPC or creature. Out of combat: a single "none" row.
--- Current target is mobile.actionData.target; other hostiles come from mobile.hostileActors.
--- No size filter: a bat or moth is listed the same as any other target.
function collect.combatRows(mobile)
    local rows = {}
    if not mobile then return rows end
    local inCombat = safe(function() return mobile.inCombat end)
    if inCombat ~= true then
        rows[1] = { label = "Combat", value = "none" }
        return rows
    end
    local target = safe(function() return mobile.actionData and mobile.actionData.target end)
    local hostiles = listMobiles(safe(function() return mobile.hostileActors end))
    table.sort(hostiles, function(a, b)
        local da = distanceTo(mobile, a)
        local db = distanceTo(mobile, b)
        da = type(da) == "number" and da or math.huge
        db = type(db) == "number" and db or math.huge
        if da == db then
            local ia = actorId(a) or ""
            local ib = actorId(b) or ""
            return ia < ib
        end
        return da < db
    end)
    local others = {}
    for _, h in ipairs(hostiles) do
        if not sameActor(h, mobile) and not sameActor(h, target) then
            local desc = collect.describeCombatant(h, mobile)
            if desc then others[#others + 1] = desc end
        end
    end
    if target then
        rows[1] = { label = "Combat", value = collect.describeCombatant(target, mobile) or "unknown target" }
    elseif #others > 0 then
        rows[1] = { label = "Combat", value = "no current target" }
    else
        rows[1] = { label = "Combat", value = "in combat (no target)" }
    end
    if #others > 0 then
        rows[#rows + 1] = { label = "Hostiles", value = table.concat(others, "; ") }
    end
    return rows
end

--- AI settings rows (Fight, Alarm, Hello, Flee) for an NPC or creature: the live value on the mobile, and the
--- base record's value in brackets when a script or the game has changed it ("60 (base 40)").
--- Fight decides who attacks on sight and mwcriminal's sneak-witness cutoffs; Alarm decides who reports crimes.
collect.AI_FIELDS = { { "fight", "Fight" }, { "alarm", "Alarm" }, { "hello", "Hello" }, { "flee", "Flee" } }
function collect.aiRows(mobile, base)
    local rows = {}
    if not mobile then return rows end
    local ai = safe(function() return base and base.aiConfig end)
    for _, f in ipairs(collect.AI_FIELDS) do
        local key, label = f[1], f[2]
        local live = safe(function() return mobile[key] end)
        if type(live) == "table" then live = safe(function() return live.current end) end
        local stock = ai and safe(function() return ai[key] end)
        if type(live) == "number" then
            local text = string.format("%d", live)
            if type(stock) == "number" and stock ~= live then
                text = string.format("%d (base %d)", live, stock)
            end
            rows[#rows + 1] = { label = label, value = text }
        elseif type(stock) == "number" then
            rows[#rows + 1] = { label = label, value = string.format("%d (base)", stock) }
        end
    end
    return rows
end

local function luaTable(t)
    return type(t) == "table" and next(t) ~= nil
end

--- JSON of a table; values JSON can't hold become strings
function collect.toJson(t)
    local function clean(v, depth)
        if depth > 20 then return "<too deep>" end
        local ty = type(v)
        if ty == "table" then
            local o = {}
            for k, x in pairs(v) do o[type(k) == "number" and k or tostring(k)] = clean(x, depth + 1) end
            return o
        elseif ty == "number" or ty == "string" or ty == "boolean" then
            return v
        end
        return tostring(v)
    end
    return json.encode(clean(t, 0), { indent = true })
end

function collect.rows(ref, opts)
    opts = opts or {}
    local rows = {}
    local function add(section, label, value, action, group)
        rows[#rows + 1] = { section = section, label = label, value = value ~= nil and tostring(value) or "", action = action, group = group }
    end
    if not ref then return rows end
    local obj = ref.object
    local base = ref.baseObject or obj

    -- Object
    add("Object", "Reference", string.format("%s (%s)", ref.id, ref.sourceMod or "created in game"), "copy")
    if base then
        add("Object", "Base", string.format("%s (%s)", base.id, base.sourceMod or "?"), "copy")
        add("Object", "Type", typeName(base.objectType))
        if base.name and base.name ~= "" then add("Object", "Name", base.name) end
    end
    local cell = ref.cell
    if cell then add("Object", "Cell", cell.editorName or cell.id) end

    -- Files
    local mesh = safe(function() return obj.mesh end)
    local meshPath
    if mesh and mesh ~= "" then
        meshPath = "Meshes\\" .. mesh
        add("Files", "Mesh", string.format("%s [%s]", meshPath, collect.fileSource(meshPath)), "copy")
    end
    for _, f in ipairs(collect.animationFiles(ref)) do
        if not (meshPath and f.path:lower() == meshPath:lower()) then
            add("Files", f.label, string.format("%s [%s]", f.path, collect.fileSource(f.path)), "copy")
        end
    end
    for _, tex in ipairs(collect.textures(ref.sceneNode)) do
        local path = tex:lower():find("^textures[\\/]") and tex or ("Textures\\" .. tex)
        add("Files", "Texture", string.format("%s [%s]", path, collect.fileSource(path)), "copy")
    end
    local icon = safe(function() return obj.icon end)
    if icon and icon ~= "" then
        local path = "Icons\\" .. icon
        add("Files", "Icon", string.format("%s [%s]", path, collect.fileSource(path)), "copy")
    end

    -- Owner
    local okOwner, owner, req = pcall(tes3.getOwner, { reference = ref })
    if not okOwner then owner = nil end
    if owner then
        add("Owner", "Owner", string.format("%s (%s)", owner.id, owner.sourceMod or "?"))
        if owner.objectType == tes3.objectType.faction then
            local rank = tonumber(req) or 0
            local rankName = safe(function() return owner:getRankName(rank) end)
                or safe(function() return owner.ranks[rank + 1].name end)
            add("Owner", "Rank needed", rankName and string.format("%s (%d)", rankName, rank) or tostring(rank))
        elseif req then
            local gid = type(req) ~= "number" and type(req) ~= "string" and safe(function() return req.id end) or tostring(req)
            add("Owner", "Global needed", gid)
        end
    end

    -- Spawned from
    local lev = safe(function() return ref.leveledBaseReference end)
    if lev then
        local lcell = safe(function() return lev.cell and (lev.cell.editorName or lev.cell.id) end) or "?"
        local p = lev.position
        add("Spawned from", "List reference", string.format("%s in %s at %s, %s, %s", lev.id, lcell,
            fmtNum(p and math.floor(p.x) or 0), fmtNum(p and math.floor(p.y) or 0), fmtNum(p and math.floor(p.z) or 0)))
    end

    -- Script
    local script = safe(function() return base.script end)
    if script then
        add("Script", "Script", string.format("%s (%s)", script.id, script.sourceMod or "?"), "copy")
        for _, v in ipairs(collect.scriptVars(ref, script)) do
            add("Script", string.format("%s (%s)", v.name, v.type), fmtNum(v.value), nil, "variables")
        end
    end

    -- Lock
    local lockNode = safe(function() return ref.lockNode end)
    if lockNode then
        add("Lock", "Locked", lockNode.locked and string.format("yes, level %d", lockNode.level or 0) or "no")
        if lockNode.trap then add("Lock", "Trap", lockNode.trap.id) end
        if lockNode.key then add("Lock", "Key", lockNode.key.id, "copy") end
    end

    -- Lua data
    local data = safe(function() return ref.data end)
    local temp = safe(function() return ref.tempData end)
    if luaTable(data) then add("Lua data", "Saved data", "copy as JSON", "copyjson:data") end
    if luaTable(temp) then add("Lua data", "Temporary data", "copy as JSON", "copyjson:tempData") end

    -- Actor (extra)
    local mobile = ref.mobile
    if mobile and safe(function() return mobile.health end) then
        if base and base.objectType == tes3.objectType.npc then   -- a class no loaded plugin defines shows "none"
            local class = safe(function() return base.class end)
            add("Actor", "Class", class and string.format("%s (%s, %s)", class.name or class.id, class.id,
                class.sourceMod or "?") or "none")
        end
        for _, r in ipairs(collect.combatRows(mobile)) do
            add("Actor", r.label, r.value)
        end
        for _, r in ipairs(collect.aiRows(mobile, base)) do
            add("Actor", r.label, r.value)
        end
        add("Actor", "Health", string.format("%d/%d", mobile.health.current or 0, mobile.health.base or 0))
        add("Actor", "Magicka", string.format("%d/%d", mobile.magicka.current or 0, mobile.magicka.base or 0))
        add("Actor", "Fatigue", string.format("%d/%d", mobile.fatigue.current or 0, mobile.fatigue.base or 0))
        add("Actor", "Active effects", #effects.active(ref))
        if effects.isDead(ref) then add("Actor", "State", "dead") end
    end

    -- Placement (extra)
    local pos, rot = ref.position, ref.orientation
    if pos then add("Placement", "Position", string.format("%.1f, %.1f, %.1f", pos.x, pos.y, pos.z), "copy") end
    if rot then
        add("Placement", "Rotation", string.format("%.1f, %.1f, %.1f", math.deg(rot.x), math.deg(rot.y), math.deg(rot.z)))
    end
    if ref.scale then add("Placement", "Scale", fmtNum(ref.scale)) end
    if ref.disabled then add("Placement", "Disabled", "yes") end
    if ref.deleted then add("Placement", "Deleted", "yes") end

    if not opts.noEvent then
        pcall(event.trigger, "mwconsole:selectionRows", { reference = ref, rows = rows })
    end
    return rows
end

--- every row as plain text lines
function collect.asText(rows)
    local lines, last = {}, nil
    for _, r in ipairs(rows) do
        if r.section ~= last then
            lines[#lines + 1] = "[" .. tostring(r.section) .. "]"
            last = r.section
        end
        lines[#lines + 1] = string.format("  %s: %s", tostring(r.label), tostring(r.value))
    end
    return lines
end

return collect
