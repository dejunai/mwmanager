"""Batch step 3: find the download archive that holds a plugin a chosen option needs.

Each archive's plugin names are listed once and kept in an index keyed by the archive's size and modification
time, so a batch looks a plugin up without opening ~1,500 archives again; a new or changed archive is listed
the next time. An archive that can't be listed is remembered as holding nothing until it changes."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

import core_addons

ARCHIVE_EXTS = (".7z", ".zip", ".rar")
PLUGIN_EXTS = (".esp", ".esm")
INDEX_VERSION = 1


def archive_index(downloads: Path, index_path: Path, seven_zip: str | None, progress=None) -> dict[str, list[str]]:
    """{archive file name: [plugin file names]} for every archive in `downloads`."""
    try:
        cached = json.loads(Path(index_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cached = {}
    entries = cached.get("archives", {}) if isinstance(cached, dict) and cached.get("version") == INDEX_VERSION else {}
    try:
        names = sorted(n for n in os.listdir(downloads) if n.casefold().endswith(ARCHIVE_EXTS))
    except OSError:
        return {}
    fresh, listed = {}, 0
    for name in names:
        try:
            st = os.stat(os.path.join(downloads, name))
        except OSError:
            continue
        stamp = f"{st.st_size}|{st.st_mtime_ns}"
        old = entries.get(name)
        if isinstance(old, dict) and old.get("stamp") == stamp:
            fresh[name] = old
            continue
        members, error = core_addons._members(Path(downloads) / name, seven_zip)
        if error:                           # e.g. no 7-Zip yet, or still downloading: tried again next run
            if isinstance(old, dict):
                fresh[name] = old
            continue
        fresh[name] = {"stamp": stamp, "plugins": sorted({m.replace("\\", "/").rsplit("/", 1)[-1] for m in members
                                                          if m.casefold().endswith(PLUGIN_EXTS)})}
        listed += 1
        if progress and listed % 25 == 0:
            progress(f"Indexing download archives: {listed} new or changed so far")
    if listed or set(fresh) != set(entries):
        index_path = Path(index_path)
        index_path.parent.mkdir(parents=True, exist_ok=True)
        temp = index_path.with_suffix(index_path.suffix + ".tmp")
        temp.write_text(json.dumps({"version": INDEX_VERSION, "archives": fresh}), encoding="utf-8")
        os.replace(temp, index_path)
    return {name: entry["plugins"] for name, entry in fresh.items()}


def _words(text: str) -> set[str]:
    return {w for w in re.split(r"[^a-z0-9]+", text.casefold()) if len(w) > 1}


# Words that say nothing about which mod it is ("Definitive", "Replacer", "HD", "v2", "All in one").
_FILLER = {"the", "of", "and", "for", "an", "in", "one", "all", "by", "some", "mod", "replacer", "replacement",
           "definitive", "definative", "improved", "remastered", "retexture", "edition", "version", "hd"}
_VORTEX_TITLES = {}         # (path, mtime) -> {archive stem / mod folder name, casefolded: Nexus title}
KNOWN_NEXUS_MODS = {
    "dark molag mar": 32101,
    "npc outfit diversity": 52091,
    "animated containers": 42238,
}


def vortex_mod_titles(game="morrowind") -> dict[str, str]:
    """Each Vortex mod's Nexus title by its archive and mod-folder names, from Vortex's hourly state backup
    (%APPDATA%\\Vortex\\temp\\state_backups_full\\hourly.json). Empty when Vortex isn't installed.
    shortcut: Vortex users only; a Nexus search by name -> mod id -> file names would cover everyone."""
    path = Path(os.environ.get("APPDATA", "")) / "Vortex" / "temp" / "state_backups_full" / "hourly.json"
    try:
        key = (str(path), path.stat().st_mtime_ns)
    except OSError:
        return {}
    if key not in _VORTEX_TITLES:
        titles = {}
        try:
            mods = json.loads(path.read_text(encoding="utf-8"))["persistent"]["mods"][game]
        except (OSError, ValueError, KeyError, TypeError):
            mods = {}
        for folder, mod in mods.items():
            attributes = mod.get("attributes") or {} if isinstance(mod, dict) else {}
            title = attributes.get("modName")
            if isinstance(title, str) and title.strip():
                for name in (folder, attributes.get("name"), Path(str(attributes.get("fileName") or "")).stem):
                    if name:
                        titles[str(name).casefold()] = title.strip()
        _VORTEX_TITLES.clear()
        _VORTEX_TITLES[key] = titles
    return _VORTEX_TITLES[key]


def _key_words(text: str) -> set[str]:
    words = set()
    for word in re.split(r"[^a-z0-9]+", text.casefold()):
        if not word or word.isdigit() or word in _FILLER or re.fullmatch(r"v\d+|\d+k", word):
            continue
        words.add(word[:-1] if len(word) > 3 and word.endswith("s") else word)   # plants ~ plant
    return words


_NEXUS_ID_IN_NAME = re.compile(r"(?:^|[-_ ])(\d{3,7})(?:[-_ .]|$)")
_NEXUS_MD_LINK = re.compile(
    r"\[([^\]]+)\]\(\s*https?://(?:www\.)?nexusmods\.com/morrowind/mods/(\d{3,7})(?:[/?#)\s]|$)",
    re.IGNORECASE)



FAMILY_RULES_FILE = Path(__file__).resolve().with_name("mwmanager_requirement_families.json")
_FAMILY_PREFIX_CACHE = {}
_FAMILY_SEPARATORS = " _-"
_FAMILY_EXT_RE = re.compile(r"\.(?:esp|esm|omwaddon|7z|zip|rar)\s*$", re.I)
_FAMILY_NEXUS_RE = re.compile(r"-\d{3,7}(?:-[\w.]*)*$")
_FAMILY_VORTEX_RE = re.compile(r"\s\d{3,7}\s+\S+\s+\d{4}-\d{2}-\d{2}T.*$")
_FAMILY_DECORATION_RE = re.compile(r"^\d+$|^v\d|^\d+k$|^\d{4}$|^(?:7z|zip|rar|esm|esp|omwaddon)$", re.I)


def load_family_prefixes(path: Path | None = None) -> list[dict]:
    """Family rule rows from the shipped table: prefix and/or pattern, requires, base_names, also_masters."""
    path = Path(path) if path is not None else FAMILY_RULES_FILE
    try:
        key = (str(path), path.stat().st_mtime_ns)
    except OSError:
        return []
    if key in _FAMILY_PREFIX_CACHE:
        return _FAMILY_PREFIX_CACHE[key]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        rows = data.get("prefixes") or data.get("families") if isinstance(data, dict) else data
    except (OSError, ValueError, TypeError):
        rows = []
    found = []
    if isinstance(rows, list):
        for row in rows:
            if not isinstance(row, dict):
                continue
            prefix = str(row.get("prefix") or "").strip()
            pattern = str(row.get("pattern") or "").strip()
            required = str(row.get("requires") or "").strip()
            if not required or not (prefix or pattern):
                continue
            bases = row.get("base_names") or []
            if not isinstance(bases, list):
                bases = []
            also = row.get("also_masters") or []
            if not isinstance(also, list):
                also = []
            found.append({
                "prefix": prefix,
                "pattern": pattern,
                "requires": required,
                "base_names": [str(item).strip() for item in bases if str(item).strip()],
                "also_masters": [str(item).strip() for item in also if str(item).strip()],
            })
    found.sort(key=lambda item: (len(item["prefix"]) or len(item["pattern"]), len(item["prefix"])), reverse=True)
    _FAMILY_PREFIX_CACHE.clear()
    _FAMILY_PREFIX_CACHE[key] = found
    return found


def _bare_family_name(name: str) -> str:
    """A mod, archive, option, or plugin name without its pack extension, Nexus suffix, or '(mod)' tag."""
    text = Path(str(name or "")).name
    if text.casefold().endswith(" (mod)"):
        text = text[:-6]
    text = _FAMILY_EXT_RE.sub("", text)
    text = _FAMILY_NEXUS_RE.sub("", text)
    text = _FAMILY_VORTEX_RE.sub("", text)
    return text.strip()


def _family_plain(name: str) -> str:
    text = _FAMILY_EXT_RE.sub("", name or "")
    if text.casefold().endswith(" (mod)"):
        text = text[:-6]
    return re.sub(r"[^a-z0-9]+", " ", text.casefold()).strip()


def _family_name_is_self(bare: str, required: str, base_names: list[str] | None = None) -> bool:
    """True when this name is the family's base package or plugin, including a Vortex-decorated archive name."""
    name_tokens = _family_plain(bare).split()
    if not name_tokens:
        return False
    for candidate in [required, *(base_names or ())]:
        req_tokens = _family_plain(candidate).split()
        if not req_tokens or name_tokens[:len(req_tokens)] != req_tokens:
            continue
        rest = name_tokens[len(req_tokens):]
        if not rest or all(_FAMILY_DECORATION_RE.match(token) for token in rest):
            return True
    return False


def _family_pattern_matches(bare: str, pattern: str) -> bool:
    """A start-anchored glob such as Tamriel*Rebuilt, with an optional suffix after the match."""
    if not pattern:
        return False
    import fnmatch
    folded = bare.casefold()
    plain = _family_plain(bare)
    compact = re.sub(r"[^a-z0-9]+", "", folded)
    pats = [
        pattern.casefold(),
        pattern.casefold() + "*",
        re.sub(r"[^a-z0-9*]+", "", pattern.casefold()) + "*",
    ]
    return any(fnmatch.fnmatch(candidate, pat) for candidate in (folded, plain, compact) for pat in pats)


def _family_prefix_matches(bare: str, prefix: str) -> bool:
    if not prefix:
        return False
    folded = bare.casefold()
    start = prefix.casefold()
    if not folded.startswith(start) or len(folded) <= len(start):
        return False
    if folded[len(start)] not in _FAMILY_SEPARATORS:
        return False
    return bool(bare[len(start) + 1:].strip())


def family_required_mods(name: str, *, rules_path: Path | None = None) -> list[str]:
    """Required mods implied by a family prefix or pattern on a mod, archive, option, or plugin name.

    A name that starts with a table prefix followed by a space, underscore, or hyphen, or that
    matches a table pattern (Tamriel*Rebuilt), requires that row's plugin unless the name is the
    family's base package or plugin itself. also_masters from the table are included for members.
    Mid-string mentions (a different name that only contains the family later) do not match.
    """
    bare = _bare_family_name(name)
    if not bare:
        return []
    found, seen = [], set()
    for rule in load_family_prefixes(rules_path):
        matched = _family_prefix_matches(bare, rule["prefix"]) or _family_pattern_matches(bare, rule["pattern"])
        if not matched:
            continue
        if _family_name_is_self(bare, rule["requires"], rule["base_names"]):
            continue
        for item in [rule["requires"], *rule["also_masters"]]:
            key = item.casefold()
            if key in seen:
                continue
            seen.add(key)
            found.append(item)
    return found


def nexus_ids_from_text(text: str) -> dict[str, int]:
    """{mod name, casefolded: Nexus id} from Markdown links to Morrowind Nexus mod pages."""
    found = {}
    for match in _NEXUS_MD_LINK.finditer(text or ""):
        name = re.sub(r"\s+", " ", match.group(1)).strip()
        if name:
            found[name.casefold()] = int(match.group(2))
    return found


def documented_nexus_ids(manager_dir: Path) -> dict[str, int]:
    """Nexus ids named in staged major-master documentation (for example an OAAB README link)."""
    staging = Path(manager_dir) / "staging" / "major_masters"
    found = {}
    if not staging.is_dir():
        return found
    try:
        packages = list(staging.iterdir())
    except OSError:
        return found
    for package in packages:
        if not package.is_dir() or package.name.startswith("."):
            continue
        # Official packages often nest the README (Docs/OAAB_Data/README.md), so walk the
        # documentation trees rather than only files sitting directly in Docs/.
        doc_roots = [package / "Docs", package / "docs", package / "Documentation"]
        for folder in doc_roots:
            if not folder.is_dir():
                continue
            try:
                paths = [p for p in folder.rglob("*") if p.is_file()]
            except OSError:
                continue
            for path in paths:
                if path.suffix.casefold() not in {".md", ".txt", ".html", ".rst"}:
                    continue
                try:
                    found.update(nexus_ids_from_text(path.read_text(encoding="utf-8", errors="replace")))
                except OSError:
                    continue
        try:
            root_files = list(package.iterdir())
        except OSError:
            root_files = []
        for path in root_files:
            if not path.is_file() or path.suffix.casefold() not in {".md", ".txt", ".html", ".rst"}:
                continue
            if not re.search(r"readme|read me|description", path.name, re.I):
                continue
            try:
                found.update(nexus_ids_from_text(path.read_text(encoding="utf-8", errors="replace")))
            except OSError:
                continue
    return found


def _id_from_mapping(data) -> int | None:
    if not isinstance(data, dict):
        return None
    for key in ("mod_id", "modid", "nexusmodid", "nexus_mod_id", "nexus_id"):
        value = data.get(key)
        if value is None and isinstance(data.get("ids"), dict):
            value = data["ids"].get("modId") or data["ids"].get("mod_id")
        text = str(value or "").strip()
        if text.isdigit():
            return int(text)
    return None


def archive_nexus_mod_id(archive, *, vortex=None, metadata=None) -> int | None:
    """The Nexus mod an archive belongs to: sidecar/metadata, Vortex download info, then a -<id>- filename."""
    path = Path(archive)
    if metadata is None:
        sidecar = path.with_name(path.name + ".meta.json")
        if not sidecar.is_file():
            sidecar = path.with_suffix(path.suffix + ".meta.json")
        if sidecar.is_file():
            try:
                metadata = json.loads(sidecar.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                metadata = None
        elif path.is_file():
            try:
                from plugin_install import _archive_metadata
                metadata = _archive_metadata(path)
            except Exception:
                metadata = None
    mid = _id_from_mapping(metadata)
    if mid:
        return mid
    if vortex is None:
        # Folder names (staged packages) are not archives; don't parse the Vortex backup for them.
        if path.is_file() or path.suffix.casefold() in {'.zip', '.7z', '.rar', '.omod'}:
            try:
                vortex = core_addons.vortex_downloads()
            except Exception:
                vortex = {}
        else:
            vortex = {}
    info = {}
    if isinstance(vortex, dict):
        info = vortex.get(path.name.casefold()) or vortex.get(str(path).casefold()) or {}
        if not info:
            for key, row in vortex.items():
                if Path(key).name.casefold() == path.name.casefold():
                    info = row
                    break
    mid = _id_from_mapping(info) if info else None
    if mid:
        return mid
    match = _NEXUS_ID_IN_NAME.search(path.stem)
    return int(match.group(1)) if match else None


def need_nexus_mod_ids(need: str, manager_dir: Path | None = None, *, tables=None) -> set[int]:
    """Nexus ids known for a needed plugin or '(mod)' name: shipped table, cache, KNOWN, then package docs."""
    ids = set()
    bare = re.sub(r"\s+", " ", need.removesuffix(" (mod)").strip()).casefold()
    known = KNOWN_NEXUS_MODS.get(bare)
    if known:
        ids.add(int(known))
    for table in _nexus_id_tables(manager_dir) if tables is None else tables:
        if not isinstance(table, dict):
            continue
        entry = table.get(need.casefold()) or table.get(bare)
        mid = _id_from_mapping(entry) if isinstance(entry, dict) else (int(entry) if str(entry or "").isdigit() else None)
        if mid:
            ids.add(mid)
    return ids


def _nexus_id_tables(manager_dir, cache=None):
    tables = []
    if manager_dir is not None:
        if cache is None:
            cache = _read_json(Path(manager_dir) / "outputs" / REQUIRES_CACHE)
        tables.extend((cache.get("overrides") or {}, cache.get("plugins") or {},
                       documented_nexus_ids(Path(manager_dir))))
    tables.append(_read_json(REQUIRES_FILE).get("plugins") or {})
    return tables


def archives_for_need(need: str, downloads: Path, manager_dir: Path | None = None,
                      *, vortex=None, known_ids=None) -> list[Path]:
    """Archives whose Nexus mod id is the one this named dependency is known to use."""
    if not need.casefold().endswith(" (mod)"):
        return []
    want = need_nexus_mod_ids(need, manager_dir) if known_ids is None else known_ids
    if not want:
        return []
    try:
        candidates = sorted(Path(downloads).iterdir(), key=lambda path: path.name.casefold())
    except OSError:
        return []
    matches = [path for path in candidates
               if path.is_file() and path.suffix.casefold() in ARCHIVE_EXTS
               and archive_nexus_mod_id(path, vortex=vortex) in want]
    return [max(matches, key=lambda path: path.stat().st_mtime_ns)] if matches else []


def find_requirement_archive(requirement: dict, downloads: Path, manager_dir: Path,
                             index=None, vortex=None) -> Path | None:
    """The download that supplies a notes requirement {name, nexus_id, archive}, or None if it is missing."""
    import fnmatch
    downloads = Path(downloads)
    named = str(requirement.get("archive") or "").strip()
    if named:
        exact = downloads / Path(named).name
        if exact.is_file():
            return exact
        try:
            matches = [path for path in downloads.iterdir()
                       if path.is_file() and fnmatch.fnmatch(path.name, named)]
        except OSError:
            matches = []
        if matches:
            return max(matches, key=lambda path: path.stat().st_mtime_ns)
    nexus_id = requirement.get("nexus_id")
    want_id = int(nexus_id) if str(nexus_id or "").isdigit() else None
    name = str(requirement.get("name") or "").strip()
    if index is None and manager_dir is not None:
        index = _cached_index(Path(manager_dir))
    index = index or {}
    try:
        files = list(downloads.iterdir())
    except OSError:
        return None
    candidates = []
    for path in files:
        if not path.is_file() or path.suffix.casefold() not in ARCHIVE_EXTS:
            continue
        if want_id is not None and archive_nexus_mod_id(path, vortex={} if vortex is None else vortex) != want_id:
            continue
        if name.casefold().endswith(" (mod)"):
            if names_mod(name, path.stem, archive=path, manager_dir=manager_dir, nexus_id=want_id):
                candidates.append(path)
            continue
        plugins = index.get(path.name) or index.get(path.name.casefold()) or []
        if name and any(plugin.casefold() == name.casefold() for plugin in plugins):
            candidates.append(path)
        elif not name and want_id is not None:
            candidates.append(path)
    if not candidates:
        return None
    return max(candidates, key=lambda path: path.stat().st_mtime_ns)


def plan_required_companion_archives(mod_dir: Path, downloads: Path, manager_dir: Path,
                                     current_archive=None, index=None, progress=None,
                                     vortex=None) -> tuple[list[dict], list[dict]]:
    """Archives named by a package-wide notes require that come from a different Nexus mod than this package.

    They should be staged after the package so their plugins replace copies this package also ships.
    Missing requires are returned for an actionable prompt; detail goes to an MWMANAGER-DETAIL line.
    """
    import mock_fomod
    reqs = mock_fomod.package_maintainer_requirements(Path(mod_dir))
    current = Path(current_archive) if current_archive else None
    try:
        current_id = archive_nexus_mod_id(current, vortex={} if vortex is None else vortex) if current else None
    except Exception:
        current_id = None
    items, missing = [], []
    seen = set()
    for requirement in reqs:
        req_id = requirement.get("nexus_id")
        if req_id is not None and current_id is not None and int(req_id) == int(current_id):
            continue
        found = find_requirement_archive(requirement, Path(downloads), Path(manager_dir),
                                         index=index, vortex=vortex)
        name = str(requirement.get("name") or "").strip()
        nexus = requirement.get("nexus_id")
        if found is None:
            gap = {"package": Path(mod_dir).name, "need": name, "nexus_id": nexus,
                   "users": [Path(mod_dir).name]}
            missing.append(gap)
            line = (f"{Path(mod_dir).name}: {name} is required from Nexus {nexus} and is not in your "
                    f"downloads. Download it and install this package again.")
            if progress:
                progress(line)
            print(f"MWMANAGER-DETAIL: {Path(mod_dir).name} requires {name} from Nexus {nexus}; "
                  f"no matching archive was in the downloads", flush=True)
            continue
        key = str(found.resolve()).casefold()
        if current is not None and key == str(current.resolve()).casefold():
            continue
        if key in seen:
            continue
        seen.add(key)
        plugins = []
        if index:
            plugins = index.get(found.name) or index.get(found.name.casefold()) or []
        items.append({"archive": str(found), "plugins": list(plugins),
                      "needed_by": Path(mod_dir).name, "required_companion": True})
        if progress:
            progress(f"{Path(mod_dir).name}: staging {found.name} after this package so {name} comes from Nexus {nexus}")
        print(f"MWMANAGER-DETAIL: {Path(mod_dir).name} requires {name} from Nexus {nexus}; "
              f"using {found.name}", flush=True)
    return items, missing


def names_mod(needed: str, name: str, *, archive=None, manager_dir=None, nexus_id=None, known_ids=None) -> bool:
    """Does this archive or staged folder name hold the mod an installer option names ("Epic Plants (mod)")?

    A known Nexus mod id is tried first (archive metadata, Vortex download info, or a -<id>- filename)
    against the ids recorded for the need. Then the Nexus title from Vortex, then the name itself.
    Word match ignores punctuation, plurals, versions and filler; a patch never stands in for the mod.
    """
    want = _key_words(needed.removesuffix(" (mod)"))
    if not want:
        return False
    path = Path(archive) if archive is not None else Path(name)
    need_ids = set(need_nexus_mod_ids(needed, manager_dir) if known_ids is None else known_ids)
    if nexus_id is not None and str(nexus_id).strip().isdigit():
        need_ids.add(int(nexus_id))
    arch_id = archive_nexus_mod_id(path)
    if arch_id and arch_id in need_ids:
        return True
    title = vortex_mod_titles().get(name.casefold()) or vortex_mod_titles().get(Path(name).stem.casefold())
    return any(_words_match(want, _key_words(text)) for text in (title, name) if text)


def _words_match(want: set[str], have: set[str]) -> bool:
    if "patch" in have and "patch" not in want:
        return False
    return want <= have or (len(have) >= 2 and have <= want)


def find_needed(needs, downloads: Path, index_path: Path, manager_dir: Path, progress=None) -> dict[str, Path | None]:
    """{needed plugin: the archive that holds it, or None}. Several archives hold it: the one whose name shares
    the most words with the plugin's (its own mod rather than a patch bundle that ships a copy), then the newest."""
    index = archive_index(Path(downloads), Path(index_path), core_addons._seven_zip(Path(manager_dir)), progress)
    found = {}
    cache = _read_json(Path(manager_dir) / "outputs" / REQUIRES_CACHE)
    picked = cache.get("overrides") or {}
    tables = None
    names = None
    for need in dict.fromkeys(needs):
        archive = (picked.get(need.casefold()) or {}).get("archive")
        if archive and (Path(downloads) / archive).is_file():      # the user's pick of the mod that supplies it
            found[need] = Path(downloads) / archive
            continue
        if need.endswith(" (mod)"):            # an asset-only mod: no plugin to look for, so go by its name
            if tables is None:
                tables = _nexus_id_tables(manager_dir, cache)
            known_ids = need_nexus_mod_ids(need, tables=tables)
            if progress:
                progress(f"Checking archived providers for {need}…")
            exact = archives_for_need(need, Path(downloads), known_ids=known_ids)
            if exact:
                found[need] = exact[0]
                continue
            if names is None:
                try:
                    names = [n for n in os.listdir(downloads) if n.casefold().endswith(ARCHIVE_EXTS)]
                except OSError:
                    names = []
            holders = [n for n in names if names_mod(need, Path(n).stem,
                                                     archive=Path(downloads) / n, known_ids=known_ids)]
            want = _key_words(need.removesuffix(" (mod)"))
            # the closest name (fewest extra words: the mod, not its textures or add-ons), then the newest
            found[need] = (Path(downloads) / min(holders, key=lambda n: (
                len(_key_words(Path(n).stem) - want), -os.stat(os.path.join(downloads, n)).st_mtime_ns))
                if holders else None)
            continue
        holder = plugin_holder(need, index, downloads)
        found[need] = Path(downloads) / holder if holder else None
    return found


def plugin_holder(plugin: str, index: dict[str, list[str]], downloads=None) -> str | None:
    """The archive a plugin most likely comes from: the one whose name shares the most words with the plugin's
    (its own mod rather than a patch bundle that ships a copy), then the newest."""
    holders = [name for name, plugins in index.items() if any(p.casefold() == plugin.casefold() for p in plugins)]
    if not holders:
        return None
    want = _words(Path(plugin).stem)

    def rank(name):
        try:
            mtime = os.stat(os.path.join(downloads, name)).st_mtime_ns if downloads else 0
        except OSError:
            mtime = 0
        return len(want & _words(name)), mtime

    return max(holders, key=rank)


# "Requires: <plugin>, Nexus <id>" for an option: which Nexus mod supplies each plugin an option needs.
REQUIRES_FILE = Path(__file__).resolve().with_name("mwmanager_option_requires.json")   # shipped, tools/build_option_requires.py
REQUIRES_CACHE = "mwmanager_option_requires.json"    # in outputs: worked out here, and the user's own picks


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temp, path)


def _cached_index(manager_dir: Path) -> dict[str, list[str]]:
    """The archive index as last written (no listing of the downloads here)."""
    entries = _read_json(Path(manager_dir) / "outputs" / "mwmanager_archive_plugins.json").get("archives", {})
    return {name: entry.get("plugins", []) for name, entry in entries.items() if isinstance(entry, dict)}


def resolve_requirement(need: str, index: dict[str, list[str]], downloads=None, vortex=None) -> dict:
    """{"name", "nexus_id", "archive"} worked out from the archive index; nexus_id None when unknown."""
    if need.casefold().endswith(" (mod)"):
        mod_id = KNOWN_NEXUS_MODS.get(re.sub(r"\s+", " ", need[:-6].strip()).casefold())
        holders = [name for name in index if names_mod(need, Path(name).stem)]
        want = _key_words(need[:-6])
        archive = min(holders, key=lambda n: len(_key_words(Path(n).stem) - want)) if holders else ""
        return {"name": need, "nexus_id": mod_id or (core_addons._archive_mod_id(Path(archive)) if archive else None),
                "archive": archive}
    archive = plugin_holder(need, index, downloads) or ""
    name = next((p for p in index.get(archive, []) if p.casefold() == need.casefold()), need)
    return {"name": name, "nexus_id": core_addons.master_mod_id(name, archive, vortex={} if vortex is None else vortex),
            "archive": archive}


def requirement_sources(needs, manager_dir: Path, curated=None) -> list[dict]:
    """Resolve sources: user pick, curated option, shipped table, cache, then archive index."""
    cache_path = Path(manager_dir) / "outputs" / REQUIRES_CACHE
    cache = _read_json(cache_path)
    curated = curated or {}
    tables = (cache.get("overrides") or {}, curated, _read_json(REQUIRES_FILE).get("plugins") or {},
              cache.get("plugins") or {})
    index, out, learned = None, [], False
    for need in needs:
        entry = next((table[need.casefold()] for table in tables
                      if isinstance(table.get(need.casefold()), dict)
                      and (table is curated or table[need.casefold()].get("nexus_id"))), None)
        if entry is None:
            index = _cached_index(manager_dir) if index is None else index
            entry = resolve_requirement(need, index)
            if entry["nexus_id"]:
                cache.setdefault("plugins", {})[need.casefold()] = entry
                learned = True
        out.append({"name": entry.get("name") or need, "nexus_id": entry.get("nexus_id"),
                    "archive": entry.get("archive", "")})
    if learned:
        _write_json(cache_path, cache)
    return out


def set_requirement_source(need: str, archive: str, nexus_id: int, manager_dir: Path) -> dict:
    """The user's pick of the mod that supplies a need: wins over the shipped table and what was worked out."""
    cache_path = Path(manager_dir) / "outputs" / REQUIRES_CACHE
    cache = _read_json(cache_path)
    entry = {"name": need, "nexus_id": int(nexus_id), "archive": archive}
    cache.setdefault("overrides", {})[need.casefold()] = entry
    _write_json(cache_path, cache)
    return entry


def archive_choices(manager_dir: Path) -> list[tuple[str, int | None]]:
    """(archive name, Nexus id) for every indexed download, for picking the mod that supplies a need."""
    return sorted(((name, core_addons._archive_mod_id(Path(name))) for name in _cached_index(manager_dir)),
                  key=lambda choice: choice[0].casefold())


def nexus_search_url(plugin: str) -> str:
    """A Nexus search for the mod a needed plugin comes from (its file name, words only)."""
    from urllib.parse import quote
    if plugin.casefold().endswith(" (mod)"):
        name = re.sub(r"\s+", " ", plugin[:-6].strip()).casefold()
        mod_id = KNOWN_NEXUS_MODS.get(name)
        if mod_id:
            return f"https://www.nexusmods.com/morrowind/mods/{mod_id}"
    words = " ".join(re.split(r"[^A-Za-z0-9']+", Path(plugin).stem)).strip()
    return f"https://www.nexusmods.com/games/morrowind/mods?keyword={quote(words)}"


def search_on_nexus(plugin: str, downloads: Path, *, consented: bool = False) -> None:
    """Not in the downloads: open the embedded browser on a search for it; what the user downloads lands in
    the archive downloads folder, where the next lookup finds it. The window is shown only after consent."""
    import mwnexus_browser
    mwnexus_browser.open_page(nexus_search_url(plugin), download_dir=downloads, consented=consented)


def search_gaps_on_nexus(gaps, downloads, *, parent=None, consented: bool = False) -> bool:
    """Ask once (unless already consented), then open a Nexus search for each unique need.

    Returns True if the browser was opened. Every missing need is treated the same; there is
    no per-mod special case. Visible opens go through the consent gate.
    """
    unique = []
    seen = set()
    for gap in gaps or ():
        need = gap.get("need") if isinstance(gap, dict) else gap
        if not need:
            continue
        key = str(need).casefold()
        if key in seen:
            continue
        seen.add(key)
        unique.append(str(need))
    if not unique:
        return False
    import mwnexus_browser
    if not consented and not mwnexus_browser.ask_to_show_browser(parent=parent):
        return False
    folder = Path(downloads) if downloads else Path()
    for need in unique:
        search_on_nexus(need, folder, consented=True)
    return True
