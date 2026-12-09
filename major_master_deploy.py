"""Deploy already-tidied major masters from staging into the configured game."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
from contextlib import closing
import subprocess
import tempfile
import threading
import time
import uuid
import struct
from collections import deque

from workflow_safety import DurableTransaction, mutation_lock, require_space
import deploy_sharing
import managed_processes

# What BSAPack accepts; anything else (png, wav, bik, ...) stays loose or BSAPack aborts the whole pack.
# Loading screens must stay loose so their names can be resolved against the installed screens.
BSA_FOLDERS = {"bookart", "icons", "meshes", "textures"}
BSA_EXTENSIONS = {".nif", ".kf", ".dds", ".tga", ".bmp"}
SKIP_FOLDERS = {"off", "bugreports", "fomod", "extras", ".mwmanager-pack"}
# game asset folders never hold a plugin; a walk looking for .esm/.esp files skips them (Tamriel Rebuilt's voice
# pack alone puts 400,000 files under Sound, which made each walk take seconds on the GUI thread)
ASSET_FOLDERS = {"sound", "music", "textures", "meshes", "icons", "bookart", "splash", "video", "fonts", "mwse",
                 "distantland", "shaders"}
GAME_ROOT_FOLDERS = {"mge3"}          # a package's top-level folders that belong beside Morrowind.exe, not in Data Files


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()



# SHA-256 of the loose splash screens shipped with the GOG GOTY release.
_STOCK_SPLASHES = {
    "splash_bonelord.tga": "0cc26da909c6afde62af88091b03cdb20644cb796a0570b57640e6c229ecc212",
    "splash_clanndaddy.tga": "d2de5e1b1ade535ca1dd45798235d5c4dfbafc6c9b618cd3094e17e3340211f7",
    "splash_clannfear.tga": "7d666650f98ceff9757cd239d67687a7430c5780c8a4886d2f2e2d066374ba0c",
    "splash_daedroth.tga": "fc252f1a3a6f41fbc7192085cbd6e322ba16ba4110ba968ad9ffe7c2e9d9579d",
    "splash_hunger.tga": "b3d8958277574c58855eec40139876ad07c9be0a904033ebb1eec46dbe42d127",
    "splash_kwamawarrior.tga": "8155acaadbc9708bd24d9d653e2bd568b7a47b23c41ae06e645f49ee27276fd9",
    "splash_netch.tga": "a8f5d68c5e7e34b60f548fe08b76bebe5281628131d00002c144863111d0fb0c",
    "splash_nixhound.tga": "be2a528543c1d89693210e1d356edea54107d98c271df1c290074bdc0236a33a",
    "splash_siltstriker.tga": "1a96b6b9d37315f6d033c79c96bbda7ac1014239b617bc8deb171f403ff25d27",
    "splash_skeleton.tga": "29aa9445527ac50e6b34c56b1d4b9b39d2cff937082f0bffc9eeeea7b6119509",
    "splash_spherecenturion.tga": "a88c443bf4f51a38fd878c87f7729cdc2286439ed71f04d984651d0825797ed6",
}


def is_loading_splash(rel: Path) -> bool:
    return len(rel.parts) == 2 and rel.parts[0].casefold() == "splash" and rel.suffix.casefold() == ".tga"


def splash_deploy_target(source: Path, target: Path) -> Path:
    """Keep custom loading screens side by side and reuse a matching numbered copy on retry."""
    if not target.parent.is_dir():
        return target
    entries = {entry.name.casefold(): entry for entry in target.parent.iterdir()}
    base = entries.get(target.name.casefold())
    candidates = [target.with_name(f"{target.stem}{number:02d}{target.suffix}") for number in range(1, 100)]
    first_free = target if base is None else None
    digest = None
    for name in (target, *candidates):
        existing = entries.get(name.name.casefold())
        if existing is None:
            first_free = first_free or name
        elif not existing.is_symlink() and existing.is_file():
            if os.path.samefile(source, existing):
                return existing
            stock_digest = _STOCK_SPLASHES.get(existing.name.casefold()) if existing == base else None
            if stock_digest and sha256(existing) == stock_digest:
                return existing
            if existing.stat().st_size == source.stat().st_size:
                digest = digest or sha256(source)
                if sha256(existing) == digest:
                    return existing
    if first_free is None:
        raise FileExistsError(f"No two-digit splash suffix remains for {target.name}")
    return first_free


def catalog_package_dir(manager_dir: str | Path) -> Path:
    """Where the record-catalog package lives.

    A manager folder may have its own database/ copy. If it does not (a scratch
    manager, or a data directory separate from the install), use the package
    shipped next to this module. Deploy used to import catalog only from
    manager_dir/database, so a finished hardlink pass then crashed and rolled back.
    """
    local = Path(manager_dir) / "database"
    if (local / "catalog.py").is_file():
        return local
    bundled = Path(__file__).resolve().parent / "database"
    if (bundled / "catalog.py").is_file():
        return bundled
    raise FileNotFoundError(
        "The record catalog (database/catalog.py) was not found in the manager folder "
        f"or next to the MWManager install ({bundled}).")


def _load_catalog(manager_dir: str | Path):
    """Import the catalog package and return (module, package_dir)."""
    import sys
    catalog_dir = catalog_package_dir(manager_dir)
    if str(catalog_dir) not in sys.path:
        sys.path.insert(0, str(catalog_dir))
    import catalog as catalog_module
    return catalog_module, catalog_dir


def staged_masters(staging: Path, configured: list[str]) -> dict[str, Path]:
    wanted = {name.casefold(): name for name in configured}
    found: dict[str, list[Path]] = {}
    if not staging.is_dir():
        return {}
    for package in sorted((p for p in staging.iterdir() if p.is_dir() and not p.name.startswith(".")
                           and not p.is_symlink()), key=lambda p: p.name.casefold()):
        for base, dirs, files in os.walk(package):
            dirs[:] = [name for name in dirs if name.casefold() not in SKIP_FOLDERS | ASSET_FOLDERS
                       and not name.startswith(".")]
            for filename in files:
                key = filename.casefold()
                if key in wanted and Path(filename).suffix.casefold() == ".esm":
                    found.setdefault(key, []).append(Path(base) / filename)
    return {key: _preferred_staged_plugin(staging, key, paths) for key, paths in found.items()}


def _package_of(path: Path, staging: Path) -> Path:
    return next((parent for parent in Path(path).parents if parent.parent == staging), Path(path).parent)


def _staged_package_for_source(source, staging: Path) -> Path | None:
    source, staging = Path(source), Path(staging)
    try:
        resolved = source.resolve() if source.is_absolute() else None
    except OSError:
        resolved = None
    if resolved is None:
        return None
    try:
        if resolved.is_relative_to(staging):
            parts = resolved.relative_to(staging).parts
            return staging / parts[0] if parts else None
    except (ValueError, OSError):
        return None
    return None


def _preferred_staged_plugin(staging: Path, master_key: str, paths: list[Path]) -> Path:
    """When two packages ship the same master, prefer the user's chosen HD/SD variant."""
    if len(paths) == 1:
        return paths[0]
    staging = Path(staging)

    def archive_name(package: Path) -> str:
        try:
            from core_addons import _read_staged_archive_marker
            marker = _read_staged_archive_marker(package) or {}
        except Exception:
            marker = {}
        return str(marker.get("archive") or package.name)

    try:
        from core_addons import _variant_label, master_variant_choices
        choices = master_variant_choices(staging.parent.parent)
    except Exception:
        choices = {}
        _variant_label = lambda *_a, **_k: None  # noqa: E731
    chosen = choices.get(master_key)
    matching = []
    for path in paths:
        label = _variant_label(master_key, archive_name(_package_of(path, staging)))
        if chosen and label == chosen:
            matching.append(path)
    if len(matching) == 1:
        return matching[0]
    if matching:
        paths = matching
    return min(paths, key=lambda p: _package_of(p, staging).name.casefold())


def esm_master_names(path):
    """Read a bounded TES3 dependency header without loading the plugin."""
    try:
        with Path(path).open("rb") as stream:
            header = stream.read(16)
            if len(header) != 16 or header[:4] != b"TES3":
                return set()
            size = struct.unpack_from("<I", header, 4)[0]
            if size > 16 * 1024 * 1024:
                raise ValueError(f"Unreasonably large TES3 header: {path}")
            body = stream.read(size)
        if len(body) != size:
            raise ValueError(f"Truncated TES3 header: {path}")
        names, offset = set(), 0
        while offset + 8 <= len(body):
            tag, length = body[offset:offset + 4], struct.unpack_from("<I", body, offset + 4)[0]
            offset += 8
            if offset + length > len(body):
                raise ValueError(f"Truncated TES3 master entry: {path}")
            if tag == b"MAST":
                names.add(body[offset:offset + length].split(b"\0", 1)[0].decode("cp1252").casefold())
            offset += length
        return names
    except OSError:
        raise ValueError(f"Cannot inspect dependencies: {path}") from None


def _data_relative(package: Path, path: Path) -> Path:
    """Strip common archive wrapper folders when deriving a Data Files path."""
    rel = path.relative_to(package)
    parts = list(rel.parts)
    while parts and parts[0].casefold() in {"00 data files", "data files"}:
        parts.pop(0)
    return Path(*parts)


def count_bsa_eligible(staging: Path, masters: list[str]) -> int:
    packages = set()
    for name, esm in staged_masters(staging, masters).items():
        packages.add(next((parent for parent in esm.parents if parent.parent == staging), esm.parent))
    count = 0
    for package in packages:
        from core_addons import lua_used_images
        keep_loose = {_data_relative(package, package / rel).as_posix().casefold()
                      for rel in lua_used_images(package)}
        for base, dirs, files in os.walk(package):
            rel = _data_relative(package, Path(base))
            dirs[:] = [d for d in dirs if d.casefold() not in SKIP_FOLDERS and not d.startswith(".")]
            if not rel.parts or rel.parts[0].casefold() not in BSA_FOLDERS:
                continue
            count += sum(1 for f in files if not f.startswith(".") and Path(f).suffix.casefold() in BSA_EXTENSIONS
                         and (rel / f).as_posix().casefold() not in keep_loose)
    return count


def _package_roots(staging: Path, configured: list[str]) -> list[tuple[Path, list[str]]]:
    wanted = {name.casefold() for name in configured}
    priority = {name.casefold(): i for i, name in enumerate(configured)}
    result: dict[Path, set[str]] = {}
    for key, esm in staged_masters(staging, configured).items():
        if key not in wanted:
            continue
        package = next((parent for parent in esm.parents if parent.parent == staging), esm.parent)
        result.setdefault(package, set()).add(esm.name)
    # The configured order is the community load order, and it is also the conflict resolution: link in that
    # order, so a later master's file replaces an earlier one's, as its records do (Patch for Purists, 01, loses).
    return sorted(((package, sorted(names, key=lambda n: priority.get(n.casefold(), 99999)))
                   for package, names in result.items()),
                  key=lambda item: min((priority.get(name.casefold(), 99999) for name in item[1]), default=99999))


def staged_deployment_plugins(staging: Path, selected: list[str]) -> list[str]:
    """List the staged plugin destinations for the selected masters' packages."""
    keys = {name.casefold() for name in selected}
    plugins = {}
    for package, _names in _package_roots(staging, selected):
        for base, dirs, files in os.walk(package):
            dirs[:] = [d for d in dirs if d.casefold() not in SKIP_FOLDERS and not d.startswith(".")]
            for name in files:
                key = name.casefold()
                if (name.startswith(".") or not key.endswith((".esm", ".esp"))
                        or (key.endswith(".esm") and key not in keys)):
                    continue
                source = Path(base) / name
                if source.is_symlink():
                    continue
                relative = _data_relative(package, source)
                if relative.parts and relative.parts[0].casefold() in GAME_ROOT_FOLDERS:
                    relative = Path("..") / relative
                elif relative.parts and relative.parts[0].casefold() != "grass":
                    relative = Path(name)
                if relative.parts:
                    plugins[relative.as_posix().casefold()] = relative.as_posix()
    order = {name.casefold(): index for index, name in enumerate(selected)}
    return sorted(plugins.values(), key=lambda name: (order.get(name.casefold(), len(order)), name.casefold()))


def _bsa_files(package: Path) -> list[Path]:
    """BSAs at the package root, or still under a Data Files wrapper before Tidy flattens it."""
    found: dict[str, Path] = {}
    package = Path(package)
    if not package.is_dir():
        return []
    for path in package.rglob("*.bsa"):
        if not path.is_file():
            continue
        parts = path.relative_to(package).parts
        if any(part.startswith(".") or part.casefold() in SKIP_FOLDERS for part in parts[:-1]):
            continue
        key = path.name.casefold()
        previous = found.get(key)
        if previous is None or len(parts) < len(previous.relative_to(package).parts):
            found[key] = path
    return sorted(found.values(), key=lambda p: p.name.casefold())


def find_bsapack() -> Path | None:
    """BSAPack from MWManager's own tools folder, else from PATH (no fixed install locations)."""
    bundled = Path(__file__).resolve().parent / "tools" / "bsapack.dej.exe"
    if bundled.is_file():
        return bundled
    located = shutil.which("bsapack.dej") or shutil.which("bsapack.dej.exe")
    return Path(located) if located else None


def _pack_assets(package: Path, plugin_name: str, tool: Path, progress=None) -> list[Path]:
    with mutation_lock(package):
        return _pack_assets_locked(package.resolve(), plugin_name, tool, progress)


def _pack_assets_locked(package, plugin_name, tool, progress):
    """Pack on the package's volume; write-ahead every publication/loose move."""
    from core_addons import lua_used_images
    from mwmanager_workflow import checkpoint
    transaction_root = package / ".mwmanager-pack"
    DurableTransaction.recover(transaction_root, [package])
    DurableTransaction.recover(package / ".mwmanager-unpack", [package])
    for stale in package.glob(".mwmanager-pack-work-*"):
        if stale.is_dir() and not stale.is_symlink():
            shutil.rmtree(stale)
    keep_loose = {_data_relative(package, package / rel).as_posix().casefold()
                  for rel in lua_used_images(package)}
    files = []
    for base, dirs, names in os.walk(package):
        dirs[:] = [d for d in dirs if d.casefold() not in SKIP_FOLDERS and not d.startswith(".")]
        rel = _data_relative(package, Path(base))
        if rel.parts and rel.parts[0].casefold() in BSA_FOLDERS:
            for name in names:
                if name.startswith(".") or Path(name).suffix.casefold() not in BSA_EXTENSIONS:
                    continue
                source = Path(base) / name
                if source.is_symlink():
                    raise ValueError(f"Refusing to pack a symbolic link: {source}")
                if (rel / name).as_posix().casefold() not in keep_loose:
                    files.append((source, rel / name))
    if not files:
        return []
    # Includes a conservative copy fallback plus archive output, on this volume.
    require_space(package, sum(p.stat().st_size for p, _ in files) * 2 + 1024 * 1024)
    with tempfile.TemporaryDirectory(prefix=".mwmanager-pack-work-", dir=package) as temp_name:
        temp = Path(temp_name)
        for count, (src, relative) in enumerate(files, 1):
            checkpoint(progress)
            dst = temp / relative
            dst.parent.mkdir(parents=True, exist_ok=True)
            if dst.exists():
                raise ValueError(f"Colliding normalized BSA path: {relative}")
            try:
                os.link(src, dst)
            except OSError:
                shutil.copy2(src, dst)
            if progress and count % 2000 == 0:
                progress(f"Preparing BSA for {plugin_name}: {count:,} assets ready…")
        base_name = Path(plugin_name).stem + "_assets.bsa"
        if progress:
            progress(f"Building BSA for {plugin_name} from {count:,} assets; please be patient…")
        proc = managed_processes.popen([str(tool), "pack", base_name], cwd=temp, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                text=True, errors="replace", bufsize=1,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        output = deque(maxlen=80)
        reader_errors = []

        def relay_output():
            try:
                with (temp / "bsapack.log").open("w", encoding="utf-8") as log:
                    for line in proc.stdout:
                        log.write(line)
                        line = line.rstrip()
                        if line:
                            output.append(line[-4000:])
                            if progress:
                                progress(f"BSAPack: {line}")
            except Exception as exc:
                reader_errors.append(exc)

        reader = threading.Thread(target=relay_output, name="MWManager BSAPack output", daemon=True)
        reader.start()
        try:
            deadline = time.monotonic() + 7200
            while True:
                checkpoint(progress)
                if time.monotonic() >= deadline:
                    raise RuntimeError(f"BSAPack timed out after two hours for {plugin_name}.")
                try:
                    returncode = proc.wait(timeout=0.2)
                    break
                except subprocess.TimeoutExpired:
                    continue
        except BaseException:
            managed_processes.terminate(proc)
            raise
        finally:
            reader.join(timeout=2)
            if reader.is_alive():
                managed_processes.terminate(proc)
                reader.join(timeout=2)
        if reader.is_alive():
            raise RuntimeError("BSAPack output pipe did not close; packing was not published.")
        if reader_errors:
            raise reader_errors[0]
        # the only loose file Off\\<plugin>\\ may hold is max_path_too_long.txt: the log goes in a reason folder
        log_path = package / "Off" / Path(plugin_name).stem / "packed into bsa" / "bsapack.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(temp / "bsapack.log", log_path)
        if returncode:
            raise RuntimeError(f"BSAPack failed for {plugin_name}: {' | '.join(output)[-2000:]}")
        outputs = sorted(temp.glob(Path(base_name).stem + "*.bsa"), key=lambda p: p.name.casefold())
        if not outputs:
            raise RuntimeError(f"BSAPack reported success but created no archive for {plugin_name}.")
        off = package / "Off" / Path(plugin_name).stem / "packed into bsa" / uuid.uuid4().hex
        tx = DurableTransaction(transaction_root, [package]).begin()
        try:
            record_path = package / ".mwmanager-bsa-state.json"
            tx.snapshot(record_path)
            published = []
            for source in outputs:
                checkpoint(progress)
                destination = package / source.name
                tx.move(source, destination)
                published.append(destination)
            # each loose file is hashed for recovery; one durable record per batch, not per file
            for start in range(0, len(files), 500):
                checkpoint(progress)
                if progress:
                    progress(f"MWMANAGER-STAGE: Moving packed loose files into Off for {plugin_name}: "
                             f"{start:,} of {len(files):,} (each is fingerprinted for recovery)")
                tx.move_many([(source, off / source.relative_to(package)) for source, _r in files[start:start + 500]])
            if progress:
                progress(f"MWMANAGER-STAGE: Fingerprinting {len(published)} new archive(s) for {plugin_name}…")
            from workflow_safety import atomic_json
            atomic_json(record_path, {
                "version": 1,
                "archives": [{"path": str(path.relative_to(package)), "sha256": sha256(path)} for path in published],
                "files": [{"source": str(Path(op["source"]).relative_to(package)),
                           "backup": str(Path(op["target"]).relative_to(package)), "sha256": op["sha256"]}
                          for op in tx.state["operations"] if Path(op["source"]).is_relative_to(package)
                          and Path(op["target"]).is_relative_to(off)]})
            tx.commit()
            if progress:
                progress(f"MWMANAGER-STAGE: Cleaning up the packing work folder for {plugin_name}…")
            return published
        except BaseException:
            tx.rollback()
            raise


def restore_packed_assets(package):
    """Restore retained loose inputs before changing options; remove only our exact outputs."""
    package = Path(package).resolve()
    with mutation_lock(package):
        DurableTransaction.recover(package / ".mwmanager-pack", [package])
        root = package / ".mwmanager-unpack"
        DurableTransaction.recover(root, [package])
        record_path = package / ".mwmanager-bsa-state.json"
        if not record_path.exists():
            return False
        record = json.loads(record_path.read_text(encoding="utf-8"))
        if record.get("version") != 1:
            raise ValueError("Unsupported generated BSA record; restage this package before changing its options.")

        def inside(relative):
            path = package / relative
            if not path.resolve().is_relative_to(package):
                raise ValueError(f"Unsafe generated BSA path: {relative}")
            return path

        archives = [(inside(item["path"]), item["sha256"]) for item in record["archives"]]
        files = [(inside(item["source"]), inside(item["backup"]), item["sha256"]) for item in record["files"]]
        for path, expected in archives:
            if not path.is_file() or sha256(path) != expected:
                raise RuntimeError(f"Generated BSA changed; preserving it for review: {path}")
        for source, backup, expected in files:
            if not backup.is_file() or sha256(backup) != expected:
                raise RuntimeError(f"Retained BSA input changed: {backup}")
            if source.exists() and (not source.is_file() or sha256(source) != expected):
                raise RuntimeError(f"Loose BSA input changed; preserving it for review: {source}")
        tx = DurableTransaction(root, [package]).begin()
        try:
            for index, (archive, _hash) in enumerate(archives):
                tx.move(archive, root / f"archive-{index}")
            # already verified above: reuse those hashes, one durable record for all the moves
            tx.move_many([(backup, source, expected) for source, backup, expected in files if not source.exists()])
            tx.move(record_path, root / "old-state.json")
            tx.commit()
            return True
        except BaseException:
            tx.rollback()
            raise


def register_archives(ini_path: Path, archives: list[Path], manager_dir: Path | None = None) -> list[str]:
    """Register archives and return only the exact entries this call added."""
    if not archives:
        return []
    raw = ini_path.read_bytes() if ini_path.exists() else b''
    if raw.startswith(b'\xef\xbb\xbf'):
        raw = raw[3:]
    text = raw.decode('cp1252', errors='replace') if raw else ''
    if text.startswith('\ufeff'):
        text = text[1:]
    newline = '\r\n' if '\r\n' in text else '\n'
    lines = text.splitlines()
    section = None
    archive_indices = []
    known = set()
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            section = stripped[1:-1].casefold()
        elif section == "archives" and "=" in line:
            key, value = line.split("=", 1)
            if key.strip().casefold().startswith("archive"):
                try:
                    archive_indices.append(int(key.strip()[7:].strip()))
                except ValueError:
                    pass
                known.add(value.strip().casefold())
    additions = [p.name for p in archives if p.name.casefold() not in known]
    if not additions:
        return []
    if any(line.strip().casefold() == "[archives]" for line in lines):
        start = next(i for i, line in enumerate(lines) if line.strip().casefold() == "[archives]")
        end = next((i for i in range(start + 1, len(lines)) if lines[i].strip().startswith("[")), len(lines))
        next_index = max(archive_indices, default=-1) + 1
        added_lines = [f"Archive {next_index + i}={name}" for i, name in enumerate(additions)]
        lines[end:end] = added_lines
    else:
        if lines and lines[-1].strip():
            lines.append("")
        added_lines = [f"Archive {i}={name}" for i, name in enumerate(additions)]
        lines += ["[Archives]"] + added_lines
    if manager_dir is None and ini_path.is_file():
        stamp = time.strftime("%Y%m%d-%H%M%S")
        backup = ini_path.with_name(f"{ini_path.name}.mwmanager-predeploy-{stamp}.bak")
        suffix = 1
        while backup.exists():
            backup = ini_path.with_name(f"{ini_path.name}.mwmanager-predeploy-{stamp}-{suffix}.bak")
            suffix += 1
        shutil.copy2(ini_path, backup)
    temp = ini_path.with_suffix(ini_path.suffix + ".mwmanager-tmp")
    temp.write_text(newline.join(lines) + newline, encoding="cp1252", errors="replace")
    os.replace(temp, ini_path)
    return added_lines


def unregister_archives(ini_path: Path, entries: list[str]) -> int:
    """Remove only the archive index/name entries saved by a deployment."""
    if not entries or not ini_path.is_file():
        return 0
    wanted = set()
    for entry in entries:
        if "=" in entry:
            key, value = entry.split("=", 1)
            wanted.add((key.strip().casefold(), value.strip().casefold()))
    raw = ini_path.read_bytes()
    if raw.startswith(b'\xef\xbb\xbf'):
        raw = raw[3:]
    text = raw.decode('cp1252', errors='replace')
    if text.startswith('\ufeff'):
        text = text[1:]
    newline = '\r\n' if '\r\n' in text else '\n'
    lines = text.splitlines()
    section = None
    kept = []
    removed = 0
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            section = stripped[1:-1].casefold()
        if section == "archives" and "=" in line:
            key, value = line.split("=", 1)
            if (key.strip().casefold(), value.strip().casefold()) in wanted:
                removed += 1
                continue
        kept.append(line)
    if removed:
        temp = ini_path.with_suffix(ini_path.suffix + ".mwmanager-tmp")
        temp.write_text(newline.join(kept) + newline, encoding="cp1252", errors="replace")
        os.replace(temp, ini_path)
    return removed


def _deployment_state_path(manager_dir: Path) -> Path:
    return manager_dir / "major_master_deployments.json"


def _read_deployment_state(manager_dir: Path) -> dict:
    try:
        data = json.loads(_deployment_state_path(manager_dir).read_text(encoding="utf-8"))
        if (isinstance(data, dict) and isinstance(data.get("deployments"), list)
                and all(isinstance(entry, dict) and isinstance(entry.get("operations", []), list)
                        for entry in data["deployments"])):
            return data
    except FileNotFoundError:
        return {"version": 1, "deployments": []}
    except (ValueError, TypeError) as exc:
        raise RuntimeError("Deployment state is corrupt; preserve it and recover before continuing.") from exc
    raise RuntimeError("Deployment state is invalid; refusing to discard its ownership records.")


def _write_deployment_state(manager_dir: Path, state: dict) -> None:
    from workflow_safety import atomic_json
    atomic_json(_deployment_state_path(manager_dir), state)


def recovery_pending(manager_dir):
    return any((Path(manager_dir) / "transactions" / name).is_dir()
               for name in ("major-master-deploy", "major-master-remove", "ghost-statics"))


def recover_deployment(manager_dir, game_dir, staging=None):
    manager_dir, game_dir = Path(manager_dir).resolve(), Path(game_dir).resolve()
    with mutation_lock(manager_dir, game_dir):
        recovered = False
        for name in ("major-master-remove", "major-master-deploy", "ghost-statics"):
            recovered |= DurableTransaction.recover(
                manager_dir / "transactions" / name,
                [manager_dir, game_dir, Path(staging) if staging else manager_dir / "staging" / "major_masters"])
        return recovered


def _snapshot_metadata(tx, manager_dir, data_dir):
    for path in (data_dir.parent / "Morrowind.ini", _deployment_state_path(manager_dir),
                 manager_dir / "journal" / "install.jsonl", manager_dir / "journal" / "runs.jsonl"):
        tx.snapshot(path)
    tx.snapshot(manager_dir / "game_catalog.sqlite3", database=True)



def _master_still_available(name, package, staging, data_dir, staged) -> bool:
    """True when this package can go away because the same master is still provided elsewhere."""
    other = staged.get(name)
    if other is not None and not other.resolve().is_relative_to(package):
        return True
    package, data_dir = Path(package).resolve(), Path(data_dir)
    for path in data_dir.glob("*"):
        if not path.is_file() or path.name.casefold() != name:
            continue
        try:
            for source in package.rglob("*"):
                if source.is_file() and source.name.casefold() == name and os.path.samefile(source, path):
                    return False
        except OSError:
            pass
        return True
    return False


def assert_package_disposable(package, staging, data_dir, manager_dir, configured, *, check_dependencies=True):
    """Backend guard shared by Unstage, re-extraction, and staging reset."""
    original = Path(package)
    if original.is_symlink() or getattr(original, "is_junction", lambda: False)():
        raise ValueError(f"Refusing to delete a linked package: {original}")
    package, staging = original.resolve(), Path(staging).resolve()
    if package == staging or package.parent != staging:
        raise ValueError(f"Unsafe package deletion: {package}")
    if recovery_pending(manager_dir):
        raise RuntimeError("Recover the interrupted deployment before changing staging.")
    for deployment in _read_deployment_state(Path(manager_dir))["deployments"]:
        for op in deployment.get("operations", []):
            if any(op.get(key) and Path(op[key]).resolve().is_relative_to(package)
                   for key in ("source", "backup")):
                raise ValueError(f"{package.name} is referenced by a deployment; remove that deployment first.")
    if package_has_live_deployment(package, data_dir):
        raise ValueError(f"{package.name} still owns live deployed files; remove its deployment first.")
    for name, source in staged_masters(staging, configured).items():
        if source.resolve().is_relative_to(package) and any(
                path.name.casefold() == name for path in Path(data_dir).glob("*") if path.is_file()):
            raise ValueError(f"{package.name} contains a deployed master; remove its deployment first.")
    if not check_dependencies:
        return
    # A fresh dependency scan, never GUI cached data, before any deletion.
    staged = staged_masters(staging, configured)
    masters = {name.casefold() for name, path in staged.items() if path.resolve().is_relative_to(package)}
    masters = {name for name in masters if not _master_still_available(
        name, package, staging, data_dir, staged)}
    if not masters:
        return
    for root in (staging, Path(data_dir)):
        for base, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if d.casefold() not in SKIP_FOLDERS and not d.startswith(".")]
            if Path(base).resolve().is_relative_to(package):
                dirs[:] = []
                continue
            for name in files:
                if Path(name).suffix.casefold() in {".esm", ".esp"}:
                    if esm_master_names(Path(base) / name) & masters:
                        raise ValueError(f"{package.name} is required by {name}; it cannot be discarded.")


def unstage_packages(packages, staging, data_dir, manager_dir, configured, progress=None):
    with mutation_lock(manager_dir, Path(data_dir).parent):
        for package in packages:
            assert_package_disposable(package, staging, data_dir, manager_dir, configured)
        from core_addons import _rmtree_clear_readonly
        for package in packages:
            if progress:
                progress(f"Removing staged package: {Path(package).name}")
            shutil.rmtree(package, onerror=_rmtree_clear_readonly)


def tracked_deployment_masters(manager_dir: Path) -> list[str]:
    state = _read_deployment_state(manager_dir)
    return list(dict.fromkeys(name for deployment in state["deployments"]
                              for name in deployment.get("masters", [])))


def deployment_statuses(names, data_dir: Path, manager_dir: Path, *, staged=()) -> dict[str, dict]:
    """Classify configured masters with one deployment-state read."""
    data_dir, manager_dir = Path(data_dir).resolve(), Path(manager_dir).resolve()
    names = list(names)
    staged_keys = ({str(name).casefold() for name in staged}
                   if not isinstance(staged, bool) else set())
    deployments = _read_deployment_state(manager_dir)["deployments"]
    tracked_names = {str(master).casefold()
                     for entry in deployments if isinstance(entry, dict)
                     for master in entry.get("masters", [])}
    active_targets = {
        os.path.normcase(os.path.abspath(operation["target"]))
        for entry in deployments if isinstance(entry, dict)
        for operation in entry.get("operations", [])
        if operation.get("target")
    }
    recovering = (manager_dir / "transactions" / "major-master-deploy").is_dir()
    statuses = {}
    for name in names:
        key = str(name).casefold()
        path = data_dir / name
        live = path.is_file()
        tracked = key in tracked_names
        if recovering:
            status = {"state": "recovery", "label": "Recovery required",
                      "live": live, "tracked": tracked}
        elif live and tracked and os.path.normcase(os.path.abspath(path)) in active_targets:
            status = {"state": "deployed", "label": "Deployed", "live": True, "tracked": True}
        elif tracked:
            status = {"state": "missing", "label": "Deployment incomplete",
                      "live": live, "tracked": True}
        elif live:
            status = {"state": "untracked", "label": "Untracked on disk",
                      "live": True, "tracked": False}
        elif staged is True or key in staged_keys:
            status = {"state": "ready", "label": "Staged",
                      "live": False, "tracked": False}
        else:
            status = {"state": "absent", "label": "Not staged", "live": False, "tracked": False}
        statuses[key] = status
    return statuses


def deployment_status(name: str, data_dir: Path, manager_dir: Path,
                      *, staged: bool = False) -> dict:
    """Classify one configured master from live files plus durable ownership state."""
    return deployment_statuses([name], data_dir, manager_dir, staged=staged)[str(name).casefold()]


def package_has_live_deployment(package: Path, data_dir: Path) -> bool:
    """An ESM or payload file in this package still owns a live game target."""
    package, data_dir = Path(package).resolve(), Path(data_dir).resolve()
    for source in package.rglob("*"):
        try:
            relative_parts = source.relative_to(package).parts
        except ValueError:
            continue
        if any(part.casefold() in SKIP_FOLDERS or part.startswith(".")
               for part in relative_parts[:-1]):
            continue
        if not source.is_file() or source.name.startswith("."):
            continue
        relative = _data_relative(package, source)
        if not relative.parts:
            continue
        target = (data_dir.parent / relative
                  if relative.parts[0].casefold() in GAME_ROOT_FOLDERS
                  else data_dir / source.name
                  if source.suffix.casefold() in {".esm", ".esp", ".bsa"} and relative.parts[0].casefold() != "grass"
                  else data_dir / relative)
        if not target.is_file():
            continue
        try:
            if os.path.samefile(source, target):
                return True
        except OSError:
            if target.stat().st_size == source.stat().st_size and sha256(target) == sha256(source):
                return True
    return False


def has_tracked_deployment(manager_dir: Path) -> bool:
    state = _read_deployment_state(manager_dir)
    return any(Path(operation.get(key, "")).exists()
               for deployment in state["deployments"]
               for operation in deployment.get("operations", [])
               for key in ("target", "backup") if operation.get(key)) or any(
        Path(move.get(key, "")).exists()
        for deployment in state["deployments"]
        for move in deployment.get("moves", [])
        for key in ("source", "target") if move.get(key))


def _remove_firemoth_selected(manager_dir: Path, package: Path) -> bool:
    """Read the saved TR option state; fall back to an active remover ESP in the package."""
    journal = manager_dir / "outputs" / "mwmanager_compatibility_journal.json"
    try:
        state = json.loads(journal.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        state = {}
    for entry in state.get("mods", {}).values():
        if not isinstance(entry, dict):
            continue
        try:
            if Path(entry.get("mod_dir", "")).resolve() != package.resolve():
                continue
        except (OSError, ValueError):
            continue
        selected = [str(value).casefold() for value in entry.get("selected", [])]
        activation = entry.get("activation", {})
        active_files = [str(value).casefold() for value in activation.get("files", {})]
        if any("firemoth" in value and ("remov" in value or "replacer" in value)
               for value in [*selected, *active_files]):
            return True
        # A matching journal entry is authoritative, including when the option is unselected.
        return False
    for base, dirs, files in os.walk(package):
        dirs[:] = [name for name in dirs if name.casefold() not in SKIP_FOLDERS and not name.startswith(".")]
        if any(name.casefold() == "tr_firemoth_remover.esp" for name in files):
            return True
    return False


def save_altered(paths, game_dir: Path, manager_dir: Path) -> Path:
    """Copy hand-edited deployed files, keeping their game-relative paths, where removal and rollback never look."""
    game_dir = Path(game_dir).resolve()
    folder = Path(manager_dir) / "altered_files" / time.strftime("%Y%m%d-%H%M%S")
    for path in map(Path, paths):
        target = folder / Path(path).resolve().relative_to(game_dir)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
    return folder


def _redated_plugin(target: Path, stat, operation: dict) -> bool:
    """Still the staged hardlink, a .esp/.esm, same size: only its date changed. The load order is the plugin
    dates and every sort sets them again without rewriting a byte (CR-25 stress run, rounds 3 and 4)."""
    return target.suffix.casefold() in (".esp", ".esm") and stat.st_size == operation.get("size")



def _deployments_in_removal_order(deployments):
    """Newest recorded deployment first (LIFO).

    Incremental option deploys append a new record at the end rather than
    mutating the original master record, so those new files come off before
    later plugins and before the base master files. Replacing that with an
    in-place edit of an older record put option files under later overlays
    and left removal blockers.
    """
    return list(reversed(deployments or []))


def _removal_order_warnings(deployments):
    """Warn when an incremental record is followed by a later record for the
    same master: LIFO would then try to remove the base files first."""
    last_incremental = {}
    warnings = []
    for index, record in enumerate(deployments or []):
        names = [str(name) for name in record.get("masters") or []]
        incremental = bool(record.get("incremental") or record.get("updated"))
        for name in names:
            key = name.casefold()
            if incremental:
                last_incremental[key] = (index, name)
            elif key in last_incremental:
                _prev, shown = last_incremental[key]
                warnings.append(
                    f"{shown}: a later deployment was recorded after an incremental "
                    "update; removal would reach the earlier files first"
                )
    return warnings


def removal_blockers(staging: Path, data_dir: Path, manager_dir: Path) -> list[str]:
    """Read-only: the deployed major-master files remove_deployed would have to leave in place - replaced since
    (a plugin deployed after the masters moved the master's link into its own backup) or edited. Empty when
    the deployment can come out cleanly."""
    staging, data_dir, manager_dir = (Path(p).resolve() for p in (staging, data_dir, manager_dir))
    blockers = []
    for deployment in _read_deployment_state(manager_dir)["deployments"]:
        for operation in deployment.get("operations", []):
            source, target = Path(operation.get("source", "")), Path(operation.get("target", ""))
            if not target.is_file():
                continue
            try:
                same = source.is_file() and os.path.samefile(source, target)
            except OSError:
                same = False
            if not same:
                backup = Path(operation["backup"]) if operation.get("backup") else None
                if (operation.get("original_sha256") and not (backup and backup.exists())
                        and sha256(target) == operation["original_sha256"]):
                    continue        # an earlier interrupted removal already put the original back
                blockers.append(str(target))
            elif "mtime_ns" in operation:
                stat = target.stat()
                if ((stat.st_size, stat.st_mtime_ns) != (operation["size"], operation["mtime_ns"])
                        and not _redated_plugin(target, stat, operation)):
                    blockers.append(str(target))
    return blockers


def remove_deployed(staging: Path, data_dir: Path, manager_dir: Path, progress=None, *, remove_edited=False) -> dict:
    staging, data_dir, manager_dir = (Path(p).resolve() for p in (staging, data_dir, manager_dir))
    with mutation_lock(manager_dir, Path(data_dir).parent):
        recover_deployment(manager_dir, Path(data_dir).parent, staging)
        tx = DurableTransaction(manager_dir / "transactions" / "major-master-remove",
                                [manager_dir, data_dir.parent, staging]).begin()
        try:
            _snapshot_metadata(tx, manager_dir, data_dir)
            result = _remove_deployed(staging, data_dir, manager_dir, progress, tx=tx, remove_edited=remove_edited)
            handoffs = result.pop("handoffs", [])
            result["handed_over"] = len(handoffs)
            handed = {deploy_sharing.path_key(item["target"]) for item in handoffs}
            changed = {Path(op[key]) for op in tx.state["operations"] for key in ("source", "target")
                       if Path(op[key]).is_relative_to(data_dir.parent)
                       and deploy_sharing.path_key(op[key]) not in handed}
            if changed or handoffs:
                from mwmanager_journal import Journal, rel_of, stat_marker
                ledger = Journal(manager_dir / "journal")
                run = ledger.start_run("major_master_deploy.py", {"operation": "remove deployment"})
                for path in sorted(changed):
                    ledger.record(run["run"], rel_of(data_dir.parent, path),
                                  "replace" if path.is_file() else "remove",
                                  sha256(path) if path.is_file() else None,
                                  {"kind": "absent"}, tag="major-master-removal")
                if handoffs:            # the plugin that ships the same bytes now owns the file
                    ledger.record_many([{"run": run["run"], "path": rel_of(data_dir.parent, Path(item["target"])),
                                         "action": "replace", "after_sha256": stat_marker(Path(item["target"]).stat()),
                                         "original": None, "tag": "major-master-handoff",
                                         "owner": item.get("mod"), "label": item.get("label")}
                                        for item in handoffs], batch_min=1)
                ledger.finish_run(run)
            tx.commit()
            return result
        except BaseException:
            tx.rollback()
            raise


def _remove_deployed(staging: Path, data_dir: Path, manager_dir: Path, progress=None, *, tx, remove_edited=False) -> dict:
    """Remove only tracked MWManager links, restore overwritten files, and undo registrations/indexing."""
    staging, data_dir, manager_dir = staging.resolve(), data_dir.resolve(), manager_dir.resolve()
    state = _read_deployment_state(manager_dir)
    deployments = state["deployments"]
    if not deployments:
        return {"masters": [], "removed": 0, "restored": 0, "archives": [], "registrations": 0, "pending": 0, "edited": []}
    if os.path.splitdrive(str(staging))[0].casefold() != os.path.splitdrive(str(data_dir))[0].casefold():
        raise ValueError("Major-master staging and Data Files must be on the same drive.")
    removed = restored = registrations = 0
    all_masters, all_archives, pending_deployments, edited = [], [], [], []
    plugin_state = deploy_sharing.read_state(manager_dir / deploy_sharing.PLUGIN_STATE)
    claims = deploy_sharing.claims_index(plugin_state)
    handoffs = []
    ini_path = data_dir.parent / "Morrowind.ini"
    order_warnings = _removal_order_warnings(deployments)
    if order_warnings and progress:
        for warning in order_warnings:
            progress("WARNING: deployment removal order: " + warning)
    for deployment in _deployments_in_removal_order(deployments):
        all_masters.extend(deployment.get("masters", []))
        all_archives.extend(deployment.get("archives", []))
        operations = deployment.get("operations", [])
        pending_operations = []
        pending_moves = []
        for index, operation in enumerate(reversed(operations), 1):
            source = Path(operation.get("source", ""))
            target = Path(operation.get("target", ""))
            backup_name = operation.get("backup")
            backup = Path(backup_name) if backup_name else None
            if not target.is_absolute() or not (target.is_relative_to(data_dir) or any(
                    target.is_relative_to(data_dir.parent / name) for name in GAME_ROOT_FOLDERS)):
                raise ValueError(f"Deployment state contains an unsafe target path: {target}")
            if source.is_absolute() and not source.is_relative_to(staging):
                raise ValueError(f"Deployment state contains an unsafe source path: {source}")
            if (backup and backup.is_file() and operation.get("original_sha256")
                    and sha256(backup) != operation["original_sha256"]):
                pending_operations.append(operation)
                continue
            if (target.is_file() and operation.get("original_sha256") and
                    sha256(target) == operation["original_sha256"] and not (backup and backup.exists())):
                continue  # An older interrupted removal already restored this original.
            source_matches = False
            if target.is_file() and source.is_file():
                try:
                    source_matches = os.path.samefile(source, target)
                except OSError:
                    pass
            if source_matches and "mtime_ns" in operation:
                stat = target.stat()
                if (stat.st_size, stat.st_mtime_ns) != (operation["size"], operation["mtime_ns"]) \
                        and not remove_edited and not _redated_plugin(target, stat, operation):
                    edited.append(str(target))          # changed since deployment: the user decides
                    pending_operations.append(operation)
                    continue
            elif source_matches and operation.get("sha256"):   # older records: no size/mtime saved
                source_matches = sha256(target) == operation["sha256"]
            # Legacy records have no installed hash: preserve uncertain edits.
            elif source_matches and operation.get("verification") != "hardlink":
                source_matches = False
            heir = None
            if source_matches and claims:
                waiting = claims.get((deploy_sharing.MAJOR, None, deploy_sharing.path_key(target)))
                heir = deploy_sharing.heir_for(waiting, manager_dir / "staging" / "plugins") if waiting else None
            if heir:                # a plugin ships the same bytes: its own link replaces the master's
                tx.link(heir[2], target, tx.root / ("removed-" + uuid.uuid4().hex))
                moved = None
                if backup and backup.is_file() and (backup.is_relative_to(staging) or
                        backup.is_relative_to(manager_dir / "deployment_backups")):
                    moved = deploy_sharing.handoff_backup(heir[3], heir[1])
                    tx.move(backup, moved)
                deploy_sharing.take_over(heir, target, moved)
                handoffs.append({"target": str(target), "mod": heir[0].get("mod"), "label": heir[0].get("label")})
                continue
            if source_matches:
                tx.move(target, tx.root / ("removed-" + uuid.uuid4().hex))
                removed += 1
            elif target.exists():
                # Preserve modified/uncertain targets and their backups for a later safe retry.
                pending_operations.append(operation)
                continue
            if backup and backup.is_file() and (backup.is_relative_to(staging) or
                    backup.is_relative_to(manager_dir / "deployment_backups")) and not target.exists():
                if operation.get("original_sha256") and sha256(backup) != operation["original_sha256"]:
                    pending_operations.append(operation)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                tx.move(backup, target)
                restored += 1
            if progress and index % 100 == 0:
                progress(f"Removing deployed masters: checked {index:,} of {len(operations):,} files.")
        for move in reversed(deployment.get("moves", [])):
            source, target = Path(move.get("source", "")), Path(move.get("target", ""))
            if not source.is_absolute() or not target.is_absolute() or not source.is_relative_to(data_dir) or not target.is_relative_to(data_dir):
                raise ValueError(f"Deployment state contains an unsafe moved-file path: {source} -> {target}")
            if not target.exists():
                continue
            if source.exists() or (move.get("sha256") and sha256(target).casefold() != str(move["sha256"]).casefold()):
                pending_moves.append(move)
                continue
            source.parent.mkdir(parents=True, exist_ok=True)
            tx.move(target, source)
            restored += 1
        if pending_operations or pending_moves:
            pending_deployments.append({**deployment, "operations": list(reversed(pending_operations)),
                                        "moves": list(reversed(pending_moves))})
            continue
        registrations += unregister_archives(ini_path, deployment.get("registered_archives", []))
        catalog = manager_dir / "game_catalog.sqlite3"
        if catalog.is_file():
            with closing(sqlite3.connect(catalog)) as db, db:
                for name in deployment.get("masters", []):
                    db.execute("DELETE FROM esm_record WHERE lower(source_file)=lower(?)", (name,))
                for name in deployment.get("archives", []):
                    db.execute("DELETE FROM bsa_asset WHERE lower(archive_file)=lower(?)", (name,))
                db.commit()
    state["deployments"] = list(reversed(pending_deployments))
    _write_deployment_state(manager_dir, state)
    if handoffs:
        from workflow_safety import atomic_json
        tx.snapshot(manager_dir / deploy_sharing.PLUGIN_STATE)
        atomic_json(manager_dir / deploy_sharing.PLUGIN_STATE, plugin_state)
    return {"masters": list(dict.fromkeys(all_masters)), "removed": removed, "restored": restored,
            "handoffs": handoffs,
            "archives": list(dict.fromkeys(all_archives)), "registrations": registrations, "edited": edited,
            "pending": sum(len(item.get("operations", [])) + len(item.get("moves", []))
                            for item in pending_deployments),
            "order_warnings": order_warnings}


def _finalize_deployment_backup(backup_root, operations, data_dir):
    """Write SHA256SUMS.txt and a relative ROLLBACK.ps1 for replaced live files."""
    from mwmanager_backup_manifest import write_manifest_if_present
    root = Path(backup_root)
    game = Path(data_dir).parent
    pairs = []
    if root.is_dir():
        for operation in operations:
            backup = operation.get("backup")
            target = operation.get("target")
            if not backup or not target:
                continue
            backup = Path(backup)
            if backup.is_file() and backup.resolve().is_relative_to(root.resolve()):
                pairs.append((backup, Path(target).resolve().relative_to(game.resolve()).as_posix()))
    return write_manifest_if_present(root, pairs or None, game_dir=game)


def replace_deployed_master(staging: Path, data_dir: Path, manager_dir: Path, configured: list[str],
                            master: str, *, include_assets: bool = True, progress=None) -> dict:
    """Replace one already-deployed major master with the staged package now selected for it.

    Dependents stay in Data Files and keep their load order. Files unique to the old package
    are removed, overlapping files are replaced, BSA registration is updated, and the journal
    records the change. If the master is staged but not yet in Data Files, this deploys it.
    """
    staging, data_dir, manager_dir = (Path(p).resolve() for p in (staging, data_dir, manager_dir))
    master_key = master.casefold()
    proper = next((name for name in configured if name.casefold() == master_key), master)
    with mutation_lock(manager_dir, Path(data_dir).parent):
        recover_deployment(manager_dir, Path(data_dir).parent, staging)
        staged = staged_masters(staging, configured)
        if master_key not in staged:
            raise ValueError(f"{proper} is not staged, so it cannot be swapped.")
        new_package = _package_of(staged[master_key], staging)
        if not (data_dir / proper).is_file() and not any(
                p.is_file() and p.name.casefold() == master_key for p in data_dir.glob("*")):
            return _deploy(staging, data_dir, manager_dir, configured, include_assets=include_assets,
                           progress=progress, selected=[proper])
        return _replace_deployed_master(
            staging, data_dir, manager_dir, configured, proper, new_package,
            include_assets=include_assets, progress=progress)


def _replace_deployed_master(staging, data_dir, manager_dir, configured, master, new_package, *,
                             include_assets, progress):
    master_key = master.casefold()
    state = _read_deployment_state(manager_dir)
    old_packages = []
    seen = set()
    for deployment in state["deployments"]:
        for operation in deployment.get("operations", []):
            source = Path(operation.get("source", ""))
            target = Path(operation.get("target", ""))
            package = _staged_package_for_source(source, staging)
            if package is None or package == new_package:
                continue
            belongs = (target.is_absolute() and target.name.casefold() == master_key) or (
                package.is_dir() and any(p.name.casefold() == master_key for p in package.rglob("*.esm")))
            if belongs:
                key = str(package).casefold()
                if key not in seen:
                    seen.add(key)
                    old_packages.append(package)
    if not old_packages:
        # The selected package may already be the live one.
        if package_has_live_deployment(new_package, data_dir):
            if progress:
                progress(f"{master} is already deployed from {new_package.name}.")
            return {"ready": [master], "linked": [], "removed": [], "archives": [p.name for p in _bsa_files(new_package)],
                    "replaced": False, "old_packages": [], "new_package": str(new_package)}
        # Fallback: treat every other staged package that still ships this master as the old one.
        for path in new_package.parent.iterdir() if new_package.parent.is_dir() else []:
            if path.is_dir() and not path.name.startswith(".") and path != new_package:
                if any(p.name.casefold() == master_key for p in path.rglob("*.esm")):
                    old_packages.append(path)
    if progress:
        progress(f"Replacing deployed {master} with {new_package.name}…")

    def deployable_map(package: Path) -> dict[str, Path]:
        mapping = {}
        for base, dirs, files in os.walk(package):
            dirs[:] = [d for d in dirs if d.casefold() not in SKIP_FOLDERS and not d.startswith(".")]
            for filename in files:
                source = Path(base) / filename
                if source.is_symlink() or filename.startswith(".") or filename.casefold() == ".mwmanager-stage.json":
                    continue
                if source.suffix.casefold() == ".esm" and filename.casefold() != master_key:
                    continue
                if not include_assets and source.suffix.casefold() not in {".esm", ".bsa", ".esp"}:
                    continue
                rel = _data_relative(package, source)
                if not rel.parts:
                    continue
                target = (data_dir.parent / rel if rel.parts[0].casefold() in GAME_ROOT_FOLDERS
                          else data_dir / filename if source.suffix.casefold() in {".esm", ".esp", ".bsa"}
                          and rel.parts[0].casefold() != "grass"
                          else data_dir / rel)
                if is_loading_splash(rel):
                    target = splash_deploy_target(source, target)
                mapping[os.path.normcase(str(target))] = (source, target, rel)
        return mapping

    new_files = deployable_map(new_package)
    old_files = {}
    for package in old_packages:
        old_files.update(deployable_map(package))
    old_bsas = [p for package in old_packages for p in _bsa_files(package)]
    new_bsas = _bsa_files(new_package)
    new_bsa_names = {p.name.casefold() for p in new_bsas}

    tx = DurableTransaction(manager_dir / "transactions" / "major-master-swap",
                            [manager_dir, data_dir.parent, staging]).begin()
    backup_root = manager_dir / "deployment_backups" / uuid.uuid4().hex
    operations = []
    removed_targets = []
    try:
        _snapshot_metadata(tx, manager_dir, data_dir)
        leftovers = [item for key, item in old_files.items() if key not in new_files]
        for _source, target, rel in leftovers:
            if not target.is_file():
                continue
            tx.move(target, tx.root / ("removed-" + uuid.uuid4().hex))
            removed_targets.append(target)
            if progress:
                progress(f"Removed leftover {rel.as_posix()} from the previous variant.")
        batch, batch_rel, batch_targets = [], [], set()

        def flush():
            if not batch:
                return
            operations.extend(tx.link_many(batch))
            batch.clear()
            batch_rel.clear()
            batch_targets.clear()

        linked = []
        for key, (source, target, rel) in new_files.items():
            if target.is_file():
                try:
                    if os.path.samefile(source, target):
                        continue
                except OSError:
                    pass
                # HD and SD often ship an identical Tamriel_Data.esm; still retarget the
                # hardlink so the old package no longer owns the live file.
            if key in batch_targets:
                flush()
            backup = backup_root / new_package.name / str(len(operations) + len(batch)) / rel
            src_digest = tgt_digest = None
            if target.is_file() and target.stat().st_size == source.stat().st_size:
                src_digest, tgt_digest = sha256(source), sha256(target)
            batch.append((source, target, backup, src_digest, tgt_digest))
            batch_rel.append(str(rel))
            batch_targets.add(key)
            linked.append(str(rel))
            if len(batch) >= 256:
                flush()
        flush()

        ini_path = data_dir.parent / "Morrowind.ini"
        stale_entries = []
        for deployment in state["deployments"]:
            for entry in deployment.get("registered_archives", []):
                name = entry.split("=", 1)[-1].strip() if "=" in entry else entry
                if name.casefold() in {p.name.casefold() for p in old_bsas} and name.casefold() not in new_bsa_names:
                    stale_entries.append(entry)
        unregistered = unregister_archives(ini_path, stale_entries) if stale_entries else 0
        registered = register_archives(ini_path, new_bsas, manager_dir) if new_bsas else []

        catalog_module, catalog = _load_catalog(manager_dir)
        db_path = manager_dir / "game_catalog.sqlite3"
        if db_path.is_file() or catalog.is_dir():
            import sqlite3
            from contextlib import closing
            with closing(sqlite3.connect(db_path)) as db, db:
                if (catalog / "schema.sql").is_file():
                    catalog_module.create_schema(db, catalog / "schema.sql")
                priority = {name.casefold(): index + 3 for index, name in enumerate(configured)}
                catalog_module.index_esm(db, data_dir / master, priority.get(master_key, 3))
                for plugin in configured:
                    if (data_dir / plugin).is_file():
                        db.execute("UPDATE esm_record SET load_order=? WHERE lower(source_file)=lower(?)",
                                   (priority.get(plugin.casefold(), 3), plugin))
                for package in old_packages:
                    for archive in _bsa_files(package):
                        if archive.name.casefold() not in new_bsa_names:
                            db.execute("DELETE FROM bsa_asset WHERE lower(archive_file)=lower(?)",
                                       (archive.name,))
                for archive in new_bsas:
                    live = data_dir / archive.name
                    catalog_module.index_bsa(db, live if live.is_file() else archive)
                db.commit()

        import mwmanager_journal
        from mwmanager_journal import Journal, rel_of
        ledger = Journal(manager_dir / "journal")
        if removed_targets:
            run = ledger.start_run("major_master_deploy.py", {"operation": "swap variant", "master": master})
            for path in removed_targets:
                ledger.record(run["run"], rel_of(data_dir.parent, path), "remove", None,
                              {"kind": "absent"}, tag="major-master-variant-swap")
            ledger.finish_run(run)
        if operations:
            ledger.record_deployment(
                data_dir.parent, operations, tool="major_master_deploy.py", tag="major-master-deployment",
                inputs={"masters": [master], "include_assets": include_assets, "operation": "swap variant"},
                progress=progress)

        # Drop only this master's operations that came from old packages; keep dependents.
        old_keys = {str(p.resolve()).casefold() for p in old_packages}
        new_deployments = []
        for deployment in state["deployments"]:
            kept_ops, dropped = [], []
            for operation in deployment.get("operations", []):
                source = Path(operation.get("source", ""))
                package = _staged_package_for_source(source, staging)
                if package is not None and str(package.resolve()).casefold() in old_keys:
                    dropped.append(operation)
                else:
                    kept_ops.append(operation)
            kept_archives = [entry for entry in deployment.get("registered_archives", [])
                             if entry not in stale_entries]
            kept_bsa_names = [name for name in deployment.get("archives", [])
                              if name.casefold() not in {p.name.casefold() for p in old_bsas}
                              or name.casefold() in new_bsa_names]
            masters = [name for name in deployment.get("masters", []) if name.casefold() != master_key]
            if kept_ops or deployment.get("moves"):
                new_deployments.append({**deployment, "operations": kept_ops, "masters": masters,
                                        "archives": kept_bsa_names, "registered_archives": kept_archives})
        if operations or registered:
            new_deployments.append({
                "deployed_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                "masters": [master],
                "archives": [p.name for p in new_bsas],
                "registered_archives": registered,
                "operations": operations,
                "moves": [],
            })
        _write_deployment_state(manager_dir, {"version": state.get("version", 1), "deployments": new_deployments})
        _finalize_deployment_backup(backup_root, operations, data_dir)
        tx.commit()
    except Exception:
        tx.rollback()
        raise
    return {"ready": [master], "linked": linked, "removed": [str(p) for p in removed_targets],
            "archives": [p.name for p in new_bsas], "registrations": registered,
            "unregistered": unregistered, "replaced": True,
            "old_packages": [str(p) for p in old_packages], "new_package": str(new_package)}




def _later_owned_targets(deployments, master_keys):
    """Targets written by deployments recorded after the last record for these masters.

    Incremental option deploy must not overwrite those files: a later plugin already
    covered them, and LIFO removal still expects the later owner to go first.
    If these masters were never deployed, return an empty set so first-time deploy
    keeps its normal backup-and-replace behaviour.
    """
    keys = {str(name).casefold() for name in master_keys}
    last = -1
    for index, record in enumerate(deployments or []):
        names = {str(name).casefold() for name in record.get("masters") or []}
        if keys & names:
            last = index
    if last < 0:
        return set()
    owned = set()
    for record in deployments[last + 1:]:
        for operation in record.get("operations") or []:
            target = operation.get("target")
            if target:
                owned.add(os.path.normcase(str(Path(target))))
    return owned


def _would_link_package_file(source, package, data_dir, include_assets, esm_keys, later_owned):
    """True when _deploy would hardlink this staged file onto Data Files."""
    source = Path(source)
    package, data_dir = Path(package), Path(data_dir)
    if source.is_symlink() or source.name.casefold() == ".mwmanager-stage.json" or source.name.startswith("."):
        return False
    if source.suffix.casefold() == ".esm" and source.name.casefold() not in esm_keys:
        return False
    if not include_assets and source.suffix.casefold() not in {".esm", ".bsa", ".esp"}:
        return False
    rel = _data_relative(package, source)
    if not rel.parts:
        return False
    target = (data_dir.parent / rel if rel.parts[0].casefold() in GAME_ROOT_FOLDERS
              else data_dir / source.name if source.suffix.casefold() in {".esm", ".esp", ".bsa"}
              and rel.parts[0].casefold() != "grass"
              else data_dir / rel)
    if is_loading_splash(rel):
        target = splash_deploy_target(source, target)
    if target.exists():
        try:
            if target.is_file() and os.path.samefile(source, target):
                return False
        except OSError:
            pass
        if target.is_file() and target.stat().st_size == source.stat().st_size and sha256(target) == sha256(source):
            return False
        if os.path.normcase(str(target)) in later_owned:
            return False
    return True


def _package_has_undeployed_files(package, data_dir, include_assets, esm_keys, later_owned):
    package = Path(package)
    for base, dirs, files in os.walk(package):
        dirs[:] = [name for name in dirs if name.casefold() not in SKIP_FOLDERS and not name.startswith(".")]
        for filename in files:
            source = Path(base) / filename
            if _would_link_package_file(source, package, data_dir, include_assets, esm_keys, later_owned):
                return True
    return False


def deploy(staging: Path, data_dir: Path, manager_dir: Path, configured: list[str], *, build_bsa: bool = False,
           include_assets: bool = True, progress=None, selected: list[str] | None = None) -> dict:
    with mutation_lock(manager_dir, Path(data_dir).parent):
        recover_deployment(manager_dir, Path(data_dir).parent, staging)
        return _deploy(staging, data_dir, manager_dir, configured, build_bsa=build_bsa,
                       include_assets=include_assets, progress=progress, selected=selected)


def _deploy(staging: Path, data_dir: Path, manager_dir: Path, configured: list[str], *, build_bsa=False,
            include_assets=True, progress=None, selected=None) -> dict:
    """Hardlink staged package files, register archives, and index ESM/BSA data."""
    staging, data_dir, manager_dir = staging.resolve(), data_dir.resolve(), manager_dir.resolve()
    if os.path.splitdrive(str(staging))[0].casefold() != os.path.splitdrive(str(data_dir))[0].casefold():
        raise ValueError("Major-master staging and Data Files must be on the same drive for hardlinks.")
    staged = staged_masters(staging, configured)
    selected_keys = {name.casefold() for name in selected} if selected is not None else None
    ready = [name for name in configured if name.casefold() in staged and not (data_dir / name).is_file()
             and (selected_keys is None or name.casefold() in selected_keys)]
    already = [name for name in configured if name.casefold() in staged and (data_dir / name).is_file()
               and (selected_keys is None or name.casefold() in selected_keys)]
    later_owned = _later_owned_targets(
        _read_deployment_state(manager_dir).get("deployments") or [],
        {name.casefold() for name in already},
    )
    updates = []
    for name in already:
        esm_keys = {name.casefold()}
        if any(_package_has_undeployed_files(package, data_dir, include_assets, esm_keys, later_owned)
               for package, _plugins in _package_roots(staging, [name])):
            updates.append(name)
    deploying = [name for name in configured if name in ready or name in updates]
    if not deploying:
        raise ValueError("No staged, undeployed major masters are ready to deploy.")
    import mwmanager_journal
    if not mwmanager_journal.Journal(manager_dir / "journal").has_baseline():
        raise RuntimeError("deployment requires a game baseline so rollback can remove it")
    package_info = _package_roots(staging, deploying)
    ready_keys = {name.casefold() for name in deploying}
    selected_for_bsa = ({name.casefold() for name in ready} if build_bsa is True else
                        {str(name).casefold() for name in build_bsa} if build_bsa else set())
    if selected_for_bsa:
        tool = find_bsapack()
        if not tool:
            raise FileNotFoundError("bsapack.dej.exe was not found in MWManager's tools folder or on PATH.")
        for package, plugins in package_info:
            selected = [plugin for plugin in plugins if plugin.casefold() in selected_for_bsa]
            if selected:
                plugin = selected[0]
                if progress: progress(f"Building BSA for {plugin} (BSAPack will split archives at 2 GB).")
                _pack_assets(package, plugin, tool, progress)
    data_dir.mkdir(parents=True, exist_ok=True)
    linked, backed_up, skipped = [], [], []
    operations = []
    moves = []
    registered_archives = []
    tx = DurableTransaction(manager_dir / "transactions" / "major-master-deploy",
                            [manager_dir, data_dir.parent, staging]).begin()
    backup_root = manager_dir / "deployment_backups" / uuid.uuid4().hex
    try:
        _snapshot_metadata(tx, manager_dir, data_dir)
        for package, plugins in package_info:
            if not any(name.casefold() == "tr_mainland.esm" for name in plugins):
                continue
            if _remove_firemoth_selected(manager_dir, package):
                if progress: progress("Tamriel Rebuilt includes the selected Firemoth remover; preserving the shipped Siege at Firemoth plugin.")
                continue
            source = data_dir / "Siege at Firemoth.esp"
            target = data_dir / "Off" / "Official Add-Ons" / source.name
            if not source.is_file():
                continue
            if target.exists():
                if progress: progress(f"Firemoth was not moved because the preservation path already exists: {target}")
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            if progress:
                progress("Preserving shipped Siege at Firemoth.esp in Off; hashing and moving it…")
            moved = tx.move(source, target)
            digest = moved["sha256"]
            moves.append({"source": str(source), "target": str(target), "sha256": digest})
            if progress: progress("Moved shipped Siege at Firemoth.esp to Off/Official Add-Ons because Tamriel Rebuilt was deployed without Remove Firemoth.")
        import mwmanager_journal
        mod_journal = mwmanager_journal.Journal(manager_dir / "journal")
        mod_of_package = {}
        for package, plugins in package_info:
            package_label = Path(package).name
            mod_of_package[package_label] = mod_journal.mod_key(package)
            if progress:
                progress(f"MWMANAGER-STAGE: Hardlinking {package_label}: scanning deployable files…")
            file_count = 0
            last_heartbeat = time.monotonic()
            batch = []
            batch_rel = []
            batch_targets = set()

            def flush_batch():
                nonlocal last_heartbeat
                if not batch:
                    return
                new_operations = tx.link_many(batch)
                for operation in new_operations:
                    operation["mod"] = mod_of_package[package_label]
                    operation["label"] = package_label
                operations.extend(new_operations)
                linked.extend(batch_rel)
                batch.clear()
                batch_rel.clear()
                batch_targets.clear()
                if progress:
                    progress(f"MWMANAGER-STAGE: Hardlinking {package_label}: "
                             f"{file_count:,} files scanned; {len(operations):,} linked")
                last_heartbeat = time.monotonic()

            for base, dirs, files in os.walk(package):
                dirs[:] = [d for d in dirs if d.casefold() not in SKIP_FOLDERS and not d.startswith(".")]
                for filename in files:
                    file_count += 1
                    source = Path(base) / filename
                    if source.is_symlink():
                        raise ValueError(f"Refusing to deploy a symbolic link: {source}")
                    if filename.casefold() == ".mwmanager-stage.json" or filename.startswith("."):
                        continue
                    # Only deploy configured masters; other plugin files in the same archive remain staged.
                    if source.suffix.casefold() == ".esm" and filename.casefold() not in ready_keys:
                        continue
                    if not include_assets and source.suffix.casefold() not in {".esm", ".bsa", ".esp"}:
                        continue
                    rel = _data_relative(package, source)
                    if not rel.parts:
                        continue
                    # Plugins and archives must live at the Data Files root even if tidy left them nested - but
                    # not MGE XE grass plugins: they go to Data Files\Grass, where the game never loads them
                    target = (data_dir.parent / rel if rel.parts[0].casefold() in GAME_ROOT_FOLDERS
                              else data_dir / filename if source.suffix.casefold() in {".esm", ".esp", ".bsa"}
                              and rel.parts[0].casefold() != "grass"
                              else data_dir / rel)
                    loading_splash = is_loading_splash(rel)
                    if loading_splash:
                        target = splash_deploy_target(source, target)
                    target_key = os.path.normcase(str(target))
                    if target_key in batch_targets:
                        flush_batch()
                        if loading_splash:
                            target = splash_deploy_target(source, data_dir / rel)
                            target_key = os.path.normcase(str(target))
                    backup = backup_root / package.name / str(len(operations)) / rel
                    source_digest = None
                    target_digest = None
                    if target.exists():
                        if target.is_file() and os.path.samefile(source, target):
                            skipped.append(str(rel))      # already this link
                            continue
                        if target.is_file() and target.stat().st_size == source.stat().st_size:
                            target_digest = sha256(target)
                            source_digest = sha256(source)
                            if target_digest == source_digest:
                                skipped.append(str(rel))
                                continue
                        if not target.is_file():
                            raise IsADirectoryError(f"A directory blocks deployment of {target}")
                        if os.path.normcase(str(target)) in later_owned:
                            skipped.append(str(rel))
                            continue
                        backed_up.append((target, backup))
                    batch.append((source, target, backup, source_digest, target_digest))
                    batch_rel.append(str(rel))
                    batch_targets.add(target_key)
                    if len(batch) >= 256 or time.monotonic() - last_heartbeat >= 5:
                        flush_batch()
            flush_batch()
            if progress:
                progress(
                    f"Hardlinking {package_label}: scan complete, {file_count:,} file(s) examined.")
        ini_path = data_dir.parent / "Morrowind.ini"
        archives = []
        seen_archives = set()
        for package, _plugins in package_info:
            for archive in _bsa_files(package):
                if archive.name.casefold() not in seen_archives:
                    archives.append(archive)
                    seen_archives.add(archive.name.casefold())
        registered_archives = register_archives(ini_path, archives, manager_dir)
        if progress:
            progress(f"Registered {len(registered_archives):,} BSA archive(s); building catalog…")
        # Index after deployment. The catalog keeps full record bodies and BSA member provenance.
        catalog_module, catalog = _load_catalog(manager_dir)
        db_path = manager_dir / "game_catalog.sqlite3"
        with closing(sqlite3.connect(db_path)) as db, db:
            catalog_module.create_schema(db, catalog / "schema.sql")
            priority = {name.casefold(): index + 3 for index, name in enumerate(configured)}
            for plugin in ready:
                if progress:
                    progress(f"Cataloguing major master {plugin}…")
                catalog_module.index_esm(db, data_dir / plugin, priority[plugin.casefold()])
            for plugin in configured:
                if (data_dir / plugin).is_file():
                    db.execute("UPDATE esm_record SET load_order=? WHERE lower(source_file)=lower(?)",
                               (priority[plugin.casefold()], plugin))
            for archive in archives:
                if progress:
                    progress(f"Cataloguing archive {archive.name}…")
                catalog_module.index_bsa(db, archive)
            if progress:
                progress("Cataloguing complete; checking record conflicts…")
            if ready:
                placeholders = ",".join("?" for _ in ready)
                conflicts = db.execute(
                    f"SELECT record_tag, editor_id, group_concat(source_file), COUNT(DISTINCT hex(body_sha256)) "
                    f"FROM esm_record WHERE editor_id_norm IS NOT NULL AND EXISTS ("
                    f"SELECT 1 FROM esm_record AS selected WHERE selected.record_tag=esm_record.record_tag "
                    f"AND selected.editor_id_norm=esm_record.editor_id_norm AND selected.source_file IN ({placeholders})) "
                    f"GROUP BY record_tag, editor_id_norm HAVING COUNT(DISTINCT source_file) > 1 "
                    f"AND COUNT(DISTINCT hex(body_sha256)) > 1 ORDER BY record_tag, editor_id_norm",
                    ready).fetchall()
            else:
                conflicts = []
        deployment = {
            "deployed_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "masters": deploying,
            "archives": [Path(item["source"]).name for item in operations
                         if Path(item["source"]).suffix.casefold() == ".bsa"],
            "registered_archives": registered_archives,
            "operations": operations,
            "moves": moves,
        }
        if progress:
            progress("MWMANAGER-STAGE: Verifying deployed files for rollback journal…")
        import mwmanager_journal
        mwmanager_journal.Journal(manager_dir / "journal").record_deployment(
            data_dir.parent, operations, moves=moves, tool="major_master_deploy.py", tag="major-master-deployment",
            inputs={"masters": deploying, "include_assets": include_assets,
                    "incremental": bool(updates)}, progress=progress)
        if updates:
            deployment["incremental"] = True
            deployment["updated"] = list(updates)
        deployment_state = _read_deployment_state(manager_dir)
        deployment_state["deployments"].append(deployment)
        _write_deployment_state(manager_dir, deployment_state)
        if progress:
            progress("Deployment ownership recorded; finishing transaction…")
        _finalize_deployment_backup(backup_root, operations, data_dir)
        tx.commit()
    except Exception:
        tx.rollback()
        raise
    return {"ready": ready, "updated": updates, "incremental": bool(updates),
            "linked": linked, "backed_up": [str(x[0]) for x in backed_up],
            "skipped_identical": skipped, "archives": [p.name for p in archives],
            "record_count": len(deploying), "conflicts": conflicts,
            "staging": str(staging), "data_dir": str(data_dir)}
