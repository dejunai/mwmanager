"""mwdialog_scriptfix.py - --scriptfix (was --soundfix, still accepted): scripts rewritten and recompiled with
MWRecompile into 'mwdialog_check - MWScriptFix.esp' (was MWSoundFix.esp; the old file is removed on the next build).
Three rules: sound loops (below); AddItem/RemoveItem lines that name the script's own object (self_target); and a
conditional chain that opens with elseif, which becomes if (elseif_open: only an elseif that OPENS the conditional,
never one that follows an endif that broke it; mwconditionals_data.json lists the fixed, the reported-only
and the left cases for mwsuite's MCM). The
Construction Set and MWRecompile compile an unmatched elseif as a statement that still uses the elseif opcode, so
the first branch never runs.
The MWSF_Epoch global and the mwsf* locals keep their names: saved games hold their values.

Scripts that only start a sound while GetSoundPlaying says it isn't playing restart it every frame wherever the
engine answers 0 (as it does on this install for object sounds). They are rewritten to keep their own state.

Version 1 of GROK_RECOMPILE_SOUND_SCRIPTS_PLAN.MD (v4):
  * a loop (PlayLoopSound3D*) under `GetSoundPlaying X == 0` becomes a flag: started once, re-armed on a game load
    (the MWSF_Epoch global, bumped by the mwscriptfix MWSE helper) and, in flag mode, when its reference becomes
    active again (the helper zeroes the flags this module lists in mwscriptfix_data.json). --scriptfix-loop-mode
    restart also stops and restarts it on a cell change, for an install without MWSE;
  * a one-shot (PlaySound*, 3D or 2D) under the same guard becomes a timer: it may play again one frame before
    its length / pitch has passed;
  * a `GetSoundPlaying X` that asks whether it IS playing reads the flag or timer, and every StopSound of it
    clears them; a play of the sound anywhere else in the script sets them;
  * the fidelity gate: a script is only patched when its unchanged source recompiles to exactly the bytecode it
    ships with (MWRecompile's "unchanged"). Anything else - and anything the rules can't prove safe - is left as
    it is, still guarded by mwsoundguard, and listed in the report with the reason.
The originals are never edited. Nothing is saved in the game beyond the new locals and MWSF_Epoch.
"""
import bisect
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mwdialog_paths as MP  # noqa: E402
import mwdialog_ourplugins as OUR  # noqa: E402
from mwdialog_tes3 import (  # noqa: E402
    cstr, dec, enc, first_sub, iter_records, iter_subs, pack_sub, read_header_masters, read_plugin_bytes,
    write_plugin_bytes)

SCRIPTFIX_NAME = OUR.SCRIPTFIX_NAME
DATA_JSON = "mwscriptfix_data.json"                  # Data Files\MWSE\config\, read by mwsuite.mwscriptfix
REPORT_FILE = "mwdialog_scriptfix_report.txt"
OLD_NAME, OLD_DATA = OUR.OLD_SCRIPTFIX_NAME, "mwsoundfix_data.json"   # before the rename
EPOCH = "MWSF_Epoch"
MIN_ONESHOT = 0.10                                  # seconds: the shortest replay interval written
MAX_GUARD_PLAYS = 10000                             # guard/play pairs a rewrite may examine (nested guards)
MAX_SOUND_BYTES = 128 * 1024 * 1024                 # largest archived sound copied out to measure
PLAYS = ("playloopsound3dvp", "playloopsound3d", "playsound3dvp", "playsound3d", "playsoundvp", "playsound")
_SND = r'"[^"]*"|[^\s,;()"]+'
_REF = r'(?:("[^"]*"|[A-Za-z0-9_\-.\']+)\s*->\s*)?'
# one deterministic separator: spaces, then an optional comma and spaces. Two adjacent whitespace
# repetitions (the old separator) let the engine repartition the same spaces many ways on bad input.
_SEP = r"\s*(?:,\s*)?"
PLAY_RE = re.compile(r"^\s*" + _REF + r"(" + "|".join(PLAYS) + r")\b" + _SEP + r"(" + _SND + r")(.*)$", re.I)
STOP_RE = re.compile(r"^\s*" + _REF + r"StopSound\b" + _SEP + r"(" + _SND + r")\s*$", re.I)
GSP_RE = re.compile(r"^\s*" + _REF + r"GetSoundPlaying\b" + _SEP + r"(" + _SND + r")(?:\s*(==|!=|<=|>=|<|>|=)\s*(-?\d+(?:\.\d*)?))?\s*$", re.I)
COND_RE = re.compile(r"^(\s*)(if|elseif)\b(.*)$", re.I)
DECL_RE = re.compile(r"^\s*(short|long|float)\b", re.I)
NUM_RE = re.compile(r"^-?(\d+\.?\d*|\.\d+)$")


class Skip(Exception):
    """This script is left as it is (class X); the message says why."""


def split_comment(line):
    """(code, comment) with the comment starting at the first ';' outside quotes ('' if none)."""
    q = False
    for i, c in enumerate(line):
        if c == '"':
            q = not q
        elif c == ";" and not q:
            return line[:i], line[i:]
    return line, ""


def _unquote(s):
    return (s or "").strip().strip('"').strip().lower()


def _no_parens(s):
    """The text without ( and ) outside quotes."""
    out, q = [], False
    for c in s:
        if c == '"':
            q = not q
        if q or c not in "()":
            out.append(c)
    return "".join(out)


def guard_kind(cond):
    """(ref, sound, 'off' | 'on') for a condition that only asks GetSoundPlaying, else None. 'off' = asks whether
    it is NOT playing (== 0, < 1, != 1, <= 0); 'on' = whether it is (bare, == 1, != 0, > 0, >= 1)."""
    m = GSP_RE.match(_no_parens(cond))
    if not m:
        return None
    ref, snd, op, val = _unquote(m.group(1)), _unquote(m.group(2)), m.group(3), m.group(4)
    if op is None:
        return ref, snd, "on"
    v = float(val)
    if (op in ("==", "=") and v == 0) or (op == "<" and v == 1) or (op == "!=" and v == 1) or (op == "<=" and v == 0):
        return ref, snd, "off"
    if (op in ("==", "=") and v == 1) or (op == "!=" and v == 0) or (op == ">" and v == 0) or (op == ">=" and v == 1):
        return ref, snd, "on"
    return None


def structure(codes):
    """For each line: its block level, and for an if/elseif line the index where its branch ends (the next
    elseif/else/endif of the same if). Raises Skip on unbalanced blocks."""
    level, ends, stack = [0] * len(codes), {}, []     # stack of [kind, open branch line]
    for i, code in enumerate(codes):
        w = code.strip().split(None, 1)
        kw = w[0].lower() if w else ""
        kw = re.match(r"[a-z]*", kw).group(0)
        if kw == "if":
            level[i] = len(stack)
            stack.append(["if", i])
        elif kw in ("elseif", "else", "endif", "endwhile") and not stack:
            level[i] = 0                              # matches nothing: the CS compiles it as a plain statement
        elif kw in ("elseif", "else"):
            if not stack or stack[-1][0] != "if":
                raise Skip(f"line {i + 1}: '{kw}' without 'if'")
            ends[stack[-1][1]] = i
            level[i] = len(stack) - 1
            stack[-1][1] = i
        elif kw == "endif":
            if not stack or stack[-1][0] != "if":
                raise Skip(f"line {i + 1}: 'endif' without 'if'")
            ends[stack[-1][1]] = i
            stack.pop()
            level[i] = len(stack)
        elif kw == "while":
            level[i] = len(stack)
            stack.append(["while", i])
        elif kw == "endwhile":
            if not stack or stack[-1][0] != "while":
                raise Skip(f"line {i + 1}: 'endwhile' without 'while'")
            stack.pop()
            level[i] = len(stack)
        else:
            level[i] = len(stack)
    if stack:
        raise Skip("an 'if' or 'while' is never closed")
    return level, ends


def play_args(kind, rest):
    """The literal pitch of a play (1.0 for the non-VP forms), or None if it isn't a plain number."""
    if not kind.endswith("vp"):
        return 1.0
    parts = [p for p in re.split(r"[\s,]+", split_comment(rest)[0].strip()) if p]
    if len(parts) < 2 or not all(NUM_RE.match(p) for p in parts[:2]):
        return None
    return float(parts[1])


def weather_loop(codes, ends):
    """One implicit weather loop with explicit stops, suitable for one flag per reference."""
    plays = [(i, m) for i, line in enumerate(codes) if (m := PLAY_RE.match(line))]
    if len(plays) != 1 or any("getsoundplaying" in line.lower() for line in codes):
        return None
    start, play = plays[0]
    if play.group(1) or not play.group(2).lower().startswith("playloop"):
        return None
    sound = _unquote(play.group(3))
    stops = [m for line in codes if (m := STOP_RE.match(line))]
    if not stops or any(stop.group(1) or _unquote(stop.group(2)) != sound for stop in stops):
        return None
    if not any(i < start < end and re.search(r"\bGetCurrentWeather\b", codes[i], re.I)
               for i, end in ends.items()):
        return None
    return start, sound


def rewrite(text, length_of, loop_mode="flag"):
    """(new text, groups) for one script's source, or raises Skip. groups: [{var, kind, ref, sounds}], kind
    'loop' or 'timer'. length_of(sound id lower) -> seconds or None."""
    if "mwsf" in text.lower():
        raise Skip("already uses mwsf* names (patched before, or a clash)")
    nl = "\r\n" if "\r\n" in text else "\n"
    lines = text.split(nl)
    codes = [split_comment(ln)[0] for ln in lines]
    level, ends = structure(codes)

    # 1. the groups: each guard that asks whether a sound is NOT playing, with the plays inside its branch.
    # Match each line's play command once; a guard then looks only at the play lines inside its branch (bisect),
    # and a work budget stops deeply nested guards from multiplying the scans.
    play_m = {}
    for j, code in enumerate(codes):
        p = PLAY_RE.match(code)
        if p:
            play_m[j] = p
    play_lines = sorted(play_m)
    groups, by_key, guards, pairs = [], {}, [], 0
    for i, code in enumerate(codes):
        m = COND_RE.match(code)
        g = m and guard_kind(m.group(3))
        if not g or g[2] != "off":
            continue
        ref, snd, _ = g
        end = ends.get(i)
        if end is None:
            raise Skip(f"line {i + 1}: guard without an end")
        lo, hi = bisect.bisect_right(play_lines, i), bisect.bisect_left(play_lines, end)
        pairs += hi - lo
        if pairs > MAX_GUARD_PLAYS:
            raise Skip("too many nested guard/play pairs to rewrite safely")
        plays = []
        for j in play_lines[lo:hi]:
            p = play_m[j]
            if _unquote(p.group(1)) != ref:
                raise Skip(f"line {j + 1}: plays on another reference than its guard checks")
            plays.append((j, p.group(2).lower(), _unquote(p.group(3)), play_args(p.group(2).lower(), p.group(4))))
        if not plays:
            continue
        loops = {k.startswith("playloop") for _j, k, _s, _p in plays}
        if len(loops) > 1:
            raise Skip(f"line {i + 1}: one guard starts both a loop and a one-shot")
        key = (ref, snd)
        grp = by_key.get(key)
        if grp is None:
            grp = {"ref": ref, "sounds": {snd}, "kind": "loop" if loops == {True} else "timer", "guards": []}
            by_key[key] = grp
            groups.append(grp)
        elif grp["kind"] != ("loop" if loops == {True} else "timer"):
            raise Skip(f"line {i + 1}: '{snd}' is used both as a loop and a one-shot")
        grp["guards"].append(i)
        grp["sounds"].update(s for _j, _k, s, _p in plays)
        guards.append((i, ref, snd, plays))
    weather_start = None
    if not groups:
        weather = weather_loop(codes, ends)
        if weather is None:
            raise Skip("no play under a GetSoundPlaying-is-0 test or matched weather loop")
        weather_start, sound = weather
        groups.append({"ref": "", "sounds": {sound}, "kind": "loop", "guards": []})
    played = [(g["ref"], s) for g in groups for s in g["sounds"]]
    if len(played) != len(set(played)):
        # nested guards ("if A == 0 / if B == 0 / play A or B") share sounds: give every played sound its own
        # state, which is what GetSoundPlaying itself answers. A tested sound this script never plays has no
        # state to read, so that case stays left alone.
        groups, by_key = [], {}
        for i, ref, _snd, plays in guards:
            for _j, k, s, _p in plays:
                kind = "loop" if k.startswith("playloop") else "timer"
                grp = by_key.get((ref, s))
                if grp is None:
                    grp = by_key[(ref, s)] = {"ref": ref, "sounds": {s}, "kind": kind, "guards": []}
                    groups.append(grp)
                elif grp["kind"] != kind:
                    raise Skip(f"'{s}' is used both as a loop and a one-shot")
        for i, ref, snd, _plays in guards:
            if (ref, snd) not in by_key:
                raise Skip(f"line {i + 1}: nested guards test '{snd}', which this script never plays")
            by_key[(ref, snd)]["guards"].append(i)
    for n, grp in enumerate(groups, 1):
        grp["var"] = f"mwsfOn{n}" if grp["kind"] == "loop" else f"mwsfT{n}"

    def group_of(ref, snd):
        hits = [g for g in groups if g["ref"] == ref and snd in g["sounds"]]
        if len(hits) > 1:
            raise Skip(f"'{snd}' belongs to more than one guarded group")
        return hits[0] if hits else None

    # 2. edits per line: (replacement for the line, lines before it, lines after it)
    before, after, replace = {}, {}, {}
    for i, code in enumerate(codes):
        indent = re.match(r"\s*", lines[i]).group(0)
        m = COND_RE.match(code)
        g = m and guard_kind(m.group(3))
        if g:
            grp = group_of(g[0], g[1])
            if grp:
                if grp["kind"] == "loop":
                    test = f"( {grp['var']} == 0 )" if g[2] == "off" else f"( {grp['var']} == 1 )"
                else:
                    test = f"( {grp['var']} <= 0 )" if g[2] == "off" else f"( {grp['var']} > 0 )"
                comment = split_comment(lines[i])[1].strip()
                note = f"; MWScriptFix: was {m.group(3).strip()}" + (f"  {comment}" if comment else "")
                replace[i] = f"{m.group(1)}{m.group(2)} {test}    {note}"
            continue
        p = play_m.get(i)
        if p:
            grp = group_of(_unquote(p.group(1)), _unquote(p.group(3)))
            if grp is None:
                continue
            refpfx = code[:code.lower().index(p.group(2).lower())].strip()
            if grp["kind"] == "loop":
                if i == weather_start:
                    before.setdefault(i, []).append(f"{indent}if ( {grp['var']} == 0 )    ; MWScriptFix: start once")
                    indent += "\t"
                    replace[i] = "\t" + lines[i]
                if loop_mode == "restart":
                    before.setdefault(i, []).append(f"{indent}{refpfx}StopSound {p.group(3)}    ; MWScriptFix: never two copies")
                after.setdefault(i, []).append(f"{indent}set {grp['var']} to 1    ; MWScriptFix")
                if i == weather_start:
                    after[i].append(indent[:-1] + "endif")
            else:
                pitch = p and play_args(p.group(2).lower(), p.group(4))
                length = length_of(_unquote(p.group(3)))
                if pitch is None or pitch <= 0:
                    raise Skip(f"line {i + 1}: the pitch isn't a plain number")
                if not length:
                    raise Skip(f"line {i + 1}: no length known for '{_unquote(p.group(3))}'")
                d = max(MIN_ONESHOT, round(length / pitch, 4))
                after.setdefault(i, []).append(
                    f"{indent}set {grp['var']} to ( {d:.4f} - GetSecondsPassed )    ; MWScriptFix: {length:.2f} s / pitch {pitch:g}, one frame early")
            continue
        s = STOP_RE.match(code)
        if s:
            grp = group_of(_unquote(s.group(1)), _unquote(s.group(2)))
            if grp:
                after.setdefault(i, []).append(f"{indent}set {grp['var']} to 0    ; MWScriptFix")
    for grp in groups:
        for i in grp["guards"]:
            if i not in replace:
                raise Skip(f"line {i + 1}: guard not rewritten")

    # 3. declarations and the block at the top, after the author's declarations and before the first statement
    begin = next((i for i, c in enumerate(codes) if re.match(r"^\s*begin\b", c, re.I)), None)
    if begin is None:
        raise Skip("no 'Begin' line")
    decls = [i for i, c in enumerate(codes) if DECL_RE.match(c)]
    first = next((i for i in range(begin + 1, len(codes)) if codes[i].strip() and not DECL_RE.match(codes[i])), None)
    if first is None:
        raise Skip("no statements")
    at = (max(decls) if decls else begin) + 1
    if decls and max(decls) > first:
        # our locals go after the author's last one (so theirs keep their places); that only works when nothing
        # before it uses ours, and no 'return' before it can skip the re-arm block
        used = sorted(set(replace) | set(before) | set(after))
        if used and used[0] < at:
            raise Skip("declares variables after statements that test or play the sound")
        if any(re.match(r"^\s*return\b", codes[i], re.I) for i in range(first, at)):
            raise Skip("declares variables after a 'return'")
    top = ["", "short mwsfEp    ; MWScriptFix (mwdialog_check --scriptfix): MWSF_Epoch last seen"]
    for g in groups:
        what = ", ".join(f'"{s}"' for s in sorted(g["sounds"]))
        top.append(f"short {g['var']}    ; MWScriptFix: 1 = {what} loop running" if g["kind"] == "loop" else
                   f"float {g['var']}    ; MWScriptFix: seconds until {what} may play again")
    top += ["if ( mwsfEp != MWSF_Epoch )    ; MWScriptFix: re-arm after a game load", "\tset mwsfEp to MWSF_Epoch"]
    top += [f"\tset {g['var']} to 0" for g in groups]
    top.append("endif")
    loops = [g for g in groups if g["kind"] == "loop"]
    if loop_mode == "restart" and loops:
        top += ["if ( CellChanged == 1 )    ; MWScriptFix: restart mode: re-arm after a cell change"]
        top += [f"\tset {g['var']} to 0" for g in loops]
        top.append("endif")
    for g in groups:
        if g["kind"] == "timer":
            top += [f"if ( {g['var']} > 0 )", f"\tset {g['var']} to ( {g['var']} - GetSecondsPassed )", "endif"]
    top.append("")

    out = []
    for i, ln in enumerate(lines):
        if i == at:
            out += top
        out += before.get(i, [])
        out.append(replace.get(i, ln))
        out += after.get(i, [])
    return nl.join(out), [{"var": g["var"], "kind": g["kind"], "ref": g["ref"], "sounds": sorted(g["sounds"])}
                          for g in groups]


# --------------------------------------------------------------------------- a script naming its own object

SELF_ITEM_RE = re.compile(r"^(\s*)(\"[^\"]*\"|[A-Za-z0-9_\-.']+)\s*->\s*((?:add|remove)item)(?![A-Za-z0-9_])", re.I)


START_RE = re.compile(r"\bstartscript\s*,?\s*\"?([A-Za-z0-9_\-.']+)", re.I)


def self_target(text, own):
    """(new text, count): AddItem / RemoveItem lines that name the script's own object as their explicit target
    become implicit ones, which act on the running reference. The engine resolved such a line, on a container
    with no instance of its own yet, to the base record, and its add-to-every-instance loop then found that
    same container again forever: the game ran out of stack (The Stolen Sweetrolls' NV_P_Crate, 2026-12-01).
    own: the one object id (lower case) the script is attached to."""
    nl = "\r\n" if "\r\n" in text else "\n"
    out, n = [], 0
    for ln in text.split(nl):
        code, comment = split_comment(ln)
        m = SELF_ITEM_RE.match(code)
        if m and _unquote(m.group(2)).lower() == own:
            ln = m.group(1) + m.group(3) + code[m.end():] + comment
            n += 1
        out.append(ln)
    return nl.join(out), n


ELSEIF_RE = re.compile(r"^(\s*)elseif\b", re.I)


def _kw(code):
    """The leading keyword of a script line (letters only: 'elseif(' and 'ElseIf' are 'elseif'), or ''."""
    w = (code or "").strip().split(None, 1)
    return re.match(r"[a-z]*", w[0].lower()).group(0) if w else ""


def elseif_scan(text):
    """(new text, fixed, left): the narrowed elseif_open rule. An 'elseif' becomes 'if' only when it OPENS a
    conditional: no 'if' is open at its nesting level and no conditional has been closed at that level before it
    (first conditional of the script, of a while body or of an if body). An 'elseif' that follows an 'endif' which
    closed a chain (or a stray 'endif') is a dangling one: the 'endif' broke the conditional, and fixing the
    'elseif' would make branches run that never ran, so it is left alone. fixed / left: [(1-based line, reason)]
    with reason "opens" (fixed), "after_endif" or, when a chain the rule opened is never closed (the whole script
    is then left as it is), "unclosed" for the elseif of each chain still open at the end and "other_unclosed" for
    the ones whose chain was closed. Indent, the rest of the line and the line ending are kept."""
    nl = "\r\n" if "\r\n" in text else "\n"
    out, fixed, left = [], [], []
    stack = [{"kind": "root", "closed": False, "opened": False}]
    for no, ln in enumerate(text.split(nl), 1):
        kw = _kw(split_comment(ln)[0])
        top = stack[-1]
        if kw == "if":
            stack.append({"kind": "if", "closed": False, "opened": False})
        elif kw == "while":
            stack.append({"kind": "while", "closed": False, "opened": False})
        elif kw == "elseif" and top["kind"] != "if":
            if top["closed"]:
                left.append((no, "after_endif"))
            else:
                out.append(ELSEIF_RE.sub(r"\1if", ln, count=1))
                fixed.append((no, "opens"))
                stack.append({"kind": "if", "closed": False, "opened": True, "line": no})
                continue
        elif kw == "endif":
            if top["kind"] == "if":
                stack.pop()
            stack[-1]["closed"] = True          # a closed chain, or a stray endif that breaks the conditional
        elif kw == "endwhile":
            if top["kind"] == "while":
                stack.pop()
        out.append(ln)
    still_open = {fr["line"] for fr in stack if fr["opened"]}
    if still_open:
        return text, [], left + [(no, "unclosed" if no in still_open else "other_unclosed") for no, _r in fixed]
    return nl.join(out), fixed, left


def elseif_open(text):
    """(new text, count): each 'elseif' that opens a conditional becomes 'if' (see elseif_scan)."""
    new, fixed, _left = elseif_scan(text)
    return new, len(fixed)


# if (0x0106), elseif (0x0108), while (0x010E): opcode, jump byte, expression length byte, then the expression:
# the left side in RPN, the comparison, the right side in RPN
COND_OPS = (b"\x06\x01", b"\x08\x01", b"\x0e\x01")
COMPARE = {b"==", b"!=", b">=", b"<=", b">", b"<"}
ARITH = {b"+", b"-", b"*", b"/"}


def _expr_tokens(e):
    """Tokens of a compiled expression made only of locals, globals, numbers and operators; None for anything
    else (a function call, a reference, a string): those are never judged."""
    out, i = [], 0
    while i < len(e):
        c = e[i:i + 1]
        if c == b" ":
            i += 1
        elif c in (b"s", b"l", b"f") and i + 3 <= len(e):
            out.append(e[i:i + 3])
            i += 3
        elif c == b"G" and i + 2 <= len(e) and i + 2 + e[i + 1] <= len(e):
            out.append(e[i:i + 2 + e[i + 1]])
            i += 2 + e[i + 1]
        else:
            m = re.match(rb"(==|!=|>=|<=|[<>+*/]|-?[0-9.]+|-)(?= |$)", e[i:])
            if not m:
                return None
            out.append(m.group(1))
            i += len(m.group(1))
    return out


def _rpn_ok(tokens):
    depth = 0
    for tk in tokens:
        if tk == b"-" and depth == 1:      # `- 1` compiles as `1 -`: a negation, not a subtraction short a value
            continue
        depth = depth - 1 if tk in ARITH else depth + 1
        if depth < 1:
            return False
    return depth == 1


def miscompiled_spans(code):
    """[(start, end)] of if/elseif/while expressions in compiled script code whose RPN doesn't reduce to one value
    on each side of the comparison (the Construction Set compiles `a + b + c >= 3` as `a b + c >= 3 +`: the game
    reports "Left eval" / "Right eval" and the condition never works)."""
    spans = []
    for op in COND_OPS:
        i = code.find(op)
        while i >= 0:
            start = i + 4
            if start <= len(code) and code[start:start + 1] == b" ":
                n = code[i + 3]
                toks = _expr_tokens(code[start:start + n]) if start + n <= len(code) else None
                cmp = [k for k, tk in enumerate(toks or ()) if tk in COMPARE]
                if toks and len(cmp) == 1 and not (_rpn_ok(toks[:cmp[0]]) and _rpn_ok(toks[cmp[0] + 1:])):
                    spans.append((start, start + n))
            i = code.find(op, i + 1)
    return sorted(spans)


def only_spans_differ(shipped, compiled, spans):
    """The recompiled code is the shipped code with only those expressions changed (same length, the same tokens
    reordered): the source is the one it was compiled from, and nothing else moves."""
    if len(shipped) != len(compiled):
        return False
    inside = lambda k: any(a <= k < b for a, b in spans)   # noqa: E731
    if not all(x == y or inside(k) for k, (x, y) in enumerate(zip(shipped, compiled))):
        return False
    # inside an expression: the same operands in the same order (a digit swap, swapped locals or a reversed
    # subtraction is not "the same tokens reordered") and the same operators and comparison, only moved
    for a, b in spans:
        old, new = _expr_tokens(shipped[a:b]), _expr_tokens(compiled[a:b])
        if old is None or new is None:                 # not made only of locals, globals, numbers and operators
            return False
        operators = ARITH | COMPARE
        if [t for t in old if t not in operators] != [t for t in new if t not in operators]:
            return False
        if Counter(t for t in old if t in operators) != Counter(t for t in new if t in operators):
            return False
    return True


def script_owners(plugins):
    """{script id lower: {object ids lower}}: each object's last SCRI in load order, our patch left out. A script
    any script or dialogue result starts with StartScript is left out: it may run with no reference, or on
    another one, where an implicit target is not its own object."""
    script_of, started = {}, set()
    for name, path in plugins:
        if OUR.is_patch_name(name):          # our own patches (this one among them) are never input
            continue
        for _off, tag, flags, body in iter_records(read_plugin_bytes(path)):
            if tag in ("SCPT", "INFO"):
                code = first_sub(body, b"SCTX" if tag == "SCPT" else b"BNAM")
                if code:
                    started.update(t.lower() for t in START_RE.findall(cstr(code)))
                continue
            if tag in ("DIAL", "CELL", "LAND", "PGRD", "TES3", "GMST", "GLOB"):
                continue
            scri = first_sub(body, b"SCRI")
            oid = first_sub(body, b"NAME")
            if oid is None:
                continue
            oid = cstr(oid).lower()
            if flags & 0x20 or not scri:
                script_of.pop(oid, None)
            else:
                script_of[oid] = cstr(scri).lower()
    owners = {}
    for oid, sid in script_of.items():
        if sid not in started:
            owners.setdefault(sid, set()).add(oid)
    return owners


# ----------------------------------------------------------------------------------------- sounds and lengths

class SoundLengths:
    """Length in seconds of a sound ID's file: mwsoundguard's cache when the file is unchanged, the loose file,
    then the BSAs (bytes copied to a temporary file to measure). None when it can't be measured."""

    def __init__(self, data_dir, plugins, bsas):
        import mwdialog_soundcache as SC
        self.SC, self.data_dir, self.bsas, self.memo = SC, data_dir, list(bsas or []), {}
        self.files = SC.winning_sounds(plugins)
        self.ffprobe = SC.find_ffprobe()
        try:
            with open(os.path.join(data_dir, "MWSE", "config", SC.CACHE_NAME), encoding="utf-8") as f:
                self.cache = json.load(f).get("sounds") or {}
        except (OSError, ValueError, AttributeError):
            self.cache = {}

    def __call__(self, sound_id):
        if sound_id in self.memo:
            return self.memo[sound_id]
        self.memo[sound_id] = got = self._measure(sound_id)
        return got

    def _measure(self, sound_id):
        fn = self.files.get(sound_id)
        if not fn:
            return None
        loose = os.path.join(self.data_dir, "Sound", *fn.replace("/", "\\").split("\\"))
        if os.path.isfile(loose):
            st, c = os.stat(loose), self.cache.get(sound_id)
            if isinstance(c, dict) and c.get("size") == st.st_size and c.get("mtime_ns") == str(st.st_mtime_ns):
                return c.get("length")
            try:
                return self.SC.sound_duration(loose, self.ffprobe)
            except (OSError, ValueError):
                return None
        from mwdialog_bsa import bsa_index
        want = ("sound\\" + fn.replace("/", "\\")).lower()
        for b in self.bsas:
            try:
                hit = bsa_index(b).get(want)
            except Exception:                      # a damaged archive: try the next one
                continue
            if hit:
                off, size = hit
                try:
                    total = os.path.getsize(b)
                except OSError:
                    continue
                if size > MAX_SOUND_BYTES or off < 0 or off + size > total:
                    continue                       # outside the archive, or too big to copy out safely
                fd, tmp = tempfile.mkstemp(suffix=os.path.splitext(fn)[1] or ".wav")
                try:
                    with open(b, "rb") as f, os.fdopen(fd, "wb") as out:
                        f.seek(off)
                        left = size
                        while left > 0:
                            chunk = f.read(min(left, 1 << 20))
                            if not chunk:
                                raise OSError("archived sound is cut short")
                            out.write(chunk)
                            left -= len(chunk)
                    return self.SC.sound_duration(tmp, self.ffprobe)
                except (OSError, ValueError):
                    return None
                finally:
                    os.remove(tmp)
        return None


# ----------------------------------------------------------------------------------------------- the plugin

def raw_record(tag, body, flags=0):
    return tag.encode("ascii") + struct.pack("<III", len(body), 0, flags) + body


def with_source(raw, text):
    """The SCPT record with its source (SCTX) replaced."""
    body = raw[16:]
    subs = [pack_sub("SCTX", enc(text)) if n == "SCTX" else pack_sub(n, d) for n, d in iter_subs(body)]
    return raw_record("SCPT", b"".join(subs), struct.unpack_from("<I", raw, 12)[0])


def epoch_global():
    return raw_record("GLOB", pack_sub("NAME", enc(EPOCH) + b"\0") + pack_sub("FNAM", b"s")
                      + pack_sub("FLTV", struct.pack("<f", 0.0)))


def plugin_bytes(masters, records, description):
    """A TES3 plugin: header (author mwdialog_check, masters with their sizes), then `records` (raw bytes)."""
    hedr = (struct.pack("<fI", 1.3, 0) + b"mwdialog_check".ljust(32, b"\0")
            + enc(description)[:255].ljust(256, b"\0") + struct.pack("<I", len(records)))
    subs = [pack_sub("HEDR", hedr)]
    for name, mpath in masters:
        subs += [pack_sub("MAST", enc(name) + b"\0"), pack_sub("DATA", struct.pack("<Q", os.path.getsize(mpath)))]
    hb = b"".join(subs)
    return b"TES3" + struct.pack("<III", len(hb), 0, 0) + hb + b"".join(records)


def winning_scripts(plugins):
    """{script id lower: (plugin name, raw record, source text)} of the scripts that win, our patch left out."""
    out = {}
    for name, path in plugins:
        if OUR.is_patch_name(name):          # our own patches (this one among them) are never input
            continue
        for _off, tag, flags, body in iter_records(read_plugin_bytes(path)):
            if tag != "SCPT":
                continue
            schd = first_sub(body, b"SCHD")
            if not schd:
                continue
            sid = cstr(schd[:32]).lower()
            if flags & 0x20:
                out.pop(sid, None)
                continue
            out[sid] = (name, raw_record("SCPT", body, flags), dec(first_sub(body, b"SCTX") or b""))
    return out


def masters_for(owners, plugins):
    """The owner plugins and every master they need, in load order: [(name, path)]."""
    pos = {n.lower(): i for i, (n, _p) in enumerate(plugins)}
    path_of = {n.lower(): (n, p) for n, p in plugins}
    want, todo = set(), [o.lower() for o in owners]
    while todo:
        n = todo.pop()
        if n in want or n not in path_of:
            continue
        want.add(n)
        todo += [m.lower() for m in read_header_masters(path_of[n][1])]
    return [path_of[n] for n in sorted(want, key=lambda n: pos[n])]


def run_mwrecompile(exe, data_dir, plugin, report, out=None):
    """{script id lower: (status, messages)} from MWRecompile's report. Raises RuntimeError on a usage/file error."""
    cmd = [exe, plugin, "-k", "-q", "-d", data_dir, "--report", report] + (["-o", out, "--no-backup"] if out else ["-n"])
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
    if r.returncode not in (0, 1) or not os.path.isfile(report):
        raise RuntimeError(f"MWRecompile failed (exit {r.returncode}): {(r.stderr or r.stdout).strip()[-600:]}")
    rows = {}
    with open(report, encoding="utf-8", errors="replace") as f:
        next(f, None)
        for line in f:
            parts = line.rstrip("\r\n").split("\t")
            if len(parts) >= 2:
                rows[parts[0].lower()] = (parts[1], parts[7] if len(parts) > 7 else "")
    return rows


# ---------------------------------------------------------------------------------------------- the command

CONDITIONALS_DATA = "mwconditionals_data.json"       # Data Files\\MWSE\\config\\, read by mwsuite's Conditionals MCM page
COND_WHY = {
    "opens": "an elseif opens the conditional (no if before it): made if",
    "after_endif": "an elseif follows an endif that closed an earlier conditional: the endif breaks it, reported only",
    "unclosed": "an elseif opens a conditional that is never closed with endif: left as is",
    "other_unclosed": "an elseif opens a conditional, but another conditional in this script is never closed with "
                      "endif: left as is",
    "gate": "its source doesn't recompile to the bytecode it ships with (stale source or a compiler difference): left as is",
    "compile": "the rewritten script didn't compile: left as is",
}


COND_STATUS = {          # reason -> JSON status (after_endif is report-only: detected, never rewritten)
    "opens": "fixed", "after_endif": "reported",
    "unclosed": "left", "other_unclosed": "left", "gate": "left", "compile": "left",
}


def conditional_entries(found, patched, skipped):
    """The Conditionals data: (fixed, reported, left), each entry {script, plugin, status, reason, why, lines}, from
    found {id: {owner, name, fixed, left}} (every script with an elseif that is not part of an open chain),
    patched and skipped (build's results). after_endif is reported only. A rewrite the recompile gate or the
    compiler stopped is left."""
    buckets = {"fixed": [], "reported": [], "left": []}
    for sid, f in sorted(found.items(), key=lambda kv: (kv[0].lower(), kv[1]["owner"].lower())):
        hits = list(f["fixed"])
        if hits and sid not in patched:
            why = skipped.get(sid, (None, ""))[1]
            code = "compile" if why.startswith("the rewritten script didn't compile") else "gate"
            left_extra, hits = [(no, code) for no, _r in hits], []
        else:
            left_extra = []
        for rows in (hits, sorted(f["left"] + left_extra)):
            for reason in dict.fromkeys(r for _no, r in rows):
                status = COND_STATUS[reason]
                buckets[status].append({"script": f.get("name", sid), "plugin": f["owner"], "status": status,
                                        "reason": reason, "why": COND_WHY[reason],
                                        "lines": [no for no, r in rows if r == reason]})
    return buckets["fixed"], buckets["reported"], buckets["left"]


def build(args, plugins, bsas, exe, conditionals=None):
    """build_scripts, and (conditionals: a list to fill) the Conditionals data:
    [fixed entries, reported entries, left entries] (conditional_entries)."""
    found = {}
    result = _build(args, plugins, bsas, exe, found)
    if conditionals is not None:
        conditionals[:] = conditional_entries(found, result[2], result[3])
    return result


def _build(args, plugins, bsas, exe, found):
    """Scan, rewrite, gate and compile. Returns (records for the patch, masters, patched, skipped):
    patched {id: info}, skipped {id: (owner, reason)}. found (filled): the elseif cases of every script."""
    data_dir = os.path.abspath(args.data_dir)
    mode = getattr(args, "scriptfix_loop_mode", None) or "flag"
    lengths = SoundLengths(data_dir, plugins, bsas)
    scripts = winning_scripts(plugins)
    owners = script_owners(plugins)
    plans, skipped, selfref, elseif_fixed, miscompiled = {}, {}, {}, {}, {}
    for sid, (owner, raw, text) in scripts.items():
        low = text.lower()
        new, groups = text, []
        guarded_play = "getsoundplaying" in low and any(p in low for p in PLAYS)
        possible_weather_loop = "getcurrentweather" in low and "stopsound" in low and "playloop" in low
        if guarded_play or possible_weather_loop:
            try:
                new, groups = rewrite(text, lengths, mode)
            except Skip as e:
                if "no play under a GetSoundPlaying-is-0 test or matched weather loop" not in str(e):
                    skipped[sid] = (owner, str(e))
        own = owners.get(sid, ())
        if len(own) == 1 and "item" in low:     # attached to several objects, "X"-> means X, not itself
            new, n = self_target(new, next(iter(own)))
            if n:
                selfref[sid] = n
        new, el_fixed, el_left = elseif_scan(new)
        if el_fixed:
            elseif_fixed[sid] = len(el_fixed)
        if el_fixed or el_left:        # line numbers from the source as shipped, not as the other rules rewrote it
            _o, o_fixed, o_left = elseif_scan(text)
            begin = re.search(r'^\s*begin\s+"?([^\s"]+)', text, re.I | re.M)
            found[sid] = {"owner": owner, "name": begin.group(1) if begin else sid, "fixed": o_fixed if len(o_fixed) == len(el_fixed) else el_fixed,
                          "left": o_left if len(o_left) == len(el_left) else el_left}
        spans = miscompiled_spans(first_sub(raw[16:], b"SCDT") or b"")
        if spans:
            miscompiled[sid] = spans
        if groups or selfref.get(sid) or elseif_fixed.get(sid) or spans:
            plans[sid] = (owner, raw, new, groups)
    if not plans:
        return [], [], {}, skipped
    masters = masters_for({o for o, _r, _n, _g in plans.values()}, plugins)
    with tempfile.TemporaryDirectory(prefix="mwscriptfix-") as tmp:
        # the fidelity gate: the unchanged source must give back the shipped bytecode
        # (a miscompiled script: the source must give back the shipped bytecode except inside its broken expressions)
        stage = os.path.join(tmp, "gate.esp")
        gate_out = os.path.join(tmp, "gate_out.esp")
        write_plugin_bytes(stage, plugin_bytes(masters, [r for _o, r, _n, _g in plans.values()], "MWScriptFix gate"))
        rows = run_mwrecompile(exe, data_dir, stage, os.path.join(tmp, "gate.tsv"), gate_out if miscompiled else None)
        regated = {}
        if miscompiled and os.path.isfile(gate_out):
            for _off, tag, _fl, body in iter_records(read_plugin_bytes(gate_out)):
                if tag == "SCPT":
                    regated[cstr(first_sub(body, b"SCHD")[:32]).lower()] = first_sub(body, b"SCDT") or b""
        for sid in list(plans):
            status, msg = rows.get(sid, ("missing", ""))
            if sid in miscompiled and status == "recompiled" and only_spans_differ(
                    first_sub(plans[sid][1][16:], b"SCDT") or b"", regated.get(sid, b""), miscompiled[sid]) \
                    and not miscompiled_spans(regated.get(sid, b"")):
                continue
            if sid in miscompiled and status == "unchanged":       # MWRecompile writes it the same: not ours to fix
                del miscompiled[sid]
                if not (plans[sid][3] or selfref.get(sid) or elseif_fixed.get(sid)):
                    del plans[sid]
                continue
            if sid in miscompiled and status == "recompiled":
                skipped[sid] = (plans.pop(sid)[0], "a broken condition, but recompiling changes more than that "
                                                   "condition (stale source): left as is")
                continue
            if status != "unchanged":
                why = ("its source doesn't compile: " + msg) if status == "ERROR" else \
                      "its source doesn't recompile to the bytecode it ships with (stale source, or a compiler difference)"
                skipped[sid] = (plans.pop(sid)[0], why.strip())
        if not plans:
            return [], masters, {}, skipped
        # the rewritten scripts, compiled with MWSF_Epoch defined beside them
        stage = os.path.join(tmp, "patch.esp")
        out = os.path.join(tmp, "compiled.esp")
        write_plugin_bytes(stage, plugin_bytes(masters, [epoch_global()] + [with_source(r, n) for _o, r, n, _g in plans.values()],
                                               "MWScriptFix stage"))
        rows = run_mwrecompile(exe, data_dir, stage, os.path.join(tmp, "patch.tsv"), out)
        records, patched = [epoch_global()], {}
        compiled = {}
        for _off, tag, flags, body in iter_records(read_plugin_bytes(out)):
            if tag == "SCPT":
                compiled[cstr(first_sub(body, b"SCHD")[:32]).lower()] = raw_record("SCPT", body, flags)
        for sid, (owner, _raw, _new, groups) in plans.items():
            status, msg = rows.get(sid, ("missing", ""))
            if status != "recompiled" or sid not in compiled:
                skipped[sid] = (owner, f"the rewritten script didn't compile ({status}): {msg}".strip())
                continue
            records.append(compiled[sid])
            patched[sid] = {"owner": owner, "groups": groups, "selfTarget": selfref.get(sid, 0),
                            "elseifOpen": elseif_fixed.get(sid, 0), "miscompiled": len(miscompiled.get(sid, ()))}
            # the sound rule may have given up on it before another rule rewrote it: rewritten, not left as is
            # (the sound rule's reason stays in the text report)
            left_why = skipped.pop(sid, None)
            if left_why:
                patched[sid]["soundLeft"] = left_why[1]
    return records, masters, patched, skipped


def conditional_counts(conditionals):
    """(fixed, reported, left) entry counts of the Conditionals data (build's conditionals list)."""
    fixed, reported, left = conditionals if conditionals else ([], [], [])
    return len(fixed), len(reported), len(left)


def write_report(game_dir, patched, skipped, mode, dry_run, conditionals=None, inputs=()):
    """The text report: rewritten scripts, scripts left as they are and (conditionals: build's Conditionals data)
    the elseif cases, the report-only ones included. A dry run (--scriptfix-report) writes it to the cache, never
    the game folder."""
    path = (MP.cache_path if dry_run else MP.state_path)(game_dir, REPORT_FILE)   # a dry run: never the game folder
    nf, nr, nl = conditional_counts(conditionals)
    lines = [f"; {REPORT_FILE}: mwdialog_check --scriptfix ({time.strftime('%Y-%m-%d %H:%M')}"
             + (", dry run: nothing installed" if dry_run else "") + f"; loop mode {mode})",
             f"; {len(patched)} script(s) rewritten into {SCRIPTFIX_NAME}; {len(skipped)} left as they are "
             "(still guarded by mwsoundguard).",
             f"; conditionals: {nf} fixed, {nr} reported (elseif after endif: report-only), {nl} left as they are.",
             "", "REWRITTEN"]
    if inputs:
        lines[1:1] = ["; " + entry for entry in inputs]
    for sid, info in sorted(patched.items(), key=lambda kv: (kv[1]["owner"].lower(), kv[0])):
        what = "; ".join(f"{g['kind']} {', '.join(g['sounds'])}" + (f" on {g['ref']}" if g["ref"] else "")
                         for g in info["groups"])
        if info.get("selfTarget"):
            what = "; ".join(filter(None, [what, f"{info['selfTarget']} AddItem/RemoveItem on its own object made implicit"]))
        if info.get("elseifOpen"):
            what = "; ".join(filter(None, [what, f"{info['elseifOpen']} 'elseif' opening a chain made 'if'"]))
        if info.get("miscompiled"):
            what = "; ".join(filter(None, [what, f"{info['miscompiled']} condition(s) the Construction Set compiled "
                                                 f"wrong recompiled from the unchanged source"]))
        if info.get("soundLeft"):
            what = "; ".join(filter(None, [what, f"sound loop left as is: {info['soundLeft']}"]))
        lines.append(f"  {info['owner']}\t{sid}\t{what}")
    lines += ["", "LEFT AS THEY ARE (class X)"]
    for sid, (owner, why) in sorted(skipped.items(), key=lambda kv: (kv[1][0].lower(), kv[0])):
        lines.append(f"  {owner}\t{sid}\t{why}")
    if conditionals:
        for head, entries in zip(("CONDITIONALS FIXED", "CONDITIONALS REPORTED (report-only, never rewritten)",
                                  "CONDITIONALS LEFT AS THEY ARE"), conditionals):
            lines += ["", head]
            for e in entries:
                where = ("line " if len(e["lines"]) == 1 else "lines ") + ", ".join(str(n) for n in e["lines"])
                lines.append(f"  {e['plugin']}\t{e['script']}\t{where}: {e['why']}")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return path


def _code_digest():
    """A short digest of this module: the MWSE helper and --fix can tell a patch built by older rules."""
    import hashlib
    try:
        with open(os.path.abspath(__file__), "rb") as f:
            return hashlib.sha1(f.read().replace(b"\r\n", b"\n")).hexdigest()[:12]
    except OSError:
        return MP.code_stamp("mwdialog_scriptfix")


def scriptfix_is_stale(data_dir):
    """True when mwscriptfix_data.json was written by a different version of this module (the plugin then
    holds the old rules' choices: rerun --scriptfix)."""
    try:
        with open(os.path.join(data_dir, "MWSE", "config", DATA_JSON), encoding="utf-8") as f:
            return json.load(f).get("code") != _code_digest()
    except (OSError, ValueError, AttributeError):
        return False


def _load_order_with(args, add):
    """Put the patch in the load order (just before the Multipatch, else last), or take it out."""
    from mwdialog_loadorder import read_load_order, set_game_files
    cur = read_load_order(args) or []
    rest = [n for n in cur if n.lower() not in (SCRIPTFIX_NAME.lower(), OLD_NAME.lower())]
    if add:
        after = {x.lower() for x in OUR.tail_after(SCRIPTFIX_NAME)}        # the patches that load after this one
        at = next((i for i, n in enumerate(rest) if n.lower() in after), len(rest))
        new = rest[:at] + [SCRIPTFIX_NAME] + rest[at:]
    else:
        new = rest
    if new != cur:
        game_dir = os.path.dirname(os.path.abspath(args.data_dir))
        set_game_files(args.ini or os.path.join(game_dir, "Morrowind.ini"), new, "--scriptfix")
        return True
    return False


def run_scriptfix(args, plugins, bsas, standalone=True, input_issues=()):
    """--scriptfix (and the --fix step). Returns an exit code: 0 done, 1 nothing to do / skipped, 2 failed."""
    data_dir = os.path.abspath(args.data_dir)
    game_dir = os.path.dirname(data_dir)
    print("\n" + "=" * 70 + "\nSCRIPT FIXES (--scriptfix)\n" + "=" * 70)
    report_only = getattr(args, "scriptfix_report", False)
    if args.dry_run and not report_only:
        print("  Dry run: recompilation, report, and patch deferred.")
        return 0
    mode = getattr(args, "scriptfix_loop_mode", None) or "flag"
    inputs = []
    if report_only:
        inputs = [f"{len(plugins)} plugin(s) scanned."] + list(input_issues)
        if not plugins:
            print("  No plugins could be scanned.", file=sys.stderr)
            print(f"  Full report: {write_report(game_dir, {}, {}, mode, True, inputs=inputs)}")
            return 2
        if input_issues:
            inputs.insert(0, "Incomplete input. Review the diagnostics before relying on this report.")
    exe = MP.find_mwrecompile(game_dir, getattr(args, "mwrecompile", None))
    if not exe:
        print("  MWRecompile.exe not found (tools\\MWRecompile\\, --mwrecompile, or MWRECOMPILE): skipped.")
        return 2 if standalone else 1
    dry = bool(report_only)
    sf_t0 = time.time()
    try:
        conditionals = []
        records, masters, patched, skipped = build(args, plugins, bsas, exe, conditionals)
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as e:
        print(f"  NOT built: {e}")
        return 2
    report = write_report(game_dir, patched, skipped, mode, dry, conditionals, inputs=inputs)
    nf, nr, nl = conditional_counts(conditionals)
    print(f"  {len(patched)} script(s) rewritten, {len(skipped)} left as they are; conditionals: {nf} fixed, "
          f"{nr} reported, {nl} left (report: {os.path.basename(report)})")
    if dry:
        print("  Dry run: nothing installed.")
        print(f"[{int(time.time() - sf_t0)}s] Script-fix patch: report only")
        print(f"  Full report: {report}")
        return 0
    path = os.path.join(data_dir, SCRIPTFIX_NAME)
    data_path = os.path.join(data_dir, "MWSE", "config", DATA_JSON)
    if not patched:
        code = undo(args, quiet=True) or 1
        write_conditionals(data_dir, conditionals, "")      # after undo, which takes the old file out
        return code
    for gone in retire_old(data_dir):
        print(f"  {gone}: removed (renamed to {SCRIPTFIX_NAME if gone == OLD_NAME else DATA_JSON})")
    import mwdialog_backup as MB
    st = os.stat(path) if os.path.exists(path) else None
    desc = f"MWScriptFix: {len(patched)} scripts rewritten (sound loops, own-object targets, open elseif); generated, do not edit"
    payload = plugin_bytes(masters, records, desc)
    if st is None or read_plugin_bytes(path) != payload:
        if st:
            shutil.copy2(path, MB.backup_path(path))
        write_plugin_bytes(path, payload, keep_times=st)
    else:
        import mwdialog_hashes as MH
        MH.note_written_plugin(path, payload)
    if st is None:
        from mwdialog_patchfile import next_free_date
        when = next_free_date(data_dir, SCRIPTFIX_NAME)
        if when:
            os.utime(path, (when, when))
    os.makedirs(os.path.dirname(data_path), exist_ok=True)
    data = {"version": 1, "plugin": SCRIPTFIX_NAME, "loopMode": mode, "built": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "scripts": {sid: {"owner": i["owner"], "loopFlags": [g["var"] for g in i["groups"] if g["kind"] == "loop"],
                              "repairs": [("loop: " if g["kind"] == "loop" else "one-shot: ") + ", ".join(g["sounds"])
                                          + (f" (on {g['ref']})" if g["ref"] else "") for g in i["groups"]]
                              + ([f"AddItem/RemoveItem on its own object made implicit ({i['selfTarget']})"]
                                 if i.get("selfTarget") else [])
                              + ([f"'elseif' opening a chain made 'if' ({i['elseifOpen']})"]
                                 if i.get("elseifOpen") else [])
                              + ([f"miscompiled condition recompiled ({i['miscompiled']})"]
                                 if i.get("miscompiled") else [])}
                        for sid, i in sorted(patched.items())},       # repairs: shown in its MCM page
            # left as they are, with the reason: mwsoundguard quotes it when one of them runs away, so a log line
            # says why the recompile didn't take it (and a stale patch shows as "built by older code")
            "skipped": {sid: {"owner": o, "why": w} for sid, (o, w) in sorted(skipped.items())},
            "code": _code_digest()}
    tmp = data_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
    os.replace(tmp, data_path)
    write_conditionals(data_dir, conditionals, SCRIPTFIX_NAME)
    moved = _load_order_with(args, True)
    print(f"  {SCRIPTFIX_NAME}: written ({len(records) - 1} script(s))" + ("; added to the load order" if moved else ""))
    print(f"  {DATA_JSON}: written for the mwscriptfix MWSE helper")
    print(f"[{int(time.time() - sf_t0)}s] Script-fix patch: {len(patched)} script(s) rewritten, "
          f"{len(skipped)} left as they are")
    return 0


def write_conditionals(data_dir, conditionals, plugin):
    """Data Files\\MWSE\\config\\mwconditionals_data.json for mwsuite's Conditionals MCM page: every script with an
    elseif that is not part of an open chain, as fixed, reported or left, each with plugin, script id, status,
    lines and a plain reason (ASCII). after_endif is reported only (detected, never rewritten). Written atomically,
    like the suite's other data files; removed with --scriptfix-undo. A scan that found nothing writes it with zero
    counts and empty lists, so the page can tell "ran, nothing found" from "never ran"."""
    fixed, reported, left = conditionals if conditionals else ([], [], [])
    path = os.path.join(data_dir, "MWSE", "config", CONDITIONALS_DATA)
    payload = {"version": 1, "generated": time.strftime("%Y-%m-%d %H:%M:%S"), "plugin": plugin,
               "counts": {"fixed": len(fixed), "reported": len(reported), "left": len(left)},
               "fixed": fixed, "reported": reported, "left": left, "code": _code_digest()}
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=True, indent=1)
    os.replace(tmp, path)
    print(f"  {CONDITIONALS_DATA}: {len(fixed)} fixed, {len(reported)} reported, {len(left)} left as they are "
          f"(for mwsuite's Conditionals page)")
    return len(fixed) + len(reported) + len(left)


def retire_old(data_dir):
    """The patch and data file under their names from before the rename to scriptfix (backed up first)."""
    done = []
    old = os.path.join(data_dir, OLD_NAME)
    if os.path.exists(old):
        import mwdialog_backup as MB
        shutil.copy2(old, MB.backup_path(old))
        os.remove(old)
        done.append(OLD_NAME)
    old = os.path.join(data_dir, "MWSE", "config", OLD_DATA)
    if os.path.exists(old):
        os.remove(old)
        done.append(OLD_DATA)
    return done


def undo(args, quiet=False):
    """--scriptfix-undo: take the patch out (backed up first), with its helper data and its load-order entry."""
    data_dir = os.path.abspath(args.data_dir)
    path = os.path.join(data_dir, SCRIPTFIX_NAME)
    data_path = os.path.join(data_dir, "MWSE", "config", DATA_JSON)
    done = []
    if args.dry_run:
        print(f"  Dry run: would remove {SCRIPTFIX_NAME} and {DATA_JSON}.")
        return 0
    if os.path.exists(path):
        import mwdialog_backup as MB
        shutil.copy2(path, MB.backup_path(path))
        os.remove(path)
        done.append(SCRIPTFIX_NAME)
    if os.path.exists(data_path):
        os.remove(data_path)
        done.append(DATA_JSON)
    cond_path = os.path.join(data_dir, "MWSE", "config", CONDITIONALS_DATA)
    if os.path.exists(cond_path):
        os.remove(cond_path)
        done.append(CONDITIONALS_DATA)
    done += retire_old(data_dir)
    if _load_order_with(args, False):
        done.append("its load-order entry")
    if done or not quiet:
        print("  --scriptfix-undo: removed " + (", ".join(done) if done else "nothing (not installed)"))
    return 0
