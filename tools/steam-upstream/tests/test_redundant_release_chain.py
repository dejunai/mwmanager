"""--redundant release and undo: a plugin that was turned off for a kept plugin which --redundant itself turned off
later stays off (it is not "gone"), and a plugin turned back on never lands among our final patches, whatever its
date says (Price Balance for Tamriel.ESP came back after the AutoMerge and --play refused: run --sort first).
Temporary folders only."""
import os
from collections import OrderedDict

from conftest import fold, m, misc
from test_redundant import MW, game, order, run, write
from test_full_redundant import cell_of

OUR = m.OUR
WORLD = ("Morrowind.esm", [misc("a", 1), misc("b", 1), misc("c", 1)], [], "")


def own(name, tag):
    """A plugin with a cell of its own: never an orphan, never covered by anything."""
    return (name, [cell_of(tag)], MW, "")


def set_off(tmp_path, entries):
    m.write_redundant(str(tmp_path), OrderedDict(entries), set())


def test_a_plugin_kept_for_one_that_is_itself_off_stays_off(tmp_path, capsys):
    """Price Balance for Tamriel was turned off for SHotN; SHotN was later turned off for Tamriel Rebuilt. SHotN is
    not active, but it is in Data Files and it stands in for the plugin that is still on: nothing comes back."""
    game(tmp_path, [WORLD, own("Tr.esp", "tr cell"), own("Shotn.esp", "shotn cell"), own("Tamriel.esp", "tamriel cell")])
    m.write_load_order(str(tmp_path), ["Morrowind.esm", "Tr.esp"])
    set_off(tmp_path, [("Tamriel.esp", ("Shotn.esp", "another version of Shotn.esp (your choice)")),
                       ("Shotn.esp", ("Tr.esp", "another version of Tr.esp (your choice)"))])
    run(tmp_path, "--redundant", "--no-interactive")
    out = fold(capsys.readouterr().out)
    assert "which is gone" not in out
    assert order(tmp_path) == ["Morrowind.esm", "Tr.esp"]
    assert set(m.read_redundant(str(tmp_path))[0]) == {"Tamriel.esp", "Shotn.esp"}


def test_a_plugin_still_comes_back_when_the_kept_plugin_is_not_in_data_files(tmp_path, capsys):
    df, _p = game(tmp_path, [WORLD, own("Tr.esp", "tr cell"), own("Shotn.esp", "shotn cell")])
    m.write_load_order(str(tmp_path), ["Morrowind.esm", "Tr.esp"])
    set_off(tmp_path, [("Shotn.esp", ("Gone.esp", "another version of Gone.esp (your choice)"))])
    run(tmp_path, "--redundant", "--no-interactive")
    assert "Gone.esp, which is gone" in fold(capsys.readouterr().out)
    assert "Shotn.esp" in order(tmp_path)


def test_when_the_end_of_a_chain_is_gone_only_the_next_link_comes_back(tmp_path, capsys):
    """A off for B, B off for C, C removed: B comes back; A stays off until B itself is gone."""
    df, _p = game(tmp_path, [WORLD, own("Tr.esp", "tr cell"), own("B.esp", "b cell"), own("A.esp", "a cell")])
    m.write_load_order(str(tmp_path), ["Morrowind.esm", "Tr.esp"])
    set_off(tmp_path, [("A.esp", ("B.esp", "another version of B.esp (your choice)")),
                       ("B.esp", ("C.esp", "another version of C.esp (your choice)"))])
    run(tmp_path, "--redundant", "--no-interactive")
    lo = order(tmp_path)
    assert "B.esp" in lo and "A.esp" not in lo
    assert set(m.read_redundant(str(tmp_path))[0]) == {"A.esp"}


def _patched_game(tmp_path):
    """A mod, then our final patches whose file dates are NOT in load order (the Cell Fixes patch is dated just after
    its masters; the others are dated after every plugin in Data Files), then a plugin turned off earlier, dated
    between them: by date alone it belongs after the Cell Fixes patch."""
    spec = [WORLD, own("Mod.esp", "mod cell")]
    tail = [OUR.AUTO_MERGE_NAME, OUR.CELL_WINNER_PATCH, OUR.PLACE_PATCH_NAME, OUR.SCRIPTFIX_NAME, OUR.MULTI_PATCH_NAME]
    df, _p = game(tmp_path, spec + [own(n, n) for n in tail] + [own("Back.esp", "back cell")])
    dates = {"Mod.esp": 100, OUR.AUTO_MERGE_NAME: 300, OUR.CELL_WINNER_PATCH: 200, OUR.PLACE_PATCH_NAME: 900,
             OUR.SCRIPTFIX_NAME: 950, OUR.MULTI_PATCH_NAME: 1000, "Back.esp": 500}
    for n, d in dates.items():
        os.utime(os.path.join(df, n), (1_000_000 + d, 1_000_000 + d))
    m.write_load_order(str(tmp_path), ["Morrowind.esm", "Mod.esp"] + tail)
    set_off(tmp_path, [("Back.esp", ("Kept.esp", "another version of Kept.esp (your choice)"))])
    return tail


def test_undo_puts_a_plugin_before_our_patches_whatever_its_date_says(tmp_path):
    tail = _patched_game(tmp_path)
    run(tmp_path, "--redundant-undo", "Back.esp")
    lo = order(tmp_path)
    assert lo == ["Morrowind.esm", "Mod.esp", "Back.esp"] + tail


def test_undo_still_puts_a_plugin_by_date_among_the_mods(tmp_path):
    tail = _patched_game(tmp_path)
    df = str(tmp_path / "Data Files")
    write(df, "Late.esp", [cell_of("late cell")], MW, "")
    write(df, "Early.esp", [cell_of("early cell")], MW, "")
    os.utime(os.path.join(df, "Late.esp"), (1_000_000 + 400, 1_000_000 + 400))
    os.utime(os.path.join(df, "Early.esp"), (1_000_000 + 50, 1_000_000 + 50))
    set_off(tmp_path, [("Late.esp", ("Kept.esp", "x")), ("Early.esp", ("Kept.esp", "x"))])
    run(tmp_path, "--redundant-undo")
    lo = order(tmp_path)
    assert lo[:5] == ["Morrowind.esm", "Early.esp", "Mod.esp", "Late.esp", tail[0]] and lo[5:] == tail[1:]


def test_undo_with_no_final_patch_in_the_list_appends_by_date(tmp_path):
    df, _p = game(tmp_path, [WORLD, own("Mod.esp", "mod cell"), own("Back.esp", "back cell")])
    m.write_load_order(str(tmp_path), ["Morrowind.esm", "Mod.esp"])
    set_off(tmp_path, [("Back.esp", ("Kept.esp", "x"))])
    run(tmp_path, "--redundant-undo", "Back.esp")
    assert order(tmp_path) == ["Morrowind.esm", "Mod.esp", "Back.esp"]


def test_tail_start_finds_the_first_final_patch():
    t = OUR.TAIL_ORDER
    assert OUR.tail_start(["Morrowind.esm", "A.esp"]) == 2
    assert OUR.tail_start(["Morrowind.esm", OUR.ESM_FIXES_PATCH, "A.esp", t[2].upper(), t[-1]]) == 3
    assert OUR.tail_start([]) == 0 and OUR.tail_start(["A.esp", None]) == 2
