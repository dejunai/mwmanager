"""Second providers for byte-identical deployed files.

A plugin package that ships exactly the bytes already linked at a target by another tracked deployment (a plugin
in plugin_deployments.json or a major master in major_master_deployments.json) records itself as a second provider
of that target instead of moving the file aside and relinking it. Removing the second provider leaves the file
alone. Removing the provider whose link is live hands the target to a remaining second provider: its own staged
file is linked in place and it inherits the backup of whatever the first provider replaced, so a later removal or
a full rollback still restores the original state."""
from __future__ import annotations

import json
import os
from pathlib import Path

PLUGIN_STATE = "plugin_deployments.json"
MAJOR_STATE = "major_master_deployments.json"
PLUGIN, MAJOR = "plugin", "major-master"


def path_key(path) -> str:
    return os.path.normcase(os.path.abspath(str(path)))


def read_state(path: Path) -> dict | None:
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) and isinstance(value.get("deployments"), list) else None


def _samefile(first, second) -> bool:
    try:
        return Path(first).is_file() and Path(second).is_file() and os.path.samefile(first, second)
    except OSError:
        return False


def live_link(operation: dict, target: Path) -> bool:
    """Whether target is still exactly the hard link this operation made: same file, unchanged size and time."""
    if operation.get("shared") or not operation.get("source") or operation.get("mtime_ns") is None:
        return False
    if not _samefile(operation["source"], target):
        return False
    stat = Path(target).stat()
    return (stat.st_size, stat.st_mtime_ns) == (operation.get("size"), operation.get("mtime_ns"))


class ProviderIndex:
    """Which tracked deployment's link is live at a target. plugin_state is the caller's in-memory plugin
    deployment state during a batch (note() each entry as it is recorded); without it the file is read."""

    def __init__(self, manager: Path, plugin_state: dict | None = None):
        self.manager = Path(manager)
        self.plugin_state = plugin_state
        self._index = None

    def _build(self):
        index = {}
        for deployment in (read_state(self.manager / MAJOR_STATE) or {"deployments": []})["deployments"]:
            for operation in deployment.get("operations") or [] if isinstance(deployment, dict) else []:
                if isinstance(operation, dict) and operation.get("target"):
                    index[path_key(operation["target"])] = (MAJOR, None, operation, None, ", ".join(deployment.get("masters") or ()))
        state = self.plugin_state if self.plugin_state is not None else read_state(self.manager / PLUGIN_STATE)
        self._index = index
        for deployment in (state or {"deployments": []})["deployments"]:
            self.note(deployment)

    def note(self, deployment: dict) -> None:
        """A plugin deployment was recorded: its live links are now providers (later records win)."""
        if self._index is None or not isinstance(deployment, dict) or not deployment.get("id"):
            return
        staged = str(deployment.get("staging_package") or "")
        plugins = deployment.get("plugins") or ()
        label = plugins[0] if len(plugins) == 1 else deployment.get("label")
        for operation in deployment.get("operations") or []:
            if isinstance(operation, dict) and operation.get("target") and not operation.get("shared"):
                self._index[path_key(operation["target"])] = (PLUGIN, deployment["id"], operation, staged, label)

    def lookup(self, target: Path, package: Path) -> dict | None:
        """{"ledger": ..., "id": ...} for the deployment whose unchanged link is at target, or None."""
        if self._index is None:
            self._build()
        found = self._index.get(path_key(target))
        if not found:
            return None
        ledger, provider_id, operation, staged, _label = found
        if ledger == PLUGIN and staged and path_key(staged) == path_key(package):
            return None                         # the package's own earlier deployment: not a second provider
        if not live_link(operation, target):
            return None
        return {"ledger": ledger, "id": provider_id} if provider_id else {"ledger": ledger}


    def asset_owner(self, target: Path) -> str | None:
        """Name the deployment whose file still backs the effective game asset."""
        if self._index is None:
            self._build()
        found = self._index.get(path_key(target))
        if found:
            _, _, operation, _, label = found
            if live_link(operation, target):
                return label
            source = operation.get("source")
            if source and Path(source).is_file() and Path(target).is_file():
                stat = Path(target).stat()
                if (stat.st_size, stat.st_mtime_ns) == (operation.get("size"), operation.get("mtime_ns")):
                    from workflow_safety import digest
                    if digest(Path(source)) == digest(Path(target)):
                        return label
        return None


def claims_index(state: dict | None, exclude=()) -> dict:
    """{(ledger, provider id, target key): [(deployment, operation), ...]} for recorded second providers."""
    index = {}
    for deployment in (state or {"deployments": []})["deployments"]:
        if not isinstance(deployment, dict) or deployment.get("id") in exclude:
            continue
        for operation in deployment.get("operations") or []:
            shared = operation.get("shared") if isinstance(operation, dict) else None
            if isinstance(shared, dict) and operation.get("target"):
                index.setdefault((shared.get("ledger"), shared.get("id"), path_key(operation["target"])),
                                 []).append((deployment, operation))
    return index


def heir_for(claims: list, root: Path) -> tuple | None:
    """(deployment, operation, source, package, others): the latest second provider whose staged file still
    exists inside its package under root (MWManager's plugin staging), and the other claims to repoint."""
    root = Path(root).resolve()
    for index in range(len(claims) - 1, -1, -1):
        deployment, operation = claims[index]
        try:
            package = Path(deployment.get("staging_package") or "").resolve()
            relative = Path(str(operation.get("source_relative") or ""))
            if (not deployment.get("staging_package") or not package.is_relative_to(root) or not relative.parts
                    or relative.anchor or ".." in relative.parts):
                continue
            source = (package / relative).resolve()
            if not source.is_relative_to(package) or not source.is_file():
                continue
            handoff = Path(str(operation.get("handoff_backup_relative") or ""))
            if handoff.anchor or ".." in handoff.parts:
                continue
        except (OSError, ValueError):
            continue
        return deployment, operation, source, package, claims[:index] + claims[index + 1:]
    return None


def handoff_backup(package: Path, operation: dict) -> Path:
    """Where the heir keeps the file the first provider had replaced: its own Off, as if it had replaced it."""
    from mwmanager_journal import free_path
    relative = operation.get("handoff_backup_relative")
    if relative:
        return free_path(Path(package) / relative)
    return free_path(Path(package) / "Off" / "replaced files" / Path(str(operation["source_relative"])))


def take_over(heir: tuple, target: Path, backup: Path | None) -> None:
    """Turn the heir's second-provider record into the live link record, inheriting backup; repoint the rest."""
    deployment, operation, _source, package, others = heir
    stat = Path(target).stat()
    operation.pop("shared", None)
    operation.pop("handoff_backup_relative", None)
    operation.update({"backup": str(backup.resolve()) if backup else None,
                      "backup_relative": str(backup.resolve().relative_to(package)) if backup else None,
                      "size": stat.st_size, "mtime_ns": stat.st_mtime_ns})
    for _other_deployment, other in others:
        other["shared"] = {"ledger": PLUGIN, "id": deployment["id"]}
