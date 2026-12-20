"""mwdialog_masters.py - a plugin's master list: adding and removing a master, whether an added one is still
used, and which plugins a set of patches covers.
"""
import os
import shutil
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mwdialog_tes3 as _T  # noqa: E402
from mwdialog_backup import (  # noqa: E402
    backup_path, index_dir)
from mwdialog_loadorder import (  # noqa: E402
    LOAD_ORDER_FILE, sort_vanilla)
from mwdialog_tes3 import (  # noqa: E402
    FormatError, MW_ERRORS, cstr, iter_records, iter_subs, pack_sub,
    read_header_masters, read_plugin_bytes, set_hedr_count, write_plugin_bytes)


def check_masters_for_play(args, names):
    """Before the game starts: every active plugin's masters must be active and load before it, and
    every listed plugin must exist. Returns a list of problems (empty if all is well)."""
    data_dir = os.path.abspath(args.data_dir)
    lookup = index_dir(data_dir)
    problems = []
    paths = []
    for n in names:
        p = lookup.get(n.lower())
        if p is None:
            problems.append(f"{n}: listed in {LOAD_ORDER_FILE} but not in Data Files")
        else:
            paths.append(p)
    order = [os.path.basename(p) for p in sort_vanilla(paths)]       # how the game orders them: by date
    pos = {n.lower(): i for i, n in enumerate(order)}
    for n in order:
        try:
            masters = read_header_masters(lookup[n.lower()])
        except (OSError, FormatError) as e:
            problems.append(f"{n}: could not be read ({e})")
            continue
        for m in masters:
            ml = m.lower()
            if ml not in pos:
                where = ("it is in Data Files but not in the load order (turned off)" if ml in lookup
                         else "it isn't in Data Files at all (not installed)")
                problems.append(f"{n}: needs master '{m}', but {where}")
            elif pos[ml] > pos[n.lower()]:
                problems.append(f"{n}: needs master '{m}', but the master loads after it "
                                f"(load order position {pos[ml] + 1} vs {pos[n.lower()] + 1})")
    return problems


FIXABLE_EXT = (".esp",)


def covered_by_patches(issue, covered):
    """Is this issue one that the existing patches (their contents in `covered`) already fix?"""
    sev, plugin, topic, info, msg = issue
    if not plugin.lower().endswith(FIXABLE_EXT) and (topic.lower(), info.lower()) in covered:
        return True
    if topic.startswith("script ") and (("script-object", info.lower()) in covered
                                        or ("placed-object", info.lower()) in covered):
        return True
    if topic.startswith("cell ") and "isn't defined yet" in msg and ("early-object", info.lower()) in covered:
        return True
    if topic.startswith("script ") and ("loads later" in msg or "is temporary" in msg) \
            and "in a master" not in msg \
            and (("early-placed", info.lower()) in covered if ("copy of it is placed" in msg
                                                              or "is temporary" in msg)
                 else ("early-object", info.lower()) in covered):
        return True
    return False


def master_closure(world, plugins, patched):
    """The patched masters plus everything they depend on, in load order."""
    need, stack = set(), [p.lower() for p in patched]
    while stack:
        p = stack.pop()
        if p in need:
            continue
        need.add(p)
        stack.extend(m.lower() for m in world.masters.get(p, []))
    return [(n, path) for n, path in plugins if n.lower() in need]


def write_inplace(path, out, backup=True, read_as=None):
    """Write records over a plugin in place: .bak first, record count set, date kept (hard links stay).
    A master (.esm) is never edited: its fixes go into the ESM fixes patch, so this refuses one."""
    if str(path).lower().endswith(".esm"):
        raise OSError(f"{os.path.basename(path)} is a master; a master is never edited (its fixes go in the patch)")
    original = read_plugin_bytes(path)
    if read_as is not None:                     # read_as: content_id() of what `out` was made from
        _T.check_unchanged({path: read_as}, path, original)
    if len(out) != sum(1 for _ in iter_records(original)):
        out[0] = set_hedr_count(out[0], len(out) - 1)
    payload = b"".join(out)
    if payload == original:
        return None
    st = os.stat(path)
    bak = None
    if backup:
        bak = backup_path(path)
        shutil.copy2(path, bak)
    write_plugin_bytes(path, payload, keep_times=st)
    return bak


def add_master(path, master_name, master_path):
    """Append `master_name` to a plugin's master list (MAST + DATA size), in place (.bak first, date kept).
    Appending keeps every existing master's index, so the plugin's references don't change."""
    data = read_plugin_bytes(path)
    recs = list(iter_records(data))
    off, tag, flags, body = recs[0]
    if tag != "TES3":
        raise FormatError("no TES3 header")
    subs = list(iter_subs(body))
    if any(n == "MAST" and cstr(d).lower() == master_name.lower() for n, d in subs):
        return None
    new = b"".join(pack_sub(n, d) for n, d in subs)
    new += pack_sub("MAST", master_name.encode(_T.ENC, MW_ERRORS) + b"\0") + pack_sub("DATA", struct.pack("<Q", os.path.getsize(master_path)))
    head = b"TES3" + struct.pack("<I", len(new)) + data[off + 8:off + 16] + new
    out = [head] + [data[o:o + 16 + len(b)] for o, _t, _f, b in recs[1:]]
    return write_inplace(path, out)


def _refs_use_master(recs, idx, n_masters):
    """True when a cell reference in these records points at master #idx (1-based), or at a later master
    while there is one (taking #idx out would renumber those)."""
    later = n_masters > idx
    for _o, t, _f, b in recs:
        if t == "CELL":
            for n, d in iter_subs(b):
                if n in ("FRMR", "MVRF") and len(d) >= 4 and (struct.unpack_from("<I", d)[0] >> 24) >= idx:
                    if later or (struct.unpack_from("<I", d)[0] >> 24) == idx:
                        return True
    return False


def added_master_in_use(path, master_name):
    """Would remove_master refuse? (a reference uses that master's index). False when it isn't a master."""
    data = read_plugin_bytes(path)
    recs = list(iter_records(data))
    names = [cstr(d) for n, d in iter_subs(recs[0][3]) if n == "MAST"]
    low = [x.lower() for x in names]
    if master_name.lower() not in low:
        return False
    return _refs_use_master(recs[1:], low.index(master_name.lower()) + 1, len(names))


def remove_master(path, master_name):
    """Take a master this tool added back out of a plugin (in place, .bak first). Refused when any
    reference in the plugin uses that master's index."""
    data = read_plugin_bytes(path)
    recs = list(iter_records(data))
    off, tag, flags, body = recs[0]
    subs = list(iter_subs(body))
    names = [cstr(d) for n, d in subs if n == "MAST"]
    low = [x.lower() for x in names]
    if master_name.lower() not in low:
        return None
    idx = low.index(master_name.lower()) + 1               # 1-based, as references count them
    if _refs_use_master(recs, idx, len(names)):
        raise FormatError(f"a reference uses master #{idx} or a later one")
    keep, skip_data = [], False
    for n, d in subs:
        if n == "MAST" and cstr(d).lower() == master_name.lower():
            skip_data = True
            continue
        if n == "DATA" and skip_data:
            skip_data = False
            continue
        keep.append(pack_sub(n, d))
    new = b"".join(keep)
    head = b"TES3" + struct.pack("<I", len(new)) + data[off + 8:off + 16] + new
    return write_inplace(path, [head] + [data[o:o + 16 + len(b)] for o, _t, _f, b in recs[1:]])


# ---------------------------------------------------------------------------------------------------------
# Unused masters: removing a master listed in a plugin's header when nothing in the plugin uses it
# ---------------------------------------------------------------------------------------------------------
import re  # noqa: E402

from mwdialog_tes3 import cell_key, content_id, first_sub, record_id  # noqa: E402

_UNUSED_CACHE = {}


def _plugin_scan(path):
    """One scan of a plugin for the unused-master checks: its header masters, the CELL reference master
    indices it uses (1-based), the records, cells and topics it defines, and the names and script text it
    mentions."""
    data = read_plugin_bytes(path)
    recs = list(iter_records(data))
    if not recs or recs[0][1] != "TES3":
        raise FormatError("no TES3 header")
    masters = [cstr(d) for n, d in iter_subs(recs[0][3]) if n == "MAST"]
    refs, malformed = set(), False
    ids, cells, cell_keys, topics, used, texts = set(), set(), set(), set(), set(), []
    from mwdialog_records import plugin_references, script_cell_refs     # local: avoids an import cycle
    for off, tag, _flags, body in recs:
        if tag == "TES3":
            continue
        if tag == "CELL":
            for sname, sdata in iter_subs(body, off):
                if sname in ("FRMR", "MVRF"):
                    if len(sdata) < 4:
                        malformed = True
                        continue
                    k = struct.unpack_from("<I", sdata)[0] >> 24
                    if k:
                        refs.add(k)
            ck, _label = cell_key(body)
            if ck is not None:
                cell_keys.add(ck)
        for sname, sdata in iter_subs(body, off):
            if sname == "NPCO" and len(sdata) >= 36:       # inventory item: count + 32-byte object id
                item = cstr(sdata[4:36])
                if item:
                    used.add(item.lower())
                continue
            if sname in ("AI_E", "AI_F") and len(sdata) >= 46:   # escort/follow target: after x, y, z, duration
                item = cstr(sdata[14:46])
                if item:
                    used.add(item.lower())
                continue
            if sname == "AI_A" and len(sdata) >= 32:       # activate target
                item = cstr(sdata[:32])
                if item:
                    used.add(item.lower())
                continue
            if sname == "NPCS" and len(sdata) >= 32:       # an NPC's or creature's items
                item = cstr(sdata[:32])
                if item:
                    used.add(item.lower())
                continue
            if sname in ("FRMR", "MVRF", "DELE", "DATA", "SCTX", "SCDT") or len(sdata) > 256:
                continue
            s = cstr(sdata)
            if s:
                used.add(s.lower())
        if tag == "DIAL":
            nm = first_sub(body, b"NAME")
            if nm is not None and cstr(nm):
                topics.add(cstr(nm).lower())
        elif tag == "CELL":
            nm = first_sub(body, b"NAME")
            if nm is not None and cstr(nm):
                cells.add(cstr(nm).lower())
        else:
            rid = record_id(tag, body)
            if rid is not None and isinstance(rid[1], str):
                ids.add((tag, rid[1]))
        if tag == "SCPT":
            tx = first_sub(body, b"SCTX") or first_sub(body, b"SCDT")
            if tx:
                texts.append(tx.decode(_T.ENC, MW_ERRORS).lower())
        elif tag == "INFO":
            for sname, sdata in iter_subs(body, off):
                if sname == "BNAM":                         # the response's result script
                    texts.append(sdata.decode(_T.ENC, MW_ERRORS).lower())
                elif sname == "SCVR" and len(sdata) > 5:    # any condition's name: global, item, journal...
                    v = cstr(sdata[5:]).lower()
                    if v:
                        used.add(v)
    cell_filters = set()
    for kind, name in plugin_references(data):
        if name:
            used.add(name.lower())
            if kind in ("cell", "not cell"):
                cell_filters.add(name.lower())
    for tx in texts:                                    # GetPCCell "x" and the like also match by prefix
        cell_filters |= {cell.lower() for _func, cell in script_cell_refs(tx)}
    used |= cells | topics | {i for _t, i in ids}
    return {"masters": masters, "ref": refs, "malformed": malformed, "ids": ids, "cells": cells,
            "cell_keys": cell_keys, "topics": topics, "used": used, "cell_filters": tuple(cell_filters),
            "text": "\n".join(texts)}


def _master_defs(path):
    """What a master file defines: record ids, cell names and keys, topic names, and all those names
    (lowercase). Cached by path, size and changed time."""
    st = os.stat(path)
    key = (os.path.abspath(path), st.st_size, st.st_mtime_ns)
    hit = _UNUSED_CACHE.get(key)
    if hit is not None:
        return hit
    from mwdialog_records import defined_names
    data = read_plugin_bytes(path)
    ids_raw, cells, topics = defined_names(data)
    ids = set()
    for tag, names in ids_raw.items():
        if tag != "*":
            ids |= {(tag, n) for n in names}
    cell_keys = set()
    for off, tag, _flags, body in iter_records(data):
        if tag == "CELL":
            ck, _label = cell_key(body)
            if ck is not None:
                cell_keys.add(ck)
    out = {"ids": ids, "cells": cells, "cell_keys": cell_keys, "topics": topics,
           "names": {i for _t, i in ids} | cells | topics}
    _UNUSED_CACHE[key] = out
    return out


def _usage_for(scan, master, idx, lookup):
    """What a scanned plugin uses from one listed master (`idx`: its 1-based header position)."""
    mpath = lookup.get(master.lower()) if lookup else None
    ref = idx in scan["ref"] or scan["malformed"]
    if not mpath or not os.path.isfile(mpath):
        return {"ref": ref, "overrides": [], "names": [], "missing": True}
    try:
        md = _master_defs(mpath)
    except (OSError, FormatError):
        return {"ref": ref, "overrides": [], "names": [], "missing": True}
    overrides = [f"{tag} {i}" for tag, i in sorted(scan["ids"] & md["ids"])]
    overrides += [f"cell {k[1] if k[0] == 'i' else f'({k[1]}, {k[2]})'}"
                  for k in sorted(scan["cell_keys"] & md["cell_keys"], key=repr)]
    overrides += [f"topic {t}" for t in sorted(scan["topics"] & md["topics"])]
    hits = set(scan["used"] & md["names"])
    if scan["cell_filters"]:                     # the game matches dialogue cell filters by prefix
        hits |= {c for c in md["cells"] if c.startswith(scan["cell_filters"])}
    blob = scan["text"]
    if blob:
        hits |= set(re.findall(r"[a-z0-9_'\-]+", blob)) & md["names"]
        for n in md["names"]:
            if n not in hits and len(n) >= 4 and any(c in n for c in " -_'") and n in blob:
                hits.add(n)
    return {"ref": ref, "overrides": overrides, "names": sorted(hits), "missing": False}


def master_usage(path, master_name, lookup):
    """What the plugin `path` uses from its listed master `master_name`: {"ref": bool, "overrides": [...],
    "names": [...], "missing": bool, "listed": bool}."""
    scan = _plugin_scan(path)
    low = [m.lower() for m in scan["masters"]]
    if master_name.lower() not in low:
        return {"ref": False, "overrides": [], "names": [], "missing": False, "listed": False}
    idx = low.index(master_name.lower()) + 1
    out = _usage_for(scan, master_name, idx, lookup)
    out["listed"] = True
    return out


def unused_masters(path, lookup):
    """For every master in the plugin's header: (master, reason it is kept or None when unused, usage).
    lookup: {lowercase name: path} of the installed plugins and masters."""
    scan = _plugin_scan(path)
    out = []
    for i, master in enumerate(scan["masters"], 1):
        usage = _usage_for(scan, master, i, lookup)
        reason = None
        if scan["malformed"]:
            reason = "a reference has malformed data"
        elif usage["missing"]:
            reason = "master not installed; usage by name not checked"
        elif usage["ref"]:
            reason = "a reference uses it"
        elif usage["overrides"]:
            reason = "overrides " + ", ".join(usage["overrides"][:4]) + (
                f" and {len(usage['overrides']) - 4} more" if len(usage["overrides"]) > 4 else "")
        elif usage["names"]:
            reason = "the plugin uses names it defines: " + ", ".join(usage["names"][:4]) + (
                f" and {len(usage['names']) - 4} more" if len(usage["names"]) > 4 else "")
        out.append((master, reason, usage))
    return out


def _remap_cell_body(body, index_map):
    """A CELL body with its FRMR/MVRF master numbers remapped by index_map {old 1-based: new 1-based}."""
    changed, parts = False, []
    for n, d in iter_subs(body):
        if n in ("FRMR", "MVRF"):
            if len(d) < 4:
                raise FormatError(f"a {n} subrecord is too short")
            v = struct.unpack_from("<I", d)[0]
            k = v >> 24
            if k and k in index_map:
                nk = index_map[k]
                if nk is None:
                    raise FormatError(f"a reference uses master #{k}, which is being removed")
                if nk != k:
                    d = struct.pack("<I", (nk << 24) | (v & 0xFFFFFF)) + d[4:]
                    changed = True
        parts.append(pack_sub(n, d))
    return (b"".join(parts), True) if changed else (body, False)


def remap_master_refs(data, index_map):
    """Plugin bytes with every CELL FRMR/MVRF master number mapped by index_map {old 1-based: new 1-based}."""
    out = []
    for off, tag, _flags, body in iter_records(data):
        raw = data[off:off + 16 + len(body)]
        if tag == "CELL":
            nb, changed = _remap_cell_body(body, index_map)
            if changed:
                raw = raw[:4] + struct.pack("<I", len(nb)) + raw[8:16] + nb
        out.append(raw)
    return b"".join(out)


def remove_unused_masters(path, lookup, apply=False):
    """Take unused masters out of an .esp header and renumber the CELL references to the masters left.
    apply False only reports. Returns [(master, outcome, reason)] in header order; outcome is "removed",
    "would remove" or "kept". A master file is never edited: []."""
    if not str(path).lower().endswith(FIXABLE_EXT):
        return []
    data = read_plugin_bytes(path)
    recs = list(iter_records(data))
    if not recs or recs[0][1] != "TES3":
        raise FormatError("no TES3 header")
    rows = unused_masters(path, lookup)
    wanted = {m.lower() for m, reason, _u in rows if reason is None}
    if not wanted:
        return [(m, "kept", reason) for m, reason, _u in rows]
    masters = [m for m, _r, _u in rows]
    removed = {i for i, m in enumerate(masters, 1) if m.lower() in wanted}
    index_map, ni = {}, 0
    for i in range(1, len(masters) + 1):
        if i in removed:
            index_map[i] = None
        else:
            ni += 1
            index_map[i] = ni
    head_off, _t, _f, head_body = recs[0]
    keep, skip_data, mi = [], False, 0
    for n, d in iter_subs(head_body):
        if n == "MAST":
            mi += 1
            skip_data = mi in removed
            if not skip_data:
                keep.append(pack_sub(n, d))
        elif n == "DATA" and skip_data:
            skip_data = False
        else:
            skip_data = False
            keep.append(pack_sub(n, d))
    hb = b"".join(keep)
    head = data[head_off:head_off + 4] + struct.pack("<I", len(hb)) + data[head_off + 8:head_off + 16] + hb
    out = [head]
    for off, tag, _flags, body in recs[1:]:
        if tag == "CELL" and removed:
            nb, changed = _remap_cell_body(body, index_map)
            if changed:
                out.append(data[off:off + 4] + struct.pack("<I", len(nb)) + data[off + 8:off + 16] + nb)
                continue
        out.append(data[off:off + 16 + len(body)])
    if apply:
        write_inplace(path, out, read_as=content_id(data))
    verb = "removed" if apply else "would remove"
    return [(m, verb if m.lower() in wanted else "kept", None if m.lower() in wanted else r)
            for m, r, _u in rows]

