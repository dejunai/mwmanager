local logInfo = require("suitelog").info
-- ST Alchemy (Stuporstar / Publicola) uses Dynamic Object Replacer (GOOGLEPOX)
-- to turn hanging moss and spider-web statics into ingredient containers.
-- The rate is hardcoded in Data Files\MWSE\mods\_OR_\_OR_STAlchemy.lua (0.25,
-- or 0.5 / 0.75 if that pack is installed). Those files are not edited.
-- After DOR merges its tables, replaceChance is set to 1 for flora_bc_moss_01
-- through flora_bc_moss_21, furn_web00 and furn_web10. Kelp, coal piles and
-- burnt ashtrees keep the pack's usual chance. DOR writes
-- ref.data.GPDOR.attemptedReplace on first activation and never rolls again,
-- so a referenceActivated handler (priority 10, before DOR's default 0) clears
-- that flag when actuallyReplaced is not set, and those already-seen statics
-- are rolled at 100% too. Loaders are wrapped at start, and chances are also
-- applied on a late initialized handler and lazily before the first
-- activation, so this does not depend on DOR's initialized order. If DOR or
-- the ST Alchemy table is missing, nothing is registered. By MW Conflict Tools Team.

local config = require("mwpluginpatches.config")

local this = {}
local active = false

this.PRIO_BEFORE = 10
this.PRIO_AFTER_INIT = -100
this.DOR_REQUIRE = "DOR.GPObjectReplacer"

local TARGETS = {}
for i = 1, 21 do
    TARGETS[string.format("flora_bc_moss_%02d", i)] = true
end
TARGETS["furn_web00"] = true
TARGETS["furn_web10"] = true
this.TARGETS = TARGETS

function this.isTargetId(id)
    if type(id) ~= "string" then return false end
    return TARGETS[id:lower()] == true
end

function this.refId(ref)
    if ref == nil then return nil end
    local base = ref.baseObject or ref.object
    local id = base and base.id
    if type(id) == "string" then return id end
    return nil
end

function this.activeNow()
    return active == true
        and config.enabled == true
        and config.stAlchemyMossWebsEnabled == true
end

function this.loadDor()
    local ok, OR = pcall(require, this.DOR_REQUIRE)
    if ok and type(OR) == "table" then
        this.OR = OR
        return OR
    end
    this.OR = nil
    return nil
end

function this.applyChances(OR)
    OR = OR or this.OR
    if type(OR) ~= "table" or type(OR.mergedObjects) ~= "table" then return 0 end
    local n = 0
    for _, obj in pairs(OR.mergedObjects) do
        if this.isTargetId(obj.oldObject) and type(obj.newObjects) == "table" then
            for _, newObj in pairs(obj.newObjects) do
                if type(newObj) == "table" and newObj.replaceChance ~= 1 then
                    newObj.replaceChance = 1
                    n = n + 1
                end
            end
        end
    end
    return n
end

function this.wrapLoaders(OR)
    if this.wrapped or type(OR) ~= "table" then return false end
    for _, name in ipairs({ "mergeReplacers", "loadORFiles", "loadORFile" }) do
        local orig = OR[name]
        if type(orig) == "function" then
            OR[name] = function(...)
                local r = orig(...)
                this.applyChances(OR)
                return r
            end
        end
    end
    this.wrapped = true
    return true
end

function this.clearAttemptIfUnreplaced(ref)
    if not this.isTargetId(this.refId(ref)) then return false end
    local data = ref.data
    if type(data) ~= "table" then return false end
    local gpdor = data.GPDOR
    if type(gpdor) ~= "table" then return false end
    if gpdor.actuallyReplaced then return false end
    if not gpdor.attemptedReplace then return false end
    gpdor.attemptedReplace = false
    return true
end

function this.onReferenceActivated(e)
    if not this.activeNow() then return end
    -- the loaders and initialized set the chances; here only a moss or web reference re-checks them (DOR's table
    -- walked for every reference of every cell was a hitch on each cell change)
    if not this.isTargetId(this.refId(e and e.reference)) then return end
    this.applyChances(this.OR)
    this.clearAttemptIfUnreplaced(e and e.reference)
end

function this.onInitialized()
    if not this.activeNow() then return end
    this.applyChances(this.OR)
end

function this.init()
    if active then return true end
    if not (config.enabled and config.stAlchemyMossWebsEnabled and config.isStAlchemyDorInstalled()) then
        return false
    end
    local OR = this.loadDor()
    if not OR then return false end
    this.wrapLoaders(OR)
    this.applyChances(OR)
    if type(event) ~= "table" or type(event.register) ~= "function" then return false end
    local ev = (tes3 and tes3.event) or {}
    event.register(ev.referenceActivated or "referenceActivated", this.onReferenceActivated, { priority = this.PRIO_BEFORE })
    event.register(ev.initialized or "initialized", this.onInitialized, { priority = this.PRIO_AFTER_INIT })
    active = true
    logInfo("[mwpluginpatches] ST Alchemy: hanging moss and spider webs always become ingredients. ST Alchemy's and Dynamic Object Replacer's files are not edited.")
    return true
end

return this
