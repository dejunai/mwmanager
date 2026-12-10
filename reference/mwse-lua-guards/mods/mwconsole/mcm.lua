--[[
    mwconsole MCM ("MW Suite: Console"). Buttons that open a window or act on the world follow the window
    rules: at the main menu they only say "Load a game first".
]]
local config = require("mwconsole.config")
local guard = require("mwconsole.guard")
local registry = require("mwconsole.registry")
local index = require("mwconsole.complete.index")
local toggles = require("mwconsole.toggles")
local window = require("mwconsole.effects.window")
local panel = require("mwconsole.selection.panel")
local user = require("mwconsole.user.commands")
local store = require("mwconsole.user.store")
local console_ui = require("mwconsole.console_ui")

local mcm = {}

local function var(tbl, id)
    return mwse.mcm.createTableVariable({ id = id, table = tbl })
end

local function statusText()
    local n, mods, users = 0, {}, 0
    for _, e in pairs(registry.commands) do
        n = n + 1
        if e.kind == "user" then users = users + 1 end
        if e.kind == "mod" then mods[e.source] = true end
    end
    local modList = {}
    for m in pairs(mods) do modList[#modList + 1] = m end
    table.sort(modList)
    local uiexp = tes3.getFileSource and tes3.getFileSource("MWSE\\mods\\UI Expansion\\main.lua") ~= nil
    return table.concat({
        "mwconsole: console commands, Tab completion, details of the selected object and the effect inspector.",
        "",
        "Status: " .. (config.enabled and "on" or "off (turn it on above)"),
        "UI Expansion console: " .. (uiexp and "found" or "not found (completion and the panel need it)"),
        string.format("Commands: %d (%d from other mods: %s)", n, #modList, #modList > 0 and table.concat(modList, ", ") or "none"),
        string.format("ID list: %s", index.built and string.format("%d IDs, built in %.0f ms", index.count, index.buildMs) or "not built yet"),
        config.userScripts.on and string.format("Developer scripts: ON (%d commands)", users) or "Developer scripts: off",
        "",
        "Credits: by MW Conflict Tools Team. Command API compatible with More Console Commands by JosephMcKean; ideas from Blue's "
            .. "Smart Console (Safebox), Easy Console Commands (TribalLu) and Selection Details (NullCascade). "
            .. "Links are on the Credits page.",
    }, "\n")
end

-- the Commands page's rows (suitelistpages): one per command, under the mod that adds it
local function commandRows()
    local rows = {}
    for _, e in ipairs(registry.list()) do
        local group = e.kind == "user" and "Your scripts (user)" or tostring(e.source or "mwconsole")
        local desc = (e.description and e.description ~= "") and (": " .. e.description) or ""
        rows[#rows + 1] = { group = group, line = tostring(e.name) .. desc, name = tostring(e.name) }
    end
    -- grouped by mod: the page starts a new header whenever the group changes, so rows of one mod must be together
    table.sort(rows, function(a, b)
        local ag, bg = a.group:lower(), b.group:lower()
        if ag ~= bg then return ag < bg end
        return a.name:lower() < b.name:lower()
    end)
    return rows
end

function mcm.build(main)
    local template = mwse.mcm.createTemplate({ name = "MW Suite: Console" })
    template.onClose = function() config.save() end          -- not saveOnClose: config holds functions
    local apply = function() if main then main.apply() end end

    local page = template:createSideBarPage({ label = "Settings" })
    page.sidebar:createInfo({ text = "", postCreate = function(self) self.elements.info.text = statusText() end })

    local general = page:createCategory("mwconsole")
    general:createOnOffButton({
        label = "Turn on mwconsole",
        description = "Master switch. Off: none of mwconsole's commands, keys, completion or panel do anything.",
        variable = mwse.mcm.createTableVariable({ id = "enabled", table = config }), callback = apply,
    })

    local cmds = page:createCategory("Commands")
    cmds:createOnOffButton({ label = "Mod commands in the lua console",
        description = "Turns on mwconsole's extra commands (money, coc, showeffects, ...) and those other mods add.",
        variable = var(config.commands, "on") })
    cmds:createOnOffButton({ label = "Also accept them in mwscript mode",
        description = "Lets mod commands run in mwscript mode too, but never overrides a real Morrowind command with the same name.",
        variable = var(config.commands, "inMwscript") })
    cmds:createOnOffButton({ label = "Open the console in lua mode",
        description = "Switches the console to lua mode the first time it opens. Ctrl+Left or Ctrl+Right switches mode any time.",
        variable = var(config.console, "startLua") })

    local comp = page:createCategory("Completion")
    comp:createOnOffButton({ label = "Tab completion",
        description = "Tab fills in commands and IDs; press it again to cycle, Shift+Tab to go back.",
        variable = var(config.complete, "on") })
    comp:createOnOffButton({ label = "Show suggestions while typing",
        description = "Shows the best matches under the input as you type. Turn off if the console feels slow.",
        variable = var(config.complete, "live") })
    comp:createSlider({ label = "Letters before suggesting",
        description = "How many letters you type before suggestions appear under the input.",
        min = 1, max = 5, step = 1, jump = 1, variable = var(config.complete, "minChars") })
    comp:createOnOffButton({ label = "Build the ID list at startup",
        description = "Makes the first console open instant, at the cost of a slightly longer game start.",
        variable = var(config.complete, "prebuild") })
    comp:createOnOffButton({ label = "Include dialogue topics",
        description = "Adds dialogue topics to the ID list (bigger, a little slower). Takes effect after Rebuild ID list.",
        variable = var(config.complete, "topics") })
    comp:createOnOffButton({ label = "Index objects created during play",
        description = "Adds objects that mods create while you play to the ID list.",
        variable = var(config.complete, "runtimeObjects") })
    comp:createButton({ buttonText = "Rebuild ID list", label = "ID list",
        description = "Builds the list of object, cell, faction and spell IDs again. Works at the main menu too.",
        callback = function()
            guard.run("rebuild the ID list", function()
                index.build(nil, { topics = config.complete.topics })
                tes3.messageBox(string.format("mwconsole: %d IDs in %.0f ms", index.count, index.buildMs))
            end)
        end })

    local sel = page:createCategory("Selection details")
    sel:createOnOffButton({ label = "Show details of the selected object",
        description = "Opens a panel next to the console with the selected object's files, owner, script values and more.",
        variable = var(config.panel, "on") })
    sel:createOnOffButton({ label = "Only while Ctrl is held",
        description = "Shows the panel only while you hold Ctrl with the console open.",
        variable = var(config.panel, "requireCtrl") })
    sel:createOnOffButton({ label = "Panel on the right side",
        description = "On: the panel sits on the right of the screen. Off: on the left.",
        variable = var(config.panel, "right") })
    sel:createSlider({ label = "Panel opacity (percent)",
        description = "How solid the panel's background is.",
        min = 30, max = 100, step = 5, jump = 10,
        variable = mwse.mcm.createVariable({
            get = function() return math.floor((config.panel.alpha or 0.85) * 100 + 0.5) end,
            set = function(_, v) config.panel.alpha = v / 100 end }) })
    sel:createOnOffButton({ label = "Scan visual effects on objects",
        description = "Lets the panel's effects button inspect stuck glows on non-living objects (doors, containers, lights).",
        variable = var(config.panel, "objectVfx") })

    sel:createKeyBinder({ label = "Selection details hotkey",
        description = "Press in game, or with the console open, to open the selection details window for the console selection, else what you are looking at, else yourself. Its Show Effects button opens the effect inspector. Default Alt+I. With the console open, a key with no Ctrl or Alt (other than F1-F12) is ignored so that typing still works.",
        variable = var(config.panel, "hotkey"), allowCombinations = true })
    sel:createButton({ buttonText = "Show my details now", label = "Selection details",
        description = "Opens the selection details window on your character. Needs a loaded game.",
        callback = function() guard.run("open the selection details", panel.openDetails, tes3.player) end })

    local eff = page:createCategory("Effect inspector")
    eff:createOnOffButton({ label = "List spells and abilities",
        description = "The inspector lists the target's spells, abilities, diseases and blight.",
        variable = var(config.effects, "showSpells") })
    eff:createOnOffButton({ label = "List enchanted equipment",
        description = "The inspector lists the target's equipped enchanted items.",
        variable = var(config.effects, "showEquipment") })
    eff:createOnOffButton({ label = "List leftover visual effects",
        description = "The inspector lists particle systems and scene nodes that look like magic visuals.",
        variable = var(config.effects, "showVFX") })
    eff:createTextField({ label = "Words that mark a visual-effect node",
        description = "Comma-separated. A scene node whose name contains one of these counts as a visual effect.",
        variable = var(config.effects, "vfxWords") })
    eff:createOnOffButton({ label = "Copy reports to the suite log",
        description = "Also writes the inspector's console lines to MWSE\\logs\\mwsuite.log.",
        variable = var(config.effects, "logToMWSE") })
    eff:createButton({ buttonText = "Inspect my character now", label = "Inspect",
        description = "Opens the effect inspector on your character. Needs a loaded game.",
        callback = function() guard.run("open the effect inspector", window.open, tes3.player) end })
    eff:createButton({ buttonText = "Remove my active magic effects", label = "Purge",
        description = "Immediately removes active magic effects from your character, including effects you wanted to keep. Requires a loaded game.",
        callback = function() guard.run("purge active effects", window.purge, tes3.player) end })

    local tog = page:createCategory("Console Macros")
    tog:createOnOffButton({ label = "Console Macros",
        description = "Turns on the console macro keys below: each runs a console command (ResetActors, ToggleCollision, ToggleMenus) or clears stuck combat without opening the console. They are not Morrowind's quick keys (the 1-9 item and spell slots), and they never fire while you're typing or in a menu.",
        variable = var(config.toggles, "on"), callback = function() toggles.update() end })
    for _, t in ipairs(toggles.LIST) do
        tog:createKeyBinder({ label = "Key: " .. t.label,
            description = "Unbound by default. When pressed (exact modifiers), " .. (t.what or ("runs " .. t.command)) .. ".",
            variable = var(config.toggles, t.key), allowCombinations = true,
            callback = function() toggles.update() end })
    end
    tog:createDropdown({ label = "Hold or press",
        description = "Press: flips it on and off. Hold: on only while the key is held (never gets out of sync). "
            .. "Typing tcl or tm by hand can make Press get out of step.",
        options = { { label = "Press", value = "press" }, { label = "Hold", value = "hold" } },
        variable = var(config.toggles, "style"), callback = function() toggles.update() end })

    local adv = page:createCategory("Advanced")
    adv:createOnOffButton({ label = "Use mwcompanions with follow",
        description = "follow tells you when mwcompanions counts the character as a companion.",
        variable = var(config.compat, "useMwcompanions") })
    adv:createOnOffButton({ label = "qqq uses mwexitguard's fast exit",
        description = "When mwexitguard is on, qqq ends the game the same quick way it does.",
        variable = var(config.compat, "useMwexitguard") })
    adv:createDropdown({ label = "Log level",
        description = "How much goes to MWSE\\logs\\mwconsole.log. Errors also leave one line in MWSE.log.",
        options = { { label = "Errors", value = "ERROR" }, { label = "Warnings", value = "WARN" },
                    { label = "Info", value = "INFO" }, { label = "Debug", value = "DEBUG" } },
        variable = var(config, "logLevel") })

    -- Developer page
    local dev = template:createSideBarPage({ label = "Developer" })
    dev.sidebar:createInfo({ label = "User scripts run Lua code", text = user.WARNING .. "\n\nScripts are kept in " .. store.BASE
        .. "\\user_commands.json and " .. store.SCRIPTS .. "\\. Add one below or use alias add <name> <lua>; "
        .. "alias list, alias show, alias rm and alias reload manage them." })
    local devCat = dev:createCategory("User script commands")
    local snippetParts = {}            -- the snippet fields and button: greyed out until user scripts are on
    local function off() return not config.userScripts.on end
    local function setSnippetsOn(on)
        for _, c in ipairs(snippetParts) do
            pcall(function()
                if on then c:enable() return end
                c:disable()
                local input = c.elements and c.elements.inputField
                if input then             -- disable() only greys a text field: stop it taking typing too
                    local function release(e)
                        e:unregister(tes3.uiEvent.mouseClick)
                        for _, child in ipairs(e.children or {}) do release(child) end
                    end
                    release(c.elements.border)
                    tes3ui.acquireTextInput(nil)
                end
            end)
        end
    end
    local scriptsToggle = devCat:createButton({
        label = "User script commands",
        description = "Lets you save short Lua snippets as console commands. Turning on asks you to confirm the warning first.",
        callback = function(self)
            local function refresh()
                pcall(function() self:setText(self:getText()) end)
                setSnippetsOn(config.userScripts.on)
            end
            if config.userScripts.on then
                guard.run("turn off user script commands", user.setOn, false)
                refresh()
            else
                user.confirmTurnOn(refresh)
            end
        end })
    scriptsToggle.getText = function()
        return config.userScripts.on and "On (turn off)" or "Off (turn on...)"
    end

    local draft = { name = "", code = "" }
    local editor = dev:createCategory("Add a Lua snippet")
    local function field(id, label, description)
        local f = editor:createTextField({ label = label, description = description, variable = var(draft, id),
            callback = function() end, checkDisabled = off,
            postCreate = function(self) self.elements.submitButton.visible = false end })
        snippetParts[#snippetParts + 1] = f
        return f
    end
    local nameField = field("name", "Command name", "Use 2 to 32 letters, digits or underscores.")
    local codeField = field("code", "Lua snippet", "Enter one line of Lua to run when you invoke the command.")
    draft.key = {}
    local KEY_HELP = "Unbound by default. When pressed (exact modifiers) in a loaded game, runs the snippet; never "
        .. "while you're typing or in a menu. What it prints shows as a message box."
    local formKey = editor:createKeyBinder({ label = "Key (optional)", description = KEY_HELP,
        variable = var(draft, "key"), allowCombinations = true, checkDisabled = off })
    snippetParts[#snippetParts + 1] = formKey
    snippetParts[#snippetParts + 1] = editor:createButton({ label = "Add snippet", buttonText = "Save snippet",
        description = "Saves and registers the snippet. Turn on user script commands above first: until then these "
            .. "fields are greyed out. Existing commands are kept.",
        checkDisabled = off,
        callback = function()
            guard.run("save user snippet", function()
                local name, code = nameField.elements.inputField, codeField.elements.inputField
                draft.name, draft.code = name.text, code.text
                local saved = user.addInline(function(message) tes3.messageBox({ message = message }) end,
                    draft.name, draft.code, nil, draft.key)
                if saved then
                    draft.name, draft.code, draft.key = "", "", {}
                    name.text, code.text = "", ""
                    pcall(function() formKey:setText(formKey:getText()) end)
                end
            end)
        end })

    -- keys for snippets already saved (listed as the menu was built: one added now got its key above)
    pcall(store.load)
    local names = {}
    for name in pairs(store.data.commands) do names[#names + 1] = name end
    table.sort(names)
    if #names > 0 then
        local keys = dev:createCategory("Snippet keys")
        for _, name in ipairs(names) do
            snippetParts[#snippetParts + 1] = keys:createKeyBinder({ label = "Key: " .. name, description = KEY_HELP,
                allowCombinations = true, checkDisabled = off,
                variable = mwse.mcm.createCustom({
                    getter = function() local e = store.get(name) return e and e.key or {} end,
                    setter = function(_, key)
                        if not user.setKey(name, key) then
                            tes3.messageBox("mwconsole: the key for " .. name .. " could not be saved.")
                        end
                    end,
                }) })
        end
    end
    devCat:createOnOffButton({ label = "Safe mode for scripts",
        description = "Blocks the riskiest functions (quit, run programs, delete or rename files, writing files outside MWSE\\config\\mwconsole) when a script calls them by their usual names. It guards against mistakes, not against a script written to get round it: a script can still reach the unblocked functions through _G. Run only scripts you trust. Turning this off shows a second warning.",
        variable = var(config.userScripts, "safeMode"),
        callback = function()
            if not config.userScripts.safeMode and not config.userScripts.unsafeWarned then
                config.userScripts.unsafeWarned = true
                tes3.messageBox("Safe mode is off: user scripts can now quit the game, run programs and delete or rename files. Turn it back on unless you need this.")
            elseif config.userScripts.safeMode then
                config.userScripts.unsafeWarned = false
            end
        end })
    devCat:createOnOffButton({ label = "Let scripts replace other commands",
        description = "Allows alias add <name> --override. Never applies to real Morrowind commands.",
        variable = var(config.userScripts, "allowOverride") })
    devCat:createSlider({ label = "Script step limit (millions)",
        description = "Stops each user script after this many million Lua instructions. Lower it to stop long-running scripts sooner.",
        min = 1, max = 100, step = 1, jump = 5, variable = var(config.userScripts, "maxInstructions") })
    devCat:createButton({ buttonText = "Reload scripts", label = "Reload",
        description = "Reads user_commands.json and the scripts folder again.",
        callback = function()
            guard.run("reload user scripts", function()
                local n = user.loadAll()
                tes3.messageBox(string.format("mwconsole: %d user command(s) loaded", n))
            end)
        end })

    local okList, listPages = pcall(require, "suitelistpages")
    if okList then
        listPages.createListPage(template, {
            label = "Commands",
            noun = "commands",
            fresh = true,                -- other mods add commands while the game runs
            read = function() return { rows = commandRows() } end,
            stamp = function() return "live" end,
            entries = function(data) return data.rows end,
            summary = function(_, total, nMods)
                return string.format("%d console command(s) from %d source(s), by the mod that adds them.", total, nMods)
            end,
            empty = "No commands yet (turn mwconsole on, then reopen this page).",
        })
    else
        mwse.log("[mwconsole] the Commands page is unavailable: %s", tostring(listPages))
    end

    -- Credits: the mods whose ideas mwconsole borrows (listed with their authors and pages)
    local CREDITS = {
        { mod = "More Console Commands", author = "JosephMcKean",
          idea = "The command API that other mods use to add console commands, and the set of everyday commands (money, coc, cure, levelup, spawn and the rest), reimplemented here.",
          url = "https://www.nexusmods.com/morrowind/mods/52500" },
        { mod = "Blue - Smart Console", author = "Safebox",
          idea = "Console suggestions and Tab completion that know what each command expects.",
          url = "https://www.nexusmods.com/morrowind/mods/53427" },
        { mod = "Easy Console Commands", author = "TribalLu",
          idea = "Keys for ResetActors, ToggleCollision and ToggleMenus.",
          url = "https://www.nexusmods.com/morrowind/mods/54855" },
        { mod = "Selection Details", author = "NullCascade",
          idea = "Details of the selected object (ID, source, mesh, textures, scripts, ownership, Lua data) shown beside the console.",
          url = "https://www.nexusmods.com/morrowind/mods/51095" },
        { mod = "mweffectinspector", author = "MW Conflict Tools Team",
          idea = "The effect inspector (showeffects, cleareffects and the in-game window), now part of mwconsole." },
    }
    local credits = template:createPage({ label = "Credits" })
    credits:createInfo({ text = "mwconsole is by MW Conflict Tools Team. It borrows ideas from the mods below. No code from the third-party mods is used. Each link opens the original mod's page; please support their authors." })
    for _, c in ipairs(CREDITS) do
        local cat = credits:createCategory(c.mod .. " - by " .. c.author)
        cat:createInfo({ text = c.idea })
        if c.url then cat:createHyperlink({ text = c.url, url = c.url }) end
    end

    template:register()
    return template
end

-- for tests and the MCM status line
mcm.statusText = statusText
mcm.commandRows = commandRows
mcm.console_ui = console_ui

return mcm
