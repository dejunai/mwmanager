"""mwdialog_assetjournal.py - keep asset originals before repairs, and put them back on --undo.

Used by vortex_tidy.py and re-exported there, so every name stays callable from it.
Before a mod's asset repairs (and the tidy section of its bug report) are made, every file they can change
is copied to <backups folder>\\tidy\\<run>\\assets\\<mod folder>\\<path in the mod> and journaled with its hash.
After them the mod folder is compared with how it was: each changed file gets its new hash, each new file
(repaired copies under new names, the mod's own Off\\ copies, a new bug report) is listed as made by the run.
--undo puts each original back at its own path (in place, so a Vortex hard link stays one; file times as
they were) and removes the files the run made. It never "reverses" a repair: the kept original is the file
as it was.

The host module (vortex_tidy) shares its settings: JOURNAL, HERE and _lp_module. Call bind(vortex_tidy)
once at import so the moved code reads the host's values, not a copy.
"""
import hashlib
import json
import os
import shutil
import sys
import time

import mwdialog_staged as MS
import mwdialog_text as MT
from mwdialog_dummies import DUMMY_MARK
print = MT.printer()                             # noqa: A001

_HOST = None


def bind(host):
    """Share the host module's settings: JOURNAL, HERE and _lp_module."""
    global _HOST
    _HOST = host


def _host():
    if _HOST is not None:
        return _HOST
    import vortex_tidy
    return vortex_tidy


ASSET_BACKUP_DIR = "assets"
ASSET_OPS = ("asset", "asset_after", "asset_created", "asset_mkdir", "asset_unbacked", "asset_lp_record")


def _is_asset_op(op):
    return any(k in op for k in ASSET_OPS)


def _xp(p):
    """p with Windows' \\\\?\\ prefix when it is long (so it can still be opened); unchanged elsewhere."""
    if os.name != "nt" or len(p) < 240 or p.startswith("\\\\?\\"):
        return p
    return "\\\\?\\" + os.path.abspath(p)


def _unxp(p):
    return p[4:] if p.startswith("\\\\?\\") else p


def _nk(p):
    return os.path.normcase(os.path.abspath(_unxp(p)))


def _sha256(path):
    h = hashlib.sha256()
    with open(_xp(path), "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _tree_state(root):
    """({key: (path, size, mtime_ns)} of every file under root, {key: path} of its folders)."""
    files, dirs = {}, {}
    for base, ds, fns in os.walk(_xp(root)):
        base = _unxp(base)
        for d in ds:
            p = os.path.join(base, d)
            dirs[_nk(p)] = p
        for fn in fns:
            p = os.path.join(base, fn)
            try:
                st = os.stat(_xp(p))
            except OSError:
                continue
            files[_nk(p)] = (p, st.st_size, st.st_mtime_ns)
    return files, dirs


def _lp_module():
    import mwdialog_longpaths
    return mwdialog_longpaths


def _repair_candidates(root, fixes, lp_plan, lpm=None, data_dir=None):
    """Every existing file one mod's repairs can change or replace: each repaired file and the files beside it
    with the same name (a .dds becoming .tga, a .wav becoming .mp3...), an ASCII rename's new path, the mod's
    plugins (renames and short paths are written into them), its bug reports, the repair notes beside its
    Off\\ originals, and for short paths the moved files and the models naming them."""
    root = os.path.abspath(root)
    out = set()

    def add(p):
        p = os.path.abspath(_unxp(p))
        if os.path.isfile(_xp(p)):
            out.add(p)

    def with_siblings(p):
        add(p)
        d, b = os.path.split(os.path.abspath(_unxp(p)))
        stem = os.path.splitext(b)[0].lower()
        try:
            names = os.listdir(_xp(d))
        except OSError:
            return
        for n in names:
            if os.path.splitext(n)[0].lower() == stem:
                add(os.path.join(d, n))

    for kind, full, _rel, job in fixes:
        with_siblings(full)
        if kind == "ascii" and isinstance(job, str):
            with_siblings(os.path.join(root, job))
            try:
                import mwdialog_assets as _ah
                for _fn, p in _ah._plugin_listing(root, data_dir):
                    if p.lower().endswith((".esp", ".omwaddon")):
                        add(p)
            except Exception:
                pass
    try:
        names = os.listdir(_xp(root))
    except OSError:
        names = []
    for e in names:
        if os.path.splitext(e)[1].lower() in (".esp", ".esm", ".omwaddon"):
            add(os.path.join(root, e))
        elif e.lower() == "bugreports":
            for base, _ds, fns in os.walk(_xp(os.path.join(root, e))):
                for fn in fns:
                    add(os.path.join(_unxp(base), fn))
        elif e.lower() == "off":
            for base, _ds, fns in os.walk(_xp(os.path.join(root, e))):
                for fn in fns:
                    if fn.lower().endswith((".repaired.sha256", DUMMY_MARK)):
                        add(os.path.join(_unxp(base), fn))
    if lp_plan:
        fs = (lambda r: r.replace("\\", os.sep).replace("/", os.sep))
        pairs = {}
        for lp in lp_plan:
            for rel in [lp["orig"], lp["short"]] + [x for t in (lp.get("twins") or []) for x in t]:
                add(os.path.join(root, fs(rel)))
            pairs[lp["orig"].replace("/", "\\").strip().lower().lstrip("\\")] = lp["short"]
        mroot = next((os.path.join(root, d) for d in names if d.lower() == "meshes"), None)
        for base, _ds, fns in (os.walk(_xp(mroot)) if mroot else ()):
            for fn in fns:
                if not fn.lower().endswith(".nif"):
                    continue
                nf = os.path.join(_unxp(base), fn)
                try:
                    with open(_xp(nf), "rb") as f:
                        data = f.read()
                    hit = lpm is None or bool(lpm.rewrite_nif_textures(data, pairs)[0])
                except Exception:                     # can't tell: keep it to be safe
                    hit = True
                if hit:
                    add(nf)
    return out


def _linked_names(paths, files):
    """The other names under the mod folder (files: _tree_state's) that are hard links to one of paths (Vortex's
    packages can link one file into both the payload and Extras): a repair in place changes them too, so their
    originals must be kept as well."""
    ids = set()
    for p in paths:
        try:
            st = os.stat(_xp(p))
        except OSError:
            continue
        if st.st_nlink > 1:
            ids.add((st.st_dev, st.st_ino))
    if not ids:
        return set()
    out = set()
    for p, _size, _mt in files.values():
        try:
            st = os.stat(_xp(p))
        except OSError:
            continue
        if (st.st_dev, st.st_ino) in ids:
            out.add(p)
    return out


class AssetJournal:
    """Keeps, for --undo, the original of every file one mod's asset repairs change (see above). Inactive (does
    nothing) without a run folder for the originals (args._audit, set by --apply)."""

    def __init__(self, args, staging=None):
        self.audit = getattr(args, "_audit", None) if args is not None else None
        self.head = {"run": time.strftime("%Y-%m-%d %H:%M:%S"), "what": "assets",
                     "staging": staging or getattr(args, "staging", None)}
        self.head.update(getattr(args, "_journal_extra", None) or {})
        self.started = False

    def _write(self, recs):
        if not recs:
            return
        if not self.started:
            recs = [self.head] + recs
            self.started = True
        journal = _host().JOURNAL
        os.makedirs(os.path.dirname(os.path.abspath(journal)), exist_ok=True)
        with open(journal, "a", encoding="utf-8") as j:
            for r in recs:
                j.write(json.dumps(r) + "\n")
            j.flush()
            os.fsync(j.fileno())

    def begin(self, folder, root, candidates):
        """Copy each candidate to the run's originals folder (read back and compared) and journal it, before
        anything is changed. Raises OSError when an original can't be kept: then the mod must not be repaired."""
        if not self.audit:
            return None
        root = os.path.abspath(root)
        files, dirs = _tree_state(root)
        candidates = set(candidates) | _linked_names(candidates, files)
        bdir = os.path.join(self.audit, ASSET_BACKUP_DIR, folder)
        recs, kept = [], {}
        for p in sorted(candidates):
            rel = os.path.relpath(p, root)
            if rel == os.pardir or rel.startswith(os.pardir + os.sep):
                rel = os.path.join("_outside", os.path.splitdrive(p)[1].lstrip("\\/"))
            bak = os.path.join(bdir, rel)
            k = 2
            while os.path.exists(_xp(bak)):           # the queue repairs a mod a second time: keep both
                bak = os.path.join(bdir + f".{k}", rel)
                k += 1
            os.makedirs(_xp(os.path.dirname(bak)), exist_ok=True)
            shutil.copy2(_xp(p), _xp(bak))
            h = _sha256(p)
            if _sha256(bak) != h:
                raise OSError(f"the copy of {p} reads back different")
            recs.append({"asset": p, "backup": bak, "before": h, "mtime_ns": os.stat(_xp(p)).st_mtime_ns,
                         "mod": folder})
            kept[_nk(p)] = (p, h, bak)
        self._write(recs)
        return {"folder": folder, "root": root, "files": files, "dirs": dirs, "kept": kept}

    def end(self, tok, lp_plan=()):
        """Journal what the repairs did to the mod folder: new hashes, new files and folders."""
        if tok is None:
            return
        files, dirs = _tree_state(tok["root"])
        recs = [{"asset_mkdir": p} for k, p in sorted(dirs.items(), key=lambda kv: len(kv[0]))
                if k not in tok["dirs"]]
        for k, (p, _size, _mt) in sorted(files.items()):
            if k in tok["files"] or k in tok["kept"]:
                continue
            try:
                recs.append({"asset_created": p, "sha": _sha256(p)})
            except OSError as e:
                recs.append({"asset_created": p, "sha": None})
                print(f"  (could not read {p}: {e})", file=sys.stderr)
        for k, (p, h, bak) in sorted(tok["kept"].items()):
            if k not in files:
                recs.append({"asset_after": p, "after": None})
                continue
            try:
                h2 = _sha256(p)
            except OSError:
                h2 = "?"
            if h2 == h:
                recs.append({"asset_after": p, "unchanged": True})
            else:
                recs.append({"asset_after": p, "after": h2})
        for k, (p, size, mt) in sorted(tok["files"].items()):
            if k in tok["kept"]:
                continue
            now = files.get(k)
            if now is None or now[1:] != (size, mt):
                print(f"  WARNING: {p} was changed by a repair without its original kept; --undo can't put it back",
                      file=sys.stderr)
                recs.append({"asset_unbacked": p})
        mod = os.path.basename(os.path.normpath(tok["root"]))
        recs += [{"asset_lp_record": lp["orig"], "mod": mod} for lp in (lp_plan or ())]
        self._write(recs)
        self._drop_unchanged(tok, recs)

    @staticmethod
    def _drop_unchanged(tok, recs):
        """Originals of files the repairs left as they were are not needed: removed again (never the journal)."""
        same = {_nk(r["asset_after"]) for r in recs if r.get("unchanged")}
        for k in same:
            bak = tok["kept"][k][2]
            try:
                os.remove(_xp(bak))
                d = os.path.dirname(bak)
                while os.path.isdir(_xp(d)) and not os.listdir(_xp(d)):
                    os.rmdir(_xp(d))
                    d = os.path.dirname(d)
            except OSError:
                pass


def _asset_undo_plan(ops):
    """{key: {"path", "orig": None (no file there before the run) or (sha, backup, mtime_ns), "state": the hash the
    run left (None: no file; "?": unknown, the run stopped), "touched"}} from one --apply's asset ops, in journal
    order. A file journaled twice (the queue repairs a mod again) keeps its first original."""
    plan = {}
    for op in ops:
        if "asset" in op:
            k = _nk(op["asset"])
            e = plan.get(k)
            if e is None:
                e = plan[k] = {"path": op["asset"], "orig": (op["before"], op["backup"], op.get("mtime_ns")),
                               "touched": False}
            e["state"], e["pending"] = "?", op["before"]          # until its after line says what happened
        elif "asset_after" in op:
            e = plan.get(_nk(op["asset_after"]))
            if e is None:
                continue
            if op.get("unchanged"):
                e["state"] = e.get("pending")
            else:
                e["state"], e["touched"] = op.get("after"), True
        elif "asset_created" in op:
            k = _nk(op["asset_created"])
            e = plan.setdefault(k, {"path": op["asset_created"], "orig": None})
            e["state"], e["touched"] = op.get("sha"), True
    for e in plan.values():
        if e["state"] == "?":
            e["touched"] = True                       # the run stopped before saying: put the original back
    return plan


def _current(path):
    """The file's hash, or None when there is no file."""
    return _sha256(path) if os.path.isfile(_xp(path)) else None


def _asset_preflight(plan, force):
    """Why the asset originals can't all be put back, or []. Nothing is changed."""
    out = []
    for e in plan.values():
        if not e["touched"]:
            continue
        p = e["path"]
        try:
            cur = _current(p)
        except OSError as ex:
            out.append(f"{p}: can't be read ({ex})")
            continue
        if e["orig"] is None:                         # made by the run: removed, unless changed since
            if cur is not None and e["state"] not in (cur, "?", None) and not force:
                out.append(f"{p}: made by the repairs, but changed since (--undo --force removes it anyway)")
            continue
        before, bak, _mt = e["orig"]
        if cur == before:
            continue                                  # as it was already
        if e["state"] != "?" and cur != e["state"] and not force:
            out.append(f"{p}: changed since it was repaired (--undo --force puts the original back anyway)")
            continue
        try:
            ok = _sha256(bak) == before
        except OSError:
            out.append(f"{p}: its original is missing (was kept at {bak})")
            continue
        if not ok:
            out.append(f"{p}: its kept original ({bak}) has a different hash than the file had")
    return out


def _put_back(path, bak, before, mtime_ns):
    with open(_xp(bak), "rb") as f:
        data = f.read()
    if hashlib.sha256(data).hexdigest() != before:
        raise OSError(f"its kept original ({bak}) has a different hash than the file had")
    if os.path.isfile(_xp(path)) and MS.must_replace(path):    # before deploy: a new file, never through a link
        MS.replace_bytes(_xp(path), data)
    elif os.path.isfile(_xp(path)):
        with open(_xp(path), "r+b") as f:             # in place (outside a staged run)
            f.seek(0)
            f.write(data)
            f.truncate()
            f.flush()
            os.fsync(f.fileno())
    else:
        os.makedirs(_xp(os.path.dirname(path)), exist_ok=True)
        with open(_xp(path), "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
    if _sha256(path) != before:
        raise OSError("it reads back different after writing")
    if mtime_ns:                                      # a plugin's date is its place in the load order
        os.utime(_xp(path), ns=(mtime_ns, mtime_ns))


def _asset_undo(plan, ops, force):
    """Put the asset originals back (after _asset_preflight): the files the run made go first, then each original
    goes back to its own path, then the folders the run made (if empty) and its short-path records. Returns
    (originals put back, files removed, [paths that failed], repair records): the repair records in Off
    (.repaired.sha256, tidy dummies), which the run also changes, are counted on their own, not as originals."""
    restored = removed = records = 0

    def is_record(p):
        return p.lower().endswith((".repaired.sha256", DUMMY_MARK))
    failed = []
    for e in plan.values():
        if not e["touched"] or e["orig"] is not None:
            continue
        p = e["path"]
        try:
            cur = _current(p)
            if cur is None:
                continue
            if e["state"] not in (cur, "?", None) and not force:
                raise OSError("changed since the repairs made it")
            os.remove(_xp(p))
            if is_record(p):
                records += 1
            else:
                removed += 1
        except OSError as ex:
            print(f"  could not remove {p}: {ex}", file=sys.stderr)
            failed.append(p)
    for e in plan.values():
        if not e["touched"] or e["orig"] is None:
            continue
        p = e["path"]
        before, bak, mt = e["orig"]
        try:
            if _current(p) == before:
                continue
            _put_back(p, bak, before, mt)
            if is_record(p):
                records += 1
            else:
                restored += 1
        except OSError as ex:
            print(f"  could not put back {p}: {ex}", file=sys.stderr)
            failed.append(p)
    for d in sorted({op["asset_mkdir"] for op in ops if "asset_mkdir" in op}, key=len, reverse=True):
        try:
            if os.path.isdir(_xp(d)) and not os.listdir(_xp(d)):
                os.rmdir(_xp(d))
        except OSError:
            pass
    for op in ops:
        if "asset_unbacked" in op:
            print(f"  not put back (its original was not kept): {op['asset_unbacked']}", file=sys.stderr)
    lp = [op for op in ops if "asset_lp_record" in op]
    if lp:
        try:
            lpm = _host()._lp_module()
            rec = lpm.Record(_host().HERE)
            drop = {(lpm.norm(op["asset_lp_record"]), (op.get("mod") or "").lower()) for op in lp}
            keep = [x for x in rec.moves if not (x.get("by") == "tidy"
                                                  and (lpm.norm(x["orig"]), (x.get("mod") or "").lower()) in drop)]
            if len(keep) != len(rec.moves):
                rec.moves = keep
                rec.save()
        except Exception as ex:                       # the files are back; only the record is stale
            print(f"  (mwdialog_longpaths.json not updated: {ex}; mwdialog_check --longpaths-undo may list moves "
                  f"that are undone already)", file=sys.stderr)
    return restored, removed, failed, records
