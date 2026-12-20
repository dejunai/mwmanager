"""--update-saves: bring saved games up to date after a run changed the load order.

A save lists the plugins it was made with (TES3 MAST/DATA) and keys each changed reference by
(plugin position in that list, 1-based; 0 = made in the game, reference number). The engine matches the
list to the loaded plugins by name, so a moved plugin is fine; a plugin that is gone drops its references'
changes. Scripts' saved locals are per type, in declaration order: mwdialog_scriptfix adds its locals after
the author's, so a save short of locals for a script it rewrote can be padded with zeros.

Updated here: a renamed patch's name in the header, plugin sizes, plugins no longer loaded (taken out of the
header with their references, the later keys renumbered), the save's changes to references Cell Fixes now deletes,
scriptfix's new locals, and the reference a running global script is attached to (RNAM). Every save is backed up first; --update-saves-undo puts
the last run back. See docs/dev/No-Pack/UPDATE_SAVES_PLAN.md.
"""
import hashlib
import json
import os
import zipfile
import struct
import time
from collections import Counter

import mwdialog_ourplugins as OUR
import mwdialog_tes3 as T
import mwdialog_state as S
import mwdialog_backup as MB
import mwdialog_bsa as MBSA

DEFAULT_COUNT = 15
RENAMED = {OUR.OLD_SCRIPTFIX_NAME.lower(): OUR.SCRIPTFIX_NAME}   # old name -> new name
SCRIPTFIX_DATA = os.path.join("MWSE", "config", "mwscriptfix_data.json")           # under Data Files
SAVES_BACKUP = "saves"                      # under the backup root: update-saves-<stamp>.zip of the originals + .json
SHOW = 8                                    # names listed per line before "and N more"
ZERO = bytes(1)                             # a MAST name ends in NUL
# record types that define an object a reference can place, or an inventory can hold
OBJECT_TAGS = {t.encode() for t in ("ACTI", "ALCH", "APPA", "ARMO", "BOOK", "CLOT", "CONT", "CREA", "DOOR", "INGR",
                                     "LEVC", "LEVI", "LIGH", "LOCK", "MISC", "NPC_", "PROB", "REPA", "STAT", "WEAP")}
STATE_TAGS = ("NPCC", "CREC", "CNTC")       # a save's state of one object (inventory, AI): keyed by the object's id
LOCALS = (("SLSD", 2), ("SLLD", 4), ("SLFD", 4))   # shorts, longs, floats: subrecord and bytes per value
MAX_LOCAL_COUNT = 4096                     # per kind (short/long/float): far above any real script
MAX_LOCAL_PAD_BYTES = 64 * 1024            # most bytes one script's padding may add


def frmr(b):
    """(plugin position, reference number) from a save's FRMR: 4 bytes, or 8 past 255 plugins."""
    if len(b) not in (4, 8):
        raise T.FormatError(f"FRMR of {len(b)} bytes (4 or 8 expected)")
    if len(b) == 8:
        return struct.unpack_from("<II", b)
    x = struct.unpack_from("<I", b)[0]
    return x >> 24, x & 0xFFFFFF


def frmr_bytes(pos, ref):
    """The FRMR for (pos, ref): 4 bytes up to position 255, 8 past it (the form real saves use)."""
    return struct.pack("<I", (pos << 24) | ref) if pos <= 255 else struct.pack("<II", pos, ref)


NO_REF = 0xFFFFFFFF                          # a global script with no reference stores this (4 bytes)


def rnam_key(b):
    """(plugin position, reference number) of a running global script's RNAM, None when it names no reference.
    The form is FRMR's: 4 bytes (position << 24 | number) or 8 (position, number); ffffffff means none."""
    if len(b) == 4:
        x = struct.unpack_from("<I", b)[0]
        return None if x == NO_REF else (x >> 24, x & 0xFFFFFF)
    if len(b) == 8:
        pos, ref = struct.unpack_from("<II", b)
        return None if NO_REF in (pos, ref) else (pos, ref)
    return None


def remap_rnam(subs, new_pos, count):
    """(subs, what): `subs` with RNAM renumbered through new_pos (position -> new position, None when the plugin
    is gone, which drops the RNAM as a gone plugin's references are dropped). what is "moved", "dropped" or None
    (nothing changed: no RNAM, no reference, made in the game, or a position the plugin list doesn't have)."""
    for i, (n, b) in enumerate(subs):
        key = rnam_key(b) if n == "RNAM" else None
        if key is None or not 0 < key[0] <= count:
            continue
        pos = new_pos[key[0]]
        if pos is None:
            return subs[:i] + subs[i + 1:], "dropped"
        if pos != key[0]:                          # same place: the bytes stay as they are, whatever their form
            return subs[:i] + [("RNAM", frmr_bytes(pos, key[1]))] + subs[i + 1:], "moved"
    return subs, None


def ref_blocks(subs):
    """Split a save CELL's subrecords into (cell header, [reference block]). A block is FRMR and what follows it,
    with the MVRF/CNDT pair just before it when the reference was moved."""
    head, blocks, cur = [], [], None
    for n, b in subs:
        if n == "MVRF" or (n == "FRMR" and not (cur and cur[0][0] == "MVRF" and not any(x == "FRMR" for x, _ in cur))):
            cur = []
            blocks.append(cur)
        (head if cur is None else cur).append((n, b))
    return head, blocks


def block_info(block):
    """(key, deleted, script, object id) of a reference block."""
    key, dele, script, obj = None, False, None, None
    for i, (n, b) in enumerate(block):
        if n == "FRMR":
            key = frmr(b)
            if i + 1 < len(block) and block[i + 1][0] == "NAME":
                obj = T.cstr(block[i + 1][1])
        elif n == "DELE":
            dele = True
        elif n == "SCRI":
            script = T.cstr(b).lower()
    return key, dele, script, obj


def counts_of(subs):
    b = dict(subs).get("SLCS")
    return struct.unpack_from("<3I", b) if b and len(b) >= 12 else None


def read_save(path):
    """{"masters": [(name, size)], "refs": {(pos, refnum): deleted}, "locals": {script: (shorts, longs, floats)},
    "scripts": {every script the save names: references', running globals', objects'},
    "rnams": {running global script: (plugin position, reference number) it is attached to}}."""
    with open(path, "rb") as f:
        data = f.read()
    masters, refs, scripts, named, rnams = [], {}, {}, set(), {}
    placed, state, created, carried = Counter(), set(), {}, set()
    for off, tag, _flags, body in T.iter_records(data):
        if tag.encode() in OBJECT_TAGS:                  # an object the save holds: made in the game, or changed
            subs = dict(T.iter_subs(body, off))
            oid = T.cstr(subs.get("NAME", b"")).lower()
            if oid:
                created[oid] = T.cstr(subs.get("MODL", b""))
        elif tag in STATE_TAGS:
            state.add(T.cstr(T.first_sub(body, b"NAME") or b"").lower())
        if b"NPCO" in body:                               # inventories: count, then the item's id
            carried.update(T.cstr(b[4:36]).lower() for n, b in T.iter_subs(body, off) if n == "NPCO")
        if b"SCRI" in body:
            named.update(T.cstr(b).lower() for n, b in T.iter_subs(body, off) if n == "SCRI")
        if tag == "TES3":
            for n, b in T.iter_subs(body, off):
                if n == "MAST":
                    masters.append([T.cstr(b), None])
                elif n == "DATA" and masters and len(b) >= 8:
                    masters[-1][1] = struct.unpack_from("<Q", b)[0]
        elif tag == "CELL":
            for block in ref_blocks(list(T.iter_subs(body, off)))[1]:
                key, dele, script, _obj = block_info(block)
                if key is None:
                    continue
                refs[key] = dele
                if _obj:
                    placed[_obj.lower()] += 1
                c = counts_of(block)
                if script and c:
                    scripts[script] = c
        elif tag == "SCPT":                              # running global scripts
            subs = list(T.iter_subs(body, off))
            hd, c = dict(subs).get("SCHD"), counts_of(subs)
            if hd:
                named.add(T.cstr(hd[:32]).lower())
            if hd and c:
                scripts[T.cstr(hd[:32]).lower()] = c
            key = rnam_key(dict(subs).get("RNAM", b""))
            if hd and key:
                rnams[T.cstr(hd[:32]).lower()] = key
    named.discard("")
    return {"masters": [tuple(m) for m in masters], "refs": refs, "locals": scripts, "scripts": named,
            "rnams": rnams, "placed": placed, "state": state, "created": created, "carried": carried}


def pick_saves(paths, count):
    """The `count` most recent saves (all for None), newest first."""
    paths = sorted(paths, key=lambda p: os.path.getmtime(p), reverse=True)
    return paths if count is None else paths[:count]


def parse_count(value):
    """--update-saves value: None (all) or a positive count. ValueError otherwise."""
    if str(value).strip().lower() == "all":
        return None
    n = int(value)
    if n < 1:
        raise ValueError(value)
    return n


def walk(path, wanted):
    """Yield (tag, body) for top-level records whose tag is in `wanted`, without copying the others. FormatError
    when a record is cut short: a scan that stopped early must not pass for a complete one."""
    with open(path, "rb") as f:
        data = f.read()
    pos, n, head = 0, len(data), struct.Struct("<4sI").unpack_from
    while pos < n:
        if pos + 16 > n:
            raise T.FormatError(f"{os.path.basename(path)}: truncated record header at offset {pos}")
        tag, size = head(data, pos)
        if pos + 16 + size > n:
            raise T.FormatError(f"{os.path.basename(path)}: record at offset {pos} runs past the end of the file")
        if tag in wanted:
            yield tag, data[pos + 16:pos + 16 + size]
        pos += 16 + size


def mesh_exists(model, cur):
    """A model path (relative to Meshes) is a loose file or in a BSA the game loads."""
    rel = "meshes/" + model.replace("\\", "/").lower().lstrip("/")
    return rel in cur["bsa"] or os.path.isfile(os.path.join(cur["data_dir"], *rel.split("/")))


def current_state(order, data_dir, game_dir, script_ids, object_ids=(), archives=(), log=None):
    """What the save is compared with: plugins, sizes, Cell Fixes deletions, script headers, scriptfix's scripts."""
    loaded = {n.lower(): (n, p) for n, p in order}
    sizes = {}
    for k, (_n, p) in loaded.items():
        try:
            sizes[k] = os.path.getsize(p)
        except OSError:
            pass
    gone = {}                                                # plugin (lower) -> why it isn't loaded
    for merged, inputs in S.read_merge_record(game_dir).items():
        for i in inputs:
            gone[i.lower()] = f"merged into {merged}"
    for old, new in RENAMED.items():
        gone[old] = f"renamed to {new}"
    for name, why in S.read_disabled(game_dir).items():
        gone.setdefault(name.lower(), f"turned off ({why})" if why else "turned off")
    for name, (kept, _why) in S.read_redundant(game_dir)[0].items():
        gone.setdefault(name.lower(), f"turned off (does the same job as {kept})" if kept
                        else "turned off (nothing used its records)")
    for loser, winner in S.read_incompatible_losers(game_dir):
        gone.setdefault(loser.lower(), f"turned off (incompatible with {winner})")

    deleted = set()                                          # (plugin lower, refnum) Cell Fixes deletes
    fixes = loaded.get(S.CELL_WINNER_PATCH.lower())
    if fixes:
        masters = []
        try:                                                 # a partial set only drops fewer references
            for tag, body in walk(fixes[1], {b"TES3", b"CELL"}):
                if tag == b"TES3":
                    masters = [T.cstr(b).lower() for n, b in T.iter_subs(body) if n == "MAST"]
                    continue
                key = None
                for n, b in T.iter_subs(body):
                    if n == "FRMR":
                        x = struct.unpack_from("<I", b)[0]
                        m = x >> 24
                        key = (masters[m - 1], x & 0xFFFFFF) if 0 < m <= len(masters) else None
                    elif n == "DELE" and key:
                        deleted.add(key)
        except (OSError, T.FormatError, struct.error) as e:
            if log:
                log(f"  couldn't read all of {fixes[0]} ({e}): only the deletions read so far are applied")

    headers, defined, objects = {}, set(), set()            # script -> its SCHD, last plugin wins
    object_ids = set(object_ids)
    wanted = ({b"SCPT"} if script_ids else set()) | (OBJECT_TAGS if object_ids else set())
    last, unreadable = time.monotonic(), []
    for i, (_n, p) in enumerate(order if wanted else ()):
        if log and time.monotonic() - last >= 20:
            last = time.monotonic()
            log(f"  checking plugins for the saves' scripts and objects: {i} of {len(order)}...")
        try:
            for tag, body in walk(p, wanted):
                if tag != b"SCPT":
                    oid = T.cstr(T.first_sub(body, b"NAME") or b"").lower()
                    if oid in object_ids:
                        objects.add(oid)
                    continue
                hd = T.first_sub(body, b"SCHD")
                if hd and T.cstr(hd[:32]).lower() in script_ids:
                    defined.add(T.cstr(hd[:32]).lower())
                sid = T.cstr(hd[:32]).lower() if hd and len(hd) >= 44 else None
                if sid in script_ids:
                    headers[sid] = hd
        except (OSError, T.FormatError):
            unreadable.append(_n)
    if unreadable:                       # its scripts and objects would look gone: take nothing out
        defined = objects = None
        if log:
            log(f"  couldn't read {names(unreadable)}: scripts and objects that look gone are left in the saves")
    try:
        with open(os.path.join(data_dir, SCRIPTFIX_DATA), encoding="utf-8") as f:
            fixed = {k.lower() for k in json.load(f).get("scripts", {})}
    except (OSError, ValueError, AttributeError):
        fixed = set()
    bsa = set()
    for path in archives:
        try:
            bsa |= MBSA.bsa_file_names(path)
        except (OSError, T.FormatError) as e:            # a mesh it may hold can't be called gone
            bsa = None
            if log:
                log(f"  couldn't read {os.path.basename(path)} ({e}): objects that look meshless are left in the saves")
            break
    return {"loaded": loaded, "sizes": sizes, "gone": gone, "deleted": deleted, "headers": headers, "defined": defined,
            "objects": objects, "bsa": bsa, "data_dir": data_dir,
            "counts": {k: struct.unpack_from("<3I", h, 32) for k, h in headers.items()}, "scriptfix": fixed}


def paddable(sid, saved, cur):
    """True when scriptfix rewrote the script and it only gained locals (it adds them after the author's). A count
    above MAX_LOCAL_COUNT or padding above MAX_LOCAL_PAD_BYTES is refused: a tiny malformed header must not ask
    for gigabytes of zero bytes."""
    now = cur["counts"].get(sid)
    if now is None or now == saved or sid not in cur["scriptfix"]:
        return False
    if not all(b <= a <= MAX_LOCAL_COUNT for a, b in zip(now, saved)):
        return False
    added = sum(w * (a - b) for (_n, w), a, b in zip(LOCALS, now, saved))
    return added <= MAX_LOCAL_PAD_BYTES


def renames(masters, cur):
    """{position: new name} for header entries of renamed patches whose new name is loaded and not listed yet."""
    listed = {n.lower() for n, _s in masters}
    out = {}
    for i, (name, _s) in enumerate(masters, 1):
        new = RENAMED.get(name.lower())
        if new and new.lower() in cur["loaded"] and new.lower() not in listed:
            out[i] = cur["loaded"][new.lower()][0]
    return out


def own_refs(cur, plugin):
    """The reference numbers a loaded plugin defines itself (FRMR with a zero plugin index), read once; None when
    it can't be read. A save keys a reference by the plugin that defines it."""
    cache = cur.setdefault("own_refs", {})
    if plugin not in cache:
        found = set()
        try:
            for _tag, body in walk(cur["loaded"][plugin][1], {b"CELL"}):
                for n, b in T.iter_subs(body):
                    if n == "FRMR" and len(b) == 4:
                        x = struct.unpack_from("<I", b)[0]
                        if x >> 24 == 0:
                            found.add(x)
        except (OSError, T.FormatError):
            found = None
        cache[plugin] = found
    return cache[plugin]


def rnam_problems(save, cur, masters, renamed):
    """([(script, plugin)] attached to a reference of a plugin that isn't loaded, [(script, why)] attached to a
    reference that isn't there: a position the plugin list doesn't have, or a reference its plugin doesn't define)."""
    gone, stale = [], []
    for sid, (pos, ref) in sorted(save.get("rnams", {}).items()):
        if pos == 0:                                             # made in the game
            continue
        if pos > len(masters):
            stale.append((sid, f"position {pos} is past the {len(masters)} plugins listed"))
            continue
        name = renamed.get(pos) or masters[pos - 1][0]
        k = name.lower()
        if k not in cur["loaded"]:
            gone.append((sid, name))
            continue
        refs = own_refs(cur, k)
        if refs is not None and ref not in refs:
            stale.append((sid, f"{cur['loaded'][k][0]} has no reference {ref}"))
    return gone, stale


def assess(save, cur):
    """What one save needs, compared with the current state."""
    masters, refs = save["masters"], save["refs"]
    per_pos = Counter(pos for pos, _r in refs)
    renamed = renames(masters, cur)
    missing, resized = [], []
    for i, (name, size) in enumerate(masters, 1):
        k = (renamed.get(i) or name).lower()
        if k not in cur["loaded"]:
            missing.append((name, cur["gone"].get(k, "not in the load order"), per_pos.get(i, 0)))
        elif size is not None and cur["sizes"].get(k) not in (None, size):
            resized.append(name)
    deleted = sum(1 for (pos, r), dele in refs.items()
                  if not dele and 0 < pos <= len(masters) and (masters[pos - 1][0].lower(), r) in cur["deleted"])
    pad, more, other = [], [], []
    gone_scripts = sorted(sid for sid in save.get("scripts", ()) if gone_script(sid, cur))
    for sid, saved in save["locals"].items():
        now = cur["counts"].get(sid)
        if now is None:
            continue
        if now != saved:
            if paddable(sid, saved, cur):
                pad.append(sid)
            elif all(a >= b for a, b in zip(now, saved)):
                more.append(sid)
            else:
                other.append(sid)
    lost_objects, no_mesh = gone_objects(save, cur)
    names = [(renamed.get(i) or n).lower() for i, (n, _s) in enumerate(masters, 1)]
    reordered = [n for n in names if n in cur["loaded"]] != list(cur["loaded"])
    rnam_gone, rnam_stale = rnam_problems(save, cur, masters, renamed)
    return {"rnam_gone": rnam_gone, "rnam_stale": rnam_stale,"missing": missing, "resized": resized, "deleted": deleted, "renamed": renamed, "reordered": reordered,
            "lost_objects": lost_objects, "no_mesh": no_mesh,
            "pad": sorted(pad), "more": sorted(more), "other": sorted(other), "gone_scripts": sorted(gone_scripts),
            "plugins": len(masters), "refs": len(refs)}


def instance_base(oid):
    """The base object of the game's own copy of an actor or container: its id plus 8 hex digits (mudcrab0000000a)."""
    tail = oid[-8:]
    return oid[:-8] if len(oid) > 8 and all(c in "0123456789abcdef" for c in tail) else None


ENGINE_OBJECTS = {"player", "playersavegame"}   # made by the engine itself: no plugin defines them


def object_exists(oid, cur):
    return oid in ENGINE_OBJECTS or oid in cur["objects"] or instance_base(oid) in cur["objects"]


def gone_objects(save, cur):
    """([(object, uses)] no plugin defines and the save doesn't make, [(object, uses)] the save made whose mesh is
    gone). Only known when current_state looked for objects. An object made in the save that an inventory holds
    stays (taking it out of every inventory isn't done)."""
    if cur.get("objects") is None or "placed" not in save:
        return [], []
    no_mesh = [] if cur["bsa"] is None else sorted((o, save["placed"][o]) for o, model in save["created"].items()
                     if not object_exists(o, cur) and model and o not in save["carried"]
                     and not mesh_exists(model, cur))
    made = set(save["created"])                     # the save's own objects (those without a mesh: no_mesh)
    present = lambda o: object_exists(o, cur) or o in made or instance_base(o) in made
    lost = Counter({o: n for o, n in save["placed"].items() if not present(o)})
    for o in save["state"]:
        if o and not present(o):
            lost[o] += 1
    return sorted(lost.items()), no_mesh


def fixable(a):
    return bool(a["renamed"] or a["resized"] or a["deleted"] or a["pad"] or a["missing"] or a["reordered"]
                or a["gone_scripts"] or a["lost_objects"] or a["no_mesh"] or a["rnam_gone"])


def pad_locals(subs, saved, now):
    """subs with SLCS set to `now` and each SLSD/SLLD/SLFD padded with zeros; None if the saved data doesn't
    match its SLCS (left alone)."""
    vals = {n: b"" for n, _w in LOCALS}
    out, at = [], None
    for n, b in subs:
        if n in vals:
            vals[n] = b
            continue
        out.append((n, b))
        if n == "SLCS":
            at = len(out)
    if at is None:
        return None
    for (n, w), c in zip(LOCALS, saved):
        if not (0 <= c <= MAX_LOCAL_COUNT) or len(vals[n]) != w * c:
            return None
    for (n, w), c0, c1 in zip(LOCALS, saved, now):
        if not (0 <= c0 <= c1 <= MAX_LOCAL_COUNT):
            return None
    if sum(w * (c1 - c0) for (_n, w), c0, c1 in zip(LOCALS, saved, now)) > MAX_LOCAL_PAD_BYTES:
        return None
    out[at - 1] = ("SLCS", struct.pack("<3I", *now))
    out[at:at] = [(n, vals[n] + b"\0" * (w * (c1 - c0))) for (n, w), c0, c1 in zip(LOCALS, saved, now) if c1]
    return out


def header_sizes(subs):
    """{plugin lower: size} from a save's TES3 subrecords."""
    out, name = {}, None
    for n, b in subs:
        if n == "MAST":
            name = T.cstr(b).lower()
        elif n == "DATA" and name and len(b) >= 8:
            out[name] = struct.unpack_from("<Q", b)[0]
    return out


SCRIPT_SUBS = ("SCRI", "SLCS", "SLSD", "SLLD", "SLFD")


def gone_script(sid, cur):
    """True when no loaded plugin defines the script (only known when current_state looked for it)."""
    return cur.get("defined") is not None and bool(sid) and sid not in cur["defined"]


def pack(subs):
    return b"".join(n.encode("ascii") + struct.pack("<I", len(b)) + b for n, b in subs)


def repair(data, cur, a=None):
    """(new bytes, what changed) for one save's bytes; a: its assess(), for the objects to take out."""
    lost = {o for o, _n in a["lost_objects"]} if a else set()
    no_mesh = {o for o, _n in a["no_mesh"]} if a else set()
    did = Counter()
    dropped, removed = [], 0
    out, masters, new_pos = [], [], [0]
    for off, tag, flags, body in T.iter_records(data):
        unused = struct.unpack_from("<I", data, off + 8)[0]
        new = None
        if tag == "TES3":
            # the plugin list is written as the load order is now, as a save made now would have it: the game
            # reloads every plugin to load a save whose list differs (even only in order), and that reload crashed
            subs = list(T.iter_subs(body, off))
            listed = [(T.cstr(b), None) for n, b in subs if n == "MAST"]
            renamed = renames(listed, cur)
            did["renamed"] = len(renamed)
            masters = [(renamed.get(i) or name, None) for i, (name, _s) in enumerate(listed, 1)]
            saved_sizes = header_sizes(subs)
            now = list(cur["loaded"])                         # lower-case names, in load order
            index = {k: i for i, k in enumerate(now, 1)}
            new_pos = [0] + [index.get(n.lower()) for n, _s in masters]
            gone = {i for i in range(1, len(masters) + 1) if new_pos[i] is None}
            did["gone"] = len(gone)
            did["order"] = int([n.lower() for n, _s in masters if n.lower() in index] != now)
            entries = []
            for k in now:
                size = cur["sizes"].get(k, saved_sizes.get(k, 0))
                if k in saved_sizes and saved_sizes[k] != size:
                    did["sizes"] += 1
                entries += [("MAST", T.enc(cur["loaded"][k][0]) + ZERO), ("DATA", struct.pack("<Q", size))]
            at = next((j for j, (n, _b) in enumerate(subs) if n == "MAST"), 1)
            rest = [(n, b) for n, b in subs if n not in ("MAST", "DATA")]
            new = pack(rest[:at] + entries + rest[at:])
        elif tag == "CELL":
            head, blocks = ref_blocks(list(T.iter_subs(body, off)))
            keep, changed = list(head), False
            for block in blocks:
                key, dele, script, obj = block_info(block)
                pos, ref = key or (0, 0)
                if (key and not dele and 0 < pos <= len(masters)
                        and (masters[pos - 1][0].lower(), ref) in cur["deleted"]):
                    dropped.append(f"{obj or '?'} ({T.cstr(dict(head).get('NAME', b'')) or 'exterior'})")
                    changed = True
                    continue
                if obj and obj.lower() in lost | no_mesh:     # its object is gone: the reference goes
                    did["lost_refs"] += 1
                    changed = True
                    continue
                if key and 0 < pos <= len(masters):
                    if new_pos[pos] is None:                  # a gone plugin's: the game drops it anyway
                        did["gone_refs"] += 1
                        changed = True
                        continue
                    fb = frmr_bytes(new_pos[pos], ref)
                    if any(n in ("FRMR", "MVRF") and b != fb for n, b in block):
                        block = [(n, fb) if n in ("FRMR", "MVRF") else (n, b) for n, b in block]
                        changed = True
                if script and gone_script(script, cur):     # no plugin defines it now: its variables go with it
                    block = [(n, b) for n, b in block if n not in SCRIPT_SUBS]
                    did["gone_scripts"] += 1
                    changed, script = True, None
                saved = counts_of(block)
                if script and saved and paddable(script, saved, cur):
                    padded = pad_locals(block, saved, cur["counts"][script])
                    if padded:
                        block, changed = padded, True
                        did["padded"] += 1
                keep.extend(block)
            if changed:
                new = pack(keep)
        elif tag == "SCPT":
            subs = list(T.iter_subs(body, off))
            hd, saved = dict(subs).get("SCHD"), counts_of(subs)
            sid = T.cstr(hd[:32]).lower() if hd else None
            if sid and gone_script(sid, cur):
                did["gone_scripts"] += 1
                removed += 1
                continue                                     # the running global goes
            if sid and saved and paddable(sid, saved, cur):
                padded = pad_locals(subs, saved, cur["counts"][sid])
                if padded:
                    subs = [("SCHD", cur["headers"][sid]) if n == "SCHD" else (n, b) for n, b in padded]
                    new = pack(subs)
                    did["padded"] += 1
            subs, what = remap_rnam(subs, new_pos, len(masters))    # the reference it runs on follows its plugin
            if what:
                new = pack(subs)
                did["rnam" if what == "moved" else "gone_rnam"] += 1
        elif tag in STATE_TAGS and T.cstr(T.first_sub(body, b"NAME") or b"").lower() in lost:
            did["lost_states"] += 1
            removed += 1
            continue
        elif tag.encode() in OBJECT_TAGS and T.cstr(T.first_sub(body, b"NAME") or b"").lower() in no_mesh:
            did["no_mesh"] += 1
            removed += 1
            continue
        elif b"SCRI" in body:                                # a changed or created object naming a gone script
            subs = list(T.iter_subs(body, off))
            kept = [(n, b) for n, b in subs if not (n == "SCRI" and gone_script(T.cstr(b).lower(), cur))]
            if len(kept) != len(subs):
                new = pack(kept)
                did["gone_scripts"] += 1
        if new is None:
            out.append(data[off:off + 16 + len(body)])
        else:
            out.append(tag.encode("ascii") + struct.pack("<III", len(new), unused, flags) + new)
    did["dropped"] = len(dropped)
    if removed and out and out[0][:4] == b"TES3" and len(out[0]) >= 324:   # HEDR's record count (the loading bar's)
        out[0] = T.set_hedr_count(out[0], max(0, struct.unpack_from("<I", out[0], 320)[0] - removed))
    return b"".join(out), did, dropped


def sha(data):
    return hashlib.sha256(data).hexdigest()


def write_save(path, data, backup, manifest):
    """Move the original into the run's zip (checked), write `data` in its place (same date, so the game's list
    keeps its order), read it back. `backup` is the zip's path without .zip; the manifest beside it says what was
    written, for --update-saves-undo."""
    st = os.stat(path)
    name = os.path.basename(path)
    with open(path, "rb") as f:
        original = f.read()
    os.makedirs(os.path.dirname(backup), exist_ok=True)
    with zipfile.ZipFile(backup + ".zip", "a", zipfile.ZIP_DEFLATED) as z:
        z.writestr(zipfile.ZipInfo(name, time.localtime(max(st.st_mtime, 315705600))[:6]), original, zipfile.ZIP_DEFLATED)   # zip dates start in 1980; the manifest keeps the real one
    with zipfile.ZipFile(backup + ".zip") as z:
        if sha(z.read(name)) != sha(original):
            raise OSError(f"the zipped original of {name} doesn't match it")
    tmp = path + ".mwdtmp"
    with open(tmp, "wb") as f:
        f.write(data)
    try:
        read_save(tmp)                                   # raises FormatError if the new save doesn't parse
    except T.FormatError:
        os.remove(tmp)
        raise
    # the manifest names the save before it is replaced: a crash in between leaves undo a save that still matches
    # its original (skipped as unchanged), never a replaced save undo can't see
    manifest[name] = {"repaired": sha(data), "original": sha(original), "mtime": st.st_mtime}
    with open(backup + ".json.tmp", "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=1)
    os.replace(backup + ".json.tmp", backup + ".json")
    os.replace(tmp, path)
    os.utime(path, (st.st_atime, st.st_mtime))


def names(items):
    items = list(items)
    more = f" and {len(items) - SHOW} more" if len(items) > SHOW else ""
    return ", ".join(items[:SHOW]) + more


def report(path, a, log=print):
    stamp = time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(path)))
    log(f"\n{os.path.basename(path)} ({stamp}; {a['plugins']} plugins, {a['refs']} changed references)")
    if not (a["missing"] or a["resized"] or a["deleted"] or a["renamed"] or a["pad"] or a["more"] or a["other"]
            or a["gone_scripts"] or a["reordered"] or a["lost_objects"] or a["no_mesh"] or a["rnam_gone"]
            or a["rnam_stale"]):
        log("  Nothing to update.")
        return
    if a["renamed"]:
        log(f"  {len(a['renamed'])} renamed patch(es) to rename in the save: {names(a['renamed'].values())}")
    if a["missing"]:
        lost = sum(n for _p, _w, n in a["missing"])
        log(f"  {len(a['missing'])} plugin(s) not loaded now (the game warns on load): taken out of the save with "
            f"their {lost} changed reference(s), which the game drops anyway:")
        by_why = {}
        for name, why, n in a["missing"]:
            by_why.setdefault(why, []).append(f"{name} ({n})" if n else name)
        for why, ps in sorted(by_why.items(), key=lambda kv: -len(kv[1])):
            log(f"    {why}: {names(ps)}")
    if a["reordered"]:
        log("  Its plugin list differs from the load order now (order or plugins added): rewritten in the current "
            "order, so the game doesn't reload every plugin to load it")
    if a["resized"]:
        log(f"  {len(a['resized'])} plugin(s) changed size since: {names(a['resized'])}")
    if a["deleted"]:
        log(f"  {a['deleted']} reference(s) the save changed are now deleted by {S.CELL_WINNER_PATCH} "
            f"(the save's copy would bring them back)")
    if a["pad"]:
        log(f"  {len(a['pad'])} script(s) rewritten by --scriptfix have more locals now (padded with zeros): "
            f"{names(a['pad'])}")
    if a["more"]:
        log(f"  {len(a['more'])} script(s) have more locals now, not from --scriptfix (left alone: where they were "
            f"added isn't known): {names(a['more'])}")
    if a["other"]:
        log(f"  {len(a['other'])} script(s) have fewer or reordered locals now (left alone): {names(a['other'])}")
    if a["lost_objects"]:
        n = sum(save_uses for _o, save_uses in a["lost_objects"])
        log(f"  {len(a['lost_objects'])} object(s) the save uses no longer exist ({n} reference(s) or saved states, "
            f"taken out): {names(o for o, _n in a['lost_objects'])}")
    if a["no_mesh"]:
        n = sum(save_uses for _o, save_uses in a["no_mesh"])
        log(f"  {len(a['no_mesh'])} object(s) made in the game have lost their mesh (taken out, with their {n} "
            f"reference(s)): {names(o for o, _n in a['no_mesh'])}")
    if a["rnam_gone"]:
        log(f"  {len(a['rnam_gone'])} running script(s) are attached to a reference of a plugin that isn't loaded "
            f"(taken off it, as that plugin's references are): {names(f'{s} ({p})' for s, p in a['rnam_gone'])}")
    if a["rnam_stale"]:
        log(f"  {len(a['rnam_stale'])} running script(s) are attached to a reference that isn't there (the game warns "
            f"'Unable to locate reference for global script'; left alone: the save doesn't say which plugin it meant, "
            f"so only the original from before an earlier run renumbered the plugins can put it right): "
            f"{names(f'{s} ({why})' for s, why in a['rnam_stale'])}")
    if a["gone_scripts"]:
        log(f"  {len(a['gone_scripts'])} script(s) the save names no longer exist (taken out, with their saved "
            f"variables): {names(a['gone_scripts'])}")


def game_running():
    from vortex_tidy import morrowind_process_running
    return morrowind_process_running()


def update_saves(order, data_dir, game_dir, count, dry_run=False, log=print, archives=()):
    """--update-saves. 0 done, 1 when any save couldn't be read or updated, 2 refused."""
    if not dry_run and game_running():
        log("--update-saves: Morrowind.exe is running; close it first (a save it writes would be overwritten). "
            "Nothing was written.")
        return 2
    folder = os.path.join(game_dir, "Saves")
    paths = [os.path.join(folder, n) for n in (os.listdir(folder) if os.path.isdir(folder) else [])
             if n.lower().endswith(".ess") and os.path.isfile(os.path.join(folder, n))]
    for n in sorted(os.listdir(folder) if os.path.isdir(folder) else []):
        if n.lower().endswith(".mwdtmp"):
            log(f"WARNING: Saves\\{n} is left from a write that didn't finish; {n[:-7]} itself was not replaced, "
                "so this copy can be deleted.")
    paths = pick_saves(paths, count)
    if not paths:
        log("--update-saves: no saved games (.ess) in Saves.")
        return 0
    log(f"--update-saves: reading {len(paths)} save(s), newest first" + (" (report only)" if dry_run else "") + "...")
    saves, failed = {}, 0
    for p in paths:
        try:
            saves[p] = read_save(p)
        except (OSError, T.FormatError) as e:
            log(f"  {os.path.basename(p)}: couldn't read it ({e})")
            failed += 1
    script_ids = set().union(*(s["scripts"] for s in saves.values())) if saves else set()
    object_ids = set()
    for s in saves.values():
        object_ids |= set(s["placed"]) | s["state"] | set(s["created"])
    object_ids |= {b for b in map(instance_base, object_ids) if b}
    cur = current_state(order, data_dir, game_dir, script_ids, object_ids, archives, log)
    backup = base = os.path.join(MB.backup_root(game_dir), SAVES_BACKUP, "update-saves-" + time.strftime("%Y%m%d-%H%M%S"))
    n = 1
    while os.path.exists(backup + ".zip") or os.path.exists(backup + ".json"):   # a second run in the same second
        n += 1
        backup = f"{base}-{n}"
    manifest, repaired = {}, 0
    for p, s in saves.items():
        a = assess(s, cur)
        report(p, a, log)
        if dry_run or not fixable(a):
            continue
        try:
            with open(p, "rb") as f:
                new, did, dropped = repair(f.read(), cur, a)
            write_save(p, new, backup, manifest)
        except (OSError, T.FormatError) as e:
            log(f"  Not updated: {e}")
            failed += 1
            continue
        repaired += 1
        parts = [f"{did[k]} {w}" for k, w in (("renamed", "patch name(s)"), ("sizes", "plugin size(s)"),
                                               ("dropped", "deleted reference(s) dropped"),
                                               ("order", "plugin list rewritten in load order"),
                                               ("gone", "gone plugin(s) taken out"),
                                               ("gone_refs", "of their reference(s) dropped"),
                                               ("rnam", "running script(s) kept on their reference"),
                                               ("gone_rnam", "running script(s) cut from a gone plugin's reference"),
                                               ("padded", "script(s) padded"),
                                               ("gone_scripts", "use(s) of gone scripts taken out"),
                                               ("lost_refs", "reference(s) to gone objects taken out"),
                                               ("lost_states", "saved state(s) of gone objects taken out"),
                                               ("no_mesh", "object(s) without a mesh taken out")) if did[k]]
        log("  Updated: " + ", ".join(parts) + (f". Dropped: {names(dropped)}" if dropped else ""))
    if repaired:
        log(f"\n{repaired} save(s) updated; the originals are in {backup}.zip (--update-saves-undo puts them back).")
    elif not dry_run:
        log("\nNo save needed an update this phase can make.")
    log("Not updated yet: merged plugins' references (dropped, not mapped to the merge), scripts whose locals "
        "changed other than by --scriptfix, renamed object IDs and topics.")
    if failed:
        log(f"{failed} save(s) couldn't be read or updated (above).")
    return 1 if failed else 0


def undo(game_dir, log=print):
    """--update-saves-undo: put back the saves of the last --update-saves run, unless they were saved over since."""
    if game_running():
        log("--update-saves-undo: Morrowind.exe is running; close it first. Nothing was written.")
        return 2
    root = os.path.join(MB.backup_root(game_dir), SAVES_BACKUP)
    runs = sorted(n[:-4] for n in (os.listdir(root) if os.path.isdir(root) else [])
                  if n.startswith("update-saves-") and n.endswith(".zip") and os.path.isfile(os.path.join(root, n[:-4] + ".json")))
    if not runs:
        log("--update-saves-undo: no --update-saves run to undo.")
        return 1
    run = os.path.join(root, runs[-1])
    with open(run + ".json", encoding="utf-8") as f:
        manifest = json.load(f)
    put, kept, bad, untouched = 0, [], [], []
    with zipfile.ZipFile(run + ".zip") as z:
        for name, what in manifest.items():
            path = os.path.join(game_dir, "Saves", name)
            try:
                with open(path, "rb") as f:
                    now = sha(f.read())
            except OSError:
                now = None
            if now and now == what.get("original"):     # the run stopped before replacing it
                untouched.append(name)
                continue
            if now != what["repaired"]:
                kept.append(name)
                continue
            original = z.read(name)
            if what.get("original") and sha(original) != what["original"]:      # older manifests have no hash
                bad.append(name)
                continue
            tmp = path + ".mwdtmp"
            with open(tmp, "wb") as f:
                f.write(original)
            os.replace(tmp, path)
            os.utime(path, (what["mtime"], what["mtime"]))
            put += 1
    if not bad:                                 # a failed check keeps the run, so it can be tried again
        os.replace(run + ".json", run + ".undone.json")
    log(f"--update-saves-undo: {put} save(s) put back from {run}.zip.")
    if untouched:
        log(f"  Never replaced (the run stopped first), nothing to put back: {names(untouched)}")
    if kept:
        log(f"  Left as they are (saved over since; their originals stay in that zip): {names(kept)}")
    if bad:
        log(f"  Left as they are: the zipped original no longer matches the one taken: {names(bad)}")
    return 1 if bad else 0
