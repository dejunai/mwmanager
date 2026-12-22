"""mwdialog_cellfix.py - cell conflict analysis and Cell Fixes patch building.

Moved from mwdialog_check.py. Holds run_cell_conflicts (--cell-conflicts), the interactive conflict
session, the MWSE suite data writers, and fix_cell_winners (--fix / Cell Fixes: doubled objects, footing
moves, exterior float drops, pathgrids, rebuilt interiors, doors, owners). Re-exported by mwdialog_check.py,
so every name stays callable from there.

The host module (mwdialog_check) owns shared settings, its constants and helper names, IN_FULL and
FULL_FINAL_PASS, and the test-patched calls. Call bind(mwdialog_check) once at import so the moved code
reads the host's values, not a copy.
"""
import hashlib
import json
import math
import os
import re
import shutil
import struct
import sys
import time
from collections import Counter, defaultdict
import copy

import mwdialog_crosscell as XC
import mwdialog_hashes as MH
import mwdialog_ourplugins as OUR
import mwdialog_paths as MP
import mwdialog_seams as SEAMS
import mwdialog_text as MT
import mwdialog_voicecarry as VC

print = MT.printer()                             # noqa: A001

_HOST = None


def bind(host):
    """Share the host module's settings and helpers (mwdialog_check)."""
    global _HOST
    _HOST = host


def _host():
    if _HOST is not None:
        return _HOST
    import mwdialog_check
    return mwdialog_check


def _cell_keys_of(path):
    """The cell keys a plugin has a CELL record for (read-only)."""
    keys = set()
    try:
        for _off, tag, _flags, body in _host().iter_records(_host().read_plugin_bytes(path)):
            if tag == "CELL":
                k, _l = _host().cell_key(body)
                if k:
                    keys.add(k)
    except (OSError, _host().FormatError):
        pass
    return keys


def write_suite_data(args, plugins, order, ref_hist, land_v, labels, name_of, deps, new_objs, pos, cells_of,
                     own_pos, deletions, door_final, ours_hist):
    """run_cell_conflicts(aux_only=True)'s tail: the same files write_auxiliary writes, nothing judged or asked."""
    if args.dry_run:
        return 0
    doors_at, arrivals = defaultdict(list), defaultdict(list)
    for bk, (_pi, ckey, at, dest, to, dele) in door_final.items():
        if not dele:
            arrivals[dest].append(to)
            doors_at[ckey].append((at, dest, to))
    lost = []
    _host().report_rearranged(order, own_pos, deletions, new_objs, labels, pos, name_of, deps, cells_of,
                      doors_at, arrivals, lost)
    ours_l = [n.lower() for n, _p in ours_hist]
    for what, fn in ((_host().COLLIDE_DATA, lambda: _host().write_collide_data(args, order, new_objs, labels, pos, name_of, deps,
                                                                 cells_of)),
                     ("mwfloatfix_data.json", lambda: _host().write_float_data(args, order, ref_hist, land_v, labels, name_of,
                                                                        deps, ours=ours_l,
                                                                        ours_names=[n for n, _p in ours_hist])),
                     ("the distant land overrides", lambda: _host().write_ghost_statics(
                         os.path.dirname(os.path.abspath(args.data_dir)), args.data_dir, plugins)),
                     (_host().PERFORMERS_DATA, lambda: _host().write_performer_data(args, order, ref_hist, labels)),
                     (_host().QUESTS_DATA, lambda: _host().write_quest_data(args, order)),
                     (_host().STRANDED_DATA, lambda: _host().write_stranded_data(args, order, lost))):
        try:
            fn()
        except (OSError, ValueError, _host().FormatError) as e:
            print(f"  (could not write {what}: {e})", file=sys.stderr)
    return 0


def _run_cell_conflicts(args, plugins, collect=False, incompatible_only=False, aux_only=False, keep=None):
    """--cell-conflicts: plugins that don't know about each other (neither is a master of the other)
    but work on the same cells: both add many new objects in the same spot, both change the same
    placed objects differently, or both change the same cell settings. Report only.
    aux_only: only (re)write the MWSE suite's data (mwfloatfix / mwcollide / mwstranded / distant land) from this
    load order - --fix calls it last, on the final order, so Cell Fixes' moves and deletions are the last word.
    keep (with incompatible_only): when none is found, keep["ctx"] gets what collect=True returns, from the same
    read - only when no recorded merge is active, since collect leaves a merge out and reads what it was built from."""
    if not collect and not incompatible_only and not aux_only:
        print("\n" + "=" * 70 + "\nCELL CONFLICTS\n" + "=" * 70)
    min_new = getattr(args, "conflict_min", 5)
    skip = {x.lower() for x in _host().OUR_PATCHES} | {_host().CELL_WINNER_PATCH.lower()}
    if not incompatible_only and not getattr(args, "only_incompatible", False):
        # the AutoMerge and every other recorded merge are generated too: only the plugins they were built from count
        skip |= OUR.generated_lower(_host().read_merge_record(os.path.dirname(os.path.abspath(args.data_dir))))
    black = _host().read_conflict_blacklist(os.path.dirname(os.path.abspath(args.data_dir)))
    left_out = [n for n, _p in plugins if _host().conflict_blacklisted(n, black)]
    # still read: they load in game, so what they move or delete counts for mwfloatfix and mwcollide
    quiet = {n.lower() for n in left_out}
    if left_out and not collect and not incompatible_only:
        print(f"  left out ({_host().CONFLICT_BLACKLIST_FILE}: they always lose): " + ", ".join(left_out))
    order = [(n, p) for n, p in plugins if n.lower() not in skip]
    pos = {n.lower(): i for i, (n, _p) in enumerate(order)}
    name_of = {n.lower(): n for n, _p in order}
    # our own patches load in game too: what they move or delete counts for mwfloatfix (history only, never
    # judged as conflicts); each sits between the plugins around it in the load order
    ours_hist, hist_pos, seen_n = [], {}, 0
    for n, p in plugins:
        if n.lower() in skip:
            ours_hist.append((n, p))
            hist_pos[n.lower()] = seen_n - 0.5
        else:
            seen_n += 1
    masters, master_errors = {}, {}
    for n, p in order + ours_hist:
        try:
            masters[n.lower()] = [m.lower() for m in _host().read_checked_masters(p)]
        except (OSError, _host().FormatError) as e:
            masters[n.lower()] = []
            master_errors[n] = str(e)
    args._cell_master_errors = master_errors
    if master_errors and not collect:
        print("  WARNING: plugin choices cannot safely disable dependents because these master lists "
              "could not be read:", file=sys.stderr)
        for n, error in master_errors.items():
            print(f"      {n}: {error}", file=sys.stderr)
    closure = {}

    def deps(n):
        if n not in closure:
            closure[n] = set()
            seen, stack = set(), list(masters.get(n, []))
            while stack:
                x = stack.pop()
                if x not in seen:
                    seen.add(x)
                    stack += masters.get(x, [])
            closure[n] = seen
        return closure[n]

    related = lambda a, b: a in deps(b) or b in deps(a)
    labels = {}
    new_objs = defaultdict(dict)          # cell key -> plugin -> [(id, x, y, z, (owner, index), "p"/"t", rot, scale)]
    settings = defaultdict(list)          # cell key -> [(plugin, {field: value})]
    edits = defaultdict(list)             # (owner, index) -> [(plugin, digest, deleted, object, cell key)]
    cells_of = defaultdict(set)           # plugin -> cells it has a record for (patches are judged by these)
    own_pos = defaultdict(dict)           # interior -> (owner, index) -> (object, x, y, z, owner)
    deletions = defaultdict(lambda: defaultdict(set))   # interior -> plugin -> master references it deletes
    door_final = {}                       # door ref -> (plugin index, cell key, (x,y,z), dest cell, (x,y,z,rz), deleted)
    moved = {}                            # (interior, ref) -> (plugin index, x, y, z): the last plugin to place it
    ref_hist = defaultdict(dict)          # cell key -> ref -> [(plugin index, plugin, object, (x,y,z) or None, scale, deleted)]
    land_v = defaultdict(list)            # exterior grid -> [(plugin index, plugin, VHGT)]
    moved_land_vers, moved_cells = defaultdict(list), defaultdict(list)
    moved_pgrds, moved_interiors = defaultdict(list), set()
    moved_scripts = {}

    # interiors where you chose whose version wins (CELL_WINNERS_FILE): the Cell Fixes patch takes the
    # loser's work there out, so it doesn't count against anyone in that place
    game_dir = os.path.dirname(os.path.abspath(args.data_dir))
    lost_in = {("i", k): l.lower() for k, (_c, w, l) in _host().read_cell_winners(game_dir).items()
               if w.lower() in pos and l.lower() in pos}

    def read(n, p, keys=None, own_digests=None, hist_keys=()):
        try:
            data = _host().read_plugin_bytes(p)
        except OSError as e:
            master_errors[n] = str(e)
            print(f"  WARNING: could not read {n}: {e}", file=sys.stderr)
            return

        def records():
            try:
                yield from _host().iter_records(data)
            except _host().FormatError as e:
                master_errors[n] = str(e)
                print(f"  WARNING: could not fully read {n}: {e}", file=sys.stderr)

        mast = masters.get(n.lower(), [])
        esm = n.lower().endswith(".esm")
        ix = pos[n.lower()] if n.lower() in pos else hist_pos[n.lower()]
        for off, tag, flags, body in records():
            if not collect and own_digests is None and n.lower() in pos:
                if tag == "LAND":
                    iv, vh = _host().first_sub(body, b"INTV"), _host().first_sub(body, b"VHGT")
                    if iv and len(iv) >= 8 and vh and len(vh) >= 4 + 65 * 65:
                        grid = struct.unpack_from("<ii", iv)
                        moved_land_vers[grid].append(
                            (ix, hashlib.md5(vh[:4 + 65 * 65], usedforsecurity=False).digest(), off))
                elif tag == "CELL":
                    key, _label = _host().cell_key(body)
                    if key and key[0] == "e":
                        moved_cells[key[1:]].append((ix, off))
                    elif key:
                        moved_interiors.add(key[1])
                elif tag == "PGRD":
                    gd = _host().first_sub(body, b"DATA")
                    if gd and len(gd) >= 8:
                        nm = _host().cstr(_host().first_sub(body, b"NAME") or b"").lower()
                        moved_pgrds[struct.unpack_from("<ii", gd)].append((ix, off, nm))
                elif tag == "SCPT":
                    header = _host().first_sub(body, b"SCHD")
                    if header:
                        script = _host().cstr(header[:32]).lower()
                        previous = moved_scripts.get(script)
                        if previous is None or previous[0] <= ix:
                            text = _host().cstr(_host().first_sub(body, b"SCTX") or b"")
                            commands = ([] if flags & 0x20 or _host().first_sub(body, b"DELE") is not None
                                        else _host().absolute_script_positions(text))
                            moved_scripts[script] = (ix, n.lower(), commands)
            if tag == "LAND" and own_digests is None:     # for mwfloatfix_data.json: whose land an item sits on
                iv, vh = _host().first_sub(body, b"INTV"), _host().first_sub(body, b"VHGT")
                if iv and len(iv) >= 8 and vh:
                    g = struct.unpack_from("<ii", iv)
                    if keys is None or ("e",) + g in hist_keys:
                        land_v[g].append((ix, n.lower(), vh))
                continue
            if tag != "CELL":
                continue
            key, label = _host().cell_key(body)
            hist_only = keys is not None and key not in keys and own_digests is None
            if key is None or (hist_only and key not in hist_keys):
                continue
            head, pers, _n0, temp = _host().split_cell(body)
            if own_digests is None and lost_in.get(key) == n.lower():
                if not hist_only:
                    cells_of[n.lower()].add(key)
                continue                         # its version of this place is set aside
            if own_digests is None and not hist_only:
                cells_of[n.lower()].add(key)
                labels.setdefault(key, label)
                st = _host()._cell_settings(head)
                if st:
                    settings[key].append((n.lower(), st))
            pts = []
            for bi, block in enumerate(pers + temp):
                bk = _host().block_key(block, mast, n.lower())
                if bk is None:
                    continue
                if own_digests is not None:
                    if bk in own_digests:
                        own_digests[bk] = _host().block_digest(block)
                    continue
                oid = next((_host().cstr(d) for s, d in block if s == "NAME"), "")
                deleted = any(s == "DELE" for s, _d in block)
                if own_digests is None:            # every version of every reference, for mwfloatfix_data.json
                    dd = next((d for s, d in block if s == "DATA" and len(d) >= 24), None)
                    sc = next((struct.unpack_from("<f", d)[0] for s, d in block if s == "XSCL" and len(d) >= 4), 1.0)
                    ref_hist[key].setdefault(bk, []).append(
                        (ix, n.lower(), oid, struct.unpack_from("<3f", dd) if dd else None, sc, deleted))
                    if hist_only:
                        continue
                # the last version of each door's destination (.esm files are read after the .esp files,
                # so the load order position decides, not the reading order)
                dt = next((d for s, d in block if s == "DODT" and len(d) >= 24), None)
                prev = door_final.get(bk)
                if (dt is not None or (deleted and prev)) and (prev is None or prev[0] <= pos[n.lower()]):
                    if dt is None:
                        door_final[bk] = (pos[n.lower()],) + prev[1:5] + (True,)
                    else:
                        dn = next((_host().cstr(d).lower() for s, d in block if s == "DNAM"), "")
                        dd = next((d for s, d in block if s == "DATA" and len(d) >= 24), None)
                        to = struct.unpack_from("<6f", dt)
                        door_final[bk] = (pos[n.lower()], key, struct.unpack_from("<3f", dd) if dd else None,
                                          dn, (to[0], to[1], to[2], to[5]), deleted)
                if bk[0] == n.lower():
                    if deleted:
                        continue
                    dd = next((d for s, d in block if s == "DATA" and len(d) >= 24), None)
                    if dd is not None:
                        x, y, z, rx, ry, rz = struct.unpack_from("<6f", dd)
                        sc = next((struct.unpack_from("<f", d)[0] for s, d in block if s == "XSCL" and len(d) >= 4), 1.0)
                        pts.append((oid, x, y, z, bk, "p" if bi < len(pers) else "t", (rx, ry, rz), sc))
                        if key[0] == "i":
                            own_pos[key][bk] = (oid, x, y, z, n.lower())
                else:
                    if deleted and key[0] == "i":
                        deletions[key][n.lower()].add(bk)
                    elif key[0] == "i":            # moved by a later plugin (a patch): where it ends up
                        dd = next((d for s, d in block if s == "DATA" and len(d) >= 24), None)
                        if dd is not None and moved.get((key, bk), (-1,))[0] < pos[n.lower()]:
                            moved[(key, bk)] = (pos[n.lower()],) + struct.unpack_from("<3f", dd)
                    if not esm:
                        edits[bk].append((n.lower(), _host().block_digest(block), deleted, oid, key))
            if pts:
                new_objs[key][n.lower()] = pts

    print(f"  Reading cells in {len(order)} plugins...", file=sys.stderr)
    for n, p in order:                     # the .esp files first: they decide which cells matter
        if not n.lower().endswith(".esm"):
            read(n, p)
    esp_cells = set(new_objs) | set(settings)
    # Keep patch masters for safe disable decisions above, and use only current patch records below.
    ours_hist = _host().filter_cell_fixes(args, ours_hist)
    for n, p in ours_hist:                 # an auto-merged plugin's cells are only in the auto-merge now
        if n.lower() == _host().AUTO_MERGE_NAME.lower():
            esp_cells |= _cell_keys_of(p)
    # every cell or land an .esp touches: the .esm versions there are what its changes are measured against
    esp_touched = {k for pl, ks in cells_of.items() if not pl.endswith(".esm") for k in ks} | {("e",) + g for g in land_v}
    for n, p in order:
        if n.lower().endswith(".esm"):
            read(n, p, keys=esp_cells, hist_keys=esp_touched)
    for n, p in ours_hist:
        read(n, p, keys=set(), hist_keys=esp_touched)
    for (key, bk), (_pi, x, y, z) in moved.items():
        v = own_pos.get(key, {}).get(bk)
        if v is not None and pos.get(v[4], -1) < _pi:
            own_pos[key][bk] = (v[0], x, y, z, v[4])
    ours_l = [n.lower() for n, _p in ours_hist]
    if aux_only:
        if not ours_hist or _host().CELL_WINNER_PATCH.lower() not in ours_l:
            print(f"  (suite data built without {_host().CELL_WINNER_PATCH}: it isn't in this load order)", file=sys.stderr)
        return write_suite_data(args, plugins, order, ref_hist, land_v, labels, name_of, deps, new_objs, pos,
                                cells_of, own_pos, deletions, door_final, ours_hist)
    # the master's own version of each contested reference, so unchanged ("dirty") copies don't count
    contested = {bk: v for bk, v in edits.items() if len({d for _p, d, _x, _o, _k in v}) > 1
                 and len({p for p, *_r in v}) > 1}
    by_owner = defaultdict(dict)
    for bk in contested:
        by_owner[bk[0]][bk] = None
    for owner, want in by_owner.items():
        p = dict((n.lower(), pp) for n, pp in order).get(owner)
        if p:
            read(name_of[owner], p, keys=set(), own_digests=want)

    pairs = defaultdict(lambda: {"place": [], "refs": [], "settings": [], "score": 0})

    def pair_key(a, b):
        return (a, b) if pos[a] < pos[b] else (b, a)

    # 1. new objects in the same spot
    for key, per in new_objs.items():
        big = [(pl, pts) for pl, pts in per.items() if len(pts) >= min_new]
        if len(big) < 2:
            continue
        radius = 256.0 if key[0] == "e" else 128.0
        for i in range(len(big)):
            for j in range(i + 1, len(big)):
                (a, pa), (b, pb) = big[i], big[j]
                if related(a, b):
                    continue
                grid = defaultdict(list)
                for o in pb:
                    grid[(int(o[1] // radius), int(o[2] // radius))].append(o)
                close, dup, example = 0, 0, None
                for o in pa:
                    gx, gy = int(o[1] // radius), int(o[2] // radius)
                    near = [q for dx in (-1, 0, 1) for dy in (-1, 0, 1) for q in grid.get((gx + dx, gy + dy), ())
                            if (q[1] - o[1]) ** 2 + (q[2] - o[2]) ** 2 <= radius * radius and abs(q[3] - o[3]) <= radius]
                    if near:
                        close += 1
                        example = example or (o[0], near[0][0])
                        if any(q[0].lower() == o[0].lower() and (q[1] - o[1]) ** 2 + (q[2] - o[2]) ** 2 < 64 for q in near):
                            dup += 1
                frac = close / min(len(pa), len(pb))
                if close < 3:
                    continue
                major = close >= 10 and frac >= 0.25
                pk = pair_key(a, b)
                if dup:
                    example = next(((o[0], o[0]) for o in pa for q in grid.get((int(o[1] // radius), int(o[2] // radius)), ())
                                    if q[0].lower() == o[0].lower() and (q[1] - o[1]) ** 2 + (q[2] - o[2]) ** 2 < 64), example)
                pairs[pk]["place"].append((key, len(per[pk[0]]), len(per[pk[1]]), close, dup, example, major))
                pairs[pk]["score"] += (100 if major else 10) + close + 5 * dup
    # 2. the same placed objects changed differently
    master_dig = {}
    for owner, want in by_owner.items():
        master_dig.update(want)
    for bk, v in contested.items():
        md = master_dig.get(bk)
        real = [(p, d, x, o, k) for p, d, x, o, k in v if d != md]
        for i in range(len(real)):
            for j in range(i + 1, len(real)):
                a, b = real[i], real[j]
                if a[0] == b[0] or a[1] == b[1] or related(a[0], b[0]):
                    continue
                pk = pair_key(a[0], b[0])
                pairs[pk]["refs"].append((a[4], a[3] or b[3], a[2] or b[2]))
                pairs[pk]["score"] += 2
    # 3. cell settings
    for key, hist in settings.items():
        base = {}
        for pl, st in hist:
            if pl.endswith(".esm"):
                base.update(st)
        for field in _host().CELL_SETTING_NAMES:
            ch = [(pl, st[field]) for pl, st in hist if not pl.endswith(".esm") and field in st
                  and st[field] != base.get(field)]
            for i in range(len(ch)):
                for j in range(i + 1, len(ch)):
                    (a, va), (b, vb) = ch[i], ch[j]
                    if a == b or va == vb or related(a, b):
                        continue
                    pk = pair_key(a, b)
                    later_v, earlier_v = (vb, va) if pos[b] > pos[a] else (va, vb)
                    pairs[pk]["settings"].append((key, field, earlier_v, later_v))
                    pairs[pk]["score"] += 3
    pairs = {k: v for k, v in pairs.items() if not (quiet & set(k))}
    if getattr(args, "only", None):
        only = {o.lower() for o in args.only}
        pairs = {k: v for k, v in pairs.items() if k[0] in only or k[1] in only}
    def cell_name(key):
        lab = (labels.get(key) or "").strip()
        if key[0] == "i":
            return f"'{lab}'"
        return f"{lab}" if lab and not lab.startswith("(") else f"Wilderness ({key[1]}, {key[2]})"

    total_new = Counter()
    for per in new_objs.values():
        for pl, pts in per.items():
            total_new[pl] += len(pts)
    for (a, b), c in pairs.items():                 # nearly everything placed twice: two versions of one mod
        dups = sum(p[4] for p in c["place"])
        c["doubled"] = dups >= 20 and dups >= 0.6 * min(total_new[a], total_new[b])
        c["dups"] = dups
        if c["doubled"]:
            c["score"] += 100000
    # a patch for both - a plugin with both as masters that has records for every cell where they conflict -
    # has already decided those cells: the conflict is void. One that covers only some cells is mentioned.
    patched = {}
    active = list(pos)
    for (a, b), c in list(pairs.items()):
        cells = {t[0] for t in c["place"]} | {t[0] for t in c["refs"]} | {t[0] for t in c["settings"]}
        best, best_n = [], 0
        for pl in active:
            if pl in (a, b) or not ({a, b} <= deps(pl)):
                continue
            n = len(cells & cells_of.get(pl, set()))
            if n == len(cells):
                best.append(pl)
            elif n > best_n:
                best_n, partial = n, pl
        if best:
            patched[(a, b)] = (c, best)
            del pairs[(a, b)]
        elif best_n:
            c["patched_some"] = (partial, best_n, len(cells))
    def cell_ctx():
        return {"pairs": pairs, "name_of": name_of, "total_new": total_new, "pos": pos, "masters": masters,
                "doubled": lambda: _host().doubled_objects(args, order, new_objs, pos, name_of, deps, cells_of),
                "overlaps": lambda: _host().overlap_objects(order, new_objs, pos, name_of, deps, cells_of,
                                                    _host().doubled_objects(args, order, new_objs, pos, name_of, deps,
                                                                    cells_of)),
                "edits": edits, "ref_hist": ref_hist}
    if not collect:
        if master_errors and (incompatible_only or getattr(args, "only_incompatible", False)):
            print("ERROR: cannot check incompatible plugins until unreadable plugins are repaired.",
                  file=sys.stderr)
            return 2
        for rows in (*moved_land_vers.values(), *moved_cells.values()):
            rows.sort(key=lambda row: row[0])
        grids = {grid: (pi, off) for grid, rows in moved_pgrds.items()
                 for pi, off, nm in [max((r for r in rows if r[2] not in moved_interiors), default=(-1, 0, ""))]
                 if pi >= 0}
        world = _host().Placements(order, moved_cells, moved_land_vers, masters)
        land_pairs = _host().incompatible_land_plugins(world, grids, ((owner, commands)
                                                 for _pi, owner, commands in moved_scripts.values()))
        possible_land = []
        for (owner, mover), evidence in land_pairs.items():
            if getattr(args, "only", None) and not ({owner, mover} & {n.lower() for n in args.only}):
                continue
            if not evidence["requires_choice"]:
                possible_land.append((owner, mover, evidence))
                continue
            pk = pair_key(owner, mover)
            if pk in patched:
                pairs[pk] = patched.pop(pk)[0]
            c = pairs.setdefault(pk, {"place": [], "refs": [], "settings": [], "score": 0,
                                      "doubled": False, "dups": 0})
            c["incompatible"] = evidence
            c["score"] += 1000000
        if possible_land and not incompatible_only:
            print(f"  Moved land: {len(possible_land)} plugin pair(s) have old-site objects without evidence "
                  "of an unrepairable terrain, pathgrid or script conflict; review them:")
            for owner, mover, evidence in possible_land[:10]:
                print(f"      {name_of[owner]} vs {name_of[mover]}: {len(evidence['cells'])} cell(s)")
            if len(possible_land) > 10:
                print(f"      ... and {len(possible_land) - 10} more")
        if incompatible_only:
            incompatible = [(a, b) for (a, b), c in pairs.items() if c.get("incompatible")]
            if not incompatible:
                merged = OUR.generated_lower(_host().read_merge_record(os.path.dirname(os.path.abspath(args.data_dir))))
                if keep is not None and not (merged & set(pos)):
                    keep["ctx"] = cell_ctx()
                return 0
            if _host().preserve_saves(args) == "strict":
                print("WARNING: incompatible moved-land plugins are active (--preserve-saves=strict keeps them):",
                      file=sys.stderr)
                for a, b in incompatible:
                    print(f"  {name_of[a]} vs {name_of[b]}", file=sys.stderr)
                return 0
            if not _host().cell_conflicts_interactive(args):
                print("ERROR: incompatible moved-land plugins must be resolved before building or merging:",
                      file=sys.stderr)
                for a, b in incompatible:
                    print(f"  {name_of[a]} vs {name_of[b]}", file=sys.stderr)
                print("Run --cell-conflicts interactively, or unmerge first if these plugins are merged.",
                      file=sys.stderr)
                return 2
    if collect:
        return cell_ctx()
    doors_at, arrivals = defaultdict(list), defaultdict(list)
    for bk, (_pi, ckey, at, dest, to, dele) in door_final.items():
        if dele:
            continue
        arrivals[dest].append(to)
        doors_at[ckey].append((at, dest, to))
    lost = []
    print("  Working through rearranged cells and stranded doors, please be patient...", file=sys.stderr, flush=True)
    _host().report_rearranged(order, own_pos, deletions, new_objs, labels, pos, name_of, deps, cells_of,
                      doors_at, arrivals, lost)

    def write_auxiliary():
        if args.dry_run:
            return
        if _host().IN_FULL and not _host().FULL_FINAL_PASS:
            # --full's last --fix rewrites all of this from the final load order; only the stranded objects are
            # needed sooner (Cell Fixes reads them for doors that arrive among them)
            print("  MWSE suite data (mwcollide, mwfloatfix, distant land, mwperformers, quests): written by --full's "
                  "last step, from the final load order")
            try:
                _host().write_stranded_data(args, order, lost)
            except (OSError, ValueError) as e:
                print(f"  (could not write {_host().STRANDED_DATA}: {e})", file=sys.stderr)
            return
        try:
            _host().write_collide_data(args, order, new_objs, labels, pos, name_of, deps, cells_of)
        except (OSError, ValueError) as e:
            print(f"  (could not write {_host().COLLIDE_DATA}: {e})", file=sys.stderr)
        try:
            _host().write_float_data(args, order, ref_hist, land_v, labels, name_of, deps,
                             ours=ours_l, ours_names=[n for n, _p in ours_hist])
        except (OSError, ValueError) as e:
            print(f"  (could not write mwfloatfix_data.json: {e})", file=sys.stderr)
        try:
            _host().write_performer_data(args, order, ref_hist, labels)
        except (OSError, ValueError) as e:
            print(f"  (could not write {_host().PERFORMERS_DATA}: {e})", file=sys.stderr)
        try:
            _host().write_quest_data(args, order)
        except (OSError, ValueError, _host().FormatError) as e:
            print(f"  (could not write {_host().QUESTS_DATA}: {e})", file=sys.stderr)
        print("  Working through distant land (which hidden objects to leave out of it), please be patient...",
              file=sys.stderr, flush=True)
        try:
            _host().write_ghost_statics(os.path.dirname(os.path.abspath(args.data_dir)), args.data_dir, plugins)
        except (OSError, ValueError, _host().FormatError) as e:
            print(f"  (could not write the distant land overrides: {e})", file=sys.stderr)
        try:
            _host().write_stranded_data(args, order, lost)
        except (OSError, ValueError) as e:
            print(f"  (could not write {_host().STRANDED_DATA}: {e})", file=sys.stderr)

    if not pairs and not patched:
        print("  No conflicts found between plugins that don't know about each other.")
        write_auxiliary()
        return 0
    if patched:
        print(f"  {len(patched)} pair(s) already handled by a patch (a plugin made for both, covering every cell "
              f"where they conflict); not counted below:")
        for (a, b), (c, pls) in sorted(patched.items(), key=lambda kv: -kv[1][0]["score"]):
            print(f"    {name_of[a]}  vs  {name_of[b]}: patched by {', '.join(name_of[x] for x in pls)}")
        if not pairs:
            print("  No other conflicts.")
            write_auxiliary()
            return 0
    # pairs whose only trouble is a few objects near each other (no layout clash, no object changed both
    # ways, no cell setting, nothing placed twice): mwcollide hides what actually overlaps as the cell loads,
    # and the rest is just two mods' clutter side by side. Counted, not asked about.
    def collide_only(c):
        return (not c["refs"] and not c["settings"] and not c.get("doubled") and c["place"]
                and not c.get("incompatible") and not any(p[6] for p in c["place"]))
    by_collide = {k: c for k, c in pairs.items() if collide_only(c)}
    if by_collide:
        pairs = {k: c for k, c in pairs.items() if k not in by_collide}
        print(f"  {len(by_collide)} pair(s) only put a few objects near each other: mwcollide hides the ones that "
              f"overlap as the cell loads; not counted below (--conflict-all-places lists them)")
        if getattr(args, "conflict_all_places", False):
            for (a, b), c in sorted(by_collide.items(), key=lambda kv: -kv[1]["score"]):
                print(f"    {name_of[a]}  vs  {name_of[b]}: {sum(p[3] for p in c['place'])} object(s) near each "
                      f"other in {len(c['place'])} cell(s)")
        if not pairs:
            print("  No other conflicts.")
            write_auxiliary()
            return 0
    ranked = sorted(pairs.items(), key=lambda kv: -kv[1]["score"])
    majors = [kv for kv in ranked if any(p[6] for p in kv[1]["place"]) or len(kv[1]["refs"]) >= 20]
    doubled = [kv for kv in ranked if kv[1]["doubled"]]
    print(f"  {len(pairs)} pair(s) of plugins conflict; {len(majors)} major"
          + (f", {len(doubled)} of them DOUBLED (the same objects placed twice)" if doubled else "")
          + ". Most serious first.")
    print("  (pairs where one plugin is a master of the other are left out: one was made with the other in view)")
    shown = ranked if args.conflict_all else ranked[:args.conflict_top]
    remembered = _host().read_conflict_answers(os.path.dirname(os.path.abspath(args.data_dir)))
    _rp = MP.state_path(os.path.dirname(os.path.abspath(args.data_dir)), _host().RULES_FILE)
    _rules = ordering_rules_or_warn(_rp)          # every [Order]/[Exact]/[Near*] rule in the rules file

    def ruled_first(a, b):
        """The plugin your rules load first of the two, or None."""
        for r in _rules:
            if a in r and b in r:
                return a if r.index(a) < r.index(b) else b
        return None

    def answer_text(a, b):
        r_ = remembered.get("|".join(sorted((a, b))))
        if not r_ or r_.get("do") == "skip":
            first = ruled_first(a, b)
            if first:
                second = b if first == a else a
                return (f"decided by an [Order] rule in {_host().RULES_FILE}: {name_of.get(second, second)} loads after "
                        f"{name_of.get(first, first)}, so its version wins; not asked")
            if a.lower().endswith(".esm") != b.lower().endswith(".esm"):
                return ("not asked: an .esm always loads before an .esp, so the .esp's version wins and no "
                        "order can change it (turn one off, or a patch that moves one, if it looks wrong)")
            return "no answer yet (you'll be asked)"
        who, when = r_.get("plugin", ""), r_.get("when", "")
        other = next((x for x in r_.get("pair", []) if x.lower() != who.lower()), "the other")
        what = {"order": f"{other} wins ([Order] rule: {who} loads first)",
                "cell": f"{who}'s version of the rebuilt interior(s) wins (Cell Fixes)",
                "keep": f"{who} keeps winning (confirmed; an .esm always loads first)",
                "off": f"turn off {who}",
                "skip": "skipped (left as it is)"}.get(r_.get("do"), str(r_.get("do")))
        return what + (f"  [{when}]" if when else "")

    for (a, b), c in shown:
        major = any(p[6] for p in c["place"]) or len(c["refs"]) >= 20
        kind = "INCOMPATIBLE" if c.get("incompatible") else "DOUBLED" if c["doubled"] else "MAJOR" if major else "minor"
        print(f"\n=== {kind}: {name_of[a]}  vs  {name_of[b]}")
        print("    your answer: " + ("one side must be turned off" if c.get("incompatible") else answer_text(a, b)))
        if c.get("incompatible"):
            evidence = c["incompatible"]
            print(f"    moved land leaves {', '.join(sorted(evidence['evidence']))} at the old location in "
                  f"{len(evidence['cells'])} cell(s); choose which plugin and its dependents to keep")
        if c["doubled"]:
            print(f"    {c['dups']} identical objects are placed twice in the same spot (of {total_new[a]} and "
                  f"{total_new[b]} new objects): these look like two versions of the same mod, or one already "
                  f"contains the other. Keep only one of them active")
        print(f"    {name_of[b]} loads later, so where they disagree its version wins")
        if c.get("patched_some"):
            pl, k, t = c["patched_some"]
            print(f"    {name_of[pl]} patches the two of them, but only in {k} of the {t} cell(s) where they conflict")
        if c["place"]:
            places = sorted(c["place"], key=lambda t: -t[3])
            print(f"    builds in the same spot in {len(places)} cell(s):")
            for key, na, nb, close, dup, ex, mj in places[:6]:
                extra = f"; {dup} identical object(s) placed twice" if dup else ""
                print(f"      {cell_name(key)}: adds {na} vs {nb} new objects, {close} of them within "
                      f"{'256' if key[0] == 'e' else '128'} units of the other's{extra}"
                      + (f" (e.g. '{ex[0]}' next to '{ex[1]}')" if ex else ""))
            if len(places) > 6:
                print(f"      ... and {len(places) - 6} more cell(s)")
        if c["refs"]:
            cells = Counter(k for k, _o, _d in c["refs"])
            dels = sum(1 for _k, _o, d in c["refs"] if d)
            print(f"    both change {len(c['refs'])} of the same placed objects differently"
                  + (f" ({dels} deleted by one of them)" if dels else "") + ", in " +
                  ", ".join(f"{cell_name(k)} ({n})" for k, n in cells.most_common(4))
                  + (f" and {len(cells) - 4} more cell(s)" if len(cells) > 4 else ""))
        if c["settings"]:
            print("    both change the same cell settings:")
            for key, field, ev, lv in c["settings"][:5]:
                print(f"      {cell_name(key)} {_host().CELL_SETTING_NAMES[field]}: {_host()._show_setting(field, ev)}  ->  "
                      f"{_host()._show_setting(field, lv)} (wins)")
            if len(c["settings"]) > 5:
                print(f"      ... and {len(c['settings']) - 5} more")
        if c.get("incompatible"):
            print("    -> load order alone cannot safely repair this moved-land conflict")
        elif c["doubled"]:
            pass
        elif c["place"]:
            print("    -> the two build over each other: expect overlapping or floating objects. Usually only "
                  "one of them should be used there, or a compatibility patch that moves one")
        elif c["refs"] or c["settings"]:
            print(f"    -> if {name_of[a]}'s changes should win, load it after {name_of[b]} "
                  f"(an [Order] rule); if both matter, a patch that combines them is needed")
    if len(ranked) > len(shown):
        print(f"\n  ... and {len(ranked) - len(shown)} smaller conflict(s) (--conflict-all lists them all)")
    interactive = _host().cell_conflicts_interactive(args)
    if interactive or (getattr(args, "use_answers", False) and not args.dry_run):
        # every pair is asked (or replayed), not only the ones printed above: --conflict-top limits the summary
        ask_ranked = ([(k, c) for k, c in ranked if c.get("incompatible")]
                      if getattr(args, "only_incompatible", False) else ranked)
        if ask_ranked:
            rc = conflict_session(args, ask_ranked, name_of, masters, total_new, plugins, labels)
            if rc:
                return rc
            current = _host().read_load_order(args) or []
            if {n.lower() for n in current} != {n.lower() for n, _p in plugins}:
                lookup = _host().index_dir(os.path.abspath(args.data_dir))
                missing = [n for n in current if n.lower() not in lookup]
                if missing:
                    print("ERROR: cannot rebuild conflict data; active plugins are missing: " + ", ".join(missing),
                          file=sys.stderr)
                    return 2
                again = copy.copy(args)
                again.no_interactive, again.use_answers, again.only_new = True, False, False
                print("  Load order changed: refreshing conflict data for the remaining plugins.")
                return _host().run_cell_conflicts(again, [(n, lookup[n.lower()]) for n in current])
            write_auxiliary()
            return 0
    _host().save_pending_cell_conflicts(args, ranked)
    if any(c.get("incompatible") for _k, c in ranked):
        print("\nERROR: incompatible moved-land plugins need a choice before building patches. "
              "Run --cell-conflicts interactively.")
        return 0 if args.dry_run else 2
    write_auxiliary()
    return 0


# --------------------------------------------------------------------------
# Who uses whose objects: a plugin can be turned off only if no other active plugin relies on what it adds
# --------------------------------------------------------------------------


NEW_CONFLICTS_FILE = "mwdialog_new_conflicts.txt"     # pairs the last --use-answers run had no answer for


POSTPONED = []                                       # pairs postponed ([s]) in this session



CELL_CONFLICTS_FILE = "mwdialog_cell_conflicts.txt"   # full --cell-conflicts list and answers; rewritten each run
_CELL_CONFLICT_LOGGING = False


class _ConflictTee:
    """Write to the console (or --full's filter) and to the fresh cell-conflicts file."""
    def __init__(self, primary, log):
        self._primary = primary
        self._log = log

    def write(self, text):
        n = self._primary.write(text)
        self._log_safely("write", text)
        return n

    def flush(self):
        self._primary.flush()
        self._log_safely("flush")

    def _log_safely(self, what, *a):
        """A full disk or a lost file stops the conflicts file, never the session the user is answering."""
        if self._log is None:
            return
        try:
            getattr(self._log, what)(*a)
        except OSError as e:
            self._log = None
            self._primary.write(f"\n  WARNING: {CELL_CONFLICTS_FILE} could not be written ({e}); "
                                "the list goes on here only.\n")

    def __getattr__(self, name):
        return getattr(self._primary, name)


def run_cell_conflicts(args, plugins, collect=False, incompatible_only=False, aux_only=False, keep=None):
    """--cell-conflicts. A full run also writes its complete list and answers to CELL_CONFLICTS_FILE,
    overwriting the old file each time; --full's console filter does not touch the file. A dry run writes nothing."""
    global _CELL_CONFLICT_LOGGING
    if collect or incompatible_only or aux_only or _CELL_CONFLICT_LOGGING or getattr(args, "dry_run", False):
        return _run_cell_conflicts(args, plugins, collect=collect, incompatible_only=incompatible_only,
                                   aux_only=aux_only, keep=keep)
    game_dir = os.path.dirname(os.path.abspath(args.data_dir))
    path = MP.state_path(game_dir, CELL_CONFLICTS_FILE)
    try:
        log = open(path, "w", encoding="utf-8", errors="replace", newline="")
    except OSError as e:
        print(f"  WARNING: could not write {CELL_CONFLICTS_FILE}: {e}", file=sys.stderr)
        return _run_cell_conflicts(args, plugins, collect=collect, incompatible_only=incompatible_only,
                                   aux_only=aux_only, keep=keep)
    old = sys.stdout
    sys.stdout = _ConflictTee(old, log)
    _CELL_CONFLICT_LOGGING = True
    try:
        return _run_cell_conflicts(args, plugins, collect=collect, incompatible_only=incompatible_only,
                                   aux_only=aux_only, keep=keep)
    finally:
        sys.stdout = old
        _CELL_CONFLICT_LOGGING = False
        try:
            log.flush()
            log.close()
        except OSError:
            pass
        print(f"  Full cell conflict list and answers: {path}")

def conflict_rule_backup_path(rules_path):
    return _host().stamped_backup(rules_path)


def conflict_choice(index, total, kind, a, b, conflict, labels, options, default,
                    off_plans, blockers, active_names, lua_named):
    return input("  > ").strip().lower()


def move_conflict_plugins(args, names):
    return _host().move_doubled_plugins(args, names)


def rollback_conflict_moves(moved):
    for source, target in reversed(moved):
        if os.path.exists(source):
            raise FileExistsError(f"Cannot restore {source}: a file already exists")
        os.replace(target, source)


def conflict_session(args, ranked, name_of, masters, total_new, plugins=(), labels=None):
    """The session, then: if you postponed any, an offer to go over them again - from scratch, so the
    blacklist, the load order (plugins turned off meanwhile), the rules and your answers are read anew,
    and only what is still unanswered is asked."""
    POSTPONED.clear()
    rc = _conflict_session(args, ranked, name_of, masters, total_new, plugins, labels)
    import mwdialog_console as _MC
    if POSTPONED and not args.dry_run and not getattr(args, "use_answers", False) and _MC.stdin_interactive():
        try:
            ans = input(f"\nYou put off {len(POSTPONED)} conflict(s). Go over them again now (everything is read "
                        f"again first: blacklist, turned-off plugins, rules, answers)? [y/N] ").strip().lower()
        except EOFError:
            ans = "n"
        if ans in ("y", "yes"):
            argv2 = [args.data_dir, "--cell-conflicts", "--only-new"]
            if args.ini:
                argv2 += ["--ini", args.ini]
            return _host().main(argv2)
    return rc


def _conflict_session(args, ranked, name_of, masters, total_new, plugins=(), labels=None):
    """--cell-conflicts in a console: go through the conflicts, most serious first, and for each one
    add an [Order] rule (either way) or turn one of the two plugins off. Offers --sort at the end."""
    game_dir = os.path.dirname(os.path.abspath(args.data_dir))
    rules_path = MP.state_path(game_dir, _host().RULES_FILE)
    needed = {m for ms in masters.values() for m in ms}            # masters of something active
    # what earlier runs of this session added is replaced, not added to: this run's answers are the ones that count
    text = open(rules_path, encoding="cp1252", errors="replace").read() if os.path.exists(rules_path) else ""
    own_text, earlier = _host().split_conflict_rules(text)
    existing = _host().ordering_rules(_host().parse_rules(rules_path, own_text)[0])
    earlier_l = {(a.lower(), b.lower()) for a, b in earlier}
    remove_earlier = earlier and not args.dry_run and not getattr(args, "only_incompatible", False)
    if remove_earlier:
        # wiped before anything is read or asked: this session starts from your own rules only
        shutil.copy2(rules_path, conflict_rule_backup_path(rules_path))
        with _host().atomic_open(rules_path, encoding="cp1252", errors="replace", newline="\r\n") as f:
            f.write(own_text)
        print(f"\nRemoved the {len(earlier)} [Order] rule(s) earlier --cell-conflicts runs added to {_host().RULES_FILE} "
              f"(backed up first); a pair an earlier run decided shows what it chose.")

    def has_rule(first, second):
        return any(first in r and second in r and r.index(first) < r.index(second) for r in existing)

    labels = labels or {}
    winners = _host().read_cell_winners(game_dir)
    new_winners = {}

    def rebuilt(c):
        """The interiors both rebuilt (major: much of each built over the other)."""
        return [p[0] for p in c["place"] if p[6] and p[0][0] == "i"]

    def chosen(a, b, c):
        cs = rebuilt(c)
        return bool(cs) and all(k[1] in winners and {winners[k[1]][1].lower(), winners[k[1]][2].lower()} == {a, b}
                                for k in cs)

    new_rules, turned_off = [], []
    lost = []                                        # plugins that now always lose (not asked about again)
    active_names = {n.lower(): n for n, _p in plugins}
    active_merges = ({_host().AUTO_MERGE_NAME.lower()} | {n.lower() for n in _host().read_merge_record(game_dir)}) & active_names.keys()
    generated = [n for n, _p in plugins if _host().is_our_patch(n)]
    lua_named = _host().lua_required_plugins(args.data_dir) if plugins else set()
    answers = _host().read_conflict_answers(game_dir)        # last time's answers: the defaults
    answered = {}
    only_new = bool(getattr(args, "only_new", False))       # --only-new: replay answered pairs, ask the new ones
    use_all = bool(getattr(args, "use_answers", False))     # --use-answers: last time's answer for every pair
    if use_all and _host().cell_conflicts_interactive(args):        # someone is there: the pairs with no answer are asked
        use_all, only_new = False, True
    auto_known = False                                       # [a]: the same, but new pairs are still asked

    def forget_now(k):
        """An old "skip" answer is dropped: a postponed pair has no answer."""
        if args.dry_run:
            return
        cur = _host().read_conflict_answers(game_dir)
        if cur.pop(k, None) is not None:
            _host().write_conflict_answers(game_dir, cur)
        answers.pop(k, None)

    def save_now(k):
        """Each answer is written to the answers file the moment it's given: a crash or a closed window
        loses nothing. Run again and those pairs come back answered ([a] or --only-new takes them)."""
        if args.dry_run or getattr(args, "use_answers", False) and use_all:
            return
        cur = _host().read_conflict_answers(game_dir)
        cur[k] = answered[k]
        _host().write_conflict_answers(game_dir, cur)
    unanswered = []                                         # pairs with no answer yet (left for you)
    # An .esm always loads before every .esp, so an [Order] rule can't change who wins between them:
    # list those pairs as warnings and only ask about the rest.
    # (one that both rebuilt an interior is still asked: whose version of the place wins doesn't depend on order)
    mixed = lambda k: k[0].endswith(".esm") != k[1].endswith(".esm")
    esm_vs_esp = [(k, c) for k, c in ranked if mixed(k) and not rebuilt(c) and not c.get("incompatible")]
    if esm_vs_esp:
        print("\n" + "=" * 70 + f"\nWARNINGS: {len(esm_vs_esp)} conflict(s) between an .esm and an .esp"
              "\n(an .esm always loads first, so the .esp always wins; no [Order] rule can change that)\n" + "=" * 70)
        for (a, b), c in esm_vs_esp:
            esm, esp = (name_of[a], name_of[b]) if a.endswith(".esm") else (name_of[b], name_of[a])
            parts = []
            if c["place"]:
                parts.append(f"same spot in {len(c['place'])} cell(s)")
            if c["refs"]:
                parts.append(f"{len(c['refs'])} same objects")
            if c["settings"]:
                parts.append(f"{len(c['settings'])} cell setting(s)")
            extra = f"; {c['dups']} objects placed twice" if c.get("doubled") else ""
            print(f"  WARN {esp} overrides {esm}: {', '.join(parts)}{extra}")
        ranked = [(k, c) for k, c in ranked if not mixed(k) or rebuilt(c) or c.get("incompatible")]
    # interiors where you already chose whose version wins: decided
    picked = [(k, c) for k, c in ranked if not c.get("incompatible") and chosen(k[0], k[1], c)]
    if picked:
        print("\n" + "=" * 70 + f"\nREBUILT INTERIORS ALREADY CHOSEN: {len(picked)} conflict(s) (not asked; "
              f"{_host().CELL_WINNERS_FILE})\n" + "=" * 70)
        for (a, b), c in picked:
            for k in rebuilt(c):
                cell, w, _l = winners[k[1]]
                print(f"  WARN '{cell}': {w}'s version wins ({name_of[a]} vs {name_of[b]})")
        picked_keys = {k for k, _c in picked}
        ranked = [(k, c) for k, c in ranked if k not in picked_keys]
    # pairs your own rules already order: decided, so only a warning
    ruled = [(k, c) for k, c in ranked if not c.get("incompatible")
             and (has_rule(k[0], k[1]) or has_rule(k[1], k[0]))]
    if ruled:
        print("\n" + "=" * 70 + f"\nALREADY DECIDED BY YOUR RULES: {len(ruled)} conflict(s) (not asked)\n" + "=" * 70)
        for (a, b), c in ruled:
            first, second = (a, b) if has_rule(a, b) else (b, a)
            extra = f"; {c['dups']} objects placed twice" if c.get("doubled") else ""
            print(f"  WARN {name_of[second]} wins over {name_of[first]} where they conflict (your [Order] rule){extra}")
        ruled_keys = {k for k, _c in ruled}
        ranked = [(k, c) for k, c in ranked if k not in ruled_keys]
    if not ranked:
        print("\nNo conflicts left to decide.")
        return 0
    # a plugin kept against an incompatible partner wins its other incompatible pairs without asking
    kept_winners = set()
    # plugins that already lost an INCOMPATIBLE choice (loser, winner): resolved for as long as the winner is active
    loss_records = _host().read_incompatible_losers(game_dir)
    present = {n.lower() for n in active_names} | _host().merged_away(game_dir, os.path.abspath(args.data_dir))

    def standing_wins(n):
        """The plugins `n` lost an incompatibility to that are still here (active, and not turned off in this run)."""
        gone = {x.lower() for x, _w in turned_off}
        return [w for l, w in loss_records if l == n and w in present and w not in gone]

    strict_saves = _host().preserve_saves(args) == "strict"    # no plugin is turned off: such answers are reported only
    for (a_, b_), c_ in ranked:
        last_ = answers.get("|".join(sorted((a_, b_)))) or {}
        if c_.get("incompatible") and last_.get("do") == "off" and last_.get("plugin"):
            kept_winners.add(b_ if last_["plugin"].lower() == a_ else a_)
    _use = []

    def use_index():
        """Which plugins use which objects: read fresh once for the session, then reused."""
        if not _use:
            _use.append(_host().object_use(plugins, refresh=True))
        return _use[0]

    print("\n" + "=" * 70 + "\nCHOOSE WHAT TO DO (most serious first; Enter takes last time's answer, or skips; "
          "s skips, a takes last time's answers for the rest, q stops)\n" + "=" * 70)
    for i, ((a, b), c) in enumerate(ranked, 1):
        if a in {x.lower() for x, _w in turned_off} or b in {x.lower() for x, _w in turned_off}:
            continue
        if a in {x.lower() for x in lost} or b in {x.lower() for x in lost}:
            continue                                 # one of them now always loses: nothing left to decide
        A, B = name_of[a], name_of[b]
        kind = ("INCOMPATIBLE" if c.get("incompatible") else "DOUBLED" if c.get("doubled") else
                "MAJOR" if (any(p[6] for p in c["place"]) or len(c["refs"]) >= 20) else "minor")
        pair_key = "|".join(sorted((a, b)))
        last = answers.get(pair_key) or {}
        if last.get("do") == "skip":
            last = {}                                # skipped = postponed: asked again, never an answer
        synthetic, because = "", ""
        if c.get("incompatible"):
            la, lb = standing_wins(a), standing_wins(b)
            if bool(la) != bool(lb) or (la and lb and (b in la) != (a in lb)):
                a_loses = bool(la) and (not lb or b in la)
                (loser, winner), seen = ((A, B), la) if a_loses else ((B, A), lb)
                last, synthetic = {"do": "off", "plugin": loser}, winner
                because = f"{loser} already lost an incompatibility to {name_of.get(seen[0], seen[0])} ({_host().INCOMPATIBLE_LOSERS_FILE})"
        if not last and c.get("incompatible") and (a in kept_winners) != (b in kept_winners):
            winner, loser = (A, B) if a in kept_winners else (B, A)
            last, synthetic = {"do": "off", "plugin": loser}, winner   # it already won: no need to ask
        quick = bool(last.get("do") and last.get("plugin")) and (use_all or only_new or auto_known or bool(synthetic))
        if strict_saves and (c.get("incompatible") or last.get("do") == "off"):
            what = f"last time's answer turns off {last['plugin']}" if last.get("do") == "off" else "incompatible"
            print(f"[{i}/{len(ranked)}] {A} vs {B}: {what}: left as it is (--preserve-saves=strict)")
            continue

        def build(say, only_off):
            """The pair's details (said with `say`) and its options; only_off: plan only that side's turn-off."""
            parts = []
            if c["place"]:
                parts.append(f"build in the same spot in {len(c['place'])} cell(s)")
            if c["refs"]:
                parts.append(f"change {len(c['refs'])} of the same objects")
            if c["settings"]:
                parts.append(f"change {len(c['settings'])} cell setting(s)")
            if parts:
                say(f"    they {', '.join(parts)}; {B} loads later, so its version wins now")
            if c.get("incompatible"):
                evidence = c["incompatible"]
                say(f"    moved land leaves {', '.join(sorted(evidence['evidence']))} at the old location in "
                      f"{len(evidence['cells'])} cell(s); one side must be turned off")
            if c.get("patched_some"):
                pl, k, t = c["patched_some"]
                say(f"    ({name_of.get(pl, pl)} patches the two of them, but only in {k} of these {t} cell(s))")
            if c.get("doubled"):
                say(f"    {c['dups']} identical objects are placed twice: two versions of one mod, keep only one")
            if (a, b) in earlier_l:
                say(f"    (an earlier run chose: {B} after {A})")
            elif (b, a) in earlier_l:
                say(f"    (an earlier run chose: {A} after {B})")
            if c.get("incompatible"):
                opts = {}
                say("    Load order and automatic relocation cannot safely resolve this conflict.")
            elif mixed((a, b)):
                # an .esm always loads before an .esp: no [Order] rule changes who wins, but the user can still
                # confirm the winner (remembered, so it is not asked again)
                opts = {"1": ("keep", B, A, f"keep {B} winning")}
                say(f"  [1] keep  {B} winning   (an .esm always loads before an .esp; nothing changes)")
            else:
                opts = {"1": ("order", A, B, f"keep {B} winning"), "2": ("order", B, A, f"make {A} win")}
                say(f"  [1] keep  {B} winning   (adds [Order] {A} > {B})")
                say(f"  [2] make  {A} win   (adds [Order] {B} > {A})")
            rb = [] if c.get("incompatible") else rebuilt(c)
            if rb:
                names = ", ".join(f"'{labels.get(k, k[1])}'" for k in rb[:4]) + (f" and {len(rb) - 4} more" if len(rb) > 4 else "")
                say(f"    both rebuilt {names}")
                opts["5"] = ("cell", B, A, f"{B}'s version of the rebuilt interior(s)")
                opts["6"] = ("cell", A, B, f"{A}'s version of the rebuilt interior(s)")
                say(f"  [5] use {B}'s version of {'that place' if len(rb) == 1 else 'those places'}: {A}'s objects "
                      f"there are removed and its doors in arrive in {B}'s layout")
                say(f"  [6] use {A}'s version of {'that place' if len(rb) == 1 else 'those places'} (the same, the "
                      f"other way round)")
            off_plans, blockers = {}, {}
            for key, n, keep in (("3", A, B), ("4", B, A)):
                if (only_off is not None and n.lower() != only_off) or strict_saves:
                    continue                             # replaying an answer: only its side is planned
                if not plugins:
                    if n.lower() in needed:
                        blockers[key] = f"can't turn off {n}: another active plugin needs it as a master"
                        say(f"  [{key}] ({blockers[key]})")
                        continue
                    plan = {n.lower(): ("selected", "")}
                else:
                    errors = getattr(args, "_cell_master_errors", {})
                    if errors:
                        blockers[key] = f"can't safely turn off {n}: some active master lists could not be read"
                        say(f"  [{key}] ({blockers[key]})")
                        continue
                    if active_merges:
                        merges = ", ".join(active_names[p] for p in sorted(active_merges))
                        blockers[key] = f"can't safely turn off {n}: unmerge {merges} first"
                        say(f"  [{key}] ({blockers[key]})")
                        continue
                    try:
                        plan = _host().disable_dependents(plugins, masters, [n], [x for x, _w in turned_off], generated,
                                                  use=use_index())
                    except (OSError, _host().FormatError, ValueError) as e:
                        blockers[key] = f"can't safely turn off {n}: {e}"
                        say(f"  [{key}] ({blockers[key]})")
                        continue
                    if keep.lower() in plan:
                        blockers[key] = f"can't turn off {n}: {keep} also depends on it"
                        say(f"  [{key}] ({blockers[key]})")
                        continue
                    if _host().AUTO_MERGE_NAME.lower() in plan:
                        blockers[key] = f"can't turn off {n}: {_host().AUTO_MERGE_NAME} depends on it; unmerge first"
                        say(f"  [{key}] ({blockers[key]})")
                        continue
                off_plans[key] = plan
                others = [active_names.get(p, name_of.get(p, p)) for p in plan if p != n.lower()]
                label = f"turn off {n}" + (f" and {len(others)} dependent plugin(s)" if others else "")
                opts[key] = ("off", n, keep, label)
                say(f"  [{key}] {label}")
                if others:
                    say("      also set aside: " + ", ".join(others))
                lua_affected = [active_names[p] for p in plan if p in lua_named and p in active_names]
                if lua_affected:
                    say("      WARNING: MWSE Lua or metadata also names: " + ", ".join(lua_affected)
                          + "; review those mods separately")
            if not c.get("incompatible"):
                # the plugin never takes part in a cell conflict again (the generated conflict blacklist)
                opts["7"] = ("lose", A, B, f"{A} always loses")
                opts["8"] = ("lose", B, A, f"{B} always loses")
                say(f"  [7] {A} always loses   [8] {B} always loses")
            return opts, off_plans, blockers

        def pick(opts, off_plans):
            """The option last time's answer (or an accepted winner) points to, or '' if it no longer fits."""
            if not (last.get("do") and last.get("plugin")):
                return ""
            want = last["plugin"].lower()
            got = next((k for k, (w, x, _y, _l) in opts.items() if w == last["do"] and x.lower() == want), "")
            if got and last["do"] == "off" and not synthetic:
                affected = last.get("affected")
                # our generated patches come and go with each build and are rebuilt anyway: never part of the match
                planned = {n for n in off_plans[got] if not _host().is_our_patch(n)}
                if not isinstance(affected, list) or not all(isinstance(n, str) for n in affected):
                    if len(planned) != 1:
                        return ""
                elif {n.lower() for n in affected if not _host().is_our_patch(n)} != planned:
                    return ""
            return got

        if quick:
            opts, off_plans, blockers = build(lambda *_a, **_k: None,
                                              last["plugin"].lower() if last["do"] == "off" else "")
            default = pick(opts, off_plans)
            if default:
                print(f"[{i}/{len(ranked)}] {A} vs {B}: "
                      + (f"{because or synthetic + ' was kept against another incompatible plugin'}: " if synthetic else
                         "last time's answer: ") + opts[default][3])
            else:
                quick = False                         # it no longer fits: show everything and ask
        if not quick:
            print(f"\n[{i}/{len(ranked)}] {kind}: {A}  vs  {B}")
            opts, off_plans, blockers = build(print, None)
            default = pick(opts, off_plans)
        pair_key = "|".join(sorted((a, b)))
        last = answers.get(pair_key) or {}
        if quick:
            pass
        elif default:
            shown = f"[{default}] {opts[default][3]}"
            print(f"  [Enter] last time: {shown}   [s] later (ask again next run)   [a] last time's answers "
                  f"for the rest   [q] stop")
        else:
            print("  [Enter] or [s] later (ask again next run)   [a] last time's answers for the rest   [q] stop"
                  + ("   (last time's answer no longer fits)" if last else ""))
        if (use_all or only_new) and not last:
            unanswered.append(pair_key)
            if use_all:
                print("  > (new conflict: no answer yet; left for you)")
                continue
        if quick or use_all or ((only_new or auto_known) and last and default):
            ans = default or "s"
            print(f"  > {ans}  (last time's answer)")
        else:
            valid = set(opts) | {"", "s", "a", "q"}
            def choose():
                return _host().conflict_choice(i, len(ranked), kind, A, B, c, labels, opts, default,
                                       off_plans, blockers, active_names, lua_named)
            try:
                ans = choose()
                while ans not in valid:              # a slip ("2\\", "`"): ask again, nothing is decided
                    print(f"    '{ans}' isn't one of the choices ({', '.join(sorted(k for k in valid if k))}, or "
                          f"Enter); try again")
                    ans = choose()
            except EOFError:
                ans = "q"
            if ans == "a":
                # last time's answers for every pair that has one; a new pair is still asked
                auto_known = True
                if last:
                    ans = default or "s"
                    print("    (taking last time's answers from here on; new conflicts are still asked)")
                else:
                    print("    (taking last time's answers from here on; new conflicts like this one are still "
                          "asked)")
                    try:
                        ans = choose()
                        while ans not in valid:
                            print(f"    '{ans}' isn't one of the choices; try again")
                            ans = choose()
                    except EOFError:
                        ans = "q"
                    if ans in ("", "a"):
                        ans = default or "s"
            elif ans == "":
                ans = default or "s"
            if ans == "q":
                if not only_new:
                    break
                use_all, ans = True, "s"     # stop asking, but the rest still replay: their rules were wiped above
        if ans not in opts:
            if ans == "s":                           # postponed: not remembered, asked again next run
                POSTPONED.append(pair_key)
                if pair_key not in unanswered:
                    unanswered.append(pair_key)
                if pair_key in answers and answers[pair_key].get("do") == "skip":
                    forget_now(pair_key)
            continue
        what, x, y, label = opts[ans]
        if what == "lose":
            try:
                if not args.dry_run:
                    _host().add_conflict_blacklist(game_dir, x, f"vs {y}")
            except OSError as e:
                print(f"ERROR: could not save {x} as always losing: {e}", file=sys.stderr)
                continue
            lost.append(x)
            more = sum(1 for k, _c in ranked[i:] if x.lower() in k)
            print(f"    -> {x} always loses" + (f" ({more} more conflict(s) of it dropped)" if more else "")
                  + (" (dry run: not saved)" if args.dry_run else f" (saved in {_host().CONFLICT_BLACKLIST_FILE})"))
            continue
        if what == "off" and c.get("incompatible"):
            kept_winners.add(y.lower())
            if not because and (x.lower(), y.lower()) not in loss_records:      # a loss that came from a record is not a new one
                loss_records.append((x.lower(), y.lower()))
                if not args.dry_run:
                    try:
                        _host().add_incompatible_loser(game_dir, x, y)
                    except OSError as e:
                        print(f"ERROR: could not save that {x} lost to {y}: {e}", file=sys.stderr)
        answered[pair_key] = {"do": what, "plugin": x, "pair": [A, B], "when": time.strftime("%Y-%m-%d %H:%M")}
        if what == "off":
            answered[pair_key]["affected"] = [active_names.get(n, name_of.get(n, n)) for n in off_plans[ans]
                                              if not _host().is_our_patch(n)]
        save_now(pair_key)
        if what == "cell":
            for k in rebuilt(c):
                new_winners[k[1]] = (labels.get(k, k[1]), x, y)
            print(f"    -> {label} ({x} wins, built by --fix as {_host().CELL_WINNER_PATCH})")
            continue
        if what == "keep":
            print(f"    -> {x} keeps winning (remembered)")
            continue
        if what == "order":
            new_rules.append((x, y, label))
            existing.append([x.lower(), y.lower()])
            print(f"    -> [Order] {x} > {y}")
        else:
            for n, (kind, detail) in off_plans[ans].items():
                actual = active_names.get(n, name_of.get(n, n))
                why = ("turned off by --cell-conflicts" if kind == "selected"
                       else f"needs {active_names.get(detail, detail)}, turned off with {x}" if kind == "master"
                       else f"generated patch set aside for rebuilding after turning off {x}" if kind == "generated"
                       else f"uses {detail} removed with {x}")
                turned_off.append((actual, f"{why} (conflicts with {y})"))
            rebuild = any(_host().is_our_patch(active_names.get(n, n)) for n in off_plans[ans])
            print(f"    -> {label}" + ("; generated patches will need rebuilding" if rebuild else ""))
    gone = {n.lower() for n, _why in turned_off}
    unresolved = [(a, b) for (a, b), c in ranked if c.get("incompatible") and a not in gone and b not in gone]
    if not args.dry_run:                             # what is still unanswered, for --full's last question
        try:
            with open(MP.state_path(game_dir, NEW_CONFLICTS_FILE), "w", encoding="utf-8") as _nf:
                _nf.write("\n".join(p_ for p_ in unanswered if p_ not in answered))
        except OSError as e:
            print(f"ERROR: could not save unanswered conflicts: {e}", file=sys.stderr)
    if answered and not args.dry_run:
        answers.update(answered)
        _host().write_conflict_answers(game_dir, answers)
        print(f"\nRemembered {len(answered)} answer(s) in {_host().CONFLICT_ANSWERS_FILE}: next time they're the default.")
    if new_winners and not args.dry_run:
        winners.update(new_winners)
        _host().write_cell_winners(game_dir, winners)
        print(f"\nRecorded {len(new_winners)} rebuilt interior choice(s) in {_host().CELL_WINNERS_FILE}.")
    if not new_rules and not turned_off and not new_winners and not lost:
        print("\nNo new rules and no plugins turned off." + (" (Earlier runs' conflict rules were removed; run --sort so the order follows your own rules.)" if remove_earlier else ""))
        if unresolved and not strict_saves:
            print("ERROR: incompatible plugins remain active; choose a side before building patches.")
            return 0 if args.dry_run else 2
        return 0
    stamp = time.strftime("%Y-%m-%d %H:%M")
    if new_rules and not args.dry_run:
        if os.path.exists(rules_path):
            shutil.copy2(rules_path, conflict_rule_backup_path(rules_path))
        with _host().atomic_open(rules_path, encoding="cp1252", errors="replace", newline="\r\n") as f:
            f.write(own_text.rstrip("\n") + "\n" if own_text.strip() else "")
            f.write(f"\n{_host().CONFLICT_RULES_HEADER} {stamp} ----\n")
            for x, y, label in new_rules:
                f.write(f"\n[Order]\n{x}\n{y}\n; {label} where they conflict\n")
        print(f"\nWrote {len(new_rules)} [Order] rule(s) to {_host().RULES_FILE}"
              + (f", replacing the {len(earlier)} from earlier --cell-conflicts runs" if earlier else "")
              + " (old file backed up).")
    if turned_off and not args.dry_run:
        gone = {n.lower() for n, _w in turned_off}
        cur = _host().read_load_order(args) or []
        moved = _host().move_conflict_plugins(args, [n for n, _w in turned_off if not _host().is_our_patch(n)])
        try:
            _host().set_game_files(_host().default_ini(args), [n for n in cur if n.lower() not in gone], "--cell-conflicts")
        except (OSError, ValueError):
            rollback_conflict_moves(moved)
            raise
        rec = _host().read_disabled(game_dir)
        for n, w in turned_off:
            if not _host().is_our_patch(n):
                rec[n] = w
        _host().write_disabled(game_dir, rec)
        print(f"Turned off {len(turned_off)} plugin(s): {', '.join(n for n, _w in turned_off)} "
              f"(listed in {_host().DISABLED_RECORD}; --reenable NAME turns one back on).")
        if moved:
            print(f"  Moved {len(moved)} disabled plugin(s) out of Data Files.")
    if unresolved and not strict_saves:
        print("ERROR: incompatible plugins remain active; choose a side before building patches.")
        return 0 if args.dry_run else 2
    if _host().IN_FULL:
        print("(--full sorts next, so the changes take effect.)")
        return 0
    if args.dry_run or getattr(args, "defer_follow_up", False):
        print("(follow-up deferred; sort and rebuild patches when ready.)")
        return 0
    what = "--sort --fix --multipatch" if (turned_off or new_winners) else "--sort"
    if getattr(args, "use_answers", False):
        ans = "y"
        print(f"\nRunning {what} so the changes take effect (--use-answers).")
    else:
        try:
            ans = input(f"\nRun {what} now so the changes take effect? [Y/n] ").strip().lower()
        except EOFError:
            ans = "n"
    if ans in ("", "y", "yes"):
        argv2 = [args.data_dir, "--sort", "--yes", "--fix-log", args.fix_log, "--encoding", args.encoding]
        if turned_off or new_winners:
            # a plugin gone leaves the others' order as it was, but the multipatch's merged lists and
            # the fix patch were built with it: rebuild them, or they still name its objects
            argv2 += ["--fix", "--multipatch"]
        if args.ini:
            argv2 += ["--ini", args.ini]
        return _host().main(argv2)
    print(f"Run mwdialog_check.bat {what} when you're ready.")
    return 0


def active_archives(args):
    """The BSAs the game loads: Morrowind.bsa, then Morrowind.ini's [Archives]."""
    ini = _host().default_ini(args)
    listed = _host().read_ini_sections(ini).get("archives", []) if os.path.isfile(ini) else []
    lookup = _host().index_dir(os.path.abspath(args.data_dir))
    names = ["Morrowind.bsa"] + [v for k, v in listed if k.lower().startswith("archive")]
    return [lookup[n.lower()] for n in names if n.lower() in lookup]


def head_with_final_name(key, head, plugin, named):
    """An exterior cell's head as Cell Fixes copies it: when an .esp mod saves the cell with a blank name (or only
    spaces) after an earlier plugin named it, --fix gives that .esp the name back (World._restore_blanked_cells),
    but only after Cell Fixes is built (the scan comes later), and Cell Fixes loads after the mods: a copy of
    the blank head would blank the name again. So the copy carries the name the cell has once fixed.
    named: exterior cell key -> latest name, kept up to date here."""
    if key[0] != "e":
        return head
    nm = _host().cstr(next((d for s_, d in head if s_ == "NAME"), b"") or b"").strip()
    if nm:
        named[key] = nm
        return head
    if key in named and plugin.lower().endswith(".esp") and not _host().is_our_patch(plugin):
        give = named[key].encode(_host().ENC, _host().MW_ERRORS) + b"\0"
        return [[s_, give] if s_ == "NAME" else [s_, d] for s_, d in head]
    return head


CELL_SETTING_SUBS = (("AMBI",), ("WHGT", "INTV"))   # lighting and fog; water height (either form)
REBUILT_DATA = "mwpluginpatches_rebuilt.json"     # Data Files\MWSE\config\: Cell Fixes' rebuilt interiors


def settled_head(heads, winner=None):
    """The last of heads (a cell's heads in load order, the loser's left out) as Cell Fixes writes it, with the
    lighting and water of the winner's head (winner: that head, or None), as they go with its layout. A setting
    the head would leave out is kept by the game from the plugin loaded before, which may be the loser, so
    each one is written: the winner's, else the latest of heads that has it."""
    head = [list(x) for x in heads[-1]]
    for group in CELL_SETTING_SUBS:
        src = next(([n, d] for h in [winner or []] + heads[::-1] for n, d in h if n in group), None)
        if src:
            head = [x for x in head if x[0] not in group] + [src]
    return head


def write_missing_door_data(data_dir, world):
    """Snapshot of broken named teleport destinations for MWSE after --fix."""
    doors = list(world.missing_door_destinations())
    path = os.path.join(data_dir, "MWSE", "config", "mwteleportguard_doors.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with _host().atomic_open(path, encoding="utf-8") as f:
        json.dump({"version": 1, "doors": doors,
                   "plugins": [name for name in world.loaded if not _host().is_our_patch(name)],
                   "generated": [name.lower() for name in _host().OUR_PATCHES]}, f, indent=2)
        f.write("\n")
    print(f"  Missing door destinations: {len(doors)} reference(s) ({os.path.basename(path)})")


def write_rebuilt_data(data_dir, cells):
    """The interiors Cell Fixes rebuilt, for mwpluginpatches (a lighting table made for another layout of the
    place is not used there)."""
    out_dir = os.path.join(data_dir, "MWSE", "config")
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, REBUILT_DATA)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump({"version": 1, "generated": time.strftime("%Y-%m-%d %H:%M:%S"), "cells": sorted(cells)}, f,
                  ensure_ascii=False, indent=1)
    os.replace(path + ".tmp", path)


MOVED_FAR, COPY_NEAR = 1.0, 8.0     # moved: further than this from the original spot; a copy: this close to it


def _where(key):
    return key[1] if key[0] == "i" else f"#{key[1]},{key[2]}"


def ordering_rules_or_warn(rules_path):
    """The [Order] rules from the rules file. An unreadable or broken file is reported and gives [] (never a
    silent 'nothing is ruled')."""
    try:
        text = open(rules_path, encoding="cp1252", errors="replace").read() if os.path.exists(rules_path) else ""
        return _host().ordering_rules(_host().parse_rules(rules_path, text)[0])
    except Exception as e:
        print(f"  WARNING: could not read the rules in {os.path.basename(rules_path)} ({e}); "
              f"your conflict rules are ignored", file=sys.stderr)
        return []


def _reread(path, plugin, snapshot, what="fixes"):
    """Read a plugin again for offsets from the earlier scan. None (with a warning) if it changed since then."""
    try:
        data = _host().read_plugin_bytes(path)
    except OSError:
        return None
    try:
        _host().check_unchanged(snapshot, plugin.lower(), data)
    except OSError as e:
        print(f"  WARNING: {plugin}: {e}; its {what} are left out", file=sys.stderr)
        return None
    return data


MAX_PATCH_MASTERS = 255


def patch_masters(needed, lookup, pos):
    """The master file names for the Cell Fixes patch, in load order. Warns and names any left out past 255."""
    masters = [os.path.basename(lookup[m]) for m in sorted(needed, key=lambda m: pos.get(m, -1)) if m in lookup]
    if len(masters) > MAX_PATCH_MASTERS:
        left = masters[MAX_PATCH_MASTERS:]
        print(f"  WARNING: the fixes touch objects of {len(masters)} plugins, more than a plugin can name as "
              f"masters ({MAX_PATCH_MASTERS}); left out: {', '.join(left[:5])}"
              + (f" and {len(left) - 5} more" if len(left) > 5 else ""))
        masters = masters[:MAX_PATCH_MASTERS]
    return masters


def moved_and_replaced(order, ctx, cells, out, heads, out_heads, put, edit_blocks, knows, ext_recs, int_recs,
                       masters_of, name_of, snapshot=None):
    """A placed object one mod moved (same object, another spot) and another mod that isn't built on it
    replaced in place (another object, the original spot): whichever loads last undoes the other. Its last
    version is written with the replacement's object at the mover's spot. The mover's own copies of the
    original object that it left at the original spot (to keep the look there) get the replacement too
    (The Stolen Sweetrolls' house in Seyda Neen, with Shabby Seyda Neen and abotWindowsGlow). A plugin later
    in the load order built on both (a hand-made patch) is left to decide. Chosen interiors are left to the
    cell winners. Returns report lines."""
    pos_of = ctx["pos"]
    # our own patches are in the history (they load in game) but are rebuilt from it: the last Cell Fixes, made by
    # this rule, would otherwise count as a plugin built on both and turn the rule off every other run. The
    # auto-merge stays: the plugins merged into it are only there.
    ours = {x.lower() for x in _host().OUR_PATCHES} - {_host().AUTO_MERGE_NAME.lower()}
    rows, copies = [], defaultdict(list)         # (cell key, mover) -> [(old id, new NAME, original spot, renamer)]
    for key, refs in ctx["ref_hist"].items():
        if key[0] == "i" and key[1] in cells:
            continue
        for bk, vers in refs.items():
            vers = [v for v in vers if v[1] not in ours]
            if len(vers) < 3 or bk in out.get(key, {}):
                continue
            vers = sorted(vers, key=lambda v: pos_of.get(v[1], -1))
            o = vers[0]
            if o[1] != bk[0] or o[3] is None or o[5]:
                continue
            oid0, p0 = o[2].lower(), o[3]
            mover = renamer = None
            ok = True
            for _ix, pl, oid, at, _sc, dele in vers[1:]:
                if dele or at is None:
                    ok = False
                    break
                moved = math.dist(at, p0) > MOVED_FAR
                renamed = oid.lower() != oid0
                if moved and renamed:
                    ok = False                       # one mod did both: nothing to put together
                    break
                if moved:
                    mover = pl
                elif renamed:
                    renamer = pl
            if not ok or not mover or not renamer or knows(renamer, mover) or knows(mover, renamer):
                continue
            last = vers[-1][1]
            if last not in (mover, renamer) or any(knows(v[1], mover) and knows(v[1], renamer) for v in vers):
                continue
            by = {pl: (grp, blk) for pl, grp, blk, _k in edit_blocks.get(bk, ())}
            if last not in by or mover not in by or renamer not in by:
                continue
            grp, blk = by[last]
            new_name = next(d for s_, d in by[renamer][1] if s_ == "NAME")
            new_data = next((d for s_, d in by[mover][1] if s_ == "DATA" and len(d) >= 24), None)
            if new_data is None:
                continue
            put(key, grp, bk, [[s_, new_name if s_ == "NAME" else new_data if s_ == "DATA" else d] for s_, d in blk])
            out_heads.setdefault(key, heads.get(key))
            rows.append(f"{_host().cstr(new_name)} in {_where(key)}: moved by {name_of.get(mover, mover)}, replaced by "
                        f"{name_of.get(renamer, renamer)}")
            copies[(key, mover)].append((oid0, new_name, p0, renamer))
    # the mover's copies at the original spot: read from its own cell record, changed by no one else
    for (key, mover), wants in copies.items():
        pi = next((i for i, (n, _p) in enumerate(order) if n.lower() == mover), None)
        recs = ext_recs.get((key[1], key[2]), ()) if key[0] == "e" else int_recs.get(key[1], ())
        offs = [off for rpi, off in recs if rpi == pi]
        if pi is None or not offs:
            continue
        data = _reread(order[pi][1], mover, snapshot, "moved-and-replaced fixes")
        if data is None:
            continue
        ms = masters_of.get(mover, [])
        hist = ctx["ref_hist"].get(key, {})
        for off in offs:
            size = struct.unpack_from("<I", data, off + 4)[0]
            _head, pers, _n0, temp = _host().split_cell(data[off + 16:off + 16 + size], off)
            for grp, blks in (("p", pers), ("t", temp)):
                for blk in blks:
                    bk = _host().block_key(blk, ms, mover)
                    if bk is None or bk[0] != mover or bk in out.get(key, {}) or \
                            len([v for v in hist.get(bk, ()) if v[1] not in ours]) != 1:
                        continue
                    oid = next((_host().cstr(d) for s_, d in blk if s_ == "NAME"), "").lower()
                    dd = next((d for s_, d in blk if s_ == "DATA" and len(d) >= 24), None)
                    if dd is None:
                        continue
                    at = struct.unpack_from("<3f", dd)
                    hit = next((w for w in wants if w[0] == oid and math.dist(at, w[2]) <= COPY_NEAR), None)
                    if not hit:
                        continue
                    put(key, grp, bk, [[s_, hit[1] if s_ == "NAME" else d] for s_, d in blk])
                    out_heads.setdefault(key, heads.get(key))
                    rows.append(f"{_host().cstr(hit[1])} in {_where(key)}: {name_of.get(mover, mover)}'s copy left at the "
                                f"original spot, replaced like the original by {name_of.get(hit[3], hit[3])}")
    return rows


def fix_cell_winners(args, plugins, report=None):
    """--fix: for each interior in CELL_WINNERS_FILE, the winning plugin's version of the place is used as if
    the losing plugin had never touched it, through CELL_WINNER_PATCH (rebuilt each time; no plugin changed):
      - the loser's own objects there are deleted (not its people and creatures, nor objects its scripts or
        dialogue name: those are kept and listed, as a quest may need them)
      - the objects the loser changed or deleted there get the version they'd have without it back
      - the cell's lighting/water/flags and its pathgrid are the ones they'd be without the loser
      - every door into the place (any plugin's, anywhere) that the loser set up is pointed at an arrival
        spot of the winner's layout: the one used from the same place if there is one, else the main one"""
    if _host().defer_generated_fixes(args):
        print("  Cell Fixes: deferred to --full's last --fix (after --clean and the last sort).")
        return
    if getattr(args, "cross_cell_moves", False) and getattr(args, "cross_cell_unmove", False):
        print("  Cell Fixes: ERROR - --cross-cell-moves and --cross-cell-unmove can't both be used; nothing built.")
        return 2
    data_dir = os.path.abspath(args.data_dir)
    game_dir = os.path.dirname(data_dir)
    print("\n" + "=" * 70 + "\nCELL FIXES: rebuilt interiors, door arrivals, objects on reshaped land\n" + "=" * 70)
    _host().set_title("mwdialog_check - Cell Fixes")
    entries = _host().read_cell_winners(game_dir)
    out_path = os.path.join(data_dir, _host().CELL_WINNER_PATCH)
    ours = {x.lower() for x in _host().OUR_PATCHES} | {_host().CELL_WINNER_PATCH.lower(), _host().PERFORMER_PATCH.lower()}
    order = [(n, p) for n, p in plugins if n.lower() not in ours]
    pos = {n.lower(): i for i, (n, _p) in enumerate(order)}
    name_of = {n.lower(): n for n, _p in order}
    cells = {}
    for k, (cell, w, l) in entries.items():
        if w.lower() not in pos or l.lower() not in pos:
            print(f"  '{cell}': {w if w.lower() not in pos else l} isn't active, so there's nothing to choose; skipped")
            continue
        cells[k] = (cell, w.lower(), l.lower())

    def drop_patch():
        cur = _host().read_load_order(args) or []
        if os.path.exists(out_path) and not args.dry_run and _host().keeps_deletions(out_path, None, args, plugins):
            os.replace(out_path, _host().backup_path(out_path))
            _host().forget_cached(out_path)
            _host().set_game_files(args.ini or os.path.join(game_dir, "Morrowind.ini"),
                           [n for n in cur if n.lower() != _host().CELL_WINNER_PATCH.lower()], "--fix (cell winners)")
            print(f"  {_host().CELL_WINNER_PATCH} no longer needed: removed.")
    if not cells:
        print("  Rebuilt interiors: none chosen (--cell-conflicts offers it for interiors two mods both rebuilt).")
    losers = {l for _c, _w, l in cells.values()}
    masters_of = {}                              # plugin -> its masters (lower)
    ipos = {}                                    # (interior, ref key) -> (plugin, x, y, z, deleted): latest version
    iorig = {}                                   # (interior, ref key) -> (x, y, z, z-rotation, id): its owner's version
    int_recs = defaultdict(list)                 # interior -> [(plugin index, offset)] of its CELL records
    item_ids = set()                             # things that get picked up and moved about: never anchors
    interiors = set()
    land_vers = defaultdict(list)                # (x, y) -> [(plugin index, VHGT digest, offset)] in load order
    ltex_names = defaultdict(dict)               # plugin index -> {LTEX index: id}: its land's texture numbers
    ltex_last = {}                               # LTEX id -> the body that wins (for land the patch writes)
    ext_recs = defaultdict(list)                 # (x, y) -> [(plugin index, offset)] of exterior CELL records
    snapshot = {}                                # plugin lower -> content id of the bytes its offsets came from
    print("  Reading every plugin's cells, doors and pathgrids...", file=sys.stderr)
    actor_ids, cont_ids, loser_text = set(), set(), defaultdict(list)
    npc_class, npc_name, npc_refs = {}, {}, {}  # NPC id -> class / name; ref key -> (cell key, NPC id) placed
    npc_dead = set()                             # NPC ids placed as bodies
    all_script_text = []                         # every script's source and dialogue result, as bytes
    script_src = []                              # (script id, or "dialogue", its text): who names what, for cross-cell
    active_scripts = set()                       # start scripts and scripts on objects: they run on their own
    heads = {}                                   # cell key -> latest head (a blanked exterior name given back)
    ext_named = {}                               # exterior cell key -> latest name a plugin gave it
    xheads = defaultdict(list)                   # chosen interior -> [(plugin, head)] in load order
    xver = defaultdict(list)                     # (interior, ref key) -> [(plugin, group, block)]
    xpgrd = defaultdict(list)                    # interior -> [(plugin, raw PGRD record)]
    all_pgrd = []                                # (name, grid, source or None for DELE), in load order
    own_last, own_vanilla, door_ids = {}, {}, set()  # owned refs: ref key -> last version / official owner
    door_hist = defaultdict(list)                # ref key -> [(plugin, group, block, cell key)] of doors into them
    base_owners = defaultdict(Counter)           # official interior -> owners of the official master's takeable things
    base_things = defaultdict(list)              # official interior -> [(ref key, owner)] of those things

    def thing_owner(blk):
        """A placed reference's owner: ("npc", id), ("faction", id, rank) or None."""
        a = next((_host().cstr(d).lower() for s_, d in blk if s_ == "ANAM"), "")
        if a:
            return ("npc", a)
        c = next((_host().cstr(d).lower() for s_, d in blk if s_ == "CNAM"), "")
        r = next((struct.unpack_from("<i", d)[0] for s_, d in blk if s_ == "INDX" and len(d) >= 4), 0)
        return ("faction", c, r) if c else None
    added_last = {}                              # ref key -> (plugin, group, block, cell key): mods' objects there
    carry_lights, scripted_ids, official_ids = set(), set(), set()   # object ids: carried lights / with a script /
                                                                     # an official master's
    edit_blocks = defaultdict(list)              # ref key -> [(plugin, group, block, cell key)]: the same changes
    revive_hist = defaultdict(list)              # ref key -> [(plugin, group, deleted, NAME, cell key)] of
                                                 # the changes later plugins make to another plugin's object
    copy_index, start_scripts, npc_grp = VC.CopyIndex(), set(), {}   # copied companions (mwdialog_voicecarry)
    for pi, (n, p) in enumerate(order):
        low = n.lower()
        try:
            data = _host().read_plugin_bytes(p)
            ms = [x.lower() for x in _host().plugin_masters(data)]
            recs = list(_host().iter_records(data))
        except (OSError, _host().FormatError):
            continue
        snapshot[low] = _host().content_id(data)
        masters_of[low] = ms
        for off, tag, fl, body in recs:
            if tag in ("NPC_", "RACE", "DIAL", "INFO"):
                copy_index.note(tag, body, low, fl)
            if tag == "LTEX":
                lid, liv = _host().first_sub(body, b"NAME"), _host().first_sub(body, b"INTV")
                if lid and liv and len(liv) >= 4 and not _host().has_sub(body, b"DELE"):
                    ltex_names[pi][struct.unpack_from("<I", liv)[0]] = _host().cstr(lid).lower()
                    ltex_last[_host().cstr(lid).lower()] = body
            if tag == "LAND":
                iv, vh = _host().first_sub(body, b"INTV"), _host().first_sub(body, b"VHGT")
                if iv and vh and len(iv) >= 8 and len(vh) >= 4 + 65 * 65:
                    land_vers[struct.unpack_from("<ii", iv)].append((pi, hashlib.md5(vh[:4 + 65 * 65], usedforsecurity=False).digest(), off))
                continue
            if tag in ("SCPT", "INFO"):              # what scripts and dialogue name: never adrift by mistake
                all_script_text.append(_host().first_sub(body, b"SCTX" if tag == "SCPT" else b"BNAM") or b"")
                script_src.append((_host().cstr((_host().first_sub(body, b"SCHD") or b"")[:32]).lower() if tag == "SCPT"
                                   else "dialogue", all_script_text[-1]))
            elif tag == "SSCR":
                active_scripts.add(_host().cstr(_host().first_sub(body, b"NAME") or b"").lower())
                start_scripts.add(_host().cstr(_host().first_sub(body, b"NAME") or b"").lower())
            elif tag not in ("CELL", "DIAL", "PGRD", "TES3"):
                scri = _host().first_sub(body, b"SCRI")
                if scri:
                    active_scripts.add(_host().cstr(scri).lower())
                nm = _host().first_sub(body, b"NAME")
                if nm:
                    (scripted_ids.add if scri else scripted_ids.discard)(_host().cstr(nm).lower())
                    if low in _host().OFFICIAL_MASTERS:
                        official_ids.add(_host().cstr(nm).lower())
                    if tag == "LIGH":
                        ld = _host().first_sub(body, b"LHDT")
                        if ld and len(ld) >= 24 and struct.unpack_from("<I", ld, 20)[0] & 2:   # can be carried
                            carry_lights.add(_host().cstr(nm).lower())
            if tag in ("MISC", "BOOK", "WEAP", "ARMO", "CLOT", "ALCH", "INGR", "APPA", "LOCK", "PROB", "REPA",
                       "LEVI"):
                nm = _host().first_sub(body, b"NAME")
                if nm:
                    item_ids.add(_host().cstr(nm).lower())
            if tag in ("NPC_", "CREA", "LEVC", "CONT"):
                nm = _host().first_sub(body, b"NAME")
                if nm:
                    (cont_ids if tag == "CONT" else actor_ids).add(_host().cstr(nm).lower())
                if nm and tag == "NPC_":
                    npc_id = _host().cstr(nm).lower()
                    npc_class[npc_id] = _host().cstr(_host().first_sub(body, b"CNAM") or b"").lower()
                    npc_name[npc_id] = _host().cstr(_host().first_sub(body, b"FNAM") or b"").lower()
                    npdt = _host().first_sub(body, b"NPDT")
                    if npdt and len(npdt) == 52 and not struct.unpack_from("<H", npdt, 38)[0]:
                        npc_dead.add(_host().cstr(nm).lower())
                    else:
                        npc_dead.discard(_host().cstr(nm).lower())
            if tag == "DOOR" and _host().first_sub(body, b"NAME"):
                door_ids.add(_host().cstr(_host().first_sub(body, b"NAME")).lower())
            elif tag == "SCPT" and low in losers:
                loser_text[low].append((_host().first_sub(body, b"SCTX") or b"").lower())
            elif tag == "INFO" and low in losers:
                loser_text[low].append((_host().first_sub(body, b"BNAM") or b"").lower())
            elif tag == "PGRD":
                # Keep the identity even if a later subrecord is truncated, so a broken
                # winning grid cannot make the routing pass fall back to an older grid.
                fields = {}
                try:
                    for sub, value in _host().iter_subs(body, off):
                        fields.setdefault(sub, value)
                except _host().FormatError:
                    pass
                nm = _host().cstr(fields.get("NAME", b"")).lower()
                deleted = bool(fl & 0x20) or "DELE" in fields
                if nm in cells:
                    raw = None if deleted else b"PGRD" + struct.pack("<III", len(body), 0, fl) + body
                    xpgrd[nm].append((low, raw))
                gd = fields.get("DATA")
                if gd and len(gd) >= 8:
                    all_pgrd.append((nm, struct.unpack_from("<ii", gd), None if deleted else (pi, off)))
            elif tag == "CELL":
                key, _label = _host().cell_key(body)
                if key is None:
                    continue
                head, pers, _n0, temp = _host().split_cell(body, off)
                heads[key] = head_with_final_name(key, head, low, ext_named)
                if key[0] == "e":
                    ext_recs[(key[1], key[2])].append((pi, off))
                else:
                    interiors.add(key[1])
                    int_recs[key[1]].append((pi, off))
                inx = key[0] == "i" and key[1] in cells
                if inx:
                    xheads[key[1]].append((low, head))
                for grp, blks in (("p", pers), ("t", temp)):
                    for blk in blks:
                        bk = _host().block_key(blk, ms, low)
                        if bk is None:
                            continue
                        if inx:
                            xver[(key[1], bk)].append((low, grp, blk))
                        if key[0] == "i":
                            dd = next((d for s_, d in blk if s_ == "DATA" and len(d) >= 12), None)
                            dele = any(s_ == "DELE" for s_, _d in blk)
                            if dd is not None or dele:
                                x, y, z = struct.unpack_from("<3f", dd) if dd is not None else (0.0, 0.0, 0.0)
                                ipos[(key[1], bk)] = (low, x, y, z, dele)
                                if bk[0] == low and dd is not None and not dele:
                                    rz = struct.unpack_from("<f", dd, 20)[0] if len(dd) >= 24 else 0.0
                                    oid = next((_host().cstr(d) for s_, d in blk if s_ == "NAME"), "").lower()
                                    iorig[(key[1], bk)] = (x, y, z, rz, oid)
                        if bk[0] != low:
                            edit_blocks[bk].append((low, grp, blk, key))
                            revive_hist[bk].append((low, grp, any(s_ == "DELE" for s_, _d in blk),
                                                    next((d for s_, d in blk if s_ == "NAME"), b"\0"), key))
                        if bk in door_hist or any(s_ in ("DNAM", "DODT") for s_, _d in blk):
                            door_hist[bk].append((low, grp, blk, key))
                        # shortcut: an NPC_ record read after the CELL placing it (same plugin) is missed; the
                        # construction set writes NPC_ first, so only a hand-built plugin would do that
                        oid = next((_host().cstr(d) for s_, d in blk if s_ == "NAME"), "").lower()
                        if key[0] == "i" and low in _host().OFFICIAL_MASTERS and bk[0] == low and (
                                oid in item_ids or oid in cont_ids or oid in carry_lights):
                            base_owners[key][next((_host().cstr(d).lower() for s_, d in blk if s_ == "ANAM"), "")] += 1
                            base_things[key].append((bk, thing_owner(blk)))
                        elif key[0] == "i" and key in base_owners and bk[0] not in _host().OFFICIAL_MASTERS:
                            added_last[bk] = (low, grp, blk, key)
                        if key[0] == "i" and (bk in own_last or any(s_ == "ANAM" for s_, _d in blk)):
                            own_last[bk] = (low, grp, blk, key)
                            if bk[0] == low and low in _host().OFFICIAL_MASTERS:
                                own_vanilla[bk] = next((_host().cstr(d).lower() for s_, d in blk if s_ == "ANAM"), "")
                        if oid in npc_class and not any(s_ == "DELE" for s_, _d in blk):
                            npc_refs[bk] = (key, oid)
                            npc_grp[bk] = grp
                        else:
                            npc_refs.pop(bk, None)

    def has(blk, sub):
        return any(s_ == sub for s_, _d in blk)


    def name_in(blk):
        return next((_host().cstr(d) for s_, d in blk if s_ == "NAME"), "")

    out = defaultdict(dict)                      # cell key -> {(owner, index): (group, block to write)}
    out_heads, pgrds, used = {}, [], set()
    kept_bk = defaultdict(set)                   # interior -> the loser's objects left in
    rebuilt = []                                 # the chosen interiors' names, as the winner's layout

    def put(key, grp, bk, blk):
        out[key][bk] = (grp, blk)
        used.add(bk[0])

    for cl, (cell, w, l) in sorted(cells.items()):
        key = ("i", cl)
        hs = xheads.get(cl, [])
        if not hs:
            print(f"  '{cell}': no plugin has this interior any more; skipped")
            continue
        others = [h for pl, h in hs if pl != l]
        out_heads[key] = settled_head(others, next((h for pl, h in reversed(hs) if pl == w), None))             if others else hs[-1][1]
        rebuilt.append(cell)
        removed, kept, restored, gone_doors = [], [], 0, []
        text = b"\n".join(loser_text[l])
        for (c, bk), vers in xver.items():
            if c != cl or vers[-1][0] != l:
                continue                               # a plugin after the loser decides this one
            pl, grp, blk = vers[-1]
            if bk[0] == l:                             # the loser's own object
                if has(blk, "DELE"):
                    continue
                oid = name_in(blk)
                if oid.lower() in actor_ids or (oid and oid.lower().encode(_host().ENC, _host().MW_ERRORS) in text):
                    kept.append(oid)
                    kept_bk[cl].add(bk)
                    continue
                dest = next((_host().cstr(d) for s_, d in blk if s_ == "DNAM"), None)
                if dest:
                    gone_doors.append(dest)
                nm = next((d for s_, d in blk if s_ == "NAME"), oid.encode(_host().ENC, _host().MW_ERRORS) + b"\0")
                put(key, grp, bk, [["FRMR", b""], ["NAME", nm], ["DELE", struct.pack("<I", 0)]])
                removed.append(oid)
            else:                                      # someone else's object the loser changed or deleted
                prev = [v for v in vers if v[0] != l]
                if not prev:
                    continue
                _pl, grp2, blk2 = prev[-1]
                if has(blk2, "DELE"):
                    nm = next((d for s_, d in blk2 if s_ == "NAME"), b"\0")
                    put(key, grp2, bk, [["FRMR", b""], ["NAME", nm], ["DELE", struct.pack("<I", 0)]])
                else:
                    put(key, grp2, bk, [list(x) for x in blk2])
                restored += 1
        pg = xpgrd.get(cl, [])
        if pg and pg[-1][0] == l:
            other_pg = [r for pl, r in pg if pl != l]
            if other_pg and other_pg[-1] is not None:
                try:
                    _host().parse_pgrd(other_pg[-1][16:])
                except _host().FormatError as e:
                    print(f"  '{cell}': cannot restore its malformed pathgrid ({e})")
                else:
                    pgrds.append(other_pg[-1])
        print(f"  '{cell}': {name_of[w]}'s version wins over {name_of[l]}'s: {len(removed)} of its object(s) "
              f"removed, {restored} changed object(s) put back")
        if kept:
            print(f"      kept (people, creatures, or named by its scripts or dialogue - may stand in the other "
                  f"layout's walls): {', '.join(sorted(set(kept))[:12])}{' ...' if len(set(kept)) > 12 else ''}")
        for dn in sorted(set(gone_doors)):
            print(f"      its door from here to '{dn}' goes too: check that place can still be reached")

    if not args.dry_run:
        try:
            write_rebuilt_data(data_dir, rebuilt)
        except OSError as e:
            print(f"  (could not write {REBUILT_DATA}: {e})", file=sys.stderr)

    # doors into the chosen interiors
    good = defaultdict(list)                     # interior -> [(DODT, source cell key)]
    final = {}
    for bk, hist in door_hist.items():
        pl, grp, blk, ck = hist[-1]
        if has(blk, "DELE"):
            continue
        dn = next((_host().cstr(d).lower() for s_, d in blk if s_ == "DNAM"), None)
        if dn not in cells or ck == ("i", dn):
            continue
        final[bk] = (pl, grp, blk, ck, dn)
        src = blk if pl != cells[dn][2] else next((h[2] for h in reversed(hist) if h[0] != cells[dn][2]
                                                   and not has(h[2], "DELE")), None)
        if src is not None and next((_host().cstr(d).lower() for s_, d in src if s_ == "DNAM"), None) == dn:
            dodt = next((d for s_, d in src if s_ == "DODT" and len(d) >= 24), None)
            if dodt:
                good[dn].append((dodt, ck))     # the winner's (or the original) arrival spot
    fixed_doors, unfixable = 0, []
    for bk, (pl, grp, blk, ck, dn) in final.items():
        cell, w, l = cells[dn]
        if pl != l:
            continue
        hist = door_hist[bk]
        prev = [h for h in hist if h[0] != l and not has(h[2], "DELE")]
        if bk[0] != l and prev:                  # someone else's door the loser redirected: theirs again
            _p, g2, b2, ck2 = prev[-1]
            put(ck2, g2, bk, [list(x) for x in b2])
            out_heads.setdefault(ck2, heads.get(ck2))
            fixed_doors += 1
            continue
        dodt = next((d for s_, d in blk if s_ == "DODT" and len(d) >= 24), None)
        if dodt is None or not good[dn]:
            unfixable.append((dn, ck))
            continue
        x, y, z = struct.unpack_from("<3f", dodt)
        if any((struct.unpack_from("<3f", g)[0] - x) ** 2 + (struct.unpack_from("<3f", g)[1] - y) ** 2
               + (struct.unpack_from("<3f", g)[2] - z) ** 2 < 256 ** 2 for g, _c in good[dn]):
            continue                             # it already arrives where the winner's doors do
        same = [g for g, c in good[dn] if c == ck]
        target = (same or [g for g, _c in good[dn]])[0]
        nb = [[s_, target[:24] if s_ == "DODT" else d] for s_, d in blk]
        put(ck, grp, bk, nb)
        out_heads.setdefault(ck, heads.get(ck))
        fixed_doors += 1
    if fixed_doors:
        print(f"  {fixed_doors} door(s) into those places now arrive in the winning layout")
    for dn, ck in unfixable:
        print(f"  WARNING: a door of {cells[dn][2]} into '{cells[dn][0]}' (from {ck}) has no arrival spot of the "
              f"winning layout to use; check it in the game")
    # ---- every other door into an interior: one that leads to a place no plugin has, or arrives where
    # nothing stands any more (the place was rebuilt and the door still uses the old layout's spot)
    # what mwstranded moves or hides (--cell-conflicts) isn't part of the place: a door arriving among it
    # arrives in the void of the old layout
    cut_off = defaultdict(set)
    try:
        with open(os.path.join(os.path.abspath(args.data_dir), "MWSE", "config", _host().STRANDED_DATA),
                  encoding="utf-8") as f:
            for cl, c in (json.load(f).get("cells") or {}).items():
                for o in c.get("objects", ()):
                    cut_off[cl.lower()].add(tuple(int(round(v)) for v in o["pos"]))
    except (OSError, ValueError, KeyError, TypeError):
        pass
    stand, gone_n = defaultdict(list), Counter()
    for (c, _bk), (_pl, x, y, z, dele) in ipos.items():
        if dele:
            gone_n[c] += 1
        elif (int(round(x)), int(round(y)), int(round(z))) in cut_off.get(c, ()):
            gone_n[c] += 1
        else:
            stand[c].append((x, y, z))
    arrivals = defaultdict(list)
    missing_dest = defaultdict(set)
    for bk, hist in door_hist.items():
        pl, grp, blk, ck = hist[-1]
        if has(blk, "DELE"):
            continue
        dn_raw = next((_host().cstr(d) for s_, d in blk if s_ == "DNAM"), None)
        if not dn_raw:
            continue
        dn = dn_raw.lower()
        if dn in cells:
            continue                             # handled above
        if dn not in interiors:
            missing_dest[dn_raw].add(name_of.get(pl, pl))
            continue
        dodt = next((d for s_, d in blk if s_ == "DODT" and len(d) >= 24), None)
        if dodt is not None and ck != ("i", dn):
            arrivals[dn].append((bk, dodt, ck, pl, grp, blk))
    for dn_raw, by in sorted(missing_dest.items()):
        print(f"  WARNING: door(s) of {', '.join(sorted(by))} lead to '{dn_raw}', a place no active plugin has")
    VOID = 600.0
    door_fixed, door_removed = [], []
    for dn, arr in arrivals.items():
        pts = stand.get(dn, [])
        if (gone_n[dn] < 10 and dn not in cut_off) or len(pts) < 20:
            continue                             # not rebuilt: the arrival spots are the original ones
        grid = defaultdict(list)
        for x, y, z in pts:
            grid[(int(x // VOID), int(y // VOID))].append((x, y, z))

        def in_void(d):
            x, y, z = struct.unpack_from("<3f", d)
            gx, gy = int(x // VOID), int(y // VOID)
            return not any((a - x) ** 2 + (b - y) ** 2 + (c - z) ** 2 < VOID ** 2
                           for dx in (-1, 0, 1) for dy in (-1, 0, 1) for a, b, c in grid.get((gx + dx, gy + dy), ()))
        okay = [(d, ck) for _bk, d, ck, *_r in arr if not in_void(d)]
        for bk, d, ck, pl, grp, blk in arr:
            if not in_void(d):
                continue
            if not okay:
                # nowhere safe to send it: remove the door, so nobody walks through it into the void
                nm = next((d for s_, d in blk if s_ == "NAME"), b"")
                put(ck, grp, bk, [["FRMR", b""], ["NAME", nm], ["DELE", struct.pack("<I", 0)]])
                out_heads.setdefault(ck, heads.get(ck))
                door_removed.append(f"{name_of.get(pl, pl)}: door into '{dn}' (from {ck})")
                continue
            same = [g for g, c in okay if c == ck]
            target = (same or [g for g, _c in okay])[0]
            base = out[ck][bk][1] if bk in out.get(ck, {}) else [list(x) for x in blk]
            put(ck, grp, bk, [[s_, target[:24] if s_ == "DODT" else dd] for s_, dd in base])
            out_heads.setdefault(ck, heads.get(ck))
            door_fixed.append(f"{name_of.get(pl, pl)}: door into '{dn}'")
    if door_fixed:
        print(f"  Doors: {len(door_fixed)} arrived in the void of a rebuilt place; now they arrive where another "
              f"door into it does:")
        for t in door_fixed[:15]:
            print(f"      {t}")
        if len(door_fixed) > 15:
            print(f"      ... and {len(door_fixed) - 15} more")
    if door_removed:
        print(f"  Doors: {len(door_removed)} arrived in the void of a rebuilt place with no other way in to send "
              f"them to; removed (in the Cell Fixes patch only):")
        for t in door_removed:
            print(f"      {t}")

    # ---- objects that came with something another mod moved: a mod puts its own objects by an original
    # piece (logs in a fireplace, a candle on a shelf), and another mod it doesn't know about moves that
    # piece across the room. Its objects stay where the piece used to be; they're moved after it.
    closure_all = {}

    def knows(a, b):
        """Plugin a has b among its masters (directly or not)."""
        if a not in closure_all:
            seen, stack = set(), list(masters_of.get(a, []))
            while stack:
                x = stack.pop()
                if x not in seen:
                    seen.add(x)
                    stack += masters_of.get(x, [])
            closure_all[a] = seen
        return b in closure_all[a]
    FOLLOW_MOVED, FOLLOW_NEAR = 128.0, 128.0           # "moved": over this far; "by it": this close (across)
    anchors = defaultdict(list)                        # interior -> [(original x, y, z, rz, final x, y, z, mover)]
    for (c, bk), (pl, x, y, z, dele) in ipos.items():
        if dele or c in cells or pl == bk[0]:
            continue
        o = iorig.get((c, bk))
        if not o or o[4] in item_ids or o[4] in actor_ids:
            continue
        if math.hypot(x - o[0], y - o[1]) < FOLLOW_MOVED:
            continue
        anchors[c].append((o, (x, y, z), pl, bk))
    follow = defaultdict(list)                         # interior -> [(ref key, plugin, offset x/y/z, anchor)]
    for (c, bk), (pl, x, y, z, dele) in ipos.items():
        if dele or c not in anchors or pl != bk[0]:
            continue                                   # only a mod's own objects, where it put them
        o_self = iorig.get((c, bk))
        if not o_self or o_self[4] in actor_ids:
            continue
        best = None
        for o, fin, mover, abk in anchors[c]:
            if pl in (mover, abk[0]) or knows(pl, mover):
                continue                               # made with the move in view
            dn = math.hypot(x - o[0], y - o[1])
            if dn <= FOLLOW_NEAR and abs(z - o[2]) <= 512 and math.hypot(x - fin[0], y - fin[1]) > FOLLOW_NEAR:
                if best is None or dn < best[0]:
                    best = (dn, o, fin, mover)
        if best:
            follow[c].append((bk, pl, best))
    followed = Counter()
    if follow:
        by_plugin = defaultdict(set)
        for c, items in follow.items():
            for bk, pl, _b in items:
                by_plugin[pl].add(c)
        want = {(c, bk): (pl, b) for c, items in follow.items() for bk, pl, b in items}
        for pi, (n, p) in enumerate(order):
            low = n.lower()
            if low not in by_plugin:
                continue
            data = _reread(p, n, snapshot, "moved-piece fixes")
            if data is None:
                continue
            ms = masters_of.get(low, [])
            for c in by_plugin[low]:
                for rpi, off in int_recs.get(c, ()):
                    if rpi != pi:
                        continue
                    size = struct.unpack_from("<I", data, off + 4)[0]
                    head, pers, _n0, temp = _host().split_cell(data[off + 16:off + 16 + size], off)
                    for grp, blks in (("p", pers), ("t", temp)):
                        for blk in blks:
                            bk = _host().block_key(blk, ms, low)
                            hit = want.get((c, bk))
                            if not hit or hit[0] != low:
                                continue
                            _pl, (_dn, o, fin, mover) = hit
                            base = out[("i", c)][bk][1] if bk in out.get(("i", c), {}) else blk
                            dd = next((d for s_, d in base if s_ == "DATA" and len(d) >= 24), None)
                            if dd is None:
                                continue
                            x, y, z, r1, r2, r3 = struct.unpack_from("<6f", dd)
                            nd = struct.pack("<6f", x + fin[0] - o[0], y + fin[1] - o[1], z + fin[2] - o[2],
                                             r1, r2, r3) + dd[24:]
                            put(("i", c), grp, bk, [[s_, nd if s_ == "DATA" else d] for s_, d in base])
                            out_heads.setdefault(("i", c), heads.get(("i", c)))
                            followed[(name_of.get(low, low), name_of.get(mover, mover), c)] += 1
    if followed:
        print(f"  Moved pieces: {sum(followed.values())} object(s) put back with the piece they were placed by, "
              f"which another mod moved:")
        for (who, mover, c), n in sorted(followed.items(), key=lambda kv: -kv[1])[:15]:
            print(f"      - {n} of {who}'s in '{c}' (moved by {mover})")
        if len(followed) > 15:
            print(f"      ... and {len(followed) - 15} more"
                  + ("" if args.dry_run else f" (all listed in {os.path.basename(_host().cell_fixes_report_path(game_dir))})"))
        if not args.dry_run:
            try:
                with open(_host().cell_fixes_report_path(game_dir), "w", encoding="utf-8") as lf:
                    lf.write("; objects the Cell Fixes patch moves with the piece they were placed by, which another mod "
                             "moved (rewritten by each --fix)\n")
                    for (who, mover, c), n in sorted(followed.items(), key=lambda kv: (kv[0][2], -kv[1])):
                        lf.write(f"{c}\t{n} of {who}'s\tmoved by {mover}\n")
            except OSError as e:
                print(f"  (could not write {_host().CELL_FIXES_REPORT}: {e})", file=sys.stderr)

    # Do not move objects or people from the old site of a relocated land mass.
    world = _host().Placements(order, ext_recs, land_vers, masters_of)
    moves = _host().find_moves(world)
    old_moved_land = {grid for move in moves for grid in move.old}
    if moves:
        print("  Moved land: automatic relocation is disabled; use --cell-conflicts to resolve incompatible plugins.")

    # ---- terrain seams (mwdialog_seams, docs/dev/No-Pack/SEAMS_PLAN.md): where neighbouring cells' land in use doesn't
    # meet, the later plugin's side is reshaped to meet the other (or an earlier land that meets is given back).
    # The new land goes into the patch; world._land_of reads it from here on, so the reshaped-land step below
    # moves what stands on it, and float drops and pathgrids see it.
    land_now, ltex_new = {}, {}                  # grid -> heights in use; LTEX id -> the patch's own index
    by_plugin = defaultdict(list)
    for g, vs in land_vers.items():
        if g not in old_moved_land:
            by_plugin[vs[-1][0]].append((g, vs[-1][2]))
    for pi, todo in by_plugin.items():
        data = _reread(order[pi][1], order[pi][0], snapshot, "terrain-seam land")
        if data is None:
            continue
        for g, off in todo:
            size = struct.unpack_from("<I", data, off + 4)[0]
            h = _host().land_heights(_host().first_sub(data[off + 16:off + 16 + size], b"VHGT"))
            if h is not None and math.isfinite(h[0]):
                land_now[g] = h
    seam_list = SEAMS.seams(land_now)
    near = {c for a, _s, b, _d in seam_list for g in (a, b) for c in [g] + [n for _x, n, _o in SEAMS.neighbours(g)]}
    seam_versions = {g: [_host().land_heights(_host().first_sub(world._record(pi, off), b"VHGT")) for pi, _d, off in land_vers[g]]
                     for g in near if len(land_vers.get(g, ())) >= 2}
    seam_new, seam_restored, seam_left = SEAMS.repair(land_now, {g: land_vers[g][-1][0] for g in land_now},
                                                      seam_versions)
    seam_land = {}                               # grid -> the LAND record the patch writes
    for g, h in sorted(seam_new.items()):
        pi, _d, off = land_vers[g][-1]
        body = world._record(pi, off)
        vt = _host().first_sub(body, b"VTEX")
        tex = {}
        for t in (set(struct.unpack_from("<256H", vt)) - {0}) if vt and len(vt) >= 512 else ():
            lid = ltex_names[pi].get(t - 1)
            if lid is not None:
                tex[t] = ltex_new.setdefault(lid, len(ltex_new)) + 1
        rec = SEAMS.rebuilt_land(b"LAND" + struct.pack("<III", len(body), 0, 0) + body, h,
                                 lambda b: list(_host().iter_subs(b)), _host().pack_sub, old_h=land_now[g], tex=tex)
        if rec is None:
            seam_left.append((g, None, None, "its land textures or heights can't be written"))
            continue
        seam_land[g] = rec
        out_heads.setdefault(("e",) + g, heads.get(("e",) + g)
                             or [["NAME", b"\0"], ["DATA", struct.pack("<Iii", 0, *g)]])
        vhgt = _host().first_sub(rec[16:], b"VHGT")
        world.repaired[g] = (_host().land_heights(vhgt), vhgt)
        used.add(world.names[pi])
    if seam_list:
        moved_by_seam = {g: max(abs(a - b) for a, b in zip(land_now[g], world.repaired[g][0])) for g in seam_land}
        print(f"  Terrain seams: {len(seam_list)} visible; {len(seam_land)} cell(s) of land changed to close them "
              f"({len(seam_restored & set(seam_land))} given an earlier plugin's land back), "
              f"{len(seam_left)} left")
        for g in sorted(seam_land):
            print(f"      #{g[0]},{g[1]}: {order[land_vers[g][-1][0]][0]}'s land "
                  f"{'restored' if g in seam_restored else 'reshaped'}, up to {moved_by_seam[g]:.0f} units")
        for a, b, d, why in seam_left:
            if b is None:
                print(f"      left #{a[0]},{a[1]}: {why}")
            else:
                print(f"      left #{a[0]},{a[1]} / #{b[0]},{b[1]}: {why}" + (f" ({d:.0f} units)" if d else "")
                      + f": {order[land_vers[a][-1][0]][0]} / {order[land_vers[b][-1][0]][0]}")
        if seam_land:
            print("  Terrain seams: land changed; regenerate MGE XE's distant land so the far terrain matches.")

    # ---- reshaped land: where two plugins change the same land's heights, the last one's land is used, and
    # objects put down on the land another plugin saw float or sink. They move up or down with the land.
    contested = {g for g, v in land_vers.items()
                 if len({d for _i, d, _o in v}) >= 2 and g not in old_moved_land} | set(seam_land)
    tag_of, model_of, _scripted = _host().object_info(order) if contested or npc_refs else ({}, {}, set())
    shapes = _host().ModelShapes(data_dir, active_archives(args))
    kept_dry = set()                             # references the sea stopped from following the land down
    if contested:
        print(f"  Reading the {len(contested)} exterior cell(s) whose land two or more plugins reshape...",
              file=sys.stderr)
        names = [n.lower() for n, _p in order]
        closure = {}

        def deps(n):
            if n not in closure:
                seen, stack = set(), list(masters_of.get(n, []))
                while stack:
                    x = stack.pop()
                    if x not in seen:
                        seen.add(x)
                        stack += masters_of.get(x, [])
                closure[n] = seen | {n}
            return closure[n]
        need = defaultdict(list)
        for g in contested:
            for pi, _d, off in land_vers[g]:
                need[pi].append(("L", g, off))
            for pi, off in ext_recs.get(g, ()):
                need[pi].append(("C", g, off))
        land_h = {}                              # (plugin index, grid) -> heights
        refs = {}                                # ref key -> (plugin, group, block, cell key): latest version
        for pi in sorted(need):
            data = _reread(order[pi][1], order[pi][0], snapshot, "contested-land fixes")
            if data is None:
                continue
            ms = masters_of.get(names[pi], [])
            for kind, g, off in need[pi]:
                size = struct.unpack_from("<I", data, off + 4)[0]
                body = data[off + 16:off + 16 + size]
                if kind == "L":
                    land_h[(pi, g)] = _host().land_heights(_host().first_sub(body, b"VHGT"))
                    continue
                head, pers, _n0, temp = _host().split_cell(body, off)
                for grp, blks in (("p", pers), ("t", temp)):
                    for blk in blks:
                        if blk[0][0] == "MVRF":      # moved to another cell: its old cell must not move it back
                            refs.pop(_host().block_key([["FRMR", blk[0][1]]], ms, names[pi]), None)
                            continue
                        bk = _host().block_key(blk, ms, names[pi])
                        if bk is not None:
                            refs[bk] = (names[pi], grp, blk, ("e", g[0], g[1]))
        land_digest = {g: {pi: d for pi, d, _o in v} for g, v in land_vers.items() if g in contested}

        def seen_land(pl, g):
            """The land version plugin pl was made against: its own or its masters' latest."""
            dep = deps(pl)
            vs = land_vers[g]
            return next((pi for pi, _d, _o in reversed(vs) if names[pi] in dep), vs[0][0])

        left_above_sea = Counter()

        def shift(pl, x, y, z, actor, top=None):
            g = (int(math.floor(x / 8192)), int(math.floor(y / 8192)))
            if g not in contested:
                return None
            last = land_vers[g][-1][0]
            saw = seen_land(pl, g)
            if land_digest[g][saw] == land_digest[g][last] and g not in seam_land:
                return None
            h_old = _host().height_at(land_h.get((saw, g)), g, x, y)
            h_new = _host().height_at(world._land_of(g), g, x, y)       # the land in use: the patch's, where it has one
            if h_old is None or h_new is None:
                return None
            dz = h_new - h_old
            if abs(dz) < 16 or abs(z - h_old) > 400:
                return None                      # the land barely moved, or it isn't standing on the land
            sinks = z >= 0 > z + dz or (actor and z >= _host().ACTOR_SUNK > z + dz)
            if not sinks and dz < 0 and not actor and top and z < 0:
                t = top()                        # a platform's origin is in the water, its deck above it
                sinks = t is not None and t >= 0 > t + dz
            if sinks:
                left_above_sea[name_of.get(names[last], names[last])] += 1
                return False                     # never from above the sea to below it
            return dz
        moved_by = Counter()
        for bk, (pl, grp, blk, ck) in refs.items():
            if has(blk, "DELE"):
                continue
            base = out[ck][bk][1] if bk in out.get(ck, {}) else blk
            dd = next((d for s_, d in base if s_ == "DATA" and len(d) >= 24), None)
            if dd is None:
                continue
            x, y, z, r1, r2, r3 = struct.unpack_from("<6f", dd)
            oid = name_in(base).lower()

            def top():
                scale = next((struct.unpack_from("<f", d)[0] for s_, d in base if s_ == "XSCL" and len(d) >= 4), 1.0)
                return shapes.top((x, y, z, r1, r2, r3), scale, model_of.get(oid))
            dz = shift(pl, x, y, z, oid in actor_ids, top)
            if dz is False:
                kept_dry.add(bk)
            if not dz:
                continue
            nd = struct.pack("<6f", x, y, z + dz, r1, r2, r3) + dd[24:]
            put(ck, grp, bk, [[s_, nd if s_ == "DATA" else d] for s_, d in base])
            out_heads.setdefault(ck, heads.get(ck))
            g = (int(math.floor(x / 8192)), int(math.floor(y / 8192)))
            moved_by[(name_of.get(pl, pl), order[land_vers[g][-1][0]][0])] += 1
        # doors that arrive outside, on land that moved under them
        arrive_fixed = 0
        for bk, hist in door_hist.items():
            pl, grp, blk, ck = hist[-1]
            if has(blk, "DELE") or any(s_ == "DNAM" for s_, _d in blk):
                continue
            base = out[ck][bk][1] if bk in out.get(ck, {}) else blk
            dodt = next((d for s_, d in base if s_ == "DODT" and len(d) >= 24), None)
            if dodt is None:
                continue
            x, y, z, r1, r2, r3 = struct.unpack_from("<6f", dodt)
            dz = shift(pl, x, y, z, True)        # an arrival is where the player stands
            if not dz:
                continue
            nd = struct.pack("<6f", x, y, z + dz, r1, r2, r3)
            put(ck, grp, bk, [[s_, nd if s_ == "DODT" else d] for s_, d in base])
            out_heads.setdefault(ck, heads.get(ck))
            arrive_fixed += 1
        total = sum(moved_by.values())
        print(f"  Reshaped land: {len(contested)} exterior cell(s) whose land two or more plugins change; "
              f"{total} object(s) moved up or down onto the land that's used"
              + (f", {arrive_fixed} door arrival(s) too" if arrive_fixed else ""))
        for (who, land), n in moved_by.most_common(12):
            print(f"      {n:6} of {who}'s, onto {land}'s land")
        if len(moved_by) > 12:
            print(f"      ... and {len(moved_by) - 12} more")
        if left_above_sea:
            print(f"  Reshaped land: {sum(left_above_sea.values())} left where placed, as that land would take them "
                  f"under the sea; check the mod that lowers it still belongs in this load order:")
            for land, n in left_above_sea.most_common(12):
                print(f"      {n:6} over {land}'s land")

    # people, creatures, containers (and what the loser left in) standing where the winner built nothing - in
    # the void of a layout that isn't there any more - are moved to the place's arrival spot, a little apart
    def data_pos(blk):
        d = next((d for s_, d in blk if s_ == "DATA" and len(d) >= 24), None)
        return struct.unpack_from("<6f", d) if d else None
    for cl, (cell, w, l) in sorted(cells.items()):
        key = ("i", cl)
        spots = [g for g, _c in good.get(cl, [])]
        if not spots:
            continue
        sx, sy, sz, _r1, _r2, sr = struct.unpack_from("<6f", spots[0])
        layout, movers = [], []
        for (c, bk), vers in xver.items():
            if c != cl:
                continue
            if bk in out[key]:
                grp, blk = out[key][bk]
                prov = "patch"
            else:
                prov, grp, blk = vers[-1]
            if has(blk, "DELE"):
                continue
            p6 = data_pos(blk)
            if p6 is None:
                continue
            oid = name_in(blk).lower()
            if oid in actor_ids or oid in cont_ids or bk in kept_bk[cl]:
                movers.append((bk, grp, blk, p6, oid))
            elif prov != l:                      # what still stands there: the winner's, and the original's it kept
                layout.append(p6[:3])
        if len(layout) < 10:
            continue                             # too little of the winner's own to judge what's in the void
        grid = defaultdict(list)
        for x, y, z in layout:
            grid[(int(x // 300), int(y // 300))].append((x, y, z))

        def near(x, y, z):
            gx, gy = int(x // 300), int(y // 300)
            return any((a - x) ** 2 + (b - y) ** 2 + (c - z) ** 2 < 300 ** 2
                       for dx in (-1, 0, 1) for dy in (-1, 0, 1) for a, b, c in grid.get((gx + dx, gy + dy), ()))
        moved = []
        for bk, grp, blk, p6, oid in movers:
            if near(*p6[:3]):
                continue
            i = len(moved)
            ang = i * 0.9
            r = 48 + 24 * (i // 7)
            nd = struct.pack("<6f", sx + r * math.cos(ang), sy + r * math.sin(ang), sz + 8, p6[3], p6[4], p6[5])
            nb = [[s_, nd if s_ == "DATA" else d] for s_, d in blk]
            put(key, grp, bk, nb)
            moved.append(name_in(blk))
        if moved:
            print(f"  '{cell}': {len(moved)} left in the void of the old layout, moved to the entrance: "
                  f"{', '.join(moved[:10])}{' ...' if len(moved) > 10 else ''}")

    # an object one plugin deletes and a later plugin that isn't built on it changes again: the change brings
    # it back (two copies of a replaced walkway, guards a mod took away). The deletion is kept. Chosen interiors
    # are left to the cell winners above.
    revived = []
    for bk, hist in revive_hist.items():
        last_del = max((i for i, h in enumerate(hist) if h[2]), default=None)
        if last_del is None or hist[-1][2]:
            continue
        deleter = hist[last_del][0]
        if any(knows(h[0], deleter) for h in hist[last_del + 1:]):
            continue                                 # a later plugin knew about the deletion and undid it
        reviver, grp, _dele, nm, key = hist[-1]
        if (key[0] == "i" and key[1] in cells) or bk in out.get(key, {}):
            continue
        put(key, grp, bk, [["FRMR", b""], ["NAME", nm], ["DELE", struct.pack("<I", 0)]])
        revived.append((_host().cstr(nm), name_of.get(deleter, deleter), name_of.get(reviver, reviver)))
    if revived:
        print(f"  Objects deleted by one mod and brought back by a later mod that didn't know: {len(revived)} "
              f"kept deleted")
        for oid, deleter, reviver in revived[:20]:
            print(f"    {oid}: deleted by {deleter}, brought back by {reviver}")
        if len(revived) > 20:
            print(f"    ... and {len(revived) - 20} more")

    ctx = getattr(args, "_cell_ctx", None) or _host().run_cell_conflicts(args, plugins, collect=True)
    merged_rows = moved_and_replaced(order, ctx, cells, out, heads, out_heads, put, edit_blocks, knows,
                                     ext_recs, int_recs, masters_of, name_of, snapshot)
    if merged_rows:
        print(f"  Moved and replaced: {len(merged_rows)} object(s) one mod moved and another replaced in place, "
              f"put together (the replacement where the mover put it):")
        for row in merged_rows[:20]:
            print("      " + row)
        if len(merged_rows) > 20:
            print(f"      ... and {len(merged_rows) - 20} more")

    # objects two mods that don't know each other both put in the same spot (what mwcollide hides in the
    # game): the earlier mod's copy is deleted here, so the patch's next rebuild brings it back
    doubled_rows = []
    for key, hide in ctx["doubled"]().items():
        if key[0] == "i" and key[1] in cells:
            continue                                 # the chosen winner's layout decides there
        for v in hide.values():
            oid, loser, winner, kept, bk, grp = v
            # shortcut: ctx["edits"] only has .esp changes; an .esm changing a mod's object is unheard of
            if bk in out.get(key, {}) or ctx["edits"].get(bk) or loser.lower() not in pos or winner.lower() not in pos:
                continue                             # another plugin changes it: deleting would undo that
            put(key, grp, bk, [["FRMR", b""], ["NAME", oid.encode(_host().ENC, _host().MW_ERRORS) + b"\0"], ["DELE", struct.pack("<I", 0)]])
            out_heads.setdefault(key, heads.get(key))
            where = key[1] if key[0] == "i" else f"#{key[1]},{key[2]}"
            doubled_rows.append(f"{where}\t{oid}\t{loser}\t{winner}\t{kept}")
    if doubled_rows:
        print(f"  Doubled objects (two mods put one in the same spot): {len(doubled_rows)} of the earlier mod's "
              f"deleted (listed in {_host().DOUBLED_DELETED_FILE})")
    if not args.dry_run:
        with open(MP.state_path(game_dir, _host().DOUBLED_DELETED_FILE), "w", encoding="utf-8") as f:
            f.write(f"; doubled objects deleted in {_host().CELL_WINNER_PATCH}, {time.strftime('%Y-%m-%d %H:%M:%S')}: "
                    f"cell, object, mod whose copy is deleted, mod whose copy stays, its object. Rebuilt when "
                    f"either mod leaves the load order.\n")
            f.writelines(x + "\n" for x in doubled_rows)

    # a companion a later mod copied (same name, race and sex, new id; the copy took over the original's
    # responses) placed in the same cell as the original: the original's placed reference is deleted
    copy_rows = []
    if not getattr(args, "no_copy_dedupe", False):
        start_text = b"\n".join(t_ for sid, t_ in script_src if sid in start_scripts).lower()
        named = frozenset(o for o in copy_index.copies() if re.search(
            rb"(?<![a-z0-9_])" + re.escape(o.encode(_host().ENC, _host().MW_ERRORS)) + rb"(?![a-z0-9_])", start_text))
        for bk, key, orig, cid in VC.placed_copies(copy_index, npc_refs,
                                                   VC.read_rules(game_dir, create=not args.dry_run), named, knows):
            if key[0] == "i" and key[1] in cells:
                continue                             # the chosen winner's layout decides there
            if bk in out.get(key, {}) or ctx["edits"].get(bk):
                continue                             # another fix or plugin changes it: deleting would undo that
            where = key[1] if key[0] == "i" else f"#{key[1]},{key[2]}"
            o_name = copy_index.npcs[orig].id
            c_name, c_from = copy_index.npcs[cid].id, name_of.get(copy_index.npcs[cid].origin,
                                                                   copy_index.npcs[cid].origin)
            if not _host().fix_review(args).approve(name_of.get(bk[0], bk[0]), ("copy-dedupe", key, bk, cid),
                                            f"'{o_name}' stands in {where} beside its copy '{c_name}' ({c_from})",
                                            f"delete the original's placed reference in {_host().CELL_WINNER_PATCH}"):
                continue
            put(key, npc_grp.get(bk, "p"), bk, [["FRMR", b""], ["NAME", o_name.encode(_host().ENC, _host().MW_ERRORS) + b"\0"],
                                                ["DELE", struct.pack("<I", 0)]])
            out_heads.setdefault(key, heads.get(key))
            copy_rows.append(f"{where}\t{o_name}\t{name_of.get(bk[0], bk[0])} #{bk[1]}\t{c_name}\t{c_from}")
    if copy_rows:
        print(f"  Copied companions: {len(copy_rows)} original(s) standing beside a later mod's copy deleted "
              f"(listed in {_host().COPIES_REMOVED_FILE}; keep = <id> in {VC.RULES_FILE} leaves one):")
        for row in copy_rows:
            print("      " + row.replace("\t", "  "))
    if not args.dry_run:
        with open(MP.state_path(game_dir, _host().COPIES_REMOVED_FILE), "w", encoding="utf-8") as f:
            f.write(f"; companions deleted in {_host().CELL_WINNER_PATCH} beside a later mod's copy, "
                    f"{time.strftime('%Y-%m-%d %H:%M:%S')}: cell, original, its reference, copy, mod that made the "
                    f"copy. keep = <id> in {VC.RULES_FILE} leaves one.\n")
            f.writelines(x + "\n" for x in copy_rows)

    # people left over water: what they stood on was taken away. Runs after all that moves or deletes objects.
    people = {bk: (key[1], key[2]) for bk, (key, oid) in npc_refs.items()
              if key[0] == "e" and oid not in npc_dead
              and (key[1], key[2]) not in old_moved_land}
    moves, rescue, left = _host().find_footing(world, people, out, kept_dry, tag_of, model_of, shapes)
    for bk, ck, grp, blk in moves:
        put(ck, grp, bk, blk)
        out_heads.setdefault(ck, heads.get(ck))
    if moves:
        print(f"  Footing: {len(moves)} people whose footing was taken away moved to footing beside it:")
        for bk, ck, _grp, blk in moves[:20]:
            dd = next((d for s_, d in blk if s_ == "DATA" and len(d) >= 12), None)
            if dd is None:
                continue
            x, y, z = struct.unpack_from("<3f", dd)
            print(f"      {name_in(blk)} in #{ck[1]},{ck[2]}: to {x:.0f}, {y:.0f}, {z:.0f}")
    if left:
        print(f"  Footing: {len(left)} people over water left as they are, to check (all in MWSE\\config\\{_host().RESCUE_DATA}):")
        for line in left[:20]:
            print(f"      {line}")
        if len(left) > 20:
            print(f"      ... and {len(left) - 20} more")
    if rescue:
        print(f"  Footing: {len(rescue)} people may be under water in saves made before this; mwfloatfix, when "
              f"switched on, puts each back once per save")
    if not args.dry_run:
        try:
            _host().write_rescue_data(data_dir, rescue, left)
        except OSError as e:
            print(f"  (could not write {_host().RESCUE_DATA}: {e})", file=sys.stderr)

    # loose items left hanging over what a later mod took away (a bucket on a dock another mod rebuilt lower): put
    # down on what is under them now, as mwfloatfix would in the game. Exteriors only. Runs after all that moves
    # or deletes objects, before the pathgrids.
    float_settled = []                     # put down or resting after all: left out of mwfloatfix_data.json
    float_grids = ({g for g, recs in ext_recs.items() if len({pi for pi, _o in recs}) >= 2}
                   | {g for g, v in land_vers.items() if len(v) >= 2}
                   | {k[1:] for k in out if k[0] == "e"}) - old_moved_land
    if float_grids:
        if not tag_of:
            print("  Floating items: reading what every plugin's objects are...", flush=True)
            tag_of, model_of, _scripted = _host().object_info(order)
        print(f"  Floating items: checking {len(float_grids)} outdoor cell(s) two or more plugins change...",
              file=sys.stderr, flush=True)
        drops, float_left = _host().find_float_drops(world, float_grids, out, tag_of, model_of, shapes,
                                             _host().CELL_WINNER_PATCH.lower(),
                                             esm_only={n.lower() for n, _p in order if n.lower().endswith(".esm")},
                                             settled=float_settled)
        for bk, ck, grp, blk, _line in drops:
            put(ck, grp, bk, blk)
            out_heads.setdefault(ck, heads.get(ck))
        if drops:
            print(f"  Floating items: {len(drops)} put down on what is under them now:")
            for *_x, line in drops[:20]:
                print(f"      {line}")
            if len(drops) > 20:
                print(f"      ... and {len(drops) - 20} more")
        if float_left:
            print(f"  Floating items: {len(float_left)} left as they are (mwfloatfix checks them in the game):")
            for line in float_left[:10]:
                print(f"      {line}")
            if len(float_left) > 10:
                print(f"      ... and {len(float_left) - 10} more")
        # small statics too (an oar on a dock a later mod rebuilt lower): only ones that rested on something where
        # their author put them, and only a short way down (find_float_drops' fixtures)
        fixed, fixture_left = _host().find_float_drops(world, float_grids, out, tag_of, model_of, shapes,
                                               _host().CELL_WINNER_PATCH.lower(),
                                               esm_only={n.lower() for n, _p in order if n.lower().endswith(".esm")},
                                               fixtures=True)
        for bk, ck, grp, blk, _line in fixed:
            put(ck, grp, bk, blk)
            out_heads.setdefault(ck, heads.get(ck))
        if fixed:
            print(f"  Floating fixtures: {len(fixed)} small static(s) put down on what is under them now:")
            for *_x, line in fixed[:20]:
                print(f"      {line}")
            if len(fixed) > 20:
                print(f"      ... and {len(fixed) - 20} more"
                      + ("" if args.dry_run else f" (all listed in {_host().CELL_FIXES_REPORT})"))
            if not args.dry_run:
                try:                # after the moved pieces, which (re)write the file when there are any
                    with open(_host().cell_fixes_report_path(game_dir), "a" if followed else "w", encoding="utf-8") as lf:
                        lf.write("; small statics the Cell Fixes patch puts down on what is under them now, after a "
                                 "mod lowered what they rested on (rewritten by each --fix)\n")
                        for *_x, line in fixed:
                            lf.write(f"floating fixture\t{line}\n")
                except OSError as e:
                    print(f"  (could not write {_host().CELL_FIXES_REPORT}: {e})", file=sys.stderr)
        if fixture_left:
            print(f"  Floating fixtures: {len(fixture_left)} left as they are:")
            for line in fixture_left[:10]:
                print(f"      {line}")
            if len(fixture_left) > 10:
                print(f"      ... and {len(fixture_left) - 10} more")

    # objects a mod left hanging in the sky (a tree at 19000 over the sea), in every outdoor cell: nothing under
    # them for ADRIFT_GAP, nothing scripted or named by a script, not a stash. Deleted here, listed. Before the
    # pathgrids, which then don't steer around them.
    if not tag_of:
        tag_of, model_of, _scripted = _host().object_info(order)
    print("  Objects adrift: checking every outdoor cell for objects with nothing under them...", file=sys.stderr,
          flush=True)
    MC = _host().mastercheck_module()
    adrift, adrift_left = _host().find_adrift(
        world, out, tag_of, model_of, _host().object_info(order)[2],
        lambda: set().union(*(MC.script_ids(t.decode(_host().ENC, _host().MW_ERRORS)) for t in all_script_text)), shapes)
    for bk, ck, grp, oid, _line in adrift:
        put(ck, grp, bk, [["FRMR", b""], ["NAME", oid.encode(_host().ENC, _host().MW_ERRORS) + b"\0"], ["DELE", struct.pack("<I", 0)]])
        out_heads.setdefault(ck, heads.get(ck))
    if adrift:
        print(f"  Objects adrift: {len(adrift)} with nothing under them for {_host().ADRIFT_GAP:.0f} units or more deleted:")
        for *_x, line in adrift[:20]:
            print(f"      {line}")
        if len(adrift) > 20:
            print(f"      ... and {len(adrift) - 20} more")
    if adrift_left:
        print(f"  Objects adrift: {len(adrift_left)} high up and left as they are (check them in the game):")
        for line in adrift_left:
            print(f"      {line}")

    # outdoor references a later plugin put in another cell (mwdialog_crosscell). Listed on every --fix; changed
    # only with --cross-cell-unmove (moves of things scripts or dialogue name) or --cross-cell=clamp|move.
    print("  Cross-cell references: checking outdoor references other plugins put in another cell...",
          file=sys.stderr, flush=True)
    xc_namers = defaultdict(set)
    for sid, text in script_src:
        for oid in MC.script_ids(text.decode(_host().ENC, _host().MW_ERRORS)):
            xc_namers[oid].add(sid)
    slot_of = {n.lower(): i + 1 for i, (n, _p) in enumerate(plugins)}
    xc_moved, xc_out = XC.find_cross_cell(world, _host().ref_history(world), {k: sorted(v) for k, v in xc_namers.items()},
                                          active_scripts, slot_of, out)
    xc_mode, xc_unmove = getattr(args, "cross_cell", None), getattr(args, "cross_cell_unmove", False)
    xc_keep = getattr(args, "cross_cell_moves", False)
    if xc_moved:
        print(f"  Moved by another plugin: {len(xc_moved)} that scripts or dialogue name, moved to another cell by a "
              f"plugin other than their owner (a save may not find them again):")
        for r in xc_moved[:20]:
            print(f"      {XC.moved_line(r)}")
        if len(xc_moved) > 20:
            print(f"      ... and {len(xc_moved) - 20} more")
        if xc_keep:
            own = _host().CELL_WINNER_PATCH.lower()
            kept = XC.keep_moves(xc_moved, own)
            for (sck, sgrp, skey, sblk), (dck, dgrp, dkey, dblk) in kept:
                put(sck, sgrp, skey, sblk)
                out_heads.setdefault(sck, heads.get(sck))
                put(dck, dgrp, dkey, dblk)
                out_heads.setdefault(dck, heads.get(dck) or [["NAME", b"\0"], ["DATA", struct.pack("<Iii", 0, *dck[1:])]])
            print(f"  Moved by another plugin: {len(kept)} kept where the mod put them (--cross-cell-moves): the moved "
                  f"reference deleted and an equal one of {_host().CELL_WINNER_PATCH}'s own placed in the cell it was moved to, "
                  f"with no move record. Check in the game that each is there once and that a new save loads without "
                  f"'Unable to find referenced object' warnings.")
        elif xc_unmove:
            for r in xc_moved:
                if r["parked"]:
                    continue
                ck = ("e",) + r["src"]
                put(ck, r["group"], r["key"], r["fix"])
                out_heads.setdefault(ck, heads.get(ck))
            print(f"  Moved by another plugin: {len(xc_moved)} move(s) cancelled in the patch (--cross-cell-unmove). "
                  f"Unproven fix: check in the game that each is there once and that a new save loads without "
                  f"'Unable to find referenced object' warnings.")
        else:
            print("      (not changed; --cross-cell-moves keeps them where the mod put them, --cross-cell-unmove "
                  "cancels the moves; then check them in the game)")
    if xc_out:
        print(f"  Outside their cell: {len(xc_out)} put outside their cell by a later plugin without being moved there "
              f"({sum(1 for r in xc_out if r['names'])} named by scripts or dialogue):")
        for r in xc_out[:20]:
            print(f"      {XC.outside_line(r)}")
        if len(xc_out) > 20:
            print(f"      ... and {len(xc_out) - 20} more")
        if xc_mode in ("clamp", "move"):
            done = 0
            for r in xc_out:
                if r[xc_mode] is not None:
                    ck = ("e",) + r["src"]
                    put(ck, r["group"], r["key"], r[xc_mode])
                    out_heads.setdefault(ck, heads.get(ck))
                    done += 1
            print(f"  Outside their cell: {done} " + ("pulled back inside" if xc_mode == "clamp" else
                  "filed in the cell they stand in") + f" (--cross-cell={xc_mode}); {len(xc_out) - done} left")
        else:
            print("      (not changed; --cross-cell=clamp pulls them back inside, --cross-cell=move files them where "
                  "they stand)")

    # pathgrids walking people into what a mod their plugin doesn't know built. Runs after all that moves objects.
    # --full runs this only on the last --fix (FULL_FINAL_PASS), after --clean and the last --sort.
    ext_pathgrids = {g: source for nm, g, source in all_pgrd if nm not in interiors}
    ext_pathgrids = {g: source for g, source in ext_pathgrids.items() if source is not None}
    new_pgrds, paths_fixed, paths_left, pg_reused = {}, [], [], 0
    defer_pathgrids = getattr(args, "defer_pathgrids", False)
    if not (defer_pathgrids or _host().IN_FULL and not _host().FULL_FINAL_PASS and getattr(args, "fix", False)):
        pg_t0 = time.time()
        if ext_pathgrids and not tag_of:
            print("  Pathgrids: reading what every plugin's objects are...", flush=True)
            tag_of, model_of, _scripted = _host().object_info(order)

        def pg_progress(done, total):
            _host().count_title("mwdialog_check - pathgrids", done, total)
            print(f"  Pathgrids: checking {done}/{total} outdoor cells for paths into objects...",
                  end="\n" if done == total else "\r", flush=True)
        pg_cache_path = MP.cache_path(game_dir, _host().PATHGRID_CACHE_FILE)
        pg_cache = _host().load_pathgrid_cache(pg_cache_path)
        if ext_pathgrids:
            _host().begin_count()
        try:
            new_pgrds, paths_fixed, paths_left, pg_reused = _host().repair_pathgrids(
                world, ext_pathgrids, out, tag_of, model_of, shapes,
                progress=pg_progress if ext_pathgrids else None, cache=pg_cache)
        finally:
            if ext_pathgrids:
                _host().end_count("mwdialog_check - Cell Fixes")
        if pg_reused:
            print(f"  Pathgrids: {pg_reused} cell(s) unchanged since an earlier check: taken from {_host().PATHGRID_CACHE_FILE}")
        # the stage's time, as the asset check prints its own: [seconds] what
        print(f"[{int(time.time() - pg_t0)}s] Pathgrids: {len(ext_pathgrids)} outdoor pathgrid(s), {pg_reused} taken from "
              f"{_host().PATHGRID_CACHE_FILE}", file=sys.stderr, flush=True)
        if not args.dry_run:
            try:
                _host().save_pathgrid_cache(pg_cache_path, pg_cache)
            except OSError as e:
                print(f"  (could not write {_host().PATHGRID_CACHE_FILE}: {e})", file=sys.stderr)
        for g in new_pgrds:
            out_heads.setdefault(("e",) + g, heads.get(("e",) + g))
        if paths_fixed:
            print(f"  Pathgrids: {len(new_pgrds)} cell(s) whose paths ran into objects another mod put there, "
                  f"{len(paths_fixed)} put right:")
            for line in paths_fixed[:20]:
                print(f"      {line}")
            if len(paths_fixed) > 20:
                print(f"      ... and {len(paths_fixed) - 20} more")
        if paths_left:
            print(f"  Pathgrids: {len(paths_left)} left to check (all listed in {_host().PATHGRID_FIXES_FILE}):")
            for line in paths_left[:10]:
                print(f"      {line}")
            if len(paths_left) > 10:
                print(f"      ... and {len(paths_left) - 10} more")
        if report is not None:
            real = {n.lower(): n for n, _p in plugins}
            for sev, lines, why in (("WARN", paths_fixed, f"--fix reroutes it in {_host().CELL_WINNER_PATCH}"),
                                    ("INFO", paths_left, "left as it is")):
                for line in lines:
                    m = _host().PATHGRID_LINE_RE.match(line)
                    if m:
                        report.add(sev, real.get(m["author"], m["author"]), f"pathgrid #{m['cell']}", "",
                                   f"{m['msg']} (an object another plugin placed; {why})")
                    else:
                        report.add(sev, _host().CELL_WINNER_PATCH, "pathgrid", "", line)
        pg_file = MP.state_path(game_dir, _host().PATHGRID_FIXES_FILE)
        if not args.dry_run and (paths_fixed or paths_left):
            with open(pg_file, "w", encoding="utf-8") as f:
                f.write(f"; pathgrids, {time.strftime('%Y-%m-%d %H:%M:%S')}: FIXED in {_host().CELL_WINNER_PATCH}; REPORTED "
                        f"with why it was left as it is\n")
                f.writelines(f"FIXED     {x}\n" for x in paths_fixed)
                f.writelines(f"REPORTED  {x}\n" for x in paths_left)
        elif not args.dry_run and os.path.exists(pg_file):
            os.remove(pg_file)

    # pathgrid points on land the seam step changed follow it, as objects do (with the reshaped-land step's guards)
    pg_moved = 0
    for g in sorted(seam_land):
        src = ext_pathgrids.get(g)
        if src is None:
            continue
        try:
            subs, points, links = _host().parse_pgrd(new_pgrds[g][16:] if g in new_pgrds else world._record(*src))
        except _host().FormatError:
            continue
        old = world._land_of(g, world.knows(world.names[src[0]]))
        n = 0
        for p in points:
            x, y = p[0] + g[0] * 8192, p[1] + g[1] * 8192
            h_old, h_new = _host().height_at(old, g, x, y), _host().height_at(world.repaired[g][0], g, x, y)
            if h_old is not None and abs(h_new - h_old) >= 16 and abs(p[2] - h_old) <= 400:
                p[2] = int(round(p[2] + h_new - h_old))
                n += 1
        if n:
            new_pgrds[g] = _host().pack_pgrd(subs, points, links)
            out_heads.setdefault(("e",) + g, heads.get(("e",) + g))
            pg_moved += n
    if pg_moved:
        print(f"  Terrain seams: {pg_moved} pathgrid point(s) moved up or down with the land")

    # door owners copied with a cloned door (door_owner_verdicts): only the two clear rules are applied
    _host().set_title("mwdialog_check - Cell Fixes: door owners")
    doors, finals = [], {}
    for bk, hist in door_hist.items():
        pl, grp, blk, ck = hist[-1]
        if has(blk, "DELE") or (ck[0] == "i" and ck[1] in cells):
            continue
        owner = next((_host().cstr(d).lower() for s_, d in blk if s_ == "ANAM"), "")
        dest = next((_host().cstr(d) for s_, d in blk if s_ == "DNAM"), "")
        if not owner or not dest:
            continue
        orig = next((h[2] for h in hist if h[0] == bk[0] and bk[0] in _host().OFFICIAL_MASTERS), None)
        vanilla = next((_host().cstr(d).lower() for s_, d in orig if s_ == "ANAM"), "") if orig is not None else None
        doors.append((ck, bk, owner, dest, vanilla))
        finals[bk] = (pl, grp, blk, ck)
    reachable = {_host().cstr(d).lower() for hist in door_hist.values() for _p, _g, b, _c in hist
                 for s_, d in b if s_ == "DNAM"}
    owners_fixed, owners_left = [], []
    for bk, msg, action in _host().door_owner_verdicts(doors, list(npc_refs.values()), npc_class, npc_name, reachable):
        if action is None:
            owners_left.append(f"{name_of.get(finals[bk][0], finals[bk][0])}: {msg}")
            continue
        pl, grp, blk, ck = finals[bk]
        base = out[ck][bk][1] if bk in out.get(ck, {}) else [list(x) for x in blk]
        nb = [[s_, action.encode(_host().ENC, _host().MW_ERRORS) + b"\0"] if s_ == "ANAM" else [s_, d]
              for s_, d in base if s_ != "ANAM" or action]
        put(ck, grp, bk, nb)
        out_heads.setdefault(ck, heads.get(ck))
        owners_fixed.append(f"{name_of.get(pl, pl)}: {msg}")
    if owners_fixed:
        print(f"  Door owners: {len(owners_fixed)} copied with the door, now fixed:")
        for t_ in owners_fixed[:20]:
            print(f"    {t_}")
        if len(owners_fixed) > 20:
            print(f"    ... and {len(owners_fixed) - 20} more")
    if owners_fixed or owners_left:
        print(f"  Door owners: {len(owners_left)} questionable, left as they are; all are listed in {_host().DOOR_OWNERS_LIST}")
    # containers and objects owned by someone elsewhere (item_owner_verdicts): only the one-resident rule
    items, things_fixed = [], 0
    for bk, (pl, grp, blk, ck) in own_last.items():
        oid = next((_host().cstr(d) for s_, d in blk if s_ == "NAME"), "").lower()
        if has(blk, "DELE") or has(blk, "DNAM") or oid in door_ids or ck[1] in cells:
            continue
        owner = next((_host().cstr(d).lower() for s_, d in blk if s_ == "ANAM"), "")
        items.append((ck, bk, owner, "container" if oid in cont_ids else "object", own_vanilla.get(bk)))
    for ck, owner, members, msg, action in _host().item_owner_verdicts(items, list(npc_refs.values()), npc_class,
                                                               npc_name, reachable):
        pls = sorted({name_of.get(own_last[b][0], own_last[b][0]) for b in members})
        line = f"{', '.join(pls)}: cell {ck[1]}: {msg}"
        if action is None:
            owners_left.append(line)
            continue
        for bk in members:
            pl, grp, blk, _ck = own_last[bk]
            base = out[ck][bk][1] if bk in out.get(ck, {}) else [list(x) for x in blk]
            put(ck, grp, bk, [[s_, action.encode(_host().ENC, _host().MW_ERRORS) + b"\0"] if s_ == "ANAM" else [s_, d]
                              for s_, d in base])
        out_heads.setdefault(ck, heads.get(ck))
        owners_fixed.append(line)
        things_fixed += 1
    if things_fixed:
        print(f"  Owners of containers and objects: {things_fixed} cell(s) given to the one person living there "
              f"(listed in {_host().DOOR_OWNERS_LIST})")
    # things a mod added with no owner to a place one person owned: given to that person (unowned_added_verdicts)
    named_text = b"\n".join(all_script_text).lower()
    added = defaultdict(list)
    for bk, (pl, grp, blk, ck) in added_last.items():
        oid = name_in(blk).lower()
        if (ck[1] in cells or not (oid in item_ids or oid in cont_ids or oid in carry_lights) or oid in scripted_ids
                or any(has(blk, s_) for s_ in ("DELE", "ANAM", "CNAM", "BNAM"))
                or (oid not in official_ids and oid.encode(_host().ENC, _host().MW_ERRORS) in named_text)):   # a mod's quest item
            continue
        added[ck].append(bk)
    unowned_fixed = 0
    for ck, owner, members in _host().unowned_added_verdicts(base_owners, added, list(npc_refs.values()), npc_class,
                                                     npc_dead):
        by_pl = Counter(name_of.get(added_last[b][0], added_last[b][0]) for b in members)
        if not _host().fix_review(args).approve(", ".join(sorted(by_pl)), ("assign-owner", ck, tuple(sorted(members))),
                                        f"{len(members)} unowned references in {ck[1]}",
                                        f"give them to {owner} in {_host().CELL_WINNER_PATCH}"):
            continue
        for bk in members:
            pl, grp, blk, _ck = added_last[bk]
            base = out[ck][bk][1] if bk in out.get(ck, {}) else [list(x) for x in blk]
            at = next((i for i, (s_, _d) in enumerate(base) if s_ not in ("FRMR", "NAME", "UNAM", "XSCL")),
                      len(base))                       # ANAM goes where the construction set writes it
            put(ck, grp, bk, base[:at] + [["ANAM", owner.encode(_host().ENC, _host().MW_ERRORS) + bytes(1)]] + base[at:])
        out_heads.setdefault(ck, heads.get(ck))
        for pl, n in sorted(by_pl.items()):
            msg = (f"{n} thing(s) placed here with no owner, where the official game gives '{owner}' nearly "
                   f"everything: --fix gives them to '{owner}'")
            owners_fixed.append(f"{pl}: cell {ck[1]}: {msg}")
            if report is not None:
                report.add("WARN", pl, f"cell {ck[1]}", owner, msg, related_plugins=None)
        unowned_fixed += len(members)
    if unowned_fixed:
        print(f"  Owners of things mods added with none: {unowned_fixed} given to the person who owns the rest of "
              f"the place (listed in {_host().DOOR_OWNERS_LIST})")
    # the rest, where several people or a faction own the place: the owner of the nearest official thing
    given = {bk for ck in out for bk, (_g, blk_) in out[ck].items() if any(s_ in ("ANAM", "CNAM") for s_, _d in blk_)}
    near_added = defaultdict(list)
    for ck, refs in added.items():
        for bk in refs:
            dd = next((d for s_, d in added_last[bk][2] if s_ == "DATA" and len(d) >= 12), None)
            if bk not in given and dd is not None:
                near_added[ck].append((bk, struct.unpack_from("<3f", dd)))
    things_now = {ck: [(ipos[(ck[1], b)][1:4], o) for b, o in v
                       if (ck[1], b) in ipos and not ipos[(ck[1], b)][4]]   # where they are now; deleted ones out
                  for ck, v in base_things.items()}
    by_cell = defaultdict(list)
    for ck, bk, owner in _host().nearest_owner_verdicts(things_now, near_added, list(npc_refs.values()), npc_class,
                                                npc_dead):
        by_cell[ck].append((bk, owner))
    near_fixed = 0
    for ck, members in sorted(by_cell.items(), key=repr):
        refs = tuple(sorted(bk for bk, _o in members))
        by_pl = Counter(name_of.get(added_last[b][0], added_last[b][0]) for b in refs)
        names = sorted({o[1] for _b, o in members})
        if not _host().fix_review(args).approve(", ".join(sorted(by_pl)), ("assign-nearest-owner", ck, refs),
                                        f"{len(refs)} unowned references in {ck[1]}",
                                        f"give each the owner of the nearest official thing ({', '.join(names[:4])}"
                                        f"{', ...' if len(names) > 4 else ''}) in {_host().CELL_WINNER_PATCH}"):
            continue
        for bk, owner in members:
            pl, grp, blk, _ck = added_last[bk]
            base = out[ck][bk][1] if bk in out.get(ck, {}) else [list(x) for x in blk]
            at = next((i for i, (s_, _d) in enumerate(base) if s_ not in ("FRMR", "NAME", "UNAM", "XSCL")),
                      len(base))
            own = ([["ANAM", owner[1].encode(_host().ENC, _host().MW_ERRORS) + bytes(1)]] if owner[0] == "npc" else
                   [["CNAM", owner[1].encode(_host().ENC, _host().MW_ERRORS) + bytes(1)], ["INDX", struct.pack("<i", owner[2])]])
            put(ck, grp, bk, base[:at] + own + base[at:])
        out_heads.setdefault(ck, heads.get(ck))
        for pl, n in sorted(by_pl.items()):
            msg = (f"{n} thing(s) placed here with no owner, where the official game owns the things around them: "
                   f"--fix gives each the owner of the nearest official thing ({', '.join(names)})")
            owners_fixed.append(f"{pl}: cell {ck[1]}: {msg}")
            if report is not None:
                report.add("WARN", pl, f"cell {ck[1]}", names[0], msg, related_plugins=None)
        near_fixed += len(refs)
    if near_fixed:
        print(f"  Owners of things mods added with none: {near_fixed} given the owner of the nearest official thing "
              f"in a place several people or a faction own (listed in {_host().DOOR_OWNERS_LIST})")
    if not args.dry_run:
        with open(MP.state_path(game_dir, _host().DOOR_OWNERS_LIST), "w", encoding="utf-8") as f:
            f.write(f"; door owners, {time.strftime('%Y-%m-%d %H:%M:%S')}: changed in {_host().CELL_WINNER_PATCH}, then the "
                    f"questionable ones left as they are\n")
            f.writelines(f"CHANGED  {x}\n" for x in owners_fixed)
            f.writelines(f"LEFT     {x}\n" for x in owners_left)

    _host().set_title("mwdialog_check - Cell Fixes: writing the patch")
    if not any(out.values()) and not pgrds and not new_pgrds and not seam_land:
        print("  Nothing to change.")
        drop_patch()
        return 0
    if args.dry_run:
        print(f"  Dry run: {_host().CELL_WINNER_PATCH} not written.")
        return 0
    lookup = _host().index_dir(data_dir)
    needed = used | {w for _c, w, _l in cells.values()} | losers \
        | {world.names[ext_pathgrids[g][0]].lower() for g in new_pgrds}
    needed.discard(_host().CELL_WINNER_PATCH.lower())     # its own new references (--cross-cell-moves) need no master
    masters = patch_masters(needed, lookup, pos)
    midx = {m.lower(): i + 1 for i, m in enumerate(masters)}
    recs, count = b"", 0
    for lid, idx in sorted(ltex_new.items(), key=lambda t: t[1]):   # the textures its own land (seams) uses
        body = b"".join(_host().pack_sub(n_, struct.pack("<I", idx) if n_ == "INTV" else d)
                        for n_, d in _host().iter_subs(ltex_last[lid]))
        recs += b"LTEX" + struct.pack("<III", len(body), 0, 0) + body
        count += 1
    for key, refs in out.items():
        if not refs:
            continue
        head = out_heads.get(key) or heads.get(key)
        if head is None:
            continue
        body = b"".join(_host().pack_sub(s_, d) for s_, d in head)
        for grp in ("p", "t"):
            blocks = []
            for (owner, idx), (g, blk) in refs.items():
                if g != grp:
                    continue
                if owner == _host().CELL_WINNER_PATCH.lower():    # a reference of its own (--cross-cell-moves)
                    ref = struct.pack("<I", idx)
                elif owner not in midx:
                    continue
                else:
                    ref = struct.pack("<I", (midx[owner] << 24) | idx)
                if blk[0][0] == "MVRF":          # moved to another cell: the MVRF and its FRMR name it
                    blk[:] = [[s_, ref if s_ in ("MVRF", "FRMR") else d] for s_, d in blk]
                else:
                    blk[0] = ["FRMR", ref]
                blocks.append(blk)
            if grp == "t" and blocks:
                body += _host().pack_sub("NAM0", struct.pack("<I", len(blocks)))
            for blk in blocks:
                body += b"".join(_host().pack_sub(s_, d) for s_, d in blk)
        recs += b"CELL" + struct.pack("<III", len(body), 0, 0) + body
        count += 1
        if key[0] == "e" and key[1:] in seam_land:       # its land, then its pathgrid, as the CS writes them
            recs += seam_land[key[1:]]
            count += 1
        if key[0] == "e" and key[1:] in new_pgrds:
            recs += new_pgrds[key[1:]]
            count += 1
    for key, head in out_heads.items():          # head only: the cell's settings without the loser
        if not out.get(key) and head is not None:
            body = b"".join(_host().pack_sub(s_, d) for s_, d in head)
            recs += b"CELL" + struct.pack("<III", len(body), 0, 0) + body
            count += 1
            if key[0] == "e" and key[1:] in seam_land:
                recs += seam_land[key[1:]]
                count += 1
            if key[0] == "e" and key[1:] in new_pgrds:
                recs += new_pgrds[key[1:]]
                count += 1
    for r in pgrds:
        recs += r
        count += 1
    desc = _host().CELL_PATCH_DESCRIPTION
    hedr = (struct.pack("<fI", 1.3, 0) + _host().CELL_PATCH_AUTHOR.encode(_host().ENC, _host().MW_ERRORS).ljust(32, b"\0")
            + desc.encode(_host().ENC, _host().MW_ERRORS)[:255].ljust(256, b"\0") + struct.pack("<I", count))
    subs = [_host().pack_sub("HEDR", hedr)]
    for mname in masters:
        subs += [_host().pack_sub("MAST", mname.encode(_host().ENC, _host().MW_ERRORS) + b"\0"),
                 _host().pack_sub("DATA", struct.pack("<Q", os.path.getsize(os.path.join(data_dir, mname))))]
    hb = b"".join(subs)
    new_data = b"TES3" + struct.pack("<III", len(hb), 0, 0) + hb + recs
    if not _host().keeps_deletions(out_path, new_data, args, plugins):
        return
    if not os.path.isfile(out_path) or _host().read_plugin_bytes(out_path) != new_data:
        if os.path.isfile(out_path):
            shutil.copy2(out_path, _host().backup_path(out_path))
        _host().write_plugin_bytes(out_path, new_data)
    else:
        MH.note_written_plugin(out_path, new_data)
    _host().note_patch_inputs(out_path, plugins)
    try:
        _host().write_float_settled(game_dir, out_path, float_settled)
    except OSError as e:
        print(f"  (could not write {_host().FLOAT_SETTLED_FILE}: {e})", file=sys.stderr)
    when = max(os.path.getmtime(os.path.join(data_dir, m)) for m in masters) + 60
    os.utime(out_path, (when, when))
    cur = _host().read_load_order(args) or []
    if _host().CELL_WINNER_PATCH.lower() not in {n.lower() for n in cur}:
        tail = {x.lower() for x in OUR.tail_after(_host().CELL_WINNER_PATCH)}      # the patches that load after it
        at = next((i for i, n in enumerate(cur) if n.lower() in tail), len(cur))
        _host().set_game_files(args.ini or os.path.join(game_dir, "Morrowind.ini"), cur[:at] + [_host().CELL_WINNER_PATCH] + cur[at:],
                       "--fix (cell winners)")
    with MT.open_log(MP.state_path(game_dir, args.fix_log), "a", encoding="utf-8") as lf:
        lf.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {_host().CELL_WINNER_PATCH}: "
                 + "; ".join(f"{c}: {name_of[w]} over {name_of[l]}" for c, w, l in cells.values()) + "\n")
        for x in owners_fixed:
            lf.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {_host().CELL_WINNER_PATCH}: "
                     f"{'owner' if ': cell ' in x else 'door owner'}: {x}\n")
    print(f"  Wrote {_host().CELL_WINNER_PATCH} ({count} record(s)); it loads near the end, before the Multipatch.")
    return 0
