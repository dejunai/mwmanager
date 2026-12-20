"""Animated Dialogue camera patch: a close-up the ray test cuts to almost nothing keeps the player's view."""
import os
import subprocess

import pytest


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
SUITE = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite").replace("\\", "/")
pytestmark = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")

SCRIPT = r"""
package.path = SUITE .. "/?.lua;" .. SUITE .. "/?/init.lua;" .. package.path
package.preload["mwpluginpatches.config"] = function() return {} end
package.preload["suitelog"] = function() return { info = function() end } end
local V = {}
V.__index = V
local function vec(x) return setmetatable({ x = x }, V) end
V.__sub = function(a, b) return vec(a.x - b.x) end
function V:length() return math.abs(self.x) end
local patch = require("mwpluginpatches.patches.animatedDialogueCamera")
local hit   -- distance the fake ray test stops at
local animator = { startCameraPosition = vec(-500) }
animator.clampToGeometry = function(origin, target) return hit and vec(origin.x + hit) or target end
animator.computeTarget = function() animator.result = animator.clampToGeometry(vec(0), vec(80), {}) end
local clamp = animator.clampToGeometry
patch.wrap(animator)
animator.computeTarget()
assert(animator.result.x == 80, "clear: the preset spot")
hit = 50
animator.computeTarget()
assert(animator.result.x == 50, "shortened but still clear of the head")
hit = 5
animator.computeTarget()
assert(animator.result.x == -500, "cut into the head: the player's view")
assert(animator.clampToGeometry == clamp, "the clamp is restored")
animator.computeTarget = function() animator.result = animator.clampToGeometry(vec(0), vec(20), {}) end
patch.wrap(animator)
animator.computeTarget()
assert(animator.result.x == 5, "a preset that is meant to be close stays close")
animator.computeTarget = function(a, b) return a + b, "second" end
patch.wrap(animator)
local r1, r2 = animator.computeTarget(2, 3)
assert(r1 == 5 and r2 == "second", "computeTarget's results reach the caller")
print("ok")
"""


def test_blocked_close_up_keeps_the_player_view():
    script = "local SUITE = [[" + SUITE + "]]\n" + SCRIPT
    result = subprocess.run([LUAJIT, "-"], input=script, capture_output=True, text=True, cwd=ROOT)
    assert result.returncode == 0 and "ok" in result.stdout, result.stderr + result.stdout
