"""mwdialog_ourplugins.py - the plugins these tools generate, declared once.

Every module that has to know which plugins are ours (to leave them out as input, to place them at the end of the
load order, to set them aside) takes the names from here. Add a new generated plugin to this file only: put its name
in the right list below and every consumer picks it up. Imports nothing, so any module can use it.

  GENERATED_PLUGINS  every plugin file name these tools write (one list, any case matches)
  EARLY_PATCHES      the ones that load early on purpose (right after the masters)
  TAIL_ORDER         the ones that load at the end of the load order, in the order they load
  PATCH_PLUGINS      GENERATED_PLUGINS without the merge outputs (MERGE_OUTPUTS: the AutoMerge)
  tail_start(order)  the index where the TAIL_ORDER patches start in a load order (len(order) when none is listed)
  is_generated_plugin(name, header_author=None, merge_record=None)
                     a name in the list, a recorded merge output, a merge-plan output, or a header author that
                     starts with MWDIALOG_AUTHOR
"""

# --- the names (each string appears here and nowhere else in the code) ---------------------------------------------
ESM_FIXES_PATCH = "mwdialog_check - ESM fixes.esp"                 # fixes for .esm records; loads right after the masters
CELL_WINNER_PATCH = "mwdialog_check Cell Fixes.esp"                # the cell winner patch (--fix)
PERFORMER_PATCH = "mwdialog_check Performers Patch.esp"            # an earlier version's; --fix sets it aside
PLACE_PATCH_NAME = "mwdialog_check PlaceholderCell ESP Patch.esp"  # placeholder coins and the hidden cell
SCRIPTFIX_NAME = "mwdialog_check - MWScriptFix.esp"                # the recompiled scripts
MULTI_PATCH_NAME = "mwdialog_check Multipatch.esp"                 # merged leveled lists and the rest; always last
AUTO_MERGE_NAME = "mwdialog_check AutoMerge.esp"                   # --auto-merge's output (rebuilt each run)
OLD_SCRIPTFIX_NAME = "mwdialog_check - MWSoundFix.esp"             # SCRIPTFIX_NAME before it was renamed
MERGE_PLAN_PREFIX = "mwdialog_check Merge "                        # --merge-plan outputs: "<prefix>NN - label.esp"

MWDIALOG_AUTHOR = "mwdialog_check"                                 # the TES3 header author of every plugin we write

# --- the lists ----------------------------------------------------------------------------------------------------
EARLY_PATCHES = (ESM_FIXES_PATCH,)

# The end of the load order, first to last: the auto-merge, then the other patches, the Multipatch last.
TAIL_ORDER = (AUTO_MERGE_NAME, PERFORMER_PATCH, CELL_WINNER_PATCH, PLACE_PATCH_NAME, SCRIPTFIX_NAME, MULTI_PATCH_NAME)

GENERATED_PLUGINS = EARLY_PATCHES + TAIL_ORDER + (OLD_SCRIPTFIX_NAME,)

# The merge outputs among them: they hold other plugins' records, so (unlike the patches) a fix can still be made
# in one in place until the next --auto-merge rebuilds it.
MERGE_OUTPUTS = (AUTO_MERGE_NAME,)
# GENERATED_PLUGINS without the merge outputs: the patches these tools rebuild from scratch (is_our_patch, OUR_PATCHES).
PATCH_PLUGINS = tuple(x for x in GENERATED_PLUGINS if x not in MERGE_OUTPUTS)

GENERATED_LOWER = frozenset(x.lower() for x in GENERATED_PLUGINS)
EARLY_LOWER = frozenset(x.lower() for x in EARLY_PATCHES)
PATCH_LOWER = frozenset(x.lower() for x in PATCH_PLUGINS)


def merge_plan_name(number, label):
    """The file name of --merge-plan's merge number `number` (1-based) for `label`."""
    return f"{MERGE_PLAN_PREFIX}{number:02d} - {label}.esp"


def tail_after(name):
    """The TAIL_ORDER names that load after `name` (an empty tuple when it isn't in TAIL_ORDER)."""
    low = [x.lower() for x in TAIL_ORDER]
    key = (name or "").lower()
    return TAIL_ORDER[low.index(key) + 1:] if key in low else ()


def tail_start(order, extra=()):
    """The index in a load order (a list of plugin names) where the tail starts: our final patches (TAIL_ORDER) and
    `extra` (the other plugins the sort puts last: XE Sky Variations, our merges); the first one listed, or
    len(order) when none is. A plugin put back into the list goes in before this, never among them."""
    low = {x.lower() for x in TAIL_ORDER} | {x.lower() for x in extra}
    return next((i for i, n in enumerate(order) if (n or "").lower() in low), len(order))


def _as_text(value):
    if isinstance(value, (bytes, bytearray)):
        return bytes(value).decode("cp1252", "replace")
    return value or ""


def is_patch_name(name):
    """True when `name` is one of PATCH_PLUGINS: a patch rebuilt from scratch (not a merge output)."""
    return _as_text(name).lower() in PATCH_LOWER


def is_generated_name(name):
    """True when `name` is one of GENERATED_PLUGINS or a --merge-plan output (any case)."""
    low = _as_text(name).lower()
    return low in GENERATED_LOWER or (low.startswith(MERGE_PLAN_PREFIX.lower()) and low.endswith((".esp", ".esm")))


def is_generated_plugin(name, header_author=None, merge_record=None):
    """Is this plugin one these tools generated? True for a name in GENERATED_PLUGINS, a --merge-plan output, a name
    recorded as one of our merges (merge_record: the merge record, or any collection of names) or a plugin whose
    TES3 header author starts with MWDIALOG_AUTHOR (str or bytes). No file is read."""
    if is_generated_name(name):
        return True
    low = _as_text(name).lower()
    if merge_record and low in {_as_text(k).lower() for k in merge_record}:
        return True
    author = _as_text(header_author).strip("\0 ").lower()
    return bool(author) and author.startswith(MWDIALOG_AUTHOR.lower())


def generated_lower(merge_record=None, extra=(), names=()):
    """The set of lowercase names to skip: GENERATED_PLUGINS, the recorded merges, any `extra` names and those of
    `names` (the plugins in a load order) that is_generated_name says are ours (a merge-plan output)."""
    return set(GENERATED_LOWER) | {_as_text(k).lower() for k in (merge_record or ())} \
        | {_as_text(k).lower() for k in extra} | {_as_text(k).lower() for k in names if is_generated_name(k)}