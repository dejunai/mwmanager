-- Animated Dialogue: the close-up camera is placed by a ray from the speaker's head toward the preset spot, and
-- stops short of whatever it hits. In a cramped room (hammocks, posts, other NPCs) that leaves it inside the
-- speaker's head. When the ray cuts a close-up of at least NEAR units down to less, the camera stays at the
-- player's own view and still turns to the speaker.
local config = require("mwpluginpatches.config")
local logInfo = require("suitelog").info
local this = {}

local NEAR = 35

function this.wrap(animator)
    local original = animator.computeTarget
    animator.computeTarget = function(...)
        local clamp = animator.clampToGeometry
        animator.clampToGeometry = function(origin, target, ignore)
            local result = clamp(origin, target, ignore)
            local start = animator.startCameraPosition
            if start and (target - origin):length() >= NEAR and (result - origin):length() < NEAR then return start end
            return result
        end
        local function finish(ok, ...)       -- the caller uses computeTarget's result
            animator.clampToGeometry = clamp
            if not ok then error((...), 0) end
            return ...
        end
        return finish(pcall(original, ...))
    end
end

function this.init()
    if not config.animatedDialogueCameraEnabled or not config.isAnimatedDialogueActive() then return end
    local ok, animator = pcall(require, "tauer.animated-dialogue.services.camera.animators.presetAnimator")
    if not ok or type(animator) ~= "table" or type(animator.computeTarget) ~= "function"
        or type(animator.clampToGeometry) ~= "function" then
        return
    end
    this.wrap(animator)
    logInfo("[mwpluginpatches] Animated Dialogue: the close-up camera no longer ends inside a blocked speaker.")
end

return this
