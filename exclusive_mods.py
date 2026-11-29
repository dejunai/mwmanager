"""Data-driven mutually exclusive mods, keyed by Nexus mod ID.

Declarations live in mock_fomod_notes.json (the same shipped notes that document
option requires): a mod entry may list replaces or incompatible peers as
{"name", "nexus_id"} objects, optionally with message and detail. Detection does
not use plugin filenames, so plugin-less MWSE packages are covered.
"""
from __future__ import annotations

import json
from pathlib import Path

NOTES_FILE = Path(__file__).resolve().with_name("mock_fomod_notes.json")

USER_LINE = "Impact Sounds 2.5 replaces Character Sound Overhaul - enable only one"


def _as_nexus_id(value) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    text = str(value).strip()
    if not text.isdigit():
        return None
    number = int(text)
    return number if number > 0 else None


def _peer_message(mod_name: str, peer_name: str, entry: dict, replaces: bool) -> str:
    message = str(entry.get("message") or "").strip()
    if message:
        return message
    if replaces:
        return f"{mod_name} replaces {peer_name} - enable only one"
    return f"{mod_name} and {peer_name} are incompatible - enable only one"


def load_exclusive_pairs(path: Path | None = None) -> list[dict]:
    """Undirected exclusive pairs from the shipped notes file."""
    notes = Path(path) if path is not None else NOTES_FILE
    try:
        data = json.loads(notes.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    pairs = []
    seen = set()

    def add_pair(left_id, left_name, right_id, right_name, message, detail, replaces):
        if not left_id or not right_id or left_id == right_id:
            return
        key = frozenset((left_id, right_id))
        if key in seen:
            return
        seen.add(key)
        pairs.append({
            "ids": key,
            "names": {left_id: left_name, right_id: right_name},
            "message": message,
            "detail": detail,
            "replaces": replaces,
        })

    for section in data.get("exclusive") or []:
        if not isinstance(section, dict):
            continue
        members = [member for member in (section.get("mods") or []) if isinstance(member, dict)]
        ids = []
        names = {}
        for member in members:
            nexus_id = _as_nexus_id(member.get("nexus_id"))
            name = str(member.get("name") or "").strip()
            if nexus_id:
                ids.append(nexus_id)
                names[nexus_id] = name or f"Nexus {nexus_id}"
        if len(ids) < 2:
            continue
        message = str(section.get("message") or "").strip()
        detail = str(section.get("detail") or "").strip()
        for index, left_id in enumerate(ids):
            for right_id in ids[index + 1:]:
                add_pair(left_id, names[left_id], right_id, names[right_id],
                         message or _peer_message(names[left_id], names[right_id], section, False),
                         detail, False)

    for mod in data.get("mods") or []:
        if not isinstance(mod, dict):
            continue
        left_id = _as_nexus_id(mod.get("nexus_id"))
        left_name = str(mod.get("name") or "").strip() or (f"Nexus {left_id}" if left_id else "")
        if not left_id:
            continue
        for key, replaces in (("replaces", True), ("incompatible", False)):
            for entry in mod.get(key) or []:
                if not isinstance(entry, dict):
                    continue
                right_id = _as_nexus_id(entry.get("nexus_id"))
                right_name = str(entry.get("name") or "").strip() or (f"Nexus {right_id}" if right_id else "")
                add_pair(left_id, left_name, right_id, right_name,
                         _peer_message(left_name, right_name, entry, replaces),
                         str(entry.get("detail") or "").strip(), replaces)
    return pairs


def exclusive_conflicts(present, *, notes: Path | None = None) -> list[dict]:
    """Conflicts among present mods. present is an iterable of Nexus ids, or of
    dicts with nexus_id and optional name / source / archive.
    """
    records = {}
    for item in present or []:
        if isinstance(item, dict):
            nexus_id = _as_nexus_id(item.get("nexus_id") or item.get("nexus_mod_id"))
            if not nexus_id:
                continue
            records[nexus_id] = {
                "nexus_id": nexus_id,
                "name": str(item.get("name") or item.get("label") or "").strip(),
                "source": str(item.get("source") or ""),
                "archive": item.get("archive"),
            }
        else:
            nexus_id = _as_nexus_id(item)
            if nexus_id:
                records[nexus_id] = {"nexus_id": nexus_id, "name": "", "source": "", "archive": None}
    found = []
    present_ids = set(records)
    for pair in load_exclusive_pairs(notes):
        hit = pair["ids"] & present_ids
        if len(hit) < 2:
            continue
        names = []
        members = []
        for nexus_id in sorted(hit):
            record = records[nexus_id]
            name = record["name"] or pair["names"].get(nexus_id) or f"Nexus {nexus_id}"
            names.append(name)
            members.append({**record, "name": name})
        found.append({
            "message": pair["message"],
            "detail": pair["detail"],
            "ids": set(hit),
            "names": names,
            "members": members,
        })
    return found


def log_exclusive_conflicts(conflicts: list[dict]) -> None:
    """One user-facing line to stdout; the explanation goes to the detail log."""
    for conflict in conflicts:
        print(conflict["message"], flush=True)
        detail = conflict.get("detail") or ""
        if detail:
            print("MWMANAGER-DETAIL: " + detail, flush=True)
        members = ", ".join(
            f"{member['name']} (Nexus {member['nexus_id']}"
            + (f", {member['source']}" if member.get("source") else "")
            + ")"
            for member in conflict.get("members") or []
        )
        if members:
            print(f"MWMANAGER-DETAIL: Exclusive mods present: {members}. Neither was disabled.", flush=True)


def nexus_id_from_package_name(name: str) -> int | None:
    """Nexus id encoded in a Vortex or MWManager package/archive stem (...-49654-2-5-...)."""
    import re
    text = Path(str(name)).stem
    match = re.search(r"-(\d{4,7})(?:-|$)", text)
    if match:
        return int(match.group(1))
    match = re.search(r"\s(\d{3,7})\s", text)
    return int(match.group(1)) if match else None
