"""mwdialog_crosscell.py - for --fix (Cell Fixes): outdoor references a later plugin put in another cell.

Two checks, both listed on every --fix; nothing is changed unless asked for:

  Moved by another plugin: an object or person that scripts or dialogue name, which a plugin other than its owner
  moves to another exterior cell with a moved-reference record (MVRF/CNDT). Once the game saves such a reference
  it can fail to find it again on load ("Unable to find referenced object ... in script ..."): Relyn Sarano, moved
  by Concept_Arts_plantations.esp (slot 396) from Arvel Plantation (2,-6) into Dren Plantation (2,-7), and Adondasi
  Sadalvel, moved by Vivec Striderport.ESP (slot 178) from Vivec (3,-9) to its strider port in (4,-9). The load
  order slot doesn't matter (one is past 255, one isn't). Ranked: HIGH when a script names it and it is the only
  outdoor reference of its object (scripts find it by its object ID), MEDIUM for one of the two, LOW otherwise.
  Two opt-in repairs, which can't both be used:
    --cross-cell-moves keeps it where the mod put it: the Cell Fixes patch deletes the moved reference (as a
      consistent move, MVRF/CNDT, to the same cell) and places an equal new reference of its own, with no move
      record, in the cell it was moved to. Scripts name it by object ID, so they find the new one; a reference
      that is simply in its own cell is what the game saves and loads without trouble. --all and --full include it.
      The new references are numbered 1, 2, 3... as the Construction Set numbers a plugin's own: numbered from
      0x700000 (2026-11-29, 12:51 build) the game rejected every one at startup ("Object reference ... missing in
      master file", in the cell it was moved to), while no plugin in a large load order numbers its own past 0x18efaa.
    --cross-cell-unmove cancels the move instead: the reference back in its source cell, without the MVRF, where
      its owner put it (or pulled just inside the cell).
  Both need a check in the game: that the reference is there once, and that a save made after it loads cleanly.

  Outside its cell: a reference a later plugin positions outside the exterior cell it is filed under, without a
  moved-reference record. Ones scripts or dialogue name are listed first. --cross-cell=clamp pulls the position
  back inside the cell (CLAMP_MARGIN in from the border; height and rotation kept) when it is at most CLAMP_REACH
  over; --cross-cell=move files it in the cell it stands in (MVRF/CNDT), as the CS does when a reference is dragged
  across a border. References parked at the world's origin (0, 0), which mods use to hide things, are left alone.

No plugin or script is changed: everything goes in the generated patch.
"""
import math
import os
import struct
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mwdialog_footing import _state  # noqa: E402

CELL_SIZE = 8192.0
CLAMP_MARGIN = 64.0           # a clamped reference ends up this far inside its cell
CLAMP_REACH = 1024.0          # further over than this, clamping would visibly move it: only --cross-cell=move
SLOT_LIMIT = 255              # an 8-bit master index; shown, not ranked on (Adondasi's mover is at slot 178)
NEW_FIRST = 1                 # --cross-cell-moves: the patch's own new references are numbered from here, as the CS does
ORIGIN_PARK = 1.0             # within this of (0, 0): parked out of the way on purpose


def grid_of(x, y):
    return (math.floor(x / CELL_SIZE), math.floor(y / CELL_SIZE))


def over_border(x, y, g):
    """How far (x, y) is outside exterior cell g, in units (0 inside)."""
    x0, y0 = g[0] * CELL_SIZE, g[1] * CELL_SIZE
    return max(x0 - x, x - (x0 + CELL_SIZE), y0 - y, y - (y0 + CELL_SIZE), 0.0)


def clamp_into(pos, g, margin=CLAMP_MARGIN):
    """pos (x, y, z, rx, ry, rz) pulled inside cell g, margin in from the border; z and rotation kept."""
    x0, y0 = g[0] * CELL_SIZE, g[1] * CELL_SIZE
    x = min(max(pos[0], x0 + margin), x0 + CELL_SIZE - margin)
    y = min(max(pos[1], y0 + margin), y0 + CELL_SIZE - margin)
    return (x, y) + tuple(pos[2:6])


def _sub(blk, name):
    return next((d for s, d in blk if s == name), None)


def _pos(blk):
    d = _sub(blk, "DATA")
    return struct.unpack_from("<6f", d) if d is not None and len(d) >= 24 else None


def _with_pos(blk, pos, moved_to=None):
    """A copy of blk without MVRF/CNDT, at pos; with moved_to, MVRF/CNDT to that grid in front (the FRMR's value
    is filled in by the patch writer)."""
    data = struct.pack("<6f", *pos)
    new = [[s, data + d[24:] if s == "DATA" and len(d) >= 24 else d] for s, d in blk if s not in ("MVRF", "CNDT")]
    if not any(s == "DATA" for s, _d in new):
        new.append(["DATA", data])
    if new[0][0] != "FRMR":
        new.insert(0, ["FRMR", b""])
    if moved_to is not None:
        new = [["MVRF", new[0][1]], ["CNDT", struct.pack("<ii", *moved_to)]] + new
    return new


def find_cross_cell(world, hist, namers, active, slot_of, patched=None):
    """(moved, outside), each a list of dicts sorted most serious first.
    hist: ref key -> [(plugin index, grid, group, block)] in load order (mwdialog_footing.ref_history).
    namers: object id -> sorted names of the scripts naming it ("dialogue" for dialogue results).
    active: script ids that run on their own (start scripts and scripts on objects).
    slot_of: plugin (lower) -> its 1-based load order slot.
    patched: what the patch already changes, cell key -> {ref key: ...}; those are left to that fix."""
    taken = {bk for refs in (patched or {}).values() for bk in refs}
    n = len(world.names)
    moved, outside, placed = [], [], Counter()
    for bk, vs in hist.items():
        vs = [v for v in vs if v[0] < n]          # the plugins as they are, not this patch
        if not vs or bk in taken:
            continue
        owner = bk[0]
        pos, _scale, oid, dele = _state([v[3] for v in vs])
        if dele or not pos or not oid:
            continue
        placed[oid] += 1
        last = vs[-1]
        lpi, lcell, lgrp, lblk = last
        mover = world.names[lpi]
        own_v = next((v for v in vs if world.names[v[0]] == owner), None)
        own_pos = _pos(own_v[3]) if own_v else None
        names = namers.get(oid, ())
        if lblk[0][0] == "MVRF":
            if mover == owner or not names:
                continue
            cndt = _sub(lblk, "CNDT")
            if cndt is None or len(cndt) < 8:
                continue
            to = struct.unpack_from("<ii", cndt)
            if to == tuple(lcell):
                continue
            slot = slot_of.get(mover, 0)
            runs = sorted(s for s in names if s in active)
            back = own_pos if own_pos and grid_of(own_pos[0], own_pos[1]) == tuple(lcell) else \
                clamp_into(pos, tuple(lcell))
            moved.append({"key": bk, "oid": oid, "owner": owner, "mover": mover, "slot": slot,
                          "src": tuple(lcell), "dst": to, "group": lgrp, "names": list(names), "pos": pos,
                          "active": runs, "parked": abs(pos[0]) <= ORIGIN_PARK and abs(pos[1]) <= ORIGIN_PARK,
                          "fix": _with_pos(lblk, back), "back": back, "block": lblk})
            continue
        if any(v[3][0][0] == "MVRF" for v in vs) or mover == owner:
            continue
        g = tuple(lcell)
        at = grid_of(pos[0], pos[1])
        if at == g:
            continue
        over = over_border(pos[0], pos[1], g)
        parked = abs(pos[0]) <= ORIGIN_PARK and abs(pos[1]) <= ORIGIN_PARK
        outside.append({"key": bk, "oid": oid, "owner": owner, "mover": mover, "slot": slot_of.get(mover, 0),
                        "src": g, "dst": at, "group": lgrp, "names": list(names), "over": over, "pos": pos,
                        "parked": parked, "owner_inside": bool(own_pos and grid_of(own_pos[0], own_pos[1]) == g),
                        "clamp": None if parked or over > CLAMP_REACH else _with_pos(lblk, clamp_into(pos, g)),
                        "move": None if parked else _with_pos(lblk, pos, at)})
    for r in moved:
        r["scripted"] = any(x != "dialogue" for x in r["names"])
        r["unique"] = placed[r["oid"]] == 1
        r["rank"] = r["scripted"] + r["unique"]
    moved.sort(key=lambda r: (-r["rank"], not r["active"], r["oid"]))
    outside.sort(key=lambda r: (not r["names"], r["parked"], -r["over"], r["oid"]))
    return moved, outside


def _ref(r):
    return f"{r['owner']} #{r['key'][1]:#x}"


def moved_line(r):
    tag = ("LOW", "MEDIUM", "HIGH")[min(r["rank"], 2)]
    why = ["a script names it" if r["scripted"] else "only dialogue names it",
           "its only outdoor reference" if r["unique"] else "one of several outdoor references of it"]
    if r["active"]:
        why.append("run by " + ", ".join(r["active"][:3]))
    if r["parked"]:
        why.append("parked at the world's origin: left")
    return (f"[{tag}] '{r['oid']}' ({_ref(r)}) moved by {r['mover']} (slot {r['slot']}) from "
            f"({r['src'][0]}, {r['src'][1]}) to ({r['dst'][0]}, {r['dst'][1]}) at ({r['pos'][0]:.0f}, "
            f"{r['pos'][1]:.0f}); named by " + ", ".join(r["names"][:5])
            + (f" and {len(r['names']) - 5} more" if len(r["names"]) > 5 else "") + f" [{'; '.join(why)}]")


def keep_moves(moved, own):
    """--cross-cell-moves: for each moved reference (not one parked at the origin), what the patch `own` (lower
    case) writes so it stays where the mod put it:
      (source cell key, group, ref key, block): the moved reference deleted, as a move to the same cell
      (target cell key, group, new ref key, block): an equal new reference of the patch's own there, no move record
    New references are numbered NEW_FIRST, NEW_FIRST + 1, ... in the order of the originals' (owner, number), as the
    Construction Set numbers a plugin's own (huge numbers make the game report them "missing in master file"). The
    patch has no other references of its own, so these can't clash; the same moves give the same numbers."""
    out = []
    keep = sorted((r for r in moved if not r["parked"]), key=lambda r: (r["key"][0], r["key"][1]))
    for idx, r in enumerate(keep, NEW_FIRST):
        gone = [["MVRF", b""], ["CNDT", struct.pack("<ii", *r["dst"])], ["FRMR", b""],
                ["NAME", r["oid"].encode("cp1252", "replace") + b"\0"], ["DELE", struct.pack("<I", 0)]]
        new = _with_pos(r["block"], r["pos"])
        out.append(((("e",) + r["src"], r["group"], r["key"], gone),
                    (("e",) + r["dst"], r["group"], (own, idx), new)))
    return out


def outside_line(r):
    tag = "WARN" if r["names"] else "INFO"
    note = ""
    if r["parked"]:
        note = " (parked at the world's origin, probably hidden on purpose: left)"
    elif r["clamp"] is None:
        note = f" (more than {CLAMP_REACH:.0f} over: only --cross-cell=move fixes it)"
    named = (" named by " + ", ".join(r["names"][:5])) if r["names"] else ""
    return (f"[{tag}] '{r['oid']}' ({_ref(r)}) in ({r['src'][0]}, {r['src'][1]}) is put by {r['mover']} at "
            f"({r['pos'][0]:.0f}, {r['pos'][1]:.0f}) in ({r['dst'][0]}, {r['dst'][1]}), {r['over']:.0f} over the "
            f"border{'' if r['owner_inside'] else ' (its owner had it outside too)'}{named}{note}")
