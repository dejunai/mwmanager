"""mwdialog_loadorder.py - where the load order lives: Morrowind.ini's [Game Files], mwdialog_load_order.txt,
and the mlox-style rule files (parsing only; the sort itself is in mwdialog_check).
"""
from collections import Counter, defaultdict
import glob
import json
import os
import re
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mwdialog_text as MT  # noqa: E402
import mwdialog_tes3 as _T  # noqa: E402
from mwdialog_backup import (  # noqa: E402
    BACKUP_DIR, backup_path, bak_home, game_dir_of, index_dir)
from mwdialog_tes3 import (  # noqa: E402
    MW_ERRORS, safe_write_bytes)
import mwdialog_paths as MP  # noqa: E402
import mwdialog_ourplugins as OUR  # noqa: E402
print = MT.printer()  # noqa: A001


def sort_vanilla(paths):
    """Masters first, then plugins, each by modification date."""
    def key(p):
        is_master = p.lower().endswith(".esm")
        try:
            mt = os.path.getmtime(p)
        except OSError:
            mt = 0
        return (0 if is_master else 1, mt, os.path.basename(p).lower())
    return sorted(paths, key=key)


INI_SECTION_LIMIT = 32767      # Windows' profile-section functions (used by Vortex) stop at this many chars


def game_files_overflow(names):
    """Where a [Game Files] list stops fitting in a 32,767-character ini section:
    (total characters, index of the first entry that is cut, or None if it fits)."""
    total, cut = 0, None
    for i, n in enumerate(names):
        total += len(f"GameFile{i}={n}") + 1
        if cut is None and total > INI_SECTION_LIMIT:
            cut = i
    return total, cut


def warn_overflow(names, indent="  "):
    total, cut = game_files_overflow(names)
    if cut is None:
        return
    print(f"{indent}WARNING: this plugin list is {total:,} characters, over Windows' {INI_SECTION_LIMIT:,}-character "
          f"limit for an ini section.")
    print(f"{indent}  Vortex rewrites Morrowind.ini through that limit: it cuts the list in the middle of entry "
          f"#{cut} ('{names[cut]}') and drops the {len(names) - cut - 1} after it.")
    print(f"{indent}  Fewer plugins is the only way round it: --auto-merge can fold small ones together "
          f"(about {total - INI_SECTION_LIMIT:,} characters need to go).")


LOAD_ORDER_FILE = "mwdialog_load_order.txt"   # our plugin list; Morrowind.ini gets it when a run changes it, and at --play


def ini_game_files(ini):
    try:
        return [v for k, v in read_ini_sections(ini).get("game files", []) if k.lower().startswith("gamefile")]
    except OSError:
        return []


def default_ini(args):
    return args.ini or os.path.join(os.path.dirname(os.path.abspath(args.data_dir)), "Morrowind.ini")


def read_load_order(args):
    """The active plugins, from mwdialog_load_order.txt. The first time, it is made from Morrowind.ini."""
    game_dir = os.path.dirname(os.path.abspath(args.data_dir))
    out, source = saved_load_order(args)
    if out:
        if source != MP.state_path(game_dir, LOAD_ORDER_FILE):
            print(f"{LOAD_ORDER_FILE} has no plugins (damaged?): using its backup {source}", file=sys.stderr)
            if not getattr(args, "dry_run", False):
                write_load_order(game_dir, out, "restored from its backup")
        return out
    ini = default_ini(args)
    if not os.path.isfile(ini):
        return None
    names = ini_game_files(ini)
    if getattr(args, "dry_run", False):              # a dry run changes nothing: Morrowind.ini's list, not saved
        return names
    if names and load_order_file_exists(args):       # there but empty or unreadable, and its backup too
        print(f"REFUSED: {LOAD_ORDER_FILE} is there but lists no plugins, and its backup has none either (damaged?). "
              f"It is not rebuilt from Morrowind.ini, which can be stale or cut off. Put a good copy back, or delete "
              f"{LOAD_ORDER_FILE} and its backup to start again from Morrowind.ini.", file=sys.stderr)
        raise SystemExit(2)
    write_load_order(game_dir, names, "made from Morrowind.ini")
    print(f"Created {LOAD_ORDER_FILE} from Morrowind.ini's [Game Files] ({len(names)} plugins). From now on this "
          f"file is the load order; Morrowind.ini only gets it when --play starts the game.", file=sys.stderr)
    return names


def saved_load_order(args):
    """(the plugin list in mwdialog_load_order.txt, or in its backup when that one is empty or unreadable; the file
    it came from), read only: nothing is written, whatever state the files are in. (None, None) when there is no
    such list."""
    game_dir = os.path.dirname(os.path.abspath(args.data_dir))
    path = MP.state_path(game_dir, LOAD_ORDER_FILE)
    for source in (path, bak_home(path) + ".bak"):
        if not os.path.isfile(source):
            continue
        try:
            with open(source, "r", encoding="utf-8", errors="replace") as f:
                out = [s for s in (line.strip() for line in f) if s and not s.startswith(";")]
        except OSError as e:
            print(f"{source} can't be read ({e.strerror or e}): not used", file=sys.stderr)
            continue
        if out:
            return out, source
        print(f"{source} lists no plugins (damaged?): not used", file=sys.stderr)
    return None, None


def load_order_file_exists(args):
    """Whether mwdialog_load_order.txt (or its backup) is there, usable or not."""
    path = MP.state_path(os.path.dirname(os.path.abspath(args.data_dir)), LOAD_ORDER_FILE)
    return os.path.isfile(path) or os.path.isfile(bak_home(path) + ".bak")


def game_order_for_saves(args, data_dir, log=print):
    """What --update-saves fits saves to: (the plugins as [(name, path)] in the order the game loads them, None), or
    (None, 2) when that order can't be known (nothing is written then; the reason went to `log`).
    Which plugins are on comes from this tool's own load order file (mwdialog_load_order.txt): Morrowind.ini's
    [Game Files] is only written from it when --play starts the game or a run changes the order, so outside a run it
    can be cut off (Windows' 32,767-character section limit, a mod manager) or stale. The ini is read only when
    there is no load order file at all; one that is there but empty or unreadable (and its backup too) is refused,
    as is an ini list that was cut off. Every name must be a plugin file in Data Files (not a folder), listed once.
    The dates say the order (masters first), as the game loads them."""
    ini = default_ini(args)
    saved, source = saved_load_order(args)
    refuse = None
    if saved is None and load_order_file_exists(args):
        refuse = (f"{LOAD_ORDER_FILE} is there but lists no plugins and its backup has none either (damaged or "
                  "unreadable), and Morrowind.ini may be stale")
    listed = saved if saved is not None else ([] if refuse else ini_game_files(ini))
    where = LOAD_ORDER_FILE if saved is not None else "Morrowind.ini"
    if saved is not None and os.path.normcase(source) != os.path.normcase(
            MP.state_path(os.path.dirname(os.path.abspath(args.data_dir)), LOAD_ORDER_FILE)):
        log(f"--update-saves: {LOAD_ORDER_FILE} lists no plugins; using its backup {source}.")
    lookup = {k: p for k, p in index_dir(data_dir).items() if k.endswith(PLUGIN_EXTS) and os.path.isfile(p)}
    missing = [n for n in listed if n.lower() not in lookup]
    seen, twice = set(), []
    for n in listed:
        if n.lower() in seen:
            twice.append(n)
        seen.add(n.lower())
    if refuse is None and twice:
        refuse = f"{where} lists {', '.join(twice[:10])} more than once"
    if refuse is None and missing:      # a plugin's scripts and objects looking gone harms saves
        refuse = (f"{where} lists names that aren't plugin files in Data Files: {', '.join(missing[:10])}"
                  f"{' ...' if len(missing) > 10 else ''} (a folder, a mod manager's virtual folder, or removed mods "
                  "still switched on)")
    if refuse is None and not listed:
        refuse = f"no plugin list in {ini} (missing, unreadable or empty)"
    if refuse:
        log(f"--update-saves: {refuse}, so the game's load order is unknown. Nothing was written. Fix the list, "
            "then run this again.")
        return None, 2
    if saved is not None:
        have = {n.lower() for n in listed}
        in_ini = {n.lower(): n for n in ini_game_files(ini)}
        only_ini = [n for k, n in in_ini.items() if k not in have]
        only_file = [n for n in listed if n.lower() not in in_ini]
        if only_ini or only_file:     # expected between runs: the ini gets the list at --play; the saves follow the file
            log(f"--update-saves: saves are fitted to {LOAD_ORDER_FILE} ({len(listed)} plugins); Morrowind.ini lists "
                f"{len(in_ini)}" + (f" (not in the load order: {', '.join(only_ini[:4])}{' ...' if len(only_ini) > 4 else ''})"
                                    if only_ini else "")
                + (f" (missing from it: {', '.join(only_file[:4])}{' ...' if len(only_file) > 4 else ''})"
                   if only_file else "")
                + "; --play writes the load order to it.")
    # shortcut: plugins with the same date are taken by name, as sort_vanilla does; the engine's tie order is unverified
    game = [(os.path.basename(p), p) for p in sort_vanilla([lookup[n.lower()] for n in listed])]
    if [n.lower() for n, _p in game] != [n.lower() for n in listed]:
        log("--update-saves: the load order lists the plugins in another order than their dates; the game "
            "loads by date (masters first), so saves are fitted to that order.")
    return game, None


LOAD_ORDER_WRITTEN = set()          # game folders whose load order file this run changed


def write_load_order(game_dir, order, note=""):
    """Save the plugin list (the previous one is kept as .bak). Returns the backup's name."""
    LOAD_ORDER_WRITTEN.add(os.path.abspath(game_dir))
    path = MP.state_path(game_dir, LOAD_ORDER_FILE)
    bak = bak_home(path) + ".bak"
    if os.path.isfile(path):
        bak = backup_path(path)                 # the older backup moves on (legacy), this one takes its place
        shutil.copy2(path, bak)
    lines = [f"; {LOAD_ORDER_FILE}: the active plugins, in load order (mwdialog_check.py keeps this list;",
             "; Morrowind.ini's [Game Files] is written from it when a run that changed it ends, and by --play).",
             f"; Last changed {time.strftime('%Y-%m-%d %H:%M')}" + (f" by {note}" if note else "") + ". One plugin per line.",
             ""] + list(order)
    with _T.atomic_open(path, encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return os.path.basename(bak)


def truncated_game_files(args):
    """If Morrowind.ini's [Game Files] list was cut at the 32,767-character section limit, return
    (last listed name, the plugin file it was cut from or None, number of entries); otherwise None."""
    if getattr(args, "plugins", None) or getattr(args, "openmw_cfg", None):
        return None
    if os.path.isfile(MP.state_path(os.path.dirname(os.path.abspath(args.data_dir)), LOAD_ORDER_FILE)):
        return None                              # our own list is the load order now, not Morrowind.ini
    ini = default_ini(args)
    if not os.path.isfile(ini):
        return None
    names = ini_game_files(ini)
    if not names:
        return None
    total, _cut = game_files_overflow(names)
    if total < INI_SECTION_LIMIT - 64:           # nowhere near the limit: not cut
        return None
    files = {k: p for k, p in index_dir(args.data_dir).items() if k.endswith((".esp", ".esm"))}
    last = names[-1]
    if last.lower() not in files:                # cut in the middle of a name
        longer = [p for k, p in files.items() if k.startswith(last.lower())]
        return last, (os.path.basename(longer[0]) if len(longer) == 1 else None), len(names)
    # ends on a whole name (the half entry dropped too): compare with a recent list this tool backed up;
    # a full-size list that is only a part of an earlier, longer one (whose extra plugins still exist) was cut
    if total < INI_SECTION_LIMIT - 300:
        return None
    baks = sorted(glob.glob(glob.escape(ini) + ".mwdialog-*.bak") + glob.glob(glob.escape(bak_home(ini))
                  + ".mwdialog-*.bak") + glob.glob(glob.escape(bak_home(ini, legacy=True)) + ".mwdialog-*.bak"),
                  key=os.path.getmtime, reverse=True)
    low = [n.lower() for n in names]
    for b in baks[:5]:
        try:
            old = [v for k, v in read_ini_sections(b).get("game files", []) if k.lower().startswith("gamefile")]
        except OSError:
            continue
        if len(old) > len(names) and set(low) <= {n.lower() for n in old}:
            missing = [n for n in old if n.lower() not in set(low) and n.lower() in files]
            if missing:
                return last, None, len(names)
    return None


def read_ini_sections(path):
    sections = defaultdict(list)
    cur = None
    with open(path, "r", encoding=_T.ENC, errors="replace") as f:
        for line in f:
            s = line.strip().lstrip("\ufeff").removeprefix("\u00ef\u00bb\u00bf")   # a UTF-8 BOM, as read or as cp1252
            if s.startswith("[") and s.endswith("]"):
                cur = s[1:-1].strip().lower()
            elif cur and "=" in s and not s.startswith(";"):
                k, v = s.split("=", 1)
                sections[cur].append((k.strip(), v.strip()))
    return sections


def set_game_files(ini, order, note):
    """Save `order` as the load order (mwdialog_load_order.txt next to Morrowind.ini). Returns the backup name."""
    return write_load_order(os.path.dirname(os.path.abspath(ini)), order, note)


def write_ini_game_files(ini, order):
    """Rewrite Morrowind.ini's [Game Files] with `order` (backup first). Returns the backup name."""
    raw = open(ini, "rb").read()
    text = raw.decode(_T.ENC, MW_ERRORS)
    nl = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines()
    start = end = None
    for i, line in enumerate(lines):
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            if start is not None and end is None:
                end = i
            if s[1:-1].strip().lower() == "game files":
                start, end = i, None
    if start is not None and end is None:
        end = len(lines)
    body = [f"GameFile{i}={n}" for i, n in enumerate(order)]
    if start is None:
        new_lines = lines + ["", "[Game Files]"] + body
    else:
        new_lines = lines[:start + 1] + body + ([""] if end < len(lines) else []) + lines[end:]
    base, legacy = bak_home(ini), bak_home(ini, legacy=True)
    original = legacy + ".mwdialog-original.bak"      # the ini as it was before these tools first changed it
    earlier = (base + ".mwdialog-original.bak",
               os.path.join(game_dir_of(ini), BACKUP_DIR, os.path.basename(ini) + ".mwdialog-original.bak"))
    if not any(os.path.exists(p) for p in (original,) + earlier):
        with open(original, "wb") as f:
            f.write(raw)
    backup = base + ".mwdialog-play.bak"              # the latest previous version: the one at the top
    with open(backup, "wb") as f:
        f.write(raw)
    stamped = f"{legacy}.mwdialog-{time.strftime('%Y%m%d-%H%M%S')}.bak"   # and a dated one in legacy, never replaced
    if not os.path.exists(stamped):
        with open(stamped, "wb") as f:
            f.write(raw)
    safe_write_bytes(ini, (nl.join(new_lines) + nl).encode(_T.ENC, MW_ERRORS))
    return os.path.basename(stamped)


RULE_TAG = re.compile(r"^\[(order|nearstart|nearend|exact|note|conflict|requires|patch|version)\b[^\]]*\]?",
                      re.I)


def name_matcher(entry):
    """A filename pattern from a rule (mlox wildcards) -> compiled regex, or None for a plain name."""
    if not any(c in entry for c in "*?") and "<ver>" not in entry.lower():
        return None
    out, i = "", 0
    while i < len(entry):
        if entry[i:i + 5].lower() == "<ver>":
            out += r"[_v]?\d+(?:[-_.]?\d+)*[a-z]?"
            i += 5
            continue
        c = entry[i]
        out += ".*" if c == "*" else "." if c == "?" else re.escape(c)
        i += 1
    return re.compile(out + r"\Z", re.I)


BAD_RULE_ENTRIES = []                            # (rules file, line number, entry) of entries that aren't plugins

PLUGIN_EXTS = (".esp", ".esm", ".omwaddon")


def rule_entry_ok(entry):
    """An entry must name a plugin: end in .esp/.esm/.omwaddon, or in a wildcard that can match one."""
    e = entry.strip().lower()
    return e.endswith(PLUGIN_EXTS) or e.endswith(("*", "?")) or re.search(r"\.es[pm]\??$|\.es\?$", e) is not None


def parse_rules(path, text=None):
    """[(kind, [entries], source line)] for Order/NearStart/NearEnd/Exact rules; counts of the others.
    An entry that can't be a plugin (say 'something.txt') is left out and listed in BAD_RULE_ENTRIES."""
    rules, ignored = [], Counter()
    if text is None:
        try:
            with open(path, "r", encoding="cp1252", errors="replace") as f:
                text = f.read()
        except OSError:
            return rules, ignored
    lines = text.splitlines()
    kind, entries, start = None, [], 0

    def flush():
        if kind in ("order", "nearstart", "nearend", "exact") and entries:
            rules.append((kind, list(entries), f"{os.path.basename(path)}:{start}"))

    for no, raw in enumerate(lines, 1):
        m = RULE_TAG.match(raw)
        if m:
            flush()
            kind, entries, start = m.group(1).lower(), [], no
            if kind not in ("order", "nearstart", "nearend", "exact"):
                ignored[kind] += 1
            continue
        if kind not in ("order", "nearstart", "nearend", "exact"):
            continue
        line = raw.split(";", 1)[0].strip()
        if not line or line.startswith("@"):
            continue
        if line.startswith("["):              # an mlox expression or unknown rule: ends this one
            flush()
            kind, entries = None, []
            continue
        if not rule_entry_ok(line):
            key = (path, no, line)
            if key not in BAD_RULE_ENTRIES:
                BAD_RULE_ENTRIES.append(key)
            continue
        entries.append(line)
    flush()
    return rules, ignored


def rule_entry_lines(lines, tag_line):
    """Line indexes (0-based) of the plugin entries of the rule whose tag is on 1-based line tag_line,
    found the same way parse_rules reads them; and the index of its last line."""
    out = []
    for i in range(tag_line, len(lines)):
        raw = lines[i].rstrip("\r\n")
        if RULE_TAG.match(raw):
            break
        line = raw.split(";", 1)[0].strip()
        if not line or line.startswith("@"):
            continue
        if line.startswith("["):
            break
        out.append(i)
    return out


# --------------------------------------------------------------------------
# What --sort left behind: the plugin dates --play compares the mods with
# --------------------------------------------------------------------------

SORT_SNAPSHOT_FILE = "mwdialog_sort_snapshot.json"   # beside mwdialog_load_order.txt; never in Data Files
SORT_SNAPSHOT_SCHEMA = "mwdialog-sort-snapshot"
SORT_SNAPSHOT_VERSION = 1
DATE_BASE = 946684800                 # 2000-01-01 00:00 UTC: Morrowind.esm, then one day per plugin
DATE_STEP = 86400


def sort_snapshot_path(game_dir):
    return MP.state_path(game_dir, SORT_SNAPSHOT_FILE)


def plugin_stamps(data_dir, names):
    """{lower name: [name as on disk, mtime_ns, size]} of the plugins in `names` that are in data_dir."""
    lookup = index_dir(os.path.abspath(data_dir))
    out = {}
    for n in names:
        p = lookup.get(n.lower())
        if not p:
            continue
        try:
            st = os.stat(p)
        except OSError:
            continue
        out[n.lower()] = [os.path.basename(p), st.st_mtime_ns, st.st_size]
    return out


def write_sort_snapshot(game_dir, data_dir, order):
    """--sort, when it ends: the date and size of every active plugin, so --play can tell a mod that was updated
    (or added) afterwards. Never raises: a snapshot that can't be written is one line on stderr."""
    try:
        MP._write_json_atomic(sort_snapshot_path(game_dir), {
            "schema": SORT_SNAPSHOT_SCHEMA, "version": SORT_SNAPSHOT_VERSION,
            "recorded": time.strftime("%Y-%m-%d %H:%M"), "plugins": plugin_stamps(data_dir, order)})
    except OSError as e:
        print(f"  (the plugin dates after this sort were not recorded: {e})", file=sys.stderr)


def read_sort_snapshot(game_dir):
    """{lower name: [name, mtime_ns, size]} as --sort left it; None when there is none (or it can't be used)."""
    try:
        with open(sort_snapshot_path(game_dir), encoding="utf-8") as f:
            rec = json.load(f)
    except (OSError, ValueError):
        return None
    if (not isinstance(rec, dict) or rec.get("schema") != SORT_SNAPSHOT_SCHEMA
            or not isinstance(rec.get("version"), int) or rec["version"] > SORT_SNAPSHOT_VERSION
            or not isinstance(rec.get("plugins"), dict)):
        return None
    return {k: v for k, v in rec["plugins"].items() if isinstance(v, list) and len(v) == 3}


def on_sort_grid(mtime_ns):
    """Is this the date --sort gives a plugin (a whole day after 2000-01-01, to the second)?"""
    sec, frac = divmod(int(mtime_ns), 10 ** 9)
    return frac == 0 and sec >= DATE_BASE and (sec - DATE_BASE) % DATE_STEP == 0


def changed_since_sort(game_dir, data_dir, order, skip=()):
    """[(name, "added" | "updated")]: the active plugins of `order` (except `skip`, lower-case names: our patches,
    which have their own hash check) whose date or size differs from what --sort recorded, or that it didn't know.
    With no snapshot (--sort has not run since this check existed) the dates themselves are the record: when at
    least half of the plugins carry a date --sort gives, the ones that don't were touched after it ("updated").
    Otherwise (never sorted) nothing can be told: []."""
    now = plugin_stamps(data_dir, [n for n in order if n.lower() not in skip])
    snap = read_sort_snapshot(game_dir)
    out = []
    if snap is not None:
        for low, (name, mtime, size) in now.items():
            then = snap.get(low)
            if then is None:
                out.append((name, "added"))
            elif then[1] != mtime or then[2] != size:
                out.append((name, "updated"))
        return sorted(out, key=lambda x: x[0].lower())
    off = [v[0] for v in now.values() if not on_sort_grid(v[1])]
    if off and (len(now) - len(off)) * 2 >= len(now):
        return sorted(((n, "updated") for n in off), key=lambda x: x[0].lower())
    return []


def interleaved_in_patches(data_dir, order, changed, ours):
    """[(name, why)]: the changed plugins that would load among or after our final generated patches. Two ways to
    land there: the load order lists it after the first of those patches (`ours`: lower-case names), or (an .esp:
    the game puts masters first whatever their date) its date is later than the earliest date of those patches,
    which is what date-based loaders go by. The ESM fixes patch is not one of them: it loads early on purpose (right
    after the masters, before the first .esp), so the patch block starts at the first of the others (Multipatch and
    the patches that load with it). No such patch in the load order: nothing to be mixed into, []."""
    pos = {n.lower(): i for i, n in enumerate(order)}
    mine = [(i, n) for i, n in enumerate(order) if n.lower() in ours and n.lower() not in OUR.EARLY_LOWER]
    if not mine:
        return []
    first_i, first_name = mine[0]
    stamps = plugin_stamps(data_dir, [n for _i, n in mine])
    dates = [v[1] for v in stamps.values()]
    first_date = min(dates) if dates else None
    date_name = min(stamps.values(), key=lambda v: v[1])[0] if stamps else first_name
    now = plugin_stamps(data_dir, [n for n, _how in changed])
    out = []
    for name, _how in changed:
        low = name.lower()
        if pos.get(low, -1) > first_i:
            out.append((name, f"listed after {first_name} in the load order"))
        elif first_date is not None and not low.endswith(".esm") and low in now and now[low][1] > first_date:
            out.append((name, f"its file date is newer than {date_name}'s, so it loads after that patch by date"))
    return out
