#!/usr/bin/env python3
"""
mwdialog_check.py - scan a Morrowind "Data Files" folder for dialogue errors.

Loads every plugin (.esm/.esp) in load order, merges topics and their INFO
entries the way the game does (later files override earlier ones by ID), then
checks the merged result for problems such as:

  Structure      INFO with no parent DIAL, missing INFO IDs, duplicate INFO IDs,
                 truncated/corrupt records, missing or misordered masters,
                 topic type changed by a later plugin
  Link chain     PNAM/NNAM pointing at entries that don't exist, self-links,
                 loops in the previous-entry chain
  Speaker        ONAM/RNAM/CNAM/FNAM/DNAM/ANAM filters naming actors, races,
                 classes, factions or cells that don't exist; rank without a
                 faction; bad sex/disposition values
  Conditions     malformed SCVR entries, missing values, Global/Journal/Item/
                 Dead/NotID/NotFaction/NotClass/NotRace/NotCell names that don't
                 exist, Local/NotLocal variables the speaker's script lacks
  Result script  AddTopic for topics that don't exist, Journal/SetJournalIndex
                 for quests or stages that don't exist
  Journal        duplicate stage indexes, quest flags on non-journal entries
  Voice files    SNAM sound files missing from loose files and registered BSAs
  Topics         topics left with no live responses

Python 3.9+ (developed on 3.15), standard library only.

Usage examples:
  python mwdialog_check.py "Data Files"
  python mwdialog_check.py "Data Files" --only MyMod.esp
  python mwdialog_check.py "Data Files" --csv report.csv --min-severity WARN
  python mwdialog_check.py "Data Files" --openmw-cfg "<openmw.cfg>"

Load order, in priority:
  --plugins A.esm B.esp ...   exactly these files, in this order
  --openmw-cfg PATH           content= lines (and data= folders) from openmw.cfg
  (automatic)                 mwdialog_load_order.txt next to Data Files (made from
                              Morrowind.ini's [Game Files] the first time; --play writes it back)
  --ini PATH                  another Morrowind.ini
  (otherwise)                 Morrowind.ini next to Data Files if present,
                              otherwise every .esm then every .esp in the folder
Vanilla Morrowind sorts masters first, then by file modification date; the
tool reproduces that for the ini and folder-scan modes.
"""

import sys

if sys.version_info < (3, 9):
    sys.exit("mwdialog_check needs Python 3.9 or newer; this is Python %d.%d (%s)"
             % (sys.version_info[0], sys.version_info[1], sys.executable))

import argparse
import bisect
# Also imported here because other code reads them through mwdialog_check (the tests, mwdialog_assets, # vortex_tidy,
# mwdialog_longpaths, MWManager): BACKUP_DIR, CONFLICT_BLACKLIST_MARK, DUMMY_DIR, DUMMY_KF, FULLSIZE_DIR,
# NORMAL_MAP_RE, PLUGIN_EXTS, REPAIRED_SIDECAR, _ASSET_BACKUP_OF, _BSA_MEMO, _OBJECT_INFO, _READ_CACHE, _sha256_file,
# backup_candidates, bak_home, bsa_file_names, dds_level_size, dds_reduce, dec, enc, fix_item_body, game_dir_of,
# keep_new_original, merge_fields, merge_levlist, mp3_first_frame, nif_texture_names, nif_texture_refs, off_dest,
# parse_levlist, placeholder_dds, placeholder_icon, plugin_summary, read_float_settled, record_bases, record_repair,
# sound_names_under, stand_in_bytes.
from contextlib import redirect_stderr
import json
import math
from array import array
import copy
import csv
import itertools
import os
import hashlib
import re
import shutil
import struct
import subprocess
import sys
import time
from collections import Counter, OrderedDict, defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mwdialog_paths as MP  # noqa: E402
import mwdialog_version  # noqa: E402
from mwdialog_tes3 import check_unchanged, content_id  # noqa: E402
from mwdialog_cellorder import WHY as CELL_WHY, cell_filter_rules, lost_cell_filter  # noqa: E402
import mwdialog_text as MT  # noqa: E402
import mwdialog_hashes as MH  # noqa: E402  (registers the patch-hash hook)
import mwdialog_logcapture as LC  # noqa: E402
import mwdialog_tes3  # noqa: E402
print = MT.printer()  # noqa: A001

# One module, whatever name it runs under: mwdialog_assets.py and vortex_tidy.py import it as
# "mwdialog_check" and must see this run's settings (--encoding...), not a second fresh copy.
if sys.modules.get(__name__) is not None:
    sys.modules.setdefault("mwdialog_check", sys.modules[__name__])

# The reusable parts live in smaller modules; every name is imported back, so mwdialog_check.X still works.
from mwdialog_tes3 import (  # noqa: E402,F401
    atomic_open, ACTOR_TAGS, ASSET_SUBS, cell_key, COMPARE_OPS, CONDITION_TYPES, cstr, dec, DIAL_TYPES, digest, enc,
    first_sub, forget_cached, FormatError, has_sub, ID_TAGS, ITEM_TAGS, iter_records, iter_subs, JOURNAL, MW_ERRORS,
    pack_str, pack_sub, plugin_masters, _READ_CACHE, read_header_masters, read_plugin_bytes, record_id, REF_TAGS,
    safe_write_bytes, set_hedr_count, set_link, SUBTYPE_AT, validate_plugin_bytes, write_plugin_bytes, BUILTIN_IDS
)
from mwdialog_bsa import bsa_file_names, bsa_index, _BSA_MEMO  # noqa: E402,F401
from mwdialog_media import (  # noqa: E402,F401
    dds_info, dds_level_size, dds_reduce, DUMMY_DIR, DUMMY_KF, dummy_dir, dummy_path, DUMMY_NIF, mp3_first_frame,
    _NIF_TEX_CHARS, _NIF_TEX_OK, nif_text_keys_lf, nif_texture_names, nif_texture_refs, placeholder_dds,
    placeholder_icon, sound_file_problem, _SOUND_PROBLEMS, SOUND_ROOTS, stand_in_bytes, TEXT_KEY_TAG, TEXTURE_MAX_EDGE
)
from mwdialog_backup import (  # noqa: E402,F401
    backup_candidates, BACKUP_DIR, backup_path, bak_home, chain_tail, game_dir_of, stamped_backup,
    index_dir)
from mwdialog_loadorder import (  # noqa: E402,F401
    BAD_RULE_ENTRIES, changed_since_sort, DATE_BASE, default_ini, game_files_overflow, ini_game_files, INI_SECTION_LIMIT, LOAD_ORDER_FILE,
    game_order_for_saves, interleaved_in_patches, LOAD_ORDER_WRITTEN, name_matcher, parse_rules, PLUGIN_EXTS, read_ini_sections,
    read_load_order, rule_entry_lines, set_game_files, sort_vanilla, truncated_game_files, write_ini_game_files,
    write_load_order, write_sort_snapshot
)
from mwdialog_records import (  # noqa: E402,F401
    block_digest, block_key, clean_cell, defined_names, extract_record, height_at, index_masters, land_heights,
    merge_fields, merge_levlist, parse_levlist, plugin_references, record_refs, remap_frmr, rewrite_cell_refs,
    split_cell, unresolved_refs, late_scales, misplaced_duplicates, drop_cell_refs, deleted_refs_cell,
    CELL_REF_FIELDS, DANGLING_FIELDS, DANGLING_TAGS, dangling_values
)
from mwdialog_state import (  # noqa: E402,F401
    add_conflict_blacklist, add_incompatible_loser, ADDED_MASTERS_RECORD, CELL_WINNER_PATCH, CELL_WINNERS_FILE,
    CONFLICT_ANSWERS_FILE, CONFLICT_BLACKLIST_FILE, CONFLICT_BLACKLIST_MARK, conflict_blacklisted,
    INCOMPATIBLE_LOSERS_FILE, read_incompatible_losers, CONFLICT_RULES_HEADER, DISABLED_RECORD, mark_merge_rebuild,
    MERGE_REBUILD_RECORD, MERGE_RECORD, merged_away, NORMAL_MAP_RE, read_added_masters, read_cell_winners,
    read_conflict_answers, read_conflict_blacklist, read_disabled, read_merge_rebuild, read_merge_record,
    read_redundant, record_bases, REDUNDANT_RECORD, RULES_FILE, split_conflict_rules, write_added_masters,
    write_cell_winners, write_conflict_answers, write_disabled, write_merge_rebuild, write_merge_record,
    write_redundant
)
from mwdialog_cellmods import (  # noqa: E402,F401
    COLLIDE_SWAP_RADIUS, COLLIDE_DATA, COLLIDE_RADIUS, _OBJECT_INFO, object_info, report_rearranged, STRANDED_DATA,
    doubled_objects, overlap_objects, write_collide_data, write_float_data, write_stranded_data, FLOAT_SETTLED_FILE,
    read_float_settled, write_float_settled, PERFORMERS_DATA, write_performer_data
)
from mwdialog_quests import QUESTS_DATA, write_quest_data  # noqa: E402
from mwdialog_datatree import (  # noqa: E402,F401
    asset_health_module, asset_owner_folder, collect_sound_files, DataTree, GENERATED_RECORD, generated_rels,
    hard_link_names, IGNORED_MAP_RE, longpaths_module, mastercheck_module, ModelAssets, sound_names_under, VortexRepo
)
from mwdialog_console import (  # noqa: E402,F401
    ask, begin_count, cap_fix_log, console_interactive, count_title, end_count, fix_log_line, set_title
)
from mwdialog_masters import (  # noqa: E402,F401
    add_master, added_master_in_use, check_masters_for_play, covered_by_patches, FIXABLE_EXT, master_closure,
    remove_master, write_inplace
)
from mwdialog_patchfile import (  # noqa: E402,F401
    apply_item_fixes, fix_item_body, next_free_date, PATCH_NAME, patch_supports, PLACEHOLDER_CELL, placeholder_cell,
    read_td_renames, renamed_copy, dangling_summary, dangling_summary_line,
    placeholder_record, write_patch)
from mwdialog_redundant import (  # noqa: E402,F401
    _id_text, _type_text, describe_overlap, describe_plugin, disable_dependents, find_redundant, is_master_file,
    lua_mentions, lua_named_plugins, lua_required_plugins, orphan_hint, ORPHAN_PARTNER,
    object_use, OUR_PATCHES, PERFORMER_PATCH, PLACE_PATCH_NAME, plugin_profile, plugin_summary, read_checked_masters,
    relied_on, relied_on_text
)
from mwdialog_generated import (  # noqa: E402,F401
    _ASSET_BACKUP_OF, backup_asset_original, FULLSIZE_DIR, keep_new_original, record_repair, off_dest,
    original_mod_guess, reduce_textures, REDUCED_RECORD, REPAIRED_SIDECAR, replace_asset_in_place,
    run_remove_generated, run_restore_textures, _sha256_file, write_generated
)
from mwdialog_restore import (  # noqa: E402,F401
    DATES_UNDO_FILE, restore_all, restore_backups, restore_dates, run_clean_up, run_clean_up_undo
)
from mwdialog_ownership import door_owner_verdicts, item_owner_verdicts, nearest_owner_verdicts, \
    unowned_added_verdicts  # noqa: E402,F401
from mwdialog_footing import (  # noqa: E402,F401
    ADRIFT_GAP, find_adrift, find_float_drops, find_footing, ModelShapes, Placements, RESCUE_DATA, SUNK as ACTOR_SUNK, write_rescue_data,
    ref_history)
import mwdialog_crosscell as XC  # noqa: E402
import mwdialog_voicecarry as VC  # noqa: E402
import mwdialog_seams as SEAMS  # noqa: E402
import mwdialog_sortcheck as SORTCHECK  # noqa: E402
import mwdialog_ourplugins as OUR  # noqa: E402
import mwdialog_fullreport as FULLREPORT  # noqa: E402
from mwdialog_anthology_override import (  # noqa: E402
    absolute_script_positions, find_moves, incompatible_land_plugins)
from mwdialog_pathgrid import (PATHGRID_CACHE_FILE, PATHGRID_FIXES_FILE, load_pathgrid_cache,  # noqa: E402
                               pack_pgrd, parse_pgrd, repair_pathgrids, save_pathgrid_cache)

ENC = "cp1252"
OFFICIAL_MASTERS = ("morrowind.esm", "tribunal.esm", "bloodmoon.esm")


REMAP_RADIUS = 64       # a renumbered master reference is the same object within this many units

VANILLA_PLUGIN_LIMIT = 255   # the original engine loads at most this many plugins
PLUGIN_LIMIT = 1024          # with MWSE / MGE XE: plugins past this many are not loaded at all
ORDER_TAIL_EXTRA = ("XE Sky Variations.esp",)   # MGE XE's plugin, when installed: last, before our patches
CELL_FIXES_REPORT = "mwdialog_cell_fixes.txt"
CELL_PATCH_AUTHOR = "mwdialog_check"
CELL_PATCH_DESCRIPTION = "Rebuilt interiors: the chosen mod's version wins (rebuilt by mwdialog_check --fix)"
DUMMY_SOURCE_PREFIX = "mwdialog_dummy"
TEXT_KEY_BACKUP_FEATURE = "fixed text keys"
from mwdialog_patchfile import PLACE_PATCH_DESCRIPTION  # noqa: E402,F401  (also the Multipatch's header text)


DOUBLED_DELETED_FILE = "mwdialog_doubled_deleted.txt"   # per --fix run: doubled objects deleted in Cell Fixes
DOOR_OWNERS_LIST = "mwdialog_door_owners.txt"      # per --fix run: door owners changed and left
COPIES_REMOVED_FILE = "mwdialog_copies_removed.txt"  # per --fix run: originals deleted beside a mod's copy


def plugin_limit_notes(count):
    """Lines to print about the plugin count: over the original engine's limit, or over MWSE/MGE XE's."""
    if count > PLUGIN_LIMIT:
        return [f"WARNING: {count} plugins is over MWSE/MGE XE's {PLUGIN_LIMIT}-plugin limit; the last "
                f"{count - PLUGIN_LIMIT} won't load. Turn some off or merge them (--auto-merge; still over: --merge-plan, then --merge)."]
    if count > VANILLA_PLUGIN_LIMIT:
        return [f"Note: {count} plugins is over the original engine's {VANILLA_PLUGIN_LIMIT} limit; MWSE is needed "
                f"to load them all."]
    return []


def cell_fixes_report_path(game_dir):
    return MP.state_path(game_dir, CELL_FIXES_REPORT)


def doubled_rules_path(game_dir):
    return MP.state_path(game_dir, RULES_FILE)


def move_doubled_plugins(_args, _off):
    return []


def doubled_turnoff_message(count, moved, backup):
    return (f"  Turned off {count} plugin(s) (old list saved as {backup}); listed in {DISABLED_RECORD} so "
            f"--add-all-esp leaves them out. --reenable NAME turns one back on.")


def repair_sound_ffmpeg():
    return MP.find_program("ffmpeg", MP.find_game_dir())


def repair_sound_temp_path(game_dir, rel):
    return os.path.join(game_dir, "_mwdialog_sound" + os.path.splitext(rel)[1])


def repair_sound_missing_message():
    return "  ffmpeg wasn't found (tools\\ffmpeg.exe or PATH): put it there (winget install ffmpeg) and run this again."


REPAIR_SOUND_BACKUP_FEATURE = "converted sounds"


def rules_sources(args, game_dir):
    return [MP.state_path(game_dir, RULES_FILE),
            os.path.join(game_dir, "mlox", "mlox_user.txt"),
            os.path.join(game_dir, "mlox", "mlox_base.txt")]


def dates_undo_path(game_dir):
    return MP.state_path(game_dir, DATES_UNDO_FILE)


def write_ghost_statics(game_dir, data_dir, plugins):
    import mwdialog_mgeghosts
    mwdialog_mgeghosts.write(game_dir, data_dir, plugins)


def cell_conflicts_interactive(args):
    return sys.stdin.isatty() and sys.stdout.isatty() and not getattr(args, "dry_run", False) \
        and not getattr(args, "no_interactive", False)


FIX_ANSWERS_FILE = "mwdialog_fix_answers.json"


class FixReview:
    """Remember explicit choices about a proposed content change across both --full passes."""

    def __init__(self, args):
        self.args = args
        self.path = MP.state_path(os.path.dirname(os.path.abspath(args.data_dir)), FIX_ANSWERS_FILE)
        self.answers = {}
        self.shown = set()
        if args.dry_run and getattr(args, "discard_fix_answers", False):
            return
        try:
            with open(self.path, encoding="utf-8") as f:
                saved = json.load(f)
            if not isinstance(saved, dict) or any(v not in ("apply", "keep") for v in saved.values()):
                raise ValueError("invalid fix answers")
            self.answers = saved
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as e:
            print(f"  Fix review: {self.path} could not be read ({e}). Use --discard-fix-answers to reset it.")
            self.path = None

    def approve(self, plugin, identity, issue, action, *, carried=False):
        """True to apply, False to keep the original (only for a change answered "keep" before). Never asks: every
        change is applied, with one line saying what changes and why (user, 2026-12-03: no prompts; with nobody to
        answer, an undecided change used to be skipped, so MWManager and the GUI lost these repairs)."""
        key = hashlib.sha256(repr((plugin.lower(), identity, issue, action)).encode("utf-8", "surrogatepass")).hexdigest()
        keep = self.answers.get(key) == "keep"
        if key not in self.shown:
            self.shown.add(key)
            print(f"  Fix - {plugin}: {issue}\n    {'Kept as it is (answered keep before)' if keep else action}")
        return not keep


def fix_review(args):
    owner = TOP_ARGS if IN_FULL and TOP_ARGS is not None else args
    if not hasattr(owner, "_fix_review"):
        owner._fix_review = FixReview(owner)
    return owner._fix_review


def review_record_change(review, plugin, op, action, issue, original=None):
    if (op[0] in {"comment", "drop_cond", "set_name", "set_text"}
            or op[0] == "delete" and op != ("delete", "local")
            or op[0] == "drop_ref" and len(op) > 2):
        return review.approve(plugin, (op, original), issue, action)
    return True


def save_pending_cell_conflicts(_args, _ranked):
    pass


def preserve_saves(args=None):
    """--preserve-saves: '' (off), 'basic' or 'strict'. Read from this run's arguments, else the outermost run's
    (a --full step runs as its own main() call)."""
    for a in (args, TOP_ARGS):
        v = getattr(a, "preserve_saves", None)
        if v:
            return v
    return ""


def patch_deletions(data):
    """{(cell, master, reference number)} of the references a generated patch deletes."""
    masters = [m.lower() for m in plugin_masters(data)]
    out = set()
    for _off, tag, _flags, body in iter_records(data):
        if tag != "CELL":
            continue
        _head, pers, _n0, temp = split_cell(body)
        for blk in pers + temp:
            if blk and blk[0][0] == "FRMR" and any(n == "DELE" for n, _d in blk):
                v = struct.unpack_from("<I", blk[0][1])[0]
                mi = (v >> 24) - 1
                out.add((cell_key(body)[0], masters[mi] if 0 <= mi < len(masters) else "", v & 0xFFFFFF))
    return out


PATCH_INPUTS_FILE = "mwdialog_patch_inputs.json"   # the active plugins each generated patch was last built with


def note_patch_inputs(path, plugins):
    """Record the active plugins a generated patch was just built with (for keeps_deletions)."""
    game_dir = os.path.dirname(os.path.dirname(os.path.abspath(path)))
    rec_path = MP.state_path(game_dir, PATCH_INPUTS_FILE)
    try:
        with open(rec_path, encoding="utf-8") as f:
            rec = json.load(f)
    except (OSError, ValueError):
        rec = {}
    rec[os.path.basename(path).lower()] = sorted({n.lower() for n, _p in plugins})
    try:
        with atomic_open(rec_path, encoding="utf-8") as f:
            json.dump(rec, f, indent=1)
    except OSError as e:
        print(f"  (could not record {PATCH_INPUTS_FILE}: {e})", file=sys.stderr)


def patch_inputs(path):
    """The active plugins a generated patch was last built with, or None when not recorded."""
    game_dir = os.path.dirname(os.path.dirname(os.path.abspath(path)))
    try:
        with open(MP.state_path(game_dir, PATCH_INPUTS_FILE), encoding="utf-8") as f:
            got = json.load(f).get(os.path.basename(path).lower())
    except (OSError, ValueError, AttributeError):
        return None
    return set(got) if isinstance(got, list) else None


def keeps_deletions(path, new_data, args, plugins):
    """--preserve-saves: False when the new build of a generated patch would no longer delete an object its
    current build deletes while every plugin it was built on is still active (the object would come back beside
    the copy a game in progress has): the current build is then kept. When one of them is gone, the rebuild goes
    ahead: keeping the old build would leave a missing master, or delete an object whose other copy went with
    that plugin. "Built on": the active plugins recorded when it was built (else its masters)."""
    if not preserve_saves(args) or not os.path.exists(path):
        return True
    try:
        old = read_plugin_bytes(path)
        active = {n.lower() for n, _p in plugins}
        built_on = patch_inputs(path)
        if built_on is None:
            built_on = {m.lower() for m in plugin_masters(old)}
        if built_on - active:
            return True
        back = patch_deletions(old) - (patch_deletions(new_data) if new_data else set())   # None: no new build
    except (OSError, FormatError, struct.error) as e:
        print(f"  {os.path.basename(path)}: kept as it is (--preserve-saves; couldn't compare the builds: {e})")
        return False
    if back:
        print(f"  {os.path.basename(path)}: kept as it is (--preserve-saves): the new build would bring back "
              f"{len(back)} object(s) it deletes now")
        return False
    return True


def build_compatibility_guard(args, plugins):
    check_args = copy.copy(args)
    check_args.only = None
    check_args.only_incompatible = True
    prompt_args = TOP_ARGS if IN_FULL and TOP_ARGS is not None else args
    if cell_conflicts_interactive(prompt_args):
        check_args.no_interactive = False
        check_args.defer_follow_up = True
    keep = {}
    rc = run_cell_conflicts(check_args, plugins, incompatible_only=True, keep=keep)
    # the same read serves --fix's doubled-plugin check, if no plugin changes in between
    args._guard_ctx = (plugin_stamps(plugins), keep["ctx"]) if "ctx" in keep else None
    return rc


def plugin_stamps(plugins):
    """Which plugins, in which order, and each file's size and time: equal stamps mean an equal cell read."""
    out = []
    for n, p in plugins:
        try:
            st = os.stat(p)
            out.append((n.lower(), st.st_size, st.st_mtime_ns))
        except OSError:
            out.append((n.lower(), None, None))
    return out


def off_label(kind):
    return {
        "unused": "unused or empty file(s) to move to their mod's Off\\<plugin>\\unused assets\\ (--restore-unused)",
        "broken": "broken file(s) to keep in Off\\...\\broken\\, a stand-in put in their place",
        "orphan": "orphaned animation(s) to move to Off\\...\\orphaned animations\\",
    }[kind]


def major_master_patch_records(_paths):
    return [], []


def activate_generated_patches(args, plugins, patch_path, place_built, game_dir):
    if patch_path or place_built[0]:
        print("\nPatches in the load order (put there by --fix; --sort keeps them in place):")
        if patch_path:
            print(f"  - {PATCH_NAME}: right after the masters (.esm)")
        if place_built[0]:
            print(f"  - {PLACE_PATCH_NAME}: near the end, among this tool's other patches")


ASSET_UNREMOVABLE = {"LTEX"}       # a plugin's land refers to its landscape textures by number
# not placed objects: a missing file always matters (BODY: worn armor and clothing and races' bodies use body
# parts by name, which isn't counted as "placed or used")
ASSET_ALWAYS_USED = {"SOUN", "LTEX", "BSGN", "BODY"}


PLACEHOLDER_TOPIC = "error topic name"

SEVERITIES = ["ERROR", "WARN", "INFO"]
SEV_RANK = {s: i for i, s in enumerate(SEVERITIES)}


def is_our_patch(name):
    """One of the patches these tools generate and rebuild (mwdialog_ourplugins.PATCH_PLUGINS; any case: Windows file
    names aren't case-sensitive). The merge outputs (the AutoMerge) are not patches: OUR.is_generated_name has them."""
    return OUR.is_patch_name(name)


# --------------------------------------------------------------------------
# Merged game data
# --------------------------------------------------------------------------

class Info:
    __slots__ = ("id", "topic", "source", "prev", "next", "deleted", "dtype",
                 "disp", "rank", "sex", "pcrank", "actor", "race", "cls",
                 "faction", "cell", "pcfaction", "sound", "text", "conditions",
                 "result", "qstn", "qstf", "qstr", "off")

    def __init__(self):
        self.prev = self.next = ""
        self.off = None
        self.deleted = False
        self.dtype = None
        self.disp = 0
        self.rank = self.sex = self.pcrank = -1
        self.actor = self.race = self.cls = self.faction = ""
        self.cell = self.pcfaction = self.sound = self.text = self.result = ""
        self.conditions = []
        self.qstn = self.qstf = self.qstr = False


class Topic:
    __slots__ = ("name", "key", "dtype", "source", "deleted", "deleted_by", "infos", "file_links", "defined_by", "events")

    def __init__(self, name, dtype, source):
        self.name, self.dtype, self.source = name, dtype, source
        self.key = name.lower()
        self.deleted = False
        self.deleted_by = None
        self.infos = OrderedDict()   # lowercase info id -> Info
        self.file_links = defaultdict(dict)   # plugin lower -> {info id lower: (prev lower, Info)}
        self.defined_by = defaultdict(list)   # info id lower -> plugin names (lower) that contain it, in load order
        self.events = []                      # (plugin lower, info id lower, prev lower, deleted) in load order


SCRIPT_SOURCE_NOTE = " (script supplied by "


def issue_label(topic, info, msg):
    if "not declared in speaker's script" in msg:
        # The report names the winning source, while saved fix answers retain their existing key.
        msg = msg.partition(SCRIPT_SOURCE_NOTE)[0]
    return f"{'[' + topic + '] ' if topic else ''}{info + ': ' if info else ''}{msg}"


class Report:
    """Collects issues. An issue may carry a proposed fix: (record offset, op, description)."""

    def __init__(self):
        self.issues = []
        self.fixes = []    # (plugin, offset, op, description, issue message)
        self.bug_context = {}

    def add(self, sev, plugin, topic, info, msg, fix=None, *, related_plugins=(), master=None):
        """Track diagnostic dependencies; None marks findings based on an unisolated world heuristic."""
        if fix is not None and sev != "ERROR":
            raise ValueError("only ERROR issues can carry fixes")
        issue = (sev, plugin or "", topic or "", info or "", msg)
        self.issues.append(issue)
        self.bug_context[issue] = (None if related_plugins is None else
                                  frozenset(name.lower() for name in related_plugins if name),
                                  master.lower() if master else None)
        if fix is not None:
            off, op, desc = fix
            self.fixes.append((plugin, off, op, desc, issue_label(topic, info, msg), topic, info))



def header_size_rewritten(verdict, header_size):
    """True when a plugin's header no longer holds the master size it was saved with: the original is known
    (fix log, size record or download archive) and differs from what the header says now, so an earlier sync
    rewrote it. Such a header is no evidence of a mismatch any more (the original is kept where it was found)."""
    orig = (verdict or {}).get("original_size")
    return (orig is not None and header_size is not None and orig != header_size
            and (verdict or {}).get("size_source") not in (None, "header"))

class World:
    NPC_LINKS = {"CNAM": ("CLAS", "class"), "RNAM": ("RACE", "race"),
                 "ANAM": ("FACT", "faction"), "NPCS": ("SPEL", "spell")}

    def __init__(self, report):
        self.r = report
        self.ids = defaultdict(set)        # tag -> lowercase ids
        self.all_ids = {}                  # lowercase id -> tag
        self.npc_class = {}                # NPC id lower -> class id lower
        self.npc_name = {}                 # NPC id lower -> full name lower
        self.owned = {}                    # (cell key, ref key) -> (plugin, cell label, object, owner, faction, door to)
        self.npc_at = {}                   # (cell key, ref key) -> NPC id placed there (final version of each ref)
        self.vanilla_owner = {}            # (cell key, ref key) -> owner the official master gave its own ref
        self.actor_script = {}             # actor id -> script id
        self.script_locals = {}            # script id -> set of local names
        self.cell_names = {"wilderness"}   # lowercase names of real cells, plus the unnamed-exterior default
        self.region_names = set()          # lowercase region names (not cells, as far as the game's checks go)
        self.paths = {}                    # plugin name lower -> file path
        self.levlists = OrderedDict()      # (LEVC|LEVI, id lower) -> [(plugin, body, deleted)] in load order
        self.fogcells = {}                 # interior cell name lower -> (plugin, NAME, DATA, AMBI) with fog 0
        self.rencells = {}                 # exterior (x, y) -> tes3cmd cell-rename tracking
        self.cell_heads = {}               # cell key -> header subrecords [(name, data)] of its latest record
        self.ref_mods = []                 # references a plugin makes to its masters' cell objects
        self.persist_mismatch = defaultdict(int)   # master file -> references filed in the wrong group
        self.size_mismatch = []            # (plugin, master, size saved against, size now)
        self.hedr_count = {}               # plugin -> record count its header claims
        self.real_count = {}               # plugin -> records actually in it
        self.ref_error_masters = set()     # (plugin lower, master lower) with reference errors
        self.defined_by_obj = {}           # object id -> first plugin that defined it
        self.last_def_obj = {}             # object id -> (last plugin that defined it, record type)
        self.pending_placed = []           # this plugin's references to objects not defined (yet)
        self.missing_placed = []           # (plugin, cell offset, cell label, FRMR, object) missing at load
        self.ref_id_fields = []            # (plugin, cell offset, label, FRMR, subrecord, id) on placed references
        self.early_needed = {}             # object id lower -> (plugin defining it, type, [who needs it])
        self.first_def_at = {}             # object id lower -> (load index, plugin) of its first definition
        self.first_placed_at = {}          # object id lower -> (load index, plugin) of its first placed copy
        self.first_persist_at = {}         # ... of its first persistent placed copy
        self.script_at = {}                # script id lower -> load index of the plugin defining it
        self.early_placed = {}             # object id lower -> {id, by, users}: placed early, hidden
        self.trace = set()                 # --trace: object ids (lower) to follow through the load order
        self.trace_log = []
        self.deleted_by_obj = {}           # object id -> plugin that deleted it (if it is gone now)
        self.script_src = {}               # script id -> (plugin, script name, source text)
        self.missing_objects = {}          # object id lower -> {id, arrow (used as X->), used_by}
        self.placed = defaultdict(int)     # object id lower -> placed copies in the world
        self.hidden_moves = []             # [(Topic, [(info key, new previous key)])]: --multipatch moves these
        self.ref_gone = set()              # (owner, cell, index) of master references deleted so far
        self.unplaced_by = {}              # object id lower -> plugin that deleted a placed copy
        self.arrow_targets = {}            # object id lower -> {id, used_by} for "X->" in scripts
        self.unplaced = {}                 # defined objects scripts act on, with no placed copy
        self.gold_template = None          # body of the gold_001 MISC record, for placeholders
        self.topics = OrderedDict()        # lowercase topic -> Topic
        self.info_home = {}                # lowercase info id -> topic key
        self.loaded = []                   # plugin names, in order
        self.unfixable = {}                # plugin name lower -> reason it must not be auto-fixed
        self.nameless_seen = {}            # plugin name lower -> nameless topics seen in it
        self.placeholder_used = set()      # placeholder topic names already handed out
        self.masters = {}                  # plugin name lower -> [master names]
        self.obj_refs = defaultdict(list)  # object id lower -> [(plugin, tag, id, refs or None if deleted)]
        self.obj_events = {}               # object id lower -> [(load index, plugin, tag, deleted?)]
        self.item_fixes = []               # dangling SCRI/ENAM/NPCO in the winning record (see _check_item_refs)
        self.dangling_win = {}             # (type, id lower) -> (plugin, id, [(subrecord, id)]) or None (deleted)
        self.ref_last = {}                 # (owning plugin lower, ref number) -> its last version, None if deleted
        self.dangling_cells = []           # placed references the Multipatch fixes (see _check_dangling_refs)
        self.dangling_report = 0           # references to records that don't exist, only reported
        self.file_sha = {}                 # plugin lower -> content id of the bytes scanned (or written since)
        self._td_renames = None            # Tamriel Data's Translation.txt: {old id: new id}
        self._script_targets = None        # ids some script or dialogue result acts on ("X->")
        self.ref_dropped = set()           # (plugin, cell offset, FRMR) of edits _check_refs removes
        self.ref_outcomes = {}             # issue label -> how a stale master reference was judged (--full's report)
        self.declined_fixes = []           # (plugin, what, description, issue label) the master guard held back
        self.cell_regions = {}             # exterior cell key -> [(plugin, region or None)] in load order
        self.cell_name_hist = {}           # cell key -> [(plugin, name)] in load order
        self.cell_final = {}               # cell key -> the name it ends up with
        self.undelete = {}                 # (deleting plugin, tag, id) -> (id, placing plugin, message)
        self.script_cells = set()          # cell names scripts ask for (lowercase)
        self.cell_name_at = {}             # cell key -> [(load index, plugin, name)] in load order
        self.info_cells = []               # (load index, plugin, topic, info id, cell filter) as loaded
        self.restored_cells = set()        # (cell key, plugin) already given its name back
        self.merge_inputs = {}             # merged plugin lower -> [(input, path)] (see _merged_from)
        self._info_input = {}              # merged plugin lower -> {info id lower: input it came from}
        self.region_at = {}                # lowercase region name (FNAM) -> load index it first appears at
        self.cell_loads = []               # (load index, plugin, cell key, name, references in the record)
        self.door_dest = defaultdict(set)  # lowercase interior name a door leads to -> plugins with that door
        self.teleport_doors = {}           # reference identity -> winning placed door and destination
        self.cell_records = {}             # cell key -> (winning plugin, deleted?)
        self.authored_cells = {}           # same history, excluding our generated overrides
        self.npc_links = {}                # NPC id -> links in its winning record
        self.land_edges = {}               # exterior grid -> (load index, plugin, west/east/south/north heights)
        self.models = defaultdict(list)    # (tag, id lower) -> [(load index, plugin, {(sub, kind): file}, deleted, id)]
        self.ini_path = None               # Morrowind.ini, for its font and sky texture settings
        self.subtypes = {}                 # (tag, id lower) -> subtype (clothing/armour/weapon/body part kind)
        self.generated = []                # (path under Data Files, why[, source]): files --fix puts in Data Files
        self.vortex = None                 # VortexRepo: undeployed files in Vortex mod folders
        self.missing_by_plugin = defaultdict(int)   # plugin -> files it needs that exist nowhere
        self.missing_files = []            # (path under Data Files, why, plugin): needed, exist nowhere, no stand-in
        self.lev_win = {}                  # (LEVI|LEVC, id lower) -> (plugin, id, [entry ids]) of the winning list
        self.obj_used_at = defaultdict(set)  # object id lower -> load indexes of plugins that place/hold/list it
        self.assets = None                 # ModelAssets, when model files are checked

    # ---- per-plugin loading ------------------------------------------------

    def load_plugin(self, path, name):
        r = self.r
        self.paths[name.lower()] = path
        try:
            data = read_plugin_bytes(path)
        except OSError as e:
            r.add("ERROR", name, "", "", f"could not read file: {e}")
            return
        self.file_sha[name.lower()] = content_id(data)

        n_records = 0
        current = None          # Topic currently receiving INFOs
        seen_by_topic = defaultdict(dict)   # topic key -> {info id: offset} in this file, over all its DIAL blocks
        first = True
        try:
            for off, tag, flags, body in iter_records(data):
                if first:
                    first = False
                    if tag != "TES3":
                        r.add("ERROR", name, "", "", "file does not start with a TES3 header; not a Morrowind plugin")
                        return
                    self._check_header(body, name)
                    continue
                n_records += 1
                if self.trace:
                    self._trace_record(name, tag, flags, body)

                if tag == "DIAL":
                    current = self._load_dial(body, flags, name, off)
                elif tag == "INFO":
                    self._load_info(body, flags, name, off, current,
                                    seen_by_topic[current.key] if current is not None else {})
                elif tag == "CELL":
                    current = None
                    self._load_cell(body, name, off, flags)
                elif tag == "PGRD":
                    current = None
                    self._check_pathgrid(body, flags, name, off)
                else:
                    current = None
                    self._load_other(tag, body, flags, name)
        except FormatError as e:
            r.add("ERROR", name, current.name if current else "", "", f"corrupt data, stopped reading file: {e}")
            self.unfixable.setdefault(name.lower(), "the file is corrupt or truncated")
        else:
            self.real_count[name] = n_records
        self.missing_placed += [x for x in self.pending_placed if x[4].lower() not in self.all_ids]
        self.pending_placed = []
        self.loaded.append(name.lower())

    def _check_header(self, body, name):
        r = self.r
        master_name = None
        for sname, sdata in iter_subs(body):
            if sname == "MAST":
                master_name = cstr(sdata)
                self.masters.setdefault(name.lower(), []).append(master_name)
                if master_name.lower() not in self.loaded:
                    r.add("ERROR", name, "", "", f"requires master '{master_name}', which is not loaded before it")
                    self.unfixable.setdefault(name.lower(), f"its master '{master_name}' is missing, so its references can't be judged")
            elif sname == "DATA" and master_name:
                expected = struct.unpack_from("<Q", sdata)[0] if len(sdata) >= 8 else None
                actual = self.file_sizes.get(master_name.lower())
                if expected is not None and actual is not None and expected != actual:
                    self.size_mismatch.append((name, master_name, expected, actual))
                master_name = None
            elif sname == "HEDR" and len(sdata) >= 300:
                self.hedr_count[name] = struct.unpack_from("<I", sdata, 296)[0]

    def _load_other(self, tag, body, flags, name=""):
        deleted = has_sub(body, b"DELE") or bool(flags & 0x20)
        if tag == "LAND":
            coords = first_sub(body, b"INTV")
            if coords is not None and len(coords) == 8:
                grid = struct.unpack("<ii", coords)
                heights = None if deleted else land_heights(first_sub(body, b"VHGT"))
                if heights and math.isfinite(heights[0]):
                    edges = array("d", heights[::65] + heights[64::65] + heights[:65] + heights[-65:])
                    self.land_edges[grid] = (len(self.loaded), name, edges)
                else:
                    self.land_edges.pop(grid, None)
            return
        if tag in ("LEVC", "LEVI") and multipatch_source(name):
            nm = first_sub(body, b"NAME")
            if nm is not None:
                self.levlists.setdefault((tag, cstr(nm).lower()), []).append((name, body, deleted))
        if tag == "GMST":
            nm = first_sub(body, b"NAME")
            if nm is not None and cstr(nm).lower() == "sdefaultcellname":
                sv = first_sub(body, b"STRV")
                if sv:
                    self.cell_names.add(cstr(sv).lower())
            return
        if tag == "LTEX":                   # landscape textures: only their file is of interest
            nm = first_sub(body, b"NAME")
            dt = first_sub(body, b"DATA")
            if nm is not None:
                fields = {("DATA", "texture"): cstr(dt).strip()} if dt is not None and cstr(dt).strip() else {}
                self.models[("LTEX", cstr(nm).lower())].append((len(self.loaded), name, fields, deleted, cstr(nm)))
            return
        if tag not in ID_TAGS:
            return
        if tag == "SCPT":   # script ID lives in the first 32 bytes of SCHD
            hd = first_sub(body, b"SCHD")
            nm = hd[:32] if hd is not None else None
        else:
            nm = first_sub(body, b"NAME")
        if nm is None:
            return
        rid = cstr(nm).lower()
        if tag in DANGLING_TAGS:
            self.dangling_win[(tag, rid)] = None if deleted else (name, cstr(nm), dangling_values(tag, body))
        if tag == "NPC_":
            if deleted:
                self.npc_links.pop(rid, None)
            else:
                links = [(sub, cstr(value)) for sub, value in iter_subs(body) if sub in self.NPC_LINKS]
                self.npc_links[rid] = (len(self.loaded), name, cstr(nm), links)
        if tag in SUBTYPE_AT and not deleted:
            sub, fmt, at = SUBTYPE_AT[tag]
            sd = first_sub(body, sub)
            if sd is not None and len(sd) >= at + struct.calcsize(fmt):
                self.subtypes[(tag, rid)] = struct.unpack_from(fmt, sd, at)[0]
        if tag in ASSET_SUBS:
            fields = {}
            for sub, kind in ASSET_SUBS[tag]:
                v = first_sub(body, sub.encode("ascii"))
                if v is not None and cstr(v).strip():
                    fields[(sub, kind)] = cstr(v).strip()
            self.models[(tag, rid)].append((len(self.loaded), name, fields, deleted, cstr(nm)))
        if tag in ("LEVI", "LEVC"):
            if deleted:
                self.lev_win.pop((tag, rid), None)
            else:
                self.lev_win[(tag, rid)] = (name, cstr(nm), [cstr(d) for s, d in iter_subs(body) if s in ("INAM", "CNAM")])
        if not deleted and tag in ("CONT", "NPC_", "CREA", "LEVI", "LEVC"):
            for sname, sdata in iter_subs(body):
                if sname == "NPCO" and len(sdata) >= 36:
                    self.obj_used_at[cstr(sdata[4:36]).lower()].add(len(self.loaded))
                elif sname in ("INAM", "CNAM") and tag in ("LEVI", "LEVC"):
                    self.obj_used_at[cstr(sdata).lower()].add(len(self.loaded))
        if tag in REF_TAGS:
            self.obj_refs[rid].append((name, tag, cstr(nm), None if deleted else record_refs(tag, body)))
        self.obj_events.setdefault(rid, []).append((len(self.loaded), name, tag, deleted))
        if deleted:
            self.ids[tag].discard(rid)
            # the id may still be a live record of another type (a deleted STAT, a MISC key of the same id)
            other = next((t for t, live in self.ids.items() if rid in live), None)
            if other:
                self.all_ids[rid] = other
            else:
                self.all_ids.pop(rid, None)
            if tag in ACTOR_TAGS:
                self.actor_script.pop(rid, None)
            elif tag == "SCPT":
                self.script_locals.pop(rid, None)
            if rid in self.defined_by_obj:
                self.deleted_by_obj[rid] = name
            return
        self.ids[tag].add(rid)
        if tag == "MISC" and rid == "gold_001":
            self.gold_template = body
        self.defined_by_obj.setdefault(rid, name)
        self.first_def_at.setdefault(rid, (len(self.loaded), name))
        self.last_def_obj[rid] = (name, tag)
        self.deleted_by_obj.pop(rid, None)
        self.all_ids[rid] = tag
        if tag == "NPC_":
            self.npc_class[rid] = cstr(first_sub(body, b"CNAM") or b"").lower()
            self.npc_name[rid] = cstr(first_sub(body, b"FNAM") or b"").lower()
        if tag == "REGN":
            fn = first_sub(body, b"FNAM")
            if fn:
                self.region_names.add(cstr(fn).lower())
                self.region_at.setdefault(cstr(fn).lower(), len(self.loaded))
        elif tag in ACTOR_TAGS:
            sc = first_sub(body, b"SCRI")
            if sc is not None:
                self.actor_script[rid] = cstr(sc).lower()
            else:
                self.actor_script.pop(rid, None)
        elif tag == "SCPT":
            names = set()
            for sname, sdata in iter_subs(body):
                if sname == "SCVR":
                    names.update(n.lower() for n in sdata.decode(ENC, MW_ERRORS).split("\0") if n)
                elif sname == "SCTX" and not names:
                    for m in re.finditer(r"^\s*(?:short|long|float)\s+(\w+)", sdata.decode(ENC, MW_ERRORS), re.I | re.M):
                        names.add(m.group(1).lower())
            self.script_locals[rid] = names
            tx = first_sub(body, b"SCTX")
            self.script_src[rid] = (name, cstr(nm), tx.decode(ENC, MW_ERRORS) if tx else "")
            self.script_at[rid] = len(self.loaded)

    def _load_cell(self, body, name, off, flags=0):
        key, label = cell_key(body)
        nm = first_sub(body, b"NAME")
        if nm is not None and cstr(nm):
            self.cell_names.add(cstr(nm).lower())
        if key is None:
            return
        self._check_cell_region(body, name, key, label)
        self._check_cell_name(body, name, key)
        # one pass: count the references, note door destinations (interior cell names), and split the cell
        # into reference blocks: FRMR value, object id, deleted?
        nrefs = 0
        cell_deleted = bool(flags & 0x20)
        in_header = True
        blocks, cur, temporary = [], None, False
        for sname, sdata in iter_subs(body):
            if sname in ("FRMR", "MVRF", "NAM0"):
                in_header = False
            elif sname == "DELE" and in_header:
                cell_deleted = True
            if sname == "FRMR":
                nrefs += 1
                if len(sdata) >= 4:
                    cur = [struct.unpack_from("<I", sdata)[0], "", False, temporary, None, "", "", "", [], False]
                    blocks.append(cur)
                    continue
            elif sname == "DNAM" and nrefs:
                self.door_dest[cstr(sdata).lower()].add(name)
            if sname == "NAM0":
                cur, temporary = None, True
            elif sname == "MVRF":
                cur = None
            elif cur is not None:
                if sname == "NAME" and not cur[1]:
                    cur[1] = cstr(sdata)
                elif sname == "DELE":
                    cur[2] = True
                elif sname == "DATA" and cur[4] is None and len(sdata) >= 12:
                    cur[4] = sdata                    # decoded only if the reference needs re-matching
                elif sname == "ANAM":
                    cur[5] = cstr(sdata).lower()      # owner (an NPC)
                    cur[8].append((sname, cstr(sdata)))
                elif sname == "CNAM":
                    cur[6] = cstr(sdata).lower()      # owner (a faction)
                    cur[8].append((sname, cstr(sdata)))
                elif sname in ("KNAM", "TNAM", "XSOL"):
                    cur[8].append((sname, cstr(sdata)))
                elif sname == "DNAM":
                    cur[7] = cstr(sdata)              # a door's destination (an interior), exact: cell keys keep
                    # the name as written, trailing spaces too, and so does the engine ("Impenni " leads to "Impenni ")
                elif sname == "DODT":
                    cur[9] = len(sdata) == 24
        self.cell_records[key] = (name, cell_deleted)
        if key[0] == "i" and not is_our_patch(name):
            previous = self.authored_cells.get(key)
            if not cell_deleted or previous is None or not previous[1]:
                self.authored_cells[key] = (name, cell_deleted)
        if multipatch_source(name, cells=True):
            self._track_multipatch_cell(body, name, key, deleted=cell_deleted)
        self.cell_loads.append((len(self.loaded), name, key, cstr(nm or b"").strip(), nrefs))
        masters = self.masters.get(name.lower(), [])
        for v, obj, deleted, temp, pos, owner, faction, dest, fields, teleport in blocks:
            k = v >> 24
            o = obj.lower()
            ref = (name.lower() if k == 0 else (masters[k - 1].lower() if k <= len(masters) else None), v & 0xFFFFFF)
            if ref[0] is None:                # kept out of resolution, but not silently
                shown = (label or "").strip() or str(key[1])
                self.r.add("WARN", name, "", "",
                           f"cell '{shown}': reference {v & 0xFFFFFF} ({obj or 'no object'}) names master index "
                           f"{k}, but this plugin lists {len(masters)} master(s); the reference is ignored")
            if ref[0] is not None:            # the last version of each reference (for _check_dangling_refs)
                self.ref_last[ref] = None if (deleted or cell_deleted) else (name, off, key, label, v, obj, fields)
            if ref[0] is not None:            # the last plugin to place, edit or delete a reference decides
                if not deleted and not cell_deleted and dest and teleport:
                    previous = self.teleport_doors.get(ref)
                    changed_by = previous[5] if previous and previous[4].lower() == dest.lower() else name
                    self.teleport_doors[ref] = (name, key, label, obj, dest, changed_by)
                else:
                    self.teleport_doors.pop(ref, None)
                if deleted:
                    self.owned.pop((key, ref), None)
                    self.npc_at.pop((key, ref), None)
                else:
                    if ref[0] == name.lower() and ref[0] in OFFICIAL_MASTERS:
                        self.vanilla_owner[(key, ref)] = owner
                    if owner or faction:
                        self.owned[(key, ref)] = (name, label, o, owner, faction, dest)
                    else:
                        self.owned.pop((key, ref), None)
                    if self.all_ids.get(o) == "NPC_":
                        self.npc_at[(key, ref)] = o
            if not deleted and o and o not in self.all_ids:
                self.pending_placed.append((name, off, label, v, obj))
            if not deleted:
                self.ref_id_fields += [(name, off, label, v, field, value)
                                       for field, value in fields if value]
            if not deleted and o:
                self.obj_used_at[o].add(len(self.loaded))
                self.first_placed_at.setdefault(o, (len(self.loaded), name))
                if not temp:                           # scripts can only act on a persistent copy
                    self.first_persist_at.setdefault(o, (len(self.loaded), name))
            if k == 0:
                if not deleted:
                    self.placed[o] += 1                   # a new placed copy
                continue
            if k > len(masters):
                continue
            self.ref_mods.append((name, off, key, label, v, obj, temp, pos, deleted))   # FRMR high byte = master
            rkey = (masters[k - 1].lower(), key, v & 0xFFFFFF)
            if deleted and rkey not in self.ref_gone:
                self.ref_gone.add(rkey)
                self.placed[o] -= 1
                self.unplaced_by[o] = name
            elif not deleted and rkey in self.ref_gone:   # a later plugin restores it
                self.ref_gone.discard(rkey)
                self.placed[o] += 1

    # functions whose first argument is an object ID (a quoted or bare name)
    OBJ_FUNCS = ("additem", "removeitem", "getitemcount", "equip", "hasitemequipped", "placeatpc",
                 "placeatme", "placeitem", "placeitemcell", "getdeadcount", "drop", "getdistance",
                 "startcombat", "aifollow", "aiescort", "aiactivate", "getdetected", "getlos",
                 "getlineofsight", "getcurrentaipackage", "addsoulgem", "dropsoulgem", "position")
    RE_ARROW = re.compile(r'(?:"([^"]+)"|\b([A-Za-z0-9_][\w\-\.\']*))\s*->')
    RE_OBJARG = re.compile(r'\b(' + "|".join(OBJ_FUNCS) + r')\b[\s,]*(?:"([^"]+)"|([A-Za-z_][\w\-\.\']*))', re.I)

    def _check_cell_name(self, body, name, key):
        """Track each cell's name through the load order (see _check_script_cells)."""
        raw = cstr(first_sub(body, b"NAME") or b"")
        self.cell_name_hist.setdefault(key, []).append((name, raw))
        self.cell_name_at.setdefault(key, []).append((len(self.loaded), name, raw.strip()))
        self.cell_final[key] = raw.strip()

    def _lost_cell_names(self):
        """Exterior cells whose winning record has lost a name an earlier plugin gave them: a blank name
        (or only spaces) after 'Caldera' or 'Caldera Priory', or any rename away from a master's (.esm)
        name. name lower -> [(key, winner, giver, name, raw)]. Only names something uses get fixed."""
        lost = defaultdict(list)
        for key, hist in self.cell_name_hist.items():
            if key[0] != "e" or not hist:
                continue
            final = hist[-1][1].strip()
            # a master (.esm) named this cell: its name wins over any later plugin's rename or blank
            esm = next(((p, n.strip()) for p, n in reversed(hist) if n.strip() and p.lower().endswith(".esm")), None)
            if esm and final.lower() != esm[1].lower():
                lost[esm[1].lower()].append((key, hist[-1][0], esm[0], esm[1], hist[-1][1]))
                continue
            if final:
                continue
            prev = next(((p, n) for p, n in reversed(hist) if n.strip()), None)
            if prev:
                lost[prev[1].strip().lower()].append((key, hist[-1][0], prev[0], prev[1].strip(), hist[-1][1]))
        return lost

    def _restore_cell_name(self, entries, why, done, sev="ERROR"):
        """Give each (key, winner) its name back in the winner's own record. why: what looks for the name,
        or None for a blank name nothing in particular uses (still a bug: see _restore_blanked_cells)."""
        for key, winner, giver, cname, raw in entries:
            if (key, winner.lower()) in done:
                continue
            done.add((key, winner.lower()))
            x, y = key[1], key[2]
            if why is None:
                what = "is only spaces" if raw else "is empty"
                msg = (f"cell ({x}, {y}): its name {what}, which erases '{cname}' (from {giver}); a plugin "
                       f"has no reason to blank a cell's name (the Construction Set saves the cell as its own "
                       f"masters have it), and it breaks dialogue and scripts that look for '{cname}'")
            elif raw.strip():
                msg = (f"cell ({x}, {y}): renamed '{raw.strip()}', but {giver} calls it '{cname}' and "
                       f"{why} looks for '{cname}'")
            else:
                what = "is only spaces" if raw else "is empty"
                msg = (f"cell ({x}, {y}): its name {what}, which renames '{cname}' (from {giver}) to nothing, "
                       f"and {why} looks for '{cname}'")
            self.r.add(sev, winner, "", "", msg)
            self.item_fixes.append({"plugin": winner, "tag": "CELL", "id": f"({x}, {y})", "key": key,
                                    "set": {"NAME": cname}, "npco": set(), "head_only": True,
                                    "review": why is None or bool(raw.strip()),
                                    "msgs": [(msg, f"name it '{cname}' again, as {giver} does")]})

    def _check_script_cells(self):
        """Cell names scripts ask for (GetPCCell, PositionCell, PlaceItemCell, AI...Cell, COC) and dialogue
        cell filters, checked against the names cells end up with. A name that a later plugin erased
        (Tamrielic Treasures saving Caldera as 33 spaces) stops the game with "Unable to find cell id":
        that cell gets its name back. Script names must match a cell exactly; dialogue filters match
        any cell whose name starts with them."""
        final = {v.lower() for v in self.cell_final.values() if v} | set(self.region_names) | {"wilderness"}
        ever = {c.strip() for c in self.cell_names if c.strip()}
        lost = self._lost_cell_names()
        done = self.restored_cells
        self.script_cells = set()
        pat = re.compile(r'\b(GetPCCell|PositionCell|PlaceItemCell|AIFollowCell|AIEscortCell|CenterOnCell|COC)\b'
                         r'[^"\n;]*"([^"\n]+)"', re.I)
        for sid, (plugin, sname, text) in self.script_src.items():
            seen = set()
            for line in text.splitlines():
                code = line.split(";", 1)[0]
                for m in pat.finditer(code):
                    cell = m.group(2).strip()
                    if m.group(1).lower() == "placeitemcell":     # PlaceItemCell "obj" "cell" ...
                        m2 = re.match(r'\s*,?\s*"([^"\n]+)"', code[m.end():])
                        if not m2:
                            continue
                        cell = m2.group(1).strip()
                    low = cell.lower()
                    if low:
                        self.script_cells.add(low)
                    if not low or low in seen or low in final:
                        continue
                    seen.add(low)
                    if low in lost:
                        self._restore_cell_name(lost[low], f"script {sname} ({plugin})", done)
                    elif low in ever:
                        self.r.add("WARN", plugin, f"script {sname}", "",
                                   f"{m.group(1)} names cell '{cell}', but a later plugin renamed that cell; "
                                   f"the game stops with 'Unable to find cell id' when this runs")
                    else:
                        self.r.add("INFO", plugin, f"script {sname}", "",
                                   f"{m.group(1)} names cell '{cell}', which no plugin has (often unused "
                                   f"or test code; the game errors only if that line runs)")
        if lost:
            ordered, known = sorted(final), {}     # "some name starts with c": a binary search, once per filter
            for t in self.topics.values():
                for info in t.infos.values():
                    c = (info.cell or "").strip().lower()
                    if not c or info.deleted:
                        continue
                    hit = known.get(c)
                    if hit is None:
                        i = bisect.bisect_left(ordered, c)
                        hit = known[c] = i < len(ordered) and ordered[i].startswith(c)
                    if hit:
                        continue
                    hits = [n for n in lost if n.startswith(c)]
                    for n in hits:
                        self._restore_cell_name(lost[n], f"dialogue in {info.source} ({t.name})", done)

    def _merged_from(self, plugin, iid):
        """The input plugin a merged plugin's dialogue response came from (read from the inputs, which stay
        on disk while merged), or None if `plugin` isn't a merge or the response isn't found."""
        low = plugin.lower()
        if low not in self.merge_inputs or not iid:
            return None
        if low not in self._info_input:
            m = self._info_input[low] = {}
            for name, path in self.merge_inputs[low]:
                try:
                    data = read_plugin_bytes(path) if path else b""
                except (OSError, FormatError):
                    continue
                for _off, tag, _fl, body in iter_records(data):
                    if tag == "INFO":
                        m[cstr(first_sub(body, b"INAM") or b"").lower()] = name
        return self._info_input[low].get(iid.lower())

    @staticmethod
    def _may_restore(plugin):
        """A plugin whose blank cell names --fix writes back: an .esp mod (never a master, nor our own patches,
        which are rebuilt from the fixed plugins)."""
        return plugin.lower().endswith(".esp") and not is_our_patch(plugin)

    def _restore_blanked_cells(self):
        """A plugin that saves an exterior cell with a blank name (or only spaces) after an earlier plugin named
        it is a bug: exterior cells are found by grid position, so the name is only a label, and blanking it is
        never intended; the Construction Set just saved the cell as the plugin's own masters had it (ST Alchemy
        Replacer blanks 'Fatleg's Camp', which OAAB Brother Junipers Twin Lamps names). The game still checks
        dialogue cell filters and script cell names against it, so every later plugin loses the name. Fix: the
        blanking .esp gets the name back in its own record, whatever loads around it."""
        for key, hist in self.cell_name_hist.items():
            if key[0] != "e":
                continue
            named = None                           # (plugin, name) of the latest plugin naming the cell
            for plugin, raw in hist:
                if raw.strip():
                    named = (plugin, raw.strip())
                elif named and self._may_restore(plugin):
                    self._restore_cell_name([(key, plugin, named[0], named[1], raw)], None,
                                            self.restored_cells, sev="WARN")

    def _check_load_time_cells(self):
        """The game checks each dialogue response's cell filter as its plugin loads, against the cells that
        exist at that moment, and needs a cell with exactly that name ("Gorne, Temple" doesn't count for
        "Gorne"). A cell an .esm names can be renamed or blanked by a plugin that loads earlier (Legend of
        Chemua blanking TR's 'Gorne') and named again by one that loads later, so the final names look
        fine while the game still warns "Cell 'Gorne' not found for dialogue type Greeting".
        Fix: the plugin that took a master's (.esm) name away gets that name back in its version of the
        cell (the .esm name wins). A name that only an .esp gave, or that a plugin loading later adds,
        is reported with the load order that would work."""
        by_name = defaultdict(set)                 # lowercase name -> cell keys that ever had it
        for key, hist in self.cell_name_at.items():
            for _i, _p, n in hist:
                if n:
                    by_name[n.lower()].add(key)
        default = {c for c in self.cell_names if c == "wilderness"}
        reported = set()
        for idx, plugin, topic, iid, cell in self.info_cells:
            c = cell.strip().lower()
            if not c or c in default or c not in by_name:
                continue                           # never a cell name: the filter check reports it
            if self.region_at.get(c, 1 << 30) <= idx:
                continue                           # a region with exactly that name also satisfies the game
            ok, clobbered, later = False, [], []
            for key in by_name[c]:
                hist = self.cell_name_at[key]
                before = [h for h in hist if h[0] <= idx]
                if before and before[-1][2].lower() == c:
                    ok = True
                    break
                gave = [h for h in before if h[2].lower() == c]
                if gave:
                    clobbered.append((key, gave[-1], before[-1], hist))
                else:
                    first = next(h for h in hist if h[2].lower() == c)
                    later.append((key, first))
            if ok or (plugin.lower(), c) in reported:
                continue
            reported.add((plugin.lower(), c))
            self.script_cells.add(c)                   # keep the Multipatch from renaming it again
            why = f"dialogue in {plugin} ({topic}), which loads after it,"
            fixed = False
            for key, gave, took, hist in clobbered:
                esm = next((h for h in reversed(hist) if h[0] <= gave[0] and h[2].lower() == c
                            and h[1].lower().endswith(".esm")), None)
                if esm and took[1].lower() != esm[1].lower():
                    raw = took[2]
                    self._restore_cell_name([(key, took[1], esm[1], esm[2], raw)], why, self.restored_cells)
                    fixed = True
                elif not took[2] and self._may_restore(took[1]):
                    self._restore_cell_name([(key, took[1], gave[1], gave[2], "")], why, self.restored_cells)
                    fixed = True
            if fixed:
                continue
            if clobbered:
                key, gave, took, hist = clobbered[0]
                back = next((h for h in hist if h[0] > idx and h[2].lower() == c), None)
                what = f"renamed it '{took[2]}'" if took[2] else "blanked its name"
                src = self._merged_from(plugin, iid)
                if src:
                    hint = (f"it comes from {src}, merged into {plugin}: add {src} to "
                            f"{os.path.basename(AUTO_MERGE_BLACKLIST)} and run --auto-merge again")
                else:
                    hint = (f"load it before {took[1]}" + (f" or after {back[1]}, which names it again" if back else ""))
                self.r.add("ERROR", plugin, topic, iid,
                           f"cell filter '{cell}' is not found when this plugin loads: {gave[1]} names the cell, "
                           f"but {took[1]} {what} first (the game warns \"Cell '{cell}' not found\"); {hint}")
            elif later:
                key, first = later[0]
                src = self._merged_from(plugin, iid)
                if plugin.lower().endswith(".esm") and not first[1].lower().endswith(".esm"):
                    hint = "an .esm always loads before every .esp, so the game warns about this at every start (harmless otherwise)"
                    sev = "INFO"
                elif src:
                    hint, sev = (f"it comes from {src}, merged into {plugin}: add {src} to "
                                 f"{os.path.basename(AUTO_MERGE_BLACKLIST)} and run --auto-merge again"), "ERROR"
                else:
                    hint, sev = f"load {plugin} after {first[1]}", "ERROR"
                self.r.add(sev, plugin, topic, iid,
                           f"cell filter '{cell}' is not found when this plugin loads: the first plugin to "
                           f"have that cell is {first[1]}, which loads after it; {hint}")

    def _check_cell_kind_clash(self):
        """An interior and an exterior cell can't share a name: when the second of them loads the game
        says "Interior Cell 'Akuband' trying to become Exterior Cell (23, -22)!". Usually a plugin made for
        an older Tamriel Rebuilt still carries an interior TR has since turned into (or renamed after) a
        town. Fix: remove the plugin's interior record when nothing is lost by it: it holds no objects
        (only lighting or settings for an interior that no longer exists), or no door or script leads
        to it. Names this run gives back to exterior cells are taken into account."""
        pending = {}                               # (key, plugin lower) -> name a fix gives it
        for fx in self.item_fixes:
            if fx.get("tag") == "CELL" and fx.get("key") and fx["key"][0] == "e" and fx["set"].get("NAME"):
                pending[(fx["key"], fx["plugin"].lower())] = fx["set"]["NAME"]
        ext_hist = {}
        for key, hist in self.cell_name_at.items():
            if key[0] == "e":
                ext_hist[key] = [(i, p, pending.get((key, p.lower()), n)) for i, p, n in hist]
        by_name = defaultdict(set)
        for key, hist in ext_hist.items():
            for _i, _p, n in hist:
                if n:
                    by_name[n.lower()].add(key)

        def ext_at(n, idx):
            for key in by_name.get(n, ()):
                before = [h for h in ext_hist[key] if h[0] <= idx]
                if before and before[-1][2].lower() == n:
                    return key, before[-1][1]
            return None

        done = set()
        for idx, plugin, key, nm, nrefs in self.cell_loads:
            n = nm.lower()
            if not n:
                continue
            # only an interior record loading while an exterior has its name trips the game; an exterior
            # named after an interior that loaded earlier (Guarded Dungeon Entrances naming (13, -32)
            # 'Ald Volos') loads quietly
            if key[0] != "i":
                continue
            ext = ext_at(n, idx)
            clash_int = [(idx, plugin, nrefs, nm)] if ext else []
            for i_idx, i_plugin, i_refs, i_nm in clash_int:
                if (i_plugin.lower(), n) in done:
                    continue
                done.add((i_plugin.lower(), n))
                ext_key, ext_plugin = ext
                x, y = ext_key[1], ext_key[2]
                msg = (f"Interior Cell '{i_nm}' trying to become Exterior Cell ({x}, {y}): this plugin has an "
                       f"interior named like that exterior cell")
                reach = sorted(self.door_dest.get(n, ())) + (["a script"] if n in self.script_cells else [])
                if not i_plugin.lower().endswith(FIXABLE_EXT) or is_our_patch(i_plugin):
                    self.r.add("ERROR", i_plugin, "", "", msg + " (in a master; not changed)",
                               related_plugins=(ext_plugin,))
                    continue
                if i_refs and reach:
                    self.r.add("ERROR", i_plugin, "", "", msg + f"; its {i_refs} object(s) are reached from "
                               f"{', '.join(reach[:3])}, so it isn't removed automatically: rename it in the "
                               f"Construction Set (and the doors that lead to it)", related_plugins=(ext_plugin,))
                    continue
                if i_refs:
                    action = (f"remove the interior record and its {i_refs} object(s): no door or script "
                              f"leads there, so nothing in the game can reach them")
                else:
                    action = ("remove the interior record: it holds no objects, only lighting or settings for "
                              "an interior that no longer exists by that name")
                self.r.add("ERROR", i_plugin, "", "", msg, related_plugins=(ext_plugin,))
                if any(f.get("drop_record") and f.get("key") == ("i", n) and f["plugin"] == i_plugin
                       for f in self.item_fixes):
                    continue
                self.item_fixes.append({"plugin": i_plugin, "tag": "CELL", "id": i_nm, "key": ("i", n),
                                        "set": {}, "npco": set(), "drop_record": True,
                                        "msgs": [(msg, action)]})

    def _check_models(self):
        """Files records name (models and their textures, inventory icons, sound files, landscape and
        birthsign textures), checked across every plugin's version of the record:
          - a broken version that a later plugin replaces with a working one is never used by the game;
            --fix removes it from its plugin, unless something placed or listed between the two needs
            the object defined (then it would be missing there). Landscape textures are only reported.
          - a broken winning version is reported (with the earlier plugin that has a working one)."""
        A = self.assets
        r = self.r

        def problems(fields):
            return [p for p in (A.field_problem(k, v) for (_s, k), v in sorted(fields.items())) if p]

        for (tag, rid), vers in self.models.items():
            if not vers or vers[-1][3]:
                continue
            win = vers[-1]
            wprobs = problems(win[2])
            if wprobs:
                used = tag in ASSET_ALWAYS_USED or self.placed.get(rid, 0) > 0 or rid in self.obj_used_at
                ph_model = any(k == "mesh" and A.placeholder(v) for (_s, k), v in win[2].items())
                if not used and ph_model:
                    # model still the editor's "Add World Art": nothing places or lists it. A script that names
                    # it (or acts on it) keeps it, as a coin; otherwise --fix (clean) removes the record.
                    scripted = rid in self.arrow_targets or any(
                        rid in text.lower() for _p, _n, text in self.script_src.values())
                    msg = f"{tag} '{win[4]}': model not set (still the editor's placeholder)"
                    if scripted:
                        self.r.add("WARN", win[1], "", win[4], msg + "; a script names it: --fix makes it a coin")
                        self.item_fixes.append({"plugin": win[1], "tag": tag, "id": win[4], "npco": set(),
                                                "set": {s_: PLACEHOLDER_COIN for (s_, k), v in win[2].items()
                                                        if k == "mesh" and A.placeholder(v)},
                                                "msgs": [(msg, f"give it the coin model {PLACEHOLDER_COIN}")]})
                    elif win[1].lower().endswith(FIXABLE_EXT) and not is_our_patch(win[1]):
                        self.r.add("WARN", win[1], "", win[4], msg + "; nothing uses it: --fix removes it")
                        if not any(f.get("drop_record") and f["plugin"] == win[1] and f["tag"] == tag
                                   and f["id"].lower() == rid for f in self.item_fixes):
                            self.item_fixes.append({"plugin": win[1], "tag": tag, "id": win[4], "set": {},
                                                    "npco": set(), "drop_record": True,
                                                    "msgs": [(msg, "remove the unfinished, unused object")]})
                    elif not is_our_patch(win[1]):
                        # in a master: the ESM patch deletes it (rebuilt every --fix, so a mod that starts
                        # using it later simply keeps it)
                        self.r.add("WARN", win[1], "", win[4], msg + f"; nothing uses it: --fix deletes it in "
                                                                     f"{PATCH_NAME}")
                        self.item_fixes.append({"plugin": win[1], "tag": tag, "id": win[4], "set": {},
                                                "npco": set(), "drop_record": True, "delete_in_patch": True,
                                                "msgs": [(msg, f"deleted in {PATCH_NAME} (unfinished, unused)")]})
                    continue
                if not used:
                    continue
                good = next((v for v in reversed(vers[:-1]) if not v[3] and v[2] and not problems(v[2])), None)
                hint = ""
                if good and good[1].lower().endswith(".esp") and win[1].lower().endswith(".esp"):
                    hint = f"; {good[1]} has a working version (or load it after {win[1]})"
                elif good:
                    hint = f"; {good[1]} has a working version"
                fatal = any(A.fatal(p) for p in wprobs)
                where = "" if tag in ASSET_ALWAYS_USED else "; it is placed or used in the game"
                msg = f"{tag} '{win[4]}': {'; '.join(wprobs)}{where}{hint}"
                if not fatal:
                    r.add("INFO", win[1], "", win[4], msg)
                    self._texture_stand_ins(win)
                    continue
                self._stand_in(tag, rid, win, msg)
                self._texture_stand_ins(win)
                continue
            for i, v in enumerate(vers[:-1]):
                idx, plugin, fields, deleted, oid = v
                if deleted or not plugin.lower().endswith(FIXABLE_EXT) or is_our_patch(plugin):
                    continue
                probs = problems(fields)
                if not probs:
                    continue
                later = next((w[1] for w in vers[i + 1:] if not w[3] and not problems(w[2])), win[1])
                msg = f"{tag} '{oid}': {'; '.join(probs)}, but {later} (loading later) replaces it with a working version"
                if tag in ASSET_UNREMOVABLE:
                    r.add("INFO", plugin, "", oid, msg + " (a landscape texture: left in place)")
                    continue
                nxt = vers[i + 1][0]
                earlier = any(not w[3] for w in vers[:i])
                users = sorted(u for u in self.obj_used_at.get(rid, ()) if idx <= u < nxt)
                if users and not earlier:
                    who = self.loaded[users[0]] if users[0] < len(self.loaded) else "?"
                    r.add("INFO", plugin, "", oid, msg + f"; kept, because {who} places or lists it before "
                                                         f"that version loads")
                    continue
                r.add("INFO", plugin, "", oid, msg + "; the overridden record is kept")
        self._check_script_assets()
        self._check_ini_assets()
        self._check_lua_orphans()
        self._check_big_textures()
        self._check_text_keys()
        try:
            self._deployed_mesh_textures()
        except Exception as e:                      # never let it stop the scan
            print(f"(texture check of every model failed: {e})", file=sys.stderr)
        ign = sorted(getattr(self.assets, "ignored_normals", ()))
        if ign and not MP.READ_ONLY:
            try:
                gd = os.path.dirname(os.path.abspath(getattr(self, "args_data_dir", ".")))
                with open(MP.state_path(gd, IGNORED_NORMALS_RECORD), "w", encoding="utf-8") as f:
                    f.write("; normal maps models name that don't exist: --fix puts a flat stand-in in place of "
                            "each (the game loads them; a missing one is a warning)\n")
                    for model, tex in ign:
                        f.write(f"{model}\tTextures\\{tex}\n")
            except OSError:
                pass
            self.r.add("INFO", "Data Files", "", "", f"{len(ign)} missing normal map(s) named by models; --fix "
                                                     f"puts a flat stand-in in place; listed in {IGNORED_NORMALS_RECORD}")
        try:
            asset_health_module().check(self, sys.modules[__name__])
        except Exception as e:                      # never let the extra checks stop the scan
            self.asset_health = []
            print(f"(asset health checks failed: {e})", file=sys.stderr)
        vortex_mods = []
        if self.vortex is not None:
            try:
                vortex_mods = os.listdir(self.vortex.root)
            except OSError:
                pass
        for plugin, n in sorted(self.missing_by_plugin.items()):
            guess = original_mod_guess(plugin)
            if not guess:
                continue
            near = [d for d in vortex_mods if guess.lower() in d.lower()][:3]
            self.r.add("WARN", plugin, "", "",
                       f"{n} file(s) this plugin uses exist nowhere. Its name suggests it is a patch or a newer "
                       f"version of another mod ('{guess}'): those files usually come with the original, so install "
                       f"it (or its Meshes/Textures/Sound folders)"
                       + (f"; Vortex has: {', '.join(near)}" if near else ""))

    def _check_leveled(self):
        """Leveled lists whose entries name objects that exist nowhere: the entries are dropped from the
        winning list (in the plugin, or through the ESM patch for a master)."""
        for (tag, rid), (plugin, oid, entries) in self.lev_win.items():
            gone = {e.lower() for e in entries if e and e.lower() not in self.all_ids}
            if not gone or is_our_patch(plugin):
                continue
            rename = {g: n for g in gone if (n := self.td_rename(g))}
            gone -= set(rename)
            if rename:                               # Tamriel Data renames: edited in place, as before
                msg = (f"{tag} '{oid}' lists {len(rename)} object(s) under names Tamriel Data has renamed: "
                       f"{', '.join(sorted(rename)[:4])}" + (" ..." if len(rename) > 4 else ""))
                self.r.add("ERROR", plugin, "", oid, msg, related_plugins=self._bug_sources(*rename))
                self.item_fixes.append({"plugin": plugin, "tag": tag, "id": oid, "set": {}, "npco": set(),
                                        "rename": rename, "msgs": [(msg, "use their current names")]})
            if gone:                                 # removals: the Multipatch, the mod is not changed
                msg = (f"{tag} '{oid}' lists {len(gone)} object(s) that exist nowhere: "
                       f"{', '.join(sorted(gone)[:4])}" + (" ..." if len(gone) > 4 else ""))
                self.r.add("ERROR", plugin, "", oid, msg, related_plugins=self._bug_sources(*gone))
                self.item_fixes.append({"plugin": plugin, "tag": tag, "id": oid, "set": {}, "npco": set(),
                                        "lev_drop": gone, "msgs": [(msg, "drop those entries from the list")],
                                        "dangling": True})

    def _mesh_owner(self, model):
        """The mod or BSA that actually ships this .nif, not the plugin that owns the record."""
        A = self.assets
        norm_m = A.norm(model)
        cache = self.__dict__.setdefault("_mesh_owner_cache", {})
        if norm_m in cache:
            return cache[norm_m]
        owner = None
        if norm_m in A.mesh_loose:
            full = A.mesh_loose[norm_m]
            rel = os.path.join("Meshes", norm_m)
            data_dir = full
            for _ in range(rel.replace("/", os.sep).count(os.sep) + 1):
                data_dir = os.path.dirname(data_dir)
            try:
                mod_dir, pl = asset_owner_folder(data_dir, rel)
            except Exception:
                mod_dir, pl = None, None
            if mod_dir:
                has_plugin = (pl and pl.lower().endswith((".esp", ".esm", ".omwaddon"))
                              and os.path.isfile(os.path.join(mod_dir, pl)))
                owner = (pl if has_plugin else os.path.basename(mod_dir),
                         None if has_plugin else mod_dir)
        elif norm_m in A.mesh_bsa:
            bsa_path = A.mesh_bsa[norm_m][0]
            bsa_name = os.path.basename(bsa_path)
            data_dir = os.path.dirname(bsa_path)
            try:
                mod_dir, pl = asset_owner_folder(data_dir, bsa_name)
            except Exception:
                mod_dir, pl = None, None
            if (mod_dir and pl and pl.lower().endswith((".esp", ".esm", ".omwaddon"))
                    and os.path.isfile(os.path.join(mod_dir, pl))):
                owner = (pl, None)
            elif mod_dir:
                owner = (os.path.basename(mod_dir), mod_dir)
            else:
                owner = (bsa_name, None)
        cache[norm_m] = owner
        return owner

    def _texture_stand_ins(self, win):
        """A used object's model exists but some of its textures don't: put the real texture in from an
        undeployed Vortex folder, or a small placeholder (the model then draws instead of failing)."""
        A = self.assets
        for (sub, kind), v in win[2].items():
            if kind != "mesh" or not A.mesh_exists(v):
                continue
            mesh_owner = self._mesh_owner(v)
            blamed, blamed_dir = mesh_owner if mesh_owner else (win[1], None)
            self._missing_texture_stand_ins(v, A.missing_textures(v), blamed, blamed_dir)

    def _missing_texture_stand_ins(self, v, missing, blamed, blamed_dir):
        """Stand-ins for the textures `missing` (paths under Textures, as model v names them): the file from
        .Orphaned or an undeployed Vortex folder, else a real texture of the same name in another Data Files
        folder, Vortex staging or a BSA, else a placeholder (a flat one for a normal map)."""
        A = self.assets
        for t in missing:
            rel_t = re.sub(r"^[\\/]+", "", t)
            dest_stem = os.path.splitext(rel_t)[0]
            orphan = A.find_orphaned("textures", rel_t, any_ext=True)
            if orphan:
                self.generated.append((os.path.join("Textures", dest_stem + os.path.splitext(orphan)[1]),
                                       f"model '{v}' ({blamed})", orphan, blamed, blamed_dir))
                continue
            hit = self.vortex.find("textures", rel_t, any_ext=True) if self.vortex is not None else None
            if hit:
                rel = os.path.join("Textures", dest_stem + os.path.splitext(hit[0])[1].lower())
                self.generated.append((rel, f"model '{v}' ({blamed}) from Vortex mod '{hit[1]}'",
                                       hit[0], blamed, blamed_dir))
                continue
            same = A.same_name_texture(rel_t)
            if same:
                ext = same[4] if isinstance(same, tuple) else same
                rel = os.path.join("Textures", dest_stem + os.path.splitext(ext)[1].lower())
                self.generated.append((rel, f"model '{v}' ({blamed})", same, blamed, blamed_dir))
                continue
            vhit = (self.vortex.find_same_name("textures", rel_t, any_ext=True)
                    if self.vortex is not None else None)
            if vhit:
                rel = os.path.join("Textures", dest_stem + os.path.splitext(vhit[0])[1].lower())
                self.generated.append((rel, f"model '{v}' ({blamed}) from Vortex mod '{vhit[1]}' (same name)",
                                       vhit[0], blamed, blamed_dir))
            else:
                self.generated.append((os.path.join("Textures", dest_stem + ".dds"),
                                       f"model '{v}' ({blamed})", None, blamed, blamed_dir))

    def _texture_found_by_game(self, t):
        """Whether the game finds texture t (a path under Textures, as a model names it): the path itself
        with any of .dds/.tga/.bmp, loose or in a BSA; else the same file name directly under Textures
        (what the game tries next: textures\\betcreat\\a_nm.dds is found as textures\\a_nm.dds, never in
        another subfolder)."""
        A = self.assets
        stem = os.path.splitext(t.replace("/", "\\").lower().strip("\\"))[0]
        return stem in A.tex_stems or stem.rpartition("\\")[2] in A.tex_stems

    def _deployed_mesh_textures(self):
        """--asset-check: every model the game can load, not only the ones records name (the x-prefixed twin a
        creature is drawn with, body parts, models scripts or other models pull in): each winning loose file
        under Meshes and each BSA copy. Every texture it names, in any slot (base, dark, detail, glow, and the
        normal / bump maps some authors name for engines that use them: the game still loads each one and
        warns "tex not found"), is looked up the way the game does (_texture_found_by_game); one that exists
        nowhere gets the usual stand-in (_missing_texture_stand_ins). Reported per mod."""
        A = self.assets
        def key(rel):                              # a stand-in's path without extension: .tga copies count too
            return os.path.splitext(rel.replace("/", "\\").lower())[0]
        have = {key(g[0]) for g in self.generated}
        by_owner = defaultdict(lambda: [set(), set()])            # owner -> [models, missing textures]
        ign = self.assets.__dict__.setdefault("ignored_normals", set())
        for m in sorted(set(A.mesh_loose) | set(A.mesh_bsa)):
            if not m.endswith(".nif"):
                continue
            try:
                names = A.texture_names(m)
            except Exception:                    # a damaged model: the model checks report it
                continue
            miss = []
            for t in names:
                rel_t = re.sub(r"^[\\/]+", "", t)
                if self._texture_found_by_game(rel_t):
                    continue
                gen = key("textures\\" + rel_t)
                if IGNORED_MAP_RE.search(os.path.splitext(rel_t)[0].replace("/", "\\").rpartition("\\")[2]):
                    ign.add(("Meshes\\" + m, rel_t))
                if gen in have:
                    continue
                have.add(gen)
                miss.append(rel_t)
            if not miss:
                continue
            owner = self._mesh_owner(m)
            blamed, blamed_dir = owner if owner else ("Data Files", None)
            by_owner[blamed][0].add(m)
            by_owner[blamed][1].update(miss)
            self._missing_texture_stand_ins("Meshes\\" + m, miss, blamed, blamed_dir)
        for blamed, (models, miss) in sorted(by_owner.items()):
            ex = sorted(models)[0]
            names = sorted(t.replace("/", "\\").rpartition("\\")[2] for t in miss)
            self.r.add("INFO", blamed, "", "",
                       f"{len(models)} model(s) it ships (e.g. Meshes\\{ex}) name {len(miss)} texture(s) that exist "
                       f"nowhere ({', '.join(names[:3])}{' ...' if len(names) > 3 else ''}); the game warns "
                       f"\"tex not found\" for each: --fix puts a stand-in in place (the file from a Vortex mod "
                       f"folder or a same-name texture in another folder, else a placeholder)")

    def _fallback_pool(self):
        """Working files by (record type, subtype, field), counted over the winning records."""
        if getattr(self, "_pool", None) is not None:
            return self._pool
        A = self.assets
        pool = defaultdict(Counter)
        for (tag, rid), vers in self.models.items():
            if not vers or vers[-1][3]:
                continue
            st = self.subtypes.get((tag, rid))
            vanilla = vers[0][1].lower() in ("morrowind.esm", "tribunal.esm", "bloodmoon.esm")
            for (sub, kind), v in vers[-1][2].items():
                if A.field_problem(kind, v) is None:
                    pool[(tag, st, sub)][v] += 1
                    pool[(tag, None, sub)][v] += 1
                    if vanilla:                            # the game's own objects make the plainest stand-ins
                        pool[(tag, st, sub, "vanilla")][v] += 1
        self._pool = pool
        return pool

    def _stand_in(self, tag, rid, win, msg):
        """A winning record names a file the game can't load: point it at a working one of the same
        kind (the closest name, else the most common), so the object still works. Statics and
        activators get the invisible editor marker; lights and NPCs simply lose the model; a sound
        record keeps its name and gets a silent file created there."""
        import difflib
        A = self.assets
        pool = self._fallback_pool()
        st = self.subtypes.get((tag, rid))
        new, notes = {}, []
        vers = self.models[(tag, rid)]
        for (sub, kind), v in win[2].items():
            prob = A.field_problem(kind, v)
            if not A.fatal(prob):
                continue
            real = not A.placeholder(v) and not (kind == "icon" and v.lower().endswith(".nif"))
            top0 = {"mesh": "meshes", "icon": "icons", "texture": "textures", "sound": "sound"}[kind]
            orphan = A.find_orphaned(top0, A.rel(v, top0), any_ext=kind != "mesh") if real else None
            # an icon file under an extension the game never tries for this name (x.tga for x.dds) is no fix
            exts = A.engine_exts(kind, v)
            if orphan and exts and os.path.splitext(orphan)[1].lower() not in exts:
                orphan = None
            if orphan:                                    # 0. moved away by the orphan isolator
                rel = os.path.join(top0.capitalize(), A.rel(v, top0))
                if kind != "mesh":
                    rel = os.path.splitext(rel)[0] + os.path.splitext(orphan)[1]
                self.generated.append((rel, f"{tag} '{win[4]}'", orphan, win[1]))
                notes.append("move it back from .Orphaned (TextureAudit's orphan isolator moved it)")
                continue
            twin = A.image_twin(kind, v) if real else None
            if twin:
                # 0b. the icon is there under another extension (x.dds named, only x.tga): the version an
                # earlier plugin gives (Tamriel_Data's .tga under a rebalance mod's .dds), else the same
                # path with the extension of the file that is there
                older = next((w for w in reversed(vers[:-1]) if not w[3] and w[2].get((sub, kind))
                              and A.field_problem(kind, w[2][(sub, kind)]) is None), None)
                if older:
                    new[sub] = older[2][(sub, kind)]
                    notes.append(f"use '{new[sub]}', the {A.KIND_NAMES[kind]} {older[1]} gives it")
                else:
                    new[sub] = os.path.splitext(v.strip())[0] + twin
                    notes.append(f"use '{new[sub]}', the file that is there under another extension")
                continue
            if real and self.vortex is not None:          # 1. the real file, never deployed
                top = {"mesh": "meshes", "icon": "icons", "texture": "textures", "sound": "sound"}[kind]
                hit = self.vortex.find(top, A.rel(v, top), any_ext=kind != "mesh")
                if hit and exts and os.path.splitext(hit[0])[1].lower() not in exts:
                    hit = None                            # copying x.tga in does nothing for an x.dds name
                if hit:
                    src_path, mod = hit
                    rel = os.path.join(top.capitalize(), A.rel(v, top))
                    if kind != "mesh" and os.path.splitext(src_path)[1].lower() != os.path.splitext(rel)[1].lower():
                        rel = os.path.splitext(rel)[0] + os.path.splitext(src_path)[1].lower()
                    self.generated.append((rel, f"{tag} '{win[4]}' from Vortex mod '{mod}'", src_path, win[1]))
                    notes.append(f"copy '{os.path.relpath(src_path, self.vortex.root)}' (in Vortex, never deployed) "
                                 f"into Data Files")
                    continue
            if kind == "mesh" and A.placeholder(v) and sub == "MODL" and tag not in ("NPC_", "LIGH"):
                new[sub] = PLACEHOLDER_COIN          # unfinished object that is placed or used: shown as a coin
                notes.append(f"give it the coin model {PLACEHOLDER_COIN} (its model was never set)")
                continue
            if real and kind in ("mesh", "icon"):
                # 2. a stand-in FILE at the exact path the record names; the plugin is not changed, so the
                # real file (a mod installed later) simply replaces it
                if kind == "icon":
                    rel = os.path.join("Icons", os.path.splitext(A.rel(v, "icons"))[0] + ".dds")
                    src, what = None, "a placeholder icon"
                elif v.lower().endswith(".nif"):
                    rel = os.path.join("Meshes", A.rel(v, "meshes"))
                    dummy = (DUMMY_MARKER_NIF if tag in ("STAT", "ACTI", "LIGH") else
                             DUMMY_ANIM_NIF if tag in ("NPC_", "CREA") and sub == "MODL" and tag == "NPC_" else DUMMY_NIF)
                    try:
                        src = dummy_path(dummy)
                    except OSError:
                        src = os.path.join(dummy_dir(), dummy)     # not there: no stand-in (checked below)
                    what = {DUMMY_MARKER_NIF: "the invisible editor marker", DUMMY_ANIM_NIF: "the default skeleton",
                            DUMMY_NIF: "a small coin"}[dummy]
                else:
                    rel = None
                if rel and (src is None or os.path.exists(src)):
                    self.generated.append((rel, f"{tag} '{win[4]}'", src, win[1]))
                    notes.append(f"put {what} at '{v}' (the record is left as it is)")
                    continue
            older = next((w for w in reversed(vers[:-1]) if not w[3] and w[2].get((sub, kind))
                          and A.field_problem(kind, w[2][(sub, kind)]) is None), None)
            if older:                                     # 2. what an earlier version of the record uses
                new[sub] = older[2][(sub, kind)]
                notes.append(f"use '{new[sub]}', the {A.KIND_NAMES[kind]} {older[1]} gives it")
                continue
            if real and kind != "icon":
                self.missing_by_plugin[win[1]] += 1
            if kind == "icon" and real:                   # 3. a dummy icon at the path the record names
                self.generated.append((os.path.join("Icons", os.path.splitext(A.rel(v, "icons"))[0] + ".dds"),
                                       f"{tag} '{win[4]}'", None, win[1]))
                notes.append(f"create a placeholder icon at '{v}'")
                continue
            if tag == "SOUN" and kind == "sound" and not A.placeholder(v):
                self.generated.append((os.path.join("Sound", A.rel(v, "sound")), f"sound record '{win[4]}'", None, win[1]))
                notes.append(f"create a silent '{v}'")
                continue
            if sub == "MODL" and tag in ("LIGH", "NPC_"):
                new[sub] = None
                notes.append("remove the model (a light works without one)" if tag == "LIGH"
                             else "remove the model (the NPC uses the default skeleton)")
                continue
            if sub == "MODL" and tag in ("STAT", "ACTI") and A.mesh_exists("EditorMarker.nif"):
                new[sub] = "EditorMarker.nif"
                notes.append("use the invisible editor marker as its model")
                continue
            cands = pool.get((tag, st, sub)) or pool.get((tag, None, sub))
            if not cands:
                if kind == "mesh" and real and v.lower().endswith(".nif"):   # a small coin at that path
                    self.generated.append((os.path.join("Meshes", A.rel(v, "meshes")), f"{tag} '{win[4]}'",
                                           None, win[1]))
                    notes.append(f"create a placeholder model (a small coin) at '{v}'")
                continue
            base = os.path.basename(v.replace("\\", "/")).lower()
            names = {os.path.basename(c.replace("\\", "/")).lower(): c for c in cands}
            close = difflib.get_close_matches(base, list(names), n=1, cutoff=0.6) if not A.placeholder(v) else []
            plain = pool.get((tag, st, sub, "vanilla"))
            pick = names[close[0]] if close else (plain or cands).most_common(1)[0][0]
            new[sub] = pick
            notes.append(f"use '{pick}' as its {A.KIND_NAMES[kind]}")
        if not new and not notes:
            self.r.add("WARN", win[1], "", win[4], msg + " (no stand-in of that kind found)")
            return
        self.r.add("ERROR", win[1], "", win[4], msg)
        if new:
            self.item_fixes.append({"plugin": win[1], "tag": tag, "id": win[4], "set": new, "npco": set(),
                                    "review": True, "msgs": [(msg, "; ".join(notes))]})

    SCRIPT_FILE_RE = re.compile(r'\b(StreamMusic|PlayBink|Say)\b\s*,?\s*"([^"\n]+)"', re.I)

    def _check_script_assets(self):
        """Files scripts play: StreamMusic (Music), Say (Sound), PlayBink (Video). Found only when the
        line runs, so a missing one is a WARN on the script; scripts are never changed."""
        kinds = {"streammusic": "music", "playbink": "video", "say": "sound"}
        for sid, (plugin, sname, text) in self.script_src.items():
            seen = set()
            for line in text.splitlines():
                code = line.split(";", 1)[0]
                for m in self.SCRIPT_FILE_RE.finditer(code):
                    kind = kinds[m.group(1).lower()]
                    path = m.group(2).strip()
                    if (kind, path.lower()) in seen:
                        continue
                    seen.add((kind, path.lower()))
                    prob = self.assets.field_problem(kind, path)
                    if not prob:
                        if kind == "sound" and SOUND_ROOTS:
                            bad = sound_file_problem(os.path.join("sound", path.strip().replace("/", os.sep)))
                            if bad:
                                self.r.add("ERROR", plugin, "", sname,
                                           f"script plays 'Sound\\{path}', which {bad}: the game can freeze or crash "
                                           f"when that line runs (scripts aren't changed: repair or replace the file)")
                        continue
                    if kind in ("sound", "music") and not self.assets.placeholder(path):
                        top = "Sound" if kind == "sound" else "Music"
                        rel = os.path.join(top, self.assets.rel(path, top.lower()))
                        hit = self.vortex.find(top.lower(), self.assets.rel(path, top.lower()), any_ext=True) \
                            if self.vortex is not None else None
                        if hit:
                            if os.path.splitext(hit[0])[1].lower() != os.path.splitext(rel)[1].lower():
                                rel = os.path.splitext(rel)[0] + os.path.splitext(hit[0])[1].lower()
                            self.generated.append((rel, f"script {sname} ({plugin}), from Vortex mod '{hit[1]}'", hit[0], plugin))
                            what = f"--fix copies it from Vortex mod '{hit[1]}', where it was never deployed"
                        else:
                            self.generated.append((rel, f"script {sname} ({plugin})", None, plugin))
                            self.missing_by_plugin[plugin] += 1
                            what = "--fix creates a silent stand-in there"
                        self.r.add("WARN", plugin, f"script {sname}", "", f"{m.group(1)}: {prob} ({what})")
                    elif kind == "video":
                        hit = self.vortex.find("video", self.assets.rel(path, "video")) if self.vortex is not None else None
                        if hit:
                            self.generated.append((os.path.join("Video", self.assets.rel(path, "video")),
                                                   f"script {sname} ({plugin}), from Vortex mod '{hit[1]}'", hit[0], plugin))
                            self.r.add("WARN", plugin, f"script {sname}", "",
                                       f"{m.group(1)}: {prob} (--fix copies it from Vortex mod '{hit[1]}')")
                        else:
                            self.missing_files.append((os.path.join("Video", self.assets.rel(path, "video")),
                                                       f"script {sname}", plugin))
                            self.missing_by_plugin[plugin] += 1
                            self.r.add("INFO", plugin, f"script {sname}", "",
                                       f"{m.group(1)}: {prob} (the game skips the video)")
                    else:
                        self.r.add("WARN", plugin, f"script {sname}", "",
                                   f"{m.group(1)}: {prob} (the game skips it when this line runs)")

    # what a Lua mod's names are read from; .omw / .omwscripts: OpenMW Lua hosted by omw2mwse (main.lua.omw, ...)
    LUA_NAME_EXT = (".lua", ".json", ".toml", ".omw", ".omwscripts")
    LUA_ASSET_RE = re.compile(r'["\']([^"\'\n]{3,200}\.(?:nif|dds|tga|bmp|kf))["\']', re.I)
    LUA_DIR_RE = re.compile(r'["\']([A-Za-z0-9_ #\-]{3,40})[\\/]+[^"\'\n]*["\']')
    SHARED_DIRS = {"a", "b", "c", "d", "e", "f", "i", "k", "l", "m", "n", "o", "r", "s", "w", "x", "bm", "xbase",
                   "base", "tr", "pc", "sky", "oaab", "anim", "animation", "textures", "meshes"}

    def _check_lua_orphans(self):
        """Meshes and textures MWSE Lua mods load by name (no plugin names them, so TextureAudit's orphan
        isolator moved them to .Orphaned and the game says 'Model Load Error ... cannot load file'):
        --fix moves them back, the exact files and every file in a folder a Lua mod builds names in."""
        A = self.assets
        if not A.orphaned or not self.ini_path:
            return
        mwse = os.path.join(os.path.dirname(self.ini_path), "Data Files", "MWSE")
        exact, dirs = set(), set()
        for dp, _d, fns in os.walk(mwse):
            for fn in fns:
                if not fn.lower().endswith(self.LUA_NAME_EXT):
                    continue
                try:
                    with open(os.path.join(dp, fn), encoding="utf-8", errors="replace") as f:
                        text = f.read()
                except OSError:
                    continue
                for s in self.LUA_ASSET_RE.findall(text):
                    s = s.replace("/", "\\").replace("\\\\", "\\").lower().lstrip("\\")
                    for pre in ("data files\\", "meshes\\", "textures\\"):
                        if s.startswith(pre):
                            s = s[len(pre):]
                    exact.add(s)
                    if "\\" in s and s.split("\\")[0] not in self.SHARED_DIRS:
                        dirs.add(s.split("\\")[0])
                for s in self.LUA_DIR_RE.findall(text):
                    s = s.strip().lower()
                    if s not in self.SHARED_DIRS:
                        dirs.add(s)
        back = []
        for (top, rel), full in A.orphaned.items():
            if top not in ("meshes", "textures") or not os.path.splitext(rel)[1]:
                continue
            if rel in exact or rel.split("\\")[0] in dirs:
                back.append((os.path.join(top.capitalize(), rel), "an MWSE Lua mod", full))
        if back:
            self.generated += back
            self.r.add("WARN", "Data Files", "", "",
                       f"{len(back)} mesh/texture file(s) that MWSE Lua mods load by name are in .Orphaned (moved there "
                       f"by TextureAudit's orphan isolator); the game can't find them ('Model Load Error'). "
                       f"--fix moves them back")

    def _check_big_textures(self):
        """Loose textures with an edge over 2048: a 32-bit Morrowind has 4 GB of address space, and a
        4096x4096 texture takes four times what a 2048x2048 one does. --fix keeps each file's own
        2048 version (its mipmaps) and drops the larger levels; the originals are kept."""
        A = self.assets
        self.texture_reductions = []
        stuck = []
        for full, rel, size in A.big_textures:
            try:
                with open(full, "rb") as f:
                    head = f.read(148)
            except OSError:
                continue
            info = dds_info(head)
            if info is None:
                continue
            w, h, mips, _hdr, _b, _bpp = info
            if max(w, h) <= TEXTURE_MAX_EDGE:
                continue
            k = 0
            while max(w >> k, 1) > TEXTURE_MAX_EDGE or max(h >> k, 1) > TEXTURE_MAX_EDGE:
                k += 1
            if mips <= k:
                stuck.append(rel)
                continue
            self.texture_reductions.append((full, rel, w, h, size))
        if self.texture_reductions:
            total = sum(t[4] for t in self.texture_reductions)
            self.r.add("WARN", "Data Files", "", "",
                       f"{len(self.texture_reductions)} texture(s) are larger than {TEXTURE_MAX_EDGE} on an edge "
                       f"({total / 2**30:.1f} GB); in a 32-bit game they use up the 4 GB of memory. --fix reduces "
                       f"them to {TEXTURE_MAX_EDGE} (from the smaller copies inside each file), keeping the "
                       f"originals; --restore-textures puts them back")
        if stuck:
            self.r.add("INFO", "Data Files", "", "",
                       f"{len(stuck)} texture(s) over {TEXTURE_MAX_EDGE} have no smaller copies inside (mipmaps) and "
                       f"are left as they are, e.g. {stuck[0]}")

    def _check_text_keys(self):
        """Loose .nif/.kf files whose animation text keys use Unix line endings (LF without CR): a hard crash
        when the animation plays. --fix rewrites the keys with CR LF; the original is kept."""
        A = self.assets
        self.text_key_fixes = []
        try:
            asset_health_module()              # the asset health pass reads every model once and does this too
            return
        except Exception:
            pass
        print("Checking animation text keys in loose meshes for Unix line endings...", file=sys.stderr)
        for rel, full in A.mesh_loose.items():
            if not rel.endswith((".nif", ".kf")):
                continue
            try:
                with open(full, "rb") as f:
                    data = f.read()
            except OSError:
                continue
            if TEXT_KEY_TAG not in data:
                continue
            bad, _new = nif_text_keys_lf(data)
            if bad:
                self.text_key_fixes.append((full, "meshes\\" + rel, bad))
        for full, rel, bad in self.text_key_fixes:
            self.r.add("ERROR", "Data Files", "", "",
                       f"{rel}: {bad} animation text key(s) use Unix line endings (LF without CR); the game can "
                       f"crash when the animation plays. --fix rewrites them with Windows line endings (original kept)")

    def _check_ini_assets(self):
        """Morrowind.ini's fonts ([Fonts] Font N = name -> Fonts\\name.fnt) and sky textures
        ([Weather ...] ... Texture = file -> Textures)."""
        ini = self.ini_path
        if not ini or not os.path.isfile(ini):
            return
        try:
            secs = read_ini_sections(ini)
        except OSError:
            return
        for k, v in secs.get("fonts", []):
            if k.lower().startswith("font") and v.strip():
                f = v.strip() if v.strip().lower().endswith(".fnt") else v.strip() + ".fnt"
                prob = self.assets.field_problem("font", f)
                if prob:
                    self.r.add("WARN", "Morrowind.ini", "[Fonts]", k, prob)
        for sec, items in secs.items():
            if not sec.startswith("weather"):
                continue
            for k, v in items:
                if "texture" in k.lower() and v.strip():
                    prob = self.assets.field_problem("texture", v.strip())
                    if prob:
                        self.r.add("WARN", "Morrowind.ini", f"[{sec}]", k, prob)

    def _check_cell_region(self, body, name, key, label):
        """An exterior cell names its region (RGNN) when its plugin loads; a region nothing has defined
        by then gives "Unable to find Region 'X' in Load for Cell 'Y'". Usually a plugin made for an
        older version of its master, which has since renamed the region. Fix: use the region the
        newest earlier version of the cell has, or drop RGNN if no earlier version has a working one."""
        if key[0] != "e":
            return
        rg = first_sub(body, b"RGNN")
        hist = self.cell_regions.setdefault(key, [])
        region = cstr(rg) if rg is not None else None
        if region and region.lower() not in self.ids["REGN"]:
            fixed, src = None, None
            for p2, r2 in reversed(hist):
                if r2 is None or r2.lower() in self.ids["REGN"]:
                    fixed, src = r2, p2
                    break
            if src and fixed:
                action = f"use '{fixed}', the region {src} gives this cell"
            elif src:
                action = f"remove it ({src}, the version it overrides, gives the cell no region)"
            else:
                action = "remove it (no earlier version of this cell has a working region)"
            lab = (label or "").strip()
            shown = lab if lab and not lab.startswith("(") else f"Wilderness {lab}"
            msg = f"cell '{shown}': region '{region}' isn't defined when this plugin loads"
            self.r.add("ERROR", name, "", "", msg)
            self.item_fixes.append({"plugin": name, "tag": "CELL", "id": shown, "key": key,
                                    "set": {"RGNN": fixed}, "npco": set(), "msgs": [(msg, action)]})
            region = fixed
        hist.append((name, region))

    def td_rename(self, oid, tag=None):
        """The current ID of an object Tamriel Data renamed (its Translation.txt maps old IDs to new ones): the
        first along its renames that exists in this load order (as a `tag` record, if given); else None."""
        if self._td_renames is None:
            self._td_renames = read_td_renames()
        known = self.ids[tag] if tag else self.all_ids
        key, seen = (oid or "").strip().lower(), set()
        while key in self._td_renames and key not in seen:
            seen.add(key)
            new = self._td_renames[key]
            key = new.lower()
            if key in known:
                return new
        return None

    def same_object(self, master_obj, obj):
        """Is a master's reference (its id, lower) to what a plugin calls obj, by that or by its current name?"""
        o = obj.lower()
        if master_obj == o:
            return True
        new = self.td_rename(obj) if o not in self.all_ids else None
        return bool(new) and master_obj == new.lower()

    def _bug_sources(self, *ids):
        return tuple(self.deleted_by_obj.get(oid.lower()) or
                     self.last_def_obj.get(oid.lower(), (None,))[0] for oid in ids if oid)

    def script_acts_on(self, oid):
        """Does a script or dialogue result act on this id ("X->")? Compiled, it finds only a copy placed under it."""
        if self._script_targets is None:
            texts = [text for _p, _s, text in self.script_src.values()]
            texts += [i.result for t in self.topics.values() for i in t.infos.values() if i.result]
            code = (line.split(";", 1)[0] for text in texts for line in text.splitlines() if "->" in line)
            self._script_targets = {(q or w).strip().lower() for line in code for q, w in self.RE_ARROW.findall(line)}
        return oid.lower() in self._script_targets

    def _check_item_refs(self):
        """The winning version of each object: does its script, enchantment and inventory exist?
        A stale override (e.g. a price or balance mod made for an older version of its master) often
        names an enchantment or script the master has since renamed or removed. Fix: take the field
        from the newest earlier version that still works, or drop it if no version has a working one;
        inventory entries for items that don't exist are dropped."""
        r = self.r
        targets = {"ENAM": ("ENCH", "enchantment"), "SCRI": ("SCPT", "script")}
        for rid, defs in self.obj_refs.items():
            plugin, tag, oid, refs = defs[-1]
            if refs is None or rid not in self.all_ids or is_our_patch(plugin):
                continue
            setf, drop, msgs, related, was = {}, [], [], {}, {}
            detail = {}                              # message -> how it was judged (--full's report)
            rset, rmsgs = {}, []                     # Tamriel Data renames: edited in place, as before
            for field, (ttag, what) in targets.items():
                val = refs.get(field)
                if not val or val.lower() in self.ids[ttag] or val.lower() in BUILTIN_IDS:
                    continue
                msg = f"{tag} '{oid}': {what} '{val}' doesn't exist"
                related[msg] = self._bug_sources(val)
                renamed = self.td_rename(val, ttag)
                if renamed:
                    rset[field] = renamed
                    rmsgs.append((msg, f"use '{renamed}', its current name (Tamriel Data renamed it)"))
                    continue
                was[field] = val.lower()             # the Multipatch changes it only while it still says this
                fixed, src = None, None
                for p2, _t2, _o2, refs2 in reversed(defs[:-1]):
                    if refs2 is None:
                        continue
                    v2 = refs2.get(field)
                    if not v2 or v2.lower() in self.ids[ttag]:
                        fixed, src = v2, p2
                        break
                setf[field] = fixed
                others = [d[0] for d in defs[:-1] if d[3] is not None]
                detail[msg] = {"kind": "inherit" if src and fixed else "no-field" if src else "none-working" if others
                               else "orphan", "field": field, "value": val, "id": oid, "tag": tag, "rid": rid,
                               "source": src, "use": fixed}
                if src and fixed:
                    action = f"use '{fixed}', the {what} {src} gives it"
                elif src:
                    action = f"remove it ({src}, the version it overrides, has no {what})"
                elif others:
                    action = f"remove it (no earlier version has a working {what})"
                else:
                    action = f"remove it (no other plugin defines {oid}, so there is no working {what} to take)"
                msgs.append((f"{tag} '{oid}': {what} '{val}' doesn't exist", action))
            rename = {}
            for item in refs.get("NPCO", ()):
                if item.lower() not in self.all_ids and item.lower() not in drop and item.lower() not in rename \
                        and item.lower() not in BUILTIN_IDS:
                    related[f"{tag} '{oid}': inventory item '{item}' doesn't exist"] = self._bug_sources(item)
                    renamed = self.td_rename(item)
                    if renamed:
                        rename[item.lower()] = renamed
                        rmsgs.append((f"{tag} '{oid}': inventory item '{item}' doesn't exist",
                                      f"use '{renamed}', its current name (Tamriel Data renamed it)"))
                        continue
                    drop.append(item.lower())
                    msgs.append((f"{tag} '{oid}': inventory item '{item}' doesn't exist", "remove it from the inventory"))
                    detail[msgs[-1][0]] = {"kind": "drop-item", "value": item, "id": oid, "tag": tag}
            for msg, action in rmsgs + msgs:
                r.add("ERROR", plugin, "", "", msg, related_plugins=related.get(msg, ()))
            if rmsgs:
                self.item_fixes.append({"plugin": plugin, "tag": tag, "id": oid, "set": rset,
                                        "npco": set(), "rename": rename, "msgs": rmsgs})
            if msgs:                                 # removals: the Multipatch, the mod is not changed
                self.item_fixes.append({"plugin": plugin, "tag": tag, "id": oid, "set": setf, "was": was,
                                        "npco": set(drop), "msgs": msgs, "dangling": True, "detail": detail})

    def _check_dangling_refs(self):
        """Every other field that names a record (DANGLING_FIELDS: spells, faction, head and hair, sounds, AI
        targets; CELL_REF_FIELDS on placed references), checked against what the whole load order defines: ids
        compared lowercase with trailing spaces kept (the engine keeps them), BUILTIN_IDS and our own patches left
        out. A field that points at nothing is an ERROR the Multipatch removes with an override record (the mod
        itself is not changed): item_fixes marked "dangling", dangling_cells for placed references. The
        "report" fields (an NPC's class and race, a body part's race, sound generators) are WARNs, not fixed."""
        r = self.r

        def known(tags, low):
            return low in self.all_ids if tags is None else any(low in self.ids[t] for t in tags)

        def other_type(low):
            gone = self.deleted_by_obj.get(low)
            if gone:
                return f" (deleted by '{gone}')"
            t = self.all_ids.get(low)
            return f" (the same id is a {t})" if t else ""
        for (tag, rid), win in self.dangling_win.items():
            if win is None or rid not in self.all_ids or is_our_patch(win[0]):
                continue
            plugin, oid, values = win
            setf, was, drops, msgs = {}, {}, {}, []
            for sub, val in values:
                label, tags, action = DANGLING_FIELDS[(tag, sub)]
                low = val.lower()
                if not val or low in BUILTIN_IDS or known(tags, low):
                    continue
                msg = f"{tag} '{oid}': {label} '{val}' doesn't exist" + other_type(low)
                related = self._bug_sources(val)
                if action == "report":
                    self.dangling_report += 1
                    r.add("WARN", plugin, "", "", msg + " (reported only: the record can't do without it)",
                          related_plugins=related)
                    continue
                renamed = self.td_rename(val, tags[0]) if action == "clear" and tags and len(tags) == 1 else None
                if renamed:
                    setf[sub], was[sub] = renamed, low
                    act = f"use '{renamed}', its current name (Tamriel Data renamed it)"
                elif action == "clear":
                    setf[sub], was[sub] = None, low
                    act = f"remove the {label}"
                else:
                    if low in drops.setdefault(sub, set()):
                        continue
                    drops[sub].add(low)
                    act = "remove that AI package" if sub.startswith("AI_") else f"remove that {label}"
                r.add("ERROR", plugin, "", "", msg, related_plugins=related)
                msgs.append((msg, act))
            if msgs:
                self.item_fixes.append({"plugin": plugin, "tag": tag, "id": oid, "set": setf, "was": was,
                                        "npco": set(), "drop_subs": {s: v for s, v in drops.items() if v},
                                        "msgs": msgs, "dangling": True})
        for (owner, num), last in self.ref_last.items():
            if last is None:
                continue
            plugin, off, key, label, frmr, obj, fields = last
            if is_our_patch(plugin) or self.cell_records.get(key, (None, False))[1]:
                continue
            drop, msgs = set(), []
            for sub, val in fields:
                spec = CELL_REF_FIELDS.get(sub)
                low = val.lower()
                if spec is None or not val or low in BUILTIN_IDS or known(spec[1], low):
                    continue
                if plugin.lower().endswith(FIXABLE_EXT) and self.td_rename(val):
                    continue                       # _check_reference_id_fields renames it in place
                msg = f"reference #{frmr:#x} ('{obj}'): {spec[0]} '{val}' doesn't exist" + other_type(low)
                r.add("ERROR", plugin, f"cell {label}", "", msg, related_plugins=self._bug_sources(val))
                drop.add(sub)
                msgs.append((msg, f"remove the {spec[0]}"))
            if drop:
                self.dangling_cells.append({"plugin": plugin, "off": off, "key": key, "label": label, "frmr": frmr,
                                            "owner": owner, "num": num, "obj": obj, "drop": drop, "msgs": msgs})

    def _check_scripts(self):
        """Object IDs a script names that don't exist once everything is loaded (the game logs
        'Unable to find referenced object' for these). Reported, not fixed: scripts are compiled."""
        r = self.r
        known = set(self.all_ids) | BUILTIN_IDS
        keywords = {"to", "if", "elseif", "else", "endif", "set", "and", "or", "not", "return",
                    "begin", "end", "while", "endwhile", "short", "long", "float"}
        for sid, (plugin, sname, text) in self.script_src.items():
            seen, timed = set(), set()
            locals_ = set(self.script_locals.get(sid, ()))
            for mt in re.finditer(r"^\s*(?:short|long|float)\s+(\w+)", text, re.I | re.M):
                locals_.add(mt.group(1).lower())       # MWSE keeps references in locals: ref->AddItem
            for line in text.splitlines():
                code = line.split(";", 1)[0]
                if not code.strip():
                    continue
                def outside_quotes(mt):
                    return code.count('"', 0, mt.start()) % 2 == 0   # the match starts in code, not text
                found = [((mt.group(1) or mt.group(2)), True) for mt in self.RE_ARROW.finditer(code)
                         if outside_quotes(mt)]
                found += [((mt.group(2) or mt.group(3)), False) for mt in self.RE_OBJARG.finditer(code)
                          if outside_quotes(mt)
                          # "set position to 0" is a variable named like a function, not a call
                          and not code[:mt.start()].rstrip().lower().endswith("set")]
                for obj, arrow in found:
                    obj = obj.strip()
                    if obj.lower() in self.missing_objects and arrow:
                        self.missing_objects[obj.lower()]["arrow"] = True
                    if arrow and obj.lower() not in locals_ and obj.lower() not in keywords \
                            and obj.lower() not in BUILTIN_IDS:
                        t = self.arrow_targets.setdefault(obj.lower(), {"id": obj, "used_by": []})
                        if (plugin, sname) not in t["used_by"]:
                            t["used_by"].append((plugin, sname))
                    o = obj.lower()
                    if o in known and o not in locals_ and o not in keywords \
                            and o not in BUILTIN_IDS and (o, arrow) not in timed:
                        timed.add((o, arrow))
                        self._script_timing(plugin, sname, sid, obj, arrow)
                    if not o or o in known or o in seen or o.replace(".", "").isdigit() \
                            or o in keywords or o in locals_:
                        continue
                    seen.add(o)
                    if o in self.deleted_by_obj:
                        why = (f"'{self.defined_by_obj.get(o, '?')}' defines it but "
                               f"'{self.deleted_by_obj[o]}' deletes it")
                        miss = self.missing_objects.setdefault(o, {"id": obj, "arrow": False, "used_by": []})
                        miss["arrow"] |= arrow
                        miss["used_by"].append((plugin, sname))
                    elif o in self.script_locals or o in self.ids.get("GLOB", ()):
                        continue                       # a script or global name, not an object
                    else:
                        why = "no loaded plugin defines it (a required mod may be missing)"
                        miss = self.missing_objects.setdefault(o, {"id": obj, "arrow": False, "used_by": []})
                        miss["arrow"] |= arrow
                        miss["used_by"].append((plugin, sname))
                    r.add("WARN", plugin, f"script {sname}", obj,
                          f"script names object '{obj}', which doesn't exist: {why}",
                          related_plugins=self._bug_sources(obj))

    PLACEABLE = ITEM_TAGS | ACTOR_TAGS | {"ACTI", "CONT", "DOOR", "STAT", "LEVC"}

    def _trace_record(self, name, tag, flags, body):
        """--trace: report every record in this plugin that defines, places, deletes or mentions a traced id."""
        low = bytes(body).lower()
        hits = [t for t in self.trace if t.encode(ENC, MW_ERRORS) in low]
        if not hits:
            return
        at = f"[{len(self.loaded) + 1:>3}] {name}"
        deleted = bool(flags & 0x20) or has_sub(body, b"DELE")
        rid = record_id(tag, body)
        for t in hits:
            if rid and rid[1] == t and tag != "CELL":
                self.trace_log.append((t, f"{at}: {'DELETES' if deleted else 'defines'} {tag} '{t}'"
                                      + (" (references persist)" if flags & HDR_PERSISTENT else "")))
            elif tag == "CELL":
                key, label = cell_key(body)
                masters = [m.lower() for m in self.masters.get(name.lower(), [])]
                head, pers, _nam0, temp = split_cell(body)
                for group, blocks in (("persistent", pers), ("temporary", temp)):
                    for b in blocks:
                        obj = next((cstr(d) for n, d in b if n == "NAME"), "")
                        if obj.lower() != t:
                            continue
                        bk = block_key(b, masters, name.lower())
                        gone = any(n == "DELE" for n, _d in b)
                        src = f"ref #{bk[1]} of {bk[0]}" if bk else "moved reference"
                        self.trace_log.append((t, f"{at}: cell '{label}': {'DELETES' if gone else 'places'} '{obj}' "
                                              f"({group}, {src})"))
            elif tag == "SCPT":
                hd = first_sub(body, b"SCHD")
                sname = cstr(hd[:32]) if hd else "?"
                tx = first_sub(body, b"SCTX")
                if tx is None:
                    self.trace_log.append((t, f"{at}: script '{sname}' mentions '{t}' in its compiled data, but has no "
                                          f"source text (the checker reads source text, so it can't see this use)"))
                else:
                    for line in tx.decode(ENC, MW_ERRORS).splitlines():
                        if t in line.lower():
                            self.trace_log.append((t, f"{at}: script '{sname}': {line.strip()}"))
            else:
                self.trace_log.append((t, f"{at}: {tag} {rid[1] if rid else ''} mentions '{t}'"))

    def _script_timing(self, plugin, sname, sid, obj, arrow):
        """The game resolves a script's references when the script loads: an object it names must be
        defined by then, and one it acts on ("X->") must already have a placed copy."""
        r = self.r
        o = obj.lower()
        at = self.script_at.get(sid)
        if at is None or is_our_patch(plugin) or self.all_ids.get(o) not in self.PLACEABLE:
            return
        esp = plugin.lower().endswith(FIXABLE_EXT)
        d_at, d_by = self.first_def_at.get(o, (None, None))
        late_def = d_at is not None and d_at > at
        p_at, p_by = self.first_persist_at.get(o, (None, None))
        late_place = arrow and p_at is not None and p_at > at
        only_temp = arrow and p_at is None and o in self.first_placed_at
        if not (late_def or late_place or only_temp):
            return
        if only_temp:
            t_by = self.first_placed_at[o][1]
            what = (f"acts on '{obj}', but every placed copy of it is temporary (the first is in '{t_by}'); "
                    f"a script can only act on a persistent copy")
        elif late_place:
            what = (f"acts on '{obj}', but no persistent copy of it is placed yet when this script loads: the "
                    f"first is placed by '{p_by}', which loads later")
        else:
            what = f"names '{obj}', which isn't defined yet when this script loads: '{d_by}' defines it and loads later"
        msg = what + "; the game logs 'Unable to find referenced object'"
        related = (t_by,) if only_temp else (p_by,) if late_place else (d_by,)
        if not esp:
            r.add("WARN", plugin, f"script {sname}", obj, msg + " (this script is in a master; a patch loads too "
                                                             "late to help, only load order can)",
                  related_plugins=related)
            return
        r.add("WARN", plugin, f"script {sname}", obj, msg, related_plugins=related)
        if late_def or (self.first_def_at.get(o, (0,))[0] >= self.first_esp_at()):
            last, tag = self.last_def_obj.get(o, (d_by, self.all_ids[o]))
            need = self.early_needed.setdefault(o, (last, tag, []))
            need[2].append(plugin)
        if late_place or only_temp:
            e = self.early_placed.setdefault(o, {"id": obj, "by": p_by if late_place else
                                                 f"{self.first_placed_at[o][1]} (temporary copies only)",
                                                 "users": []})
            e["users"].append(plugin)

    def first_esp_at(self):
        """Load index of the first .esp: everything before it loads before the ESM patch."""
        for i, n in enumerate(self.loaded):
            if n.endswith(FIXABLE_EXT):
                return i
        return len(self.loaded)

    def _check_placed(self):
        """A script that acts on an object ("X->...") needs a copy of it placed in the world;
        the game logs 'Unable to find referenced object' when none is."""
        r = self.r
        for o, v in sorted(self.arrow_targets.items()):
            if self.placed.get(o, 0) > 0 or o in self.missing_objects:
                continue                       # placed, or already reported as not defined at all
            if self.all_ids.get(o) not in self.PLACEABLE:
                continue
            gone = self.unplaced_by.get(o)
            why = (f"'{gone}' deleted the last placed copy" if gone
                   else f"'{self.defined_by_obj.get(o, '?')}' defines it but no mod places it")
            self.unplaced[o] = dict(v, tag=self.all_ids[o], why=why)
            for plugin, sname in v["used_by"]:
                r.add("WARN", plugin, f"script {sname}", v["id"],
                      f"script acts on '{v['id']}', but no copy of it is placed in the world: {why}",
                      related_plugins=(gone or self.defined_by_obj.get(o),))

    def _check_missing_placed(self):
        """The game resolves a placed reference when its plugin loads: the object must exist by then
        ('Missing object ... for reference during cell ... load')."""
        r = self.r
        order = {n: i for i, n in enumerate(self.loaded)}
        for plugin, off, label, v, obj in self.missing_placed:
            if is_our_patch(plugin):
                continue
            o = obj.lower()
            esp = plugin.lower().endswith(FIXABLE_EXT)
            pi = order.get(plugin.lower())
            ev = [e for e in self.obj_events.get(o, []) if pi is not None and e[0] < pi]
            if o in self.all_ids and ev and ev[-1][3]:
                # it existed, but a plugin loading in between deleted the whole record
                _di, d_by, d_tag, _d = ev[-1]
                again = next((e[1] for e in self.obj_events.get(o, []) if e[0] > pi and not e[3]), None)
                msg = (f"places '{obj}', but '{d_by}' (loading earlier) deletes that {d_tag} record"
                       + (f", and only '{again}' (loading later) defines it again" if again else "")
                       + "; the game logs 'Missing object ... during cell load'")
                if d_by.lower().endswith(FIXABLE_EXT) and not is_our_patch(d_by):
                    r.add("ERROR", plugin, f"cell {label}", obj, msg)
                    self.undelete.setdefault((d_by, d_tag, o), [obj, set()])[1].add(plugin)
                else:
                    r.add("ERROR", plugin, f"cell {label}", obj, msg + " (the deletion is in a master; not changed)")
                continue
            if o in self.all_ids:
                q = self.defined_by_obj.get(o, "?")
                last, tag = self.last_def_obj.get(o, (q, self.all_ids[o]))
                msg = (f"places '{obj}', which isn't defined yet when this plugin loads: '{q}' defines it and "
                       f"loads later; the game logs 'Missing object ... during cell load'")
                if esp:
                    need = self.early_needed.setdefault(o, (last, tag, []))
                    need[2].append(plugin)
                    r.add("ERROR", plugin, f"cell {label}", obj, msg)
                elif q.lower().endswith(FIXABLE_EXT):
                    r.add("ERROR", plugin, f"cell {label}", obj,
                          msg + f" (this is a master, and only '{q}', an .esp, defines it: .esp files always load "
                                f"after masters, so a mod that defines it as a master is missing)")
                else:
                    r.add("ERROR", plugin, f"cell {label}", obj,
                          msg + f" (this is a master: '{q}' must load before it)")
                continue
            new = self.td_rename(obj)
            if new:
                msg = f"places '{obj}', which Tamriel Data renamed to '{new}'"
                if not esp:
                    r.add("ERROR", plugin, f"cell {label}", obj, msg + " (in a master; not changed)")
                elif (plugin, off, v) in self.ref_dropped:
                    continue                       # an edit of a reference that is gone: removed, whatever its name
                elif self.script_acts_on(o):       # renamed, the script would no longer find it
                    r.add("ERROR", plugin, f"cell {label}", obj,
                          msg + f"; scripts act on '{obj}', so the ESM patch defines it under that name")
                    src, tag = self.last_def_obj[new.lower()]
                    self.early_needed.setdefault(o, (src, tag, []))[2].append(plugin)
                else:
                    r.add("ERROR", plugin, f"cell {label}", obj, msg,
                          fix=(off, ("rename_ref", v, o, new), f"renamed it to '{new}', its current name"))
                    if not v >> 24:
                        self.placed[new.lower()] += 1
                continue
            gone = self.deleted_by_obj.get(o)
            why = f"'{gone}' deletes it" if gone else "no loaded mod defines it"
            msg = f"places '{obj}', which doesn't exist ({why}); the game logs 'Missing object ... during cell load'"
            if esp:
                desc = ("removed the edit, so the master's own object is used again" if v >> 24
                        else "removed the reference (the game skips it anyway)")
                op = ("drop_ref", v, "restore-master") if v >> 24 else ("drop_ref", v)
                r.add("ERROR", plugin, f"cell {label}", obj, msg, fix=(off, op, desc))
            else:
                k = v >> 24
                masters = self.masters.get(plugin.lower(), [])
                owner = plugin.lower() if k == 0 else (masters[k - 1].lower() if k <= len(masters) else None)
                last = self.ref_last.get((owner, v & 0xFFFFFF)) if owner else None
                if last is None or last[0] != plugin:      # gone already, or a later plugin's version decides
                    r.add("ERROR", plugin, f"cell {label}", obj, msg + " (in a master; not changed)")
                    continue
                r.add("ERROR", plugin, f"cell {label}", obj,
                      msg + " (in a master: the Multipatch deletes the reference, the master is not changed)")
                self.dangling_cells.append({"plugin": plugin, "off": off, "key": last[2], "label": label,
                                            "frmr": v, "owner": owner, "num": v & 0xFFFFFF, "obj": obj,
                                            "drop": None, "msgs": [(msg, "deleted the reference")]})
        for (d_by, d_tag, o), (obj, placers) in self.undelete.items():
            dmsg = (f"{d_tag} '{obj}': this plugin deletes the record, but {', '.join(sorted(placers))} "
                    f"(loading later) still place{'s' if len(placers) == 1 else ''} it")
            r.add("ERROR", d_by, "", "", dmsg)
            self.item_fixes.append({"plugin": d_by, "tag": d_tag, "id": obj, "set": {}, "npco": set(),
                                    "drop_record": True,
                                    "msgs": [(dmsg, "remove the deletion, so the object exists for them")]})

    def _check_reference_id_fields(self):
        """Use current Tamriel Data IDs in placed references' owner, key, trap and soul fields."""
        labels = {"ANAM": "owner", "CNAM": "owner faction", "KNAM": "key",
                  "TNAM": "trap", "XSOL": "soul"}
        for plugin, off, cell, v, field, value in self.ref_id_fields:
            low = value.lower()
            if is_our_patch(plugin) or low in self.all_ids:
                continue
            new = self.td_rename(value)
            if not new:
                continue
            what = labels[field]
            msg = f"reference #{v:#x}: {what} '{value}' was renamed by Tamriel Data to '{new}'"
            if plugin.lower().endswith(FIXABLE_EXT):
                self.r.add("ERROR", plugin, f"cell {cell}", "", msg,
                           fix=(off, ("rename_ref_field", v, field, low, new),
                                f"renamed the {what} to '{new}'"))
            else:
                self.r.add("ERROR", plugin, f"cell {cell}", "", msg + " (in a master; not changed)")

    def _master_guard(self):
        """Patches made for a different master than the installed one (mwdialog_mastercheck): their header size
        is not synced and references are not remapped or moved (that would hide the mismatch, or guess wrong).
        Edits to references the master no longer has are still dropped: the game ignores them anyway, and
        left in they stop --full on errors nothing else can fix."""
        self.master_verdicts = {}
        if getattr(self, "args_data_dir", None) is None or getattr(getattr(self, "args", None), "no_master_guard", False):
            return
        try:
            mc = mastercheck_module()
            self.master_verdicts = mc.check(self, sys.modules[__name__], getattr(self, "args", None))
            bad = mc.mismatched(self.master_verdicts, getattr(getattr(self, "args", None), "mismatch_threshold", None)
                                or mc.DIFFERENT_AT)
        except Exception as e:                 # never let it stop the scan
            print(f"(master check failed: {e})", file=sys.stderr)
            return
        self.mismatched_plugins = bad
        if bad:
            for f in self.item_fixes:                  # held back: --full's report names them and why
                if not f.get("dangling") and str(f.get("plugin", "")).lower() in bad:
                    self.declined_fixes += [(f["plugin"], "item", action, msg) for msg, action in f.get("msgs") or ()]
            self.declined_fixes += [(f[0], f[2][0], f[3], f[4] if len(f) > 4 else "") for f in self.r.fixes
                                    if str(f[0]).lower() in bad and f[2][0] in (
                                        "move_ref", "sync_master", "remap_ref", "rename_cell", "rename_ref_field")]
            # dangling fixes are only Multipatch override records (the mod is not changed): keep them, so a
            # plugin made for a different master still gets its references to records that don't exist removed
            self.item_fixes = [f for f in self.item_fixes if f.get("dangling")
                               or str(f.get("plugin", "")).lower() not in bad]
            self.r.fixes = [f for f in self.r.fixes if not (str(f[0]).lower() in bad
                                                             and f[2][0] in ("move_ref", "sync_master",
                                                                             "remap_ref", "rename_cell",
                                                                             "rename_ref_field"))]

    def _check_headers(self):
        """Report stale master sizes and record counts; size synchronization can be enabled explicitly.

        The game reads every record by its own size and uses the header's count for nothing but the loading
        bar, so a wrong count is cosmetic. Rewriting a released plugin in place just for it (through its hard
        link, into the Vortex staging copy too) made the file differ from the mod's release every --fix run
        (No Fires in Bad Weather.esp: saved with 1, has 2). The count is set when the number of records changes,
        and our generated patches always write it."""
        r = self.r
        for plugin, claimed in self.hedr_count.items():
            real = self.real_count.get(plugin)
            if real is None or real == claimed or is_our_patch(plugin):
                continue
            if plugin.lower().endswith(FIXABLE_EXT):
                r.add("INFO", plugin, "", "", f"header says {claimed} record(s), the file has {real} (cosmetic: "
                                              f"the game only uses it for the loading bar; not rewritten for it)")
            else:
                r.add("INFO", plugin, "", "", f"header says {claimed} record(s), the file has {real} (a master; not changed)")
        for plugin, master, expected, actual in self.size_mismatch:
            if is_our_patch(plugin):
                continue
            msg = f"master '{master}' has changed size since this plugin was saved; the game warns at startup"
            if not plugin.lower().endswith(FIXABLE_EXT):
                r.add("INFO", plugin, "", "", msg + " (a master; not changed)", master=master)
            elif getattr(self, "master_verdicts", {}).get((plugin.lower(), master.lower()), {}).get("kind") == "different mod" \
                    and header_size_rewritten(self.master_verdicts[(plugin.lower(), master.lower())], expected) \
                    and getattr(self, "sync_master_sizes", True):
                # the header holds a size an earlier sync wrote, not the one the plugin was saved with (that one is
                # kept in the fix log / size record): it is no evidence any more, so keep it in step with the master
                v = self.master_verdicts[(plugin.lower(), master.lower())]
                r.add("ERROR", plugin, "", "", msg + f" (it looks made for a different '{master}', but its header "
                                                    f"was synced before: saved against {v['original_size']} bytes)",
                      fix=(0, ("sync_master", master, actual),
                           f"synced the size recorded for '{master}' ({expected} -> {actual}); the header held an "
                           f"earlier sync, not the size the plugin was saved with"), master=master)
            elif getattr(self, "master_verdicts", {}).get((plugin.lower(), master.lower()), {}).get("kind") == "different mod":
                v = self.master_verdicts[(plugin.lower(), master.lower())]
                r.add("WARN", plugin, "", "", msg + f"; not synced: it looks made for a different '{master}' "
                                                   f"(confidence {int(round(v['confidence'] * 100))}%), so the size "
                                                   f"is the evidence, not the error", master=master)
            elif (plugin.lower(), master.lower()) in self.ref_error_masters:
                # the mismatch may be the only hint that this plugin no longer lines up with its master
                r.add("WARN", plugin, "", "", msg + "; not synced, because some of its references don't line up "
                                                   "with that master (fix those first)", master=master)
            elif not getattr(self, "sync_master_sizes", True):
                r.add("WARN", plugin, "", "", msg + " (header kept, see --sync-master-sizes)", master=master)
            else:
                r.add("ERROR", plugin, "", "", msg,
                      fix=(0, ("sync_master", master, actual),
                           f"synced the size recorded for '{master}' ({expected} -> {actual}); its references all "
                           f"line up with the current master"), master=master)

    def _track_multipatch_cell(self, body, name, key, *, deleted=False):
        """tes3cmd multipatch: fog-bugged interiors and reverted exterior cell names."""
        if key is None:
            return
        if deleted:
            self.cell_heads.pop(key, None)
            if key[0] == "i":
                self.fogcells.pop(key[1], None)
            else:
                self.rencells.pop(key[1:], None)
            return
        d = first_sub(body, b"DATA")
        nm = first_sub(body, b"NAME")
        if d is None or len(d) < 12:
            return
        try:
            self.cell_heads[key] = [(n, bytes(x)) for n, x in split_cell(body)[0]]
        except FormatError:
            pass
        flags = struct.unpack_from("<I", d)[0]
        if key[0] == "i":
            if flags & 0x80:                       # "behave like exterior": no fog bug
                return
            ambi = first_sub(body, b"AMBI")
            if ambi is None or len(ambi) < 16:
                return
            fog_data, fog_ambi = struct.unpack_from("<f", d, 8)[0], struct.unpack_from("<f", ambi, 12)[0]
            if fog_data == 0.0 or fog_ambi == 0.0:
                self.fogcells[key[1]] = (name, bytes(nm or b"\0"), bytes(d), bytes(ambi))
            else:
                self.fogcells.pop(key[1], None)    # a later plugin corrected it
            return
        cname = cstr(nm or b"").strip()            # a name of only spaces is no name (CS artifact)
        coord = (key[1], key[2])
        t = self.rencells.get(coord)
        if t is None:
            self.rencells[coord] = {"orig": cname, "name": cname, "plug": name, "rec": None, "reverted": False}
        elif t["name"] != cname:
            if cname == t["orig"]:
                t["reverted"] = True               # a later plugin put the original name back
            elif cname:
                t.update(name=cname, plug=name, rec=(bytes(nm), bytes(d)))

    def _check_ownership(self):
        """Door owners that don't fit (door_owner_verdicts); --fix changes the clear ones in the Cell Fixes patch."""
        doors = [(key, (plugin, label, obj), owner, dest, self.vanilla_owner.get((key, ref)))
                 for (key, ref), (plugin, label, obj, owner, _faction, dest) in sorted(self.owned.items(), key=repr)
                 if self.all_ids.get(obj) == "DOOR"]
        # owners --fix changes are WARN; the questionable ones it leaves alone are INFO (listed in their own file;
        # nothing to act on in the report)
        for (plugin, label, obj), msg, action in door_owner_verdicts(
                doors, [(key, npc) for (key, _ref), npc in self.npc_at.items()], self.npc_class, self.npc_name,
                self.door_dest):
            self.r.add("WARN" if action is not None else "INFO", plugin, f"cell {label}", obj, msg,
                       related_plugins=None)
        # containers and other objects (item_owner_verdicts), one line per cell and owner
        items, label_of = [], {}
        for (key, ref), (plugin, label, obj, owner, _faction, dest) in self.owned.items():
            if dest or self.all_ids.get(obj) == "DOOR":
                continue
            items.append((key, (plugin, obj), owner, "container" if self.all_ids.get(obj) == "CONT" else "object",
                          self.vanilla_owner.get((key, ref))))
            label_of[key] = label
        for key, owner, members, msg, action in item_owner_verdicts(
                items, [(key, npc) for (key, _ref), npc in self.npc_at.items()], self.npc_class, self.npc_name,
                self.door_dest):
            for plugin in sorted({p for p, _o in members}):
                objs = sorted({o for p, o in members if p == plugin})
                self.r.add("WARN" if action is not None else "INFO", plugin, f"cell {label_of[key]}", owner,
                           f"{msg} (e.g. {', '.join(objs[:3])})", related_plugins=None)

    def _check_refs(self):
        """Every master reference a plugin edits must exist in that master (the game warns otherwise)."""
        r = self.r
        needed = defaultdict(set)          # master lower -> cell keys
        resolved = []
        for plugin, off, key, label, v, obj, temp, pos, deleted in self.ref_mods:
            masters = self.masters.get(plugin.lower(), [])
            k = v >> 24
            if k > len(masters):
                continue
            m = masters[k - 1].lower()
            needed[m].add(key)
            resolved.append((plugin, off, key, label, v, obj, m, temp, pos, deleted))
        present = {}
        homes = defaultdict(dict)          # master lower -> ref index -> (interior cell name, object id)
        for m, keys in needed.items():
            path = self.paths.get(m)
            if not path:
                continue
            try:
                data = read_plugin_bytes(path)
                for moff, tag, flags, body in iter_records(data):
                    if tag != "CELL":
                        continue
                    key, mlabel = cell_key(body)
                    if key in keys:
                        idx = present.setdefault((m, key), {})     # ref index -> [object id, temporary?, position]
                        pending, mtemp, cur_i = None, False, None
                        for sname, sdata in iter_subs(body, moff):
                            if sname == "NAM0":
                                mtemp = True
                            elif sname == "FRMR" and len(sdata) >= 4:
                                fv = struct.unpack_from("<I", sdata)[0]
                                pending, cur_i = (fv if not fv >> 24 else None), None
                            elif sname == "NAME" and pending is not None:
                                idx[pending] = [cstr(sdata).lower(), mtemp, None]
                                pending, cur_i = None, pending
                            elif sname == "DATA" and cur_i is not None and len(sdata) >= 12:
                                idx[cur_i][2] = sdata         # decoded only when re-matching
                                cur_i = None
            except (OSError, FormatError):
                continue
        # only for a master that no longer has an interior a plugin edits: where each of its references is now
        for m, keys in needed.items():
            if not self.paths.get(m) or not any(k[0] == "i" and (m, k) not in present for k in keys):
                continue
            try:
                for moff, tag, flags, body in iter_records(read_plugin_bytes(self.paths[m])):
                    if tag != "CELL":
                        continue
                    key, mlabel = cell_key(body)
                    if key is None or key[0] != "i":
                        continue
                    pending = None
                    for sname, sdata in iter_subs(body, moff):
                        if sname == "FRMR" and len(sdata) >= 4:
                            fv = struct.unpack_from("<I", sdata)[0]
                            pending = fv if not fv >> 24 else None
                        elif sname == "NAME" and pending is not None:
                            homes[m][pending] = (mlabel, cstr(sdata).lower())
                            pending = None
            except (OSError, FormatError):
                continue
        claimed = defaultdict(set)         # (master, cell) -> reference indexes some plugin edits
        for plugin, off, key, label, v, obj, m, temp, pos, deleted in resolved:
            claimed[(m, key)].add(v & 0xFFFFFF)
        # an interior the master renamed: every edit of the plugin's cell lands in one other master cell
        renamed = {}
        gone_cells = defaultdict(list)
        for row in resolved:
            plugin, off, key, label, v, obj, m, temp, pos, deleted = row
            if key[0] == "i" and (m, key) not in present and m in self.paths:
                gone_cells[(plugin, off, m)].append(row)
        for (plugin, off, m), rows in gone_cells.items():
            found = [homes[m].get(row[4] & 0xFFFFFF, (None, "")) for row in rows]
            same = [self.same_object(home[1], row[5]) for home, row in zip(found, rows)]
            places = {home[0] for home in found}
            if all(same) and len(places) == 1 and None not in places:
                new_name = places.pop()
                renamed[(plugin, off)] = new_name
                master_name = self.masters[plugin.lower()][(rows[0][4] >> 24) - 1]
                r.add("ERROR", plugin, f"cell {rows[0][3]}", "",
                      f"edits {len(rows)} reference(s) of '{master_name}' in cell '{rows[0][3]}', which that master "
                      f"now calls '{new_name}'",
                      fix=(off, ("rename_cell", new_name.encode(ENC, MW_ERRORS) + b"\0"),
                           f"renamed the cell to '{new_name}', the master's current name for it"), master=master_name)
        for plugin, off, key, label, v, obj, m, temp, pos, deleted in resolved:
            if (m, key) not in present and m not in self.paths:
                continue
            if (plugin, off) in renamed:
                continue
            master_name = self.masters[plugin.lower()][(v >> 24) - 1]
            found = present.get((m, key), {}).get(v & 0xFFFFFF)
            if found is None:
                self.ref_error_masters.add((plugin.lower(), m))
            there, mtemp = found[:2] if found else (None, None)
            if there is not None and mtemp != temp:
                # Mods often file a master's reference in the other group on purpose (e.g. a scripted object
                # a script acts on must be persistent). Moving it breaks those scripts, so only note it.
                want = "temporary" if mtemp else "persistent"
                self.persist_mismatch[plugin] += 1
                r.add("INFO", plugin, f"cell {label}", obj,
                      f"edits reference #{v & 0xFFFFFF} from '{master_name}' as {'temporary' if temp else 'persistent'}, "
                      f"but the master has it as {want} (left as the mod made it)", master=master_name)
                continue
            if there is None:
                # the master renumbered it: the same object (by its current name too, if Tamriel Data renamed it),
                # alone within REMAP_RADIUS of where the edit puts it, not edited by anything else - the edit is
                # pointed there; else it is removed
                new = None
                near = []
                if not deleted and pos is not None:
                    pos = struct.unpack_from("<3f", pos)
                    near = [i for i, (o, _t, p) in present.get((m, key), {}).items()
                            if p is not None and i not in claimed[(m, key)] and self.same_object(o, obj)
                            and sum((a - b) ** 2 for a, b in zip(struct.unpack_from("<3f", p), pos))
                            <= REMAP_RADIUS ** 2]
                    new = near[0] if len(near) == 1 else None
                if new is not None:
                    claimed[(m, key)].add(new)
                    self.ref_outcomes[issue_label(f"cell {label}", obj, f"changes reference #{v & 0xFFFFFF} in master '{master_name}', "
                                                  f"which no longer exists in that cell; the same object is there now as #{new}")] = {
                        "kind": "remap", "object": obj, "ref": v & 0xFFFFFF, "new": new, "master": master_name, "cell": label}
                    r.add("ERROR", plugin, f"cell {label}", obj,
                          f"changes reference #{v & 0xFFFFFF} in master '{master_name}', which no longer exists in that "
                          f"cell; the same object is there now as #{new}",
                          fix=(off, ("remap_ref", v, (v & 0xFF000000) | new),
                               f"pointed the edit at the master's current reference #{new} to the same object"),
                          master=master_name)
                else:
                    self.ref_dropped.add((plugin, off, v))
                    self.ref_outcomes[issue_label(f"cell {label}", obj, f"changes reference #{v & 0xFFFFFF} in master '{master_name}', "
                                                  f"which no longer exists in that cell")] = {
                        "kind": "drop", "object": obj, "ref": v & 0xFFFFFF, "master": master_name, "cell": label,
                        "deleted": bool(deleted), "no_position": pos is None, "near": len(near),
                        "same_in_cell": sum(1 for i, (o, _t, _p) in present.get((m, key), {}).items()
                                              if i not in claimed[(m, key)] and self.same_object(o, obj))}
                    r.add("ERROR", plugin, f"cell {label}", obj,
                          f"changes reference #{v & 0xFFFFFF} in master '{master_name}', which no longer exists in that "
                          f"cell", fix=(off, ("drop_ref", v), "removed the edit to a reference the master no longer "
                                                             "has (the game already ignores it)"), master=master_name)
            elif not self.same_object(there, obj):
                # replacer mods swap the object at an existing reference on purpose; the game accepts it
                r.add("INFO", plugin, f"cell {label}", obj,
                      f"replaces '{there}' at reference #{v & 0xFFFFFF} in master '{master_name}'")

    def _load_dial(self, body, flags, name, off):
        r = self.r
        tname, dtype, deleted = None, None, bool(flags & 0x20)
        for sname, sdata in iter_subs(body, off):
            if sname == "NAME":
                tname = cstr(sdata)
            elif sname == "DATA" and sdata:
                dtype = sdata[0]
            elif sname == "DELE":
                deleted = True
        if not tname:
            k = self.nameless_seen[name.lower()] = self.nameless_seen.get(name.lower(), 0) + 1
            if name.lower().endswith(FIXABLE_EXT):
                new, n = PLACEHOLDER_TOPIC, 2
                while new.lower() in self.topics or new.lower() in self.placeholder_used:
                    new, n = f"{PLACEHOLDER_TOPIC} {n}", n + 1
                how = f"named the topic '{new}' so it can be found in the editor"
            else:
                # a master can't be renamed; the patch moves its responses into a topic with this name
                new = f"{PLACEHOLDER_TOPIC} ({name})" + (f" {k}" if k > 1 else "")
                how = f"moved its responses into a topic named '{new}' so they can be found in the editor"
            self.placeholder_used.add(new.lower())
            if name != PATCH_NAME:     # the patch's own nameless topic only holds deletions, on purpose
                r.add("ERROR", name, new, "", f"topic at offset {off} has no name (shown here as '{new}')",
                      fix=(off, ("set_name", new), how))
            tname, key = PLACEHOLDER_TOPIC, ""
        else:
            key = tname.lower()
        topic = self.topics.get(key)
        if dtype not in DIAL_TYPES and not deleted:
            r.add("ERROR", name, tname, "", f"topic has unknown dialogue type {dtype!r}")
        if topic is None:
            topic = Topic(tname, dtype, name)
            topic.key = key
            self.topics[key] = topic
        elif dtype is not None and topic.dtype is not None and dtype != topic.dtype and not deleted:
            r.add("ERROR", name, tname, "",
                  f"changes topic type from {DIAL_TYPES.get(topic.dtype, topic.dtype)} "
                  f"(set by {topic.source}) to {DIAL_TYPES.get(dtype, dtype)}")
        topic.deleted = deleted
        topic.deleted_by = name if deleted else None
        return topic

    def _load_info(self, body, flags, name, off, topic, seen):
        r = self.r
        if topic is None:
            r.add("ERROR", name, "", "", f"INFO record at offset {off} is not preceded by a DIAL topic (orphaned response)",
                  fix=(off, ("delete", "local"), "deleted orphaned response (it belongs to no topic)"))
            return
        info = Info()
        info.source, info.topic, info.dtype, info.off = name, topic.name, topic.dtype, off
        info.deleted = bool(flags & 0x20)
        info.id = None
        pending = None
        for sname, sdata in iter_subs(body, off):
            if sname == "INAM":
                info.id = cstr(sdata)
            elif sname == "PNAM":
                info.prev = cstr(sdata)
            elif sname == "NNAM":
                info.next = cstr(sdata)
            elif sname == "DATA":
                if len(sdata) >= 12:
                    _t, info.disp, info.rank, info.sex, info.pcrank = struct.unpack_from("<B3xibbb", sdata)
                else:
                    r.add("ERROR", name, topic.name, info.id, f"INFO DATA is {len(sdata)} bytes, expected 12")
            elif sname == "ONAM":
                info.actor = cstr(sdata)
            elif sname == "RNAM":
                info.race = cstr(sdata)
            elif sname == "CNAM":
                info.cls = cstr(sdata)
            elif sname == "FNAM":
                info.faction = cstr(sdata)
            elif sname == "ANAM":
                info.cell = cstr(sdata)
                self.info_cells.append((len(self.loaded), name, topic.name, info.id or "", info.cell))
            elif sname == "DNAM":
                info.pcfaction = cstr(sdata)
            elif sname == "SNAM":
                info.sound = cstr(sdata)
            elif sname == "NAME":
                info.text = sdata.decode(ENC, MW_ERRORS).rstrip("\0")
            elif sname == "SCVR":
                if pending is not None:
                    info.conditions.append((pending, None))
                pending = cstr(sdata)
            elif sname in ("INTV", "FLTV"):
                if pending is not None:
                    if len(sdata) >= 4:
                        val = struct.unpack_from("<i" if sname == "INTV" else "<f", sdata)[0]
                    else:
                        val = None
                    info.conditions.append((pending, val))
                    pending = None
            elif sname == "BNAM":
                info.result = sdata.decode(ENC, MW_ERRORS).rstrip("\0")
            elif sname == "QSTN":
                info.qstn = True
            elif sname == "QSTF":
                info.qstf = True
            elif sname == "QSTR":
                info.qstr = True
            elif sname == "DELE":
                info.deleted = True
        if pending is not None:
            info.conditions.append((pending, None))

        if not info.id:
            r.add("ERROR", name, topic.name, "", f"INFO record at offset {off} has no INAM (response ID)",
                  fix=(off, ("delete", "local"), "deleted response with no ID (nothing can reference it)"))
            return
        key = info.id.lower()
        if key in seen:
            r.add("ERROR", name, topic.name, info.id, "response ID appears twice under this topic in the same file",
                  fix=(seen[key], ("delete", "local"), "deleted the earlier duplicate copy (the game only uses the last one)"))
        seen[key] = off

        home = self.info_home.get(key)
        tkey = topic.key
        if home is not None and home != tkey:
            # IDs only need to be unique within a topic; Morrowind.esm reuses them across topics
            r.add("INFO", name, topic.name, info.id,
                  f"response ID is also used under topic '{self.topics[home].name}' (harmless)")
        else:
            self.info_home[key] = tkey
        topic.infos[key] = info
        if name.lower() not in topic.defined_by[key]:
            topic.defined_by[key].append(name.lower())
        topic.events.append((name.lower(), key, info.prev.lower(), info.deleted))
        if not info.deleted:
            topic.file_links[name.lower()][key] = (info.prev.lower(), info)

    # ---- checks on the merged result --------------------------------------

    def _check_pathgrid(self, body, flags, plugin, off):
        label = f"pathgrid at offset {off:#x}"
        try:
            if flags & 0x20:
                return
            name = cstr(first_sub(body, b"NAME") or b"")
            header = first_sub(body, b"DATA") or b""
            if len(header) >= 8:
                x, y = struct.unpack_from("<ii", header)
                label = f"pathgrid '{name}' ({x}, {y})" if name else f"pathgrid ({x}, {y})"
            elif name:
                label = f"pathgrid '{name}'"
            if not has_sub(body, b"DELE"):
                parse_pgrd(body)
        except FormatError as e:
            self.r.add("WARN", plugin, label, "", f"malformed pathgrid: {e}")

    def missing_door_destinations(self):
        for (source, ref), (plugin, cell, label, obj, dest, changed_by) in self.teleport_doors.items():
            if obj.lower() not in self.ids["DOOR"] or self.cell_records[cell][1]:
                continue
            target_key = ("i", dest.lower())
            target = self.cell_records.get(target_key)
            if target is not None and not target[1]:
                continue
            authored = self.authored_cells.get(target_key)
            deleting_mod = authored[0] if authored and authored[1] else None
            if deleting_mod is None and target is not None and not is_our_patch(target[0]):
                deleting_mod = target[0]
            origin = os.path.basename(self.paths.get(source, source))
            door_mod = changed_by if not is_our_patch(changed_by) else origin
            yield {"source": origin, "form": ref, "cell": cell[1] if cell[0] == "i" else f"#{cell[1]},{cell[2]}",
                   "label": label, "id": obj, "destination": dest, "doorMod": door_mod,
                   "destinationMod": deleting_mod, "plugin": plugin}

    def _check_door_destinations(self):
        for door in self.missing_door_destinations():
            plugin, deleting_mod = door["plugin"], door["destinationMod"]
            reason = f"was deleted by '{deleting_mod}'" if deleting_mod else "does not exist"
            changed_by = door["doorMod"]
            attribution = f" (destination last set by '{changed_by}')" if changed_by != plugin else ""
            related = ([deleting_mod] if deleting_mod else []) + ([changed_by] if attribution else [])
            self.r.add("WARN", plugin, f"cell {door['label']}",
                       f"{door['id']} ({door['source'].lower()} #{door['form']:#x})",
                       f"door destination interior '{door['destination']}' {reason}{attribution}",
                       related_plugins=related)

    def _check_npc_links(self):
        for at, plugin, npc, links in self.npc_links.values():
            present = {sub for sub, target in links if target}
            for sub in ("CNAM", "RNAM"):
                if sub not in present:
                    self.r.add("WARN", plugin, f"NPC '{npc}'", "", f"has no {self.NPC_LINKS[sub][1]} ({sub})")
            for sub, target in dict.fromkeys(links):
                if not target:
                    continue
                tag, label = self.NPC_LINKS[sub]
                events = self.obj_events.get(target.lower(), ())
                typed = [(i, source, deleted) for i, source, kind, deleted in events if kind == tag]
                if not typed or typed[-1][2]:
                    continue                       # it doesn't exist (or is deleted): _check_dangling_refs has it
                before = next((row for row in reversed(typed) if row[0] <= at), None)
                if before is not None and not before[2]:
                    continue
                related = (next(source for i, source, deleted in typed if i > at and not deleted),)
                reason = f"loads too late (first available after '{plugin}' in '{related[0]}')"
                self.r.add("WARN", plugin, f"NPC '{npc}'", "", f"{label} '{target}' {reason}",
                           related_plugins=related)

    def _check_land_seams(self):
        for (x, y), (at, plugin, edges) in self.land_edges.items():
            for neighbor, start, other_start in (((x + 1, y), 65, 0), ((x, y + 1), 195, 130)):
                other = self.land_edges.get(neighbor)
                if other is None:
                    continue
                other_at, other_plugin, other_edges = other
                delta = max(abs(a - b) for a, b in zip(edges[start:start + 65],
                                                       other_edges[other_start:other_start + 65]))
                if delta <= SEAM_INVISIBLE or max(max(edges[start:start + 65]),
                                                  max(other_edges[other_start:other_start + 65])) < 0:
                    continue                     # one height step (rounding), or all of it under water
                if delta:
                    primary, partner = (plugin, other_plugin) if at >= other_at else (other_plugin, plugin)
                    self.r.add("WARN", primary, f"LAND ({x}, {y}) / {neighbor}", "",
                               f"shared edge differs by up to {delta:g} game units "
                               f"('{plugin}' at ({x}, {y}), '{other_plugin}' at {neighbor})",
                               related_plugins=(partner,))

    def check(self, sound_files):
        r = self.r
        self._check_item_refs()
        self._check_dangling_refs()
        self._check_npc_links()
        self._check_door_destinations()
        self._check_land_seams()
        self._check_script_cells()
        self._check_load_time_cells()
        self._restore_blanked_cells()
        self._check_cell_kind_clash()
        self._check_leveled()
        if self.assets is not None:
            self._check_models()
        self._check_refs()
        self._check_ownership()
        self._check_reference_id_fields()
        self._check_missing_placed()
        self._master_guard()
        self._check_headers()
        self._check_scripts()
        self._check_placed()
        quest_stages = defaultdict(set)
        for tkey, t in self.topics.items():
            if t.dtype == JOURNAL:
                for info in t.infos.values():
                    if not info.deleted:
                        quest_stages[tkey].add(info.disp)

        for tkey, t in self.topics.items():
            if t.deleted:
                continue
            live = [i for i in t.infos.values() if not i.deleted]
            if not live:
                r.add("INFO", t.source, t.name, "", "topic has no live responses")
            self._check_chain(t)
            self._check_hidden(t)
            stage_seen = {}
            for info in live:
                self._check_info(info, t, quest_stages, sound_files)
                if t.dtype == JOURNAL:
                    if info.disp in stage_seen:
                        r.add("INFO", info.source, t.name, info.id,
                              f"journal index {info.disp} is also used by response {stage_seen[info.disp]}")
                    else:
                        stage_seen[info.disp] = info.id

    def _check_chain(self, t):
        r = self.r
        infos = t.infos
        for key, info in infos.items():
            if info.deleted:
                continue
            for field, val, sev in (("previous (PNAM)", info.prev, "ERROR"), ("next (NNAM)", info.next, "INFO")):
                if not val:
                    continue
                target = infos.get(val.lower())
                relink = None
                if field.startswith("previous"):
                    relink = (info.off, ("relink", frozenset({key})), "re-linked to a valid previous response")
                if val.lower() == key:
                    r.add("ERROR", info.source, t.name, info.id, f"{field} link points to itself",
                          fix=relink if relink else (info.off, ("set_next", ""), "cleared self-pointing next link"))
                elif target is None:
                    r.add(sev, info.source, t.name, info.id,
                          f"{field} link points to '{val}', which does not exist in this topic", fix=relink)
                elif target.deleted:
                    if not field.startswith("previous"):
                        # the game places responses by PNAM; a stale NNAM does nothing
                        r.add("INFO", info.source, t.name, info.id, f"{field} link points to '{val}', which has been deleted")
                        continue
                    # walk back past deleted responses to the slot the deleted one occupied
                    cur, seen = val.lower(), set()
                    while cur and cur in infos and infos[cur].deleted and cur not in seen:
                        seen.add(cur)
                        cur = infos[cur].prev.lower()
                    if not cur or (cur in infos and not infos[cur].deleted and cur != key):
                        new = infos[cur].id if cur else ""
                        fix = (info.off, ("set_prev", new),
                               f"re-linked to '{new}', the response before the deleted one" if new
                               else "moved to the top of the topic, where the deleted response was")
                    else:
                        fix = (info.off, ("relink", frozenset({key})), "re-linked to a valid previous response")
                    r.add("ERROR", info.source, t.name, info.id,
                          f"{field} link points to '{val}', which has been deleted (a later plugin deleted it): "
                          f"the game's list of responses can end up in a circle, freezing it in an endless loop "
                          f"when it picks a response from this topic", fix=fix, related_plugins=(target.source,))
        # Loops in the PNAM chain. The game places each response as it loads,
        # file by file, so links from different plugins can never deadlock;
        # a plugin that re-orders master responses is normal. Only a circle
        # made entirely of one plugin's own links is a real error.
        for plugin, links in t.file_links.items():
            reported, walked = set(), set()
            for start in links:
                if start in walked:                 # an earlier walk went through here: nothing new beyond it
                    continue
                path, cur, seen_here = [], start, set()
                while cur and cur in links and cur not in seen_here and cur not in walked:
                    seen_here.add(cur)
                    path.append(cur)
                    cur = links[cur][0]
                walked |= seen_here
                if cur and cur in seen_here:
                    loop = frozenset(path[path.index(cur):])
                    if len(loop) > 1 and loop not in reported:   # self-links are reported above
                        reported.add(loop)
                        first = links[cur][1]
                        r.add("ERROR", first.source, t.name, first.id,
                              f"this plugin's own previous-entry (PNAM) links form a loop of {len(loop)} response(s)",
                              fix=(first.off, ("relink", loop), "broke the loop by re-linking to a response outside it"))

    @staticmethod
    def _merged_order(t, skip=None):
        """The topic's responses in the order the game ends up with (without plugin skip), record by record in load
        order: a new response goes right after its previous one (PNAM), first when it names none, last when the one
        it names isn't loaded (yet); a response already there is changed where it stands, whatever its new PNAM
        says; a deleted one leaves. (Seen in game: Improved Inns Expanded's bed question, a vanilla response it
        re-links below its new answers, still answers first, so every answer loops back to it.)"""
        order, there = [], set()
        for pl, key, prev, dele in t.events:
            if pl == skip:
                continue
            if dele:
                if key in there:
                    order.remove(key)
                    there.discard(key)
                continue
            if key in there:
                continue
            if not prev:
                order.insert(0, key)
            elif prev in there:
                order.insert(order.index(prev) + 1, key)
            else:
                order.append(key)
            there.add(key)
        return order

    @staticmethod
    def _covers(a, b):
        """Is response a always a match wherever response b is (so a, above b, is picked and b never)?"""
        for f in ("actor", "race", "cls", "faction", "cell", "pcfaction"):
            v = getattr(a, f).lower()
            if v and v != getattr(b, f).lower():
                return False
        if a.sex != -1 and a.sex != b.sex or a.disp > b.disp:
            return False
        if a.rank != -1 and b.rank < a.rank or a.pcrank != -1 and b.pcrank < a.pcrank:
            return False
        return set(a.conditions) <= set(b.conditions)

    def _check_hidden(self, t):
        """A response from another plugin, above this one in the merged topic, that matches wherever this one does:
        the game picks the first match, so this one is never shown. Shared topic names are normal; this is the
        problem they can cause. Also plans what --multipatch moves (hidden_moves)."""
        if t.dtype not in (0, 2, 3) or len(t.file_links) < 2:          # topics, greetings, persuasion
            return
        ours = MULTI_PATCH_NAME.lower()
        for key, a in self._hiders(t, self._merged_order(t)):
            b = t.infos[key]
            if b.source.lower() == ours:                # our own moved copy: its original's report covers it
                continue
            self.r.add("WARN", b.source, t.name, b.id,
                       f"never shown: '{a.id}' from {a.source} sits above it in this topic and matches "
                       f"wherever it does (the game picks the first match)", related_plugins=(a.source,))
        # planned on the order without our own Multipatch, so a rebuild makes the same moves
        skip = ours if ours in t.file_links or any(pl == ours for pl, *_r in t.events) else None
        pos = self._merged_order(t, skip=skip)
        moves = self._relinks(t, pos, skip) + self._plan_moves(t, pos, skip)
        if moves:
            self.hidden_moves.append((t, moves))

    def _info(self, t, key, skip=None):
        """The response as the last plugin other than skip has it (our Multipatch deletes what it moves)."""
        if skip:
            for pl in reversed(t.defined_by.get(key, ())):
                if pl != skip and key in t.file_links.get(pl, {}):
                    return t.file_links[pl][key][1]
        return t.infos[key]

    def _speaks(self, x):
        return not (x.actor and self.placed.get(x.actor.lower(), 0) <= 0)   # "dialog placeholder" markers don't

    def _hiders(self, t, order, skip=None):
        """[(hidden key, the Info above that hides it)] in merged order."""
        # a covers b only when each filter field of a is empty or b's own: the responses above are grouped by
        # those fields, and only the (at most 64) groups that can cover b are searched, not every line above it
        # (comparing each with all above took 17 minutes a scan on a 900-plugin list)
        fields = ("actor", "race", "cls", "faction", "cell", "pcfaction")
        groups, mod_above, out, n = defaultdict(list), False, [], 0
        for key in order:
            b = self._info(t, key, skip)
            if not self._speaks(b):
                continue
            sig = tuple(getattr(b, f).lower() for f in fields)
            official = b.source.lower() in OFFICIAL_MASTERS
            if not official or mod_above:                               # official lines among themselves are fine
                src, best = b.source.lower(), None
                for g in itertools.product(*((("", v) if v else ("",)) for v in sig)):
                    for i, x in groups.get(g, ()):
                        if best is not None and i >= best[0]:
                            break
                        if x.source.lower() != src and self._covers(x, b):
                            best = (i, x)
                            break
                if best is not None:
                    out.append((key, best[1]))
            groups[sig].append((n, b))
            n += 1
            mod_above = mod_above or not official
        return out

    def _relinks(self, t, pos, skip=None):
        """A plugin that changes an existing response and links it (PNAM) after a response newer than it (one first
        added later in the load order, as by that plugin or its add-on) means to move it there; the game changes it
        where it stands instead. [(key, new previous key)], applied to pos."""
        first = {}
        for i, (pl, k, _p, _d) in enumerate(t.events):
            if pl != skip:
                first.setdefault(k, i)
        moves = []
        for key in list(pos):
            defs = [pl for pl in t.defined_by.get(key, ()) if pl != skip and key in t.file_links.get(pl, {})]
            if len(defs) < 2:
                continue
            prev = t.file_links[defs[-1]][key][0]
            if not prev or prev not in pos or prev == key or first.get(prev, -1) < first.get(key, -1):
                continue
            i = pos.index(key)
            if i > 0 and pos[i - 1] == prev:
                continue
            pos.remove(key)
            pos.insert(pos.index(prev) + 1, key)
            moves.append((key, prev))
        return moves

    def _plan_moves(self, t, pos, skip=None):
        """Catch-all responses to move right below the last line each one hides, [(key, new previous key)], only
        when every line it passes is one it already beat (stricter or the same) or one that never speaks: the
        lines it hid then get their turn and nothing else changes. Applied to pos."""
        by_hider = defaultdict(list)
        for key, a in self._hiders(t, pos, skip):
            by_hider[a.id.lower()].append(key)
        moves = []
        for a_key in [k for k in pos if k in by_hider]:
            i = pos.index(a_key)
            j = max(pos.index(b) for b in by_hider[a_key])
            a = self._info(t, a_key, skip)
            if j <= i or not all(not self._speaks(self._info(t, k, skip)) or self._covers(a, self._info(t, k, skip))
                                 for k in pos[i + 1:j + 1]):
                continue
            target = pos[j]
            pos.remove(a_key)
            pos.insert(pos.index(target) + 1, a_key)
            moves.append((a_key, target))
        return moves

    def _exists(self, tags, value):
        return any(value.lower() in self.ids[tg] for tg in tags)

    def _cell_exists(self, value):
        v = value.lower()
        key = (len(self.cell_names), len(self.region_names))
        cache = getattr(self, "_cell_union", None)
        if cache is None or cache[0] != key:         # build the union once, not on every call
            cache = (key, sorted(self.cell_names | self.region_names))
            self._cell_union = cache
        i = bisect.bisect_left(cache[1], v)          # the first name >= v is the only one that can start with it
        return i < len(cache[1]) and cache[1][i].startswith(v)

    def _check_info(self, info, t, quest_stages, sound_files):
        r = self.r

        shared = len(set(t.defined_by.get((info.id or "").lower(), []))) > 1

        def add(sev, msg, op=None, desc=None, *, related_plugins=()):
            if op is not None and op[0] == "delete" and op != ("delete", "local") and shared:
                # other plugins have this response too: deleting it takes a link out of the middle of the
                # game's response chain, and a plugin still pointing at it can freeze the game in a loop.
                # One that can never play is harmless left in place.
                if sev in ("ERROR", "WARN"):
                    sev = "INFO"                 # nothing to do about it: it never plays, and stays harmless
                msg += " (left in place: other plugins have this response too, and deleting it can freeze " \
                       "the game's list of responses; it still never plays)"
                op = desc = None
            r.add(sev, info.source, t.name, info.id, msg, fix=(info.off, op, desc) if op else None,
                  related_plugins=related_plugins)

        DELETE = ("delete",)
        never = "deleted response: its filter names something that doesn't exist, so it can never play"

        # speaker filters
        if info.actor and not self._exists(ACTOR_TAGS, info.actor):
            add("ERROR", f"speaker ID (ONAM) '{info.actor}' is not an NPC or creature", DELETE, never,
                related_plugins=self._bug_sources(info.actor))
        if info.race and not self._exists({"RACE"}, info.race):
            add("ERROR", f"race filter '{info.race}' does not exist", DELETE, never,
                related_plugins=self._bug_sources(info.race))
        if info.cls and not self._exists({"CLAS"}, info.cls):
            add("ERROR", f"class filter '{info.cls}' does not exist", DELETE, never,
                related_plugins=self._bug_sources(info.cls))
        if info.faction and info.faction.lower() not in BUILTIN_IDS and not self._exists({"FACT"}, info.faction):
            add("ERROR", f"faction filter '{info.faction}' does not exist", DELETE, never,
                related_plugins=self._bug_sources(info.faction))
        if info.pcfaction and info.pcfaction.lower() not in BUILTIN_IDS and not self._exists({"FACT"}, info.pcfaction):
            add("ERROR", f"PC faction filter '{info.pcfaction}' does not exist", DELETE, never,
                related_plugins=self._bug_sources(info.pcfaction))
        if info.cell and info.cell.lower() not in self.cell_names:
            if info.cell.lower() in self.region_names:
                add("INFO", f"cell filter '{info.cell}' is a region name, not a cell; "
                            f"the game may warn 'Cell not found' at load")
            else:
                self.dangling_report += 1          # reported only (see _check_dangling_refs)
                add("WARN", f"cell filter '{info.cell}' does not name an existing cell; "
                            f"the game warns 'Cell not found' at load")
        if info.rank != -1 and not info.faction:
            add("INFO", f"rank filter {info.rank} is set but there is no faction filter (checks the speaker's own faction)")
        if info.sex not in (-1, 0, 1):
            add("ERROR", f"sex filter has invalid value {info.sex}")
        if t.dtype != JOURNAL and not (0 <= info.disp <= 100):
            add("WARN", f"disposition filter {info.disp} is outside 0-100")
        if t.dtype != JOURNAL and (info.qstn or info.qstf or info.qstr):
            for flag, on in (("QSTN", info.qstn), ("QSTF", info.qstf), ("QSTR", info.qstr)):
                if on:
                    add("ERROR", f"quest flag {flag} set on a non-journal response",
                        ("drop_sub", flag), f"removed the {flag} quest flag (it does nothing outside a journal)")

        # conditions
        for raw, value in info.conditions:
            self._check_condition(info, raw, value, add)

        # result script
        if info.result:
            self._check_result(info.result, quest_stages, add)

        # voice / sound file
        if info.sound and sound_files is not None:
            p = ("sound/" + info.sound.replace("\\", "/")).lower()
            if p not in sound_files:
                if t.dtype == 1:
                    add("ERROR", f"sound file 'Sound\\{info.sound}' not found in Data Files or any loaded BSA",
                        DELETE, "deleted voice response whose sound file doesn't exist")
                else:
                    add("ERROR", f"sound file 'Sound\\{info.sound}' not found in Data Files or any loaded BSA",
                        ("drop_sub", "SNAM"), "removed the missing sound file; the text still plays")
            else:
                bad = sound_file_problem(p.replace("/", os.sep))
                if bad:
                    add("ERROR", f"sound file 'Sound\\{info.sound}' {bad}: the game can freeze or crash playing it",
                        ("drop_sub", "SNAM"), "stopped it using the broken sound file; the text still shows")

        if not info.text.strip() and t.dtype in (0, 2, 3) and not info.result.strip():
            add("INFO", "response has no text and no result script")
        if t.dtype == JOURNAL and info.qstn and not info.text.strip():
            add("ERROR", "the quest's name entry has no text (the game logs 'QuestName info in Journal ... has no "
                         "name string', and the quest has no title in the journal)",
                ("set_text", t.name), f"gave the quest its topic's name, '{t.name}'")

    @staticmethod
    def _zero_passes(op, value):
        """Would a count/index of 0 pass this comparison?"""
        return {"0": 0 == value, "1": 0 != value, "2": 0 > value,
                "3": 0 >= value, "4": 0 < value, "5": 0 <= value}[op]

    def _check_condition(self, info, raw, value, add):
        drop = ("drop_cond", raw)
        if len(raw) < 5:
            add("ERROR", f"malformed condition '{raw}'", drop, "removed the unreadable condition")
            return
        idx, ctype, op, cname = raw[0], raw[1], raw[4], raw[5:]
        label = CONDITION_TYPES.get(ctype)
        if idx not in "012345" or label is None or op not in COMPARE_OPS:
            add("ERROR", f"malformed condition '{raw}'", drop, "removed the unreadable condition")
            return
        if value is None:
            add("ERROR", f"condition {int(idx) + 1} ({label} {cname}) has no comparison value",
                drop, "removed the condition that has no value to compare against")
            return
        if ctype == "1":
            return
        if not cname:
            add("ERROR", f"condition {int(idx) + 1} ({label}) has no variable/ID name",
                drop, "removed the condition that names nothing")
            return
        n = cname.lower()

        def zero_based(msg, what, related_plugins=()):
            # Counts of a missing item/actor, or the index of a missing quest, are always 0.
            if self._zero_passes(op, value):
                add("ERROR", msg, drop, f"removed the condition: {what} is always 0, so it always passes",
                    related_plugins=related_plugins)
            else:
                add("ERROR", msg, ("delete",), f"deleted response: {what} is always 0, so the condition can never pass",
                    related_plugins=related_plugins)

        if ctype == "2" and n not in self.ids["GLOB"]:
            add("ERROR", f"condition uses global '{cname}', which does not exist", ("delete",),
                "deleted response: it depends on a global variable that doesn't exist",
                related_plugins=self._bug_sources(cname))
        elif ctype == "4":
            jt = self.topics.get(n)
            if jt is None or jt.deleted:
                zero_based(f"condition checks journal '{cname}', which does not exist", f"the index of missing quest '{cname}'",
                           (jt.deleted_by,) if jt else ())
            elif jt.dtype != JOURNAL:
                add("ERROR", f"condition checks journal '{cname}', but that topic is a {DIAL_TYPES.get(jt.dtype)}",
                    related_plugins=(jt.source,))
        elif ctype == "5":
            if not self._exists(ITEM_TAGS, cname):
                if n in self.all_ids:
                    add("WARN", f"item condition names '{cname}', which is a {self.all_ids[n]} rather than an item",
                        related_plugins=self._bug_sources(cname))
                else:
                    zero_based(f"item condition names '{cname}', which does not exist", f"the count of missing item '{cname}'",
                               self._bug_sources(cname))
        elif ctype == "6":
            if not self._exists(ACTOR_TAGS, cname):
                zero_based(f"Dead condition names '{cname}', which is not an NPC or creature", f"the death count of missing actor '{cname}'",
                           self._bug_sources(cname))
        elif ctype in "789A":
            table = {"7": ACTOR_TAGS, "8": {"FACT"}, "9": {"CLAS"}, "A": {"RACE"}}[ctype]
            if not self._exists(table, cname):
                add("ERROR", f"{label} condition names '{cname}', which does not exist",
                    drop, f"removed the condition: nothing can be '{cname}', so '{label}' always passes",
                    related_plugins=self._bug_sources(cname))
        elif ctype == "B" and not self._cell_exists(cname):
            add("WARN", f"Not Cell condition names '{cname}', which matches no cell or region")
        elif ctype in "3C" and info.actor and self._exists(ACTOR_TAGS, info.actor):
            script = self.actor_script.get(info.actor.lower())
            if script is None:
                # "Not Local" on a missing variable always passes (vanilla NoLore pattern); "Local" can never pass
                if ctype == "3":
                    add("ERROR", f"Local condition on '{cname}', but speaker '{info.actor}' has no script",
                        ("delete",), "deleted response: the speaker has no script, so this Local condition can never pass",
                        related_plugins=self._bug_sources(info.actor))
                else:
                    add("INFO", f"{label} condition on '{cname}', but speaker '{info.actor}' has no script")
            elif script in self.script_locals and n not in self.script_locals[script]:
                message = f"{label} condition on '{cname}', which is not declared in speaker's script '{script}'"
                script_source = self.script_src.get(script)
                if script_source:
                    message += f"{SCRIPT_SOURCE_NOTE}{script_source[0]})"
                if ctype == "3":
                    add("ERROR", message, ("delete",),
                        f"deleted response: '{script}' has no variable '{cname}', so this Local condition can never pass",
                        related_plugins=self._bug_sources(info.actor, script))
                else:
                    add("INFO", message)

    RESULT_TARGET = r'^\s*(?:(?:"[^"]+"|[^\s;"<>]+?)\s*->\s*)?'
    RE_ADDTOPIC = re.compile(RESULT_TARGET + r'AddTopic[\s,]+(?:"([^"]+)"|([^\s,;"]+))', re.I)
    RE_JOURNAL = re.compile(RESULT_TARGET + r'(?:Journal|SetJournalIndex)[\s,]+'
                            r'(?:"([^"]+)"|([^\s,;"]+))[\s,]+(-?\d+)(?=\s|;|$)', re.I)

    def _check_result(self, script, quest_stages, add):
        for full in script.splitlines():
            line = full
            comment = ("comment", full)
            cdesc = f"commented out result-script line: {full.strip()}"
            for m in self.RE_ADDTOPIC.finditer(line):
                name = (m.group(1) or m.group(2)).strip()
                t = self.topics.get(name.lower())
                if t is None or t.deleted:
                    add("ERROR", f"result script adds topic '{name}', which does not exist", comment, cdesc,
                        related_plugins=(t.deleted_by,) if t else ())
                elif t.dtype != 0:
                    add("ERROR", f"result script adds topic '{name}', which is a {DIAL_TYPES.get(t.dtype)}, not a Topic", comment, cdesc,
                        related_plugins=(t.source,))
            for m in self.RE_JOURNAL.finditer(line):
                name = (m.group(1) or m.group(2)).strip()
                stage = int(m.group(3))
                t = self.topics.get(name.lower())
                if t is None or t.deleted:
                    add("ERROR", f"result script sets journal '{name}', which does not exist", comment, cdesc,
                        related_plugins=(t.deleted_by,) if t else ())
                elif t.dtype != JOURNAL:
                    add("ERROR", f"result script sets journal '{name}', which is a {DIAL_TYPES.get(t.dtype)}", comment, cdesc,
                        related_plugins=(t.source,))
                elif stage not in quest_stages.get(name.lower(), ()):
                    add("INFO", f"result script sets journal '{name}' to index {stage}, which has no entry")


# --------------------------------------------------------------------------
# Load order and archives
# --------------------------------------------------------------------------


REPAIRING_INI = []


def split_exact_groups(args):
    """[Exact] groups from the rules file that the sort can keep together but that are apart in the
    current load order (usually because one of them was resaved and got today's date, which makes
    it load last). [(source, members, [(plugin between, date)], [(member, date) with a new date])]"""
    if getattr(args, "plugins", None) or getattr(args, "openmw_cfg", None):
        return []
    game_dir = os.path.dirname(os.path.abspath(args.data_dir))
    rules_path = MP.state_path(game_dir, RULES_FILE)
    if not os.path.exists(rules_path):
        return []
    exact = [r for r in parse_rules(rules_path)[0] if r[0] == "exact"]
    if not exact:
        return []
    quiet = Report()
    with open(os.devnull, "w") as devnull:
        with redirect_stderr(devnull):
            plugins = resolve(args, quiet)[0]
    names = [n for n, _p in plugins]
    low = [n.lower() for n in names]
    paths = dict(plugins)
    _order, notes = compute_order(plugins, [exact], names)
    grid = lambda t: (int(t) - DATE_BASE) % 86400 == 0 and int(t) >= DATE_BASE
    out = []
    for src, members, problem, _missing in notes.get("exact", []):
        if problem or len(members) < 2:
            continue
        idx = [low.index(m.lower()) for m in members]
        if idx == list(range(idx[0], idx[0] + len(idx))):
            continue
        lo, hi = min(idx), max(idx)
        between = [(names[i], os.path.getmtime(paths[names[i]])) for i in range(lo, hi + 1) if i not in idx]
        fresh = [(m, os.path.getmtime(paths[m])) for m in members if not grid(os.path.getmtime(paths[m]))]
        out.append((src, members, between, fresh))
    return out


def drop_grass_plugins(plugin_paths):
    """(kept, left out): an MGE XE grass plugin is read by the distant land generator from Data Files\\Grass and
    never loaded by the game. One in the load order (put in Data Files by mistake) is never checked, sorted,
    fixed or patched. Each plugin's record tags are skimmed first: anything but STAT/ACTI/CELL rules it out."""
    import struct
    grass_tags = {b"TES3", b"STAT", b"ACTI", b"CELL"}

    def only_grass_tags(path):
        try:
            with open(path, "rb") as f:
                while True:
                    head = f.read(16)
                    if len(head) < 16:
                        return True
                    if head[:4] not in grass_tags:
                        return False
                    f.seek(struct.unpack_from("<I", head, 4)[0], 1)
        except OSError:
            return False

    kept, dropped = [], []
    for p in plugin_paths:
        if p.lower().endswith(".esp") and only_grass_tags(p):
            try:
                from vortex_tidy import is_grass_plugin
            except ImportError:
                is_grass_plugin = None
            if is_grass_plugin is not None and is_grass_plugin(p):
                dropped.append(p)
                continue
        kept.append(p)
    return kept, dropped


def resolve(args, report):
    """Return (list of (name, path) in load order, list of BSA paths)."""
    data_dirs = [args.data_dir]
    plugin_names, bsa_names = None, None
    preserve_order = False

    if args.plugins:
        plugin_names, preserve_order = list(args.plugins), True
    elif args.openmw_cfg:
        plugin_names, bsa_names, preserve_order = [], [], True
        with open(args.openmw_cfg, "r", encoding="utf-8-sig", errors="replace") as f:
            for line in f:
                s = line.strip()
                if "=" not in s or s.startswith("#"):
                    continue
                k, v = (x.strip() for x in s.split("=", 1))
                v = v.strip('"')
                if k == "content":
                    plugin_names.append(v)
                elif k == "data":
                    data_dirs.append(os.path.expandvars(os.path.expanduser(v)))
                elif k == "fallback-archive":
                    bsa_names.append(v)
        if "morrowind.bsa" not in (b.lower() for b in bsa_names):
            bsa_names.insert(0, "Morrowind.bsa")
    else:
        ini = default_ini(args)
        plugin_names = read_load_order(args)
        if plugin_names is not None:
            sec = read_ini_sections(ini) if os.path.isfile(ini) else {}
            bsa_names = ["Morrowind.bsa"] + [v for k, v in sec.get("archives", []) if k.lower().startswith("archive")]
            print(f"Load order from {LOAD_ORDER_FILE}", file=sys.stderr)

    lookup = {}
    for d in reversed(data_dirs):   # later data= folders win in OpenMW; first dir is primary
        lookup.update(index_dir(d))

    if plugin_names is None:
        plugin_paths = [p for n, p in lookup.items() if n.endswith((".esm", ".esp", ".omwaddon", ".omwgame"))]
        bsa_paths = [p for n, p in lookup.items() if n.endswith(".bsa")]
    else:
        plugin_paths, bsa_paths = [], []
        total, _cut = game_files_overflow(plugin_names)
        for i, n in enumerate(plugin_names):
            p = lookup.get(n.lower())
            if p:
                plugin_paths.append(p)
                continue
            longer = [k for k in lookup if k.startswith(n.lower()) and k.endswith((".esp", ".esm"))]
            if i == len(plugin_names) - 1 and total >= INI_SECTION_LIMIT - 64 and len(longer) == 1:
                report.add("ERROR", n, "", "",
                           f"listed in the load order, but the name is cut off (the file is "
                           f"'{os.path.basename(lookup[longer[0]])}'): the [Game Files] list reached Windows' "
                           f"{INI_SECTION_LIMIT:,}-character ini section limit, so Vortex cut it here and dropped "
                           f"every plugin after it. Use fewer plugins (--auto-merge; still over: --merge-plan, then --merge), then --add-all-esp")
            else:
                report.add("ERROR", n, "", "", "listed in the load order but not found in Data Files")
        for n in bsa_names or []:
            p = lookup.get(n.lower())
            if p:
                bsa_paths.append(p)

    plugin_paths, grass = drop_grass_plugins(plugin_paths)
    if grass:
        print("MGE XE grass plugin(s) left out of this run (they belong in Data Files\\Grass, not the load "
              "order): " + ", ".join(os.path.basename(p) for p in grass), file=sys.stderr)
    if not args.openmw_cfg and len(plugin_paths) > PLUGIN_LIMIT:    # OpenMW has no such limit
        report.add("WARN", os.path.basename(plugin_paths[PLUGIN_LIMIT]), "", "",
                   f"plugin #{PLUGIN_LIMIT + 1} of {len(plugin_paths)} in the load order: MWSE/MGE XE load at most "
                   f"{PLUGIN_LIMIT}, so it and every plugin after it won't load. Turn some off or merge them "
                   f"(--auto-merge; still over: --merge-plan, then --merge)")
    if not preserve_order:
        plugin_paths = sort_vanilla(plugin_paths)
    return [(os.path.basename(p), p) for p in plugin_paths], bsa_paths, data_dirs


def grass_plugin_paths(game_dir):
    """Plugins MGE XE lists as generator-only grass (never meant to be in the load order)."""
    toml = os.path.join(game_dir, "mgeXE.toml")
    out = set()
    try:
        text = open(toml, "r", encoding="utf-8", errors="replace").read()
    except OSError:
        return out
    m = re.search(r"^\s*grass_plugins\s*=\s*\[(.*?)\]", text, re.S | re.M)
    if m:
        for q in re.findall(r"'([^']+)'|\"([^\"]+)\"", m.group(1)):
            p = q[0] or q[1]
            out.add(os.path.normcase(os.path.abspath(p)))
    return out


def run_add_all_esp(args):
    """Put every .esm/.esp in Data Files into the load order (mwdialog_load_order.txt), masters first,
    then by date."""
    data_dir = os.path.abspath(args.data_dir)
    game_dir = os.path.dirname(data_dir)
    current = read_load_order(args)
    if current is None:
        current = []

    grass = grass_plugin_paths(game_dir)
    away = merged_away(game_dir, data_dir)
    turned_off = {n.lower() for n in read_disabled(game_dir)}
    redundant_off = {n.lower() for n in read_redundant(game_dir)[0]}
    found, skipped, merged_skip, off_skip, red_skip = [], [], [], [], []
    for fn in os.listdir(data_dir):
        p = os.path.join(data_dir, fn)
        if not fn.lower().endswith((".esm", ".esp")) or not os.path.isfile(p):
            continue
        if os.path.normcase(os.path.abspath(p)) in grass:
            skipped.append(fn)
            continue
        if fn.lower() in away:
            merged_skip.append(fn)
            continue
        if fn.lower() in turned_off:
            off_skip.append(fn)
            continue
        if fn.lower() in redundant_off:
            red_skip.append(fn)
            continue
        found.append(p)
    order = [os.path.basename(p) for p in sort_vanilla(found)]

    on_disk = {n.lower() for n in order}
    active = {n.lower() for n in current}
    added = [n for n in order if n.lower() not in active]
    missing = [n for n in current if n.lower() not in on_disk]

    print(f"{MP.state_path(game_dir, LOAD_ORDER_FILE)}")
    print(f"  {len(current)} plugins active now, {len(order)} .esm/.esp in Data Files")
    print(f"  {len(added)} to add, {len(missing)} listed but not in Data Files (dropped), "
          f"{len(skipped)} MGE XE grass plugins left out")
    for n in added:
        print(f"    + {n}")
    for n in missing:
        print(f"    - {n} (not in Data Files)")
    for n in skipped:
        print(f"    ~ {n} (grass plugin, generator only)")
    if merged_skip:
        print(f"  {len(merged_skip)} plugin(s) left out because a merged plugin replaces them ({MERGE_RECORD})")
    if off_skip:
        print(f"  {len(off_skip)} plugin(s) left out because --fix turned them off as doubled ({DISABLED_RECORD}; "
              f"--reenable puts them back)")
    if red_skip:
        print(f"  {len(red_skip)} plugin(s) left out because --redundant turned them off ({REDUNDANT_RECORD}; "
              f"--redundant-undo puts them back)")
    for line in plugin_limit_notes(len(order)):
        print("  " + line)
    if not added and not missing and [n.lower() for n in current] == [n.lower() for n in order]:
        print("  Nothing to change.")
        return 0
    if args.dry_run:
        print(f"  Dry run: {LOAD_ORDER_FILE} not changed.")
        return 0
    bak = write_load_order(game_dir, order, "--add-all-esp")
    print(f"  Wrote {len(order)} plugins, masters first then by date (old list saved as {bak}).")
    return 0


STEAM_APPID = "22320"          # The Elder Scrolls III: Morrowind GOTY on Steam
REFUSED_MASTERS = 3            # --play's exit code when a plugin's master is missing, off or loads after it
PLAY_REFUSED_KEYS = {REFUSED_MASTERS: "masters", MH.REFUSED: "hash_check", MH.REFUSED_PLUGINS: "plugins_changed",
                     MH.REFUSED_SORT: "sort_needed"}


def play_refused(code):
    """The first line of a --play refusal (exit 3-6), for wrappers: PLAY_REFUSED <code> <reason_key>, on stderr
    like the human text that follows it unchanged. Keys: PLAY_REFUSED_KEYS."""
    print(f"PLAY_REFUSED {code} {PLAY_REFUSED_KEYS[code]}", file=sys.stderr)


PLAY_REQUEST = []              # set by main() when --play was given; the game starts after main() returns
GAME_STARTED = []              # --play on its own started the game inside main()


def launch_game(args):
    """Start Morrowind.exe directly (no Launcher), the way Vortex does.

    The Steam copy of Morrowind.exe hands itself back to Steam when it is started on its own,
    and Steam then opens its launch target, the Morrowind Launcher. Setting SteamAppId (and
    SteamGameId) in the environment tells it that Steam already started it, so it runs."""
    game_dir = os.path.dirname(os.path.abspath(args.data_dir))
    exe = os.path.join(game_dir, args.exe)
    if not os.path.isfile(exe):
        print(f"--play: {exe} not found", file=sys.stderr)
        return 2
    # the load order lives in mwdialog_load_order.txt; the game reads Morrowind.ini, so it gets the list now
    order = read_load_order(args)
    if order is None:                           # no list at all: never start the game on a guessed order
        print(f"--play: NOT starting the game: no {LOAD_ORDER_FILE} and no {default_ini(args)}, so the load order "
              f"is unknown. Run the game once from its own launcher, or pass --ini.", file=sys.stderr)
        return 2
    listed = list(order or [])                  # before filtering: a recorded patch still listed must be there
    if order:                                   # a listed plugin that isn't there is left out of the ini
        lookup = index_dir(os.path.abspath(args.data_dir))
        gone = [n for n in order if n.lower() not in lookup]
        if gone:
            print(f"--play: {len(gone)} plugin(s) in {LOAD_ORDER_FILE} aren't in Data Files and are left out: "
                  + ", ".join(gone[:6]) + (" ..." if len(gone) > 6 else ""))
            order = [n for n in order if n.lower() in lookup]
    if len(order) > PLUGIN_LIMIT:
        for line in plugin_limit_notes(len(order)):
            print("--play: " + line, file=sys.stderr)
    if order and not getattr(args, "play_anyway", False):
        problems = check_masters_for_play(args, order)
        if problems:
            missing = [p for p in problems if "not in the load order" in p or "isn't in Data Files" in p
                       or "not in Data Files" in p]
            late = [p for p in problems if "loads after it" in p]
            other = [p for p in problems if p not in missing and p not in late]
            play_refused(REFUSED_MASTERS)
            print("--play: NOT starting the game. The load order has problems the game would stop on "
                  "(\"Required master file not found\") or load wrongly:", file=sys.stderr)
            if missing:
                print(f"\n  Missing masters / plugins ({len(missing)}): turn the master on (--add-all-esp), install "
                      f"it, or turn off the plugin that needs it:", file=sys.stderr)
                for p in missing:
                    print("    " + p, file=sys.stderr)
            if late:
                print(f"\n  Load order ({len(late)}): a master must load before the plugins that use it; "
                      f"--sort fixes this:", file=sys.stderr)
                for p in late:
                    print("    " + p, file=sys.stderr)
            for p in other:
                print("    " + p, file=sys.stderr)
            print("\n  (--play-anyway starts the game regardless)", file=sys.stderr)
            return REFUSED_MASTERS
    rc = check_patch_block_for_play(args, order)
    if rc:
        return rc
    rc = check_plugins_for_play(args, order)
    if rc:
        return rc
    ini = default_ini(args)
    if order and os.path.isfile(ini):
        if [n.lower() for n in ini_game_files(ini)] != [n.lower() for n in order]:
            bak = write_ini_game_files(ini, order)
            print(f"--play: Morrowind.ini's [Game Files] set from {LOAD_ORDER_FILE} ({len(order)} plugins; "
                  f"previous ini kept as {bak}).")
        else:
            print(f"--play: Morrowind.ini already lists the {len(order)} plugins of {LOAD_ORDER_FILE}.")
        total, _cut = game_files_overflow(order)
        if _cut is not None:
            print(f"--play: note: the list is {total:,} characters, more than the {INI_SECTION_LIMIT:,} Vortex keeps "
                  f"when it rewrites Morrowind.ini; that no longer matters as long as the game is started with "
                  f"--play (Play Morrowind.bat), which writes the whole list each time.")
    env = dict(os.environ)
    env["SteamAppId"] = env["SteamGameId"] = str(args.steam_appid)
    try:
        dep = MP.deploy_lua_tools(os.path.abspath(args.data_dir))
    except OSError as e:
        dep = None
        print(f"--play: could not deploy the suite's Lua mods from {MP.LUA_TOOLS_DIR}: {e}", file=sys.stderr)
    if dep and dep["copied"]:
        print(f"--play: {len(dep['copied'])} file(s) of the suite's Lua mods weren't in Data Files; copied them in "
              f"from {MP.LUA_TOOLS_DIR}.")
    if dep and dep["updated"]:
        print(f"--play: {len(dep['updated'])} deployed Lua file(s) differed from lua tools'; replaced them "
              f"(the old ones are in {dep['backup']}):")
        for rel in dep["updated"]:
            print("    " + rel)
    if dep and dep["retired"]:
        print(f"--play: {len(dep['retired'])} file(s) in the suite's folder aren't in lua tools, and no --play run "
              f"recorded deploying them (left by an old install or put there by hand); the game still loads any "
              f".lua among them. Delete them if unwanted:")
        for rel in dep["retired"]:
            print("    " + rel)
    for to_err, line in MP.lua_prune_report(dep):    # files of mods gone from lua tools, removed with a backup
        print(line, file=sys.stderr if to_err else sys.stdout)
    kwargs = {"cwd": game_dir, "env": env, "close_fds": True}
    if os.name == "nt":
        try:
            out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq steam.exe", "/NH"],
                                 capture_output=True, text=True, timeout=10).stdout
            if "steam.exe" not in out.lower():
                print("--play: Steam doesn't seem to be running. If the game doesn't start, start Steam first.")
        except (OSError, subprocess.SubprocessError):
            pass
        kwargs["creationflags"] = 0x00000008 | 0x00000200   # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    # last before starting: the core files and our patches against their recorded hashes (mwdialog_hashes)
    force = getattr(args, "play_force", False)
    res = MH.verify(args.data_dir, listed)
    refuse = MH.failed(res) and not force
    if refuse:
        play_refused(MH.REFUSED)
    for to_err, line in MH.report(res, force):
        print(line, file=sys.stderr if to_err else sys.stdout)
    if refuse:
        return MH.REFUSED
    started = time.time()                             # the capture's "game started" and its Windows events window
    try:
        proc = subprocess.Popen([exe], **kwargs)
    except OSError as e:
        print(f"--play: could not start {exe}: {e}", file=sys.stderr)
        return 2
    print(f"Started {args.exe} in {game_dir} (SteamAppId {args.steam_appid}, no Launcher).")
    if getattr(args, "capture_logs", False):          # after the start: the capture never holds the game up
        try:
            out = LC.start_watcher(game_dir, proc.pid, args.exe, started=started,
                                   staging=[getattr(args, "vortex_dir", None)],
                                   downloads=[getattr(args, "vortex_downloads", None)])
            print(f"--play: the game's logs will be saved to {os.path.join(out, '<date-time>')} when it exits.")
        except OSError as e:
            print(f"--play: could not start the log capture ({e}); the game runs without it.", file=sys.stderr)
    return 0


def check_patch_block_for_play(args, order):
    """--play, once, before anything is written: a mod updated (new file date or size) or added since the last --sort
    that would load among or after our generated patches (mwdialog_loadorder.interleaved_in_patches) is refused
    (exit 6): the patches have to load after every mod, and only --sort puts them back there. Other changed mods
    get one warning line. --play-anyway starts regardless (a warning, never a prompt). 0: go on."""
    if not order:
        return 0
    data_dir = os.path.abspath(args.data_dir)
    game_dir = os.path.dirname(data_dir)
    ours = {n.lower() for n in MH.our_plugins(data_dir)}
    rec, _err = MH.read_record(MH.record_path(data_dir))
    ours |= {k.lower() for k in (rec or {}).get("patches", {})}
    changed = changed_since_sort(game_dir, data_dir, order, skip=ours)
    if not changed:
        return 0
    bad = interleaved_in_patches(data_dir, order, changed, ours)
    bad_names = {n for n, _why in bad}
    rest = [n for n, _how in changed if n not in bad_names]
    if rest:
        print(f"--play: note: {len(rest)} mod(s) were updated or added since the last --sort: " + ", ".join(rest[:6])
              + (f" ... and {len(rest) - 6} more" if len(rest) > 6 else "")
              + ". They don't load among our patches; --sort makes sure of the order.", file=sys.stderr)
    if not bad:
        return 0
    if getattr(args, "play_anyway", False):
        print(f"--play-anyway: {len(bad)} updated or added plugin(s) would load among our patches ("
              + ", ".join(n for n, _why in bad[:6]) + "). Starting the game anyway: run --sort before you play on.",
              file=sys.stderr)
        return 0
    bar = "=" * 72
    play_refused(MH.REFUSED_SORT)
    print(bar, file=sys.stderr)
    print("--play: NOT starting the game. A mod was updated or added since the last --sort, and it would load "
          "among our patches:", file=sys.stderr)
    for n, why in bad[:10]:
        print(f"  {n}: {why}", file=sys.stderr)
    if len(bad) > 10:
        print(f"  ... and {len(bad) - 10} more", file=sys.stderr)
    print("Our patches must load after every mod. Run mwdialog_check --sort first (it puts them back at the end and "
          "sets the file dates), then --play again.", file=sys.stderr)
    print("--play-anyway starts the game regardless, but the patches then load before that mod and no longer "
          "cover it.", file=sys.stderr)
    print(bar, file=sys.stderr)
    return MH.REFUSED_SORT


def check_plugins_for_play(args, order):
    """--play: the active plugins against the ones our patches were last built for (mwdialog_hashes.record_plugins:
    names and sizes). Mods added, removed or updated since, with no --fix run: the patches and the MWSE suite's data
    belong to the old set. Refused (exit 5) unless --play-anyway, which starts the game with a warning. 0: go on."""
    if MH.WROTE:                              # --fix --play, --full --play: the patches were built just now, for these
        MH.record_plugins(args.data_dir, order or [])
        return 0
    added, removed, updated = MH.plugins_changed(args.data_dir, order or [])
    if not (added or removed or updated):
        return 0
    groups = [(added, "added"), (removed, "removed"), (updated, "updated (a different file)")]
    if getattr(args, "play_anyway", False):
        counts = ", ".join(f"{len(xs)} {what.split(' ')[0]}" for xs, what in groups if xs)
        print(f"--play-anyway: your mods changed since the patches were built ({counts}). Starting the game anyway, "
              f"which is a seriously bad idea: run --fix before you play on.", file=sys.stderr)
        return 0
    bar = "=" * 72
    lines = [bar, "--play: NOT starting the game. Your mods changed since mwdialog_check last built its patches:"]
    for xs, what in groups:
        if xs:
            lines.append(f"  {what} ({len(xs)}): " + ", ".join(xs[:6]) + (f" ... and {len(xs) - 6} more" if len(xs) > 6 else ""))
    lines += ["The patches (Multipatch, Cell Fixes, the merged plugin...) and the MWSE suite's data were made for",
              "the mods you had then. Run mwdialog_check --fix (or --full) to rebuild them, then --play again.",
              "--play-anyway starts the game regardless, but that is a seriously bad idea: what the patches change",
              "no longer matches your mods (lost or doubled objects, broken quests, crashes), and a save made like",
              "that can stay broken.", bar]
    # with nobody to ask (a wrapper) the refusal is decided now, so its PLAY_REFUSED line comes first; in a console
    # it is decided by the answer below
    interactive = sys.stdin is not None and sys.stdin.isatty()
    if not interactive:
        play_refused(MH.REFUSED_PLUGINS)
    for ln in lines:
        print(ln, file=sys.stderr)
    # in a console (Play Morrowind.bat) the choice is a keystroke: nobody should need a command prompt for it.
    # --yes does not answer it: starting on the wrong patches is never a default
    if interactive:
        try:
            answer = input("Start the game anyway (a seriously bad idea)? [y/N] ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            answer = ""
        if answer in ("y", "yes"):
            print("--play: starting the game anyway, on patches made for other mods. Run --fix before you play on.",
                  file=sys.stderr)
            return 0
        play_refused(MH.REFUSED_PLUGINS)
    return MH.REFUSED_PLUGINS


SAY_SOUND_RE = re.compile(r'\b(?:say|playsound|playsoundvp|playsound3d|playsound3dvp|playloopsound3d|'
                          r'playloopsound3dvp)\b\s*,?\s*"([^"\n]+\.(?:mp3|wav))"', re.I)


def run_repair_sounds(args):
    """--repair-sounds: sound files that plugins play (dialogue, sound records, scripts) and the game can hang
    or crash on, re-saved with the same name: WAVs as 16-bit PCM, MP3s without their damaged or oversized
    tag. Needs ffmpeg. Originals go to <mod folder>\\Off\\<plugin>\\<reason>\\<path> first; no plugin is changed."""
    data_dir = os.path.abspath(args.data_dir)
    game_dir = os.path.dirname(data_dir)
    print("=" * 70 + "\nREPAIR SOUNDS\n" + "=" * 70)
    ffmpeg = repair_sound_ffmpeg()
    if not ffmpeg:
        print(repair_sound_missing_message())
        return 2
    SOUND_ROOTS[:] = [data_dir]
    names = read_load_order(args) or []
    used = defaultdict(set)
    for n in names:
        p = os.path.join(data_dir, n)
        try:
            data = read_plugin_bytes(p)
        except OSError:
            continue
        for _off, tag, _fl, b in iter_records(data):
            if tag == "INFO":
                v = first_sub(b, b"SNAM")
            elif tag == "SOUN":
                v = first_sub(b, b"FNAM")
            elif tag == "SCPT":
                for x in SAY_SOUND_RE.findall((first_sub(b, b"SCTX") or b"").decode(ENC, MW_ERRORS)):
                    used[os.path.join("Sound", x.strip().replace("/", os.sep))].add(n)
                continue
            else:
                continue
            if v:
                used[os.path.join("Sound", cstr(v).strip().replace("/", os.sep))].add(n)
    print(f"  {len(used)} sound file(s) named by the active plugins; checking them...", file=sys.stderr)
    fixed, failed = [], []
    for rel, who in sorted(used.items()):
        full = os.path.join(data_dir, rel)
        if not os.path.isfile(full):
            continue                                 # in a BSA, or missing (--asset-check reports those)
        prob = sound_file_problem(rel.lower())
        if not prob:
            continue
        if args.dry_run:
            print(f"  would repair {rel}: it {prob}")
            continue
        tmp = repair_sound_temp_path(game_dir, rel)
        if rel.lower().endswith(".mp3"):
            cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", full, "-map_metadata", "-1",
                   "-id3v2_version", "0", "-write_xing", "0", "-c:a", "copy", tmp]
        else:
            cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", full, "-c:a", "pcm_s16le",
                   "-map_metadata", "-1", "-fflags", "+bitexact", tmp]
        try:
            ok = subprocess.run(cmd, capture_output=True, timeout=600).returncode == 0 and os.path.getsize(tmp) >= 64
        except (OSError, subprocess.TimeoutExpired):
            ok = False
        if not ok:
            if os.path.exists(tmp):
                os.remove(tmp)
            failed.append(rel)
            print(f"  FAILED {rel} ({prob}): ffmpeg couldn't re-save it")
            continue
        backup = backup_asset_original(data_dir, rel, plugin=sorted(who)[0],
                                       feature=REPAIR_SOUND_BACKUP_FEATURE)
        replace_asset_in_place(full, open(tmp, "rb").read())
        os.remove(tmp)
        _SOUND_PROBLEMS.pop(rel.lower(), None)
        fixed.append((rel, prob, backup))
        print(f"  repaired {rel}: it {prob}\n      original kept as {backup}")
    if fixed and not args.dry_run:
        with MT.open_log(MP.state_path(game_dir, args.fix_log), "a", encoding="utf-8") as lf:
            for rel, prob, backup in fixed:
                lf.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {rel}: it {prob} -> re-saved under the same name; "
                         f"original kept as {backup}\n")
    print(f"\n  {len(fixed)} repaired, {len(failed)} couldn't be." if fixed or failed else "  Nothing to repair.")
    return 1 if failed else 0


# every character a Windows file name may have (@, &, apostrophes, brackets...): a NIF string is preceded by
# its length, whose last byte is 0 for any texture name, so the match can't run into the bytes before it
NIF_TEXTURE_RE = re.compile(rb"([a-zA-Z0-9_\-\\/ \.@#$%&'()+,;=\[\]{}~!]+\.(?:dds|tga|bmp))", re.I)


for _c in _NIF_TEX_CHARS:
    _NIF_TEX_OK[_c] = 1


IGNORED_NORMALS_RECORD = "mwdialog_ignored_normal_maps.txt"


PLACEHOLDER_COIN = "m\\misc_dwrv_coin00.nif"     # vanilla (Morrowind.bsa): model for objects never given one


DUMMY_MARKER_NIF = "mwdialog_dummy_marker.nif"   # the game's EditorMarker.nif (invisible): statics, activators, lights
DUMMY_ANIM_NIF = "mwdialog_dummy_anim.nif"       # the game's base_anim.nif (default skeleton): NPC models


# --------------------------------------------------------------------------
# Fixing
# --------------------------------------------------------------------------


FIX_TAG = "; [mwdialog_check] "


def plan_fixes(report, world, plugins, only, patch_esm):
    """Group proposed fixes by plugin.
    Returns (esp_plans, esm_plans, skipped, manual) where each plans dict is
    {plugin: {offset: [(op, desc, msg), ...]}} and manual is a list of issue labels per plugin."""
    paths = {n.lower(): p for n, p in plugins}
    esp_plans, esm_plans, skipped = {}, {}, {}
    manual = defaultdict(list)
    for plugin, off, op, desc, msg, _topic, _info in report.fixes:
        pl = plugin.lower()
        if only is not None and pl not in only:
            continue
        if pl in world.unfixable:
            skipped.setdefault(plugin, world.unfixable[pl])
            continue
        if pl not in paths or off is None:
            continue
        if pl.endswith(FIXABLE_EXT):
            esp_plans.setdefault(plugin, defaultdict(list))[off].append((op, desc, msg))
        elif not patch_esm:
            skipped.setdefault(plugin, "masters are not changed; add --patch-esm to fix them with a patch plugin")
        elif patch_supports(op):
            esm_plans.setdefault(plugin, defaultdict(list))[off].append((op, desc, msg))
        else:
            manual[plugin].append(f"{msg}  (a patch can't do this)")

    planned = {(p.lower(), x[2]) for plans in (esp_plans, esm_plans)
               for p, pp in plans.items() for items in pp.values() for x in items}
    involved = set(esp_plans) | set(esm_plans)
    for sev, plugin, topic, info, msg in report.issues:
        label = issue_label(topic, info, msg)
        if sev == "ERROR" and plugin in involved and (plugin.lower(), label) not in planned \
                and not any(label in m for m in manual[plugin]):
            manual[plugin].append(label)
    return esp_plans, esm_plans, skipped, manual


def keeps_shared_info(world, topic, info_id, plugin):
    """True when the writer keeps this response rather than deleting it from `plugin`: an earlier file has it
    too, and deleting a link from the middle of the game's response chain can freeze it in a loop."""
    t = world.topics.get((topic or "").lower())
    users = t.defined_by.get(info_id.lower(), []) if t and info_id else []
    pl = plugin.lower()
    return pl in users and any(u != pl for u in users[:users.index(pl)])


def apply_plan(path, plugin, plan, world, log, collect=None, backup=True):
    """Rewrite one plugin according to its plan. Returns number of changes made.
    With `collect` (a list), nothing is written: each changed INFO is appended as
    (DIAL record bytes, new INFO record bytes) for building a patch plugin."""
    data = read_plugin_bytes(path)
    records = list(iter_records(data))
    pl = plugin.lower()

    deleted_offs = {off for off, ops in plan.items() if any(o[0][0] == "delete" for o in ops)}
    # --preserve-saves: nameless topics keep no name (a rename moves their responses to another topic)
    new_names = {} if preserve_saves() else {off: o[0][1] for off, ops in plan.items() for o in ops if o[0][0] == "set_name"}

    def dial_key(off, body):
        nm = first_sub(body, b"NAME")
        return cstr(nm).lower() if nm is not None else ""      # all nameless topics are one topic in game

    # First pass: per INFO, its topic, id and links; remember deleted ones for splicing.
    meta = {}                 # off -> dict(topic, id, prev, next)
    current = None
    for off, tag, flags, body in records:
        if tag == "DIAL":
            current = dial_key(off, body)
        elif tag == "INFO":
            g = lambda n: cstr(first_sub(body, n) or b"")
            meta[off] = {"topic": current, "id": g(b"INAM"), "prev": g(b"PNAM"), "next": g(b"NNAM")}
        else:
            current = None

    # A response another file has too is kept, not deleted: it never takes part in re-linking either, or its
    # neighbours' links would skip a response that is still there (GOG stress run, LDM - Context Matters).
    for off in [o for o in deleted_offs if collect is None and o in meta]:
        if not any(o[0] == ("delete", "local") for o in plan[off]) \
                and keeps_shared_info(world, meta[off]["topic"], meta[off]["id"], plugin):
            deleted_offs.discard(off)
            msg = next(msg for op, _desc, msg in plan[off] if op[0] == "delete")
            log.append((plugin, msg, "left in place, not deleted: other plugins have this response too, and "
                                     "deleting it can freeze the game's response list (it still can never play)"))
    kept_ids = defaultdict(set)   # topic -> ids of INFOs that survive in this file
    for off, m in meta.items():
        if off not in deleted_offs and m["id"]:
            kept_ids[m["topic"]].add(m["id"].lower())
    gone = defaultdict(dict)      # topic -> id -> (prev, next) of deleted INFOs whose id no longer exists here
    for off in deleted_offs:
        m = meta.get(off)
        if m and m["id"] and m["id"].lower() not in kept_ids[m["topic"]]:
            gone[m["topic"]][m["id"].lower()] = (m["prev"], m["next"])

    def resolve(topic, link, idx):
        seen = set()
        while link and link.lower() in gone[topic] and link.lower() not in seen:
            seen.add(link.lower())
            link = gone[topic][link.lower()][idx]
        return link

    topic_obj = world.topics
    def known(topic, link):
        t = topic_obj.get(topic)
        if link.lower() in kept_ids[topic]:
            return True
        i = t.infos.get(link.lower()) if t else None
        return i is not None and not i.deleted and i.source.lower() != pl

    def owns(topic, info_id):
        t = topic_obj.get(topic)
        i = t.infos.get(info_id.lower()) if t and info_id else None
        return i is not None and i.source.lower() == pl

    def pick_prev(topic, exclude):
        choice = next((x for x in reversed(prev_kept_in_block) if x.lower() not in exclude), None)
        if choice is not None:
            return choice, "the response before it in this plugin"
        choice = chain_tail(world, topic, pl)
        if choice and choice.lower() not in exclude:
            return choice, "the end of the topic from earlier files"
        return "", "the top of the topic"

    changes = 0
    log_start = len(log)
    stubs = 0
    out = []
    cur_dial_raw = None
    rename_to = None
    prev_kept_in_block = []   # ids of kept INFOs earlier in the current DIAL block
    current = None
    for off, tag, flags, body in records:
        header_rest = data[off + 8:off + 16]   # unused field + flags, preserved
        if tag == "DIAL":
            current = dial_key(off, body)
            prev_kept_in_block = []
            cur_dial_raw = data[off:off + 16 + len(body)]
            rename_to = None
            if off in new_names and collect is not None:
                # Patch: delete this master's responses from the nameless topic and re-add them
                # under a named topic (built here), since a master's own topic can't be renamed.
                subs = [[n, d] for n, d in iter_subs(body, off) if n not in ("NAME", "DELE")]
                subs.insert(0, ["NAME", pack_str(new_names[off])])
                nb = b"".join(pack_sub(n, d) for n, d in subs)
                rename_to = tag.encode("ascii") + struct.pack("<I", len(nb)) + header_rest + nb
                collect.append((rename_to, None))      # the named topic exists even with no responses
                for op, desc, msg in plan[off]:
                    log.append((plugin, msg, desc))
                changes += 1
                continue
            if off in new_names:
                subs = [[n, d] for n, d in iter_subs(body, off) if n != "NAME"]
                subs.insert(0, ["NAME", pack_str(new_names[off])])
                nb = b"".join(pack_sub(n, d) for n, d in subs)
                out.append(tag.encode("ascii") + struct.pack("<I", len(nb)) + header_rest + nb)
                for op, desc, msg in plan[off]:
                    log.append((plugin, msg, desc))
                changes += 1
                continue
        elif tag != "INFO":
            current = None
            rename_to = None

        if off in deleted_offs:
            m = meta.get(off, {})
            local_only = any(o[0] == ("delete", "local") for o in plan[off])
            for op, desc, msg in plan[off]:
                if op[0] == "delete":
                    log.append((plugin, msg, desc))
                    break
            changes += 1
            if tag == "INFO" and not local_only and collect is not None:
                # A deleted marker, not removal: removing it would let an earlier file's copy play again.
                keep = [pack_sub(n, d) for n, d in iter_subs(body, off) if n in ("INAM", "PNAM", "NNAM", "DATA")]
                nb = b"".join(keep) + pack_sub("DELE", b"\0\0\0\0")
                stub = tag.encode("ascii") + struct.pack("<I", len(nb)) + header_rest + nb
                if collect is not None:
                    collect.append((cur_dial_raw, stub))
                else:
                    out.append(stub)
                    stubs += 1
            continue

        if tag == "TES3" and off in plan:
            hsubs = [[n, d] for n, d in iter_subs(body, off)]
            cur_m = None
            for item in hsubs:
                if item[0] == "MAST":
                    cur_m = cstr(item[1]).lower()
                elif item[0] == "DATA" and cur_m is not None:
                    for op, desc, msg in plan[off]:
                        if op[0] == "sync_master" and op[1].lower() == cur_m:
                            item[1] = struct.pack("<Q", op[2])
                    cur_m = None
            for op, desc, msg in plan[off]:
                log.append((plugin, msg, desc))
                changes += 1
            nb = b"".join(pack_sub(n, d) for n, d in hsubs)
            out.append(tag.encode("ascii") + struct.pack("<I", len(nb)) + header_rest + nb)
            continue
        if tag == "CELL" and off in plan:
            drops = {op[1] for op, _d, _m in plan[off] if op[0] == "drop_ref"}
            moves = {op[1]: op[2] for op, _d, _m in plan[off] if op[0] == "move_ref"}
            remaps = {op[1]: op[2] for op, _d, _m in plan[off] if op[0] == "remap_ref"}
            rename = next((op[1] for op, _d, _m in plan[off] if op[0] == "rename_cell"), None)
            renames = {(op[1], op[2]): pack_str(op[3]) for op, _d, _m in plan[off] if op[0] == "rename_ref"}
            field_renames = {(op[1], op[2], op[3]): pack_str(op[4]) for op, _d, _m in plan[off]
                             if op[0] == "rename_ref_field"}
            nb, removed = rewrite_cell_refs(body, off, drops, moves, remaps, rename, renames, field_renames)
            if removed:
                out.append(tag.encode("ascii") + struct.pack("<I", len(nb)) + header_rest + nb)
                for op, desc, msg in plan[off]:
                    log.append((plugin, msg, desc))
                changes += removed
                continue
        if tag != "INFO":
            out.append(data[off:off + 16 + len(body)])
            continue

        m = meta[off]
        if collect is not None and not owns(m["topic"], m["id"]):
            # another plugin's copy of this response wins in game; overriding this one would resurrect it
            out.append(data[off:off + 16 + len(body)])
            if m["id"]:
                prev_kept_in_block.append(m["id"])
            continue
        subs = [[n, d] for n, d in iter_subs(body, off)]
        touched = False

        for op, desc, msg in plan.get(off, []):
            kind = op[0]
            before = [tuple(sub) for sub in subs]
            if kind == "drop_cond":
                new, i, hit = [], 0, False
                while i < len(subs):
                    n, d = subs[i]
                    if not hit and n == "SCVR" and cstr(d) == op[1]:
                        hit = True
                        i += 1
                        if i < len(subs) and subs[i][0] in ("INTV", "FLTV"):
                            i += 1
                        continue
                    new.append(subs[i])
                    i += 1
                if hit:
                    subs = new
            elif kind == "drop_sub":
                subs = [s for s in subs if s[0] != op[1]]
            elif kind == "set_text":
                if any(x[0] == "NAME" for x in subs):
                    for x in subs:
                        if x[0] == "NAME":
                            x[1] = op[1].encode(ENC, MW_ERRORS)
                else:
                    # NAME (the text) follows INAM/PNAM/NNAM/DATA and the speaker filters, before conditions
                    head = ("INAM", "PNAM", "NNAM", "DATA", "ONAM", "RNAM", "CNAM", "FNAM", "ANAM", "DNAM", "SNAM")
                    pos = max([k + 1 for k, x in enumerate(subs) if x[0] in head] or [len(subs)])
                    subs.insert(pos, ["NAME", op[1].encode(ENC, MW_ERRORS)])
            elif kind == "set_prev":
                set_link(subs, "PNAM", pack_str(op[1]))
                m["prev"] = op[1]
            elif kind == "set_next":
                set_link(subs, "NNAM", pack_str(op[1]))
            elif kind == "comment":
                for s in subs:
                    if s[0] == "BNAM":
                        had_null = s[1].endswith(b"\0")
                        text = s[1].rstrip(b"\0").decode(ENC, MW_ERRORS)
                        lines = text.splitlines(keepends=True)
                        for j, ln in enumerate(lines):
                            if ln.rstrip("\r\n") == op[1] and not ln.lstrip().startswith(FIX_TAG.strip()):
                                lines[j] = FIX_TAG + ln
                        s[1] = "".join(lines).encode(ENC, MW_ERRORS) + (b"\0" if had_null else b"")
            elif kind == "relink":
                choice, where = pick_prev(m["topic"], set(op[1]))
                set_link(subs, "PNAM", pack_str(choice))
                m["prev"] = choice
                desc = f"{desc}: now follows '{choice}' ({where})" if choice else f"{desc}: moved to {where}"
            if before != [tuple(sub) for sub in subs]:
                log.append((plugin, msg, desc))
                touched = True
                changes += 1

        # splice links that pointed at responses deleted from this file
        for s in subs:
            if s[0] in ("PNAM", "NNAM"):
                cur = cstr(s[1])
                fixed = resolve(m["topic"], cur, 0 if s[0] == "PNAM" else 1)
                if fixed != cur and fixed and not known(m["topic"], fixed):
                    # the deleted response's own link was broken too
                    fixed = pick_prev(m["topic"], {m["id"].lower()})[0] if s[0] == "PNAM" else ""
                if fixed != cur:
                    s[1] = pack_str(fixed)
                    log.append((plugin, f"[{m['topic']}] {m['id']}: {s[0]} pointed at a deleted response",
                                f"re-linked {s[0]} from '{cur}' to '{fixed or '(none)'}'"))
                    touched = True
                    changes += 1

        if m["id"]:
            prev_kept_in_block.append(m["id"])
        if touched:
            nb = b"".join(pack_sub(n, d) for n, d in subs)
            out.append(tag.encode("ascii") + struct.pack("<I", len(nb)) + header_rest + nb)
            if collect is not None and rename_to is None and nb != body:
                collect.append((cur_dial_raw, out[-1]))
        else:
            out.append(data[off:off + 16 + len(body)])
        if collect is not None and rename_to is not None and m["id"]:
            keep = [pack_sub(n, d) for n, d in iter_subs(body, off) if n in ("INAM", "PNAM", "NNAM", "DATA")]
            sb = b"".join(keep) + pack_sub("DELE", b"\0\0\0\0")
            collect.append((cur_dial_raw, tag.encode("ascii") + struct.pack("<I", len(sb)) + header_rest + sb))
            collect.append((rename_to, out[-1]))
            changes += 0 if touched else 1

    if not changes or collect is not None:
        return changes
    if b"".join(out) == data:
        del log[log_start:]
        return 0
    check_unchanged(world.file_sha, plugin.lower(), data)

    if len(out) != len(records):
        out[0] = set_hedr_count(out[0], len(out) - 1)

    st = os.stat(path)
    if backup:
        bak = backup_path(path)
        shutil.copy2(path, bak)
    # checked temp copy first, then in place (keeps hard links, e.g. Vortex deployments) and the date,
    # so load order doesn't change
    write_plugin_bytes(path, b"".join(out), keep_times=st)
    world.file_sha[plugin.lower()] = content_id(b"".join(out))
    if backup:
        log.append((plugin, "", f"backup saved as {os.path.basename(bak)}"))
    return changes


def cell_fixes_ready(args):
    """A normal --full must finish the Cell Fixes step before using its records."""
    if not IN_FULL or preserve_saves(args) == "strict":
        return True
    return (FULL_FINAL_PASS and not getattr(args, "dry_run", False)
            and (not getattr(args, "fix", False) or getattr(args, "_cell_fixes_ready", False)))


def filter_cell_fixes(args, plugins):
    cell_fixes = CELL_WINNER_PATCH.lower()
    ready = cell_fixes_ready(args)
    return [(n, p) for n, p in plugins if n.lower() != cell_fixes or (ready and os.path.isfile(p))]


def fix_scan_plugins(args, plugins):
    """Exclude patches rebuilt by run_fix and include the final Cell Fixes build when available."""
    rebuild = {n.lower() for n in OUR_PATCHES} - {CELL_WINNER_PATCH.lower()}
    order = filter_cell_fixes(args, [(n, p) for n, p in plugins if n.lower() not in rebuild])
    path = os.path.join(args.data_dir, CELL_WINNER_PATCH)
    if (not IN_FULL and getattr(args, "fix", False)
            and os.path.isfile(path) and not any(n.lower() == CELL_WINNER_PATCH.lower() for n, _p in order)):
        order.append((CELL_WINNER_PATCH, path))
    return order


def scan(args, plugins, bsas, data_dirs, report):
    plugins = filter_cell_fixes(args, plugins)
    world = World(report)
    world.sync_master_sizes = getattr(args, "sync_master_sizes", False)
    world.trace = {t.lower() for t in (getattr(args, "trace", None) or [])}
    if getattr(args, "data_dir", None):
        dd = os.path.abspath(args.data_dir)
        world.merge_inputs = merged_inputs_of(os.path.dirname(dd), dd)
    world.file_sizes = {}
    for name, path in plugins:
        try:
            world.file_sizes[name.lower()] = os.path.getsize(path)
        except OSError:
            pass
    set_title("mwdialog_check - scanning plugins")
    begin_count()
    try:
        for i, (name, path) in enumerate(plugins, 1):
            count_title("mwdialog_check - scanning plugins", i, len(plugins))
            print(f"[{i}/{len(plugins)}] reading {name}", file=sys.stderr)
            world.load_plugin(path, name)
    finally:
        end_count("mwdialog_check - scanning plugins")
    tree = None
    if getattr(args, "asset_check", False):
        print("Indexing meshes, textures, icons, sounds, music, video and fonts...", file=sys.stderr)
        tree = DataTree(os.path.abspath(args.data_dir))     # the one walk of Data Files for this pass
    sounds = None if args.no_sounds else collect_sound_files(data_dirs, bsas, tree)
    if tree is not None:
        game_dir = os.path.dirname(os.path.abspath(args.data_dir))
        world.tree = tree
        world.assets = ModelAssets(data_dirs, bsas, tree=tree, cache=asset_health_module().shared_cache(game_dir),
                                   generated=generated_rels(game_dir))
        world.ini_path = None if (args.plugins or args.openmw_cfg) else default_ini(args)
        vroot = getattr(args, "vortex_dir", None)
        if vroot and os.path.isdir(vroot) and not getattr(args, "no_vortex", False):
            world.vortex = VortexRepo(vroot)
    world.args_data_dir = args.data_dir
    world.args = args
    world.plugin_paths = [p for _n, p in plugins]
    if tree is not None:                       # paths too long for Windows (before the missing-file checks)
        try:
            longpaths_module().check(world, sys.modules[__name__])
        except Exception as e:                 # never let it stop the scan
            print(f"(long-path check failed: {e})", file=sys.stderr)
    world.check(sounds)
    bad = getattr(world, "mismatched_plugins", None)
    if bad and not getattr(args, "disable_mismatched", False):
        # every run: a plugin that uses nothing from a master any more and has nothing of its own
        # (--disable-mismatched: every plugin made for a different master)
        bad = {p for (p, _m), v in getattr(world, "master_verdicts", {}).items()
               if p in bad and (v.get("none_left") == 0 or v.get("obsolete"))}
    if bad and not getattr(args, "dry_run", False) and not getattr(args, "_mismatched_done", False):
        args._mismatched_done = True
        try:
            order = read_load_order(args) or [n for n, _p in plugins]
            gone = mastercheck_module().disable(os.path.dirname(os.path.abspath(args.data_dir)), order, bad,
                                                sys.modules[__name__], getattr(args, "fix_log", None))
            if gone:
                print("Taken out of the load order (made for a different master) (put back by adding them to " + LOAD_ORDER_FILE + "):", file=sys.stderr)
                print(MT.bullets(gone, indent="  "), file=sys.stderr)
        except (OSError, UnicodeError) as e:
            print(f"(could not take mismatched plugins out of the load order: {e})", file=sys.stderr)
    return world


def patch_contents(path):
    """(topic lower, response id lower) pairs that an existing patch already overrides."""
    covered = set()
    try:
        data = read_plugin_bytes(path)
        topic = None
        for off, tag, flags, body in iter_records(data):
            if tag == "DIAL":
                topic = cstr(first_sub(body, b"NAME") or b"").lower()
                covered.add((topic, ""))
            elif tag == "INFO" and topic is not None:
                covered.add((topic, cstr(first_sub(body, b"INAM") or b"").lower()))
            elif tag == "MISC":
                covered.add(("script-object", cstr(first_sub(body, b"NAME") or b"").lower()))
                covered.add(("early-object", cstr(first_sub(body, b"NAME") or b"").lower()))
            elif tag in World.PLACEABLE:
                covered.add(("early-object", cstr(first_sub(body, b"NAME") or b"").lower()))
            elif tag == "CELL" and cstr(first_sub(body, b"NAME") or b"") in (PLACEHOLDER_CELL, EARLY_CELL):
                kind = "placed-object" if cstr(first_sub(body, b"NAME")) == PLACEHOLDER_CELL else "early-placed"
                pend = False
                for sn, sd in iter_subs(body, off):
                    if sn == "FRMR":
                        pend = True
                    elif sn == "NAME" and pend:
                        covered.add((kind, cstr(sd).lower()))
                        pend = False
    except (OSError, FormatError):
        pass
    return covered


EARLY_CELL = "mwdialog_check early placeholders"       # in the ESM patch, so it loads before any .esp


def print_plan(title, plans, hidden=frozenset()):
    total = 0
    for plugin, plan in plans.items():
        shown = {off: items for off, items in plan.items()
                 if not all((plugin, x[2]) in hidden for x in items)}
        carried = len(plan) - len(shown)
        total += carried
        if not shown:
            print(f"\n  {plugin}{title}: {carried} fix(es) already in the patch, carried over")
            continue
        print(f"\n  {plugin}{title}")
        if carried:
            print(f"    ({carried} more already in the patch, carried over)")
        for off, items in shown.items():
            deletes = [x for x in items if x[0][0] == "delete"]
            if deletes:
                total += 1
                for op, desc, msg in items:
                    print(f"    - {msg}")
                print(f"        -> {deletes[0][1]}")
            else:
                for op, desc, msg in items:
                    total += 1
                    print(f"    - {msg}\n        -> {desc}")
    return total


def run_fix(args, plugins, bsas, data_dirs, report, world, only, hidden=frozenset()):
    game_dir = os.path.dirname(os.path.abspath(args.data_dir))
    esp_plans, esm_plans, skipped, manual = plan_fixes(report, world, plugins, only, True)
    review = fix_review(args)
    paths = dict(plugins)
    patch_path = os.path.join(args.data_dir, PATCH_NAME)
    place_path = os.path.join(args.data_dir, PLACE_PATCH_NAME)
    defer_patches = defer_generated_fixes(args) or only is not None
    refresh_patches = not defer_patches and any(os.path.isfile(p) for p in (patch_path, place_path))

    def approved(plugin, off, op, action, issue):
        original = None
        if op[0] in ("set_text", "set_name") or op == ("delete",):
            data = read_plugin_bytes(paths[plugin])
            size = struct.unpack_from("<I", data, off + 4)[0]
            # PNAM/NNAM can move when an earlier repair splices the chain. Keep the answer
            # if the authored response and the proposed change still match.
            original = content_id(b"".join(pack_sub(tag, value)
                                           for tag, value in iter_subs(data[off + 16:off + 16 + size], off)
                                           if tag not in ("PNAM", "NNAM")))
        return review_record_change(review, plugin, op, action, issue, original)

    def review_plans(plans):
        for plugin, plan in list(plans.items()):
            for off, actions in list(plan.items()):
                plan[off] = [item for item in actions if approved(plugin, off, *item)]
                if not plan[off]:
                    del plan[off]
            if not plan:
                del plans[plugin]

    print("\n" + "=" * 70)
    print("FIX PLAN (ERRORs only)")
    print("=" * 70)
    set_title("mwdialog_check - fix plan")
    for plugin, why in skipped.items():
        print(f"  SKIP {plugin}: {why}")
    review_plans(esp_plans)
    if not defer_patches:
        review_plans(esm_plans)

    # stand-in gold coins for objects that scripts name but no loaded mod defines, and a hidden
    # cell with a placed copy of every object a script acts on ("X->") that nothing places
    placeholders, placements = {}, {}
    if not args.no_placeholders:
        prior = patch_contents(place_path) if not defer_patches else set()
        for o, v in sorted(world.missing_objects.items()):
            if o in world.early_needed:            # a renamed object: the ESM patch defines it under the old name
                continue
            if only is not None and not any(pl.lower() in only for pl, _s in v["used_by"]):
                continue
            if world.gold_template is not None and len(v["id"]) <= 31:
                if (not defer_patches and not renamed_copy(world, v["id"])
                        and not review.approve(PLACE_PATCH_NAME, ("coin", o), f"Scripts name missing object '{v['id']}'",
                                               "define the missing object as a gold coin",
                                               carried=("script-object", o) in prior)):
                    continue
                placeholders[o] = v
                if v["arrow"]:
                    placements[o] = dict(v, tag="MISC", why="placeholder coin")
        for o, v in sorted(world.unplaced.items()):
            if only is None or any(pl.lower() in only for pl, _s in v["used_by"]):
                if (not defer_patches
                        and not review.approve(PLACE_PATCH_NAME, ("place", o),
                                               f"Scripts name unplaced object '{v['id']}'",
                                               "place a persistent copy in the hidden cell",
                                               carried=("placed-object", o) in prior)):
                    continue
                placements[o] = v
    early = {o: v for o, v in world.early_needed.items()
             if only is None or any(p.lower() in only for p in v[2])}
    early_placed = {o: v for o, v in world.early_placed.items()
                    if only is None or any(p.lower() in only for p in v["users"])}
    if early_placed and not defer_patches:
        prior_early = patch_contents(patch_path)
        early_placed = {o: v for o, v in early_placed.items()
                        if review.approve(PATCH_NAME, ("early-place", o),
                                          f"Scripts need '{v['id']}' before {v['by']} places it",
                                          "place an early persistent copy in the hidden cell",
                                          carried=("early-placed", o) in prior_early)}
    # scripts / enchantments / inventory items that point at nothing (stale overrides)
    item_esp, item_esm, dangling = {}, {}, {}
    for fx in world.item_fixes:
        pl = fx["plugin"]
        if only is not None and pl.lower() not in only:
            continue
        if pl.lower() in world.unfixable:
            if pl not in skipped:
                print(f"  SKIP {pl}: {world.unfixable[pl.lower()]}")
                skipped[pl] = world.unfixable[pl.lower()]
            continue
        if fx.get("dangling"):
            # a reference to a record that doesn't exist: the Multipatch removes it with an override record, so
            # the mod is not changed and nothing is asked (like the leveled lists the Multipatch merges)
            dangling.setdefault(pl, []).append(fx)
            continue
        in_place = pl.lower().endswith(FIXABLE_EXT)
        if (in_place or not defer_patches) and (fx.get("review") or fx.get("drop_record")
                                                or fx.get("lev_drop") or fx.get("npco")):
            issue = f"{fx['tag']} {fx['id']}: " + "; ".join(m for m, _a in fx["msgs"])
            action = "; ".join(a for _m, a in fx["msgs"])
            if not review.approve(pl, (fx["tag"], fx["id"].lower()), issue, action):
                continue
        (item_esp if in_place else item_esm).setdefault(pl, []).append(fx)
    mp_pending = not (getattr(args, "multipatch", False) and not defer_patches and not args.dry_run)
    if mp_pending and defer_generated_fixes(args) and not args.dry_run:
        mp_pending = "later"                     # --full builds the Multipatch in its last pass
    cells_dangling = {}
    for c in getattr(world, "dangling_cells", []):
        if (only is None or c["plugin"].lower() in only) and not is_our_patch(c["plugin"]):
            cells_dangling.setdefault(c["plugin"], []).append(c)
    if dangling or cells_dangling:
        print("\n  References to records that don't exist: the Multipatch removes them with override records (the "
              "mods are not changed)" + (" - run --multipatch to build it:" if mp_pending is True else ":"))
        for plugin in dict.fromkeys(list(dangling) + list(cells_dangling)):
            print(f"\n  {plugin}")
            for fx in dangling.get(plugin, []):
                for msg, action in fx["msgs"]:
                    print(f"    - {msg}\n        -> {action}")
            for c in cells_dangling.get(plugin, []):
                for msg, action in c["msgs"]:
                    print(f"    - cell {c['label']}: {msg}\n        -> {action}")
    generated = list({g[0].lower(): g for g in world.generated}.values()) if (only is None) else []
    shrink = list(getattr(world, "texture_reductions", [])) if only is None else []
    keyfix = list(getattr(world, "text_key_fixes", [])) if only is None else []
    health = list(getattr(world, "asset_health", [])) if only is None else []
    if not esp_plans and not esm_plans and not placeholders and not placements and not early and not early_placed \
            and not item_esp and not item_esm and not generated and not shrink and not keyfix and not health \
            and not (only is None and getattr(world, "longpath_plan", None)) \
            and not getattr(args, "_cell_deletes", None) and not refresh_patches:
        print("  Nothing approved to repair.")
        print("  " + dangling_summary_line(world, pending=mp_pending))
        return True
    if refresh_patches:
        print("  Existing generated repair patches will be reconciled with the current plan.")
    total = print_plan("", esp_plans)
    total += print_plan(f"   (fixed through {PATCH_NAME})", esm_plans, hidden)
    if item_esp or item_esm:
        print("\n  Scripts, enchantments, inventory items and cell regions that point at nothing (usually an override made "
              "for an older version of its master):")
        in_patch = set()
        try:
            pdata = read_plugin_bytes(os.path.join(args.data_dir, PATCH_NAME))
            for _o, ptag, _f, pbody in iter_records(pdata):
                pn = first_sub(pbody, b"NAME") if ptag in REF_TAGS else None
                if pn is not None:
                    in_patch.add((ptag, cstr(pn).lower()))
        except (OSError, FormatError):
            pass
        for group, title in ((item_esp, ""), (item_esm, f"   (fixed through {PATCH_NAME})")):
            for plugin, fixes in group.items():
                carried = [fx for fx in fixes if group is item_esm and (fx["tag"], fx["id"].lower()) in in_patch]
                if carried and len(carried) == len(fixes):
                    print(f"\n  {plugin}{title}: {len(carried)} record(s) already in the patch, carried over")
                    total += sum(len(fx["msgs"]) for fx in carried)
                    continue
                print(f"\n  {plugin}{title}")
                for fx in fixes:
                    for msg, action in fx["msgs"]:
                        print(f"    - {msg}\n        -> {action}")
                        total += 1
    if placeholders:
        place_has = patch_contents(os.path.join(args.data_dir, PLACE_PATCH_NAME))
        already = {o for o in placeholders if ("script-object", o) in place_has}
        new = [v for o, v in placeholders.items() if o not in already]
        print(f"\n  Placeholder objects (a single gold coin each, added to {PLACE_PATCH_NAME})"
              + (f": {len(already)} already in the patch, carried over" if already else ""))
        for v in new:
            users = ", ".join(sorted({f"{pl}: {sc}" for pl, sc in v["used_by"]}))
            print(f"    - {v['id']}  (named by {users})")
        total += len(placeholders)
    if early:
        have = patch_contents(os.path.join(args.data_dir, PATCH_NAME))
        already = {o for o in early if ("early-object", o) in have}
        print(f"\n  Defined early in {PATCH_NAME} (a copy of the real definition, so plugins that place or "
              f"script these find them when they load)" + (f": {len(already)} already in the patch, carried over"
                                                    if already else ""))
        for o, (src, tag, users) in early.items():
            if o not in already:
                print(f"    - {o}  ({tag} from {src}; needed by {', '.join(sorted(set(users)))})")
        total += len(early)
    if early_placed:
        have = patch_contents(os.path.join(args.data_dir, PATCH_NAME))
        already = {o for o in early_placed if ("early-placed", o) in have}
        print(f"\n  Placed early in the hidden cell '{EARLY_CELL}' ({PATCH_NAME}), so scripts that load before "
              f"the real copy find one" + (f": {len(already)} already in the patch, carried over" if already else ""))
        for o, v in early_placed.items():
            if o not in already:
                print(f"    - {v['id']}  (first placed by {v['by']}; acted on by scripts in "
                      f"{', '.join(sorted(set(v['users'])))})")
        total += len(early_placed)
    if placements:
        covered_now = patch_contents(os.path.join(args.data_dir, PLACE_PATCH_NAME))
        already = {o for o in placements if ("placed-object", o) in covered_now}
        print(f"\n  Placed in the hidden cell '{PLACEHOLDER_CELL}' (scripts act on these directly)"
              + (f": {len(already)} already in the patch, carried over" if already else ""))
        for o, v in placements.items():
            if o not in already:
                users = ", ".join(sorted({pl for pl, _s in v["used_by"]}))
                print(f"    - {v['id']}  ({v['why']}; used by {users})")
        total += len(placements)
    # what the item fixes and the Multipatch take care of is not left for you to fix by hand
    handled = {}
    for fx in world.item_fixes:
        handled.setdefault(fx["plugin"], set()).update(msg for msg, _a in fx["msgs"])
    for c in getattr(world, "dangling_cells", []):
        handled.setdefault(c["plugin"], set()).update(msg for msg, _a in c["msgs"])
    manual = {p: [x for x in m if (p, x) not in hidden
                  and not ("isn't defined yet" in x and any(f"'{o}'" in x.lower() for o in early))
                  and not any(msg in x for msg in handled.get(p, ()))]
              for p, m in manual.items()}
    manual = {p: m for p, m in manual.items() if m}
    if manual:
        print("\n  Left for you to fix by hand:")
        for plugin, items in manual.items():
            for label in items:
                print(f"    - {plugin} {label}")

    if shrink:
        tbytes = sum(t[4] for t in shrink)
        print(f"\n  Textures to reduce to {TEXTURE_MAX_EDGE} on their longest edge ({len(shrink)}, {tbytes / 2**30:.1f} GB "
              f"now, about {tbytes * 0.75 / 2**30:.1f} GB less after; the smaller copies inside each file are used, "
              f"originals kept, --restore-textures undoes it):")
        for full, rel, w, h, size in sorted(shrink, key=lambda t: -t[4])[:10]:
            print(f"    - {rel}   {w}x{h}, {size / 2**20:.0f} MB")
        if len(shrink) > 10:
            print(f"    ... and {len(shrink) - 10} more")
        total += len(shrink)
    if generated:
        print(f"\n  Files to put in Data Files ({len(generated)}): copies of files found in Vortex mod folders but never "
              f"deployed, silent stand-ins for sounds and music, and placeholder textures for models whose textures "
              f"no mod has (listed in {GENERATED_RECORD}; --remove-generated deletes them):")
        for item in generated[:12]:
            rel, why, source = (item + (None,))[:3]
            if isinstance(source, tuple) and source and source[0] == "bsa":
                kind = "copy of %s (%s)" % (os.path.basename(source[1]), source[4])
            else:
                kind = (("back from .Orphaned" if ".orphaned" in source.lower() else
                         "stand-in model, " + os.path.basename(source) if os.path.basename(source).lower().startswith(
                             DUMMY_SOURCE_PREFIX) else "copy of " + source) if source
                        else ("placeholder texture" if rel.lower().endswith(".dds") else "silent"))
            print(f"    + {rel}   ({kind}; {why})")
        if len(generated) > 12:
            print(f"    ... and {len(generated) - 12} more")
        total += len(generated)
    if keyfix:
        print(f"\n  Models/animations whose text keys get Windows line endings ({len(keyfix)}, originals kept):")
        for full, rel, bad in keyfix[:10]:
            print(f"    - {rel}   ({bad} key(s))")
        total += len(keyfix)
    if health:
        from collections import Counter as _C
        kinds = _C(k for k, *_x in health)
        names = {"tex": "texture(s) to convert (DXT / mipmaps / power-of-two size, texconv)",
                 "abs": "model(s) whose absolute texture paths become relative",
                 "snd": "sound(s) to convert (mono / 44.1 kHz, ffmpeg)",
                 **{name: off_label(name) for name in ("unused", "broken", "orphan")}}
        print("\n  Asset health:")
        for k, n in kinds.items():
            print(f"    {n:6d} {names[k]}")
            for kind, full, rel, job in [h for h in health if h[0] == k][:5]:
                print(f"           e.g. {rel}")
        total += len(health)
    lp_plan = getattr(world, "longpath_plan", []) if only is None else []
    if lp_plan:
        print(f"\n  Paths too long for Windows: files to move to a short path ({len(lp_plan)}; the records and "
              f"models that name them follow; listed in mwdialog_longpaths.json, --longpaths-undo puts them back):")
        for line in longpaths_module().plan_lines(world)[:15]:
            print(line)
        total += len(lp_plan)
    if args.dry_run:
        print("\nDry run: no files were changed.")
        return
    if not args.yes:
        if not cell_conflicts_interactive(args):
            print("\nAdd --yes to apply the planned fixes in an unattended run.")
            return
        parts = []
        if esp_plans:
            parts.append(f"{len(esp_plans)} plugin(s), each backed up first")
        if item_esp and not esp_plans:
            parts.append(f"{len(item_esp)} plugin(s), each backed up first")
        elif item_esp:
            parts[0] = f"{len(set(esp_plans) | set(item_esp))} plugin(s), each backed up first"
        if not defer_patches and (esm_plans or placeholders or placements or early or early_placed or item_esm
                                  or refresh_patches):
            parts.append("generated patches")
        target = " to " + " and ".join(parts) if parts else ""
        ans = input(f"\nApply the repair plan ({total} fix(es)){target}? [y/N] ").strip().lower()
        if ans not in ("y", "yes"):
            print("No changes made.")
            return

    log = []
    backed_up = set()                  # written, with a backup of what was there
    for plugin, plan in esp_plans.items():
        try:
            n = apply_plan(paths[plugin], plugin, plan, world, log)
            if n:
                backed_up.add(plugin)
            print(f"  {plugin}: {n} change(s) written")
        except Exception as e:                       # one plugin's problem never stops the others halfway
            print(f"  {plugin}: NOT changed ({type(e).__name__}: {e})")

    if lp_plan or getattr(world, "longpath_nifs", None):
        failed = longpaths_module().apply(world, sys.modules[__name__], os.path.abspath(args.data_dir), log)
        if failed:                                    # a file that didn't move keeps its records' old path
            for group in (item_esp, item_esm):
                for pl in list(group):
                    group[pl] = [fx for fx in group[pl] if fx.get("longpath") not in failed]
                    if not group[pl]:
                        del group[pl]
        print(f"  Long paths: {len(lp_plan) - len(failed)} file(s) in Data Files moved to a short path"
              + (f", {len(failed)} could not be" if failed else ""))
    for plugin, fixes in item_esp.items():
        try:
            n = apply_item_fixes(paths[plugin], plugin, fixes, log, backup=plugin not in backed_up,
                                 seen=world.file_sha)
            if n:
                backed_up.add(plugin)
            print(f"  {plugin}: {n} record(s) corrected")
        except Exception as e:                       # one plugin's problem never stops the others halfway
            print(f"  {plugin}: NOT changed ({type(e).__name__}: {e})")
    if generated:
        made = write_generated(os.path.abspath(args.data_dir), os.path.dirname(os.path.abspath(args.data_dir)),
                               generated, log)
        print(f"  Missing files: {len(made)} stand-in(s) put in Data Files for files plugins name but no mod has "
              f"(listed in {GENERATED_RECORD}; --remove-generated takes them out)")
    if shrink:
        n, saved = reduce_textures(os.path.abspath(args.data_dir), os.path.dirname(os.path.abspath(args.data_dir)),
                                   shrink, log)
        print(f"  Large textures: {n} reduced to {TEXTURE_MAX_EDGE}, {saved / 2**30:.1f} GB smaller. Vortex may "
              f"report them as changed outside Vortex: keep the changes, or choose Revert to get the full size back "
              f"(don't save them into the mod, or the staging folder loses its full-size copies).")

    if keyfix:
        dd = os.path.abspath(args.data_dir)
        done = 0
        for full, rel, bad in keyfix:
            try:
                with open(full, "rb") as f:
                    data = f.read()
                n, new = nif_text_keys_lf(data)
                if not new:
                    continue
                bak = backup_asset_original(dd, rel, feature=TEXT_KEY_BACKUP_FEATURE)
                replace_asset_in_place(full, new)
                done += 1
                log.append(("Data Files", f"'{rel}': {n} animation text key(s) with Unix line endings",
                            f"rewritten with Windows line endings (original: {bak})"))
            except OSError as e:
                print(f"  {rel}: NOT changed ({e})")
        print(f"  Animation text keys: {done} mesh/animation file(s) rewritten with Windows line endings")

    if health:
        dd = os.path.abspath(args.data_dir)
        print("  Asset repairs in Data Files: " + asset_health_module().apply(health, dd, os.path.dirname(dd), sys.modules[__name__],
                                                             log, dry=args.dry_run))

    patch_log = []                     # ESM patch: rebuilt (and re-logged) after follow-on fixes
    place_log = []
    patch_built = [False]
    place_built = [False]

    def write_dated(path, *a, **kw):
        """Write a patch; a brand-new one gets the day after the newest plugin (date-based load order)."""
        is_new = not os.path.exists(path)
        result = write_patch(path, *a, **kw)
        back_in_load_order(args, os.path.basename(path))
        if is_new:
            when = next_free_date(args.data_dir, os.path.basename(path))
            if when:
                os.utime(path, (when, when))
        return result

    def build_patch():
        """(Re)build the ESM patch from every master fix planned so far. It loads right after the masters."""
        patch_log.clear()
        entries = []
        for name, path in plugins:                      # load order keeps the patch tidy
            if name in esm_plans:
                apply_plan(path, name, esm_plans[name], world, patch_log, collect=entries)
        paths_l = {n.lower(): p for n, p in plugins}
        conflict_records, conflict_winners = major_master_patch_records(paths_l)
        patch_sources = dict(esm_plans)
        for winner in conflict_winners:
            patch_sources.setdefault(winner, {})
        cell_deletes = getattr(args, "_cell_deletes", None) or {}
        for esm in cell_deletes:
            patch_sources.setdefault(esm, {})
        try:
            import mwdialog_ascii_journal as _AJ
            for esm in {e.get("plugin") for e in _AJ.active_entries(kind="esm_ref") if e.get("plugin")}:
                patch_sources.setdefault(esm, {})
        except Exception:
            _AJ = None
        masters = master_closure(world, plugins, patch_sources)
        extra = list(conflict_records)
        index_of = {n.lower(): i + 1 for i, (n, _p) in enumerate(masters)}
        for esm, found in cell_deletes.items():
            by_cell = defaultdict(list)
            for f in found:
                by_cell[f["cell"]].append(f)
            # shortcut: a cell the patch also carries for another fix gets a second CELL record; merge them if
            # that ever happens
            for cell, fs in by_cell.items():
                extra.append(deleted_refs_cell(fs[0]["head"], [((index_of[esm.lower()] << 24) | f["frmr"], f["name"])
                                                               for f in fs]))
                for f in fs:
                    patch_log.append((PATCH_NAME, f"{esm}: '{f['name']}' placed again in cell {cell}, which its "
                                                  f"position is not in", "deleted that copy in the patch"))
        for winner in conflict_winners:
            patch_log.append((PATCH_NAME, f"major-master record conflicts resolved in favor of {winner}",
                              "copied the selected record into the ESM patch"))
        for name, fixes in item_esm.items():          # corrected copies of masters' records
            apply_item_fixes(paths_l[name.lower()], name, fixes, patch_log, collect=extra)
        for o, (src, tag, users) in early.items():
            raw = extract_record(paths_l[src.lower()], tag, o) if src.lower() in paths_l else None
            why = f"'{o}' is placed by {', '.join(sorted(set(users)))} before {src} defines it"
            if not raw:
                raw = renamed_copy(world, o)
                why = f"scripts act on '{o}', an old name Tamriel Data renamed, placed by {', '.join(sorted(set(users)))}"
            if raw:
                extra.append(raw)
                patch_log.append((PATCH_NAME, why, "copied its definition into the patch"))
        if early_placed or os.path.isfile(patch_path):
            cell = placeholder_cell([v["id"] for v in early_placed.values()], EARLY_CELL, patch_path=patch_path)
            if early_placed:
                extra.append(cell)
            for v in early_placed.values():
                patch_log.append((PATCH_NAME, f"scripts in {', '.join(sorted(set(v['users'])))} act on '{v['id']}' "
                                              f"before {v['by']} places it",
                                  f"placed a hidden copy in '{EARLY_CELL}'"))
        if _AJ is not None:
            def _ascii_log(msg):
                print("  ASCII journal: " + msg)
                patch_log.append((PATCH_NAME, msg, "reapplied from the ASCII rename journal"))
            ascii_extra, ascii_entries, _ascii_masters, _ascii_notes = _AJ.esm_overrides(
                plugins, args.data_dir, log=_ascii_log)
            extra.extend(ascii_extra)
            entries.extend(ascii_entries)
        topics, recs = write_dated(patch_path, entries, masters, patch_log, backup=not patch_built[0],
                                   extra=extra)
        patch_built[0] = True
        print(f"  {PATCH_NAME}: written with {recs} response override(s) in {topics} topic(s)"
              + (f", {len(early)} object(s) defined early" if early else "")
              + (f", {len(early_placed)} placed early" if early_placed else "")
              + (f"; masters: {', '.join(n for n, _ in masters)}" if masters else ""))
        patch_log.append((PATCH_NAME, "", f"written ({recs} responses in {topics} topics)"))

    def build_place():
        """(Re)build the placeholder patch: coins and the hidden cell. It loads after the mods, with our other end patches."""
        extra = [r for r in (renamed_copy(world, v["id"]) or placeholder_record(world, v["id"])
                             for v in placeholders.values()) if r]
        if placements or os.path.isfile(place_path):
            cell = placeholder_cell([v["id"] for v in placements.values()], patch_path=place_path)
            if placements:
                extra.append(cell)
        write_dated(place_path, [], [], place_log, backup=not place_built[0], extra=extra,
                    description="Placeholder objects and hidden cell for missing script objects, "
                                + PLACE_PATCH_DESCRIPTION)
        place_built[0] = True
        print(f"  {PLACE_PATCH_NAME}: written with {len(placeholders)} placeholder object(s) and "
              f"{len(placements)} hidden placed object(s)")
        for v in placeholders.values():
            place_log.append((PLACE_PATCH_NAME, f"script object '{v['id']}' is not defined by any loaded mod",
                              "added a placeholder gold coin with that ID"))
        for v in placements.values():
            place_log.append((PLACE_PATCH_NAME, f"scripts act on '{v['id']}' but no copy is placed ({v['why']})",
                              f"placed one in the hidden cell '{PLACEHOLDER_CELL}'"))

    conflict_records_for_patch, _conflict_winners = major_master_patch_records(
        {name.lower(): path for name, path in plugins})
    if defer_patches:
        if esm_plans or early or early_placed or item_esm or placeholders or placements \
                or getattr(args, "_cell_deletes", None) or conflict_records_for_patch:
            print("  ESM / placeholder patches: deferred to an unfiltered final --fix.")
    else:
        if (esm_plans or early or early_placed or item_esm or os.path.exists(patch_path)
                                   or conflict_records_for_patch or getattr(args, "_cell_deletes", None)):
            build_patch()                      # also clears out what older versions put in it
        if placeholders or placements or os.path.exists(place_path):
            build_place()

    def rescan_list():
        """The load order as the game will see it: ESM patch where it loads, placeholder patch last."""
        order = list(plugins)
        if patch_built[0]:
            pos = min(getattr(args, "esm_patch_pos", len(order)), len(order))
            order.insert(pos, (PATCH_NAME, patch_path))
        if place_built[0]:
            order.append((PLACE_PATCH_NAME, place_path))
        return order

    fresh = None                       # a scan that already reflects every change made
    # The re-scans below look at what the fixes changed in the plugins; the files on disk (models,
    # textures, sounds) don't change between them, so the asset check (minutes) isn't repeated.
    rescan_args = copy.copy(args)
    rescan_args.asset_check = False
    if getattr(args, "asset_check", False):
        print("\n(Re-scans after the fixes skip the asset check: the files on disk haven't changed.)")
    for _ in range(0 if getattr(args, "no_follow_fix", False) else 4):
        # Fixes can expose new ones, e.g. a plugin or master linking to a response that was just deleted.
        report2 = Report()
        world2 = scan(rescan_args, rescan_list(), bsas, data_dirs, report2)
        follow, follow_esm, _skip, _man = plan_fixes(report2, world2, rescan_list(), only, True)
        follow.pop(PATCH_NAME, None)
        follow.pop(PLACE_PATCH_NAME, None)
        review_plans(follow)
        if not defer_patches:
            review_plans(follow_esm)
        for plugin in list(follow_esm):        # already in the patch (e.g. a master's nameless topic)
            for off in list(follow_esm[plugin]):
                have = esm_plans.get(plugin, {}).get(off, [])
                follow_esm[plugin][off] = [x for x in follow_esm[plugin][off] if x not in have]
                if not follow_esm[plugin][off]:
                    del follow_esm[plugin][off]
            if not follow_esm[plugin]:
                del follow_esm[plugin]
        for plugin, off, op, desc, msg, topic, info_id in report2.fixes:
            if plugin != PATCH_NAME or not patch_supports(op):
                continue
            t = world.topics.get(topic.lower())
            owner = t.infos.get(info_id.lower()) if t and info_id else None
            if owner is None or owner.off is None or owner.source not in dict(plugins) \
                    or owner.source.lower().endswith(FIXABLE_EXT):
                continue
            if defer_patches or not approved(owner.source, owner.off, op, desc, msg):
                continue
            items = follow_esm.setdefault(owner.source, defaultdict(list))[owner.off]
            if (op, desc, msg) not in items:
                items.append((op, desc, msg))
        if not follow and not follow_esm:
            fresh = report2
            break
        print("\nFollow-on fixes made possible by the changes above:")
        n = print_plan("", follow) + print_plan(f"   (fixed through {PATCH_NAME})", follow_esm)
        if not args.yes:
            if not cell_conflicts_interactive(args) or input(f"Apply these {n} follow-on fix(es)? [y/N] ").strip().lower() not in ("y", "yes"):
                break
        for plugin, plan in follow.items():
            try:
                k = apply_plan(paths[plugin], plugin, plan, world, log, backup=plugin not in backed_up)
                if k:
                    backed_up.add(plugin)
                esp_plans.setdefault(plugin, {})
                print(f"  {plugin}: {k} change(s) written")
            except (OSError, FormatError) as e:
                print(f"  {plugin}: NOT changed ({e})")
        if follow_esm and not defer_patches:
            for plugin, plan in follow_esm.items():
                dest = esm_plans.setdefault(plugin, defaultdict(list))
                for off, items in plan.items():
                    for item in items:
                        if item not in dest[off]:
                            dest[off].append(item)
            build_patch()
        elif follow_esm:
            print("  ESM follow-on fixes: deferred to an unfiltered final --fix with review decisions.")
            if not follow:
                fresh = report2
                break
    log.extend(patch_log)
    log.extend(place_log)
    patch_path = patch_path if patch_built[0] else None

    with MT.open_log(args.fix_log, "a", encoding="utf-8") as f:
        import datetime
        f.write(f"\n==== {datetime.datetime.now():%Y-%m-%d %H:%M:%S} ====\n")
        for plugin, msg, desc in log:
            f.write(f"{plugin}: {msg + ' -> ' if msg else ''}{desc}\n")
    print(f"Fix log appended to {args.fix_log}")

    if fresh is not None:
        report2 = fresh
        print("\nFinal check" + (" (patches in their load-order positions):" if patch_path else ":"))
    else:
        print("\nRe-scanning" + (" with the patches in their load-order positions..." if patch_path else "..."))
        report2 = Report()
        scan(rescan_args, rescan_list(), bsas, data_dirs, report2)
    covered = set()
    for pp in (patch_path, place_path if place_built[0] else None):
        if pp:
            covered |= patch_contents(pp)
    report2.issues = [i for i in report2.issues if not covered_by_patches(i, covered)]
    report2.fixes = [f for f in report2.fixes
                     if f[0].lower().endswith(FIXABLE_EXT) or (f[5].lower(), f[6].lower()) not in covered]
    for plugin in list(dict.fromkeys(list(esp_plans) + list(item_esp) + list(esm_plans) + list(item_esm))) \
            + ([PATCH_NAME] if patch_path else []) \
            + ([PLACE_PATCH_NAME] if place_built[0] else []):
        left = sum(1 for i in report2.issues if i[0] == "ERROR" and i[1] == plugin)
        print(f"  {plugin}: {left} ERROR(s) remaining")
    done = set(esp_plans) | set(esm_plans) | set(item_esp) | set(item_esm) | set(OUR_PATCHES)
    others = sum(1 for i in report2.issues if i[0] == "ERROR" and i[1] not in done)
    print(f"  other plugins: {others} ERROR(s)")
    more = sum(1 for f in report2.fixes if not is_our_patch(f[0])
               and (only is None or f[0].lower() in only) and f[0].lower() not in world.unfixable)
    if more:
        print(f"\n{more} more fix(es) became possible because of these changes "
              f"(e.g. links to responses that were just deleted). Run --fix again to apply them.")
    activate_generated_patches(args, plugins, patch_path, place_built, game_dir)
    print("  " + dangling_summary_line(world, pending=mp_pending))
    return True


# --------------------------------------------------------------------------
# Cleaning (ported from tes3cmd "clean"; in place, .bak first, file date kept)
# --------------------------------------------------------------------------

# Evil GMSTs: (subrecord type, exact value) the Construction Set slips into plugins. From tes3cmd
# (MIT License, Copyright (c) 2016 John Moonsugar): 11 Tribunal and 61 Bloodmoon entries.
EVIL_GMSTS = {
    # Tribunal
    'scompanionshare': ('STRV', b'Companion Share'),
    'scompanionwarningbuttonone': ('STRV', b'Let the mercenary quit.'),
    'scompanionwarningbuttontwo': ('STRV', b'Return to Companion Share display.'),
    'scompanionwarningmessage': ('STRV', b'Your mercenary is poorer now than when he contracted with you.  Your mercenary will quit if you do not give him gold or goods to bring his Profit Value to a positive value.'),
    'sdeletenote': ('STRV', b'Delete Note?'),
    'seffectsummonfabricant': ('STRV', b'sEffectSummonFabricant'),
    'slevitatedisabled': ('STRV', b'Levitation magic does not work here.'),
    'smagicfabricantid': ('STRV', b'Fabricant'),
    'smaxsale': ('STRV', b'Max Sale'),
    'sprofitvalue': ('STRV', b'Profit Value'),
    'steleportdisabled': ('STRV', b'Teleportation magic does not work here.'),
    # Bloodmoon
    'fcombatdistancewerewolfmod': ('FLTV', b'\x9a\x99\x99>'),
    'ffleedistance': ('FLTV', b'\x00\x80;E'),
    'fwerewolfacrobatics': ('FLTV', b'\x00\x00\x16C'),
    'fwerewolfagility': ('FLTV', b'\x00\x00\x16C'),
    'fwerewolfalchemy': ('FLTV', b'\x00\x00\x80?'),
    'fwerewolfalteration': ('FLTV', b'\x00\x00\x80?'),
    'fwerewolfarmorer': ('FLTV', b'\x00\x00\x80?'),
    'fwerewolfathletics': ('FLTV', b'\x00\x00\x16C'),
    'fwerewolfaxe': ('FLTV', b'\x00\x00\x80?'),
    'fwerewolfblock': ('FLTV', b'\x00\x00\x80?'),
    'fwerewolfbluntweapon': ('FLTV', b'\x00\x00\x80?'),
    'fwerewolfconjuration': ('FLTV', b'\x00\x00\x80?'),
    'fwerewolfdestruction': ('FLTV', b'\x00\x00\x80?'),
    'fwerewolfenchant': ('FLTV', b'\x00\x00\x80?'),
    'fwerewolfendurance': ('FLTV', b'\x00\x00\x16C'),
    'fwerewolffatigue': ('FLTV', b'\x00\x00\xc8C'),
    'fwerewolfhandtohand': ('FLTV', b'\x00\x00\xc8B'),
    'fwerewolfhealth': ('FLTV', b'\x00\x00\x00@'),
    'fwerewolfheavyarmor': ('FLTV', b'\x00\x00\x80?'),
    'fwerewolfillusion': ('FLTV', b'\x00\x00\x80?'),
    'fwerewolfintellegence': ('FLTV', b'\x00\x00\x80?'),
    'fwerewolflightarmor': ('FLTV', b'\x00\x00\x80?'),
    'fwerewolflongblade': ('FLTV', b'\x00\x00\x80?'),
    'fwerewolfluck': ('FLTV', b'\x00\x00\x80?'),
    'fwerewolfmagicka': ('FLTV', b'\x00\x00\xc8B'),
    'fwerewolfmarksman': ('FLTV', b'\x00\x00\x80?'),
    'fwerewolfmediumarmor': ('FLTV', b'\x00\x00\x80?'),
    'fwerewolfmerchantile': ('FLTV', b'\x00\x00\x80?'),
    'fwerewolfmysticism': ('FLTV', b'\x00\x00\x80?'),
    'fwerewolfpersonality': ('FLTV', b'\x00\x00\x80?'),
    'fwerewolfrestoration': ('FLTV', b'\x00\x00\x80?'),
    'fwerewolfrunmult': ('FLTV', b'\x00\x00\xc0?'),
    'fwerewolfsecurity': ('FLTV', b'\x00\x00\x80?'),
    'fwerewolfshortblade': ('FLTV', b'\x00\x00\x80?'),
    'fwerewolfsilverweapondamagemult': ('FLTV', b'\x00\x00\xc0?'),
    'fwerewolfsneak': ('FLTV', b'\x00\x00\x80?'),
    'fwerewolfspear': ('FLTV', b'\x00\x00\x80?'),
    'fwerewolfspeechcraft': ('FLTV', b'\x00\x00\x80?'),
    'fwerewolfspeed': ('FLTV', b'\x00\x00\x16C'),
    'fwerewolfstrength': ('FLTV', b'\x00\x00\x16C'),
    'fwerewolfunarmored': ('FLTV', b'\x00\x00\xc8B'),
    'fwerewolfwillpower': ('FLTV', b'\x00\x00\x80?'),
    'iwerewolfbounty': ('INTV', b"\x10'\x00\x00"),
    'iwerewolffightmod': ('INTV', b'd\x00\x00\x00'),
    'iwerewolffleemod': ('INTV', b'd\x00\x00\x00'),
    'iwerewolfleveltoattack': ('INTV', b'\x14\x00\x00\x00'),
    'seditnote': ('STRV', b'Edit Note'),
    'seffectsummoncreature01': ('STRV', b'sEffectSummonCreature01'),
    'seffectsummoncreature02': ('STRV', b'sEffectSummonCreature02'),
    'seffectsummoncreature03': ('STRV', b'sEffectSummonCreature03'),
    'seffectsummoncreature04': ('STRV', b'sEffectSummonCreature04'),
    'seffectsummoncreature05': ('STRV', b'sEffectSummonCreature05'),
    'smagiccreature01id': ('STRV', b'sMagicCreature01ID'),
    'smagiccreature02id': ('STRV', b'sMagicCreature02ID'),
    'smagiccreature03id': ('STRV', b'sMagicCreature03ID'),
    'smagiccreature04id': ('STRV', b'sMagicCreature04ID'),
    'smagiccreature05id': ('STRV', b'sMagicCreature05ID'),
    'swerewolfalarmmessage': ('STRV', b'You have been detected changing from a werewolf state.'),
    'swerewolfpopup': ('STRV', b'Werewolf'),
    'swerewolfrefusal': ('STRV', b'You cannot do this as a werewolf.'),
    'swerewolfrestmessage': ('STRV', b'You cannot rest in werewolf form.'),
}


# record types tes3cmd's --dups compares against the masters
CLEAN_DUP_TYPES = {"ACTI", "ALCH", "APPA", "ARMO", "BODY", "BOOK", "BSGN", "CELL", "CLAS", "CLOT", "CONT",
                   "CREA", "DOOR", "ENCH", "FACT", "GLOB", "GMST", "INFO", "INGR", "LAND", "LEVC", "LEVI",
                   "LIGH", "LOCK", "MGEF", "MISC", "NPC_", "PGRD", "PROB", "RACE", "REGN", "REPA", "SCPT",
                   "SKIL", "SNDG", "SOUN", "SPEL", "SSCR", "STAT", "WEAP"}


HDR_PERSISTENT = 0x400
# merged/patch plugins that are never cleaned or merged from (tes3cmd's lists, plus ours)
NOT_A_MOD = {"multipatch.esp", "mashed lists.esp", "merged_leveled_lists.esp", "merged_objects.esp",
             "merged_dialogs.esp", "fogpatch.esp", "cellnamepatch.esp"}


# --------------------------------------------------------------------------
# Merging plugins (--merge): several .esp files into one
# --------------------------------------------------------------------------

def merge_input_files(items):
    """Expand files and folders (searched recursively) into a list of .esp/.esm paths, in order."""
    out, seen = [], set()
    for it in items:
        paths = []
        if os.path.isdir(it):
            for root, _dirs, files in os.walk(it):
                for fn in sorted(files, key=str.lower):
                    if fn.lower().endswith((".esp", ".esm")):
                        paths.append(os.path.join(root, fn))
        elif os.path.isfile(it):
            paths.append(it)
        else:
            print(f"--merge: {it} not found", file=sys.stderr)
        for p in paths:
            k = os.path.normcase(os.path.abspath(p))
            if k not in seen:
                seen.add(k)
                out.append(p)
    return out


def build_merge(inputs, out_name, load_order, file_sizes, log, master_paths=None, object_merges=None):
    """Merge `inputs` [(name, data)] in order. Later inputs win on conflicts, as if loaded in that order.
    master_paths (name lower -> path) gives the size of a master file_sizes doesn't have.
    object_merges ((tag, id lower) -> raw record): objects several inputs change, already merged field by
    field (merged_objects); they replace the last input's whole record.
    Returns the merged plugin's bytes and a summary dict."""
    # masters: every input's masters, in load order (unknown ones at the end, in first-seen order)
    pos = {n.lower(): i for i, n in enumerate(load_order)}
    mnames = {}
    for name, data in inputs:
        for m in plugin_masters(data):
            mnames.setdefault(m.lower(), m)
    input_l = {n.lower() for n, _d in inputs}
    for m in list(mnames):
        if m in input_l:
            raise ValueError(f"'{mnames[m]}' is a master of another input; merge its dependants separately")
    masters = sorted(mnames, key=lambda m: (not m.endswith(".esm"), pos.get(m, 10 ** 6), m))
    merged_index = {m: i + 1 for i, m in enumerate(masters)}

    records = OrderedDict()        # (tag, id) -> raw record, for ordinary records (last input wins)
    winner = {}                    # (tag, id) -> input name
    topics = OrderedDict()         # topic lower -> {"dial": raw, "infos": OrderedDict(id -> raw), "src": set}
    cells = OrderedDict()          # cell key -> {"head": [...], "refs": OrderedDict(key -> (temp?, block))}
    conflicts = []
    own_counter = [0]
    stats = Counter()
    for name, data in inputs:
        mfrom = plugin_masters(data)
        own_map = {}
        topic = None
        for off, tag, flags, body in iter_records(data):
            raw = data[off:off + 16 + len(body)]
            if tag == "TES3":
                continue
            stats[tag] += 1
            if tag == "DIAL":
                nm = cstr(first_sub(body, b"NAME") or b"")
                topic = topics.setdefault(nm.lower(), {"dial": raw, "infos": OrderedDict(), "src": set()})
                if bytes(first_sub(body, b"DATA") or b"")[:1] != bytes(first_sub(topic["dial"][16:], b"DATA") or b"")[:1]:
                    log.append(f"warning: topic '{nm}' has a different type in {name}; the first one is kept")
                elif not (flags & 0x20 or has_sub(body, b"DELE")):
                    topic["dial"] = raw                # the later input's topic record wins, as in the game
                topic["src"].add(name)
                continue
            if tag == "INFO":
                if topic is None:
                    log.append(f"warning: {name} has a response outside any topic at offset {off}; skipped")
                    continue
                iid = cstr(first_sub(body, b"INAM") or b"").lower()
                if iid in topic["infos"]:
                    conflicts.append(("INFO", iid, name))
                    del topic["infos"][iid]        # the later version takes the later position
                topic["infos"][iid] = raw
                continue
            topic = None
            if tag == "CELL":
                key, label = cell_key(body)
                if key is None:
                    log.append(f"warning: {name} has a cell without DATA at offset {off}; skipped")
                    continue
                head, pers, _nam0, temp = split_cell(body, off)
                c = cells.setdefault(key, {"head": head, "refs": OrderedDict(), "label": label})
                c["head"] = head                   # the later input's cell settings win
                c["flags"] = flags                 # ... and its record flags (persistent, blocked...)
                for is_temp, blocks in ((False, pers), (True, temp)):
                    for b in blocks:
                        b = [list(x) for x in b]
                        rkey = None
                        for x in b:
                            if x[0] in ("FRMR", "MVRF") and len(x[1]) >= 4:
                                nv, k2 = remap_frmr(struct.unpack_from("<I", x[1])[0], mfrom, merged_index,
                                                    own_map, own_counter)
                                if nv is None:
                                    raise ValueError(f"{name}: reference in {label} names master #{struct.unpack_from('<I', x[1])[0] >> 24}, "
                                                     f"which the plugin doesn't list")
                                x[1] = struct.pack("<I", nv) + bytes(x[1][4:])
                                if x[0] == "FRMR":
                                    rkey = k2
                                elif rkey is None:
                                    rkey = ("moved",) + k2
                        if rkey in c["refs"]:
                            conflicts.append(("ref", f"{label} #{rkey[1]}", name))
                        c["refs"][rkey] = (is_temp, b)
                continue
            rid = record_id(tag, body)
            if rid is None:
                log.append(f"warning: {name} has a {tag} record with no ID at offset {off}; skipped")
                continue
            if rid in records:
                conflicts.append((tag, rid[1] if len(rid) == 2 else rid, name))
            records[rid] = raw
            winner[rid] = name

    out = []
    stats["objects merged"] = 0
    for rid, raw in records.items():
        if object_merges and rid in object_merges:
            raw = object_merges[rid]
            stats["objects merged"] += 1
        out.append(raw)
    for key, c in cells.items():
        pers = [b for t, b in c["refs"].values() if not t]
        temp = [b for t, b in c["refs"].values() if t]
        subs = [x for x in c["head"]] + [x for b in pers for x in b]
        if temp:
            subs.append(["NAM0", struct.pack("<I", len(temp))])
            subs += [x for b in temp for x in b]
        nb = b"".join(pack_sub(n, d) for n, d in subs)
        out.append(b"CELL" + struct.pack("<III", len(nb), 0, c.get("flags", 0)) + nb)
    for tkey, t in topics.items():
        out.append(t["dial"])
        out.extend(t["infos"].values())

    desc = ("Merged by mwdialog_check.py from: " + ", ".join(n for n, _d in inputs))[:255]
    hedr = struct.pack("<fI", 1.3, 0) + b"mwdialog_check merge".ljust(32, b"\0") \
        + desc.encode(ENC, MW_ERRORS).ljust(256, b"\0") + struct.pack("<I", len(out))
    head = pack_sub("HEDR", hedr)
    for m in masters:
        size = file_sizes.get(m)
        if size is None and master_paths and m in master_paths:
            try:
                size = os.path.getsize(master_paths[m])
            except OSError:
                size = None
        if size is None:
            log.append(f"warning: size of master '{mnames[m]}' unknown (not installed?); written as 0 - "
                       f"the game may warn about it until the merge is resaved in the CS")
            size = 0
        head += pack_sub("MAST", mnames[m].encode(ENC, MW_ERRORS) + b"\0")
        head += pack_sub("DATA", struct.pack("<Q", size))
    tes3 = b"TES3" + struct.pack("<III", len(head), 0, 0) + head
    summary = {"records": len(out), "masters": [mnames[m] for m in masters], "conflicts": conflicts,
               "topics": len(topics), "infos": sum(len(t["infos"]) for t in topics.values()),
               "cells": len(cells), "own_refs": own_counter[0], "stats": stats}
    return tes3 + b"".join(out), summary


def run_merge(args, plugins, bsas, data_dirs):
    """--merge OUT INPUT...: merge plugins into one, after checking each input's targets are installed."""
    out_name, items = args.merge[0], args.merge[1:]
    if not out_name.lower().endswith((".esp", ".esm")):
        print("--merge: the first name is the merged plugin to write, e.g. \"My Merge.esp\"", file=sys.stderr)
        return 2
    paths = merge_input_files(items)
    if not paths:
        print("--merge: no .esp/.esm files found in the inputs given", file=sys.stderr)
        return 2
    data_abs = os.path.normcase(os.path.abspath(args.data_dir))

    def original_folder(p):
        """Where an input really lives: its own folder, or for a file deployed into Data Files, the
        folder of its hard-linked original (its Vortex mod folder)."""
        ap = os.path.abspath(p)
        if os.path.normcase(os.path.dirname(ap)) == data_abs:
            for other in hard_link_names(ap):
                if not os.path.normcase(other).startswith(data_abs + os.sep):
                    return os.path.dirname(other)
        return os.path.dirname(ap)
    if os.path.dirname(out_name):
        out_path = out_name                                   # a path given: written exactly there
    else:
        folders = [original_folder(p) for p in paths]
        out_dir = folders[0]
        if len({os.path.normcase(f) for f in folders}) > 1:
            print(f"--merge: the inputs come from {len(set(map(os.path.normcase, folders)))} folders; the merged "
                  f"plugin goes with the first one's ({out_dir}). Give a full path as the name to choose.")
        out_path = os.path.join(out_dir, out_name)
    in_data = os.path.normcase(os.path.dirname(os.path.abspath(out_path))) == data_abs
    inputs = []
    for p in paths:
        inputs.append((os.path.basename(p), read_plugin_bytes(p)))
    names_l = [n.lower() for n, _d in inputs]
    if len(set(names_l)) != len(names_l):
        print("--merge: two inputs have the same file name; rename one first", file=sys.stderr)
        return 2

    # What does the installed load order (plus --merge-with plugins) define?
    context = []
    for p in merge_input_files(args.merge_with or []):
        context.append((os.path.basename(p), p))
    active_l = {n.lower() for n, _p in plugins}
    scan_list = [x for x in plugins if x[0].lower() not in names_l and x[0].lower() != os.path.basename(out_path).lower()]
    scan_list += [x for x in context if x[0].lower() not in active_l]
    print(f"Reading what the load order ({len(scan_list)} plugins) defines...", file=sys.stderr)
    known = defaultdict(set)
    cells, topics = {"wilderness"}, set()
    sizes = {}
    def add_defs(data):
        nonlocal cells, topics
        ids, cl, tp = defined_names(data)
        for k, v in ids.items():
            known[k].update(v)
        cells |= cl
        topics |= tp
    for i, (n, p) in enumerate(scan_list, 1):
        try:
            data = read_plugin_bytes(p)
            sizes[n.lower()] = len(data)
            add_defs(data)
        except (OSError, FormatError) as e:
            print(f"  could not read {n}: {e}", file=sys.stderr)
    for _n, data in inputs:                              # inputs can refer to each other
        add_defs(data)

    print("\n" + "=" * 70 + f"\nMERGE into {os.path.basename(out_path)}\n" + "=" * 70)
    chosen, left_out = [], []
    for name, data in inputs:
        masters = plugin_masters(data)
        missing_m = [m for m in masters if m.lower() not in active_l]
        refs = plugin_references(data)
        miss = unresolved_refs(refs, known, cells, topics)
        n_miss = sum(miss.values())
        ok = not missing_m and n_miss == 0
        status = "ok" if ok else ("master not active: " + ", ".join(missing_m) if missing_m else
                                 f"{n_miss} of {len(refs)} references point at nothing")
        print(f"\n  {'+' if ok or args.merge_all else '-'} {name}: {status}")
        if miss:
            for (kind, nm), cnt in miss.most_common(6):
                print(f"      {kind} '{nm}'" + (f" (x{cnt})" if cnt > 1 else ""))
            if len(miss) > 6:
                print(f"      ... and {len(miss) - 6} more")
        (chosen if ok or args.merge_all else left_out).append((name, data))
    if left_out:
        print(f"\n  {len(left_out)} input(s) left out: the mods they patch don't seem to be installed "
              f"(add --merge-all to merge them anyway).")
    if not chosen:
        print("\nNothing to merge.")
        return 1

    log = []
    try:
        merged, summary = build_merge(chosen, os.path.basename(out_path), [n for n, _p in plugins], sizes, log,
                                      {n.lower(): p for n, p in plugins})
    except ValueError as e:
        print(f"\n--merge: {e}", file=sys.stderr)
        return 2
    for line in log:
        print(f"  {line}")
    print(f"\n  {len(chosen)} plugin(s) -> {os.path.basename(out_path)}: {summary['records']} records "
          f"({summary['topics']} topics, {summary['infos']} responses, {summary['cells']} cells"
          + (f", {summary['own_refs']} new references renumbered" if summary['own_refs'] else "") + ")")
    print(f"  masters: {', '.join(summary['masters'])}")
    if summary["conflicts"]:
        print(f"  {len(summary['conflicts'])} record(s) defined by more than one input; the later input wins:")
        for tag, rid, by in summary["conflicts"][:15]:
            print(f"    {tag} {rid}  (kept {by}'s)")

    # check the result the way the game will see it: the load order with the merge instead of its inputs
    tmp = out_path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(merged)
    try:
        r_sep, r_mrg = Report(), Report()
        base = [x for x in scan_list]
        print("\nChecking: inputs loaded separately vs. the merged plugin...", file=sys.stderr)
        sep_paths = {os.path.basename(p): p for p in paths}
        quick = copy.copy(args)              # comparing records: the asset files are the same either way
        quick.asset_check = False
        scan(quick, base + [(n, sep_paths[n]) for n, _d in chosen], bsas, data_dirs, r_sep)
        scan(quick, base + [(os.path.basename(out_path), tmp)], bsas, data_dirs, r_mrg)
        chosen_l = {n.lower() for n, _d in chosen}
        mname = os.path.basename(out_path)
        def norm(r, mine):
            return Counter((("merge" if i[1].lower() in mine else i[1]), i[2], i[3], i[4])
                           for i in r.issues if i[0] == "ERROR")
        a, b = norm(r_sep, chosen_l), norm(r_mrg, {mname.lower()})
        print(f"  ERRORs in the whole load order: {sum(a.values())} with the inputs loaded separately, "
              f"{sum(b.values())} with the merged plugin instead")
        gone, new = a - b, b - a
        for title, diff, label in (("only with the inputs loaded separately (fixed by merging)", gone, "an input"),
                                   ("new with the merged plugin", new, mname)):
            if diff:
                print(f"  {sum(diff.values())} {title}:")
                for (pl, topic, info, msg), _c in list(diff.items())[:12]:
                    where = (label if pl == "merge" else pl) + (f" [{topic}]" if topic else "") + (f" {info}" if info else "")
                    print(f"    - {where}: {msg}")
    except BaseException:
        os.remove(tmp)
        raise

    if args.dry_run:
        os.remove(tmp)
        print("\nDry run: the merged plugin was not written.")
        return 0
    existed = os.path.exists(out_path)
    if existed:
        bak = backup_path(out_path)
        st = os.stat(out_path)
        shutil.copy2(out_path, bak)
        os.replace(tmp, out_path)
        forget_cached(out_path)
        os.utime(out_path, ns=(st.st_atime_ns, st.st_mtime_ns))
        print(f"\n  Replaced {out_path} (old version saved as {os.path.basename(bak)}, date kept)")
    else:
        os.replace(tmp, out_path)
        forget_cached(out_path)
        when = next_free_date(args.data_dir, os.path.basename(out_path))
        if when:
            os.utime(out_path, (when, when))
        print(f"\n  Wrote {out_path}" + (" (dated after the newest plugin, so it loads after the mods)" if when else ""))
    MH.record_patch(out_path, args.data_dir)          # final: its hash is what --play checks
    with MT.open_log(args.fix_log, "a", encoding="utf-8") as f:
        import datetime
        f.write(f"\n==== {datetime.datetime.now():%Y-%m-%d %H:%M:%S} merge ====\n")
        f.write(f"{os.path.basename(out_path)}: merged {', '.join(n for n, _d in chosen)}\n")
    if not in_data:
        print("\n  It's beside the originals, not in Data Files: deploy in Vortex (or copy it into Data Files) "
              "so the game sees it.")
    print("\n  Next: deactivate the merged inputs (they are in the merge now) and activate "
          f"{os.path.basename(out_path)}, e.g. with --add-all-esp. Keep the mods they patch active.")
    return 0


# --------------------------------------------------------------------------
# --auto-merge: fold cell-free plugins (scripts allowed) into one
# --------------------------------------------------------------------------

AUTO_MERGE_NAME = OUR.AUTO_MERGE_NAME
AUTO_MERGE_BLACKLIST = "mwdialog_auto-merge.blacklist.txt"   # user-edited: one plugin per line, never auto-merged
AUTO_MERGE_BLACKLIST_DEFAULT = ("XE Sky Variations.esp",)     # written when the file is missing


def auto_merge_blacklist_starter_text():
    """The file written when mwdialog_auto-merge.blacklist.txt is missing."""
    lines = [
        "; mwdialog_auto-merge.blacklist.txt: plugins --auto-merge never merges. One plugin name per line.",
        "; Created when the file is missing; an existing file is never overwritten or added to.",
    ]
    return "\n".join(lines + list(AUTO_MERGE_BLACKLIST_DEFAULT)) + "\n"


def read_auto_merge_blacklist(game_dir, dry_run=False):
    """Lowercased plugin names from the auto-merge blacklist (blank lines and ; or # comments skipped).
    If the file is missing it is created with AUTO_MERGE_BLACKLIST_DEFAULT (a dry run only uses the default and
    writes nothing); an existing file is never overwritten or added to."""
    path = MP.state_path(game_dir, AUTO_MERGE_BLACKLIST)
    if not os.path.exists(path) and dry_run:
        return {s.lower() for s in AUTO_MERGE_BLACKLIST_DEFAULT}
    if not os.path.exists(path):
        try:
            folder = os.path.dirname(os.path.abspath(path))
            if folder:
                os.makedirs(folder, exist_ok=True)
            with open(path, "x", encoding="utf-8") as f:
                f.write(auto_merge_blacklist_starter_text())
        except FileExistsError:
            pass
        except OSError:
            return {s.lower() for s in AUTO_MERGE_BLACKLIST_DEFAULT}
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            return {s.lower() for s in (ln.strip() for ln in f) if s and not s.startswith((";", "#"))}
    except OSError:
        return set()

MERGE_BUILT_RECORD = "mwdialog_merged_built.txt"   # merged plugin<TAB>sha256 of the bytes --auto-merge last built


def read_merge_built(game_dir):
    """{merged plugin lower: sha256 hex} of the merge each --auto-merge last applied, as built."""
    try:
        with open(MP.state_path(game_dir, MERGE_BUILT_RECORD), encoding="utf-8") as f:
            return dict(l.strip().lower().split("\t", 1) for l in f if "\t" in l)
    except OSError:
        return {}


def write_merge_built(game_dir, name, sha):
    rec = read_merge_built(game_dir)
    rec[name.lower()] = sha
    with atomic_open(MP.state_path(game_dir, MERGE_BUILT_RECORD), encoding="utf-8") as f:
        f.writelines(f"{k}\t{v}\n" for k, v in rec.items())


def run_auto_merge(args, plugins, bsas, data_dirs):
    if preserve_saves(args) == "strict" and not args.dry_run:
        print("\n--auto-merge: kept as it is (--preserve-saves=strict)")
        return 0
    data_dir = os.path.abspath(args.data_dir)
    game_dir = os.path.dirname(data_dir)
    ini = args.ini or os.path.join(game_dir, "Morrowind.ini")
    out_name = args.merge_name or AUTO_MERGE_NAME
    out_path = os.path.join(data_dir, out_name)
    rec = read_merge_record(game_dir)
    if out_name in rec and os.path.exists(out_path):
        # Rebuild: the old merge is set aside (.bak), its plugins are active again and sorted, and the
        # candidates are chosen from scratch against today's load order.
        inputs = rec[out_name]
        print("=" * 70)
        print(f"'{out_name}' already merges {len(inputs)} plugin(s): rebuilding it from scratch.")
        lookup = index_dir(data_dir)
        if args.dry_run:
            print("  Dry run: judging the candidates as if the old merge were undone (nothing is changed).")
            print("=" * 70)
            keep = [p for n, p in plugins if n.lower() != out_name.lower()]
            back = [lookup[r.lower()] for r in inputs if r.lower() in lookup]
            plugins = [(os.path.basename(p), p) for p in sort_vanilla(keep + back)]
            rec = {k: v for k, v in rec.items() if k != out_name}
        else:
            print("  Step 1: undo the old merge (kept as .bak) and make its plugins active again")
            a2 = copy.copy(args)
            a2.unmerge = [out_name]
            rc = run_unmerge(a2, plugins)
            if rc:
                return rc
            print("  Step 2: sort, so the returning plugins are in place before choosing again")
            argv2 = [args.data_dir, "--sort", "--yes", "--no-follow-up", "--fix-log", args.fix_log,
                     "--encoding", args.encoding]
            if args.no_mlox_rules:
                argv2.append("--no-mlox-rules")
            if args.no_content_order:
                argv2.append("--no-content-order")
            if args.ini:
                argv2 += ["--ini", args.ini]
            REPAIRING_INI.append(True)
            try:
                main(argv2)
            finally:
                REPAIRING_INI.clear()
            print("  Step 3: choose and merge the candidates again")
            print("=" * 70)
            plugins, bsas, data_dirs = resolve(args, Report())
            rec = read_merge_record(game_dir)
    if not os.path.isfile(ini):
        print(f"--auto-merge: {ini} not found", file=sys.stderr)
        return 2

    order = [(n, p) for n, p in plugins if n.lower() != out_name.lower()]
    pos = {n.lower(): i for i, (n, _p) in enumerate(order)}
    # Plugins these tools generated in an earlier run (the patches, every recorded merge, a stale AutoMerge) are not
    # input: not read, not counted, never offered (mwdialog_ourplugins).
    gen = OUR.generated_lower(rec, extra=[out_name], names=[n for n, _p in order])
    n_gen = sum(1 for n, _p in order if n.lower() in gen)
    print(f"Reading {len(order) - n_gen} plugins...", file=sys.stderr)
    profs = {}
    for i, (n, p) in enumerate(order, 1):
        if n.lower() in gen:
            continue
        try:
            profs[n.lower()] = plugin_profile(p)
        except (OSError, FormatError) as e:
            print(f"  could not read {n}: {e}", file=sys.stderr)
    # This tool's own patches (Multipatch, Cell Fixes, ...) are rebuilt after the merge, so their masters
    # and their changes don't hold a plugin back.
    ours = {x.lower() for x in OUR_PATCHES}
    is_master_of_other = {m.lower() for k, pr in profs.items() if k not in ours for m in pr["masters"]}
    lua_names = lua_named_plugins(data_dir)
    blacklist = read_auto_merge_blacklist(game_dir, dry_run=bool(getattr(args, "dry_run", False)))
    reasons = {}
    cands = []
    for n, _p in order:
        low = n.lower()
        if low in gen:
            continue
        pr = profs.get(low)
        why = None
        if pr is None:
            why = "could not be read"
        elif not low.endswith(".esp"):
            why = "master file"
        elif low in NOT_A_MOD:
            why = "made by mwdialog_check"
        elif low in blacklist:
            why = f"listed in {os.path.basename(AUTO_MERGE_BLACKLIST)}"
        elif pr["cells"]:
            why = "edits cells, land or pathgrids"
        elif low in is_master_of_other:
            why = "another plugin lists it as a master"
        elif low in lua_names:
            why = "an MWSE Lua mod looks for it by name"
        elif any(m.lower() not in pos for m in pr["masters"]):
            why = "a master isn't active"
        if why:
            reasons[n] = why
        else:
            cands.append(n)
    if args.only:
        only = {o.lower() for o in args.only}
        for n in list(cands):
            if n.lower() not in only:
                cands.remove(n)
                reasons[n] = "not in --only"

    if cands and not getattr(args, "no_master_guard", False):
        mc = mastercheck_module()
        guard = World(Report())
        guard.args_data_dir = data_dir
        guard.loaded = [n.lower() for n, _p in order]
        guard.paths = {n.lower(): p for n, p in order}
        guard.masters = {n: pr["masters"] for n, pr in profs.items()}
        guard.file_sizes = {n: pr["size"] for n, pr in profs.items()}
        for n, pr in profs.items():
            if n in ours:
                continue
            for key in pr["keys"]:
                guard.all_ids[key[-1]] = key[0]
        verdicts = mc.check(guard, sys.modules[__name__], args, only_plugins={n.lower() for n in cands})
        bad = mc.mismatched(verdicts, getattr(args, "mismatch_threshold", None) or mc.DIFFERENT_AT)
        for n in list(cands):
            if n.lower() in bad:
                v = next(v for (p, _m), v in verdicts.items()
                         if p == n.lower() and v["kind"] == "different mod")
                cands.remove(n)
                reasons[n] = f"master mismatch: {v['master']} ({round(v['confidence'] * 100)}% confidence)"

    # who defines / refers to what, by load position (non-candidates only matter)
    definers = defaultdict(list)       # key -> [pos]
    first_pos = {}                     # id lower -> first position defining it
    referrers = defaultdict(list)      # name lower -> [pos]
    info_at = defaultdict(list)        # info id -> [pos]
    linkers = defaultdict(list)        # info id -> [pos] of plugins whose responses link to it
    cell_hist = defaultdict(list)      # cell key -> [(pos, name)]: dialogue cell filters are checked on load
    region_names = {"wilderness"}
    for n, _p in order:
        low = n.lower()
        pr = profs.get(low)
        if pr is None or low in ours:
            continue
        i = pos[low]
        for k, nm in pr["cell_names"].items():
            cell_hist[k].append((i, nm))
        region_names |= pr["regions"]
        for k in pr["keys"]:
            definers[k].append(i)
        for x in pr["ids"]:
            first_pos.setdefault(x, i)
        for x in pr["refs"]:
            referrers[x].append(i)
        for x in pr["infos"]:
            info_at[x].append(i)
        for x in pr["links"]:
            linkers[x].append(i)

    # Two inputs changing the same leveled list: separately, the Multipatch combines their entries;
    # inside one merge only the later version would survive. Keep the first, leave the rest separate.
    lev_owner = {}
    for c in list(cands):
        clash = next((k for k in profs[c.lower()]["keys"] if k[0] in ("LEVI", "LEVC") and k in lev_owner), None)
        if clash:
            cands.remove(c)
            reasons[c] = (f"{lev_owner[clash]} (also merged) changes leveled list '{clash[1]}' too; "
                          f"left separate so the Multipatch can combine them")
            continue
        for k in profs[c.lower()]["keys"]:
            if k[0] in ("LEVI", "LEVC"):
                lev_owner[k] = c
    cset = {c.lower() for c in cands}
    # The merge loads after every mod and before the tail patches (mwdialog_ourplugins.TAIL_ORDER), so every plugin
    # after an input must leave it alone. A generated plugin is never one of them.
    P_end = max((i for i, (n, _p) in enumerate(order) if n.lower() not in gen),
                default=len(order) - 1)
    changed = True
    while changed and cands:
        changed = False
        P = P_end
        non_c = lambda i: order[i][0].lower() not in cset
        for c in list(cands):
            pr, ci = profs[c.lower()], pos[c.lower()]
            between = lambda i: ci < i <= P and non_c(i)
            why = None
            for k in pr["keys"]:
                if k[0] == "DIAL":
                    continue
                hit = next((i for i in definers[k] if between(i)), None)
                if hit is not None:
                    why = f"{order[hit][0]} (loads between it and the merge) also changes {k[0]} '{k[-1]}'"
                    break
            if not why:
                for x in pr["ids"]:
                    if first_pos.get(x) == ci:
                        hit = next((i for i in referrers[x] if between(i)), None)
                        if hit is not None:
                            why = f"{order[hit][0]} (loads between it and the merge) uses '{x}', which it adds"
                            break
            if not why:
                for x in pr["links"]:
                    hit = next((i for i in info_at[x] if between(i)), None)
                    if hit is not None:
                        why = f"its responses link to response {x} from {order[hit][0]}, which loads between"
                        break
            if not why:
                for x in pr["infos"]:
                    hit = next((i for i in linkers[x] if between(i)), None)
                    if hit is not None:
                        why = f"{order[hit][0]} (loads between) links to its response {x}"
                        break
            if not why and pr["filters"]:
                lost = lost_cell_filter(pr["filters"] - region_names, cell_hist, P,
                                        {pos[x] for x in cset if x != c.lower()})
                if lost:
                    f, hit, nm = lost
                    what = f"renames it '{nm}'" if nm else "blanks its name"
                    why = (f"its dialogue filters on cell '{f}', which {order[hit][0]} (loads between it and "
                           f"the merge) {what}")
            if why:
                cands.remove(c)
                cset.discard(c.lower())
                reasons[c] = why
                changed = True
    if len(cands) < 2:
        print("\n--auto-merge: fewer than two plugins can be merged safely; nothing to do.")
        return 0

    total = sum(profs[c.lower()]["size"] for c in cands)
    P = P_end
    print("\n" + "=" * 70 + f"\nAUTO-MERGE into {out_name}\n" + "=" * 70)
    print(f"\n  {len(cands)} plugin(s), {total / 1048576:.1f} MB; the merge loads after {order[P][0]} "
          f"(only this tool's other patches load after it):")
    for c in cands:
        print(f"    + {c}")
    shown = Counter(reasons.values())
    print(f"\n  {len(order) - n_gen - len(cands)} plugin(s) left as they are:")
    for why, cnt in sorted(shown.items(), key=lambda kv: -kv[1]):
        if why in ("master file",):
            continue
        if "between" in why or "links" in why or "Multipatch" in why:
            continue
        print(f"    {cnt:4d}  {why}")
    for n, why in reasons.items():
        if why.startswith("master mismatch:"):
            print(f"            {n}: {why}")
    order_conf = [(c, w) for c, w in reasons.items() if "between" in w or "links" in w or "Multipatch" in w]
    if order_conf:
        print(f"    {len(order_conf):4d}  would change what wins against a plugin loading between it and the merge:")
        for c, w in order_conf[:25]:
            print(f"            {c}: {w}")
        if len(order_conf) > 25:
            print(f"            ... and {len(order_conf) - 25} more")

    inputs = []
    for c in cands:
        inputs.append((c, read_plugin_bytes(dict(order)[c])))
    sizes = {n.lower(): profs[n.lower()]["size"] for n, _p in order if n.lower() in profs}
    log = []
    # Objects two or more inputs change: the merge would keep only the last input's whole record, and
    # with every input's masters on one plugin the Multipatch can no longer tell what that input changed.
    # Merge them field by field now, each input measured against its own masters (as the Multipatch did
    # while they were separate plugins).
    shared = Counter(k for c in cands for k in profs[c.lower()]["keys"] if k[0] in MERGE_TAGS)
    shared = {k for k, cnt in shared.items() if cnt >= 2}
    omerge = {}
    if shared and not getattr(args, "no_merge_objects", False):
        print(f"  Merging {len(shared)} object(s) that several of the merged plugins change...", file=sys.stderr)
        mi = merged_inputs_of(game_dir, data_dir)
        for key, raw, note in object_merges(order, file_ok=merge_file_check(args, None), merged_inputs=mi,
                                            only=shared):
            omerge[key] = raw
            if len(omerge) <= 12:
                log.append("object merge: " + note)
        if len(omerge) > 12:
            log.append(f"object merge: ... and {len(omerge) - 12} more")
        if omerge:
            log.append(f"{len(omerge)} object(s) merged field by field from the inputs that change them")
    try:
        merged, summary = build_merge(inputs, out_name, [n for n, _p in order], sizes, log,
                                      {n.lower(): p for n, p in order}, object_merges=omerge)
    except ValueError as e:
        print(f"\n--auto-merge: {e}", file=sys.stderr)
        return 2
    for line in log:
        print(f"  {line}")
    print(f"\n  -> {out_name}: {summary['records']} records ({summary['topics']} topics, "
          f"{summary['infos']} responses); masters: {', '.join(summary['masters'])}")
    if len(summary["masters"]) > 255:
        print("--auto-merge: the merge would need more than 255 masters", file=sys.stderr)
        return 2

    tmp = out_path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(merged)
    cl = {c.lower() for c in cands}
    new_order = [x for x in order if x[0].lower() not in cl]
    new_order.insert(P + 1 - sum(1 for c in cands if pos[c.lower()] <= P), (out_name, tmp))
    built_sha = hashlib.sha256(merged).hexdigest()
    if args.yes and not args.dry_run and read_merge_built(game_dir).get(out_name.lower()) == built_sha:
        # with --yes the merge is applied whatever the check finds, so skipping it changes no file
        print(f"\n  {out_name}: byte for byte the merge the last --auto-merge built, so it is used again as it is; "
              f"the before/after error check (two scans of the whole load order) is skipped.")
    else:
        print("\nChecking the load order before and after...", file=sys.stderr)
        r_a, r_b = Report(), Report()
        # compared without this tool's own patches: they still name the merged plugins as masters until they
        # are rebuilt (--full does that next), which isn't an error the merge makes
        try:
            scan(args, [x for x in order if x[0].lower() not in ours], bsas, data_dirs, r_a)
            scan(args, [x for x in new_order if x[0].lower() not in ours], bsas, data_dirs, r_b)
        except BaseException:
            os.remove(tmp)
            raise
        def norm(r):
            return Counter((("merge" if i[1].lower() in cl or i[1].lower() == tmp_l else i[1]), i[2], i[3], i[4])
                           for i in r.issues if i[0] == "ERROR")
        tmp_l = out_name.lower()
        a, b = norm(r_a), norm(r_b)
        print(f"  ERRORs in the whole load order: {sum(a.values())} now, {sum(b.values())} with the merge")
        gone, new = a - b, b - a
        for title, diff in (("go away", gone), ("are NEW with the merge", new)):
            if diff:
                print(f"  {sum(diff.values())} {title}:")
                for (pl, topic, info, msg), _c in list(diff.items())[:12]:
                    print(f"    - {'(merged plugins)' if pl == 'merge' else pl}"
                          f"{' [' + topic + ']' if topic else ''}{' ' + info if info else ''}: {msg}")
        if new and not args.yes and not args.dry_run:
            print("\nThe merge adds errors; not applied. Add --yes to apply it anyway.")
            os.remove(tmp)
            return 1
    if args.dry_run:
        os.remove(tmp)
        print("\nDry run: nothing written, nothing deactivated.")
        return 0
    if not args.yes:
        if not sys.stdin.isatty():
            os.remove(tmp)
            print("\nNot running interactively; add --yes to apply.")
            return 1
        if input(f"\nWrite {out_name} and deactivate the {len(cands)} plugins it replaces? [y/N] ").strip().lower() \
                not in ("y", "yes"):
            os.remove(tmp)
            print("Nothing changed.")
            return 0
    if os.path.exists(out_path):
        shutil.copy2(out_path, backup_path(out_path))
    os.replace(tmp, out_path)
    forget_cached(out_path)
    MH.record_patch(out_path, args.data_dir)          # final: its hash is what --play checks
    when = os.path.getmtime(order[P][1]) + 60     # just after the last plugin (before our end patches)
    os.utime(out_path, (when, when))
    ini_order = [n for n, _p in new_order]
    bak = set_game_files(ini, ini_order, "auto-merge")
    rec[out_name] = list(cands)
    write_merge_record(game_dir, rec)
    write_merge_built(game_dir, out_name, built_sha)
    with MT.open_log(args.fix_log, "a", encoding="utf-8") as f:
        import datetime
        f.write(f"\n==== {datetime.datetime.now():%Y-%m-%d %H:%M:%S} auto-merge ====\n")
        f.write(f"{out_name}: merged and deactivated {', '.join(cands)}\n")
    print(f"\n  Wrote {out_path} (dated just after {order[P][0]}, so it loads after the mods; --sort keeps it there)")
    print(f"  {LOAD_ORDER_FILE}: {len(cands)} plugin(s) deactivated, {out_name} activated (old list saved as {bak})")
    print(f"  Recorded in {MERGE_RECORD}; --add-all-esp will leave the merged plugins out. "
          f"Undo with --unmerge \"{out_name}\".")
    stale = [n for n, _p in new_order if n.lower() in ours]
    if stale:
        print(f"  Rebuild this tool's patches before playing ({', '.join(stale)} still name the merged plugins "
              f"as masters): --full does it next; otherwise run --sort --fix --multipatch.")
    args.merged_now = True
    return 0


def run_unmerge(args, plugins):
    if preserve_saves(args) == "strict" and not args.dry_run:
        print("--unmerge: refused (--preserve-saves=strict keeps the active plugins as they are)")
        return 2
    data_dir = os.path.abspath(args.data_dir)
    game_dir = os.path.dirname(data_dir)
    ini = args.ini or os.path.join(game_dir, "Morrowind.ini")
    rec = read_merge_record(game_dir)
    names = args.unmerge or list(rec)
    todo = [n for n in rec if n.lower() in {x.lower() for x in names}]
    if not todo:
        print("--unmerge: no recorded merge by that name. Recorded: " + (", ".join(rec) or "none"))
        return 1
    active = [n for n, _p in plugins]
    restore = [name for out in todo for name in rec[out]]
    lookup = index_dir(data_dir)
    keep = [n for n in active if n.lower() not in {t.lower() for t in todo}]
    red_off = {n.lower() for n in read_redundant(game_dir)[0]}
    disabled = {n.lower() for n in read_disabled(game_dir)}
    left_off = [r for r in restore if r.lower() in red_off | disabled]
    kept = {n.lower() for n in keep}
    back = [lookup[r.lower()] for r in restore
            if r.lower() in lookup and r.lower() not in red_off | disabled | kept]
    missing = [r for r in restore if r.lower() not in lookup]
    if args.dry_run:
        print(f"  Dry run: would unmerge {', '.join(todo)} and restore {len(back)} plugin(s)"
              + (f"; not found: {', '.join(missing)}" if missing else "")
              + (f"; left off: {', '.join(left_off)}" if left_off else "") + ".")
        return 0
    for out in todo:
        p = os.path.join(data_dir, out)
        if os.path.exists(p):
            bak = backup_path(p)
            os.replace(p, bak)
            forget_cached(p)
            print(f"  {out}: removed (kept as {os.path.basename(bak)})")
        del rec[out]
    full = sort_vanilla([lookup[n.lower()] for n in keep if n.lower() in lookup] + back)
    bak = set_game_files(ini, [os.path.basename(p) for p in full], "unmerge")
    write_merge_record(game_dir, rec)
    pending = read_merge_rebuild(game_dir)
    if pending:                                   # undone: nothing left to rebuild without those plugins
        write_merge_rebuild(game_dir, OrderedDict((k, v) for k, v in pending.items()
                                                  if k.lower() not in {t.lower() for t in todo}))
    print(f"  {len(back)} plugin(s) active again" + (f"; not found: {', '.join(missing)}" if missing else "")
          + (f"; left off ({REDUNDANT_RECORD} or {DISABLED_RECORD}): {', '.join(left_off)}" if left_off else "")
          + f" (old list saved as {bak}).")
    return 0


def clean_targets(plugins, only):
    for name, path in plugins:
        low = name.lower()
        if not low.endswith(FIXABLE_EXT) or low in NOT_A_MOD or is_our_patch(name):
            continue
        if only is not None and low not in only:
            continue
        yield name, path


def run_clean(args, plugins, only):
    """tes3cmd clean, in place: duplicate instances, AMBI/WHGT, duplicate records, Evil GMSTs, junk cells."""
    lookup = {n.lower(): p for n, p in plugins}
    targets = list(clean_targets(plugins, only))
    print(f"\nCLEAN: checking {len(targets)} plugin(s) against their masters...", file=sys.stderr)
    set_title("mwdialog_check - clean")
    needs, info = defaultdict(lambda: (set(), set())), {}
    for name, path in targets:
        data = read_plugin_bytes(path)
        try:
            masters = plugin_masters(data)
            missing = [m for m in masters if m.lower() not in lookup]
            persistent, wanted = set(), []
            for off, tag, flags, body in iter_records(data):
                if tag == "TES3":
                    continue
                if flags & HDR_PERSISTENT:
                    nm = first_sub(body, b"NAME")
                    if nm is not None:
                        persistent.add(cstr(nm).lower())
                rid = record_id(tag, body)
                if rid is not None:
                    wanted.append((tag, rid))
        except FormatError as e:
            print(f"  SKIP {name}: corrupt ({e})")
            continue
        if missing:
            print(f"  SKIP {name}: master '{missing[0]}' is not loaded")
            continue
        for m in (x.lower() for x in masters):
            for tag, rid in wanted:
                if tag in CLEAN_DUP_TYPES:
                    needs[m][0].add(rid)
                if tag == "CELL":
                    needs[m][1].add(rid[1])
        info[name] = (path, masters, persistent)
    recs, cells = index_masters(needs, lookup)

    results = {}                                      # name -> (records out, Counter, details)
    load_pos = {n.lower(): i for i, (n, _p) in enumerate(plugins)}
    for name, (path, masters, persistent) in info.items():
        data = read_plugin_bytes(path)
        masters_l = [m.lower() for m in masters]         # MAST order: what FRMR master numbers count
        by_load = sorted(masters_l, key=lambda x: load_pos.get(x, -1))   # load order: the last one wins
        out, stats, details = [], Counter(), []
        for off, tag, flags, body in iter_records(data):
            raw = data[off:off + 16 + len(body)]
            if tag == "TES3":
                out.append(raw)
                continue
            rid = record_id(tag, body)
            if tag == "GMST" and rid and rid[1] in EVIL_GMSTS:
                t, v = EVIL_GMSTS[rid[1]]
                if first_sub(body, t.encode("ascii")) == v:
                    stats["Evil GMST"] += 1
                    details.append(f"Evil GMST {rid[1]}")
                    continue
            if tag in CLEAN_DUP_TYPES and rid is not None and masters_l:
                dg = (digest(body), flags)
                # compare with the version this plugin overrides (the last master that has the record), not
                # with any master: a copy of an earlier master's version deliberately undoes a later one
                winner = next((recs[m][rid] for m in reversed(by_load) if rid in recs.get(m, {})), None)
                if winner == dg:
                    stats["duplicate record"] += 1
                    details.append(f"duplicate record {tag} {rid[1] if tag != 'CELL' else cell_key(body)[1]}")
                    continue
            if tag == "CELL" and masters_l and preserve_saves(args) != "strict":
                key, label = cell_key(body)
                infos = [cells[m][key] for m in by_load if key in cells.get(m, {})]
                if infos:
                    nb, what = clean_cell(body, off, masters_l, name.lower(), infos, persistent)
                    for w in what:
                        stats["duplicate instance" if w.startswith("duplicate object instance")
                              else "junk cell" if w.startswith("junk") else w] += 1
                        details.append(f"[cell {label}] {w}")
                    if nb is None:
                        continue
                    if what:
                        out.append(b"CELL" + struct.pack("<I", len(nb)) + data[off + 8:off + 16] + nb)
                        continue
            out.append(raw)
        if stats:
            results[name] = (path, out, stats, details, content_id(data))

    if not results:
        print("  Nothing to clean.")
        return {}
    for name, (_p, _o, stats, _d, _id) in results.items():
        print(f"  {name}: " + ", ".join(f"{n} {k}" for k, n in sorted(stats.items())))
    if args.dry_run:
        print("Dry run: no files were changed.")
        return {}
    if not args.yes:
        if not sys.stdin.isatty() or input(f"\nClean {len(results)} plugin(s) in place? Each is backed up "
                                           f"first and keeps its date. [y/N] ").strip().lower() not in ("y", "yes"):
            print("Nothing cleaned.")
            return {}
    import datetime
    with MT.open_log(args.fix_log, "a", encoding="utf-8") as f:
        f.write(f"\n==== {datetime.datetime.now():%Y-%m-%d %H:%M:%S} clean ====\n")
        for name, (path, out, stats, details, read_as) in results.items():
            try:
                bak = write_inplace(path, out, read_as=read_as)
            except Exception as e:                   # one plugin's problem never stops the others halfway
                print(f"  {name}: NOT cleaned ({type(e).__name__}: {e})")
                continue
            f.write("".join(f"{name}: cleaned {d}\n" for d in details))
            f.write(f"{name}: backup saved as {os.path.basename(bak)}\n")
            note_own(name, "dirty: " + ", ".join(f"{n} {k}" for k, n in sorted(stats.items()))
                     + " (records that repeat their master or the game's defaults): removed, as tes3cmd clean does")
    print(f"  Cleaned {len(results)} plugin(s); details in {args.fix_log}")
    return {n: True for n in results}


# --------------------------------------------------------------------------
# Multipatch (ported from tes3cmd "multipatch"): merged leveled lists, fog bug, cell names
# --------------------------------------------------------------------------

import mwdialog_multipatch as _MP
from mwdialog_multipatch import (
    MULTI_PATCH_NAME, MERGE_TAGS,
    multipatch_source, merge_file_check, merged_objects, expand_merged,
    object_merges, merged_inputs_of
)


def run_multipatch(args, plugins, world):
    _MP.write_patch = write_patch
    _MP.next_free_date = next_free_date
    _MP.read_load_order = read_load_order
    _MP.set_game_files = set_game_files
    _MP.merged_objects = merged_objects
    return _MP.run_multipatch(args, plugins, world)


# --------------------------------------------------------------------------
# Header (ported from tes3cmd "header": show/set Author and Description)
# --------------------------------------------------------------------------

AUTH_OFF, AUTH_LEN = 16 + 8 + 8, 32           # TES3 record header, HEDR header, version + file type
DESC_OFF, DESC_LEN = AUTH_OFF + AUTH_LEN, 256


CELL_SETTING_NAMES = {"AMBI": "lighting and fog", "WHGT": "water height", "INTV": "water height",
                      "RGNN": "region", "FLAGS": "cell flags (water / no sleeping / behaves like exterior)",
                      "NAME": "name"}


def _cell_settings(head):
    """The settings a cell header carries, comparable across plugins. An exterior cell's name counts only when
    it has one: a blank name is a bug --fix repairs (the cell gets the latest name back), not a choice."""
    out = {}
    interior = any(n == "DATA" and len(d) >= 4 and struct.unpack_from("<I", d)[0] & 1 for n, d in head)
    for n, d in head:
        if n == "NAME" and not interior and cstr(d).strip():
            out["NAME"] = cstr(d).strip()
        elif n == "DATA" and len(d) >= 4:
            out["FLAGS"] = struct.unpack_from("<I", d)[0] & 0x86
        elif n == "AMBI" and len(d) >= 16:
            amb, sun, fog = d[0:4], d[4:8], d[8:12]
            dens = struct.unpack_from("<f", d, 12)[0]
            out["AMBI"] = (amb, sun, fog, round(dens, 3))
        elif n == "WHGT" and len(d) >= 4:
            out["WHGT"] = round(struct.unpack_from("<f", d)[0], 1)
        elif n == "INTV" and len(d) >= 4:
            out["WHGT"] = float(struct.unpack_from("<i", d)[0])
        elif n == "RGNN":
            out["RGNN"] = cstr(d).lower()
    return out


def _show_setting(field, v):
    if field == "AMBI":
        col = lambda b: "#%02x%02x%02x" % (b[0], b[1], b[2])
        return f"ambient {col(v[0])}, sun {col(v[1])}, fog {col(v[2])} density {v[3]}"
    if field == "FLAGS":
        bits = [t for b, t in ((0x02, "water"), (0x04, "no sleeping"), (0x80, "like exterior")) if v & b]
        return ", ".join(bits) or "none"
    if field == "NAME":
        return f"'{v}'"
    return str(v)


                                                # leads somewhere of its own), containers (their contents)


def _cell_keys_of(path):
    """The cell keys a plugin has a CELL record for (read-only)."""
    keys = set()
    try:
        for _off, tag, _flags, body in iter_records(read_plugin_bytes(path)):
            if tag == "CELL":
                k, _l = cell_key(body)
                if k:
                    keys.add(k)
    except (OSError, FormatError):
        pass
    return keys


def write_suite_data(args, plugins, order, ref_hist, land_v, labels, name_of, deps, new_objs, pos, cells_of,
                     own_pos, deletions, door_final, ours_hist):
    """run_cell_conflicts(aux_only=True)'s tail: the same files write_auxiliary writes, nothing judged or asked."""
    if args.dry_run:
        return 0
    doors_at, arrivals = defaultdict(list), defaultdict(list)
    for bk, (_pi, ckey, at, dest, to, dele) in door_final.items():
        if not dele:
            arrivals[dest].append(to)
            doors_at[ckey].append((at, dest, to))
    lost = []
    report_rearranged(order, own_pos, deletions, new_objs, labels, pos, name_of, deps, cells_of,
                      doors_at, arrivals, lost)
    ours_l = [n.lower() for n, _p in ours_hist]
    for what, fn in ((COLLIDE_DATA, lambda: write_collide_data(args, order, new_objs, labels, pos, name_of, deps,
                                                                 cells_of)),
                     ("mwfloatfix_data.json", lambda: write_float_data(args, order, ref_hist, land_v, labels, name_of,
                                                                        deps, ours=ours_l,
                                                                        ours_names=[n for n, _p in ours_hist])),
                     ("the distant land overrides", lambda: write_ghost_statics(
                         os.path.dirname(os.path.abspath(args.data_dir)), args.data_dir, plugins)),
                     (PERFORMERS_DATA, lambda: write_performer_data(args, order, ref_hist, labels)),
                     (QUESTS_DATA, lambda: write_quest_data(args, order)),
                     (STRANDED_DATA, lambda: write_stranded_data(args, order, lost))):
        try:
            fn()
        except (OSError, ValueError, FormatError) as e:
            print(f"  (could not write {what}: {e})", file=sys.stderr)
    return 0


def run_cell_conflicts(args, plugins, collect=False, incompatible_only=False, aux_only=False, keep=None):
    """--cell-conflicts: plugins that don't know about each other (neither is a master of the other)
    but work on the same cells: both add many new objects in the same spot, both change the same
    placed objects differently, or both change the same cell settings. Report only.
    aux_only: only (re)write the MWSE suite's data (mwfloatfix / mwcollide / mwstranded / distant land) from this
    load order - --fix calls it last, on the final order, so Cell Fixes' moves and deletions are the last word.
    keep (with incompatible_only): when none is found, keep["ctx"] gets what collect=True returns, from the same
    read - only when no recorded merge is active, since collect leaves a merge out and reads what it was built from."""
    if not collect and not incompatible_only and not aux_only:
        print("\n" + "=" * 70 + "\nCELL CONFLICTS\n" + "=" * 70)
    min_new = getattr(args, "conflict_min", 5)
    skip = {x.lower() for x in OUR_PATCHES} | {CELL_WINNER_PATCH.lower()}
    if not incompatible_only and not getattr(args, "only_incompatible", False):
        # the AutoMerge and every other recorded merge are generated too: only the plugins they were built from count
        skip |= OUR.generated_lower(read_merge_record(os.path.dirname(os.path.abspath(args.data_dir))))
    black = read_conflict_blacklist(os.path.dirname(os.path.abspath(args.data_dir)))
    left_out = [n for n, _p in plugins if conflict_blacklisted(n, black)]
    # still read: they load in game, so what they move or delete counts for mwfloatfix and mwcollide
    quiet = {n.lower() for n in left_out}
    if left_out and not collect and not incompatible_only:
        print(f"  left out ({CONFLICT_BLACKLIST_FILE}: they always lose): " + ", ".join(left_out))
    order = [(n, p) for n, p in plugins if n.lower() not in skip]
    pos = {n.lower(): i for i, (n, _p) in enumerate(order)}
    name_of = {n.lower(): n for n, _p in order}
    # our own patches load in game too: what they move or delete counts for mwfloatfix (history only, never
    # judged as conflicts); each sits between the plugins around it in the load order
    ours_hist, hist_pos, seen_n = [], {}, 0
    for n, p in plugins:
        if n.lower() in skip:
            ours_hist.append((n, p))
            hist_pos[n.lower()] = seen_n - 0.5
        else:
            seen_n += 1
    masters, master_errors = {}, {}
    for n, p in order + ours_hist:
        try:
            masters[n.lower()] = [m.lower() for m in read_checked_masters(p)]
        except (OSError, FormatError) as e:
            masters[n.lower()] = []
            master_errors[n] = str(e)
    args._cell_master_errors = master_errors
    if master_errors and not collect:
        print("  WARNING: plugin choices cannot safely disable dependents because these master lists "
              "could not be read:", file=sys.stderr)
        for n, error in master_errors.items():
            print(f"      {n}: {error}", file=sys.stderr)
    closure = {}

    def deps(n):
        if n not in closure:
            closure[n] = set()
            seen, stack = set(), list(masters.get(n, []))
            while stack:
                x = stack.pop()
                if x not in seen:
                    seen.add(x)
                    stack += masters.get(x, [])
            closure[n] = seen
        return closure[n]

    related = lambda a, b: a in deps(b) or b in deps(a)
    labels = {}
    new_objs = defaultdict(dict)          # cell key -> plugin -> [(id, x, y, z, (owner, index), "p"/"t", rot, scale)]
    settings = defaultdict(list)          # cell key -> [(plugin, {field: value})]
    edits = defaultdict(list)             # (owner, index) -> [(plugin, digest, deleted, object, cell key)]
    cells_of = defaultdict(set)           # plugin -> cells it has a record for (patches are judged by these)
    own_pos = defaultdict(dict)           # interior -> (owner, index) -> (object, x, y, z, owner)
    deletions = defaultdict(lambda: defaultdict(set))   # interior -> plugin -> master references it deletes
    door_final = {}                       # door ref -> (plugin index, cell key, (x,y,z), dest cell, (x,y,z,rz), deleted)
    moved = {}                            # (interior, ref) -> (plugin index, x, y, z): the last plugin to place it
    ref_hist = defaultdict(dict)          # cell key -> ref -> [(plugin index, plugin, object, (x,y,z) or None, scale, deleted)]
    land_v = defaultdict(list)            # exterior grid -> [(plugin index, plugin, VHGT)]
    moved_land_vers, moved_cells = defaultdict(list), defaultdict(list)
    moved_pgrds, moved_interiors = defaultdict(list), set()
    moved_scripts = {}

    # interiors where you chose whose version wins (CELL_WINNERS_FILE): the Cell Fixes patch takes the
    # loser's work there out, so it doesn't count against anyone in that place
    game_dir = os.path.dirname(os.path.abspath(args.data_dir))
    lost_in = {("i", k): l.lower() for k, (_c, w, l) in read_cell_winners(game_dir).items()
               if w.lower() in pos and l.lower() in pos}

    def read(n, p, keys=None, own_digests=None, hist_keys=()):
        try:
            data = read_plugin_bytes(p)
        except OSError as e:
            master_errors[n] = str(e)
            print(f"  WARNING: could not read {n}: {e}", file=sys.stderr)
            return

        def records():
            try:
                yield from iter_records(data)
            except FormatError as e:
                master_errors[n] = str(e)
                print(f"  WARNING: could not fully read {n}: {e}", file=sys.stderr)

        mast = masters.get(n.lower(), [])
        esm = n.lower().endswith(".esm")
        ix = pos[n.lower()] if n.lower() in pos else hist_pos[n.lower()]
        for off, tag, flags, body in records():
            if not collect and own_digests is None and n.lower() in pos:
                if tag == "LAND":
                    iv, vh = first_sub(body, b"INTV"), first_sub(body, b"VHGT")
                    if iv and len(iv) >= 8 and vh and len(vh) >= 4 + 65 * 65:
                        grid = struct.unpack_from("<ii", iv)
                        moved_land_vers[grid].append(
                            (ix, hashlib.md5(vh[:4 + 65 * 65], usedforsecurity=False).digest(), off))
                elif tag == "CELL":
                    key, _label = cell_key(body)
                    if key and key[0] == "e":
                        moved_cells[key[1:]].append((ix, off))
                    elif key:
                        moved_interiors.add(key[1])
                elif tag == "PGRD":
                    gd = first_sub(body, b"DATA")
                    if gd and len(gd) >= 8:
                        nm = cstr(first_sub(body, b"NAME") or b"").lower()
                        moved_pgrds[struct.unpack_from("<ii", gd)].append((ix, off, nm))
                elif tag == "SCPT":
                    header = first_sub(body, b"SCHD")
                    if header:
                        script = cstr(header[:32]).lower()
                        previous = moved_scripts.get(script)
                        if previous is None or previous[0] <= ix:
                            text = cstr(first_sub(body, b"SCTX") or b"")
                            commands = ([] if flags & 0x20 or first_sub(body, b"DELE") is not None
                                        else absolute_script_positions(text))
                            moved_scripts[script] = (ix, n.lower(), commands)
            if tag == "LAND" and own_digests is None:     # for mwfloatfix_data.json: whose land an item sits on
                iv, vh = first_sub(body, b"INTV"), first_sub(body, b"VHGT")
                if iv and len(iv) >= 8 and vh:
                    g = struct.unpack_from("<ii", iv)
                    if keys is None or ("e",) + g in hist_keys:
                        land_v[g].append((ix, n.lower(), vh))
                continue
            if tag != "CELL":
                continue
            key, label = cell_key(body)
            hist_only = keys is not None and key not in keys and own_digests is None
            if key is None or (hist_only and key not in hist_keys):
                continue
            head, pers, _n0, temp = split_cell(body)
            if own_digests is None and lost_in.get(key) == n.lower():
                if not hist_only:
                    cells_of[n.lower()].add(key)
                continue                         # its version of this place is set aside
            if own_digests is None and not hist_only:
                cells_of[n.lower()].add(key)
                labels.setdefault(key, label)
                st = _cell_settings(head)
                if st:
                    settings[key].append((n.lower(), st))
            pts = []
            for bi, block in enumerate(pers + temp):
                bk = block_key(block, mast, n.lower())
                if bk is None:
                    continue
                if own_digests is not None:
                    if bk in own_digests:
                        own_digests[bk] = block_digest(block)
                    continue
                oid = next((cstr(d) for s, d in block if s == "NAME"), "")
                deleted = any(s == "DELE" for s, _d in block)
                if own_digests is None:            # every version of every reference, for mwfloatfix_data.json
                    dd = next((d for s, d in block if s == "DATA" and len(d) >= 24), None)
                    sc = next((struct.unpack_from("<f", d)[0] for s, d in block if s == "XSCL" and len(d) >= 4), 1.0)
                    ref_hist[key].setdefault(bk, []).append(
                        (ix, n.lower(), oid, struct.unpack_from("<3f", dd) if dd else None, sc, deleted))
                    if hist_only:
                        continue
                # the last version of each door's destination (.esm files are read after the .esp files,
                # so the load order position decides, not the reading order)
                dt = next((d for s, d in block if s == "DODT" and len(d) >= 24), None)
                prev = door_final.get(bk)
                if (dt is not None or (deleted and prev)) and (prev is None or prev[0] <= pos[n.lower()]):
                    if dt is None:
                        door_final[bk] = (pos[n.lower()],) + prev[1:5] + (True,)
                    else:
                        dn = next((cstr(d).lower() for s, d in block if s == "DNAM"), "")
                        dd = next((d for s, d in block if s == "DATA" and len(d) >= 24), None)
                        to = struct.unpack_from("<6f", dt)
                        door_final[bk] = (pos[n.lower()], key, struct.unpack_from("<3f", dd) if dd else None,
                                          dn, (to[0], to[1], to[2], to[5]), deleted)
                if bk[0] == n.lower():
                    if deleted:
                        continue
                    dd = next((d for s, d in block if s == "DATA" and len(d) >= 24), None)
                    if dd is not None:
                        x, y, z, rx, ry, rz = struct.unpack_from("<6f", dd)
                        sc = next((struct.unpack_from("<f", d)[0] for s, d in block if s == "XSCL" and len(d) >= 4), 1.0)
                        pts.append((oid, x, y, z, bk, "p" if bi < len(pers) else "t", (rx, ry, rz), sc))
                        if key[0] == "i":
                            own_pos[key][bk] = (oid, x, y, z, n.lower())
                else:
                    if deleted and key[0] == "i":
                        deletions[key][n.lower()].add(bk)
                    elif key[0] == "i":            # moved by a later plugin (a patch): where it ends up
                        dd = next((d for s, d in block if s == "DATA" and len(d) >= 24), None)
                        if dd is not None and moved.get((key, bk), (-1,))[0] < pos[n.lower()]:
                            moved[(key, bk)] = (pos[n.lower()],) + struct.unpack_from("<3f", dd)
                    if not esm:
                        edits[bk].append((n.lower(), block_digest(block), deleted, oid, key))
            if pts:
                new_objs[key][n.lower()] = pts

    print(f"  Reading cells in {len(order)} plugins...", file=sys.stderr)
    for n, p in order:                     # the .esp files first: they decide which cells matter
        if not n.lower().endswith(".esm"):
            read(n, p)
    esp_cells = set(new_objs) | set(settings)
    # Keep patch masters for safe disable decisions above, and use only current patch records below.
    ours_hist = filter_cell_fixes(args, ours_hist)
    for n, p in ours_hist:                 # an auto-merged plugin's cells are only in the auto-merge now
        if n.lower() == AUTO_MERGE_NAME.lower():
            esp_cells |= _cell_keys_of(p)
    # every cell or land an .esp touches: the .esm versions there are what its changes are measured against
    esp_touched = {k for pl, ks in cells_of.items() if not pl.endswith(".esm") for k in ks} | {("e",) + g for g in land_v}
    for n, p in order:
        if n.lower().endswith(".esm"):
            read(n, p, keys=esp_cells, hist_keys=esp_touched)
    for n, p in ours_hist:
        read(n, p, keys=set(), hist_keys=esp_touched)
    for (key, bk), (_pi, x, y, z) in moved.items():
        v = own_pos.get(key, {}).get(bk)
        if v is not None and pos.get(v[4], -1) < _pi:
            own_pos[key][bk] = (v[0], x, y, z, v[4])
    ours_l = [n.lower() for n, _p in ours_hist]
    if aux_only:
        if not ours_hist or CELL_WINNER_PATCH.lower() not in ours_l:
            print(f"  (suite data built without {CELL_WINNER_PATCH}: it isn't in this load order)", file=sys.stderr)
        return write_suite_data(args, plugins, order, ref_hist, land_v, labels, name_of, deps, new_objs, pos,
                                cells_of, own_pos, deletions, door_final, ours_hist)
    # the master's own version of each contested reference, so unchanged ("dirty") copies don't count
    contested = {bk: v for bk, v in edits.items() if len({d for _p, d, _x, _o, _k in v}) > 1
                 and len({p for p, *_r in v}) > 1}
    by_owner = defaultdict(dict)
    for bk in contested:
        by_owner[bk[0]][bk] = None
    for owner, want in by_owner.items():
        p = dict((n.lower(), pp) for n, pp in order).get(owner)
        if p:
            read(name_of[owner], p, keys=set(), own_digests=want)

    pairs = defaultdict(lambda: {"place": [], "refs": [], "settings": [], "score": 0})

    def pair_key(a, b):
        return (a, b) if pos[a] < pos[b] else (b, a)

    # 1. new objects in the same spot
    for key, per in new_objs.items():
        big = [(pl, pts) for pl, pts in per.items() if len(pts) >= min_new]
        if len(big) < 2:
            continue
        radius = 256.0 if key[0] == "e" else 128.0
        for i in range(len(big)):
            for j in range(i + 1, len(big)):
                (a, pa), (b, pb) = big[i], big[j]
                if related(a, b):
                    continue
                grid = defaultdict(list)
                for o in pb:
                    grid[(int(o[1] // radius), int(o[2] // radius))].append(o)
                close, dup, example = 0, 0, None
                for o in pa:
                    gx, gy = int(o[1] // radius), int(o[2] // radius)
                    near = [q for dx in (-1, 0, 1) for dy in (-1, 0, 1) for q in grid.get((gx + dx, gy + dy), ())
                            if (q[1] - o[1]) ** 2 + (q[2] - o[2]) ** 2 <= radius * radius and abs(q[3] - o[3]) <= radius]
                    if near:
                        close += 1
                        example = example or (o[0], near[0][0])
                        if any(q[0].lower() == o[0].lower() and (q[1] - o[1]) ** 2 + (q[2] - o[2]) ** 2 < 64 for q in near):
                            dup += 1
                frac = close / min(len(pa), len(pb))
                if close < 3:
                    continue
                major = close >= 10 and frac >= 0.25
                pk = pair_key(a, b)
                if dup:
                    example = next(((o[0], o[0]) for o in pa for q in grid.get((int(o[1] // radius), int(o[2] // radius)), ())
                                    if q[0].lower() == o[0].lower() and (q[1] - o[1]) ** 2 + (q[2] - o[2]) ** 2 < 64), example)
                pairs[pk]["place"].append((key, len(per[pk[0]]), len(per[pk[1]]), close, dup, example, major))
                pairs[pk]["score"] += (100 if major else 10) + close + 5 * dup
    # 2. the same placed objects changed differently
    master_dig = {}
    for owner, want in by_owner.items():
        master_dig.update(want)
    for bk, v in contested.items():
        md = master_dig.get(bk)
        real = [(p, d, x, o, k) for p, d, x, o, k in v if d != md]
        for i in range(len(real)):
            for j in range(i + 1, len(real)):
                a, b = real[i], real[j]
                if a[0] == b[0] or a[1] == b[1] or related(a[0], b[0]):
                    continue
                pk = pair_key(a[0], b[0])
                pairs[pk]["refs"].append((a[4], a[3] or b[3], a[2] or b[2]))
                pairs[pk]["score"] += 2
    # 3. cell settings
    for key, hist in settings.items():
        base = {}
        for pl, st in hist:
            if pl.endswith(".esm"):
                base.update(st)
        for field in CELL_SETTING_NAMES:
            ch = [(pl, st[field]) for pl, st in hist if not pl.endswith(".esm") and field in st
                  and st[field] != base.get(field)]
            for i in range(len(ch)):
                for j in range(i + 1, len(ch)):
                    (a, va), (b, vb) = ch[i], ch[j]
                    if a == b or va == vb or related(a, b):
                        continue
                    pk = pair_key(a, b)
                    later_v, earlier_v = (vb, va) if pos[b] > pos[a] else (va, vb)
                    pairs[pk]["settings"].append((key, field, earlier_v, later_v))
                    pairs[pk]["score"] += 3
    pairs = {k: v for k, v in pairs.items() if not (quiet & set(k))}
    if getattr(args, "only", None):
        only = {o.lower() for o in args.only}
        pairs = {k: v for k, v in pairs.items() if k[0] in only or k[1] in only}
    def cell_name(key):
        lab = (labels.get(key) or "").strip()
        if key[0] == "i":
            return f"'{lab}'"
        return f"{lab}" if lab and not lab.startswith("(") else f"Wilderness ({key[1]}, {key[2]})"

    total_new = Counter()
    for per in new_objs.values():
        for pl, pts in per.items():
            total_new[pl] += len(pts)
    for (a, b), c in pairs.items():                 # nearly everything placed twice: two versions of one mod
        dups = sum(p[4] for p in c["place"])
        c["doubled"] = dups >= 20 and dups >= 0.6 * min(total_new[a], total_new[b])
        c["dups"] = dups
        if c["doubled"]:
            c["score"] += 100000
    # a patch for both - a plugin with both as masters that has records for every cell where they conflict -
    # has already decided those cells: the conflict is void. One that covers only some cells is mentioned.
    patched = {}
    active = list(pos)
    for (a, b), c in list(pairs.items()):
        cells = {t[0] for t in c["place"]} | {t[0] for t in c["refs"]} | {t[0] for t in c["settings"]}
        best, best_n = [], 0
        for pl in active:
            if pl in (a, b) or not ({a, b} <= deps(pl)):
                continue
            n = len(cells & cells_of.get(pl, set()))
            if n == len(cells):
                best.append(pl)
            elif n > best_n:
                best_n, partial = n, pl
        if best:
            patched[(a, b)] = (c, best)
            del pairs[(a, b)]
        elif best_n:
            c["patched_some"] = (partial, best_n, len(cells))
    def cell_ctx():
        return {"pairs": pairs, "name_of": name_of, "total_new": total_new, "pos": pos, "masters": masters,
                "doubled": lambda: doubled_objects(args, order, new_objs, pos, name_of, deps, cells_of),
                "overlaps": lambda: overlap_objects(order, new_objs, pos, name_of, deps, cells_of,
                                                    doubled_objects(args, order, new_objs, pos, name_of, deps,
                                                                    cells_of)),
                "edits": edits, "ref_hist": ref_hist}
    if not collect:
        if master_errors and (incompatible_only or getattr(args, "only_incompatible", False)):
            print("ERROR: cannot check incompatible plugins until unreadable plugins are repaired.",
                  file=sys.stderr)
            return 2
        for rows in (*moved_land_vers.values(), *moved_cells.values()):
            rows.sort(key=lambda row: row[0])
        grids = {grid: (pi, off) for grid, rows in moved_pgrds.items()
                 for pi, off, nm in [max((r for r in rows if r[2] not in moved_interiors), default=(-1, 0, ""))]
                 if pi >= 0}
        world = Placements(order, moved_cells, moved_land_vers, masters)
        land_pairs = incompatible_land_plugins(world, grids, ((owner, commands)
                                                 for _pi, owner, commands in moved_scripts.values()))
        possible_land = []
        for (owner, mover), evidence in land_pairs.items():
            if getattr(args, "only", None) and not ({owner, mover} & {n.lower() for n in args.only}):
                continue
            if not evidence["requires_choice"]:
                possible_land.append((owner, mover, evidence))
                continue
            pk = pair_key(owner, mover)
            if pk in patched:
                pairs[pk] = patched.pop(pk)[0]
            c = pairs.setdefault(pk, {"place": [], "refs": [], "settings": [], "score": 0,
                                      "doubled": False, "dups": 0})
            c["incompatible"] = evidence
            c["score"] += 1000000
        if possible_land and not incompatible_only:
            print(f"  Moved land: {len(possible_land)} plugin pair(s) have old-site objects without evidence "
                  "of an unrepairable terrain, pathgrid or script conflict; review them:")
            for owner, mover, evidence in possible_land[:10]:
                print(f"      {name_of[owner]} vs {name_of[mover]}: {len(evidence['cells'])} cell(s)")
            if len(possible_land) > 10:
                print(f"      ... and {len(possible_land) - 10} more")
        if incompatible_only:
            incompatible = [(a, b) for (a, b), c in pairs.items() if c.get("incompatible")]
            if not incompatible:
                merged = OUR.generated_lower(read_merge_record(os.path.dirname(os.path.abspath(args.data_dir))))
                if keep is not None and not (merged & set(pos)):
                    keep["ctx"] = cell_ctx()
                return 0
            if preserve_saves(args) == "strict":
                print("WARNING: incompatible moved-land plugins are active (--preserve-saves=strict keeps them):",
                      file=sys.stderr)
                for a, b in incompatible:
                    print(f"  {name_of[a]} vs {name_of[b]}", file=sys.stderr)
                return 0
            if not cell_conflicts_interactive(args):
                print("ERROR: incompatible moved-land plugins must be resolved before building or merging:",
                      file=sys.stderr)
                for a, b in incompatible:
                    print(f"  {name_of[a]} vs {name_of[b]}", file=sys.stderr)
                print("Run --cell-conflicts interactively, or unmerge first if these plugins are merged.",
                      file=sys.stderr)
                return 2
    if collect:
        return cell_ctx()
    doors_at, arrivals = defaultdict(list), defaultdict(list)
    for bk, (_pi, ckey, at, dest, to, dele) in door_final.items():
        if dele:
            continue
        arrivals[dest].append(to)
        doors_at[ckey].append((at, dest, to))
    lost = []
    print("  Working through rearranged cells and stranded doors, please be patient...", file=sys.stderr, flush=True)
    report_rearranged(order, own_pos, deletions, new_objs, labels, pos, name_of, deps, cells_of,
                      doors_at, arrivals, lost)

    def write_auxiliary():
        if args.dry_run:
            return
        if IN_FULL and not FULL_FINAL_PASS:
            # --full's last --fix rewrites all of this from the final load order; only the stranded objects are
            # needed sooner (Cell Fixes reads them for doors that arrive among them)
            print("  MWSE suite data (mwcollide, mwfloatfix, distant land, mwperformers, quests): written by --full's "
                  "last step, from the final load order")
            try:
                write_stranded_data(args, order, lost)
            except (OSError, ValueError) as e:
                print(f"  (could not write {STRANDED_DATA}: {e})", file=sys.stderr)
            return
        try:
            write_collide_data(args, order, new_objs, labels, pos, name_of, deps, cells_of)
        except (OSError, ValueError) as e:
            print(f"  (could not write {COLLIDE_DATA}: {e})", file=sys.stderr)
        try:
            write_float_data(args, order, ref_hist, land_v, labels, name_of, deps,
                             ours=ours_l, ours_names=[n for n, _p in ours_hist])
        except (OSError, ValueError) as e:
            print(f"  (could not write mwfloatfix_data.json: {e})", file=sys.stderr)
        try:
            write_performer_data(args, order, ref_hist, labels)
        except (OSError, ValueError) as e:
            print(f"  (could not write {PERFORMERS_DATA}: {e})", file=sys.stderr)
        try:
            write_quest_data(args, order)
        except (OSError, ValueError, FormatError) as e:
            print(f"  (could not write {QUESTS_DATA}: {e})", file=sys.stderr)
        print("  Working through distant land (which hidden objects to leave out of it), please be patient...",
              file=sys.stderr, flush=True)
        try:
            write_ghost_statics(os.path.dirname(os.path.abspath(args.data_dir)), args.data_dir, plugins)
        except (OSError, ValueError, FormatError) as e:
            print(f"  (could not write the distant land overrides: {e})", file=sys.stderr)
        try:
            write_stranded_data(args, order, lost)
        except (OSError, ValueError) as e:
            print(f"  (could not write {STRANDED_DATA}: {e})", file=sys.stderr)

    if not pairs and not patched:
        print("  No conflicts found between plugins that don't know about each other.")
        write_auxiliary()
        return 0
    if patched:
        print(f"  {len(patched)} pair(s) already handled by a patch (a plugin made for both, covering every cell "
              f"where they conflict); not counted below:")
        for (a, b), (c, pls) in sorted(patched.items(), key=lambda kv: -kv[1][0]["score"]):
            print(f"    {name_of[a]}  vs  {name_of[b]}: patched by {', '.join(name_of[x] for x in pls)}")
        if not pairs:
            print("  No other conflicts.")
            write_auxiliary()
            return 0
    # pairs whose only trouble is a few objects near each other (no layout clash, no object changed both
    # ways, no cell setting, nothing placed twice): mwcollide hides what actually overlaps as the cell loads,
    # and the rest is just two mods' clutter side by side. Counted, not asked about.
    def collide_only(c):
        return (not c["refs"] and not c["settings"] and not c.get("doubled") and c["place"]
                and not c.get("incompatible") and not any(p[6] for p in c["place"]))
    by_collide = {k: c for k, c in pairs.items() if collide_only(c)}
    if by_collide:
        pairs = {k: c for k, c in pairs.items() if k not in by_collide}
        print(f"  {len(by_collide)} pair(s) only put a few objects near each other: mwcollide hides the ones that "
              f"overlap as the cell loads; not counted below (--conflict-all-places lists them)")
        if getattr(args, "conflict_all_places", False):
            for (a, b), c in sorted(by_collide.items(), key=lambda kv: -kv[1]["score"]):
                print(f"    {name_of[a]}  vs  {name_of[b]}: {sum(p[3] for p in c['place'])} object(s) near each "
                      f"other in {len(c['place'])} cell(s)")
        if not pairs:
            print("  No other conflicts.")
            write_auxiliary()
            return 0
    ranked = sorted(pairs.items(), key=lambda kv: -kv[1]["score"])
    majors = [kv for kv in ranked if any(p[6] for p in kv[1]["place"]) or len(kv[1]["refs"]) >= 20]
    doubled = [kv for kv in ranked if kv[1]["doubled"]]
    print(f"  {len(pairs)} pair(s) of plugins conflict; {len(majors)} major"
          + (f", {len(doubled)} of them DOUBLED (the same objects placed twice)" if doubled else "")
          + ". Most serious first.")
    print("  (pairs where one plugin is a master of the other are left out: one was made with the other in view)")
    shown = ranked if args.conflict_all else ranked[:args.conflict_top]
    remembered = read_conflict_answers(os.path.dirname(os.path.abspath(args.data_dir)))
    _rp = MP.state_path(os.path.dirname(os.path.abspath(args.data_dir)), RULES_FILE)
    try:                                           # every [Order]/[Exact]/[Near*] rule in the rules file
        _rt = open(_rp, encoding="cp1252", errors="replace").read() if os.path.exists(_rp) else ""
        _rules = ordering_rules(parse_rules(_rp, _rt)[0])
    except Exception:
        _rules = []

    def ruled_first(a, b):
        """The plugin your rules load first of the two, or None."""
        for r in _rules:
            if a in r and b in r:
                return a if r.index(a) < r.index(b) else b
        return None

    def answer_text(a, b):
        r_ = remembered.get("|".join(sorted((a, b))))
        if not r_ or r_.get("do") == "skip":
            first = ruled_first(a, b)
            if first:
                second = b if first == a else a
                return (f"decided by an [Order] rule in {RULES_FILE}: {name_of.get(second, second)} loads after "
                        f"{name_of.get(first, first)}, so its version wins; not asked")
            if a.lower().endswith(".esm") != b.lower().endswith(".esm"):
                return ("not asked: an .esm always loads before an .esp, so the .esp's version wins and no "
                        "order can change it (turn one off, or a patch that moves one, if it looks wrong)")
            return "no answer yet (you'll be asked)"
        who, when = r_.get("plugin", ""), r_.get("when", "")
        other = next((x for x in r_.get("pair", []) if x.lower() != who.lower()), "the other")
        what = {"order": f"{other} wins ([Order] rule: {who} loads first)",
                "cell": f"{who}'s version of the rebuilt interior(s) wins (Cell Fixes)",
                "keep": f"{who} keeps winning (confirmed; an .esm always loads first)",
                "off": f"turn off {who}",
                "skip": "skipped (left as it is)"}.get(r_.get("do"), str(r_.get("do")))
        return what + (f"  [{when}]" if when else "")

    for (a, b), c in shown:
        major = any(p[6] for p in c["place"]) or len(c["refs"]) >= 20
        kind = "INCOMPATIBLE" if c.get("incompatible") else "DOUBLED" if c["doubled"] else "MAJOR" if major else "minor"
        print(f"\n=== {kind}: {name_of[a]}  vs  {name_of[b]}")
        print("    your answer: " + ("one side must be turned off" if c.get("incompatible") else answer_text(a, b)))
        if c.get("incompatible"):
            evidence = c["incompatible"]
            print(f"    moved land leaves {', '.join(sorted(evidence['evidence']))} at the old location in "
                  f"{len(evidence['cells'])} cell(s); choose which plugin and its dependents to keep")
        if c["doubled"]:
            print(f"    {c['dups']} identical objects are placed twice in the same spot (of {total_new[a]} and "
                  f"{total_new[b]} new objects): these look like two versions of the same mod, or one already "
                  f"contains the other. Keep only one of them active")
        print(f"    {name_of[b]} loads later, so where they disagree its version wins")
        if c.get("patched_some"):
            pl, k, t = c["patched_some"]
            print(f"    {name_of[pl]} patches the two of them, but only in {k} of the {t} cell(s) where they conflict")
        if c["place"]:
            places = sorted(c["place"], key=lambda t: -t[3])
            print(f"    builds in the same spot in {len(places)} cell(s):")
            for key, na, nb, close, dup, ex, mj in places[:6]:
                extra = f"; {dup} identical object(s) placed twice" if dup else ""
                print(f"      {cell_name(key)}: adds {na} vs {nb} new objects, {close} of them within "
                      f"{'256' if key[0] == 'e' else '128'} units of the other's{extra}"
                      + (f" (e.g. '{ex[0]}' next to '{ex[1]}')" if ex else ""))
            if len(places) > 6:
                print(f"      ... and {len(places) - 6} more cell(s)")
        if c["refs"]:
            cells = Counter(k for k, _o, _d in c["refs"])
            dels = sum(1 for _k, _o, d in c["refs"] if d)
            print(f"    both change {len(c['refs'])} of the same placed objects differently"
                  + (f" ({dels} deleted by one of them)" if dels else "") + ", in " +
                  ", ".join(f"{cell_name(k)} ({n})" for k, n in cells.most_common(4))
                  + (f" and {len(cells) - 4} more cell(s)" if len(cells) > 4 else ""))
        if c["settings"]:
            print("    both change the same cell settings:")
            for key, field, ev, lv in c["settings"][:5]:
                print(f"      {cell_name(key)} {CELL_SETTING_NAMES[field]}: {_show_setting(field, ev)}  ->  "
                      f"{_show_setting(field, lv)} (wins)")
            if len(c["settings"]) > 5:
                print(f"      ... and {len(c['settings']) - 5} more")
        if c.get("incompatible"):
            print("    -> load order alone cannot safely repair this moved-land conflict")
        elif c["doubled"]:
            pass
        elif c["place"]:
            print("    -> the two build over each other: expect overlapping or floating objects. Usually only "
                  "one of them should be used there, or a compatibility patch that moves one")
        elif c["refs"] or c["settings"]:
            print(f"    -> if {name_of[a]}'s changes should win, load it after {name_of[b]} "
                  f"(an [Order] rule); if both matter, a patch that combines them is needed")
    if len(ranked) > len(shown):
        print(f"\n  ... and {len(ranked) - len(shown)} smaller conflict(s) (--conflict-all lists them all)")
    interactive = cell_conflicts_interactive(args)
    if interactive or (getattr(args, "use_answers", False) and not args.dry_run):
        # every pair is asked (or replayed), not only the ones printed above: --conflict-top limits the summary
        ask_ranked = ([(k, c) for k, c in ranked if c.get("incompatible")]
                      if getattr(args, "only_incompatible", False) else ranked)
        if ask_ranked:
            rc = conflict_session(args, ask_ranked, name_of, masters, total_new, plugins, labels)
            if rc:
                return rc
            current = read_load_order(args) or []
            if {n.lower() for n in current} != {n.lower() for n, _p in plugins}:
                lookup = index_dir(os.path.abspath(args.data_dir))
                missing = [n for n in current if n.lower() not in lookup]
                if missing:
                    print("ERROR: cannot rebuild conflict data; active plugins are missing: " + ", ".join(missing),
                          file=sys.stderr)
                    return 2
                again = copy.copy(args)
                again.no_interactive, again.use_answers, again.only_new = True, False, False
                print("  Load order changed: refreshing conflict data for the remaining plugins.")
                return run_cell_conflicts(again, [(n, lookup[n.lower()]) for n in current])
            write_auxiliary()
            return 0
    save_pending_cell_conflicts(args, ranked)
    if any(c.get("incompatible") for _k, c in ranked):
        print("\nERROR: incompatible moved-land plugins need a choice before building patches. "
              "Run --cell-conflicts interactively.")
        return 0 if args.dry_run else 2
    write_auxiliary()
    return 0


# --------------------------------------------------------------------------
# Who uses whose objects: a plugin can be turned off only if no other active plugin relies on what it adds
# --------------------------------------------------------------------------


NEW_CONFLICTS_FILE = "mwdialog_new_conflicts.txt"     # pairs the last --use-answers run had no answer for


POSTPONED = []                                       # pairs postponed ([s]) in this session


def conflict_rule_backup_path(rules_path):
    return stamped_backup(rules_path)


def conflict_choice(index, total, kind, a, b, conflict, labels, options, default,
                    off_plans, blockers, active_names, lua_named):
    return input("  > ").strip().lower()


def move_conflict_plugins(args, names):
    return move_doubled_plugins(args, names)


def rollback_conflict_moves(moved):
    for source, target in reversed(moved):
        if os.path.exists(source):
            raise FileExistsError(f"Cannot restore {source}: a file already exists")
        os.replace(target, source)


def conflict_session(args, ranked, name_of, masters, total_new, plugins=(), labels=None):
    """The session, then: if you postponed any, an offer to go over them again - from scratch, so the
    blacklist, the load order (plugins turned off meanwhile), the rules and your answers are read anew,
    and only what is still unanswered is asked."""
    POSTPONED.clear()
    rc = _conflict_session(args, ranked, name_of, masters, total_new, plugins, labels)
    if POSTPONED and not args.dry_run and not getattr(args, "use_answers", False) and sys.stdin.isatty():
        try:
            ans = input(f"\nYou put off {len(POSTPONED)} conflict(s). Go over them again now (everything is read "
                        f"again first: blacklist, turned-off plugins, rules, answers)? [y/N] ").strip().lower()
        except EOFError:
            ans = "n"
        if ans in ("y", "yes"):
            argv2 = [args.data_dir, "--cell-conflicts", "--only-new"]
            if args.ini:
                argv2 += ["--ini", args.ini]
            return main(argv2)
    return rc


def _conflict_session(args, ranked, name_of, masters, total_new, plugins=(), labels=None):
    """--cell-conflicts in a console: go through the conflicts, most serious first, and for each one
    add an [Order] rule (either way) or turn one of the two plugins off. Offers --sort at the end."""
    game_dir = os.path.dirname(os.path.abspath(args.data_dir))
    rules_path = MP.state_path(game_dir, RULES_FILE)
    needed = {m for ms in masters.values() for m in ms}            # masters of something active
    # what earlier runs of this session added is replaced, not added to: this run's answers are the ones that count
    text = open(rules_path, encoding="cp1252", errors="replace").read() if os.path.exists(rules_path) else ""
    own_text, earlier = split_conflict_rules(text)
    existing = ordering_rules(parse_rules(rules_path, own_text)[0])
    earlier_l = {(a.lower(), b.lower()) for a, b in earlier}
    remove_earlier = earlier and not args.dry_run and not getattr(args, "only_incompatible", False)
    if remove_earlier:
        # wiped before anything is read or asked: this session starts from your own rules only
        shutil.copy2(rules_path, conflict_rule_backup_path(rules_path))
        with atomic_open(rules_path, encoding="cp1252", errors="replace", newline="\r\n") as f:
            f.write(own_text)
        print(f"\nRemoved the {len(earlier)} [Order] rule(s) earlier --cell-conflicts runs added to {RULES_FILE} "
              f"(backed up first); a pair an earlier run decided shows what it chose.")

    def has_rule(first, second):
        return any(first in r and second in r and r.index(first) < r.index(second) for r in existing)

    labels = labels or {}
    winners = read_cell_winners(game_dir)
    new_winners = {}

    def rebuilt(c):
        """The interiors both rebuilt (major: much of each built over the other)."""
        return [p[0] for p in c["place"] if p[6] and p[0][0] == "i"]

    def chosen(a, b, c):
        cs = rebuilt(c)
        return bool(cs) and all(k[1] in winners and {winners[k[1]][1].lower(), winners[k[1]][2].lower()} == {a, b}
                                for k in cs)

    new_rules, turned_off = [], []
    lost = []                                        # plugins that now always lose (not asked about again)
    active_names = {n.lower(): n for n, _p in plugins}
    active_merges = ({AUTO_MERGE_NAME.lower()} | {n.lower() for n in read_merge_record(game_dir)}) & active_names.keys()
    generated = [n for n, _p in plugins if is_our_patch(n)]
    lua_named = lua_required_plugins(args.data_dir) if plugins else set()
    answers = read_conflict_answers(game_dir)        # last time's answers: the defaults
    answered = {}
    only_new = bool(getattr(args, "only_new", False))       # --only-new: replay answered pairs, ask the new ones
    use_all = bool(getattr(args, "use_answers", False))     # --use-answers: last time's answer for every pair
    if use_all and cell_conflicts_interactive(args):        # someone is there: the pairs with no answer are asked
        use_all, only_new = False, True
    auto_known = False                                       # [a]: the same, but new pairs are still asked

    def forget_now(k):
        """An old "skip" answer is dropped: a postponed pair has no answer."""
        if args.dry_run:
            return
        cur = read_conflict_answers(game_dir)
        if cur.pop(k, None) is not None:
            write_conflict_answers(game_dir, cur)
        answers.pop(k, None)

    def save_now(k):
        """Each answer is written to the answers file the moment it's given: a crash or a closed window
        loses nothing. Run again and those pairs come back answered ([a] or --only-new takes them)."""
        if args.dry_run or getattr(args, "use_answers", False) and use_all:
            return
        cur = read_conflict_answers(game_dir)
        cur[k] = answered[k]
        write_conflict_answers(game_dir, cur)
    unanswered = []                                         # pairs with no answer yet (left for you)
    # An .esm always loads before every .esp, so an [Order] rule can't change who wins between them:
    # list those pairs as warnings and only ask about the rest.
    # (one that both rebuilt an interior is still asked: whose version of the place wins doesn't depend on order)
    mixed = lambda k: k[0].endswith(".esm") != k[1].endswith(".esm")
    esm_vs_esp = [(k, c) for k, c in ranked if mixed(k) and not rebuilt(c) and not c.get("incompatible")]
    if esm_vs_esp:
        print("\n" + "=" * 70 + f"\nWARNINGS: {len(esm_vs_esp)} conflict(s) between an .esm and an .esp"
              "\n(an .esm always loads first, so the .esp always wins; no [Order] rule can change that)\n" + "=" * 70)
        for (a, b), c in esm_vs_esp:
            esm, esp = (name_of[a], name_of[b]) if a.endswith(".esm") else (name_of[b], name_of[a])
            parts = []
            if c["place"]:
                parts.append(f"same spot in {len(c['place'])} cell(s)")
            if c["refs"]:
                parts.append(f"{len(c['refs'])} same objects")
            if c["settings"]:
                parts.append(f"{len(c['settings'])} cell setting(s)")
            extra = f"; {c['dups']} objects placed twice" if c.get("doubled") else ""
            print(f"  WARN {esp} overrides {esm}: {', '.join(parts)}{extra}")
        ranked = [(k, c) for k, c in ranked if not mixed(k) or rebuilt(c) or c.get("incompatible")]
    # interiors where you already chose whose version wins: decided
    picked = [(k, c) for k, c in ranked if not c.get("incompatible") and chosen(k[0], k[1], c)]
    if picked:
        print("\n" + "=" * 70 + f"\nREBUILT INTERIORS ALREADY CHOSEN: {len(picked)} conflict(s) (not asked; "
              f"{CELL_WINNERS_FILE})\n" + "=" * 70)
        for (a, b), c in picked:
            for k in rebuilt(c):
                cell, w, _l = winners[k[1]]
                print(f"  WARN '{cell}': {w}'s version wins ({name_of[a]} vs {name_of[b]})")
        picked_keys = {k for k, _c in picked}
        ranked = [(k, c) for k, c in ranked if k not in picked_keys]
    # pairs your own rules already order: decided, so only a warning
    ruled = [(k, c) for k, c in ranked if not c.get("incompatible")
             and (has_rule(k[0], k[1]) or has_rule(k[1], k[0]))]
    if ruled:
        print("\n" + "=" * 70 + f"\nALREADY DECIDED BY YOUR RULES: {len(ruled)} conflict(s) (not asked)\n" + "=" * 70)
        for (a, b), c in ruled:
            first, second = (a, b) if has_rule(a, b) else (b, a)
            extra = f"; {c['dups']} objects placed twice" if c.get("doubled") else ""
            print(f"  WARN {name_of[second]} wins over {name_of[first]} where they conflict (your [Order] rule){extra}")
        ruled_keys = {k for k, _c in ruled}
        ranked = [(k, c) for k, c in ranked if k not in ruled_keys]
    if not ranked:
        print("\nNo conflicts left to decide.")
        return 0
    # a plugin kept against an incompatible partner wins its other incompatible pairs without asking
    kept_winners = set()
    # plugins that already lost an INCOMPATIBLE choice (loser, winner): resolved for as long as the winner is active
    loss_records = read_incompatible_losers(game_dir)
    present = {n.lower() for n in active_names} | merged_away(game_dir, os.path.abspath(args.data_dir))

    def standing_wins(n):
        """The plugins `n` lost an incompatibility to that are still here (active, and not turned off in this run)."""
        gone = {x.lower() for x, _w in turned_off}
        return [w for l, w in loss_records if l == n and w in present and w not in gone]

    strict_saves = preserve_saves(args) == "strict"    # no plugin is turned off: such answers are reported only
    for (a_, b_), c_ in ranked:
        last_ = answers.get("|".join(sorted((a_, b_)))) or {}
        if c_.get("incompatible") and last_.get("do") == "off" and last_.get("plugin"):
            kept_winners.add(b_ if last_["plugin"].lower() == a_ else a_)
    _use = []

    def use_index():
        """Which plugins use which objects: read fresh once for the session, then reused."""
        if not _use:
            _use.append(object_use(plugins, refresh=True))
        return _use[0]

    print("\n" + "=" * 70 + "\nCHOOSE WHAT TO DO (most serious first; Enter takes last time's answer, or skips; "
          "s skips, a takes last time's answers for the rest, q stops)\n" + "=" * 70)
    for i, ((a, b), c) in enumerate(ranked, 1):
        if a in {x.lower() for x, _w in turned_off} or b in {x.lower() for x, _w in turned_off}:
            continue
        if a in {x.lower() for x in lost} or b in {x.lower() for x in lost}:
            continue                                 # one of them now always loses: nothing left to decide
        A, B = name_of[a], name_of[b]
        kind = ("INCOMPATIBLE" if c.get("incompatible") else "DOUBLED" if c.get("doubled") else
                "MAJOR" if (any(p[6] for p in c["place"]) or len(c["refs"]) >= 20) else "minor")
        pair_key = "|".join(sorted((a, b)))
        last = answers.get(pair_key) or {}
        if last.get("do") == "skip":
            last = {}                                # skipped = postponed: asked again, never an answer
        synthetic, because = "", ""
        if c.get("incompatible"):
            la, lb = standing_wins(a), standing_wins(b)
            if bool(la) != bool(lb) or (la and lb and (b in la) != (a in lb)):
                a_loses = bool(la) and (not lb or b in la)
                (loser, winner), seen = ((A, B), la) if a_loses else ((B, A), lb)
                last, synthetic = {"do": "off", "plugin": loser}, winner
                because = f"{loser} already lost an incompatibility to {name_of.get(seen[0], seen[0])} ({INCOMPATIBLE_LOSERS_FILE})"
        if not last and c.get("incompatible") and (a in kept_winners) != (b in kept_winners):
            winner, loser = (A, B) if a in kept_winners else (B, A)
            last, synthetic = {"do": "off", "plugin": loser}, winner   # it already won: no need to ask
        quick = bool(last.get("do") and last.get("plugin")) and (use_all or only_new or auto_known or bool(synthetic))
        if strict_saves and (c.get("incompatible") or last.get("do") == "off"):
            what = f"last time's answer turns off {last['plugin']}" if last.get("do") == "off" else "incompatible"
            print(f"[{i}/{len(ranked)}] {A} vs {B}: {what}: left as it is (--preserve-saves=strict)")
            continue

        def build(say, only_off):
            """The pair's details (said with `say`) and its options; only_off: plan only that side's turn-off."""
            parts = []
            if c["place"]:
                parts.append(f"build in the same spot in {len(c['place'])} cell(s)")
            if c["refs"]:
                parts.append(f"change {len(c['refs'])} of the same objects")
            if c["settings"]:
                parts.append(f"change {len(c['settings'])} cell setting(s)")
            if parts:
                say(f"    they {', '.join(parts)}; {B} loads later, so its version wins now")
            if c.get("incompatible"):
                evidence = c["incompatible"]
                say(f"    moved land leaves {', '.join(sorted(evidence['evidence']))} at the old location in "
                      f"{len(evidence['cells'])} cell(s); one side must be turned off")
            if c.get("patched_some"):
                pl, k, t = c["patched_some"]
                say(f"    ({name_of.get(pl, pl)} patches the two of them, but only in {k} of these {t} cell(s))")
            if c.get("doubled"):
                say(f"    {c['dups']} identical objects are placed twice: two versions of one mod, keep only one")
            if (a, b) in earlier_l:
                say(f"    (an earlier run chose: {B} after {A})")
            elif (b, a) in earlier_l:
                say(f"    (an earlier run chose: {A} after {B})")
            if c.get("incompatible"):
                opts = {}
                say("    Load order and automatic relocation cannot safely resolve this conflict.")
            elif mixed((a, b)):
                # an .esm always loads before an .esp: no [Order] rule changes who wins, but the user can still
                # confirm the winner (remembered, so it is not asked again)
                opts = {"1": ("keep", B, A, f"keep {B} winning")}
                say(f"  [1] keep  {B} winning   (an .esm always loads before an .esp; nothing changes)")
            else:
                opts = {"1": ("order", A, B, f"keep {B} winning"), "2": ("order", B, A, f"make {A} win")}
                say(f"  [1] keep  {B} winning   (adds [Order] {A} > {B})")
                say(f"  [2] make  {A} win   (adds [Order] {B} > {A})")
            rb = [] if c.get("incompatible") else rebuilt(c)
            if rb:
                names = ", ".join(f"'{labels.get(k, k[1])}'" for k in rb[:4]) + (f" and {len(rb) - 4} more" if len(rb) > 4 else "")
                say(f"    both rebuilt {names}")
                opts["5"] = ("cell", B, A, f"{B}'s version of the rebuilt interior(s)")
                opts["6"] = ("cell", A, B, f"{A}'s version of the rebuilt interior(s)")
                say(f"  [5] use {B}'s version of {'that place' if len(rb) == 1 else 'those places'}: {A}'s objects "
                      f"there are removed and its doors in arrive in {B}'s layout")
                say(f"  [6] use {A}'s version of {'that place' if len(rb) == 1 else 'those places'} (the same, the "
                      f"other way round)")
            off_plans, blockers = {}, {}
            for key, n, keep in (("3", A, B), ("4", B, A)):
                if (only_off is not None and n.lower() != only_off) or strict_saves:
                    continue                             # replaying an answer: only its side is planned
                if not plugins:
                    if n.lower() in needed:
                        blockers[key] = f"can't turn off {n}: another active plugin needs it as a master"
                        say(f"  [{key}] ({blockers[key]})")
                        continue
                    plan = {n.lower(): ("selected", "")}
                else:
                    errors = getattr(args, "_cell_master_errors", {})
                    if errors:
                        blockers[key] = f"can't safely turn off {n}: some active master lists could not be read"
                        say(f"  [{key}] ({blockers[key]})")
                        continue
                    if active_merges:
                        merges = ", ".join(active_names[p] for p in sorted(active_merges))
                        blockers[key] = f"can't safely turn off {n}: unmerge {merges} first"
                        say(f"  [{key}] ({blockers[key]})")
                        continue
                    try:
                        plan = disable_dependents(plugins, masters, [n], [x for x, _w in turned_off], generated,
                                                  use=use_index())
                    except (OSError, FormatError, ValueError) as e:
                        blockers[key] = f"can't safely turn off {n}: {e}"
                        say(f"  [{key}] ({blockers[key]})")
                        continue
                    if keep.lower() in plan:
                        blockers[key] = f"can't turn off {n}: {keep} also depends on it"
                        say(f"  [{key}] ({blockers[key]})")
                        continue
                    if AUTO_MERGE_NAME.lower() in plan:
                        blockers[key] = f"can't turn off {n}: {AUTO_MERGE_NAME} depends on it; unmerge first"
                        say(f"  [{key}] ({blockers[key]})")
                        continue
                off_plans[key] = plan
                others = [active_names.get(p, name_of.get(p, p)) for p in plan if p != n.lower()]
                label = f"turn off {n}" + (f" and {len(others)} dependent plugin(s)" if others else "")
                opts[key] = ("off", n, keep, label)
                say(f"  [{key}] {label}")
                if others:
                    say("      also set aside: " + ", ".join(others))
                lua_affected = [active_names[p] for p in plan if p in lua_named and p in active_names]
                if lua_affected:
                    say("      WARNING: MWSE Lua or metadata also names: " + ", ".join(lua_affected)
                          + "; review those mods separately")
            if not c.get("incompatible"):
                # the plugin never takes part in a cell conflict again (the generated conflict blacklist)
                opts["7"] = ("lose", A, B, f"{A} always loses")
                opts["8"] = ("lose", B, A, f"{B} always loses")
                say(f"  [7] {A} always loses   [8] {B} always loses")
            return opts, off_plans, blockers

        def pick(opts, off_plans):
            """The option last time's answer (or an accepted winner) points to, or '' if it no longer fits."""
            if not (last.get("do") and last.get("plugin")):
                return ""
            want = last["plugin"].lower()
            got = next((k for k, (w, x, _y, _l) in opts.items() if w == last["do"] and x.lower() == want), "")
            if got and last["do"] == "off" and not synthetic:
                affected = last.get("affected")
                # our generated patches come and go with each build and are rebuilt anyway: never part of the match
                planned = {n for n in off_plans[got] if not is_our_patch(n)}
                if not isinstance(affected, list) or not all(isinstance(n, str) for n in affected):
                    if len(planned) != 1:
                        return ""
                elif {n.lower() for n in affected if not is_our_patch(n)} != planned:
                    return ""
            return got

        if quick:
            opts, off_plans, blockers = build(lambda *_a, **_k: None,
                                              last["plugin"].lower() if last["do"] == "off" else "")
            default = pick(opts, off_plans)
            if default:
                print(f"[{i}/{len(ranked)}] {A} vs {B}: "
                      + (f"{because or synthetic + ' was kept against another incompatible plugin'}: " if synthetic else
                         "last time's answer: ") + opts[default][3])
            else:
                quick = False                         # it no longer fits: show everything and ask
        if not quick:
            print(f"\n[{i}/{len(ranked)}] {kind}: {A}  vs  {B}")
            opts, off_plans, blockers = build(print, None)
            default = pick(opts, off_plans)
        pair_key = "|".join(sorted((a, b)))
        last = answers.get(pair_key) or {}
        if quick:
            pass
        elif default:
            shown = f"[{default}] {opts[default][3]}"
            print(f"  [Enter] last time: {shown}   [s] later (ask again next run)   [a] last time's answers "
                  f"for the rest   [q] stop")
        else:
            print("  [Enter] or [s] later (ask again next run)   [a] last time's answers for the rest   [q] stop"
                  + ("   (last time's answer no longer fits)" if last else ""))
        if (use_all or only_new) and not last:
            unanswered.append(pair_key)
            if use_all:
                print("  > (new conflict: no answer yet; left for you)")
                continue
        if quick or use_all or ((only_new or auto_known) and last and default):
            ans = default or "s"
            print(f"  > {ans}  (last time's answer)")
        else:
            valid = set(opts) | {"", "s", "a", "q"}
            def choose():
                return conflict_choice(i, len(ranked), kind, A, B, c, labels, opts, default,
                                       off_plans, blockers, active_names, lua_named)
            try:
                ans = choose()
                while ans not in valid:              # a slip ("2\\", "`"): ask again, nothing is decided
                    print(f"    '{ans}' isn't one of the choices ({', '.join(sorted(k for k in valid if k))}, or "
                          f"Enter); try again")
                    ans = choose()
            except EOFError:
                ans = "q"
            if ans == "a":
                # last time's answers for every pair that has one; a new pair is still asked
                auto_known = True
                if last:
                    ans = default or "s"
                    print("    (taking last time's answers from here on; new conflicts are still asked)")
                else:
                    print("    (taking last time's answers from here on; new conflicts like this one are still "
                          "asked)")
                    try:
                        ans = choose()
                        while ans not in valid:
                            print(f"    '{ans}' isn't one of the choices; try again")
                            ans = choose()
                    except EOFError:
                        ans = "q"
                    if ans in ("", "a"):
                        ans = default or "s"
            elif ans == "":
                ans = default or "s"
            if ans == "q":
                if not only_new:
                    break
                use_all, ans = True, "s"     # stop asking, but the rest still replay: their rules were wiped above
        if ans not in opts:
            if ans == "s":                           # postponed: not remembered, asked again next run
                POSTPONED.append(pair_key)
                if pair_key not in unanswered:
                    unanswered.append(pair_key)
                if pair_key in answers and answers[pair_key].get("do") == "skip":
                    forget_now(pair_key)
            continue
        what, x, y, label = opts[ans]
        if what == "lose":
            try:
                if not args.dry_run:
                    add_conflict_blacklist(game_dir, x, f"vs {y}")
            except OSError as e:
                print(f"ERROR: could not save {x} as always losing: {e}", file=sys.stderr)
                continue
            lost.append(x)
            more = sum(1 for k, _c in ranked[i:] if x.lower() in k)
            print(f"    -> {x} always loses" + (f" ({more} more conflict(s) of it dropped)" if more else "")
                  + (" (dry run: not saved)" if args.dry_run else f" (saved in {CONFLICT_BLACKLIST_FILE})"))
            continue
        if what == "off" and c.get("incompatible"):
            kept_winners.add(y.lower())
            if not because and (x.lower(), y.lower()) not in loss_records:      # a loss that came from a record is not a new one
                loss_records.append((x.lower(), y.lower()))
                if not args.dry_run:
                    try:
                        add_incompatible_loser(game_dir, x, y)
                    except OSError as e:
                        print(f"ERROR: could not save that {x} lost to {y}: {e}", file=sys.stderr)
        answered[pair_key] = {"do": what, "plugin": x, "pair": [A, B], "when": time.strftime("%Y-%m-%d %H:%M")}
        if what == "off":
            answered[pair_key]["affected"] = [active_names.get(n, name_of.get(n, n)) for n in off_plans[ans]
                                              if not is_our_patch(n)]
        save_now(pair_key)
        if what == "cell":
            for k in rebuilt(c):
                new_winners[k[1]] = (labels.get(k, k[1]), x, y)
            print(f"    -> {label} ({x} wins, built by --fix as {CELL_WINNER_PATCH})")
            continue
        if what == "keep":
            print(f"    -> {x} keeps winning (remembered)")
            continue
        if what == "order":
            new_rules.append((x, y, label))
            existing.append([x.lower(), y.lower()])
            print(f"    -> [Order] {x} > {y}")
        else:
            for n, (kind, detail) in off_plans[ans].items():
                actual = active_names.get(n, name_of.get(n, n))
                why = ("turned off by --cell-conflicts" if kind == "selected"
                       else f"needs {active_names.get(detail, detail)}, turned off with {x}" if kind == "master"
                       else f"generated patch set aside for rebuilding after turning off {x}" if kind == "generated"
                       else f"uses {detail} removed with {x}")
                turned_off.append((actual, f"{why} (conflicts with {y})"))
            rebuild = any(is_our_patch(active_names.get(n, n)) for n in off_plans[ans])
            print(f"    -> {label}" + ("; generated patches will need rebuilding" if rebuild else ""))
    gone = {n.lower() for n, _why in turned_off}
    unresolved = [(a, b) for (a, b), c in ranked if c.get("incompatible") and a not in gone and b not in gone]
    if not args.dry_run:                             # what is still unanswered, for --full's last question
        try:
            with open(MP.state_path(game_dir, NEW_CONFLICTS_FILE), "w", encoding="utf-8") as _nf:
                _nf.write("\n".join(p_ for p_ in unanswered if p_ not in answered))
        except OSError as e:
            print(f"ERROR: could not save unanswered conflicts: {e}", file=sys.stderr)
    if answered and not args.dry_run:
        answers.update(answered)
        write_conflict_answers(game_dir, answers)
        print(f"\nRemembered {len(answered)} answer(s) in {CONFLICT_ANSWERS_FILE}: next time they're the default.")
    if new_winners and not args.dry_run:
        winners.update(new_winners)
        write_cell_winners(game_dir, winners)
        print(f"\nRecorded {len(new_winners)} rebuilt interior choice(s) in {CELL_WINNERS_FILE}.")
    if not new_rules and not turned_off and not new_winners and not lost:
        print("\nNo new rules and no plugins turned off." + (" (Earlier runs' conflict rules were removed; run --sort so the order follows your own rules.)" if remove_earlier else ""))
        if unresolved and not strict_saves:
            print("ERROR: incompatible plugins remain active; choose a side before building patches.")
            return 0 if args.dry_run else 2
        return 0
    stamp = time.strftime("%Y-%m-%d %H:%M")
    if new_rules and not args.dry_run:
        if os.path.exists(rules_path):
            shutil.copy2(rules_path, conflict_rule_backup_path(rules_path))
        with atomic_open(rules_path, encoding="cp1252", errors="replace", newline="\r\n") as f:
            f.write(own_text.rstrip("\n") + "\n" if own_text.strip() else "")
            f.write(f"\n{CONFLICT_RULES_HEADER} {stamp} ----\n")
            for x, y, label in new_rules:
                f.write(f"\n[Order]\n{x}\n{y}\n; {label} where they conflict\n")
        print(f"\nWrote {len(new_rules)} [Order] rule(s) to {RULES_FILE}"
              + (f", replacing the {len(earlier)} from earlier --cell-conflicts runs" if earlier else "")
              + " (old file backed up).")
    if turned_off and not args.dry_run:
        gone = {n.lower() for n, _w in turned_off}
        cur = read_load_order(args) or []
        moved = move_conflict_plugins(args, [n for n, _w in turned_off if not is_our_patch(n)])
        try:
            set_game_files(default_ini(args), [n for n in cur if n.lower() not in gone], "--cell-conflicts")
        except (OSError, ValueError):
            rollback_conflict_moves(moved)
            raise
        rec = read_disabled(game_dir)
        for n, w in turned_off:
            if not is_our_patch(n):
                rec[n] = w
        write_disabled(game_dir, rec)
        print(f"Turned off {len(turned_off)} plugin(s): {', '.join(n for n, _w in turned_off)} "
              f"(listed in {DISABLED_RECORD}; --reenable NAME turns one back on).")
        if moved:
            print(f"  Moved {len(moved)} disabled plugin(s) out of Data Files.")
    if unresolved and not strict_saves:
        print("ERROR: incompatible plugins remain active; choose a side before building patches.")
        return 0 if args.dry_run else 2
    if IN_FULL:
        print("(--full sorts next, so the changes take effect.)")
        return 0
    if args.dry_run or getattr(args, "defer_follow_up", False):
        print("(follow-up deferred; sort and rebuild patches when ready.)")
        return 0
    what = "--sort --fix --multipatch" if (turned_off or new_winners) else "--sort"
    if getattr(args, "use_answers", False):
        ans = "y"
        print(f"\nRunning {what} so the changes take effect (--use-answers).")
    else:
        try:
            ans = input(f"\nRun {what} now so the changes take effect? [Y/n] ").strip().lower()
        except EOFError:
            ans = "n"
    if ans in ("", "y", "yes"):
        argv2 = [args.data_dir, "--sort", "--yes", "--fix-log", args.fix_log, "--encoding", args.encoding]
        if turned_off or new_winners:
            # a plugin gone leaves the others' order as it was, but the multipatch's merged lists and
            # the fix patch were built with it: rebuild them, or they still name its objects
            argv2 += ["--fix", "--multipatch"]
        if args.ini:
            argv2 += ["--ini", args.ini]
        return main(argv2)
    print(f"Run mwdialog_check.bat {what} when you're ready.")
    return 0


def active_archives(args):
    """The BSAs the game loads: Morrowind.bsa, then Morrowind.ini's [Archives]."""
    ini = default_ini(args)
    listed = read_ini_sections(ini).get("archives", []) if os.path.isfile(ini) else []
    lookup = index_dir(os.path.abspath(args.data_dir))
    names = ["Morrowind.bsa"] + [v for k, v in listed if k.lower().startswith("archive")]
    return [lookup[n.lower()] for n in names if n.lower() in lookup]


def head_with_final_name(key, head, plugin, named):
    """An exterior cell's head as Cell Fixes copies it: when an .esp mod saves the cell with a blank name (or only
    spaces) after an earlier plugin named it, --fix gives that .esp the name back (World._restore_blanked_cells),
    but only after Cell Fixes is built (the scan comes later), and Cell Fixes loads after the mods: a copy of
    the blank head would blank the name again. So the copy carries the name the cell has once fixed.
    named: exterior cell key -> latest name, kept up to date here."""
    if key[0] != "e":
        return head
    nm = cstr(next((d for s_, d in head if s_ == "NAME"), b"") or b"").strip()
    if nm:
        named[key] = nm
        return head
    if key in named and plugin.lower().endswith(".esp") and not is_our_patch(plugin):
        give = named[key].encode(ENC, MW_ERRORS) + b"\0"
        return [[s_, give] if s_ == "NAME" else [s_, d] for s_, d in head]
    return head


CELL_SETTING_SUBS = (("AMBI",), ("WHGT", "INTV"))   # lighting and fog; water height (either form)
REBUILT_DATA = "mwpluginpatches_rebuilt.json"     # Data Files\MWSE\config\: Cell Fixes' rebuilt interiors


def settled_head(heads, winner=None):
    """The last of heads (a cell's heads in load order, the loser's left out) as Cell Fixes writes it, with the
    lighting and water of the winner's head (winner: that head, or None), as they go with its layout. A setting
    the head would leave out is kept by the game from the plugin loaded before, which may be the loser, so
    each one is written: the winner's, else the latest of heads that has it."""
    head = [list(x) for x in heads[-1]]
    for group in CELL_SETTING_SUBS:
        src = next(([n, d] for h in [winner or []] + heads[::-1] for n, d in h if n in group), None)
        if src:
            head = [x for x in head if x[0] not in group] + [src]
    return head


def write_missing_door_data(data_dir, world):
    """Snapshot of broken named teleport destinations for MWSE after --fix."""
    doors = list(world.missing_door_destinations())
    path = os.path.join(data_dir, "MWSE", "config", "mwteleportguard_doors.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with atomic_open(path, encoding="utf-8") as f:
        json.dump({"version": 1, "doors": doors,
                   "plugins": [name for name in world.loaded if not is_our_patch(name)],
                   "generated": [name.lower() for name in OUR_PATCHES]}, f, indent=2)
        f.write("\n")
    print(f"  Missing door destinations: {len(doors)} reference(s) ({os.path.basename(path)})")


def write_rebuilt_data(data_dir, cells):
    """The interiors Cell Fixes rebuilt, for mwpluginpatches (a lighting table made for another layout of the
    place is not used there)."""
    out_dir = os.path.join(data_dir, "MWSE", "config")
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, REBUILT_DATA)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump({"version": 1, "generated": time.strftime("%Y-%m-%d %H:%M:%S"), "cells": sorted(cells)}, f,
                  ensure_ascii=False, indent=1)
    os.replace(path + ".tmp", path)


MOVED_FAR, COPY_NEAR = 1.0, 8.0     # moved: further than this from the original spot; a copy: this close to it


def _where(key):
    return key[1] if key[0] == "i" else f"#{key[1]},{key[2]}"


def moved_and_replaced(order, ctx, cells, out, heads, out_heads, put, edit_blocks, knows, ext_recs, int_recs,
                       masters_of, name_of):
    """A placed object one mod moved (same object, another spot) and another mod that isn't built on it
    replaced in place (another object, the original spot): whichever loads last undoes the other. Its last
    version is written with the replacement's object at the mover's spot. The mover's own copies of the
    original object that it left at the original spot (to keep the look there) get the replacement too
    (The Stolen Sweetrolls' house in Seyda Neen, with Shabby Seyda Neen and abotWindowsGlow). A plugin later
    in the load order built on both (a hand-made patch) is left to decide. Chosen interiors are left to the
    cell winners. Returns report lines."""
    pos_of = ctx["pos"]
    # our own patches are in the history (they load in game) but are rebuilt from it: the last Cell Fixes, made by
    # this rule, would otherwise count as a plugin built on both and turn the rule off every other run. The
    # auto-merge stays: the plugins merged into it are only there.
    ours = {x.lower() for x in OUR_PATCHES} - {AUTO_MERGE_NAME.lower()}
    rows, copies = [], defaultdict(list)         # (cell key, mover) -> [(old id, new NAME, original spot, renamer)]
    for key, refs in ctx["ref_hist"].items():
        if key[0] == "i" and key[1] in cells:
            continue
        for bk, vers in refs.items():
            vers = [v for v in vers if v[1] not in ours]
            if len(vers) < 3 or bk in out.get(key, {}):
                continue
            vers = sorted(vers, key=lambda v: pos_of.get(v[1], -1))
            o = vers[0]
            if o[1] != bk[0] or o[3] is None or o[5]:
                continue
            oid0, p0 = o[2].lower(), o[3]
            mover = renamer = None
            ok = True
            for _ix, pl, oid, at, _sc, dele in vers[1:]:
                if dele or at is None:
                    ok = False
                    break
                moved = math.dist(at, p0) > MOVED_FAR
                renamed = oid.lower() != oid0
                if moved and renamed:
                    ok = False                       # one mod did both: nothing to put together
                    break
                if moved:
                    mover = pl
                elif renamed:
                    renamer = pl
            if not ok or not mover or not renamer or knows(renamer, mover) or knows(mover, renamer):
                continue
            last = vers[-1][1]
            if last not in (mover, renamer) or any(knows(v[1], mover) and knows(v[1], renamer) for v in vers):
                continue
            by = {pl: (grp, blk) for pl, grp, blk, _k in edit_blocks.get(bk, ())}
            if last not in by or mover not in by or renamer not in by:
                continue
            grp, blk = by[last]
            new_name = next(d for s_, d in by[renamer][1] if s_ == "NAME")
            new_data = next((d for s_, d in by[mover][1] if s_ == "DATA" and len(d) >= 24), None)
            if new_data is None:
                continue
            put(key, grp, bk, [[s_, new_name if s_ == "NAME" else new_data if s_ == "DATA" else d] for s_, d in blk])
            out_heads.setdefault(key, heads.get(key))
            rows.append(f"{cstr(new_name)} in {_where(key)}: moved by {name_of.get(mover, mover)}, replaced by "
                        f"{name_of.get(renamer, renamer)}")
            copies[(key, mover)].append((oid0, new_name, p0, renamer))
    # the mover's copies at the original spot: read from its own cell record, changed by no one else
    for (key, mover), wants in copies.items():
        pi = next((i for i, (n, _p) in enumerate(order) if n.lower() == mover), None)
        recs = ext_recs.get((key[1], key[2]), ()) if key[0] == "e" else int_recs.get(key[1], ())
        offs = [off for rpi, off in recs if rpi == pi]
        if pi is None or not offs:
            continue
        try:
            data = read_plugin_bytes(order[pi][1])
        except OSError:
            continue
        ms = masters_of.get(mover, [])
        hist = ctx["ref_hist"].get(key, {})
        for off in offs:
            size = struct.unpack_from("<I", data, off + 4)[0]
            _head, pers, _n0, temp = split_cell(data[off + 16:off + 16 + size], off)
            for grp, blks in (("p", pers), ("t", temp)):
                for blk in blks:
                    bk = block_key(blk, ms, mover)
                    if bk is None or bk[0] != mover or bk in out.get(key, {}) or \
                            len([v for v in hist.get(bk, ()) if v[1] not in ours]) != 1:
                        continue
                    oid = next((cstr(d) for s_, d in blk if s_ == "NAME"), "").lower()
                    dd = next((d for s_, d in blk if s_ == "DATA" and len(d) >= 24), None)
                    if dd is None:
                        continue
                    at = struct.unpack_from("<3f", dd)
                    hit = next((w for w in wants if w[0] == oid and math.dist(at, w[2]) <= COPY_NEAR), None)
                    if not hit:
                        continue
                    put(key, grp, bk, [[s_, hit[1] if s_ == "NAME" else d] for s_, d in blk])
                    out_heads.setdefault(key, heads.get(key))
                    rows.append(f"{cstr(hit[1])} in {_where(key)}: {name_of.get(mover, mover)}'s copy left at the "
                                f"original spot, replaced like the original by {name_of.get(hit[3], hit[3])}")
    return rows


def fix_cell_winners(args, plugins, report=None):
    """--fix: for each interior in CELL_WINNERS_FILE, the winning plugin's version of the place is used as if
    the losing plugin had never touched it, through CELL_WINNER_PATCH (rebuilt each time; no plugin changed):
      - the loser's own objects there are deleted (not its people and creatures, nor objects its scripts or
        dialogue name: those are kept and listed, as a quest may need them)
      - the objects the loser changed or deleted there get the version they'd have without it back
      - the cell's lighting/water/flags and its pathgrid are the ones they'd be without the loser
      - every door into the place (any plugin's, anywhere) that the loser set up is pointed at an arrival
        spot of the winner's layout: the one used from the same place if there is one, else the main one"""
    if defer_generated_fixes(args):
        print("  Cell Fixes: deferred to --full's last --fix (after --clean and the last sort).")
        return
    if getattr(args, "cross_cell_moves", False) and getattr(args, "cross_cell_unmove", False):
        print("  Cell Fixes: ERROR - --cross-cell-moves and --cross-cell-unmove can't both be used; nothing built.")
        return 2
    data_dir = os.path.abspath(args.data_dir)
    game_dir = os.path.dirname(data_dir)
    print("\n" + "=" * 70 + "\nCELL FIXES: rebuilt interiors, door arrivals, objects on reshaped land\n" + "=" * 70)
    set_title("mwdialog_check - Cell Fixes")
    entries = read_cell_winners(game_dir)
    out_path = os.path.join(data_dir, CELL_WINNER_PATCH)
    ours = {x.lower() for x in OUR_PATCHES} | {CELL_WINNER_PATCH.lower(), PERFORMER_PATCH.lower()}
    order = [(n, p) for n, p in plugins if n.lower() not in ours]
    pos = {n.lower(): i for i, (n, _p) in enumerate(order)}
    name_of = {n.lower(): n for n, _p in order}
    cells = {}
    for k, (cell, w, l) in entries.items():
        if w.lower() not in pos or l.lower() not in pos:
            print(f"  '{cell}': {w if w.lower() not in pos else l} isn't active, so there's nothing to choose; skipped")
            continue
        cells[k] = (cell, w.lower(), l.lower())

    def drop_patch():
        cur = read_load_order(args) or []
        if os.path.exists(out_path) and not args.dry_run and keeps_deletions(out_path, None, args, plugins):
            os.replace(out_path, backup_path(out_path))
            forget_cached(out_path)
            set_game_files(args.ini or os.path.join(game_dir, "Morrowind.ini"),
                           [n for n in cur if n.lower() != CELL_WINNER_PATCH.lower()], "--fix (cell winners)")
            print(f"  {CELL_WINNER_PATCH} no longer needed: removed.")
    if not cells:
        print("  Rebuilt interiors: none chosen (--cell-conflicts offers it for interiors two mods both rebuilt).")
    losers = {l for _c, _w, l in cells.values()}
    masters_of = {}                              # plugin -> its masters (lower)
    ipos = {}                                    # (interior, ref key) -> (plugin, x, y, z, deleted): latest version
    iorig = {}                                   # (interior, ref key) -> (x, y, z, z-rotation, id): its owner's version
    int_recs = defaultdict(list)                 # interior -> [(plugin index, offset)] of its CELL records
    item_ids = set()                             # things that get picked up and moved about: never anchors
    interiors = set()
    land_vers = defaultdict(list)                # (x, y) -> [(plugin index, VHGT digest, offset)] in load order
    ltex_names = defaultdict(dict)               # plugin index -> {LTEX index: id}: its land's texture numbers
    ltex_last = {}                               # LTEX id -> the body that wins (for land the patch writes)
    ext_recs = defaultdict(list)                 # (x, y) -> [(plugin index, offset)] of exterior CELL records
    print("  Reading every plugin's cells, doors and pathgrids...", file=sys.stderr)
    actor_ids, cont_ids, loser_text = set(), set(), defaultdict(list)
    npc_class, npc_name, npc_refs = {}, {}, {}  # NPC id -> class / name; ref key -> (cell key, NPC id) placed
    npc_dead = set()                             # NPC ids placed as bodies
    all_script_text = []                         # every script's source and dialogue result, as bytes
    script_src = []                              # (script id, or "dialogue", its text): who names what, for cross-cell
    active_scripts = set()                       # start scripts and scripts on objects: they run on their own
    heads = {}                                   # cell key -> latest head (a blanked exterior name given back)
    ext_named = {}                               # exterior cell key -> latest name a plugin gave it
    xheads = defaultdict(list)                   # chosen interior -> [(plugin, head)] in load order
    xver = defaultdict(list)                     # (interior, ref key) -> [(plugin, group, block)]
    xpgrd = defaultdict(list)                    # interior -> [(plugin, raw PGRD record)]
    all_pgrd = []                                # (name, grid, source or None for DELE), in load order
    own_last, own_vanilla, door_ids = {}, {}, set()  # owned refs: ref key -> last version / official owner
    door_hist = defaultdict(list)                # ref key -> [(plugin, group, block, cell key)] of doors into them
    base_owners = defaultdict(Counter)           # official interior -> owners of the official master's takeable things
    base_things = defaultdict(list)              # official interior -> [(ref key, owner)] of those things

    def thing_owner(blk):
        """A placed reference's owner: ("npc", id), ("faction", id, rank) or None."""
        a = next((cstr(d).lower() for s_, d in blk if s_ == "ANAM"), "")
        if a:
            return ("npc", a)
        c = next((cstr(d).lower() for s_, d in blk if s_ == "CNAM"), "")
        r = next((struct.unpack_from("<i", d)[0] for s_, d in blk if s_ == "INDX" and len(d) >= 4), 0)
        return ("faction", c, r) if c else None
    added_last = {}                              # ref key -> (plugin, group, block, cell key): mods' objects there
    carry_lights, scripted_ids, official_ids = set(), set(), set()   # object ids: carried lights / with a script /
                                                                     # an official master's
    edit_blocks = defaultdict(list)              # ref key -> [(plugin, group, block, cell key)]: the same changes
    revive_hist = defaultdict(list)              # ref key -> [(plugin, group, deleted, NAME, cell key)] of
                                                 # the changes later plugins make to another plugin's object
    copy_index, start_scripts, npc_grp = VC.CopyIndex(), set(), {}   # copied companions (mwdialog_voicecarry)
    for pi, (n, p) in enumerate(order):
        low = n.lower()
        try:
            data = read_plugin_bytes(p)
            ms = [x.lower() for x in plugin_masters(data)]
            recs = list(iter_records(data))
        except (OSError, FormatError):
            continue
        masters_of[low] = ms
        for off, tag, fl, body in recs:
            if tag in ("NPC_", "RACE", "DIAL", "INFO"):
                copy_index.note(tag, body, low, fl)
            if tag == "LTEX":
                lid, liv = first_sub(body, b"NAME"), first_sub(body, b"INTV")
                if lid and liv and len(liv) >= 4 and not has_sub(body, b"DELE"):
                    ltex_names[pi][struct.unpack_from("<I", liv)[0]] = cstr(lid).lower()
                    ltex_last[cstr(lid).lower()] = body
            if tag == "LAND":
                iv, vh = first_sub(body, b"INTV"), first_sub(body, b"VHGT")
                if iv and vh and len(iv) >= 8 and len(vh) >= 4 + 65 * 65:
                    land_vers[struct.unpack_from("<ii", iv)].append((pi, hashlib.md5(vh[:4 + 65 * 65], usedforsecurity=False).digest(), off))
                continue
            if tag in ("SCPT", "INFO"):              # what scripts and dialogue name: never adrift by mistake
                all_script_text.append(first_sub(body, b"SCTX" if tag == "SCPT" else b"BNAM") or b"")
                script_src.append((cstr((first_sub(body, b"SCHD") or b"")[:32]).lower() if tag == "SCPT"
                                   else "dialogue", all_script_text[-1]))
            elif tag == "SSCR":
                active_scripts.add(cstr(first_sub(body, b"NAME") or b"").lower())
                start_scripts.add(cstr(first_sub(body, b"NAME") or b"").lower())
            elif tag not in ("CELL", "DIAL", "PGRD", "TES3"):
                scri = first_sub(body, b"SCRI")
                if scri:
                    active_scripts.add(cstr(scri).lower())
                nm = first_sub(body, b"NAME")
                if nm:
                    (scripted_ids.add if scri else scripted_ids.discard)(cstr(nm).lower())
                    if low in OFFICIAL_MASTERS:
                        official_ids.add(cstr(nm).lower())
                    if tag == "LIGH":
                        ld = first_sub(body, b"LHDT")
                        if ld and len(ld) >= 24 and struct.unpack_from("<I", ld, 20)[0] & 2:   # can be carried
                            carry_lights.add(cstr(nm).lower())
            if tag in ("MISC", "BOOK", "WEAP", "ARMO", "CLOT", "ALCH", "INGR", "APPA", "LOCK", "PROB", "REPA",
                       "LEVI"):
                nm = first_sub(body, b"NAME")
                if nm:
                    item_ids.add(cstr(nm).lower())
            if tag in ("NPC_", "CREA", "LEVC", "CONT"):
                nm = first_sub(body, b"NAME")
                if nm:
                    (cont_ids if tag == "CONT" else actor_ids).add(cstr(nm).lower())
                if nm and tag == "NPC_":
                    npc_id = cstr(nm).lower()
                    npc_class[npc_id] = cstr(first_sub(body, b"CNAM") or b"").lower()
                    npc_name[npc_id] = cstr(first_sub(body, b"FNAM") or b"").lower()
                    npdt = first_sub(body, b"NPDT")
                    if npdt and len(npdt) == 52 and not struct.unpack_from("<H", npdt, 38)[0]:
                        npc_dead.add(cstr(nm).lower())
                    else:
                        npc_dead.discard(cstr(nm).lower())
            if tag == "DOOR" and first_sub(body, b"NAME"):
                door_ids.add(cstr(first_sub(body, b"NAME")).lower())
            elif tag == "SCPT" and low in losers:
                loser_text[low].append((first_sub(body, b"SCTX") or b"").lower())
            elif tag == "INFO" and low in losers:
                loser_text[low].append((first_sub(body, b"BNAM") or b"").lower())
            elif tag == "PGRD":
                # Keep the identity even if a later subrecord is truncated, so a broken
                # winning grid cannot make the routing pass fall back to an older grid.
                fields = {}
                try:
                    for sub, value in iter_subs(body, off):
                        fields.setdefault(sub, value)
                except FormatError:
                    pass
                nm = cstr(fields.get("NAME", b"")).lower()
                deleted = bool(fl & 0x20) or "DELE" in fields
                if nm in cells:
                    raw = None if deleted else b"PGRD" + struct.pack("<III", len(body), 0, fl) + body
                    xpgrd[nm].append((low, raw))
                gd = fields.get("DATA")
                if gd and len(gd) >= 8:
                    all_pgrd.append((nm, struct.unpack_from("<ii", gd), None if deleted else (pi, off)))
            elif tag == "CELL":
                key, _label = cell_key(body)
                if key is None:
                    continue
                head, pers, _n0, temp = split_cell(body, off)
                heads[key] = head_with_final_name(key, head, low, ext_named)
                if key[0] == "e":
                    ext_recs[(key[1], key[2])].append((pi, off))
                else:
                    interiors.add(key[1])
                    int_recs[key[1]].append((pi, off))
                inx = key[0] == "i" and key[1] in cells
                if inx:
                    xheads[key[1]].append((low, head))
                for grp, blks in (("p", pers), ("t", temp)):
                    for blk in blks:
                        bk = block_key(blk, ms, low)
                        if bk is None:
                            continue
                        if inx:
                            xver[(key[1], bk)].append((low, grp, blk))
                        if key[0] == "i":
                            dd = next((d for s_, d in blk if s_ == "DATA" and len(d) >= 12), None)
                            dele = any(s_ == "DELE" for s_, _d in blk)
                            if dd is not None or dele:
                                x, y, z = struct.unpack_from("<3f", dd) if dd is not None else (0.0, 0.0, 0.0)
                                ipos[(key[1], bk)] = (low, x, y, z, dele)
                                if bk[0] == low and dd is not None and not dele:
                                    rz = struct.unpack_from("<f", dd, 20)[0] if len(dd) >= 24 else 0.0
                                    oid = next((cstr(d) for s_, d in blk if s_ == "NAME"), "").lower()
                                    iorig[(key[1], bk)] = (x, y, z, rz, oid)
                        if bk[0] != low:
                            edit_blocks[bk].append((low, grp, blk, key))
                            revive_hist[bk].append((low, grp, any(s_ == "DELE" for s_, _d in blk),
                                                    next((d for s_, d in blk if s_ == "NAME"), b"\0"), key))
                        if bk in door_hist or any(s_ in ("DNAM", "DODT") for s_, _d in blk):
                            door_hist[bk].append((low, grp, blk, key))
                        # shortcut: an NPC_ record read after the CELL placing it (same plugin) is missed; the
                        # construction set writes NPC_ first, so only a hand-built plugin would do that
                        oid = next((cstr(d) for s_, d in blk if s_ == "NAME"), "").lower()
                        if key[0] == "i" and low in OFFICIAL_MASTERS and bk[0] == low and (
                                oid in item_ids or oid in cont_ids or oid in carry_lights):
                            base_owners[key][next((cstr(d).lower() for s_, d in blk if s_ == "ANAM"), "")] += 1
                            base_things[key].append((bk, thing_owner(blk)))
                        elif key[0] == "i" and key in base_owners and bk[0] not in OFFICIAL_MASTERS:
                            added_last[bk] = (low, grp, blk, key)
                        if key[0] == "i" and (bk in own_last or any(s_ == "ANAM" for s_, _d in blk)):
                            own_last[bk] = (low, grp, blk, key)
                            if bk[0] == low and low in OFFICIAL_MASTERS:
                                own_vanilla[bk] = next((cstr(d).lower() for s_, d in blk if s_ == "ANAM"), "")
                        if oid in npc_class and not any(s_ == "DELE" for s_, _d in blk):
                            npc_refs[bk] = (key, oid)
                            npc_grp[bk] = grp
                        else:
                            npc_refs.pop(bk, None)

    def has(blk, sub):
        return any(s_ == sub for s_, _d in blk)


    def name_in(blk):
        return next((cstr(d) for s_, d in blk if s_ == "NAME"), "")

    out = defaultdict(dict)                      # cell key -> {(owner, index): (group, block to write)}
    out_heads, pgrds, used = {}, [], set()
    kept_bk = defaultdict(set)                   # interior -> the loser's objects left in
    rebuilt = []                                 # the chosen interiors' names, as the winner's layout

    def put(key, grp, bk, blk):
        out[key][bk] = (grp, blk)
        used.add(bk[0])

    for cl, (cell, w, l) in sorted(cells.items()):
        key = ("i", cl)
        hs = xheads.get(cl, [])
        if not hs:
            print(f"  '{cell}': no plugin has this interior any more; skipped")
            continue
        others = [h for pl, h in hs if pl != l]
        out_heads[key] = settled_head(others, next((h for pl, h in reversed(hs) if pl == w), None))             if others else hs[-1][1]
        rebuilt.append(cell)
        removed, kept, restored, gone_doors = [], [], 0, []
        text = b"\n".join(loser_text[l])
        for (c, bk), vers in xver.items():
            if c != cl or vers[-1][0] != l:
                continue                               # a plugin after the loser decides this one
            pl, grp, blk = vers[-1]
            if bk[0] == l:                             # the loser's own object
                if has(blk, "DELE"):
                    continue
                oid = name_in(blk)
                if oid.lower() in actor_ids or (oid and oid.lower().encode(ENC, MW_ERRORS) in text):
                    kept.append(oid)
                    kept_bk[cl].add(bk)
                    continue
                dest = next((cstr(d) for s_, d in blk if s_ == "DNAM"), None)
                if dest:
                    gone_doors.append(dest)
                nm = next((d for s_, d in blk if s_ == "NAME"), oid.encode(ENC, MW_ERRORS) + b"\0")
                put(key, grp, bk, [["FRMR", b""], ["NAME", nm], ["DELE", struct.pack("<I", 0)]])
                removed.append(oid)
            else:                                      # someone else's object the loser changed or deleted
                prev = [v for v in vers if v[0] != l]
                if not prev:
                    continue
                _pl, grp2, blk2 = prev[-1]
                if has(blk2, "DELE"):
                    nm = next((d for s_, d in blk2 if s_ == "NAME"), b"\0")
                    put(key, grp2, bk, [["FRMR", b""], ["NAME", nm], ["DELE", struct.pack("<I", 0)]])
                else:
                    put(key, grp2, bk, [list(x) for x in blk2])
                restored += 1
        pg = xpgrd.get(cl, [])
        if pg and pg[-1][0] == l:
            other_pg = [r for pl, r in pg if pl != l]
            if other_pg and other_pg[-1] is not None:
                try:
                    parse_pgrd(other_pg[-1][16:])
                except FormatError as e:
                    print(f"  '{cell}': cannot restore its malformed pathgrid ({e})")
                else:
                    pgrds.append(other_pg[-1])
        print(f"  '{cell}': {name_of[w]}'s version wins over {name_of[l]}'s: {len(removed)} of its object(s) "
              f"removed, {restored} changed object(s) put back")
        if kept:
            print(f"      kept (people, creatures, or named by its scripts or dialogue - may stand in the other "
                  f"layout's walls): {', '.join(sorted(set(kept))[:12])}{' ...' if len(set(kept)) > 12 else ''}")
        for dn in sorted(set(gone_doors)):
            print(f"      its door from here to '{dn}' goes too: check that place can still be reached")

    if not args.dry_run:
        try:
            write_rebuilt_data(data_dir, rebuilt)
        except OSError as e:
            print(f"  (could not write {REBUILT_DATA}: {e})", file=sys.stderr)

    # doors into the chosen interiors
    good = defaultdict(list)                     # interior -> [(DODT, source cell key)]
    final = {}
    for bk, hist in door_hist.items():
        pl, grp, blk, ck = hist[-1]
        if has(blk, "DELE"):
            continue
        dn = next((cstr(d).lower() for s_, d in blk if s_ == "DNAM"), None)
        if dn not in cells or ck == ("i", dn):
            continue
        final[bk] = (pl, grp, blk, ck, dn)
        src = blk if pl != cells[dn][2] else next((h[2] for h in reversed(hist) if h[0] != cells[dn][2]
                                                   and not has(h[2], "DELE")), None)
        if src is not None and next((cstr(d).lower() for s_, d in src if s_ == "DNAM"), None) == dn:
            dodt = next((d for s_, d in src if s_ == "DODT" and len(d) >= 24), None)
            if dodt:
                good[dn].append((dodt, ck))     # the winner's (or the original) arrival spot
    fixed_doors, unfixable = 0, []
    for bk, (pl, grp, blk, ck, dn) in final.items():
        cell, w, l = cells[dn]
        if pl != l:
            continue
        hist = door_hist[bk]
        prev = [h for h in hist if h[0] != l and not has(h[2], "DELE")]
        if bk[0] != l and prev:                  # someone else's door the loser redirected: theirs again
            _p, g2, b2, ck2 = prev[-1]
            put(ck2, g2, bk, [list(x) for x in b2])
            out_heads.setdefault(ck2, heads.get(ck2))
            fixed_doors += 1
            continue
        dodt = next((d for s_, d in blk if s_ == "DODT" and len(d) >= 24), None)
        if dodt is None or not good[dn]:
            unfixable.append((dn, ck))
            continue
        x, y, z = struct.unpack_from("<3f", dodt)
        if any((struct.unpack_from("<3f", g)[0] - x) ** 2 + (struct.unpack_from("<3f", g)[1] - y) ** 2
               + (struct.unpack_from("<3f", g)[2] - z) ** 2 < 256 ** 2 for g, _c in good[dn]):
            continue                             # it already arrives where the winner's doors do
        same = [g for g, c in good[dn] if c == ck]
        target = (same or [g for g, _c in good[dn]])[0]
        nb = [[s_, target[:24] if s_ == "DODT" else d] for s_, d in blk]
        put(ck, grp, bk, nb)
        out_heads.setdefault(ck, heads.get(ck))
        fixed_doors += 1
    if fixed_doors:
        print(f"  {fixed_doors} door(s) into those places now arrive in the winning layout")
    for dn, ck in unfixable:
        print(f"  WARNING: a door of {cells[dn][2]} into '{cells[dn][0]}' (from {ck}) has no arrival spot of the "
              f"winning layout to use; check it in the game")
    # ---- every other door into an interior: one that leads to a place no plugin has, or arrives where
    # nothing stands any more (the place was rebuilt and the door still uses the old layout's spot)
    # what mwstranded moves or hides (--cell-conflicts) isn't part of the place: a door arriving among it
    # arrives in the void of the old layout
    cut_off = defaultdict(set)
    try:
        with open(os.path.join(os.path.abspath(args.data_dir), "MWSE", "config", STRANDED_DATA),
                  encoding="utf-8") as f:
            for cl, c in (json.load(f).get("cells") or {}).items():
                for o in c.get("objects", ()):
                    cut_off[cl.lower()].add(tuple(int(round(v)) for v in o["pos"]))
    except (OSError, ValueError, KeyError, TypeError):
        pass
    stand, gone_n = defaultdict(list), Counter()
    for (c, _bk), (_pl, x, y, z, dele) in ipos.items():
        if dele:
            gone_n[c] += 1
        elif (int(round(x)), int(round(y)), int(round(z))) in cut_off.get(c, ()):
            gone_n[c] += 1
        else:
            stand[c].append((x, y, z))
    arrivals = defaultdict(list)
    missing_dest = defaultdict(set)
    for bk, hist in door_hist.items():
        pl, grp, blk, ck = hist[-1]
        if has(blk, "DELE"):
            continue
        dn_raw = next((cstr(d) for s_, d in blk if s_ == "DNAM"), None)
        if not dn_raw:
            continue
        dn = dn_raw.lower()
        if dn in cells:
            continue                             # handled above
        if dn not in interiors:
            missing_dest[dn_raw].add(name_of.get(pl, pl))
            continue
        dodt = next((d for s_, d in blk if s_ == "DODT" and len(d) >= 24), None)
        if dodt is not None and ck != ("i", dn):
            arrivals[dn].append((bk, dodt, ck, pl, grp, blk))
    for dn_raw, by in sorted(missing_dest.items()):
        print(f"  WARNING: door(s) of {', '.join(sorted(by))} lead to '{dn_raw}', a place no active plugin has")
    VOID = 600.0
    door_fixed, door_removed = [], []
    for dn, arr in arrivals.items():
        pts = stand.get(dn, [])
        if (gone_n[dn] < 10 and dn not in cut_off) or len(pts) < 20:
            continue                             # not rebuilt: the arrival spots are the original ones
        grid = defaultdict(list)
        for x, y, z in pts:
            grid[(int(x // VOID), int(y // VOID))].append((x, y, z))

        def in_void(d):
            x, y, z = struct.unpack_from("<3f", d)
            gx, gy = int(x // VOID), int(y // VOID)
            return not any((a - x) ** 2 + (b - y) ** 2 + (c - z) ** 2 < VOID ** 2
                           for dx in (-1, 0, 1) for dy in (-1, 0, 1) for a, b, c in grid.get((gx + dx, gy + dy), ()))
        okay = [(d, ck) for _bk, d, ck, *_r in arr if not in_void(d)]
        for bk, d, ck, pl, grp, blk in arr:
            if not in_void(d):
                continue
            if not okay:
                # nowhere safe to send it: remove the door, so nobody walks through it into the void
                nm = next((d for s_, d in blk if s_ == "NAME"), b"")
                put(ck, grp, bk, [["FRMR", b""], ["NAME", nm], ["DELE", struct.pack("<I", 0)]])
                out_heads.setdefault(ck, heads.get(ck))
                door_removed.append(f"{name_of.get(pl, pl)}: door into '{dn}' (from {ck})")
                continue
            same = [g for g, c in okay if c == ck]
            target = (same or [g for g, _c in okay])[0]
            base = out[ck][bk][1] if bk in out.get(ck, {}) else [list(x) for x in blk]
            put(ck, grp, bk, [[s_, target[:24] if s_ == "DODT" else dd] for s_, dd in base])
            out_heads.setdefault(ck, heads.get(ck))
            door_fixed.append(f"{name_of.get(pl, pl)}: door into '{dn}'")
    if door_fixed:
        print(f"  Doors: {len(door_fixed)} arrived in the void of a rebuilt place; now they arrive where another "
              f"door into it does:")
        for t in door_fixed[:15]:
            print(f"      {t}")
        if len(door_fixed) > 15:
            print(f"      ... and {len(door_fixed) - 15} more")
    if door_removed:
        print(f"  Doors: {len(door_removed)} arrived in the void of a rebuilt place with no other way in to send "
              f"them to; removed (in the Cell Fixes patch only):")
        for t in door_removed:
            print(f"      {t}")

    # ---- objects that came with something another mod moved: a mod puts its own objects by an original
    # piece (logs in a fireplace, a candle on a shelf), and another mod it doesn't know about moves that
    # piece across the room. Its objects stay where the piece used to be; they're moved after it.
    closure_all = {}

    def knows(a, b):
        """Plugin a has b among its masters (directly or not)."""
        if a not in closure_all:
            seen, stack = set(), list(masters_of.get(a, []))
            while stack:
                x = stack.pop()
                if x not in seen:
                    seen.add(x)
                    stack += masters_of.get(x, [])
            closure_all[a] = seen
        return b in closure_all[a]
    FOLLOW_MOVED, FOLLOW_NEAR = 128.0, 128.0           # "moved": over this far; "by it": this close (across)
    anchors = defaultdict(list)                        # interior -> [(original x, y, z, rz, final x, y, z, mover)]
    for (c, bk), (pl, x, y, z, dele) in ipos.items():
        if dele or c in cells or pl == bk[0]:
            continue
        o = iorig.get((c, bk))
        if not o or o[4] in item_ids or o[4] in actor_ids:
            continue
        if math.hypot(x - o[0], y - o[1]) < FOLLOW_MOVED:
            continue
        anchors[c].append((o, (x, y, z), pl, bk))
    follow = defaultdict(list)                         # interior -> [(ref key, plugin, offset x/y/z, anchor)]
    for (c, bk), (pl, x, y, z, dele) in ipos.items():
        if dele or c not in anchors or pl != bk[0]:
            continue                                   # only a mod's own objects, where it put them
        o_self = iorig.get((c, bk))
        if not o_self or o_self[4] in actor_ids:
            continue
        best = None
        for o, fin, mover, abk in anchors[c]:
            if pl in (mover, abk[0]) or knows(pl, mover):
                continue                               # made with the move in view
            dn = math.hypot(x - o[0], y - o[1])
            if dn <= FOLLOW_NEAR and abs(z - o[2]) <= 512 and math.hypot(x - fin[0], y - fin[1]) > FOLLOW_NEAR:
                if best is None or dn < best[0]:
                    best = (dn, o, fin, mover)
        if best:
            follow[c].append((bk, pl, best))
    followed = Counter()
    if follow:
        by_plugin = defaultdict(set)
        for c, items in follow.items():
            for bk, pl, _b in items:
                by_plugin[pl].add(c)
        want = {(c, bk): (pl, b) for c, items in follow.items() for bk, pl, b in items}
        for pi, (n, p) in enumerate(order):
            low = n.lower()
            if low not in by_plugin:
                continue
            try:
                data = read_plugin_bytes(p)
            except OSError:
                continue
            ms = masters_of.get(low, [])
            for c in by_plugin[low]:
                for rpi, off in int_recs.get(c, ()):
                    if rpi != pi:
                        continue
                    size = struct.unpack_from("<I", data, off + 4)[0]
                    head, pers, _n0, temp = split_cell(data[off + 16:off + 16 + size], off)
                    for grp, blks in (("p", pers), ("t", temp)):
                        for blk in blks:
                            bk = block_key(blk, ms, low)
                            hit = want.get((c, bk))
                            if not hit or hit[0] != low:
                                continue
                            _pl, (_dn, o, fin, mover) = hit
                            base = out[("i", c)][bk][1] if bk in out.get(("i", c), {}) else blk
                            dd = next((d for s_, d in base if s_ == "DATA" and len(d) >= 24), None)
                            if dd is None:
                                continue
                            x, y, z, r1, r2, r3 = struct.unpack_from("<6f", dd)
                            nd = struct.pack("<6f", x + fin[0] - o[0], y + fin[1] - o[1], z + fin[2] - o[2],
                                             r1, r2, r3) + dd[24:]
                            put(("i", c), grp, bk, [[s_, nd if s_ == "DATA" else d] for s_, d in base])
                            out_heads.setdefault(("i", c), heads.get(("i", c)))
                            followed[(name_of.get(low, low), name_of.get(mover, mover), c)] += 1
    if followed:
        print(f"  Moved pieces: {sum(followed.values())} object(s) put back with the piece they were placed by, "
              f"which another mod moved:")
        for (who, mover, c), n in sorted(followed.items(), key=lambda kv: -kv[1])[:15]:
            print(f"      - {n} of {who}'s in '{c}' (moved by {mover})")
        if len(followed) > 15:
            print(f"      ... and {len(followed) - 15} more"
                  + ("" if args.dry_run else f" (all listed in {os.path.basename(cell_fixes_report_path(game_dir))})"))
        if not args.dry_run:
            try:
                with open(cell_fixes_report_path(game_dir), "w", encoding="utf-8") as lf:
                    lf.write("; objects the Cell Fixes patch moves with the piece they were placed by, which another mod "
                             "moved (rewritten by each --fix)\n")
                    for (who, mover, c), n in sorted(followed.items(), key=lambda kv: (kv[0][2], -kv[1])):
                        lf.write(f"{c}\t{n} of {who}'s\tmoved by {mover}\n")
            except OSError as e:
                print(f"  (could not write {CELL_FIXES_REPORT}: {e})", file=sys.stderr)

    # Do not move objects or people from the old site of a relocated land mass.
    world = Placements(order, ext_recs, land_vers, masters_of)
    moves = find_moves(world)
    old_moved_land = {grid for move in moves for grid in move.old}
    if moves:
        print("  Moved land: automatic relocation is disabled; use --cell-conflicts to resolve incompatible plugins.")

    # ---- terrain seams (mwdialog_seams, docs/dev/No-Pack/SEAMS_PLAN.md): where neighbouring cells' land in use doesn't
    # meet, the later plugin's side is reshaped to meet the other (or an earlier land that meets is given back).
    # The new land goes into the patch; world._land_of reads it from here on, so the reshaped-land step below
    # moves what stands on it, and float drops and pathgrids see it.
    land_now, ltex_new = {}, {}                  # grid -> heights in use; LTEX id -> the patch's own index
    by_plugin = defaultdict(list)
    for g, vs in land_vers.items():
        if g not in old_moved_land:
            by_plugin[vs[-1][0]].append((g, vs[-1][2]))
    for pi, todo in by_plugin.items():
        try:
            data = read_plugin_bytes(order[pi][1])
        except OSError:
            continue
        for g, off in todo:
            size = struct.unpack_from("<I", data, off + 4)[0]
            h = land_heights(first_sub(data[off + 16:off + 16 + size], b"VHGT"))
            if h is not None and math.isfinite(h[0]):
                land_now[g] = h
    seam_list = SEAMS.seams(land_now)
    near = {c for a, _s, b, _d in seam_list for g in (a, b) for c in [g] + [n for _x, n, _o in SEAMS.neighbours(g)]}
    seam_versions = {g: [land_heights(first_sub(world._record(pi, off), b"VHGT")) for pi, _d, off in land_vers[g]]
                     for g in near if len(land_vers.get(g, ())) >= 2}
    seam_new, seam_restored, seam_left = SEAMS.repair(land_now, {g: land_vers[g][-1][0] for g in land_now},
                                                      seam_versions)
    seam_land = {}                               # grid -> the LAND record the patch writes
    for g, h in sorted(seam_new.items()):
        pi, _d, off = land_vers[g][-1]
        body = world._record(pi, off)
        vt = first_sub(body, b"VTEX")
        tex = {}
        for t in (set(struct.unpack_from("<256H", vt)) - {0}) if vt and len(vt) >= 512 else ():
            lid = ltex_names[pi].get(t - 1)
            if lid is not None:
                tex[t] = ltex_new.setdefault(lid, len(ltex_new)) + 1
        rec = SEAMS.rebuilt_land(b"LAND" + struct.pack("<III", len(body), 0, 0) + body, h,
                                 lambda b: list(iter_subs(b)), pack_sub, old_h=land_now[g], tex=tex)
        if rec is None:
            seam_left.append((g, None, None, "its land textures or heights can't be written"))
            continue
        seam_land[g] = rec
        out_heads.setdefault(("e",) + g, heads.get(("e",) + g)
                             or [["NAME", b"\0"], ["DATA", struct.pack("<Iii", 0, *g)]])
        vhgt = first_sub(rec[16:], b"VHGT")
        world.repaired[g] = (land_heights(vhgt), vhgt)
        used.add(world.names[pi])
    if seam_list:
        moved_by_seam = {g: max(abs(a - b) for a, b in zip(land_now[g], world.repaired[g][0])) for g in seam_land}
        print(f"  Terrain seams: {len(seam_list)} visible; {len(seam_land)} cell(s) of land changed to close them "
              f"({len(seam_restored & set(seam_land))} given an earlier plugin's land back), "
              f"{len(seam_left)} left")
        for g in sorted(seam_land):
            print(f"      #{g[0]},{g[1]}: {order[land_vers[g][-1][0]][0]}'s land "
                  f"{'restored' if g in seam_restored else 'reshaped'}, up to {moved_by_seam[g]:.0f} units")
        for a, b, d, why in seam_left:
            if b is None:
                print(f"      left #{a[0]},{a[1]}: {why}")
            else:
                print(f"      left #{a[0]},{a[1]} / #{b[0]},{b[1]}: {why}" + (f" ({d:.0f} units)" if d else "")
                      + f": {order[land_vers[a][-1][0]][0]} / {order[land_vers[b][-1][0]][0]}")
        if seam_land:
            print("  Terrain seams: land changed; regenerate MGE XE's distant land so the far terrain matches.")

    # ---- reshaped land: where two plugins change the same land's heights, the last one's land is used, and
    # objects put down on the land another plugin saw float or sink. They move up or down with the land.
    contested = {g for g, v in land_vers.items()
                 if len({d for _i, d, _o in v}) >= 2 and g not in old_moved_land} | set(seam_land)
    tag_of, model_of, _scripted = object_info(order) if contested or npc_refs else ({}, {}, set())
    shapes = ModelShapes(data_dir, active_archives(args))
    kept_dry = set()                             # references the sea stopped from following the land down
    if contested:
        print(f"  Reading the {len(contested)} exterior cell(s) whose land two or more plugins reshape...",
              file=sys.stderr)
        names = [n.lower() for n, _p in order]
        closure = {}

        def deps(n):
            if n not in closure:
                seen, stack = set(), list(masters_of.get(n, []))
                while stack:
                    x = stack.pop()
                    if x not in seen:
                        seen.add(x)
                        stack += masters_of.get(x, [])
                closure[n] = seen | {n}
            return closure[n]
        need = defaultdict(list)
        for g in contested:
            for pi, _d, off in land_vers[g]:
                need[pi].append(("L", g, off))
            for pi, off in ext_recs.get(g, ()):
                need[pi].append(("C", g, off))
        land_h = {}                              # (plugin index, grid) -> heights
        refs = {}                                # ref key -> (plugin, group, block, cell key): latest version
        for pi in sorted(need):
            try:
                data = read_plugin_bytes(order[pi][1])
            except OSError:
                continue
            ms = masters_of.get(names[pi], [])
            for kind, g, off in need[pi]:
                size = struct.unpack_from("<I", data, off + 4)[0]
                body = data[off + 16:off + 16 + size]
                if kind == "L":
                    land_h[(pi, g)] = land_heights(first_sub(body, b"VHGT"))
                    continue
                head, pers, _n0, temp = split_cell(body, off)
                for grp, blks in (("p", pers), ("t", temp)):
                    for blk in blks:
                        if blk[0][0] == "MVRF":      # moved to another cell: its old cell must not move it back
                            refs.pop(block_key([["FRMR", blk[0][1]]], ms, names[pi]), None)
                            continue
                        bk = block_key(blk, ms, names[pi])
                        if bk is not None:
                            refs[bk] = (names[pi], grp, blk, ("e", g[0], g[1]))
        land_digest = {g: {pi: d for pi, d, _o in v} for g, v in land_vers.items() if g in contested}

        def seen_land(pl, g):
            """The land version plugin pl was made against: its own or its masters' latest."""
            dep = deps(pl)
            vs = land_vers[g]
            return next((pi for pi, _d, _o in reversed(vs) if names[pi] in dep), vs[0][0])

        left_above_sea = Counter()

        def shift(pl, x, y, z, actor, top=None):
            g = (int(math.floor(x / 8192)), int(math.floor(y / 8192)))
            if g not in contested:
                return None
            last = land_vers[g][-1][0]
            saw = seen_land(pl, g)
            if land_digest[g][saw] == land_digest[g][last] and g not in seam_land:
                return None
            h_old = height_at(land_h.get((saw, g)), g, x, y)
            h_new = height_at(world._land_of(g), g, x, y)       # the land in use: the patch's, where it has one
            if h_old is None or h_new is None:
                return None
            dz = h_new - h_old
            if abs(dz) < 16 or abs(z - h_old) > 400:
                return None                      # the land barely moved, or it isn't standing on the land
            sinks = z >= 0 > z + dz or (actor and z >= ACTOR_SUNK > z + dz)
            if not sinks and dz < 0 and not actor and top and z < 0:
                t = top()                        # a platform's origin is in the water, its deck above it
                sinks = t is not None and t >= 0 > t + dz
            if sinks:
                left_above_sea[name_of.get(names[last], names[last])] += 1
                return False                     # never from above the sea to below it
            return dz
        moved_by = Counter()
        for bk, (pl, grp, blk, ck) in refs.items():
            if has(blk, "DELE"):
                continue
            base = out[ck][bk][1] if bk in out.get(ck, {}) else blk
            dd = next((d for s_, d in base if s_ == "DATA" and len(d) >= 24), None)
            if dd is None:
                continue
            x, y, z, r1, r2, r3 = struct.unpack_from("<6f", dd)
            oid = name_in(base).lower()

            def top():
                scale = next((struct.unpack_from("<f", d)[0] for s_, d in base if s_ == "XSCL" and len(d) >= 4), 1.0)
                return shapes.top((x, y, z, r1, r2, r3), scale, model_of.get(oid))
            dz = shift(pl, x, y, z, oid in actor_ids, top)
            if dz is False:
                kept_dry.add(bk)
            if not dz:
                continue
            nd = struct.pack("<6f", x, y, z + dz, r1, r2, r3) + dd[24:]
            put(ck, grp, bk, [[s_, nd if s_ == "DATA" else d] for s_, d in base])
            out_heads.setdefault(ck, heads.get(ck))
            g = (int(math.floor(x / 8192)), int(math.floor(y / 8192)))
            moved_by[(name_of.get(pl, pl), order[land_vers[g][-1][0]][0])] += 1
        # doors that arrive outside, on land that moved under them
        arrive_fixed = 0
        for bk, hist in door_hist.items():
            pl, grp, blk, ck = hist[-1]
            if has(blk, "DELE") or any(s_ == "DNAM" for s_, _d in blk):
                continue
            base = out[ck][bk][1] if bk in out.get(ck, {}) else blk
            dodt = next((d for s_, d in base if s_ == "DODT" and len(d) >= 24), None)
            if dodt is None:
                continue
            x, y, z, r1, r2, r3 = struct.unpack_from("<6f", dodt)
            dz = shift(pl, x, y, z, True)        # an arrival is where the player stands
            if not dz:
                continue
            nd = struct.pack("<6f", x, y, z + dz, r1, r2, r3)
            put(ck, grp, bk, [[s_, nd if s_ == "DODT" else d] for s_, d in base])
            out_heads.setdefault(ck, heads.get(ck))
            arrive_fixed += 1
        total = sum(moved_by.values())
        print(f"  Reshaped land: {len(contested)} exterior cell(s) whose land two or more plugins change; "
              f"{total} object(s) moved up or down onto the land that's used"
              + (f", {arrive_fixed} door arrival(s) too" if arrive_fixed else ""))
        for (who, land), n in moved_by.most_common(12):
            print(f"      {n:6} of {who}'s, onto {land}'s land")
        if len(moved_by) > 12:
            print(f"      ... and {len(moved_by) - 12} more")
        if left_above_sea:
            print(f"  Reshaped land: {sum(left_above_sea.values())} left where placed, as that land would take them "
                  f"under the sea; check the mod that lowers it still belongs in this load order:")
            for land, n in left_above_sea.most_common(12):
                print(f"      {n:6} over {land}'s land")

    # people, creatures, containers (and what the loser left in) standing where the winner built nothing - in
    # the void of a layout that isn't there any more - are moved to the place's arrival spot, a little apart
    def data_pos(blk):
        d = next((d for s_, d in blk if s_ == "DATA" and len(d) >= 24), None)
        return struct.unpack_from("<6f", d) if d else None
    for cl, (cell, w, l) in sorted(cells.items()):
        key = ("i", cl)
        spots = [g for g, _c in good.get(cl, [])]
        if not spots:
            continue
        sx, sy, sz, _r1, _r2, sr = struct.unpack_from("<6f", spots[0])
        layout, movers = [], []
        for (c, bk), vers in xver.items():
            if c != cl:
                continue
            if bk in out[key]:
                grp, blk = out[key][bk]
                prov = "patch"
            else:
                prov, grp, blk = vers[-1]
            if has(blk, "DELE"):
                continue
            p6 = data_pos(blk)
            if p6 is None:
                continue
            oid = name_in(blk).lower()
            if oid in actor_ids or oid in cont_ids or bk in kept_bk[cl]:
                movers.append((bk, grp, blk, p6, oid))
            elif prov != l:                      # what still stands there: the winner's, and the original's it kept
                layout.append(p6[:3])
        if len(layout) < 10:
            continue                             # too little of the winner's own to judge what's in the void
        grid = defaultdict(list)
        for x, y, z in layout:
            grid[(int(x // 300), int(y // 300))].append((x, y, z))

        def near(x, y, z):
            gx, gy = int(x // 300), int(y // 300)
            return any((a - x) ** 2 + (b - y) ** 2 + (c - z) ** 2 < 300 ** 2
                       for dx in (-1, 0, 1) for dy in (-1, 0, 1) for a, b, c in grid.get((gx + dx, gy + dy), ()))
        moved = []
        for bk, grp, blk, p6, oid in movers:
            if near(*p6[:3]):
                continue
            i = len(moved)
            ang = i * 0.9
            r = 48 + 24 * (i // 7)
            nd = struct.pack("<6f", sx + r * math.cos(ang), sy + r * math.sin(ang), sz + 8, p6[3], p6[4], p6[5])
            nb = [[s_, nd if s_ == "DATA" else d] for s_, d in blk]
            put(key, grp, bk, nb)
            moved.append(name_in(blk))
        if moved:
            print(f"  '{cell}': {len(moved)} left in the void of the old layout, moved to the entrance: "
                  f"{', '.join(moved[:10])}{' ...' if len(moved) > 10 else ''}")

    # an object one plugin deletes and a later plugin that isn't built on it changes again: the change brings
    # it back (two copies of a replaced walkway, guards a mod took away). The deletion is kept. Chosen interiors
    # are left to the cell winners above.
    revived = []
    for bk, hist in revive_hist.items():
        last_del = max((i for i, h in enumerate(hist) if h[2]), default=None)
        if last_del is None or hist[-1][2]:
            continue
        deleter = hist[last_del][0]
        if any(knows(h[0], deleter) for h in hist[last_del + 1:]):
            continue                                 # a later plugin knew about the deletion and undid it
        reviver, grp, _dele, nm, key = hist[-1]
        if (key[0] == "i" and key[1] in cells) or bk in out.get(key, {}):
            continue
        put(key, grp, bk, [["FRMR", b""], ["NAME", nm], ["DELE", struct.pack("<I", 0)]])
        revived.append((cstr(nm), name_of.get(deleter, deleter), name_of.get(reviver, reviver)))
    if revived:
        print(f"  Objects deleted by one mod and brought back by a later mod that didn't know: {len(revived)} "
              f"kept deleted")
        for oid, deleter, reviver in revived[:20]:
            print(f"    {oid}: deleted by {deleter}, brought back by {reviver}")
        if len(revived) > 20:
            print(f"    ... and {len(revived) - 20} more")

    ctx = getattr(args, "_cell_ctx", None) or run_cell_conflicts(args, plugins, collect=True)
    merged_rows = moved_and_replaced(order, ctx, cells, out, heads, out_heads, put, edit_blocks, knows,
                                     ext_recs, int_recs, masters_of, name_of)
    if merged_rows:
        print(f"  Moved and replaced: {len(merged_rows)} object(s) one mod moved and another replaced in place, "
              f"put together (the replacement where the mover put it):")
        for row in merged_rows[:20]:
            print("      " + row)
        if len(merged_rows) > 20:
            print(f"      ... and {len(merged_rows) - 20} more")

    # objects two mods that don't know each other both put in the same spot (what mwcollide hides in the
    # game): the earlier mod's copy is deleted here, so the patch's next rebuild brings it back
    doubled_rows = []
    for key, hide in ctx["doubled"]().items():
        if key[0] == "i" and key[1] in cells:
            continue                                 # the chosen winner's layout decides there
        for v in hide.values():
            oid, loser, winner, kept, bk, grp = v
            # shortcut: ctx["edits"] only has .esp changes; an .esm changing a mod's object is unheard of
            if bk in out.get(key, {}) or ctx["edits"].get(bk) or loser.lower() not in pos or winner.lower() not in pos:
                continue                             # another plugin changes it: deleting would undo that
            put(key, grp, bk, [["FRMR", b""], ["NAME", oid.encode(ENC, MW_ERRORS) + b"\0"], ["DELE", struct.pack("<I", 0)]])
            out_heads.setdefault(key, heads.get(key))
            where = key[1] if key[0] == "i" else f"#{key[1]},{key[2]}"
            doubled_rows.append(f"{where}\t{oid}\t{loser}\t{winner}\t{kept}")
    if doubled_rows:
        print(f"  Doubled objects (two mods put one in the same spot): {len(doubled_rows)} of the earlier mod's "
              f"deleted (listed in {DOUBLED_DELETED_FILE})")
    if not args.dry_run:
        with open(MP.state_path(game_dir, DOUBLED_DELETED_FILE), "w", encoding="utf-8") as f:
            f.write(f"; doubled objects deleted in {CELL_WINNER_PATCH}, {time.strftime('%Y-%m-%d %H:%M:%S')}: "
                    f"cell, object, mod whose copy is deleted, mod whose copy stays, its object. Rebuilt when "
                    f"either mod leaves the load order.\n")
            f.writelines(x + "\n" for x in doubled_rows)

    # a companion a later mod copied (same name, race and sex, new id; the copy took over the original's
    # responses) placed in the same cell as the original: the original's placed reference is deleted
    copy_rows = []
    if not getattr(args, "no_copy_dedupe", False):
        start_text = b"\n".join(t_ for sid, t_ in script_src if sid in start_scripts).lower()
        named = frozenset(o for o in copy_index.copies() if re.search(
            rb"(?<![a-z0-9_])" + re.escape(o.encode(ENC, MW_ERRORS)) + rb"(?![a-z0-9_])", start_text))
        for bk, key, orig, cid in VC.placed_copies(copy_index, npc_refs,
                                                   VC.read_rules(game_dir, create=not args.dry_run), named, knows):
            if key[0] == "i" and key[1] in cells:
                continue                             # the chosen winner's layout decides there
            if bk in out.get(key, {}) or ctx["edits"].get(bk):
                continue                             # another fix or plugin changes it: deleting would undo that
            where = key[1] if key[0] == "i" else f"#{key[1]},{key[2]}"
            o_name = copy_index.npcs[orig].id
            c_name, c_from = copy_index.npcs[cid].id, name_of.get(copy_index.npcs[cid].origin,
                                                                   copy_index.npcs[cid].origin)
            if not fix_review(args).approve(name_of.get(bk[0], bk[0]), ("copy-dedupe", key, bk, cid),
                                            f"'{o_name}' stands in {where} beside its copy '{c_name}' ({c_from})",
                                            f"delete the original's placed reference in {CELL_WINNER_PATCH}"):
                continue
            put(key, npc_grp.get(bk, "p"), bk, [["FRMR", b""], ["NAME", o_name.encode(ENC, MW_ERRORS) + b"\0"],
                                                ["DELE", struct.pack("<I", 0)]])
            out_heads.setdefault(key, heads.get(key))
            copy_rows.append(f"{where}\t{o_name}\t{name_of.get(bk[0], bk[0])} #{bk[1]}\t{c_name}\t{c_from}")
    if copy_rows:
        print(f"  Copied companions: {len(copy_rows)} original(s) standing beside a later mod's copy deleted "
              f"(listed in {COPIES_REMOVED_FILE}; keep = <id> in {VC.RULES_FILE} leaves one):")
        for row in copy_rows:
            print("      " + row.replace("\t", "  "))
    if not args.dry_run:
        with open(MP.state_path(game_dir, COPIES_REMOVED_FILE), "w", encoding="utf-8") as f:
            f.write(f"; companions deleted in {CELL_WINNER_PATCH} beside a later mod's copy, "
                    f"{time.strftime('%Y-%m-%d %H:%M:%S')}: cell, original, its reference, copy, mod that made the "
                    f"copy. keep = <id> in {VC.RULES_FILE} leaves one.\n")
            f.writelines(x + "\n" for x in copy_rows)

    # people left over water: what they stood on was taken away. Runs after all that moves or deletes objects.
    people = {bk: (key[1], key[2]) for bk, (key, oid) in npc_refs.items()
              if key[0] == "e" and oid not in npc_dead
              and (key[1], key[2]) not in old_moved_land}
    moves, rescue, left = find_footing(world, people, out, kept_dry, tag_of, model_of, shapes)
    for bk, ck, grp, blk in moves:
        put(ck, grp, bk, blk)
        out_heads.setdefault(ck, heads.get(ck))
    if moves:
        print(f"  Footing: {len(moves)} people whose footing was taken away moved to footing beside it:")
        for bk, ck, _grp, blk in moves[:20]:
            x, y, z = struct.unpack_from("<3f", next(d for s_, d in blk if s_ == "DATA"))
            print(f"      {name_in(blk)} in #{ck[1]},{ck[2]}: to {x:.0f}, {y:.0f}, {z:.0f}")
    if left:
        print(f"  Footing: {len(left)} people over water left as they are, to check (all in MWSE\\config\\{RESCUE_DATA}):")
        for line in left[:20]:
            print(f"      {line}")
        if len(left) > 20:
            print(f"      ... and {len(left) - 20} more")
    if rescue:
        print(f"  Footing: {len(rescue)} people may be under water in saves made before this; mwfloatfix, when "
              f"switched on, puts each back once per save")
    if not args.dry_run:
        try:
            write_rescue_data(data_dir, rescue, left)
        except OSError as e:
            print(f"  (could not write {RESCUE_DATA}: {e})", file=sys.stderr)

    # loose items left hanging over what a later mod took away (a bucket on a dock another mod rebuilt lower): put
    # down on what is under them now, as mwfloatfix would in the game. Exteriors only. Runs after all that moves
    # or deletes objects, before the pathgrids.
    float_settled = []                     # put down or resting after all: left out of mwfloatfix_data.json
    float_grids = ({g for g, recs in ext_recs.items() if len({pi for pi, _o in recs}) >= 2}
                   | {g for g, v in land_vers.items() if len(v) >= 2}
                   | {k[1:] for k in out if k[0] == "e"}) - old_moved_land
    if float_grids:
        if not tag_of:
            print("  Floating items: reading what every plugin's objects are...", flush=True)
            tag_of, model_of, _scripted = object_info(order)
        print(f"  Floating items: checking {len(float_grids)} outdoor cell(s) two or more plugins change...",
              file=sys.stderr, flush=True)
        drops, float_left = find_float_drops(world, float_grids, out, tag_of, model_of, shapes,
                                             CELL_WINNER_PATCH.lower(),
                                             esm_only={n.lower() for n, _p in order if n.lower().endswith(".esm")},
                                             settled=float_settled)
        for bk, ck, grp, blk, _line in drops:
            put(ck, grp, bk, blk)
            out_heads.setdefault(ck, heads.get(ck))
        if drops:
            print(f"  Floating items: {len(drops)} put down on what is under them now:")
            for *_x, line in drops[:20]:
                print(f"      {line}")
            if len(drops) > 20:
                print(f"      ... and {len(drops) - 20} more")
        if float_left:
            print(f"  Floating items: {len(float_left)} left as they are (mwfloatfix checks them in the game):")
            for line in float_left[:10]:
                print(f"      {line}")
            if len(float_left) > 10:
                print(f"      ... and {len(float_left) - 10} more")
        # small statics too (an oar on a dock a later mod rebuilt lower): only ones that rested on something where
        # their author put them, and only a short way down (find_float_drops' fixtures)
        fixed, fixture_left = find_float_drops(world, float_grids, out, tag_of, model_of, shapes,
                                               CELL_WINNER_PATCH.lower(),
                                               esm_only={n.lower() for n, _p in order if n.lower().endswith(".esm")},
                                               fixtures=True)
        for bk, ck, grp, blk, _line in fixed:
            put(ck, grp, bk, blk)
            out_heads.setdefault(ck, heads.get(ck))
        if fixed:
            print(f"  Floating fixtures: {len(fixed)} small static(s) put down on what is under them now:")
            for *_x, line in fixed[:20]:
                print(f"      {line}")
            if len(fixed) > 20:
                print(f"      ... and {len(fixed) - 20} more"
                      + ("" if args.dry_run else f" (all listed in {CELL_FIXES_REPORT})"))
            if not args.dry_run:
                try:                # after the moved pieces, which (re)write the file when there are any
                    with open(cell_fixes_report_path(game_dir), "a" if followed else "w", encoding="utf-8") as lf:
                        lf.write("; small statics the Cell Fixes patch puts down on what is under them now, after a "
                                 "mod lowered what they rested on (rewritten by each --fix)\n")
                        for *_x, line in fixed:
                            lf.write(f"floating fixture\t{line}\n")
                except OSError as e:
                    print(f"  (could not write {CELL_FIXES_REPORT}: {e})", file=sys.stderr)
        if fixture_left:
            print(f"  Floating fixtures: {len(fixture_left)} left as they are:")
            for line in fixture_left[:10]:
                print(f"      {line}")
            if len(fixture_left) > 10:
                print(f"      ... and {len(fixture_left) - 10} more")

    # objects a mod left hanging in the sky (a tree at 19000 over the sea), in every outdoor cell: nothing under
    # them for ADRIFT_GAP, nothing scripted or named by a script, not a stash. Deleted here, listed. Before the
    # pathgrids, which then don't steer around them.
    if not tag_of:
        tag_of, model_of, _scripted = object_info(order)
    print("  Objects adrift: checking every outdoor cell for objects with nothing under them...", file=sys.stderr,
          flush=True)
    MC = mastercheck_module()
    adrift, adrift_left = find_adrift(
        world, out, tag_of, model_of, object_info(order)[2],
        lambda: set().union(*(MC.script_ids(t.decode(ENC, MW_ERRORS)) for t in all_script_text)), shapes)
    for bk, ck, grp, oid, _line in adrift:
        put(ck, grp, bk, [["FRMR", b""], ["NAME", oid.encode(ENC, MW_ERRORS) + b"\0"], ["DELE", struct.pack("<I", 0)]])
        out_heads.setdefault(ck, heads.get(ck))
    if adrift:
        print(f"  Objects adrift: {len(adrift)} with nothing under them for {ADRIFT_GAP:.0f} units or more deleted:")
        for *_x, line in adrift[:20]:
            print(f"      {line}")
        if len(adrift) > 20:
            print(f"      ... and {len(adrift) - 20} more")
    if adrift_left:
        print(f"  Objects adrift: {len(adrift_left)} high up and left as they are (check them in the game):")
        for line in adrift_left:
            print(f"      {line}")

    # outdoor references a later plugin put in another cell (mwdialog_crosscell). Listed on every --fix; changed
    # only with --cross-cell-unmove (moves of things scripts or dialogue name) or --cross-cell=clamp|move.
    print("  Cross-cell references: checking outdoor references other plugins put in another cell...",
          file=sys.stderr, flush=True)
    xc_namers = defaultdict(set)
    for sid, text in script_src:
        for oid in MC.script_ids(text.decode(ENC, MW_ERRORS)):
            xc_namers[oid].add(sid)
    slot_of = {n.lower(): i + 1 for i, (n, _p) in enumerate(plugins)}
    xc_moved, xc_out = XC.find_cross_cell(world, ref_history(world), {k: sorted(v) for k, v in xc_namers.items()},
                                          active_scripts, slot_of, out)
    xc_mode, xc_unmove = getattr(args, "cross_cell", None), getattr(args, "cross_cell_unmove", False)
    xc_keep = getattr(args, "cross_cell_moves", False)
    if xc_moved:
        print(f"  Moved by another plugin: {len(xc_moved)} that scripts or dialogue name, moved to another cell by a "
              f"plugin other than their owner (a save may not find them again):")
        for r in xc_moved[:20]:
            print(f"      {XC.moved_line(r)}")
        if len(xc_moved) > 20:
            print(f"      ... and {len(xc_moved) - 20} more")
        if xc_keep:
            own = CELL_WINNER_PATCH.lower()
            kept = XC.keep_moves(xc_moved, own)
            for (sck, sgrp, skey, sblk), (dck, dgrp, dkey, dblk) in kept:
                put(sck, sgrp, skey, sblk)
                out_heads.setdefault(sck, heads.get(sck))
                put(dck, dgrp, dkey, dblk)
                out_heads.setdefault(dck, heads.get(dck) or [["NAME", b"\0"], ["DATA", struct.pack("<Iii", 0, *dck[1:])]])
            print(f"  Moved by another plugin: {len(kept)} kept where the mod put them (--cross-cell-moves): the moved "
                  f"reference deleted and an equal one of {CELL_WINNER_PATCH}'s own placed in the cell it was moved to, "
                  f"with no move record. Check in the game that each is there once and that a new save loads without "
                  f"'Unable to find referenced object' warnings.")
        elif xc_unmove:
            for r in xc_moved:
                if r["parked"]:
                    continue
                ck = ("e",) + r["src"]
                put(ck, r["group"], r["key"], r["fix"])
                out_heads.setdefault(ck, heads.get(ck))
            print(f"  Moved by another plugin: {len(xc_moved)} move(s) cancelled in the patch (--cross-cell-unmove). "
                  f"Unproven fix: check in the game that each is there once and that a new save loads without "
                  f"'Unable to find referenced object' warnings.")
        else:
            print("      (not changed; --cross-cell-moves keeps them where the mod put them, --cross-cell-unmove "
                  "cancels the moves; then check them in the game)")
    if xc_out:
        print(f"  Outside their cell: {len(xc_out)} put outside their cell by a later plugin without being moved there "
              f"({sum(1 for r in xc_out if r['names'])} named by scripts or dialogue):")
        for r in xc_out[:20]:
            print(f"      {XC.outside_line(r)}")
        if len(xc_out) > 20:
            print(f"      ... and {len(xc_out) - 20} more")
        if xc_mode in ("clamp", "move"):
            done = 0
            for r in xc_out:
                if r[xc_mode] is not None:
                    ck = ("e",) + r["src"]
                    put(ck, r["group"], r["key"], r[xc_mode])
                    out_heads.setdefault(ck, heads.get(ck))
                    done += 1
            print(f"  Outside their cell: {done} " + ("pulled back inside" if xc_mode == "clamp" else
                  "filed in the cell they stand in") + f" (--cross-cell={xc_mode}); {len(xc_out) - done} left")
        else:
            print("      (not changed; --cross-cell=clamp pulls them back inside, --cross-cell=move files them where "
                  "they stand)")

    # pathgrids walking people into what a mod their plugin doesn't know built. Runs after all that moves objects.
    # --full runs this only on the last --fix (FULL_FINAL_PASS), after --clean and the last --sort.
    ext_pathgrids = {g: source for nm, g, source in all_pgrd if nm not in interiors}
    ext_pathgrids = {g: source for g, source in ext_pathgrids.items() if source is not None}
    new_pgrds, paths_fixed, paths_left, pg_reused = {}, [], [], 0
    defer_pathgrids = getattr(args, "defer_pathgrids", False)
    if not (defer_pathgrids or IN_FULL and not FULL_FINAL_PASS and getattr(args, "fix", False)):
        pg_t0 = time.time()
        if ext_pathgrids and not tag_of:
            print("  Pathgrids: reading what every plugin's objects are...", flush=True)
            tag_of, model_of, _scripted = object_info(order)

        def pg_progress(done, total):
            count_title("mwdialog_check - pathgrids", done, total)
            print(f"  Pathgrids: checking {done}/{total} outdoor cells for paths into objects...",
                  end="\n" if done == total else "\r", flush=True)
        pg_cache_path = MP.cache_path(game_dir, PATHGRID_CACHE_FILE)
        pg_cache = load_pathgrid_cache(pg_cache_path)
        if ext_pathgrids:
            begin_count()
        try:
            new_pgrds, paths_fixed, paths_left, pg_reused = repair_pathgrids(
                world, ext_pathgrids, out, tag_of, model_of, shapes,
                progress=pg_progress if ext_pathgrids else None, cache=pg_cache)
        finally:
            if ext_pathgrids:
                end_count("mwdialog_check - Cell Fixes")
        if pg_reused:
            print(f"  Pathgrids: {pg_reused} cell(s) unchanged since an earlier check: taken from {PATHGRID_CACHE_FILE}")
        # the stage's time, as the asset check prints its own: [seconds] what
        print(f"[{int(time.time() - pg_t0)}s] Pathgrids: {len(ext_pathgrids)} outdoor pathgrid(s), {pg_reused} taken from "
              f"{PATHGRID_CACHE_FILE}", file=sys.stderr, flush=True)
        if not args.dry_run:
            try:
                save_pathgrid_cache(pg_cache_path, pg_cache)
            except OSError as e:
                print(f"  (could not write {PATHGRID_CACHE_FILE}: {e})", file=sys.stderr)
        for g in new_pgrds:
            out_heads.setdefault(("e",) + g, heads.get(("e",) + g))
        if paths_fixed:
            print(f"  Pathgrids: {len(new_pgrds)} cell(s) whose paths ran into objects another mod put there, "
                  f"{len(paths_fixed)} put right:")
            for line in paths_fixed[:20]:
                print(f"      {line}")
            if len(paths_fixed) > 20:
                print(f"      ... and {len(paths_fixed) - 20} more")
        if paths_left:
            print(f"  Pathgrids: {len(paths_left)} left to check (all listed in {PATHGRID_FIXES_FILE}):")
            for line in paths_left[:10]:
                print(f"      {line}")
            if len(paths_left) > 10:
                print(f"      ... and {len(paths_left) - 10} more")
        if report is not None:
            real = {n.lower(): n for n, _p in plugins}
            for sev, lines, why in (("WARN", paths_fixed, f"--fix reroutes it in {CELL_WINNER_PATCH}"),
                                    ("INFO", paths_left, "left as it is")):
                for line in lines:
                    m = PATHGRID_LINE_RE.match(line)
                    if m:
                        report.add(sev, real.get(m["author"], m["author"]), f"pathgrid #{m['cell']}", "",
                                   f"{m['msg']} (an object another plugin placed; {why})")
                    else:
                        report.add(sev, CELL_WINNER_PATCH, "pathgrid", "", line)
        pg_file = MP.state_path(game_dir, PATHGRID_FIXES_FILE)
        if not args.dry_run and (paths_fixed or paths_left):
            with open(pg_file, "w", encoding="utf-8") as f:
                f.write(f"; pathgrids, {time.strftime('%Y-%m-%d %H:%M:%S')}: FIXED in {CELL_WINNER_PATCH}; REPORTED "
                        f"with why it was left as it is\n")
                f.writelines(f"FIXED     {x}\n" for x in paths_fixed)
                f.writelines(f"REPORTED  {x}\n" for x in paths_left)
        elif not args.dry_run and os.path.exists(pg_file):
            os.remove(pg_file)

    # pathgrid points on land the seam step changed follow it, as objects do (with the reshaped-land step's guards)
    pg_moved = 0
    for g in sorted(seam_land):
        src = ext_pathgrids.get(g)
        if src is None:
            continue
        try:
            subs, points, links = parse_pgrd(new_pgrds[g][16:] if g in new_pgrds else world._record(*src))
        except FormatError:
            continue
        old = world._land_of(g, world.knows(world.names[src[0]]))
        n = 0
        for p in points:
            x, y = p[0] + g[0] * 8192, p[1] + g[1] * 8192
            h_old, h_new = height_at(old, g, x, y), height_at(world.repaired[g][0], g, x, y)
            if h_old is not None and abs(h_new - h_old) >= 16 and abs(p[2] - h_old) <= 400:
                p[2] = int(round(p[2] + h_new - h_old))
                n += 1
        if n:
            new_pgrds[g] = pack_pgrd(subs, points, links)
            out_heads.setdefault(("e",) + g, heads.get(("e",) + g))
            pg_moved += n
    if pg_moved:
        print(f"  Terrain seams: {pg_moved} pathgrid point(s) moved up or down with the land")

    # door owners copied with a cloned door (door_owner_verdicts): only the two clear rules are applied
    set_title("mwdialog_check - Cell Fixes: door owners")
    doors, finals = [], {}
    for bk, hist in door_hist.items():
        pl, grp, blk, ck = hist[-1]
        if has(blk, "DELE") or (ck[0] == "i" and ck[1] in cells):
            continue
        owner = next((cstr(d).lower() for s_, d in blk if s_ == "ANAM"), "")
        dest = next((cstr(d) for s_, d in blk if s_ == "DNAM"), "")
        if not owner or not dest:
            continue
        orig = next((h[2] for h in hist if h[0] == bk[0] and bk[0] in OFFICIAL_MASTERS), None)
        vanilla = next((cstr(d).lower() for s_, d in orig if s_ == "ANAM"), "") if orig is not None else None
        doors.append((ck, bk, owner, dest, vanilla))
        finals[bk] = (pl, grp, blk, ck)
    reachable = {cstr(d).lower() for hist in door_hist.values() for _p, _g, b, _c in hist
                 for s_, d in b if s_ == "DNAM"}
    owners_fixed, owners_left = [], []
    for bk, msg, action in door_owner_verdicts(doors, list(npc_refs.values()), npc_class, npc_name, reachable):
        if action is None:
            owners_left.append(f"{name_of.get(finals[bk][0], finals[bk][0])}: {msg}")
            continue
        pl, grp, blk, ck = finals[bk]
        base = out[ck][bk][1] if bk in out.get(ck, {}) else [list(x) for x in blk]
        nb = [[s_, action.encode(ENC, MW_ERRORS) + b"\0"] if s_ == "ANAM" else [s_, d]
              for s_, d in base if s_ != "ANAM" or action]
        put(ck, grp, bk, nb)
        out_heads.setdefault(ck, heads.get(ck))
        owners_fixed.append(f"{name_of.get(pl, pl)}: {msg}")
    if owners_fixed:
        print(f"  Door owners: {len(owners_fixed)} copied with the door, now fixed:")
        for t_ in owners_fixed[:20]:
            print(f"    {t_}")
        if len(owners_fixed) > 20:
            print(f"    ... and {len(owners_fixed) - 20} more")
    if owners_fixed or owners_left:
        print(f"  Door owners: {len(owners_left)} questionable, left as they are; all are listed in {DOOR_OWNERS_LIST}")
    # containers and objects owned by someone elsewhere (item_owner_verdicts): only the one-resident rule
    items, things_fixed = [], 0
    for bk, (pl, grp, blk, ck) in own_last.items():
        oid = next((cstr(d) for s_, d in blk if s_ == "NAME"), "").lower()
        if has(blk, "DELE") or has(blk, "DNAM") or oid in door_ids or ck[1] in cells:
            continue
        owner = next((cstr(d).lower() for s_, d in blk if s_ == "ANAM"), "")
        items.append((ck, bk, owner, "container" if oid in cont_ids else "object", own_vanilla.get(bk)))
    for ck, owner, members, msg, action in item_owner_verdicts(items, list(npc_refs.values()), npc_class,
                                                               npc_name, reachable):
        pls = sorted({name_of.get(own_last[b][0], own_last[b][0]) for b in members})
        line = f"{', '.join(pls)}: cell {ck[1]}: {msg}"
        if action is None:
            owners_left.append(line)
            continue
        for bk in members:
            pl, grp, blk, _ck = own_last[bk]
            base = out[ck][bk][1] if bk in out.get(ck, {}) else [list(x) for x in blk]
            put(ck, grp, bk, [[s_, action.encode(ENC, MW_ERRORS) + b"\0"] if s_ == "ANAM" else [s_, d]
                              for s_, d in base])
        out_heads.setdefault(ck, heads.get(ck))
        owners_fixed.append(line)
        things_fixed += 1
    if things_fixed:
        print(f"  Owners of containers and objects: {things_fixed} cell(s) given to the one person living there "
              f"(listed in {DOOR_OWNERS_LIST})")
    # things a mod added with no owner to a place one person owned: given to that person (unowned_added_verdicts)
    named_text = b"\n".join(all_script_text).lower()
    added = defaultdict(list)
    for bk, (pl, grp, blk, ck) in added_last.items():
        oid = name_in(blk).lower()
        if (ck[1] in cells or not (oid in item_ids or oid in cont_ids or oid in carry_lights) or oid in scripted_ids
                or any(has(blk, s_) for s_ in ("DELE", "ANAM", "CNAM", "BNAM"))
                or (oid not in official_ids and oid.encode(ENC, MW_ERRORS) in named_text)):   # a mod's quest item
            continue
        added[ck].append(bk)
    unowned_fixed = 0
    for ck, owner, members in unowned_added_verdicts(base_owners, added, list(npc_refs.values()), npc_class,
                                                     npc_dead):
        by_pl = Counter(name_of.get(added_last[b][0], added_last[b][0]) for b in members)
        if not fix_review(args).approve(", ".join(sorted(by_pl)), ("assign-owner", ck, tuple(sorted(members))),
                                        f"{len(members)} unowned references in {ck[1]}",
                                        f"give them to {owner} in {CELL_WINNER_PATCH}"):
            continue
        for bk in members:
            pl, grp, blk, _ck = added_last[bk]
            base = out[ck][bk][1] if bk in out.get(ck, {}) else [list(x) for x in blk]
            at = next((i for i, (s_, _d) in enumerate(base) if s_ not in ("FRMR", "NAME", "UNAM", "XSCL")),
                      len(base))                       # ANAM goes where the construction set writes it
            put(ck, grp, bk, base[:at] + [["ANAM", owner.encode(ENC, MW_ERRORS) + bytes(1)]] + base[at:])
        out_heads.setdefault(ck, heads.get(ck))
        for pl, n in sorted(by_pl.items()):
            msg = (f"{n} thing(s) placed here with no owner, where the official game gives '{owner}' nearly "
                   f"everything: --fix gives them to '{owner}'")
            owners_fixed.append(f"{pl}: cell {ck[1]}: {msg}")
            if report is not None:
                report.add("WARN", pl, f"cell {ck[1]}", owner, msg, related_plugins=None)
        unowned_fixed += len(members)
    if unowned_fixed:
        print(f"  Owners of things mods added with none: {unowned_fixed} given to the person who owns the rest of "
              f"the place (listed in {DOOR_OWNERS_LIST})")
    # the rest, where several people or a faction own the place: the owner of the nearest official thing
    given = {bk for ck in out for bk, (_g, blk_) in out[ck].items() if any(s_ in ("ANAM", "CNAM") for s_, _d in blk_)}
    near_added = defaultdict(list)
    for ck, refs in added.items():
        for bk in refs:
            dd = next((d for s_, d in added_last[bk][2] if s_ == "DATA" and len(d) >= 12), None)
            if bk not in given and dd is not None:
                near_added[ck].append((bk, struct.unpack_from("<3f", dd)))
    things_now = {ck: [(ipos[(ck[1], b)][1:4], o) for b, o in v
                       if (ck[1], b) in ipos and not ipos[(ck[1], b)][4]]   # where they are now; deleted ones out
                  for ck, v in base_things.items()}
    by_cell = defaultdict(list)
    for ck, bk, owner in nearest_owner_verdicts(things_now, near_added, list(npc_refs.values()), npc_class,
                                                npc_dead):
        by_cell[ck].append((bk, owner))
    near_fixed = 0
    for ck, members in sorted(by_cell.items(), key=repr):
        refs = tuple(sorted(bk for bk, _o in members))
        by_pl = Counter(name_of.get(added_last[b][0], added_last[b][0]) for b in refs)
        names = sorted({o[1] for _b, o in members})
        if not fix_review(args).approve(", ".join(sorted(by_pl)), ("assign-nearest-owner", ck, refs),
                                        f"{len(refs)} unowned references in {ck[1]}",
                                        f"give each the owner of the nearest official thing ({', '.join(names[:4])}"
                                        f"{', ...' if len(names) > 4 else ''}) in {CELL_WINNER_PATCH}"):
            continue
        for bk, owner in members:
            pl, grp, blk, _ck = added_last[bk]
            base = out[ck][bk][1] if bk in out.get(ck, {}) else [list(x) for x in blk]
            at = next((i for i, (s_, _d) in enumerate(base) if s_ not in ("FRMR", "NAME", "UNAM", "XSCL")),
                      len(base))
            own = ([["ANAM", owner[1].encode(ENC, MW_ERRORS) + bytes(1)]] if owner[0] == "npc" else
                   [["CNAM", owner[1].encode(ENC, MW_ERRORS) + bytes(1)], ["INDX", struct.pack("<i", owner[2])]])
            put(ck, grp, bk, base[:at] + own + base[at:])
        out_heads.setdefault(ck, heads.get(ck))
        for pl, n in sorted(by_pl.items()):
            msg = (f"{n} thing(s) placed here with no owner, where the official game owns the things around them: "
                   f"--fix gives each the owner of the nearest official thing ({', '.join(names)})")
            owners_fixed.append(f"{pl}: cell {ck[1]}: {msg}")
            if report is not None:
                report.add("WARN", pl, f"cell {ck[1]}", names[0], msg, related_plugins=None)
        near_fixed += len(refs)
    if near_fixed:
        print(f"  Owners of things mods added with none: {near_fixed} given the owner of the nearest official thing "
              f"in a place several people or a faction own (listed in {DOOR_OWNERS_LIST})")
    if not args.dry_run:
        with open(MP.state_path(game_dir, DOOR_OWNERS_LIST), "w", encoding="utf-8") as f:
            f.write(f"; door owners, {time.strftime('%Y-%m-%d %H:%M:%S')}: changed in {CELL_WINNER_PATCH}, then the "
                    f"questionable ones left as they are\n")
            f.writelines(f"CHANGED  {x}\n" for x in owners_fixed)
            f.writelines(f"LEFT     {x}\n" for x in owners_left)

    set_title("mwdialog_check - Cell Fixes: writing the patch")
    if not any(out.values()) and not pgrds and not new_pgrds and not seam_land:
        print("  Nothing to change.")
        drop_patch()
        return 0
    if args.dry_run:
        print(f"  Dry run: {CELL_WINNER_PATCH} not written.")
        return 0
    lookup = index_dir(data_dir)
    needed = used | {w for _c, w, _l in cells.values()} | losers \
        | {world.names[ext_pathgrids[g][0]].lower() for g in new_pgrds}
    needed.discard(CELL_WINNER_PATCH.lower())     # its own new references (--cross-cell-moves) need no master
    masters = [os.path.basename(lookup[m]) for m in sorted(needed, key=lambda m: pos.get(m, -1)) if m in lookup]
    if len(masters) > 250:
        print(f"  WARNING: the fixes touch objects of {len(masters)} plugins, more than a plugin can name as "
              f"masters (255); the rest are left out")
        masters = masters[:250]
    midx = {m.lower(): i + 1 for i, m in enumerate(masters)}
    recs, count = b"", 0
    for lid, idx in sorted(ltex_new.items(), key=lambda t: t[1]):   # the textures its own land (seams) uses
        body = b"".join(pack_sub(n_, struct.pack("<I", idx) if n_ == "INTV" else d)
                        for n_, d in iter_subs(ltex_last[lid]))
        recs += b"LTEX" + struct.pack("<III", len(body), 0, 0) + body
        count += 1
    for key, refs in out.items():
        if not refs:
            continue
        head = out_heads.get(key) or heads.get(key)
        if head is None:
            continue
        body = b"".join(pack_sub(s_, d) for s_, d in head)
        for grp in ("p", "t"):
            blocks = []
            for (owner, idx), (g, blk) in refs.items():
                if g != grp:
                    continue
                if owner == CELL_WINNER_PATCH.lower():    # a reference of its own (--cross-cell-moves)
                    ref = struct.pack("<I", idx)
                elif owner not in midx:
                    continue
                else:
                    ref = struct.pack("<I", (midx[owner] << 24) | idx)
                if blk[0][0] == "MVRF":          # moved to another cell: the MVRF and its FRMR name it
                    blk[:] = [[s_, ref if s_ in ("MVRF", "FRMR") else d] for s_, d in blk]
                else:
                    blk[0] = ["FRMR", ref]
                blocks.append(blk)
            if grp == "t" and blocks:
                body += pack_sub("NAM0", struct.pack("<I", len(blocks)))
            for blk in blocks:
                body += b"".join(pack_sub(s_, d) for s_, d in blk)
        recs += b"CELL" + struct.pack("<III", len(body), 0, 0) + body
        count += 1
        if key[0] == "e" and key[1:] in seam_land:       # its land, then its pathgrid, as the CS writes them
            recs += seam_land[key[1:]]
            count += 1
        if key[0] == "e" and key[1:] in new_pgrds:
            recs += new_pgrds[key[1:]]
            count += 1
    for key, head in out_heads.items():          # head only: the cell's settings without the loser
        if not out.get(key) and head is not None:
            body = b"".join(pack_sub(s_, d) for s_, d in head)
            recs += b"CELL" + struct.pack("<III", len(body), 0, 0) + body
            count += 1
            if key[0] == "e" and key[1:] in seam_land:
                recs += seam_land[key[1:]]
                count += 1
            if key[0] == "e" and key[1:] in new_pgrds:
                recs += new_pgrds[key[1:]]
                count += 1
    for r in pgrds:
        recs += r
        count += 1
    desc = CELL_PATCH_DESCRIPTION
    hedr = (struct.pack("<fI", 1.3, 0) + CELL_PATCH_AUTHOR.encode(ENC, MW_ERRORS).ljust(32, b"\0")
            + desc.encode(ENC, MW_ERRORS)[:255].ljust(256, b"\0") + struct.pack("<I", count))
    subs = [pack_sub("HEDR", hedr)]
    for mname in masters:
        subs += [pack_sub("MAST", mname.encode(ENC, MW_ERRORS) + b"\0"),
                 pack_sub("DATA", struct.pack("<Q", os.path.getsize(os.path.join(data_dir, mname))))]
    hb = b"".join(subs)
    new_data = b"TES3" + struct.pack("<III", len(hb), 0, 0) + hb + recs
    if not keeps_deletions(out_path, new_data, args, plugins):
        return
    if not os.path.isfile(out_path) or read_plugin_bytes(out_path) != new_data:
        if os.path.isfile(out_path):
            shutil.copy2(out_path, backup_path(out_path))
        write_plugin_bytes(out_path, new_data)
    else:
        MH.note_written_plugin(out_path, new_data)
    note_patch_inputs(out_path, plugins)
    try:
        write_float_settled(game_dir, out_path, float_settled)
    except OSError as e:
        print(f"  (could not write {FLOAT_SETTLED_FILE}: {e})", file=sys.stderr)
    when = max(os.path.getmtime(os.path.join(data_dir, m)) for m in masters) + 60
    os.utime(out_path, (when, when))
    cur = read_load_order(args) or []
    if CELL_WINNER_PATCH.lower() not in {n.lower() for n in cur}:
        tail = {x.lower() for x in OUR.tail_after(CELL_WINNER_PATCH)}      # the patches that load after it
        at = next((i for i, n in enumerate(cur) if n.lower() in tail), len(cur))
        set_game_files(args.ini or os.path.join(game_dir, "Morrowind.ini"), cur[:at] + [CELL_WINNER_PATCH] + cur[at:],
                       "--fix (cell winners)")
    with MT.open_log(MP.state_path(game_dir, args.fix_log), "a", encoding="utf-8") as lf:
        lf.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {CELL_WINNER_PATCH}: "
                 + "; ".join(f"{c}: {name_of[w]} over {name_of[l]}" for c, w, l in cells.values()) + "\n")
        for x in owners_fixed:
            lf.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {CELL_WINNER_PATCH}: "
                     f"{'owner' if ': cell ' in x else 'door owner'}: {x}\n")
    print(f"  Wrote {CELL_WINNER_PATCH} ({count} record(s)); it loads near the end, before the Multipatch.")
    return 0


def fix_omwaddon_masters(args, plugins=None):
    """--fix: plugins whose header names a master as "<name>.omwaddon" when Data Files has "<name>.esp" (or .esm)
    and no such .omwaddon in the load order (an OpenMW plugin renamed for Morrowind, as vortex_tidy does): the
    master's name and size in the header are changed to the .esp's. .bak first, file date kept; an .esm is
    never changed, only reported."""
    data_dir = os.path.abspath(args.data_dir)
    game_dir = os.path.dirname(data_dir)
    lookup = index_dir(data_dir)
    active = ({n.lower() for n, _path in plugins} if plugins is not None
              else {n.lower() for n in (read_load_order(args) or [])})
    only = {n.lower() for n in (getattr(args, "only", None) or ())}
    todo = []
    for low, path in sorted(lookup.items()):
        if low not in active or (only and low not in only) or is_our_patch(low):
            continue
        if not low.endswith((".esp", ".esm", ".omwaddon")):
            continue
        try:
            with open(path, "rb") as f:
                head = f.read(16)
                if head[:4] != b"TES3":
                    continue
                data = head + f.read(struct.unpack_from("<I", head, 4)[0])
            masters = plugin_masters(data)
        except (OSError, FormatError, struct.error, StopIteration):
            continue
        changes = []
        for mname in masters:
            ml = mname.lower()
            if not ml.endswith(".omwaddon") or ml in lookup:
                continue
            stem = ml[:-len(".omwaddon")]
            targets = [stem + ext for ext in (".esp", ".esm") if stem + ext in lookup and stem + ext in active]
            if len(targets) > 1:
                print(f"  {os.path.basename(path)}: multiple active replacements for '{mname}'; header kept")
            elif targets and targets[0] not in {m.lower() for m in masters}:
                target = lookup[targets[0]]
                old_size = dict(mastercheck_module().header_masters(data)).get(mname)
                new_name, size = os.path.basename(target), os.path.getsize(target)
                if (low.endswith(".esm") or old_size == size
                        or fix_review(args).approve(os.path.basename(path), ("master", mname, old_size),
                                                    f"Missing master '{mname}'",
                                                    f"use active '{new_name}' ({size} bytes)")):
                    changes.append((mname, new_name))
        if changes:
            todo.append((os.path.basename(path), path, changes))
    if not todo:
        return 0
    print("\n" + "=" * 70 + "\nMASTERS NAMED .omwaddon THAT ARE .esp FILES HERE\n" + "=" * 70)
    fixed = 0
    for name, path, changes in todo:
        what = "; ".join(f"{a} -> {b}" for a, b in changes)
        if name.lower().endswith(".esm"):
            print(f"  {name}: {what} (an .esm: not changed, as --fix never changes .esm files; fix its header by hand)")
            continue
        if args.dry_run:
            print(f"  {name}: would change {what}")
            continue
        data = read_plugin_bytes(path)
        recs = [data[off:off + 16 + len(body)] for off, _t, _f, body in iter_records(data)]
        _off, _rtag, flags, body = next(iter_records(data))
        subs, ren, i = list(iter_subs(body)), {a.lower(): b for a, b in changes}, 0
        out_subs = []
        while i < len(subs):
            sname, sdata = subs[i]
            if sname == "MAST" and cstr(sdata).lower() in ren:
                new = ren[cstr(sdata).lower()]
                out_subs.append(("MAST", new.encode(ENC, MW_ERRORS) + b"\0"))
                if i + 1 < len(subs) and subs[i + 1][0] == "DATA":
                    out_subs.append(("DATA", struct.pack("<Q", os.path.getsize(os.path.join(data_dir, new)))))
                    i += 1
            else:
                out_subs.append((sname, sdata))
            i += 1
        nb = b"".join(pack_sub(n, d) for n, d in out_subs)
        recs[0] = b"TES3" + struct.pack("<III", len(nb), struct.unpack_from("<I", data, 8)[0], flags) + nb
        bak = write_inplace(path, recs)
        fixed += 1
        print(f"  {name}: {what} (backup {os.path.basename(bak)})")
        with MT.open_log(MP.state_path(game_dir, args.fix_log), "a", encoding="utf-8") as lf:
            lf.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {name}: master renamed {what}\n")
    if fixed:
        print(f"  {fixed} plugin header(s) fixed.")
    return fixed


SHORT_MESH_RECORD = "mwdialog_short_meshes.txt"
LIMITED_MODEL_TAGS = ("BODY", "ARMO", "CLOT")      # their model path must fit in 31 characters
NO_ID_TAGS = {"CELL", "DIAL", "INFO", "TES3", "LAND", "PGRD", "GMST", "SCPT", "SNDG", "REGN", "SSCR", "LTEX",
              "SKIL", "MGEF", "BSGN"}


def _short_mesh(path):
    """A path for `path` (relative to Meshes) that fits in 31 characters: same folder and the start of the
    file name, plus a short hash of the full path so two long names can't end up the same."""
    import hashlib
    folder, fn = os.path.split(path)
    stem, ext = os.path.splitext(fn)
    tag = hashlib.md5(path.lower().encode("latin-1", "replace"), usedforsecurity=False).hexdigest()[:4]
    room = 31 - (len(folder) + 1 if folder else 0) - len(ext) - 5
    if room < 4:
        folder, room = "mwd", 31 - 4 - len(ext) - 5
    return os.path.join(folder, f"{stem[:room]}_{tag}{ext}") if folder else f"{stem[:room]}_{tag}{ext}"


def _rebuild(raw, subs):
    body = b"".join(pack_sub(n, d) for n, d in subs)
    return raw[:4] + struct.pack("<I", len(body)) + raw[8:16] + body


# string fields that hold another object's id (outside INFO/SCPT/DIAL, which are only reported)
ID_REF_FIELDS = frozenset(("ENAM", "SCRI", "NPCS", "BNAM", "CNAM", "RNAM", "ANAM", "KNAM", "TNAM", "XSOL"))


def fix_long_names(args, plugins, bsas):
    """--fix: strings longer than the game keeps (it cuts them at 31 characters and warns at startup):
      - BODY/ARMO/CLOT model paths: the mesh gets a copy under a shorter name (a hard link where it can,
        so it takes no space), and the record points to that
      - object ids of 32+ characters: renamed to their first 31 (what the game already cuts them to), in
        every active plugin: the record, inventories (NPCO/NPCS), leveled lists, placed references and the
        other fields that name an object (script, enchantment, owner, key, trap, soul, race, class, body
        part...). Ids that scripts or dialogue use are only reported, as are ids whose short name another
        id already has or shares (renaming would merge two objects).
    .esp files only (.bak first, dates kept); an .esm is reported. With --openmw-cfg it only reports (the
    data folders there aren't one Data Files folder to put short meshes in)."""
    data_dir = os.path.abspath(args.data_dir)
    game_dir = os.path.dirname(data_dir)
    report_only = bool(getattr(args, "openmw_cfg", None))
    only = {n.lower() for n in (getattr(args, "only", None) or ())}
    models, ids, users = [], {}, set()
    all_ids = set()
    datas = {}
    for name, path in plugins:
        if is_our_patch(name):
            continue
        try:
            data = read_plugin_bytes(path)
            recs = list(iter_records(data))
        except (OSError, FormatError):
            continue
        datas[name] = (path, data, recs)
        for off, tag, flags, body in recs:
            if tag in NO_ID_TAGS:
                continue
            nm = first_sub(body, b"NAME")
            if nm is not None:
                all_ids.add(cstr(nm).lower())
            if nm is not None and len(cstr(nm)) > 31:
                ids.setdefault(cstr(nm).lower(), (cstr(nm), name, tag))
            if tag in LIMITED_MODEL_TAGS:
                for sn, d in iter_subs(body):
                    if sn == "MODL" and len(cstr(d)) > 31:
                        models.append((name, tag, cstr(nm or b""), cstr(d)))
    if not models and not ids:
        return 0
    # ids scripts or dialogue mention can't be renamed safely (compiled scripts hold them too)
    encoded = {idl: idl.encode(ENC, MW_ERRORS) for idl in ids}
    for name, (path, data, recs) in datas.items():
        low = data.lower()
        hits = [idl for idl, b in encoded.items() if idl not in users and b in low]
        if not hits:
            continue
        bodies = [body.lower() for _off, tag, _flags, body in recs if tag in ("SCPT", "INFO")]
        for idl in hits:
            if any(encoded[idl] in b for b in bodies):
                users.add(idl)
    print("\n" + "=" * 70 + "\nNAMES LONGER THAN THE GAME KEEPS (31 characters)\n" + "=" * 70)
    in_bsa = {}
    for b in bsas:
        try:
            for nm, where in bsa_index(b).items():
                if nm.startswith("meshes\\"):
                    in_bsa.setdefault(nm[7:], (b, where))
        except (OSError, struct.error, FormatError) as e:
            print(f"  note: couldn't read {os.path.basename(b)} ({e})")
    renames = {}                                     # long model (lower) -> short
    for name, tag, rid, mpath in models:
        if not name.lower().endswith(FIXABLE_EXT) or (only and name.lower() not in only):
            continue
        key = mpath.lower().replace("/", "\\")
        if key in renames:
            continue
        renames[key] = _short_mesh(mpath.replace("/", "\\"))
    new_ids = {}
    prefixes = Counter(idl[:31] for idl in ids)
    for idl, (orig, by, tag) in ids.items():
        if idl in users:
            print(f"  {tag} '{orig}' ({by}): {len(orig)} characters, but scripts or dialogue use it; not renamed")
            continue
        if prefixes[idl[:31]] > 1 or idl[:31] in all_ids:
            print(f"  {tag} '{orig}' ({by}): {len(orig)} characters, but its first 31 ('{orig[:31]}') would be "
                  f"the same as another object's id; not renamed (rename one of them in the CS)")
            continue
        if (report_only or only or preserve_saves(args) or not by.lower().endswith(FIXABLE_EXT)
                or any(not name.lower().endswith(FIXABLE_EXT) and encoded[idl] in data.lower()
                       for name, (_path, data, _recs) in datas.items())):
            print(f"  {tag} '{orig}' ({by}): needs a rename across plugins; original ID kept")
        elif fix_review(args).approve(by, ("short-id", idl), f"{tag} ID '{orig}' exceeds 31 characters",
                                      f"rename it to '{orig[:31]}' across the active ESPs"):
            new_ids[idl] = orig[:31]
    for name, tag, rid, mpath in models:
        key = mpath.lower().replace("/", "\\")
        if key in renames and (not only or name.lower() in only) and name.lower().endswith(FIXABLE_EXT):
            print(f"  {name}: {tag} {rid}: model '{mpath}' -> '{renames[key]}' (if the source can be verified)")
    for idl, new in new_ids.items():
        print(f"  {ids[idl][2]} '{ids[idl][0]}' ({ids[idl][1]}) -> '{new}' in every plugin that uses it")
    if report_only and (renames or new_ids):
        print("  (--openmw-cfg: only reported; run without it, on the Data Files setup, to change anything)")
    if args.dry_run or report_only:
        return 0
    # the short meshes
    made, verified = [], {}
    for longp, short in renames.items():
        dst = os.path.join(data_dir, "Meshes", short)
        src = os.path.join(data_dir, "Meshes", longp)
        try:
            if os.path.isfile(src):
                blob = read_plugin_bytes(src)
            elif longp in in_bsa:
                b, (off, size) = in_bsa[longp]
                with open(b, "rb") as f:
                    f.seek(off)
                    blob = f.read(size)
                if len(blob) != size:
                    raise OSError("incomplete BSA entry")
            else:
                raise OSError("source not found in Data Files or a BSA")
            if os.path.exists(dst):
                if read_plugin_bytes(dst) != blob:
                    raise OSError("short path already contains a different file")
            else:
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                try:
                    os.link(src, dst)
                except OSError:
                    with open(dst, "xb") as f:
                        f.write(blob)
                made.append((longp, short))
            verified[longp] = short
        except OSError as e:
            print(f"  Meshes/{short}: {e}; original record kept")
    renames = verified
    if made:
        with open(MP.state_path(game_dir, SHORT_MESH_RECORD), "a", encoding="utf-8") as f:
            for longp, short in made:
                f.write(f"{short}\t{longp}\n")
    # the plugins
    fixed = 0

    def id_hit(d):
        """The new id if string field `d` names a renamed id (whole value; a full 32-byte field may hold the
        id cut without its NUL), else None."""
        z = d.find(b"\0")
        if z >= 0 and d[z:].strip(b"\0"):
            return None                              # not a plain string field
        item = cstr(d).lower()
        if item in new_ids:
            return new_ids[item]
        if len(d) == 32 and len(item) == 32:
            return next((v for k, v in new_ids.items() if k.startswith(item)), None)
        return None
    for name, (path, data, recs) in datas.items():
        if only and name.lower() not in only:
            continue
        if not name.lower().endswith(FIXABLE_EXT):
            if name in {m[0] for m in models} or any(v[1] == name for v in ids.values()):
                print(f"  {name}: an .esm, not changed (--fix never changes .esm files)")
            continue
        out, changed = [], 0
        for off, tag, flags, body in recs:
            raw = data[off:off + 16 + len(body)]
            subs, touched = list(iter_subs(body)), False
            in_ref = False                           # CELL: past the first FRMR, NAME is the placed object
            for i, (sn, d) in enumerate(subs):
                if sn == "FRMR":
                    in_ref = True
                if not new_ids or tag in ("INFO", "SCPT", "DIAL"):
                    pass
                elif (sn in ID_REF_FIELDS or (sn == "NAME" and tag == "CELL" and in_ref)) and len(d) >= 32:
                    hit = id_hit(d)
                    if hit:
                        nb = hit.encode(ENC, MW_ERRORS)
                        subs[i] = (sn, nb.ljust(len(d), b"\0") if sn == "NPCS" else nb + b"\0")
                        touched = True
                        continue
                if sn == "MODL" and tag in LIMITED_MODEL_TAGS:
                    k = cstr(d).lower().replace("/", "\\")
                    if k in renames:
                        subs[i] = (sn, renames[k].encode(ENC, MW_ERRORS) + b"\0")
                        touched = True
                elif sn == "NAME" and tag not in NO_ID_TAGS and cstr(d).lower() in new_ids:
                    subs[i] = (sn, new_ids[cstr(d).lower()].encode(ENC, MW_ERRORS) + b"\0")
                    touched = True
                elif sn == "NPCO" and len(d) >= 36:
                    item = d[4:36].split(b"\0")[0].decode("latin-1").lower()
                    hit = next((v for k, v in new_ids.items() if k == item or (len(item) == 32 and k.startswith(item))), None)
                    if hit:
                        subs[i] = (sn, d[:4] + hit.encode(ENC, MW_ERRORS).ljust(32, b"\0") + d[36:])
                        touched = True
                elif sn in ("INAM", "CNAM") and tag in ("LEVI", "LEVC") and cstr(d).lower() in new_ids:
                    subs[i] = (sn, new_ids[cstr(d).lower()].encode(ENC, MW_ERRORS) + b"\0")
                    touched = True
            if touched:
                raw = _rebuild(raw, subs)
                changed += 1
            out.append(raw)
        if changed:
            bak = write_inplace(path, out)
            fixed += 1
            print(f"  {name}: {changed} record(s) changed (backup {os.path.basename(bak)})")
            note_own(name, f"{changed} record(s) with names longer than the game keeps (31 characters): cut to "
                           f"31, or pointed at a short copy of the mesh")
            with MT.open_log(MP.state_path(game_dir, args.fix_log), "a", encoding="utf-8") as lf:
                lf.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {name}: {changed} record(s): names cut to "
                         f"31 characters (short meshes in {SHORT_MESH_RECORD})\n")
    if made:
        print(f"  {len(made)} mesh(es) given a short name (listed in {SHORT_MESH_RECORD}).")
    return fixed


def fix_ref_groups(args, plugins):
    if preserve_saves(args) == "strict":
        return                                   # moving references between groups: a game in progress holds them
    """--fix: a reference the master keeps in its temporary group, but a plugin changes as a persistent one:
    the game looks for it among the master's persistent references, can't find it ("Object reference ...
    missing in master file" at startup, once per plugin) and the change is lost. Such references are moved
    to the temporary group. An .esp master's always are. An .esm's only where nothing can need them persistent:
    no plugin flags the object "References Persist" and no script, dialogue result or compiled script names it
    (flipped, those stop the game at start: huleenBookshelfScript, Uvirith_Verena, 2026-11-20).
    (A master's persistent reference listed as temporary is found; left alone.)
    .esp files only (.bak first, dates kept)."""
    data_dir = os.path.abspath(args.data_dir)
    game_dir = os.path.dirname(data_dir)
    paths = {n.lower(): p for n, p in plugins}
    only = {n.lower() for n in (getattr(args, "only", None) or ())}
    wanted = defaultdict(set)              # owner -> cells to read
    found = []                             # (plugin, path, data, recs)
    for name, path in plugins:
        if is_our_patch(name) or not name.lower().endswith(FIXABLE_EXT) or (only and name.lower() not in only):
            continue
        try:
            data = read_plugin_bytes(path)
            ms = [x.lower() for x in plugin_masters(data)]
            recs = list(iter_records(data))
        except (OSError, FormatError):
            continue
        hit = False
        for off, tag, flags, body in recs:
            if tag != "CELL":
                continue
            key = cell_key(body)[0]
            if key is None:
                continue
            head, pers, _n0, temp = split_cell(body)
            for blk in pers + temp:
                bk = block_key(blk, ms, name.lower())
                if bk and bk[0] != name.lower():
                    wanted[bk[0]].add(key)
                    hit = True
        if hit:
            found.append((name, path, data, ms, recs))
    # a script or dialogue result that names the object needs it persistent: those are reported, not moved
    texts = []
    persists = set()                       # objects some plugin flags "References Persist"
    for name, path in plugins:
        try:
            d = read_plugin_bytes(path)
            for off, tag, flags, body in iter_records(d):
                if flags & HDR_PERSISTENT and tag not in ("CELL", "INFO", "DIAL", "LAND", "PGRD", "TES3"):
                    persists.add(cstr(first_sub(body, b"NAME") or b"").lower())
                if tag == "SCPT":
                    texts.append((first_sub(body, b"SCTX") or b"").lower())
                    texts.append((first_sub(body, b"SCDT") or b"").lower())      # some ship without their source
                elif tag == "INFO":
                    texts.append((first_sub(body, b"BNAM") or b"").lower())
        except (OSError, FormatError):
            continue
    script_text = b"\n".join(texts)
    groups = {}                            # (owner, cell key, index) -> "p" / "t" in the owner itself
    for owner, keys in wanted.items():
        p = paths.get(owner)
        if not p:
            continue
        try:
            odata = read_plugin_bytes(p)
            oms = [x.lower() for x in plugin_masters(odata)]
            for off, tag, flags, body in iter_records(odata):
                if tag != "CELL":
                    continue
                key = cell_key(body)[0]
                if key not in keys:
                    continue
                head, pers, _n0, temp = split_cell(body)
                for grp, blks in (("p", pers), ("t", temp)):
                    for blk in blks:
                        bk = block_key(blk, oms, owner)
                        if bk and bk[0] == owner:
                            groups[(owner, key, bk[1])] = grp
        except (OSError, FormatError):
            continue
    todo = []
    for name, path, data, ms, recs in found:
        out, moved, scripted = [], [], []
        for off, tag, flags, body in recs:
            raw = data[off:off + 16 + len(body)]
            if tag == "CELL":
                key, label = cell_key(body)
                if key is not None:
                    head, pers, n0, temp = split_cell(body)
                    np_, nt = [], []
                    change = False
                    for grp, blks in (("p", pers), ("t", temp)):
                        for blk in blks:
                            bk = block_key(blk, ms, name.lower())
                            want = groups.get((bk[0], key, bk[1])) if bk and bk[0] != name.lower() else None
                            # only this direction loses the reference: kept temporary by the master but listed
                            # as persistent here ("missing in master file"). The other way round the game copes.
                            oid = cstr(next((d for s_, d in blk if s_ == "NAME"), b""))
                            # An .esm's reference stays persistent where something can need it so: a script finds
                            # only a persistent one.
                            if want == "t" and grp == "p" and bk[0].endswith(".esm") and (
                                    not oid or oid.lower() in persists
                                    or oid.lower().encode(ENC, MW_ERRORS) in script_text):
                                want = None
                            # In an .esp master the game only ever looks in the master's group, so a reference a
                            # script names is moved too (persistent here can't help: the lookup fails either way).
                            if want == "t" and grp == "p" and oid and oid.lower().encode(ENC, MW_ERRORS) in script_text:
                                scripted.append((label, oid))
                            if want == "t" and grp == "p":
                                change = True
                                moved.append((label, oid, "temporary"))
                                nt.append(blk)
                            else:
                                (np_ if grp == "p" else nt).append(blk)
                    if change:
                        nb = b"".join(pack_sub(s_, d) for s_, d in head)
                        for blk in np_:
                            nb += b"".join(pack_sub(s_, d) for s_, d in blk)
                        if nt:
                            nb += pack_sub("NAM0", struct.pack("<I", len(nt)))
                            for blk in nt:
                                nb += b"".join(pack_sub(s_, d) for s_, d in blk)
                        raw = raw[:4] + struct.pack("<I", len(nb)) + raw[8:16] + nb
            out.append(raw)
        if moved or scripted:
            todo.append((name, path, out, moved, scripted, content_id(data)))
    if not todo:
        return 0
    print("\n" + "=" * 70 + "\nMASTER REFERENCES IN THE WRONG GROUP (the game can't find them)\n" + "=" * 70)
    changed = 0
    for name, path, out, moved, scripted, read_as in todo:
        if scripted:
            print(f"  {name}: {len(scripted)} of them named by a script or dialogue (moved anyway: the master "
                  f"keeps them temporary, so the game only finds them there): "
                  + ", ".join(f"{o} in {c}" for c, o in scripted[:4]) + (" ..." if len(scripted) > 4 else ""))
        if not moved:
            continue
        print(f"  {name}: {len(moved)} reference(s) to the temporary group, e.g. "
              + ", ".join(f"{o} in {c}" for c, o, g in moved[:3]))
        if args.dry_run:
            continue
        try:
            bak = write_inplace(path, out, read_as=read_as)
        except OSError as e:
            print(f"    NOT changed ({e})")
            continue
        changed += 1
        print(f"    moved to the master's group (backup {os.path.basename(bak)})")
        note_own(name, f"{len(moved)} master reference(s) listed as persistent where the master keeps them "
                       f"temporary (\"missing in master file\"): moved to the master's group, e.g. "
                       + ", ".join(f"{o} in {c}" for c, o, g in moved[:3]))
        with MT.open_log(MP.state_path(game_dir, args.fix_log), "a", encoding="utf-8") as lf:
            lf.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {name}: {len(moved)} master reference(s) moved to "
                     f"the master's group: " + "; ".join(f"{o} in {c}" for c, o, g in moved) + "\n")
    return changed


# What --fix's steps before the scan repaired (or could only report) that is a plugin's own fault, for its
# <plugin>.bugreport.txt: {plugin: [(repaired?, text)]}
OWN_FIXES = defaultdict(list)


def note_own(plugin, text, repaired=True):
    """A --fix step found a fault of the plugin itself: listed in its bug report, so the author can be told."""
    OWN_FIXES[plugin].append((repaired, text))


def _cell_ref_used_by(esm, found, plugins):
    """A plugin (other than the master) that changes this copy of the master's reference in that cell: then
    deleting the copy could take that change with it, and it is left alone."""
    for name, path in plugins:
        if name.lower() == esm.lower() or is_our_patch(name):
            continue
        try:
            data = read_plugin_bytes(path)
            masters = [x.lower() for x in plugin_masters(data)]
        except (OSError, FormatError):
            continue
        if esm.lower() not in masters:
            continue
        value = struct.pack("<I", ((masters.index(esm.lower()) + 1) << 24) | found["frmr"])
        if value not in data:
            continue
        for off, tag, _flags, body in iter_records(data):
            if tag != "CELL":
                continue
            head, persistent, _n0, temporary = split_cell(body, off)
            cd = next((d for s_, d in head if s_ == "DATA" and len(d) >= 12), None)
            if cd is None or struct.unpack_from("<I", cd)[0] & 1 or struct.unpack_from("<ii", cd, 4) != found["cell"]:
                continue
            if any(d == value for blk in persistent + temporary for s_, d in blk if s_ == "FRMR"):
                return name
    return None


def fix_cell_layouts(args, plugins):
    """--fix: CELL references MGE XE's distant land generator rejects (the game itself copes with them):
      - an XSCL (scale) after its reference's DATA/DELE: moved before it
      - the plugin's own reference placed identically in two exterior cells, one of them not the cell its
        position is in: the misplaced copy goes
    An .esp is repaired in place (.bak first, date kept). An .esm is never edited: its misplaced copies and late
    scales are only reported (a patch can't delete one copy of a doubled reference number: the game warns that
    the reference is missing in the master). Each finding goes
    in the plugin's bug report. Each plugin's result is cached by its size and date (TR_Mainland takes seconds)."""
    data_dir = os.path.abspath(args.data_dir)
    game_dir = os.path.dirname(data_dir)
    ah = asset_health_module()
    cache = ah.shared_cache(game_dir)
    only = {n.lower() for n in (getattr(args, "only", None) or ())}
    args._cell_deletes = {}
    lines = []
    for name, path in plugins:
        if is_our_patch(name) or (only and name.lower() not in only):
            continue
        try:
            stamp = ah.stamp_of(os.stat(path))
        except OSError:
            continue
        key = "cellrefs:" + name.lower()
        got = cache.get(key, stamp)
        if got is None:
            try:
                data = read_plugin_bytes(path)
                scales = late_scales(data)[1]
                found, left = misplaced_duplicates(data)
            except (OSError, FormatError, struct.error) as e:
                lines.append(f"  {name}: not checked ({e})")
                continue
            got = {"s": scales, "l": left,
                   "f": [dict(f, cell=list(f["cell"]), head=[[n, d.hex()] for n, d in f["head"]]) for f in found]}
            cache.put(key, stamp, got)
        if not (got["s"] or got["f"] or got["l"]):
            continue
        found = [dict(f, cell=tuple(f["cell"]), head=[[n, bytes.fromhex(d)] for n, d in f["head"]])
                 for f in got["f"]] if preserve_saves(args) != "strict" else []   # strict: no reference deleted
        dup_text = "; ".join(f"'{f['name']}' (FRMR {f['frmr']:#x}) placed again in cell {f['cell']}, which its "
                             f"position is not in" for f in found[:5]) + (" ..." if len(found) > 5 else "")
        scale_text = f"{got['s']} reference scale(s) (XSCL) after the reference's DATA/DELE"
        if got["l"]:
            lines.append(f"  {name}: {got['l']} reference(s) placed in more than one exterior cell with different "
                         f"data; left for review")
            note_own(name, f"{got['l']} reference(s) placed in more than one exterior cell with different data "
                           f"(MGE XE's distant land rejects them); not changed", repaired=False)
        if name.lower().endswith(FIXABLE_EXT):
            removable = []
            for duplicate in found:
                user = _cell_ref_used_by(name, duplicate, plugins)
                if user:
                    lines.append(f"  {name}: misplaced '{duplicate['name']}' kept because {user} edits that copy")
                else:
                    removable.append(duplicate)
            found = removable
        if name.lower().endswith(FIXABLE_EXT) and (got["s"] or found):
            what = ", ".join(x for x in (scale_text if got["s"] else "",
                                         f"{len(found)} misplaced duplicate placement(s)" if found else "") if x)
            if args.dry_run:
                lines.append(f"  {name}: {what} (dry run: not changed)")
                continue
            data = read_plugin_bytes(path)
            original = data
            data, scale_count = late_scales(data)
            if found:
                current, _ambiguous = misplaced_duplicates(original)
                allowed = {(f["cell"], f["frmr"], f["name"]) for f in found}
                found = [f for f in current if (f["cell"], f["frmr"], f["name"]) in allowed]
                if found:
                    data = drop_cell_refs(data, found)
            if data == original:
                continue
            bak = write_inplace(path, [data[o:o + 16 + len(b)] for o, _t, _f, b in iter_records(data)],
                                read_as=content_id(original))
            remaining, left = misplaced_duplicates(data)
            cache.put(key, ah.stamp_of(os.stat(path)), {
                "s": 0, "l": left,
                "f": [dict(f, cell=list(f["cell"]), head=[[n, d.hex()] for n, d in f["head"]]) for f in remaining],
            })
            lines.append(f"  {name}: {what} repaired (backup {os.path.basename(bak)})")
            if scale_count:
                note_own(name, scale_text + " (MGE XE's distant land rejects them): moved before it")
            if found:
                note_own(name, dup_text + ": that copy removed")
            with MT.open_log(MP.state_path(game_dir, args.fix_log), "a", encoding="utf-8") as lf:
                lf.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {name}: CELL references repaired: {what}\n")
            continue
        if got["s"]:
            lines.append(f"  {name}: {scale_text}; a master is never edited, only reported")
            note_own(name, scale_text + " (MGE XE's distant land rejects them); not changed (a master)", repaired=False)
        keep = []
        for f in found:
            user = _cell_ref_used_by(name, f, plugins)
            if user:
                lines.append(f"  {name}: '{f['name']}' placed again in cell {f['cell']}; {user} changes that copy, "
                             f"so it is left alone")
                note_own(name, f"'{f['name']}' (FRMR {f['frmr']:#x}) placed again in cell {f['cell']}, which its "
                               f"position is not in; not changed ({user} changes that copy)", repaired=False)
            else:
                keep.append(f)
        if keep:
            # Not deleted in the ESM patch: the game keeps one reference per number, so a patch's DELE for the
            # other copy finds nothing there and the game warns "Object reference ... missing in master file"
            # (TR_Mainland.esm 26.11.19: ex_cave_entrance_wg_01 in (27,-24) and (27,-26)).
            lines.append(f"  {name}: {len(keep)} misplaced duplicate placement(s); a master is never edited and a "
                         f"patch can't reach that copy, so only reported")
            note_own(name, "; ".join(f"'{f['name']}' (FRMR {f['frmr']:#x}) placed again in cell {f['cell']}, which "
                                     f"its position is not in" for f in keep[:5])
                     + "; not changed (a master is never edited, and the game keeps one reference per number, so a "
                       "patch can't delete the other copy)", repaired=False)
    cache.flush()
    if lines:
        print("\n" + "=" * 70 + "\nCELL REFERENCES MGE XE'S DISTANT LAND REJECTS\n" + "=" * 70)
        for line in lines:
            print(line)


def retire_performers_patch(args):
    """The Performers Patch (doubled bards deleted by a plugin) is gone from this tool: the mwperformers MWSE mod
    lets one performer per inn perform, in the game, and removes no one. A patch left by an earlier version
    would keep its bards deleted, so it is set aside (renamed to a backup beside it, never deleted) and taken
    out of the load order. Nothing happens when there is none."""
    data_dir = os.path.abspath(args.data_dir)
    game_dir = os.path.dirname(data_dir)
    path = os.path.join(data_dir, PERFORMER_PATCH)
    cur = read_load_order(args) or []
    if not os.path.exists(path) and PERFORMER_PATCH.lower() not in {n.lower() for n in cur}:
        return 0
    if os.path.exists(path):
        bak = backup_path(path)
        os.replace(path, bak)
        forget_cached(path)
    if PERFORMER_PATCH.lower() in {n.lower() for n in cur}:
        set_game_files(args.ini or os.path.join(game_dir, "Morrowind.ini"),
                       [n for n in cur if n.lower() != PERFORMER_PATCH.lower()], "--fix (performers now in MWSE)")
    print(f"\n  {PERFORMER_PATCH} (made by an earlier version) set aside and taken out of the load order: the "
          f"mwperformers MWSE mod lets one performer per inn perform, in the game, and removes no one.")
    return 1


def fix_doubled(args, plugins):
    if preserve_saves(args) == "strict" and not args.dry_run:
        print("\n  Doubled plugins: reported only (--preserve-saves=strict keeps the active plugins)")
        report_args = copy.copy(args)
        report_args.dry_run = True
        _fix_doubled(report_args, plugins)
        return []
    return _fix_doubled(args, plugins)


def _fix_doubled(args, plugins):
    """--fix: turn off plugins that another active plugin already duplicates (the same objects placed
    twice in the same spots: two versions of one mod, or one containing the other). Which one stays:
    never a plugin another active plugin needs as a master goes; else the bigger one stays when it
    contains the other; else the one loading later (its version already wins). Pairs you keep together
    in an [Exact] rule are left alone. Returns the names turned off (or that would be, with --dry-run)."""
    game_dir = os.path.dirname(os.path.abspath(args.data_dir))
    print("\n" + "=" * 70 + "\nDOUBLED PLUGINS (the same objects placed twice)\n" + "=" * 70)
    print("  Looking for plugins that place the same objects twice...", file=sys.stderr)
    kept = getattr(args, "_guard_ctx", None)
    args._guard_ctx = None
    if kept and kept[0] == plugin_stamps(plugins):
        ctx = kept[1]                              # the incompatible-plugin check just read these same files
    else:
        ctx = run_cell_conflicts(args, plugins, collect=True)
    args._cell_ctx = ctx                           # fix_cell_winners deletes the doubled objects from it
    pairs, name_of, total, pos, masters = (ctx["pairs"], ctx["name_of"], ctx["total_new"], ctx["pos"],
                                           ctx["masters"])
    exact = [{e.lower() for e in ents} for k, ents, _s in parse_rules(doubled_rules_path(game_dir))[0]
             if k == "exact"]
    needed = {m for ms in masters.values() for m in ms}          # masters of something active
    doubled = [(a, b) for (a, b), c in pairs.items() if c["doubled"]]
    kept_exact = [(a, b) for a, b in doubled if any(a in g and b in g for g in exact)]
    doubled = [p for p in doubled if p not in kept_exact]
    if not doubled:
        print("  None." + (f" ({len(kept_exact)} doubled pair(s) left alone: you keep them together in an [Exact] rule)"
                           if kept_exact else ""))
        return []
    parent = {}

    def root(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    for a, b in doubled:
        parent[root(a)] = root(b)
    groups = defaultdict(list)
    for x in list(parent):
        groups[root(x)].append(x)
    dpairs = {frozenset(p) for p in doubled}
    off = []
    for members in groups.values():
        members.sort(key=lambda n: pos[n])
        keep = max(members, key=lambda n: (n in needed, total[n], pos[n]))
        why_keep = ("other active plugins need it as a master" if keep in needed else
                    "it has the most objects (it contains the other's)" if total[keep] > 1.1 * min(total[m] for m in members if m != keep)
                    else "it loads later, so its version already wins")
        for m in members:
            if m == keep:
                continue
            if m in needed:
                print(f"  {name_of[m]}: doubled with {name_of[keep]}, but other active plugins need it as a master; "
                      f"left on")
                continue
            hit = relied_on(plugins, m, [x for x, _w in off])
            if hit:
                print(f"  {name_of[m]}: doubled with {name_of[keep]}, but {relied_on_text(hit, name_of)}; left on")
                continue
            if frozenset((m, keep)) not in dpairs and not any(frozenset((m, k)) in dpairs for k in members if k != m):
                continue
            c = pairs.get((m, keep)) or pairs.get((keep, m)) or {}
            dups = c.get("dups", 0)
            print(f"  turn off {name_of[m]}: {dups or 'most'} of its {total[m]} new objects are already placed, in the "
                  f"same spots, by {name_of[keep]} (kept: {why_keep})")
            off.append((name_of[m], f"doubled with {name_of[keep]}"))
    for a, b in kept_exact:
        print(f"  left alone: {name_of[a]} + {name_of[b]} (you keep them together in an [Exact] rule)")
    if not off:
        return []
    if args.dry_run:
        print("  Dry run: nothing turned off.")
        return [n for n, _w in off]
    if not args.yes and (not sys.stdin.isatty() or input(f"\nTurn off {len(off)} doubled plugin(s)? [y/N] ")
                         .strip().lower() not in ("y", "yes")):
        print("  Nothing turned off.")
        return []
    ini = args.ini or os.path.join(game_dir, "Morrowind.ini")
    gone = {n.lower() for n, _w in off}
    cur = read_load_order(args) or []
    backup = set_game_files(ini, [n for n in cur if n.lower() not in gone], "--fix (doubled plugins)")
    moved = move_doubled_plugins(args, [n for n, _w in off])
    rec = read_disabled(game_dir)
    for n, w in off:
        rec[n] = w
    write_disabled(game_dir, rec)
    print(doubled_turnoff_message(len(off), moved, backup))
    return [n for n, _w in off]


def release_lost_doubles(args):
    """Each doubled object in DOUBLED_DELETED_FILE was deleted in CELL_WINNER_PATCH in favour of another mod's
    copy. When either mod is no longer in the load order, the patch is rebuilt for the current load order,
    which brings back the objects whose rival is gone. Returns how many rows named a missing mod."""
    game_dir = os.path.dirname(os.path.abspath(args.data_dir))
    try:
        with open(MP.state_path(game_dir, DOUBLED_DELETED_FILE), encoding="utf-8") as f:
            rows = [ln.rstrip("\n").split("\t") for ln in f if ln.strip() and not ln.startswith(";")]
    except FileNotFoundError:
        return 0
    cur = read_load_order(args) or []
    active = {n.lower() for n in cur}
    lost = [r for r in rows if len(r) >= 4 and (r[2].lower() not in active or r[3].lower() not in active)]
    if not lost:
        return 0
    gone = sorted({x for r in lost for x in r[2:4] if x.lower() not in active})
    print(f"\nDoubled objects deleted in {CELL_WINNER_PATCH}: {len(lost)} were for {', '.join(gone)}, no longer in "
          f"the load order; rebuilding it")
    lookup = index_dir(os.path.abspath(args.data_dir))
    a2 = copy.copy(args)
    a2._cell_ctx = None
    fix_cell_winners(a2, [(n, lookup[n.lower()]) for n in cur if n.lower() in lookup])
    return len(lost)


WINNER_RE = re.compile(r"(?:doubled with|conflicts with) (?P<w>.+?)\)?$")
GROUP_ROOT_RE = re.compile(r"(?:turned off with|removed with) (?P<root>.+?) \(conflicts with .+\)$")
PATHGRID_LINE_RE = re.compile(r"#(?P<cell>-?\d+,-?\d+) \((?P<author>.+?)'s pathgrid\): (?P<msg>.*)$")


def reenable_candidate_path(data_dir, name, lookup):
    return lookup.get(name.lower())


def restore_reenabled_plugins(data_dir, names):
    return []


def rollback_reenabled_moves(restored):
    for source, target in reversed(restored):
        if os.path.exists(source):
            raise FileExistsError(f"Cannot restore {source}: a file already exists")
        os.replace(target, source)


def _active_as(name, active):
    """The active plugin that is `name` (lowercase), allowing for its mod renaming it to another plugin extension
    (AnthologySolstheimPatched.esm shipped as .esp); None when none is active."""
    low = name.lower()
    if low in active:
        return low
    stem, ext = os.path.splitext(low)
    if ext in PLUGIN_EXTS:
        return next((stem + e for e in PLUGIN_EXTS if stem + e in active), None)
    return None


def release_lost_winners(args):
    """Each plugin in mwdialog_disabled.txt was turned off in favour of another (the "winner": doubled with
    it, or conflicting with it). When that winner is gone - not in Data Files, or no longer active (in the
    load order or inside an active merge) - the plugin that lost is turned back on. Not while the winner is
    active under another plugin extension, and not while another decision still turns it off: a recorded
    incompatible loss, or a saved --cell-conflicts "turn it off" answer, against a plugin that is still active
    (Dallara Fort Frostmoth: turned off for AnthologySolstheimPatched.esm, renamed .esp, and also against Solstheim
    Tomb of The Snow Prince.esm; brought back, it could not be turned off again while the AutoMerge held it).
    Runs at the start of every run that isn't a dry run."""
    if getattr(args, "plugins", None) or getattr(args, "openmw_cfg", None) or args.dry_run:
        return 0
    data_dir = os.path.abspath(args.data_dir)
    game_dir = os.path.dirname(data_dir)
    rec = read_disabled(game_dir)
    if not rec:
        return 0
    lookup = index_dir(data_dir)
    active = {n.lower() for n in (read_load_order(args) or [])} | merged_away(game_dir, data_dir)
    held = defaultdict(set)                            # loser -> plugins it still loses to (active ones only)
    for loser, winner in read_incompatible_losers(game_dir):
        held[loser].add(winner)
    for v in read_conflict_answers(game_dir).values():
        off, pair = str(v.get("plugin", "")).lower(), [str(x).lower() for x in v.get("pair", ())]
        if v.get("do") == "off" and off in pair:
            held[off].update(x for x in pair if x != off)
    lost = []
    for loser, why in rec.items():
        m = WINNER_RE.search(why)
        if not m:
            continue
        winner = m.group("w").strip()
        if _active_as(winner, active):
            continue                                   # the same mod under another extension: still here
        keeps = sorted(filter(None, (_active_as(w, active) for w in held.get(loser.lower(), ()))))
        if keeps:
            print(f"  {loser}: turned off for {winner}, which is gone, but it stays off: it also lost to "
                  f"{', '.join(os.path.basename(lookup[k]) if k in lookup else k for k in keeps)}, still active")
            continue
        if winner.lower() not in lookup:
            lost.append((loser, winner, "is no longer in Data Files"))
        else:
            lost.append((loser, winner, "is no longer in the load order"))
    lost = [x for x in lost if reenable_candidate_path(data_dir, x[0], lookup)]
    if not lost:
        return 0
    print("\nPlugins turned off in favour of another that is gone:")
    for loser, winner, how in lost:
        print(f"  {loser}: turned off for {winner}, which {how}; checking whether it can be turned back on")
    a2 = copy.copy(args)
    a2.reenable = [l for l, _w, _h in lost]
    a2.dry_run = False
    run_reenable(a2)
    remaining = {n.lower() for n in read_disabled(game_dir)}
    return sum(loser.lower() not in remaining for loser, _winner, _how in lost)


def run_reenable(args):
    if preserve_saves(args) == "strict" and not args.dry_run:
        print("--reenable: refused (--preserve-saves=strict keeps the active plugins as they are)")
        return 2
    """--reenable [NAME...]: turn plugins --fix turned off (doubled) back on."""
    data_dir = os.path.abspath(args.data_dir)
    game_dir = os.path.dirname(data_dir)
    rec = read_disabled(game_dir)
    want = {x.lower() for x in args.reenable} if args.reenable else {n.lower() for n in rec}
    todo = [n for n in rec if n.lower() in want]
    if not todo:
        print("--reenable: none of those were turned off by --fix. Turned off: " + (", ".join(rec) or "none"))
        return 1
    ini = args.ini or os.path.join(game_dir, "Morrowind.ini")
    lookup = index_dir(data_dir)
    cur = read_load_order(args) or []
    missing_active = [n for n in cur if n.lower() not in lookup]
    if missing_active:
        print("--reenable: active plugins are missing from Data Files; load order left unchanged: "
              + ", ".join(missing_active))
        return 1
    active = {n.lower() for n in cur}
    candidates, blocked = {}, {}
    for name in todo:
        low = name.lower()
        path = reenable_candidate_path(data_dir, name, lookup)
        if not path:
            blocked[name] = "plugin file is missing"
            continue
        try:
            masters = [n.lower() for n in read_checked_masters(path)]
        except (OSError, FormatError) as e:
            blocked[name] = f"could not read its masters: {e}"
            continue
        group = GROUP_ROOT_RE.search(rec[name])
        if group and group["root"].lower() != low:
            masters.append(group["root"].lower())
        if low.endswith(".esm") and any(n.endswith(".esp") for n in masters):
            blocked[name] = "an .esm cannot load after an .esp master"
            continue
        candidates[low] = (name, path, masters)
    while True:
        available = (active - {n.lower() for n in blocked}) | candidates.keys()
        missing = {low: next((n for n in masters if n not in available), None)
                   for low, (_name, _path, masters) in candidates.items()}
        missing = {low: master for low, master in missing.items() if master is not None}
        if not missing:
            break
        for low, master in missing.items():
            name, _path, _masters = candidates.pop(low)
            blocked[name] = f"master {master} is not active or being restored"
    if blocked:
        print("--reenable: these plugins remain disabled:")
        for name, why in blocked.items():
            print(f"  {name}: {why}")
    if not candidates:
        return 1
    paths = [lookup[n.lower()] for n in cur if n.lower() in lookup] + \
            [path for low, (_name, path, _masters) in candidates.items() if low not in active]
    pending = sort_vanilla(paths)
    paths, placed = [], set()
    while pending:
        ready = next((p for p in pending if os.path.basename(p).lower() not in candidates
                      or all(n in placed for n in candidates[os.path.basename(p).lower()][2])), None)
        if ready is None:
            print("--reenable: master dependencies cannot be ordered; no plugins were turned back on.")
            return 1
        pending.remove(ready)
        paths.append(ready)
        placed.add(os.path.basename(ready).lower())
    enabled = [name for name, _path, _masters in candidates.values()]
    if args.dry_run:
        print("--reenable would turn back on: " + ", ".join(enabled))
        return 1 if blocked else 0
    restored = restore_reenabled_plugins(data_dir, enabled)
    restored_lookup = index_dir(data_dir)
    missing = [n for n in enabled if n.lower() not in restored_lookup]
    if missing:
        rollback_reenabled_moves(restored)
        print("--reenable: plugin files could not be restored: " + ", ".join(missing))
        return 1
    try:
        backup = set_game_files(ini, [os.path.basename(p) for p in paths], "reenable")
    except (OSError, ValueError):
        rollback_reenabled_moves(restored)
        raise
    for n in enabled:
        del rec[n]
    write_disabled(game_dir, rec)
    print(f"  Turned back on: {', '.join(enabled)} (old list saved as {backup}).")
    return 1 if blocked else 0


# --------------------------------------------------------------------------
# --redundant: plugins doing the same job as another
# --------------------------------------------------------------------------


def redundant_exact_lines(e, res, vroot, paths):
    """The explanation of one exact (doing-nothing) redundant plugin: header, 'why:' and the comparison of the
    two plugins (load-order position, records, shared/identical/different, only-in)."""
    N = res["names"]
    l, k = e["plugin"], e["keep"]
    nonitm = e["records"] - e["itm"]
    out = [f"\n  [{e['confidence']}] {N[l]}  ->  turn off, keep {N[k]}"]
    others = ""
    if not nonitm:
        what = f"all {e['records']} of its records are identical to the version loading before them (ITM)"
    elif not e["itm"]:
        what = f"all {e['records']} of its records are identical copies of {N[k]}'s{others}"
    else:
        what = (f"{e['itm']} of its {e['records']} records are identical to the version loading before them "
                f"(ITM); the other {nonitm} are identical copies of {N[k]}'s{others}")
    out.append(f"    why: {what}. Taking it out changes no record's winner and loses no record.")
    for line in describe_plugin(res, l, vroot, paths) + describe_plugin(res, k, vroot, paths):
        out.append("  " + line)
    for line in describe_overlap(res, l, k):
        out.append("  " + line)
    return out


def superseded_why(e, N):
    """The reason a superseded plugin is turned off, as the record and the fix log keep it."""
    if e["older"]:
        lost = len(e["left"])
        return (f"an older build of {N[e['keep']]}'s work ({N[e['keep']]} has {e['shared']} of its "
                f"{e['records']} records; " + (f"{lost} it still won are lost)" if lost else "it won none of them)"))
    return f"replaced by later plugins: nothing of it reaches the game ({N[e['keep']]} wins most of it)"


def redundant_superseded_lines(e, res, vroot, paths):
    """The explanation of one superseded plugin: header, 'why:', what it still wins, and the two plugins."""
    N = res["names"]
    l, k = e["plugin"], e["keep"]
    out = [f"\n  [{e['confidence']}] {N[l]}  ->  turn off, keep {N[k]}"]
    wins = ", ".join(f"{N[x]}: {n}" for x, n in sorted(e["copies"].items(), key=lambda kv: -kv[1]))
    if e["older"]:
        out.append(f"    why: an older build of the same work. {N[k]} loads later and has {e['shared']} of its "
                   f"{e['records']} records ({wins} win them), and it was saved with newer versions of the masters "
                   f"they share.")
        if e["left"]:
            out.append(f"    lost with it ({len(e['left'])}, the records it still wins): "
                       + ", ".join(_id_text(x) for x in e["left"][:8]) + (", ..." if len(e["left"]) > 8 else ""))
    else:
        out.append(f"    why: later plugins win all {e['records']} of its records ({wins}) and change every field it "
                   f"changes, so neither the game nor the Multipatch keeps anything of it.")
    for line in describe_plugin(res, l, vroot, paths) + describe_plugin(res, k, vroot, paths):
        out.append("  " + line)
    for line in describe_overlap(res, l, k):
        out.append("  " + line)
    return out


COVERED_BY = "covered by "      # the start of the record's reason for a covered plugin; the covering plugins follow, " | "-separated


def covering_names(k, why):
    """The plugins whose copies made a plugin redundant: the kept one, or all of a "covered by A | B" reason."""
    if k and why.startswith(COVERED_BY):
        return [x for x in why[len(COVERED_BY):].split(" | ") if x] or [k]
    return [k] if k else []


def redundant_off_label(k, why):
    """How a turned-off plugin's record reads in a sentence: kept X / covered by X and Y / ITM / unused."""
    if not k:
        return "its records were unused"
    if why.startswith(COVERED_BY):
        names = covering_names(k, why)
        return COVERED_BY + (", ".join(names[:-1]) + " and " if len(names) > 1 else "") + names[-1]
    return f"identical to {k}, ITM" if is_master_file(k) else f"kept {k}"


def redundant_covered_lines(e, res, vroot, paths):
    """The explanation of one plugin whose records are copies spread over several others: header naming them,
    'why:' with the counts per covering plugin, and what the plugin is."""
    N = res["names"]
    l = e["plugin"]
    cover = sorted(e["copies"], key=lambda x: (-e["copies"][x], res["pos"][x]))
    nonitm = e["records"] - e["itm"]
    out = [f"\n  [{e['confidence']}] {N[l]}  ->  turn off, covered by " + ", ".join(N[x] for x in cover[:-1])
           + f" and {N[cover[-1]]}"]
    counts = ", ".join(f"{N[x]}: {e['copies'][x]}" for x in cover)
    part = f"identical to the same records in other plugins ({counts})"
    if not nonitm:
        what = f"all {e['records']} of its records are identical to the version loading before them (ITM), in {counts}"
    elif e["itm"]:
        what = (f"{e['itm']} of its {e['records']} records are identical to the version loading before them "
                f"(ITM); the other {nonitm} are {part}")
    else:
        what = f"all {e['records']} of its records are {part}"
    out.append(f"    why: {what}. Taking it out changes no record's winner and loses no record.")
    for line in describe_plugin(res, l, vroot, paths) + describe_plugin(res, cover[0], vroot, paths):
        out.append("  " + line)
    return out


def redundant_orphan_lines(e, res, vroot, paths):
    """The explanation of one plugin that adds only records nothing else uses (usually a patch for a mod that
    isn't installed): header, 'why:' naming some of the unused records, the name hint, and what the plugin is."""
    N = res["names"]
    l, lonely = e["plugin"], e["orphans"]
    out = [f"\n  [{e['confidence']}] {N[l]}  ->  turn off (it adds only records nothing else uses)"]
    out.append("    why: " + orphan_why(e))
    hint = orphan_hint(res, l)
    if hint:
        out.append(f"    {hint}")
    for line in describe_plugin(res, l, vroot, paths):
        out.append("  " + line)
    return out


def redundant_variant_lines(v, res, vroot, paths):
    """The comparison of two versions of one mod."""
    N = res["names"]
    a, b = v["a"], v["b"]
    out = [f"\n  [choice] {N[a]}  vs  {N[b]}"]
    for line in describe_plugin(res, a, vroot, paths) + describe_plugin(res, b, vroot, paths) \
            + describe_overlap(res, a, b):
        out.append("  " + line)
    for x, why in v["blocked"].items():
        out.append(f"    {N[x]} can't be turned off: {why}")
    return out


def redundant_master_itm_lines(e, res, vroot, paths):
    """A plugin whose records are only identical to a master's (ITM): reported as dirty data for --clean, never
    as a pair with the master."""
    N = res["names"]
    l, k = e["plugin"], e["keep"]
    masters = [N[x] for x in [k] + [x for x in e["copies"] if x != k] if is_master_file(x)]
    n = e["records"]
    out = [f"\n  {N[l]}  ->  identical to {' / '.join(masters)} (ITM); left on"]
    out.append(f"    why: " + (f"all {n} of its records are" if e["itm"] == n else f"{e['itm']} of its {n} records are")
               + f" identical to the version in {' / '.join(masters)} (ITM)"
               + ("" if e["itm"] == n else "; the rest are identical copies of that master's records in other plugins")
               + ". That is dirty data (identical-to-master records), a matter for --clean, not a conflict between "
               "two plugins. Nothing is turned off.")
    for line in describe_plugin(res, l, vroot, paths):
        out.append("  " + line)
    return out


def run_redundant(args):
    if preserve_saves(args) == "strict" and not args.dry_run:
        print("\n--redundant: reported only (--preserve-saves=strict keeps the active plugins)")
        report_args = copy.copy(args)
        report_args.dry_run = True
        return _run_redundant(report_args)
    return _run_redundant(args)


UNNEEDED_REPORT = "mwdialog_unneeded.txt"     # the report of the plugins disabled as unneeded (orphans), each run
UNNEEDED_RUN = None                          # None: the orphan check hasn't run in this process; else how many
                                             # plugins it disabled as unneeded (for --full's summary)


def unneeded_line(n):
    """The one summary line: "0 mods disabled as unneeded", "1 mod disabled as unneeded", "3 mods ..."."""
    return f"{n} mod{'' if n == 1 else 's'} disabled as unneeded"


def orphan_why(e):
    """Why a plugin adds only records nothing else uses, in one sentence."""
    lonely = e["orphans"]
    what = (f"{len(lonely)} of its {e['records']} records are new and nothing in the active plugins uses them "
            f"({_type_text(Counter(k[0] for k in lonely))}; e.g. " + ", ".join(_id_text(k) for k in lonely[:4]) + ")")
    if e["itm"]:
        what += f"; the other {e['itm']} are identical to versions that load before them or to copies in other plugins"
    return (what + ". Nothing places them in a cell, lists them in a container or leveled list, names them in a "
            "script or dialogue result, or speaks them. Taking it out changes no record's winner and loses nothing "
            "that is used.")


UNNEEDED_WHY = "adds only records nothing else uses"     # the reason mwdialog_redundant.txt keeps for them


def unneeded_earlier(game_dir, disabled=()):
    """Plugins an earlier run disabled as unneeded that are still off (mwdialog_redundant.txt), minus `disabled`."""
    now = {d.lower() for d in disabled}
    return [n for n, (_k, why) in read_redundant(game_dir)[0].items() if why == UNNEEDED_WHY and n.lower() not in now]


def write_unneeded_report(game_dir, res, disabled, kept, dry_run=False, earlier=()):
    """The report of the orphan check, next to the other files --redundant keeps (the tools' generated folder):
    for each plugin disabled as unneeded, or that would be, its name, why, its records by type and the name hint;
    then the orphans that were kept and why. Returns the path."""
    path = MP.state_path(game_dir, UNNEEDED_REPORT)
    N = res["names"]

    def entry(e, status):
        lines = [f"  {N[e['plugin']]}  ({status})", "    why: " + orphan_why(e)]
        counts = res["info"][e["plugin"]].get("counts")
        if counts:
            lines.append(f"    records: {sum(counts.values())} ({_type_text(counts, 12)})")
        hint = orphan_hint(res, e["plugin"])
        if hint:
            lines.append(f"    name hint: {hint}")
        return lines

    out = [f"; {UNNEEDED_REPORT}: plugins that add only records nothing else uses (usually a patch for a mod that "
           "isn't installed),",
           "; from the last --redundant run (--full runs it too). Plugins disabled as unneeded can be turned back on",
           f"; with --redundant-undo NAME. A plugin you chose to keep stays on: it is listed under kept.", ""]
    word = "Would be disabled (dry run)" if dry_run else "Disabled as unneeded"
    out.append(f"{word} ({len(disabled)}):")
    for e in disabled:
        out += entry(e, "would be disabled: dry run" if dry_run else "disabled")
    if not disabled:
        out.append("  none")
    if earlier:
        out += ["", f"Disabled as unneeded by an earlier run, still off ({len(earlier)}):"] + [f"  {n}" for n in earlier]
    out += ["", f"Kept ({len(kept)}):"]
    for e, why in kept:
        out += entry(e, "kept")
        out.append(f"    kept because: {why}")
    if not kept:
        out.append("  none")
    out += ["", unneeded_line(0 if dry_run else len(disabled) + len(earlier))]
    with atomic_open(path, encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    return path


def finish_unneeded(args, game_dir, res, disabled, kept, vroot, paths, dry_run=False):
    """End of the orphan check: list the orphans that were kept on screen, write the report file and remember how
    many were disabled as unneeded (the wrapper prints the one summary line)."""
    global UNNEEDED_RUN
    N = res["names"]
    kept_rows = [(e, e["kept"]) for e in kept]
    if kept_rows:
        print(f"\n  Orphans kept ({len(kept_rows)}): they add only records nothing else uses, but stay on:")
        for e, why in kept_rows:
            print(f"    {N[e['plugin']]}: {why}")
    if dry_run or args.dry_run:                         # a dry run writes nothing, not even the report
        print(f"\n  Dry run: the report of the plugins disabled as unneeded ({UNNEEDED_REPORT}) was not written.")
        UNNEEDED_RUN = 0
        return
    earlier = unneeded_earlier(game_dir, [N[e["plugin"]] for e in disabled])
    try:
        path = write_unneeded_report(game_dir, res, disabled, kept_rows, earlier=earlier)
        print(f"\n  Report of the plugins disabled as unneeded: {path}")
    except OSError as e:
        print(f"\n  Could not write the report of the plugins disabled as unneeded ({e}).")
    UNNEEDED_RUN = len(disabled) + len(earlier)         # every plugin off as unneeded now, not only this run's


def _run_redundant(args):
    """--redundant / --redundant-auto: find plugins doing the same job as another, describe each and how they
    overlap, and (asking, or with --redundant-auto for the sure ones) turn the redundant one off. Plugins that
    add only records nothing else uses are disabled in every mode, without asking."""
    global UNNEEDED_RUN
    UNNEEDED_RUN = None
    try:
        return _run_redundant_steps(args)
    finally:
        if UNNEEDED_RUN is not None:
            print("\n" + unneeded_line(UNNEEDED_RUN))


def _run_redundant_steps(args):
    data_dir = os.path.abspath(args.data_dir)
    game_dir = os.path.dirname(data_dir)
    print("\n" + "=" * 70 + "\nREDUNDANT PLUGINS (two plugins doing the same job)\n" + "=" * 70)
    lookup = index_dir(data_dir)
    cur = read_load_order(args) or []
    plugins = [(os.path.basename(lookup[n.lower()]), lookup[n.lower()]) for n in cur if n.lower() in lookup]
    # an AutoMerge (or --merge) is measured as the plugins it was built from: one of them can be redundant
    # too (it is then left out of the merge's next rebuild)
    plugins, merge_owner = expand_merged(plugins, merged_inputs_of(game_dir, data_dir))
    paths = {n.lower(): p for n, p in plugins}
    off_rec, both = read_redundant(game_dir)
    print(f"  Comparing the records of {len(plugins)} active plugins...", file=sys.stderr)
    ours = {n.lower() for n, _p in plugins if OUR.is_generated_name(n) or not multipatch_source(n)}
    ours |= {k.lower() for k in read_merge_record(game_dir)}
    soft = set()
    for dep, mods in read_added_masters(game_dir).items():
        for mod in (mods or {}):
            p = paths.get(dep.lower())
            try:
                if p and not added_master_in_use(p, mod):
                    soft.add((dep.lower(), mod.lower()))
            except (OSError, FormatError, IndexError):
                pass
    lua_plugins, lua_ids = lua_mentions(data_dir)
    try:                                               # master sizes headers had before a size sync rewrote them
        original = {pl: {m: v.get("original") for m, v in (rec.get("masters") or {}).items()}
                    for pl, rec in (mastercheck_module().read_sizes_record(game_dir) or {}).items()}
    except (OSError, ValueError, AttributeError):
        original = {}
    res = find_redundant(plugins, lua=lua_plugins, keep_both=both, no_candidates=ours,
                         soft_masters=soft, lua_ids=lua_ids, original_sizes=original)
    if res.get("unreadable"):
        print("No plugins will be turned off: could not read the master lists of "
              + ", ".join(res["unreadable"]) + ".")
    vroot = None
    if not getattr(args, "no_vortex", False):
        try:
            vroot = args.vortex_dir
        except (OSError, AttributeError):
            vroot = None
    N = res["names"]
    exact, variant = res["exact"], res["variant"]
    covered = res.get("covered", [])
    superseded = res.get("superseded", [])
    orphan = res.get("orphan", [])
    master_itm = res.get("master_itm", [])
    if off_rec:
        print(f"  Turned off earlier (in {REDUNDANT_RECORD}; --redundant-undo puts them back): "
              + ", ".join(f"{n} ({redundant_off_label(k, w)})" for n, (k, w) in off_rec.items()))
    if both:
        print(f"  Already answered, not asked again (keep both, in {REDUNDANT_RECORD}; --redundant-undo forgets): "
              + "; ".join(" + ".join(N.get(x, x) for x in sorted(pair)) for pair in sorted(both, key=sorted)))
    if master_itm:
        print(f"\n  Only identical to a master (.esm) ({len(master_itm)}): identical-to-master records (ITM), dirty "
              f"data that --clean removes. Not a conflict between two plugins; nothing is turned off and nothing "
              f"is asked.")
        for e in master_itm:
            for line in redundant_master_itm_lines(e, res, vroot, paths):
                print(line)
    if not exact and not covered and not superseded and not variant and not orphan:
        if not master_itm:
            print("  None found.")
        finish_unneeded(args, game_dir, res, [], res.get("orphan_kept", []), vroot, paths)
        return 0
    console, why_not_console = console_interactive()
    interactive = console and not getattr(args, "no_interactive", False)
    auto = getattr(args, "redundant_auto", False)

    def asked(kind, g):
        """Will this group be asked about (so its explanation belongs right before its prompt)?"""
        if not interactive:
            return False
        if kind in ("exact", "covered", "superseded"):
            return not (auto and g["confidence"] == "high" and g["plugin"].endswith(".esp"))
        if kind == "orphan":
            return False                               # never asked: disabled, or kept, in every mode
        return any(x not in g["blocked"] for x in (g["a"], g["b"]))

    groups = []
    if exact:
        print(f"\n  Doing nothing another plugin doesn't already do ({len(exact)}): taking one out changes no "
              f"record in the game.")
    for e in exact:
        groups.append(("exact", e))
        if asked("exact", e):
            continue                                   # explained right before its question
        for line in redundant_exact_lines(e, res, vroot, paths):
            print(line)
    if covered:
        print(f"\n  Covered by several other plugins ({len(covered)}): every record is a byte-identical copy of the "
              f"same record in other active plugins (a modular piece of a combined plugin). Taking one out changes "
              f"no record in the game and loses nothing; the plugins covering it stay.")
    for e in covered:
        groups.append(("covered", e))
        if asked("covered", e):
            continue                                   # explained right before its question
        for line in redundant_covered_lines(e, res, vroot, paths):
            print(line)
    if superseded:
        print(f"\n  Replaced by later plugins ({len(superseded)}): nothing of it reaches the game, or it is an older "
              f"build of a later plugin's work (made for older versions of their masters).")
    for e in superseded:
        groups.append(("superseded", e))
        if asked("superseded", e):
            continue                                   # explained right before its question
        for line in redundant_superseded_lines(e, res, vroot, paths):
            print(line)
    if orphan:
        print(f"\n  Adding only records nothing else uses ({len(orphan)}): usually a patch for a mod that isn't "
              f"installed. Taking one out changes no record in the game and loses nothing that is used.")
    for e in orphan:
        groups.append(("orphan", e))
        if asked("orphan", e):
            continue                                   # explained right before its question
        for line in redundant_orphan_lines(e, res, vroot, paths):
            print(line)
    if variant:
        print(f"\n  Two versions of one mod, both active ({len(variant)}): most records shared and identical. "
              f"Their differences are real conflicts, so nothing here is turned off unless you choose to.")
    for v in variant:
        groups.append(("variant", v))
        if asked("variant", v):
            continue                                   # explained right before its question
        for line in redundant_variant_lines(v, res, vroot, paths):
            print(line)
    sure = [g for kind, g in groups if kind in ("exact", "covered", "superseded") and g["confidence"] == "high"
            and g["plugin"].endswith(".esp")]
    if not interactive:
        why = "--no-interactive was given" if console else why_not_console
        print(f"\n  Not asking: {why}. " + (f"Turning off the {len(sure)} high-confidence duplicate(s) (--redundant-auto); "
                                           f"the other {len(groups) - len(sure)} group(s) are only reported."
                                           if auto else "Reporting only; nothing is turned off."))
    elif auto and sure:
        print(f"\n  --redundant-auto: the {len(sure)} high-confidence duplicate(s) are turned off without asking; "
              f"asking about the other {len(groups) - len(sure)}.")
    # orphans are disabled in every mode, before any question (a "q" to stop asking doesn't stop it)
    turn_off = [(g["plugin"], "", UNNEEDED_WHY) for kind, g in groups
                if kind == "orphan" and not is_master_file(g["plugin"])]
    new_both = set()
    quit_asking = False
    for kind, g in groups:
        if quit_asking:
            break
        if kind == "orphan":
            continue                                   # already in turn_off
        if kind in ("exact", "covered", "superseded"):
            l, k = g["plugin"], g["keep"]
            if is_master_file(l):                      # never: find_redundant doesn't offer a master
                print(f"  Not turned off (a master .esm is never turned off): {N[l]}")
                continue
            if kind == "covered":                      # the reason lists every covering plugin, for --redundant-undo
                cover = sorted(g["copies"], key=lambda x: (-g["copies"][x], res["pos"][x]))
                why_off = COVERED_BY + " | ".join(N[x] for x in cover)
                keep_text = "covered by " + ", ".join(N[x] for x in cover[:-1]) + " and " + N[cover[-1]]
            elif kind == "superseded":
                why_off = superseded_why(g, N)
                keep_text = "keep " + N[k]
            else:
                why_off = "doubles " + N[k] + (" (all ITM)" if g["itm"] == g["records"] else "")
                keep_text = "keep " + N[k]
            if k and k in {x for x, _k, _w in turn_off}:   # its kept plugin was just turned off ([r] earlier)
                continue
            if auto and g["confidence"] == "high" and l.endswith(".esp"):
                turn_off.append((l, k, why_off))
                continue
            if not interactive:
                continue
            for line in {"covered": redundant_covered_lines, "superseded": redundant_superseded_lines}.get(
                    kind, redundant_exact_lines)(g, res, vroot, paths):
                print(line)
            # the other way round, when one plugin stands in for it and no other turned-off plugin relies on that one
            kept_for = {kk for _l, kk, _w in turn_off if kk} | {
                keeper.lower() for removed, (keeper, _why) in off_rec.items() if keeper and removed.lower() not in paths}
            swap = kind != "covered" and k and not is_master_file(k) and k not in kept_for
            ans = ask(f"\n  [{g['confidence']}] {N[l]}: [o] turn it off ({keep_text})  "
                      + (f"[r] keep it, turn off {N[k]}  " if swap else "")
                      + "[k] keep both  [s] skip (ask again next time)  [q] stop asking > ")
            if ans is None or ans.startswith("q"):
                quit_asking = True
                continue
            if ans.startswith("r") and swap:
                turn_off.append((k, l, "another version of " + N[l] + " (your choice)"))
            elif ans.startswith("o"):
                turn_off.append((l, k, why_off if kind != "exact" else "doubles " + N[k]))
            elif ans.startswith("k"):
                new_both.add(frozenset((l, k)))
        else:
            a, b = g["a"], g["b"]
            if not interactive:
                continue
            # not the plugin another one was turned off for: its records would then be in no active plugin
            kept_for = {k for _l, k, _w in turn_off if k} | {
                keeper.lower() for removed, (keeper, _why) in off_rec.items()
                if keeper and removed.lower() not in paths
            }
            opts = [x for x in (a, b) if x not in g["blocked"] and x not in kept_for]
            if not opts:
                continue
            for line in redundant_variant_lines(g, res, vroot, paths):
                print(line)
            prompt = "\n  " + "  ".join(f"[{c}] keep {N[keep]}, turn off {N[x]}" for c, keep, x in
                                        (("a", a, b), ("b", b, a)) if x in opts) + "  [k] keep both  [s] skip > "
            ans = ask(prompt.replace(" > ", "  [q] stop asking > "))
            if ans is None or ans.startswith("q"):
                quit_asking = True
                continue
            if ans.startswith("a") and b in opts:
                turn_off.append((b, a, "another version of " + N[a] + " (your choice)"))
            elif ans.startswith("b") and a in opts:
                turn_off.append((a, b, "another version of " + N[b] + " (your choice)"))
            elif ans.startswith("k"):
                new_both.add(frozenset((a, b)))
    if not turn_off and not new_both:
        if not interactive and not auto:
            print("\n  Report only (nothing changed). --redundant in a console asks about each; --redundant-auto "
                  "turns off the high-confidence ones by itself.")
        finish_unneeded(args, game_dir, res, [], res.get("orphan_kept", []), vroot, paths)
        return 1
    if args.dry_run:
        print("\n  Dry run: would turn off " + (", ".join(N[l] for l, _k, _w in turn_off) or "nothing") + ".")
        finish_unneeded(args, game_dir, res, [g for kind, g in groups if kind == "orphan"],
                        res.get("orphan_kept", []), vroot, paths, dry_run=True)
        return 1
    turn_off = [(l, k, w) for l, k, w in turn_off if not is_master_file(l)]
    if turn_off:
        gone = {l for l, _k, _w in turn_off}
        ini = args.ini or os.path.join(game_dir, "Morrowind.ini")
        backup = None
        if any(n.lower() in gone for n in cur):
            backup = set_game_files(ini, [n for n in cur if n.lower() not in gone], "--redundant")
        rebuild = OrderedDict()
        for l, k, w in turn_off:
            off_rec[N[l]] = (N[k] if k else "", w)
            owner = merge_owner.get(l)
            if owner:
                merged = next((m for m in read_merge_record(game_dir) if m.lower() == owner), owner)
                rebuild.setdefault(merged, []).append(N[l])
                print(f"  turned off {N[l]} ({redundant_off_label(N[k], w) if k else 'its records are unused'}): it is merged into "
                      f"{merged}, which must be rebuilt without it")
            else:
                print(f"  turned off {N[l]} ({redundant_off_label(N[k], w) if k else 'its records are unused'})")
            fix_log_line(args, game_dir, f"--redundant: turned off {N[l]} ({redundant_off_label(N[k], w) if k else 'no record used'}; {w})"
                         + (f"; merged into {owner}: marked for rebuild" if owner else ""))
        if rebuild:
            mark_merge_rebuild(game_dir, rebuild)
            print(f"  Marked for rebuild ({MERGE_REBUILD_RECORD}): " + ", ".join(rebuild)
                  + " - --auto-merge (or --full) rebuilds it without the plugins turned off.")
        print((f"  Old load order saved as {backup}; listed" if backup else "  Listed") + f" in {REDUNDANT_RECORD}. "
              f"--redundant-undo NAME turns one back on.")
        if any((d, l) in res["soft"] for l in gone for d in res["dependents"].get(l, [])):
            drop_vanished_added_masters(args)          # now, so no plugin is left listing a master that's off
    write_redundant(game_dir, off_rec, both | new_both, names=N)
    for pair in new_both:
        print("  keeping both: " + " + ".join(N.get(x, x) for x in sorted(pair)) + " (not asked again)")
    done_orphans = {l for l, k, _w in turn_off if not k}
    finish_unneeded(args, game_dir, res, [e for e in orphan if e["plugin"] in done_orphans],
                    res.get("orphan_kept", []), vroot, paths)
    return 1


UNDO_ALL_STEPS = (("--restore-all", "plugins back to their originals"),
                  ("--redundant-undo", "plugins turned off as redundant back on"),
                  ("--reenable", "plugins turned off as doubled back on"),
                  ("--remove-generated", "stand-in files --fix made for missing assets taken out"),
                  ("--restore-textures", "textures --fix reduced back to full size"))
TIDY_JOURNAL = "vortex_tidy_journal.jsonl"     # vortex_tidy's record of each --apply, in the same state folder
TIDY_UNDO_MAX = 100                            # --undo takes back one --apply at a time: at most this many


def tidy_applies(game_dir):
    """How many vortex_tidy --apply runs its journal still holds (each --undo takes back the last one)."""
    try:
        with open(MP.state_path(game_dir, TIDY_JOURNAL), encoding="utf-8") as f:
            heads = [json.loads(ln) for ln in f if ln.strip().startswith('{"run"')]
    except (OSError, ValueError):
        return 0
    return len({h.get("apply") or id(h) for h in heads})


def undo_tidy(args):
    """The last --undo-all step: vortex_tidy.py --undo, once for each --apply in its journal, newest first (its
    asset repairs, Lua patches and moves). Returns (label, exit code)."""
    game_dir = os.path.dirname(os.path.abspath(args.data_dir))
    left = tidy_applies(game_dir)
    if args.dry_run or not left:
        print(f"vortex_tidy: {left} --apply run(s) to take back" + (" (--undo, newest first)" if left else ""))
        return "vortex_tidy --undo", 0
    tidy = os.path.join(os.path.dirname(os.path.abspath(__file__)), "vortex_tidy.py")
    for _ in range(TIDY_UNDO_MAX):
        rc = subprocess.run([sys.executable, tidy, "--undo"], cwd=game_dir).returncode
        now = tidy_applies(game_dir)
        if rc != 0 or now >= left or now == 0:
            break                                    # done, failed, or stuck on a file it won't put back
        left = now
    still = tidy_applies(game_dir)
    if still:
        print(f"vortex_tidy: {still} --apply run(s) not taken back (the reason is above); run "
              f"vortex_tidy.bat --undo again once it is resolved")
    return "vortex_tidy --undo", 2 if still else 0


def run_undo_all(args):
    """--undo-all: --restore-all, --redundant-undo, --reenable, --remove-generated and --restore-textures, each as
    its own run (with --yes, --dry-run and --ini passed on), then vortex_tidy's --undo for every --apply it
    journaled. Every step runs; a step with nothing to do is not a failure. Exit 2 when a step failed, else 0."""
    common = [args.data_dir] + (["--ini", args.ini] if args.ini else []) \
        + (["--yes"] if args.yes else []) + (["--dry-run"] if args.dry_run else [])
    results = []
    total = len(UNDO_ALL_STEPS) + 1
    for n, (switch, what) in enumerate(UNDO_ALL_STEPS, 1):
        print(f"\n--- undo-all {n}/{total}: {switch} ({what})")
        results.append((switch, main(common + [switch])))
    print(f"\n--- undo-all {total}/{total}: vortex_tidy --undo (its moves, Lua patches and asset repairs)")
    results.append(undo_tidy(args))
    failed = [s for s, rc in results if rc and rc >= 2]
    print(f"\nundo-all{' (dry run)' if args.dry_run else ''}: "
          + ", ".join(f"{s} {'failed' if rc and rc >= 2 else 'done'}" for s, rc in results))
    return 2 if failed else 0


def run_redundant_undo(args):
    """--redundant-undo [NAME...]: turn back on what --redundant turned off and forget its answers about it
    (with no name: all of it, and every keep-both choice). Not a choice to keep: the next --redundant decides
    again."""
    data_dir = os.path.abspath(args.data_dir)
    game_dir = os.path.dirname(data_dir)
    off_rec, both = read_redundant(game_dir)
    want = {x.lower() for x in args.redundant_undo} if args.redundant_undo else {n.lower() for n in off_rec}
    todo = [n for n in off_rec if n.lower() in want]
    forget = {p for p in both if not args.redundant_undo or p & want}   # a named plugin's answers go too
    if not todo and not forget:
        print("--redundant-undo: nothing to undo. Turned off by --redundant: " + (", ".join(off_rec) or "none"))
        return 1
    if args.dry_run:
        print("--redundant-undo would turn back on: " + (", ".join(todo) or "nothing")
              + (f"; and forget {len(forget)} keep-both choice(s)" if forget else ""))
        return 0
    if todo:
        lookup = index_dir(data_dir)
        cur = read_load_order(args) or []
        have = {c.lower() for c in cur} | merged_away(game_dir, data_dir)   # still inside a merge: stays there
        back = [lookup[n.lower()] for n in todo if n.lower() in lookup and n.lower() not in have]
        order = list(cur)
        for p in sort_vanilla(back):                # back where it loaded among the rest: by date, masters first
            name = os.path.basename(p)
            mt = os.path.getmtime(p)
            at = len(order)
            for i, c in enumerate(order):
                cp = lookup.get(c.lower())
                if cp and not c.lower().endswith(".esm") and not name.lower().endswith(".esm") \
                        and os.path.getmtime(cp) > mt:
                    at = i
                    break
            # never in the tail (XE Sky Variations, our merges, our final patches): they load after every mod
            at = min(at, OUR.tail_start(order, list(ORDER_TAIL_EXTRA) + [AUTO_MERGE_NAME]
                                        + list(read_merge_record(game_dir))))
            order.insert(at, name)
        back_low = {os.path.basename(p).lower() for p in back}
        missing = [n for n in todo if n.lower() not in lookup]
        on_already = [n for n in todo if n.lower() in lookup and n.lower() not in back_low]
        if back:
            backup = set_game_files(args.ini or os.path.join(game_dir, "Morrowind.ini"), order, "--redundant-undo")
            print(f"  Turned back on: {', '.join(os.path.basename(p) for p in back)} (old list saved as {backup}). "
                  f"--sort puts them in their place.")
        if on_already:
            print(f"  Already in the load order (or inside a merge): {', '.join(on_already)}")
        if missing:
            print(f"  Not found in Data Files, so not turned back on (still listed in {REDUNDANT_RECORD}): "
                  + ", ".join(missing))
        todo = [n for n in todo if n not in missing]
    for n in todo:
        off_rec.pop(n)
        fix_log_line(args, game_dir, f"--redundant-undo: turned {n} back on")
    pending = read_merge_rebuild(game_dir)
    if pending and todo:                     # a merge waiting to drop it no longer needs to
        low = {n.lower() for n in todo}
        pending = OrderedDict((k, [i for i in v if i.lower() not in low]) for k, v in pending.items())
        write_merge_rebuild(game_dir, OrderedDict((k, v) for k, v in pending.items() if v))
    if forget:
        print(f"  Forgot {len(forget)} keep-both choice(s).")
    write_redundant(game_dir, off_rec, both - forget)
    return 0


def unfinished_writes(data_dir):
    """Lines about the <plugin>.mwdtmp files safe_write_bytes left in Data Files: a write that failed or was cut
    off, so the plugin itself may be half written. Says which copy reads as a whole plugin; changes nothing."""
    # shortcut: Data Files' top level only, where plugins live; a walk of the whole folder on every run is too slow
    try:
        names = sorted(n for n in os.listdir(data_dir) if n.lower().endswith(".mwdtmp"))
    except OSError:
        return []

    def whole(path):
        try:
            validate_plugin_bytes(read_plugin_bytes(path))
            return True
        except (OSError, FormatError):
            return False
    lines = []
    for n in names:
        tmp = os.path.join(data_dir, n)
        plugin = tmp[:-len(".mwdtmp")]
        if not os.path.exists(plugin):
            what = "the plugin itself is missing; rename this file to it"
        elif whole(plugin):
            what = "the plugin reads whole, so this copy can be deleted (it holds a change that wasn't applied)"
        elif whole(tmp):
            what = "the plugin is damaged and this copy reads whole: rename this file over it"
        else:
            what = "neither reads as a whole plugin: restore the plugin from a backup or reinstall its mod"
        lines.append(f"WARNING: {n} is left from a write that didn't finish; {what}.")
    return lines


def release_redundant(args):
    """A plugin --redundant turned off comes back on when the plugin kept in its place (for a covered one, any of
    the plugins covering it) is gone (not in Data Files, or no longer active)."""
    if getattr(args, "plugins", None) or getattr(args, "openmw_cfg", None) or args.dry_run:
        return 0
    data_dir = os.path.abspath(args.data_dir)
    game_dir = os.path.dirname(data_dir)
    off_rec, _both = read_redundant(game_dir)
    if not off_rec:
        return 0
    lookup = index_dir(data_dir)
    active = {n.lower() for n in (read_load_order(args) or [])} | merged_away(game_dir, data_dir)
    off_low = {n.lower() for n in off_rec}

    def gone(c):
        # a kept plugin that --redundant itself turned off (it was a version of another one, say) is not gone: it is
        # still in Data Files, and what it stands in for is still there; it only comes back when its own reason lapses
        low = c.lower()
        return low not in lookup or (low not in active and low not in off_low)
    # (no kept plugin: an orphan; a covered plugin comes back when any one of its covering plugins is gone)
    lost = [(n, next(c for c in covering_names(k, w) if gone(c)))
            for n, (k, w) in off_rec.items() if k and n.lower() in lookup
            and any(gone(c) for c in covering_names(k, w))]
    if not lost:
        return 0
    print("\nPlugins --redundant turned off whose kept plugin is gone:")
    for n, k in lost:
        print(f"  {n}: turned off for {k}, which is gone; turning {n} back on")
    a2 = copy.copy(args)
    a2.redundant_undo = [n for n, _k in lost]
    a2.dry_run = False
    run_redundant_undo(a2)
    return len(lost)


def run_header(args):
    lookup = index_dir(args.data_dir)
    code = 0
    for want in args.header:
        path = lookup.get(want.lower())
        if not path:
            print(f"{want}: not found in Data Files")
            code = 1
            continue
        name = os.path.basename(path)
        with open(path, "rb") as f:
            head = f.read(DESC_OFF + DESC_LEN)
        if head[:4] != b"TES3" or head[16:20] != b"HEDR":
            print(f"{name}: not a Morrowind plugin")
            code = 1
            continue
        author = cstr(head[AUTH_OFF:AUTH_OFF + AUTH_LEN])
        desc = cstr(head[DESC_OFF:DESC_OFF + DESC_LEN])
        changes = {}
        for field, value, off, size in (("Author", args.set_author, AUTH_OFF, AUTH_LEN),
                                        ("Description", args.set_description, DESC_OFF, DESC_LEN)):
            if value is None:
                continue
            value = value.replace("\\n", "\r\n")
            new = ((author if field == "Author" else desc) + value[1:]) if value.startswith("+") else value
            raw = new.encode(ENC, MW_ERRORS)
            if len(raw) > size - 1:
                print(f"{name}: {field} is {len(raw)} bytes; only {size - 1} fit, so it was cut short")
                raw = raw[:size - 1]
            changes[off] = raw.ljust(size, b"\0")
        if not changes:
            print(f"{name}:\n  Author:      {author}\n  Description: " + desc.replace("\r\n", "\n               "))
            continue
        if not name.lower().endswith(FIXABLE_EXT):
            print(f"{name}: masters (.esm) are never changed")
            code = 1
            continue
        if args.dry_run:
            print(f"{name}: would set " + ", ".join("Author" if o == AUTH_OFF else "Description" for o in changes))
            continue
        st = os.stat(path)
        bak = backup_path(path)
        shutil.copy2(path, bak)
        with open(path, "r+b") as f:                 # in place: the header keeps its size
            for off, raw in changes.items():
                f.seek(off)
                f.write(raw)
        os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
        forget_cached(path)                          # same size and date: the read cache can't tell
        print(f"{name}: updated (backup {os.path.basename(bak)})")
    return code


# --------------------------------------------------------------------------
# Load order (mlox-style): masters first, then [Order]/[NearStart]/[NearEnd] rules; dates set to match
# --------------------------------------------------------------------------


DEFAULT_RULES = f"""; {RULES_FILE}: load order rules for mwdialog_check.py --sort
;
; The same format as mlox rules (mlox_user.txt / mlox_base.txt). Rules here win over mlox's own:
; files are read in this order, and a rule that contradicts an earlier one is skipped.
;
;   [Order]          each plugin listed loads before the next one
;   [NearStart]      these plugins load as early as their masters allow (in this order)
;   [NearEnd]        these plugins load as late as possible; the FIRST one listed loads LAST
;                    (mlox's convention, so the patch that must win goes first)
;                    In this file both are [Order] rules too, in the order they place their
;                    plugins: no need to list the same plugins again in an [Order] block.
;   [Exact]          these plugins load one right after the other, in exactly this order, with
;                    nothing in between (exact names, no wildcards). Not applied, with a note, if
;                    masters make it impossible.
;
; One plugin per line; ";" starts a comment. Names are not case-sensitive and may use
; the wildcards * and ? and mlox's <VER> (a version number). A plugin always loads after its
; masters, and every .esm before every .esp, whatever the rules say.
; Built into the sorter, so not needed here: {PATCH_NAME} loads as early as its
; masters allow; XE Sky Variations.esp (MGE XE's, when installed), the auto-merge, the
; performers patch (an earlier version's), the placeholder patch and the Multipatch load at the very end, in that
; order. Leave them out of this file: a [NearEnd] block here would also order them, the
; other way around.
; --sort keeps two sections here itself: [Context] (the patch-after-mod rules it works out,
; for reading) and the rules --cell-conflicts adds. Your own rules go below this header.
"""
BUILTIN_RULES = f"""[NearStart]
{PATCH_NAME}
"""                                              # applied after every rules file (yours win), never written to one


def compute_order(plugins, rule_sets, current_order):
    """Stable topological sort. Returns (new order, notes)."""
    names = [n for n, _p in plugins]
    low = {n.lower(): n for n in names}
    pos = {n: i for i, n in enumerate(current_order)}
    esp = {n: n.lower().endswith(FIXABLE_EXT) for n in names}
    succ = defaultdict(set)
    edge_src = {}                                # (a, b) -> what put a before b ("master" or a rule source)
    notes = {"missing_master": [], "cycles": [], "esm_after_esp": 0, "applied": 0, "rules": 0,
             "steps": {}}                        # (rule source, entry index) -> {"applied", "skipped"}

    def path_between(a, b):
        """The chain of edges by which b already follows a: [(x, y, source)], or []."""
        parent, stack = {a: None}, [a]
        while stack:
            x = stack.pop()
            if x == b:
                out = []
                while parent[x] is not None:
                    p = parent[x]
                    out.append((p, x, edge_src.get((p, x), "master")))
                    x = p
                return out[::-1]
            for y in succ[x]:
                if y not in parent:
                    parent[y] = x
                    stack.append(y)
        return []

    def reaches(a, b):
        """Is b reachable from a?"""
        stack, seen = [a], {a}
        while stack:
            x = stack.pop()
            if x == b:
                return True
            for y in succ[x]:
                if y not in seen:
                    seen.add(y)
                    stack.append(y)
        return False

    # hard: masters before the plugins using them
    for n, path in plugins:
        try:
            for m in read_header_masters(path):
                ml = m.lower()
                if ml not in low and ml.endswith(".omwaddon"):     # an OpenMW name for a plugin here as
                    for ext in (".esp", ".esm"):                    # .esp/.esm (--fix renames it in the header)
                        if ml[:-len(".omwaddon")] + ext in low:
                            ml = ml[:-len(".omwaddon")] + ext
                            break
                if ml in low:
                    succ[low[ml]].add(n)
                    edge_src[(low[ml], n)] = "master"
                else:
                    notes["missing_master"].append((n, m))
        except (OSError, FormatError):
            pass

    def expand(entry):
        rx = name_matcher(entry)
        if rx is None:
            return [low[entry.lower()]] if entry.lower() in low else []
        return [n for n in all_names if rx.match(n)]

    all_names = names
    # [Exact]: the listed plugins load one right after the other, in exactly that order. Each group is
    # sorted as a single block; names are taken literally (no wildcards).
    notes["exact"] = []                          # (source, members, problem or None)
    in_group, groups_ok = {}, []

    def reach_set(starts, edges):
        seen, stack = set(starts), list(starts)
        while stack:
            for y in edges[stack.pop()]:
                if y not in seen:
                    seen.add(y)
                    stack.append(y)
        return seen

    pred = defaultdict(set)
    for a in list(succ):
        for b in succ[a]:
            pred[b].add(a)
    for rules in rule_sets:
        for kind, entries, src in rules:
            if kind != "exact":
                continue
            members = [low[e.lower()] for e in entries if e.lower() in low]
            missing = [e for e in entries if e.lower() not in low]
            members = list(dict.fromkeys(members))
            problem = None
            if len(members) < 2:
                problem = "fewer than two of its plugins are active"
            elif any(m in in_group for m in members):
                problem = f"{next(m for m in members if m in in_group)} is already in another [Exact] group"
            elif len({esp[m] for m in members}) > 1:
                problem = "it mixes .esm and .esp files, which can't load side by side"
            else:
                idx = {m: i for i, m in enumerate(members)}
                for m in members:
                    for s in succ[m]:
                        if s in idx and idx[s] < idx[m]:
                            problem = f"{m} is a master of {s}, so it can't load after it"
                if problem is None:
                    gset = set(members)
                    down = reach_set([s for m in members for s in succ[m] if s not in gset], succ)
                    up = reach_set([p for m in members for p in pred[m] if p not in gset], pred)
                    between = (down & up) - gset
                    if between:
                        problem = (f"{sorted(between)[0]} must load between two of them (masters)")
            notes["exact"].append((src, members, problem, missing))
            if problem is None:
                for m in members:
                    in_group[m] = members[0]
                groups_ok.append(members)

    if groups_ok:                                # contract each group to its first member
        rep_of = lambda n: in_group.get(n, n)
        new_succ = defaultdict(set)
        for a in list(succ):
            for b in succ[a]:
                ra, rb = rep_of(a), rep_of(b)
                if ra != rb:
                    new_succ[ra].add(rb)
                    edge_src.setdefault((ra, rb), edge_src.get((a, b), "master"))
        succ.clear()
        succ.update(new_succ)
        members_of = {g[0]: g for g in groups_ok}
        for g in groups_ok:
            pos[g[0]] = min(pos.get(m, 0) for m in g)
        all_names = names
        names = [n for n in names if rep_of(n) == n]
    else:
        rep_of = lambda n: n
        members_of = {}
        all_names = names

    near_start, near_end = {}, {}
    for set_no, rules in enumerate(rule_sets):   # highest priority first; the first is your rules file
        for kind, entries, src in rules:
            notes["rules"] += 1
            if kind == "exact":
                continue
            egroups = [(ei, list(dict.fromkeys(rep_of(n) for n in g)))
                       for ei, g in enumerate(expand(e) for e in entries) if g]
            groups = [g for _ei, g in egroups]
            if kind == "nearstart":
                for g in groups:
                    for n in g:
                        near_start.setdefault(n, len(near_start))
            elif kind == "nearend":
                for g in groups:
                    for n in g:
                        near_end.setdefault(n, len(near_end))
            # In your rules file (the first rule set) a [NearStart] / [NearEnd] block is also an [Order] rule
            # for its own plugins, in the order it places them: [NearStart] as listed, [NearEnd] reversed (its
            # first plugin loads last). So a plugin listed there needs no second [Order] entry; contradictions
            # are skipped and reported like any [Order] step, and the plugin still goes to the start / end
            # band. mlox's own files keep mlox's meaning (a list of priorities, not an order).
            if kind in ("nearstart", "nearend") and set_no != 0:
                continue
            pairs = zip(egroups, egroups[1:])
            if kind == "nearend":
                pairs = ((b, a) for a, b in pairs)
            for (ea, a_grp), (eb, b_grp) in pairs:
                step = notes["steps"].setdefault((src, max(ea, eb)), {"applied": 0, "skipped": [], "entries": entries,
                                                                      "kind": kind})
                for a in a_grp:
                    for b in b_grp:
                        if a == b:
                            continue
                        if b in succ[a]:
                            continue                            # already so from elsewhere: changes nothing
                        if esp[a] and not esp[b]:
                            notes["esm_after_esp"] += 1       # an .esp can never load before an .esm
                            step["skipped"].append((a, b, "esm"))
                            continue
                        if reaches(b, a):
                            notes["cycles"].append((a, b, src))
                            step["skipped"].append((a, b, path_between(b, a)))
                            continue
                        succ[a].add(b)
                        edge_src[(a, b)] = src
                        step["applied"] += 1
                        notes["applied"] += 1

    indeg = Counter()
    for a in list(succ):
        for b in succ[a]:
            indeg[b] += 1
    import heapq

    def key(n):
        band = 0 if n in near_start else 2 if n in near_end else 1
        # mlox: in [NearStart] the first listed loads first; in [NearEnd] the first listed loads LAST
        rank = near_start.get(n, 0) if band == 0 else -near_end.get(n, 0) if band == 2 else pos.get(n, 0)
        return (esp[n], band, rank, n.lower())

    ready = [(key(n), n) for n in names if indeg[n] == 0]
    heapq.heapify(ready)
    order = []
    while ready:
        _k, n = heapq.heappop(ready)
        order.append(n)
        for b in succ[n]:
            indeg[b] -= 1
            if indeg[b] == 0:
                heapq.heappush(ready, (key(b), b))
    if len(order) != len(names):                 # a cycle among masters themselves: keep the rest as is
        left = [n for n in current_order if n not in set(order) and rep_of(n) == n]
        order += left
        notes["cycles"].append(("(masters)", ", ".join(left[:3]), "plugin headers"))
    order = [m for n in order for m in members_of.get(n, [n])]

    def outside_groups(i):
        """An insertion point that doesn't split an [Exact] group: inside one, move to its start."""
        for g in groups_ok:
            if g[0] in order and g[-1] in order:
                s = order.index(g[0])
                if s < i < s + len(g):
                    return s
        return i

    # Hard rule: the ESM fixes patch is always the first .esp (it only patches masters, and the
    # objects it defines early must exist before any .esp loads).
    pin = low.get(PATCH_NAME.lower())
    if pin in order:
        try:
            ok = all(m.lower().endswith(".esm") for m in read_header_masters(dict(plugins)[pin]))
        except (OSError, FormatError):
            ok = True
        if ok:
            order.remove(pin)
            first_esp = next((i for i, n in enumerate(order) if esp.get(n, n.lower().endswith(".esp"))), len(order))
            order.insert(outside_groups(first_esp), pin)
        else:
            notes.setdefault("pin_failed", True)
    # Hard rule: plugins in the conflict blacklist always lose: each loads as early as its masters allow
    # (an .esm among the .esm files, an .esp right after them / the ESM fixes patch)
    try:
        black = read_conflict_blacklist(os.path.dirname(os.path.dirname(os.path.abspath(plugins[0][1]))))
    except (IndexError, OSError):
        black = []
    if black:
        paths_ = dict(plugins)
        for n in [x for x in order if conflict_blacklisted(x, black)]:
            try:
                ms = {m.lower() for m in read_header_masters(paths_[n])}
            except (OSError, FormatError, KeyError):
                continue
            order.remove(n)
            is_esp = esp.get(n, n.lower().endswith(".esp"))
            at = 0
            for i, x in enumerate(order):
                if x.lower() in ms or (is_esp and (not esp.get(x, x.lower().endswith(".esp")) or x == pin)):
                    at = i + 1                       # after every master (and, for an .esp, every .esm)
            order.insert(outside_groups(at), n)
            notes.setdefault("always_lose", []).append(n)
    # Hard rule: this tool's end patches load last, whatever the rules say: the auto-merge, the performers
    # patch (an earlier version's, until --fix sets it aside: its deletions then win over every other plugin's
    # edits of those inns), the placeholder patch,
    # then the Multipatch (which must see, and win over, every plugin). One that is in an [Exact] group
    # takes its whole group with it.
    tail = []
    # every auto-merge (the default one and any made with --merge-name), in the order they were made: each
    # was checked against a load order with it at the end
    try:
        merges = list(read_merge_record(os.path.dirname(os.path.dirname(os.path.abspath(plugins[0][1])))))
    except (IndexError, OSError):
        merges = []
    if AUTO_MERGE_NAME not in merges:
        merges.insert(0, AUTO_MERGE_NAME)
    for want in list(ORDER_TAIL_EXTRA) + merges + list(OUR.TAIL_ORDER):
        n = low.get(want.lower())
        if n not in order or n in tail:
            continue
        grp = next((g for g in groups_ok if n in g), [n])
        tail += [m for m in grp if m in order and m not in tail]
    if tail:
        order = [n for n in order if n not in tail] + tail
    for g in groups_ok:                          # last check: every applied group is still one block
        idx = [order.index(m) for m in g if m in order]
        if idx != list(range(idx[0], idx[0] + len(idx))) if idx else False:
            notes.setdefault("exact_split", []).append(g)
    return order, notes


CONTENT_SKIP_TAGS = {"TES3", "DIAL", "CELL", "LAND", "PGRD", "GMST", "SKIL", "MGEF"}
SEAM_INVISIBLE = 8                       # game units: one VHGT height step
LINK_WHY = "links:"                      # an order rule from an NPC's class/race/faction/spell (not a patch)
LINK_TAGS = {"CLAS": "class", "RACE": "race", "FACT": "faction", "SPEL": "spell"}
NPC_LINK_SUBS = {"CNAM": "CLAS", "RNAM": "RACE", "ANAM": "FACT", "NPCS": "SPEL"}


def drop_vanished_added_masters(args):
    """A master a sort added (a promoted content rule) whose plugin is gone from Data Files or from the load
    order: taken back out of the patch's header, so the patch still loads (it never needed that master
    for its records). Runs first thing, before anything checks for missing masters."""
    data_dir = os.path.abspath(args.data_dir)
    game_dir = os.path.dirname(data_dir)
    rec = read_added_masters(game_dir)
    if not rec:
        return
    present = {fn.lower(): os.path.join(data_dir, fn) for fn in os.listdir(data_dir)}
    active = {n.lower() for n in (read_load_order(args) or [])}
    changed = False
    for patch, mods in list(rec.items()):
        ppath = present.get(patch.lower())
        if not ppath:
            continue                                  # the patch itself is gone: nothing to fix
        for mod in list(mods or {}):
            gone = mod.lower() not in present
            off = bool(active) and mod.lower() not in active and patch.lower() in active
            if not (gone or off):
                continue
            try:
                bak = remove_master(ppath, mod)
                del mods[mod]
                changed = True
                why = "is no longer in Data Files" if gone else "is no longer in the load order"
                print(f"  {patch}: master {mod} (added by a sort from a content rule) taken out again: {mod} {why}"
                      + (f" (backup {os.path.basename(bak)})" if bak else ""))
                try:
                    with MT.open_log(MP.state_path(game_dir, getattr(args, "fix_log", "") or "mwdialog_fixes.log"), "a",
                              encoding="utf-8") as lf:
                        lf.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {patch}: added master {mod} removed ({why})\n")
                except OSError:
                    pass
            except (OSError, FormatError) as e:
                print(f"  {patch}: could not take out master {mod} ({e})")
    if changed:
        write_added_masters(game_dir, rec)


def ordering_rules(rules):
    """Each rule that orders plugins, as its lower-case names in load order: [Order] and [Exact] as
    listed, [NearStart] as listed, [NearEnd] reversed (its first plugin loads last)."""
    out = []
    for kind, ents, _src in rules:
        if kind in ("order", "exact", "nearstart", "nearend"):
            names = [e.lower() for e in ents]
            out.append(names[::-1] if kind == "nearend" else names)
    return out


def rule_puts_before(rules, first, second):
    """True when an order rule (of `rules`) puts `first` before `second` (wildcards allowed). [NearStart]
    blocks count in listed order, [NearEnd] blocks reversed (their first plugin loads last)."""
    import fnmatch as _fn
    a, b = first.lower(), second.lower()
    for kind, names, _src in rules:
        if kind not in ("order", "nearstart", "nearend"):    # [Near*] blocks are [Order] rules too
            continue
        ia = next((i for i, n in enumerate(names) if _fn.fnmatch(a, str(n).lower())), None)
        ib = next((i for i, n in enumerate(names) if _fn.fnmatch(b, str(n).lower())), None)
        if ia is not None and ib is not None and ia != ib and (ia > ib if kind == "nearend" else ia < ib):
            return True
    return False


def content_rules(plugins):
    """Patches load after the mod they patch, judged by content: when most of the records an .esp
    changes (leaving out anything a master .esm defines) are records another, much bigger .esp adds,
    the smaller one is a patch for the bigger one and must load after it. Also (LINK_WHY): a plugin whose NPCs
    use a class, race, faction or spell that only one other, non-master plugin defines loads after that plugin.
    Returns rules in the [Order] form: [("order", [mod, patch], why)]."""
    owners = defaultdict(list)                 # record id -> [plugin index]
    defined, deleted, used = defaultdict(set), set(), defaultdict(set)

    def note_links(n, tag, flags, body):
        if tag in LINK_TAGS:
            rid = (tag, cstr(first_sub(body, b"NAME") or b"").lower())
            if has_sub(body, b"DELE") or flags & 0x20:
                deleted.add(rid)
            else:
                defined[rid].add(n)
        elif tag == "NPC_":
            for sub, sdata in iter_subs(body):
                target = NPC_LINK_SUBS.get(sub) and cstr(sdata).lower()
                if target:
                    used[n].add((NPC_LINK_SUBS[sub], target))
    counts = []
    ours = OUR.generated_lower(
        read_merge_record(os.path.dirname(os.path.dirname(os.path.abspath(plugins[0][1]))))) if plugins else set()
    esps = [(n, p) for n, p in plugins if n.lower().endswith(".esp") and n.lower() not in ours]
    # Records a master (.esm) defines are overridden by many unrelated mods (two NPC replacers both
    # change vanilla NPCs); only records an .esp itself adds say "this one patches that one".
    esm_ids = set()
    for n, p in plugins:
        if n.lower().endswith(".esm"):
            try:
                data = read_plugin_bytes(p)
                for off, tag, flags, body in iter_records(data):
                    note_links(n, tag, flags, body)
                    if tag not in CONTENT_SKIP_TAGS:
                        rid = record_id(tag, body)
                        if rid is not None:
                            esm_ids.add(rid)
            except (OSError, FormatError):
                pass
    for i, (n, p) in enumerate(esps):
        ids = set()
        try:
            data = read_plugin_bytes(p)
            for off, tag, flags, body in iter_records(data):
                note_links(n, tag, flags, body)
                if tag in CONTENT_SKIP_TAGS:
                    continue
                rid = record_id(tag, body)
                if rid is not None and rid not in esm_ids:
                    ids.add(rid)
        except (OSError, FormatError):
            pass
        counts.append(len(ids))
        for rid in ids:
            owners[rid].append(i)
    shared = Counter()
    for rid, who in owners.items():
        if 1 < len(who) <= 6:                  # records many plugins touch say nothing about pairs
            for a in who:
                for b in who:
                    if a != b:
                        shared[(a, b)] += 1
    rules = []
    masters = {}
    for a_b, k in shared.items():
        x, y = a_b                            # x shares k records with y
        if counts[x] and k >= max(1, 0.5 * counts[x]) and k < 0.5 * counts[y] and counts[y] > 2 * counts[x]:
            xn, yn = esps[x][0], esps[y][0]
            if xn not in masters:
                try:
                    masters[xn] = {m.lower() for m in read_header_masters(esps[x][1])}
                except (OSError, FormatError):
                    masters[xn] = set()
            if yn.lower() in masters[xn]:
                continue                       # already a master: the hard rule covers it
            rules.append(("order", [yn, xn], f"content: {k} of {xn}'s {counts[x]} records are {yn}'s"))
    paths = dict(plugins)
    links = {}
    for n in used:
        try:
            ms = {m.lower() for m in read_header_masters(paths[n])}
        except (OSError, FormatError, KeyError):
            ms = set()
        for rid in sorted(used[n]):
            who = defined.get(rid, set())
            if rid in deleted or n in who or len(who) != 1:
                continue                       # deleted, its own, or several sources: nothing to order by
            d = next(iter(who))
            if d.lower() not in ms:
                links.setdefault((d, n), f"{LINK_WHY} its NPCs use {LINK_TAGS[rid[0]]} '{rid[1]}', which only {d} defines")
    rules += [("order", [d, n], why) for (d, n), why in links.items()]
    return rules


CONTEXT_BEGIN = "[Context]"
CONTEXT_END = "; ---- end of [Context] ----"


def write_context_rules(rules_path, crules, skipped):
    """Put the content rules --sort found at the top of the rules file as a [Context] section.
    Every line is a comment, so the section is only for reading; it is rewritten on every --sort."""
    import datetime
    try:
        with open(rules_path, "r", encoding="cp1252", errors="replace") as f:
            text = f.read()
    except OSError:
        return False
    lines = text.splitlines()
    if lines and lines[0].strip().lower() == CONTEXT_BEGIN.lower():   # drop the old section
        end = next((i for i, l in enumerate(lines) if l.strip() == CONTEXT_END), None)
        if end is not None:
            lines = lines[end + 1:]
            while lines and not lines[0].strip():
                lines = lines[1:]
    by_patch = defaultdict(list)
    for _kind, (mod, patch), why in crules:
        by_patch[patch].append((mod, why))
    block = [CONTEXT_BEGIN,
             f"; Written by --sort on {datetime.datetime.now():%Y-%m-%d %H:%M}. For reading only: every line here is",
             "; a comment, and --sort rewrites this section each time. Edit the rules below it instead.",
             ";",
             "; These are the patch-after-mod rules --sort works out from what the plugins change: when most of",
             "; the records a small .esp changes are records a much bigger .esp adds (not counting anything an",
             "; .esm defines), the small one is a patch for the big one and loads after it. A plugin whose",
             "; dialogue filters on a cell only another .esp names loads after that .esp (and before a plugin",
             "; that then blanks or renames the cell), or the game says \"Cell '...' not found\". A plugin whose",
             "; NPCs use a class, race, faction or spell only one other plugin defines loads after that plugin.",
             "; They rank below the rules in this file and above mlox's. To override one, add an [Order] rule",
             "; below; to turn them all off, use --no-content-order.",
             ";",
             f"; {len(crules)} rule(s) found" + (f", {len(skipped)} skipped because an earlier rule or a master says otherwise"
                                                 if skipped else "") + ":",
             ";"]
    for patch in sorted(by_patch, key=str.lower):
        for mod, why in sorted(by_patch[patch], key=lambda t: t[0].lower()):
            mark = "   (SKIPPED)" if (mod.lower(), patch.lower()) in skipped else ""
            block.append(f";   {mod}")
            if why.startswith((CELL_WHY, LINK_WHY)):
                block.append(f";     -> {patch}   [{why.split(':', 1)[1].strip()}]{mark}")
                continue
            n = why.split(":", 1)[1].strip().split(" ", 1)[0] if ":" in why else "?"
            total = re.search(r"'s (\d+) records", why)
            block.append(f";     -> {patch}   [{n} of its {total.group(1) if total else '?'} records are the mod's]{mark}")
    if not crules:
        block.append(";   (none)")
    block += [CONTEXT_END, ""]
    new = "\r\n".join(block + lines) + "\r\n"
    if new.replace("\r\n", "\n").split("\n", 2)[2:] == text.replace("\r\n", "\n").split("\n", 2)[2:]:
        return False                            # same rules (only the date line would change)
    with atomic_open(rules_path, encoding="cp1252", errors="replace", newline="") as f:
        f.write(new)
    return True


def sync_ini_order(args, order):
    """Morrowind loads by file date; the [Game Files] list order is only cosmetic. Rewrite it to match
    the load order --sort set, so the ini reads the way the game loads (same plugins, new order)."""
    if getattr(args, "plugins", None) or getattr(args, "openmw_cfg", None) or args.dry_run:
        return
    ini = default_ini(args)
    cur = read_load_order(args)
    if cur is None:
        return
    if [n.lower() for n in cur] == [n.lower() for n in order]:
        return
    if sorted(n.lower() for n in cur) != sorted(n.lower() for n in order):
        return                                   # different plugins: leave that to --add-all-esp
    by_low = {n.lower(): n for n in cur}         # keep the spelling the ini uses
    backup = set_game_files(ini, [by_low[n.lower()] for n in order], "")
    print(f"  {LOAD_ORDER_FILE} rewritten in the new load order (old list saved as {backup}).")


def sort_rule_sources(args, plugins, quiet=False):
    """The rule sets --sort uses, highest priority first: your rules file, the content rules, then
    mlox_user.txt and mlox_base.txt. Returns (rule_sets, {file basename: path})."""
    game_dir = os.path.dirname(os.path.abspath(args.data_dir))
    sources = rules_sources(args, game_dir)
    rules_path = sources[0]
    if getattr(args, "no_mlox_rules", False):
        sources = sources[:1]
    rule_sets, files = [], {}
    for s in sources:
        if os.path.exists(s):
            rule_sets.append(parse_rules(s)[0])
            files[os.path.basename(s)] = s
        elif s == rules_path:
            rule_sets.append(parse_rules(s, DEFAULT_RULES)[0])
        else:
            rule_sets.append([])
    if not getattr(args, "no_content_order", False):
        if not quiet:
            print("  Reading plugins to find patches that must follow the mods they change...", file=sys.stderr)
        rule_sets.insert(1, content_rules(plugins))
    rule_sets.append(parse_rules("built-in", BUILTIN_RULES)[0])
    return rule_sets, files


def describe_edge(x, y, why):
    if why == "master":
        return f"{y} has {x} as a master"
    if str(why).startswith("content:"):
        return f"context: {y} patches {x} ({why[8:].strip()})"
    if str(why).startswith(LINK_WHY):
        return f"context: {y} uses {x} ({why[len(LINK_WHY):].strip()})"
    f = str(why)
    if f.lower().startswith(RULES_FILE.lower()):
        return f"your rule at {f} ({x} before {y})"
    return f"mlox rule at {f} ({x} before {y})"


def run_update_rules(args):
    """--update-rules: remove the mlox rules the sort skips because something stronger says otherwise
    (a master, [Exact], your own rules file, a context rule, an earlier mlox rule) or because they put
    an .esp before an .esm. Only the contradicting step of an [Order] rule goes; the rest of the rule
    stays. Your own rules file is never edited: its contradictions are listed to fix by hand."""
    print("\n" + "=" * 70 + "\nUPDATE RULES\n" + "=" * 70)
    report = Report()
    plugins = resolve(args, report)[0]
    if not plugins:
        print("No plugins found.")
        return 2
    rule_sets, files = sort_rule_sources(args, plugins)
    _order, notes = compute_order(plugins, rule_sets, [n for n, _p in plugins])
    cuts = defaultdict(lambda: defaultdict(list))        # file -> tag line -> [(entry index, reasons)]
    by_hand, partial = [], []
    for (src, eb), st in notes["steps"].items():
        if not st["skipped"]:
            continue
        fname, _, line = str(src).rpartition(":")
        reasons = []
        for a, b, why in st["skipped"]:
            if why == "esm":
                reasons.append(f"{a} before {b}: puts an .esp before an .esm, which the game never does")
            else:
                if len(why) <= 3:
                    chain = "; ".join(describe_edge(x, y, w) for x, y, w in why) or "an earlier rule"
                else:                                    # long chains: where it starts and which rules make it
                    srcs = list(dict.fromkeys("masters" if w == "master" else "context rules"
                                              if str(w).startswith("content:") else str(w) for _x, _y, w in why))
                    chain = (f"a chain of {len(why)} rules putting {b} before {a} "
                             f"({why[0][0]} > ... > {why[-1][1]}), from {', '.join(srcs)}")
                reasons.append(f"{a} before {b}: contradicts {chain}")
        if fname.lower() == RULES_FILE.lower():
            by_hand.append((src, reasons))              # your file, including its [NearStart]/[NearEnd]
        elif st["applied"]:
            partial.append((src, st["entries"][eb], reasons))
        elif fname in files and line.isdigit():
            cuts[fname][int(line)].append((eb, st["entries"], reasons))
    if not cuts and not by_hand and not partial:
        print("  No rule is contradicted: nothing to remove.")
        return 0
    for fname in sorted(cuts):
        print(f"\n  {fname}: {sum(len(v) for v in cuts[fname].values())} contradicting step(s) to remove")
        for tag_line in sorted(cuts[fname]):
            for eb, entries, reasons in cuts[fname][tag_line]:
                prev = next((entries[i] for i in range(eb - 1, -1, -1)), "?")
                print(f"    line {tag_line}: [Order] ... {prev}  >  {entries[eb]} ...")
                for r in reasons[:3]:
                    print(f"        {r}")
                if len(reasons) > 3:
                    print(f"        ... and {len(reasons) - 3} more pair(s)")
    if partial:
        print(f"\n  Left alone ({len(partial)}): wildcard steps that partly apply; removing them would change the order")
        for src, entry, reasons in partial[:10]:
            print(f"    {src} at '{entry}': {reasons[0]}")
    if by_hand:
        print(f"\n  Your own {RULES_FILE} contradicts itself or a master ({len(by_hand)}); not edited, fix by hand:")
        for src, reasons in by_hand:
            print(f"    {src}: {reasons[0]}")
    if args.dry_run:
        print("\n  Dry run: no rule files changed.")
        return 0
    if not cuts:
        return 0
    stamp = time.strftime("%Y%m%d-%H%M%S")
    for fname, rules in cuts.items():
        path = files[fname]
        raw = open(path, "rb").read()
        lines = raw.decode("latin-1").splitlines(keepends=True)
        nl = "\r\n" if raw.count(b"\r\n") * 2 > raw.count(b"\n") else "\n"
        for tag_line in sorted(rules, reverse=True):     # bottom up: insertions don't shift earlier rules
            idxs = rule_entry_lines(lines, tag_line)
            cut_at = {eb for eb, _e, _r in rules[tag_line]}
            segs, cur = [], []
            for k, li in enumerate(idxs):
                if k in cut_at and cur:
                    segs.append(cur)
                    cur = []
                cur.append(li)
            segs.append(cur)
            why = "; ".join(r for _eb, _e, rs in rules[tag_line] for r in rs[:1])
            for si in range(len(segs) - 1, -1, -1):
                seg = segs[si]
                if len(seg) < 2:                         # one plugin alone orders nothing
                    lines[seg[0]] = "; " + lines[seg[0]]
                elif si > 0:
                    lines.insert(seg[0], "[Order]" + nl)
            if all(len(s) < 2 for s in segs):
                lines[tag_line - 1] = "; " + lines[tag_line - 1]
            lines.insert(tag_line - 1, f";; mwdialog_check --update-rules {stamp}: {why}"[:400] + nl)
        backup = stamped_backup(path)
        with open(backup, "wb") as f:
            f.write(raw)
        safe_write_bytes(path, "".join(lines).encode("latin-1"))
        print(f"\n  {fname}: {sum(len(v) for v in rules.values())} step(s) removed (old file saved as {os.path.basename(backup)}).")
    print("  The sort's result is unchanged: these rules were already being skipped.")
    return 0


def run_sort(args, plugins):
    """--sort: compute the load order and set file dates to match (one day apart from 2000-01-01)."""
    print("\n" + "=" * 70 + "\nLOAD ORDER\n" + "=" * 70)
    set_title("mwdialog_check - sort")
    game_dir = os.path.dirname(os.path.abspath(args.data_dir))
    rules_path = MP.state_path(game_dir, RULES_FILE)
    if not os.path.exists(rules_path) and not args.dry_run:
        with atomic_open(rules_path, encoding="cp1252", newline="\r\n") as f:
            f.write(DEFAULT_RULES)
        print(f"  Created {RULES_FILE}: no rules yet; its header says how to add your own.")
    sources = rules_sources(args, game_dir)
    if args.no_mlox_rules:
        sources = sources[:1]
    rule_sets, ignored = [], Counter()
    BAD_RULE_ENTRIES.clear()
    for src in sources:
        if os.path.exists(src):
            rules, ign = parse_rules(src)
        elif src == rules_path:                  # dry run before the file exists: use the defaults
            rules, ign = parse_rules(src, DEFAULT_RULES)
        else:
            rules, ign = [], Counter()
        if rules or ign:
            print(f"  {os.path.relpath(src, game_dir)}: {len(rules)} order rule(s)"
                  + (f", {sum(ign.values())} other rule(s) ignored" if ign else ""))
        rule_sets.append(rules)
        ignored += ign
    rule_sets.append(parse_rules("built-in", BUILTIN_RULES)[0])
    mine = [b for b in BAD_RULE_ENTRIES if os.path.normcase(b[0]) == os.path.normcase(rules_path)]
    for src, no, entry in BAD_RULE_ENTRIES:
        if (src, no, entry) not in mine:
            print(f"  WARN {os.path.relpath(src, game_dir)} line {no}: '{entry}' isn't a plugin (.esp/.esm); "
                  f"left out of that rule")
    if mine:
        print(f"\n  ERROR {RULES_FILE}: {len(mine)} rule entr{'y is' if len(mine) == 1 else 'ies are'} not a plugin "
              f"(every entry must be an .esp or .esm name, or a wildcard ending in * that can match one):")
        for _src, no, entry in mine:
            print(f"    line {no}: {entry}")
        print(f"  Fix {RULES_FILE} and sort again; nothing was changed.")
        return 2
    added_rec = read_added_masters(game_dir)
    if added_rec and not args.dry_run:
        # a master this tool added, and your own rule now wants the patch BEFORE that mod: take it out again
        paths0 = dict(plugins)
        for patch, mods in list(added_rec.items()):
            for mod in list(mods):
                if patch in paths0 and rule_puts_before(rule_sets[0], patch, mod):
                    try:
                        bak = remove_master(paths0[patch], mod)
                        del mods[mod]
                        print(f"  {patch}: master {mod} (added by an earlier sort) taken out again, because "
                              f"{RULES_FILE} puts {patch} first" + (f" (backup {os.path.basename(bak)})" if bak else ""))
                    except (OSError, FormatError) as e:
                        print(f"  {patch}: could not take out master {mod} ({e}); your rule can't apply")
        write_added_masters(game_dir, added_rec)
    if not args.no_content_order:
        print("  Reading plugins to find patches that must follow the mods they change...", file=sys.stderr)
        crules = content_rules(plugins)
        ours = OUR.generated_lower(read_merge_record(os.path.dirname(os.path.abspath(args.data_dir))))
        frules = cell_filter_rules(plugins, ours)
        crules += frules
        rule_sets.insert(1, crules)            # after your rules file, before mlox's
        nlinks = sum(1 for r in crules if r[2].startswith(LINK_WHY))
        print(f"  content: {len(crules) - len(frules) - nlinks} patch-after-mod rule(s) found from what the plugins "
              f"change, {len(frules)} from the cells their dialogue filters on, {nlinks} from what their NPCs use")
    current = [n for n, _p in plugins]
    order, notes = compute_order(plugins, rule_sets, current)
    if not args.no_content_order and not args.dry_run and os.path.exists(rules_path):
        skipped = {(a.lower(), b.lower()) for a, b, s in notes["cycles"]
                   if str(s).startswith(("content:", CELL_WHY, LINK_WHY))}
        if write_context_rules(rules_path, crules, skipped):
            print(f"  Listed the {len(crules)} content rule(s) in a [Context] section at the top of {RULES_FILE}.")
    if not args.no_content_order and not getattr(args, "no_add_masters", False):
        # A patch that changes another mod's records without listing it as a master: make it a real master
        # (then the order is a hard rule and the [Context] line goes away on the next sort). .esp only.
        paths_ = dict(plugins)
        pos_ = {n.lower(): i for i, n in enumerate(order)}
        skipped = {(a.lower(), b.lower()) for a, b, s in notes["cycles"] if str(s).startswith("content:")}
        merged = {k.lower() for k in read_merge_record(os.path.dirname(os.path.abspath(args.data_dir)))}
        added = []
        for _k, (mod, patch), why in crules:
            if why.startswith((CELL_WHY, LINK_WHY)):
                continue                         # an order need, not records of that mod: no master
            if (mod.lower(), patch.lower()) in skipped or not patch.lower().endswith(FIXABLE_EXT) \
                    or is_our_patch(patch) or patch.lower() in merged or patch.lower() in NOT_A_MOD \
                    or pos_.get(mod.lower(), 10 ** 9) > pos_.get(patch.lower(), -1):
                continue
            if rule_puts_before(rule_sets[0], patch, mod):
                continue                         # your rules want the patch first: no master
            if args.dry_run:
                added.append((patch, mod, None, why))
                continue
            try:
                arch = backup_asset_original(os.path.abspath(args.data_dir), patch, plugin=patch, feature="plugin repairs",
                                             track_new=False)
                bak = add_master(paths_[patch], mod, paths_[mod])
            except (OSError, FormatError, KeyError) as e:
                print(f"  {patch}: could not add master {mod} ({e})")
                continue
            if bak:
                added.append((patch, mod, bak, why))
                added_rec.setdefault(patch, {})[mod] = (time.strftime("%Y-%m-%d %H:%M:%S") + f"; original: {arch}"
                                                        + f"; why: {why}")
        if added:
            print(f"\n  {len(added)} patch(es) now list the mod they change as a master"
                  + (" (dry run: not written)" if args.dry_run else "") + ":")
            for patch, mod, bak, why in added[:15]:
                print(f"    {patch}  +master  {mod}   ({why})")
            if len(added) > 15:
                print(f"    ... and {len(added) - 15} more")
            if not args.dry_run:
                write_added_masters(os.path.dirname(os.path.abspath(args.data_dir)), added_rec)
                with MT.open_log(args.fix_log, "a", encoding="utf-8") as lf:
                    for patch, mod, bak, why in added:
                        lf.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {patch}: added master {mod} ({why}); "
                                 f"backup {os.path.basename(bak)}\n")

    for n, m in notes["missing_master"]:
        print(f"  WARNING: {n} needs master '{m}', which is not active")
    for src, members, problem, missing in notes.get("exact", []):
        if problem:
            print(f"  [Exact] at {src} NOT applied: {problem}")
        else:
            print(f"  [Exact] at {src}: {len(members)} plugins kept together in that order")
    for g in notes.get("exact_split", []):
        print(f"  WARNING: [Exact] group starting {g[0]} came apart; please report this (the rest of the sort is fine)")
        if missing:
            print(f"      not active (left out of the group): {', '.join(missing)}")
    if notes["cycles"]:
        print(f"  {len(notes['cycles'])} rule(s) skipped because they contradict an earlier rule or a master:")
        for a, b, src in notes["cycles"][:10]:
            print(f"    {a}  before  {b}   ({src})")
        if len(notes["cycles"]) > 10:
            print(f"    ... and {len(notes['cycles']) - 10} more")
    if notes.get("always_lose"):
        print(f"  {len(notes['always_lose'])} plugin(s) from {CONFLICT_BLACKLIST_FILE} load as early as their masters "
              f"allow (they always lose): " + ", ".join(notes["always_lose"]))
    if notes["esm_after_esp"]:
        print(f"  {notes['esm_after_esp']} rule(s) skipped: they put an .esp before an .esm, which the game never does")

    paths = dict(plugins)
    want = {n: DATE_BASE + 86400 * i for i, n in enumerate(order)}
    changes = [(n, paths[n]) for n in order if int(os.path.getmtime(paths[n])) != want[n]]
    moved = [(current.index(n), i, n) for i, n in enumerate(order) if current.index(n) != i]
    print(f"\n  {len(order)} active plugins; {len(moved)} change position, {len(changes)} need a new date")
    for line in plugin_limit_notes(len(order)):
        print("  " + line)
    shown = [(a, b, n) for a, b, n in moved if abs(a - b) > 1 or len(moved) <= 40]
    for a, b, n in shown[:60]:
        print(f"    {a + 1:>4} -> {b + 1:<4} {n}")
    if len(shown) > 60:
        print(f"    ... and {len(shown) - 60} more")
    if not changes:
        print("  Load order already matches; nothing to change.")
        if not args.dry_run:
            write_sort_snapshot(game_dir, args.data_dir, order)
        sync_ini_order(args, order)
        return
    if args.dry_run:
        print("Dry run: no dates were changed.")
        return
    if not args.yes:
        if not sys.stdin.isatty() or input(f"\nSet new dates on {len(changes)} plugin(s)? The old dates are "
                                           f"saved for --restore-dates. [y/N] ").strip().lower() not in ("y", "yes"):
            print("No dates changed.")
            return
    import datetime
    undo = dates_undo_path(game_dir)
    with open(undo, "a", encoding="utf-8") as f:
        f.write(f"==== {datetime.datetime.now():%Y-%m-%d %H:%M:%S}\n")
        for n, p in changes:
            st = os.stat(p)
            f.write(f"{n}\t{st.st_atime_ns}\t{st.st_mtime_ns}\n")
    failed = []
    for n, p in changes:
        try:
            os.utime(p, (want[n], want[n]))     # hard links share the date, so Vortex's copy follows
        except OSError as e:                    # locked (the game is running) or read-only: keep going
            failed.append(f"{n} ({e.strerror or e})")
    print(f"  Dates set on {len(changes) - len(failed)} plugin(s). Old dates saved in {DATES_UNDO_FILE} "
          f"(undo with --restore-dates).")
    if failed:
        print(f"  ERROR: {len(failed)} plugin(s) could not be re-dated, so the order is only partly applied; "
              f"close the game (or clear read-only) and sort again, or undo with --restore-dates:")
        for x in failed:
            print(f"    {x}")
    write_sort_snapshot(game_dir, args.data_dir, order)      # what --play compares the mods with (mod updates)
    sync_ini_order(args, order)
    # only a different order calls for --fix and --multipatch again; new dates on the same order don't, nor does an
    # order that only swaps plugins with nothing (or only identical copies) in common: the same versions win
    args.sort_changed = bool(moved)
    # the follow-up (--fix --multipatch) runs only for a standalone --sort: --full's sorts and --auto-merge's
    # internal sort carry --no-follow-up. Say "--fix and --multipatch run" only when it will.
    follow_up = not getattr(args, "no_follow_fix", False)
    if follow_up:
        runs = ", so --fix and --multipatch run"
    elif IN_FULL:
        runs = "; --fix and the Multipatch run once, at the end of --full"
    else:
        runs = ""
    if not moved:
        print("  The order itself is the same (only dates changed)"
              + (", so --fix and --multipatch aren't needed." if follow_up else "."))
    else:
        found = SORTCHECK.clashes(current, order, paths)
        if found is None:
            print("  A plugin that moved couldn't be read" + (runs + " to be safe." if follow_up else runs + "."))
        elif not found:
            args.sort_changed = False
            print("  No two plugins that change the same thing swapped places: the same versions win"
                  + (", so --fix and --multipatch aren't needed." if follow_up else "."))
        else:
            print(f"  {len(found)} pair(s) of plugins that change the same thing swapped places" + runs + ":")
            for a, b, keys in found[:10]:
                print(f"    {b} now before {a}: {SORTCHECK.describe(keys)}")
            if len(found) > 10:
                print(f"    ... and {len(found) - 10} more")


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------

def full_reset_held(args, game_dir, rec, lookup):
    """The plugins --cell-conflicts turned off that --full's reset leaves off: your answers are replayed
    (--use-answers), a remembered answer turned this one off, and the plugin it lost to is in Data Files and stays
    off the list being turned back on. The replay would turn it off again; turning it on first only changed the
    load order, which made --cell-conflicts scan every plugin a second time."""
    if not getattr(args, "use_answers", False):
        return []
    off = {(e.get("plugin") or "").lower() for e in read_conflict_answers(game_dir).values()
           if isinstance(e, dict) and e.get("do") == "off"}
    names = {n.lower() for n in rec}
    held = []
    for n, why in rec.items():
        mt = WINNER_RE.search(why or "")
        if not (why or "").startswith("turned off by --cell-conflicts") or not mt or n.lower() not in off:
            continue
        w = mt.group("w").strip().lower()
        if w in lookup and w not in names:
            held.append(n)
    return held


def full_reset(args, game_dir):
    """--full starts from scratch: undo what earlier runs decided, so this run decides it all again.
    (Restored .bak copies are not part of it: plugins --fix repaired stay repaired.)
      - plugins turned off (doubled by --fix, or by --cell-conflicts) are turned back on
      - the [Order] rules --cell-conflicts added are taken out of the rules file
      - the stand-in files the asset check made are removed (the asset check makes what's still needed)
      - plugins the load order lists that aren't in Data Files are taken out: --full works on the files there now
    (Our generated patches need nothing: --fix and --multipatch always rebuild them from scratch.)
    The auto-merge is undone as the step before this one."""
    rec = read_disabled(game_dir)
    rules_path = MP.state_path(game_dir, RULES_FILE)
    text = open(rules_path, encoding="cp1252", errors="replace").read() if os.path.exists(rules_path) else ""
    own_text, earlier = split_conflict_rules(text)
    gen_path = MP.state_path(game_dir, GENERATED_RECORD)
    def has_gen_lines():
        with open(gen_path, encoding="utf-8", errors="replace") as f:
            return any(l.strip() and not l.startswith(";") for l in f)
    has_gen = os.path.exists(gen_path) and has_gen_lines()
    lookup = index_dir(os.path.abspath(args.data_dir))
    held = full_reset_held(args, game_dir, rec, lookup)
    back = [n for n in rec if n not in held]
    print(f"  plugins turned off by earlier runs, back on: {', '.join(back) or 'none'}")
    if held:
        print(f"  kept off (your remembered conflict answer turns them off again, against a plugin still there): "
              f"{', '.join(held)}")
    print(f"  [Order] rules from earlier --cell-conflicts runs removed: {len(earlier)}")
    print(f"  stand-in files from earlier asset checks removed: {'yes' if has_gen else 'none recorded'}")
    print(f"  rebuilt-interior choices from earlier --cell-conflicts runs removed: {len(read_cell_winners(game_dir))}")
    order = read_load_order(args) or []
    gone = [n for n in order if n.lower() not in lookup]
    print(f"  plugins in the load order but not in Data Files, taken out: {', '.join(gone) or 'none'}")
    if args.dry_run:
        print("  (dry run: nothing changed)")
        return 0
    if back:
        a2 = copy.copy(args)
        a2.reenable = back
        run_reenable(a2)
    if earlier:
        shutil.copy2(rules_path, backup_path(rules_path))
        with atomic_open(rules_path, encoding="cp1252", errors="replace", newline="\r\n") as f:
            f.write(own_text)
    if has_gen:
        main([args.data_dir, "--remove-generated"])
    if read_cell_winners(game_dir) and not getattr(args, "use_answers", False):
        write_cell_winners(game_dir, {})     # --use-answers keeps them: the rebuilt-place choices stand
    if gone:
        write_load_order(game_dir, [n for n in order if n.lower() in lookup], "--full (not in Data Files)")
    return 0


def full_missing_masters(args, game_dir):
    """Masters that aren't in Data Files at all, for every plugin in the load order and every plugin an
    auto-merge took in (not this tool's own patches, which --full rebuilds). [(plugin, master)]. A master
    named X.omwaddon counts as there when X.esp is."""
    lookup = index_dir(os.path.abspath(args.data_dir))
    names = list(read_load_order(args) or [])
    for inputs in read_merge_record(game_dir).values():
        names += inputs
    # this tool's own patches are rebuilt by --full against what's there now: their masters don't count here
    # (--sort and --play still check them)
    ours = OUR.generated_lower(read_merge_record(game_dir))
    missing, seen = [], set(ours)
    for n in names:
        if n.lower() in seen:
            continue
        seen.add(n.lower())
        path = lookup.get(n.lower())
        if not path:
            continue
        try:
            masters = read_header_masters(path)
        except (OSError, FormatError):
            continue
        for mname in masters:
            ml = mname.lower()
            if ml in lookup:
                continue
            if ml.endswith(".omwaddon") and any(ml[:-9] + e in lookup for e in (".esp", ".esm")):
                continue
            missing.append((n, mname))
    return missing


def sync_master_sizes_now(args, plugins, world=None):
    """Set each plugin's MAST DATA sizes to the files as they are on disk now. This is the last step after
    plugin writes (clean, AutoMerge, generated patches, in-place --fix) so the game does not warn that a
    master has changed. Each plugin's file date is kept (load order). A pair is left alone when mastercheck
    says the installed master is a different mod, or when the last scan said its references do not line up
    with that master."""
    if not plugins or getattr(args, "dry_run", False):
        return 0
    set_title("mwdialog_check - syncing master sizes")
    print("\n  Syncing master sizes in plugin headers (after all writes)...")
    sizes = {}
    for name, path in plugins:
        try:
            sizes[name.lower()] = os.path.getsize(path)
        except OSError:
            continue
    verdicts = getattr(world, "master_verdicts", None) or {}
    ref_err = getattr(world, "ref_error_masters", None) or set()
    n = 0
    only = {n.lower() for n in (getattr(args, "only", None) or ())}
    for name, path in plugins:
        low = name.lower()
        if not (low.endswith(FIXABLE_EXT) or OUR.is_generated_name(name)):
            continue
        owned = OUR.is_generated_name(name)
        if only and (owned or low not in only):
            continue
        if not owned and not getattr(args, "sync_master_sizes", True):
            continue
        if _sync_one_plugin_master_sizes(path, name, sizes, verdicts, ref_err, backup=not owned):
            n += 1
            print(f"  {name}: master size(s) synced")
    if n:
        print(f"  Master sizes: {n} plugin(s) updated to the files as they are now (dates kept).")
    else:
        print("  Master sizes: no eligible headers changed.")
    return n


def _sync_one_plugin_master_sizes(path, plugin, sizes, verdicts, ref_err, backup=False):
    """Rewrite the TES3 header's MAST DATA sizes when they are stale. Returns True if the file changed."""
    try:
        data = read_plugin_bytes(path)
    except OSError:
        return False
    try:
        recs = list(iter_records(data))
    except FormatError:
        return False
    if not recs or recs[0][1] != "TES3":
        return False
    off, tag, flags, body = recs[0]
    hsubs = [[n, d] for n, d in iter_subs(body, off)]
    cur_m = None
    changed = False
    for item in hsubs:
        if item[0] == "MAST":
            cur_m = cstr(item[1])
        elif item[0] == "DATA" and cur_m is not None:
            actual = sizes.get(cur_m.lower())
            expected = struct.unpack_from("<Q", item[1])[0] if len(item[1]) >= 8 else None
            skip = False
            if actual is None or expected is None or expected == actual:
                skip = True
            elif (plugin.lower(), cur_m.lower()) in ref_err:
                skip = True
            elif verdicts.get((plugin.lower(), cur_m.lower()), {}).get("kind") == "different mod" \
                    and not header_size_rewritten(verdicts.get((plugin.lower(), cur_m.lower())), expected):
                # leave the header alone when it still holds the original size (evidence). If an earlier
                # sync already rewrote it, keep it in step with the master (CT-50).
                skip = True
            if not skip:
                item[1] = struct.pack("<Q", actual)
                changed = True
            cur_m = None
    if not changed:
        return False
    nb = b"".join(pack_sub(n, d) for n, d in hsubs)
    header_rest = data[off + 8:off + 16]
    new_tes3 = tag.encode("ascii") + struct.pack("<I", len(nb)) + header_rest + nb
    rest = data[off + 16 + len(body):]
    st = os.stat(path)
    if backup:
        shutil.copy2(path, backup_path(path))
    write_plugin_bytes(path, new_tes3 + rest, keep_times=st)
    return True


def _classify_errors(args, scanned=None):
    """(report, world, plugins, rows): every ERROR finding with how a later --fix deals with it. A row is
    (issue, route) where issue is the report's (severity, plugin, topic, info, message) and route is None when
    --fix would not repair it, else (kind, detail): "plan" (an in-place or ESM-patch edit; detail (op, text)),
    "item" (a pointer the Multipatch or --fix changes; detail (action, how it was judged)), "plugin" (some other
    item fix of that plugin), "covered" (an existing generated patch has it), "early" (an object a patch
    defines or places early). `scanned` is (report, world, plugins) from the check that just ran; without it
    the load order is scanned here. mwdialog_fullreport groups the rows."""
    if scanned:
        report, world, plugins = scanned
    else:
        report = Report()
        plugins, bsas, data_dirs = resolve(args, report)
        if not plugins:
            return report, None, plugins, [(i, None) for i in report.issues if i[0] == "ERROR"]
        world = scan(args, plugins, bsas, data_dirs, report)
    esp_plans, esm_plans, _skipped, _manual = plan_fixes(report, world, plugins, None, True)
    planned = {(p.lower(), x[2]): (x[0][0], x[1]) for plans in (esp_plans, esm_plans)
               for p, pp in plans.items() for items in pp.values() for x in items}
    planned_ops = {(p.lower(), x[2]): x[0] for plans in (esp_plans, esm_plans)
                   for p, pp in plans.items() for items in pp.values() for x in items}
    item_plugins = {fx["plugin"].lower() for fx in getattr(world, "item_fixes", [])
                    if fx["plugin"].lower() not in world.unfixable}
    item_plugins |= {c["plugin"].lower() for c in getattr(world, "dangling_cells", [])}    # the Multipatch fixes these
    covered = set()
    for pn in (PATCH_NAME, PLACE_PATCH_NAME):
        covered |= patch_contents(os.path.join(args.data_dir, pn))
    # Objects a generated patch defines or places early (the ESM / placeholder patch), whether or not that patch
    # exists yet: an .esp that places one before it is defined is fixed by the last --fix, so not unfixable. A
    # master that does the same is not: a patch loads too late for it.
    early = set()
    for attr in ("early_needed", "early_placed", "unplaced", "missing_objects"):
        early |= {o.lower() for o in (getattr(world, attr, None) or {})}
    # References to records that don't exist, which the Multipatch removes with override records (item_fixes marked
    # "dangling"): matched per message, so another error in the same plugin is still judged on its own. Report-only
    # fields are WARNs and never get here.
    pointer_msgs = {}                    # (plugin lower, message) -> (action, how it was judged)
    for fx in getattr(world, "item_fixes", []) or []:
        if fx["plugin"].lower() in world.unfixable or is_our_patch(fx["plugin"]):
            continue
        for msg, action in fx.get("msgs") or ():
            pointer_msgs[(fx["plugin"].lower(), msg)] = (action, (fx.get("detail") or {}).get(msg),
                                                         bool(fx.get("dangling")))
    for c in getattr(world, "dangling_cells", []) or []:
        if c["plugin"].lower() in world.unfixable or is_our_patch(c["plugin"]):
            continue
        for msg, action in c.get("msgs") or ():
            pointer_msgs[(c["plugin"].lower(), msg)] = (action, None, True)
    rows = []
    for issue in report.issues:
        sev, plugin, topic, info, msg = issue
        if sev != "ERROR" or is_our_patch(plugin):
            continue
        label = issue_label(topic, info, msg)
        pl = plugin.lower()
        route = None
        if (pl, label) in planned and not (          # a delete the writer will refuse stays unresolved
                planned_ops[(pl, label)] == ("delete",) and pl.endswith(FIXABLE_EXT)
                and keeps_shared_info(world, topic, info, plugin)):
            route = ("plan", planned[(pl, label)])
        elif (pl, msg) in pointer_msgs:
            route = ("item", pointer_msgs[(pl, msg)][:2])
        elif pl in item_plugins:
            route = ("plugin", None)
        elif covered_by_patches(issue, covered):
            route = ("covered", None)
        elif (pl.endswith(FIXABLE_EXT) and info and info.lower() in early
                and (topic.startswith("cell ") or topic.startswith("script "))):
            route = ("early", None)
        rows.append((issue, route))
    return report, world, plugins, rows


def _unfixable_errors(args, scanned=None):
    """[(plugin, topic, message)]: ERROR findings a later --fix would not auto-repair (used by --full's mid-check
    when patches are deferred). `scanned` is (report, world, plugins) from the check that just ran; without it
    the load order is scanned here."""
    return _unfixable_rows(_classify_errors(args, scanned)[3])


def _unfixable_rows(rows):
    """[(plugin, topic, message)] of the classified rows --fix would not repair."""
    return [(i[1], i[2], i[4]) for i, route in rows if route is None]


def _stop_report_lines(args, scanned, classified=None):
    """The lines that explain --full's stop (mwdialog_fullreport): automerge is still pending, and the errors grouped
    by plugin, installed master version and repair action. `classified` is _classify_errors' answer when the gate
    already has it; else the check's own scan (`scanned`) is classified here. Never stops the stop itself."""
    try:
        if classified is None and scanned:
            classified = _classify_errors(args, scanned)
        return FULLREPORT.stop_report(sys.modules[__name__], classified)
    except Exception as e:                     # the explanation is a courtesy: the gate and its list stay
        return ["Automerge has NOT run: it is still pending, and this stop skipped it. Nothing was merged.",
                f"(the grouped error report failed: {e})"]


def full_check(args, game_dir, stage, allow_fixable=False):
    """The plain scan, like double-clicking the batch file: report to mwdialog_report.txt. If it has any
    ERROR, open it and say so. Returns the number of errors. With allow_fixable, errors the last --fix
    will repair do not stop --full (patches are built only on that last pass)."""
    report_path = MP.state_path(game_dir, "mwdialog_report.txt")
    print(f"\n--full: checking for errors after {stage} (report: mwdialog_report.txt)...")
    import contextlib
    global FULL_CHECK_SCANS
    FULL_CHECK_SCANS = scans = []          # the check's own scan, so classifying its errors needn't scan again
    try:
        with open(report_path, "w", encoding="utf-8", errors="replace") as f, contextlib.redirect_stdout(f):
            main([args.data_dir] + (["--ini", args.ini] if args.ini else []))
    finally:
        FULL_CHECK_SCANS = None
    errors = 0
    with open(report_path, encoding="utf-8", errors="replace") as f:
        for line in f:
            if line.lstrip().startswith("ERROR"):
                errors += 1
    scanned = scans[0] if len(scans) == 1 else None
    classified = None
    if errors and allow_fixable:
        try:                               # classified once: the gate's count and the stop report share it
            classified = _classify_errors(args, scanned)
            unfix = _unfixable_rows(classified[3])
        except (OSError, FormatError, ValueError) as e:
            print(f"--full: could not classify fixable errors after {stage} ({e}); treating them as unfixable.")
            unfix = [None] * errors
        if not unfix:
            print(f"--full: {errors} error(s) after {stage} that the last --fix will repair; continuing.")
            return 0
        print(f"--full: {len(unfix)} unfixable error(s) left after {stage}; stopping here so nothing builds on them. "
              f"The report's other {errors - len(unfix)} error(s) are ones the last --fix repairs (our patches are "
              f"built on that pass):")
        for x in [u for u in unfix if u][:10]:
            print(f"  {x[0]}" + (f" [{x[1]}]" if x[1] else "") + f": {x[2]}")
        for line in _stop_report_lines(args, scanned, classified):
            print(line)
        errors = len(unfix)
    elif errors:
        print(f"--full: {errors} error(s) left after {stage}; stopping here so nothing builds on them.")
        for line in _stop_report_lines(args, scanned):
            print(line)
    if errors:
        try:
            subprocess.Popen(["notepad", report_path])
        except OSError:
            print(f"Open {report_path} to see them.")
    else:
        print("--full: no errors.")
    return errors


IN_FULL = False
FULL_CHECK_SCANS = None         # a list while --full's error check runs: (report, world, plugins) of its scan
FULL_FINAL_PASS = False         # --full's last --fix --multipatch: all generated patches are built on this pass


def defer_generated_fixes(args=None):
    """True during --full before the last --fix --multipatch: skip Cell Fixes, ESM/place patches,
    scriptfix, Multipatch, and the MWSE aux/sound cache. A standalone --fix / --all still builds them.
    In-place ESP dialogue/item fixes still run in phase 1 so AutoMerge sees the same records."""
    return bool(IN_FULL and not FULL_FINAL_PASS and (args is None or getattr(args, "fix", False)))


def back_in_load_order(args, name):
    """A generated patch that was just (re)built but isn't in the load order goes back in: the ESM fixes patch
    right after the masters, the others just before the Multipatch. (--cell-conflicts sets our patches aside when
    it turns off a plugin they name as a master; only some of their writers put them back themselves.)"""
    cur = read_load_order(args) or []
    if args.dry_run or not cur or name.lower() in {n.lower() for n in cur}:
        return False
    if name.lower() == PATCH_NAME.lower():
        at = sum(1 for n in cur if n.lower().endswith(".esm"))
    else:
        at = next((i for i, n in enumerate(cur) if n.lower() == MULTI_PATCH_NAME.lower()), len(cur))
    game_dir = os.path.dirname(os.path.abspath(args.data_dir))
    set_game_files(args.ini or os.path.join(game_dir, "Morrowind.ini"), cur[:at] + [name] + cur[at:],
                   f"--fix ({name} back in the load order)")
    print(f"  {name}: back in the load order")
    return True


def multipatch_aside(args, game_dir):
    """--full: take the Multipatch out of the load order (the file stays) until it is rebuilt after the
    auto-merge, so the unmerged checks don't see a stale one."""
    cur = read_load_order(args) or []
    if MULTI_PATCH_NAME.lower() not in {n.lower() for n in cur}:
        print(f"  {MULTI_PATCH_NAME} isn't in the load order; nothing to set aside.")
        return 0
    if args.dry_run:
        print(f"  Dry run: {MULTI_PATCH_NAME} would be taken out of the load order until it is rebuilt.")
        return 0
    set_game_files(args.ini or os.path.join(game_dir, "Morrowind.ini"),
                   [n for n in cur if n.lower() != MULTI_PATCH_NAME.lower()], "--full (Multipatch set aside)")
    print(f"  {MULTI_PATCH_NAME} taken out of the load order; --all after the auto-merge rebuilds it.")
    return 0


def full_redundant_step(args, common):
    """--full's redundant-plugins step: the sure ones (high confidence) are turned off without asking, as
    --redundant-auto does; in a console the rest is asked (with the descriptions and the overlap), --yes or not.
    With nobody to ask (no console, or --no-interactive) the rest is reported, saying why. --dry-run (in `common`)
    only reports."""
    # --yes doesn't answer the questions: a mod that isn't a sure case is asked about whenever someone can answer
    console, _why = console_interactive()
    if console and not getattr(args, "no_interactive", False):
        return ("redundant plugins (sure ones turned off; asks about the rest)",
                ["--redundant", "--redundant-auto"] + [c for c in common if c != "--no-interactive"])
    return ("redundant plugins (nobody to ask: sure ones turned off, the rest reported)", ["--redundant-auto"] + common)


def full_conflict_step(args, common):
    """--full's cell-conflict step: your remembered answers are replayed and, with someone there (--yes or
    not), the pairs without one are asked now, so the patches built next already have them. With no answers
    remembered it only reports: every pair would be a question."""
    if not getattr(args, "use_answers", False):
        if cell_conflicts_interactive(args):
            return ("cell conflicts (asks about incompatible plugins)",
                    ["--cell-conflicts", "--only-incompatible"] + [c for c in common if c != "--no-interactive"])
        return ("cell conflicts (report)", ["--cell-conflicts", "--no-interactive"] + common)
    if cell_conflicts_interactive(args):
        return ("cell conflicts (your remembered answers; asks the new ones)",
                ["--cell-conflicts", "--use-answers"] + [c for c in common if c != "--no-interactive"])
    return ("cell conflicts (your remembered answers)", ["--cell-conflicts", "--use-answers"] + common)


def ess_saves(game_dir):
    """Paths of .ess saved games in the game's Saves folder (not subfolders)."""
    folder = os.path.join(game_dir, "Saves")
    if not os.path.isdir(folder):
        return []
    out = []
    try:
        names = os.listdir(folder)
    except OSError:
        return []
    for name in names:
        if name.lower().endswith(".ess"):
            path = os.path.join(folder, name)
            if os.path.isfile(path):
                out.append(path)
    return out


def confirm_full_if_saves(args, game_dir):
    """Bare --full (not --dry-run, no --preserve-saves): if .ess saves exist, ask [y/N].
    --yes skips the question. No console and no --yes: refuse with exit 2. 0 to continue."""
    if getattr(args, "dry_run", False) or preserve_saves(args):
        return 0
    found = ess_saves(game_dir)
    if not found:
        return 0
    n = len(found)
    found_txt = (f"{n} saved game (.ess) was found in the Saves folder" if n == 1
                 else f"{n} saved games (.ess) were found in the Saves folder")
    explain = ("--full rewrites plugins and the load order. " + found_txt + ". "
               "If you are in the middle of a playthrough, use --preserve-saves=strict "
               "(or --full --dry-run first).")
    if getattr(args, "yes", False):
        return 0
    if sys.stdin is None or not sys.stdin.isatty():
        print(explain + " There is no console to confirm. Re-run with --preserve-saves=strict, "
              "or with --yes to confirm. Nothing was changed.", file=sys.stderr)
        return 2
    try:
        answer = input(explain + " Continue with --full? [y/N] ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        print()
        answer = ""
    if answer not in ("y", "yes"):
        print("--full: cancelled. Nothing was changed.")
        return 2
    return 0


# --full passes these switches on to each of its steps when they are set (full_common_args)
FULL_COMMON_FLAGS = ("dry_run", "sync_master_sizes", "no_sounds", "no_mlox_rules", "no_content_order", "no_vortex",
                     "no_archive_lookup", "no_doubled", "no_placeholders", "no_merge_objects", "no_beast_skeleton",
                     "no_voice_carry", "no_copy_dedupe")


def full_common_args(args):
    """The arguments --full adds to each step's mwdialog_check run: --fix-log, --encoding, --no-interactive, --yes,
    the FULL_COMMON_FLAGS that are set (--sync-master-sizes always), --collide-radius (not the default), --ini, --vortex-dir and
    --preserve-saves. For wrappers that run --full's steps themselves; run_full uses it."""
    common = ["--fix-log", args.fix_log, "--encoding", args.encoding, "--no-interactive"] + (["--yes"] if args.yes else [])
    for flag in FULL_COMMON_FLAGS:
        # --full always syncs master sizes: saves are updated right after it, against the headers as they are now
        if getattr(args, flag, False) or flag == "sync_master_sizes":
            common.append("--" + flag.replace("_", "-"))
    if getattr(args, "collide_radius", COLLIDE_SWAP_RADIUS) != COLLIDE_SWAP_RADIUS:
        common += ["--collide-radius", f"{args.collide_radius:g}"]
    if args.ini:
        common += ["--ini", args.ini]
    if args.vortex_dir:
        common += ["--vortex-dir", args.vortex_dir]
    if preserve_saves(args):
        common += ["--preserve-saves", preserve_saves(args)]
    return common


def full_steps(args, game_dir, common):
    """--full's steps as (first, second): the phases before and after the auto-merge, each [(what, extra)]. extra
    is a list of mwdialog_check arguments (run with `common` added, except the --redundant / --cell-conflicts
    steps, which carry their own copy), None for turning back on what earlier runs turned off (full_reset), or
    "multipatch_aside". For wrappers; run_full runs exactly these. common: full_common_args(args)."""
    strict = preserve_saves(args) == "strict"
    first = []
    if read_merge_record(game_dir) and not strict:
        first.append(("undo the auto-merge", ["--unmerge", "--no-follow-up"]))
    if not strict:
        first.append(("turn back on what earlier runs turned off", None))
    if args.add_all_esp:
        first.append(("add every plugin in Data Files", ["--add-all-esp"]))
    if not getattr(args, "no_redundant", False) and not strict:
        # early: once the plugin list is whole (merges undone, masters checked), before anything reads the
        # plugins - a plugin turned off here is not cleaned, fixed, merged, patched or asset-checked
        first.append(full_redundant_step(args, common))
    first += [
        full_conflict_step(args, common),
        ("sort", ["--sort", "--no-follow-up"]),
        # The Multipatch is built once, after the auto-merge (which ignores this tool's patches): before it,
        # the old one is set aside and only clean + fix (+ the asset check) run on the unmerged order.
        ("set the old Multipatch aside (rebuilt after the auto-merge)", "multipatch_aside"),
        ("clean and fix with the asset check (no Multipatch yet)", ["--clean", "--fix", "--asset-check"]),
        # the fixes can change the plugin list (a plugin turned back on or off): sort again, without the
        # follow-up (it would rebuild the patches, which the second half does)
        ("sort again (after the fixes)", ["--sort", "--no-follow-up"]),
    ]
    second = [
        ("auto-merge", ["--auto-merge", "--no-follow-up"]),
        ("sort (merged)", ["--sort", "--no-follow-up"]),
        ("clean (merged)", ["--clean"]),
        ("sort again (after --clean's changes)", ["--sort", "--no-follow-up"]),
        # generated patches once, after this --clean and sort: earlier --fix skips them
        ("fix and Multipatch (generated patches, after sort)", ["--fix", "--multipatch", "--cross-cell-moves"]),
    ]
    return first, second


def run_full(args):
    """--full, from scratch:
        turn back on what earlier runs turned off (and drop their conflict rules and asset stand-ins),
        undo the auto-merge, turn off redundant plugins (asking in a console; --no-redundant skips it; the
        choices, in mwdialog_redundant.txt, are kept), report cell conflicts (asking the
        new ones), sort, set the old Multipatch aside, clean and fix with
        the asset check, sort again;
        stop and open the report if any error is left; otherwise auto-merge, sort, --clean, sort again
        (no follow-up), then --fix --multipatch so every generated patch (Cell Fixes, pathgrids, ESM
        and placeholder patches, scriptfix, Multipatch, MWSE aux and the sound cache) is built once,
        after the final --clean and the last sort;
        stop and open the report if any error is left; otherwise offer the interactive --cell-conflicts.
    It doesn't start at all while a plugin's master is missing from Data Files."""
    data_dir = os.path.abspath(args.data_dir)
    game_dir = os.path.dirname(data_dir)
    rc = confirm_full_if_saves(args, game_dir)
    if rc:
        return rc
    set_title("mwdialog_check --full - checking masters")
    missing = full_missing_masters(args, game_dir)
    if missing:
        set_title("mwdialog_check --full - stopped: missing masters")
        print("\n--full: ERROR - plugins whose masters aren't in Data Files. Install the masters, or take these "
              "plugins out of the load order, then run --full again:\n")
        for n, mname in missing:
            print(f"  - {n}  needs  {mname}")
        return 2
    # your remembered --cell-conflicts answers are replayed by default (the rebuilt-interior winners and the
    # [Order] rules come back before --fix builds the Cell Fixes patch); --fresh-answers starts clean
    if not getattr(args, "fresh_answers", False) and not getattr(args, "use_answers", False) \
            and read_conflict_answers(game_dir):
        args.use_answers = True
        print(f"--full: replaying your {len(read_conflict_answers(game_dir))} remembered conflict answer(s) from "
              f"{CONFLICT_ANSWERS_FILE} (--fresh-answers to start without them)")
    common = full_common_args(args)
    strict = preserve_saves(args) == "strict"
    if preserve_saves(args):
        print(f"--full --preserve-saves{'=strict' if strict else ''}: steps that would break a game in progress "
              f"are held back and reported")
    first, second = full_steps(args, game_dir, common)
    if args.dry_run:
        print("--full --dry-run: each step only shows its plan, so later steps see the load order as it is now.")
    global IN_FULL, FULL_FINAL_PASS, UNNEEDED_RUN
    IN_FULL = True
    UNNEEDED_RUN = None                          # set by the redundant step, if it runs
    done, stopped = [], None
    total = len(first) + len(second)
    try:
        for phase, steps in ((1, first), (2, second)):
            for what, extra in steps:
                # the last --fix --multipatch is the only pass that builds generated patches
                FULL_FINAL_PASS = bool(extra and isinstance(extra, list)
                                       and "--fix" in extra and "--multipatch" in extra)
                n = len(done) + 1
                set_title(f"mwdialog_check --full - step {n}/{total}: {what}")
                print("\n" + "#" * 70 + f"\n# --full step {n}/{total}: {what}"
                      + (f"\n#   mwdialog_check {' '.join(extra)}" if isinstance(extra, list) else "")
                      + "\n" + "#" * 70)
                start = time.time()
                try:
                    if extra is None:
                        rc = full_reset(args, game_dir)
                    elif extra == "multipatch_aside":
                        rc = multipatch_aside(args, game_dir)
                    elif extra and extra[0] in ("--redundant", "--redundant-auto", "--cell-conflicts"):
                        rc = main([args.data_dir] + extra)       # carries its own copy of the common flags
                    else:
                        rc = main([args.data_dir] + extra + common)
                except KeyboardInterrupt:
                    stopped = "stopped (Ctrl+C)"
                    break
                rc = rc or 0
                done.append((what, rc, time.time() - start))
                if rc not in (0, 1):
                    stopped = f"'{what}' failed (exit {rc})"
                    break
            if stopped:
                break
            if not args.dry_run:
                set_title(f"mwdialog_check --full - checking for errors ({'before' if phase == 1 else 'after'} the auto-merge)")
                errs = full_check(args, game_dir, "the unmerged load order" if phase == 1 else "the auto-merge",
                                  allow_fixable=(phase == 1))
                if errs:
                    stopped = f"{errs} error(s) after {'the unmerged load order' if phase == 1 else 'the auto-merge'}"
                    break
    finally:
        IN_FULL = False
        FULL_FINAL_PASS = False
    set_title("mwdialog_check --full - " + (f"stopped: {stopped}" if stopped else "finished"))
    print("\n" + "=" * 70 + "\n--full summary\n" + "=" * 70)
    for what, rc, secs in done:
        state = "ok" if rc == 0 else "issues reported" if rc == 1 else str(rc)
        print(f"  {what:62} {state:16} {secs:6.0f}s")
    try:
        rec = read_merge_record(game_dir)
        total = sum(len(v) for v in rec.values())
        if rec:
            print("\n  Auto-merge: " + "; ".join(f"{len(v)} plugin(s) merged into {k}" for k, v in rec.items())
                  + (f" ({total} in all)" if len(rec) > 1 else ""))
        cur = read_load_order(args) or []
        print(f"  Active plugins now: {len(cur)}" + (f" ({len(cur) + total - len(rec)} before merging)" if rec else ""))
    except (OSError, ValueError):
        pass
    if UNNEEDED_RUN is not None:
        print("  " + unneeded_line(UNNEEDED_RUN))
    if stopped:
        print(f"\n--full stopped: {stopped}. Fix what the report shows, then run --full again.")
        return 2
    if args.dry_run:
        return 0
    print("\n--full finished with no errors.")
    try:
        new_pairs = [l for l in open(MP.state_path(game_dir, NEW_CONFLICTS_FILE), encoding="utf-8").read().split("\n") if l]
    except OSError:
        new_pairs = []
    if new_pairs:
        print(f"\n{len(new_pairs)} new conflict(s) have no remembered answer yet: "
              + ", ".join(p_.replace("|", " vs ") for p_ in new_pairs[:5]) + (" ..." if len(new_pairs) > 5 else ""))
        if getattr(args, "use_answers", False) and cell_conflicts_interactive(args):
            # they were asked before the build and put off: asking again would mean building twice
            print("Put off in this run: the next --full asks again, or run mwdialog_check --cell-conflicts --only-new")
            new_pairs = None
        elif not args.yes and sys.stdin.isatty():
            try:
                ans = input("Answer them now (only the new ones are asked)? [Y/n] ").strip().lower()
            except EOFError:
                ans = "n"
            if ans in ("", "y", "yes"):
                set_title("mwdialog_check --full - the new conflicts")
                main([args.data_dir, "--cell-conflicts", "--only-new"] + (["--ini", args.ini] if args.ini else []))
                new_pairs = None                         # answered: don't offer the full session too
        else:
            print("Answer them with:  mwdialog_check --cell-conflicts --only-new")
    if new_pairs is not None and not args.yes and sys.stdin.isatty():
        try:
            ans = input("Run --cell-conflicts now, to choose rules or turn plugins off conflict by conflict? [y/N] ")
        except EOFError:
            ans = ""
        if ans.strip().lower() in ("y", "yes"):
            set_title("mwdialog_check --full - interactive --cell-conflicts")
            main([args.data_dir, "--cell-conflicts"] + (["--ini", args.ini] if args.ini else []))
    if getattr(args, "capture_logs", False) and not args.play:
        print("--capture-logs is only used with --play; --full on its own does not capture logs.", file=sys.stderr)
    if args.play:
        print("\n--full: starting the game")
        # --capture-logs is never one of --full's steps: only this explicit --play carries it
        return main([args.data_dir, "--play"] + (["--play-anyway"] if args.play_anyway else [])
                    + (["--play-force"] if getattr(args, "play_force", False) else [])
                    + (["--capture-logs"] if getattr(args, "capture_logs", False) else [])
                    + (["--ini", args.ini] if args.ini else []))
    return 0


def _ensure_vortex_paths(args):
    """Fill args.vortex_dir and args.vortex_downloads from Vortex settings when the user did not pass
    them. Errors out (VortexPathError) when they are needed and cannot be determined. --no-vortex
    skips staging; --no-archive-lookup or --no-master-guard skips downloads."""
    # explicit flags already set the attribute; resolve_staging/downloads still validate a given dir
    want_staging = not getattr(args, "no_vortex", False)
    # --no-vortex means "don't use Vortex" (staging and, unless --vortex-downloads is given, downloads)
    want_downloads = (not getattr(args, "no_archive_lookup", False)
                      and not getattr(args, "no_master_guard", False)
                      and (want_staging or bool(getattr(args, "vortex_downloads", None))))
    if want_staging:
        cli = getattr(args, "vortex_dir", None)
        try:
            args.vortex_dir = MP.resolve_staging(cli=cli, required=True)
        except MP.VortexPathError:
            # Vortex not installed at all (manual installs, other managers): run as --no-vortex instead of failing
            if cli or os.path.isdir(MP.vortex_appdata() or ""):
                raise
            args.no_vortex = True
            if MAIN_DEPTH <= 1:
                print("Vortex is not installed: scanning Data Files only (as --no-vortex).")
            want_downloads = want_downloads and bool(getattr(args, "vortex_downloads", None))
        else:
            src = "--vortex-dir/--staging" if cli else "Vortex settings"
            print(f"Vortex staging: {args.vortex_dir}  (from {src})")
    if want_downloads:
        cli = getattr(args, "vortex_downloads", None)
        args.vortex_downloads = MP.resolve_downloads(cli=cli, required=True)
        src = "--vortex-downloads" if cli else "Vortex settings"
        print(f"Vortex downloads: {args.vortex_downloads}  (from {src})")



def normalize_preserve_saves_argv(argv, parser):
    """Rewrite a bare --preserve-saves so argparse does not take the next token as
    its value unless that token is basic or strict. A following Data Files path
    (or any other non-value) stays in place and is parsed as the usual positional
    or flag. Unique abbreviations such as --preserve are treated the same way
    when the parser allows them (argparse's default allow_abbrev)."""
    if not argv:
        return [] if argv is None else list(argv)
    values = ("basic", "strict")
    flag = "--preserve-saves"
    out = []
    i = 0
    n = len(argv)
    while i < n:
        tok = argv[i]
        if tok == "--":
            out.extend(argv[i:])
            break
        if _is_preserve_saves_flag(tok, parser):
            nxt = argv[i + 1] if i + 1 < n else None
            if nxt in values:
                out.append(flag)
                out.append(nxt)
                i += 2
                continue
            out.append(flag + "=basic")
            i += 1
            continue
        out.append(tok)
        i += 1
    return out


def _is_preserve_saves_flag(token, parser):
    """True if token is --preserve-saves, or a unique abbreviation of it."""
    if not isinstance(token, str) or not token.startswith("--") or token.startswith("---"):
        return False
    if "=" in token:
        return False
    flag = "--preserve-saves"
    if token == flag:
        return True
    if not getattr(parser, "allow_abbrev", True):
        return False
    options = []
    for action in getattr(parser, "_actions", ()):
        options.extend(action.option_strings)
    matches = [s for s in options if s.startswith(token)]
    return matches == [flag]


def parse_check_argv(argv=None, parser=None):
    """Normalize a bare --preserve-saves, then parse. Used by _main and by tests."""
    if parser is None:
        parser = check_parser()
    if argv is None:
        argv = sys.argv[1:]
    return parser.parse_args(normalize_preserve_saves_argv(argv, parser))


# What the layered switches run: --all sets these; --full's steps (run_full) use these (a test keeps them in step).
# conflict_tools_gui shows them as included when the layered switch is ticked.
INCLUDES = {
    "--all": ("--clean", "--fix", "--multipatch", "--cross-cell-moves"),
    "--full": ("--unmerge", "--redundant", "--cell-conflicts", "--sort", "--clean", "--fix", "--asset-check",
               "--auto-merge", "--multipatch", "--cross-cell-moves"),
}


def check_parser():
    """The mwdialog_check CLI parser (flags only; argv is normalized separately)."""
    ap = MT.parser(description="Scan a Morrowind Data Files folder for dialogue errors.")
    ap.add_argument("--version", action="version", version=mwdialog_version.version_label("mwdialog_check"))
    ap.add_argument("data_dir", nargs="?", help='path to the "Data Files" folder (default: Data Files of the Morrowind '
                                                 'folder holding Morrowind.ini: the working folder or its parent, or '
                                                 'the parent of this script\'s folder)')
    ap.add_argument("--plugins", nargs="+", metavar="FILE", help="explicit load order (file names in Data Files)")
    ap.add_argument("--ini", help=f"Morrowind.ini (its [Archives]; the plugin list is {LOAD_ORDER_FILE}, made from "
                                  f"this ini the first time, and written back into it whenever a run changes it, and by --play)")
    ap.add_argument("--openmw-cfg", help="openmw.cfg to read content= and data= from")
    ap.add_argument("--only", nargs="+", metavar="FILE", help="report (and fix) only issues coming from these plugins")
    ap.add_argument("--min-severity", choices=SEVERITIES, default="WARN", help="lowest severity to report (default WARN; use INFO to also see harmless notes)")
    ap.add_argument("--no-sounds", action="store_true", help="skip checking that voice/sound files exist")
    ap.add_argument("--csv", metavar="PATH", help="also write the report to a CSV file")
    ap.add_argument("--encoding", default="cp1252", help="text encoding of plugin strings (cp1252 for English, cp1251 Russian, cp1250 Polish)")
    fx = ap.add_argument_group("fixing (ERRORs only; .esp files are backed up to .esp.bak first, .esm files are never changed)")
    fx.add_argument("--fix", action="store_true",
                    help="after the report, show a fix plan and apply it after you confirm; .esp files are fixed "
                         "in place, masters (.esm) through the patch plugin '" + PATCH_NAME + "'. "
                         "Content changes are reviewed once and remembered, including with --yes")
    fx.add_argument("--dry-run", action="store_true", help="with --fix: show the plan but change nothing")
    fx.add_argument("--yes", action="store_true",
                    help="confirm the repair plan; new content decisions are still reviewed in a console")
    fx.add_argument("--cross-cell", choices=("clamp", "move"), default=None,
                    help="with --fix: outdoor references a later plugin put outside their cell without moving them "
                         "there (always listed): clamp pulls them back inside, keeping height and rotation; move "
                         "files them in the cell they stand in (MVRF)")
    fx.add_argument("--cross-cell-unmove", action="store_true",
                    help="with --fix: cancel, in the Cell Fixes patch, another plugin's move into another cell of "
                         "something scripts or dialogue name (always listed). Unproven fix for 'Unable to find "
                         "referenced object' warnings after a load: check in the game")
    fx.add_argument("--cross-cell-moves", action="store_true",
                    help="with --fix: keep another plugin's move into another cell of something scripts or dialogue "
                         "name where the mod put it, findable after a save and load: Cell Fixes deletes the moved "
                         "reference and places an equal one of its own there, with no move record (--all and --full "
                         "include it; not with --cross-cell-unmove). Check in the game")
    fx.add_argument("--patch-esm", action="store_true",
                    help="same as --fix (kept for older batch notes)")
    fx.add_argument("--restore", nargs="+", metavar="FILE", help="undo: put each plugin's newest .bak back (keeps the file date) and exit")
    tc = ap.add_argument_group("tes3cmd features (in place, .bak first, file dates kept)")
    tc.add_argument("--multipatch", action="store_true",
                    help=f"build '{MULTI_PATCH_NAME}' like 'tes3cmd multipatch': merged leveled lists, "
                         f"fog-bugged cells, reverted cell names, plus objects several mods change merged field "
                         f"by field (load it last)")
    tc.add_argument("--disable-mismatched", action="store_true",
                    help="take plugins made for a different master than the installed one (mwdialog_mastercheck: "
                         "references that don't resolve, original header size) out of the load order")
    tc.add_argument("--mismatch-threshold", type=float, default=None, metavar="0-1",
                    help="confidence from which a master counts as a different mod (default 0.75)")
    tc.add_argument("--vortex-downloads", "--downloads", default=None, dest="vortex_downloads", metavar="DIR",
                    help="Vortex download folder, to read a plugin's original header from its download archive "
                         "when --fix has rewritten it (default: Vortex's own setting)")
    tc.add_argument("--no-archive-lookup", action="store_true", help="don't open download archives for the master check")
    tc.add_argument("--no-master-guard", action="store_true", help="skip the master mismatch check")
    tc.add_argument("--longpaths-undo", action="store_true",
                    help="put back every file --fix or vortex_tidy moved to a short path (mwdialog_longpaths.json) "
                         "and the paths in plugins and models; the next --fix rebuilds the ESM patch without them")
    tc.add_argument("--restore-unused", action="store_true",
                    help="put back the unused textures/sounds --asset-check --fix moved to Off\\<plugin>\\unused assets\\")
    tc.add_argument("--repair-sounds", action="store_true",
                    help="re-save sound files the active plugins play that the game can hang or crash on (24/32-bit "
                         "or odd-codec WAVs, MP3s with damaged or huge tags), same names, no plugin changed; needs "
                         "ffmpeg; originals go to <mod folder>\\Off\\<plugin>\\<reason>\\<path>")
    tc.add_argument("--no-voice-carry", action="store_true",
                    help="with --multipatch: don't put a voice add-on's lines (StartScript of a voice script) back "
                         "on responses a later mod re-saved without them, or on a copied companion's responses with "
                         "the voiced text (by default they are; companion_copies.txt: no-voice = <npc id or plugin>)")
    tc.add_argument("--no-copy-dedupe", action="store_true",
                    help="with --fix: don't delete, in Cell Fixes, an original companion placed in the same cell as "
                         "a later mod's copy of it (same name, race and sex, its responses taken over; by default "
                         "it is; companion_copies.txt: keep = <npc id>)")
    tc.add_argument("--no-merge-objects", action="store_true",
                    help="with --multipatch: don't merge objects several mods change (by default the Multipatch "
                         "combines what each changed in an NPC, creature, item or spell, like TES3Merge)")
    tc.add_argument("--no-beast-skeleton", action="store_true",
                    help="with --multipatch: don't give beast-race NPCs that have no model or a humanoid "
                         "skeleton the beast skeleton (base_animkna.nif; by default the Multipatch does)")
    tc.add_argument("--all", action="store_true", help="--clean, then --fix, then --multipatch")
    tc.add_argument("--full", action="store_true",
                    help="everything, from scratch. Aborts first if a plugin's master isn't in Data Files. Then: "
                         "undo the auto-merge, turn back on what earlier runs turned off (and drop their conflict "
                         "rules and asset stand-ins), turn off redundant plugins (asking in a console; "
                         "--no-redundant skips it), --cell-conflicts (report), --sort, set the old Multipatch aside, "
                         "clean and fix with the asset check (no Multipatch yet), sort again; if any ERROR is left, "
                         "stop and open mwdialog_report.txt; else --auto-merge, --sort, --all, sort again, then "
                         "--fix --multipatch (pathgrids run once, after --clean and that sort); if any "
                         "ERROR is left, stop and open the report; else offer the interactive --cell-conflicts. "
                         "--yes confirms the repair plan; --add-all-esp adds every plugin first; "
                         "--play starts the game at the end. A bare --full that finds .ess saves in Saves "
                         "asks for confirmation unless --dry-run, --preserve-saves or --yes is given. "
                         "Without a console or one of those switches it stops before making changes.")
    tc.add_argument("--header", nargs="+", metavar="FILE",
                    help="show a plugin's Author and Description, or set them with --set-author/--set-description")
    tc.add_argument("--set-author", metavar="TEXT", help="with --header: new Author ('+text' appends)")
    tc.add_argument("--set-description", metavar="TEXT",
                    help="with --header: new Description ('+text' appends; \\n starts a new line)")
    lo = ap.add_argument_group("load order (sets plugin dates; masters first, then mlox-style rules)")
    lo.add_argument("--sort", action="store_true",
                    help=f"sort the active plugins: masters before the plugins using them, then the rules in "
                         f"{RULES_FILE} and mlox's mlox_user.txt/mlox_base.txt; dates are set one day apart")
    lo.add_argument("--no-mlox-rules", action="store_true", help=f"with --sort: use only {RULES_FILE}")
    lo.add_argument("--update-rules", action="store_true",
                    help="remove the steps of mlox's rules (Morrowind\\mlox\\mlox_user.txt, mlox_base.txt) that the "
                         "sort skips because a master, your rules, a context rule or an earlier mlox rule says "
                         "otherwise; --dry-run shows the plan and the reason for each. Your own rules file is "
                         "only reported, never edited")
    lo.add_argument("--bug-reports", action="store_true",
                    help="write <plugin>.bugreport.txt for plugins with problems of their own (also done by "
                         "--fix and --asset-check)")
    lo.add_argument("--no-bug-reports", action="store_true", help="don't write <plugin>.bugreport.txt files")
    lo.add_argument("--no-add-masters", action="store_true",
                    help="--sort: don't add a mod as a master to the patch that changes its records (keep "
                         "only the [Context] order rule)")
    lo.add_argument("--no-content-order", action="store_true",
                    help="with --sort: don't add the automatic patch-after-mod rules (a small .esp most of whose "
                         "records are another .esp's loads after it)")
    lo.add_argument("--restore-dates", action="store_true", help="undo the last --sort (put the old dates back)")
    lo.add_argument("--add-all-esp", action="store_true",
                    help=f"activate every .esm/.esp in Data Files in {LOAD_ORDER_FILE} (masters first, then by date; "
                         "MGE XE grass plugins left out; the old ini is backed up). Use --dry-run to preview")
    mg = ap.add_argument_group("merging")
    mg.add_argument("--merge", nargs="+", metavar=("OUT.esp", "INPUT"),
                    help="merge plugins into one: --merge \"Merged.esp\" FILE_OR_FOLDER... (written beside the "
                         "inputs' originals - for files deployed into Data Files, their Vortex mod folder - unless "
                         "the name includes a path). Inputs whose "
                         "masters aren't active, or whose dialogue refers to things no installed mod defines, "
                         "are left out (their target mod isn't installed). Later inputs win conflicts")
    mg.add_argument("--auto-merge", action="store_true",
                    help=f"find active .esp plugins with no cell/land/pathgrid edits that can move "
                         f"together without changing what wins against any other plugin, merge them into one "
                         f"('{AUTO_MERGE_NAME}', or --merge-name), and deactivate them (recorded in {MERGE_RECORD}; "
                         f"--add-all-esp leaves them out). Plugins listed one per line in "
                         f"{os.path.basename(AUTO_MERGE_BLACKLIST)} are never merged. Use --dry-run first")
    mg.add_argument("--merge-name", metavar="NAME.esp", help="with --auto-merge: the merged plugin's name")
    mg.add_argument("--merge-plan", action="store_true",
                    help="recommend merges --auto-merge doesn't make (plugins with cells, land or "
                         "pathgrids), grouped by kind; read-only: writes mwdialog_merge_plan.txt and .json. "
                         "Merges that place objects in cells need a new game")
    mg.add_argument("--unscrew-saves", "--unfuq-saves", dest="update_saves", nargs="?", const="15",
                    help=argparse.SUPPRESS)          # quiet aliases: they work, nothing lists them
    mg.add_argument("--update-saves", dest="update_saves", nargs="?", const="15",
                    metavar="N|all",
                    help="bring the most recent saved games up to date after a run changed the load order: "
                         "renamed patches, plugin sizes, references Cell Fixes now deletes, locals --scriptfix "
                         "added; reports plugins gone or merged. N saves (default 15) or =all. Each save is backed "
                         "up first; --dry-run only reports")
    mg.add_argument("--update-saves-undo", action="store_true",
                    help="put back the saves the last --update-saves changed (not those saved over since)")
    mg.add_argument("--plan-size", type=int, default=8, metavar="N",
                    help="with --merge-plan: at most N plugins per merge (small patches aren't capped)")
    mg.add_argument("--no-follow-up", "--no-follow-fix", dest="no_follow_fix", action="store_true",
                    help="don't run the usual follow-ups: --fix --multipatch after --auto-merge or a --sort "
                         "that changes which version of a record wins, --add-all-esp --sort after --unmerge, "
                         "and --fix's own re-scans for follow-on fixes (one final check still runs)")
    mg.add_argument("--unmerge", nargs="*", metavar="NAME.esp",
                    help="undo an --auto-merge: reactivate the plugins it replaced and remove the merged plugin "
                         "(all recorded merges if no name is given)")
    mg.add_argument("--merge-all", action="store_true", help="with --merge: include every input anyway")
    mg.add_argument("--merge-with", nargs="+", metavar="PLUGIN",
                    help="with --merge: plugins (not merged) that count as installed when checking the inputs, "
                         "e.g. the base mod the patches are for, if it isn't active yet")
    gm = ap.add_argument_group("game")
    gm.add_argument("--play", action="store_true",
                    help="start Morrowind.exe directly, skipping the Morrowind Launcher (after any other steps "
                         "given, e.g. --sort --play). Sets SteamAppId so Steam doesn't redirect to the Launcher. Refuses "
                         "(exit 6) when a mod updated or added since the last --sort would load among our patches: "
                         "run --sort first")
    gm.add_argument("--steam-appid", default=STEAM_APPID, help=f"with --play: Steam app id (default {STEAM_APPID})")
    gm.add_argument("--play-anyway", action="store_true",
                    help="with --play: start the game even if a plugin's master is missing or loads after it, or a "
                         "mod updated since the last --sort would load among our patches")
    gm.add_argument("--exe", default="Morrowind.exe", help="with --play: the game executable (default Morrowind.exe)")
    gm.add_argument("--play-force", action="store_true",
                    help="with --play: start the game even when a core file (Morrowind/Tribunal/Bloodmoon .esm/.bsa) "
                         "or one of our patches no longer matches its recorded hash; the warning is still printed")
    gm.add_argument("--capture-logs", action="store_true",
                    help="with --play: when Morrowind closes, archive its logs (MWSE.log, MWSE\\logs, MGE XE, Warnings.txt, "
                         "Morrowind.ini, Windows Application Error events) to reports\\log-captures, so the "
                         "next launch does not overwrite them. Keeps the newest 20")
    gm.add_argument("--rebaseline-hashes", action="store_true",
                    help="accept the core files and our patches as they are now: record their current hashes as the "
                         "baseline --play checks (then stops, or starts the game with --play). With --dry-run: "
                         "show what would change")
    tc.add_argument("--conflict-all-places", action="store_true",
                    help="--cell-conflicts: also list the pairs that only put a few objects near each other "
                         "(left to mwcollide, not asked about)")
    tc.add_argument("--cell-conflicts", action="store_true",
                    help="report plugins that don't know about each other but build in the same spot, change the "
                         "same placed objects, or change the same cell settings; in a console it then asks, "
                         "conflict by conflict: an [Order] rule, turn one off, or for an interior both rebuilt, "
                         "whose version of the place wins (" + CELL_WINNERS_FILE + "; --fix builds "
                         + CELL_WINNER_PATCH + ")")
    tc.add_argument("--defer-pathgrids", action="store_true",
                    help="with --fix or --all: keep the other checks, then rebuild pathgrids with a later --full")
    tc.add_argument("--only-incompatible", action="store_true",
                    help="with --cell-conflicts: ask only about incompatible plugins that require a choice")
    tc.add_argument("--only-new", action="store_true",
                    help="with --cell-conflicts: replay every remembered answer and ask only about the conflicts "
                         "that have none yet")
    tc.add_argument("--fresh-answers", action="store_true",
                    help="with --full: don't replay the answers remembered in " + CONFLICT_ANSWERS_FILE +
                         " (by default --full replays them, so your rebuilt-interior winners and [Order] choices "
                         "stand, and asks only about new conflicts); incompatible plugins are still asked about "
                         "before patches are built")
    tc.add_argument("--discard-fix-answers", action="store_true",
                    help=f"discard {FIX_ANSWERS_FILE}: changes answered keep in an earlier version are applied too")
    tc.add_argument("--sync-master-sizes", action="store_true",
                    help="with --fix: update compatible third-party ESP master sizes (--full always does)")
    tc.add_argument("--use-answers", action="store_true",
                    help="with --cell-conflicts: take every answer remembered in " + CONFLICT_ANSWERS_FILE
                         + " (a pair with none is asked in a console; skipped with --no-interactive or when "
                         "nobody is there), then run what it needs "
                         "(--sort, and --fix --multipatch if a plugin is turned off or a place's winner chosen). "
                         "With --full: keeps " + CELL_WINNERS_FILE + " and replays the answers in its conflict step")
    tc.add_argument("--conflict-min", type=int, default=5, metavar="N",
                    help="with --cell-conflicts: a plugin must add at least N new objects to a cell to count (default 5)")
    tc.add_argument("--conflict-top", type=int, default=40, metavar="N",
                    help="with --cell-conflicts: print the N most serious pairs in the summary (default 40); "
                         "the questions still go through every pair")
    tc.add_argument("--conflict-all", action="store_true", help="with --cell-conflicts: show every pair")
    tc.add_argument("--collide-radius", type=float, default=COLLIDE_SWAP_RADIUS, metavar="UNITS",
                    help="with --cell-conflicts: for the mwcollide MWSE mod, how close another id with the same "
                         f"model (same record type, turn and scale) of the later of two unrelated mods must be for "
                         f"the earlier one's to be hidden (default {COLLIDE_SWAP_RADIUS:g}; 0: only the same object, "
                         f"within {COLLIDE_RADIUS:g})")
    tc.add_argument("--no-interactive", action="store_true",
                    help="skip new cell-conflict questions (also when output goes to a file); repairs never ask")
    tc.add_argument("--vortex-dir", "--staging", dest="vortex_dir", metavar="PATH",
                    help="Vortex's mod staging folder, searched for files that exist there but were never deployed "
                         "(default: Vortex's own setting)")
    tc.add_argument("--no-vortex", action="store_true", help="don't search the Vortex mod folders")
    tc.add_argument("--restore-textures", action="store_true",
                    help=f"put back the full-size textures --asset-check --fix reduced to {TEXTURE_MAX_EDGE} (see {REDUCED_RECORD})")
    tc.add_argument("--remove-generated", action="store_true",
                    help=f"delete the silent stand-in sound/music files --fix created (see {GENERATED_RECORD})")
    tc.add_argument("--asset-check", action="store_true",
                    help="also check the files records, scripts and Morrowind.ini name (models and their textures, "
                         "icons, sounds, music, videos, fonts), search Vortex mod folders and .Orphaned for missing "
                         "ones, and with --fix put them back or use stand-ins (adds a few minutes)")
    tc.add_argument("--no-reduce-textures", action="store_true",
                    help=f"with --asset-check: don't reduce textures larger than {TEXTURE_MAX_EDGE}")
    tc.add_argument("--no-reduce-splash", action="store_true",
                    help="with --asset-check: don't reduce splash screens wider than 2048 (they are still made "
                         "24-bit RLE TGA)")
    tc.add_argument("--no-models", action="store_true", help=argparse.SUPPRESS)   # the old opt-out; now the default
    tc.add_argument("--no-doubled", action="store_true",
                    help="with --fix: don't look for (or turn off) plugins that place the same objects twice")
    tc.add_argument("--scriptfix", "--soundfix", action="store_true",
                    help="(was --soundfix) rewrite the scripts that start a sound only while GetSoundPlaying says it isn't playing "
                         "(this engine answers 0, so they restart it every frame) to keep their own state, and "
                         f"recompile them with MWRecompile into '{OUR.SCRIPTFIX_NAME}'. --fix does this too. "
                         "Only scripts whose source recompiles to their shipped bytecode are changed; the report "
                         "(mwdialog_scriptfix_report.txt) lists the rest. "
                         "With --dry-run, compilation and the report are deferred")
    tc.add_argument("--scriptfix-report", "--soundfix-report", action="store_true",
                    help="write the report without changing the load order or installing the script patch "
                         "(also works with --dry-run)")
    tc.add_argument("--scriptfix-undo", "--soundfix-undo", action="store_true",
                    help=f"take '{OUR.SCRIPTFIX_NAME}' out (backed up first), with its helper data")
    tc.add_argument("--scriptfix-loop-mode", "--soundfix-loop-mode", choices=("flag", "restart"), default="flag",
                    help="flag (default): a loop starts once, re-armed on a game load and by the mwscriptfix MWSE "
                         "helper when its object comes back; restart: also restarted on every cell change "
                         "(for an install without MWSE)")
    tc.add_argument("--no-scriptfix", "--no-soundfix", action="store_true", help="with --fix: don't rebuild the script-fix patch")
    tc.add_argument("--preserve-saves", nargs="?", const="basic", choices=("basic", "strict"),
                    metavar="basic|strict",
                    help="keep a game in progress working (the bare flag means basic): skip --scriptfix "
                         "(it adds script variables), the topic renames, any rebuild of Cell Fixes that would "
                         "bring back an object it deletes, and setting aside an earlier version's Performers "
                         "patch; Cell Fixes is still rebuilt (objects adrift in the sky and doubled objects can be "
                         "deleted, unowned things given owners). --preserve-saves=strict (or --preserve-saves strict) also keeps the active "
                         "plugins, the auto-merge and those patches exactly as they are, and skips the "
                         "reference clean-ups and persistence flips (--full then has no reset, unmerge or "
                         "redundant step); what it holds back is reported")
    tc.add_argument("--mwrecompile", metavar="PATH",
                    help="MWRecompile.exe to use (default: tools\\MWRecompile\\, or the MWRECOMPILE variable)")
    tc.add_argument("--reenable", nargs="*", metavar="NAME",
                    help=f"turn back on plugins --fix turned off as doubled (all of them with no name; see {DISABLED_RECORD})")
    tc.add_argument("--redundant", action="store_true",
                    help="find plugins doing the same job as another (nothing of theirs would be missed, or two "
                         "versions of one mod), describe each and how they overlap, and ask which to keep "
                         f"(report only when not in a console, or with --no-interactive; remembered in {REDUNDANT_RECORD})")
    tc.add_argument("--redundant-auto", action="store_true",
                    help="--redundant, turning off the high-confidence ones (an .esp that changes nothing in the "
                         "game and that nothing needs) without asking; two versions of one mod are still only asked about")
    tc.add_argument("--no-redundant", action="store_true",
                    help="with --full: skip the redundant-plugins step (by default it runs early, so plugins doing "
                         "nothing another doesn't already do are turned off before anything else reads them)")
    tc.add_argument("--redundant-undo", nargs="*", metavar="NAME",
                    help="turn back on plugins --redundant turned off and forget its answers about them (all of "
                         "them, and every keep-both choice, with no name); the next --redundant decides again")
    tc.add_argument("--trace", nargs="+", metavar="ID",
                    help="follow object IDs through the load order: who defines, places, deletes or scripts them")
    tc.add_argument("--clean", action="store_true",
                    help="clean .esp plugins like 'tes3cmd clean': duplicate object instances, redundant AMBI/WHGT, "
                         "records duplicated from masters, Evil GMSTs, junk cells")
    fx.add_argument("--no-placeholders", action="store_true",
                    help="with --fix: don't add stand-in gold coins for objects that scripts name but no mod defines")
    fx.add_argument("--restore-all", action="store_true",
                    help="undo everything: put every plugin back to its oldest .bak (the original), back up what it replaces, and exit")
    fx.add_argument("--undo-all", action="store_true",
                    help="undo the fixes in one go: --restore-all, --redundant-undo, --reenable, "
                         "--remove-generated and --restore-textures (--yes, --dry-run and --ini are passed on), "
                         "then vortex_tidy --undo for every --apply it journaled (its moves, Lua patches and asset "
                         "repairs)")
    fx.add_argument("--clean-up", action="store_true",
                    help="delete the .bak backups between each installed or parked plugin's oldest and "
                         "newest; delete every backup of a plugin no longer installed or parked; when that "
                         "cannot be determined, move those backups to Off\\cleanup under the backups folder "
                         "(use --dry-run to preview; --clean-up-undo puts a move back)")
    fx.add_argument("--clean-up-undo", action="store_true",
                    help="put back the backups the last --clean-up moved to Off\\cleanup")
    fx.add_argument("--fix-log", default="mwdialog_fixes.log", help="where to append a record of fixes (default mwdialog_fixes.log)")
    return ap


def _main(argv=None):
    global ENC, TOP_ARGS
    ap = check_parser()
    args = parse_check_argv(argv, ap)
    if getattr(args, "cross_cell_unmove", False) and (getattr(args, "cross_cell_moves", False) or args.all or args.full):
        ap.error("--cross-cell-unmove can't be used with --cross-cell-moves (--all and --full include "
                 "--cross-cell-moves): one keeps another plugin's moves into another cell, the other cancels them")
    if args.dry_run:                    # these act at once and have no preview: refuse rather than run them for real
        unpreviewed = [s for s, d in (("--restore", "restore"), ("--restore-dates", "restore_dates"),
                                      ("--restore-unused", "restore_unused"), ("--clean-up-undo", "clean_up_undo"),
                                      ("--longpaths-undo", "longpaths_undo"), ("--merge-plan", "merge_plan"),
                                      ("--update-saves-undo", "update_saves_undo")) if getattr(args, d, None)]
        if unpreviewed:
            ap.error(f"{', '.join(unpreviewed)} can't be previewed: run without --dry-run (nothing was changed)")
    if MAIN_DEPTH == 1:
        print(mwdialog_version.version_label("mwdialog_check"))
    if args.no_reduce_textures or args.no_reduce_splash:
        asset_health_module().keep_full_size(sys.modules[__name__], args.no_reduce_textures, args.no_reduce_splash)
    if args.data_dir is None:
        args.data_dir = MP.default_data_dir()
        if args.data_dir is None:
            ap.error('no "Data Files" given and no Morrowind.ini found in the working folder, its parent, or the '
                     "parent of this script's folder")
    if MAIN_DEPTH == 1:
        TOP_ARGS = args
    if args.scriptfix_report:
        other_actions = ("fix", "full", "all", "sort", "clean", "multipatch", "patch_esm", "play", "play_anyway",
                         "play_force", "scriptfix", "scriptfix_undo", "add_all_esp", "auto_merge", "merge",
                         "merge_plan", "update_saves", "update_saves_undo", "restore", "restore_all", "restore_dates",
                         "restore_unused", "restore_textures", "undo_all", "remove_generated", "repair_sounds",
                         "discard_fix_answers", "clean_up", "clean_up_undo", "longpaths_undo", "update_rules",
                         "rebaseline_hashes", "redundant", "redundant_auto", "asset_check", "cell_conflicts",
                         "header", "trace", "csv", "disable_mismatched", "bug_reports", "cross_cell_unmove")
        conflicts = [name for name in other_actions if getattr(args, name, False)]
        conflicts += [name for name in ("unmerge", "reenable", "redundant_undo") if getattr(args, name, None) is not None]
        if conflicts:
            ap.error("--scriptfix-report runs on its own; run separately: "
                     + ", ".join("--" + name.replace("_", "-") for name in conflicts))
        # A report reads the current order. Skip the normal auto-repair and release steps.
        args.dry_run = True
        MP.READ_ONLY = True
        if not os.path.isdir(args.data_dir):
            ap.error(f"not a folder: {args.data_dir}")
        ENC = mwdialog_tes3.ENC = args.encoding
        cut = truncated_game_files(args)
        report = Report()
        plugins, bsas, _data_dirs = resolve(args, report)
        input_issues = [f"{sev} {plugin}: {message}" for sev, plugin, _topic, _info, message in report.issues]
        if cut:
            input_issues.append("Morrowind.ini's plugin list is cut off. The report covers only the plugins listed and found.")
        for issue in input_issues:
            print(f"--scriptfix-report: {issue}", file=sys.stderr)
        import mwdialog_scriptfix
        return mwdialog_scriptfix.run_scriptfix(args, plugins, bsas, input_issues=input_issues)
    if not os.path.isabs(args.fix_log):   # one fix log for every writer: where the tools keep state (generated\)
        args.fix_log = MP.state_path(os.path.dirname(os.path.abspath(args.data_dir)), args.fix_log)
    if not args.dry_run and os.path.isdir(args.data_dir) and not MP.acquire_game_lock(os.path.dirname(os.path.abspath(args.data_dir))):
        print(MP.RUN_LOCKED_MESSAGE, file=sys.stderr)
        return 1
    if MAIN_DEPTH == 1:
        if args.discard_fix_answers:
            path = MP.state_path(os.path.dirname(os.path.abspath(args.data_dir)), FIX_ANSWERS_FILE)
            if args.dry_run:
                print(f"Dry run: discarding fix answers deferred ({path}).")
            elif os.path.isfile(path):
                os.unlink(path)
                print(f"Discarded saved fix answers in {path}.")
            if not (args.fix or args.patch_esm or args.full or args.all):
                return 0
    ENC = args.encoding
    mwdialog_tes3.ENC = ENC                   # dec/enc/cstr live there
    try:
        _ensure_vortex_paths(args)
    except (MP.VortexPathError, MP.ToolNotFoundError) as e:
        print(str(e), file=sys.stderr)
        return 2
    if MAIN_DEPTH == 1:
        if getattr(args, "data_dir", None) and os.path.isdir(args.data_dir) and not getattr(args, "dry_run", False):
            try:
                drop_vanished_added_masters(args)
            except (OSError, UnicodeError, ValueError) as e:
                print(f"(could not check {ADDED_MASTERS_RECORD}: {e})", file=sys.stderr)
        if getattr(args, "data_dir", None) and os.path.isdir(args.data_dir):
            for line in unfinished_writes(args.data_dir):
                print(line, file=sys.stderr)
        # --play never turns a plugin on (Dej, 2026-12-08): the releases below turn plugins back on by themselves
        play_run = bool(args.play or args.play_anyway or getattr(args, "play_force", False))
        if (getattr(args, "data_dir", None) and os.path.isdir(args.data_dir)
                and args.reenable is None and not args.full and not play_run and preserve_saves(args) != "strict"):
            try:
                release_lost_winners(args)
            except (OSError, UnicodeError) as e:
                print(f"(could not check {DISABLED_RECORD}: {e})", file=sys.stderr)
            if not args.fix and not args.dry_run:  # --fix rebuilds Cell Fixes anyway
                try:
                    release_lost_doubles(args)
                except (OSError, UnicodeError, FormatError) as e:
                    print(f"(could not check {DOUBLED_DELETED_FILE}: {e})", file=sys.stderr)
        if getattr(args, "data_dir", None) and os.path.isdir(args.data_dir) and args.redundant_undo is None \
                and not play_run:
            try:
                release_redundant(args)
            except (OSError, UnicodeError) as e:
                print(f"(could not check {REDUNDANT_RECORD}: {e})", file=sys.stderr)
        if getattr(args, "data_dir", None) and os.path.isdir(args.data_dir) and not (args.full or args.auto_merge):
            pend = read_merge_rebuild(os.path.dirname(os.path.abspath(args.data_dir)))
            if pend:
                print(f"Note: {', '.join(pend)} still contain{'s' if len(pend) == 1 else ''} plugin(s) --redundant "
                      f"turned off ({', '.join(i for v in pend.values() for i in v)}); --auto-merge or --full "
                      f"rebuilds without them.", file=sys.stderr)
    if args.all:
        for flag in INCLUDES["--all"]:
            setattr(args, flag[2:].replace("-", "_"), True)
    if args.play_anyway or getattr(args, "play_force", False):
        args.play = True
    if getattr(args, "capture_logs", False) and not args.play and not args.full:   # --full says so itself
        print("--capture-logs: ignored: it is only used with --play (mwdialog_check.bat --play --capture-logs).",
              file=sys.stderr)
    if getattr(args, "rebaseline_hashes", False):
        if not os.path.isdir(args.data_dir):
            print(f"--rebaseline-hashes: not a folder: {args.data_dir}", file=sys.stderr)
            return 2
        for line in MH.rebaseline(args.data_dir, dry=args.dry_run):
            print(line)
        if not args.dry_run:                      # the plugins as they are now are accepted too
            MH.record_plugins(args.data_dir, read_load_order(args) or [])
            print("  plugin list recorded: --play checks the active plugins against it")
        if not args.play:
            return 0
    if args.full:
        rc = run_full(args)
        saves = os.path.join(os.path.dirname(os.path.abspath(args.data_dir)), "Saves")
        if rc in (None, 0, 1) and not args.dry_run and os.path.isdir(saves) \
                and any(n.lower().endswith(".ess") for n in os.listdir(saves)):
            print("\nSaved games found: running --update-saves is recommended, so they match the new load order.")
        return rc
    if getattr(args, "longpaths_undo", False):
        dd = os.path.abspath(args.data_dir)
        return longpaths_module().undo(os.path.dirname(dd), dd, sys.modules[__name__])
    if getattr(args, "restore_unused", False):
        dd = os.path.abspath(args.data_dir)
        return asset_health_module().restore_unused(os.path.dirname(dd), dd)
    if getattr(args, "repair_sounds", False):
        return run_repair_sounds(args)
    if not REPAIRING_INI and os.path.isdir(args.data_dir) and not (args.add_all_esp and args.sort) \
            and not (args.play or args.play_anyway or getattr(args, "play_force", False)) \
            and not (args.header or args.restore or args.restore_all or args.undo_all or args.restore_dates
                     or args.update_saves_undo):
        cut = truncated_game_files(args)
        if cut:
            last, full, count = cut
            print("=" * 70)
            print(f"Morrowind.ini's plugin list was cut off: it stops after {count} entries at '{last}'"
                  + (f" (the file is '{full}')" if full else "") + ".")
            print(f"The list reached Windows' {INI_SECTION_LIMIT:,}-character ini section limit and Vortex dropped "
                  f"every plugin after that point.")
            if args.update_saves:           # saves are fitted to the load order: never re-sort one to do it
                print("--update-saves: not fitting saves to a cut-off list, and not re-sorting your load order for "
                      "it. Repair the list first (--add-all-esp --sort, or your mod manager), then run this again. "
                      "Nothing was written.")
                print("=" * 70)
                return 2
            if args.dry_run:
                print("--dry-run: not repairing it. Without --dry-run this runs --add-all-esp --sort --yes first.")
                print("=" * 70)
            else:
                print("Repairing it first: --add-all-esp --sort --yes")
                print("=" * 70)
                argv2 = [args.data_dir, "--add-all-esp", "--sort", "--yes",
                         "--fix-log", args.fix_log, "--encoding", args.encoding]
                if args.no_mlox_rules:
                    argv2.append("--no-mlox-rules")
                if args.no_content_order:
                    argv2.append("--no-content-order")
                if args.ini:
                    argv2 += ["--ini", args.ini]
                REPAIRING_INI.append(True)
                try:
                    rc = main(argv2)
                finally:
                    REPAIRING_INI.clear()
                if rc:
                    print(f"(The repair's own checks ended with code {rc}; carrying on.)")
                print("\n" + "=" * 70 + "\nLoad order repaired; now running what was asked.\n" + "=" * 70)
    if not REPAIRING_INI and os.path.isdir(args.data_dir) and not args.sort \
            and not (args.header or args.restore or args.restore_all or args.undo_all or args.restore_dates or args.add_all_esp
                     or args.update_saves_undo):
        split = split_exact_groups(args)
        if split:
            print("=" * 70)
            for src, members, between, fresh in split:
                print(f"[Exact] group at {src} has come apart in the load order: {' / '.join(members)}")
                for m, t in fresh:
                    print(f"  {m} has the date {time.strftime('%Y-%m-%d %H:%M', time.localtime(t))}: it was "
                          f"saved or replaced since the last --sort, so it now loads in the wrong place")
                if between:
                    shown = ", ".join(n for n, _t in between[:4]) + (f" and {len(between) - 4} more" if len(between) > 4 else "")
                    print(f"  loading in between now: {shown}")
            if args.update_saves:           # saves are fitted to the load order: never re-sort one to do it
                print("--update-saves: not re-sorting your load order to fit saves to it. Run --sort first, then "
                      "this again. Nothing was written.")
                print("=" * 70)
                return 2
            if args.dry_run:
                print("--dry-run: not re-sorting. Without --dry-run this runs --sort --yes first.")
                print("=" * 70)
            else:
                print("Putting it back together first: --sort --yes")
                print("=" * 70)
                argv2 = [args.data_dir, "--sort", "--yes", "--fix-log", args.fix_log, "--encoding", args.encoding]
                if args.no_mlox_rules:
                    argv2.append("--no-mlox-rules")
                if args.no_content_order:
                    argv2.append("--no-content-order")
                if args.ini:
                    argv2 += ["--ini", args.ini]
                REPAIRING_INI.append(True)
                try:
                    rc = main(argv2)
                finally:
                    REPAIRING_INI.clear()
                if rc:
                    print(f"(The re-sort's own checks ended with code {rc}; carrying on.)")
                print("\n" + "=" * 70 + "\nLoad order re-sorted; now running what was asked.\n" + "=" * 70)
    if args.play:
        actions = (args.sort, args.add_all_esp, args.clean, args.fix, args.multipatch, args.patch_esm,
                   args.header, args.trace, args.restore, args.restore_all, args.undo_all, args.restore_dates, args.csv,
                   args.clean_up, args.clean_up_undo, args.merge, args.auto_merge, args.merge_plan, args.update_saves, args.update_saves_undo, args.unmerge is not None, args.cell_conflicts, args.reenable is not None, args.remove_generated,
                   args.redundant, args.redundant_auto, args.redundant_undo is not None, args.restore_textures,
                   args.update_rules)
        if not any(actions) and args.dry_run:  # launching deploys the Lua suite first
            print("--play: skipped because of --dry-run.")
            return 0
        if not any(actions):                 # --play on its own: just start the game
            GAME_STARTED.append(True)
            return launch_game(args)
        elif args.dry_run:
            print("--play: skipped because of --dry-run.")
        else:
            PLAY_REQUEST.append(args)        # otherwise start it after the other steps

    if not os.path.isdir(args.data_dir):
        ap.error(f"not a folder: {args.data_dir}")

    if args.header:
        return run_header(args)
    if args.update_rules:
        rc = run_update_rules(args)
        if rc or not (args.sort or args.clean or args.fix or args.multipatch):
            return rc
    if args.restore_dates:
        return restore_dates(args)
    if args.add_all_esp:
        rc = run_add_all_esp(args)
        if rc or args.dry_run or not (args.sort or args.clean or args.fix or args.multipatch):
            return rc
    if args.clean_up_undo:
        return run_clean_up_undo(args)
    if args.clean_up:
        rc = run_clean_up(args)
        if rc or not (args.sort or args.clean or args.fix or args.multipatch):
            return rc
    if args.undo_all:
        return run_undo_all(args)
    if args.reenable is not None:
        return run_reenable(args)
    if args.redundant_undo is not None:
        return run_redundant_undo(args)
    if args.redundant or args.redundant_auto:
        return run_redundant(args)
    if args.remove_generated:
        return run_remove_generated(args)
    if args.restore_textures:
        return run_restore_textures(args)
    if args.restore_all:
        return restore_all(args.data_dir, args.yes, args.fix_log, dry_run=args.dry_run)
    if args.restore:
        return restore_backups(args.restore, args.data_dir)

    if args.update_saves_undo:
        import mwdialog_saves as MS
        return MS.undo(os.path.dirname(os.path.abspath(args.data_dir)))

    if args.update_saves:
        import mwdialog_saves as MS
        try:
            count = MS.parse_count(args.update_saves)
        except ValueError:
            print(f"--update-saves: expected a number of saves or 'all', not {args.update_saves!r}")
            return 2
        data_dir = os.path.abspath(args.data_dir)
        # the order the game loads, which a save's plugin list must match: our load order file says which plugins
        # are on (Morrowind.ini is only written from it at --play, so outside a run it may be cut off), their dates
        # say the order (masters first); resolve() puts our generated patches in an order of its own. This runs
        # before resolve(), which would rebuild an empty load order file from Morrowind.ini.
        game, rc = game_order_for_saves(args, data_dir)
        if game is None:
            return rc
        return MS.update_saves(game, data_dir, os.path.dirname(data_dir), count, dry_run=args.dry_run,
                               archives=active_archives(args))
    report = Report()
    plugins, bsas, data_dirs = resolve(args, report)
    if args.merge_plan:
        import mwdialog_mergeplan as MPL
        data_dir = os.path.abspath(args.data_dir)
        print(f"Reading {len(plugins)} plugins...", file=sys.stderr)
        plan = MPL.recommend(plugins, data_dir, os.path.dirname(data_dir), max(2, args.plan_size),
                             log=lambda s: print(s, file=sys.stderr))
        path = MPL.write_plan(plan, os.path.dirname(data_dir), len(plugins))
        merged = sum(len(g["inputs"]) for g in plan["groups"])
        print(f"Merge plan: {merged} plugin(s) in {len(plan['groups'])} merge(s) would free "
              f"{merged - len(plan['groups'])} slot(s). Report: {path}")
        return 0
    if args.unmerge is not None:
        rc = run_unmerge(args, plugins)
        if rc == 0 and not args.dry_run and not args.no_follow_fix:
            # the merged plugins are back: activate everything and put it in rule order
            print("\n" + "=" * 70 + "\nFOLLOW-UP: --add-all-esp --sort\n" + "=" * 70)
            argv2 = [args.data_dir, "--add-all-esp", "--sort", "--fix-log", args.fix_log, "--encoding", args.encoding]
            if args.yes:
                argv2.append("--yes")
            if args.no_mlox_rules:
                argv2.append("--no-mlox-rules")
            if args.no_content_order:
                argv2.append("--no-content-order")
            if args.ini:
                argv2 += ["--ini", args.ini]
            return main(argv2)
        return rc
    if not args.dry_run and not args.cell_conflicts and (
            args.auto_merge or args.merge or args.fix or args.patch_esm or args.multipatch):
        rc = build_compatibility_guard(args, plugins)
        if rc:
            return rc
        plugins, bsas, data_dirs = resolve(args, report)
    if args.auto_merge:
        rc = run_auto_merge(args, plugins, bsas, data_dirs)
        if rc == 0 and getattr(args, "merged_now", False) and not args.no_follow_fix:
            # the load order changed: rebuild the patches and fix what the new order exposes
            print("\n" + "=" * 70 + "\nFOLLOW-UP: --fix --multipatch with the merged load order\n" + "=" * 70)
            argv2 = [args.data_dir, "--fix", "--multipatch", "--fix-log", args.fix_log, "--encoding", args.encoding]
            if args.yes:
                argv2.append("--yes")
            if args.no_sounds:
                argv2.append("--no-sounds")
            if args.ini:
                argv2 += ["--ini", args.ini]
            return main(argv2)
        return rc
    if args.merge:
        if len(args.merge) < 2:
            ap.error("--merge needs the merged plugin's name and at least one input file or folder")
        return run_merge(args, plugins, bsas, data_dirs)
    if args.cell_conflicts:
        return run_cell_conflicts(args, plugins)
    if args.scriptfix_undo or (args.scriptfix and not args.fix):
        import mwdialog_scriptfix
        if args.scriptfix_undo:
            return mwdialog_scriptfix.undo(args)
        if preserve_saves(args) and not args.dry_run:
            print("--scriptfix: not built (--preserve-saves: it adds script variables a saved game holds values for)")
            return 1
        return mwdialog_scriptfix.run_scriptfix(args, plugins, bsas)
    if args.fix and not args.openmw_cfg and fix_omwaddon_masters(args, plugins) and not args.dry_run:
        if not args.sort and not IN_FULL:                    # their masters may load after them: sort
            print("\n" + "=" * 70 + "\nSORT: plugin headers now name different masters\n" + "=" * 70)
            run_sort(args, resolve(args, Report())[0])
            if getattr(args, "sort_changed", False):
                rc = build_compatibility_guard(args, resolve(args, Report())[0])
                if rc:
                    return rc
        plugins, bsas, data_dirs = resolve(args, report)     # those plugins now find their masters
    if args.sort:
        # Sorting persists the intended order; validate it before any record or patch repairs run.
        run_sort(args, resolve(args, Report())[0])     # every active plugin, our patches included
        if getattr(args, "sort_changed", False) and not args.dry_run and (
                args.fix or args.patch_esm or args.multipatch or not args.no_follow_fix):
            rc = build_compatibility_guard(args, resolve(args, Report())[0])
            if rc:
                return rc
        if getattr(args, "sort_changed", False) and not args.no_follow_fix and not (args.fix and args.multipatch):
            print("\n" + "=" * 70 + "\nFOLLOW-UP: --fix --multipatch with the new load order\n" + "=" * 70)
            args.fix = args.multipatch = True
        if not (args.clean or args.fix or args.multipatch):
            return 0
        plugins, bsas, data_dirs = resolve(args, report)
        if (args.fix or args.patch_esm or args.multipatch) and not hasattr(args, "esm_patch_pos"):
            args.esm_patch_pos = sum(1 for n, _p in plugins if n.lower().endswith(".esm"))
        plugins = fix_scan_plugins(args, plugins) \
            if (args.fix or args.patch_esm or args.multipatch) else plugins
    if args.fix:
        fix_ref_groups(args, plugins)
        fix_cell_layouts(args, plugins)
    if args.fix and fix_long_names(args, plugins, bsas) and not args.dry_run:
        plugins, bsas, data_dirs = resolve(args, report)
    if args.fix and not args.only and not args.no_doubled:
        gone = {n.lower() for n in fix_doubled(args, plugins)}
        if gone:
            plugins = [(n, p) for n, p in plugins if n.lower() not in gone]
            args._cell_ctx = None                  # winners change without them: fix_cell_winners scans again
    if args.fix and not args.only and not args.dry_run and not preserve_saves(args):
        retire_performers_patch(args)     # an earlier version's patch: the mwperformers MWSE mod decides in the game
    if args.fix and args.sort and getattr(args, "sort_changed", False) and not args.dry_run:
        args._cell_ctx = None
        plugins, _bsas, _data_dirs = resolve(args, Report())
        rc = build_compatibility_guard(args, plugins)
        if rc:
            return rc
        plugins, bsas, data_dirs = resolve(args, report)
    if args.fix and not args.only and preserve_saves(args) != "strict":
        rc = fix_cell_winners(args, plugins, report)
        if rc:
            return rc
        args._cell_fixes_ready = not args.dry_run and not defer_generated_fixes(args)
        if IN_FULL and args._cell_fixes_ready:
            # The build can add Cell Fixes to the load order or retire it. The final
            # scan needs the resulting active list, including a retained active patch.
            plugins, bsas, data_dirs = resolve(args, Report())
    loaded_patches = {n.lower() for n, _p in plugins} & {x.lower() for x in OUR_PATCHES}
    if args.fix or args.patch_esm or args.multipatch:   # rebuilt patches excluded; Cell Fixes' deletions still count
        names = [n.lower() for n, _p in plugins]
        if PATCH_NAME.lower() in names:            # where the ESM patch really loads
            args.esm_patch_pos = sum(1 for n in names[:names.index(PATCH_NAME.lower())]
                                     if n not in [x.lower() for x in OUR_PATCHES])
        else:                                      # new: right after the masters
            args.esm_patch_pos = sum(1 for n in names if n.endswith(".esm"))
        plugins = fix_scan_plugins(args, plugins)
    else:
        plugins = filter_cell_fixes(args, plugins)
    if not plugins:
        print("No plugins found.", file=sys.stderr)
        return 2

    only = {o.lower() for o in args.only} if args.only else None
    if args.clean:
        run_clean(args, plugins, only)        # cleaned files are what the checks below see
        if IN_FULL and not (args.fix or args.multipatch or args.patch_esm):
            # --full's clean-only step: its last --fix scans, reports and syncs master sizes after every write
            print("  (--full: no report here; the last step scans the final load order)")
            return 0

    world = scan(args, plugins, bsas, data_dirs, report)
    if FULL_CHECK_SCANS is not None:
        FULL_CHECK_SCANS.append((report, world, plugins))
    if args.trace:
        print("\n" + "=" * 70 + "\nTRACE (load position, plugin: what it does)\n" + "=" * 70)
        for t in sorted(world.trace):
            lines = [x for tt, x in world.trace_log if tt == t]
            print(f"\n{t}:" + ("" if lines else "  not mentioned by any loaded plugin"))
            for x in lines:
                print("  " + x)
            print(f"  -> at the end: {'defined as ' + world.all_ids[t] if t in world.all_ids else 'NOT defined'}, "
                  f"{max(world.placed.get(t, 0), 0)} placed copy/copies")
        print()

    limit = SEV_RANK[args.min_severity]
    hidden = set()      # (plugin, issue label) for master issues the existing patch already fixes
    if args.fix or args.patch_esm or loaded_patches:
        covered = set()
        for pn in (PATCH_NAME, PLACE_PATCH_NAME):       # the patches that fix issues (the others merge or move)
            covered |= patch_contents(os.path.join(args.data_dir, pn))
        for sev, plugin, topic, info, msg in report.issues:
            if covered_by_patches((sev, plugin, topic, info, msg), covered):
                hidden.add((plugin, issue_label(topic, info, msg)))
    issues = [i for i in report.issues
              if SEV_RANK[i[0]] <= limit and (only is None or i[1].lower() in only)
              and not is_our_patch(i[1])
              and (i[1], issue_label(i[2], i[3], i[4])) not in hidden]
    order = {n.lower(): k for k, (n, _p) in enumerate(plugins)}
    issues.sort(key=lambda i: (order.get(i[1].lower(), -1), i[1].lower(), i[2].lower(), SEV_RANK[i[0]], i[3]))

    counts = defaultdict(int)
    last_plugin = last_topic = None
    for sev, plugin, topic, info, msg in issues:
        counts[sev] += 1
        if plugin != last_plugin:
            print(f"\n=== {plugin or '(load order)'} ===")
            last_plugin, last_topic = plugin, None
        if topic != last_topic:
            print(f"  [{topic}]" if topic else "  [file]")
            last_topic = topic
        loc = f" {info}:" if info else ""
        print(f"    {sev:<5}{loc} {msg}")

    print(f"\nLoaded {len(plugins)} plugin(s), {len(world.topics)} topic(s), "
          f"{sum(len(t.infos) for t in world.topics.values())} response(s).")
    print("Found " + ", ".join(f"{counts[s]} {s}" for s in SEVERITIES) + ".")
    if world.persist_mismatch and SEV_RANK["INFO"] > limit:
        print("\nReferences filed as persistent/temporary differently from their master "
              "(left as the mods made them; see them with --min-severity INFO):")
        for plugin in sorted(world.persist_mismatch, key=lambda n: order.get(n.lower(), 0)):
            if only is None or plugin.lower() in only:
                print(f"  {plugin}: {world.persist_mismatch[plugin]}")
    if hidden:
        print(f"({len(hidden)} issue(s) in masters are already fixed by '{PATCH_NAME}' and not listed; "
              f"they are carried over when the patch is rebuilt.)")

    if args.csv and not args.dry_run:
        with open(args.csv, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["severity", "plugin", "topic", "response_id", "message"])
            w.writerows(issues)
        print(f"CSV written to {args.csv}")
    if args.csv and args.dry_run:
        print(f"Dry run: CSV not written to {args.csv}.")

    if (args.fix or args.asset_check or getattr(args, "bug_reports", False)) and not args.dry_run \
            and not getattr(args, "no_bug_reports", False) and only is None:
        try:
            write_bug_reports(args, plugins, report, world)
        except Exception as e:                       # a report is a courtesy: never stop the run for it
            print(f"(bug reports not written: {e})", file=sys.stderr)
    fixed = False
    if args.fix or args.patch_esm:
        fixed = run_fix(args, plugins, bsas, data_dirs, report, world, only, hidden)
    defer_patches = defer_generated_fixes(args)
    if defer_patches:
        print("  Script-fix patch, Multipatch, and MWSE aux/sound cache: deferred to --full's last --fix "
              "(after --clean and the last sort).")
    else:
        if args.fix and only is None and not args.openmw_cfg and not args.no_scriptfix and preserve_saves(args):
            print("\n  Script-fix patch: not rebuilt (--preserve-saves: it adds script variables a saved game holds "
                  "values for)")
        elif args.fix and only is None and not args.openmw_cfg and not args.no_scriptfix and not args.dry_run:
            set_title("mwdialog_check - script-fix patch")
            import mwdialog_scriptfix                     # after the fixes and the auto-merge, before the Multipatch
            sf_plugins, sf_bsas, _dirs = resolve(args, Report())
            if mwdialog_scriptfix.run_scriptfix(args, sf_plugins, sf_bsas, standalone=False) == 2:
                print("  (the script-fix patch was not rebuilt; the rest of --fix is unaffected)")
        if args.multipatch:
            run_multipatch(args, plugins, world)
        if args.fix and only is None and not args.dry_run and not args.openmw_cfg:
            # the MWSE suite's data last, from the load order the game will load - resolve() reads
            # generated\mwdialog_load_order.txt, the list --play gives the game, never a [Game Files] section that
            # Windows may have cut short - with Cell Fixes (rebuilt above), the
            # auto-merge, the sound patch and the Multipatch included - Cell Fixes is the last word on what is where
            # and what is gone. (The --cell-conflicts step of --full runs before any of them are rebuilt.)
            print("\n  Refreshing the MWSE suite's data (mwfloatfix / mwcollide / mwstranded) from the final load order...")
            set_title("mwdialog_check - refreshing suite data")
            try:
                final_plugins, _b, _d = resolve(args, Report())
                run_cell_conflicts(args, final_plugins, aux_only=True)
                write_missing_door_data(args.data_dir, world)
            except (OSError, FormatError, ValueError) as e:
                print(f"  (the suite's data was not refreshed: {e})", file=sys.stderr)

        if args.fix and fixed and not args.dry_run and only is None and not args.openmw_cfg:
            from mwdialog_soundcache import write_sound_cache
            try:
                final_report = Report()
                final_plugins, _bsas, _dirs = resolve(args, final_report)
                if any(issue[0] == "ERROR" for issue in final_report.issues):
                    raise ValueError("the final load order contains missing plugins")
                write_sound_cache(args.data_dir, final_plugins)
            except (OSError, FormatError, ValueError) as e:
                print(f"  sound cache: NOT written ({e})", file=sys.stderr)
                return 2

    # after every plugin write in this run (clean, in-place fixes, generated patches): MAST DATA sizes last
    if not args.dry_run and (args.fix or args.clean or args.multipatch or args.patch_esm):
        try:
            final_plugins, _bsas, _dirs = resolve(args, Report())
        except (OSError, FormatError, ValueError):
            final_plugins = plugins
        sync_master_sizes_now(args, filter_cell_fixes(args, final_plugins), world)

    return 1 if counts["ERROR"] else 0


def write_bug_reports(args, plugins, report, world, *, section="mwdialog_check"):
    """Write only plugin-intrinsic and declared-master findings, not unrelated mod interactions."""
    import mwdialog_bugreports

    ah = asset_health_module()
    data_dir = os.path.abspath(args.data_dir)
    game_dir = os.path.dirname(data_dir)
    names = {n.lower(): (n, p) for n, p in plugins}
    per = mwdialog_bugreports.collect(
        sys.modules[__name__], plugins, report, world,
        placeholders_active=bool(getattr(args, "fix", False) and not getattr(args, "no_placeholders", False)),
        esm_patch_active=bool(getattr(args, "fix", False) or getattr(args, "patch_esm", False)),
    )
    # the scan saw every plugin: one that is clean now loses an old section. Asset findings live in
    # their own section so a later --fix / --all pass without --asset-check does not wipe them.
    asset_section = f"{section} (assets)"
    conflict_section = f"{section} (conflicts)"
    written = cleared = 0
    for low, (name, path) in names.items():
        if OUR.is_generated_name(name) or low in NOT_A_MOD:
            continue
        d = per.get(low)
        lines, asset_lines, conflict_lines = [], [], []
        if d:
            for title, key in (("Errors (the game reports these, or the content breaks)", "ERROR"),
                               ("Warnings", "WARN"),
                               (f"Repaired by {section} --fix (the author may want to fix these in the plugin)",
                                "repaired")):
                if d[key]:
                    unique = sorted(set(d[key]))
                    lines.append(f"{title}: {len(unique)}")
                    lines += unique[:300]
                    lines.append("")
            if d.get("missing"):
                unique = sorted(set(d["missing"]))
                asset_lines.append(f"Files the plugin needs that no mod provides: {len(unique)}")
                asset_lines += unique[:300]
                asset_lines.append("")
            if d.get("conflicts"):
                unique = sorted(set(d["conflicts"]))
                conflict_lines.append(f"Compatibility notes (not this plugin's own defects): {len(unique)}")
                conflict_lines += unique[:300]
                conflict_lines.append("")
        out = ah.bug_report_path(data_dir, game_dir, name, sys.modules[__name__])
        head = ah.bug_report_header(path, sys.modules[__name__])
        if lines or os.path.exists(out):
            ah.update_bug_report(out, section, head, lines)
        if getattr(args, "asset_check", False) and (asset_lines or os.path.exists(out)):
            ah.update_bug_report(out, asset_section, head, asset_lines)
        if conflict_lines or os.path.exists(out):
            ah.update_bug_report(out, conflict_section, head, conflict_lines)
        has_out = bool(lines or conflict_lines or (getattr(args, "asset_check", False) and asset_lines))
        written += has_out
        cleared += not has_out
    if getattr(args, "asset_check", False):
        for key, d in sorted((k, v) for k, v in per.items() if isinstance(k, tuple) and k[0] == "__package__"):
            _kind, mod_dir, mod_label = key
            if not d.get("missing"):
                continue
            unique = sorted(set(d["missing"]))
            pkg_lines = [f"Files the mod needs that no mod provides: {len(unique)}"] + unique[:300] + [""]
            head = [f"Bug report for {mod_label}",
                    f"Mod: {mod_label} (package-wide files, not an individual plugin)",
                    f"Generated {time.strftime('%Y-%m-%d %H:%M')} by {section}.",
                    "Paths are relative to Data Files."]
            ah.update_bug_report(ah.package_bug_report_path(mod_dir, mod_label), asset_section, head, pkg_lines)
            written += 1
    if written or cleared:
        print(f"\nBug reports: {written} plugin(s) have <plugin>.bugreport.txt in their mod folder (or in "
              f"bugreports\\)" + (f"; {cleared} cleared" if cleared else "") + ".")



MAIN_DEPTH = 0
TOP_ARGS = None


def apply_load_order_to_ini(args):
    """At the end of a run that changed mwdialog_load_order.txt (a sort, --add-all-esp, a merge, a plugin
    turned off...), write it into Morrowind.ini's [Game Files] too: tools that read the ini, like MGE XE's
    distant land generator, then see the same load order. Plugins that aren't in Data Files are left out."""
    if args is None or getattr(args, "dry_run", False) or getattr(args, "plugins", None) or getattr(args, "openmw_cfg", None):
        return
    game_dir = os.path.dirname(os.path.abspath(args.data_dir))
    if game_dir not in LOAD_ORDER_WRITTEN:
        return
    ini = default_ini(args)
    order = read_load_order(args)
    if not order or not os.path.isfile(ini):
        return
    lookup = index_dir(os.path.abspath(args.data_dir))
    order = [n for n in order if n.lower() in lookup]
    if [n.lower() for n in ini_game_files(ini)] == [n.lower() for n in order]:
        return
    bak = write_ini_game_files(ini, order)
    print(f"\nMorrowind.ini's [Game Files] updated from {LOAD_ORDER_FILE} ({len(order)} plugins; previous ini kept "
          f"as {bak}), so MGE XE's distant land generator and other tools see this load order.")


def main(argv=None):
    MT.install()
    raw = sys.argv[1:] if argv is None else list(argv)
    if '--version' in raw:
        parse_check_argv(raw)  # argparse --version prints and exits; no lock needed
    dry_flag = "--dry-run"
    dry_run = any(len(arg) > 2 and dry_flag.startswith(arg) for arg in raw)
    if not dry_run and not MP.acquire_run_lock():
        print(MP.RUN_LOCKED_MESSAGE, file=sys.stderr)
        return 1
    previous_read_only = MP.READ_ONLY
    MP.READ_ONLY = previous_read_only or dry_run
    global MAIN_DEPTH
    MAIN_DEPTH += 1
    finished = False
    try:
        rc = _main(argv)
        finished = True
        return rc
    finally:
        MAIN_DEPTH -= 1
        if MAIN_DEPTH == 0:
            if finished:
                # only a run that ended normally writes its load order into Morrowind.ini; after a crash or
                # Ctrl-C the list may be half done (mwdialog_load_order.txt keeps it; --play writes it in)
                try:
                    apply_load_order_to_ini(TOP_ARGS)
                except (OSError, UnicodeError) as e:
                    print(f"\nCould not update Morrowind.ini's [Game Files]: {e}", file=sys.stderr)
            elif TOP_ARGS is not None and LOAD_ORDER_WRITTEN:
                print(f"\nThe run stopped early: Morrowind.ini's [Game Files] was NOT updated from "
                      f"{LOAD_ORDER_FILE}.", file=sys.stderr)
            LOAD_ORDER_WRITTEN.clear()
            # a run that built our patches records the plugins they were built for (--play checks them)
            if finished and MH.WROTE and TOP_ARGS is not None and not getattr(TOP_ARGS, "dry_run", False):
                try:
                    MH.record_plugins(TOP_ARGS.data_dir, read_load_order(TOP_ARGS) or [])
                except (OSError, UnicodeError, ValueError) as e:
                    print(f"\nCould not record the plugin list for --play: {e}", file=sys.stderr)
            MH.WROTE.clear()
            MP.release_game_locks()
            if "mwdialog_assets" in sys.modules:
                sys.modules["mwdialog_assets"].broken_models_notice()
            try:
                if TOP_ARGS is not None and not TOP_ARGS.dry_run:
                    cap_fix_log(TOP_ARGS)
            except OSError as e:
                print(f"\nCould not trim the fix log: {e}", file=sys.stderr)
        MP.READ_ONLY = previous_read_only


def finish_requested_play(rc):
    if not PLAY_REQUEST:
        return rc
    if rc not in (None, 0, 1):
        print("--play: not starting because the requested checks failed.", file=sys.stderr)
        return rc
    play_rc = launch_game(PLAY_REQUEST[0])
    return rc if play_rc == 0 else play_rc


if __name__ == "__main__":
    rc = finish_requested_play(main())
    # started from Explorer or a shortcut (the batch file says so): keep the window open - but only when the
    # output is on screen; redirected to a file, nobody would see the prompt and it would just hang
    # (and not after starting the game: there's nothing to read, the game is what you're waiting for)
    # a clean run just exits; the window stays open only when there is something to read
    if os.environ.get("MWDIALOG_PAUSE") and (rc or 0) != 0 and not PLAY_REQUEST and not GAME_STARTED and sys.stdout.isatty() and sys.stdin.isatty():
        what = {0: "done", 1: "done, issues reported"}.get(rc or 0, "failed")
        try:
            input(f"\n==== finished: exit code {rc or 0} ({what}) ====\nPress Enter to close this window.")
        except (EOFError, KeyboardInterrupt):
            pass
    sys.exit(rc)
