--[[
    suitescript - safe access to a reference's mwscript variables (credit: MW Conflict Tools Team).

    ref.context reads through the engine. For a reference whose script instance isn't attached yet (an actor another
    mod is cloning or still setting up, as Immersive Travel does when it seats a passenger), the engine dereferences
    a null script and Morrowind crashes (ScriptRecord::getLocalVarByName). pcall can't catch that, so the script
    instance is checked first, as mwcompanions does. It is not a mod of its own (no main.lua): the suite root
    main.lua puts this folder on package.path.
]]

local M = {}

--- The reference's script context, or nil when it has no script instance with variables attached.
function M.context(ref)
    local vars = ref and ref.attachments and ref.attachments.variables
    if not (vars and vars.script and vars.scriptVariables) then return nil end
    return ref.context
end

return M
