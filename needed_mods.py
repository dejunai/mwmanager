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
        try:
            vortex = core_addons.vortex_downloads()
        except Exception:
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


def need_nexus_mod_ids(need: str, manager_dir: Path | None = None) -> set[int]:
    """Nexus ids known for a needed plugin or '(mod)' name: shipped table, cache, KNOWN, then package docs."""
    ids = set()
    bare = re.sub(r"\s+", " ", need.removesuffix(" (mod)").strip()).casefold()
    known = KNOWN_NEXUS_MODS.get(bare)
    if known:
        ids.add(int(known))
    tables = []
    if manager_dir is not None:
        cache = _read_json(Path(manager_dir) / "outputs" / REQUIRES_CACHE)
        tables.extend((cache.get("overrides") or {}, cache.get("plugins") or {}))
        tables.append(documented_nexus_ids(Path(manager_dir)))
    tables.append(_read_json(REQUIRES_FILE).get("plugins") or {})
    for table in tables:
        if not isinstance(table, dict):
            continue
        entry = table.get(need.casefold()) or table.get(bare)
        mid = _id_from_mapping(entry) if isinstance(entry, dict) else (int(entry) if str(entry or "").isdigit() else None)
        if mid:
            ids.add(mid)
    return ids


def archives_for_need(need: str, downloads: Path, manager_dir: Path | None = None,
                      *, vortex=None) -> list[Path]:
    """Archives whose Nexus mod id is the one this named dependency is known to use."""
    if not need.casefold().endswith(" (mod)"):
        return []
    want = need_nexus_mod_ids(need, manager_dir)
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


def names_mod(needed: str, name: str, *, archive=None, manager_dir=None, nexus_id=None) -> bool:
    """Does this archive or staged folder name hold the mod an installer option names ("Epic Plants (mod)")?

    A known Nexus mod id is tried first (archive metadata, Vortex download info, or a -<id>- filename)
    against the ids recorded for the need. Then the Nexus title from Vortex, then the name itself.
    Word match ignores punctuation, plurals, versions and filler; a patch never stands in for the mod.
    """
    want = _key_words(needed.removesuffix(" (mod)"))
    if not want:
        return False
    path = Path(archive) if archive is not None else Path(name)
    need_ids = set(need_nexus_mod_ids(needed, manager_dir))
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
    picked = _read_json(Path(manager_dir) / "outputs" / REQUIRES_CACHE).get("overrides") or {}
    for need in needs:
        archive = (picked.get(need.casefold()) or {}).get("archive")
        if archive and (Path(downloads) / archive).is_file():      # the user's pick of the mod that supplies it
            found[need] = Path(downloads) / archive
            continue
        if need.endswith(" (mod)"):            # an asset-only mod: no plugin to look for, so go by its name
            exact = archives_for_need(need, Path(downloads), Path(manager_dir))
            if exact:
                found[need] = exact[0]
                continue
            try:
                names = [n for n in os.listdir(downloads) if n.casefold().endswith(ARCHIVE_EXTS)]
            except OSError:
                names = []
            holders = [n for n in names if names_mod(need, Path(n).stem,
                                                     archive=Path(downloads) / n,
                                                     manager_dir=Path(manager_dir))]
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
