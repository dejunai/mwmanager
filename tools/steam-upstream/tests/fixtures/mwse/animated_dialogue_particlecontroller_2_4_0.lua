---@class particleController : initializedService
local this = {}

---@class particleEntry
---@field reference tes3reference
---@field controllers niParticleSystemController[]

---@private
---@type settings
this.settings = nil

---@private
---@type eventRegistrar
this.eventRegistrar = nil

---@private
---@type particleResolver
this.particleResolver = nil

---@private
---@type particleAnimator
this.particleAnimator = nil

---@private
---@type eventHandlerGroups
this.eventHandlers = {
    lifetime = {},
    dialogue = {}
}

---@private
---@type dialogueState
this.dialogueState = nil

---@private
---@type particleEntry[]
this.entries = {}

---@private
---@type { [string]: fun(actor: tes3reference) }
this.resolveParticlesStrategies = nil

---@public
---@param services serviceCollection
---@return boolean,string|nil
function this.initialize(services)
    this.eventRegistrar             = services.eventRegistrar
    this.settings                   = services.settings
    this.particleResolver           = services.particleResolver
    this.particleAnimator           = services.particleAnimator

    local events                    = services.constants.events

    this.eventHandlers              = {
        lifetime = {
            [events.dialogueStarted] = this.onDialogueStarted,
            [events.dialogueEnded]   = this.onDialogueEnded,
        },
        dialogue = {
            [tes3.event.render] = this.onRender,
            [tes3.event.referenceDeactivated] = this.onReferenceInvalidated,
            [tes3.event.convertReferenceToItem] = this.onReferenceInvalidated,
        }
    }

    local effectModes               = services.constants.effectModes

    this.resolveParticlesStrategies = {
        [effectModes.actor] = this.resolveActorParticles,
        [effectModes.currentCell] = this.resolveCurrentCellParticles,
        [effectModes.activeCells] = this.resolveActiveCellsParticles
    }

    this.eventRegistrar.register(this.eventHandlers.lifetime)

    return true, nil
end

---@public
function this.uninitialize()
    this.eventRegistrar.unregister(this.eventHandlers.lifetime)
end

---@private
---@param e dialogueStartedEventData
function this.onDialogueStarted(e)
    if not this.settings.particlesEnabled then
        return
    end

    this.entries = {}
    this.dialogueState = e.dialogueState

    local resolve = this.resolveParticlesStrategies[this.settings.effectsMode]
    if resolve then
        resolve(e.dialogueState.actor)
    end

    if #this.entries == 0 then
        return
    end

    this.eventRegistrar.register(this.eventHandlers.dialogue)
end

---@private
function this.onDialogueEnded()
    this.eventRegistrar.unregister(this.eventHandlers.dialogue)
    this.entries = {}
    this.dialogueState = nil
end

---@private
---@param e referenceDeactivatedEventData|convertReferenceToItemEventData
function this.onReferenceInvalidated(e)
    for i = #this.entries, 1, -1 do
        if this.entries[i].reference == e.reference then
            table.remove(this.entries, i)
        end
    end
end

---@private
function this.onRender()
    if this.dialogueState.paused then
        return
    end

    local delta = tes3.worldController.deltaTime

    for i = 1, #this.entries do
        local entry = this.entries[i]
        if entry.reference.sceneNode then
            this.particleAnimator.update(entry.controllers, delta)
        end
    end
end

---@private
---@param reference tes3reference
function this.addEntry(reference)
    local controllers = this.particleResolver.resolve(reference.sceneNode --[[@as niNode]])
    if #controllers == 0 then
        return
    end

    this.entries[#this.entries + 1] = {
        reference = reference,
        controllers = controllers
    }
end

---@private
---@param actor tes3reference
function this.resolveActorParticles(actor)
    this.addEntry(actor)
end

---@private
---@param actor tes3reference
function this.resolveCurrentCellParticles(actor)
    this.resolveCellParticles(actor, actor.cell)
end

---@private
---@param actor tes3reference
function this.resolveActiveCellsParticles(actor)
    for _, cell in ipairs(tes3.getActiveCells()) do
        this.resolveCellParticles(actor, cell)
    end
end

---@private
---@param actor tes3reference
---@param cell tes3cell?
function this.resolveCellParticles(actor, cell)
    if not cell then
        return
    end

    local origin = actor.position
    local maxDist = this.settings.effectsCellDistance

    for ref in cell:iterateReferences(nil, false) do
        if ref.position:distance(origin) <= maxDist then
            this.addEntry(ref)
        end
    end
end

return this
