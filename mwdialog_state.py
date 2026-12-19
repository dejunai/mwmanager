"""mwdialog_state.py - the small record files the tools keep beside themselves (merged plugins, disabled
plugins, conflict answers, cell winners, redundant plugins, generated files, added masters): reading and writing.
"""
from collections import OrderedDict, defaultdict
import json
import os
import re
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mwdialog_paths as MP  # noqa: E402
import mwdialog_ourplugins as OUR  # noqa: E402
import mwdialog_text as MT  # noqa: E402
import mwdialog_tes3 as _T  # noqa: E402
from mwdialog_backup import (  # noqa: E402
    backup_path, stamped_backup)
from mwdialog_tes3 import (  # noqa: E402
    MW_ERRORS, safe_write_bytes)
print = MT.printer()  # noqa: A001

NORMAL_MAP_RE = re.compile(r"_(n|nm|normal|nrm)\.(dds|tga|bmp)$", re.I)


GENERATED_TOPS = frozenset(("sound", "music", "textures", "icons", "meshes", "video", "fonts",
                            "bookart", "splash"))


def generated_rel_problem(rel, require_asset_folder=False):
    """Why `rel` is not a safe generated-asset path under Data Files ("" when it is): empty, control
    characters, drive or NTFS alternate-stream syntax, rooted, empty/'.'/'..' components, a component ending
    in a dot or space (Windows strips those), and (with require_asset_folder) a top folder the tool never
    generates files in."""
    if not isinstance(rel, str) or not rel.strip():
        return "empty path"
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in rel):
        return "control character in path"
    if ":" in rel:
        return "drive or stream syntax in path"
    norm = rel.replace("/", "\\")
    if norm.startswith("\\"):
        return "rooted path"
    parts = norm.split("\\")
    if any(p in ("", ".", "..") for p in parts):
        return "empty, '.' or '..' path component"
    if any(p != p.rstrip(" .") for p in parts):
        return "path component ends with a dot or space"
    if require_asset_folder and parts[0].lower() not in GENERATED_TOPS:
        return f"not in a generated asset folder ({parts[0]})"
    return ""


def read_generated_entries(rec_path):
    """{path lower: (path, size, plugin, sha256)} from GENERATED_RECORD ("[plugin]" lines start each plugin's
    files). Entries with an unsafe path are dropped; a missing size and hash stays empty so cleanup refuses it."""
    out, plugin = {}, ""
    if not os.path.exists(rec_path):
        return out
    with open(rec_path, encoding="utf-8-sig", errors="replace") as stream:
        for line in stream:
            line = line.rstrip("\r\n")
            if not line.strip() or line.startswith(";"):
                continue
            if line.startswith("[") and line.endswith("]"):
                plugin = line[1:-1]
                if plugin.startswith("normal maps") or plugin.startswith("earlier runs"):
                    plugin = ""
                continue
            parts = line.split("\t")
            rel = parts[0].strip()
            if generated_rel_problem(rel):
                continue
            size = parts[1].strip() if len(parts) > 1 else ""
            sha = parts[2].strip().lower() if len(parts) > 2 else ""
            if len(sha) != 64 or any(ch not in "0123456789abcdef" for ch in sha):
                sha = ""
            if size and not size.isdigit():
                size = ""
            out[rel.lower()] = (rel, size, plugin, sha)
    return out


def read_generated_record(rec_path):
    """{path lower: (path, size, plugin)} from GENERATED_RECORD ("[plugin]" lines start each plugin's files)."""
    return {k: (rel, size, plugin) for k, (rel, size, plugin, _sha) in read_generated_entries(rec_path).items()}


def write_generated_record(rec_path, entries):
    """GENERATED_RECORD grouped by the plugin that needs each file; normal maps (_n/_nm: Morrowind itself
    never draws them) in one group at the end. Each entry is path<TAB>size[<TAB>sha256]; unsafe paths are
    never written."""
    groups, normals = defaultdict(list), []
    for entry in entries.values():
        rel, size, plugin = entry[0], entry[1], entry[2]
        sha = entry[3] if len(entry) > 3 else ""
        if generated_rel_problem(rel):
            continue
        (normals if NORMAL_MAP_RE.search(rel) else groups[plugin]).append((rel, size, sha))
    with _T.atomic_open(rec_path, encoding="utf-8") as f:
        f.write("; Files mwdialog_check.py --fix put in Data Files: copies of files found in Vortex mod folders but\n"
                "; never deployed, silent stand-ins for sounds and music, and placeholder textures, under the plugin\n"
                "; that needs them (indented: path<TAB>size<TAB>sha256). --remove-generated deletes them.\n")
        for plugin in sorted(groups, key=lambda p: (p == "", p.lower())):
            f.write(f"[{plugin or 'earlier runs (plugin not recorded)'}]\n")
            for rel, size, sha in sorted(groups[plugin], key=lambda t: t[0].lower()):
                tail = f"\t{size}\t{sha}" if sha else (f"\t{size}" if size else "")
                f.write(f"  {rel}{tail}\n")
        if normals:
            f.write("[normal maps - Morrowind itself never draws these; placeholders only stop the missing-file "
                    "warnings]\n")
            for rel, size, sha in sorted(normals, key=lambda t: t[0].lower()):
                tail = f"\t{size}\t{sha}" if sha else (f"\t{size}" if size else "")
                f.write(f"  {rel}{tail}\n")


CELL_WINNER_PATCH = OUR.CELL_WINNER_PATCH

MERGE_RECORD = "mwdialog_merged.txt"


def read_merge_record(game_dir):
    """{merged plugin: [input plugins]} from mwdialog_merged.txt."""
    rec, cur = OrderedDict(), None
    try:
        with open(MP.state_path(game_dir, MERGE_RECORD), "r", encoding="utf-8-sig") as f:
            for line in f:
                s = line.strip()
                if not s or s.startswith(";"):
                    continue
                if s.startswith("[") and s.endswith("]"):
                    cur = rec.setdefault(s[1:-1], [])
                elif cur is not None:
                    cur.append(s)
    except OSError:
        pass
    return rec


def write_merge_record(game_dir, rec):
    lines = ["; Plugins merged by mwdialog_check.py. Each [section] is a merged plugin; the names under it",
             "; are the plugins it replaces. --add-all-esp and --sort leave those out while the merged",
             "; plugin exists. --unmerge NAME (or --unmerge with no name for all) puts them back.", ""]
    for out, ins in rec.items():
        lines.append(f"[{out}]")
        lines += ins
        lines.append("")
    path = MP.state_path(game_dir, MERGE_RECORD)
    if not rec:
        if os.path.exists(path):
            os.remove(path)
        return
    with _T.atomic_open(path, encoding="utf-8") as f:
        f.write("\n".join(lines))


DISABLED_RECORD = "mwdialog_disabled.txt"


def read_disabled(game_dir):
    """{plugin: reason} for plugins --fix turned off (doubled with another plugin)."""
    out = OrderedDict()
    try:
        with open(MP.state_path(game_dir, DISABLED_RECORD), "r", encoding="utf-8-sig") as f:
            for line in f:
                s = line.rstrip("\r\n")
                if not s.strip() or s.lstrip().startswith(";"):
                    continue
                name, _, why = s.partition("\t")
                out[name.strip()] = why.strip()
    except OSError:
        pass
    return out


def write_disabled(game_dir, rec):
    path = MP.state_path(game_dir, DISABLED_RECORD)
    if not rec:
        if os.path.exists(path):
            os.remove(path)
        return
    lines = ["; Plugins mwdialog_check.py --fix turned off because another active plugin already places the",
             "; same objects in the same spots (two versions of one mod). --add-all-esp leaves them out.",
             "; --reenable NAME (or --reenable with no name for all) turns them back on. One per line: name<TAB>reason", ""]
    lines += [f"{n}\t{w}" for n, w in rec.items()]
    with _T.atomic_open(path, encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def merged_away(game_dir, data_dir):
    """Lowercase names of plugins replaced by a merged plugin that still exists."""
    out = set()
    for merged, ins in read_merge_record(game_dir).items():
        if os.path.exists(os.path.join(data_dir, merged)):
            out |= {i.lower() for i in ins}
    return out


INCOMPATIBLE_LOSERS_FILE = "mwdialog_incompatible_losers.txt"

INCOMPATIBLE_LOSERS_HEADER = """; mwdialog_incompatible_losers.txt - GENERATED by mwdialog_check.py, which adds to it itself.
; Each line: a plugin that lost an INCOMPATIBLE choice in --cell-conflicts, and the plugin it lost to.
; While the plugin it lost to is still active, the loser stays resolved: --cell-conflicts turns it off
; again, without asking, in any incompatibility it is in (against any other plugin). When the plugin it
; lost to is gone, the line lapses and the loser is looked at afresh. To take a line back, delete it.
; loser<TAB>lost to<TAB>when (the .esp / .ESP case of a name does not matter)
"""


def read_incompatible_losers(game_dir):
    """[(loser, winner)] in lowercase, from mwdialog_incompatible_losers.txt (none when it isn't there)."""
    out = []
    try:
        with open(MP.state_path(game_dir, INCOMPATIBLE_LOSERS_FILE), "r", encoding="utf-8-sig", errors="replace") as f:
            for line in f:
                s = line.strip()
                if not s or s.startswith(";"):
                    continue
                parts = [p_.strip() for p_ in s.split("\t")]
                if len(parts) >= 2 and parts[0] and parts[1]:
                    out.append((parts[0].lower(), parts[1].lower()))
    except OSError:
        pass
    return out


def add_incompatible_loser(game_dir, loser, winner):
    """Remember that `loser` lost an incompatibility to `winner` (one line appended; the file is made the first
    time). False when that pair is already there. An OSError is raised when the file can't be written."""
    if (loser.lower(), winner.lower()) in read_incompatible_losers(game_dir):
        return False
    path = MP.state_path(game_dir, INCOMPATIBLE_LOSERS_FILE)
    try:
        with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
            text = f.read()
    except OSError:
        text = INCOMPATIBLE_LOSERS_HEADER
    with _T.atomic_open(path, encoding="utf-8") as f:
        f.write(text.rstrip("\n") + "\n" + f"{loser}\t{winner}\t{time.strftime('%Y-%m-%d %H:%M')}\n")
    return True


CONFLICT_BLACKLIST_FILE = "mwdialog_check.conflict.blacklist.txt"

CONFLICT_BLACKLIST_MARK = "GENERATED by mwdialog_check.py"

_CONFLICT_BLACKLIST_HEADER = """; {name} - GENERATED by mwdialog_check.py, which adds to it itself.
; Plugins that always lose cell conflicts: they are left out of --cell-conflicts (no report, no question),
; and --sort loads each one as early as its masters allow (.esm among the masters, .esp right after the
; .esm files), so every other mod's version wins, and mwcollide hides its object where two sit on top of each other.
; --cell-conflicts adds one when you choose "<plugin> always loses". To take one back, delete its line.
; One plugin per line (wildcards * ? allowed); text after ';' is a note. Don't list a compatibility patch:
; it must load after the mods it patches.
"""


def conflict_blacklist_header(path_or_name=None):
    """The header of the generated list, naming the file it is written to (its actual name: a caller such as
    MWManager keeps the list under its own file name)."""
    return _CONFLICT_BLACKLIST_HEADER.format(name=os.path.basename(path_or_name or CONFLICT_BLACKLIST_FILE))


def _conflict_blacklist_write(path, text):
    with _T.atomic_open(path, encoding="cp1252", errors="replace", newline="\r\n") as f:
        f.write(text)


def _conflict_blacklist_text(path):
    with open(path, encoding="cp1252", errors="replace", newline="") as f:
        return f.read().replace("\r\n", "\n").replace("\r", "\n")


def migrate_conflict_blacklist(path):
    """A blacklist written by hand (no GENERATED header) becomes the tool-managed file: the same entries, in
    the same order with their notes, under the generated header; the old file is kept as a backup first.
    True when it was converted."""
    if not os.path.exists(path):
        return False
    text = _conflict_blacklist_text(path)
    if CONFLICT_BLACKLIST_MARK in text:
        return False
    lines = text.split("\n")
    while lines and (not lines[0].strip() or lines[0].lstrip().startswith(";")):
        lines.pop(0)                                # the old hand-written explanation is replaced by the header
    body = "\n".join(lines).rstrip("\n")
    shutil.copy2(path, stamped_backup(path))
    _conflict_blacklist_write(path, conflict_blacklist_header(path) + (body + "\n" if body else ""))
    return True


def read_conflict_blacklist(game_dir):
    """Lowercase patterns of the plugins that always lose: the lines of mwdialog_check.conflict.blacklist.txt,
    and nothing else (no plugin is decided for you: with no file the list is empty). Only reads: a missing file
    is not made (the first "always loses" choice makes it), and a hand-written one is left as it is."""
    path = MP.state_path(game_dir, CONFLICT_BLACKLIST_FILE)
    out = []
    try:
        with open(path, encoding="cp1252", errors="replace") as f:
            for line in f:
                line = line.split(";", 1)[0].strip()
                if line and line.lower() not in out:
                    out.append(line.lower())
    except OSError:
        pass
    return out


def add_conflict_blacklist(game_dir, name, note=""):
    """Make plugin `name` always lose its cell conflicts: one line appended to the generated file. The file is
    made here, the first time (the header, then this one); a hand-written one is converted to the generated form
    first, backed up. False when an entry already covers the plugin and nothing is written. An OSError is raised
    when the file can't be written."""
    path = MP.state_path(game_dir, CONFLICT_BLACKLIST_FILE)
    if conflict_blacklisted(name, read_conflict_blacklist(game_dir)):
        return False
    if os.path.exists(path):
        migrate_conflict_blacklist(path)
        text = _conflict_blacklist_text(path)
    else:
        text = conflict_blacklist_header(path)
    entry = name.replace("[", "[[]")                # a name is matched as a pattern: [ is not a wildcard here
    stamp = time.strftime("%Y-%m-%d %H:%M")
    why = f"; always loses: chosen in --cell-conflicts {stamp}" + (f" ({note})" if note else "")
    _conflict_blacklist_write(path, text.rstrip("\n") + "\n" + f"{entry}  {why}\n")
    return True


def conflict_blacklisted(name, pats):
    import fnmatch as _fn
    low = name.lower()
    return any(_fn.fnmatch(low, p_) for p_ in pats)


CONFLICT_RULES_HEADER = "; ---- added by --cell-conflicts"

CONFLICT_RULE_NOTE = re.compile(r"^;\s*(?:keep .+ winning|make .+ win) where they conflict\s*$", re.I)


def split_conflict_rules(text):
    """(the rules file without what earlier --cell-conflicts runs added, [(first, second)] those runs added).
    What a run adds is a '; ---- added by --cell-conflicts ...' header and two-plugin [Order] rules ending in
    '; keep X winning / make X win where they conflict'. Those rules are recognised wherever they are, with or
    without their header above them; a rule you lengthened (more than two plugins) is yours and stays."""
    lines = text.splitlines()
    keep, old, i = [], [], 0
    while i < len(lines):
        st = lines[i].strip()
        if st.startswith(CONFLICT_RULES_HEADER):
            i += 1
            continue
        blk = [l.strip() for l in lines[i:i + 4]]
        if (len(blk) == 4 and blk[0].lower() == "[order]" and blk[1] and blk[2]
                and not blk[1].startswith((";", "[")) and not blk[2].startswith((";", "["))
                and CONFLICT_RULE_NOTE.match(blk[3])):
            old.append((blk[1], blk[2]))
            i += 4
            while keep and not keep[-1].strip():         # no stack of blank lines where it was
                keep.pop()
            continue
        keep.append(lines[i])
        i += 1
    return "\n".join(keep).rstrip() + "\n", old


CONFLICT_ANSWERS_FILE = "mwdialog_conflict_answers.json"


def read_conflict_answers(game_dir):
    """{"a.esp|b.esp" (sorted, lower): {"do": "order"|"cell"|"off"|"skip", "plugin": winner or the one
    turned off, "when": ...}}: what you answered for each pair in earlier --cell-conflicts sessions."""
    try:
        with open(MP.state_path(game_dir, CONFLICT_ANSWERS_FILE), encoding="utf-8-sig") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return {}
    answers = d.get("answers") if isinstance(d, dict) else None
    if not isinstance(answers, dict):
        return {}
    # an entry edited by hand into something else is forgotten (asked again), never a crash in the report
    return {k: v for k, v in answers.items() if isinstance(k, str) and isinstance(v, dict)}


def write_conflict_answers(game_dir, answers):
    path = MP.state_path(game_dir, CONFLICT_ANSWERS_FILE)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"about": "your answers in mwdialog_check --cell-conflicts, offered as the default next time "
                            "(Enter takes it). Delete an entry, or the file, to be asked fresh.",
                   "answers": dict(sorted(answers.items()))}, f, indent=1)
    os.replace(tmp, path)


CELL_WINNERS_FILE = "mwdialog_cell_winners.txt"


def read_cell_winners(game_dir):
    """{interior name lower: (name, winner, loser)} chosen in --cell-conflicts."""
    path = MP.state_path(game_dir, CELL_WINNERS_FILE)
    out = {}
    if os.path.exists(path):
        for line in open(path, encoding="utf-8-sig", errors="replace"):
            parts = line.rstrip("\r\n").split("\t")
            if line.startswith(";") or len(parts) < 3:
                continue
            out[parts[0].strip().lower()] = (parts[0].strip(), parts[1].strip(), parts[2].strip())
    return out


def write_cell_winners(game_dir, entries):
    path = MP.state_path(game_dir, CELL_WINNERS_FILE)
    if not entries:
        if os.path.exists(path):
            os.replace(path, backup_path(path))
        return
    with _T.atomic_open(path, encoding="utf-8") as f:
        f.write("; interiors two mods rebuilt, and whose version is used (chosen in --cell-conflicts; --fix builds\n"
                f"; {CELL_WINNER_PATCH} from this; --full starts over without it)\n"
                "; interior<TAB>winning plugin<TAB>losing plugin\n")
        for _k, (cell, w, l) in sorted(entries.items()):
            f.write(f"{cell}\t{w}\t{l}\n")


REDUNDANT_RECORD = "mwdialog_redundant.txt"


def read_redundant(game_dir):
    """(OrderedDict {plugin turned off: (kept plugin, why)}, {frozenset(a, b) you chose to keep both of})."""
    off, both = OrderedDict(), set()
    try:
        with open(MP.state_path(game_dir, REDUNDANT_RECORD), "r", encoding="utf-8-sig") as f:
            for line in f:
                s = line.rstrip("\r\n")
                if not s.strip() or s.lstrip().startswith(";"):
                    continue
                parts = s.split("\t")
                if parts[0] == "off" and len(parts) >= 3:
                    off[parts[1].strip()] = (parts[2].strip(), parts[3].strip() if len(parts) > 3 else "")
                elif parts[0] == "both" and len(parts) >= 3:
                    both.add(frozenset((parts[1].strip().lower(), parts[2].strip().lower())))
    except OSError:
        pass
    return off, both


def write_redundant(game_dir, off, both, names=None):
    path = MP.state_path(game_dir, REDUNDANT_RECORD)
    if not off and not both:
        if os.path.exists(path):
            os.remove(path)
        return
    names = names or {}
    lines = [f"; {REDUNDANT_RECORD}: what --redundant decided about plugins that do the same job as another.",
             "; off<TAB>plugin<TAB>kept plugin<TAB>why: turned off (--add-all-esp leaves it out; it comes back on by",
             ";   itself when the kept plugin is gone). --redundant-undo NAME (or no name: all) turns it back on.",
             "; both<TAB>A<TAB>B: you chose to keep both; --redundant doesn't ask about the pair again",
             ";   (--redundant-undo forgets them: all with no name, else the named plugin's). --full keeps all of this.", ""]
    lines += [f"off\t{n}\t{k}\t{w}" for n, (k, w) in off.items()]
    for pair in sorted(both, key=sorted):
        a, b = sorted(pair)
        lines.append(f"both\t{names.get(a, a)}\t{names.get(b, b)}")
    with _T.atomic_open(path, encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


MERGE_REBUILD_RECORD = "mwdialog_merge_rebuild.txt"


def read_merge_rebuild(game_dir):
    """{merged plugin: [inputs turned off by --redundant]} for merges that must be rebuilt without them."""
    out = OrderedDict()
    try:
        with open(MP.state_path(game_dir, MERGE_REBUILD_RECORD), encoding="utf-8-sig") as f:
            for line in f:
                s_ = line.rstrip("\r\n")
                if s_.strip() and not s_.startswith(";"):
                    merged, _, ins = s_.partition("\t")
                    out[merged.strip()] = [i for i in ins.split("|") if i]
    except OSError:
        pass
    return out


def mark_merge_rebuild(game_dir, add):
    rec = read_merge_rebuild(game_dir)
    for merged, ins in add.items():
        rec.setdefault(merged, [])
        rec[merged] += [i for i in ins if i not in rec[merged]]
    write_merge_rebuild(game_dir, rec)


def write_merge_rebuild(game_dir, rec):
    path = MP.state_path(game_dir, MERGE_REBUILD_RECORD)
    if not rec:
        if os.path.exists(path):
            os.remove(path)
        return
    with _T.atomic_open(path, encoding="utf-8") as f:
        f.write("; Merged plugins that still contain a plugin --redundant turned off. --auto-merge (and --full)\n"
                "; rebuild them without it; --unmerge doesn't bring it back. merged<TAB>input|input\n")
        for merged, ins in rec.items():
            f.write(f"{merged}\t{'|'.join(ins)}\n")


RULES_FILE = "mwdialog_check.rules.txt"

ADDED_MASTERS_RECORD = "mwdialog_added_masters.json"


def read_added_masters(game_dir):
    """{patch: {mod: when}} for masters --sort added to patches."""
    try:
        with open(MP.state_path(game_dir, ADDED_MASTERS_RECORD), encoding="utf-8-sig") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


PROMOTED_START = ";; ==== content rules promoted to masters (written by mwdialog_check --sort; don't edit) ===="

PROMOTED_END = ";; ==== end of promoted content rules ===="


def record_bases(game_dir, args=None):
    """staging/downloads/game folders used to store and resolve tagged record paths."""
    if args is None:                              # this run's arguments: mwdialog_check._main keeps them there
        args = getattr(sys.modules.get("mwdialog_check"), "TOP_ARGS", None)
    return MP.path_bases(
        game_dir,
        staging=getattr(args, "vortex_dir", None) if args else None,
        downloads=getattr(args, "vortex_downloads", None) if args else None,
    )


def write_added_masters(game_dir, rec):
    bases = record_bases(game_dir)
    if bases:
        rec = MP.convert_added_masters(rec, bases)
    with _T.atomic_open(MP.state_path(game_dir, ADDED_MASTERS_RECORD), encoding="utf-8") as f:
        json.dump({k: v for k, v in rec.items() if v}, f, indent=1, sort_keys=True)
    try:
        note_promoted_rules(game_dir, rec)
    except OSError as e:
        print(f"  (could not note the promoted rules in {RULES_FILE}: {e})")


def note_promoted_rules(game_dir, rec):
    """Keep a comment block at the end of the rules file listing each content rule that became a master
    (patch, the mod it now lists, when, why, where its original went). Comments only: the sort ignores them;
    the block is rewritten each time, and a master taken out again drops off it."""
    path = MP.state_path(game_dir, RULES_FILE)
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except OSError:
        return
    nl = "\r\n" if b"\r\n" in raw else "\n"
    text = raw.decode(_T.ENC, MW_ERRORS)
    lines = text.splitlines()
    if PROMOTED_START in lines:
        a = lines.index(PROMOTED_START)
        b = lines.index(PROMOTED_END, a) + 1 if PROMOTED_END in lines[a:] else len(lines)
        while a > 0 and not lines[a - 1].strip():
            a -= 1
        lines = lines[:a] + lines[b:]
    block = []
    items = sorted(((p, m, v) for p, ms in rec.items() for m, v in (ms or {}).items()), key=lambda x: x[0].lower())
    if items:
        block = ["", PROMOTED_START,
                 ";; Each was an [Order] rule found from what the patch changes; the patch now lists the mod as a",
                 ";; master, so it always loads after it. A rule of yours putting the patch first takes the master",
                 ";; out again (the original plugin is kept where 'original' says)."]
        for p, m, v in items:
            parts = [x.strip() for x in str(v).split(";")]
            when = parts[0]
            why = next((x[4:].strip() for x in parts if x.startswith("why:")), "content rule")
            orig = next((x[9:].strip() for x in parts if x.startswith("original:")), "")
            block.append(f";;   {p}  +master  {m}   ({why}; {when})")
            if orig:
                block.append(f";;       original: {orig}")
        block.append(PROMOTED_END)
    new = nl.join(lines).rstrip() + nl + (nl.join(block) + nl if block else "")
    if new.encode(_T.ENC, MW_ERRORS) != raw:
        safe_write_bytes(path, new.encode(_T.ENC, MW_ERRORS))
