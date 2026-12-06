"""SHA256SUMS.txt and a relative ROLLBACK.ps1 for every deployment backup folder."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

SUMS_NAME = "SHA256SUMS.txt"
SCRIPT_NAME = "ROLLBACK.ps1"
MAP_NAME = "restore-map.json"
MANIFEST_NAMES = frozenset({SUMS_NAME.casefold(), SCRIPT_NAME.casefold(), MAP_NAME.casefold()})

ROLLBACK_PS1 = r"""# Restores the files this backup replaced. Every source path is relative to this
# script ($PSScriptRoot). Destinations in restore-map.json are relative to -GameDir.
#   powershell -NoProfile -ExecutionPolicy Bypass -File ROLLBACK.ps1 -GameDir <dir> [-DryRun]
# Refuses to run (and never closes anything) while MWManager is running, or while
# Morrowind, MGE XE, or MWSE whose executable path is under -GameDir is running.
# Does not touch any other game install.
param([Parameter(Mandatory=$true)][string]$GameDir, [switch]$DryRun)
$ErrorActionPreference = "Stop"
$here = $PSScriptRoot
$game = (Resolve-Path -LiteralPath $GameDir).Path
$busy = @()
$busy += @(Get-CimInstance Win32_Process | Where-Object {
    $_.Name -match '^pythonw?(\.exe)?$' -and $_.CommandLine -match 'mwmanager_gui|mwmanager\.py|autopilot'
})
$busy += @(Get-Process | Where-Object {
    $_.Path -and ($_.Path.StartsWith($game, [System.StringComparison]::OrdinalIgnoreCase)) -and
    $_.ProcessName -match '^(Morrowind|Morrowind Launcher|MGEXEgui|MWSE-Update|MWSE)$'
})
if ($busy.Count) {
    throw ("close these first (nothing was changed or closed): " +
           (($busy | ForEach-Object { "$($_.ProcessName)$($_.Name) $($_.Id)$($_.ProcessId)" }) -join ", "))
}
$mapPath = Join-Path $here "restore-map.json"
if (-not (Test-Path -LiteralPath $mapPath)) { throw "restore-map.json is missing" }
$map = Get-Content -Raw -LiteralPath $mapPath | ConvertFrom-Json
foreach ($entry in $map.files) {
    $src = Join-Path $here $entry.src
    $dst = Join-Path $game $entry.dest
    if (-not (Test-Path -LiteralPath $src)) { throw "Backup file missing: $($entry.src)" }
    if ($DryRun) { Write-Output "would restore $($entry.dest)"; continue }
    $parent = Split-Path -Parent $dst
    if (-not (Test-Path -LiteralPath $parent)) { New-Item -ItemType Directory -Force -Path $parent | Out-Null }
    Copy-Item -LiteralPath $src -Destination $dst -Force
}
if (-not $DryRun) {
    Get-Content -LiteralPath (Join-Path $here "SHA256SUMS.txt") | ForEach-Object {
        if (-not $_ -or $_.StartsWith("#")) { return }
        $h, $f = $_ -split "  ", 2
        $path = Join-Path $here $f
        if ((Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLower() -ne $h.ToLower()) {
            throw "Hash mismatch after restore (backup copy): $f"
        }
    }
}
Write-Host "$(if ($DryRun) { 'would restore' } else { 'restored' }); hashes verified."
"""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_text(path: Path, text: str) -> None:
    """Write UTF-8 text with LF newlines. Path.write_text(newline=) is 3.10+."""
    with Path(path).open("w", encoding="utf-8", newline="\n") as stream:
        stream.write(text.replace("\r\n", "\n"))


def _rel(root: Path, path: Path) -> str:
    return Path(path).resolve().relative_to(Path(root).resolve()).as_posix()


def iter_backup_files(backup_root: Path, *, include_manifest=False):
    """Yield files under backup_root, optionally including the manifest sidecars."""
    root = Path(backup_root)
    for path in sorted(root.rglob("*"), key=lambda item: item.as_posix().casefold()):
        if not path.is_file():
            continue
        if not include_manifest and path.name.casefold() in MANIFEST_NAMES:
            continue
        if not path.resolve().is_relative_to(root.resolve()):
            continue
        yield path


def _safe_rel(rel: str, *, label: str) -> Path:
    path = Path(rel)
    if path.is_absolute() or path.anchor or ".." in path.parts or not path.parts:
        raise ValueError(f"Unsafe path in {label}: {rel}")
    return path


def write_sums(backup_root: Path, files) -> Path:
    """Write GNU-style SHA256SUMS.txt (hash, two spaces, root-relative posix path)."""
    root = Path(backup_root)
    lines = [f"{sha256_file(path)}  {_rel(root, path)}\n" for path in files]
    sums = root / SUMS_NAME
    write_text(sums, "".join(lines))
    return sums


def verify_backup_manifest(backup_root: Path) -> dict:
    """Hash-check SHA256SUMS.txt and require a relative ROLLBACK.ps1. Raises on failure."""
    root = Path(backup_root)
    sums = root / SUMS_NAME
    script = root / SCRIPT_NAME
    if not sums.is_file():
        raise FileNotFoundError(f"Backup is missing {SUMS_NAME}: {root}")
    if not script.is_file():
        raise FileNotFoundError(f"Backup is missing {SCRIPT_NAME}: {root}")
    checked = 0
    mismatches, missing = [], []
    for raw in sums.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        try:
            expected, rel = line.split("  ", 2)
        except ValueError as exc:
            raise ValueError(f"Malformed {SUMS_NAME} line: {raw!r}") from exc
        path = root / _safe_rel(rel, label=SUMS_NAME)
        if not path.is_file():
            missing.append(rel)
            continue
        actual = sha256_file(path)
        checked += 1
        if actual.casefold() != expected.casefold():
            mismatches.append(rel)
    if missing or mismatches:
        raise RuntimeError(
            f"Backup hash-check failed under {root}: "
            f"{len(mismatches)} mismatch(es), {len(missing)} missing"
        )
    return {"ok": True, "checked": checked, "mismatches": 0, "missing": 0}


def write_backup_manifest(backup_root: Path, files_to_dest=None, *, game_dir=None) -> dict:
    """Write restore-map.json, a relative ROLLBACK.ps1, and SHA256SUMS.txt, then hash-check.

    files_to_dest is an iterable of (backup_path, dest_rel) where dest_rel is relative
    to the game directory. If omitted, every non-manifest file under backup_root is
    listed with dest equal to its path relative to backup_root. game_dir, when given,
    records only the folder name, never an absolute path.
    """
    root = Path(backup_root)
    root.mkdir(parents=True, exist_ok=True)
    if files_to_dest is None:
        pairs = [(path, _rel(root, path)) for path in iter_backup_files(root)]
    else:
        pairs = []
        for backup_path, dest_rel in files_to_dest:
            backup_path = Path(backup_path)
            dest = _safe_rel(str(dest_rel).replace("\\", "/"), label="restore destination")
            if not backup_path.resolve().is_relative_to(root.resolve()):
                raise ValueError(f"Backup file is outside {root}: {backup_path}")
            if not backup_path.is_file():
                raise FileNotFoundError(f"Backup file is missing: {backup_path}")
            pairs.append((backup_path, dest.as_posix()))
    mapping = {
        "version": 1,
        "files": [{"src": _rel(root, src), "dest": dest} for src, dest in pairs],
    }
    if game_dir is not None:
        mapping["game_dir_name"] = Path(game_dir).name
    write_text(root / MAP_NAME, json.dumps(mapping, indent=2) + "\n")
    write_text(root / SCRIPT_NAME, ROLLBACK_PS1)
    payload = [path for path in iter_backup_files(root, include_manifest=True)
               if path.name.casefold() != SUMS_NAME.casefold()]
    write_sums(root, payload)
    result = verify_backup_manifest(root)
    result["root"] = str(root)
    result["files"] = len(pairs)
    return result


def write_manifest_if_present(backup_root: Path, files_to_dest=None, *, game_dir=None) -> dict | None:
    """Write a manifest when the backup folder already contains files; otherwise do nothing."""
    root = Path(backup_root)
    if not root.is_dir():
        return None
    if files_to_dest is None and not any(iter_backup_files(root)):
        return None
    return write_backup_manifest(root, files_to_dest, game_dir=game_dir)
