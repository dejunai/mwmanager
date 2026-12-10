"""--redundant's questions explain themselves: each question is preceded by the 'why:' line and the comparison of
the two plugins (the report above lists only the ones it won't ask about). A master (.esm/.omwgame) is never a
turn-off candidate, never offered as the one to switch off, and never named as the kept partner: a plugin whose
records are only identical to a master's is reported as ITM (a --clean matter). Temporary folders only."""
import builtins
import sys

from conftest import fold, m, misc
from test_redundant import game, order, run, BASE, MW


def console(monkeypatch, answers, capsys=None):
    """Answer the questions; each recorded prompt carries the output printed since the previous question."""
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True, raising=False)
    asked = []
    it = iter(answers)

    def fake(prompt=""):
        before = capsys.readouterr().out if capsys is not None else ""
        asked.append((prompt, before))
        return next(it)
    monkeypatch.setattr(builtins, "input", fake)
    return asked


DUP = [BASE, ("Small.esp", [misc("a", 7)], MW, ""), ("Big.esp", [misc("a", 7), misc("b", 9)], MW, ""),
       ("Small2.esp", [misc("c", 4)], MW, ""), ("Big2.esp", [misc("c", 4), misc("d", 2)], MW, "")]


def test_each_question_is_preceded_by_its_why_and_comparison(tmp_path, monkeypatch, capsys):
    game(tmp_path, DUP)
    asked = console(monkeypatch, ["s", "s"], capsys)
    run(tmp_path, "--redundant")
    red = [(p, before) for p, before in asked if "turn it off" in p]
    assert len(red) == 2
    for prompt, before in red:
        before = fold(before)
        name = "Small.esp" if "Small.esp:" in prompt else "Small2.esp"
        keep = "Big.esp" if name == "Small.esp" else "Big2.esp"
        assert f"{name} -> turn off, keep {keep}" in before
        assert "why: all 1 of its records are identical copies of" in before
        assert "shared records: 1" in before and "identical: 1; different: 0" in before
        assert f"only in {keep}: 1" in before
        assert "#2 in the load order" in before or "#3 in the load order" in before \
            or "#4 in the load order" in before or "#5 in the load order" in before


def test_report_above_does_not_repeat_the_asked_ones(tmp_path, monkeypatch, capsys):
    game(tmp_path, DUP)
    console(monkeypatch, ["s", "s"])
    run(tmp_path, "--redundant")
    out = fold(capsys.readouterr().out)
    assert out.count("Small.esp -> turn off, keep Big.esp") == 1
    assert out.count("why:") == 2


def test_report_only_still_describes_every_candidate(tmp_path, capsys, monkeypatch):
    game(tmp_path, DUP)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False, raising=False)
    run(tmp_path, "--redundant", "--no-interactive")
    out = fold(capsys.readouterr().out)
    assert "Small.esp -> turn off, keep Big.esp" in out and "Small2.esp -> turn off, keep Big2.esp" in out
    assert out.count("why:") == 2


def test_two_versions_question_is_preceded_by_its_comparison(tmp_path, monkeypatch, capsys):
    recs = [misc(f"i{i}", 1) for i in range(8)]
    game(tmp_path, [BASE, ("Mod - A.esp", recs, MW, "adds things"),
                    ("Mod - B.esp", recs[:7] + [misc("i7", 2)], MW, "adds things")])
    asked = console(monkeypatch, ["k"], capsys)
    run(tmp_path, "--redundant")
    q = [(p, b) for p, b in asked if "keep both" in p]
    assert len(q) == 1
    assert "[choice] Mod - A.esp vs Mod - B.esp" in fold(q[0][1])
    assert "identical: 7; different: 1" in fold(q[0][1])


# ---------------------------------------------------------------------------------------------------------------
# masters (.esm) are never turned off and never the kept partner

def test_plugin_identical_to_a_master_is_reported_as_itm_not_asked(tmp_path, monkeypatch, capsys):
    game(tmp_path, [BASE, ("Mining Pick - Diamond Rocks.esp", [misc("a", 1), misc("b", 1)], MW, "(generated)")])
    asked = console(monkeypatch, ["o"] * 3)
    run(tmp_path, "--redundant")
    out = fold(capsys.readouterr().out)
    assert asked == []
    assert "Mining Pick - Diamond Rocks.esp -> identical to Morrowind.esm (ITM); left on" in out
    assert "a matter for --clean, not a conflict between two plugins" in out
    assert "keep Morrowind.esm" not in out
    assert order(tmp_path) == ["Morrowind.esm", "Mining Pick - Diamond Rocks.esp"]


def test_auto_never_turns_off_a_plugin_only_identical_to_a_master(tmp_path):
    game(tmp_path, [BASE, ("Itm.esp", [misc("a", 1)], MW, "")])
    run(tmp_path, "--redundant-auto", "--no-interactive")
    assert order(tmp_path) == ["Morrowind.esm", "Itm.esp"]
    assert m.read_redundant(str(tmp_path))[0] == {}


def test_master_is_never_an_exact_candidate(tmp_path):
    """A mod .esm whose records are identical copies of a later .esp: never offered to be turned off."""
    df, _p = game(tmp_path, [BASE, ("Mod.esm", [misc("x", 5)], [], ""),
                             ("Later.esp", [misc("x", 5), misc("y", 1)], MW + [("Mod.esm", 0)], "")])
    r = m.find_redundant([("Morrowind.esm", df + "\\Morrowind.esm"), ("Mod.esm", df + "\\Mod.esm"),
                          ("Later.esp", df + "\\Later.esp")])
    assert "mod.esm" not in [e["plugin"] for e in r["exact"] + r["master_itm"]]


def test_master_is_never_one_of_two_versions(tmp_path):
    recs = [misc(f"i{i}", 1) for i in range(8)]
    df, _p = game(tmp_path, [BASE, ("Same Mod.esm", recs, [], "same"),
                             ("Same Mod.esp", recs[:7] + [misc("i7", 2)], MW, "same")])
    r = m.find_redundant([(n, df + "\\" + n) for n in ("Morrowind.esm", "Same Mod.esm", "Same Mod.esp")])
    assert r["variant"] == []


def test_turn_off_step_refuses_a_master(tmp_path, monkeypatch, capsys):
    """Last line of defense: even if a master got into the turn-off list, it stays on."""
    df, _p = game(tmp_path, [BASE, ("Small.esp", [misc("a", 7)], MW, ""), ("Big.esp", [misc("a", 7), misc("b", 9)], MW, "")])
    real = m.find_redundant

    def fake(plugins, **kw):
        res = real(plugins, **kw)
        res["exact"] = res["exact"] + [{"plugin": "morrowind.esm", "keep": "big.esp", "records": 3, "itm": 0,
                                        "copies": {"big.esp": 3}, "confidence": "high"}]
        return res
    monkeypatch.setattr(m, "find_redundant", fake)
    run(tmp_path, "--redundant-auto", "--no-interactive")
    out = fold(capsys.readouterr().out)
    assert "Not turned off (a master .esm is never turned off): Morrowind.esm" in out
    assert order(tmp_path)[0] == "Morrowind.esm"
    assert "Morrowind.esm" not in m.read_redundant(str(tmp_path))[0]
