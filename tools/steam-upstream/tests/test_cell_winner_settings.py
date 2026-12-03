"""--fix (Cell Fixes): a rebuilt interior's lighting and water are the winner's, written out in the patch's
CELL head. A head without AMBI keeps the one loaded before, which can be the loser's (the loser loads after
the winner, and a later plugin that only adds an object has no AMBI). The rebuilt interiors are listed in
MWSE\\config\\mwpluginpatches_rebuilt.json for mwpluginpatches (Let There Be Darkness's table for the place
is not used there)."""
import json
import struct
import types

from conftest import m, plugin, rec, sub, z


def _ambi(v):
    return sub("AMBI", bytes([v, v, v, 0]) * 3 + struct.pack("<f", 0.5))


def _cell(*parts):
    return rec("CELL", sub("NAME", z("Club")) + sub("DATA", struct.pack("<Iii", 1, 0, 0)) + b"".join(parts))


def _ref(index, oid):
    return sub("FRMR", struct.pack("<I", index)) + sub("NAME", z(oid)) + sub("DATA", struct.pack("<6f", *[0.0] * 6))


def _head(data):
    for _o, tag, _f, body in m.iter_records((data / m.CELL_WINNER_PATCH).read_bytes()):
        if tag == "CELL":
            head, _p, _n, _t = m.split_cell(body)
            return {n: d for n, d in head}
    return None


def test_winner_lighting_and_rebuilt_list(tmp_path):
    data = tmp_path / "Data Files"
    data.mkdir()
    size = len(plugin(data / "Master.esm", [], [_cell(_ambi(10), sub("WHGT", struct.pack("<f", 5.0)))]))
    plugin(data / "Winner.esp", [("Master.esm", size)], [_cell(_ambi(55), _ref(1, "furn_stool"))])
    plugin(data / "Loser.esp", [("Master.esm", size)], [_cell(_ambi(200), _ref(1, "light_lamp"))])
    plugin(data / "Later.esp", [("Master.esm", size)], [_cell(_ref(1, "misc_cup"))])
    order = ["Master.esm", "Winner.esp", "Loser.esp", "Later.esp"]
    (tmp_path / "Morrowind.ini").write_text("[Game Files]\n" + "".join(f"GameFile{i}={n}\n" for i, n in enumerate(order)))
    m.write_load_order(str(tmp_path), order, "test")
    m.write_cell_winners(str(tmp_path), {"club": ("Club", "Winner.esp", "Loser.esp")})
    args = types.SimpleNamespace(data_dir=str(data), dry_run=False, ini=str(tmp_path / "Morrowind.ini"),
                                 fix_log="fix.log", fix=False)
    m.fix_cell_winners(args, [(n, str(data / n)) for n in order])
    head = _head(data)
    assert head["AMBI"][:4] == bytes([55, 55, 55, 0]), "the winner's lighting, not the loser's"
    assert struct.unpack("<f", head["WHGT"])[0] == 5.0, "water nobody but the master set is written out too"
    listed = json.loads((data / "MWSE" / "config" / m.REBUILT_DATA).read_text(encoding="utf-8"))
    assert listed["cells"] == ["Club"]


def test_settled_head_rules():
    w = [["NAME", b"c"], ["DATA", b"w"], ["AMBI", b"win"]]
    x = [["NAME", b"c"], ["DATA", b"x"], ["AMBI", b"later"]]
    v = [["NAME", b"c"], ["DATA", b"v"], ["AMBI", b"van"], ["INTV", b"1"]]
    assert m.settled_head([v, w, x], w) == [["NAME", b"c"], ["DATA", b"x"], ["AMBI", b"win"], ["INTV", b"1"]]
    assert m.settled_head([v, x], [["NAME", b"c"]]) == [["NAME", b"c"], ["DATA", b"x"], ["AMBI", b"later"],
                                                       ["INTV", b"1"]], "winner without it: the latest"
