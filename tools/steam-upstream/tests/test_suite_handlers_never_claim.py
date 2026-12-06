"""A handler that returns any value claims the event: MWSE skips every handler after it. On events nobody should
claim (a load, a menu closing, a cell change...) that silently breaks other mods: scriptedItemStacks returned its
count from `loaded`, so Modernized 1st Person Experience's sneak add-on never reset the player's scale after a
load (camera at the floor, the inventory paperdoll at two-thirds height). Suite handlers on these events must
return nothing at their own level (returns inside nested functions are theirs)."""
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SUITE = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite")
EVENTS = ("loaded", "menuExit", "menuEnter", "cellChanged", "initialized", "simulate", "enterFrame")
REG = re.compile(r'event\.register\(\s*(?:tes3\.event\.(\w+)|"(\w+)")\s*,\s*([\w\.:]+|function)')
TOK = re.compile(r'--\[(=*)\[.*?\]\1\]|--[^\n]*|"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'|\[(=*)\[.*?\]\2\]'
                 r'|\b(function|if|do|repeat|until|end|return)\b', re.S)


def own_returns(src, start):
    """valued returns of the function starting at `start`, outside any function nested in it"""
    depth, fdepth, found = 0, [], []
    for m in TOK.finditer(src, start):
        w = m.group(3)
        if not w:
            continue
        if w in ("function", "if", "do", "repeat"):
            depth += 1
            if w == "function":
                fdepth.append(depth)
        elif w in ("end", "until"):
            if fdepth and fdepth[-1] == depth:
                fdepth.pop()
            depth -= 1
            if depth == 0:
                return found
        elif w == "return" and len(fdepth) == 1:
            value = re.sub(r"\s+end\b.*$", "", src[m.end():src.find("\n", m.end())].strip())
            # a call's result can't be judged here (unload(...), stop() give nil); anything else is a value
            if value and not re.match(r"(end\b|--)", value) and not re.fullmatch(r"[\w.:]+\(.*\)", value):
                found.append(value)
    return found


def test_suite_handlers_on_unclaimable_events_return_nothing():
    bad = []
    for dp, _, files in os.walk(SUITE):
        for f in files:
            if not f.endswith(".lua"):
                continue
            path = os.path.join(dp, f)
            src = open(path, encoding="utf-8").read()
            for m in REG.finditer(src):
                if (m.group(1) or m.group(2)) not in EVENTS:
                    continue
                name = m.group(3)
                if name != "function" and src[m.end(3):m.end(3) + 1] == "(":
                    continue                       # a handler built by a call: guarded(function ...)
                if name == "function":
                    start = m.start(3)
                else:
                    short = re.split(r"[.:]", name)[-1]
                    head = r"local\s+function\s+" if name == short else r"function\s+[\w.:]*[.:]"
                    d = re.search(head + re.escape(short) + r"\s*\(|\b" + re.escape(name) + r"\s*=\s*function\s*\(",
                                  src)
                    if not d:
                        continue
                    start = src.find("function", d.start())
                for ret in own_returns(src, start):
                    bad.append(f"{os.path.relpath(path, SUITE)}: {name} on {m.group(1) or m.group(2)} returns {ret}")
    assert not bad, "handlers that claim the event (wrap them so nothing is returned):\n" + "\n".join(bad)
