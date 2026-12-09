"""Track textures coupled to installed meshes and gate later texture overrides."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from mwdialog_longpaths import nif_texture_strings
from workflow_safety import atomic_json, digest

ENGINE_TEXTURE_SUFFIXES = {".dds", ".tga", ".bmp"}
TEXTURE_SUFFIXES = ENGINE_TEXTURE_SUFFIXES | {".png", ".jpg", ".jpeg"}
COMPATIBILITY_FILE = "mwmanager_texture_compatibility.json"


def asset_key(path):
    return str(path).replace("\\", "/").casefold()


def _texture_key(path):
    """Use one key for the DDS, TGA, and BMP forms of the same texture."""
    key = asset_key(path)
    suffix = Path(key).suffix
    return key.removesuffix(suffix) + ".dds" if suffix in ENGINE_TEXTURE_SUFFIXES else key


def asset_path(key, folder):
    path = Path(key)
    return (not path.is_absolute() and not path.drive and len(path.parts) > 1
            and path.parts[0].casefold() == folder and ".." not in path.parts)


def _read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def pack_identity(package, marker):
    mod_id = next((marker.get(name) for name in ("NEXUS_MOD_ID", "NEXUS_MODID", "NEXUS_ID", "nexus_mod_id")
                   if str(marker.get(name) or "").isdigit()), None)
    archive = marker.get("archive")
    if mod_id is not None:
        file_id = next((marker.get(name) for name in ("NEXUS_FILE_ID", "nexus_file_id")
                        if str(marker.get(name) or "").isdigit()), None)
        if file_id is not None:
            return f"nexus:{mod_id}:file:{file_id}"
        if archive:
            return f"nexus:{mod_id}:archive:{Path(str(archive)).name.casefold()}"
        return f"nexus:{mod_id}"
    if archive:
        return f"archive:{Path(str(archive)).name.casefold()}"
    return f"package:{package.name.casefold()}"


class TextureProtection:
    def __init__(self, path, data_dir, pack, meshes, textures):
        self.path = path
        self.data_dir = data_dir.resolve()
        self.pack = pack
        value = _read_json(path)
        self.legacy = {_texture_key(name) for name in value} if isinstance(value, list) else set()
        self.claims = {}
        if isinstance(value, dict) and value.get("version") == 2:
            legacy = value.get("legacy")
            if isinstance(legacy, list):
                self.legacy = {_texture_key(name) for name in legacy}
            claims = value.get("textures")
            if isinstance(claims, dict):
                for texture, entries in claims.items():
                    if isinstance(entries, list):
                        self.claims.setdefault(_texture_key(texture), []).extend(
                            claim for claim in entries if isinstance(claim, dict)
                            and all(isinstance(claim.get(field), str) for field in ("mesh", "pack", "sha256")))
        compatibility = _read_json(path.parent / COMPATIBILITY_FILE)
        allowed = compatibility.get(pack, []) if isinstance(compatibility, dict) else []
        self.compatible = {str(owner).casefold() for owner in allowed} if isinstance(allowed, list) else set()
        self.active_hashes = {}
        self.pairs = {}
        if textures:
            texture_keys = {_texture_key(name) for name in textures}
            for mesh, source in meshes.items():
                data = source.read_bytes()
                references = set()
                for _offset, raw in nif_texture_strings(data):
                    ref = asset_key(raw.decode("ascii").strip()).lstrip("/ .")
                    relative = _texture_key("textures/" + ref.rsplit("textures/", 1)[-1])
                    if relative in texture_keys:
                        references.add(relative)
                if references:
                    mesh_hash = hashlib.sha256(data).hexdigest()
                    for texture in references:
                        self.pairs.setdefault(texture, {})[mesh] = mesh_hash

    def _active_hash(self, mesh):
        if mesh not in self.active_hashes:
            path = (self.data_dir / mesh).resolve()
            self.active_hashes[mesh] = digest(path) if path.is_relative_to(self.data_dir) and path.is_file() else None
        return self.active_hashes[mesh]

    def blocked_by(self, texture):
        texture = _texture_key(texture)
        paired = self.pairs.get(texture, {})
        if texture in self.legacy and not paired:
            return {"unidentified mesh pack from an earlier deployment"}
        return {claim["pack"] for claim in self.claims.get(texture, [])
                if asset_path(claim["mesh"], "meshes") and claim["mesh"] not in paired
                and claim["pack"] not in self.compatible
                and self._active_hash(claim["mesh"]) == claim["sha256"]}

    def check_bundle(self):
        for texture in sorted(self.pairs):
            owners = self.blocked_by(texture)
            if owners:
                raise ValueError(f"{self.pack} supplies a mesh that needs {texture}, but replacing that texture "
                                 f"would affect active meshes from {', '.join(sorted(owners))}. "
                                 "Select a compatible texture variant before deployment.")

    def record(self, delivered, transaction):
        self.active_hashes.clear()
        changed = False
        delivered_keys = {_texture_key(name) for name in delivered}
        for texture in sorted(delivered_keys & self.pairs.keys()):
            for mesh, mesh_hash in sorted(self.pairs[texture].items()):
                if self._active_hash(mesh) != mesh_hash:
                    continue
                claim = {"mesh": mesh, "sha256": mesh_hash, "pack": self.pack}
                claims = self.claims.get(texture, [])
                updated = [previous for previous in claims if previous["mesh"] != mesh] + [claim]
                if updated != claims:
                    self.claims[texture] = updated
                    changed = True
                if texture in self.legacy:
                    self.legacy.remove(texture)
                    changed = True
        if changed:
            if transaction:
                transaction.snapshot(self.path)
            atomic_json(self.path, {"version": 2, "legacy": sorted(self.legacy), "textures": self.claims})
