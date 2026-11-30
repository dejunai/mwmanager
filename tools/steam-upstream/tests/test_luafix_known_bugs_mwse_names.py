"""Every Known Bugs patch names only events MWSE has.

A tes3.event or tes3.uiEvent name MWSE lacks is nil in the game: as a table key it raises "table index is nil"
(the first KB53 did this with tes3.event.uiUnactivated), and event.register(nil, ...) fails. The fixtures are MWSE's
own core/lib/tes3/event.lua and uiEvent.lua, unchanged.
"""
import os
import re

import pytest

from conftest import _load

lf = _load("mwdialog_luafix")

FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "mwse")
NAME_RE = re.compile(r'^\s*\[?"?(\w+)"?\]?\s*=\s*"(\w+)"', re.M)


def names(fname):
    with open(os.path.join(FIX, fname), encoding="utf-8") as f:
        text = f.read()
    got = {k: v for k, v in NAME_RE.findall(text)}
    assert got                      # the keys are the names (a value can differ: PartScrollBar_changed)
    return set(got)


EVENTS = names("tes3_event.lua")
UI_EVENTS = names("tes3_uiEvent.lua")


def test_the_fixtures_are_the_mwse_tables():
    assert {"uiActivated", "loaded", "cellChanged", "render", "menuExit", "referenceDeactivated"} <= EVENTS
    assert "uiUnactivated" not in EVENTS
    assert {"destroy", "mouseClick", "update"} <= UI_EVENTS
    assert len(EVENTS) > 150


def emitted(text):
    """(kind, name) for each event an emitted text names: tes3.event.X / tes3.event["X"], tes3.uiEvent.X, and
    plain event.register("X", ...) style literals (a custom event id with a dot or colon is the mod's own)."""
    for m in re.finditer(r'tes3\.event\.(\w+)|tes3\.event\[\s*"(\w+)"\s*\]', text):
        yield "event", m.group(1) or m.group(2)
    for m in re.finditer(r'tes3\.uiEvent\.(\w+)|tes3\.uiEvent\[\s*"(\w+)"\s*\]', text):
        yield "uiEvent", m.group(1) or m.group(2)
    for m in re.finditer(r'\bevent\.(?:register|unregister|isRegistered)\(\s*"([^"]*)"', text):
        if re.fullmatch(r"\w+", m.group(1)):
            yield "event", m.group(1)


def every_emitted_text():
    for rule, _plugin, path, _old, new, _what in lf.KNOWN_BUGS:
        yield rule, path, new
    for rule, _plugin, path, _old, new, _what in lf.KNOWN_BUG_UPGRADES:
        yield rule, path, new


@pytest.mark.parametrize("rule,path,new", list(every_emitted_text()),
                         ids=[f"{r}-{i}" for i, (r, _p, _n) in enumerate(every_emitted_text())])
def test_known_bug_output_names_only_real_mwse_events(rule, path, new):
    bad = [(k, n) for k, n in emitted(new) if n not in (EVENTS if k == "event" else UI_EVENTS)]
    assert not bad, f"{rule} ({path}) names events MWSE does not have: {bad}"


def test_the_guard_catches_a_made_up_event():
    assert ("event", "uiUnactivated") in set(emitted("[tes3.event.uiUnactivated] = f,"))
    assert ("uiEvent", "destroy") in set(emitted("e:registerAfter(tes3.uiEvent.destroy, f)"))
