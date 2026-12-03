"""--cell-conflicts / --fix: which objects count as doubled (what mwcollide hides and Cell Fixes deletes). The same
object near the same spot, or the same model under another id at the same spot, turn and scale, or another object
of the same kind put exactly where the other was - never two different things that just sit close together, never
across record types, and each later copy keeps at most one earlier copy hidden."""
import math
import struct
import sys
import types

from conftest import m, plugin, rec, sub, z

OBJECTS = [            # (tag, id, model): the record types and models come from the plugins, not the ids
    ("LIGH", "light_com_lantern_02", "l\\light_com_lantern_02.nif"),
    ("STAT", "flora_ivy_01", "f\\flora_ivy_01.nif"),
    ("STAT", "furn_com_rm_shelf_01", "f\\furn_com_rm_shelf_01.nif"),
    ("ARMO", "adamantium_helm", "a\\a_adamantium_helm.nif"),
    ("ACTI", "sb_smith", "sb_smith\\tool.nif"),
    ("MISC", "misc_com_bottle_01", "m\\misc_com_bottle_01.nif"),
    ("MISC", "mymod_bottle_01", "mymod\\misc_com_bottle_01.nif"),     # a mod's own copy of the same mesh
    ("MISC", "misc_com_bottle_07", "m\\misc_com_bottle_07.nif"),
    ("STAT", "sheotree02", "mbg\\sh\\sheotree02.nif"),
    ("STAT", "flora_tree_ac_02", "f\\flora_tree_ac_02.nif"),
    ("STAT", "ex_ship_part_a", "x\\ex_ship_part_a.nif"),
    ("STAT", "ex_ship_full", "x\\ex_ship_full.nif"),
]


def _objects():
    return [rec(tag, sub("NAME", z(oid)) + sub("MODL", z(model))) for tag, oid, model in OBJECTS]


def _cell(*refs):
    return rec("CELL", sub("NAME", z("Test Room")) + sub("DATA", struct.pack("<Iii", 1, 0, 0)) + b"".join(refs))


def _ref(index, oid, x=0.0, y=0.0, zz=0.0, rz=0.0, scale=None):
    body = sub("FRMR", struct.pack("<I", index)) + sub("NAME", z(oid))
    if scale is not None:
        body += sub("XSCL", struct.pack("<f", scale))
    return body + sub("DATA", struct.pack("<6f", x, y, zz, 0.0, 0.0, rz))


def _doubled(tmp_path, a_refs, b_refs, **extra):
    """Build Master.esm (the objects, an empty cell), A.esp and B.esp (each places refs there, neither knows the
    other) and return [(hidden id, x, y, z, kept object)] as --cell-conflicts pairs them."""
    data = tmp_path / "Data Files"
    data.mkdir()
    size = len(plugin(data / "Master.esm", [], _objects() + [_cell()]))
    plugin(data / "A.esp", [("Master.esm", size)], [_cell(*[_ref(i + 1, *r) for i, r in enumerate(a_refs)])])
    plugin(data / "B.esp", [("Master.esm", size)], [_cell(*[_ref(i + 1, *r) for i, r in enumerate(b_refs)])])
    order = ["Master.esm", "A.esp", "B.esp"]
    (tmp_path / "Morrowind.ini").write_text("[Game Files]\n" + "".join(f"GameFile{i}={n}\n" for i, n in enumerate(order)))
    m.write_load_order(str(tmp_path), order, "test")
    args = types.SimpleNamespace(data_dir=str(data), dry_run=True, ini=str(tmp_path / "Morrowind.ini"), fix=False,
                                 **extra)
    ctx = m.run_cell_conflicts(args, [(n, str(data / n)) for n in order], collect=True)
    out = []
    for _key, hide in ctx["doubled"]().items():
        for k, v in hide.items():
            assert v[1] == "A.esp" and v[2] == "B.esp"        # the earlier mod's copy goes, the later one's stays
            out.append((k[0], k[1], k[2], k[3], v[3].lower()))
    return sorted(out)


def test_a_lantern_beside_ivy_and_a_shelf_hides_neither(tmp_path):
    # cell #1,-13: va_imperialbank's ivy and shelf were each "doubled" with Dallara Ebonheart's lantern
    got = _doubled(tmp_path, [("flora_ivy_01", 10.0, 0.0, 29.0), ("furn_com_rm_shelf_01", 0.0, 0.0, 0.0)],
                   [("light_com_lantern_02", 20.0, 5.0, 10.0)])
    assert got == []


def test_a_helm_beside_an_anvil_activator_is_not_hidden(tmp_path):
    # Adamantium Armor Naturalized's helm was "doubled" with sb_smith's smithing activator
    got = _doubled(tmp_path, [("adamantium_helm", 0.0, 0.0, 0.0)], [("sb_smith", 12.0, 0.0, -6.0)])
    assert got == []


def test_never_across_record_types_even_at_the_very_same_spot(tmp_path):
    got = _doubled(tmp_path, [("adamantium_helm", 0.0, 0.0, 0.0), ("flora_ivy_01", 300.0, 0.0, 0.0)],
                   [("sb_smith", 0.0, 0.0, 0.0), ("light_com_lantern_02", 300.0, 0.0, 0.0)])
    assert got == []


def test_one_lantern_keeps_at_most_one_object_hidden(tmp_path):
    # one later bottle near two earlier ones: only the nearest is its double, the other stays
    got = _doubled(tmp_path, [("misc_com_bottle_01", 0.0, 0.0, 0.0), ("misc_com_bottle_01", 10.0, 0.0, 0.0)],
                   [("misc_com_bottle_01", 2.0, 0.0, 0.0)])
    assert got == [("misc_com_bottle_01", 0, 0, 0, "misc_com_bottle_01")]


def test_each_earlier_copy_finds_its_own_later_copy(tmp_path):
    # two rows of the same bottles, a little apart: matched pairwise, nearest first, not all to one
    a = [("misc_com_bottle_01", float(x), 0.0, 0.0) for x in (0, 10, 20)]
    b = [("misc_com_bottle_01", float(x) + 3.0, 0.0, 0.0) for x in (0, 10, 20)]
    got = _doubled(tmp_path, a, b)
    assert [g[1] for g in got] == [0, 10, 20]


def test_the_same_object_in_about_the_same_spot_is_still_a_double(tmp_path):
    got = _doubled(tmp_path, [("misc_com_bottle_01", 0.0, 0.0, 0.0), ("light_com_lantern_02", 500.0, 0.0, 0.0)],
                   [("misc_com_bottle_01", 3.0, 0.0, 0.0), ("light_com_lantern_02", 540.0, 0.0, 0.0, math.pi / 2)])
    assert got == [("light_com_lantern_02", 500, 0, 0, "light_com_lantern_02"),
                   ("misc_com_bottle_01", 0, 0, 0, "misc_com_bottle_01")]


def test_a_renamed_copy_of_the_same_model_in_the_same_spot_is_a_double(tmp_path):
    got = _doubled(tmp_path, [("misc_com_bottle_01", 0.0, 0.0, 0.0)], [("mymod_bottle_01", 1.0, 0.0, 0.0)])
    assert got == [("misc_com_bottle_01", 0, 0, 0, "mymod_bottle_01")]


def test_the_same_model_turned_scaled_or_away_is_not(tmp_path):
    got = _doubled(tmp_path,
                   [("misc_com_bottle_01", 0.0, 0.0, 0.0), ("misc_com_bottle_01", 300.0, 0.0, 0.0),
                    ("misc_com_bottle_01", 600.0, 0.0, 0.0)],
                   [("mymod_bottle_01", 0.0, 0.0, 0.0, math.pi / 2), ("mymod_bottle_01", 300.0, 0.0, 0.0, 0.0, 2.0),
                    ("mymod_bottle_01", 630.0, 0.0, 0.0)])
    assert got == []


def test_a_different_bottle_close_by_is_not_a_double(tmp_path):
    got = _doubled(tmp_path, [("misc_com_bottle_01", 0.0, 0.0, 0.0)], [("misc_com_bottle_07", 4.0, 0.0, 0.0)])
    assert got == []


def test_another_tree_put_exactly_where_the_tree_was_replaces_it(tmp_path):
    # Groves of the North swaps Spines of Madness' tree for its own at the very same spot, turn and scale
    got = _doubled(tmp_path, [("sheotree02", 100.0, 50.0, 0.0, 1.0), ("sheotree02", 900.0, 0.0, 0.0)],
                   [("flora_tree_ac_02", 100.0, 50.0, 0.0, 1.0), ("flora_tree_ac_02", 906.0, 0.0, 0.0)])
    assert got == [("sheotree02", 100, 50, 0, "flora_tree_ac_02")]


def test_parts_of_a_building_sharing_a_pivot_are_not_swaps(tmp_path):
    got = _doubled(tmp_path, [("ex_ship_full", 0.0, 0.0, 0.0)], [("ex_ship_part_a", 0.0, 0.0, 0.0)])
    assert got == []


def test_collide_radius_zero_keeps_only_the_same_object(tmp_path):
    got = _doubled(tmp_path, [("misc_com_bottle_01", 0.0, 0.0, 0.0), ("sheotree02", 300.0, 0.0, 0.0),
                              ("misc_com_bottle_07", 600.0, 0.0, 0.0)],
                   [("mymod_bottle_01", 0.0, 0.0, 0.0), ("flora_tree_ac_02", 300.0, 0.0, 0.0),
                    ("misc_com_bottle_07", 601.0, 0.0, 0.0)], collide_radius=0.0)
    assert got == [("misc_com_bottle_07", 600, 0, 0, "misc_com_bottle_07")]


def _rank(*a):
    return sys.modules[m.doubled_objects.__module__].double_rank(*a)


def test_double_rank_prefers_the_same_object_to_a_renamed_copy():
    tag_of = {"a": "MISC", "b": "MISC"}
    model_of = {"a": "m\\x.nif", "b": "m\\x.nif"}
    o = ("a", 0.0, 0.0, 0.0, None, "t", (0.0, 0.0, 0.0), 1.0)
    same = _rank(o, ("a", 30.0, 0.0, 0.0, None, "t", (0.0, 0.0, 0.0), 1.0), 900.0, tag_of, model_of)
    renamed = _rank(o, ("b", 1.0, 0.0, 0.0, None, "t", (0.0, 0.0, 0.0), 1.0), 1.0, tag_of, model_of)
    assert same is not None and renamed is not None and same < renamed

# ------------------------------------------------------------ unrelated objects that may clip: moved, never hidden
def _overlaps(tmp_path, a_refs, b_refs):
    """[(item to move, x, y, z, its plugin, what it may clip, that plugin)] as --cell-conflicts lists them."""
    data = tmp_path / "Data Files"
    data.mkdir()
    size = len(plugin(data / "Master.esm", [], _objects() + [_cell()]))
    plugin(data / "A.esp", [("Master.esm", size)], [_cell(*[_ref(i + 1, *r) for i, r in enumerate(a_refs)])])
    plugin(data / "B.esp", [("Master.esm", size)], [_cell(*[_ref(i + 1, *r) for i, r in enumerate(b_refs)])])
    order = ["Master.esm", "A.esp", "B.esp"]
    (tmp_path / "Morrowind.ini").write_text("[Game Files]\n" + "".join(f"GameFile{i}={n}\n" for i, n in enumerate(order)))
    m.write_load_order(str(tmp_path), order, "test")
    args = types.SimpleNamespace(data_dir=str(data), dry_run=True, ini=str(tmp_path / "Morrowind.ini"), fix=False)
    ctx = m.run_cell_conflicts(args, [(n, str(data / n)) for n in order], collect=True)
    return sorted((mv[0].lower(), mv[1], mv[2], mv[3], mv[4], ot[0].lower(), ot[4])
                  for pairs in ctx["overlaps"]().values() for mv, ot in pairs)


def test_a_helm_beside_an_anvil_is_a_candidate_to_move(tmp_path):
    # the earlier mod's helm moves (the anvil is a fixture), never hidden
    got = _overlaps(tmp_path, [("adamantium_helm", 0.0, 0.0, 0.0)], [("sb_smith", 12.0, 0.0, -6.0)])
    assert got == [("adamantium_helm", 0, 0, 0, "A.esp", "sb_smith", "B.esp")]


def test_of_two_loose_items_the_later_mods_one_moves(tmp_path):
    got = _overlaps(tmp_path, [("misc_com_bottle_01", 0.0, 0.0, 0.0)], [("adamantium_helm", 20.0, 0.0, 0.0)])
    assert got == [("adamantium_helm", 20, 0, 0, "B.esp", "misc_com_bottle_01", "A.esp")]


def test_fixtures_far_items_and_doubles_are_not_candidates(tmp_path):
    got = _overlaps(tmp_path,
                    [("flora_ivy_01", 0.0, 0.0, 0.0), ("misc_com_bottle_01", 500.0, 0.0, 0.0),
                     ("adamantium_helm", 900.0, 0.0, 0.0)],
                    [("furn_com_rm_shelf_01", 10.0, 0.0, 0.0),            # two fixtures: nothing moves
                     ("misc_com_bottle_01", 502.0, 0.0, 0.0),             # a double: hidden, not moved
                     ("sb_smith", 1000.0, 0.0, 0.0)])                     # 100 units away: not near
    assert got == []


def test_ivy_is_never_what_an_item_clips(tmp_path):
    # Vibrant Ivy's ivy beside South Wall's bread: the ivy's box is mostly air
    got = _overlaps(tmp_path, [("flora_ivy_01", 0.0, 0.0, 0.0)], [("misc_com_bottle_01", 10.0, 0.0, 0.0)])
    assert got == []
