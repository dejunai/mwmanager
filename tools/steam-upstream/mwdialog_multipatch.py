"""mwdialog_multipatch.py - build MULTI_PATCH_NAME: merged leveled lists, fog fixes, reverted cell names,
and merged objects (like TES3Merge / tes3cmd multipatch).
"""
from collections import Counter, defaultdict
import datetime
import hashlib
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mwdialog_ourplugins as OUR  # noqa: E402
from mwdialog_backup import index_dir  # noqa: E402
from mwdialog_bsa import bsa_file_names  # noqa: E402
from mwdialog_console import print, set_title  # noqa: E402
from mwdialog_datatree import GENERATED_RECORD, ModelAssets  # noqa: E402
from mwdialog_footing import model_reader  # noqa: E402
from mwdialog_loadorder import default_ini, read_ini_sections, read_load_order, set_game_files  # noqa: E402
from mwdialog_media import nif_is_empty  # noqa: E402
from mwdialog_patchfile import (  # noqa: E402
    apply_item_fixes, combine_item_fixes, dangling_summary_line, fix_item_body, fix_key, group_dangling_cells,
    next_free_date, PLACE_PATCH_DESCRIPTION, write_patch)
from mwdialog_records import deleted_refs_cell, equip_slot, merge_levlist, merge_object, split_cell  # noqa: E402
from mwdialog_state import read_generated_record, read_merge_record, write_generated_record  # noqa: E402
from mwdialog_tes3 import (  # noqa: E402
    cell_key, FormatError, cstr, first_sub, iter_records, iter_subs, pack_str, pack_sub,
    read_header_masters, read_plugin_bytes)
import mwdialog_tes3 as _T  # noqa: E402
import mwdialog_footing as NB  # noqa: E402
import mwdialog_voicecarry as VC  # noqa: E402

import mwdialog_paths as MPATH  # noqa: E402
import mwdialog_text as MT  # noqa: E402

MULTIPATCH_DESCRIPTION = ("Merged leveled lists, fog bug and cell name fixes (tes3cmd multipatch), "
                          + PLACE_PATCH_DESCRIPTION)

MULTI_PATCH_NAME = OUR.MULTI_PATCH_NAME
BETHESDA_MASTERS = {"morrowind.esm", "tribunal.esm", "bloodmoon.esm"}
NOT_A_MOD = {"multipatch.esp", "mashed lists.esp", "merged_leveled_lists.esp", "merged_objects.esp",
             "merged_dialogs.esp", "fogpatch.esp", "cellnamepatch.esp"}

MERGE_TAGS = ("NPC_", "CREA", "ARMO", "CLOT", "WEAP", "MISC", "BOOK", "ALCH", "INGR", "LIGH", "APPA", "LOCK",
              "PROB", "REPA", "CONT", "ACTI", "DOOR", "SPEL", "ENCH", "CLAS", "RACE", "BSGN", "BODY")

HDR_PERSISTENT = 0x400                 # record header flag: persistent (tes3cmd's --summons-persist)
# Known summoned creatures (the tes3cmd / TES3Merge multipatch list, lowercase). A later plugin that re-saves
# one without the persistent flag brings back the crash when the player leaves a cell where one was summoned.
SUMMONED_CREATURES = {
    "centurion_fire_dead", "wraith_sul_senipul", "ancestor_ghost_summon", "atronach_flame_summon",
    "atronach_frost_summon", "atronach_storm_summon", "bonelord_summon", "bonewalker_summon",
    "bonewalker_greater_summ", "centurion_sphere_summon", "clannfear_summon", "daedroth_summon",
    "dremora_summon", "golden saint_summon", "hunger_summon", "scamp_summon", "skeleton_summon",
    "ancestor_ghost_variner", "fabricant_summon", "bm_bear_black_summon", "bm_wolf_grey_summon",
    "bm_wolf_bone_summon",
}


def multipatch_source(plugin, cells=False):
    """Plugins the multipatch reads from. tes3cmd skips merged/patch plugins, and for cells also the
    Bethesda masters."""
    low = (plugin or "").lower()
    # our patches never; a merge output (the AutoMerge) is read through the plugins it was built from (expand_merged)
    if low in NOT_A_MOD or low in OUR.PATCH_LOWER:
        return False
    return not (cells and low in BETHESDA_MASTERS)


def merge_file_check(args, world):
    """For the object merge: does a model/icon path load? The asset index when this run built one, else a
    quick look at loose files and the game's own archives."""
    A = getattr(world, "assets", None)
    if A is not None:
        def ok_indexed(kind, v):
            if ModelAssets.fatal(A.field_problem(kind, v)):
                return False
            if kind == "mesh":
                try:
                    return not nif_is_empty(A._mesh_bytes(A.norm(v)) or b"")
                except OSError:
                    return True
            return True
        return ok_indexed
    data_dir = os.path.abspath(args.data_dir)
    bsa = set()
    for b in ("Morrowind.bsa", "Tribunal.bsa", "Bloodmoon.bsa"):
        try:
            bsa |= {n.replace("/", "\\") for n in bsa_file_names(os.path.join(data_dir, b))}
        except (OSError, FormatError, NameError):
            pass
    cache = {}

    def ok(kind, v):
        top = {"mesh": "meshes", "icon": "icons"}[kind]
        rel = (top + "\\" + v.strip().lower().replace("/", "\\")).replace("\\\\", "\\")
        if rel in cache:
            return cache[rel]
        full = os.path.join(data_dir, rel)
        good = False
        if os.path.isfile(full):
            if kind == "mesh":
                try:
                    with open(full, "rb") as f:
                        data = f.read(65536)
                    good = data.startswith((b"NetImmerse File Format", b"Gamebryo File Format")) \
                        and not nif_is_empty(data)
                except OSError:
                    good = False
            else:
                good = True
        elif rel in bsa:
            good = True
        elif kind == "icon":                         # icons: a .dds stands for a named .tga or .bmp (never
            stem = os.path.splitext(rel)[0]          # the other way: see ModelAssets.engine_exts)
            good = any(os.path.isfile(os.path.join(data_dir, stem + e)) or stem + e in bsa
                       for e in ModelAssets.engine_exts("icon", rel) if e != os.path.splitext(rel)[1].lower())
        cache[rel] = good
        return good
    return ok


def merged_objects(plugins, known=None, file_ok=None, merged_inputs=None, only=None):
    """Records of MERGE_TAGS that several plugins change in different ways, merged field by field: what each
    plugin changed (compared with the version it was made against: its masters' latest, or the original)
    is kept; where two changed the same field, the later one wins (an NPC whose merged look fits no plugin
    and whose head or hair belongs to another race or sex keeps the winning race, with head and hair from
    the last plugin that fits it; a second wearable item for one slot is dropped; see merge_object). Returns ([record bytes], [notes]).
    merged_inputs: {merged plugin lower: [(input name, path)]} - see object_merges. only: a set of
    (tag, id lower) to look at, the rest is skipped."""
    out = object_merges(plugins, known, file_ok, merged_inputs, only)
    return [r for _k, r, _n in out], [n for _k, _r, n in out]


def expand_merged(plugins, merged_inputs):
    """The load order with each merged plugin (--merge/--auto-merge) replaced by the plugins it was built
    from, in their order, when all of them can still be read. A merged plugin lists every input's masters,
    so measured as one plugin its records look like they were made against all of those: an input made
    against Morrowind.esm alone then seems to undo what another master changed (Expanded Sounds' script
    and sound on the prison ship lanterns). Measured as its inputs, each record is compared with the
    version its own plugin was made against. Returns (order, {input lower: merged plugin lower})."""
    if not merged_inputs:
        return list(plugins), {}
    active = {n.lower() for n, _p in plugins}
    out, owner = [], {}
    for n, p in plugins:
        ins = merged_inputs.get(n.lower())
        if ins and all(ip and os.path.isfile(ip) for _i, ip in ins) \
                and not any(i.lower() in active for i, _ip in ins):
            for i, ip in ins:
                out.append((i, ip))
                owner[i.lower()] = n.lower()
        else:
            out.append((n, p))
    return out, owner


def object_merges(plugins, known=None, file_ok=None, merged_inputs=None, only=None):
    """merged_objects' work: [((tag, id), record bytes, note)]. With merged_inputs, a merged plugin is
    looked at as the plugins it was built from (expand_merged); a result the merged plugin already has
    is left out."""
    real = [(n, p) for n, p in plugins if multipatch_source(n)]
    vorder, owner = expand_merged(real, merged_inputs)
    real_path = {n.lower(): p for n, p in real}
    order = [(n, p) for n, p in vorder if multipatch_source(n)]
    names = [n.lower() for n, _p in order]
    masters = {}
    for n, p in order:
        try:
            masters[n.lower()] = [m.lower() for m in read_header_masters(p)]
        except (OSError, FormatError):
            masters[n.lower()] = []
    closure = {}

    def deps(n):
        if n not in closure:
            seen, stack = set(), list(masters.get(n, []))
            while stack:
                x = stack.pop()
                if x not in seen:
                    seen.add(x)
                    stack += masters.get(x, [])
            closure[n] = seen
        return closure[n]
    print("  Reading objects several plugins change...", file=sys.stderr)
    want = set(MERGE_TAGS)
    versions = defaultdict(list)                     # (tag, id) -> [(plugin index, digest, offset, deleted)]
    defined = set()                                  # every id an active plugin defines (scripts too)
    slots = {}                                       # clothing/armor id -> the slot its last definition fills
    parts = {}                                       # body part id -> (race lower, female) of its last definition
    for i, (n, p) in enumerate(order):
        try:
            data = read_plugin_bytes(p)
            recs_i = list(iter_records(data))        # a damaged file is left out, not half-read
        except (OSError, FormatError) as e:
            print(f"  {n}: left out of the object merge ({e})", file=sys.stderr)
            continue
        for pos, tag, fl, body in recs_i:
            try:
                if tag == "SCPT":
                    hd = first_sub(body, b"SCHD")
                    if hd:
                        defined.add(cstr(hd[:32]).lower())
                elif tag not in ("CELL", "INFO", "DIAL", "LAND", "PGRD", "TES3"):
                    nm = first_sub(body, b"NAME")
                    if nm:
                        defined.add(cstr(nm).lower())
                if tag == "BODY":
                    nm, bd, rc = first_sub(body, b"NAME"), first_sub(body, b"BYDT"), first_sub(body, b"FNAM")
                    if nm and bd and len(bd) >= 3 and rc:
                        parts[cstr(nm).lower()] = (cstr(rc).lower(), bool(bd[2] & 1))
                if tag in ("CLOT", "ARMO"):
                    nm = first_sub(body, b"NAME")
                    if nm:
                        slots[cstr(nm).lower()] = None if (fl & 0x20) else equip_slot(tag, body)
                if tag in want:
                    nm = first_sub(body, b"NAME")
                    if nm and (only is None or (tag, cstr(nm).lower()) in only):
                        dele = bool(fl & 0x20) or first_sub(body, b"DELE") is not None
                        versions[(tag, cstr(nm).lower())].append((i, hashlib.md5(body, usedforsecurity=False).digest(), pos, dele))
            except FormatError:
                continue
    def look_ok(race, head, hair, female):           # do the head and hair belong to this race and sex?
        for part in (head, hair):
            p = parts.get(part) if part else None
            if p and (p[0] != race or (female is not None and p[1] != female)):
                return False
        return True
    cands = {k: v for k, v in versions.items() if len(v) >= 3 and not any(x[3] for x in v)
             and len({x[1] for x in v[1:]}) >= 2}
    need = defaultdict(set)
    for v in cands.values():
        for i, _d, off, _x in v:
            need[i].add(off)
    bodies = {}
    for i, offs in need.items():
        data = read_plugin_bytes(order[i][1])
        for off in offs:
            size, _u, fl = struct.unpack_from("<III", data, off + 4)
            bodies[(i, off)] = (data[off + 16:off + 16 + size], fl)
    merged_recs = {}                                 # merged plugin lower -> {(tag, id): body}

    def merged_body(mp, key):
        if mp not in merged_recs:
            got = {}
            try:
                for _o, t, _f, b in iter_records(read_plugin_bytes(real_path[mp])):
                    if t in want:
                        nm = first_sub(b, b"NAME")
                        if nm:
                            got[(t, cstr(nm).lower())] = b
            except (OSError, FormatError, KeyError):
                pass
            merged_recs[mp] = got
        return merged_recs[mp].get(key)
    out = []
    for (tag, rid), v in sorted(cands.items()):
        vers = [(i, bodies[(i, off)][0]) for i, _d, off, _x in v]

        def parent_of(k, vers=vers):
            seen = deps(names[vers[k][0]])
            return next((j for j in range(k - 1, -1, -1) if names[vers[j][0]] in seen), 0)
        try:
            body = merge_object(tag, vers, parent_of, known, defined, file_ok, slots.get, look_ok)
        except FormatError:
            continue
        if body is None:
            continue
        mp = owner.get(names[v[-1][0]])
        if mp is not None and merged_body(mp, (tag, rid)) == body:
            continue                                 # the merged plugin already has it (its own object merge)
        fl = bodies[(v[-1][0], v[-1][2])][1]
        out.append(((tag, rid), tag.encode("ascii") + struct.pack("<III", len(body), 0, fl) + body,
                    f"{tag} {rid}: merged from " + ", ".join(order[i][0] for i, *_r in v[1:])))
    return out


def merged_inputs_of(game_dir, data_dir):
    """{merged plugin lower: [(input name, path or None)]} from mwdialog_merged.txt."""
    files = index_dir(data_dir)
    return {k.lower(): [(i, files.get(i.lower())) for i in ins] for k, ins in read_merge_record(game_dir).items()}


# Beast skeleton (MODL) for NPCs of a beast race (rule approved by dej / dejunai, 2026-11-26)
BEAST_SKELETON = "base_animkna.nif"     # Morrowind.esm: every Khajiit and Argonian NPC, male and female alike
RACE_BEAST_FLAG = 0x2                   # RACE RADT flags (last 4 bytes): 1 playable, 2 beast race
HUMAN_SKELETONS = {"base_anim.nif", "base_anim_female.nif", "base_anim.1st.nif", "base_anim_female.1st.nif",
                   "xbase_anim.nif", "xbase_anim_female.nif", "xbase_anim.1st.nif", "xbase_anim_female.1st.nif"}


def model_key(v):
    """A MODL value compared the way the game finds it: lowercase, backslashes, no leading meshes\\."""
    k = (v or "").strip().lower().replace("/", "\\").lstrip("\\")
    return k[7:] if k.startswith("meshes\\") else k


def is_beast_skeleton(v):
    """The beast skeleton or a mod's own copy of it: the file name carries 'animkna' (base_animkna.nif,
    xbase_animkna.nif, mymod\\base_animkna_tail.nif...)."""
    return "animkna" in model_key(v).rsplit("\\", 1)[-1]


def _set_modl(body, value):
    """The NPC_ body with MODL set to `value` (replaced in place, or put right after NAME)."""
    subs = [(n, d) for n, d in iter_subs(body)]
    new = pack_str(value)
    out, done = [], False
    for n, d in subs:
        if n == "MODL":
            if not done:
                out.append(("MODL", new))
                done = True
            continue
        out.append((n, d))
        if n == "NAME" and not done:
            out.append(("MODL", new))
            done = True
    if not done:
        out.insert(0, ("MODL", new))
    return b"".join(pack_sub(n, d) for n, d in out)


def beast_skeleton_fixes(plugins, merged=None, poses=None):
    """NPCs of a beast race (the winning RACE record's RADT beast flag, not a list of ids) whose winning NPC_
    record has no model or a plain humanoid skeleton (HUMAN_SKELETONS): they get the beast skeleton. Any other
    model is left alone: a beast skeleton (is_beast_skeleton) or a mod's own model (a sitting/working/dead pose
    made for that NPC). The skeleton given is the one the NPC's own plugin, else the race's plugin, uses for
    most of its NPCs of that race when that is a beast skeleton of its own (is_beast_skeleton, not the vanilla
    one); otherwise the vanilla BEAST_SKELETON. Vanilla uses the same file for women and men.
    plugins: the load order [(name, path)]; the Multipatch itself is not read. merged: {npc id lower: NPC_
    record bytes} the Multipatch already writes (its object merge); such a record is the one patched.
    poses: a list that gets each beast-race NPC left alone for its own (pose) model, as
    {"id", "plugin", "race", "before", "flags", "body"} (see beast_pose_fixes).
    Returns [{"id", "plugin", "race", "before", "after", "record"}], "before" None when there was no MODL."""
    merged = merged or {}
    races, npcs = {}, {}
    seen = defaultdict(Counter)                      # (plugin lower, race lower) -> beast skeleton models
    for n, p in plugins:
        if n.lower() == MULTI_PATCH_NAME.lower():
            continue
        try:
            recs = list(iter_records(read_plugin_bytes(p)))
        except (OSError, FormatError) as e:
            print(f"  {n}: left out of the beast skeleton check ({e})", file=sys.stderr)
            continue
        for _pos, tag, fl, body in recs:
            if tag not in ("RACE", "NPC_"):
                continue
            try:
                nm = first_sub(body, b"NAME")
                if not nm:
                    continue
                low = cstr(nm).lower()
                dele = bool(fl & 0x20) or first_sub(body, b"DELE") is not None
                if tag == "RACE":
                    rd = first_sub(body, b"RADT")
                    beast = (not dele and rd is not None and len(rd) >= 4
                             and bool(struct.unpack_from("<I", rd, len(rd) - 4)[0] & RACE_BEAST_FLAG))
                    races[low] = (beast, n)
                    continue
                npcs[low] = (n, fl, body, dele)
                race = cstr(first_sub(body, b"RNAM") or b"").lower()
                md = first_sub(body, b"MODL")
                if md is not None and is_beast_skeleton(cstr(md)):
                    seen[(n.lower(), race)][cstr(md)] += 1
            except FormatError:
                continue

    def skeleton_of(plugin, race):
        for pl in (plugin, races.get(race, (False, ""))[1]):
            top = seen.get((pl.lower(), race))
            if top:
                v = top.most_common(1)[0][0]
                if model_key(v) != BEAST_SKELETON:
                    return v
        return BEAST_SKELETON
    out = []
    for low, (n, fl, body, dele) in sorted(npcs.items()):
        if dele:
            continue
        mrec = merged.get(low)
        if mrec is not None:
            fl, body = struct.unpack_from("<I", mrec, 12)[0], mrec[16:]
        try:
            race = cstr(first_sub(body, b"RNAM") or b"").lower()
            if not races.get(race, (False, ""))[0]:
                continue
            md = first_sub(body, b"MODL")
            before = cstr(md) if md is not None else None
            if before and model_key(before) and model_key(before) not in HUMAN_SKELETONS:
                if poses is not None and not is_beast_skeleton(before):
                    poses.append({"id": cstr(first_sub(body, b"NAME")), "plugin": n, "race": race,
                                  "before": before, "flags": fl, "body": body})
                continue                             # a beast skeleton, or the mod's own model: left alone
            after = skeleton_of(n, race)
            nb = _set_modl(body, after)
        except FormatError:
            continue
        out.append({"id": cstr(first_sub(body, b"NAME")), "plugin": n, "race": race, "before": before,
                    "after": after, "record": b"NPC_" + struct.pack("<III", len(nb), 0, fl) + nb})
    return out


# Beast bones in a mod's pose model (rule approved by dej / dejunai, 2026-11-26)
BEAST_POSE_DIR = "mwdialog_beastpose"   # under Meshes: the Multipatch's copies of pose models, bones grafted
BEAST_POSE_SUFFIX = "_animkna"          # the copy's name carries 'animkna': is_beast_skeleton skips it next time
HUMAN_SKELETON = "base_anim.nif"


def game_archives(args):
    """The BSAs the game loads: Morrowind.bsa, then Morrowind.ini's [Archives] (paths that exist)."""
    ini = default_ini(args)
    try:
        listed = read_ini_sections(ini).get("archives", []) if os.path.isfile(ini) else []
    except OSError:
        listed = []
    lookup = index_dir(os.path.abspath(args.data_dir))
    names = ["Morrowind.bsa"] + [v for k, v in listed if k.lower().startswith("archive")]
    return [lookup[n.lower()] for n in names if n.lower() in lookup]


def actor_model_names(model):
    """(model, its x-file, its x .kf) under Meshes for an NPC/creature MODL: the game draws the x-file
    (x<name>.nif) when there is one, else the model itself, and animates it from x<name>.kf."""
    k = model_key(model)
    d, f = k.rsplit("\\", 1) if "\\" in k else ("", k)
    pre = d + "\\" if d else ""
    return k, pre + "x" + f, pre + "x" + os.path.splitext(f)[0] + ".kf"


def beast_bones(read):
    """{bone name lower} beast body parts are skinned to and a humanoid skeleton lacks: the nodes (not shapes,
    not the root) of the vanilla beast skeleton that the vanilla humanoid one doesn't have (Bip01 L/R Toe0,
    Bip01 Tail..Tail3, Tail). Read from the game's own files, so nothing is a fixed list. None when either
    can't be read."""
    ref, hum = read(BEAST_SKELETON), read(HUMAN_SKELETON)
    if not ref or not hum:
        return None
    try:
        r, h = NB.read_nif(ref), NB.read_nif(hum)
    except NB.NifError:
        return None
    roots = set(r["roots"])
    human = NB.skeleton(h)
    return {nd["name"].lower() for i, nd in r["nodes"].items()
            if i not in roots and nd["type"] in NB.PARENT_TYPES and nd["name"]
            and nd["name"].lower() not in human}


def _safe_pose_model(model):
    """True when a MODL value is a plain relative path under Meshes: no drive, no root, no parent ('..')
    component. Such a value is the only kind the generated pose copy may be named after."""
    raw = (model or "").strip().replace("/", "\\")
    if not raw or raw.startswith("\\") or ":" in raw:
        return False
    if any(part in ("", ".", "..") for part in raw.split("\\")):
        return False
    return bool(model_key(raw))


def beast_pose_copy_name(model):
    """The Multipatch's copy of pose model `model` for beast-race NPCs: BEAST_POSE_DIR\\<its folder>\\<name>
    BEAST_POSE_SUFFIX.nif (its x-file and .kf named to match, see actor_model_names)."""
    k = model_key(model)
    stem, _ext = os.path.splitext(k)
    return BEAST_POSE_DIR + "\\" + stem + BEAST_POSE_SUFFIX + ".nif"


def beast_pose_fixes(poses, read):
    """For beast-race NPCs left alone with a mod's pose model (beast_skeleton_fixes' `poses`): when the file the
    game draws for it (its x-file, else the model: actor_model_names) lacks beast bones (beast_bones), a copy of
    the pose with the missing bones grafted from the beast skeleton at their bind transforms (mwdialog_footing
    .graft_bones), and the NPC pointed at the copy (beast_pose_copy_name). The mod's files are never changed and
    other NPCs using the same pose (humanoids) keep it. A pose that has every beast bone, or can't be read, is
    left alone. read: model path under Meshes -> bytes or None (mwdialog_footing.model_reader).
    Returns (fixes, report): fixes [{"id", "plugin", "race", "before", "after", "record", "files": {path under
    Meshes: bytes}, "grafted": {path under Meshes: [bone names]}}]; report {model: {"npcs", "lacks", "note"}}."""
    need = beast_bones(read) if poses else None
    if not poses or not need:
        return [], {}
    ref = read(BEAST_SKELETON)
    plans, report = {}, {}
    for p in poses:
        k = model_key(p["before"])
        if k not in plans:
            if _safe_pose_model(p["before"]):
                plans[k] = _beast_pose_plan(k, read, ref, need)
            else:
                plans[k] = ({}, {}, [], "model path refused (not a plain path under Meshes)")
            report[k] = {"npcs": 0, "lacks": plans[k][2], "note": plans[k][3]}
        report[k]["npcs"] += 1
    out = []
    for p in poses:
        k = model_key(p["before"])
        files, grafted, _lacks, _note = plans[k]
        if not files:
            continue
        after = beast_pose_copy_name(k)
        nb = _set_modl(p["body"], after)
        out.append({"id": p["id"], "plugin": p["plugin"], "race": p["race"], "before": p["before"], "after": after,
                    "record": b"NPC_" + struct.pack("<III", len(nb), 0, p["flags"]) + nb,
                    "files": files, "grafted": grafted})
    return out, report


def _beast_pose_plan(k, read, ref, need):
    """(files, grafted, lacks, note) for pose model k: see beast_pose_fixes. files {} when nothing is done."""
    nif, xnif, xkf = actor_model_names(k)
    plain, xdata = read(nif), read(xnif)
    drawn = xdata if xdata else plain
    if not drawn:
        return {}, {}, [], "missing"
    try:
        have = NB.skeleton(NB.read_nif(drawn))
    except NB.NifError as e:
        return {}, {}, [], f"not read ({e})"
    lacks = sorted(need - set(have))
    if not lacks:
        return {}, {}, [], "has every beast bone"
    cnif, cxnif, cxkf = actor_model_names(beast_pose_copy_name(k))
    files, grafted = {}, {}
    try:
        dst = cxnif if xdata else cnif
        files[dst], grafted[dst] = NB.graft_bones(drawn, ref, need)
    except NB.NifError as e:
        return {}, {}, lacks, f"bones not grafted ({e})"
    if xdata:                                        # the model itself (the editor's file) gets them too
        try:
            files[cnif], grafted[cnif] = NB.graft_bones(plain, ref, need) if plain else (files[cxnif], grafted[cxnif])
        except NB.NifError:
            files[cnif], grafted[cnif] = files[cxnif], grafted[cxnif]
    kf = read(xkf)
    if kf:
        files[cxkf] = kf                             # the animation, unchanged, named to match the copy
    return files, grafted, lacks, "bones grafted"


def write_beast_pose_files(data_dir, fixes):
    """Write the copies beast_pose_fixes planned under Data Files\\Meshes (only when changed) and record them
    for --remove-generated under the Multipatch. Returns the paths (under Data Files) written."""
    want = {}
    for f in fixes:
        for rel, data in f["files"].items():
            want["meshes\\" + rel] = data
    made = []
    pose_root = os.path.normcase(os.path.abspath(os.path.join(data_dir, "Meshes", BEAST_POSE_DIR)))
    for rel, data in sorted(want.items()):
        full = os.path.abspath(os.path.join(data_dir, rel))
        try:
            inside = os.path.normcase(full).startswith(pose_root + os.sep) and os.path.commonpath(
                [os.path.normcase(full), pose_root]) == pose_root
        except ValueError:
            inside = False
        if not inside:
            continue                                 # never write outside the generated pose folder
        try:
            with open(full, "rb") as fh:
                if fh.read() == data:
                    made.append(rel)
                    continue
        except OSError:
            pass
        os.makedirs(os.path.dirname(full), exist_ok=True)
        tmp = full + ".tmp"
        with open(tmp, "wb") as fh:
            fh.write(data)
        os.replace(tmp, full)
        made.append(rel)
    if made:
        rec_path = MPATH.state_path(os.path.dirname(os.path.abspath(data_dir)), GENERATED_RECORD)
        entries = read_generated_record(rec_path)
        for rel in made:
            entries[rel.lower()] = (rel, str(len(want[rel])), MULTI_PATCH_NAME)
        write_generated_record(rec_path, entries)
    return made


def dangling_overrides(world, plugins, recs):
    """The removals of references to records that don't exist (World.item_fixes marked "dangling", from
    _check_item_refs, _check_leveled and _check_dangling_refs, and World.dangling_cells) as override records. A
    record this Multipatch already carries (a merged object or leveled list) is corrected in `recs` itself, so a
    merge can't bring the field back; any other record is copied from the plugin whose version wins, without the
    field (apply_item_fixes with collect: the mod is not changed). A placed reference gets a CELL override that
    repeats it without the field, or deletes it when its object doesn't exist. Our own patches and unreadable
    plugins are left out. Returns (records to add, masters [(name, path)] the CELL overrides need, notes)."""
    unfixable = getattr(world, "unfixable", {}) or {}
    path_of = {n.lower(): p for n, p in plugins}
    for n, p in (getattr(world, "paths", {}) or {}).items():
        path_of.setdefault(n.lower(), p)

    def wanted(plugin):
        return not OUR.is_patch_name(plugin) and plugin.lower() not in unfixable
    fixes = [fx for fx in getattr(world, "item_fixes", []) or [] if fx.get("dangling") and wanted(fx["plugin"])]
    want = combine_item_fixes(fixes)
    notes, out, done = [], [], set()
    for i, rec in enumerate(recs):
        tag = rec[:4].decode("ascii", "replace")
        nm = first_sub(rec[16:], b"NAME") if tag != "CELL" else None
        fx = want.get((tag, cstr(nm).lower())) if nm is not None else None
        if fx is None:
            continue
        nb = fix_item_body(rec[16:], fx)
        recs[i] = rec[:4] + struct.pack("<I", len(nb)) + rec[8:16] + nb
        done.add(fix_key(fx))
        notes += [f"{msg} (in the merged copy) -> {action}" for msg, action in fx["msgs"]]
    by_plugin = defaultdict(list)
    for fx in fixes:
        if fix_key(fx) not in done:
            by_plugin[fx["plugin"]].append(fx)
    for plugin, fxs in by_plugin.items():
        path, log = path_of.get(plugin.lower()), []
        try:
            if not path:
                raise OSError("not found")
            apply_item_fixes(path, plugin, fxs, log, collect=out, patch_name=MULTI_PATCH_NAME)
        except (OSError, FormatError) as e:
            notes.append(f"{plugin}: {len(fxs)} record(s) with references to missing records left as they are ({e})")
            continue
        notes += [f"{msg} -> {action}" for _p, msg, action in log]
    cells = group_dangling_cells([c for c in getattr(world, "dangling_cells", []) or []
                                  if wanted(c["plugin"]) and c["owner"] in path_of],
                                 {n.lower(): i for i, (n, _p) in enumerate(plugins)})
    owners = {c["owner"] for c in cells}
    masters = [(n, p) for n, p in plugins if n.lower() in owners]
    index = {n.lower(): i + 1 for i, (n, _p) in enumerate(masters)}
    heads = getattr(world, "cell_heads", {}) or {}
    data_of, split_of, by_cell = {}, {}, {}
    for c in cells:
        pl = c["plugin"].lower()
        try:
            if (pl, c["off"]) not in split_of:         # one split and FRMR index per source cell record
                if pl not in data_of:
                    data = read_plugin_bytes(path_of[pl])
                    _T.check_unchanged(getattr(world, "file_sha", None), pl, data)
                    data_of[pl] = data
                data = data_of[pl]
                _t, body = _T.record_at(data, c["off"], b"CELL")
                head, pers, _n0, temp = split_cell(body)
                refs = {}
                for t, blocks in ((False, pers), (True, temp)):
                    for b in blocks:
                        for n, d in b:
                            if n == "FRMR" and len(d) >= 4:
                                refs.setdefault(struct.unpack_from("<I", d)[0], (t, b))
                split_of[(pl, c["off"])] = (cell_key(body)[0], head, refs)
            key, head, refs = split_of[(pl, c["off"])]
        except (OSError, KeyError, FormatError, struct.error) as e:
            notes.append(f"{c['plugin']}: cell {c['label']}: reference #{c['frmr']:#x} left as it is ({e})")
            continue
        found = refs.get(c["frmr"])
        if found is None or key is None:
            notes.append(f"{c['plugin']}: cell {c['label']}: reference #{c['frmr']:#x} not found, left as it is")
            continue
        temporary, block = found
        new_v = struct.pack("<I", (index[c["owner"]] << 24) | c["num"])
        if c["drop"] is None:                          # its object doesn't exist: delete it
            nb = [("FRMR", new_v), ("NAME", c["obj"].encode(_T.ENC, _T.MW_ERRORS) + b"\0"), ("DELE", b"\0\0\0\0")]
        else:
            drop = set(c["drop"])
            fi = next((i for i, (n, _d) in enumerate(block) if n == "FRMR"), 0)
            own = [n for n, _d in block[fi + 1:]]
            if "CNAM" in drop:
                drop.add("INDX")                       # the faction rank goes with the owner faction
            if "ANAM" in drop and ("CNAM" in drop or "CNAM" not in own):
                drop.add("BNAM")                       # the global that gates ownership goes with the last owner
            # only the reference's own fields (after its FRMR): a moved reference's MVRF part has a CNAM of its
            # own (the cell it moved to)
            nb = [(n, new_v + d[4:] if n in ("FRMR", "MVRF") and len(d) >= 4 else d)
                  for i, (n, d) in enumerate(block) if i <= fi or n not in drop]
        ent = by_cell.setdefault(key, {"head": [(n, bytes(d)) for n, d in (heads.get(key) or head)],
                                       "pers": [], "temp": [], "deletes": True})
        ent["temp" if temporary else "pers"].append(nb)
        ent["deletes"] = ent["deletes"] and c["drop"] is None
        notes += [f"{msg} (in {c['plugin']}, cell {c['label']}) -> {action}" for msg, action in c["msgs"]]
    for key, ent in by_cell.items():
        at = next((i for i, r in enumerate(recs) if r[:4] == b"CELL" and cell_key(r[16:])[0] == key), None)
        data = next((d for n, d in ent["head"] if n == "DATA"), b"")
        interior = len(data) >= 4 and struct.unpack_from("<I", data)[0] & 1
        if at is None and ent["deletes"] and not ent["temp"] and not interior:
            out.append(deleted_refs_cell(ent["head"], [(struct.unpack_from("<I", b[0][1])[0], cstr(b[1][1]))
                                                       for b in ent["pers"]]))
            continue
        # a cell this Multipatch already carries (a protected name, a fog fix) stays one record: its header and
        # its own references, persistent ones before the one NAM0 and the temporary ones after it. An interior
        # keeps the winning header (lighting, water, region), not only its NAME and DATA.
        if at is not None:
            head0, pers0, _n0, temp0 = split_cell(recs[at][16:])
            subs = [tuple(x) for x in head0] + [tuple(x) for b in pers0 for x in b]
            temps = [[tuple(x) for x in b] for b in temp0] + ent["temp"]
        else:
            subs, temps = list(ent["head"]), ent["temp"]
        subs += [s for b in ent["pers"] for s in b]
        if temps:
            subs += [("NAM0", struct.pack("<I", len(temps)))] + [s for b in temps for s in b]
        body = b"".join(pack_sub(n, d) for n, d in subs)
        rec = b"CELL" + struct.pack("<III", len(body), 0, 0) + body
        if at is not None:
            recs[at] = rec
        else:
            out.append(rec)
    return out, masters, notes


def summon_persist_fixes(plugins, merged=None):
    """Known summoned creatures (SUMMONED_CREATURES) whose last record in the load order lacks the persistent
    record flag (HDR_PERSISTENT): the tes3cmd --summons-persist / TES3Merge summons patch. Returns
    [(id, plugin, record bytes)]: the winning CREA record with the flag set, ready for the Multipatch (it
    loads last). A later plugin that keeps the flag, or deletes the creature, clears the need. merged:
    {creature id lower: CREA record bytes} the Multipatch already writes (its object merge); such a record
    keeps its merged body and only gets the flag."""
    merged = merged or {}
    latest = {}
    for n, p in plugins:
        # every plugin that loads, a merge plugin (Merged Objects) included: its creature is the one the game uses;
        # only the patches that are rebuilt from this (ours, tes3cmd's multipatch) are left out
        if n.lower() in OUR.PATCH_LOWER or n.lower() == "multipatch.esp":
            continue
        try:
            recs = list(iter_records(read_plugin_bytes(p)))
        except (OSError, FormatError) as e:
            print(f"  {n}: left out of the summoned-creature check ({e})", file=sys.stderr)
            continue
        for _pos, tag, fl, body in recs:
            if tag != "CREA":
                continue
            try:
                nm = first_sub(body, b"NAME")
                if nm is None:
                    continue
                low = cstr(nm).lower()
                if low not in SUMMONED_CREATURES:
                    continue
                deleted = bool(fl & 0x20) or first_sub(body, b"DELE") is not None
                latest[low] = (n, fl, body, deleted)
            except FormatError:
                continue
    out = []
    for low in sorted(set(latest) | set(merged)):
        if low not in latest and low not in SUMMONED_CREATURES:
            continue
        n, fl, body, deleted = latest.get(low, ("", 0, b"", False))
        if deleted:
            continue                             # a plugin deleted the creature: leave it deleted
        mrec = merged.get(low)
        if mrec is not None:
            body = mrec[16:]
            fl = struct.unpack_from("<I", mrec, 12)[0]
        if fl & HDR_PERSISTENT:
            continue                             # the last plugin keeps the flag already
        out.append((low, n, b"CREA" + struct.pack("<III", len(body), 0, fl | HDR_PERSISTENT) + body))
    return out


def moved_id(topic_key, key):
    """The id a moved response gets in the Multipatch: the game changes a response it already has where it stands,
    so a move is a delete plus a copy under a new id. Stable, so a rebuild writes the same records."""
    return str(int(hashlib.sha1(f"mwmp|{topic_key}|{key}".encode("utf-8")).hexdigest()[:15], 16))


def _info_copy(raw, iid=None, prev=None, delete=False):
    """An INFO record with its id and previous link changed, its next link cleared, or marked deleted."""
    subs = [(n, d) for n, d in iter_subs(raw[16:]) if n != "DELE"]
    if iid is not None:
        subs = [(n, (iid.encode(_T.ENC, "replace") + b"\0") if n == "INAM" else
                 (prev.encode(_T.ENC, "replace") + b"\0") if n == "PNAM" else b"\0" if n == "NNAM" else d)
                for n, d in subs]
    if delete:
        subs.append(("DELE", b"\0\0\0\0"))
    body = b"".join(pack_sub(n, d) for n, d in subs)
    return raw[:4] + struct.pack("<I", len(body)) + raw[8:16] + body


def hidden_line_moves(world, plugins, entries):
    """The scan's planned moves (World.hidden_moves): each response is deleted in the Multipatch and saved again under
    moved_id, its previous link set to where it belongs, so the game inserts it there. A response whose previous link
    named a moved one is saved too, linked to the response before it (the game leaves it where it stands; the link
    would otherwise name a deleted response). A response the voice carry already re-saves is copied from that
    version. Adds to entries; returns the fix-log notes."""
    ours = MULTI_PATCH_NAME.lower()
    paths = {n.lower(): p for n, p in plugins}
    at = {(cstr(first_sub(d[16:], b"NAME") or b"").lower(), cstr(first_sub(i[16:], b"INAM") or b"").lower()): k
          for k, (d, i) in enumerate(entries) if i is not None}
    cache, notes = {}, []

    def fetch(t, key):
        """(entries index or None, raw INFO record) of the response as the scan saw it, or None."""
        info = world._info(t, key, ours)
        k = at.get((t.key, key))
        if k is not None:
            return info, k, entries[k][1]
        path = paths.get(info.source.lower())
        if path is None or info.off is None:
            return None
        data = cache.get(path)
        if data is None:
            try:
                data = read_plugin_bytes(path)
            except OSError:
                return None
            try:
                _T.check_unchanged(getattr(world, "file_sha", None), info.source.lower(), data)
            except OSError:
                return None                  # the plugin changed since the scan: left for the next run
            cache[path] = data
        try:
            _t, body = _T.record_at(data, info.off, b"INFO")
        except FormatError:
            return None                      # offset past the end or another record: left for next run
        raw = data[info.off:info.off + 16 + len(body)]
        if cstr(first_sub(body, b"INAM") or b"").lower() != key:
            return None                      # the plugin changed since the scan (an in-place --fix): left for next run
        return info, None, raw

    for t, moves in getattr(world, "hidden_moves", []) or []:
        dial, new_ids, fetched, done = None, {}, {}, []
        # 1. every response that can still be moved gets its new id and its original deleted
        for key, target in moves:
            got = fetch(t, key)
            if got is None:
                continue
            info, k, raw = got
            if dial is None:
                body = pack_sub("NAME", t.name.encode(_T.ENC, "replace") + b"\0") + pack_sub("DATA", bytes([t.dtype]))
                dial = b"DIAL" + struct.pack("<III", len(body), 0, 0) + body
            new_ids[key] = moved_id(t.key, key)
            fetched[key] = (info, raw)
            done.append((key, target))
            if k is not None:
                entries[k] = (entries[k][0], _info_copy(raw, delete=True))
            else:
                entries.append((dial, _info_copy(raw, delete=True)))
        if not new_ids:
            continue
        # 2. the order the moves leave (replayed on the order without our own copies, as the scan planned them),
        # and each copy linked to what is right above it there: a response that is itself moved is named by its
        # new id (its original is deleted), and is saved earlier in the file, so the game has it when this one loads
        order = world._merged_order(t, ours)
        final = list(order)
        for key, target in done:
            if key in final and target in final:
                final.remove(key)
                final.insert(final.index(target) + 1, key)
        for i, key in enumerate(final):
            if key not in new_ids:
                continue
            info, raw = fetched[key]
            above = final[i - 1] if i else None
            prev = (new_ids.get(above) or world._info(t, above, ours).id) if above else ""
            entries.append((dial, _info_copy(raw, new_ids[key], prev)))
            notes.append(f"[{t.name}] '{info.id}' ({info.source}) moved below '{prev}' as '{new_ids[key]}'")
        # the responses that followed a moved one: linked to the one before it, as the game already has them
        for key in order:
            if key in new_ids:
                continue
            got = fetch(t, key)
            if got is None or (got[0].prev or "").lower() not in new_ids:
                continue
            info, k, raw = got
            i = order.index(key) - 1
            while i >= 0 and order[i] in new_ids:
                i -= 1
            before = world._info(t, order[i], ours).id if i >= 0 else ""
            copy = _info_copy(raw, info.id, before)
            if k is not None:
                entries[k] = (entries[k][0], copy)
            else:
                entries.append((dial, copy))
            notes.append(f"[{t.name}] '{info.id}' ({info.source}) re-linked to '{before}': "
                         f"its previous response '{info.prev}' was moved")
    return notes

def run_multipatch(args, plugins, world):
    """Build MULTI_PATCH_NAME: reverted cell names, fog-bugged cells, merged leveled lists, merged objects,
    the beast skeleton for beast-race NPCs (beast_skeleton_fixes) and voice add-on lines carried to the responses
    that lost them (mwdialog_voicecarry)."""
    print("\n" + "=" * 70 + "\nMULTIPATCH\n" + "=" * 70)
    set_title("mwdialog_check - Multipatch")
    if any(n.lower() == "multipatch.esp" for n, _p in plugins):
        print("  WARNING: tes3cmd's multipatch.esp is active. Deactivate it: two merged-list plugins override\n"
              "  each other, and the last one loaded wins completely.")
    recs, notes = [], []
    used = getattr(world, "script_cells", set())
    deleted = {key for key, (_plugin, gone) in getattr(world, "cell_records", {}).items() if gone}
    renamed = [(c, t) for c, t in sorted(world.rencells.items()) if t["reverted"] and t["rec"]
               and ("e", *c) not in deleted
               and t["orig"].strip().lower() not in used]       # a master's name that scripts use wins
    heads = getattr(world, "cell_heads", {})

    def cell_header(key, nm, d, ambi=None):
        """The latest header of the cell (region, water, map colour... as the winning record has them), with
        only NAME (and for fog, DATA and AMBI) changed; just NAME/DATA(/AMBI) if no header was seen."""
        head = heads.get(key)
        if not head:
            subs = [("NAME", nm), ("DATA", d)] + ([("AMBI", ambi)] if ambi is not None else [])
        else:
            subs = []
            for n, v in head:
                if n == "NAME":
                    v = nm
                elif n == "DATA" and ambi is not None:
                    v = d
                elif n == "AMBI" and ambi is not None:
                    v = ambi
                subs.append((n, v))
            if not any(n == "NAME" for n, _v in subs):
                subs.insert(0, ("NAME", nm))
            if ambi is not None and not any(n == "AMBI" for n, _v in subs):
                subs.append(("AMBI", ambi))
        return b"".join(pack_sub(n, v) for n, v in subs)
    for (x, y), t in renamed:
        nm, d = t["rec"]
        nb = cell_header(("e", x, y), nm, d)
        recs.append(b"CELL" + struct.pack("<III", len(nb), 0, 0) + nb)
        notes.append(f"cell ({x}, {y}): keeps the name '{t['name']}' given by {t['plug']}")
    fog = sorted(low for low in world.fogcells if ("i", low) not in deleted)
    for low in fog:
        plugin, nm, d, ambi = world.fogcells[low]
        d = d[:8] + struct.pack("<f", 0.01) + d[12:]
        ambi = ambi[:12] + struct.pack("<f", 0.01) + ambi[16:]
        nb = cell_header(("i", low), nm, d, ambi)
        recs.append(b"CELL" + struct.pack("<III", len(nb), 0, 0) + nb)
        notes.append(f"cell '{cstr(nm)}': fog density 0 (from {plugin}) set to 0.01")
    counts = Counter()
    known = set(getattr(world, "all_ids", {}) or ()) or None     # ids an active plugin defines
    mclosure = {}

    def masters_of(plugin):
        """Every master of `plugin` (lowercase), masters' masters included."""
        if plugin not in mclosure:
            seen, stack = set(), [m.lower() for m in world.masters.get(plugin, [])]
            while stack:
                x = stack.pop()
                if x not in seen:
                    seen.add(x)
                    stack += [m.lower() for m in world.masters.get(x, [])]
            mclosure[plugin] = seen
        return mclosure[plugin]
    for tag in ("LEVC", "LEVI"):
        for (t, low), defs in sorted(world.levlists.items()):
            if t != tag:
                continue
            if defs[-1][2]:
                continue                             # the last plugin deletes the list: leave it deleted
            defs = [x for x in defs if not x[2]]
            if len(defs) < 3:
                continue                             # once: nothing to merge; twice: the last already wins
            rec, n = merge_levlist(tag, defs, known, masters_of)
            recs.append(rec)
            counts[tag] += 1
            notes.append(f"{tag} {cstr(first_sub(defs[-1][1], b'NAME'))}: merged from "
                         f"{len(defs)} plugins ({n} entries)")
    mrecs, mnotes = ([], []) if getattr(args, "no_merge_objects", False) else \
        merged_objects(plugins, known, file_ok=merge_file_check(args, world),
                       merged_inputs=merged_inputs_of(os.path.dirname(os.path.abspath(args.data_dir)),
                                                      args.data_dir))
    beasts, poses, pose_fixes, pose_report = [], [], [], {}
    if not getattr(args, "no_beast_skeleton", False):
        mnpc = {}
        for i, r in enumerate(mrecs):
            if r[:4] == b"NPC_":
                nm = first_sub(r[16:], b"NAME")
                if nm:
                    mnpc[cstr(nm).lower()] = i
        beasts = beast_skeleton_fixes(plugins, {k: mrecs[i] for k, i in mnpc.items()}, poses)
        if poses:
            pose_fixes, pose_report = beast_pose_fixes(
                poses, model_reader(os.path.abspath(args.data_dir), game_archives(args)))
        for b in beasts + pose_fixes:
            i = mnpc.get(b["id"].lower())
            if i is not None:
                mrecs[i] = b["record"]               # the merged record gets the skeleton too
            else:
                mrecs.append(b["record"])
            what = "pose with the beast bones" if b in pose_fixes else "beast skeleton"
            mnotes.append(f"NPC_ {b['id']} ({b['race']}, {b['plugin']}): {what} '{b['after']}' "
                          f"(was {repr(b['before']) if b['before'] is not None else 'no model'})")
    mcrea = {}
    for i, r in enumerate(mrecs):
        if r[:4] == b"CREA":
            nm = first_sub(r[16:], b"NAME")
            if nm:
                mcrea[cstr(nm).lower()] = i
    summons = summon_persist_fixes(plugins, {low: mrecs[i] for low, i in mcrea.items()})
    summon_recs = []
    for low, plugin, raw in summons:
        i = mcrea.get(low)
        if i is not None:
            mrecs[i] = raw                           # the merged record keeps its body, now flagged persistent
        else:
            summon_recs.append(raw)
        mnotes.append(f"CREA {low}: summoned creature flagged persistent (last record: {plugin}, no persistent flag)")
    recs += mrecs + summon_recs
    notes += mnotes
    # references to records that don't exist: removed with override records (after the merges, so none returns)
    drecs, dmasters, dnotes = dangling_overrides(world, plugins, recs)
    recs += drecs
    notes += dnotes
    # voice add-ons: responses a later plugin re-saved, or copied for a copied companion, get the voice lines back
    voice = VC.VoiceCarry()
    if not getattr(args, "no_voice_carry", False):
        voice = VC.carry_voices([(n, p) for n, p in plugins if n.lower() != MULTI_PATCH_NAME.lower()],
                                VC.read_rules(os.path.dirname(os.path.abspath(args.data_dir)),
                                              create=not args.dry_run))
        notes += voice.notes + [f"voice lines not carried: {t} #{i} ({w}): {why}"
                                for t, i, w, why in voice.unmatched]
        if voice.entries or voice.unmatched:
            print(f"  Voice add-ons: {voice.same_id} response(s) a later plugin re-saved get their voice lines back, "
                  f"{voice.copied} response(s) of copied companions get the original's; "
                  f"{len(voice.unmatched)} voiced response(s) left without (listed in the fix log)")
            if args.dry_run:
                for n in voice.notes + [f"not carried: {t} #{i} ({w}): {why}" for t, i, w, why in voice.unmatched]:
                    print(f"      {n}")

    moved = hidden_line_moves(world, plugins, voice.entries)
    notes += moved
    if moved:
        print(f"  Responses moved to where they belong: {len(moved)} (listed in the fix log)")
        if args.dry_run:
            for n in moved:
                print(f"      {n}")
    print(f"  {len(renamed)} cell name(s) protected, {len(fog)} fog-bugged cell(s), "
          f"{counts['LEVC']} creature and {counts['LEVI']} item list(s) merged, {len(mrecs)} object(s) several "
          f"mods change merged, {len(beasts)} beast-race NPC(s) given the beast skeleton, "
          f"{len(summons)} summoned creature(s) flagged persistent")
    print("  " + dangling_summary_line(world))
    if pose_report:
        lacking = {k: r for k, r in pose_report.items() if r["lacks"]}
        print(f"  Beast-race NPCs with a mod's pose model: {len(poses)} using {len(pose_report)} pose file(s); "
              f"{len(pose_report) - len(lacking)} have every beast bone, {len(lacking)} lack some "
              f"({len(pose_fixes)} NPC(s) pointed at a copy with the bones grafted)")
    if args.dry_run:
        for low, plugin, _raw in summons:
            print(f"    {plugin}: {low} flagged persistent")
        for b in beasts:
            print(f"    {b['plugin']}: {b['id']} ({b['race']}) "
                  f"{repr(b['before']) if b['before'] is not None else 'no model'} -> '{b['after']}'")
        for k, r in sorted(pose_report.items()):
            print(f"    pose {k}: {r['npcs']} beast NPC(s), {r['note']}"
                  + (f" (lacks {', '.join(r['lacks'])})" if r["lacks"] else ""))
        planned = {}
        for b in pose_fixes:
            print(f"    {b['plugin']}: {b['id']} ({b['race']}) '{b['before']}' -> '{b['after']}'")
            planned.update(b["grafted"])
            planned.update({rel: None for rel in b["files"] if rel not in b["grafted"]})
        for rel, g in sorted(planned.items()):
            print(f"      would write Meshes\\{rel}" + (f": grafted {', '.join(g)}" if g else " (copied)"))
    if args.dry_run:
        print("Dry run: no files were changed.")
        return
    path = os.path.join(args.data_dir, MULTI_PATCH_NAME)
    is_new = not os.path.exists(path)
    if is_new and not recs and not voice.entries:
        print("  No patching necessary; the multipatch was not created.")
        return
    if pose_fixes:
        made = write_beast_pose_files(args.data_dir, pose_fixes)
        notes.append(f"{len(made)} pose model copies with the beast bones under Meshes\\{BEAST_POSE_DIR}")
    write_patch(path, voice.entries, dmasters, [], extra=recs,
                description=MULTIPATCH_DESCRIPTION)
    if is_new:
        when = next_free_date(args.data_dir, MULTI_PATCH_NAME)
        if when:
            os.utime(path, (when, when))
    with MT.open_log(args.fix_log, "a", encoding="utf-8") as f:
        f.write(f"\n==== {datetime.datetime.now():%Y-%m-%d %H:%M:%S} multipatch ====\n")
        f.write("".join(f"{MULTI_PATCH_NAME}: {n}\n" for n in notes))
    print(f"  {MULTI_PATCH_NAME}: written with {len(recs) + len(voice.entries)} record(s)"
          + (" (new)" if is_new else ""))
    # back in the load order (last) if it isn't there: new, or set aside by --full until now
    if not args.dry_run:
        cur = read_load_order(args) or []
        if cur and MULTI_PATCH_NAME.lower() not in {n.lower() for n in cur}:
            game_dir = os.path.dirname(os.path.abspath(args.data_dir))
            set_game_files(args.ini or os.path.join(game_dir, "Morrowind.ini"), cur + [MULTI_PATCH_NAME],
                           "--multipatch")
            print(f"  {MULTI_PATCH_NAME}: added to the load order (last)")
