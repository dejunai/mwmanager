"""mwdialog_fullreport.py - the report --full prints when its error gate stops the run.

The gate itself stays in mwdialog_check.full_check: it stops before automerge while an error is left that the
last --fix would not repair. This module explains the stop. Every ERROR of the check that just ran gets one
Finding (mwdialog_check._classify_errors says how the last --fix treats it), and the findings are grouped by plugin,
then by the installed master version it points into, then by status and repair action:

  queued       the last --fix repairs it (nothing is written for it yet, and automerge has not run)
  declined     the tool will not repair it because the repair could break gameplay (the reason is given)
  unresolved   no safe automatic repair exists; the ids are listed
  decide       nothing is changed; the report gives the facts (active references) for Dej to decide

Repairs are classified by CLASSIFIERS: functions (ctx, issue, route) -> [Finding] or None, tried first. A new kind of
repair (the dialogue response chain: a deleted response and the PNAM/NNAM links that point at it are one repair)
adds a classifier with register_classifier() and a heading in ACTION_HEADINGS, and needs nothing else here.

Rules the report keeps: an .esm is never offered as a plugin to turn off; a plugin is only suggested for
deactivation after its active dependents (plugins that list it as a master, directly or through another one) are
named; stale master references are remapped only when one same object stands in the same cell, otherwise the
edit is removed and the report says why; a weapon (or other item) override takes the valid enchantment or script
from the version it overrides when there is one, and an override no other record owns is kept (only the dead
pointer goes) with its active references listed before the override itself is offered for removal.
Generated plugins (mwdialog_ourplugins) are never counted as dependents or consumers."""
import os
import re
import sys
from collections import OrderedDict, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mwdialog_ourplugins as OUR  # noqa: E402

QUEUED, DECLINED, UNRESOLVED, DECIDE = "queued", "declined", "unresolved", "decide"
STATUS_ORDER = (DECLINED, UNRESOLVED, DECIDE, QUEUED)
STATUS_TITLES = {
    QUEUED: "queued - the last --fix repairs these (nothing is written for them yet)",
    DECLINED: "declined - repairing these could break gameplay",
    UNRESOLVED: "unresolved - no safe automatic repair (ids listed)",
    DECIDE: "your call - nothing is changed for these",
}
SHOWN_IDS = 4                 # ids named per action line
MAX_LINES = 90                # the report's own length; the full list is in mwdialog_report.txt
CLASSIFIERS = []              # extra classifiers (see the module doc)
ACTION_HEADINGS = {}          # action key -> heading, for classifiers that register one

ID_RE = re.compile(r"(?:^|.*\s)'(.+?)' doesn't exist")   # an id may hold an apostrophe (Ra'Virr)
QUOTED_RE = re.compile(r"'[^']*'")


def register_classifier(fn, headings=None):
    """Add a classifier (ctx, issue, route) -> [Finding] or None; it runs before the built-in one."""
    if fn not in CLASSIFIERS:
        CLASSIFIERS.append(fn)
    ACTION_HEADINGS.update(headings or {})


class Finding:
    """One error and what happens to it. `action` is the grouping key (also the heading unless ACTION_HEADINGS
    has one); `what` names the record or id; `reason` says why it was declined or left."""

    def __init__(self, plugin, master, status, action, what="", reason="", issue=None):
        self.plugin, self.master, self.status = plugin, master, status
        self.action, self.what, self.reason, self.issue = action, what, reason, issue
        self.passed_gate = False      # declined, yet not counted by the gate (its plugin has other repairs)


def generic(text):
    """An action text without its ids, so findings that differ only by id group together."""
    return QUOTED_RE.sub("<id>", text or "")


def pct(verdict):
    return int(round((verdict.get("confidence") or 0) * 100))


class Context:
    def __init__(self, mw, report, world, plugins):
        self.mw, self.report, self.world, self.plugins = mw, report, world, plugins
        self.verdicts = getattr(world, "master_verdicts", None) or {}
        self.declined = defaultdict(list)       # (plugin lower, issue label or message) -> [(op, text)]
        for plugin, op, text, label in getattr(world, "declined_fixes", None) or ():
            self.declined[(plugin.lower(), label)].append((op, text))

    # ---- names -----------------------------------------------------------------------------------------------
    def display(self, lower):
        path = self.world.paths.get(lower)
        return os.path.basename(path) if path else lower

    def is_generated(self, name):
        return bool(OUR.is_generated_name(name))

    # ---- the master an error points into ---------------------------------------------------------------------
    def master_for(self, issue):
        w = self.world
        plugin = issue[1]
        pl = plugin.lower()
        masters = list(getattr(w, "masters", {}).get(pl, []))
        related, hint = self.report.bug_context.get(issue, (None, None))
        if hint:
            return next((m for m in masters if m.lower() == hint), hint)
        for name in masters:                      # the master that last defined or deleted the id
            if related and name.lower() in related:
                return name
        worst = None
        for (p, m), v in self.verdicts.items():
            if p == pl and v.get("kind") != "matches" and (worst is None or v.get("confidence", 0) > worst[1]):
                worst = (m, v.get("confidence", 0))
        if worst:
            return next((m for m in masters if m.lower() == worst[0]), worst[0])
        return ""

    def master_text(self, plugin, master):
        if not master:
            return "its own records"
        ml, pl = master.lower(), plugin.lower()
        parts = []
        size = getattr(self.world, "file_sizes", {}).get(ml)
        if size is None:
            try:
                size = os.path.getsize(self.world.paths[ml])
            except (KeyError, OSError):
                size = None
        if size is not None:
            parts.append(f"installed version: {size:,} bytes")
        v = self.verdicts.get((pl, ml))
        if v:
            orig = v.get("original_size")
            if orig is not None and orig != size:
                parts.append(f"plugin made for the {orig:,}-byte one")
            if v.get("obsolete"):
                parts.append("obsolete: the installed master already has its changes")
            elif v.get("kind") and v["kind"] != "matches":
                parts.append(f"rated '{v['kind']}'" + (f" ({pct(v)}%)" if v["kind"] == "different mod" else ""))
        return f"into {master} [{'; '.join(parts)}]" if parts else f"into {master}"

    def verdict_for(self, plugin, master):
        return self.verdicts.get((plugin.lower(), (master or "").lower()))

    # ---- who uses what -----------------------------------------------------------------------------------------
    def dependents(self, plugin):
        """Active plugins that list `plugin` as a master, directly or through another dependent (generated
        plugins are left out: they are rebuilt)."""
        w = self.world
        seen, out = {plugin.lower()}, []
        grew = True
        while grew:
            grew = False
            for name in w.loaded:
                if name in seen or self.is_generated(self.display(name)):
                    continue
                if any(m.lower() in seen for m in w.masters.get(name, [])):
                    seen.add(name)
                    out.append(self.display(name))
                    grew = True
        return out

    def consumers(self, rid, oid):
        """What still uses an id: (copies placed in the world, plugins that hold or list it, a script acts on it)."""
        w = self.world
        holders = sorted({self.display(w.loaded[i]) for i in w.obj_used_at.get(rid, ()) if i < len(w.loaded)
                          and not self.is_generated(self.display(w.loaded[i]))})
        scripted = False
        try:
            scripted = bool(w.script_acts_on(oid))
        except (AttributeError, TypeError):
            pass
        return max(0, w.placed.get(rid, 0)), holders, scripted


# ---- the built-in classifier ---------------------------------------------------------------------------------

def _missing_id(msg):
    mo = ID_RE.search(msg or "")
    return mo.group(1) if mo else ""


def _ref_findings(ctx, issue, base):
    """A stale master reference: remapped only when one same object stands in the same cell, else the edit goes."""
    out = ctx.world.ref_outcomes.get(ctx.mw.issue_label(issue[2], issue[3], issue[4])) if hasattr(
        ctx.world, "ref_outcomes") else None
    if not out:
        return None
    what = f"{out['object']} (reference #{out['ref']}, {out['cell']})"
    if out["kind"] == "remap":
        return [Finding(*base, "remap", what + f" -> #{out['new']}", issue=issue)]
    if out["deleted"]:
        why = "the edit deletes it"
    elif out["no_position"]:
        why = "the edit has no position to match a same object by"
    elif out["near"] > 1:
        why = f"{out['near']} same objects stand near it, so none can be told apart"
    elif out["same_in_cell"]:
        why = "the same object stands in that cell, but not where the edit puts it"
    else:
        why = "no same object stands in that cell"
    return [Finding(*base, "drop-ref", what, reason=why, issue=issue)]


def _item_findings(ctx, issue, detail, base):
    plugin, master = issue[1], base[1]
    action, det = detail
    if not det:
        return [Finding(plugin, master, QUEUED, "text:" + generic(action), _missing_id(issue[4]) or issue[4], issue=issue)]
    kind, what = det["kind"], det.get("field") == "SCRI" and "script" or "enchantment"
    rec = f"{det['tag']} {det['id']}"
    if kind == "inherit":
        return [Finding(plugin, master, QUEUED, f"inherit-{what}:{det['source']}", f"{rec}: {det['value']} -> {det['use']}",
                        issue=issue)]
    if kind == "no-field":
        return [Finding(plugin, master, QUEUED, f"no-{what}:{det['source']}", f"{rec}: {det['value']}", issue=issue)]
    if kind == "none-working":
        return [Finding(plugin, master, QUEUED, f"none-{what}", f"{rec}: {det['value']}", issue=issue)]
    if kind == "drop-item":
        return [Finding(plugin, master, QUEUED, "drop-item", f"{rec}: {det['value']}", issue=issue)]
    # orphan: no surviving record owns the id. The pointer goes (the item stays); the consumers are the facts
    out = [Finding(plugin, master, QUEUED, f"orphan-{what}", f"{rec}: {det['value']}", issue=issue)]
    placed, holders, scripted = ctx.consumers(det["rid"], det["id"])
    uses = []
    if placed:
        uses.append(f"placed {placed} time(s)")
    if holders:
        uses.append("held or listed by " + ", ".join(holders[:4]) + (f" and {len(holders) - 4} more" if len(holders) > 4 else ""))
    if scripted:
        uses.append("a script or dialogue result acts on it")
    if uses:
        out.append(Finding(plugin, master, DECIDE, "orphan-used", f"{rec}", reason="active: " + "; ".join(uses),
                           issue=issue))
    elif plugin.lower().endswith(".esm"):
        out.append(Finding(plugin, master, DECIDE, "orphan-unused-master", rec, issue=issue))
    else:
        out.append(Finding(plugin, master, DECIDE, "orphan-unused", rec, issue=issue))
    return out


def classify_builtin(ctx, issue, route):
    mw = ctx.mw
    sev, plugin, topic, info, msg = issue
    pl = plugin.lower()
    master = ctx.master_for(issue)
    base = (plugin, master, QUEUED)
    label = mw.issue_label(topic, info, msg)
    held = ctx.declined.get((pl, label)) or ctx.declined.get((pl, msg))
    if held and (not route or route[0] == "plugin"):
        # the master guard held this repair back. (An error in a plugin that has other pointer fixes passes the gate
        # on those; the report still says this one is not repaired.)
        op, text = held[0]
        v = ctx.verdict_for(plugin, master)
        why = (f"{plugin} was made for a different '{master}' than the installed one ({pct(v)}% sure): "
               f"changing it against the installed master could point at the wrong object") if v else \
            "the plugin was made for a different master than the installed one"
        out = Finding(plugin, master, DECLINED, "held:" + generic(text), info or _missing_id(msg) or msg, reason=why,
                      issue=issue)
        out.passed_gate = bool(route)
        return [out]
    if route:
        kind, detail = route
        if kind == "plan":
            op, text = detail
            found = _ref_findings(ctx, issue, base) if op in ("remap_ref", "drop_ref") else None
            return found or [Finding(plugin, master, QUEUED, "plan:" + generic(text), info or _missing_id(msg), issue=issue)]
        if kind == "item":
            return _item_findings(ctx, issue, detail, base)
        if kind == "plugin":
            return [Finding(plugin, master, QUEUED, "plugin", info or _missing_id(msg), issue=issue)]
        if kind == "covered":
            return [Finding(plugin, master, QUEUED, "covered", info or _missing_id(msg), issue=issue)]
        if kind == "early":
            return [Finding(plugin, master, QUEUED, "early", info or _missing_id(msg), issue=issue)]
    why = getattr(ctx.world, "unfixable", {}).get(pl)
    if why:
        return [Finding(plugin, master, DECLINED, "unfixable", msg, reason=why, issue=issue)]
    if not pl.endswith(mw.FIXABLE_EXT) and "isn't defined yet" in msg:
        return [Finding(plugin, master, DECLINED, "master-early", info or msg,
                        reason="a master loads before any patch, so a patch cannot define the object earlier, and "
                               "masters are never edited", issue=issue)]
    return [Finding(plugin, master, UNRESOLVED, "unresolved", _missing_id(msg) or msg, issue=issue)]


def heading(action):
    if action in ACTION_HEADINGS:
        return ACTION_HEADINGS[action]
    key, _, arg = action.partition(":")
    fixed = {
        "remap": "remap the edit to the master's current reference (the same object, alone in that cell near the edit)",
        "drop-ref": "remove the edit (the master no longer has that reference, and no single same object can stand in)",
        "plugin": "repaired with the plugin's other pointer fixes",
        "covered": "already in an existing generated patch (rebuilt on the last --fix)",
        "early": "define or place the object early, in the ESM fixes patch",
        "drop-item": "remove the missing item from the inventory (the Multipatch; the mod is not changed)",
        "none-enchantment": "remove the dead enchantment pointer (no earlier version has a working one; the item stays)",
        "none-script": "remove the dead script pointer (no earlier version has a working one; the item stays)",
        "orphan-enchantment": "remove the dead enchantment pointer, keep the item (no other plugin defines it)",
        "orphan-script": "remove the dead script pointer, keep the item (no other plugin defines it)",
        "orphan-used": "no other record defines these items (the plugin's own, or overrides of records that are gone) "
                       "and they are in use: kept, only the dead pointer goes",
        "orphan-unused": "no other record defines these items (the plugin's own, or overrides of records that are gone) "
                         "and nothing uses them: you can remove them from the plugin (not done)",
        "orphan-unused-master": "no other record defines these items and nothing uses them, but they are in a master, "
                                "which is never edited",
        "unfixable": "left alone: the plugin cannot be repaired automatically",
        "master-early": "a master places an object before it is defined",
        "unresolved": "no automatic repair exists for these",
    }
    if key in fixed:
        return fixed[key]
    if key == "inherit-enchantment":
        return f"inherit the valid enchantment from {arg} (the version this plugin overrides)"
    if key == "inherit-script":
        return f"inherit the valid script from {arg} (the version this plugin overrides)"
    if key == "no-enchantment":
        return f"remove the dead enchantment pointer ({arg}, the version it overrides, has none)"
    if key == "no-script":
        return f"remove the dead script pointer ({arg}, the version it overrides, has none)"
    if key in ("plan", "text"):
        return arg[:1].upper() + arg[1:]
    if key == "held":
        return "not applied: " + arg
    return action


# ---- grouping and text ---------------------------------------------------------------------------------------

def classify_all(ctx, rows):
    findings = []
    for issue, route in rows:
        got = None
        for fn in CLASSIFIERS:
            got = fn(ctx, issue, route)
            if got:
                break
        findings += got or classify_builtin(ctx, issue, route)
    return findings


def group(findings):
    """{plugin: {master: {status: {action: [Finding]}}}}, plugins and masters in first-seen order."""
    tree = OrderedDict()
    for f in findings:
        tree.setdefault(f.plugin, OrderedDict()).setdefault(f.master, {}).setdefault(f.status, OrderedDict()) \
            .setdefault(f.action, []).append(f)
    return tree


def obsolete_candidates(ctx, plugins):
    """Plugins of the report that look obsolete (their master was updated, or is a different mod) with the active
    plugins that depend on them. An .esm is never offered. [(plugin, why, [dependents])]"""
    out = []
    for plugin in plugins:
        pl = plugin.lower()
        if not pl.endswith(".esp") or ctx.is_generated(plugin):
            continue
        for (p, m), v in ctx.verdicts.items():
            if p != pl:
                continue
            master = ctx.display(m)
            if v.get("obsolete"):
                why = f"its changes to '{master}' are already in the installed '{master}'"
            elif v.get("none_left") == 0:
                why = f"nothing it changes in '{master}' exists any more and it has nothing of its own"
            elif v.get("kind") == "different mod":
                why = f"made for a different '{master}' than the installed one ({pct(v)}% sure)"
            else:
                continue
            out.append((plugin, why, ctx.dependents(plugin)))
            break
    return out


def build_lines(ctx, rows):
    """The report's lines (unwrapped; the caller prints them)."""
    findings = classify_all(ctx, rows)
    n_err = len(rows)
    counts = defaultdict(set)
    for f in findings:
        counts[f.status].add(id(f.issue))
    tree = group(findings)
    lines = ["Automerge has NOT run: it is still pending, and this stop skipped it. Nothing was merged. Nothing "
             "below is applied yet (the repairs run on the last --fix, after the gate passes)."]
    parts = []
    for st, word in ((QUEUED, "queued for the last --fix"), (DECLINED, "declined (could break gameplay)"),
                     (UNRESOLVED, "unresolved")):
        if counts[st]:
            parts.append(f"{len(counts[st])} {word}")
    only_decide = len(counts[DECIDE])
    passed = {id(f.issue) for f in findings if f.status == DECLINED and f.passed_gate}
    lines.append(f"Errors by plugin, installed master version and repair ({n_err} total): " + (", ".join(parts) or "none")
                 + (f"; {only_decide} item(s) need your decision" if only_decide else "") + ".")
    body = []
    for plugin, masters in tree.items():
        body.append(f"{plugin}")
        for master, statuses in masters.items():
            body.append(f"  {ctx.master_text(plugin, master)}")
            for st in STATUS_ORDER:
                actions = statuses.get(st)
                if not actions:
                    continue
                body.append(f"    {STATUS_TITLES[st]}:")
                for action, fs in actions.items():
                    ids = []
                    for f in fs:
                        if f.what and f.what not in ids:
                            ids.append(f.what)
                    shown = ", ".join(ids[:SHOWN_IDS]) + (f" and {len(ids) - SHOWN_IDS} more" if len(ids) > SHOWN_IDS else "")
                    reasons = []
                    for f in fs:
                        if f.reason and f.reason not in reasons:
                            reasons.append(f.reason)
                    if len(reasons) > 1:           # each id has its own reason: say it beside the id
                        shown = ", ".join(f"{f.what} ({f.reason})" if f.reason else f.what for f in fs[:SHOWN_IDS]) + (
                            f" and {len(fs) - SHOWN_IDS} more" if len(fs) > SHOWN_IDS else "")
                        reasons = []
                    body.append(f"      {len(fs)}x {heading(action)}" + (f": {shown}" if shown else ""))
                    for r in reasons[:3]:
                        body.append(f"         why: {r}")
    lines += body
    if passed:
        lines.append(f"Note: {len(passed)} declined error(s) above were not counted as unfixable, because their plugin "
                     f"has other repairs queued; the repair for them was held back all the same.")
    obs = obsolete_candidates(ctx, list(tree))
    if obs:
        lines.append("Plugins that look obsolete (a suggestion only; the load order is not changed here, and a master "
                     "is never suggested):")
        for plugin, why, deps in obs:
            if deps:
                lines.append(f"  {plugin}: {why}. Active dependents: {', '.join(deps[:6])}"
                             + (f" and {len(deps) - 6} more" if len(deps) > 6 else "")
                             + ". Turning it off turns them off too, so keep it unless you want those gone.")
            else:
                lines.append(f"  {plugin}: {why}. No active plugin depends on it, so you can turn it off.")
    if len(lines) > MAX_LINES:
        extra = len(lines) - MAX_LINES
        lines = lines[:MAX_LINES] + [f"  ... {extra} more line(s); every error is in mwdialog_report.txt."]
    return lines


def stop_report(mw, classified):
    """Lines for --full's stop. `classified` is mwdialog_check._classify_errors' (report, world, plugins, rows) for
    the check that just ran; without it (or without a world) only the automerge line is returned."""
    if not classified or classified[1] is None:
        return ["Automerge has NOT run: it is still pending, and this stop skipped it. Nothing was merged."]
    report, world, plugins, rows = classified
    return build_lines(Context(mw, report, world, plugins), rows)
