"""--fix (Cell Fixes) deletes an exterior object a mod left a full cell up in the sky with nothing under it (a tree at
z 19000 over the sea). Kept: one a model under it holds up, one a script names, a stash, a sky island's lowest piece, and one only
somewhat high
(listed, as Baar Dau's ropes hang over Vivec on purpose)."""
import struct
import types

from conftest import m, plugin, rec, sub, z
from nif_fixture import deck

GROUND = -200.0


def ref(index, oid, x, y, height):
    return sub("FRMR", struct.pack("<I", index)) + sub("NAME", z(oid)) + \
        sub("DATA", struct.pack("<6f", x, y, height, 0.0, 0.0, 0.0))


def run(tmp_path):
    data = tmp_path / "Data Files"
    (data / "Meshes").mkdir(parents=True)
    (data / "Meshes" / "tree.nif").write_bytes(deck(64, 0.0))
    (data / "Meshes" / "rock.nif").write_bytes(deck(512, 100.0))
    objects = [rec("STAT", sub("NAME", z(n)) + sub("MODL", z(md)))
               for n, md in (("tree_sky", "tree.nif"), ("tree_held", "tree.nif"), ("rock_high", "rock.nif"),
                             ("tree_named", "tree.nif"), ("tree_stash", "tree.nif"), ("tree_bit_high", "tree.nif"),
                             ("island_rock", "tree.nif"))]
    script = rec("SCPT", sub("SCHD", z("bringtree").ljust(32, b"\0") + bytes(20))
                 + sub("SCTX", b'begin bringtree\n"tree_named"->enable\nend\n'))
    refs = [ref(1, "tree_sky", 1000, 1000, 19000.0),
            ref(2, "rock_high", 5000, 5000, 2100.0), ref(3, "tree_held", 5000, 5000, 4000.0),
            ref(4, "tree_named", 2000, 6000, 19000.0),
            ref(9, "tree_bit_high", 7000, 1000, 3000.0)]
    refs += [ref(10 + i, "tree_stash", 3000 + 300 * i, 3000, 30000.0) for i in range(4)]
    # a sky island: four pieces at different heights (no two in one 256 band); its lowest stands on nothing
    refs += [ref(20 + i, "island_rock", 7000 + 100 * i, 7000, 20000.0 + 400 * i) for i in range(4)]
    land = rec("LAND", sub("INTV", struct.pack("<ii", 0, 0)) + sub("VHGT", struct.pack("<f", GROUND / 8.0) + bytes(4225 + 3)))
    cell = rec("CELL", sub("NAME", z("")) + sub("DATA", struct.pack("<Iii", 0, 0, 0)) + b"".join(refs))
    plugin(data / "Master.esm", [], objects + [script, land, cell])
    (tmp_path / "Morrowind.ini").write_text("[Game Files]\nGameFile0=Master.esm\n")
    m.write_load_order(str(tmp_path), ["Master.esm"], "test")
    args = types.SimpleNamespace(data_dir=str(data), dry_run=False, ini=str(tmp_path / "Morrowind.ini"),
                                 fix_log="fix.log", fix=False)
    m.fix_cell_winners(args, [("Master.esm", str(data / "Master.esm"))])
    deleted = set()
    patch = data / m.CELL_WINNER_PATCH
    if patch.exists():
        for _o, t, _f, body in m.iter_records(patch.read_bytes()):
            if t == "CELL":
                _head, pers, _n0, temp = m.split_cell(body)
                deleted |= {m.cstr(dict(b)["NAME"]) for b in pers + temp if "DELE" in dict(b)}
    return deleted


def test_only_the_tree_in_the_sky_is_deleted(tmp_path, capsys):
    assert run(tmp_path) == {"tree_sky"}
    out = " ".join(capsys.readouterr().out.split())
    assert "Objects adrift: 1 with nothing under them" in out and "tree_sky at (1000, 1000, 19000)" in out
    assert "tree_bit_high" in out and "left as they are" in out        # listed, not deleted
    assert "rock_high at" in out                                         # 2200 over the sea: listed only
    for kept in ("tree_held", "tree_named", "tree_stash", "island_rock"):
        assert f"{kept} at" not in out, kept
