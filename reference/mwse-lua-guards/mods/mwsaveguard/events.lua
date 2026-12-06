-- Reading MWSE's event table: who handles an event, and the named upvalues of a function. Used by mwsaveguard
-- (save handlers) and mwcriminal (Intruder's trespass rule). No side effects on require. By MW Conflict Tools Team.

-- A named upvalue of a function (nil when it has none, or it is a C function).
local function upvalue(fn, want)
	if type(fn) ~= "function" then return nil end
	for i = 1, 200 do
		local n, v = debug.getupvalue(fn, i)
		if n == nil then return nil end
		if n == want then return v end
	end
end

-- MWSE's own event.register: the one that holds getEventTable and eventPriorities. Other mods wrap event.register
-- and keep the one they wrapped under a name of their own (mwguard: origRegister, mwhangwatch: realRegister,
-- mwpluginpatches: nativeRegister), so this follows every function upvalue, breadth first, whatever it is called,
-- until it finds the one with both. (A wrapper's unregister / isRegistered upvalues have getEventTable but not
-- eventPriorities, so they are passed over.)
local function coreRegister(start)
	local queue, seen, head = { start }, {}, 1
	while head <= #queue and head <= 64 do
		local fn = queue[head]
		head = head + 1
		if type(fn) == "function" and not seen[fn] then
			seen[fn] = true
			if upvalue(fn, "getEventTable") and upvalue(fn, "eventPriorities") then return fn end
			for i = 1, 200 do
				local n, v = debug.getupvalue(fn, i)
				if n == nil then break end
				if type(v) == "function" and not seen[v] then queue[#queue + 1] = v end
			end
		end
	end
	return nil
end

-- { {fn, priority} } of an event's callbacks, highest priority first, read from MWSE's event table (empty when it
-- can't be read)
local function eventHandlers(name)
	local out = {}
	pcall(function()
		local register = coreRegister(event.register)
		if not register then return end
		local general = upvalue(upvalue(register, "getEventTable"), "generalEvents")
		local priorities = upvalue(register, "eventPriorities") or {}
		for _, cb in ipairs(general and general[name] or {}) do
			out[#out + 1] = { fn = cb, priority = priorities[cb] }
		end
	end)
	return out
end

return { upvalue = upvalue, coreRegister = coreRegister, handlers = eventHandlers }
