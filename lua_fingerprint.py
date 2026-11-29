# -*- coding: utf-8 -*-
"""On-the-fly Lua similarity fingerprints for MWSE (and similar) mods.

Functions are normalized (comments and whitespace stripped, locals and
parameters canonicalized; globals, APIs, and event-name strings kept), then
stored as a short exact hash plus a 64-bit simhash for near matches. The cache
holds fingerprints only, never source, and reparses a file only when its size,
mtime, or content hash changes.
"""
from __future__ import annotations

import hashlib
import io
import os
import re
import sqlite3
import time
from collections import defaultdict
from pathlib import Path

CACHE_FILENAME = "lua_fingerprints.sqlite"
CACHE_VERSION = 1

# Events almost every MWSE mod registers; shared only these is not a finding.
COMMON_EVENTS = frozenset({
    "initialized", "modconfigready", "loaded", "load", "save", "saved",
    "enterframe", "simulate", "uiactivated", "uipreactivated",
})
# Hooks where two mods doing the same work will visibly stack or clash.
STRONG_EVENTS = frozenset({
    "playitemsound", "addsound", "soundobjectplay", "menuenter", "menuexit",
    "damage", "damaged", "calchitchance", "attack", "attackstart", "attackhit",
    "journal", "equip", "unequipped", "equipped", "combatstart", "combatstarted",
    "calcbarterprice", "calcrepairprice", "calcspellprice", "calcspeechchance",
    "enchanteditemcreated", "potionbrewed", "skillraised", "cellchanged",
    "activate", "activationtargetchanged", "projectilehitactor", "collide",
    "collision", "musicselecttrack", "addtopic",
})
# Shared hooks that usually mean two mods are doing the same job, not just both being MWSE mods.
DISTINCTIVE_EVENTS = frozenset({
    "playitemsound", "addsound", "soundobjectplay", "calchitchance",
    "calcbarterprice", "calcrepairprice", "calcspellprice", "calcspeechchance",
    "musicselecttrack", "potionbrewed", "enchanteditemcreated",
})

MIN_NORM_LEN = 80
NEAR_HAMMING = 5
LIBRARY_MOD_COUNT = 3  # exact hash in this many mods is shared library code
EXACT_DIGEST_SIZE = 8  # 16 hex chars

LUA_KEYWORDS = frozenset({
    "and", "break", "do", "else", "elseif", "end", "false", "for", "function",
    "goto", "if", "in", "local", "nil", "not", "or", "repeat", "return",
    "then", "true", "until", "while",
})

_LONG_STR = re.compile(r"\[(=*)\[(.*?)\]\1\]", re.S)
_LINE_COMMENT = re.compile(r"--(?!\[=*\[).*$", re.M)
_TOKEN = re.compile(
    r"""
        (?P<ws>\s+)
      | (?P<name>[A-Za-z_][A-Za-z0-9_]*)
      | (?P<number>0[xX][0-9A-Fa-f]+|\d+(?:\.\d*)?(?:[eE][+-]?\d+)?|\.\d+(?:[eE][+-]?\d+)?)
      | (?P<string>(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'))
      | (?P<op>\.\.\.?|==|~=|<=|>=|::)
      | (?P<sym>.)
    """,
    re.X,
)
_EVENT_CALL = re.compile(
    r"""event\s*\.\s*register\s*\(\s*(?:\[\[(.*?)\]\]|['\"]([^'\"]+)['\"])\s*,\s*([^,)]+)(?:\s*,\s*(\{.*?\}))?\s*\)""",
    re.S | re.I,
)
_EVENT_TABLE = re.compile(
    r"""event\s*\.\s*register\s*\{(.*?)\}\s*\)?""",
    re.S | re.I,
)
_EVENT_FIELD = re.compile(
    r"""(?:^|,|\s)event\s*=\s*(?:\[\[(.*?)\]\]|['\"]([^'\"]+)['\"])""",
    re.I,
)
_FILTER_FIELD = re.compile(
    r"""(?:^|,|\s)filter\s*=\s*([^,}]+)""",
    re.I,
)


def user_cache_dir() -> Path | None:
    """%LOCALAPPDATA%\\MWManager when that environment variable is set."""
    base = os.environ.get("LOCALAPPDATA", "").strip()
    return Path(base) / "MWManager" if base else None


def cache_path(cache_dir: Path | None = None) -> Path:
    folder = Path(cache_dir) if cache_dir is not None else user_cache_dir()
    if folder is None:
        folder = Path(os.environ.get("TEMP") or os.environ.get("TMP") or ".") / "MWManager"
    return folder / CACHE_FILENAME


def _strip_comments_and_long_strings_to_placeholders(src: str):
    """Replace long strings with placeholders, drop comments. Return (text, strings)."""
    held = []

    def hold_long(m):
        held.append("[[" + m.group(2) + "]]")
        return " __S%d__ " % (len(held) - 1)

    text = _LONG_STR.sub(hold_long, src)
    # line comments after long strings are removed; do not strip inside placeholders
    text = _LINE_COMMENT.sub("", text)
    return text, held


def tokenize(src: str):
    """Yield (kind, value) for Lua source that already had comments stripped."""
    text, held = _strip_comments_and_long_strings_to_placeholders(src)
    # restore long strings as string tokens via placeholders later
    tokens = []
    for m in _TOKEN.finditer(text):
        kind = m.lastgroup
        value = m.group(kind)
        if kind == "ws":
            continue
        if kind == "name" and value.startswith("__S") and value.endswith("__"):
            try:
                idx = int(value[3:-2])
                tokens.append(("string", held[idx]))
                continue
            except (ValueError, IndexError):
                pass
        tokens.append((kind, value))
    return tokens


def _is_local_decl(tokens, i):
    return i > 0 and tokens[i - 1][0] == "name" and tokens[i - 1][1] == "local"


def canonicalize(src: str, params=None) -> str:
    """Normalized function text: locals/params become _lN; globals and strings stay."""
    tokens = tokenize(src)
    aliases = {}
    order = []

    def bind(name):
        if name in LUA_KEYWORDS or name in aliases:
            return
        aliases[name] = "_l%d" % (len(order) + 1)
        order.append(name)

    for name in params or []:
        if name and name != "...":
            bind(name)

    i = 0
    while i < len(tokens):
        kind, value = tokens[i]
        if kind == "name" and value == "local":
            j = i + 1
            # local function name
            if j < len(tokens) and tokens[j] == ("name", "function"):
                j += 1
                if j < len(tokens) and tokens[j][0] == "name":
                    bind(tokens[j][1])
            else:
                while j < len(tokens):
                    k, v = tokens[j]
                    if k == "name" and v not in LUA_KEYWORDS:
                        bind(v)
                    elif k == "sym" and v in {",", " "}:
                        pass
                    elif k == "op" and v == "...":
                        pass
                    elif k == "sym" and v == "=":
                        break
                    else:
                        break
                    j += 1
        elif kind == "name" and value == "function":
            # function name(params) or name:method(params)
            j = i + 1
            if j < len(tokens) and tokens[j][0] == "name":
                # Don't bind the function's own global-style name; only params.
                j += 1
                if j < len(tokens) and tokens[j][0] == "sym" and tokens[j][1] in {".", ":"}:
                    j += 2
            if j < len(tokens) and tokens[j] == ("sym", "("):
                j += 1
                while j < len(tokens) and tokens[j] != ("sym", ")"):
                    if tokens[j][0] == "name" and tokens[j][1] != "...":
                        bind(tokens[j][1])
                    j += 1
        i += 1

    out = []
    prev_word = False
    brace = 0
    prev_sym = None
    for index, (kind, value) in enumerate(tokens):
        nxt = tokens[index + 1] if index + 1 < len(tokens) else None
        field_key = (
            brace > 0 and kind == "name" and nxt == ("sym", "=")
            and prev_sym in ("{", ",")
        )
        if kind == "name":
            piece = value if field_key else aliases.get(value, value)
            if prev_word:
                out.append(" ")
            out.append(piece)
            prev_word = True
        elif kind == "number":
            if prev_word:
                out.append(" ")
            out.append(value)
            prev_word = True
        elif kind == "string":
            if prev_word:
                out.append(" ")
            out.append(value)
            prev_word = True
        else:
            out.append(value)
            prev_word = False
            if kind == "sym" and value == "{":
                brace += 1
            elif kind == "sym" and value == "}":
                brace = max(0, brace - 1)
        if kind in {"sym", "op"}:
            prev_sym = value
        elif kind != "ws":
            prev_sym = None
    return "".join(out)


def exact_hash(normalized: str) -> str:
    return hashlib.blake2b(normalized.encode("utf-8", "replace"), digest_size=EXACT_DIGEST_SIZE).hexdigest()


def simhash64(normalized: str, k: int = 3) -> int:
    tokens = [value if kind == "string" else value for kind, value in tokenize(normalized)]
    if not tokens:
        tokens = [normalized] if normalized else [""]
    grams = []
    if len(tokens) < k:
        grams.append("\x1f".join(tokens))
    else:
        for i in range(len(tokens) - k + 1):
            grams.append("\x1f".join(tokens[i:i + k]))
    vector = [0] * 64
    for gram in grams:
        h = int.from_bytes(hashlib.blake2b(gram.encode("utf-8", "replace"), digest_size=8).digest(), "little")
        for bit in range(64):
            vector[bit] += 1 if (h >> bit) & 1 else -1
    value = 0
    for bit in range(64):
        if vector[bit] > 0:
            value |= 1 << bit
    return value


def hamming64(a: int, b: int) -> int:
    return bin((a ^ b) & ((1 << 64) - 1)).count("1")


def mask_structure(src: str) -> str:
    """Same-length mask: comments and string literals become spaces so indices still match src."""
    chars = list(src)
    n = len(chars)
    i = 0
    while i < n:
        if chars[i] == "[":
            j = i + 1
            eqs = 0
            while j < n and chars[j] == "=":
                eqs += 1
                j += 1
            if j < n and chars[j] == "[":
                closer = "]" + ("=" * eqs) + "]"
                found = src.find(closer, j + 1)
                if found != -1:
                    for pos in range(i, found + len(closer)):
                        chars[pos] = " "
                    i = found + len(closer)
                    continue
        if chars[i] in {'"', "'"}:
            quote = chars[i]
            chars[i] = " "
            i += 1
            while i < n:
                if chars[i] == "\\":
                    chars[i] = " "
                    if i + 1 < n:
                        chars[i + 1] = " "
                    i += 2
                    continue
                done = chars[i] == quote
                chars[i] = " "
                i += 1
                if done:
                    break
            continue
        if chars[i] == "-" and i + 1 < n and chars[i + 1] == "-":
            if i + 2 < n and chars[i + 2] == "[":
                j = i + 2
                k = j + 1
                eqs = 0
                while k < n and chars[k] == "=":
                    eqs += 1
                    k += 1
                if k < n and chars[k] == "[":
                    closer = "]" + ("=" * eqs) + "]"
                    found = src.find(closer, k + 1)
                    if found != -1:
                        for pos in range(i, found + len(closer)):
                            chars[pos] = " "
                        i = found + len(closer)
                        continue
            while i < n and chars[i] != "\n":
                chars[i] = " "
                i += 1
            continue
        i += 1
    return "".join(chars)


def iter_functions(src: str):
    """Yield (name, params, body, start) for function ... end blocks."""
    mask = mask_structure(src)
    start_re = re.compile(r"\bfunction\b\s*([A-Za-z_][\w.:]*)?\s*\(([^)]*)\)", re.I)
    tokens = [(m.start(), "fn", m) for m in start_re.finditer(mask)]
    for m in re.finditer(r"\b(if|for|while)\b", mask, re.I):
        tokens.append((m.start(), "block", m))
    for m in re.finditer(r"\bend\b", mask, re.I):
        tokens.append((m.start(), "end", m))
    tokens.sort()
    stack = []
    for _pos, kind, m in tokens:
        if kind in {"fn", "block"}:
            stack.append((kind, m))
        elif stack:
            kind_open, start = stack.pop()
            if kind_open != "fn":
                continue
            name = start.group(1) or ""
            params = [p.strip() for p in start.group(2).split(",") if p.strip() and p.strip() != "..."]
            body = src[start.end():m.start()]
            yield name, params, body, start.start()


def extract_events(src: str) -> list[dict]:
    """Registered events and any filter expression, from event.register calls."""
    found = []
    for m in _EVENT_CALL.finditer(src):
        name = (m.group(1) or m.group(2) or "").strip()
        if not name:
            continue
        filt = ""
        if m.group(4):
            fm = _FILTER_FIELD.search(m.group(4))
            if fm:
                filt = re.sub(r"\s+", " ", fm.group(1).strip())
        found.append({"event": name, "filter": filt})
    for m in _EVENT_TABLE.finditer(src):
        body = m.group(1)
        em = _EVENT_FIELD.search(body)
        if not em:
            continue
        name = (em.group(1) or em.group(2) or "").strip()
        if not name:
            continue
        filt = ""
        fm = _FILTER_FIELD.search(body)
        if fm:
            filt = re.sub(r"\s+", " ", fm.group(1).strip())
        found.append({"event": name, "filter": filt})
    # dedupe
    seen = set()
    unique = []
    for item in found:
        key = (item["event"].casefold(), item["filter"])
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
    return unique


def fingerprint_source(src: str, relpath: str = "") -> dict:
    """Fingerprints for one Lua file. Source is not stored."""
    events = extract_events(src)
    functions = []
    for name, params, body, start in iter_functions(src):
        if len(body) < 40:
            continue
        normalized = canonicalize(body, params)
        if len(normalized) < 40:
            continue
        functions.append({
            "name": name or "(anonymous)",
            "nlen": len(normalized),
            "exact": exact_hash(normalized),
            "simhash": simhash64(normalized),
        })
    return {"events": events, "functions": functions, "relpath": relpath}


def _file_sha256(path: Path, buf: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(buf)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def discover_mod_roots(mwse_root: Path) -> list[tuple[str, Path, str]]:
    """(mod_key, root, kind) for mods/, plus MWSE core and lib."""
    found = []
    root = Path(mwse_root)
    for kind, folder in (("core", root / "core"), ("lib", root / "lib")):
        if folder.is_dir():
            found.append(("MWSE/" + kind, folder, kind))
    mods = root / "mods"
    if not mods.is_dir():
        # a bare tree of lua files
        if root.is_dir():
            found.append((root.name, root, "mod"))
        return found
    mains = []
    for dirpath, dirnames, filenames in os.walk(mods, followlinks=False):
        dirnames[:] = [d for d in dirnames if d.casefold() not in {"off", "backups", "logs", ".git", ".vscode"}]
        rel_parts = Path(dirpath).relative_to(mods).parts
        if len(rel_parts) > 3:
            dirnames.clear()
            continue
        names = {f.casefold() for f in filenames}
        if "main.lua" in names or "mwse-metadata.toml" in names:
            rel = Path(dirpath).relative_to(mods).as_posix()
            mains.append((rel, Path(dirpath)))
    if not mains:
        for child in sorted(mods.iterdir(), key=lambda p: p.name.casefold()):
            if child.is_dir() and not child.name.startswith("."):
                mains.append((child.name, child))
    # longest root wins later
    for rel, path in mains:
        found.append((rel, path, "mod"))
    return found


def _assign_mod(rel_posix: str, roots: list[tuple[str, Path, str]], mods_root: Path):
    best = None
    best_len = -1
    for key, root, kind in roots:
        if kind in {"core", "lib"}:
            continue
        try:
            prefix = root.relative_to(mods_root).as_posix()
        except ValueError:
            continue
        if rel_posix == prefix or rel_posix.startswith(prefix + "/"):
            if len(prefix) > best_len:
                best, best_len = (key, kind), len(prefix)
    return best


class FingerprintCache:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(self.path))
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.execute(
            """CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)"""
        )
        self.db.execute(
            """CREATE TABLE IF NOT EXISTS files (
                tree TEXT NOT NULL,
                relpath TEXT NOT NULL,
                size INTEGER NOT NULL,
                mtime_ns INTEGER NOT NULL,
                sha256 TEXT NOT NULL,
                payload TEXT NOT NULL,
                PRIMARY KEY (tree, relpath)
            )"""
        )
        self.db.execute("INSERT OR IGNORE INTO meta(key,value) VALUES ('version', ?)", (str(CACHE_VERSION),))
        self.db.commit()

    def get(self, tree: str, relpath: str, size: int, mtime_ns: int):
        row = self.db.execute(
            "SELECT sha256, payload FROM files WHERE tree=? AND relpath=? AND size=? AND mtime_ns=?",
            (tree, relpath, size, mtime_ns),
        ).fetchone()
        return row  # (sha256, payload) or None

    def put(self, tree: str, relpath: str, size: int, mtime_ns: int, sha256: str, payload: str) -> None:
        self.db.execute(
            """INSERT OR REPLACE INTO files(tree, relpath, size, mtime_ns, sha256, payload)
               VALUES (?,?,?,?,?,?)""",
            (tree, relpath, size, mtime_ns, sha256, payload),
        )

    def commit(self) -> None:
        self.db.commit()

    def stats(self) -> dict:
        self.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        self.db.commit()
        n_files = self.db.execute("SELECT COUNT(*) FROM files").fetchone()[0]
        size = self.path.stat().st_size if self.path.is_file() else 0
        return {"files": n_files, "bytes": size, "path": str(self.path)}

    def close(self) -> None:
        try:
            self.db.close()
        except Exception:
            pass


def _payload_dumps(data: dict) -> str:
    import json
    return json.dumps(data, separators=(",", ":"), ensure_ascii=True)


def _payload_loads(text: str) -> dict:
    import json
    return json.loads(text)


def scan_mwse_tree(mwse_root: Path, *, cache_dir: Path | None = None, tree_id: str | None = None, find: bool = True) -> dict:
    """Fingerprint every Lua file under an MWSE root. Read-only on the tree itself."""
    root = Path(mwse_root)
    tree = tree_id or "mwse"
    cache = FingerprintCache(cache_path(cache_dir))
    t0 = time.perf_counter()
    roots = discover_mod_roots(root)
    mods_root = root / "mods"
    records = []  # per file
    parsed = 0
    reused = 0
    skipped_core_files = 0
    lua_count = 0

    def consider(file_path: Path, mod_key: str, kind: str, rel: str):
        nonlocal parsed, reused, lua_count
        lua_count += 1
        try:
            st = file_path.stat()
        except OSError:
            return
        size, mtime_ns = st.st_size, getattr(st, "st_mtime_ns", int(st.st_mtime * 1e9))
        hit = cache.get(tree, rel, size, mtime_ns)
        content_hash = None
        data = None
        if hit:
            content_hash, payload = hit
            # size+mtime matched; still verify we have a payload. Content hash is
            # checked when mtime is stale: here we trust the row.
            data = _payload_loads(payload)
            reused += 1
        else:
            content_hash = _file_sha256(file_path)
            # maybe same content under a new mtime
            row = cache.db.execute(
                "SELECT payload FROM files WHERE tree=? AND relpath=? AND sha256=?",
                (tree, rel, content_hash),
            ).fetchone()
            if row:
                data = _payload_loads(row[0])
                reused += 1
            else:
                try:
                    src = file_path.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    return
                data = fingerprint_source(src, rel)
                parsed += 1
            cache.put(tree, rel, size, mtime_ns, content_hash, _payload_dumps({
                "events": data["events"], "functions": data["functions"],
            }))
        records.append({
            "mod": mod_key,
            "kind": kind,
            "relpath": rel,
            "events": data.get("events") or [],
            "functions": data.get("functions") or [],
        })

    # core / lib
    for key, folder, kind in roots:
        if kind not in {"core", "lib"}:
            continue
        for dirpath, dirnames, filenames in os.walk(folder, followlinks=False):
            dirnames[:] = [d for d in dirnames if not d.startswith(".")]
            for name in filenames:
                if not name.casefold().endswith(".lua"):
                    continue
                fp = Path(dirpath) / name
                rel = fp.relative_to(root).as_posix()
                consider(fp, key, kind, rel)
                skipped_core_files += 0

    # user mods
    if mods_root.is_dir():
        for dirpath, dirnames, filenames in os.walk(mods_root, followlinks=False):
            dirnames[:] = [d for d in dirnames if d.casefold() not in {"off", "backups", "logs", ".git", ".vscode"} and not d.startswith(".")]
            for name in filenames:
                if not name.casefold().endswith(".lua"):
                    continue
                fp = Path(dirpath) / name
                rel_from_mods = fp.relative_to(mods_root).as_posix()
                assigned = _assign_mod(rel_from_mods, roots, mods_root)
                if not assigned:
                    assigned = (rel_from_mods.split("/")[0], "mod")
                mod_key, kind = assigned
                rel = fp.relative_to(root).as_posix()
                consider(fp, mod_key, kind, rel)

    cache.commit()
    elapsed = time.perf_counter() - t0
    conflicts = find_conflicts(records) if find else []
    stats = cache.stats()
    n_funcs = sum(len(r["functions"]) for r in records)
    cache.close()
    return {
        "tree": str(root),
        "files": lua_count,
        "parsed": parsed,
        "reused": reused,
        "functions": n_funcs,
        "mods": sorted({r["mod"] for r in records if r["kind"] == "mod"}),
        "seconds": elapsed,
        "cache": stats,
        "conflicts": conflicts,
        "records": records,
    }


def find_conflicts(records: list[dict]) -> list[dict]:
    """Cross-mod pairs whose functions or strong event hooks overlap."""
    by_mod = defaultdict(lambda: {"events": [], "functions": [], "kind": "mod"})
    for rec in records:
        if rec["kind"] != "mod":
            continue
        bucket = by_mod[rec["mod"]]
        bucket["kind"] = rec["kind"]
        bucket["events"].extend(rec["events"])
        bucket["functions"].extend({
            **fn, "file": rec["relpath"]
        } for fn in rec["functions"])
    mods = sorted(by_mod)
    # invert exact hashes and events
    exact_map = defaultdict(list)  # hash -> [(mod, fn)]
    event_map = defaultdict(set)
    for mod in mods:
        seen_ev = set()
        for ev in by_mod[mod]["events"]:
            key = ev["event"].casefold()
            seen_ev.add((key, ev.get("filter") or ""))
        for key, filt in seen_ev:
            event_map[key].add(mod)
        seen_h = set()
        for fn in by_mod[mod]["functions"]:
            if fn["nlen"] < MIN_NORM_LEN:
                continue
            if fn["exact"] in seen_h:
                continue
            seen_h.add(fn["exact"])
            exact_map[fn["exact"]].append((mod, fn))

    library_hashes = {
        digest for digest, members in exact_map.items()
        if len({m for m, _fn in members}) >= LIBRARY_MOD_COUNT
    }

    pair = defaultdict(lambda: {
        "exact": [], "near": [], "events": set(), "filters": [],
    })

    def pair_key(a, b):
        return (a, b) if a.casefold() < b.casefold() else (b, a)

    for _digest, members in exact_map.items():
        mods_here = {m for m, _fn in members}
        if len(mods_here) < 2 or len(mods_here) >= LIBRARY_MOD_COUNT:
            continue
        names = sorted(mods_here)
        for i, a in enumerate(names):
            for b in names[i + 1:]:
                fns_a = [fn for m, fn in members if m == a]
                fns_b = [fn for m, fn in members if m == b]
                pair[pair_key(a, b)]["exact"].append({
                    "name_a": fns_a[0]["name"], "name_b": fns_b[0]["name"],
                    "file_a": fns_a[0]["file"], "file_b": fns_b[0]["file"],
                    "nlen": fns_a[0]["nlen"], "exact": _digest,
                })

    # near matches: only compare functions not already exact-paired, per mod pairs
    # Use a bucket by simhash prefix to keep this cheap.
    indexed = []
    for mod in mods:
        for fn in by_mod[mod]["functions"]:
            if fn["nlen"] < MIN_NORM_LEN:
                continue
            indexed.append((mod, fn))
    # Compare across mods with matching simhash high bits first
    buckets = defaultdict(list)
    for item in indexed:
        buckets[item[1]["simhash"] >> 48].append(item)
    seen_near = set()
    for _bucket, items in buckets.items():
        # also neighbor buckets? 16-bit prefix is tight; scan all items in bucket
        for i, (ma, fa) in enumerate(items):
            for mb, fb in items[i + 1:]:
                if ma == mb:
                    continue
                if fa["exact"] == fb["exact"]:
                    continue
                if fa["exact"] in library_hashes or fb["exact"] in library_hashes:
                    continue
                dist = hamming64(fa["simhash"], fb["simhash"])
                if dist > NEAR_HAMMING:
                    continue
                key = (pair_key(ma, mb), fa["exact"], fb["exact"])
                if key in seen_near:
                    continue
                seen_near.add(key)
                pair[pair_key(ma, mb)]["near"].append({
                    "name_a": fa["name"] if ma <= mb else fb["name"],
                    "name_b": fb["name"] if ma <= mb else fa["name"],
                    "file_a": fa["file"] if ma.casefold() <= mb.casefold() else fb["file"],
                    "file_b": fb["file"] if ma.casefold() <= mb.casefold() else fa["file"],
                    "nlen": min(fa["nlen"], fb["nlen"]),
                    "hamming": dist,
                })

    for ev, ev_mods in event_map.items():
        if ev in COMMON_EVENTS:
            continue
        names = sorted(ev_mods)
        for i, a in enumerate(names):
            for b in names[i + 1:]:
                pair[pair_key(a, b)]["events"].add(ev)

    conflicts = []
    for (a, b), rec in pair.items():
        strong = sorted(e for e in rec["events"] if e in STRONG_EVENTS)
        distinctive = [e for e in strong if e in DISTINCTIVE_EVENTS]
        other_events = sorted(e for e in rec["events"] if e not in STRONG_EVENTS)
        exact_n = len(rec["exact"])
        near_n = len(rec["near"])
        notable = (
            exact_n >= 1
            or near_n >= 2
            or len(distinctive) >= 2
            or len(strong) >= 4
        )
        if not notable:
            continue
        message = _user_line(a, b, exact_n, near_n, strong or other_events)
        conflicts.append({
            "mod_a": a,
            "mod_b": b,
            "message": message,
            "exact": rec["exact"],
            "near": rec["near"],
            "events": strong + other_events,
            "strong_events": strong,
        })
    conflicts.sort(key=lambda c: (-len(c["exact"]), -len(c["near"]), -len(c["strong_events"]), c["mod_a"].casefold()))
    return conflicts


def _user_line(a: str, b: str, exact_n: int, near_n: int, events: list[str]) -> str:
    ev = ", ".join(events[:6]) + ("…" if len(events) > 6 else "")
    if exact_n and ev:
        return (
            f"{a} and {b} share {exact_n} identical Lua function"
            f"{'s' if exact_n != 1 else ''} and both hook {ev} - "
            "they may do the same job; enable only one or review"
        )
    if exact_n:
        return (
            f"{a} and {b} share {exact_n} identical Lua function"
            f"{'s' if exact_n != 1 else ''} - they may do the same job; "
            "enable only one or review"
        )
    if near_n and ev:
        return (
            f"{a} and {b} have {near_n} nearly identical Lua function"
            f"{'s' if near_n != 1 else ''} and both hook {ev} - "
            "effects may stack; review before enabling both"
        )
    if near_n:
        return (
            f"{a} and {b} have {near_n} nearly identical Lua function"
            f"{'s' if near_n != 1 else ''} - effects may stack; "
            "review before enabling both"
        )
    return (
        f"{a} and {b} both hook {ev} - effects may stack; "
        "review before enabling both"
    )


def log_conflicts(conflicts: list[dict]) -> None:
    """One actionable line per pair on stdout; evidence only on the detail log."""
    for item in conflicts:
        print(item["message"], flush=True)
        bits = []
        if item.get("events"):
            bits.append("events: " + ", ".join(item["events"]))
        for rec in item.get("exact") or []:
            bits.append(
                "identical %s in %s and %s in %s (%s chars)"
                % (rec["name_a"], rec["file_a"], rec["name_b"], rec["file_b"], rec["nlen"])
            )
        for rec in item.get("near") or []:
            bits.append(
                "near-match hamming %s: %s in %s and %s in %s"
                % (rec["hamming"], rec["name_a"], rec["file_a"], rec["name_b"], rec["file_b"])
            )
        for line in bits:
            print("MWMANAGER-DETAIL: " + line, flush=True)


def cache_bytes_per_function(result: dict) -> float:
    funcs = result.get("functions") or 0
    nbytes = (result.get("cache") or {}).get("bytes") or 0
    if funcs <= 0:
        return 0.0
    return nbytes / funcs


def _existing_mwse_dir(package: Path) -> Path | None:
    try:
        children = list(package.iterdir())
    except OSError:
        return None
    by_name = {child.name.casefold(): child for child in children if child.is_dir()}
    if "mwse" in by_name:
        return by_name["mwse"]
    data = by_name.get("data files")
    if data is None:
        return None
    try:
        for child in data.iterdir():
            if child.is_dir() and child.name.casefold() == "mwse":
                return child
    except OSError:
        return None
    return None


def list_mwse_roots(manager: Path, game_dir: Path | None = None) -> list[tuple[str, Path]]:
    """Deployed game MWSE plus each staged plugin package MWSE tree."""
    roots: list[tuple[str, Path]] = []
    if game_dir:
        data = Path(game_dir) / "Data Files"
        if not data.is_dir():
            try:
                data = next(
                    (child for child in Path(game_dir).iterdir()
                     if child.is_dir() and child.name.casefold() == "data files"),
                    data,
                )
            except OSError:
                data = Path(game_dir) / "Data Files"
        deployed = data / "MWSE"
        if not deployed.is_dir():
            try:
                deployed = next(
                    (child for child in data.iterdir()
                     if child.is_dir() and child.name.casefold() == "mwse"),
                    deployed,
                )
            except OSError:
                pass
        if deployed.is_dir():
            roots.append(("deployed", deployed))
    staging = Path(manager) / "staging" / "plugins"
    if staging.is_dir():
        try:
            packages = [path for path in staging.iterdir() if path.is_dir()]
        except OSError:
            packages = []
        for package in packages:
            found = _existing_mwse_dir(package)
            if found is not None:
                roots.append(("staged:" + package.name, found))
    return roots


def check_lua_overlaps(manager: Path, game_dir: Path | None = None, *,
                       cache_dir: Path | None = None, log: bool = True) -> dict:
    """Fingerprint staged and deployed MWSE Lua and return cross-mod overlaps."""
    roots = list_mwse_roots(manager, game_dir)
    if not roots:
        return {
            "files": 0, "parsed": 0, "reused": 0, "functions": 0, "seconds": 0.0,
            "conflicts": [], "roots": [],
        }
    all_records = []
    totals = {"files": 0, "parsed": 0, "reused": 0, "functions": 0, "seconds": 0.0}
    root_paths = []
    for tree_id, root in roots:
        result = scan_mwse_tree(root, cache_dir=cache_dir, tree_id=tree_id, find=False)
        all_records.extend(result["records"])
        for key in totals:
            totals[key] += result[key]
        root_paths.append(str(root))
    conflicts = find_conflicts(all_records)
    if log:
        log_conflicts(conflicts)
    return {**totals, "conflicts": conflicts, "roots": root_paths}

