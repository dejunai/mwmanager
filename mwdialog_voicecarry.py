"""mwdialog_voicecarry.py - voice add-ons for companions a later mod copied.

A voice add-on (MCA_voiceovers.ESP for Morrowind Comes Alive, for one) voices a character by re-saving that
character's dialogue responses with result lines that start a small voice script:

    set MCA_VoState to 3
    StartScript ArranVoScript          (the script plays the line for state 3 and stops itself)

A later mod that copies the character (Friends & Frens' aa_comp_arran, a copy of MCA's _MCA_companion_arran: same
name, race and sex under a new id) re-saves some of the same responses under the same ids for its copy, which
drops the voice lines, and adds others under new ids. Neither ever plays the voice. The Multipatch puts the voice
lines back (carry_voices):

  (a) a response the voice add-on voiced that a later plugin re-saved without them: the winning version, its
      speaker, text, conditions and result kept, with the voice lines put in front of its result;
  (b) a response of a copy (a different NPC with the same name, race and sex, made by a later plugin) in the same
      topic whose text is the voiced text (the same once case, spacing and punctuation are set aside, or nearly
      the same: one clear best match at NEAR_RATIO or more): the voice lines go in front of its result.

Nothing is guessed: a voice script is one that only plays and stops sounds, sets numbers and stops itself; a
voice line is a StartScript of such a script or a `set <global> to <number>` of a global that script reads. Text
is never changed (corrections go through mwsuite's Lua typos list).

Cell Fixes (placed_copies): where a copy and its original are both placed in the same cell, the original's
placed reference is deleted (the copy is the one the copying mod's quests and dialogue use). Left alone: names
more than MAX_GROUP NPCs share, originals a start script names, copies made or placed by a plugin built on the
original's (a quest's corpse or clone), copies that took over none of the original's responses (the same
response id re-saved for the copy), and the NPCs companion_copies.txt keeps.
--no-voice-carry and --no-copy-dedupe turn the two off.
"""
import difflib
import os
import re
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mwdialog_tes3 import (  # noqa: E402
    ENC, MW_ERRORS, FormatError, cstr, first_sub, iter_records, iter_subs, pack_sub, read_plugin_bytes)
import mwdialog_paths as MPATH  # noqa: E402

RULES_FILE = "companion_copies.txt"
RULES_DIR = None                            # a caller's folder for RULES_FILE (else MWDIALOG_COMPANION_COPIES_DIR, else
RULES_DIR_ENV = "MWDIALOG_COMPANION_COPIES_DIR"   # beside the load order list), like mwdialog_hashes.RECORD_DIR
NEAR_RATIO = 0.90          # (b): a copy's response this close to the voiced text (and clearly the best) is voiced
SAME_ID_RATIO = 0.80       # (a): a re-saved response further from the voiced text than this is someone else's line
NEAR_MARGIN = 0.05         # (b): the best near match must beat the next one by this much
MAX_GROUP = 3              # name + race + sex shared by more NPCs than this: a generic name, never a copy
FEMALE = 0x1               # NPC_ FLAG
DELETED = 0x20             # record flags

DEFAULT_RULES_TEXT = """; companion_copies.txt - mwdialog_check: companions a later mod copied (same name, race and sex, new id)
; (the Multipatch: voice add-on lines carried to the copy's responses, --no-voice-carry turns it off;
;  Cell Fixes: the original's placed reference deleted where both stand in one cell, --no-copy-dedupe turns it off)
;   keep = <npc id>        Cell Fixes never deletes this NPC's placed reference (the original or the copy id)
;   no-voice = <npc id>    no voice lines carried to or from this NPC's responses
;   no-voice = <plugin>    no voice lines carried from this voice add-on or to this plugin's responses
"""

_PLAY = r"(?:playsound3dvp|playsound3d|playsoundvp|playsound|playloopsound3dvp|playloopsound3d|say|stopsound)"
_REF = r"(?:(?:\"[^\"]*\"|[A-Za-z0-9_\-.']+)\s*->\s*)?"
VOICE_SCRIPT_LINE = re.compile(
    r"^\s*(?:begin\b.*|end\b.*|endif|else|return|(?:if|elseif)\s*\(.*\)|"
    r"set\s+[A-Za-z0-9_]+\s+to\s+-?\d+|stopscript\b.*|" + _REF + _PLAY + r"\b.*)\s*$", re.I)
PLAYS_RE = re.compile(r"^\s*" + _REF + r"(?:playsound|playloopsound|say)\w*\b", re.I)
START_RE = re.compile(r"^\s*startscript\s*,?\s*\"?([A-Za-z0-9_\-.']+)\"?\s*$", re.I)
SET_RE = re.compile(r"^\s*set\s+\"?([A-Za-z0-9_]+)\"?\s+to\s+(-?\d+)\s*$", re.I)


def _code(line):
    """A script line without its comment (no quotes hold a ';' in the lines that matter here)."""
    return line.split(";", 1)[0].strip()


def parse_rules(text):
    """companion_copies.txt -> {"keep": set, "no-voice": set} (lowercase)."""
    out = {"keep": set(), "no-voice": set()}
    for line in (text or "").splitlines():
        line = line.split(";", 1)[0].strip()
        if "=" not in line:
            continue
        key, value = (x.strip() for x in line.split("=", 1))
        if key.lower() in out and value:
            out[key.lower()].add(value.lower())
    return out


def rules_path(game_dir):
    """companion_copies.txt: in RULES_DIR or $MWDIALOG_COMPANION_COPIES_DIR (a caller's choice, such as MWManager's),
    else beside the load order list (mwdialog_paths.state_path of the game folder)."""
    chosen = RULES_DIR or os.environ.get(RULES_DIR_ENV)
    if chosen:
        return os.path.join(str(chosen), RULES_FILE)
    return MPATH.state_path(game_dir, RULES_FILE) if game_dir else None


def read_rules(game_dir, create=False):
    """The rules file (rules_path), written with its comments when missing and create is set."""
    path = rules_path(game_dir)
    if path and os.path.isfile(path):
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return parse_rules(f.read())
    if path and create and not MPATH.READ_ONLY:
        try:
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(DEFAULT_RULES_TEXT)
        except OSError:
            pass
    return parse_rules(DEFAULT_RULES_TEXT)


def is_voice_script(text):
    """True for a script that only plays and stops sounds, sets numbers and stops itself (and plays one)."""
    lines = [_code(x) for x in (text or "").splitlines()]
    lines = [x for x in lines if x]
    if not lines or not any(PLAYS_RE.match(x) for x in lines):
        return False
    return all(VOICE_SCRIPT_LINE.match(x) for x in lines) and any(x.lower().startswith("stopscript") for x in lines)


def voice_lines(result, voice_scripts, globals_):
    """The result's voice lines, in order: StartScript of a voice script and `set <global> to <n>` of a global
    such a started script reads. voice_scripts: {script id lower: source lower}."""
    lines = (result or "").replace("\r\n", "\n").split("\n")
    started = []
    for x in lines:
        m = START_RE.match(_code(x))
        if m and m.group(1).lower() in voice_scripts:
            started.append(m.group(1).lower())
    if not started:
        return []
    out = []
    for x in lines:
        c = _code(x)
        m = START_RE.match(c)
        if m and m.group(1).lower() in voice_scripts:
            out.append(c)
            continue
        m = SET_RE.match(c)
        if m and m.group(1).lower() in globals_ and any(
                re.search(r"(?<![a-z0-9_])" + re.escape(m.group(1).lower()) + r"(?![a-z0-9_])", voice_scripts[s])
                for s in started):
            out.append(c)
    return out


def norm_text(s):
    return " ".join(re.sub(r"[^a-z0-9%]+", " ", (s or "").lower()).split())


def ratio(a, b):
    return difflib.SequenceMatcher(None, norm_text(a), norm_text(b), autojunk=False).ratio()


def _subs(body):
    return [[n, d] for n, d in iter_subs(body)]


def _get(subs, name):
    return next((d for n, d in subs if n == name), None)


def _text(subs, name):
    d = _get(subs, name)
    return d.decode(ENC, MW_ERRORS).rstrip("\0") if d is not None else ""


def with_voice(raw, lines):
    """The INFO record `raw` with `lines` put in front of its result (BNAM), everything else as it was."""
    flags = struct.unpack_from("<I", raw, 12)[0]
    subs = _subs(raw[16:])
    old = _text(subs, "BNAM")
    new = "\r\n".join(lines) + ("\r\n" + old if old.strip() else "")
    data = new.encode(ENC, MW_ERRORS)
    if any(n == "BNAM" for n, _d in subs):
        subs = [[n, data if n == "BNAM" else d] for n, d in subs]
    else:
        at = next((i for i, (n, _d) in enumerate(subs) if n in ("QSTN", "QSTF", "QSTR")), len(subs))
        subs.insert(at, ["BNAM", data])
    body = b"".join(pack_sub(n, d) for n, d in subs)
    return b"INFO" + struct.pack("<III", len(body), 0, flags) + body


class Npc:
    __slots__ = ("id", "name", "race", "female", "origin", "pos")

    def __init__(self, oid, name, race, female, origin, pos):
        self.id, self.name, self.race, self.female, self.origin, self.pos = oid, name, race, female, origin, pos


class CopyIndex:
    """NPC_ and RACE records as the load order leaves them, noted one at a time (note) or read (read)."""

    def __init__(self):
        self.npcs, self.race_names, self.order = {}, {}, {}
        self.spoke = {}           # (topic lower, info id lower) -> speakers (NPC ids lower) its versions name
        self._topic, self._plugin = None, None

    def note(self, tag, body, plugin, flags=0):
        plugin = plugin.lower()
        pos = self.order.setdefault(plugin, len(self.order))
        if plugin != self._plugin:
            self._topic, self._plugin = None, plugin
        if tag == "DIAL":
            self._topic = cstr(first_sub(body, b"NAME") or b"").lower()
            return
        if tag == "INFO":
            who = cstr(first_sub(body, b"ONAM") or b"").lower()
            if who and self._topic is not None:
                iid = cstr(first_sub(body, b"INAM") or b"").lower()
                self.spoke.setdefault((self._topic, iid), set()).add(who)
            return
        if tag not in ("NPC_", "RACE"):
            return
        nm = first_sub(body, b"NAME")
        if not nm:
            return
        oid = cstr(nm).lower()
        gone = bool(flags & DELETED) or first_sub(body, b"DELE") is not None
        if tag == "RACE":
            if not gone:
                self.race_names[oid] = cstr(first_sub(body, b"FNAM") or b"").strip().lower() or oid
            return
        if gone:
            self.npcs.pop(oid, None)
            return
        fl = first_sub(body, b"FLAG")
        old = self.npcs.get(oid)
        self.npcs[oid] = Npc(cstr(nm), cstr(first_sub(body, b"FNAM") or b"").strip().lower(),
                             cstr(first_sub(body, b"RNAM") or b"").lower(),
                             bool(fl and len(fl) >= 4 and struct.unpack_from("<I", fl)[0] & FEMALE),
                             old.origin if old else plugin, old.pos if old else pos)

    def read(self, plugins):
        for name, path in plugins:
            self.order.setdefault(name.lower(), len(self.order))
            try:
                recs = list(iter_records(read_plugin_bytes(path)))
            except (OSError, FormatError):
                continue
            self._topic = None
            for _off, tag, fl, body in recs:
                if tag in ("NPC_", "RACE", "DIAL", "INFO"):
                    self.note(tag, body, name, fl)
        return self

    def took_over(self, orig, cid):
        """True when a response of the original was re-saved for the copy (the same response id names both): the
        copying mod replaces the original rather than adding a second version beside it."""
        orig, cid = orig.lower(), cid.lower()
        return any(orig in who and cid in who for who in self.spoke.values())

    def key(self, oid):
        n = self.npcs.get(oid.lower())
        if n is None or not n.name:
            return None
        return n.name, self.race_names.get(n.race, n.race), n.female

    def copies(self):
        """{original id lower: [copy ids lower]}: NPCs with the same name, race (its name) and sex, the copy made
        by a later plugin than the original's. Names more than MAX_GROUP NPCs share are left out."""
        groups = {}
        for oid in self.npcs:
            k = self.key(oid)
            if k:
                groups.setdefault(k, []).append(oid)
        out = {}
        for ids in groups.values():
            if len(ids) < 2 or len(ids) > MAX_GROUP:
                continue
            ids.sort(key=lambda i: (self.npcs[i].pos, i))
            first = ids[0]
            later = [i for i in ids[1:] if self.npcs[i].pos > self.npcs[first].pos]
            if later:
                out[first] = later
        return out


class VoiceCarry:
    """carry_voices' result: entries [(DIAL raw, INFO raw)] for write_patch, notes, and the counts same_id (a),
    copied (b), kept (voiced and still voiced), unmatched [(topic, info id, speaker, why)]."""

    def __init__(self):
        self.entries, self.notes, self.unmatched = [], [], []
        self.same_id, self.copied, self.kept = 0, 0, 0


def _excluded(rules, *names):
    nv = rules.get("no-voice", set()) if rules else set()
    return any(n and n.lower() in nv for n in names)


def carry_voices(plugins, rules=None, index=None):
    """plugins: [(name, path)] in load order (leave the Multipatch out; the other patches count: their versions
    of a response are the ones the game uses). Returns a VoiceCarry (empty when no voice add-on is active)."""
    vc = VoiceCarry()
    rules = rules or parse_rules("")
    scripts, globals_ = {}, set()
    infos = {}            # (topic lower, info id lower) -> [(plugin, raw)] in load order
    dials = {}            # topic lower -> last DIAL raw
    topic_ids = {}        # topic lower -> [info id lower] in first-seen order
    index = index or CopyIndex()
    fresh_index = not index.npcs
    for name, path in plugins:
        try:
            recs = list(iter_records(read_plugin_bytes(path)))
        except (OSError, FormatError):
            continue
        topic = None
        for _off, tag, fl, body in recs:
            if fresh_index:
                index.note(tag, body, name, fl)
            if tag == "DIAL":
                topic = cstr(first_sub(body, b"NAME") or b"").lower()
                dials[topic] = b"DIAL" + struct.pack("<III", len(body), 0, fl) + body
            elif tag == "INFO" and topic is not None:
                iid = cstr(first_sub(body, b"INAM") or b"").lower()
                k = (topic, iid)
                if k not in infos:
                    topic_ids.setdefault(topic, []).append(iid)
                infos.setdefault(k, []).append((name, b"INFO" + struct.pack("<III", len(body), 0, fl) + body))
            elif tag == "SCPT":
                sid = cstr((first_sub(body, b"SCHD") or b"")[:32]).lower()
                src = (first_sub(body, b"SCTX") or b"").decode(ENC, MW_ERRORS)
                if is_voice_script(src):
                    scripts[sid] = src.lower()
                else:
                    scripts.pop(sid, None)
            elif tag == "GLOB":
                globals_.add(cstr(first_sub(body, b"NAME") or b"").lower())
    if not scripts:
        return vc

    def parts(raw):
        subs = _subs(raw[16:])
        gone = bool(struct.unpack_from("<I", raw, 12)[0] & DELETED) or _get(subs, "DELE") is not None
        return subs, gone

    voiced = []           # (topic, iid, voice plugin, lines, speaker lower, race lower, text)
    for (topic, iid), vers in infos.items():
        src = None
        for pl, raw in vers:
            subs, gone = parts(raw)
            lines = [] if gone else voice_lines(_text(subs, "BNAM"), scripts, globals_)
            if lines:
                src = (pl, lines, _text(subs, "ONAM").lower(), _text(subs, "RNAM").lower(), _text(subs, "NAME"))
        if src:
            voiced.append((topic, iid) + src)
    if not voiced:
        return vc
    copies = index.copies()
    voiced_ids = {(t, i) for t, i, *_r in voiced}

    def final(topic, iid):
        pl, raw = infos[(topic, iid)][-1]
        subs, gone = parts(raw)
        return pl, raw, subs, gone

    def carries(subs):
        return bool(voice_lines(_text(subs, "BNAM"), scripts, globals_))

    done = {}             # (topic, iid) -> new raw
    covered = set()       # (voiced topic, iid, copy id): a copy already speaks this voiced line
    # (a) the voiced response itself, re-saved by a later plugin without the voice lines
    for topic, iid, vpl, lines, spk, race, text in voiced:
        pl, raw, subs, gone = final(topic, iid)
        who = _text(subs, "ONAM").lower()
        if gone:
            vc.unmatched.append((topic, iid, spk or race, f"deleted by {pl}"))
            continue
        if carries(subs):
            vc.kept += 1
            if who != spk:
                covered.add((topic, iid, who))
            continue
        if _excluded(rules, vpl, pl, spk, who):
            vc.unmatched.append((topic, iid, spk or race, "no-voice (companion_copies.txt)"))
            continue
        if who != spk and who not in copies.get(spk, ()):
            vc.unmatched.append((topic, iid, spk or race, f"{pl} gives it to '{who or 'anyone'}', not a copy"))
            continue
        r = ratio(_text(subs, "NAME"), text)
        if r < SAME_ID_RATIO:
            vc.unmatched.append((topic, iid, spk or race, f"{pl} changed the text ({r:.2f} alike)"))
            continue
        done[(topic, iid)] = with_voice(raw, lines)
        covered.add((topic, iid, who))
        vc.same_id += 1
        vc.notes.append(f"INFO {topic} #{iid} ({who or race}, last saved by {pl}): {vpl}'s voice lines put back")
    # (b) the copies' own responses with the voiced text, exact matches first
    taken = set(done)
    wanted = []           # (voiced, copy id, [(topic, iid, raw, text)] candidates)
    for v in voiced:
        topic, iid, vpl, lines, spk, race, text = v
        for cid in copies.get(spk, ()) if spk else ():
            if (topic, iid, cid) in covered:
                continue
            cands = []
            for other in topic_ids.get(topic, ()):
                if (topic, other) in voiced_ids:
                    continue
                pl, raw, subs, gone = final(topic, other)
                if gone or _text(subs, "ONAM").lower() != cid or carries(subs):
                    continue
                cands.append((other, pl, raw, _text(subs, "NAME")))
            wanted.append((v, cid, cands))
    matched = set()
    for exact in (True, False):
        for v, cid, cands in wanted:
            topic, iid, vpl, lines, spk, race, text = v
            if (topic, iid, cid) in matched:
                continue
            free = [c for c in cands if (topic, c[0]) not in taken]
            if exact:
                hits = [c for c in free if norm_text(c[3]) == norm_text(text)]
                pick = hits[0] if len(hits) == 1 else None
            else:
                scored = sorted(((ratio(c[3], text), c) for c in free), key=lambda t: -t[0])
                pick = None
                if scored and scored[0][0] >= NEAR_RATIO and (
                        len(scored) == 1 or scored[0][0] - scored[1][0] >= NEAR_MARGIN):
                    pick = scored[0][1]
            if pick is None:
                continue
            other, pl, raw, _t = pick
            if _excluded(rules, vpl, pl, spk, cid):
                continue
            taken.add((topic, other))
            matched.add((topic, iid, cid))
            done[(topic, other)] = with_voice(raw, lines)
            vc.copied += 1
            vc.notes.append(f"INFO {topic} #{other} ({cid}, {pl}): {vpl}'s voice lines from #{iid} ({spk})"
                            + ("" if exact else " (near match)"))
    seen = {(t_, i_) for t_, i_, _s, _w in vc.unmatched}
    for v, cid, _c in wanted:
        topic, iid, vpl, lines, spk, race, text = v
        if (topic, iid, cid) not in matched and (topic, iid) not in seen:
            seen.add((topic, iid))
            why = "no-voice (companion_copies.txt)" if _excluded(rules, vpl, spk, cid) else \
                f"no response of {cid} with this text"
            vc.unmatched.append((topic, iid, spk, why))
    for (topic, iid), raw in done.items():
        vc.entries.append((dials[topic], raw))
    return vc


def placed_copies(index, refs, rules=None, named=frozenset(), knows=None):
    """Cell Fixes: [(ref key, cell key, original id, copy id)] for each original placed in a cell its copy is
    placed in too (one of each there). refs: {ref key: (cell key, NPC id lower)} of the placed, not deleted NPCs
    as the load order leaves them. named: NPC ids lower a start script names (left alone). knows(a, b): plugin a
    is built on plugin b; a copy made or placed by a plugin built on the original's is that mod's own second
    version (a corpse, a clone a quest swaps in), never a replacer, and is left alone."""
    rules = rules or parse_rules("")
    keep = rules.get("keep", set())
    by_cell = {}
    for bk, (ck, oid) in refs.items():
        by_cell.setdefault(ck, {}).setdefault(oid.lower(), []).append(bk)
    out = []
    for orig, cids in sorted(index.copies().items()):
        if orig in keep or orig in named:
            continue
        o_from = index.npcs[orig].origin
        for ck, there in by_cell.items():
            mine = there.get(orig, [])
            if len(mine) != 1:
                continue
            twin = [c for c in cids if c not in keep and len(there.get(c, [])) == 1]
            if len(twin) != 1:
                continue
            cid = twin[0]
            if knows is not None and (knows(index.npcs[cid].origin, o_from)
                                      or knows(there[cid][0][0], o_from)):
                continue
            if not index.took_over(orig, cid):
                continue
            out.append((mine[0], ck, orig, cid))
    return sorted(out, key=lambda t: (str(t[1]), t[2]))
