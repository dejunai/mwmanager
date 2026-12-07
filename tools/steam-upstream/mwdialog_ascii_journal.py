"""Persistent journal of non-ASCII asset renames and the plugin references they rewrite.

Tidy records each rename and each reference fix here (never under Data Files). A .esp or
.omwaddon is edited in place; a master is never edited, and an override is put in the ESM
fixes patch (mwdialog_check - ESM fixes.esp). That patch is rebuilt from scratch on every
--fix, so the journal is reapplied then, after checking that the renamed asset is still
in the active load and that the referencing plugin is still in the load order.
vortex_tidy --undo marks a run's entries undone so the next rebuild leaves them out.
"""
from __future__ import annotations

import json
import os
import time

import mwdialog_paths as MP
import mwdialog_patchfile as PF

JOURNAL_NAME = "mwdialog_ascii_journal.jsonl"


def journal_path(base=None):
    """The journal file, under the tools' generated/ state folder (never Data Files).
    `base` overrides the directory (tests)."""
    if base:
        return os.path.join(base, JOURNAL_NAME)
    gen = MP.GENERATED_DIR
    os.makedirs(gen, exist_ok=True)
    return os.path.join(gen, JOURNAL_NAME)


def _now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def append_entries(entries, journal=None):
    """Append journal objects (dicts) as JSONL lines."""
    if not entries:
        return
    path = journal or journal_path()
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="\n") as f:
        for e in entries:
            rec = dict(e)
            rec.setdefault("v", 1)
            rec.setdefault("when", _now())
            f.write(json.dumps(rec, ensure_ascii=True) + "\n")


def read_entries(journal=None):
    """All journal objects, in order; a broken line is skipped."""
    path = journal or journal_path()
    if not path or not os.path.isfile(path):
        return []
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
    return out


def _undone_runs(entries):
    return {e.get("run") for e in entries if e.get("kind") == "undo" and e.get("run")}


def _undone_ids(entries):
    return {e.get("id") for e in entries if e.get("kind") == "undo" and e.get("id")}


def active_entries(journal=None, kind=None):
    """Entries that have not been undone. kind, if set, filters (esm_ref, esp_ref, rename)."""
    entries = read_entries(journal)
    runs, ids = _undone_runs(entries), _undone_ids(entries)
    out = []
    for e in entries:
        k = e.get("kind")
        if k in ("undo", "stale"):
            continue
        if e.get("run") in runs or e.get("id") in ids:
            continue
        if kind and k != kind:
            continue
        out.append(e)
    return out


def undo_run(run, journal=None, log=None):
    """Mark every entry of `run` undone. Returns the number of active entries this covers."""
    if not run:
        return 0
    n = len([e for e in active_entries(journal) if e.get("run") == run])
    if n:
        append_entries([{"kind": "undo", "run": run}], journal)
        if log:
            log("ASCII rename journal: %d entr(y/ies) of run %s marked undone "
                "(the next ESM patch rebuild will leave them out)" % (n, run))
    return n


def asset_is_active(rel, data_dir):
    """True when `rel` (a Data Files-style path) still exists in the active tree."""
    if not rel or not data_dir:
        return False
    root = getattr(data_dir, "data_dir", data_dir)
    if not isinstance(root, str):
        root = str(root)
    if not os.path.isdir(root):
        return False
    rel = rel.replace("/", os.sep).replace("\\", os.sep).lstrip(os.sep)
    direct = os.path.join(root, rel)
    if os.path.exists(direct):
        return True
    df = os.path.join(root, "Data Files")
    if os.path.isdir(df) and os.path.exists(os.path.join(df, rel)):
        return True
    return False


def plugin_is_active(name, plugins):
    """True when `name` is in the load order (`plugins` is [(name, path), ...] or [name, ...])."""
    if not name:
        return False
    want = name.lower()
    for item in plugins or ():
        fn = item[0] if isinstance(item, (tuple, list)) else item
        if os.path.basename(str(fn)).lower() == want:
            return True
    return False


def plugin_path_of(name, plugins):
    """Full path of `name` in `plugins` [(name, path), ...], or None."""
    want = (name or "").lower()
    for item in plugins or ():
        if not isinstance(item, (tuple, list)) or len(item) < 2:
            continue
        if os.path.basename(str(item[0])).lower() == want or os.path.basename(str(item[1])).lower() == want:
            return item[1]
    return None


def _path_pairs(old, new):
    import mwdialog_assets as ah
    return ah.path_pairs(old, new)


def _rec_id(rid):
    if not rid:
        return ""
    if isinstance(rid, tuple) and len(rid) >= 2:
        rid = rid[1]
    if isinstance(rid, bytes):
        return rid.hex()
    return str(rid)


def _rewrite_esm_records(path, pairs):
    """(extra record bytes, [(DIAL raw, INFO raw)], [{tag, id}, ...]) for one master file."""
    import mwdialog_assets as ah
    import mwdialog_check as m
    import mwdialog_tes3 as T
    try:
        data = T.read_plugin_bytes(path)
    except OSError:
        return [], [], []
    new_data, hits, changed = ah.plugin_path_records(data, pairs)
    if not hits:
        return [], [], []
    wanted = {(tag, rec_id) for tag, rec_id, _raw in changed}
    extra, entries, recs = [], [], []
    last_dial = None
    for off, tag, _flags, body in m.iter_records(new_data):
        raw = new_data[off:off + 16 + len(body)]
        rec_id = _rec_id(T.record_id(tag, body))
        if tag == "DIAL":
            last_dial = raw
        if (tag, rec_id) not in wanted:
            continue
        recs.append({"tag": tag, "id": rec_id})
        if tag == "INFO" and last_dial is not None:
            entries.append((last_dial, raw))
        else:
            extra.append(raw)
    return extra, entries, recs


def esm_overrides(plugins, data_dir, journal=None, log=None):
    """Rebuild journaled ESM-patch overrides that are still active.

    plugins: the current load order [(name, path), ...]. Returns
    (extra records, DIAL/INFO entries, master names that must be listed, notes).
    A stale entry (asset gone, or the master not in the load order) is skipped and logged.
    """
    extra, entries, masters, notes = [], [], [], []
    seen_masters = set()
    for e in active_entries(journal, kind="esm_ref"):
        plugin = e.get("plugin") or ""
        old, new = e.get("old") or "", e.get("new") or ""
        why = None
        if not asset_is_active(new, data_dir):
            why = "the renamed asset is not in the active load"
        elif not plugin_is_active(plugin, plugins):
            why = "the referencing master is not in the load order"
        if why:
            notes.append("%s (%s -> %s): skipped (%s)" % (plugin, old, new, why))
            if log:
                log(notes[-1])
            append_entries([{
                "kind": "stale", "id": e.get("id"), "run": e.get("run"),
                "plugin": plugin, "old": old, "new": new, "why": why,
            }], journal)
            continue
        path = plugin_path_of(plugin, plugins)
        if not path or not os.path.isfile(path):
            why = "the referencing master could not be read"
            notes.append("%s (%s -> %s): skipped (%s)" % (plugin, old, new, why))
            if log:
                log(notes[-1])
            continue
        pairs = _path_pairs(old, new)
        if not pairs:
            continue
        recs, infos, _ids = _rewrite_esm_records(path, pairs)
        extra.extend(recs)
        entries.extend(infos)
        low = plugin.lower()
        if low not in seen_masters:
            seen_masters.add(low)
            masters.append(plugin)
        notes.append("%s: %d override(s) for %s -> %s" % (PF.PATCH_NAME, len(recs) + len(infos), old, new))
        if log:
            log(notes[-1])
    return extra, entries, masters, notes
