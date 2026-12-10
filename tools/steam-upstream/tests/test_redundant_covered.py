"""--redundant: a plugin whose every record is identical to the same record in other active plugins is redundant,
whether one bigger plugin holds all of them (a modular piece of a combined plugin) or they are spread over several
("covered"). Price Balance-shaped fixtures; the combined plugin stays, a piece with one record of its own never goes.
Temporary folders only."""
import os
import struct

import pytest

from conftest import fold, m, misc, rec, sub, z
from test_redundant import BASE, MW, find, game, order, run
from test_redundant_prompt_detail import console

IDS = [f"i{n}" for n in range(30)]
WORLD = ("Morrowind.esm", [misc(i, 1) for i in IDS], [], "")


def recs(ids, v):
    return [misc(i, v) for i in ids]


FOR_TAMRIEL = ("Price Balance for Tamriel.ESP", recs(IDS[:20], 5) + recs(IDS[20:22], 6), MW, "")
ONE = ("One.esp", recs(IDS[:3], 5) + recs(IDS[20:22], 3), MW, "")
TWO = ("Two.esp", recs(IDS[10:12], 6) + recs(IDS[25:27], 3), MW, "")
SPREAD_PIECE = ("Spread.esp", recs(IDS[:3], 5) + recs(IDS[10:12], 6), MW, "")
# the piece loading after the plugins covering it (its records are "identical to the version before"), or before them
BOTH_WAYS = pytest.mark.parametrize("spec", [[WORLD, ONE, TWO, SPREAD_PIECE], [WORLD, SPREAD_PIECE, ONE, TWO]],
                                    ids=["piece-last", "piece-first"])


def names(spec):
    return [s[0] for s in spec]


def sub_game(tmp_path, name, spec):
    """A game in its own folder, so one test can try several load orders."""
    folder = tmp_path / name
    folder.mkdir()
    return game(folder, spec)


def flagged(r):
    return sorted((e["plugin"], e["keep"]) for e in r["exact"] + r["covered"])


def test_subset_of_one_larger_plugin_goes_and_the_larger_stays(tmp_path):
    """Price Balance TR (all records inside for Tamriel): off, in either load order; the combined plugin stays."""
    tr = ("Price Balance Tamriel Rebuilt.ESP", recs(IDS[:6], 5), MW, "")
    for spec in ([WORLD, tr, FOR_TAMRIEL], [WORLD, FOR_TAMRIEL, tr]):
        df, _p = sub_game(tmp_path, str(len(os.listdir(tmp_path))), spec)
        r = find(df, names(spec))
        assert flagged(r) == [("price balance tamriel rebuilt.esp", "price balance for tamriel.esp")]
        assert r["covered"] == []


def test_piece_with_a_differing_record_is_kept(tmp_path):
    shotn = ("Price Balance SHotN.ESP", recs(IDS[:3], 5) + recs(IDS[3:4], 9), MW, "")
    spec = [WORLD, shotn, FOR_TAMRIEL]
    df, _p = game(tmp_path, spec)
    assert flagged(find(df, names(spec))) == []


def test_piece_with_a_record_of_its_own_is_kept(tmp_path):
    tr = ("Price Balance TR.esp", recs(IDS[:6], 5) + recs(IDS[22:24], 7), MW, "")
    spec = [WORLD, tr, FOR_TAMRIEL]
    df, _p = game(tmp_path, spec)
    assert flagged(find(df, names(spec))) == []


def test_pieces_covered_by_the_combined_plugin_all_go(tmp_path):
    spec = [WORLD, ("Sky_Main Weapons.esp", recs(IDS[:4], 5), MW, ""), ("Tamriel_Data Armor.esp", recs(IDS[4:9], 5), MW, ""),
            ("TR_Mainland.esp", recs(IDS[9:14], 5), MW, ""), FOR_TAMRIEL]
    df, _p = game(tmp_path, spec)
    r = find(df, names(spec))
    assert sorted(p for p, _k in flagged(r)) == ["sky_main weapons.esp", "tamriel_data armor.esp", "tr_mainland.esp"]
    assert {k for _p2, k in flagged(r)} == {"price balance for tamriel.esp"}
    assert len(flagged(r)) == 3


@BOTH_WAYS
def test_covered_by_several_plugins_is_high_confidence_covered(tmp_path, spec):
    df, _p = game(tmp_path, spec)
    r = find(df, names(spec))
    assert r["exact"] == []
    assert [(e["plugin"], e["confidence"], e["kind"]) for e in r["covered"]] == [("spread.esp", "high", "covered")]
    e = r["covered"][0]
    assert e["copies"] == {"one.esp": 3, "two.esp": 2} and e["keep"] == "one.esp"


def test_covered_with_one_record_short_is_kept(tmp_path):
    spec = [WORLD, ("Spread.esp", recs(IDS[:3], 5) + recs(IDS[10:12], 6) + recs(IDS[5:6], 5), MW, ""),
            ("One.esp", recs(IDS[:3], 5) + recs(IDS[20:22], 3), MW, ""), ("Two.esp", recs(IDS[10:12], 6) + recs(IDS[25:27], 3), MW, "")]
    df, _p = game(tmp_path, spec)
    assert flagged(find(df, names(spec))) == []


def test_covered_must_not_change_a_winner(tmp_path):
    """Spread.esp's records are identical to One's and Two's, but a later plugin changes one: it is the winner there,
    so Spread's copy is not a winner it could lose: still redundant. A copy that is the last word is not."""
    spec = [WORLD, ("One.esp", recs(IDS[:3], 5) + recs(IDS[20:22], 3), MW, ""), ("Two.esp", recs(IDS[10:12], 6) + recs(IDS[25:27], 3), MW, ""),
            ("Late.esp", recs(IDS[:1], 8), MW, ""),
            ("Spread.esp", recs(IDS[:3], 5) + recs(IDS[10:12], 6), MW, "")]
    df, _p = game(tmp_path, spec)
    assert flagged(find(df, names(spec))) == []


def test_mutual_cover_keeps_the_combined_plugin(tmp_path):
    """The pieces cover the combined plugin and it covers them: the pieces go, in either load order."""
    for k, spec in enumerate(([WORLD, ("Piece A.esp", recs(IDS[:4], 5), MW, ""), ("Piece B.esp", recs(IDS[4:8], 5), MW, ""),
                               ("Combined.esp", recs(IDS[:8], 5), MW, "")],
                              [WORLD, ("Combined.esp", recs(IDS[:8], 5), MW, ""), ("Piece A.esp", recs(IDS[:4], 5), MW, ""),
                               ("Piece B.esp", recs(IDS[4:8], 5), MW, "")],
                              [WORLD, ("Piece A.esp", recs(IDS[:4], 5), MW, ""), ("Combined.esp", recs(IDS[:8], 5), MW, ""),
                               ("Piece B.esp", recs(IDS[4:8], 5), MW, "")])):
        df, _p = sub_game(tmp_path, str(k), spec)
        r = find(df, names(spec))
        assert sorted(p for p, _k in flagged(r)) == ["piece a.esp", "piece b.esp"], spec[1][0]
        assert {k2 for _p, k2 in flagged(r)} == {"combined.esp"}


def test_a_ring_of_covers_turns_off_only_one(tmp_path):
    """A, B, C each hold two of three records the others also hold: each is covered by the other two, but once one is
    off the others are not: exactly one goes."""
    spec = [WORLD, ("A.esp", recs(IDS[:2], 5), MW, ""), ("B.esp", recs(IDS[1:3], 5), MW, ""),
            ("C.esp", recs(IDS[:1], 5) + recs(IDS[2:3], 5), MW, "")]
    df, _p = game(tmp_path, spec)
    r = find(df, names(spec))
    assert len(flagged(r)) == 1
    off = flagged(r)[0][0]
    assert off in ("a.esp", "b.esp", "c.esp")


def test_smaller_goes_first_and_the_rest_are_rechecked(tmp_path):
    """Big covers Small1 and Small2 (their records are all in Big): Big stays - it has nothing to lose to them."""
    spec = [WORLD, ("Big.esp", recs(IDS[:6], 5), MW, ""), ("Small1.esp", recs(IDS[:2], 5), MW, ""),
            ("Small2.esp", recs(IDS[2:4], 5), MW, "")]
    df, _p = game(tmp_path, spec)
    assert flagged(find(df, names(spec))) == [("small1.esp", "big.esp"), ("small2.esp", "big.esp")]


def test_never_a_master_generated_needed_lua_or_remembered(tmp_path):
    combined = ("Combined.esp", recs(IDS[:8], 5), MW, "")
    piece = lambda n: (n, recs(IDS[:4], 5), MW, "")
    # a plugin another plugin has as a master
    spec = [WORLD, combined, piece("Piece.esp"), ("Child.esp", [misc("zz", 1)], MW + [("Piece.esp", 0)], "")]
    df, _p = sub_game(tmp_path, "a", spec)
    assert flagged(find(df, names(spec))) == []
    # Lua-named
    spec = [WORLD, combined, piece("Piece.esp")]
    df, _p = sub_game(tmp_path, "b", spec)
    assert flagged(find(df, names(spec), lua={"piece.esp"})) == []
    # remembered keep-both
    df, _p = sub_game(tmp_path, "c", spec)
    assert flagged(find(df, names(spec), keep_both={frozenset(("combined.esp", "piece.esp"))})) == []
    # a generated plugin is never covered or covering
    spec = [WORLD, ("Multipatch.esp", recs(IDS[:4], 5), MW, ""), combined]
    df, _p = sub_game(tmp_path, "d", spec)
    assert [p for p, _k in flagged(find(df, names(spec), no_candidates={"multipatch.esp"}))] == []
    # a master
    spec = [WORLD, ("Piece.esm", recs(IDS[:4], 5), MW, ""), combined]
    df, _p = sub_game(tmp_path, "e", spec)
    assert flagged(find(df, names(spec))) == []


@BOTH_WAYS
def test_auto_turns_covered_off_and_undo_restores(tmp_path, capsys, spec):
    game(tmp_path, spec)
    run(tmp_path, "--redundant-auto")
    out = fold(capsys.readouterr().out)
    assert "Spread.esp" not in order(tmp_path)
    assert "One.esp" in order(tmp_path) and "Two.esp" in order(tmp_path)
    assert "turned off Spread.esp (covered by One.esp and Two.esp)" in out
    assert "1 mod disabled as unneeded" not in out and "0 mods disabled as unneeded" in out   # orphans only
    run(tmp_path, "--redundant-undo")
    assert "Spread.esp" in order(tmp_path)


@BOTH_WAYS
def test_interactive_asks_with_the_covering_plugins_named(tmp_path, monkeypatch, capsys, spec):
    game(tmp_path, spec)
    asked = console(monkeypatch, ["o"], capsys)
    run(tmp_path, "--redundant")
    red = [(p, before) for p, before in asked if "turn it off" in p]
    assert len(red) == 1
    prompt, before = red[0]
    before = fold(before)
    assert "Spread.esp -> turn off, covered by One.esp and Two.esp" in before
    assert "why: all 5 of its records are identical to the " in before
    assert "One.esp: 3" in before and "Two.esp: 2" in before
    assert "Spread.esp" not in order(tmp_path)


@BOTH_WAYS
def test_keep_both_answer_is_remembered_for_covered(tmp_path, monkeypatch, spec):
    game(tmp_path, spec)
    console(monkeypatch, ["k"])
    run(tmp_path, "--redundant")
    assert "Spread.esp" in order(tmp_path)
    asked = console(monkeypatch, [])
    run(tmp_path, "--redundant-auto")
    assert asked == [] and "Spread.esp" in order(tmp_path)


def test_comes_back_when_any_covering_plugin_is_gone(tmp_path, capsys):
    """Spread.esp was covered by One.esp and Two.esp: with Two.esp gone (not in Data Files) it comes back, though One.esp,
    the main covering plugin, is still there."""
    df, _p = game(tmp_path, [WORLD, SPREAD_PIECE, ONE, TWO])
    run(tmp_path, "--redundant-auto")
    assert "Spread.esp" not in order(tmp_path)
    os.remove(os.path.join(df, "Two.esp"))
    run(tmp_path, "--redundant", "--no-interactive")
    assert "Spread.esp" in order(tmp_path)
    assert "Two.esp, which is gone" in fold(capsys.readouterr().out)


def test_stays_off_while_every_covering_plugin_is_there(tmp_path):
    game(tmp_path, [WORLD, SPREAD_PIECE, ONE, TWO])
    run(tmp_path, "--redundant-auto")
    run(tmp_path, "--redundant", "--no-interactive")
    assert "Spread.esp" not in order(tmp_path)
