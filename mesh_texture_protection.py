"""Compare stock texture references with the meshes the game currently loads."""
from __future__ import annotations

from collections import defaultdict
from copy import copy
from functools import lru_cache
import mmap
import os
from pathlib import Path
import re
from types import SimpleNamespace

from mwdialog_assets import WinningFiles, read_try_archive_first
from mwdialog_bsa import bsa_index
from mwdialog_longpaths import nif_texture_strings

ENGINE_TEXTURES = {".dds", ".tga", ".bmp"}
STAGING_METADATA = {"meta.ini"}
STOCK_ARCHIVES = {"morrowind.bsa", "tribunal.bsa", "bloodmoon.bsa"}


class UnusedTexturePack(ValueError):
    """Every file in the payload is a texture the current meshes have stopped using."""


def asset_key(path):
    return str(path).replace("\\", "/").casefold()


def texture_key(path):
    path = asset_key(path)
    suffix = Path(path).suffix
    return path.removesuffix(suffix) + ".dds" if suffix in ENGINE_TEXTURES else path


def is_texture(path):
    return path.startswith("textures/") and Path(path).suffix in ENGINE_TEXTURES


def references(data):
    return {texture_key("textures/" + asset_key(raw.decode("ascii").strip()).rsplit("textures/", 1)[-1].lstrip("/ ."))
            for _, raw in nif_texture_strings(data)}


def read_mesh(winner):
    kind, location = winner
    if kind == "loose":
        return references(Path(location).read_bytes())
    archive, offset, size = location
    with open(archive, "rb") as stream:
        stream.seek(offset)
        data = stream.read(size)
    if len(data) != size:
        raise ValueError(f"Truncated mesh in {archive}")
    return references(data)


def archive_signatures(paths):
    return tuple((str(path), info.st_size, info.st_mtime_ns)
                 for path in paths for info in (os.stat(path),))


@lru_cache(maxsize=4)
def archive_meshes(signatures, try_archive_first):
    return WinningFiles("meshes", {}, [path for path, _, _ in signatures], try_archive_first)


@lru_cache(maxsize=4)
def stock_consumers(signatures):
    meshes = archive_meshes(signatures, 0)
    consumers = defaultdict(set)
    for mesh in meshes.names():
        if mesh.endswith(".nif"):
            for texture in read_mesh(meshes.winner(mesh)):
                consumers[texture].add(mesh)
    return consumers


def live_uses_textures(data_dir, archives, textures):
    """Check other consumers before refusing an otherwise texture-only pack."""
    for folder in data_dir.iterdir():
        if folder.name.casefold() == "meshes" and folder.is_dir():
            for base, _, files in os.walk(folder):
                for name in files:
                    path = Path(base) / name
                    if name.casefold().endswith(".nif") and references(path.read_bytes()) & textures:
                        return True
    for archive in archives:
        if Path(archive).name.casefold() in STOCK_ARCHIVES:
            continue
        members = bsa_index(archive)
        if not members:
            return True
        for name, location in members.items():
            if name.startswith("meshes\\") and name.endswith(".nif"):
                if read_mesh(("bsa", (archive, *location))) & textures:
                    return True

    # Plugins and Lua may also name a texture directly, for example via a landscape texture record.
    stems = [re.escape(texture[len("textures/"):-4].encode("ascii")).replace(b"/", rb"[/\\\\]")
             for texture in textures]
    pattern = re.compile(rb"(?:" + b"|".join(stems) + rb")\.(?:dds|tga|bmp)", re.I)
    files = [path for path in data_dir.iterdir() if path.suffix.casefold() in {".esm", ".esp"} and path.is_file()]
    files.extend((data_dir / "MWSE" / "mods").rglob("*.lua"))
    for path in files:
        with path.open("rb") as stream:
            if os.fstat(stream.fileno()).st_size:
                with mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
                    if pattern.search(data):
                        return True
    return False


def review_textures(payload, data_dir, providers):
    """Return warnings by mesh owner and whether this pack has no remaining useful payload."""
    names = set()
    for relative, source in payload:
        name = asset_key(relative)
        if "/" not in name and source.suffix.casefold() == ".bsa":
            try:
                members = {asset_key(member) for member in bsa_index(source)}
            except (OSError, ValueError):
                members = set()
            names.update(members or {name})
        else:
            names.add(name)
    textures = {texture_key(name) for name in names if is_texture(name)}
    if not textures:
        return {}, False

    from mwdialog_check import active_archives

    ini = data_dir.parent / "Morrowind.ini"
    archives = active_archives(SimpleNamespace(data_dir=str(data_dir), ini=str(ini)))
    stock = [path for path in archives if Path(path).name.casefold() in STOCK_ARCHIVES]
    try:
        consumers = stock_consumers(archive_signatures(stock))
        candidates = textures & consumers.keys()
        if not candidates:
            return {}, False
        taf = read_try_archive_first(ini)
        winners = copy(archive_meshes(archive_signatures(archives), taf))
    except (OSError, ValueError):
        return {}, False

    @lru_cache(maxsize=None)
    def entries(folder):
        return {entry.name.casefold(): entry for entry in folder.iterdir()} if folder.is_dir() else {}

    @lru_cache(maxsize=None)
    def replacement(mesh):
        loose = data_dir
        for part in ("meshes", *mesh.split("\\")):
            found = entries(loose).get(part)
            if found is None:
                loose = None
                break
            loose = found
        winners.loose = {mesh: loose} if loose and loose.is_file() else {}
        winner = winners.winner(mesh)
        if winner:
            kind, location = winner
            origin = location if kind == "loose" else location[0]
            owner = providers.asset_owner(origin)
            if owner:
                return owner, read_mesh(winner)
        return None, set()

    warnings = defaultdict(set)
    unused = set()
    try:
        for texture in sorted(candidates):
            obsolete = {}
            still_used = set()
            for mesh in consumers[texture]:
                if "meshes/" + mesh.replace("\\", "/") in names:
                    continue
                owner, current = replacement(mesh)
                if owner:
                    if texture in current:
                        still_used.add(owner)
                    else:
                        obsolete[mesh] = owner
            for owner in set(obsolete.values()) - still_used:
                warnings[owner].add(texture)
            if obsolete.keys() == consumers[texture]:
                unused.add(texture)
        blocked = (unused == textures and all(is_texture(name) for name in names - STAGING_METADATA) and
                   not live_uses_textures(data_dir, archives if taf != -1 else [], unused))
    except (OSError, ValueError):
        blocked = False
    return dict(warnings), blocked
