"""mwcollide.spread: a loose item that clips into an unrelated mod's object is moved a little onto the same surface,
clear of everything near it - and left where it is when it only touches, or when there is no such spot."""
import os
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
MODS = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite")

HARNESS = r"""
package.path = [[MODS\?.lua;]] .. package.path
local s = require("mwcollide.spread")
local function box(x0, y0, z0, x1, y1, z1) return { lo = { x = x0, y = y0, z = z0 }, hi = { x = x1, y = y1, z = z1 } } end
local function check(ok, what) if not ok then error(what, 2) end end
local table_top = function(x, y, zTop) if math.abs(x) <= 100 and math.abs(y) <= 100 then return 50 end return 0 end
local room = function() return true end
"""


def run(body):
    out = subprocess.run([LUAJIT, "-"], input=HARNESS.replace("MODS", MODS) + body + '\nprint("ok")\n',
                         capture_output=True, text=True, cwd=ROOT)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr


def test_overlap_share_touching_is_zero_and_inside_is_counted():
    run("""
    local helm = box(0, 0, 50, 10, 10, 60)
    check(s.overlapShare(helm, box(-20, -20, 0, 20, 20, 50)) == 0, "resting on top only touches")
    check(math.abs(s.overlapShare(helm, box(-20, -20, 0, 20, 20, 55)) - 0.5) < 1e-9, "half of it inside")
    check(s.overlapShare(helm, box(100, 100, 0, 120, 120, 50)) == 0, "apart")
    """)


def test_a_clipping_item_moves_away_from_the_other_onto_the_same_surface():
    run("""
    local helm = box(0, -5, 50, 10, 5, 60)          -- on the table, half inside the vase to its left
    local vase = box(-10, -10, 50, 5, 10, 80)
    local dx, dy, dz = s.findSpot(helm, vase, {}, table_top, room)
    check(dx and dx > 0, "moved to the right, away from the vase: " .. tostring(dx))
    check(math.abs(dy) < 1e-9 and math.abs(dz - 0.5) < 1e-9, "same surface, no sideways drift")
    check(s.overlapShare(s.shifted(helm, dx, dy, dz), vase) <= s.CLEAR_SHARE, "clear of the vase")
    check(math.sqrt(dx * dx + dy * dy) <= s.MAX_SHIFT, "within reach")
    """)


def test_it_never_drops_off_the_table_or_lands_on_something_else():
    run("""
    -- a narrow shelf (y within 6) with books packed along it: every spot is off the shelf or taken
    local shelf = function(x, y) if math.abs(y) <= 6 and math.abs(x) <= 200 then return 50 end return 0 end
    local item = box(0, -4, 50, 10, 4, 60)
    local other = box(-10, -6, 50, 5, 6, 80)
    local near = {}
    for x = -60, 80, 10 do if x ~= 0 and x ~= -10 then near[#near + 1] = box(x, -6, 50, x + 10, 6, 70) end end
    check(s.findSpot(item, other, near, shelf, room) == nil, "no clear spot on the shelf: stays")
    """)


def test_no_room_above_means_no_move():
    run("""
    local helm = box(0, -5, 50, 10, 5, 60)
    local vase = box(-10, -10, 50, 5, 10, 80)
    check(s.findSpot(helm, vase, {}, table_top, function() return false end) == nil, "a low shelf above everywhere")
    """)


def test_inside_a_huge_mostly_empty_box_is_not_clipping():
    run("""
    local bread = box(0, 0, 0, 10, 10, 10)
    check(s.clips(bread, box(-5, -5, -5, 15, 15, 15)), "inside a vase-sized box: clips")
    check(not s.clips(bread, box(-200, -5, -100, 200, 15, 100)), "inside a wall of ivy's box: not clipping")
    check(not s.clips(bread, box(9, 9, 9, 30, 30, 30)), "a corner touching: not clipping")
    """)


def test_mcm_lists_split_nudged_items_from_doubled_objects():
    run("""
    local data = { cells = {
        ["dark room"] = { { id = "Crate_01", pos = { 10, 20, 30 }, from = "A.esp" },
                          { id = "helm_01", pos = { 1, 2, 3 }, from = "A.esp" } },
        ["#1,2"] = { { id = "rock", pos = { 0, 0, 0 }, from = "B.esp" } } },
      spread = { ["dark room"] = { { id = "HELM_01", pos = { 1.2, 2.4, 2.6 }, from = "A.esp",
                                     near = "anvil", nearPos = { 0, 0, 0 }, nearFrom = "C.esp" } } } }
    local doubled, nudged = s.splitLists(data)
    check(#doubled["dark room"] == 1 and doubled["dark room"][1].id == "Crate_01", "the nudged helm left the doubled list")
    check(#doubled["#1,2"] == 1, "other cells kept")
    check(#nudged["dark room"] == 1 and nudged["dark room"][1].near == "anvil", "the helm is on the nudged list")
    local d2, n2 = s.splitLists({ cells = data.cells })
    check(#d2["dark room"] == 2 and next(n2) == nil, "no spread: everything stays doubled")
    """)
