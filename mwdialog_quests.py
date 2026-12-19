"""Quest data for mwpluginpatches' quest tidy (MWSE\\config\\mwpluginpatches_quests.json), read from the dialogue
of the whole load order, because MWSE can't read conditions or result scripts in the game.

topics: a topic only one plugin has, whose responses test one quest's journal only, and which nobody teaches
    outside that quest (mentions in other lines come from a speaker who works on the quest, AddTopic calls sit
    beside a Journal line for it). Once that quest is finished the topic is stale: the game hides it then.
stuck: a quest whose finished stages are only ever set by dialogue filtered to named speakers (no script, no
    line anyone may say). If they are all gone, the quest can never finish: the quest lists hide it then.
disables: ids a script or dialogue result disables by name and nothing enables again. A listed speaker who is
    disabled counts as gone; an unlisted one only after the player has been seen with them (a person a quest
    switches on later starts disabled).
"""
import bisect
import json
import os
import re
import time
from collections import defaultdict

from mwdialog_tes3 import cstr, first_sub, iter_records, iter_subs, read_plugin_bytes

QUESTS_DATA = "mwpluginpatches_quests.json"     # Data Files\MWSE\config\, read by mwpluginpatches' questTidy
DELETED = 0x20

_ID = r'(?:"([^"]+)"|([\w\-\'.]+))'
JOURNAL_RE = re.compile(r'\b(?:journal|setjournalindex)\s*,?\s*' + _ID + r'\s*,?\s*(-?\d+)', re.I)
ADDTOPIC_RE = re.compile(r'\baddtopic\s*,?\s*' + _ID, re.I)
ENABLE_RE = re.compile(_ID + r'\s*->\s*(disable|enable)\b', re.I)


def _code(text):
    """script text without ; comments"""
    return "\n".join(line.split(";", 1)[0] for line in (text or "").splitlines())


def journal_sets(text):
    """[(quest id lower case, index)] of the Journal / SetJournalIndex lines in a script"""
    return [((a or b).strip().lower(), int(n)) for a, b, n in JOURNAL_RE.findall(_code(text))]


def added_topics(text):
    return [(a or b).strip().lower() for a, b in ADDTOPIC_RE.findall(_code(text))]


def disabled_for_good(infos, scripts):
    """ids (lower case) a script or dialogue result disables by name (\"id\"->Disable) and nothing in the load order
    enables again by name: people another plugin takes out of the world and never brings back."""
    off, on = set(), set()
    for text in [r["result"] for r in infos] + [t for _p, t in scripts]:
        for a, b, verb in ENABLE_RE.findall(_code(text)):
            ident = (a or b).strip().lower()
            if ident != "player":
                (off if verb.lower() == "disable" else on).add(ident)
    return sorted(off - on)


def condition_quests(conds):
    """quest ids (lower case) a response's SCVR conditions test the journal of (type character '4')"""
    return {c[5:].strip().lower() for c in conds if len(c) > 5 and c[1] == "4"}


def read_dialogue(order):
    """(infos, scripts) of every plugin in load order. infos: dicts with plugin, topic, kind, actor, conds,
    result, text, index, finished, restart. scripts: [(plugin, text)]."""
    infos, scripts = [], []
    for name, path in order:
        data = read_plugin_bytes(path)
        topic, kind = None, None
        for _off, tag, flags, body in iter_records(data):
            if tag == "DIAL":
                topic = cstr(first_sub(body, b"NAME") or b"").lower()
                d = first_sub(body, b"DATA")
                kind = d[0] if d else None
            elif tag == "INFO" and not flags & DELETED:
                rec = {"plugin": name, "topic": topic, "kind": kind, "actor": "", "conds": [], "result": "",
                       "text": "", "index": None, "finished": False, "restart": False}
                for n, v in iter_subs(body):
                    if n == "ONAM":
                        rec["actor"] = cstr(v).lower()
                    elif n == "SCVR":
                        rec["conds"].append(cstr(v))
                    elif n == "BNAM":
                        rec["result"] = cstr(v)
                    elif n == "NAME":
                        rec["text"] = cstr(v)
                    elif n == "DATA" and len(v) >= 8:
                        rec["index"] = int.from_bytes(v[4:8], "little", signed=True)
                    elif n == "QSTF":
                        rec["finished"] = True
                    elif n == "QSTR":
                        rec["restart"] = True
                infos.append(rec)
            elif tag == "SCPT" and not flags & DELETED:
                text = first_sub(body, b"SCTX")
                if text:
                    scripts.append((name, cstr(text)))
    return infos, scripts


def quest_rules(infos, scripts):
    finished, restart = defaultdict(set), set()
    for r in infos:
        if r["kind"] == 4:
            if r["finished"] and r["index"] is not None:
                finished[r["topic"]].add(r["index"])
            if r["restart"]:
                restart.add(r["topic"])
    talk = [r for r in infos if r["kind"] != 4]

    # quests each (topic, speaker) works on: a mention from that speaker in that topic is part of the quest
    works = defaultdict(set)
    for r in talk:
        works[(r["topic"], r["actor"])] |= condition_quests(r["conds"]) | {q for q, _n in journal_sets(r["result"])}

    # AddTopic calls and the quests set beside them
    adders = defaultdict(list)
    for r in talk:
        for t in added_topics(r["result"]):
            adders[t].append(condition_quests(r["conds"]) | {q for q, _n in journal_sets(r["result"])})
    for _p, text in scripts:
        for t in added_topics(text):
            adders[t].append({q for q, _n in journal_sets(text)})

    by_topic, plugins = defaultdict(list), defaultdict(set)
    for r in talk:
        if r["kind"] == 0:
            by_topic[r["topic"]].append(r)
            plugins[r["topic"]].add(r["plugin"].lower())

    # one lower-case string of every spoken line, to find each topic's mentions quickly
    starts, parts, pos = [], [], 0
    for r in talk:
        starts.append(pos)
        parts.append(r["text"].lower())
        pos += len(r["text"]) + 1
    blob = "\x00".join(parts)

    def mentions(topic):
        if not topic:                       # an empty topic name would never advance the search
            return
        pat = re.compile(r"(?<![\w'])" + re.escape(topic) + r"(?![\w'])")
        step = max(1, len(topic))
        i = blob.find(topic)
        while i >= 0:
            r = talk[bisect.bisect_right(starts, i) - 1]
            if r["topic"] != topic and pat.search(r["text"].lower()):
                yield r
            i = blob.find(topic, i + step)

    topics = {}
    for topic, lines in by_topic.items():
        if not topic:                       # nameless topics get placeholder names elsewhere; not stale here
            continue
        if len(plugins[topic]) != 1:
            continue
        quests = set().union(*(condition_quests(r["conds"]) for r in lines))
        if len(quests) != 1:
            continue
        quest = next(iter(quests))
        if not finished.get(quest) or quest in restart:
            continue
        if any(q != quest for r in lines for q, _n in journal_sets(r["result"])):
            continue                                   # the topic moves another quest on: keep it
        taught = False
        for r in mentions(topic):
            taught = True
            if not r["actor"] or quest not in works[(r["topic"], r["actor"])]:
                break
        else:
            calls = adders.get(topic, [])
            if (taught or calls) and all(quest in qs for qs in calls):
                topics[topic] = quest

    finishers, open_ended = defaultdict(set), set()
    for r in talk:
        for q, n in journal_sets(r["result"]):
            if n in finished.get(q, ()):
                if r["actor"]:
                    finishers[q].add(r["actor"])
                else:
                    open_ended.add(q)
    for _p, text in scripts:
        for q, n in journal_sets(text):
            if n in finished.get(q, ()):
                open_ended.add(q)
    stuck = {q: sorted(a) for q, a in finishers.items() if q not in open_ended and q not in restart}
    return {"topics": dict(sorted(topics.items())), "stuck": dict(sorted(stuck.items())),
            "disables": disabled_for_good(infos, scripts)}


def write_quest_data(args, order):
    infos, scripts = read_dialogue(order)
    rules = quest_rules(infos, scripts)
    out_dir = os.path.join(os.path.abspath(args.data_dir), "MWSE", "config")
    os.makedirs(out_dir, exist_ok=True)
    payload = {"version": 1, "generated": time.strftime("%Y-%m-%d %H:%M:%S"), **rules}
    tmp = os.path.join(out_dir, QUESTS_DATA + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    os.replace(tmp, os.path.join(out_dir, QUESTS_DATA))
    print(f"  quest tidy data: {len(rules['topics'])} quest topic(s), {len(rules['stuck'])} quest(s) that only "
          f"named speakers can finish, {len(rules['disables'])} id(s) a script disables for good "
          f"(MWSE\\config\\{QUESTS_DATA})")
    return rules
