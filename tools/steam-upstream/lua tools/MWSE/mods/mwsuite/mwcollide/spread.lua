--[[
    mwcollide.spread - where to move a loose item that clips into an unrelated mod's object (pure geometry, no
    game calls: main.lua passes the boxes and the ray tests in). Boxes are axis-aligned, in world units:
    { lo = { x, y, z }, hi = { x, y, z } }.

    Conservative: the item moves only when its box overlaps the other's by CLIP_SHARE of its own volume (a book
    resting on a table touches it; a helm inside an anvil overlaps it), at most MAX_SHIFT across, onto a flat
    surface within SAME_LEVEL of where its bottom was (the same table or shelf, never a drop to the floor), with
    room above it and clear of everything near it. No such spot: it stays where it is.
]]

local spread = {}

spread.CLIP_SHARE = 0.2      -- the item clips when this share of its box is inside the other's
spread.CLEAR_SHARE = 0.05    -- a new spot is clear when no box near it takes more than this share of the item's
spread.STEP = 8              -- tried every STEP units out...
spread.MAX_SHIFT = 48        -- ...up to this far
spread.ANGLES = 8            -- directions at each distance, those away from the other object first
spread.SAME_LEVEL = 12       -- the new surface is at most this much higher or lower than the item's bottom was
spread.MAX_SIZE_RATIO = 40   -- an object whose box is this many times the item's is furniture or a wall it may
                             -- rest against or on, and its box is mostly air around the item: never "clipping"

function spread.boxOf(corners)
    local lo = { x = math.huge, y = math.huge, z = math.huge }
    local hi = { x = -math.huge, y = -math.huge, z = -math.huge }
    for _, c in ipairs(corners) do
        for _, k in ipairs({ "x", "y", "z" }) do
            if c[k] < lo[k] then lo[k] = c[k] end
            if c[k] > hi[k] then hi[k] = c[k] end
        end
    end
    return { lo = lo, hi = hi }
end

local function volume(b)
    return math.max(0, b.hi.x - b.lo.x) * math.max(0, b.hi.y - b.lo.y) * math.max(0, b.hi.z - b.lo.z)
end

-- whether the item really clips into the other: a large share of it inside a box not hugely bigger than it
function spread.clips(item, other)
    local vi, vo = volume(item), volume(other)
    if vi <= 0 or vo > vi * spread.MAX_SIZE_RATIO then return false end
    return spread.overlapShare(item, other) >= spread.CLIP_SHARE
end

-- the share of box a's volume that is inside box b (0 when they only touch or are apart)
function spread.overlapShare(a, b)
    local v = volume(a)
    if v <= 0 then return 0 end
    local w = math.min(a.hi.x, b.hi.x) - math.max(a.lo.x, b.lo.x)
    local d = math.min(a.hi.y, b.hi.y) - math.max(a.lo.y, b.lo.y)
    local h = math.min(a.hi.z, b.hi.z) - math.max(a.lo.z, b.lo.z)
    if w <= 0 or d <= 0 or h <= 0 then return 0 end
    return (w * d * h) / v
end

function spread.shifted(b, dx, dy, dz)
    return { lo = { x = b.lo.x + dx, y = b.lo.y + dy, z = b.lo.z + dz },
             hi = { x = b.hi.x + dx, y = b.hi.y + dy, z = b.hi.z + dz } }
end

local function centre(b)
    return (b.lo.x + b.hi.x) / 2, (b.lo.y + b.hi.y) / 2
end

-- the offsets to try: nearest first, and at each distance the directions pointing away from the other object first
function spread.offsets(item, other)
    local ix, iy = centre(item)
    local ox, oy = centre(other)
    local away = math.atan2(iy - oy, ix - ox)
    if ix == ox and iy == oy then away = 0 end
    local out = {}
    local r = spread.STEP
    while r <= spread.MAX_SHIFT do
        local ring = {}
        for i = 0, spread.ANGLES - 1 do
            local a = away + i * 2 * math.pi / spread.ANGLES
            local turn = math.abs((a - away + math.pi) % (2 * math.pi) - math.pi)
            ring[#ring + 1] = { dx = r * math.cos(a), dy = r * math.sin(a), turn = turn }
        end
        table.sort(ring, function(p, q) return p.turn < q.turn end)
        for _, p in ipairs(ring) do out[#out + 1] = p end
        r = r + spread.STEP
    end
    return out
end

local function clear(b, others)
    for _, o in ipairs(others) do
        if spread.overlapShare(b, o) > spread.CLEAR_SHARE then return false end
    end
    return true
end

-- (dx, dy, dz) to move the item by, or nil. item: its box; other: the box it clips; near: boxes of everything else
-- around it; surfaceAt(x, y, zTop): the height of a flat surface under (x, y) searched from zTop down, or nil;
-- roomAt(x, y, z, height): whether there is nothing above (x, y, z) for that height.
function spread.findSpot(item, other, near, surfaceAt, roomAt)
    local bottom, height = item.lo.z, item.hi.z - item.lo.z
    local ix, iy = centre(item)
    local blockers = { other }
    for _, b in ipairs(near) do blockers[#blockers + 1] = b end
    for _, p in ipairs(spread.offsets(item, other)) do
        local x, y = ix + p.dx, iy + p.dy
        local z = surfaceAt(x, y, item.hi.z + 16)
        if z and math.abs(z - bottom) <= spread.SAME_LEVEL then
            local dz = z - bottom + 0.5
            local moved = spread.shifted(item, p.dx, p.dy, dz)
            if clear(moved, blockers) and roomAt(x, y, z, height) then
                return p.dx, p.dy, dz
            end
        end
    end
    return nil
end

-- the MCM lists from mwcollide_data.json: (doubled cells, nudged cells), each { cellKey = { entry, ... } }.
-- Nudged = data.spread, the list "Move clipping items aside" works from; a doubled entry whose object and spot
-- (rounded, as main.lua's startKey) is also in data.spread is listed only as nudged.
function spread.splitLists(data)
    local function key(cell, id, p)
        return string.format("%s|%s|%d|%d|%d", cell:lower(), id:lower(), math.floor(p[1] + 0.5),
            math.floor(p[2] + 0.5), math.floor(p[3] + 0.5))
    end
    local function valid(e)
        return type(e) == "table" and type(e.id) == "string" and type(e.pos) == "table" and #e.pos >= 3
    end
    local function each(t) return pairs(type(data) == "table" and type(data[t]) == "table" and data[t] or {}) end
    local nudged, taken, doubled = {}, {}, {}
    for cell, list in each("spread") do
        for _, e in ipairs(type(list) == "table" and list or {}) do
            if valid(e) then
                nudged[cell] = nudged[cell] or {}
                table.insert(nudged[cell], e)
                taken[key(cell, e.id, e.pos)] = true
            end
        end
    end
    for cell, list in each("cells") do
        for _, e in ipairs(type(list) == "table" and list or {}) do
            if valid(e) and not taken[key(cell, e.id, e.pos)] then
                doubled[cell] = doubled[cell] or {}
                table.insert(doubled[cell], e)
            end
        end
    end
    return doubled, nudged
end

return spread
