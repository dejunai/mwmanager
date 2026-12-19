"""mwdialog_generated.py - files --fix puts in Data Files or changes there: stand-ins for missing assets,
reduced textures, the kept originals, and taking them out again.
"""
from collections import Counter
import hashlib
import os
import re
import shutil
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mwdialog_offlayout as OL  # noqa: E402
import mwdialog_paths as MP  # noqa: E402
from mwdialog_backup import (  # noqa: E402
    backup_root)
from mwdialog_console import (  # noqa: E402
    print)
from mwdialog_datatree import (  # noqa: E402
    GENERATED_RECORD, asset_owner_folder, hard_link_names)
from mwdialog_media import (  # noqa: E402
    dds_reduce, stand_in_bytes)
from mwdialog_state import (  # noqa: E402
    generated_rel_problem, read_generated_entries, record_bases, write_generated_record)
from mwdialog_tes3 import (  # noqa: E402
    safe_write_bytes)


def off_dest(mod, feature, plugin, rel):
    """<mod folder>\\Off\\<plugin>\\<reason>\\<rel>: where an original goes when <feature> (an Off reason, any
    spelling: see mwdialog_offlayout.REASONS and docs\\dev\\OFF-LAYOUT.md) changes or takes it out. Off is never
    deployed. <plugin> is the mod's own plugin (offlayout.owner_name; `plugin` is only a hint for a mod with
    none), sanitised like the converter's mod name."""
    fallback = re.split(r"-\d+-|\s+\d{4,}\s", os.path.basename(mod.rstrip("\\/")))[0].strip()
    return OL.off_path(mod, feature, rel, hint=plugin, fallback=fallback)


def backup_asset_original(data_dir, rel, plugin=None, feature="repaired originals", track_new=True):
    """Before an asset file is replaced: keep the original in <its Vortex mod folder>\\Off\\<plugin>\\<reason>\\<rel>
    (Off is never deployed). Not from Vortex: <backups folder>\\asset_originals\\<reason>\\<rel>.
    An original kept already (here, or in any older Off layout: see mwdialog_offlayout.find_original) is never
    replaced. But when the file now there is neither that original nor a repair these tools made of it (a mod
    update put a new file there), it is kept too, next to the first one with a date added
    (<name>.YYYYMMDD-HHMMSS<ext>); track_new=False keeps only the first one, as before.
    Returns the path that holds the file's current original."""
    current = os.path.join(data_dir, rel)
    keep = keep_new_original if track_new else (lambda b, _cur: b)
    mod, owner_plugin = asset_owner_folder(data_dir, rel)
    if mod:
        dest = off_dest(mod, feature, plugin or owner_plugin, rel)
        kept = OL.find_original(mod, rel)             # any reason, any layout: one original is kept, once
        if kept:
            return keep(kept, current)
    else:
        dest = os.path.join(backup_root(os.path.dirname(os.path.abspath(data_dir))), "asset_originals", OL.reason_for(feature), rel)
    if not os.path.exists(dest):
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.copy2(current, dest)
        _ASSET_BACKUP_OF[os.path.normcase(os.path.abspath(current))] = dest
        return dest
    return keep(dest, current)


_ASSET_BACKUP_OF = {}          # normcase(abspath(asset)) -> the kept original its repairs are recorded with

REPAIRED_SIDECAR = ".repaired.sha256"


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _repaired_hashes(backup):
    try:
        with open(backup + REPAIRED_SIDECAR, encoding="ascii", errors="ignore") as f:
            return {ln.strip() for ln in f if ln.strip()}
    except OSError:
        return set()


def keep_new_original(backup, current):
    """`backup` keeps an original of `current`. If `current` is neither that original, nor a repair these
    tools wrote (recorded in <backup>.repaired.sha256), nor an original dated earlier, it is a new original
    (a mod update): keep a copy as <backup name>.YYYYMMDD-HHMMSS<ext> beside it. Returns the path holding
    current's original (the dated copy, or `backup`)."""
    _ASSET_BACKUP_OF[os.path.normcase(os.path.abspath(current))] = backup
    h = _sha256_file(current)                      # an OSError stops the caller: no backup, no write
    if h == _sha256_file(backup) or h in _repaired_hashes(backup):
        return backup
    root, ext = os.path.splitext(backup)
    folder, stem = os.path.split(root)
    pat = re.compile(re.escape(stem) + r"\.\d{8}-\d{6}(?:-\d+)?" + re.escape(ext) + "$", re.IGNORECASE)
    for fn in sorted(os.listdir(folder)):
        if pat.match(fn) and _sha256_file(os.path.join(folder, fn)) == h:
            return os.path.join(folder, fn)
    dated = f"{root}.{time.strftime('%Y%m%d-%H%M%S')}{ext}"
    k = 2
    while os.path.exists(dated):
        dated = f"{root}.{time.strftime('%Y%m%d-%H%M%S')}-{k}{ext}"
        k += 1
    shutil.copy2(current, dated)
    return dated


def replace_asset_in_place(path, data):
    """Write new contents into the existing file (checked temp copy first, then copied over in place): a
    Vortex hard link stays a hard link, so the mod folder's copy gets the same repair. The repair's hash is
    recorded next to the file's kept original, so a later run can tell a repair from a new original."""
    data = bytes(data)
    safe_write_bytes(path, data)
    record_repair(path, data)


from mwdialog_tes3 import atomic_open  # noqa: E402


def record_repair(path, data):
    """Note what these tools just wrote over `path`, so it isn't taken for a new original later."""
    backup = _ASSET_BACKUP_OF.get(os.path.normcase(os.path.abspath(path)))
    if backup and os.path.exists(backup):
        try:
            with open(backup + REPAIRED_SIDECAR, "a", encoding="ascii") as f:
                f.write(hashlib.sha256(data).hexdigest() + "\n")
        except OSError:
            pass


def reduce_textures(data_dir, game_dir, items, log):
    """Shrink each texture to TEXTURE_MAX_EDGE by dropping its largest mipmap levels. A Vortex-deployed
    file (a hard link) is replaced by a new file, so the staging folder keeps the full-size one; any
    other file is moved to mwdialog_fullsize_textures first. Recorded for --restore-textures."""
    done, saved = [], 0
    rec_path = MP.state_path(game_dir, REDUCED_RECORD)
    for full, _rel, _w, _h, size in items:
        rel = os.path.relpath(full, data_dir)        # under Data Files (Textures\\...), as the record keeps it
        try:
            with open(full, "rb") as f:
                data = f.read()
            new, dims = dds_reduce(data)
            if new is None:
                continue
            links = hard_link_names(full) if os.stat(full).st_nlink > 1 else []
            tmp = full + ".mwdtmp"
            try:
                with open(tmp, "wb") as f:
                    f.write(new)
                if links:
                    kind, keep = "link", links[0]
                else:                                # a copy, so the original stays in place until the swap
                    kind, keep = "backup", os.path.join(game_dir, FULLSIZE_DIR, rel)
                    os.makedirs(os.path.dirname(keep), exist_ok=True)
                    shutil.copy2(full, keep)
                os.replace(tmp, full)                # a new file: a hard link's other copy is untouched
            except OSError:
                if os.path.exists(tmp):
                    os.remove(tmp)
                raise
            done.append((rel, kind, keep))
            saved += len(data) - len(new)
            log.append(("Data Files", f"texture '{rel}' was {dims[0]}x{dims[1]}",
                        f"reduced to {dims[2]}x{dims[3]} (original kept in {'Vortex staging' if kind == 'link' else FULLSIZE_DIR})"))
        except (OSError, struct.error) as e:
            log.append(("Data Files", f"texture '{rel}'", f"NOT reduced ({e})"))
    if done:
        new_rec = not os.path.exists(rec_path)
        with open(rec_path, "a", encoding="utf-8") as f:
            if new_rec:
                f.write("; Textures mwdialog_check.py --fix reduced to 2048. One per line: path under Data Files,\n"
                        "; 'link' (the original is the Vortex staging file named) or 'backup' (moved there).\n"
                        "; --restore-textures puts the originals back.\n")
            bases = record_bases(game_dir)
            for rel, kind, keep in done:
                f.write(f"{rel}\t{kind}\t{MP.store_path(keep, bases)}\n")
    return len(done), saved


def run_restore_textures(args):
    """--restore-textures: put back the full-size textures --fix reduced (re-linking Vortex's copy)."""
    data_dir = os.path.abspath(args.data_dir)
    rec_path = MP.state_path(os.path.dirname(data_dir), REDUCED_RECORD)
    try:
        with open(rec_path, "r", encoding="utf-8") as f:
            rows = [l.rstrip("\r\n").split("\t") for l in f if l.strip() and not l.startswith(";")]
    except OSError:
        print("--restore-textures: no reduced textures recorded.")
        return 0
    back, missing, kept = 0, [], []
    for row in rows:
        if len(row) < 3:
            continue
        rel, kind, keep = row[0], row[1], row[2]
        keep = MP.resolve_stored(keep, record_bases(os.path.dirname(data_dir)))
        dest = os.path.join(data_dir, rel)
        if not os.path.exists(keep):
            missing.append(rel)
            kept.append("\t".join(row))
            continue
        if args.dry_run:
            print(f"  would restore {rel} from {keep}")
            continue
        if os.path.exists(dest):
            os.remove(dest)
        if kind == "link":
            try:
                os.link(keep, dest)                   # the same hard link Vortex made
            except OSError:
                shutil.copy2(keep, dest)
        else:
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.move(keep, dest)
        back += 1
    if not args.dry_run:
        if kept:
            with atomic_open(rec_path, encoding="utf-8") as f:
                f.write("\n".join(kept) + "\n")
        else:
            os.remove(rec_path)
        print(f"  Restored {back} full-size texture(s)."
              + (f" {len(missing)} original(s) can't be reached and stay recorded, e.g. {missing[0]}" if missing else ""))
    return 0


def find_vortex_root(data_dir, tries=40):
    """Vortex deploys by hard links: another name of a deployed file is <staging>\\<mod>\\<file>.
    Returns the staging folder (most common answer over a few linked plugins), or None."""
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.FindFirstFileNameW.restype = wintypes.HANDLE
    k32.FindFirstFileNameW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), wintypes.LPWSTR]
    k32.FindNextFileNameW.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD), wintypes.LPWSTR]
    k32.FindClose.argtypes = [wintypes.HANDLE]
    votes = Counter()
    seen = 0
    for fn in os.listdir(data_dir):
        p = os.path.join(data_dir, fn)
        if not fn.lower().endswith((".esp", ".esm")):
            continue
        try:
            if os.stat(p).st_nlink < 2:
                continue
        except OSError:
            continue
        seen += 1
        if seen > tries:
            break
        names = []
        buf = ctypes.create_unicode_buffer(1024)
        n = wintypes.DWORD(1024)
        h = k32.FindFirstFileNameW(p, 0, ctypes.byref(n), buf)
        if h in (None, wintypes.HANDLE(-1).value):
            continue
        names.append(buf.value)
        while True:
            n = wintypes.DWORD(1024)
            if not k32.FindNextFileNameW(h, ctypes.byref(n), buf):
                break
            names.append(buf.value)
        k32.FindClose(h)
        drive = os.path.splitdrive(os.path.abspath(p))[0]
        here = os.path.normcase(os.path.abspath(p))
        for nm in names:
            full = os.path.normcase(drive + nm)
            if full != here and full.endswith(os.sep + fn.lower()):
                votes[os.path.dirname(os.path.dirname(drive + nm))] += 1
    return votes.most_common(1)[0][0] if votes else None


FOLLOWUP_RE = re.compile(r"(?i)(?:(?<=[\s_\-(\[])|^)(patch|revamp(ed)?|improved|edit(ed)?|fix(ed|es)?|tweaks?|add-?on|"
                         r"remaster(ed)?|rebalance|redux|reworked|update[d]?|compat(ibility)?|replacer|integrated|"
                         r"version|v\d[\d._]*|\d+\.\d+[\d.]*)(?=$|[\s_\-)\]])")


def original_mod_guess(plugin):
    """'Concept Art Hlaalu Balconies - Balmora.esp' style follow-ups: the part before the edit words."""
    base = os.path.splitext(plugin)[0]
    m = FOLLOWUP_RE.search(base)
    if not m and " - " not in base:
        return None
    cut = base[:m.start()] if m else base.split(" - ")[0]
    cut = re.sub(r"[(\[][^)\]]*$", "", cut)            # an unclosed "(RP" left by the cut
    cut = re.sub(r"[\s_\-()\[\]]+$", "", cut).strip()
    return cut if cut and cut.lower() != base.lower() else None


REDUCED_RECORD = "mwdialog_reduced_textures.txt"

FULLSIZE_DIR = "mwdialog_fullsize_textures"


def _bsa_generated_source(source):
    """(bsa path, offset, size, rel) if source is a BSA stand-in origin, else None."""
    if isinstance(source, tuple) and len(source) >= 5 and source[0] == "bsa":
        return source[1], source[2], source[3], source[4]
    return None


def _recorded_stand_in_unchanged(full, rec):
    """True if `full` is still the stand-in write_generated recorded: same size, and the recorded sha256 when
    the record has one (older records only kept the size)."""
    _rel, size, _plugin = rec[0], rec[1], rec[2]
    sha = rec[3] if len(rec) > 3 else ""
    if not size or not str(size).isdigit():
        return False
    try:
        if not os.path.isfile(full) or os.path.getsize(full) != int(size):
            return False
        return not sha or _sha256_file(full) == sha
    except OSError:
        return False


def generated_destination(data_dir, rel):
    """Full path of generated asset `rel` under Data Files. Raises ValueError when the name is unsafe
    (absolute, drive/stream syntax, control characters, '..' or other bad components), is not in a generated
    asset folder, or its nearest existing parent resolves outside Data Files through a link."""
    why = generated_rel_problem(rel, require_asset_folder=True)
    if why:
        raise ValueError(f"{rel!r}: {why}")
    data_abs = os.path.abspath(data_dir)
    full = os.path.abspath(os.path.join(data_abs, rel.replace("/", os.sep)))
    if os.path.normcase(full).startswith(os.path.normcase(data_abs) + os.sep) is False:
        raise ValueError(f"{rel!r}: outside Data Files")
    real_root = os.path.realpath(data_abs)
    parent = os.path.dirname(full)
    while not os.path.exists(parent) and len(parent) > len(data_abs):
        up = os.path.dirname(parent)
        if up == parent:
            break
        parent = up
    real_parent = os.path.realpath(parent)
    if not (os.path.normcase(real_parent) == os.path.normcase(real_root)
            or os.path.normcase(real_parent).startswith(os.path.normcase(real_root) + os.sep)):
        raise ValueError(f"{rel!r}: resolves outside Data Files")
    if os.path.islink(full):
        raise ValueError(f"{rel!r}: destination is a link")
    return full


def _copy_generated(full, source, replacing):
    """Copy source (a path or a BSA tuple) to full. When replacing, write via a temp and os.replace
    so a hard link is not written through."""
    def write(dest):
        bsa = _bsa_generated_source(source)
        if bsa:
            path, off, size, rel = bsa
            with open(path, "rb") as f:
                f.seek(off)
                data = f.read(size)
            with open(dest, "wb") as f:
                f.write(data)
            return "copied it from %s (%s)" % (os.path.basename(path), rel)
        shutil.copy2(source, dest)
        return "copied it from %s" % source

    if not replacing:
        return write(full)
    tmp = full + ".mwdtmp"
    if os.path.islink(tmp):
        raise ValueError(f"{tmp!r}: temporary name is a link")
    try:
        note = write(tmp)
        os.replace(tmp, full)
        return note
    except OSError:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
        raise


def write_generated(data_dir, game_dir, items, log):
    """Create the silent stand-in files (never over an existing file, except a recorded stand-in
    this tool made, still the same content, when a real source is now available to copy over it).
    A name that would leave Data Files is refused and logged, never written."""
    rec_path = MP.state_path(game_dir, GENERATED_RECORD)
    entries = read_generated_entries(rec_path)
    made = []
    owner = {}
    for item in items:
        rel, why, source = (item + (None,))[:3]
        try:
            full = generated_destination(data_dir, rel)
        except ValueError as e:
            log.append(("Data Files", "'%s' (%s)" % (rel, why), f"NOT created ({e})"))
            continue
        owner[rel.lower()] = item[3] if len(item) > 3 and item[3] else ""
        replacing = False
        if os.path.exists(full):
            rec = entries.get(rel.lower())
            if source and rec and _recorded_stand_in_unchanged(full, rec):
                replacing = True
            else:
                continue
        os.makedirs(os.path.dirname(full), exist_ok=True)
        bsa = _bsa_generated_source(source)
        if source and not bsa and os.sep + ".orphaned" + os.sep in source.lower():
            os.replace(source, full)                       # a move back, not a new file: not recorded
            log.append(("Data Files", "'%s' (%s) had been moved to .Orphaned" % (rel, why), "moved it back"))
            continue
        if source and not bsa and os.path.basename(source).lower().startswith("mwdialog_dummy"):
            _copy_generated(full, source, replacing)
            log.append(("Data Files", "'%s' is needed by %s but doesn't exist" % (rel, why),
                        "put a copy of %s there (the plugin is unchanged)" % os.path.basename(source)))
        elif source:
            note = _copy_generated(full, source, replacing)
            if replacing:
                log.append(("Data Files", "'%s' (%s) was a placeholder this tool made" % (rel, why), note))
            else:
                log.append(("Data Files", "'%s' (%s) wasn't deployed" % (rel, why), note))
        else:
            if replacing:                                  # never overwrite a file with a grey placeholder
                continue
            with open(full, "wb") as f:
                f.write(stand_in_bytes(rel))
            what = ("a placeholder model (coin)" if rel.lower().endswith(".nif") else
                    "a placeholder icon" if rel.lower().replace("/", "\\").startswith("icons\\") else
                    "a placeholder texture" if rel.lower().endswith(".dds") else "a silent stand-in")
            log.append(("Data Files", "'%s' is needed by %s but doesn't exist" % (rel, why),
                        "created %s" % what))
        made.append(rel)
    if made:
        for rel in made:
            full = generated_destination(data_dir, rel)
            try:
                size = str(os.path.getsize(full))
                sha = _sha256_file(full)
            except OSError:
                size, sha = "", ""
            entries[rel.lower()] = (rel, size, owner.get(rel.lower(), ""), sha)
        write_generated_record(rec_path, entries)
    return made


GENERATED_KINDS = {"sound": "sounds", "music": "music", "textures": "textures", "icons": "icons",
                   "meshes": "models", "video": "videos", "fonts": "fonts"}


def generated_kind(rel):
    """What a generated file is, by its top folder under Data Files ("sounds", "textures"...)."""
    top = rel.replace("/", "\\").lstrip("\\").split("\\", 1)[0].lower()
    return GENERATED_KINDS.get(top, "other")


def run_remove_generated(args):
    """--remove-generated: delete the silent stand-in files --fix created. Only recorded files inside a
    generated asset folder, with a matching size and (when recorded) sha256, are deleted. Malformed or
    incomplete entries are left alone."""
    data_dir = os.path.abspath(args.data_dir)
    rec_path = MP.state_path(os.path.dirname(data_dir), GENERATED_RECORD)
    if not os.path.exists(rec_path):
        print("--remove-generated: nothing recorded.")
        return 0
    entries = read_generated_entries(rec_path)
    gone, kept, unsafe, kinds = 0, [], [], Counter()
    for rel, size, _plugin, sha in entries.values():
        if not (sha or (size and size.isdigit())):
            unsafe.append(rel)                 # no recorded size or hash: not proof this tool made it
            continue
        try:
            full = generated_destination(data_dir, rel)
        except ValueError:
            unsafe.append(rel)
            continue
        if not os.path.isfile(full):
            continue
        try:
            if size.isdigit() and os.path.getsize(full) != int(size):
                kept.append(rel)               # replaced since (a mod or a restore put the real file there)
                continue
            if sha and _sha256_file(full) != sha:
                kept.append(rel)               # contents changed since --fix made it: now the real file
                continue
        except OSError:
            kept.append(rel)
            continue
        if args.dry_run:
            print(f"  would delete {rel}")
        else:
            try:
                os.remove(full)
            except OSError:
                kept.append(rel)
                continue
            gone += 1
            kinds[generated_kind(rel)] += 1
    if kept:
        print(f"  Left {len(kept)} file(s) alone: they changed since --fix made them (now the real files), "
              f"e.g. {kept[0]}")
    if unsafe:
        print(f"  Left {len(unsafe)} recorded entry(ies) alone: unsafe or incomplete (e.g. {unsafe[0]})")
    if not args.dry_run:
        try:
            os.remove(rec_path)
        except OSError:
            pass
        print(f"  {gone} previously generated file(s) removed"
              + (": " + ", ".join(f"{n} {k}" for k, n in sorted(kinds.items(), key=lambda kv: (-kv[1], kv[0]))) if kinds else "") + ".")
    return 0
