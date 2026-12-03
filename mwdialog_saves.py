"""--update-saves: bring saved games up to date after a run changed the load order.

A save lists the plugins it was made with (TES3 MAST/DATA) and keys each changed reference by
(plugin position in that list, 1-based; 0 = made in the game, reference number). The engine matches the
list to the loaded plugins by name, so a moved plugin is fine; a plugin that is gone drops its references'
changes. Scripts' saved locals are per type, in declaration order: mwdialog_scriptfix adds its locals after
the author's, so a save short of locals for a script it rewrote can be padded with zeros.

Repaired here (phase 2): a renamed patch's name in the header, plugin sizes, the save's changes to references
Cell Fixes now deletes, and scriptfix's new locals. Every save is backed up first; --update-saves-undo puts
the last run back. See docs/dev/UPDATE_SAVES_PLAN.md.
"""
import hashlib
import json
import os
import zipfile
import struct
import time
from collections import Counter

import mwdialog_tes3 as T
import mwdialog_state as S
import mwdialog_backup as MB

DEFAULT_COUNT = 15
RENAMED = {"mwdialog_check - mwsoundfix.esp": "mwdialog_check - MWScriptFix.esp"}   # old name -> new name
SCRIPTFIX_DATA = os.path.join("MWSE", "config", "mwscriptfix_data.json")           # under Data Files
SAVES_BACKUP = "saves"                      # under the backup root: update-saves-<stamp>.zip of the originals + .json
SHOW = 8                                    # names listed per line before "and N more"
LOCALS = (("SLSD", 2), ("SLLD", 4), ("SLFD", 4))   # shorts, longs, floats: subrecord and bytes per value


def frmr(b):
    """(plugin position, reference number) from a save's FRMR: 4 bytes, or 8 past 255 plugins."""
    if len(b) >= 8:
        return struct.unpack_from("<II", b)
    x = struct.unpack_from("<I", b)[0]
    return x >> 24, x & 0xFFFFFF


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
    """{"masters": [(name, size)], "refs": {(pos, refnum): deleted}, "locals": {script: (shorts, longs, floats)}}."""
    with open(path, "rb") as f:
        data = f.read()
    masters, refs, scripts = [], {}, {}
    for off, tag, _flags, body in T.iter_records(data):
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
                c = counts_of(block)
                if script and c:
                    scripts[script] = c
        elif tag == "SCPT":                              # running global scripts
            subs = list(T.iter_subs(body, off))
            hd, c = dict(subs).get("SCHD"), counts_of(subs)
            if hd and c:
                scripts[T.cstr(hd[:32]).lower()] = c
    return {"masters": [tuple(m) for m in masters], "refs": refs, "locals": scripts}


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
    """Yield (tag, body) for top-level records whose tag is in `wanted`, without copying the others."""
    with open(path, "rb") as f:
        data = f.read()
    pos, n, head = 0, len(data), struct.Struct("<4sI").unpack_from
    while pos + 16 <= n:
        tag, size = head(data, pos)
        if tag in wanted:
            yield tag, data[pos + 16:pos + 16 + size]
        pos += 16 + size


def current_state(order, data_dir, game_dir, script_ids):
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
        gone.setdefault(name.lower(), f"turned off (does the same job as {kept})")
    for loser, winner in S.read_incompatible_losers(game_dir):
        gone.setdefault(loser.lower(), f"turned off (incompatible with {winner})")

    deleted = set()                                          # (plugin lower, refnum) Cell Fixes deletes
    fixes = loaded.get(S.CELL_WINNER_PATCH.lower())
    if fixes:
        masters = []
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

    headers = {}                                             # script -> its SCHD, last plugin wins
    if script_ids:
        for _n, p in order:
            try:
                for _tag, body in walk(p, {b"SCPT"}):
                    hd = T.first_sub(body, b"SCHD")
                    sid = T.cstr(hd[:32]).lower() if hd and len(hd) >= 44 else None
                    if sid in script_ids:
                        headers[sid] = hd
            except (OSError, T.FormatError):
                continue
    try:
        with open(os.path.join(data_dir, SCRIPTFIX_DATA), encoding="utf-8") as f:
            fixed = {k.lower() for k in json.load(f).get("scripts", {})}
    except (OSError, ValueError, AttributeError):
        fixed = set()
    return {"loaded": loaded, "sizes": sizes, "gone": gone, "deleted": deleted, "headers": headers,
            "counts": {k: struct.unpack_from("<3I", h, 32) for k, h in headers.items()}, "scriptfix": fixed}


def paddable(sid, saved, cur):
    """True when scriptfix rewrote the script and it only gained locals (it adds them after the author's)."""
    now = cur["counts"].get(sid)
    return (now is not None and now != saved and sid in cur["scriptfix"]
            and all(a >= b for a, b in zip(now, saved)))


def renames(masters, cur):
    """{position: new name} for header entries of renamed patches whose new name is loaded and not listed yet."""
    listed = {n.lower() for n, _s in masters}
    out = {}
    for i, (name, _s) in enumerate(masters, 1):
        new = RENAMED.get(name.lower())
        if new and new.lower() in cur["loaded"] and new.lower() not in listed:
            out[i] = cur["loaded"][new.lower()][0]
    return out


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
    pad, more, other, gone_scripts = [], [], [], []
    for sid, saved in save["locals"].items():
        now = cur["counts"].get(sid)
        if now is None:
            gone_scripts.append(sid)
        elif now != saved:
            if paddable(sid, saved, cur):
                pad.append(sid)
            elif all(a >= b for a, b in zip(now, saved)):
                more.append(sid)
            else:
                other.append(sid)
    return {"missing": missing, "resized": resized, "deleted": deleted, "renamed": renamed,
            "pad": sorted(pad), "more": sorted(more), "other": sorted(other), "gone_scripts": sorted(gone_scripts),
            "plugins": len(masters), "refs": len(refs)}


def fixable(a):
    return bool(a["renamed"] or a["resized"] or a["deleted"] or a["pad"])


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
        if len(vals[n]) != w * c:
            return None
    out[at - 1] = ("SLCS", struct.pack("<3I", *now))
    out[at:at] = [(n, vals[n] + b"\0" * (w * (c1 - c0))) for (n, w), c0, c1 in zip(LOCALS, saved, now) if c1]
    return out


def pack(subs):
    return b"".join(n.encode("ascii") + struct.pack("<I", len(b)) + b for n, b in subs)


def repair(data, cur):
    """(new bytes, what changed) for one save's bytes."""
    did = Counter()
    dropped = []
    out, masters = [], []
    for off, tag, flags, body in T.iter_records(data):
        unused = struct.unpack_from("<I", data, off + 8)[0]
        new = None
        if tag == "TES3":
            subs = list(T.iter_subs(body, off))
            masters = [(T.cstr(b), None) for n, b in subs if n == "MAST"]
            renamed, i, cur_name = renames(masters, cur), 0, None
            new_subs = []
            for n, b in subs:
                if n == "MAST":
                    i += 1
                    cur_name = renamed.get(i)
                    if cur_name:
                        b = cur_name.encode("cp1252") + b"\0"
                        did["renamed"] += 1
                    cur_name = T.cstr(b).lower()
                    masters[i - 1] = (T.cstr(b), None)
                elif n == "DATA" and cur_name and len(b) >= 8:
                    size = cur["sizes"].get(cur_name)
                    if size is not None and size != struct.unpack_from("<Q", b)[0]:
                        b = struct.pack("<Q", size) + b[8:]
                        did["sizes"] += 1
                new_subs.append((n, b))
            new = pack(new_subs)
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
            if sid and saved and paddable(sid, saved, cur):
                padded = pad_locals(subs, saved, cur["counts"][sid])
                if padded:
                    new = pack([("SCHD", cur["headers"][sid]) if n == "SCHD" else (n, b) for n, b in padded])
                    did["padded"] += 1
        if new is None:
            out.append(data[off:off + 16 + len(body)])
        else:
            out.append(tag.encode("ascii") + struct.pack("<III", len(new), unused, flags) + new)
    did["dropped"] = len(dropped)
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
    os.replace(tmp, path)
    os.utime(path, (st.st_atime, st.st_mtime))
    manifest[name] = {"repaired": sha(data), "mtime": st.st_mtime}
    with open(backup + ".json", "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=1)


def names(items):
    items = list(items)
    more = f" and {len(items) - SHOW} more" if len(items) > SHOW else ""
    return ", ".join(items[:SHOW]) + more


def report(path, a, log=print):
    stamp = time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(path)))
    log(f"\n{os.path.basename(path)} ({stamp}; {a['plugins']} plugins, {a['refs']} changed references)")
    if not (a["missing"] or a["resized"] or a["deleted"] or a["renamed"] or a["pad"] or a["more"] or a["other"]
            or a["gone_scripts"]):
        log("  Nothing to repair.")
        return
    if a["renamed"]:
        log(f"  {len(a['renamed'])} renamed patch(es) to rename in the save: {names(a['renamed'].values())}")
    if a["missing"]:
        lost = sum(n for _p, _w, n in a["missing"])
        log(f"  {len(a['missing'])} plugin(s) not loaded now; the game drops {lost} changed reference(s) of theirs "
            f"(not repaired yet):")
        by_why = {}
        for name, why, n in a["missing"]:
            by_why.setdefault(why, []).append(f"{name} ({n})" if n else name)
        for why, ps in sorted(by_why.items(), key=lambda kv: -len(kv[1])):
            log(f"    {why}: {names(ps)}")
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
    if a["gone_scripts"]:
        log(f"  {len(a['gone_scripts'])} running script(s) no longer exist: {names(a['gone_scripts'])}")


def game_running():
    from vortex_tidy import morrowind_process_running
    return morrowind_process_running()


def update_saves(order, data_dir, game_dir, count, dry_run=False, log=print):
    """--update-saves. 0 done, 1 when no save could be read or repaired, 2 refused."""
    if not dry_run and game_running():
        log("--update-saves: Morrowind.exe is running; close it first (a save it writes would be overwritten). "
            "Nothing was written.")
        return 2
    folder = os.path.join(game_dir, "Saves")
    paths = [os.path.join(folder, n) for n in (os.listdir(folder) if os.path.isdir(folder) else [])
             if n.lower().endswith(".ess") and os.path.isfile(os.path.join(folder, n))]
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
    script_ids = set().union(*(s["locals"] for s in saves.values())) if saves else set()
    cur = current_state(order, data_dir, game_dir, script_ids)
    backup = os.path.join(MB.backup_root(game_dir), SAVES_BACKUP, "update-saves-" + time.strftime("%Y%m%d-%H%M%S"))
    manifest, repaired = {}, 0
    for p, s in saves.items():
        a = assess(s, cur)
        report(p, a, log)
        if dry_run or not fixable(a):
            continue
        try:
            with open(p, "rb") as f:
                new, did, dropped = repair(f.read(), cur)
            write_save(p, new, backup, manifest)
        except (OSError, T.FormatError) as e:
            log(f"  Not repaired: {e}")
            failed += 1
            continue
        repaired += 1
        parts = [f"{did[k]} {w}" for k, w in (("renamed", "patch name(s)"), ("sizes", "plugin size(s)"),
                                               ("dropped", "deleted reference(s) dropped"),
                                               ("padded", "script(s) padded")) if did[k]]
        log("  Repaired: " + ", ".join(parts) + (f". Dropped: {names(dropped)}" if dropped else ""))
    if repaired:
        log(f"\n{repaired} save(s) repaired; the originals are in {backup}.zip (--update-saves-undo puts them back).")
    elif not dry_run:
        log("\nNo save needed a repair this phase can make.")
    log("Not repaired yet: plugins that are gone or merged, scripts whose locals changed other than by --scriptfix, "
        "renamed object IDs and topics.")
    return 1 if failed and not (saves and (repaired or dry_run)) else 0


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
    put, kept = 0, []
    with zipfile.ZipFile(run + ".zip") as z:
        for name, what in manifest.items():
            path = os.path.join(game_dir, "Saves", name)
            try:
                with open(path, "rb") as f:
                    same = sha(f.read()) == what["repaired"]
            except OSError:
                same = False
            if not same:
                kept.append(name)
                continue
            tmp = path + ".mwdtmp"
            with open(tmp, "wb") as f:
                f.write(z.read(name))
            os.replace(tmp, path)
            os.utime(path, (what["mtime"], what["mtime"]))
            put += 1
    os.replace(run + ".json", run + ".undone.json")
    log(f"--update-saves-undo: {put} save(s) put back from {run}.zip.")
    if kept:
        log(f"  Left as they are (saved over since; their originals stay in that zip): {names(kept)}")
    return 0
