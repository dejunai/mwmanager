"""Archive discovery, ordering, extraction, and regular-plugin deployment helpers."""
from __future__ import annotations

import fnmatch
import json
import hashlib
import os
from pathlib import Path
import re
import shutil
import contextlib
import sqlite3
import stat
import subprocess
import time
import uuid
import zipfile
from datetime import datetime

import mwdialog_offlayout as OL
from mesh_texture_protection import TEXTURE_SUFFIXES, TextureProtection, asset_key, asset_path, pack_identity
import deploy_sharing

from core_addons import (ARCHIVE_EXTENSIONS, _members, _member_preflight,
                         _archive_rank, _archive_esm_masters, _seven_zip_listing, _uses_zip_reader,
                         LARGE_ARCHIVE_BYTES,
                         _quiet_subprocess_options, _read_staged_archive_marker, _seven_zip, stamped_backup_path)

SKIP_DIRS = {"off", "bugreports", "fomod", "extras", "docs", "screenshots"}


def _move_file(source: Path, destination: Path) -> None:
    """Place source at destination, including when the two paths are on different drives."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    from workflow_safety import move_file
    move_file(source, destination)

from major_master_deploy import (BSA_EXTENSIONS, BSA_FOLDERS, GAME_ROOT_FOLDERS,
                                 is_loading_splash, splash_deploy_target)
WINDOWS_MAX_PATH = 260  # MAX_PATH includes the terminating NUL; paths must stay below this length.
PLUGIN_RENAMES = {"anthologysolstheim.esp": "AnthologySolstheimPatched.esp"}
MASTER_RENAMES = {"tr_data.esm": "Tamriel_Data.esm"}
ARCHIVE_SCAN_CACHE_VERSION = 8
MAX_EXPANDED_ARCHIVE_BYTES = 8 * 1024 ** 3
MAX_EXPANDED_MEMBER_BYTES = 2 * 1024 ** 3
MAX_ARCHIVE_MEMBERS = 100_000
COMPRESSION_RATIO_LIMIT = 100
COMPRESSION_RATIO_SAMPLE_BYTES = 1024 ** 2
# Flat or generated game assets often compress far better than 100:1.
# Ratio alone must not block those unless the expanded size is also in zip-bomb range.
COMPRESSION_RATIO_ASSET_MIN_BYTES = 8 * 1024 ** 2
GAME_ASSET_COMPRESSION_SUFFIXES = frozenset({
    ".dds", ".tga", ".bmp", ".dib", ".png", ".jpg", ".jpeg", ".gif",
    ".nif", ".kf", ".kfm", ".wav", ".mp3", ".ogg", ".wma",
    ".psd", ".tif", ".tiff", ".ktx",
})
BLOCKED_PAYLOAD_EXTENSIONS = {
    # Executables, native libraries, installers, and common script formats.
    ".exe", ".dll", ".com", ".scr", ".msi", ".msp", ".cpl", ".ocx", ".sys",
    ".bat", ".cmd", ".ps1", ".psm1", ".psd1", ".sh", ".bash", ".zsh", ".fish",
    ".lua", ".py", ".pyw", ".pyc", ".js", ".jse", ".vbs", ".vbe", ".wsf", ".wsh",
    ".hta", ".pl", ".pm", ".rb", ".php", ".tcl", ".awk", ".ahk", ".jar", ".lnk",
}
SCRIPT_PAYLOAD_EXTENSIONS = {
    ".bat", ".cmd", ".ps1", ".psm1", ".psd1", ".sh", ".bash", ".zsh", ".fish",
    ".lua", ".py", ".pyw", ".pyc", ".js", ".jse", ".vbs", ".vbe", ".wsf", ".wsh",
    ".hta", ".pl", ".pm", ".rb", ".php", ".tcl", ".awk", ".ahk",
}

# Standalone tools are never regular plugin installs. Keep their intended route
# here so adding a dedicated game-root utility installer does not weaken this
# exclusion. The root route is intentionally blocked until that installer can
# journal and safely remove/restore files under the game directory.
UTILITY_ARCHIVES = (
    ("mcp", "plugin", re.compile(r"^(?:morrowind[ _-]+code[ _-]+patch(?:[ _-].*)?|mcp(?:[ _-](?:beta|v?\d.*|installer|setup))?)$", re.I),
     "Morrowind Code Patch is a standalone utility and is not deployed as a plugin."),
    ("mwse", "plugin", re.compile(r"^(?:mwse(?:[ _-](?:v?\d.*|core|installer|setup))?|morrowind[ _-]+script[ _-]+extender(?:[ _-].*)?)$", re.I),
     "MWSE is a standalone utility and is not deployed as a plugin."),
    ("mge_xe", "plugin", re.compile(r"^(?:mge[ _-]*xe|morrowind[ _-]+graphics[ _-]+extender[ _-]+xe)(?:[ _-].*)?$", re.I),
     "MGE XE is a standalone utility and is not deployed as a plugin."),
    ("nifzer0edit", "root", re.compile(r"^nifzer0edit(?:[ _-].*)?$", re.I),
     "NifZer0Edit belongs in the Morrowind root; root utility deployment is not available yet."),
    ("breezify", "root", re.compile(r"^breezify(?:[ _-].*)?$", re.I),
     "Breezify belongs in the Morrowind root; root utility deployment is not available yet."),
)


def _utility_title_candidates(text: str) -> list[str]:
    """Archive stems may have an author or pack prefix before the utility name."""
    text = (text or "").strip()
    if not text:
        return []
    candidates = [text]
    seen = {text.casefold()}
    for match in re.finditer(r"[ _\-'`]+", text):
        rest = text[match.end():].strip()
        key = rest.casefold()
        if rest and key not in seen:
            seen.add(key)
            candidates.append(rest)
    return candidates


def _utility_archive_route(archive: Path, metadata: dict) -> tuple[str, str] | None:
    """Return a managed utility route based on the archive/metadata title."""
    titles = [archive.stem, *(
        _metadata_value(metadata, {key})
        for key in ("name", "modname", "mod_name", "title")
    )]
    titles = [title.strip() for title in titles if isinstance(title, str)]
    candidates = [candidate for title in titles for candidate in _utility_title_candidates(title)]
    for key, route, pattern, reason in UTILITY_ARCHIVES:
        # "MWSE" at the end of a mod title identifies its required runtime.
        if any(pattern.fullmatch(candidate) for candidate in (titles if key == "mwse" else candidates)):
            return route, reason
    return None


# One classifier for "this archive is a standalone tool, not a mod": the named utilities above, the Tidy
# blacklist (its built-in patterns plus mwmanager_vortex_tidy_blacklist.txt) and a layout rule. Every install
# and deploy path asks it, so a tool never reaches Data Files or the game root through a side door.
TOOL_ACTION = "Install or run this standalone tool yourself; MWManager does not deploy it."
TIDY_BLACKLIST_FILE = "mwmanager_vortex_tidy_blacklist.txt"     # vortex_tidy's BLACKLIST_FILE under MWManager
TOOL_PROGRAM_SUFFIXES = frozenset({".exe", ".dll"})
# Folders and file types that only exist inside Data Files: an archive with any of them is game content.
DATA_FILES_FOLDERS = frozenset({
    "data files", "meshes", "textures", "icons", "sound", "music", "splash", "bookart", "fonts", "mwse",
    "video", "shaders", "distantland", "sounds",
})
DATA_FILES_SUFFIXES = frozenset({
    ".esp", ".esm", ".bsa", ".omwaddon", ".omwscripts", ".nif", ".kf", ".dds", ".tga", ".bmp", ".wav",
    ".mp3",
})
_TIDY_BUILTINS: dict[str, tuple] = {}


def _tidy_builtin_patterns() -> tuple[list[str], list[str]]:
    """vortex_tidy's BLACKLIST and BLACKLIST_EXTRA, read from its source (not imported: importing Tidy has
    side effects, and its file is never edited here)."""
    import ast
    source = Path(__file__).with_name("vortex_tidy.py")
    try:
        stamp = source.stat().st_mtime_ns
    except OSError:
        return [], []
    cached = _TIDY_BUILTINS.get(str(source))
    if cached and cached[0] == stamp:
        return list(cached[1]), list(cached[2])
    found = {"BLACKLIST": [], "BLACKLIST_EXTRA": []}
    try:
        tree = ast.parse(source.read_text(encoding="utf-8", errors="replace"))
    except (OSError, SyntaxError, ValueError):
        return [], []
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name) \
                and node.targets[0].id in found:
            try:
                value = ast.literal_eval(node.value)
            except ValueError:
                continue
            found[node.targets[0].id] = [str(v) for v in value if isinstance(v, str)]
    _TIDY_BUILTINS[str(source)] = (stamp, found["BLACKLIST"], found["BLACKLIST_EXTRA"])
    return list(found["BLACKLIST"]), list(found["BLACKLIST_EXTRA"])


def tool_blacklist_patterns(manager: Path | None) -> list[str]:
    """The Tidy blacklist as Tidy reads it: its built-in patterns, then the lines of MWManager's blacklist file
    (or Tidy's starter patterns while that file does not exist)."""
    builtin, extra = _tidy_builtin_patterns()
    patterns = list(builtin)
    path = Path(manager) / TIDY_BLACKLIST_FILE if manager else None
    if path is None or not path.is_file():
        return patterns + extra
    try:
        lines = path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    except OSError:
        return patterns + extra
    patterns += [line.strip() for line in lines if line.strip() and not line.strip().startswith((";", "#"))]
    return patterns


def tool_layout_detail(names) -> str | None:
    """Why a payload is a tool by its layout: it sits entirely above Data Files (no plugin, no archive, no
    Data Files folder or asset) and includes programs (.exe/.dll). None when it is not."""
    files = [str(n).replace("\\", "/").strip("/") for n in names or ()
             if n and not str(n).endswith(("/", "\\"))]
    programs = [f for f in files if Path(f).suffix.casefold() in TOOL_PROGRAM_SUFFIXES]
    if not programs:
        return None
    for name in files:
        parts = [part.casefold() for part in name.split("/")]
        if any(part in DATA_FILES_FOLDERS for part in parts[:-1]) or \
                Path(name).suffix.casefold() in DATA_FILES_SUFFIXES:
            return None
    shown = ", ".join(sorted(programs, key=str.casefold)[:3]) + (", ..." if len(programs) > 3 else "")
    return f"payload sits outside Data Files and includes programs ({shown})"


def classify_tool_archive(archive, metadata: dict | None, names, manager: Path | None,
                          titles=()) -> dict | None:
    """{"route", "reason", "detail"} when an archive (or a staged package) is a standalone tool, else None.
    reason is the user-facing line; detail (which rule matched) is for the logs."""
    archive = Path(archive)
    metadata = metadata or {}
    utility = _utility_archive_route(archive, metadata)
    if utility:
        return {"route": utility[0], "reason": utility[1],
                "detail": f"{archive.name}: named standalone utility (route {utility[0]})"}
    names = list(names or ())
    candidates = [archive.stem, archive.name, *[str(t) for t in titles if t]]
    candidates += [_metadata_value(metadata, {k}) for k in ("name", "modname", "mod_name", "title")]
    candidates += sorted({str(n).replace("\\", "/").strip("/").split("/")[0] for n in names if str(n).strip("/\\")})
    folded = {c.strip().casefold() for title in candidates if isinstance(title, str)
              for c in _utility_title_candidates(title) if c.strip()}
    for pattern in tool_blacklist_patterns(manager):
        hit = next((c for c in sorted(folded) if fnmatch.fnmatchcase(c, pattern.casefold())), None)
        if hit:
            return {"route": "tool", "reason": TOOL_ACTION,
                    "detail": f"{archive.name}: '{hit}' matches the Tidy blacklist pattern '{pattern}'"}
    layout = tool_layout_detail(names)
    if layout:
        return {"route": "tool", "reason": TOOL_ACTION, "detail": f"{archive.name}: {layout}"}
    return None


def _log_tool_detail(tool: dict) -> None:
    print("MWMANAGER-DETAIL: standalone tool skipped: " + str(tool.get("detail") or ""), flush=True)


def staged_tool_detail(package: Path, plugin_label: str, manager: Path | None) -> dict | None:
    """classify_tool_archive for a staged package: the files deploy_package would place."""
    package = Path(package)
    names = []
    for base, dirs, files in os.walk(package):
        dirs[:] = [d for d in dirs if d.casefold() not in SKIP_DIRS]
        for name in files:
            names.append((Path(base) / name).relative_to(package).as_posix())
    return classify_tool_archive(Path(str(plugin_label or package.name)), None, names, manager,
                                 titles=(package.name,))


def _compression_ratio_is_anomaly(path: str, expanded: int, packed: int) -> bool:
    """True when a member looks like a zip bomb, not a highly compressible game asset."""
    if expanded < COMPRESSION_RATIO_SAMPLE_BYTES or packed <= 0:
        return False
    if expanded / packed < COMPRESSION_RATIO_LIMIT:
        return False
    suffix = Path(str(path).replace("\\", "/")).suffix.casefold()
    if suffix in GAME_ASSET_COMPRESSION_SUFFIXES:
        return expanded >= COMPRESSION_RATIO_ASSET_MIN_BYTES
    return True


def _is_bounded_block_compressed_dds(archive: zipfile.ZipFile, member: zipfile.ZipInfo) -> bool:
    if Path(member.filename).suffix.casefold() != ".dds" or member.flag_bits & 1:
        return False
    from mwdialog_media import dds_info, dds_level_size

    try:
        with archive.open(member) as stream:
            info = dds_info(stream.read(148))
    except (OSError, RuntimeError, NotImplementedError, zipfile.BadZipFile):
        return False
    if not info:
        return False
    width, height, mip_count, header_size, block_size, _ = info
    if not block_size or not (1 <= width <= 4096 and 1 <= height <= 4096):
        return False
    if mip_count > max(width, height).bit_length():
        return False
    return member.file_size == header_size + sum(
        dds_level_size(max(1, width >> level), max(1, height >> level), block_size, None)
        for level in range(mip_count)
    )


def _scan_problem_text(risk: dict, utility_reason: str | None = None) -> str:
    """User-facing scan problem: prefer a utility route, and never dump a payload wall."""
    high = [finding for finding in (risk.get("findings") or [])
            if finding.get("severity") == "high"]
    if utility_reason:
        return utility_reason
    payloads = [finding for finding in high if finding.get("code") == "suspicious_payload"]
    others = [finding for finding in high if finding.get("code") != "suspicious_payload"]
    parts = [finding["message"] for finding in others]
    if len(payloads) > 5:
        example = payloads[0].get("path") or ""
        parts.append(
            f"Archive contains {len(payloads)} executable, library, or script files"
            + (f" (for example {example})" if example else "")
            + ". This is not deployed as a plugin and needs review or a utility installer."
        )
    else:
        parts.extend(finding["message"] for finding in payloads)
    return "; ".join(parts)


_ADDON_PACKAGE_RE = re.compile(
    r"(?i)(?:^|[^A-Za-z0-9])(?:missing\s+files(?:\s+plus\s+extras)?|plus\s+extras|"
    r"optional\s+files|hotfix(?:es)?|add[- ]?ons?|extras?)(?:$|[^A-Za-z0-9])"
)
_TITLE_NOISE_RE = re.compile(
    r"(?i)(?:\d{10,}|\d{4}-\d{2}-\d{2}t\d{2}-\d{2}z|"
    r"missing\s+files(?:\s+plus\s+extras)?|plus\s+extras|optional\s+files|"
    r"hotfix(?:es)?|add[- ]?ons?|extras?)"
)


def _package_role(item: dict) -> str:
    name = Path(item.get("archive") or "").name
    return "addon" if _ADDON_PACKAGE_RE.search(Path(name).stem) else "main"


def _plugin_name_set(item: dict) -> set[str]:
    return {name.casefold() for name in item.get("plugins") or []}


def _package_title_key(item: dict) -> str:
    stem = Path(item.get("archive") or "").stem
    stem = _TITLE_NOISE_RE.sub(" ", stem)
    words = [word for word in re.split(r"[^A-Za-z0-9]+", stem.casefold())
             if word and not word.isdigit()]
    return " ".join(words)


def _similar_package_title(left: dict, right: dict) -> bool:
    a, b = _package_title_key(left), _package_title_key(right)
    if not a or not b:
        return False
    if a == b:
        return True
    return a.startswith(b + " ") or b.startswith(a + " ")


def _same_package_line(kept: dict, other: dict) -> bool:
    """True when the two archives look like versions of the same package, not complements or variants."""
    kept_plugins, other_plugins = _plugin_name_set(kept), _plugin_name_set(other)
    if kept_plugins and other_plugins:
        return bool(kept_plugins == other_plugins
                    or kept_plugins <= other_plugins
                    or other_plugins <= kept_plugins)
    if kept_plugins or other_plugins:
        # A plugin-bearing main and a pluginless extras pack complement each other.
        return False
    return _similar_package_title(kept, other)


def _archive_supersedes(kept: dict, other: dict) -> bool:
    """Whether a higher-ranked `kept` archive should drop `other` for the same Nexus id."""
    if _package_role(kept) != _package_role(other):
        return False
    return _same_package_line(kept, other)


def _preferred_nexus_archives(items: list[dict]) -> list[dict]:
    """Keep the newest file of the same package role; do not drop a main for an add-on or a variant."""
    groups = {}
    anonymous = []
    for item in items:
        mod_id = str(item.get("nexus_mod_id") or "").strip()
        if not mod_id:
            anonymous.append(item)
            continue
        groups.setdefault(mod_id, []).append(item)
    kept = list(anonymous)
    for group in groups.values():
        ranked = sorted(group, key=lambda item: _archive_rank(Path(item["archive"])), reverse=True)
        chosen = []
        for item in ranked:
            if any(_archive_supersedes(existing, item) for existing in chosen):
                continue
            chosen.append(item)
        kept.extend(chosen)
    order = {id(item): index for index, item in enumerate(items)}
    return sorted(kept, key=lambda item: order[id(item)])


HELPER_SCRIPT_EXTENSIONS = {".bat", ".cmd", ".ps1"}
# Asset and script trees where a script may be game payload and still needs review.
GAME_RELEVANT_PATH_PARTS = {
    "meshes", "textures", "icons", "splash", "fonts", "sound", "sounds", "music",
    "video", "shaders", "shader", "bookart", "distantland", "mwse", "scripts",
    "animations", "animation",
}


def _allowed_script_payload(name: str) -> bool:
    """Scripts below OpenMW/Morrowind script trees are plugin payload, not tools."""
    parts = [part.casefold() for part in Path(name).parts]
    suffix = Path(name).suffix.casefold()
    if suffix in SCRIPT_PAYLOAD_EXTENSIONS and "scripts" in parts:
        return True
    if suffix in {".lua", ".dll"} and "mwse" in parts:
        return True
    return False


def _in_game_relevant_path(name: str) -> bool:
    """True when the member sits in a game asset or script tree, not Docs, Tools, or Data Files root."""
    parts = [part.casefold() for part in Path(name.replace("\\", "/")).parts]
    if parts and parts[0] in {"docs", "documentation", "tools", "tool", "utilities", "utility"}:
        return False
    return any(part in GAME_RELEVANT_PATH_PARTS for part in parts[:-1])


def _helper_script_payload(name: str) -> bool:
    """A .bat/.cmd/.ps1 uninstall or helper that is not game payload and should be dropped, not reviewed."""
    suffix = Path(name).suffix.casefold()
    if suffix not in HELPER_SCRIPT_EXTENSIONS:
        return False
    if _allowed_script_payload(name) or _in_game_relevant_path(name):
        return False
    return True


def _dropped_helper_scripts(names: list[str]) -> list[str]:
    normalized = [name.replace("\\", "/").lstrip("/") for name in names]
    return sorted({name for name in normalized if _helper_script_payload(name)}, key=str.casefold)


def _blocked_archive_payloads(names: list[str]) -> list[str]:
    normalized = [name.replace("\\", "/").lstrip("/") for name in names]
    return sorted(
        {name for name in normalized
         if Path(name).suffix.casefold() in BLOCKED_PAYLOAD_EXTENSIONS
         and not any(part.casefold() == "docs" for part in Path(name).parts)
         and not any("openmw" in part.casefold() for part in Path(name).parts[:-1])
         and not _allowed_script_payload(name)},
        key=str.casefold,
    )


ALLOWED_PAYLOADS_FILE = "mwmanager_allowed_payloads.json"


def allowed_payloads(manager: Path) -> dict[str, list[str]]:
    """{archive file name, casefolded: [member paths]} the user chose to install although they are executables,
    libraries or scripts (a modder's utility shipped inside an otherwise normal mod)."""
    try:
        data = json.loads((Path(manager) / ALLOWED_PAYLOADS_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def allow_payloads(manager: Path, archive: str | Path, payloads: list[str]) -> None:
    """Approve exact archive members for extraction into quarantine, never for deployment."""
    data = allowed_payloads(manager)
    data[Path(archive).name.casefold()] = sorted(set(data.get(Path(archive).name.casefold(), [])) | set(payloads),
                                                  key=str.casefold)
    (Path(manager) / ALLOWED_PAYLOADS_FILE).write_text(json.dumps(data, indent=2), encoding="utf-8")



PAYLOAD_OVERRIDE_FILE = "mwmanager_payload_overrides.json"
CHOICE_APPROVE_ALL = "approve_all"
CHOICE_DECLINE = "decline"
CHOICE_INSTALL_WITHOUT = "install_without_executables"

LEGITIMATE_PLUGIN_SUFFIXES = {".esp", ".esm", ".omwaddon", ".omwscripts", ".bsa"}
LEGITIMATE_ASSET_DIRS = {"meshes", "textures", "sound", "sounds", "music"}
INJECTOR_DLL_NAMES = frozenset({"d3d8.dll", "d3d9.dll", "dxgi.dll", "dinput8.dll"})
RESHADE_NAMES = frozenset({"reshade.ini", "reshade32.dll", "reshade64.dll", "reshade.dll"})
ENB_NAMES = frozenset({"enbseries.ini", "enblocal.ini", "enbseries.dll", "enbinjector.exe"})


def _posix_member(name: str) -> str:
    return str(name or "").replace("\\", "/").lstrip("/")


def _member_parts(name: str) -> list[str]:
    path = Path(_posix_member(name))
    return [part.casefold() for part in path.parts]


def _is_game_root_support_member(name: str) -> bool:
    parts = _member_parts(name)
    return bool(parts) and parts[0] in {folder.casefold() for folder in GAME_ROOT_FOLDERS}


def _is_injector_or_reshade_member(name: str) -> bool:
    """True for engine injectors and ReShade/ENB files that would install above Data Files.

    Files under an allowed game-root support folder such as mge3/ are not injectors.
    """
    if _is_game_root_support_member(name):
        return False
    path = Path(_posix_member(name))
    base = path.name.casefold()
    stem = path.stem.casefold()
    parts = _member_parts(name)
    if base in INJECTOR_DLL_NAMES or base in RESHADE_NAMES or base in ENB_NAMES:
        return True
    if base.startswith("reshade") and path.suffix.casefold() in {".dll", ".exe", ".ini", ".fx", ".fxh"}:
        return True
    if "reshade" in parts or "enbseries" in parts:
        return True
    if stem.startswith("enb") and path.suffix.casefold() in {".dll", ".exe", ".ini", ".fx", ".fxh"}:
        return True
    return False


def is_injector_or_reshade_archive(names: list[str]) -> bool:
    return any(_is_injector_or_reshade_member(name) for name in names)


def has_legitimate_game_payload(names: list[str]) -> bool:
    """True when the archive has plugin, MWSE Lua, BSA, mesh/texture/sound, or MGE support content."""
    for name in names:
        path = Path(_posix_member(name))
        if not path.name or path.name.endswith("/"):
            continue
        suffix = path.suffix.casefold()
        parts = _member_parts(name)
        if _is_game_root_support_member(name):
            return True
        if suffix in LEGITIMATE_PLUGIN_SUFFIXES:
            return True
        if suffix == ".lua" and "mwse" in parts:
            return True
        if any(part in LEGITIMATE_ASSET_DIRS for part in parts[:-1]):
            if suffix not in BLOCKED_PAYLOAD_EXTENSIONS:
                return True
    return False


def payload_prompt_kind(names: list[str]) -> str:
    """'plugin' for the three-choice prompt; 'programs' for the extra-strong warning."""
    if is_injector_or_reshade_archive(names):
        return "programs"
    if has_legitimate_game_payload(names):
        return "plugin"
    return "programs"


def _named_payload_list(payloads: list[str], limit: int = 6) -> str:
    names = [_posix_member(name) for name in payloads if name]
    if not names:
        return "listed files"
    if len(names) <= limit:
        return ", ".join(names)
    shown = ", ".join(names[:limit])
    return f"{shown}, and {len(names) - limit} more"


def payload_user_message(archive_name: str, payloads: list[str], kind: str, *,
                         choice: str | None = None, injector: bool = False) -> str:
    """One plain user-facing line for a payload review or a remembered choice."""
    archive_name = Path(archive_name).name
    listed = _named_payload_list(payloads)
    if kind == "programs":
        if choice == CHOICE_DECLINE:
            return (f"Declined {archive_name} because it contains no Morrowind content for Data Files, "
                    f"only programs or scripts: {listed}.")
        if choice == CHOICE_APPROVE_ALL:
            return (f"Approved programs or scripts in {archive_name} for quarantine only: {listed}. "
                    "Nothing is installed above Data Files.")
        if choice == CHOICE_INSTALL_WITHOUT:
            return (f"Will not install {archive_name}: it contains no Morrowind plugin content for Data Files, "
                    f"only programs or scripts: {listed}.")
        if injector:
            return (f"{archive_name} contains no Morrowind plugin content for Data Files — only programs "
                    f"or injector, ReShade, or ENB files ({listed}). These would install above Data Files, "
                    "which MWManager does not do. Do not install this archive unless you trust the source.")
        return (f"{archive_name} contains no Morrowind plugin, MWSE Lua, BSA, or mesh, texture, or sound "
                f"content for Data Files — only programs or scripts ({listed}). Do not install it unless "
                "you trust the source.")
    if choice == CHOICE_INSTALL_WITHOUT:
        return (f"Installing {archive_name} without executable, library, or script files: {listed}.")
    if choice == CHOICE_APPROVE_ALL:
        return (f"Approved executable, library, or script files in {archive_name} for quarantine: {listed}.")
    if choice == CHOICE_DECLINE:
        return (f"Declined {archive_name} because it contains executable, library, or script files: {listed}.")
    return (f"{archive_name} contains a Morrowind plugin or game assets plus executable, library, or script "
            f"files: {listed}. You can approve all of it, decline the archive, or install without those files.")


def payload_overrides(manager: Path) -> dict:
    try:
        data = json.loads((Path(manager) / PAYLOAD_OVERRIDE_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def payload_override_for(manager: Path, archive: str | Path) -> dict | None:
    key = Path(archive).name.casefold()
    data = payload_overrides(manager)
    entry = data.get(key)
    if isinstance(entry, dict) and entry.get("choice"):
        return entry
    allowed = allowed_payloads(manager).get(key)
    if allowed:
        return {"choice": CHOICE_APPROVE_ALL, "payloads": list(allowed)}
    return None


def remember_payload_override(manager: Path, archive: str | Path, choice: str,
                              payloads: list[str], *, kind: str = "plugin",
                              injector: bool = False) -> str:
    """Remember a per-archive payload choice, log it, and return the user-facing line."""
    if choice not in {CHOICE_APPROVE_ALL, CHOICE_DECLINE, CHOICE_INSTALL_WITHOUT}:
        raise ValueError(f"Unknown payload choice: {choice}")
    manager = Path(manager)
    manager.mkdir(parents=True, exist_ok=True)
    key = Path(archive).name.casefold()
    data = payload_overrides(manager)
    data[key] = {
        "choice": choice,
        "payloads": [_posix_member(name) for name in payloads],
        "kind": kind,
    }
    (manager / PAYLOAD_OVERRIDE_FILE).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    if choice == CHOICE_APPROVE_ALL:
        allow_payloads(manager, archive, payloads)
    else:
        allowed = allowed_payloads(manager)
        if key in allowed:
            del allowed[key]
            (manager / ALLOWED_PAYLOADS_FILE).write_text(json.dumps(allowed, indent=2) + "\n", encoding="utf-8")
    message = payload_user_message(archive, payloads, kind, choice=choice, injector=injector)
    print(message, flush=True)
    print("MWMANAGER-DETAIL: remembered payload choice " + choice + " for " + Path(archive).name, flush=True)
    return message


def classify_payload_review(item: dict) -> dict:
    """Kind, default choice, and user-facing text for the payload review dialog."""
    names = list((item.get("archive_risk") or {}).get("member_names") or [])
    payloads = list(item.get("payload_candidates") or item.get("blocked_payloads") or [])
    kind = item.get("payload_kind") or payload_prompt_kind(names)
    injector = is_injector_or_reshade_archive(names)
    default = CHOICE_INSTALL_WITHOUT if kind == "plugin" else CHOICE_DECLINE
    return {
        "kind": kind,
        "injector": injector,
        "payloads": payloads,
        "default": default,
        "requires_confirm": kind == "programs",
        "message": payload_user_message(item.get("archive") or "archive", payloads, kind, injector=injector),
    }


def _deployment_target(data_dir: Path, rel: Path, *, root_kind: str | None = None,
                       label: str = "Deployment target") -> Path:
    """Resolve a staged relative path: mge3/ goes beside Morrowind.exe; everything else under Data Files."""
    rel = Path(rel)
    if root_kind is None:
        root_kind = "game" if (rel.parts and rel.parts[0].casefold() in GAME_ROOT_FOLDERS) else "data_files"
    if root_kind == "game":
        if not rel.parts or rel.parts[0].casefold() not in {folder.casefold() for folder in GAME_ROOT_FOLDERS}:
            raise ValueError(f"{label} is not an allowed game-root support folder: {rel}")
        return _safe_child(Path(data_dir).resolve().parent, rel, label=label)
    return _safe_child(data_dir, rel, label=label)


def _operation_root_kind(rel: Path, *, root_kind: str | None = None) -> str:
    if root_kind:
        return root_kind
    return "game" if (rel.parts and rel.parts[0].casefold() in GAME_ROOT_FOLDERS) else "data_files"

def apply_payload_override_to_item(item: dict, manager: Path | None = None) -> dict:
    """Apply a remembered payload choice, or keep the archive blocked pending a review."""
    names = list((item.get("archive_risk") or {}).get("member_names") or [])
    candidates = list(item.get("payload_candidates") or item.get("blocked_payloads") or [])
    if not item.get("payload_candidates"):
        item["payload_candidates"] = list(candidates)
    kind = payload_prompt_kind(names) if names else (item.get("payload_kind") or "plugin")
    item["payload_kind"] = kind
    injector = is_injector_or_reshade_archive(names)
    item["injector_archive"] = injector
    override = payload_override_for(manager, item.get("archive") or "") if manager else None
    choice = (override or {}).get("choice")
    if not candidates:
        item.setdefault("dropped_payloads", [])
        item.setdefault("dropped_helpers", [])
        return item
    if choice == CHOICE_APPROVE_ALL:
        item["allowed_payloads"] = list(candidates)
        item["blocked_payloads"] = []
        item["dropped_payloads"] = []
        item["dropped_helpers"] = []
        item["payload_choice"] = choice
    elif choice == CHOICE_INSTALL_WITHOUT:
        item["allowed_payloads"] = []
        item["blocked_payloads"] = []
        item["dropped_payloads"] = list(candidates)
        item["dropped_helpers"] = list(candidates)
        item["payload_choice"] = choice
    elif choice == CHOICE_DECLINE:
        item["allowed_payloads"] = []
        item["blocked_payloads"] = list(candidates)
        item["dropped_payloads"] = []
        item["dropped_helpers"] = []
        item["payload_choice"] = choice
        item["blocked"] = True
    else:
        item["blocked_payloads"] = list(candidates)
        item["dropped_payloads"] = []
        item["dropped_helpers"] = []
        item["payload_choice"] = None
        item["blocked"] = True
    risk = item.get("archive_risk") or {}
    skipped = {name.casefold() for name in (item.get("allowed_payloads") or []) + (item.get("dropped_payloads") or [])}
    leftover_high = []
    for finding in risk.get("findings") or []:
        if finding.get("severity") != "high":
            continue
        if finding.get("code") == "suspicious_payload" and str(finding.get("path") or "").casefold() in skipped:
            continue
        leftover_high.append(finding)
    payload_line = payload_user_message(
        item.get("archive") or "archive",
        item.get("blocked_payloads") or item.get("dropped_payloads") or item.get("allowed_payloads") or candidates,
        kind, choice=choice, injector=injector,
    )
    other = [finding["message"] for finding in leftover_high if finding.get("code") != "suspicious_payload"]
    if item.get("utility_route"):
        item["blocked"] = True
        if not (item.get("problem") and (
                "not deployed as a plugin" in item["problem"]
                or "root utility deployment is not available" in item["problem"]
                or TOOL_ACTION in item["problem"])):
            item["problem"] = _scan_problem_text(risk, None) or item.get("problem") or payload_line
        return item
    still_high = bool(other)
    if choice in {CHOICE_APPROVE_ALL, CHOICE_INSTALL_WITHOUT} and not still_high:
        item["blocked"] = False
        item["problem"] = payload_line if choice == CHOICE_INSTALL_WITHOUT else (payload_line or "")
    elif item.get("blocked_payloads") or still_high or choice == CHOICE_DECLINE:
        item["blocked"] = True
        item["problem"] = "; ".join(p for p in (other + [payload_line] if item.get("blocked_payloads") or choice == CHOICE_DECLINE else other) if p)
    return item


def _risk_finding(severity: str, code: str, message: str, **details) -> dict:
    finding = {"severity": severity, "code": code, "message": message}
    finding.update(details)
    return finding


def _technical_flag(value) -> bool:
    return str(value or "").strip().casefold() in {"+", "yes", "true", "on", "1"}


def _technical_size(value) -> int:
    try:
        return max(0, int(str(value).replace(",", "").strip()))
    except (TypeError, ValueError):
        return 0


def _technical_link_value(value) -> bool:
    return bool(str(value or "").strip()) and str(value).strip().casefold() not in {
        "-", "0", "false", "no", "none",
    }


def _seven_zip_member_is_link(record: dict[str, str]) -> bool:
    attributes = str(record.get("attributes", "")).casefold()
    mode = str(record.get("mode", "")).casefold()
    link_type = str(record.get("link type", "")).casefold()
    return bool(
        _technical_link_value(record.get("symbolic link")) or
        _technical_link_value(record.get("hard link")) or
        "symbolic link" in attributes or "reparse" in attributes or
        link_type in {"symbolic", "hard", "junction"} or
        mode.startswith(("l", "j"))
    )


def analyze_archive(item: dict, manager: Path) -> dict:
    """Inspect an archive without extracting it and return structured risk findings."""
    archive = Path(item["archive"])
    seven_zip = _seven_zip(manager)
    names, inspection_error = _members(archive, seven_zip)
    findings = []
    if inspection_error:
        findings.append(_risk_finding(
            "high", "archive_inspection_error",
            f"Archive could not be inspected: {inspection_error}",
        ))

    unsafe, collisions = _member_preflight(names)
    findings.extend(_risk_finding("high", "unsafe_member_path", message)
                    for message in unsafe)
    findings.extend(_risk_finding("high", "path_collision", message)
                    for message in collisions)

    if not item.get("trusted_prerequisite"):
        allowed = {name.casefold() for name in item.get("allowed_payloads") or ()}
        omitted = {name.casefold() for name in (item.get("dropped_payloads") or item.get("dropped_helpers") or ())}
        for payload in (p for p in _blocked_archive_payloads(names)
                        if p.casefold() not in allowed and p.casefold() not in omitted):
            findings.append(_risk_finding(
                "high", "suspicious_payload",
                f"Archive contains executable, library, or script payload: {payload}",
                path=payload,
            ))
        for payload in (item.get("dropped_payloads") or item.get("dropped_helpers") or []):
            findings.append(_risk_finding(
                "info", "dropped_payload",
                f"Installing without executable, library, or script file (not deployed): {payload}",
                path=payload,
            ))

    expanded_bytes = member_count = 0
    encrypted_paths = set()
    link_paths = set()
    solid = False
    if not inspection_error and _uses_zip_reader(archive):
        try:
            with zipfile.ZipFile(archive) as zf:
                infos = zf.infolist()
                member_count = len(infos)
                for info in infos:
                    expanded_bytes += max(0, info.file_size)
                    mode = info.external_attr >> 16
                    is_link = stat.S_ISLNK(mode)
                    # 0x400 is FILE_ATTRIBUTE_REPARSE_POINT in ZIP MS-DOS attributes.
                    is_reparse = bool(info.external_attr & 0x400)
                    if is_link or is_reparse:
                        link_paths.add(info.filename)
                    if info.flag_bits & 0x1:
                        encrypted_paths.add(info.filename)
                    ratio = info.file_size / max(1, info.compress_size)
                    if (not info.is_dir() and _compression_ratio_is_anomaly(
                            info.filename, info.file_size, info.compress_size)
                            and not _is_bounded_block_compressed_dds(zf, info)):
                        findings.append(_risk_finding(
                            "high", "compression_ratio_anomaly",
                            f"Member has an unusually high compression ratio ({ratio:.1f}:1): "
                            f"{info.filename}",
                            path=info.filename, ratio=round(ratio, 2),
                            expanded_bytes=info.file_size, packed_bytes=info.compress_size,
                        ))
                    if info.file_size > MAX_EXPANDED_MEMBER_BYTES:
                        findings.append(_risk_finding(
                            "high", "oversized_member",
                            f"Member expands beyond the safety limit: {info.filename}",
                            path=info.filename, expanded_bytes=info.file_size,
                        ))
        except (OSError, zipfile.BadZipFile) as exc:
            findings.append(_risk_finding(
                "high", "archive_inspection_error",
                f"Archive details could not be inspected: {exc}",
            ))
    elif not inspection_error:
        archive_record, records, detail_error = _seven_zip_listing(archive, seven_zip)
        if detail_error:
            findings.append(_risk_finding(
                "high", "archive_inspection_error",
                f"Archive details could not be inspected: {detail_error}",
            ))
        else:
            member_count = len(records)
            all_records = [archive_record, *records]
            solid = any(_technical_flag(record.get("solid")) for record in all_records)
            for record in records:
                path = record.get("path", "")
                size = _technical_size(record.get("size"))
                packed = _technical_size(record.get("packed size"))
                expanded_bytes += size
                if (_technical_flag(record.get("encrypted"))
                        or "encrypted" in str(record.get("method", "")).casefold()
                        or "aes" in str(record.get("method", "")).casefold()):
                    encrypted_paths.add(path)
                if any(_technical_link_value(record.get(field)) for field in
                       ("symbolic link", "hard link", "reparse", "reparse point")):
                    link_paths.add(path)
                elif _seven_zip_member_is_link(record):
                    link_paths.add(path)
                if (record.get("packed size") is not None and packed
                        and _compression_ratio_is_anomaly(path, size, packed)):
                    ratio = size / max(1, packed)
                    findings.append(_risk_finding(
                        "high", "compression_ratio_anomaly",
                        f"Member has an unusually high compression ratio ({ratio:.1f}:1): {path}",
                        path=path, ratio=round(ratio, 2),
                        expanded_bytes=size, packed_bytes=packed,
                    ))
                if size > MAX_EXPANDED_MEMBER_BYTES:
                    findings.append(_risk_finding(
                        "high", "oversized_member",
                        f"Member expands beyond the safety limit: {path}",
                        path=path, expanded_bytes=size,
                    ))
            if (not encrypted_paths and any(
                    _technical_flag(record.get("encrypted"))
                    or "aes" in str(record.get("method", "")).casefold()
                    for record in all_records)):
                encrypted_paths.add("")

    for path in sorted(encrypted_paths, key=str.casefold):
        findings.append(_risk_finding(
            "high", "encrypted_member",
            "Archive or member is encrypted" + (f": {path}" if path else ""),
            **({"path": path} if path else {}),
        ))
    for path in sorted(link_paths, key=str.casefold):
        findings.append(_risk_finding(
            "high", "link_member",
            f"Archive contains a symbolic link, hard link, junction, or reparse point: {path}",
            path=path,
        ))
    if solid:
        findings.append(_risk_finding(
            "medium", "solid_archive",
            "Archive is solid; one corrupted member can affect extraction of later members.",
        ))
    if member_count > MAX_ARCHIVE_MEMBERS:
        findings.append(_risk_finding(
            "high", "excessive_member_count",
            f"Archive contains an excessive number of members: {member_count}",
            member_count=member_count,
        ))
    if expanded_bytes > MAX_EXPANDED_ARCHIVE_BYTES:
        findings.append(_risk_finding(
            "high", "oversized_archive",
            f"Archive expands beyond the safety limit: {expanded_bytes} bytes",
            expanded_bytes=expanded_bytes,
        ))
    try:
        archive_bytes = archive.stat().st_size
    except OSError:
        archive_bytes = 0
    if archive_bytes > LARGE_ARCHIVE_BYTES:
        findings.append(_risk_finding(
            "medium", "large_archive",
            f"Archive is unusually large and may require significant disk and time: "
            f"{archive_bytes} bytes",
            archive_bytes=archive_bytes,
        ))

    high = [finding for finding in findings if finding["severity"] == "high"]
    return {
        "archive": str(archive),
        "safe": not high,
        "blocked": bool(high),
        "findings": findings,
        "member_names": names,
        "member_count": member_count or len(names),
        "expanded_bytes": expanded_bytes,
        "archive_bytes": archive_bytes,
        "high_severity_findings": high,
    }


def _canonical_plugin_name(name: str) -> str:
    renamed = PLUGIN_RENAMES.get(name.casefold())
    if renamed:
        return renamed
    if Path(name).suffix.casefold() == ".esp" and re.sub(r"[^a-z0-9]", "", Path(name).stem.casefold()) == "anthologysolstheim":
        return "AnthologySolstheimPatched.esp"
    return name


def _safe_name(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._ -]+", "_", value).strip(" .") or "plugin-archive"


def _path_is_link(path: Path) -> bool:
    if path.is_symlink():
        return True
    is_junction = getattr(path, "is_junction", None)
    try:
        return bool(is_junction and is_junction())
    except OSError:
        return True


def _safe_child(root: Path, relative: Path, *, label: str) -> Path:
    """Return a contained path whose existing components below root are not links or junctions."""
    relative = Path(relative)
    if not relative.parts or relative.anchor or ".." in relative.parts:
        raise ValueError(f"{label} is not a safe relative path: {relative}")
    root = Path(root).resolve()
    target = root / relative
    cursor = root
    for part in relative.parts:
        cursor = cursor / part
        try:
            entry = cursor.lstat()
        except (FileNotFoundError, NotADirectoryError):
            break
        tag = getattr(entry, "st_reparse_tag", 0)
        if stat.S_ISLNK(entry.st_mode) or (tag and tag == stat.IO_REPARSE_TAG_MOUNT_POINT):
            raise ValueError(f"{label} crosses a symbolic link or junction: {cursor}")
        if getattr(entry, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            try:
                cursor.resolve().relative_to(root)
            except ValueError as exc:
                raise ValueError(f"{label} escapes its root: {cursor}") from exc
    try:
        target.resolve().relative_to(root)
    except ValueError as exc:
        raise ValueError(f"{label} escapes its root: {target}") from exc
    return target


def _relative_to_root_identity(path: Path, root: Path, *, label: str) -> Path:
    """Resolve an absolute legacy path under a trusted root, including equivalent Windows path spellings."""
    path, root = Path(path), Path(root)
    if not path.is_absolute():
        raise ValueError(f"{label} is not an absolute path: {path}")
    try:
        relative = path.relative_to(root)
    except ValueError:
        relative = None
    if relative is not None:
        return relative

    parts = []
    current = path
    while True:
        try:
            if os.path.samefile(current, root):
                relative = Path(*reversed(parts))
                if relative.parts:
                    return relative
                break
        except OSError:
            pass
        parent = current.parent
        if parent == current:
            break
        parts.append(current.name)
        current = parent
    raise ValueError(f"{label} is outside its trusted root: {path}")


def _assert_no_links(root: Path) -> None:
    for base, dirs, files in os.walk(root):
        here = Path(base)
        for name in dirs + files:
            path = here / name
            if _path_is_link(path):
                raise ValueError(f"Archive contains a symbolic link or junction: "
                                 f"{path.relative_to(root)}")


def _seven_zip_link_members(seven_zip: str, archive: Path) -> list[str]:
    result = subprocess.run([seven_zip, "l", "-slt", "-ba", "--", str(archive)],
                            capture_output=True, text=True, errors="replace", timeout=180,
                            **_quiet_subprocess_options())
    if result.returncode:
        raise RuntimeError((result.stderr or result.stdout or
                            f"7-Zip exited {result.returncode}")[-3000:])
    linked, current, fields = [], None, {}

    def finish():
        nonlocal current, fields
        attributes = str(fields.get("attributes", "")).lower()
        mode = str(fields.get("mode", "")).lower()
        if current and (
                _technical_link_value(fields.get("symbolic link")) or
                _technical_link_value(fields.get("hard link")) or
                "symbolic link" in attributes or "reparse" in attributes or
                "reparse point" in attributes or mode.startswith(("l", "j"))):
            linked.append(current)
        current, fields = None, {}

    for line in result.stdout.splitlines():
        if not line.strip():
            finish()
            continue
        key, separator, value = line.partition(" = ")
        if not separator:
            continue
        key, value = key.strip().casefold(), value.strip()
        fields[key] = value
        if key == "path":
            if current:
                finish()
            current = value
            fields["path"] = value
    finish()
    return linked


def _archive_metadata(archive: Path) -> dict:
    """Read adjacent Vortex metadata when available; tolerate its absence or schema changes."""
    candidates = [archive.with_suffix(archive.suffix + ".meta"), archive.with_suffix(".meta"),
                  archive.parent / (archive.name + ".meta")]
    for path in candidates:
        try:
            text = path.read_text(encoding="utf-8-sig")
            data = json.loads(text)
            if isinstance(data, dict):
                return data
        except (OSError, ValueError):
            continue
    return {}


def _nexus_ids_from_archive_name(archive: Path) -> tuple[str | None, str | None]:
    """Recover Nexus IDs from the conventional Nexus download filename suffix.

    Vortex does not create an adjacent .meta file for every download. Nexus archive
    names commonly end in ``-<mod id>-<version>-<file id>``; version components
    may themselves be separated by hyphens.
    """
    stem = archive.stem
    match = re.search(
        r"-(?P<modid>\d{4,})-(?P<version>(?:[A-Za-z][A-Za-z0-9.]*|\d{1,3})"
        r"(?:-(?:[A-Za-z][A-Za-z0-9.]*|\d{1,3}))*)-(?P<fileid>\d{6,})$",
        stem,
    )
    if not match:
        # Newer Nexus names: "<name> <mod id> <version> <upload time> <tag>", with no file id
        match = re.search(r"\s(?P<modid>\d{3,})\s\S+\s\d{4}-\d{2}-\d{2}T\d{2}-\d{2}Z(?:\s|$)", stem)
        return (match.group("modid"), None) if match else (None, None)
    return match.group("modid"), match.group("fileid")


def _apply_nexus_id_fallback(item: dict, archive: Path, manager: Path | None = None, *, search=None,
                             cache: dict | None = None) -> None:
    """Fill missing IDs from the archive name while preserving Vortex metadata values. With `manager`, an archive
    still without an ID goes on to nexus_ids.resolve: Vortex's own records, then (with `search`) a Nexus search,
    else it is marked as not a Nexus mod; item["nexus_id_source"] says which answered. A mod the user marked
    personal gets no ID, nexus_id_source "personal" and item["personal"]."""
    mod_id, file_id = _nexus_ids_from_archive_name(archive)
    if not item.get("nexus_mod_id") and mod_id:
        item["nexus_mod_id"] = mod_id
    if not item.get("nexus_file_id") and file_id:
        item["nexus_file_id"] = file_id
    if manager is not None:
        import nexus_ids
        nexus_ids.apply(item, manager, search=search, cache=cache)


def _metadata_value(data: dict, keys: set[str]):
    """Find a Vortex metadata value without assuming one exact schema version."""
    if isinstance(data, dict):
        for key, value in data.items():
            if key.casefold() in keys and value not in (None, ""):
                return value
        for value in data.values():
            found = _metadata_value(value, keys) if isinstance(value, dict) else None
            if found is not None:
                return found
    return None


def _download_timestamp(metadata: dict, fallback: float) -> float:
    value = _metadata_value(metadata, {"downloadedat", "downloadtime", "downloaded", "filetime", "timestamp"})
    if isinstance(value, (int, float)):
        value = float(value)
        return value / 1000 if value > 10_000_000_000 else value
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
        except ValueError:
            pass
    return fallback


def _scan_cache_fingerprint(archive: Path) -> dict:
    """Use archive and adjacent Vortex metadata stats to invalidate cached inspection."""
    def signature(path: Path):
        try:
            stat = path.stat()
            return {"path": str(path.resolve()).casefold(), "size": stat.st_size,
                    "mtime_ns": stat.st_mtime_ns}
        except OSError:
            return None

    metadata_paths = [archive.with_suffix(archive.suffix + ".meta"), archive.with_suffix(".meta"),
                      archive.parent / (archive.name + ".meta")]
    return {"archive": signature(archive),
            "metadata": [value for value in (signature(path) for path in metadata_paths) if value]}


def _read_archive_scan_cache(manager: Path) -> dict:
    try:
        value = json.loads((manager / "archive_scan_cache.json").read_text(encoding="utf-8"))
        if value.get("version") == ARCHIVE_SCAN_CACHE_VERSION and isinstance(value.get("entries"), dict):
            return value["entries"]
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return {}


def _write_archive_scan_cache(manager: Path, entries: dict) -> None:
    path = manager / "archive_scan_cache.json"
    temporary = path.with_suffix(".json.tmp")
    try:
        temporary.write_text(json.dumps({"version": ARCHIVE_SCAN_CACHE_VERSION, "entries": entries},
                                        separators=(",", ":")) + "\n", encoding="utf-8")
        os.replace(temporary, path)
    except (OSError, TypeError, ValueError):
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass


def scan_archives(downloads: Path, manager: Path, progress=None,
                  installed_plugins: set[str] | None = None,
                  refresh_cache: bool = False, nexus_search=None) -> list[dict]:
    """`nexus_search`: nexus_ids.NexusSearch (or a fake) to look up archives neither their name nor Vortex
    identifies; None leaves those unresolved for a later scan."""
    import nexus_ids
    id_cache = nexus_ids.read_cache(manager)
    seven_zip = _seven_zip(manager)
    archives = sorted((p for p in downloads.rglob("*") if p.is_file()
                       and p.suffix.casefold() in ARCHIVE_EXTENSIONS
                       and not any(part.startswith(".") for part in p.relative_to(downloads).parts)),
                      key=lambda p: (p.stat().st_mtime_ns, p.name.casefold()))
    found = []
    old_cache = {} if refresh_cache else _read_archive_scan_cache(manager)
    new_cache = {}
    allowed_by_archive = allowed_payloads(manager)
    for index, archive in enumerate(archives, 1):
        cache_key = str(archive.resolve()).casefold()
        fingerprint = _scan_cache_fingerprint(archive)
        cached = old_cache.get(cache_key)
        allowed = allowed_by_archive.get(archive.name.casefold(), [])
        if (cached and cached.get("fingerprint") == fingerprint and isinstance(cached.get("item"), dict)
                and cached["item"].get("allowed_payloads", []) == allowed):
            if progress:
                progress(f"Using cached scan {index} of {len(archives)}: {archive.name}")
            item = cached["item"]
            _apply_nexus_id_fallback(item, archive, manager, search=nexus_search, cache=id_cache)
            apply_payload_override_to_item(item, manager)
            found.append(item)
            new_cache[cache_key] = cached
            continue
        if progress:
            progress(f"Inspecting archive {index} of {len(archives)}: {archive.name}")
        risk = analyze_archive({"archive": str(archive), "allowed_payloads": allowed}, manager)
        names = risk["member_names"]
        error = "; ".join(finding["message"] for finding in risk["findings"]
                          if finding["code"] == "archive_inspection_error") or None
        normalized = [name.replace("\\", "/").lstrip("/") for name in names]
        payload_candidates = _blocked_archive_payloads(names)
        blocked_payloads = [p for p in payload_candidates
                            if p.casefold() not in {a.casefold() for a in allowed}]
        archive_plugins = sorted({Path(name).name for name in normalized
                                  if Path(name).suffix.casefold() in {".esp", ".esm"}}, key=str.casefold)
        plugin_masters = {}
        if not risk["blocked"]:
            for archive_plugin in archive_plugins:
                plugin = _canonical_plugin_name(archive_plugin)
                masters, master_error = _archive_esm_masters(archive, archive_plugin, manager, names)
                if not master_error:
                    plugin_masters[plugin] = [
                        MASTER_RENAMES.get(master.casefold(), master) for master in masters
                    ]
        plugins = sorted({_canonical_plugin_name(name) for name in archive_plugins}, key=str.casefold)
        unsafe, collisions = _member_preflight(names)
        assets = [name for name in normalized if name and not name.endswith("/")
                  and Path(name).suffix.casefold() not in {".esp", ".esm", ".bsa", ".txt", ".md", ".html"}
                  and not any(part.casefold() in SKIP_DIRS for part in Path(name).parts)]
        has_mwse = any("mwse" in name.casefold().split("/") for name in normalized)
        has_fomod = any(Path(name).name.casefold() == "moduleconfig.xml" and "fomod" in name.casefold()
                        for name in normalized)
        bain_dirs = {Path(name).parts[0] for name in normalized if Path(name).parts
                     and re.match(r"^\d{2,3}(?:\s|[-_.])", Path(name).parts[0])}
        replacer = bool(plugins and assets and any("meshes/" in ("/" + n.casefold()) for n in normalized))
        try:
            stat = archive.stat()
            mtime = stat.st_mtime
            size = stat.st_size
        except OSError:
            mtime, size = 0, 0
        metadata = _archive_metadata(archive)
        utility = classify_tool_archive(archive, metadata, names, manager)
        if utility:
            _log_tool_detail(utility)
        item = {"archive": str(archive), "archive_plugins": archive_plugins,
                "plugins": plugins, "plugin_masters": plugin_masters,
                "asset_count": len(assets), "asset_bytes": size, "download_time": mtime,
                "archive_rank": list(_archive_rank(archive)),
                "nexus_mod_id": _metadata_value(metadata, {"modid", "mod_id", "nexusmodid"}),
                "nexus_file_id": _metadata_value(metadata, {"fileid", "file_id", "nexusfileid"}),
                "has_mwse": has_mwse,
                "has_fomod": has_fomod, "has_bain": bool(bain_dirs), "replacer": replacer,
                "utility_route": utility["route"] if utility else None,
                "utility_detail": utility["detail"] if utility else None,
                "blocked_payloads": blocked_payloads, "allowed_payloads": allowed,
                "payload_candidates": payload_candidates,
                "payload_kind": payload_prompt_kind(names),
                "dropped_helpers": [],
                "dropped_payloads": [],
                "archive_risk": risk,
                "blocked": bool(risk["blocked"] or utility),
                "problem": _scan_problem_text(risk, utility["reason"] if utility else None),
                "vortex_metadata": metadata}
        item["download_time"] = _download_timestamp(metadata, mtime)
        _apply_nexus_id_fallback(item, archive, manager, search=nexus_search, cache=id_cache)
        apply_payload_override_to_item(item, manager)
        found.append(item)
        new_cache[cache_key] = {"fingerprint": fingerprint, "item": item}
    _write_archive_scan_cache(manager, new_cache)
    if id_cache:
        nexus_ids.write_cache(manager, id_cache)
    for item in found:
        has_landmass_master = any(Path(name).suffix.casefold() == ".esm" for name in item["plugins"])
        large = has_landmass_master or item["asset_count"] >= 500 or (item["asset_count"] >= 150 and item["plugins"])
        item["large"] = large
        item["category"] = (0 if item["has_mwse"] and not item["plugins"] else
                            1 if item["plugins"] and large and not item["replacer"] else
                            2 if item["plugins"] and not item["replacer"] else
                            3 if item["replacer"] else 4)
        item["rank"] = (item["category"],
                        -(int(item["has_mwse"]) + int(item["has_fomod"] or item["has_bain"])),
                        -item["asset_count"], -item["download_time"], item["archive"].casefold())
    return deduplicate_and_order(found, installed_plugins or set(), manager)


def _missing_masters_are_in_optional_components(item: dict, missing_plugins: set[str]) -> bool:
    """Allow option review when the main payload is viable and only separate add-ons lack masters."""
    paths = {}
    for member in item.get("archive_risk", {}).get("member_names", []):
        parts = _member_parts(member)
        if parts and Path(parts[-1]).suffix in {".esm", ".esp"}:
            name = _canonical_plugin_name(parts[-1]).casefold()
            paths.setdefault(name, []).append(parts[:-1])

    def is_base(folders):
        wrappers = set(folders) - {"data files"}
        return not wrappers or all(
            part == "base mod" or re.fullmatch(r"0{2,3}[ _.-]*core", part) for part in wrappers
        )

    def is_optional(folders):
        return not is_base(folders) and any(
            re.search(r"\b(?:add[ -]?ons?|patches|optional)\b", part)
            or re.fullmatch(r"(?!00)\d{2}[a-z][a-z0-9_-]*", part)
            for part in folders
        )

    selected = {name.casefold() for name in item["selected_plugins"]}
    has_base = any(any(is_base(folders) for folders in paths.get(name, []))
                   for name in selected - missing_plugins)
    return has_base and all(
        paths.get(name) and all(is_optional(folders) for folders in paths[name])
        for name in missing_plugins
    )


def deduplicate_and_order(items: list[dict], installed_plugins: set[str], manager: Path) -> list[dict]:
    """Keep the newest Vortex file for each Nexus mod and plugin, then topologically order masters."""
    def as_tuple(value):
        return tuple(as_tuple(part) if isinstance(part, list) else part for part in value) if isinstance(value, list) else value

    deployed_ranks = {}
    for deployment in _read_deployment_state(manager).get("deployments", []):
        rank = as_tuple(deployment.get("rank"))
        if not rank:
            continue
        for plugin in deployment.get("plugins", []):
            previous = deployed_ranks.get(plugin.casefold())
            if not previous or rank > previous:
                deployed_ranks[plugin.casefold()] = rank
    without_old_mods = _preferred_nexus_archives(items)

    latest_plugin_archive = {}
    for item in without_old_mods:
        for plugin in item["plugins"]:
            key = plugin.casefold()
            current = latest_plugin_archive.get(key)
            if current is None or _archive_rank(Path(item["archive"])) > _archive_rank(Path(current["archive"])):
                latest_plugin_archive[key] = item
    filtered = []
    for item in without_old_mods:
        stale = [name for name in item["plugins"]
                 if (latest_plugin_archive.get(name.casefold()) is not item
                     or (name.casefold() in deployed_ranks
                         and as_tuple(item["archive_rank"]) <= deployed_ranks[name.casefold()]))]
        if item["plugins"] and len(stale) == len(item["plugins"]):
            continue
        item["superseded_plugins"] = stale
        # If a multi-plugin archive mixes current and stale plugin versions, retain only
        # current plugin files during install, and surface the condition in the picker.
        item["selected_plugins"] = [name for name in item["plugins"] if name not in stale]
        item["has_duplicate_plugin_payload"] = bool(stale)
        if stale:
            item["problem"] = "; ".join(filter(None, (item.get("problem"),
                "Superseded plugin file(s) will be moved under Off: " + ", ".join(stale))))
        filtered.append(item)

    provider = {}
    for item in filtered:
        for plugin in item.get("selected_plugins", []):
            provider[plugin.casefold()] = item
    installed = {name.casefold() for name in installed_plugins}
    deps = {id(item): set() for item in filtered}
    missing = {id(item): {} for item in filtered}
    for item in filtered:
        for plugin, masters in item.get("plugin_masters", {}).items():
            if plugin not in item.get("selected_plugins", []):
                continue
            for master in masters:
                key = master.casefold()
                if key in installed:
                    continue
                parent = provider.get(key)
                if parent is None:
                    missing[id(item)].setdefault(plugin.casefold(), set()).add(master)
                elif parent is not item:
                    deps[id(item)].add(id(parent))
    for item in filtered:
        missing_by_plugin = missing[id(item)]
        if missing_by_plugin:
            names = ", ".join(sorted(set().union(*missing_by_plugin.values()), key=str.casefold))
            if (item.get("has_fomod") or item.get("has_bain")
                    or _missing_masters_are_in_optional_components(item, set(missing_by_plugin))):
                note = f"Master requirements are checked after options: {names}"
            else:
                item["blocked"] = True
                note = f"Missing required master(s): {names}"
            item["problem"] = "; ".join(filter(None, (item.get("problem"), note)))

    # Stable topological ordering: requirements first, otherwise preserve the auto-install score.
    pending = list(filtered)
    ordered = []
    completed = set()
    while pending:
        ready = [item for item in pending if deps[id(item)] <= completed]
        if not ready:
            cycle_names = [name for item in pending for name in item.get("selected_plugins", [])]
            for item in pending:
                item["blocked"] = True
                item["problem"] = "; ".join(filter(None, (item.get("problem"),
                                           "Required-master cycle: " + ", ".join(cycle_names))))
            ordered.extend(sorted(pending, key=lambda item: item["rank"]))
            break
        chosen = min(ready, key=lambda item: item["rank"])
        ordered.append(chosen)
        completed.add(id(chosen))
        pending.remove(chosen)
    annotate_exclusive_conflicts(ordered, manager)
    return ordered


def present_exclusive_mods(items, manager: Path | None) -> list[dict]:
    """Nexus ids currently in the install set, already deployed, or already staged."""
    import exclusive_mods

    present = []
    seen = set()

    def add(nexus_id, name="", source="", archive=None):
        number = exclusive_mods._as_nexus_id(nexus_id)
        if not number or number in seen:
            return
        seen.add(number)
        present.append({
            "nexus_id": number,
            "name": name or "",
            "source": source,
            "archive": archive,
        })

    for item in items or []:
        archive = item.get("archive")
        label = str(item.get("label") or item.get("archive_label") or "")
        if not label and archive:
            label = Path(archive).stem
        add(item.get("nexus_mod_id") or item.get("nexus_id"), label, "archive", archive)
        if archive and not item.get("nexus_mod_id") and not item.get("nexus_id"):
            add(exclusive_mods.nexus_id_from_package_name(Path(archive).name),
                label, "archive", archive)

    if manager is not None:
        for entry in list_deployments(manager):
            label = str(entry.get("label") or "")
            add(entry.get("nexus_mod_id"), label, "deployed",
                entry.get("archive") or entry.get("staging_package"))
            for field in (entry.get("staging_package"), entry.get("archive")):
                if field and not entry.get("nexus_mod_id"):
                    add(exclusive_mods.nexus_id_from_package_name(Path(field).name),
                        label or Path(field).stem, "deployed", field)
        staging = Path(manager) / "staging" / "plugins"
        try:
            folders = list(staging.iterdir()) if staging.is_dir() else []
        except OSError:
            folders = []
        for folder in folders:
            if folder.is_dir() and not folder.name.startswith("."):
                add(exclusive_mods.nexus_id_from_package_name(folder.name),
                    folder.name, "staged")
    return present


def annotate_exclusive_conflicts(items, manager: Path | None = None) -> list[dict]:
    """Mark exclusive peers as blocked without dropping or unchecking either one."""
    import exclusive_mods

    conflicts = exclusive_mods.exclusive_conflicts(present_exclusive_mods(items, manager))
    if not conflicts:
        return []
    exclusive_mods.log_exclusive_conflicts(conflicts)
    by_id = {nexus_id: conflict for conflict in conflicts for nexus_id in conflict["ids"]}
    for item in items or []:
        nexus_id = exclusive_mods._as_nexus_id(item.get("nexus_mod_id") or item.get("nexus_id"))
        if not nexus_id and item.get("archive"):
            nexus_id = exclusive_mods.nexus_id_from_package_name(Path(item["archive"]).name)
        conflict = by_id.get(nexus_id)
        if not conflict:
            continue
        item["exclusive_conflict"] = True
        item["blocked"] = True
        problem = conflict["message"]
        existing = str(item.get("problem") or "").strip()
        if existing and problem not in existing:
            item["problem"] = existing + "; " + problem
        else:
            item["problem"] = problem
    return conflicts



def count_bsa_assets(package: Path) -> int:
    count = 0
    for base, dirs, files in os.walk(package):
        rel = Path(base).relative_to(package)
        parts = list(rel.parts)
        while parts and parts[0].casefold() in {"00 data files", "data files"}:
            parts.pop(0)
        dirs[:] = [d for d in dirs if d.casefold() not in SKIP_DIRS]
        if parts and parts[0].casefold() in BSA_FOLDERS:
            count += sum(1 for name in files if not name.startswith(".")
                         and Path(name).suffix.casefold() in BSA_EXTENSIONS)
    return count


def apply_plugin_compatibility(package: Path) -> list[str]:
    """Remaster legacy TR_Data headers and normalize the Anthology Solstheim plugin name."""
    changed = []
    plugin_paths = []
    for base, dirs, files in os.walk(package):
        dirs[:] = [directory for directory in dirs if directory.casefold() not in SKIP_DIRS]
        plugin_paths.extend(Path(base) / name for name in files
                            if Path(name).suffix.casefold() in {".esp", ".esm"})

    for path in plugin_paths:
        try:
            original = path.read_bytes()
        except OSError:
            continue
        if len(original) < 16 or original[:4] != b"TES3":
            continue
        header_end = 16 + int.from_bytes(original[4:8], "little")
        if header_end > len(original):
            continue
        pos = 16
        header = bytearray()
        rewrites = []
        while pos + 8 <= header_end:
            tag = original[pos:pos + 4]
            size = int.from_bytes(original[pos + 4:pos + 8], "little")
            stop = pos + 8 + size
            if stop > header_end:
                header.clear()
                break
            payload = original[pos + 8:stop]
            if tag == b"MAST":
                master = payload.split(b"\0", 1)[0].decode("cp1252", "replace")
                replacement = MASTER_RENAMES.get(master.casefold())
                if replacement:
                    payload = replacement.encode("cp1252") + (b"\0" if payload.endswith(b"\0") else b"")
                    rewrites.append(f"{master} → {replacement}")
            header.extend(tag + len(payload).to_bytes(4, "little") + payload)
            pos = stop
        if pos != header_end or not header:
            continue
        if rewrites:
            # Off is a package-level non-deploy tree; the reason is "plugin repairs".
            backup = Path(OL.find_original(str(package), path.name) or
                          OL.off_path(str(package), "plugin repairs", path.name, hint=path.stem))
            backup.parent.mkdir(parents=True, exist_ok=True)
            if not backup.exists():
                shutil.copy2(path, backup)
            body = bytes(header) + original[header_end:]
            rewritten = b"TES3" + len(header).to_bytes(4, "little") + original[8:16] + body
            temp = path.with_suffix(path.suffix + ".mwmanager-tmp")
            temp.write_bytes(rewritten)
            os.replace(temp, path)
            changed.append(f"{path.name}: " + ", ".join(rewrites))

    for path in plugin_paths:
        target_name = _canonical_plugin_name(path.name)
        if target_name.casefold() == path.name.casefold() or not path.exists():
            continue
        target = path.with_name(target_name)
        if target.exists():
            raise FileExistsError(f"Cannot rename {path.name}: {target.name} already exists in the staged package.")
        path.rename(target)
        changed.append(f"{path.name} → {target.name}")
    return changed


def pack_package_assets(package: Path, plugin_name: str, manager: Path, progress=None) -> list[Path]:
    from major_master_deploy import _pack_assets, find_bsapack
    tool = find_bsapack()
    if not tool:
        raise FileNotFoundError("bsapack.dej.exe was not found in MWManager's tools folder or on PATH.")
    return _pack_assets(package, plugin_name, tool, progress)


def blocked_deploy_notice(blocked: list[dict]) -> tuple[str, str]:
    """Title and body when the user tries to deploy archives that are still blocked.

    The dialog used to say every blocked archive was waiting on a path review, even
    when the only problem was a missing required master.
    """
    lines = []
    kinds = []
    for item in blocked:
        problem = str(item.get("problem") or "needs review")
        archive = Path(item.get("archive") or "archive").name
        lines.append(f"{archive}: {problem}")
        parts = [p.strip() for p in problem.split(";") if p.strip()]
        if item.get("exclusive_conflict") or any("enable only one" in p for p in parts):
            kinds.append("exclusive")
        elif item.get("utility_route") or any(
                "not deployed as a plugin" in p.casefold()
                or "root utility deployment is not available" in p.casefold()
                for p in parts):
            kinds.append("utility")
        elif item.get("blocked_payloads") or item.get("payload_kind") == "programs" or any(
                "only programs or scripts" in p.casefold()
                or "executable, library, or script" in p.casefold()
                or "do not install" in p.casefold()
                for p in parts):
            kinds.append("payload")
        elif parts and all(p.startswith("Missing required master(s):") for p in parts):
            kinds.append("masters")
        else:
            kinds.append("review")
    listing = "\n".join(lines[:8])
    if kinds and all(kind == "exclusive" for kind in kinds):
        messages = []
        for item in blocked:
            problem = str(item.get("problem") or "").strip()
            if problem and problem not in messages:
                messages.append(problem)
        return ("Incompatible mods",
                "\n".join(messages) or listing)
    if kinds and all(kind == "utility" for kind in kinds):
        return ("Standalone utility",
                "These archives are standalone utilities and are not deployed as plugins:\n\n" + listing)
    if kinds and all(kind == "payload" for kind in kinds):
        return ("Archive contains programs or scripts",
                "These archives cannot be deployed until you approve them, decline them, "
                "or install without the executable files:\n\n" + listing)
    if kinds and all(kind == "masters" for kind in kinds):
        return ("Missing required masters",
                "These archives cannot be deployed until their required masters are installed:\n\n" + listing)
    if kinds and all(kind == "review" for kind in kinds):
        return ("Archive needs review",
                "These archives cannot be deployed until their paths are reviewed:\n\n" + listing)
    return ("Archives cannot be deployed",
            "These archives cannot be deployed yet:\n\n" + listing)


def annotate_lua_conflicts(manager: Path, game_dir: Path | None = None) -> list[dict]:
    """Fingerprint staged and deployed MWSE Lua and emit user-actionable overlap lines."""
    try:
        import lua_fingerprint
    except ImportError:
        return []
    result = lua_fingerprint.check_lua_overlaps(manager, game_dir)
    return list(result.get("conflicts") or [])


def extract_archive(item: dict, destination: Path, manager: Path) -> Path:
    archive = Path(item["archive"])
    approved = set(item.get("allowed_payloads") or ())
    approved.update(allowed_payloads(Path(manager)).get(archive.name.casefold(), []))
    item = {**item, "allowed_payloads": sorted(approved, key=str.casefold)}
    risk = analyze_archive(item, manager)
    # every caller, including the ones that pass only {"archive": ...}: a tool is never unpacked for deployment
    # (the prerequisite installer's MWSE/MGE XE archives are the one trusted exception)
    utility = None
    if not item.get("trusted_prerequisite"):
        names = risk.get("member_names")
        if names is None:
            names = _members(archive, _seven_zip(manager))[0]
        utility = classify_tool_archive(archive, item.get("vortex_metadata") or _archive_metadata(archive),
                                        names, manager)
    if utility:
        _log_tool_detail(utility)
    if risk["blocked"] or item.get("blocked") or item.get("utility_route") or utility:
        reasons = _scan_problem_text(risk, utility["reason"] if utility else None)
        raise ValueError(
            f"Archive needs review: {archive.name}: "
            f"{reasons or item.get('problem') or 'unsafe archive'}"
        )
    destination = destination.resolve()
    if destination.exists():
        raise FileExistsError(f"Staging destination already exists: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.parent / f".{destination.name}.{uuid.uuid4().hex}.extracting"
    temporary.mkdir()
    try:
        if _uses_zip_reader(archive):
            with zipfile.ZipFile(archive) as zf:
                for entry in zf.infolist():
                    if entry.is_dir():
                        continue
                    if (stat.S_ISLNK(entry.external_attr >> 16)
                            or entry.external_attr & 0x400):
                        raise ValueError(f"Archive contains a symbolic or reparse link: "
                                         f"{entry.filename}")
                    target = _safe_child(temporary, Path(entry.filename.replace("\\", "/")),
                                         label="Archive member")
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with zf.open(entry) as src, target.open("wb") as dst:
                        shutil.copyfileobj(src, dst, 1024 * 1024)
        else:
            seven_zip = _seven_zip(manager)
            if not seven_zip:
                raise FileNotFoundError("7-Zip is required to extract this archive format.")
            linked = _seven_zip_link_members(seven_zip, archive)
            if linked:
                raise ValueError(f"Archive contains symbolic links or junctions: "
                                 + ", ".join(linked[:10]))
            result = subprocess.run([seven_zip, "x", f"-o{temporary}", "-y", "--", str(archive)],
                                    capture_output=True, text=True, errors="replace", timeout=7200,
                                    **_quiet_subprocess_options())
            if result.returncode:
                raise RuntimeError((result.stderr or result.stdout or
                                    f"7-Zip exited {result.returncode}")[-3000:])
        _assert_no_links(temporary)
        archive_mod, archive_file = _nexus_ids_from_archive_name(archive)
        mod_id = item.get("nexus_mod_id") or archive_mod
        if mod_id:
            file_id = item.get("nexus_file_id") or archive_file
            marker = {"archive": archive.name, "archive_path": str(archive.resolve()),
                      "NEXUS_MOD_ID": str(mod_id), "nexus_file_id": file_id,
                      "sha256": "" if file_id else _sha256_file(archive)}
            (temporary / ".mwmanager-stage.json").write_text(json.dumps(marker), encoding="utf-8")
        # Defender or the indexer can still hold freshly extracted files; renaming the folder then fails.
        for attempt in range(10):
            try:
                owner = next(
                    (Path(name).stem for name in item.get("plugins", []) if name),
                    destination.name,
                )
                quarantine = Path(OL.off_path(str(temporary), "executables", hint=owner))
                for payload in sorted(approved, key=str.casefold):
                    normalized = Path(payload.replace(chr(92), "/").lstrip("/"))
                    source = _safe_child(temporary, normalized, label="Approved payload")
                    if not source.is_file():
                        continue
                    target = _safe_child(quarantine, normalized, label="Quarantined payload")
                    target.parent.mkdir(parents=True, exist_ok=True)
                    source.replace(target)
                dropped = item.get("dropped_helpers")
                if dropped is None:
                    dropped = _dropped_helper_scripts(
                        [str(p.relative_to(temporary)) for p in temporary.rglob("*") if p.is_file()])
                for payload in dropped:
                    normalized = Path(str(payload).replace(chr(92), "/").lstrip("/"))
                    source = _safe_child(temporary, normalized, label="Dropped helper script")
                    if source.is_file():
                        print("Dropping non-game helper script: " + normalized.as_posix(), flush=True)
                        source.unlink()
                        parent = source.parent
                        while parent != temporary and parent.is_dir() and not any(parent.iterdir()):
                            parent.rmdir()
                            parent = parent.parent
                os.replace(temporary, destination)
                break
            except PermissionError:
                if attempt == 9:
                    raise
                time.sleep(1 + attempt)
    except BaseException:
        shutil.rmtree(temporary, ignore_errors=True)
        raise
    return destination


def _staged_deployment_relative(relative: Path) -> Path:
    folder = relative.parts[0].casefold()
    suffix = relative.suffix.casefold()
    if suffix == ".esp" and folder == "grass":
        return Path("Grass") / relative.name
    if suffix in {".esp", ".esm", ".bsa"} and folder not in GAME_ROOT_FOLDERS:
        return Path(relative.name)
    return relative


def staged_deployment_plugin_files(package: Path) -> dict[str, Path]:
    """Map plugin destinations to their sources using the deployment path rules."""
    plugins = {}
    for base, dirs, files in os.walk(package):
        dirs[:] = [name for name in dirs if name.casefold() not in SKIP_DIRS
                   and not _path_is_link(Path(base) / name)]
        for name in files:
            if name.startswith(".") or not name.casefold().endswith((".esm", ".esp")):
                continue
            source = Path(base) / name
            if _path_is_link(source):
                continue
            rel = _staged_deployment_relative(source.relative_to(package))
            if _operation_root_kind(rel) == "game":
                rel = Path("..") / rel
            plugins[rel.as_posix().casefold()] = (rel.as_posix(), source)
    return dict(sorted(plugins.values(), key=lambda item: item[0].casefold()))


def _deployment_backup_path(off_root: Path, relative: Path) -> Path:
    backup = off_root / relative
    stamp_length = len(".YYYYMMDD-HHMMSS")
    if len(os.path.abspath(backup)) + stamp_length < WINDOWS_MAX_PATH:
        backup = stamped_backup_path(backup)
        if len(os.path.abspath(backup)) < WINDOWS_MAX_PATH:
            return backup
    token = hashlib.sha256(relative.as_posix().casefold().encode("utf8")).hexdigest()[:20]
    return stamped_backup_path(off_root / f"short-{token}{relative.suffix}")


def deploy_package(package: Path, data_dir: Path, plugin_label: str,
                   protected_texture_file: Path | None = None, *,
                   transaction=None, manager: Path | None = None,
                   held_textures: dict[str, set[str]] | None = None,
                   paths_checked: bool = False,
                   providers: "deploy_sharing.ProviderIndex | None" = None) -> tuple[int, int, list[dict]]:
    """Deploy tidied files, retaining replacer textures against later unrelated overrides. With providers (and a
    transaction), a file whose exact bytes another tracked deployment already links at the target is recorded as
    a second provider ("shared") instead of being moved aside and relinked; it counts as skipped."""
    tool = staged_tool_detail(package, plugin_label, manager)
    if tool:
        _log_tool_detail(tool)
        raise ValueError(f"{plugin_label}: {tool['reason']}")
    if not paths_checked:
        check_deploy_path_lengths(package, data_dir, plugin_label)
    linked = skipped = 0
    operations = []
    pending_links = []
    pending_targets = set()
    data_root = data_dir.resolve()
    game_root = data_dir.parent.resolve()
    package_root = package.resolve()

    def record_link(source, target, backup, root_kind):
        nonlocal linked
        linked += 1
        deployed = target.stat()
        target_root = game_root if root_kind == "game" else data_root
        resolved_source, resolved_target = source.resolve(), target.resolve()
        resolved_backup = backup.resolve() if backup is not None else None
        operations.append({"source": str(resolved_source), "target": str(resolved_target),
                           "backup": str(resolved_backup) if resolved_backup is not None else None,
                           "source_relative": str(resolved_source.relative_to(package_root)),
                           "target_relative": str(resolved_target.relative_to(target_root)),
                           "target_root": root_kind,
                           "backup_relative": (str(resolved_backup.relative_to(package_root))
                                               if resolved_backup is not None else None),
                           "size": deployed.st_size, "mtime_ns": deployed.st_mtime_ns, "sha256": None})

    def record_shared(source, target, rel, root_kind, provider, source_sha256):
        info = source.stat()
        target_root = game_root if root_kind == "game" else data_root
        resolved_source, resolved_target = source.resolve(), target.resolve()
        handoff = _deployment_backup_path(off_root, rel).resolve()
        operations.append({"source": str(resolved_source), "target": str(resolved_target), "backup": None,
                           "source_relative": str(resolved_source.relative_to(package_root)),
                           "target_relative": str(resolved_target.relative_to(target_root)),
                           "target_root": root_kind, "backup_relative": None,
                           "size": info.st_size, "mtime_ns": info.st_mtime_ns, "sha256": source_sha256,
                           "shared": provider,
                           "handoff_backup_relative": str(handoff.relative_to(package_root))})

    def flush_links():
        if not pending_links:
            return
        records = transaction.link_many([(source, target, backup, None, None)
                                         for source, target, backup, _root_kind in pending_links])
        for (source, target, _backup, root_kind), record in zip(pending_links, records, strict=True):
            kept = Path(record["backup"]) if record.get("backup") else None
            record_link(source, target, kept, root_kind)
        pending_links.clear()
        pending_targets.clear()

    off_root = Path(OL.off_path(str(package), "replaced files", hint=_safe_name(Path(plugin_label).stem)))
    texture_paths, meshes = set(), {}
    for base, dirs, files in os.walk(package):
        kept = []
        for name in dirs:
            child = Path(base) / name
            if _path_is_link(child):
                raise ValueError(f"Staged package contains a symbolic link or junction: "
                                 f"{child.relative_to(package)}")
            if name.casefold() not in SKIP_DIRS:
                kept.append(name)
        dirs[:] = kept
        if protected_texture_file:
            for name in files:
                source = Path(base) / name
                rel = asset_key(source.relative_to(package))
                if source.suffix.casefold() == ".nif" and asset_path(rel, "meshes"):
                    if _path_is_link(source):
                        raise ValueError(f"Staged package contains a symbolic link or junction: {rel}")
                    meshes[rel] = source
                elif source.suffix.casefold() in TEXTURE_SUFFIXES and asset_path(rel, "textures"):
                    texture_paths.add(rel)
    protection = None
    delivered = set()
    if protected_texture_file and texture_paths:
        pack = pack_identity(package, _read_staged_archive_marker(package))
        protection = TextureProtection(protected_texture_file, data_dir, pack, meshes, texture_paths)
        protection.check_bundle()
    for base, dirs, files in os.walk(package):
        kept = []
        for name in dirs:
            child = Path(base) / name
            if _path_is_link(child):
                raise ValueError(f"Staged package contains a symbolic link or junction: "
                                 f"{child.relative_to(package)}")
            if name.casefold() not in SKIP_DIRS:
                kept.append(name)
        dirs[:] = kept
        for name in files:
            source = Path(base) / name
            rel = source.relative_to(package)
            if _path_is_link(source):
                raise ValueError(f"Staged package contains a symbolic link or junction: {rel}")
            try:
                source.resolve().relative_to(package.resolve())
            except ValueError as exc:
                raise ValueError(f"Staged package file escapes its package: {rel}") from exc
            if not rel.parts or name.startswith("."):
                continue
            rel = _staged_deployment_relative(rel)
            root_kind = _operation_root_kind(rel)
            target = _deployment_target(data_dir, rel, root_kind=root_kind)
            target.parent.mkdir(parents=True, exist_ok=True)
            loading_splash = is_loading_splash(rel)
            target_key = str(target).casefold()
            if loading_splash or target_key in pending_targets:
                flush_links()
            target = splash_deploy_target(source, target) if loading_splash else _on_disk_name(target)
            if paths_checked and max(len(str(source)), len(str(target))) >= WINDOWS_MAX_PATH:
                raise ValueError(f"Deployment path changed after preflight and exceeds MAX_PATH: {source} -> {target}")
            rel_key = asset_key(rel)
            track_texture = protection is not None and rel_key in texture_paths
            blocked_owners = protection.blocked_by(rel_key) if track_texture else set()
            if blocked_owners:
                if held_textures is not None:
                    held_textures[rel_key] = blocked_owners
                retained = Path(OL.off_path(str(package), "protected textures", str(rel),
                                            hint=_safe_name(Path(plugin_label).stem)))
                retained.parent.mkdir(parents=True, exist_ok=True)
                if transaction:
                    transaction.move(source, retained)
                else:
                    shutil.move(str(source), str(retained))
                skipped += 1
                continue
            if track_texture:
                delivered.add(rel_key)
            if target.is_file() and target.stat().st_size == source.stat().st_size:
                # Avoid hashing every large asset; exact same-file links are common during resume.
                try:
                    if os.path.samefile(source, target) or (loading_splash and _sha256_file(source) == _sha256_file(target)):
                        skipped += 1
                        continue
                except OSError:
                    pass
                if (providers is not None and transaction is not None and not loading_splash
                        and os.path.splitdrive(str(source.resolve()))[0].casefold()
                        == os.path.splitdrive(str(data_root))[0].casefold()):
                    provider = providers.lookup(target, package_root)
                    if provider:
                        source_sha256 = _sha256_file(source)
                        if source_sha256 == _sha256_file(target):
                            record_shared(source, target, rel, root_kind, provider, source_sha256)
                            skipped += 1
                            continue
            backup = None
            target_exists = target.exists()
            if target_exists:
                if not target.is_file():
                    raise IsADirectoryError(f"A directory blocks deployment of {target}")
                backup = _deployment_backup_path(off_root, rel)
                if not transaction:
                    _move_file(target, backup)
            elif transaction:
                backup = _deployment_backup_path(off_root, rel)
            if paths_checked and backup is not None and len(str(backup)) >= WINDOWS_MAX_PATH:
                raise ValueError(f"Deployment backup path exceeds MAX_PATH: {backup}")
            copied = os.path.splitdrive(str(source.resolve()))[0].casefold() != \
                os.path.splitdrive(str(data_dir.resolve()))[0].casefold()
            if transaction and not copied and not loading_splash:
                pending_links.append((source, target, backup, root_kind))
                pending_targets.add(target_key)
                if len(pending_links) >= 160:
                    flush_links()
                continue
            flush_links()
            if transaction:
                if copied:
                    tx_operation = transaction.copy(source, target, backup)
                else:
                    tx_operation = transaction.link(source, target, backup)
                backup = Path(tx_operation["backup"]) if tx_operation.get("backup") else None
            else:
                try:
                    os.link(source, target)
                except OSError:
                    shutil.copy2(source, target)
                    copied = True
            record_link(source, target, backup, root_kind)
    flush_links()
    if protection:
        protection.record(delivered, transaction)
    return linked, skipped, operations


def check_deploy_path_lengths(package: Path, data_dir: Path, plugin_label: str) -> None:
    """Fail before changing Data Files if deploy or staged cleanup would exceed classic MAX_PATH."""
    package = package.resolve()
    data_dir = data_dir.resolve()
    off_root = Path(OL.off_path(str(package), "replaced files", hint=_safe_name(Path(plugin_label).stem)))
    too_long = []
    seen = set()

    def check(path: Path) -> None:
        value = os.path.abspath(str(path))
        key = os.path.normcase(value)
        if key in seen:
            return
        seen.add(key)
        length = len(value)
        if length >= WINDOWS_MAX_PATH:
            too_long.append((length, value))

    for base, dirs, files in os.walk(package):
        base_path = Path(base)
        check(base_path)
        for directory in dirs:
            check(base_path / directory)
        for name in files:
            source = base_path / name
            check(source)  # staged tree may need removal after deploy, including skipped folders
            rel = source.relative_to(package)
            if any(part.casefold() in SKIP_DIRS for part in rel.parts) or name.startswith("."):
                continue
            rel = _staged_deployment_relative(rel)
            target = _deployment_target(data_dir, rel)
            if is_loading_splash(rel):
                target = splash_deploy_target(source, target)
            check(target)
            if target.exists() and source.suffix.casefold() != ".lua":
                check(_deployment_backup_path(off_root, rel))
    if too_long:
        too_long.sort(reverse=True)
        shown = too_long[:12]
        lines = [f"{length} characters: {path}" for length, path in shown]
        rename_plan = _plan_short_filenames(package, data_dir)
        if rename_plan:
            lines.extend(["", "Proposed short-name plan (not applied):"])
            lines.extend(f"{entry['relative_path']} -> {entry['suggested_name']} "
                         f"[ESP refs: {', '.join(entry['esp_refs']) or 'none found'}; "
                         f"ESM refs: {', '.join(entry['esm_refs']) or 'none found'}]"
                         for entry in rename_plan[:8])
        if len(too_long) > len(shown):
            lines.append(f"... and {len(too_long) - len(shown):,} additional overlong paths")
        raise ValueError(
            f"Deployment stopped before changing Data Files: {len(too_long):,} path(s) reach or exceed "
            f"the classic Windows {WINDOWS_MAX_PATH}-character path limit. Shorten the staging or game "
            "path, or enable long-path support for the tool and Windows, then retry. The proposed short-name "
            "plan is informational only; asset renames must update ESP references and route ESM changes through "
            "the core ESM patch.\n\n"
            + "\n".join(lines)
        )


def _plan_short_filenames(package: Path, data_dir: Path) -> list[dict]:
    """Plan deterministic asset basename shortening and identify plugin references; never edits files."""
    package, data_dir = package.resolve(), data_dir.resolve()
    plugins = []
    for base, dirs, files in os.walk(package):
        dirs[:] = [directory for directory in dirs if directory.casefold() not in SKIP_DIRS]
        plugins.extend(Path(base) / name for name in files
                       if Path(name).suffix.casefold() in {".esp", ".esm"})
    plugin_bytes = {}
    for path in plugins:
        try:
            plugin_bytes[path.name] = (path.suffix.casefold(), path.read_bytes().lower())
        except OSError:
            continue

    plan = []
    for base, dirs, files in os.walk(package):
        base_path = Path(base)
        dirs[:] = [directory for directory in dirs if directory.casefold() not in SKIP_DIRS]
        for name in files:
            source = base_path / name
            if name.startswith("."):
                continue
            rel = source.relative_to(package)
            target_rel = Path(name) if source.suffix.casefold() in {".esp", ".esm", ".bsa"} else rel
            target = data_dir / target_rel
            if max(len(os.path.abspath(source)), len(os.path.abspath(target))) < WINDOWS_MAX_PATH:
                continue
            extension = source.suffix
            parent_paths = [source.parent, target.parent]
            available = min(WINDOWS_MAX_PATH - 1 - len(os.path.abspath(parent)) - 1
                            for parent in parent_paths)
            stem = source.stem
            token = hashlib.sha256(str(rel).encode("utf-8", "replace")).hexdigest()[:8]
            room = available - len(extension) - len(token) - 1
            if room < 1:
                continue
            suggested = stem[:room] + "~" + token + extension
            old_name = name.encode("cp1252", "ignore").lower()
            esp_refs = sorted((plugin for plugin, (suffix, data) in plugin_bytes.items()
                               if suffix == ".esp" and old_name and old_name in data), key=str.casefold)
            esm_refs = sorted((plugin for plugin, (suffix, data) in plugin_bytes.items()
                               if suffix == ".esm" and old_name and old_name in data), key=str.casefold)
            plan.append({"relative_path": str(rel), "suggested_name": suggested,
                         "esp_refs": esp_refs, "esm_refs": esm_refs})
    return plan


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def remove_superseded_plugins(package: Path, item: dict) -> list[str]:
    """Keep old copies from multi-plugin archives out of Data Files."""
    stale = {name.casefold() for name in item.get("superseded_plugins", [])}
    moved = []
    if not stale:
        return moved
    for base, dirs, files in os.walk(package):
        dirs[:] = [directory for directory in dirs if directory.casefold() not in SKIP_DIRS]
        for filename in files:
            if filename.casefold() not in stale:
                continue
            source = Path(base) / filename
            rel = source.relative_to(package)
            root = Path(OL.off_path(str(package), "superseded plugins", hint=_safe_name(Path(filename).stem)))
            target = root / rel
            if len(os.path.abspath(target)) >= WINDOWS_MAX_PATH:
                # Archive wrapper folders do not need to be reproduced in Off.
                target = root / filename
            if target.exists():
                base_target = target
                target = target.with_name(target.stem + "_duplicate" + target.suffix)
                index = 2
                while target.exists():
                    target = base_target.with_name(f"{base_target.stem}_duplicate{index}{base_target.suffix}")
                    index += 1
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(source), str(target))
            moved.append(filename)
    return moved


def _deployment_state_path(manager: Path) -> Path:
    return manager / "plugin_deployments.json"


def _read_deployment_state(manager: Path, *, strict=False) -> dict:
    path = _deployment_state_path(manager)
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(value, dict) and isinstance(value.get("deployments"), list):
            return value
        raise ValueError(f"Invalid deployment manifest: {path}")
    except FileNotFoundError:
        pass
    except (OSError, ValueError, TypeError):
        if strict:
            raise
    return {"version": 1, "deployments": []}


def _write_deployment_state(manager: Path, state: dict) -> None:
    from workflow_safety import atomic_json
    atomic_json(_deployment_state_path(manager), state)


def deployment_label(item: dict, package: Path) -> str:
    """The name a deployment is listed under; its Data Files\\Off\\<name> folder comes from it."""
    archive = item.get("archive")
    return item.get("archive_label") or (Path(archive).name if archive else Path(package).name)


def altered_assets(data_dir: Path, label: str) -> Path:
    import mwmanager_journal
    return Path(data_dir).parent / mwmanager_journal.altered_folder(label)


def has_altered_assets(data_dir: Path, label: str) -> bool:
    folder = altered_assets(data_dir, label)
    return folder.is_dir() and any(path.is_file() for path in folder.rglob("*"))


def settle_altered_assets(data_dir: Path, label: str, choice: str) -> int:
    """At deployment: put a plugin's Altered Assets back over its fresh files ("restore"), delete them
    ("delete"), or leave them in Off ("skip"). Returns how many files were restored or deleted."""
    folder = altered_assets(data_dir, label)
    if choice not in ("restore", "delete") or not folder.is_dir():
        return 0
    files = [path for path in folder.rglob("*") if path.is_file()]
    if choice == "restore":
        for path in files:
            target = _safe_child(Path(data_dir), path.relative_to(folder), label="Altered asset")
            target.parent.mkdir(parents=True, exist_ok=True)
            os.replace(path, target)            # replaces the deployed link; not journaled, so it stays "altered"
    from mwmanager_journal import wipe_folder
    wipe_folder(folder)
    return len(files)



@contextlib.contextmanager
def _catalog(path):
    """sqlite3.connect(path) as a context that also closes the connection. A bare sqlite3 connection used as a
    context manager only commits: the file stayed open, so removing a deployment could not delete its catalog
    rollback copy and failed after the removal itself had finished (WinError 32, CR-28 stress run)."""
    connection = sqlite3.connect(path)
    try:
        with connection:
            yield connection
    finally:
        connection.close()

def _on_disk_name(path: Path) -> Path:
    """path under the name its file already has on disk, when only the letter case differs. A mod file deployed
    over Meshes\\f\\Furn_shrine_vivec_01.nif as furn_shrine_vivec_01.nif took the mod's case, and removing the mod
    restored the original under that case too (CR-28 stress run): the replacement keeps the on-disk name instead."""
    try:
        with os.scandir(path.parent) as entries:
            for entry in entries:
                if entry.name != path.name and entry.name.casefold() == path.name.casefold():
                    return path.with_name(entry.name)
    except OSError:
        pass
    return path


def _op_key(op: dict) -> str:
    return str(op.get("target_relative") or op.get("target") or "").replace("/", "\\").casefold()


def _merge_redeployment(deployments: list[dict], entry: dict) -> dict:
    """Record a deployment, folding it into the record of an earlier deployment of the same archive (or, for a
    staged-only package, the same staging folder). Deploying a package again after a stop or a restart added a
    second record with no operations (every file was already linked), so the recovery center and Remove Deployed
    Plugins listed the mod twice and removing one record left the other claiming the mod (CR-28 stress run).
    The merged record keeps the first record's id and, for a file both runs placed, the first run's backup: that
    is the file the mod replaced, not the mod's own earlier copy."""
    def same(other):
        if entry.get("archive"):
            return str(other.get("archive") or "").casefold() == str(entry["archive"]).casefold()
        return (not other.get("archive") and str(other.get("staging_package") or "").casefold()
                == str(entry.get("staging_package") or "").casefold())

    earlier = [other for other in deployments if same(other)]
    if not earlier:
        deployments.append(entry)
        return entry
    merged = earlier[0]
    operations = {}
    for other in earlier:
        for op in other.get("operations") or []:
            operations.setdefault(_op_key(op), op)
    for op in entry.get("operations") or []:
        key = _op_key(op)
        first = operations.get(key)
        if not first or first.get("shared"):
            operations[key] = op                # a second-provider record has no backup to keep
        elif op.get("shared"):
            pass                                # keep the earlier link record and the file it replaced
        else:
            operations[key] = {**op, "backup": first.get("backup"), "backup_relative": first.get("backup_relative")}
    registered = []
    for other in earlier + [entry]:
        for name in other.get("registered_archives") or []:
            if name not in registered:
                registered.append(name)
    merged.update({key: entry[key] for key in ("label", "deployed_at", "nexus_mod_id", "nexus_file_id", "rank",
                                               "plugins", "staging_package", "archives") if key in entry})
    merged["registered_archives"] = registered
    merged["operations"] = list(operations.values())
    deployments[:] = [other for other in deployments if other is merged or not same(other)]
    return merged


def record_deployment(manager: Path, item: dict, package: Path, operations: list[dict],
                      archives: list[Path], registrations: list[str], data_dir: Path | None = None,
                      *, state: dict | None = None) -> dict:
    """Record the package, using the caller's deployment state during a batch transaction if supplied."""
    save_now = state is None
    if save_now:
        state = _read_deployment_state(manager, strict=True)
    source_archive = item.get("archive")
    _apply_nexus_id_fallback(item, Path(source_archive), manager) if source_archive else None
    label = deployment_label(item, package)
    entry = {"id": uuid.uuid4().hex, "label": label,
             "deployed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
             "archive": str(Path(source_archive).resolve()) if source_archive and not item.get("staged_only") else None,
             "nexus_mod_id": item.get("nexus_mod_id"), "nexus_file_id": item.get("nexus_file_id"),
             "rank": item.get("archive_rank"), "plugins": item.get("selected_plugins", item.get("plugins", [])),
             "staging_package": str(package.resolve()),
             "archives": [path.name for path in archives],
             "registered_archives": registrations, "operations": operations}
    entry = _merge_redeployment(state["deployments"], entry)
    if data_dir is not None:
        import mwmanager_journal
        journal = mwmanager_journal.Journal(manager / "journal")
        entry["mod"] = journal.mod_key(package, source_archive)
    if save_now:
        _write_deployment_state(manager, state)
    if data_dir is not None:
        journal.record_deployment(       # a second provider changed nothing on disk: the first still owns it
            Path(data_dir).parent, [op for op in operations if not op.get("shared")],
            tool="plugin_install.py", tag="plugin-deployment",
            inputs={"archive": source_archive or label, "plugins": entry["plugins"]}, mod=entry["mod"],
            label=label)
    return entry


def index_deployment(manager: Path, data_dir: Path, plugins: list[str], archives: list[Path]) -> None:
    """Refresh the persistent record and BSA catalog after a package is deployed."""
    from major_master_deploy import _load_catalog
    catalog_module, catalog_dir = _load_catalog(manager)
    db_path = manager / "game_catalog.sqlite3"
    schema = catalog_dir / "schema.sql"
    active_order = []
    try:
        active_order = [line.strip() for line in (manager / "mwmanager_sort_order.txt").read_text(
            encoding="utf-8-sig").splitlines() if line.strip() and not line.lstrip().startswith(";")]
    except OSError:
        pass
    priority = {name.casefold(): index + 3 for index, name in enumerate(active_order)}
    with _catalog(db_path) as db:
        catalog_module.create_schema(db, schema)
        for index, plugin in enumerate(plugins):
            path = data_dir / plugin
            if path.is_file():
                catalog_module.index_esm(db, path, priority.get(plugin.casefold(), len(priority) + index + 3))
        for archive in archives:
            if archive.is_file():
                catalog_module.index_bsa(db, archive)


def list_deployments(manager: Path) -> list[dict]:
    return list(_read_deployment_state(manager)["deployments"])


def remove_deployments(manager: Path, data_dir: Path, deployment_ids: set[str]) -> dict:
    """Remove selected tracked links, restore replaced files, unregister their BSAs, and unindex them."""
    from major_master_deploy import unregister_archives
    manager, data_dir = manager.resolve(), data_dir.resolve()
    state = _read_deployment_state(manager)
    import mwmanager_journal
    kept, removed, restored, pending, unpack = [], 0, 0, [], []
    journal_records, altered_moves = [], []
    claims = deploy_sharing.claims_index(state, exclude=deployment_ids)
    plugin_staging = manager / "staging" / "plugins"
    handoffs, handed_over = [], 0
    journal = mwmanager_journal.Journal(manager / "journal")
    expected = journal.expected_state() if journal.has_baseline() else {}
    ini_path = data_dir.parent / "Morrowind.ini"
    catalog_path = manager / "game_catalog.sqlite3"
    state_path = _deployment_state_path(manager)
    touched_plugins = set()
    touched_archives = set()
    recoveries = []
    original_ini = ini_path.read_bytes() if ini_path.is_file() else None
    original_state = state_path.read_bytes() if state_path.is_file() else None
    catalog_backup = None
    if catalog_path.is_file():
        catalog_backup = manager / f".{catalog_path.name}.{uuid.uuid4().hex}.rollback"
        with _catalog(catalog_path) as source, _catalog(catalog_backup) as destination:
            source.backup(destination)

    try:
        for deployment in reversed(state["deployments"]):
            if deployment.get("id") not in deployment_ids:
                kept.append(deployment)
                continue
            package = Path(deployment.get("staging_package", "")).resolve()
            operations_pending = []
            planned = []
            handoff_planned = []
            for operation in reversed(deployment.get("operations", [])):
                if operation.get("shared"):
                    continue        # a second provider: the file stays with the deployment whose link it is
                source_raw = Path(operation.get("source", ""))
                target_raw = Path(operation.get("target", ""))
                backup_raw = Path(operation["backup"]) if operation.get("backup") else None
                if operation.get("target_relative") is not None:
                    target_rel = Path(operation["target_relative"])
                else:
                    root_kind_guess = operation.get("target_root")
                    root = data_dir.parent if root_kind_guess == "game" else data_dir
                    target_rel = _relative_to_root_identity(
                        target_raw, root, label="Deployment removal target")
                target = _deployment_target(
                    data_dir, target_rel, root_kind=operation.get("target_root"),
                    label="Deployment removal target")
                if operation.get("source_relative") is not None:
                    source_rel = Path(operation["source_relative"])
                else:
                    source_rel = _relative_to_root_identity(
                        source_raw, package, label="Deployment source")
                source = _safe_child(package, source_rel, label="Deployment source")
                backup = None
                if operation.get("backup_relative") is not None:
                    backup_rel = Path(operation["backup_relative"])
                    backup = _safe_child(package, backup_rel, label="Deployment backup")
                elif backup_raw:
                    backup_rel = _relative_to_root_identity(
                        backup_raw, package, label="Deployment backup")
                    backup = _safe_child(package, backup_rel, label="Deployment backup")
                heir = None
                if claims and target.is_file():
                    waiting = claims.get((deploy_sharing.PLUGIN, deployment.get("id"), deploy_sharing.path_key(target)))
                    if waiting and deploy_sharing._samefile(source, target):
                        heir = deploy_sharing.heir_for(waiting, plugin_staging)
                if heir:                # another mod still supplies these bytes: it takes the file over
                    altered = None
                    if not _as_deployed(target, source, operation, expected, data_dir.parent):
                        altered = mwmanager_journal.free_path(
                            altered_assets(data_dir, deployment.get("label") or package.name) / target_rel)
                    handoff_planned.append((target, backup, altered, heir))
                elif target.is_file():
                    if not _as_deployed(target, source, operation, expected, data_dir.parent):
                        altered = mwmanager_journal.free_path(
                            altered_assets(data_dir, deployment.get("label") or package.name) / target_rel)
                        planned.append((target, backup, True, altered))
                    else:
                        planned.append((target, backup, True, None))
                elif target.exists():
                    operations_pending.append(operation)          # a folder now stands where the file was
                else:
                    planned.append((target, backup, False, None))
            for target, backup, present, altered in planned:
                recovery = None
                if present and altered is not None:     # changed since deployment: kept in Off\<plugin>
                    altered.parent.mkdir(parents=True, exist_ok=True)
                    os.replace(target, altered)
                    altered_moves.append((altered, target))
                    journal_records.append((deployment.get("mod"), deployment.get("label"), target, "remove"))
                elif present:
                    recovery = target.with_name(f".{target.name}.{uuid.uuid4().hex}.mwmanager-remove")
                    os.replace(target, recovery)
                    recoveries.append((recovery, target, backup))
                    removed += 1
                    journal_records.append((deployment.get("mod"), deployment.get("label"), target, "remove"))
                if backup and backup.is_file() and not target.exists():
                    _move_file(backup, target)          # the backup is in staging Off: maybe another drive
                    restored += 1
                    journal_records.append((deployment.get("mod"), deployment.get("label"), target, "replace"))
                    if recovery is None:
                        recoveries.append((None, target, backup))
            for target, backup, altered, heir in handoff_planned:
                recovery = None
                if altered is not None:
                    altered.parent.mkdir(parents=True, exist_ok=True)
                    os.replace(target, altered)
                    altered_moves.append((altered, target))
                else:
                    recovery = target.with_name(f".{target.name}.{uuid.uuid4().hex}.mwmanager-remove")
                    os.replace(target, recovery)
                step = [recovery, target, heir[2], None, backup]
                handoffs.append(step)
                os.link(heir[2], target)
                moved = None
                if backup and backup.is_file():
                    moved = deploy_sharing.handoff_backup(heir[3], heir[1])
                    _move_file(backup, moved)
                    step[3] = moved
                deploy_sharing.take_over(heir, target, moved)
                handed_over += 1
                journal_records.append((deployment.get("mod"), deployment.get("label"), target, "remove"))
                journal_records.append((heir[0].get("mod"), heir[0].get("label"), target, "handoff"))
            if operations_pending:
                pending.append({**deployment, "operations": list(reversed(operations_pending))})
                continue
            touched_plugins.update(deployment.get("plugins", []))
            touched_archives.update(deployment.get("archives", []))
            if deployment.get("staging_package"):
                unpack.append({"package": deployment["staging_package"], "archive": deployment.get("archive"),
                               "label": deployment.get("label"), "mod": deployment.get("mod")})
            unregister_archives(ini_path, deployment.get("registered_archives", []))
            if catalog_path.is_file():
                with _catalog(catalog_path) as db:
                    for plugin in deployment.get("plugins", []):
                        db.execute("DELETE FROM esm_record WHERE lower(source_file)=lower(?)", (plugin,))
                    for archive in deployment.get("archives", []):
                        db.execute("DELETE FROM bsa_asset WHERE lower(archive_file)=lower(?)", (archive,))
                    db.commit()
        restored_plugins = [plugin for plugin in touched_plugins if (data_dir / plugin).is_file()]
        if touched_plugins and catalog_path.is_file():
            absent_plugins = [plugin for plugin in touched_plugins if not (data_dir / plugin).is_file()]
            with _catalog(catalog_path) as db:
                for plugin in absent_plugins:
                    db.execute("DELETE FROM esm_record WHERE lower(source_file)=lower(?)", (plugin,))
                db.commit()
        restored_archives = [name for name in touched_archives if (data_dir / name).is_file()]
        absent_archives = [name for name in touched_archives if not (data_dir / name).is_file()]
        if catalog_path.is_file() and absent_archives:
            with _catalog(catalog_path) as db:
                for archive in absent_archives:
                    db.execute("DELETE FROM bsa_asset WHERE lower(archive_file)=lower(?)", (archive,))
                db.commit()
        if catalog_path.is_file() and (restored_plugins or restored_archives):
            index_deployment(manager, data_dir, restored_plugins,
                             [data_dir / name for name in restored_archives])
        pending_by_id = {entry.get("id"): entry for entry in pending}
        remaining_ids = {entry.get("id") for entry in kept + pending}
        state["deployments"] = [
            pending_by_id.get(entry.get("id"), entry)
            for entry in state["deployments"] if entry.get("id") in remaining_ids
        ]
        _write_deployment_state(manager, state)
        _journal_removal(manager, data_dir, journal_records)
        for item in unpack:
            journal.retire_mod(item.get("mod"))
    except BaseException:
        rollback_errors = []
        for recovery, target, heir_source, moved, backup in reversed(handoffs):
            try:
                if target.is_file() and heir_source.is_file() and os.path.samefile(target, heir_source):
                    target.unlink()
                if moved and moved.exists() and backup and not backup.exists():
                    _move_file(moved, backup)
                if recovery and recovery.exists() and not target.exists():
                    os.replace(recovery, target)
            except OSError as exc:
                rollback_errors.append(str(exc))
        for recovery, target, backup in reversed(recoveries):
            try:
                if target.exists() and backup and not backup.exists():
                    _move_file(target, backup)
                if recovery and recovery.exists():
                    os.replace(recovery, target)
            except OSError as exc:
                rollback_errors.append(str(exc))
        for altered, target in reversed(altered_moves):
            try:
                if altered.exists() and not target.exists():
                    os.replace(altered, target)
            except OSError as exc:
                rollback_errors.append(str(exc))
        try:
            if original_ini is None:
                ini_path.unlink(missing_ok=True)
            else:
                ini_path.write_bytes(original_ini)
        except OSError as exc:
            rollback_errors.append(str(exc))
        try:
            if catalog_backup and catalog_backup.is_file():
                os.replace(catalog_backup, catalog_path)
        except OSError as exc:
            rollback_errors.append(str(exc))
        try:
            if original_state is None:
                state_path.unlink(missing_ok=True)
            else:
                state_path.write_bytes(original_state)
        except OSError as exc:
            rollback_errors.append(str(exc))
        if rollback_errors:
            raise RuntimeError("Deployment removal failed and rollback was incomplete: "
                               + "; ".join(rollback_errors)) from None
        raise
    finally:
        if catalog_backup:
            try:
                catalog_backup.unlink(missing_ok=True)
            except OSError:
                pass       # a leftover rollback copy is harmless; failing a finished removal over it is not
    for recovery, _target, _backup in recoveries:
        if recovery:
            recovery.unlink(missing_ok=True)
    for recovery, *_rest in handoffs:
        if recovery:
            recovery.unlink(missing_ok=True)
    if not kept and not pending:
        import mwmanager_generated
        mwmanager_generated.cleanup_generated(manager, data_dir.parent)
    return {"removed": removed, "restored": restored, "handed_over": handed_over,
            "pending": sum(len(item["operations"]) for item in pending),
            "unpack": unpack,
            "altered": [str(altered) for altered, _target in altered_moves]}


def _as_deployed(target: Path, source: Path, operation: dict, expected: dict, game: Path) -> bool:
    """Whether a deployed file is still what was deployed (or what MWManager changed it to since)."""
    import mwmanager_journal
    want = expected.get(mwmanager_journal.key(mwmanager_journal.rel_of(game, target)))
    if want:
        return mwmanager_journal.matches_after(target, want)
    stat = target.stat()
    if operation.get("mtime_ns") is not None:
        return stat.st_size == operation.get("size") and stat.st_mtime_ns == operation["mtime_ns"]
    try:                                        # older records: the staged copy itself, or its recorded hash
        if source.is_file() and os.path.samefile(source, target):
            return True
    except OSError:
        pass
    return bool(operation.get("sha256")) and stat.st_size == int(operation.get("size", -1)) \
        and _sha256_file(target) == operation["sha256"]


def _journal_removal(manager: Path, data_dir: Path, records: list) -> None:
    """In the install ledger: the removed files, and the files put back in their place under the plugin that
    deployed them before."""
    import mwmanager_journal
    journal = mwmanager_journal.Journal(manager / "journal")
    if not records or not journal.has_baseline():
        return
    game = data_dir.parent
    history = {}
    for entry in journal.entries()[0]:
        if entry.get("owner") and entry["action"] != "remove":
            history.setdefault(mwmanager_journal.key(entry["path"]), []).append((entry["owner"], entry.get("label")))
    run = journal.start_run("plugin_install.py", {"operation": "remove deployment"})
    out = []
    for mod, label, target, action in records:
        rel = mwmanager_journal.rel_of(game, target)
        if action == "remove":
            out.append({"run": run["run"], "path": rel, "action": "remove", "after_sha256": None,
                        "original": None, "tag": "plugin-removal", "owner": mod, "label": label})
            continue
        if action == "handoff":        # a second provider's own link now supplies the file
            out.append({"run": run["run"], "path": rel, "action": "replace",
                        "after_sha256": mwmanager_journal.stat_marker(target.stat()), "original": None,
                        "tag": "plugin-handoff", "owner": mod, "label": label})
            continue
        before = next(((o, l) for o, l in reversed(history.get(mwmanager_journal.key(rel), [])) if o != mod),
                      (None, None))
        out.append({"run": run["run"], "path": rel, "action": "replace",
                    "after_sha256": mwmanager_journal.stat_marker(target.stat()), "original": None,
                    "tag": "plugin-removal", "owner": before[0], "label": before[1]})
    journal.record_many(out, batch_min=1)
    journal.finish_run(run)


def unpack_again(manager: Path, package: Path, archive: str | Path | None) -> None:
    """A removed mod's staged folder goes back to what its archive holds: deleted and unpacked again (its tidy,
    options and repairs are redone when it is next deployed). Without its archive the folder is left as it is."""
    staging = (manager / "staging" / "plugins").resolve()
    package = Path(package).resolve()
    if not package.is_relative_to(staging) or package == staging:
        raise ValueError(f"{package}: outside plugin staging")
    if not archive or not Path(archive).is_file():
        raise FileNotFoundError(f"{package.name}: its archive is not available to unpack again"
                                + (f" ({archive})" if archive else ""))
    if package.exists():
        from mwmanager_journal import wipe_folder
        wipe_folder(package)
    extract_archive({"archive": str(archive)}, package, manager)


def repair_package_from_archive(manager: Path, package: Path, archive: str | Path | None,
                                data_dir: Path | None = None) -> dict:
    """Restore a staged package from its archive, and replace any still-deployed game
    files that came from it.

    Deployed plugins are usually hard links to the staged files, so a corrupt
    staged plugin is also the one in Data Files. unpack_again only rebuilds the
    staged folder; the install would keep the damaged file unless those links
    are remade from the new extract. Without an archive, unpack_again raises
    and leaves the staged folder as it is, so the user can roll back.
    """
    package = Path(package).resolve()
    unpack_again(manager, package, archive)
    refreshed = []
    if data_dir is None:
        return {"repaired": True, "refreshed": refreshed}
    data_dir = Path(data_dir).resolve()
    for entry in _read_deployment_state(manager).get("deployments") or []:
        staged = entry.get("staging_package")
        if not staged:
            continue
        try:
            if Path(staged).resolve() != package:
                continue
        except OSError:
            continue
        for op in entry.get("operations") or []:
            rel = op.get("source_relative")
            target = op.get("target")
            if not rel or not target or op.get("shared"):
                continue                # a second provider's target is another deployment's link
            source = (package / Path(str(rel).replace("\\", "/"))).resolve()
            try:
                source.relative_to(package)
            except ValueError:
                continue
            if not source.is_file():
                continue
            target_path = Path(target)
            try:
                target_path.resolve().relative_to(data_dir)
            except (ValueError, OSError):
                continue
            _refresh_deployed_file(source, target_path)
            refreshed.append(str(target_path))
    return {"repaired": True, "refreshed": refreshed}


def _refresh_deployed_file(source: Path, target: Path) -> None:
    """Replace a deployed game file with a new hard link or copy of source."""
    target = Path(target)
    source = Path(source)
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        if target.exists() and target.is_file() and os.path.samefile(source, target):
            return
    except OSError:
        pass
    temporary = target.with_name(f".{target.name}.{uuid.uuid4().hex}.repairing")
    try:
        try:
            os.link(source, temporary)
        except OSError:
            shutil.copy2(source, temporary)
        os.replace(temporary, target)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
