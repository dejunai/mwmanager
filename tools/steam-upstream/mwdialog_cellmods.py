"""mwdialog_cellmods.py - what --cell-conflicts hands to the MWSE mods: doubled objects for mwcollide
(mwcollide_data.json), loose items that could float for mwfloatfix (mwfloatfix_data.json) and objects stranded
by a rebuilt interior for mwstranded (mwstranded_data.json).
"""
from collections import defaultdict
import hashlib
import inspect
import json
import math
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mwdialog_text as MT  # noqa: E402
import mwdialog_ourplugins as OUR  # noqa: E402
from mwdialog_tes3 import (  # noqa: E402
    FormatError, ITEM_TAGS, cstr, first_sub, iter_records, read_plugin_bytes)
from mwdialog_records import height_at, land_heights  # noqa: E402
import mwdialog_paths as MP  # noqa: E402
print = MT.printer()  # noqa: A001

COLLIDE_DATA = "mwcollide_data.json"           # Data Files\MWSE\config\, read by the mwcollide MWSE mod

COLLIDE_RADIUS = 64.0                           # the same object (the same id) this close: "the same thing in the same spot"

# A different object counts as the same thing only on strong evidence, and only of the same record type (a static
# never doubles a light, armor never an activator or a person). Measured on a 1000-plugin load order: of the 106
# different-id pairs that share a model within 64 units, 95 sit within 4 units at the same turn and scale (a mod's
# renamed copy of the same thing), the next is 19 units off; of those that don't share a model, the deliberate
# swaps (a tree for a tree) sit at the very same spot, turn and scale, and the rest are neighbours anything from
# 1 to 64 units away (a lantern on a shelf, a helm beside an anvil).
COLLIDE_SWAP_RADIUS = 8.0                       # the same model (or model file) under another id: this close...
COLLIDE_SWAP_TURN = 5.0                         # ...turned no more than this many degrees on any axis...
COLLIDE_SWAP_SCALE = 1.05                       # ...and no more than this much bigger or smaller
COLLIDE_EXACT_RADIUS = 1.0                      # another model of the same kind put exactly where it was (an in-place
COLLIDE_EXACT_TURN = 1.0                        # swap): this close, this turn and scale - and never a piece of
COLLIDE_EXACT_SCALE = 1.01                      # the land or a building (parts of one big thing share a pivot)

COLLIDE_STRUCTURE_RE = re.compile(r"cliff|rock|terrain|mountain|menhir|^ex_|\\ex_|_ex_|^in_|\\in_|_in_|wall|floor|"
                                  r"ceil|stair|ramp|bridge|dock|pier|plat|tower|house|shack|hut|tent|road|path|"
                                  r"ground|cave|mine|ruin|shrine|temple|canton|fence|gate|arch|pillar|column|"
                                  r"beam|roof|window|land|isle|island|snow_?drift|dune|mud|lava", re.I)

COLLIDE_SKIP_TAGS = {"NPC_", "CREA", "LEVC", "DOOR", "CONT"}   # never hidden: people, creatures, doors (each


def write_collide_data(args, order, new_objs, labels, pos, name_of, deps, cells_of):
    """For the mwcollide MWSE mod (interiors, and exterior cells keyed "#x,y"): objects that two plugins which don't know
    about each other both put in the same spot - the same object within 64 units, the same model under another id
    within --collide-radius (default 8) at the same turn and scale, or another object of the same kind put exactly
    where the other was (doubled_objects). The earlier plugin's copy is listed, to be hidden as the cell loads; the
    later plugin's stays. Pairs a patch covers (a plugin with both as masters that has a record for the cell) are
    left alone, and so are people, creatures, doors, containers and anything with a script."""
    data_dir = os.path.abspath(args.data_dir)
    cells, count = {}, 0

    def cell_name(key):
        return (labels.get(key) or key[1]).lower() if key[0] == "i" else f"#{key[1]},{key[2]}"
    doubled = doubled_objects(args, order, new_objs, pos, name_of, deps, cells_of)
    for key, hide in doubled.items():
        cells[cell_name(key)] = [
            {"id": v[0], "pos": [k[1], k[2], k[3]], "from": v[1], "kept": v[2], "keptObject": v[3]}
            for k, v in sorted(hide.items())]
        count += len(hide)
    # unrelated objects that may clip: the item, and what it may clip (mwcollide moves the item only if they do)
    spread = {cell_name(key): [{"id": mv[0], "pos": list(mv[1:4]), "from": mv[4],
                                "near": ot[0], "nearPos": list(ot[1:4]), "nearFrom": ot[4]} for mv, ot in pairs]
              for key, pairs in overlap_objects(order, new_objs, pos, name_of, deps, cells_of, doubled).items()}
    n_spread = sum(len(v) for v in spread.values())
    out_dir = os.path.join(data_dir, "MWSE", "config")
    os.makedirs(out_dir, exist_ok=True)
    payload = {"version": 3, "generated": time.strftime("%Y-%m-%d %H:%M:%S"), "radius": COLLIDE_RADIUS,
               "count": count, "cells": cells, "spreadCount": n_spread, "spread": spread}
    tmp = os.path.join(out_dir, COLLIDE_DATA + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    os.replace(tmp, os.path.join(out_dir, COLLIDE_DATA))
    print(f"  mwcollide data: {count} doubled object(s) in {len(cells)} cell(s) for the game to hide, {n_spread} "
          f"item(s) beside an unrelated mod's object to move aside if they clip "
          f"(MWSE\\config\\{COLLIDE_DATA})")
    return count


FLOAT_DATA = "mwfloatfix_data.json"            # Data Files\MWSE\config\, read by the mwfloatfix MWSE mod

FLOAT_ITEM_TAGS = {"MISC", "BOOK", "INGR", "ALCH", "WEAP", "AMMO", "ARMO", "CLOT", "APPA", "LOCK", "PROB", "REPA"}

FLOAT_SUPPORT_TAGS = {"STAT", "CONT", "ACTI"}  # what an item can rest on (Morrowind's furniture is statics)

FLOAT_TOLERANCE = 4.0                          # mwfloatfix's default: a gap up to this still rests

# shortcut: no NIF bounds, so "on it" is within this many units across (times its scale) and from FLOAT_BELOW to
# FLOAT_ABOVE over its origin; reading each mesh's bounding box would make this exact
FLOAT_REACH, FLOAT_BELOW, FLOAT_ABOVE = 128.0, -32.0, 256.0

FLOAT_ON_LAND = 32.0                           # an item at most this far above the land it was placed on rests on it

# a support deleted while an equal one (the same object or model, scale and height) stands at most this far across
# from it still holds the item up: the copy a doubled-object deletion keeps, or a mod's own re-placed copy
# (Repopulated Morrowind's barstools: 5 to 14 units off)
FLOAT_SAME_SPOT = 16.0


def _still_like(sid, seen, standing, x, y, z, model_of, tol):
    """A support the item stood on was deleted, but an equal one (the same object or model, the same scale and height,
    within FLOAT_SAME_SPOT: the copy a doubled-object deletion keeps) is still there, under the item."""
    sx, sy, sz = seen[3]
    model = model_of.get(sid.lower(), "")
    gx, gy = int(sx // FLOAT_REACH), int(sy // FLOAT_REACH)
    for oid, fin in (s for dx in (-1, 0, 1) for dy in (-1, 0, 1) for s in standing.get((gx + dx, gy + dy), ())):
        if oid.lower() != sid.lower() and not _same_model(model, model_of.get(oid.lower(), "")):
            continue
        fx, fy, fz = fin[3]
        if (fx - sx) ** 2 + (fy - sy) ** 2 > FLOAT_SAME_SPOT * FLOAT_SAME_SPOT or abs(fz - sz) > tol \
                or abs(fin[4] - seen[4]) > 0.01:
            continue
        reach = min(FLOAT_REACH * max(fin[4], 0.1), 2 * FLOAT_REACH)
        if (x - fx) ** 2 + (y - fy) ** 2 <= reach * reach and FLOAT_BELOW <= z - fz <= FLOAT_ABOVE:
            return True
    return False


def float_items(ref_hist, land_v, deps, tag_of, tol=FLOAT_TOLERANCE, ours=frozenset(), esm_only=frozenset(),
                model_of=None, item_tags=FLOAT_ITEM_TAGS):
    """What write_float_data lists: cell key ("name" / "#x,y") -> {(id, x, y, z): (plugin, why)} for loose items
    whose final version sits on something changed by a plugin the item's plugin doesn't know about: a static,
    container or activator within reach below it moved, rescaled or deleted, or, outside, the land under it
    lowered by more than tol. (A replacer's new mesh isn't counted: without NIF bounds nearly every piece of
    furniture would count.) ref_hist: cell key -> ref ->
    [(plugin index, plugin, object, (x, y, z) or None, scale, deleted)]; land_v: grid -> [(plugin index,
    plugin, VHGT)].
    ours: this tool's own patches (Cell Fixes, the auto-merge, ...). Their versions are the final word on where a
    thing is or whether it is gone, but they "know" every plugin, so an item whose last version is one of them is
    judged by what its real author knew (the last version not from `ours`); an item only `ours` ever placed (an
    auto-merged plugin's) is judged against the .esm files alone (`esm_only`).
    What rests is judged by movement, not position: the item is looked for on what was under it where its author
    put it, and a support (or the land) counts as gone from under it only when it moved differently from the item
    itself - an item a patch carried along with its support, or one on land raised or lowered with it, still rests.
    A deleted support doesn't count while an equal one (the same object or model, scale and height: the copy a
    doubled-object deletion keeps) is still under the item. model_of: object id -> model, for that.
    item_tags: the record types judged (default the loose items); a static judged as an item is still a support for
    the others, never for itself."""
    model_of = model_of or {}
    lands = {g: sorted(v, key=lambda t: t[0]) for g, v in land_v.items() if len(v) > 1}
    heights = {}

    def height(g, i, x, y):
        if (g, i) not in heights:
            heights[(g, i)] = land_heights(lands[g][i][2])
        return height_at(heights[(g, i)], g, x, y)

    found = defaultdict(dict)
    for key, refs in ref_hist.items():
        items, grid, standing = [], defaultdict(list), defaultdict(list)
        for vs in refs.values():
            vs.sort(key=lambda t: t[0])
            oid = next((v[2] for v in vs if v[2]), "")
            tag = tag_of.get(oid.lower())
            if tag in item_tags:
                if not vs[-1][5] and vs[-1][3]:
                    items.append((oid, vs[-1], vs))
            if tag in FLOAT_SUPPORT_TAGS:
                fin = vs[-1]
                if not fin[5] and fin[3]:          # what stands there in the end, for _still_like
                    standing[(int(fin[3][0] // FLOAT_REACH), int(fin[3][1] // FLOAT_REACH))].append((oid, fin))
                if len(vs) > 1:
                    for v in vs:                   # filed under every spot it was ever at
                        if v[3]:
                            grid[(int(v[3][0] // FLOAT_REACH), int(v[3][1] // FLOAT_REACH))].append((oid, vs))
        if not items:
            continue
        for oid, last, ivs in items:
            author = next((v for v in reversed(ivs) if v[1] not in ours), None)
            known = (deps(author[1]) | {author[1]}) if author else set(esm_only)
            x, y, z = last[3]
            ax, ay, az = author[3] if author and author[3] else last[3]     # where its author put it
            moved = (x - ax, y - ay, z - az)          # what a patch did to it since (carried, put down)
            why, looked = None, set()
            gx, gy = int(ax // FLOAT_REACH), int(ay // FLOAT_REACH)
            for sid, vs in (s for dx in (-2, -1, 0, 1, 2) for dy in (-2, -1, 0, 1, 2) for s in grid.get((gx + dx, gy + dy), ())):
                if id(vs) in looked or vs is ivs:
                    continue
                looked.add(id(vs))
                seen = next((v for v in reversed(vs) if v[1] in known), None)
                if seen is None or seen[5] or not seen[3]:
                    continue                       # not there when the item was put down
                sx, sy, sz = seen[3]
                reach = min(FLOAT_REACH * max(seen[4], 0.1), 2 * FLOAT_REACH)
                if (ax - sx) ** 2 + (ay - sy) ** 2 > reach * reach or not FLOAT_BELOW <= az - sz <= FLOAT_ABOVE:
                    continue
                fin = vs[-1]
                if fin[1] == seen[1]:
                    continue
                if fin[5] or not fin[3]:
                    if _still_like(sid, seen, standing, x, y, z, model_of, tol):
                        continue                   # the doubled copy that stays holds it up
                    why = f"{sid} deleted by {fin[1]}"
                    break
                if abs(fin[4] - seen[4]) > 0.01 or \
                        max(abs((a - b) - m) for a, b, m in zip(fin[3], seen[3], moved)) > tol:
                    if abs(fin[4] - seen[4]) > 0.01 or max(abs(a - b) for a, b in zip(fin[3], seen[3])) > tol:
                        why = f"{sid} moved by {fin[1]}"
                    else:                          # the support stayed; the item was moved off it
                        why = f"moved off {sid} by {last[1]}"
                    break
            if why is None and key[0] == "e":
                g = (int(math.floor(x / 8192)), int(math.floor(y / 8192)))
                lv = lands.get(g)
                si = next((i for i in range(len(lv) - 1, -1, -1) if lv[i][1] in known), None) if lv else None
                if si is not None and si != len(lv) - 1 and g == (int(math.floor(ax / 8192)), int(math.floor(ay / 8192))):
                    was, now = height(g, si, ax, ay), height(g, len(lv) - 1, x, y)
                    if was is not None and now is not None and az - was <= FLOAT_ON_LAND \
                            and (z - now) - (az - was) > tol:
                        why = f"land lowered {(z - now) - (az - was):.0f} by {lv[-1][1]}"
            if why:
                ck = key[1] if key[0] == "i" else f"#{int(math.floor(x / 8192))},{int(math.floor(y / 8192))}"
                found[ck][(oid, int(math.floor(x + 0.5)), int(math.floor(y + 0.5)), int(math.floor(z + 0.5)))] = \
                    ((author or last)[1], why)
    return found

# the patch whose contents the MWSE side hashes too: the last word on what is where (mwdialog_state.CELL_WINNER_PATCH)
HASHED_SOURCES = frozenset({OUR.CELL_WINNER_PATCH.lower()})


def fnv1a_file(path):
    """FNV-1a (32 bit) of a file as eight hex digits: the sum mwfloatfix (LuaJIT, no hashlib) works out the same way."""
    h = 0x811C9DC5
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1 << 20)
            if not chunk:
                break
            for b in chunk:
                h = ((h ^ b) * 0x01000193) & 0xFFFFFFFF
    return f"{h:08x}"


def patch_sources(data_dir, names):
    """{file name: {"size"[, "fnv1a"]}} of the generated patches the data was built against, so the MWSE side can tell
    when one was rebuilt (or removed) after the data was written and stop trusting the list. Not the file time:
    --fix sets its plugins' dates to fix the load order, so a date never says which build a file is. Cell Fixes (the
    last word on what is where) also gets a content hash: a rebuild can come out the same size."""
    out = {}
    for n in names:
        path = os.path.join(data_dir, n)
        try:
            st = os.stat(path)
        except OSError:
            continue
        out[n] = {"size": st.st_size}
        if n.lower() in HASHED_SOURCES:
            try:
                out[n]["fnv1a"] = fnv1a_file(path)
            except OSError:
                pass
    return out


FLOAT_SETTLED_FILE = "mwdialog_float_settled.json"   # --fix: the outdoor items Cell Fixes put down or found resting


def write_float_settled(game_dir, patch_path, settled):
    """--fix, right after writing Cell Fixes: the outdoor items its floating-items pass put down or found resting
    after all ((cell "#x,y", id, x, y, z) where each is now), stamped with the patch's size and FNV-1a so a rebuilt
    or replaced patch makes the list void."""
    path = MP.state_path(game_dir, FLOAT_SETTLED_FILE)
    payload = {"patch": os.path.basename(patch_path), "size": os.path.getsize(patch_path),
               "fnv1a": fnv1a_file(patch_path), "items": sorted({tuple(s) for s in settled})}
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False)
    os.replace(tmp, path)


def read_float_settled(game_dir, data_dir, sources=None):
    """The items write_float_settled listed, as {(cell, id lower, x, y, z)} - empty unless the patch it was written
    for is still the one in Data Files (same size and FNV-1a). sources: patch_sources' result, to reuse its hashes."""
    try:
        with open(MP.state_path(game_dir, FLOAT_SETTLED_FILE), encoding="utf-8") as f:
            saved = json.load(f)
        name = saved["patch"]
        now = (sources or {}).get(name) or {}
        if "fnv1a" not in now:
            path = os.path.join(data_dir, name)
            now = {"size": os.path.getsize(path), "fnv1a": fnv1a_file(path)}
        if now.get("size") != saved.get("size") or now.get("fnv1a") != saved.get("fnv1a"):
            return set()
        return {(str(c), str(i).lower(), int(x), int(y), int(z)) for c, i, x, y, z in saved["items"]}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return set()


def write_float_data(args, order, ref_hist, land_v, labels, name_of, deps, ours=(), ours_names=()):
    """For the mwfloatfix MWSE mod: the loose items that could float (float_items), so it checks only those.
    Outdoor items --fix's floating-items pass already put down or found resting (read_float_settled) are left out:
    the game only gets what that pass left as it was.
    ours / ours_names: this tool's patches that were read as history (lower-case / as on disk)."""
    data_dir = os.path.abspath(args.data_dir)
    tag_of, model_of, _scripted = object_info(order)
    esm_only = {n.lower() for n, _p in order if n.lower().endswith(".esm")}
    found = float_items(ref_hist, land_v, deps, tag_of, ours=frozenset(ours), esm_only=frozenset(esm_only),
                        model_of=model_of)
    sources = patch_sources(data_dir, ours_names)
    settled = read_float_settled(os.path.dirname(data_dir), data_dir, sources) if ours_names else set()
    cells, count = {}, 0
    for ck, hits in sorted(found.items()):
        if settled and ck.startswith("#"):
            hits = {k: v for k, v in hits.items() if (ck, k[0].lower(), k[1], k[2], k[3]) not in settled}
            if not hits:
                continue
        name = ck if ck.startswith("#") else (labels.get(("i", ck)) or ck).lower()
        cells[name] = [{"id": k[0], "pos": [k[1], k[2], k[3]], "from": name_of.get(v[0], v[0]), "why": v[1]}
                       for k, v in sorted(hits.items())]
        count += len(hits)
    out_dir = os.path.join(data_dir, "MWSE", "config")
    os.makedirs(out_dir, exist_ok=True)
    payload = {"version": 1, "generated": time.strftime("%Y-%m-%d %H:%M:%S"), "count": count, "cells": cells,
               "sources": sources}
    tmp = os.path.join(out_dir, FLOAT_DATA + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    os.replace(tmp, os.path.join(out_dir, FLOAT_DATA))
    print(f"  mwfloatfix data: {count} loose item(s) that could float in {len(cells)} of {len(ref_hist)} cell(s) "
          f"for the game to check (MWSE\\config\\{FLOAT_DATA})")
    return count


def _turn_apart(o, q):
    """The most two references' rotations differ on any axis, in degrees (0 when either has none)."""
    ro, rq = (o[6] if len(o) > 6 else None), (q[6] if len(q) > 6 else None)
    if not ro or not rq:
        return 0.0
    most = 0.0
    for x, y in zip(ro, rq):
        d = abs(x - y) % (2 * math.pi)
        most = max(most, math.degrees(min(d, 2 * math.pi - d)))
    return most


def _scale_apart(o, q):
    """How many times bigger the larger of two references is (1.0: the same scale)."""
    so, sq = (o[7] if len(o) > 7 else 1.0) or 1.0, (q[7] if len(q) > 7 else 1.0) or 1.0
    lo = min(abs(so), abs(sq))
    return max(abs(so), abs(sq)) / lo if lo > 1e-6 else float("inf")


def _same_model(ma, mb):
    """The same model: the same path, or the same file in another folder (a mod's own copy of the mesh)."""
    if not ma or not mb:
        return False
    ma, mb = ma.lower().replace("/", "\\"), mb.lower().replace("/", "\\")
    return ma == mb or ma.rsplit("\\", 1)[-1] == mb.rsplit("\\", 1)[-1]


def double_rank(o, q, d2, tag_of, model_of, swap_radius=COLLIDE_SWAP_RADIUS):
    """Whether the later plugin's reference q is the earlier one's o placed again (d2: their distance, squared):
    None, or how sure - lower is surer: (0, ...) the same object, (1, ...) the same model under another id,
    (2, ...) another object of the same kind put exactly where o was. Record types and models come from the
    loaded plugins (object_info), never from the ids' names."""
    oid, qid = o[0].lower(), q[0].lower()
    turn = _turn_apart(o, q)
    if oid == qid:
        return (0, d2, turn) if d2 <= COLLIDE_RADIUS * COLLIDE_RADIUS else None
    if swap_radius <= 0:
        return None
    tag = tag_of.get(oid)
    if not tag or tag != tag_of.get(qid) or tag in COLLIDE_SKIP_TAGS or tag in ("LEVC", "LEVI"):
        return None                     # never across record types, and never people, doors or containers
    mo, mq = model_of.get(oid, ""), model_of.get(qid, "")
    if INVISIBLE_RE.search(qid) or "marker" in mq:
        return None
    scale = _scale_apart(o, q)
    if _same_model(mo, mq):
        if d2 <= swap_radius * swap_radius and turn <= COLLIDE_SWAP_TURN and scale <= COLLIDE_SWAP_SCALE:
            return (1, d2, turn)
        return None
    if COLLIDE_STRUCTURE_RE.search(oid) or COLLIDE_STRUCTURE_RE.search(mo):
        return None                     # a piece of the land or a building: parts of one big thing share a pivot
    if d2 <= COLLIDE_EXACT_RADIUS * COLLIDE_EXACT_RADIUS and turn <= COLLIDE_EXACT_TURN \
            and scale <= COLLIDE_EXACT_SCALE:
        return (2, d2, turn)
    return None


def _cross_plugin_pairs(new_objs, pos, deps, cells_of, reach, candidate):
    """For each cell two or more plugins add to: (cell key, {plugin: refs}, [(a, index in a, a's ref, b, index in b,
    b's ref, distance squared)]) - every a ref passing candidate() with every b ref within reach of it, where a
    loads before b, neither plugin has the other as a master, and no third plugin with both as masters has a
    record for the cell (a patch for both decides it)."""
    have_cell = defaultdict(list)                  # cell -> the plugins with a record for it (any could be a patch)
    for pl in pos:
        for c in cells_of.get(pl, ()):
            have_cell[c].append(pl)
    for key, per in new_objs.items():
        if len(per) < 2:
            continue
        plugins = sorted(per, key=lambda pl: pos.get(pl, -1))
        grids, near = {}, []
        for i, a in enumerate(plugins):
            for b in plugins[i + 1:]:                      # a loads before b
                if a in deps(b) or b in deps(a):
                    continue
                if any(a in deps(pl) and b in deps(pl) for pl in have_cell.get(key, ()) if pl not in (a, b)):
                    continue
                grid = grids.get(b)
                if grid is None:
                    grid = grids[b] = defaultdict(list)
                    for j, q in enumerate(per[b]):
                        grid[(int(q[1] // reach), int(q[2] // reach))].append((j, q))
                for oi, o in enumerate(per[a]):
                    if not candidate(o):
                        continue
                    gx, gy = int(o[1] // reach), int(o[2] // reach)
                    for dx in (-1, 0, 1):
                        for dy in (-1, 0, 1):
                            for qi, q in grid.get((gx + dx, gy + dy), ()):
                                d2 = (q[1] - o[1]) ** 2 + (q[2] - o[2]) ** 2 + (q[3] - o[3]) ** 2
                                if d2 <= reach * reach:
                                    near.append((a, oi, o, b, qi, q, d2))
        yield key, per, near


def doubled_objects(args, order, new_objs, pos, name_of, deps, cells_of):
    """What write_collide_data lists: cell key -> {(id, x, y, z): (id, losing plugin, winning plugin, the
    winner's object, (owner, index) of the losing reference, its group "p"/"t")}.
    Each pair of plugins that don't know about each other is matched one to one, surest and nearest first
    (double_rank): a reference is hidden for at most one of the later plugins' references, and each of
    those keeps at most one of the earlier plugins' references hidden."""
    tag_of, model_of, scripted = object_info(order)   # scripted: a script may need this very copy, never hidden
    found = {}
    swap_r = getattr(args, "collide_radius", COLLIDE_SWAP_RADIUS)
    swap_r = COLLIDE_SWAP_RADIUS if swap_r is None else max(0.0, float(swap_r))
    reach = max(COLLIDE_RADIUS, swap_r)

    def candidate(o):
        oid = o[0].lower()
        return not (tag_of.get(oid) in COLLIDE_SKIP_TAGS or oid in scripted
                    or INVISIBLE_RE.search(oid) or "marker" in model_of.get(oid, ""))   # markers share a model
    for key, per, near in _cross_plugin_pairs(new_objs, pos, deps, cells_of, reach, candidate):
        pairs = []                                 # (rank, later plugin first, a, index in a, b, index in b)
        for a, oi, o, b, qi, q, d2 in near:
            rank = double_rank(o, q, d2, tag_of, model_of, swap_r)
            if rank is not None:
                pairs.append((rank, -pos.get(b, -1), pos.get(a, -1), oi, qi, a, b))
        hide, hidden, keeping = {}, set(), set()
        for _rank, _nb, _na, oi, qi, a, b in sorted(pairs, key=lambda t: t[:5]):
            if (a, oi) in hidden or (b, qi) in keeping:
                continue                                    # one to one: the surest, nearest pairing wins
            o, q = per[a][oi], per[b][qi]
            k = (o[0].lower(), int(math.floor(o[1] + 0.5)), int(math.floor(o[2] + 0.5)), int(math.floor(o[3] + 0.5)))
            if k in hide:
                continue
            hidden.add((a, oi))
            keeping.add((b, qi))
            hide[k] = (o[0], name_of.get(a, a), name_of.get(b, b), q[0], o[4], o[5])
        if hide:
            found[key] = hide
    return found

OVERLAP_REACH = 64.0          # an unrelated object this close to a loose item: the game checks if they really clip
OVERLAP_SKIP_TAGS = {"NPC_", "CREA", "LEVC", "LEVI"}   # people move, and a levelled list has no model of its own
# mostly empty shapes: their bounding box (all the game can test) is far bigger than what you see of them
OVERLAP_SPARSE_RE = re.compile(r"ivy|vine|creeper|moss|root|web|banner|tapestry|curtain|drape|rug|carpet|mat_|"
                               r"hanging|flag|cloth|net_|_net|chain|rope|grass|fern|weed|fx_|vfx|smoke|fog|glow|"
                               r"steam|dust|light_?ray|beam", re.I)


def overlap_objects(order, new_objs, pos, name_of, deps, cells_of, doubled=None):
    """Loose items one plugin put near something another, unrelated plugin put there (a helm on an anvil, a book where
    a vase stands): cell key -> [(the item to move, (id, x, y, z, plugin)), (what it may clip, (id, x, y, z,
    plugin))]. Python has no model sizes, so these are candidates within OVERLAP_REACH; mwcollide checks the
    bounding boxes in the game and moves the item only when they really clip. The item moved is a loose,
    unscripted item (FLOAT_ITEM_TAGS): the later plugin's when both are, so the earlier layout stays as it was.
    Same pairs of plugins as doubled_objects; anything doubled_objects hides is left out."""
    tag_of, model_of, scripted = object_info(order)
    hidden = {k for hide in (doubled or {}).values() for k in hide}

    def visible(o):
        oid = o[0].lower()
        return not (tag_of.get(oid) in OVERLAP_SKIP_TAGS or INVISIBLE_RE.search(oid)
                    or "marker" in model_of.get(oid, ""))

    def movable(o):
        return tag_of.get(o[0].lower()) in FLOAT_ITEM_TAGS and o[0].lower() not in scripted

    def at(o):
        return (o[0].lower(), int(math.floor(o[1] + 0.5)), int(math.floor(o[2] + 0.5)), int(math.floor(o[3] + 0.5)))
    found = {}
    def sparse(o):
        return bool(OVERLAP_SPARSE_RE.search(o[0]) or OVERLAP_SPARSE_RE.search(model_of.get(o[0].lower(), "")))
    for key, _per, near in _cross_plugin_pairs(new_objs, pos, deps, cells_of, OVERLAP_REACH, visible):
        out, seen = [], set()
        for a, _oi, o, b, _qi, q, _d2 in sorted(near, key=lambda t: t[6]):
            if not visible(q) or at(o) in hidden or at(q) in hidden:
                continue
            if movable(q):
                mover, mp, other, op = q, b, o, a
            elif movable(o):
                mover, mp, other, op = o, a, q, b
            else:
                continue                                    # two fixtures: nothing is moved
            if sparse(other):
                continue                                    # ivy, a web, a banner: its box is mostly air
            pair = (at(mover), at(other))
            if pair in seen:
                continue
            seen.add(pair)
            out.append(((mover[0],) + pair[0][1:] + (name_of.get(mp, mp),),
                        (other[0],) + pair[1][1:] + (name_of.get(op, op),)))
        if out:
            found[key] = out
    return found


REWORK_MIN_DELETED = 20       # a plugin that deletes at least this many of a cell's original objects...

REWORK_FRACTION = 0.3         # ...and at least this share of them has rebuilt the interior

RELOCATE_MIN_NEW = 100        # or adds this many objects, mostly outside the original layout's area

STRANDED_DISTANCE = 400.0     # an added object this far from everything else that is still there


# markers, sound and weather emitters, script holders: invisible, so where they end up doesn't show
INVISIBLE_RE = re.compile(r"marker|interiorweather|scriptholder|^_mca_|sound|^plx_es_|^rv_gh_|_trigger|^gvrm_.*_sc$|"
                          r"^g7_container", re.I)        # g7_container: MWSE Containers' storage, kept out of sight

PERFORMERS_DATA = "mwperformers_data.json"    # Data Files\MWSE\config\, read by the mwperformers MWSE mod
# who performs, the same rule as mwperformers: an NPC whose model or script names a performer
PERFORMER_MODEL_WORDS = ("bard", "lute", "drum", "perform", "musician")
PERFORMER_SCRIPT_WORDS = PERFORMER_MODEL_WORDS + ("minstrel",)
LAYOUT_ANCHORS_MIN = 4        # "to" in mwstranded_data.json: at least this many objects of the old layout found again...
LAYOUT_ANCHOR_AGREE = 0.75    # ...this share of them moved by the same offset...
LAYOUT_ANCHOR_SLACK = 32.0    # ...give or take this much on each axis...
LAYOUT_MIN_SHIFT = 64.0       # ...and the layout moved at least this far (else the old spot is the new one)
STRANDED_DATA = "mwstranded_data.json"        # Data Files\MWSE\config\, read by the mwstranded MWSE mod

STRANDED_MOVE_TAGS = {"NPC_", "CREA", "LEVC", "CONT"} | ITEM_TAGS | {"MISC", "WEAP", "LEVI"}

STRANDED_KEEP_TAGS = set()                    # nothing is left in the void: doors and scripted things move too

_OBJECT_INFO = {}
_SCRIPT_OF = {}                                  # object id -> its script id (object_info)

OBJECT_CACHE_FILE = "mwdialog_object_cache.json"   # beside Data Files: each plugin's objects, by its content
OBJECT_CACHE_DAYS = 60                             # an entry no run has used for this long is dropped


def _plugin_objects(data):
    """[[id, tag, script id or "", model or ""]] of one plugin's object records, in file order (up to any damage)."""
    out = []
    try:
        for _off, tag, _flags, body in iter_records(data):
            if tag in ("CELL", "DIAL", "INFO", "LAND", "PGRD", "TES3", "SCPT", "GMST"):
                continue
            nm = first_sub(body, b"NAME")
            if nm is None:
                continue
            md = first_sub(body, b"MODL")
            sc = first_sub(body, b"SCRI")
            out.append([cstr(nm).lower(), tag, cstr(sc).lower() if sc else "",
                        cstr(md).lower().replace("/", "\\") if md else ""])
    except FormatError:
        pass
    return out


def _parser_version():
    """A change to how a plugin's objects are read starts the cache afresh."""
    try:
        src = inspect.getsource(_plugin_objects) + inspect.getsource(iter_records) + inspect.getsource(first_sub)
    except (OSError, TypeError):
        src = f"frozen:{MP.code_stamp('mwdialog_cellmods')}"
    return hashlib.sha1(src.encode("utf-8")).hexdigest()


def object_info(order):
    """(tag_of, model_of, scripted) for every object id the plugins define (the last definition wins). Each
    plugin's objects are kept in mwdialog_object_cache.json under the SHA-1 of its bytes, so a plugin is only read
    record by record again once its content changes."""
    parts = []
    for n, p in order:
        try:
            st = os.stat(p)
            parts.append((n.lower(), st.st_size, st.st_mtime_ns))
        except OSError:
            parts.append((n.lower(), None, None))
    key = tuple(parts)
    if key in _OBJECT_INFO:
        return _OBJECT_INFO[key]
    cache_path = MP.cache_path(os.path.dirname(os.path.dirname(os.path.abspath(order[0][1]))),
                              OBJECT_CACHE_FILE) if order else None
    version, cached = _parser_version(), {}
    if cache_path:
        try:
            with open(cache_path, encoding="utf-8") as f:
                saved = json.load(f)
            if saved.get("parser") == version and isinstance(saved.get("plugins"), dict):
                cached = saved["plugins"]
        except (OSError, ValueError, AttributeError):
            pass
    now, changed = int(time.time()), False
    model_of, tag_of, scripted, script_of = {}, {}, set(), {}
    for _n, p in order:
        try:
            data = read_plugin_bytes(p)
            digest = hashlib.sha1(data).hexdigest()
            entry = cached.get(digest)
            if not isinstance(entry, dict) or not isinstance(entry.get("objects"), list):
                entry = cached[digest] = {"objects": _plugin_objects(data)}
                changed = True
            if entry.get("used", 0) < now - 86400:
                entry["used"], changed = now, True
            objects = entry["objects"]
        except (OSError, FormatError):
            continue
        for rid, tag, scr, model in objects:
            tag_of[rid] = tag
            if scr:
                scripted.add(rid)
                script_of[rid] = scr if isinstance(scr, str) else ""
            else:
                scripted.discard(rid)
                script_of.pop(rid, None)
            if model:
                model_of[rid] = model
    stale = [d for d, e in cached.items() if not isinstance(e, dict) or e.get("used", 0) < now - OBJECT_CACHE_DAYS * 86400]
    for d in stale:
        del cached[d]
    if cache_path and (changed or stale) and not MP.READ_ONLY:
        try:
            tmp = cache_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"parser": version, "plugins": cached}, f)
            os.replace(tmp, cache_path)
        except OSError as e:
            print(f"  (could not write {OBJECT_CACHE_FILE}: {e})", file=sys.stderr)
    _OBJECT_INFO.clear()
    _OBJECT_INFO[key] = (tag_of, model_of, scripted)
    _SCRIPT_OF.clear()
    _SCRIPT_OF.update(script_of)
    return _OBJECT_INFO[key]


def object_scripts(order):
    """{object id: its script id} for the objects the plugins define (the last definition wins)."""
    object_info(order)
    return dict(_SCRIPT_OF)


def is_performer(oid, tag_of, model_of, script_of):
    """An NPC whose model or script names a performer (the rule mwperformers uses in game)."""
    if tag_of.get(oid) != "NPC_":
        return False
    model, script = (model_of.get(oid) or "").lower(), (script_of.get(oid) or "").lower()
    return any(w in model for w in PERFORMER_MODEL_WORDS) or any(w in script for w in PERFORMER_SCRIPT_WORDS)


def performers_by_interior(order, ref_hist, labels):
    """{interior id (lower case, as the game names it): [{"id", "pos", "from"}]} of the performers placed
    there: each reference's last version in the load order, not deleted."""
    tag_of, model_of, _scripted = object_info(order)
    script_of = object_scripts(order)
    out = {}
    for key, refs in ref_hist.items():
        if key[0] != "i":
            continue
        found = []
        for versions in refs.values():
            ix, plugin, oid, at, _scale, deleted = max(versions, key=lambda v: v[0])
            if not deleted and is_performer(oid.lower(), tag_of, model_of, script_of):
                found.append({"id": oid.lower(), "pos": [int(round(c)) for c in at] if at else None,
                              "from": plugin})
        if found:
            out[(labels.get(key) or key[1]).lower()] = sorted(found, key=lambda e: (e["id"], e["pos"] or []))
    return out


def write_performer_data(args, order, ref_hist, labels):
    """For the mwperformers MWSE mod: the interiors with performers and who they are (performers_by_interior),
    so it only works where there is someone to pick from and can say who it expected and didn't find."""
    data_dir = os.path.abspath(args.data_dir)
    cells = performers_by_interior(order, ref_hist, labels)
    out_dir = os.path.join(data_dir, "MWSE", "config")
    os.makedirs(out_dir, exist_ok=True)
    count = sum(len(v) for v in cells.values())
    payload = {"version": 1, "generated": time.strftime("%Y-%m-%d %H:%M:%S"), "count": count,
               "cells": dict(sorted(cells.items()))}
    tmp = os.path.join(out_dir, PERFORMERS_DATA + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    os.replace(tmp, os.path.join(out_dir, PERFORMERS_DATA))
    print(f"  mwperformers data: {count} performer(s) in {len(cells)} interior(s) "
          f"(MWSE\\config\\{PERFORMERS_DATA})")
    return count


def layout_offset(refs, gone, rebuilder, base_plugin):
    """(dx, dy, dz) by which `rebuilder` moved an interior's layout, or None. The old layout is what it deleted
    (else, a layout built beside the original, base_plugin's objects); each of those is paired with the nearest
    unpaired object of the same id the rebuilder placed. When at least LAYOUT_ANCHORS_MIN pairs, and at least
    LAYOUT_ANCHOR_AGREE of them, moved by the same offset (LAYOUT_ANCHOR_SLACK on each axis) and that offset is
    LAYOUT_MIN_SHIFT or more, that offset (the median, rounded) is the answer; anything less sure is None."""
    old = sorted((v for bk, v in refs.items() if bk in gone), key=lambda v: (v[0].lower(), v[1], v[2], v[3]))
    if not old:
        old = sorted((v for v in refs.values() if v[4] == base_plugin and v[4] != rebuilder),
                     key=lambda v: (v[0].lower(), v[1], v[2], v[3]))
    new = defaultdict(list)
    for bk, v in refs.items():
        if v[4] == rebuilder and bk not in gone:
            new[v[0].lower()].append(v)
    used, moves = set(), []
    for v in old:
        best = None
        for j, w in enumerate(new.get(v[0].lower(), ())):
            if (v[0].lower(), j) in used:
                continue
            d2 = (w[1] - v[1]) ** 2 + (w[2] - v[2]) ** 2 + (w[3] - v[3]) ** 2
            if best is None or d2 < best[0]:
                best = (d2, j, w)
        if best:
            used.add((v[0].lower(), best[1]))
            w = best[2]
            moves.append((w[1] - v[1], w[2] - v[2], w[3] - v[3]))
    if len(moves) < LAYOUT_ANCHORS_MIN:
        return None

    def median(xs):
        xs = sorted(xs)
        n = len(xs)
        return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2.0
    off = tuple(median([mv[i] for mv in moves]) for i in range(3))
    agree = sum(1 for mv in moves if all(abs(mv[i] - off[i]) <= LAYOUT_ANCHOR_SLACK for i in range(3)))
    if agree < LAYOUT_ANCHOR_AGREE * len(moves) or math.sqrt(sum(c * c for c in off)) < LAYOUT_MIN_SHIFT:
        return None
    return tuple(round(c) for c in off)


def report_rearranged(order, own_pos, deletions, new_objs, labels, pos, name_of, deps, cells_of,
                      doors=None, arrivals=None, lost=None):
    """--cell-conflicts: interiors a plugin has rebuilt (deleted much of the original, or built a new
    layout beside it), and what that breaks:
      - REBUILT TWICE: two plugins that don't know about each other both rebuild the same interior; the
        game shows a mix of both layouts
      - STRANDED: another plugin's additions (an NPC, a door, an item...) placed for the original layout,
        now cut off from the rebuilt one: in a void, inside rock, or behind a wall nobody reaches
        (the Clean Tales / Vennin's Addamasartus kind)
    doors: interior key -> [((x, y, z) of a door there, destination cell (lower), (x, y, z, z-rot) arriving)];
    arrivals: cell name (lower) -> [(x, y, z, z-rot)] where the doors into it land; lost: filled with
    (interior, object, x, y, z, plugin, arrival, rebuilt_by, to) for each stranded object: rebuilt_by the
    names of the plugins that rebuilt the interior (load order), to (x, y, z) where the object stands in the
    rebuilt layout when one plugin moved the whole layout by an offset layout_offset is sure of, else None."""
    doors = doors or {}
    arrivals = arrivals or {}
    lost = lost if lost is not None else []
    findings = []
    for key in set(deletions) | {k for k, per in new_objs.items() if k[0] == "i"}:
        if key[0] != "i":
            continue
        refs = own_pos.get(key, {})
        if not refs:
            continue
        gone = set()
        for pl, bks in deletions.get(key, {}).items():
            gone |= bks
        by_owner = defaultdict(list)
        for bk, v in refs.items():
            by_owner[bk[0]].append(v)
        reworkers = {}
        for pl, bks in deletions.get(key, {}).items():
            owners = {bk[0] for bk in bks}
            base_n = sum(len(by_owner.get(o, ())) for o in owners)
            if len(bks) >= REWORK_MIN_DELETED and base_n and len(bks) >= REWORK_FRACTION * base_n:
                reworkers[pl] = f"deletes {len(bks)} of the {base_n} original objects"
        # a new layout built beside the original (the original left in place, cut off)
        plugins = sorted({v[4] for v in refs.values()}, key=lambda q: pos.get(q, -1))
        if plugins:
            base = [v for v in refs.values() if v[4] == plugins[0]]
            if len(base) >= 10:
                xs, ys = [v[1] for v in base], [v[2] for v in base]
                bx0, bx1, by0, by1 = min(xs) - 512, max(xs) + 512, min(ys) - 512, max(ys) + 512
                for pl in plugins[1:]:
                    mine = [v for v in refs.values() if v[4] == pl]
                    if len(mine) >= RELOCATE_MIN_NEW and pl not in reworkers:
                        outside = sum(1 for v in mine if not (bx0 <= v[1] <= bx1 and by0 <= v[2] <= by1))
                        if outside >= 0.5 * len(mine):
                            reworkers[pl] = f"builds {outside} of its {len(mine)} objects outside the original layout"
        if not reworkers:
            continue
        label = labels.get(key) or key[1]
        # 1. rebuilt twice
        rw = sorted(reworkers, key=lambda q: pos.get(q, -1))
        for i, a in enumerate(rw):
            for b in rw[i + 1:]:
                if a in deps(b) or b in deps(a):
                    continue
                if any(a in deps(pl) and b in deps(pl) and key in cells_of.get(pl, ()) for pl in pos if pl not in (a, b)):
                    continue
                findings.append((2, label, f"REBUILT TWICE: {name_of.get(a, a)} ({reworkers[a]}) and "
                                           f"{name_of.get(b, b)} ({reworkers[b]}); the game shows a mix of both"))
        # 2. stranded additions of other plugins: whatever isn't joined to the rebuilt layout. Everything
        # still there is linked to everything within STRANDED_DISTANCE; the groups that hold the rebuilding
        # plugin's objects (or what it kept of its masters') are the layout, and so is any group a door in
        # the layout leads to (a door to another spot of the same place, like a patch's way into an older wing)
        R = STRANDED_DISTANCE
        still = [(bk, v) for bk, v in refs.items() if bk not in gone]
        parent = list(range(len(still)))

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i
        grid = defaultdict(list)
        for i, (_bk, v) in enumerate(still):
            grid[(int(v[1] // R), int(v[2] // R))].append(i)
        for i, (_bk, v) in enumerate(still):
            gx, gy = int(v[1] // R), int(v[2] // R)
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for j in grid.get((gx + dx, gy + dy), ()):
                        if j > i:
                            w = still[j][1]
                            if (w[1] - v[1]) ** 2 + (w[2] - v[2]) ** 2 + (w[3] - v[3]) ** 2 <= R * R:
                                parent[find(i)] = find(j)

        def group_at(x, y, z):
            best = None
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for j in grid.get((int(x // R) + dx, int(y // R) + dy), ()):
                        w = still[j][1]
                        d2 = (w[1] - x) ** 2 + (w[2] - y) ** 2 + (w[3] - z) ** 2
                        if d2 <= R * R and (best is None or d2 < best[0]):
                            best = (d2, find(j))
            return best[1] if best else None
        layout_of = set(reworkers) | {m for r in reworkers for m in deps(r)}
        live = {find(i) for i, (_bk, v) in enumerate(still) if v[4] in layout_of}
        lab_l = (labels.get(key) or key[1]).lower()
        links = [(d_at, d_to) for d_at, dest, d_to in doors.get(key, ()) if dest == lab_l and d_at]
        changed = True
        while changed:
            changed = False
            for d_at, d_to in links:
                if group_at(*d_at) in live:
                    g = group_at(*d_to[:3])
                    if g is not None and g not in live:
                        live.add(g)
                        changed = True
        # where people and things cut off are brought: a way in that lands among the rebuilding plugin's own
        # objects (not just in what's left of the original: a later plugin may have put the old entrance back)
        own_groups = {find(i) for i, (_bk, v) in enumerate(still) if v[4] in reworkers}
        arrival = None
        for d_to in sorted(arrivals.get(lab_l, ()), key=lambda a: group_at(*a[:3]) not in own_groups):
            if group_at(*d_to[:3]) in live:
                arrival = d_to
                break
        rebuilt_by = [name_of.get(r, r) for r in rw]
        shift = layout_offset(refs, gone, rw[0], plugins[0] if plugins else None) if len(rw) == 1 else None
        for pl in plugins:
            if pl in reworkers:
                continue
            if any(pl in deps(r) or r in deps(pl) for r in reworkers):
                continue                       # made for (or by) the rebuild: fits it
            stranded = []
            for i, (bk, v) in enumerate(still):
                if v[4] != pl or INVISIBLE_RE.search(v[0]) or find(i) in live:
                    continue
                stranded.append((v[0], round(v[1]), round(v[2]), round(v[3])))
            if stranded:
                who = ", ".join(name_of.get(r, r) for r in reworkers)
                ex = "; ".join(f"{o} at {x}, {y}, {z}" for o, x, y, z in stranded[:4])
                findings.append((1, label, f"STRANDED: {len(stranded)} of {name_of.get(pl, pl)}'s objects were "
                                           f"placed for the original layout, which {who} rebuilt, and are cut "
                                           f"off from it (e.g. {ex})"))
                for o, x, y, z in stranded:
                    to = (x + shift[0], y + shift[1], z + shift[2]) if shift else None
                    lost.append((label, o, x, y, z, name_of.get(pl, pl), arrival, rebuilt_by, to))
        if not any(f[1] == label for f in findings):
            findings.append((0, label, "rebuilt by " + "; ".join(f"{name_of.get(r, r)} ({why})"
                                                                for r, why in reworkers.items())))
    shown = [f for f in findings if f[0] > 0]
    print("\n" + "=" * 70 + f"\nREARRANGED INTERIORS: {len({f[1] for f in findings})} rebuilt by a plugin; "
          f"{len(shown)} finding(s) worth a look\n" + "=" * 70)
    for lvl, label, text in sorted(shown, key=lambda f: (-f[0], f[1].lower())):
        print(f"  {label}: {text}")
    if not shown:
        print("  Nothing rebuilt twice, and nothing left stranded by a rebuild.")
    quiet = sorted(f[1] for f in findings if f[0] == 0)
    if quiet:
        print(f"  ({len(quiet)} more interior(s) rebuilt by one plugin with nothing else affected, e.g. "
              + ", ".join(quiet[:6]) + ")")
    return findings


def write_stranded_data(args, order, lost):
    """For the mwstranded MWSE mod: what to do, as each rebuilt interior loads, with the objects another
    plugin placed for its old layout (report_rearranged's STRANDED):
      move   people, creatures, containers and loose items: brought to where a door into the place lands
             in the rebuilt layout, so they can still be met, looted or picked up
      move   also doors (a door out of the place still leads where it did) and scripted things (a lever, a
             shrine: the player can still use them; their scripts run on them wherever they stand)
      hide   unscripted scenery (walls, rocks, furniture, lights...): disabled, never deleted
      leave  what would be moved, in a place with no way into its rebuilt layout to bring it to
    Each interior also has "rebuiltBy" (the plugins that rebuilt it, in load order), and an object to move
    that is not a door has "to" ([x, y, z]) when the rebuild moved the whole layout by an offset
    layout_offset is sure of: the spot it stands at in the rebuilt layout. Readers of the older file without
    them keep working (both are additions; "to" is left out, never null, when there is none).
    The doors elsewhere that arrive among these objects are sent to the rebuilt layout by the Cell Fixes
    patch (--fix), or removed there when the place has no way in to send them to."""
    data_dir = os.path.abspath(args.data_dir)
    tag_of, _model_of, scripted = object_info(order)
    cells, counts = {}, defaultdict(int)
    for entry in lost:
        label, oid, x, y, z, plugin, arrival = entry[:7]
        rebuilt_by, to = (tuple(entry[7:9]) + (None, None))[:2]
        t = tag_of.get(oid.lower(), "")
        if t in STRANDED_KEEP_TAGS:
            act = "leave"
        elif t == "DOOR" or oid.lower() in scripted or (t in STRANDED_MOVE_TAGS and t != "LIGH"):
            act = "move" if arrival else "leave"
        else:
            act = "hide"
        counts[act] += 1
        c = cells.setdefault(label.lower(), {
            "arrival": [round(v, 1) for v in arrival] if arrival else None, "rebuiltBy": list(rebuilt_by or ()),
            "objects": []})
        o = {"id": oid, "pos": [x, y, z], "from": plugin, "type": t, "action": act}
        if to and act == "move" and t != "DOOR":
            o["to"] = [round(v) for v in to]
        c["objects"].append(o)
    out_dir = os.path.join(data_dir, "MWSE", "config")
    os.makedirs(out_dir, exist_ok=True)
    payload = {"version": 1, "generated": time.strftime("%Y-%m-%d %H:%M:%S"),
               "cells": dict(sorted(cells.items()))}       # sorted: the same list gives the same file
    tmp = os.path.join(out_dir, STRANDED_DATA + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    os.replace(tmp, os.path.join(out_dir, STRANDED_DATA))
    print(f"  mwstranded data: in {len(cells)} interior(s), {counts['move']} to bring into the rebuilt layout, "
          f"{counts['hide']} to hide, {counts['leave']} left (no way into the rebuilt layout) "
          f"(MWSE\\config\\{STRANDED_DATA})")
