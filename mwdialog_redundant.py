"""mwdialog_redundant.py - which plugins do the same job: who uses whose objects, what each plugin is,
and the pairs where one makes the other redundant.
"""
from collections import Counter, defaultdict
import hashlib
import json
import os
import re
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mwdialog_tes3 as _T  # noqa: E402
import mwdialog_ourplugins as OUR  # noqa: E402
from mwdialog_console import (  # noqa: E402
    print)
from mwdialog_datatree import (  # noqa: E402
    hard_link_names)
from mwdialog_mastercheck import (  # noqa: E402
    REF_SUBS, script_ids)
from mwdialog_patchfile import (  # noqa: E402
    PATCH_NAME)
from mwdialog_records import (  # noqa: E402
    DANGLING_TAGS, dangling_values)
from mwdialog_state import (  # noqa: E402
    CELL_WINNER_PATCH, REDUNDANT_RECORD)
from mwdialog_tes3 import (  # noqa: E402
    FormatError, MW_ERRORS, cell_key, cstr, first_sub, iter_records, iter_subs,
    record_id, read_plugin_bytes)


# Placeholder coins and the hidden cell go in a second patch that loads LAST: a placed reference is
# resolved when its plugin loads, so the objects it names (often from .esp mods) must already exist.
PLACE_PATCH_NAME = OUR.PLACE_PATCH_NAME

PERFORMER_PATCH = OUR.PERFORMER_PATCH

SCRIPTFIX_NAME = OUR.SCRIPTFIX_NAME   # mwdialog_scriptfix's patch (same name there)

# The patches these tools rebuild from scratch. The generated plugins are declared once, in mwdialog_ourplugins
# (GENERATED_PLUGINS also has the merge outputs: the AutoMerge).
OUR_PATCHES = OUR.PATCH_PLUGINS

AUTO_SKIP_TAGS = {"CELL", "LAND", "PGRD"}          # placing/moving objects, land, pathgrids: not merged
SCRIPT_REF_RE = re.compile(r'"([^"\n]+)"|([A-Za-z_][\w\'\-]*)')


SUITE_DATA = {"mwcollide_data.json", "mwfloatfix_data.json", "mwstranded_data.json", "mwsoundguard_data.json",
              "mwteleportguard_doors.json", "mwconditionals_data.json"}
MWSE_UNLOADED = {"backups", "off", "logs", ".vscode"}


def lua_named_plugins(data_dir):
    """Plugin names that MWSE Lua mods mention (e.g. tes3.isModActive("X.esp")): never merged away.
    Only what MWSE loads counts: not backups or switched-off mods, not this suite's generated data (rebuilt
    after a merge), and a config\\*.json only when its mod is installed."""
    names = set()
    pat = re.compile(r'"([^"\n]{1,120}\.(?:esp|esm))"|\'([^\'\n]{1,120}\.(?:esp|esm))\'|\[\[([^\]\n]{1,120}\.(?:esp|esm))\]\]',
                     re.I)
    mwse = os.path.join(data_dir, "MWSE")
    files, mod_dirs, configs = [], set(), []
    for base, dirs, fns in os.walk(mwse):
        if base == mwse:
            dirs[:] = [d for d in dirs if d.lower() not in MWSE_UNLOADED]
        rel = os.path.relpath(base, mwse).lower()
        if rel.split(os.sep)[0] in ("mods", "lua"):
            mod_dirs.update(d.lower() for d in dirs)
        for fn in fns:
            if not fn.lower().endswith((".lua", ".toml", ".json")) or fn.lower() in SUITE_DATA:
                continue
            (configs if rel == "config" else files).append(os.path.join(base, fn))
    files += [c for c in configs if os.path.splitext(os.path.basename(c))[0].lower() in mod_dirs]
    try:                                    # MWSE metadata files (*-metadata.toml) list required plugins
        files += [os.path.join(data_dir, fn) for fn in os.listdir(data_dir) if fn.lower().endswith(".toml")]
    except OSError:
        pass
    for path in files:
        try:
            text = open(path, "r", encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        for m in pat.finditer(text):
            names.add((m.group(1) or m.group(2) or m.group(3)).lower())
    return names


def plugin_profile(path):
    """What --auto-merge needs to know about one plugin."""
    data = read_plugin_bytes(path)
    prof = {"size": len(data), "masters": [], "scripts": False, "cells": False, "keys": set(),
            "refs": set(), "ids": set(), "infos": set(), "links": set(), "data": None,
            "cell_names": {}, "filters": set(), "regions": set()}
    topic = None
    for off, tag, flags, body in iter_records(data):
        if tag == "TES3":
            prof["masters"] = [cstr(d) for n, d in iter_subs(body) if n == "MAST"]
            continue
        if tag == "CELL":
            key, _label = cell_key(body)
            if key is not None:
                prof["cell_names"][key] = cstr(first_sub(body, b"NAME") or b"").strip().lower()
        elif tag == "REGN":
            fn = first_sub(body, b"FNAM")
            if fn:
                prof["regions"].add(cstr(fn).strip().lower())
        if tag in ("SCPT", "SSCR"):
            prof["scripts"] = True
            tx = first_sub(body, b"SCTX")
            if tx:                                   # names a script uses (resolved when it loads)
                for q, w in SCRIPT_REF_RE.findall(tx.decode(_T.ENC, MW_ERRORS)):
                    prof["refs"].add((q or w).lower())
        if tag in AUTO_SKIP_TAGS:
            prof["cells"] = True
        if tag == "DIAL":
            topic = cstr(first_sub(body, b"NAME") or b"").lower()
            prof["keys"].add(("DIAL", topic))
            prof["ids"].add(topic)
            continue
        if tag == "INFO":
            iid = cstr(first_sub(body, b"INAM") or b"").lower()
            prof["keys"].add(("INFO", topic, iid))
            prof["infos"].add(iid)
            for n, d in iter_subs(body, off):
                if n in ("PNAM", "NNAM"):
                    v = cstr(d).lower()
                    if v:
                        prof["links"].add(v)
                elif n in ("ONAM", "ANAM", "RNAM", "CNAM", "FNAM", "DNAM"):
                    prof["refs"].add(cstr(d).lower())
                    if n == "ANAM" and cstr(d).strip():
                        prof["filters"].add(cstr(d).strip().lower())
                elif n == "SCVR" and len(d) > 5:
                    prof["refs"].add(d[5:].decode(_T.ENC, MW_ERRORS).split("\0")[0].lower())
            continue
        topic = None
        rid = record_id(tag, body)
        if rid is not None:
            prof["keys"].add(rid)
            if isinstance(rid[1], str):
                prof["ids"].add(rid[1])
        for n, d in iter_subs(body, off):
            if n == "NPCO" and len(d) >= 36:
                prof["refs"].add(cstr(d[4:36]).lower())
            elif n in ("ENAM", "SCRI", "SNAM", "BNAM") or (n in ("INAM", "CNAM") and tag in ("LEVI", "LEVC")):
                prof["refs"].add(cstr(d).lower())
            elif n == "NAME" and tag == "CELL":
                prof["refs"].add(cstr(d).lower())       # objects placed in cells
    return prof


USE_OBJ_TAGS = {"ACTI", "ALCH", "APPA", "ARMO", "BOOK", "CLOT", "CONT", "CREA", "DOOR", "INGR", "LEVC", "LEVI",
                "LIGH", "LOCK", "MISC", "NPC_", "PROB", "REPA", "STAT", "WEAP"}

_OBJECT_USE = {}


MAX_HEADER_BODY = 64 * 1024 * 1024        # a TES3 header is a few KB; a larger declared body is malformed


def read_checked_masters(path):
    """Read a complete TES3 header or fail instead of treating a damaged plugin as masterless."""
    with open(path, "rb") as f:
        head = f.read(16)
        if len(head) != 16 or head[:4] != b"TES3":
            raise FormatError("missing or truncated TES3 header")
        size = struct.unpack_from("<I", head, 4)[0]
        try:
            total = os.fstat(f.fileno()).st_size
        except OSError:
            total = None
        if size > MAX_HEADER_BODY or (total is not None and 16 + size > total):
            raise FormatError("truncated TES3 header body")
        body = f.read(size)
        if len(body) != size:
            raise FormatError("truncated TES3 header body")
    return [cstr(d) for n, d in iter_subs(body) if n == "MAST"]


def object_use(plugins, *, refresh=False):
    """{plugin lower: (ids it defines, ids it uses)} for active plugins, including known script uses.
    The merged plugin counts as one; our generated patches don't. Family-choice planning forces a fresh read."""
    key = []
    for n, p in plugins:
        stat = os.stat(p)
        key.append((n.lower(), os.path.normcase(os.path.abspath(p)), stat.st_size, stat.st_mtime_ns))
    key = tuple(key)
    if not refresh and key in _OBJECT_USE:
        return _OBJECT_USE[key]
    skip = set(OUR.PATCH_LOWER)       # a merge output counts as one plugin: it holds its inputs' uses
    print("  Reading which plugins use which objects...", file=sys.stderr)
    out = {}
    for n, p in plugins:
        if n.lower() in skip:
            continue
        try:
            data = read_plugin_bytes(p)
        except OSError:
            continue
        defs, uses = set(), set()
        for _off, tag, _fl, body in iter_records(data):
            if tag in USE_OBJ_TAGS:
                nm = first_sub(body, b"NAME")
                if nm:
                    defs.add(cstr(nm).lower())
                if tag in ("LEVC", "LEVI"):
                    want = "CNAM" if tag == "LEVC" else "INAM"
                    uses.update(cstr(d).lower() for s, d in iter_subs(body) if s == want)
                elif tag in ("NPC_", "CREA", "CONT"):
                    uses.update(cstr(d[4:36]).lower() for s, d in iter_subs(body) if s == "NPCO" and len(d) >= 36)
            elif tag == "CELL":
                uses.update(cstr(d).lower() for s, d in iter_subs(body) if s == "NAME")
            elif tag == "SCPT":
                header = first_sub(body, b"SCHD")
                if header:
                    defs.add(cstr(header[:32]).lower())
                uses.update(script_ids(cstr(first_sub(body, b"SCTX") or b"")))
            elif tag == "INFO":
                for s, d in iter_subs(body):
                    if s == "BNAM":
                        uses.update(script_ids(cstr(d)))
                    elif s in ("ONAM", "RNAM", "CNAM", "FNAM"):
                        uses.add(cstr(d).lower())
        out[n.lower()] = (defs, uses - defs)
    _OBJECT_USE.clear()
    _OBJECT_USE[key] = out
    return out


def disable_dependents(plugins, masters, roots, also_off=(), rebuild=(), use=None):
    """Plan a removal with transitive masters and known object users, without changing the load order."""
    names = {name.lower(): name for name, _path in plugins}
    declared = {name.lower(): [master.lower() for master in values] for name, values in masters.items()}
    missing = names.keys() - declared.keys()
    if missing:
        raise ValueError("master lists unavailable for " + ", ".join(sorted(names[name] for name in missing)))
    gone = {name.lower() for name in also_off}
    roots = {name.lower() for name in roots}
    if roots - names.keys():
        raise ValueError("plugins not active: " + ", ".join(sorted(roots - names.keys())))
    plan = {name: ("selected", "") for name in names if name in roots and name not in gone}
    gone.update(roots)
    for name in rebuild:
        name = name.lower()
        if name in names and name not in gone:
            plan[name] = ("generated", "")
            gone.add(name)
    use = use if use is not None else object_use(plugins, refresh=True)   # a session passes its one read
    skipped = set(OUR.PATCH_LOWER)
    unreadable = names.keys() - use.keys() - skipped
    if unreadable:
        raise ValueError("could not read object dependencies in " + ", ".join(sorted(names[name] for name in unreadable)))
    while True:
        added = {}
        for name in names:
            if name in gone:
                continue
            missing_master = next((master for master in declared[name] if master in gone), None)
            if missing_master:
                added[name] = ("master", missing_master)
        gone.update(added)
        plan.update(added)
        lost = set().union(*(use[name][0] for name in gone if name in use))
        for name, (defined, _used) in use.items():
            if name not in gone:
                lost.difference_update(defined)
                if not lost:
                    break
        users = {}
        if lost:
            for name, (_defined, used) in use.items():
                missing_ids = used & lost if name not in gone else set()
                if missing_ids:
                    users[name] = ("objects", ", ".join(sorted(missing_ids)[:4]))
            gone.update(users)
            plan.update(users)
        if not added and not users:
            break
    return plan


def relied_on(plugins, x, also_off=()):
    """What turning plugin x off would break: {other active plugin: [ids only x defines that it uses]}."""
    use = object_use(plugins)
    x = x.lower()
    if x not in use:
        return {}
    gone = {x} | {o.lower() for o in also_off}
    elsewhere = set()
    for pl, (defs, _u) in use.items():
        if pl not in gone:
            elsewhere |= defs
    only = use[x][0] - elsewhere
    if not only:
        return {}
    hit = {}
    for pl, (_d, uses) in use.items():
        if pl in gone:
            continue
        lost = uses & only
        if lost:
            hit[pl] = sorted(lost)
    return hit


def relied_on_text(hit, name_of, n=3):
    users = sorted(hit, key=lambda k: -len(hit[k]))
    ids = sorted({i for v in hit.values() for i in v})
    return (f"{len(ids)} of its objects ({', '.join(ids[:4])}{', ...' if len(ids) > 4 else ''}) are used by "
            + ", ".join(name_of.get(u, u) for u in users[:n]) + (f" and {len(users) - n} more" if len(users) > n else ""))


REDUNDANT_VARIANT_SHARE = 0.5     # alternative versions: at least half of the smaller one's records shared...

REDUNDANT_VARIANT_SAME = 0.5      # ...and at least half of those shared records identical

REDUNDANT_VARIANT_MIN = 5         # ...and at least this many shared records

REDUNDANT_MAX_VERSIONS = 12       # records in more plugins than this (GMSTs, busy cells) don't pair plugins up

SUPERSEDED_SHARE = 0.9            # an older build: one later plugin wins at least this share of its records...
SUPERSEDED_LEFT = 0.05            # ...and it still wins at most this share (lost with it, and listed)
# merged entry by entry (by the game: a cell's references, a topic's responses; by the Multipatch: leveled lists),
# so a later version doesn't replace these whole: a plugin with one is never superseded (a cell record that places
# nothing, only a stray header edit, is replaced whole and doesn't count)
ENTRY_MERGED = frozenset(("CELL", "DIAL", "INFO", "LEVC", "LEVI", "LAND", "PGRD"))

MASTER_EXTS = (".esm", ".omwgame")   # masters: never turned off by --redundant, never its "kept" partner


def is_master_file(name):
    """A master file (.esm, .omwgame; Morrowind/Tribunal/Bloodmoon.esm above all): --redundant never turns one
    off and never names one as the plugin kept in place of another."""
    return str(name).lower().endswith(MASTER_EXTS)


# --- plugins that only add records nothing uses ("orphans": a patch for a mod that isn't there) ---
# Record types whose every use is something this module reads (a cell placing it, a container or leveled list, a
# script or a dialogue result naming it, an enchanted item, a speaker). A new record of any other type (a body
# part, a race, a class, a skill, a magic effect, a region, a cell, land, a pathgrid, a spell, a start script...)
# is used in ways not followed here, so a plugin adding one is never called an orphan.
ORPHAN_TAGS = frozenset(("ACTI", "ALCH", "APPA", "ARMO", "BOOK", "CLOT", "CONT", "CREA", "DIAL", "DOOR", "ENCH",
                         "GLOB", "INFO", "INGR", "LEVC", "LEVI", "LIGH", "LOCK", "MISC", "NPC_", "PROB", "REPA",
                         "SCPT", "STAT", "WEAP"))
ORPHAN_PARTNER = "(its records are unused)"     # stands in for the second plugin of a "keep both" answer
_USE_TAGS = frozenset(REF_SUBS) | DANGLING_TAGS | {"SCPT", "SSCR", "INFO"}
_NOT_USED = {"", "player", "self"}
_CELL_REF_RE = re.compile(rb"FRMR\x04\x00\x00\x00....NAME", re.S)
# a placed object's key, trap, owner, owner faction, soul and global (the same fields --fix checks for records
# that don't exist); a stray match in other data only names an id that keeps a plugin on
_CELL_KEY_RE = re.compile(rb"(?:KNAM|TNAM|ANAM|CNAM|XSOL|BNAM)")


def _text_words(text):
    return {(q or w).lower() for q, w in SCRIPT_REF_RE.findall(text)}


MAX_CELL_ID = 64        # Morrowind ids are 31 characters + NUL; anything larger is not a reference name


def _cell_uses(body, out):
    """Objects a cell places (every FRMR's NAME), and the records they name (key, trap, owner, soul...): raw names added to `out`
    (a set of bytes; decoded once per plugin, since a cell repeats the same few ids over and over). A length field
    larger than MAX_CELL_ID, or one that runs past the cell body, is ignored: it is not a real reference field."""
    n = len(body)
    for pattern in (_CELL_REF_RE, _CELL_KEY_RE):
        for mo in pattern.finditer(body):
            p = mo.end()
            if p + 4 > n:
                continue
            ln = struct.unpack_from("<I", body, p)[0]
            end = p + 4 + ln
            if ln <= MAX_CELL_ID and end <= n:
                out.add(body[p + 4:end])


def _record_uses(tag, body, own):
    """The ids one record names (lowercase), not counting its own: what the orphan check follows."""
    out = set()
    want = REF_SUBS.get(tag, ())
    for n, d in iter_subs(body):
        if n in want:
            out.add(cstr(d).lower())
        elif n in ("NPCO", "CNTO") and tag in ("NPC_", "CREA", "CONT") and len(d) >= 5:
            out.add(cstr(d[4:]).lower())
        elif n in ("AI_F", "AI_E") and len(d) >= 46:
            out.add(cstr(d[14:46]).lower())            # who an NPC follows or escorts
        elif n == "SCTX" or (tag == "INFO" and n == "BNAM"):
            out |= _text_words(d.decode(_T.ENC, MW_ERRORS))
        elif tag == "INFO" and n == "SCVR" and len(d) > 5:
            out.add(d[5:].decode(_T.ENC, MW_ERRORS).split("\0")[0].lower())
        elif tag == "SSCR" and n == "NAME":
            out.add(cstr(d).lower())                   # the script it starts
    if tag in DANGLING_TAGS:                           # sleep lists, AI targets, sounds...: what --fix checks
        out.update(x.lower() for _n, x in dangling_values(tag, body))
    out.discard(own)
    out -= _NOT_USED
    return frozenset(sys.intern(x) for x in out)


def plugin_summary(path, uses=False):
    """What --redundant shows and compares for one plugin: {key: digest}, record counts by type, header.
    With uses=True the same pass also fills info["uses"] ({record key: ids it names}), info["cell_uses"] (the
    objects its cells place), info["topics"] (topics it has dialogue for) and info["infos"] ({INFO key: (topic,
    speaker)}): what the orphan check follows, read once with the records."""
    data = read_plugin_bytes(path)
    recs, counts, info = {}, Counter(), {"author": "", "desc": "", "masters": []}
    use_map, cell_use, topics, infos, topic = {}, set(), set(), {}, None
    for _off, tag, flags, body in iter_records(data):
        if tag == "TES3":
            h = first_sub(body, b"HEDR")
            if h is not None and len(h) >= 296:
                info["author"] = cstr(h[8:40])
                info["desc"] = cstr(h[40:296])
            info["masters"] = [cstr(d) for n, d in iter_subs(body) if n == "MAST"]
            sizes, last = {}, None                 # the size of each master it was saved with (MAST, then DATA)
            for n, d in iter_subs(body):
                if n == "MAST":
                    last = cstr(d).lower()
                elif n == "DATA" and last and len(d) >= 8:
                    sizes[last] = struct.unpack_from("<Q", d)[0]
                    last = None
            info["master_sizes"] = sizes
            continue
        if tag == "LTEX":                      # texture indexes are per plugin: never compared
            continue
        rid = record_id(tag, body)
        if rid is None:
            continue
        if rid[0] != tag:
            rid = (tag,) + tuple(rid[1:])
        counts[tag] += 1
        recs[rid] = hashlib.md5(struct.pack("<I", flags & 0x20) + body, usedforsecurity=False).digest()
        if uses:
            if tag == "DIAL":
                topic = rid[1]
            elif tag == "INFO":
                if topic:
                    topics.add(topic)
                infos[rid] = (topic or "", cstr(first_sub(body, b"ONAM") or b"").strip().lower())   # ONAM: the actor (ANAM is the cell)
            else:
                topic = None
            if tag == "CELL":
                _cell_uses(body, cell_use)
            elif tag in _USE_TAGS:
                u = _record_uses(tag, body, rid[1] if isinstance(rid[1], str) else "")
                if u:
                    use_map[rid] = u
    info["counts"] = counts
    if uses:
        cell_use = {x for x in (cstr(b).lower() for b in cell_use) if x}
        info.update(uses=use_map, cell_uses=cell_use, topics=topics, infos=infos)
    return recs, info


_LUA_STRING_RE = re.compile(r'"((?:[^"\\\n]|\\.){1,64})"|\'((?:[^\'\\\n]|\\.){1,64})\'')


def lua_mentions(data_dir):
    """(plugin names, string literals) that MWSE Lua code mentions, lowercase. The plugins come from Lua code and
    mod metadata (tes3.isModActive, *-metadata.toml); the literals from Lua code only: a record id a mod uses
    (tes3.addItem{item = "quest_token"}) without naming its plugin. Settings and caches (MWSE\\config, listing
    every plugin) and mods set aside in an 'off' folder don't count. A Lua mod's own .json data counts too (Immersive
    Travel names its boats and lanterns there, and a file's name can be the id). An id built at run time is not seen."""
    names, ids = set(), set()
    pat = re.compile(r'"([^"\n]{1,120}\.(?:esp|esm))"|\'([^\'\n]{1,120}\.(?:esp|esm))\'|\[\[([^\]\n]{1,120}\.(?:esp|esm))\]\]',
                     re.I)
    files = []
    for base, dirs, fns in os.walk(os.path.join(data_dir, "MWSE")):
        dirs[:] = [d for d in dirs if d.lower() not in ("config", "off")]     # settings; turned-off mods
        files += [os.path.join(base, fn) for fn in fns if fn.lower().endswith((".lua", ".json"))
                  or fn.lower().endswith("-metadata.toml")]
    try:
        files += [os.path.join(data_dir, fn) for fn in os.listdir(data_dir) if fn.lower().endswith("-metadata.toml")]
    except OSError:
        pass
    for path in files:
        try:
            # utf-8-sig: a byte order mark (many Windows editors write one) must not make a JSON file unreadable
            text = open(path, "r", encoding="utf-8-sig", errors="replace").read()
        except OSError:
            continue
        for mt in pat.finditer(text):
            names.add((mt.group(1) or mt.group(2) or mt.group(3)).lower())
        if path.lower().endswith(".lua"):
            ids.update((a or b).lower() for a, b in _LUA_STRING_RE.findall(text))
        elif path.lower().endswith(".json"):
            ids.add(os.path.splitext(os.path.basename(path))[0].lower())    # a file's name can be the id
            try:
                _json_strings(json.loads(text), ids)
            except ValueError:
                continue
    return names, ids


def _json_strings(v, out):
    """Every string value in a JSON value (lowercase, up to 64 characters: the length of an id). Keys are field
    names ("id", "mount", "speed"), not record ids, so they don't count: a data mod's field names must not make
    every record of that name look used."""
    stack = [v]
    while stack:
        x = stack.pop()
        if isinstance(x, str):
            if len(x) <= 64:
                out.add(x.lower())
        elif isinstance(x, dict):
            stack += list(x.values())
        elif isinstance(x, list):
            stack += x


def lua_required_plugins(data_dir):
    """Plugin names MWSE Lua code or mod metadata asks for (tes3.isModActive, *-metadata.toml), lowercase."""
    return lua_mentions(data_dir)[0]


def vortex_mod_name(path, root):
    """The Vortex mod folder a deployed plugin comes from (through its hard link), or ''."""
    if not root:
        return ""
    r = os.path.normcase(os.path.abspath(root)) + os.sep
    for other in hard_link_names(path):
        o = os.path.normcase(os.path.abspath(other))
        if o.startswith(r):
            return os.path.abspath(other)[len(r):].split(os.sep)[0]
    return ""


def _type_text(c, n=5):
    items = Counter(c).most_common()
    return ", ".join(f"{k} {v}" for k, v in items[:n]) + (f", +{len(items) - n} more types" if len(items) > n else "")


def _id_text(key):
    return str(key[1]) if len(key) == 2 else " ".join(str(x) for x in key[1:])


def _generated_plugins(no_candidates):
    """Plugins this tool generates (never a candidate, a kept partner, a version, a master's dependent or a user of
    anything's records): mwdialog_ourplugins.GENERATED_PLUGINS (the AutoMerge too) and whatever the caller names
    in no_candidates (recorded merges and the plugins it already knows are its own)."""
    return OUR.generated_lower(extra=no_candidates)


def find_orphans(low, recs, info, versions, gone, blocked, why_not, pos, keep_both=(), kept=None, lua_ids=()):
    """Plugins that add only records nothing else uses. [{"plugin", "keep": "", "records", "itm", "copies": {},
    "confidence": "high", "kind": "orphan", "orphans": [record keys]}], in load order. Reads what plugin_summary
    already collected (info["uses"] ...): no plugin is read again.
    "pending": the plugins found redundant (not turned off yet) that use its records: it is unused only if all of them
    are turned off, so --redundant turns it off after the answers, and not when one stays on.
    `kept`: a list, when given, that gets the orphans that are not offered because something protects them
    ({"plugin", ..., "kept": why}): one another plugin needs as a master, one an MWSE Lua mod names, or one you
    chose to keep. A master and this tool's own plugins are never orphans at all, so they are not listed. They stay on.
    `lua_ids`: string literals in MWSE Lua code (lua_mentions): a record whose id Lua names is used."""
    generated = _generated_plugins(blocked)
    live = [x for x in low if x not in gone and x not in generated]
    # plugins found redundant but not turned off yet: the user may answer keep, or nobody is asked. What only they
    # use is not unused for certain, so it is recorded in "pending" and the caller turns the orphan off only
    # when every one of them really goes.
    pool = [x for x in low if x in gone and x not in generated]
    protected = {}

    def shape(l, gone=gone):
        """(itm, [new keys]) when everything l has is ITM, an identical copy, or new (of a type followed here)."""
        own = recs[l]
        if not own or "uses" not in info[l] or l in generated:
            return None                                # ours: never a candidate, and not among the versions
        # every active dependent protects it: an exact or covered candidate in `gone` may still stay on (asked,
        # skipped, kept both), and orphans are turned off without asking
        if why_not(l, frozenset()):
            protected[l] = why_not(l, frozenset())
        elif frozenset((l, ORPHAN_PARTNER)) in keep_both:
            protected[l] = "you chose to keep it (remembered in " + REDUNDANT_RECORD + ")"
        itm, new = 0, []
        for k, d in own.items():
            vs = [x for x in versions[k] if x not in gone and x not in generated]
            if vs == [l]:
                if k[0] not in ORPHAN_TAGS:
                    return None
                new.append(k)
                continue
            i = vs.index(l)
            if i > 0 and recs[vs[i - 1]][k] == d:
                itm += 1                                   # ITM: the same as the version before it
            elif i < len(vs) - 1 and any(recs[x][k] == d for x in vs if x != l):
                itm += 1                                   # an identical copy that is not the winner
            else:
                return None                                # its own version of something, or a winner
        return (itm, new) if new else None

    cand = {}
    for l in low:
        if l in gone:
            continue
        r = shape(l)
        if r:
            cand[l] = r
    if not cand:
        return []
    want = {k[1] for _itm, new in cand.values() for k in new if isinstance(k[1], str)}
    used_by = defaultdict(set)                   # id -> the plugins that name it (this tool's own don't count)
    for x in live:
        inf = info[x]
        if "uses" not in inf:
            continue
        for ids in inf["uses"].values():
            for i in ids & want:
                used_by[i].add(x)
        for i in inf["cell_uses"] & want:
            used_by[i].add(x)
    topics = defaultdict(set)                    # topic -> plugins with dialogue under it
    for x in live:
        for t in info[x].get("topics", ()):
            topics[t].add(x)
    used_by_pool = defaultdict(set)              # the same, for the plugins that may still stay on
    topics_pool = defaultdict(set)
    for x in pool:
        inf = info[x]
        if "uses" not in inf:
            continue
        for ids in inf["uses"].values():
            for i in ids & want:
                used_by_pool[i].add(x)
        for i in inf["cell_uses"] & want:
            used_by_pool[i].add(x)
        for t in inf.get("topics", ()):
            topics_pool[t].add(x)

    def speaker_elsewhere(l, who):
        return any(x != l and ((tag, who) in recs[x]) for x in live for tag in ("NPC_", "CREA"))

    out, taken = [], set(gone)
    for l in sorted(cand, key=lambda x: pos[x]):
        if l not in protected:
            r = shape(l, taken)                        # again, without the orphans already chosen: of two that
            if not r:                                  # copy each other, one stays (P2)
                continue
            cand[l] = r
        itm, new = cand[l]
        lonely, pending = [], set()
        for k in new:
            if k[1] in lua_ids:
                break                                      # an MWSE Lua mod names it
            if k[0] == "DIAL":
                if topics.get(k[1], set()) - {l}:
                    break                                  # someone else has dialogue under this topic
                pending |= topics_pool.get(k[1], set()) - {l}
            elif k[0] == "INFO":
                who = info[l]["infos"].get(k, ("", ""))[1]
                if not who or speaker_elsewhere(l, who):
                    break                                  # no speaker named, or a speaker that exists
                pending |= {x for x in pool if x != l and any((tag, who) in recs[x] for tag in ("NPC_", "CREA"))}
            elif used_by.get(k[1], set()) - {l}:
                break
            else:
                pending |= used_by_pool.get(k[1], set()) - {l}
            lonely.append(k)
        else:
            e = {"plugin": l, "keep": "", "records": len(recs[l]), "itm": itm, "copies": {},
                 "confidence": "high", "kind": "orphan", "orphans": lonely, "pending": sorted(pending)}
            if l in protected:
                if kept is not None:
                    kept.append(dict(e, kept=protected[l]))
            else:
                out.append(e)
                taken.add(l)
    out.sort(key=lambda e: pos[e["plugin"]])
    if kept is not None:
        kept.sort(key=lambda e: pos[e["plugin"]])
    return out


def _record_index(path):
    """{key: (start, end) of the record body} of one plugin (record_id keys, as plugin_summary's)."""
    out = {}
    for off, tag, _flags, body in iter_records(read_plugin_bytes(path)):
        if tag in ("TES3", "LTEX"):
            continue
        rid = record_id(tag, body)
        if rid is None:
            continue
        if rid[0] != tag:
            rid = (tag,) + tuple(rid[1:])
        out[rid] = (off + 16, off + 16 + len(body))
    return out


def _changed_fields(body, parent):
    """The subrecords a version changes from the one it was made against; None when one it changes occurs more
    than once in a record (an inventory, a spell list: merged entry by entry, so never "overridden")."""
    def fields(b):
        f = defaultdict(list)
        for n, d in iter_subs(b):
            f[n].append(bytes(d))
        return f
    a, p = fields(body), fields(parent)
    out = {n for n in a.keys() | p.keys() if a.get(n) != p.get(n)}
    if any(len(a.get(n, ())) > 1 or len(p.get(n, ())) > 1 for n in out):
        return None
    return out


def find_superseded(paths, low, recs, info, versions, gone, why_not, pos, keep_both=(), original_sizes=None,
                    sizes=None):
    """Plugins later plugins replace: [{"plugin", "keep", "records", "itm": 0, "copies": {winner: records},
    "confidence": "high" (only when it has no effect: "medium" for an older build that still wins records or still
    changes a field the later plugin leaves alone), "kind": "superseded", "older": bool,
    "left": [keys it still wins]}], latest first.
      no effect (older False) - it only changes its masters' objects (one adding objects another plugin adds
              too is two versions of one mod: a choice, never this), and every record of it is won by later plugins
              that change every field it changes
              (compared, as the Multipatch does, with the version it was made against: the last one among its
              masters), so neither the game nor the Multipatch keeps anything of it.
      older (True) - one later plugin has at least SUPERSEDED_SHARE of its records, it still wins at most
              SUPERSEDED_LEFT of them, and that plugin was saved with newer versions of the masters they share
              (for every shared master this one's size differs from the installed file, the other's is closer):
              an older build of the same work (Price Balance for Tamriel 1.2, made for Tamriel_Data 10, under
              Price Balance TR 2.0). What it still wins is lost with it, and listed. Being older is never enough to
              turn it off unasked: it must also have no effect (the no-effect test above, field by field), or its
              changes the later plugin leaves alone would be lost.
    A plugin with a record merged entry by entry (ENTRY_MERGED), a master, or one why_not protects never is.
    original_sizes: {plugin lower: {master lower: size}} kept from before a size sync rewrote its header."""
    original_sizes, sizes = original_sizes or {}, sizes or {}
    out, cache, index, closures = [], {}, {}, {}

    def made_for(l, m):
        return (original_sizes.get(l) or {}).get(m) or info[l].get("master_sizes", {}).get(m)

    def newer(b, a):
        found = False
        for m in {x.lower() for x in info[a]["masters"]} & {x.lower() for x in info[b]["masters"]}:
            inst, sa, sb = sizes.get(m), made_for(a, m), made_for(b, m)
            if not (inst and sa and sb) or sa == inst:
                continue
            if abs(inst - sb) >= abs(inst - sa):
                return False
            found = True
        return found

    def closure(l):
        if l in closures:
            return closures[l]
        seen, stack = closures.setdefault(l, set()), [x.lower() for x in info[l]["masters"]]
        while stack:
            x = stack.pop()
            if x not in seen and x in info:
                seen.add(x)
                stack += [y.lower() for y in info[x]["masters"]]
        return seen

    def body(x, keys):
        # each file is indexed once: reading a master (Morrowind.esm) again per record took hours on a big list
        got = cache.setdefault(x, {})
        miss = [k for k in keys if k not in got]
        if miss:
            idx = index.get(x)
            if idx is None:
                idx = index[x] = _record_index(paths[x])
            for k in miss:
                got[k] = None
            wanted = [(k, idx[k]) for k in miss if k in idx]
            if wanted:                                 # read only those records, by offset: never the whole file again
                with open(paths[x], "rb") as fh:
                    for k, (a, b) in wanted:
                        fh.seek(a)
                        got[k] = fh.read(b - a)
        return got

    def parent_in(k, x, before):
        """The version of k that x was made against: the last one, loading before `before`, among its masters."""
        deps = closure(x)
        vs = versions[k]
        return next((y for y in reversed(vs[:vs.index(before)]) if y in deps), None)

    def no_effect(l, winner):
        """Every record of l changes an object of its masters, and every field it changes is changed again by the
        plugin that wins the record."""
        plan, need = {}, defaultdict(set)
        for k, w in winner.items():
            p = parent_in(k, l, l)
            if p is None:
                return False                           # an object it adds: two versions of one mod, a choice
            wp = parent_in(k, w, w)
            plan[k] = (p, w, wp)
            for x in (p, w, wp):
                if x:
                    need[x].add(k)
        for x, keys in need.items():                   # one read per file, not one per record
            body(x, keys)
        mine = body(l, winner)
        for k, (p, w, wp) in plan.items():
            pb, wb = cache[p][k], cache[w][k]
            if mine.get(k) is None or pb is None or wb is None:
                return False
            ca = _changed_fields(mine[k], pb)
            cw = _changed_fields(wb, cache[wp][k]) if wp else {n for n, _d in iter_subs(wb)}
            if ca is None or cw is None or not ca <= cw:
                return False
        return True

    for l in sorted(low, key=lambda x: -pos[x]):
        own = recs[l]
        if l in gone or is_master_file(l) or len(own) < REDUNDANT_VARIANT_MIN or why_not(l, gone):
            continue
        merged = [k for k in own if k[0] in ENTRY_MERGED]
        if merged and (any(k[0] != "CELL" for k in merged)
                       or any(b is None or first_sub(b, b"FRMR") is not None
                              for b in (body(l, merged)[k] for k in merged))):
            continue
        winner, left = {}, []
        for k in own:
            later = [x for x in versions[k] if x not in gone and pos[x] > pos[l]]
            if later:
                winner[k] = later[-1]
            else:
                left.append(k)
        if not winner:
            continue
        top = Counter(winner.values())
        has = Counter(x for k in winner for x in set(versions[k]) if x not in gone and pos[x] > pos[l])
        keep, n = max(has.items(), key=lambda kv: (kv[1], top.get(kv[0], 0), pos[kv[0]]))
        if any(frozenset((l, x)) in keep_both for x in set(top) | {keep}):
            continue
        older = n >= SUPERSEDED_SHARE * len(own) and len(left) <= SUPERSEDED_LEFT * len(own) and newer(keep, l)
        # no effect: nothing it still wins, and every field it changes is changed again by the plugin that wins it
        sure = not left and no_effect(l, winner)
        if not older and not sure:
            continue
        if not older:
            keep = max(top.items(), key=lambda kv: (kv[1], pos[kv[0]]))[0]
        out.append({"plugin": l, "keep": keep, "records": len(own), "itm": 0, "copies": dict(top), "shared": n,
                    # an older build is sure only when it has no effect either. Otherwise it still changes something
                    # the later plugin leaves alone (field by field, the Multipatch would merge it): asked, never
                    # turned off unasked
                    "confidence": "high" if sure else "medium", "kind": "superseded", "older": older,
                    "left": sorted(left)})
        gone.add(l)
    return out


def find_redundant(plugins, needed=(), lua=(), keep_both=(), no_candidates=(), soft_masters=(), lua_ids=(),
                   original_sizes=None):
    """Plugins in `plugins` ([(name, path)], load order) that do the same job as another one:
      exact - every record it has is either identical to the version before it (ITM) or identical to
              another active plugin's copy, and taking it out changes no record's winner: nothing of it is
              lost, and nothing it overrides changes. Found one at a time (two copies of each other: only
              one of them is redundant), the smaller first, so a combined plugin outlives its modular pieces.
      covered - the same, but its records are copies spread over two or more other plugins (the pieces of a
              combined mod; no single plugin holds them all). Every record must be ITM or byte-identical to the
              same record in another active plugin: one record of its own or one that differs keeps it.
              Both are high confidence.
      variant - two plugins that share most of their records, most of them identical, and look like two
              versions of one mod (same description, or the same name up to an edit word): alternatives
              where one is normally picked. Never turned off without asking. Not when each has cells of its
              own (Animated Morrowind - Danae's Edits: Vv for Vvardenfell, TR for the mainland, sharing the
              objects they place): those are two halves.
    Plugins other active plugins need as masters, that MWSE Lua asks for, or in `no_candidates` (this
    tool's patches and merges) are never candidates. A master in `soft_masters` ({(plugin, master)}, lowercase:
    the masters --sort added from content rules, which no reference of the plugin uses) doesn't count: the
    plugin loads without it, and the tool takes such a master out again when it is turned off.
      orphan - every record is ITM / an identical copy, or new and used by nothing in the active plugins
               (ORPHAN_TAGS says what "used" means per type): a patch for a mod that isn't there. Never a master,
               never this tool's own plugin (those, in no_candidates, also never count as users).
      superseded - later plugins replace it: nothing of it is left in the game, or it is an older build of a
              later plugin's work (find_superseded). `original_sizes` ({plugin: {master: size}}, lowercase) are the
              master sizes headers had before a size sync, for telling the older build.
    Returns {"exact": [...], "covered": [...], "superseded": [...], "orphan": [...], "variant": [...],
    "info": {...}}."""
    names = [n for n, _p in plugins]
    low = [n.lower() for n in names]
    pos = {l: i for i, l in enumerate(low)}
    recs, info, unreadable = {}, {}, []
    for n, p in plugins:
        try:
            # masters load before every .esp, so they can't name an .esp's records: only plugins that can are read
            # for what they use (the big masters are most of the data and are skipped)
            recs[n.lower()], info[n.lower()] = plugin_summary(p, uses=not is_master_file(n))
        except (OSError, FormatError):
            try:
                masters = read_checked_masters(p)      # its masters still need protecting
            except (OSError, FormatError):
                masters = None
                unreadable.append(n)
            recs[n.lower()], info[n.lower()] = {}, {"author": "", "desc": "", "masters": masters or [],
                                                    "counts": Counter()}
    generated = _generated_plugins(no_candidates)      # ours: never a version, a kept partner or a dependent
    versions = defaultdict(list)                       # key -> [plugin] in load order
    for l in low:
        if l in generated:
            continue
        for k in recs[l]:
            versions[k].append(l)
    dependents = defaultdict(list)
    for l in low:
        if l in generated:
            continue
        for mname in info[l]["masters"]:
            if mname.lower() in pos:
                dependents[mname.lower()].append(l)
    soft = {(a.lower(), b.lower()) for a, b in soft_masters}
    hard_dependents = {mm: [d for d in ds if (d, mm) not in soft] for mm, ds in dependents.items()}
    needed = {x.lower() for x in needed}
    lua = {x.lower() for x in lua}
    blocked = {x.lower() for x in no_candidates} | generated

    def why_not(l, gone):
        if is_master_file(l):
            return "a master (.esm) is never turned off"
        if unreadable:
            return f"{names[pos[unreadable[0].lower()]]} can't be read, so what needs it as a master is unknown"
        if l in blocked:
            return "this tool's own plugin"
        if l in needed or [d for d in hard_dependents.get(l, []) if d not in gone]:
            return "other active plugins need it as a master"
        if l in lua:
            return "an MWSE Lua mod asks for it by name"
        return None

    def exact_check(l, gone):
        """(itm, {other plugin: identical copies of its non-ITM records}, {plugin: its ITM records that repeat
        that plugin's version}) when l is redundant, else None."""
        own = recs[l]
        if not own:
            return None
        itm, copies, prevs = 0, Counter(), Counter()
        for k, d in own.items():
            vs = [x for x in versions[k] if x not in gone]
            i = vs.index(l)
            if i > 0 and recs[vs[i - 1]][k] == d:
                itm += 1
                prevs[vs[i - 1]] += 1
                continue
            same = [x for x in vs if x != l and recs[x][k] == d]
            if not same:
                return None                            # something only it has (or its own version of it)
            if i == len(vs) - 1:
                return None                            # it wins this record; without it another version would
            for x in same:
                copies[x] += 1
        return itm, copies, prevs

    def classify(l, gone):
        """(phase, entry) for a redundant plugin: phase 0 all ITM, 1 one plugin holds all its other records,
        2 its records are spread over several plugins (phase only orders the work; "covered" is a kind of
        its own: no one plugin holds all its records); None when it isn't redundant."""
        r = exact_check(l, gone)
        if r is None:
            return None
        itm, copies, prevs = r
        nonitm = len(recs[l]) - itm
        # every plugin whose version of its records it repeats or copies (not counting a master's): covered when
        # no one of them holds all of them
        cover = Counter(copies)
        for x, n in prevs.items():
            if not is_master_file(x):
                cover[x] += n
        spread = len(cover) >= 2 and max(cover.values()) < len(recs[l])
        if copies:
            # the plugin holding most of them; of equals the bigger (the combined one), then the later-loading
            keep, n = max(copies.items(), key=lambda kv: (kv[1], not is_master_file(kv[0]), len(recs[kv[0]]),
                                                          pos[kv[0]]))
            phase = 1 if n == nonitm else 2
        else:                                          # all ITM: the plugin whose versions it repeats most
            prev = Counter()
            for k in recs[l]:
                vs = [x for x in versions[k] if x not in gone]
                prev[vs[vs.index(l) - 1]] += 1
            keep, _n = max(prev.items(), key=lambda kv: (kv[1], pos[kv[0]]))
            phase = 0
        if spread:
            keep, _n = max(cover.items(), key=lambda kv: (kv[1], len(recs[kv[0]]), pos[kv[0]]))
            return phase, {"plugin": l, "keep": keep, "records": len(recs[l]), "itm": itm, "copies": dict(cover),
                           "confidence": "high", "kind": "covered"}
        return phase, {"plugin": l, "keep": keep, "records": len(recs[l]), "itm": itm, "copies": dict(copies),
                       "confidence": "high", "kind": "exact"}

    def holds(big, small):
        """big has every record of small, byte for byte, and more that is real content (not a record a master
        already has just so: that is dirty data, not a combined mod)."""
        if len(recs[big]) <= len(recs[small]) or any(recs[big].get(k) != d for k, d in recs[small].items()):
            return False
        return any(not any(is_master_file(x) and recs[x][k] == recs[big][k] for x in versions[k])
                   for k in recs[big] if k not in recs[small])

    # one at a time, surest first (all-ITM, then contained in one plugin, then spread out); smaller first, then
    # later-loading, within each. A plugin holding every record of another candidate (a combined plugin, whose
    # pieces load before it and so are "identical to the version before") waits until its pieces are decided:
    # the pieces go and the combined plugin, now with records of its own, stays.
    exact, covered, gone, master_itm, master_done = [], [], set(), [], set()
    order = sorted((l for l in low if not why_not(l, set())), key=lambda l: (len(recs[l]), -pos[l]))
    while True:
        best = None
        found = []
        for l in order:
            if l in gone or l in master_done or why_not(l, gone):
                continue
            c = classify(l, gone)
            if c is not None:
                found.append((l, c))
        for l, c in found:
            if any(x != l and holds(l, x) for x, _c in found):
                continue
            # a plugin restating one that loads before it (an add-on's copy) goes before one whose content a
            # later plugin carries (the later one may be the add-on)
            rank = (c[0], pos[c[1]["keep"]] > pos[l])
            if best is None or rank < best[0]:
                best = (rank, c[1])
        if best is None:
            break
        e = best[1]
        if is_master_file(e["keep"]):
            master_done.add(e["plugin"])          # stays on: still counts for the other plugins
            # only identical to a master's records (ITM): dirty data for --clean, not a plugin doubling another
            # plugin. Never paired with the master, which is never turned off either way.
            master_itm.append(e)
            continue
        if any(frozenset((e["plugin"], x)) in keep_both for x in [e["keep"]] + list(e["copies"])):
            master_done.add(e["plugin"])          # answered "keep both": it stays on, so it is no more "gone" than a master
            continue
        gone.add(e["plugin"])
        (covered if e["kind"] == "covered" else exact).append(e)

    sizes = {}
    for n, p in plugins:
        try:
            sizes[n.lower()] = os.path.getsize(p)
        except OSError:
            pass
    superseded = [] if unreadable else find_superseded(
        {n.lower(): p for n, p in plugins}, [l for l in low if l not in generated], recs, info, versions, gone,
        why_not, pos, keep_both, original_sizes, sizes)
    orphan_kept = []
    orphan = find_orphans(low, recs, info, versions, gone, blocked, why_not, pos, keep_both, orphan_kept,
                          lua_ids={x.lower() for x in lua_ids})

    # alternative versions of one mod
    co = Counter()
    for k, vs in versions.items():
        vs = [x for x in vs if x not in gone]
        if 1 < len(vs) <= REDUNDANT_MAX_VERSIONS:
            for i in range(len(vs)):
                for j in range(i + 1, len(vs)):
                    co[(vs[i], vs[j])] += 1
    variant = []
    for (a, b), shared in co.items():
        small = min(len(recs[a]), len(recs[b]))
        if shared < REDUNDANT_VARIANT_MIN or shared < REDUNDANT_VARIANT_SHARE * small:
            continue
        if frozenset((a, b)) in keep_both:
            continue
        ma = {x.lower() for x in info[a]["masters"]}
        mb = {x.lower() for x in info[b]["masters"]}
        if a in mb or b in ma:                          # a patch for the other, not another version of it
            continue
        same = sum(1 for k in recs[a] if k in recs[b] and recs[a][k] == recs[b][k])
        if same < REDUNDANT_VARIANT_SAME * shared:
            continue
        da, db = " ".join(info[a]["desc"].split()), " ".join(info[b]["desc"].split())
        if not ((da and da == db) or _same_mod_name(names[pos[a]], names[pos[b]])):
            continue
        own_cells = [sum(1 for k in recs[x] if k[0] == "CELL" and k not in recs[y]) for x, y in ((a, b), (b, a))]
        if min(own_cells) >= REDUNDANT_VARIANT_MIN:
            continue                                    # each places things in cells of its own: two halves
        later, other = (a, b) if pos[a] > pos[b] else (b, a)
        if da != db and PATCH_WORD_RE.search(names[pos[later]]) and not PATCH_WORD_RE.search(names[pos[other]]) \
                and not any(versions[k][0] == later for k in recs[later]):
            continue                                    # "X - Patch for Y" adding nothing of its own: a patch on top
        if is_master_file(a) or is_master_file(b):
            continue                                    # a master is never one of two versions to choose between
        variant.append({"a": a, "b": b, "shared": shared, "same": same,
                        "blocked": {x: why_not(x, gone) for x in (a, b) if why_not(x, gone)}})
    variant.sort(key=lambda v: -v["same"] / max(1, min(len(recs[v["a"]]), len(recs[v["b"]]))))
    return {"exact": exact, "covered": covered, "superseded": superseded, "orphan": orphan, "orphan_kept": orphan_kept, "variant": variant,
            "master_itm": master_itm, "recs": recs, "info": info,
            "versions": versions, "why_not": why_not,       # why_not(plugin, gone): why it may not be turned off, or None
            "dependents": dependents, "soft": soft, "pos": pos, "names": dict(zip(low, names)),
            "unreadable": unreadable}


PATCH_WORD_RE = re.compile(r"(?i)(?:^|[^a-z])(patch|fix(?:es|ed)?|compat\w*|add-?on|tweaks?)(?:$|[^a-z])")


def orphan_hint(res, l):
    """Supporting evidence only, for the explanation (never a reason to turn anything off): a name shaped
    "<mod> - Script Fix" says what the plugin patches; says whether a plugin of that name is active. "" when the
    name doesn't look like a patch."""
    name = res["names"][l]
    stem_, sep, rest = os.path.splitext(name)[0].partition(" - ")
    if not sep or not PATCH_WORD_RE.search(rest) or not stem_.strip():
        return ""
    norm = lambda x: re.sub(r"[^a-z0-9]", "", x.lower())
    want = norm(stem_)
    if len(want) < 5:
        return ""
    skip = {e["plugin"] for k in ("exact", "covered", "superseded", "orphan", "master_itm") for e in res.get(k, ())}   # not the parent mod
    for other, nm in res["names"].items():
        if other != l and other not in skip and want in norm(os.path.splitext(nm)[0]) \
                and not PATCH_WORD_RE.search(os.path.splitext(nm)[0]) and not nm.lower().endswith((".esm", ".omwgame")):
            return (f"Its name says it patches '{stem_.strip()}'; {nm} is active, but nothing uses the records "
                    f"this adds.")
    return f"Looks like a patch for '{stem_.strip()}', which isn't installed (no active plugin has that name)."


def _same_mod_name(a, b):
    """Two plugin names that are one mod's name plus different edit/variant words."""
    def stem(n):
        s = os.path.splitext(n)[0].lower()
        s = re.sub(r"[\s_\-\.]+", " ", s)
        return s.strip()
    sa, sb = stem(a), stem(b)
    k = 0
    while k < min(len(sa), len(sb)) and sa[k] == sb[k]:
        k += 1
    return k >= 8 and k >= 0.6 * min(len(sa), len(sb))


def describe_plugin(res, l, vroot=None, paths=None):
    """Lines that say what one plugin is and does."""
    inf, recs, versions = res["info"][l], res["recs"][l], res["versions"]
    new = sum(1 for k in recs if versions[k][0] == l)
    wins = sum(1 for k in recs if versions[k][-1] == l)
    name = res["names"][l]
    mod = vortex_mod_name(paths[l], vroot) if paths and vroot else ""
    desc = " ".join(inf["desc"].split())
    out = [f"{name}  (#{res['pos'][l] + 1} in the load order" + (f"; Vortex mod: {mod}" if mod else "") + ")"]
    if desc or inf["author"]:
        out.append(f"    {(desc[:200] + ('...' if len(desc) > 200 else '')) or '(no description)'}"
                   + (f"  [by {inf['author']}]" if inf["author"] else ""))
    out.append(f"    {len(recs)} records ({_type_text(inf['counts'])}): {new} new, {len(recs) - new} change "
               f"earlier plugins' records; its version wins {wins}")
    deps = res["dependents"].get(l, [])
    soft = res.get("soft", set())
    if deps:
        out.append("    needed as a master by: " + ", ".join(res["names"][d] + (" (added by --sort; taken out again "
                                                                              "if this goes)" if (d, l) in soft else "")
                                                             for d in deps[:4])
                   + (f" and {len(deps) - 4} more" if len(deps) > 4 else ""))
    return out


def describe_overlap(res, a, b):
    ra, rb = res["recs"][a], res["recs"][b]
    shared = [k for k in ra if k in rb]
    same = [k for k in shared if ra[k] == rb[k]]
    differ = [k for k in shared if ra[k] != rb[k]]
    only_a = [k for k in ra if k not in rb]
    only_b = [k for k in rb if k not in ra]
    na, nb = res["names"][a], res["names"][b]
    pct = lambda x, n: f"{100 * x / n:.0f}%" if n else "-"
    out = [f"    shared records: {len(shared)} ({pct(len(shared), len(ra))} of {na}, {pct(len(shared), len(rb))} "
           f"of {nb}); identical: {len(same)}; different: {len(differ)}"]
    if differ:
        later = a if res["pos"][a] > res["pos"][b] else b
        out.append(f"    different ({_type_text(Counter(k[0] for k in differ))}), e.g. "
                   + ", ".join(_id_text(k) for k in differ[:4]) + f"; {res['names'][later]} loads later, so its "
                   f"version of these is the one used")
    for who, only in ((na, only_a), (nb, only_b)):
        out.append(f"    only in {who}: {len(only)}" + (f" ({_type_text(Counter(k[0] for k in only))}), e.g. "
                                                     + ", ".join(_id_text(k) for k in only[:4]) if only else ""))
    return out
