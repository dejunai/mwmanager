import random
import struct

import pytest

import mwdialog_seams as S
from mwdialog_records import land_heights


def flat(z):
    return [float(z)] * 4225


def worst(now):
    """Largest difference along any shared edge of the cells in now."""
    out = 0.0
    for g in now:
        for side in ("E", "N"):
            n = (g[0] + 1, g[1]) if side == "E" else (g[0], g[1] + 1)
            if n in now:
                out = max(out, S.gap(S.edge(now[g], side), S.edge(now[n], S.SIDES[side][2]))[0])
    return out


def run(now, rank):
    new, restored, left = S.repair(now, rank)
    after = dict(now)
    after.update(new)
    return after, new, restored, left


def test_a_2x2_block_with_every_edge_and_the_middle_corner_apart_closes_in_one_pass():
    now = {(0, 0): flat(0), (1, 0): flat(400), (0, 1): flat(800), (1, 1): flat(1200)}
    rank = {(0, 0): 0, (1, 0): 1, (0, 1): 2, (1, 1): 3}
    after, new, _r, left = run(now, rank)
    assert not left
    assert worst(after) < 1e-6
    assert (0, 0) not in new                    # the earliest land is the one the others meet
    assert all(S.encodable(h) for h in new.values())
    # a second pass finds nothing left to do
    assert S.repair(after, rank)[0] == {}


def test_a_3x3_block_of_rough_cells_closes_and_stays_closed():
    rnd = random.Random(7)
    now, rank = {}, {}
    for x in range(3):
        for y in range(3):
            base = rnd.randrange(0, 2000)
            now[(x, y)] = [base + rnd.randrange(-40, 40) for _ in range(4225)]
            rank[(x, y)] = rnd.randrange(0, 5)
    after, new, _r, left = run(now, rank)
    assert not left
    assert worst(after) < 1e-6
    assert S.seams(after) == []


def test_a_cell_that_already_meets_keeps_its_far_sides():
    now = {(0, 0): flat(0), (1, 0): flat(500), (2, 0): flat(500)}
    rank = {(0, 0): 0, (1, 0): 1, (2, 0): 0}
    after, new, _r, _left = run(now, rank)
    assert set(new) == {(1, 0)}
    assert S.edge(after[(1, 0)], "W") == [0.0] * 65
    assert S.edge(after[(1, 0)], "E") == [500.0] * 65


def test_a_seam_too_big_is_left_and_reported():
    now = {(0, 0): flat(0), (1, 0): flat(3000)}
    _a, new, _r, left = run(now, {(0, 0): 0, (1, 0): 1})
    assert new == {}
    assert left == [((0, 0), (1, 0), 3000.0, "too big")]


def test_a_slope_the_height_format_cant_hold_is_left_and_reported():
    now = {(0, 0): flat(0), (1, 0): flat(70000)}
    new, _r, left = S.repair(now, {(0, 0): 0, (1, 0): 1}, max_seam=10 ** 9)
    assert new == {}
    assert left == [((1, 0), (0, 0), None, "too steep")]


def test_an_earlier_land_that_meets_every_neighbour_is_given_back():
    now = {(0, 0): flat(0), (1, 0): flat(600), (2, 0): flat(0)}
    versions = {(1, 0): [flat(0), flat(600)]}
    new, restored, left = S.repair(now, {(0, 0): 0, (1, 0): 1, (2, 0): 0}, versions)
    assert restored == {(1, 0)} and new == {(1, 0): flat(0)} and not left


def _land(h, tex=1):
    vhgt = struct.pack("<f", 0.0) + bytes(4225) + b"\0\0\0"
    body = [("INTV", struct.pack("<ii", 0, 0)), ("VHGT", S.encode_vhgt(h, vhgt)),
            ("WNAM", struct.pack("<81b", *([5] * 81))), ("VTEX", struct.pack("<256H", *([tex] * 256)))]
    return body


def _pack(name, data):
    return name.encode() + struct.pack("<I", len(data)) + data


def _subs(body):
    out, i = [], 0
    while i < len(body):
        n, size = body[i:i + 4].decode(), struct.unpack_from("<I", body, i + 4)[0]
        out.append((n, body[i + 8:i + 8 + size]))
        i += 8 + size
    return out


def test_rebuilt_land_carries_heights_map_and_textures():
    old = flat(0)
    body = b"".join(_pack(n, d) for n, d in _land(old))
    rec = b"LAND" + struct.pack("<III", len(body), 0, 0) + body
    h = [float((i % 65) * 8) for i in range(4225)]
    out = S.rebuilt_land(rec, h, _subs, _pack, old_h=old, tex={1: 7})
    subs = dict(_subs(out[16:]))
    assert land_heights(subs["VHGT"]) == h
    assert struct.unpack("<81b", subs["WNAM"])[8] == 5 + 32           # 512 units up at the east end: 512/16
    assert set(struct.unpack("<256H", subs["VTEX"])) == {7}
    assert S.rebuilt_land(rec, h, _subs, _pack, tex={2: 7}) is None   # a texture with nowhere to go


def test_cell_fixes_closes_a_seam_and_moves_what_stands_on_the_land(tmp_path):
    """Cell Fixes writes the reshaped land (with its texture) into its patch, and the later plugin's object and
    pathgrid point on that land go down with it."""
    import types
    from conftest import m, plugin, rec, sub, z

    def land(g, height, tex=0):
        return rec("LAND", sub("INTV", struct.pack("<ii", *g))
                   + sub("VHGT", struct.pack("<f", height / 8.0) + bytes(4225 + 3))
                   + sub("VTEX", struct.pack("<256H", *([tex] * 256))))

    data = tmp_path / "Data Files"
    data.mkdir()
    size = len(plugin(data / "Master.esm", [], [rec("STAT", sub("NAME", z("rock"))), land((0, 0), 0), land((1, 0), 0),
                                                    land((2, 0), 600)]))   # the old land meets no more
    x = 8192 + 64.0                                     # half a vertex in from the seam
    cell = rec("CELL", sub("NAME", z("")) + sub("DATA", struct.pack("<Iii", 0, 1, 0))
               + sub("FRMR", struct.pack("<I", 1)) + sub("NAME", z("rock"))
               + sub("DATA", struct.pack("<6f", x, 1000.0, 600.0, 0.0, 0.0, 0.0)))
    pgrd = rec("PGRD", sub("DATA", struct.pack("<iiHH", 1, 0, 0, 1)) + sub("NAME", z(""))
               + sub("PGRP", struct.pack("<iiiBBh", 64, 1000, 600, 0, 0, 0)))
    ltex = rec("LTEX", sub("NAME", z("seamtex")) + sub("INTV", struct.pack("<I", 0)) + sub("DATA", z("seam.dds")))
    plugin(data / "Seam.esp", [("Master.esm", size)], [ltex, cell, land((1, 0), 600, tex=1), pgrd])
    order = ["Master.esm", "Seam.esp"]
    (tmp_path / "Morrowind.ini").write_text("[Game Files]\n" + "".join(f"GameFile{i}={n}\n" for i, n in enumerate(order)))
    m.write_load_order(str(tmp_path), order, "test")
    args = types.SimpleNamespace(data_dir=str(data), dry_run=False, ini=str(tmp_path / "Morrowind.ini"),
                                 fix_log="fix.log", fix=False)
    m.fix_cell_winners(args, [(n, str(data / n)) for n in order])
    recs = [(t, body) for _o, t, _f, body in m.iter_records((data / m.CELL_WINNER_PATCH).read_bytes())
            if t != "TES3"]
    tags = [t for t, _b in recs]
    assert tags[0] == "LTEX" and tags.index("CELL") < tags.index("LAND") < tags.index("PGRD")
    lt = dict(m.iter_subs(recs[0][1]))
    assert lt["NAME"] == z("seamtex") and struct.unpack("<I", lt["INTV"])[0] == 0
    ld = dict(m.iter_subs(next(b for t, b in recs if t == "LAND")))
    h = land_heights(ld["VHGT"])
    assert S.edge(h, "W") == [0.0] * 65 and h[32 * 65 + 64] == 600.0
    assert set(struct.unpack("<256H", ld["VTEX"])) == {1}
    ground = m.height_at(h, (1, 0), x, 1000.0)
    _head, pers, _n0, temp = m.split_cell(next(b for t, b in recs if t == "CELL"))
    rock_z = struct.unpack_from("<6f", dict((pers + temp)[0])["DATA"])[2]
    assert rock_z == pytest.approx(ground, abs=1)
    pt = struct.unpack("<iiiBBh", dict(m.iter_subs(next(b for t, b in recs if t == "PGRD")))["PGRP"])
    assert pt[2] == pytest.approx(ground, abs=1)


def test_an_earlier_land_too_far_off_is_not_given_back():
    now = {(0, 0): flat(0), (1, 0): flat(3000), (2, 0): flat(0)}
    new, restored, _left = S.repair(now, {(0, 0): 0, (1, 0): 1, (2, 0): 0}, {(1, 0): [flat(0), flat(3000)]})
    assert new == {} and restored == set()


def test_no_corner_height_comes_from_across_a_seam_too_big_to_blend():
    now = {(0, 0): flat(0), (1, 0): flat(5000), (0, 1): flat(100), (1, 1): flat(5000)}
    new, _r, _left = S.repair(now, {(0, 0): 0, (1, 0): 0, (0, 1): 1, (1, 1): 0})
    assert set(new) == {(0, 1)}
    assert max(abs(a - 100) for a in new[(0, 1)]) <= 100
