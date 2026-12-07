--[[
    mwconsole parser: turns a console line into a command word and arguments.
    * surrounding whitespace and backticks are dropped
    * "word(a, b)" is read as "word a b" (people type lua-style calls in the lua console), only when the
      parentheses inside are balanced: "max(a, b) + max(c, d)" is ordinary lua, not a call of max
    * double or single quotes keep words together; the quotes are removed
    * tokens keep their start/end positions so completion can replace the word under the cursor
]]
local parser = {}

local function trim(s) return (s:gsub("^%s+", ""):gsub("%s+$", "")) end

--- commas between arguments become spaces; a comma inside quotes ("Balmora, Guild of Mages") stays
local function argCommas(inner)
    local out, q = {}, nil
    for c in inner:gmatch(".") do
        if q then
            if c == q then q = nil end
        elseif c == '"' or c == "'" then
            q = c
        elseif c == "," then
            c = " "
        end
        out[#out + 1] = c
    end
    return table.concat(out)
end

--- true when every ( has its ) in order, quotes skipped
function parser.balanced(s)
    local depth, q = 0, nil
    for c in s:gmatch(".") do
        if q then
            if c == q then q = nil end
        elseif c == '"' or c == "'" then
            q = c
        elseif c == "(" then
            depth = depth + 1
        elseif c == ")" then
            depth = depth - 1
            if depth < 0 then return false end
        end
    end
    return depth == 0
end

function parser.clean(text)
    if type(text) ~= "string" then return "" end
    local s = trim(text)
    s = s:gsub("^`+", ""):gsub("`+$", "")
    s = trim(s)
    local word, inner = s:match("^([%w_/]+)%s*%((.*)%)%s*;?$")
    if word and parser.balanced(inner) then
        s = word .. " " .. argCommas(inner)
        s = trim(s)
    end
    return s
end

--- tokens: { { text = "...", quoted = bool, s = start, e = end, open = unterminated quote } ... }
function parser.tokenize(s)
    local tokens = {}
    local i, n = 1, #s
    while i <= n do
        local c = s:sub(i, i)
        if c:match("%s") then
            i = i + 1
        elseif c == '"' or c == "'" then
            local j = s:find(c, i + 1, true)
            if j then
                tokens[#tokens + 1] = { text = s:sub(i + 1, j - 1), quoted = true, s = i, e = j }
                i = j + 1
            else
                tokens[#tokens + 1] = { text = s:sub(i + 1), quoted = true, open = true, s = i, e = n }
                i = n + 1
            end
        else
            local j = i
            -- a quote only opens at the start of a word: an apostrophe inside one (Fargoth's) is part of it
            while j <= n and not s:sub(j, j):match("%s") do j = j + 1 end
            tokens[#tokens + 1] = { text = s:sub(i, j - 1), quoted = false, s = i, e = j - 1 }
            i = j
        end
    end
    return tokens
end

--- true for a lua-console line that is ordinary lua which only starts with a command word: "killall = 0",
--- "gold.x", "coc:foo()", "stats[1]", "max(a, b) + max(c, d)", "x == 1". A negative number or a --flag after
--- the command word stays an argument.
local OPERATORS = { ["+"] = true, ["-"] = true, ["%"] = true, ["#"] = true, [".."] = true, ["and"] = true, ["or"] = true }
function parser.looksLikeLua(text)
    if type(text) ~= "string" then return false end
    local s = trim(text):gsub("^`+", ""):gsub("`+$", "")
    s = trim(s)
    if not parser.balanced(s) then return true end
    local first, after = s:match("^([%w_/]+)(.*)$")
    if not first then return false end
    if after:match("^[%.:%[]") then return true end          -- killall.x, killall:y(), killall[1]
    local open = after:match("^%s*()%(")
    if open then                                              -- word(...): a call only when nothing follows it
        local depth, q = 0, nil
        for i = open, #after do
            local c = after:sub(i, i)
            if q then
                if c == q then q = nil end
            elseif c == '"' or c == "'" then
                q = c
            elseif c == "(" then
                depth = depth + 1
            elseif c == ")" then
                depth = depth - 1
                if depth == 0 then
                    local tail = trim(after:sub(i + 1))
                    return tail ~= "" and tail ~= ";"
                end
            end
        end
        return true
    end
    local rest = trim(after)
    if rest == "" then return false end
    if rest:match("^[=%^<>~%*/]") then return true end       -- killall = 0, killall=0, x == 1, a < b
    local nextWord = rest:match("^(%S+)")
    return OPERATORS[nextWord] == true or nextWord:match("^%.%.") ~= nil
end

--- returns name (lowercase), args (list of strings, case kept), rest (raw text after the command word)
function parser.split(text)
    local s = parser.clean(text)
    if s == "" then return nil, {}, "" end
    local toks = parser.tokenize(s)
    if #toks == 0 then return nil, {}, "" end
    local first = toks[1]
    local name = first.text:lower()
    local args = {}
    for k = 2, #toks do args[#args + 1] = toks[k].text end
    local rest = trim(s:sub(first.e + 1))
    return name, args, rest
end

return parser
