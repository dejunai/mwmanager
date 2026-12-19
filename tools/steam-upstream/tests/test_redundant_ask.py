"""The redundant step asks whenever someone can answer: --yes doesn't answer it, every group is asked
(medium confidence and two versions too), the console is read even when stdin is redirected (Windows),
and when nobody can answer it says why and what it did."""
import builtins
import io
import os
import struct
import sys

import pytest

from conftest import fold, m, misc, rec, sub, z
from test_redundant import game, order, run, write, BASE, MW
from test_full_redundant import full_args, steps, SPEC, staged  # noqa: F401  (fixture)


def console(monkeypatch, answers):
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True, raising=False)
    asked = []
    it = iter(answers)

    def fake(prompt=""):
        asked.append(prompt)
        return next(it)
    monkeypatch.setattr(builtins, "input", fake)
    return asked


def test_full_in_a_console_turns_off_sure_ones_without_asking(staged, tmp_path, monkeypatch):
    """--full runs --redundant-auto: Small.esp, an exact copy of part of Big.esp, goes without a question."""
    asked = console(monkeypatch, ["n"] * 10)
    m.run_full(full_args(tmp_path, yes=True))
    red = next(c[0] for c in staged if c[0][0] in ("--redundant", "--redundant-auto"))
    assert "--redundant-auto" in red and "--no-interactive" not in red
    assert not [a for a in asked if "turn it off" in a]
    assert "Small.esp" not in order(tmp_path)


def test_full_redundant_auto_in_console_turns_off_sure_ones_and_asks_the_rest(staged, tmp_path, monkeypatch):
    recs = [misc(f"i{i}", 1) for i in range(8)]
    df = str(tmp_path / "Data Files")
    write(df, "Mod - A.esp", recs, MW, "adds things")
    write(df, "Mod - B.esp", recs[:7] + [misc("i7", 2)], MW, "adds things")
    m.write_load_order(str(tmp_path), order(tmp_path) + ["Mod - A.esp", "Mod - B.esp"])
    asked = console(monkeypatch, ["b"] + ["n"] * 5)              # "n" for --full's own questions at the end
    m.run_full(full_args(tmp_path, redundant_auto=True))
    red = [a for a in asked if "turn off" in a]
    assert len(red) == 1 and "keep Mod - A.esp" in red[0]       # only the two-versions pair is asked
    lo = order(tmp_path)
    assert "Small.esp" not in lo and "Mod - A.esp" not in lo and "Mod - B.esp" in lo


def test_nobody_to_ask_says_why_and_what_it_did(staged, tmp_path, capsys):
    m.run_full(full_args(tmp_path))                             # the fixture's stdin is not a console
    out = capsys.readouterr().out
    assert "Not asking: the output isn't on screen" in out or "Not asking: the input isn't a console" in out
    assert "Turning off the 1 high-confidence duplicate(s)" in fold(out)
    assert "Small.esp" not in order(tmp_path)


def test_no_interactive_says_so(tmp_path, capsys, monkeypatch):
    game(tmp_path, SPEC)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True, raising=False)
    run(tmp_path, "--redundant", "--no-interactive")
    assert "Not asking: --no-interactive was given. Reporting only" in capsys.readouterr().out


def test_spread_copies_are_covered_high_confidence_and_auto(tmp_path, monkeypatch):
    """Spread.esp's records are copies spread over two plugins ("covered"): high confidence, so --redundant-auto
    turns it off without asking (it used to be a medium-confidence question)."""
    game(tmp_path, [BASE, ("Spread.esp", [misc("a", 7), misc("b", 8)], MW, ""),
                    ("One.esp", [misc("a", 7), misc("x", 1)], MW, ""), ("Two.esp", [misc("b", 8), misc("y", 1)], MW, "")])
    asked = console(monkeypatch, [])
    run(tmp_path, "--redundant-auto")
    assert asked == []
    assert "Spread.esp" not in order(tmp_path)


def test_answered_pairs_are_skipped_with_a_note(tmp_path, monkeypatch, capsys):
    game(tmp_path, SPEC)
    console(monkeypatch, ["k"])
    run(tmp_path, "--redundant")
    capsys.readouterr()
    asked = console(monkeypatch, [])
    run(tmp_path, "--redundant")
    out = capsys.readouterr().out
    assert asked == [] and "Already answered, not asked again (keep both" in fold(out) and "Big.esp + Small.esp" in fold(out)


def cell_of(name, refs):
    """A cell placing `refs`: a plugin with one does something nothing else must use (never an unused-records orphan)."""
    body = sub("NAME", z(name)) + sub("DATA", struct.pack("<Iii", 1, 0, 0))
    for n, r in enumerate(refs, 1):
        body += sub("FRMR", struct.pack("<I", n)) + sub("NAME", z(r)) + sub("DATA", b"\0" * 24)
    return rec("CELL", body)


def test_q_stops_asking(tmp_path, monkeypatch):
    # Mod.esp places its own objects in a cell of its own, so it isn't a plugin that adds only unused records
    game(tmp_path, [BASE, ("Mod.esp", [misc("x", 5), misc("y", 5), cell_of("Mod Cell", ["x", "y"])], MW, ""),
                    ("Itm1.esp", [misc("a", 1), misc("x", 5)], MW, ""), ("Itm2.esp", [misc("b", 1), misc("y", 5)], MW, "")])
    asked = console(monkeypatch, ["q"])
    run(tmp_path, "--redundant")
    assert len(asked) == 1 and order(tmp_path) == ["Morrowind.esm", "Mod.esp", "Itm1.esp", "Itm2.esp"]


def test_master_itm_plugins_are_not_asked(tmp_path, monkeypatch, capsys):
    # Itm1/Itm2 only repeat Morrowind.esm: reported as ITM (a --clean matter), not asked as a pair with the master
    game(tmp_path, [BASE, ("Itm1.esp", [misc("a", 1)], MW, ""), ("Itm2.esp", [misc("b", 1)], MW, "")])
    asked = console(monkeypatch, [])
    run(tmp_path, "--redundant")
    out = fold(capsys.readouterr().out)
    assert asked == [] and order(tmp_path) == ["Morrowind.esm", "Itm1.esp", "Itm2.esp"]
    assert "identical to Morrowind.esm (ITM); left on" in out and "keep Morrowind.esm" not in out


def test_end_of_input_is_no_answer(monkeypatch):
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True, raising=False)

    def eof(_p=""):
        raise EOFError
    monkeypatch.setattr(builtins, "input", eof)
    assert m.ask("? ") is None


def test_prompt_is_flushed_first(monkeypatch):
    flushed = []

    class Out(io.StringIO):
        def flush(self):
            flushed.append(True)
    monkeypatch.setattr(sys, "stdout", Out())
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True, raising=False)
    monkeypatch.setattr(builtins, "input", lambda p="": "o")
    assert m.ask("? ") == "o" and flushed


def test_windows_console_read_when_stdin_is_redirected(monkeypatch):
    """py.exe / a wrapper can hand Python a redirected stdin while the window is a console: CONIN$ answers."""
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False, raising=False)

    class Out(io.StringIO):
        def isatty(self):
            return True
    monkeypatch.setattr(sys, "stdout", Out())
    monkeypatch.setattr(m.os, "name", "nt")
    opened = []

    def fake_open(path, *a, **k):
        opened.append(path)
        assert path == "CONIN$"
        return io.StringIO("b\n")
    # console_interactive and ask live in mwdialog_console: its open is the one they call
    monkeypatch.setattr(sys.modules["mwdialog_console"], "open", fake_open, raising=False)
    assert m.console_interactive() == (True, "")
    assert m.ask("? ") == "b" and opened == ["CONIN$", "CONIN$"]


def test_no_console_at_all(monkeypatch):
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False, raising=False)
    monkeypatch.setattr(sys, "stdout", io.StringIO())
    ok, why = m.console_interactive()
    assert not ok and "output isn't on screen" in why


def test_r_keeps_the_plugin_asked_about_and_turns_off_the_other(tmp_path, monkeypatch):
    # Small.esp doubles Big.esp: [r] keeps Small and turns Big off instead, remembered as the user's choice
    game(tmp_path, [BASE, ("Small.esp", [misc("a", 7)], MW, ""), ("Big.esp", [misc("a", 7), misc("b", 9)], MW, "")])
    asked = console(monkeypatch, ["r"])
    run(tmp_path, "--redundant")
    assert len(asked) == 1 and "[r] keep it, turn off Big.esp" in asked[0]
    assert order(tmp_path) == ["Morrowind.esm", "Small.esp"]
    off, _both = m.read_redundant(str(tmp_path))
    assert off["Big.esp"][0] == "Small.esp" and "your choice" in off["Big.esp"][1]


def test_r_keeps_an_older_build_and_turns_off_the_newer_one(tmp_path, monkeypatch):
    from test_redundant import older_game
    df = older_game(tmp_path, "installed")
    m.write_load_order(str(tmp_path), ["TD.esm", "Old.esp", "New.esp"])
    (tmp_path / "Morrowind.ini").write_text("[Game Files]\n", encoding="cp1252")
    asked = console(monkeypatch, ["r"])
    run(tmp_path, "--redundant", "--redundant-auto")
    assert len(asked) == 1 and "[r] keep it, turn off New.esp" in asked[0]
    assert order(tmp_path) == ["TD.esm", "Old.esp"]


def _swap_game(tmp_path, big_masters_of=False, lua=None):
    """Small.esp doubles Big.esp (so [r] would offer turning Big off)."""
    spec = [BASE, ("Small.esp", [misc("a", 7)], MW, ""), ("Big.esp", [misc("a", 7), misc("b", 9)], MW, "")]
    if big_masters_of:                                  # Patch.esp lists Big.esp as a master
        spec.append(("Patch.esp", [misc("q", 3), cell_of("Patch Cell", ["q"])], MW + [("Big.esp", 0)], ""))
    df, _p = game(tmp_path, spec)
    if lua:
        path = os.path.join(df, "MWSE", "mods", "mod", "main.lua")
        os.makedirs(os.path.dirname(path))
        with open(path, "w", encoding="utf-8") as f:
            f.write(lua)


def test_r_is_not_offered_for_a_plugin_other_plugins_need_as_a_master(tmp_path, monkeypatch):
    _swap_game(tmp_path, big_masters_of=True)
    asked = console(monkeypatch, ["r", "k", "k"])
    run(tmp_path, "--redundant")
    prompts = [a for a in asked if "Small.esp" in a and "turn it off" in a]
    assert len(prompts) == 1 and "[r]" not in prompts[0]
    assert "Big.esp" in order(tmp_path) and "Patch.esp" in order(tmp_path)       # "r" was not an option, nothing off


def test_r_is_not_offered_for_a_plugin_a_lua_mod_asks_for_by_name(tmp_path, monkeypatch):
    _swap_game(tmp_path, lua='if tes3.isModActive("Big.esp") then end\n')
    asked = console(monkeypatch, ["r", "k", "k"])
    run(tmp_path, "--redundant")
    prompts = [a for a in asked if "Small.esp" in a and "turn it off" in a]
    assert len(prompts) == 1 and "[r]" not in prompts[0]
    assert "Big.esp" in order(tmp_path)


def test_r_is_still_offered_when_nothing_needs_the_other_plugin(tmp_path, monkeypatch):
    _swap_game(tmp_path)
    asked = console(monkeypatch, ["k"])
    run(tmp_path, "--redundant")
    assert len(asked) == 1 and "[r] keep it, turn off Big.esp" in asked[0]
