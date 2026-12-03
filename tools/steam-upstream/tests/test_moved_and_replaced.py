"""--fix (Cell Fixes): a placed object one mod moves and another mod, not built on it, replaces in place is put
together - the replacement where the mover put it - and the mover's copy of the original left at the original
spot gets the replacement too (The Stolen Sweetrolls' house with Shabby Seyda Neen). A patch built on both is
left to decide."""
import struct
import types

from conftest import m, plugin, rec, sub, z


def _cell(*refs):
    return rec("CELL", sub("NAME", z("Seyda Neen")) + sub("DATA", struct.pack("<Iii", 0, -2, -9)) + b"".join(refs))


def _ref(index, oid, x):
    return sub("FRMR", struct.pack("<I", index)) + sub("NAME", z(oid)) + \
        sub("DATA", struct.pack("<6f", x, -70000.0, 200.0, 0.0, 0.0, 1.3))


def _setup(tmp_path, patch=False):
    data = tmp_path / "Data Files"
    data.mkdir()
    size = len(plugin(data / "Master.esm", [], [_cell(_ref(1, "house", -10000.0), _ref(2, "barrel", -9000.0))]))
    mast = [("Master.esm", size)]
    m_size = len(plugin(data / "Mover.esp", mast, [_cell(_ref((1 << 24) | 1, "house", -9500.0),   # moved
                                                         _ref(1, "house", -10000.0))]))            # its copy
    r_size = len(plugin(data / "Renamer.esp", mast, [_cell(_ref((1 << 24) | 1, "house_shabby", -10000.0))]))
    order = ["Master.esm", "Mover.esp", "Renamer.esp"]
    if patch:                                       # built on both: its word stands
        plugin(data / "Patch.esp", mast + [("Mover.esp", m_size), ("Renamer.esp", r_size)],
               [_cell(_ref((1 << 24) | 1, "house_shabby", -9400.0))])
        order.append("Patch.esp")
    (tmp_path / "Morrowind.ini").write_text("[Game Files]\n" + "".join(f"GameFile{i}={n}\n" for i, n in enumerate(order)))
    m.write_load_order(str(tmp_path), order, "test")
    args = types.SimpleNamespace(data_dir=str(data), dry_run=False, ini=str(tmp_path / "Morrowind.ini"),
                                 fix_log="fix.log", fix=False)
    return data, args, order


def _refs(data):
    """{(master, index): (object, x)} of the Cell Fixes patch's references."""
    out = data / m.CELL_WINNER_PATCH
    if not out.exists():
        return {}
    raw = out.read_bytes()
    masters = m.plugin_masters(raw)
    found = {}
    for _o, tag, _f, body in m.iter_records(raw):
        if tag != "CELL":
            continue
        _head, pers, _n0, temp = m.split_cell(body)
        for blk in pers + temp:
            v = struct.unpack_from("<I", next(d for s, d in blk if s == "FRMR"))[0]
            name = m.cstr(next(d for s, d in blk if s == "NAME"))
            dd = next((d for s, d in blk if s == "DATA" and len(d) >= 24), None)
            found[(masters[(v >> 24) - 1], v & 0xFFFFFF)] = (name, round(struct.unpack_from("<f", dd)[0]) if dd else None)
    return found


def test_the_replacement_goes_where_the_mover_put_it_and_the_copy_is_replaced_too(tmp_path):
    data, args, order = _setup(tmp_path)
    m.fix_cell_winners(args, [(n, str(data / n)) for n in order])
    refs = _refs(data)
    assert refs[("Master.esm", 1)] == ("house_shabby", -9500)
    assert refs[("Mover.esp", 1)] == ("house_shabby", -10000)
    assert ("Master.esm", 2) not in refs                       # nobody touched the barrel


def test_the_next_run_with_its_own_cell_fixes_loaded_gives_the_same(tmp_path):
    data, args, order = _setup(tmp_path)
    m.fix_cell_winners(args, [(n, str(data / n)) for n in order])
    first = _refs(data)
    order = order + [m.CELL_WINNER_PATCH]            # it loads in game: built on both, but it is our own
    m.write_load_order(str(tmp_path), order, "test")
    m.fix_cell_winners(args, [(n, str(data / n)) for n in order])
    assert _refs(data) == first and first[("Master.esm", 1)] == ("house_shabby", -9500)


def test_a_patch_built_on_both_is_left_to_decide(tmp_path):
    data, args, order = _setup(tmp_path, patch=True)
    m.fix_cell_winners(args, [(n, str(data / n)) for n in order])
    refs = _refs(data)
    assert ("Master.esm", 1) not in refs and ("Mover.esp", 1) not in refs
