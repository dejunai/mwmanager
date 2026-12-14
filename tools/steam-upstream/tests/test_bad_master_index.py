"""Open issue 4: a CELL reference whose master index is past the plugin's master list is reported (one WARN naming
the plugin, cell and index) and kept out of resolution; index 0 stays the plugin's own reference and a valid master
index still resolves."""
import struct

from conftest import m, misc, plugin, rec, sub, z


def ref(index, oid):
    return sub("FRMR", struct.pack("<I", index)) + sub("NAME", z(oid)) + sub("DATA", struct.pack("<6f", *[0.0] * 6))


def test_a_master_index_past_the_master_list_is_reported(tmp_path):
    base = tmp_path / "Base.esm"
    plugin(base, [], [misc("thing"), rec("CELL", sub("NAME", z("Hall")) + sub("DATA", struct.pack("<Iii", 1, 0, 0))
                                          + ref(5, "thing"))])
    mod = tmp_path / "Mod.esp"
    cell = rec("CELL", sub("NAME", z("Hall")) + sub("DATA", struct.pack("<Iii", 1, 0, 0))
               + ref(7, "thing") + ref((1 << 24) | 5, "thing") + ref((2 << 24) | 9, "thing"))
    plugin(mod, [("Base.esm", base.stat().st_size)], [cell])
    w = m.World(m.Report())
    w.file_sizes = {}
    w.load_plugin(str(base), "Base.esm")
    w.load_plugin(str(mod), "Mod.esp")
    warns = [i for i in w.r.issues if "master index" in i[4]]
    assert len(warns) == 1, warns
    sev, pl, _t, _i, msg = warns[0]
    assert sev == "WARN" and pl == "Mod.esp" and "'Hall'" in msg and "index 2" in msg and "1 master" in msg
    assert ("mod.esp", 7) in w.ref_last and ("base.esm", 5) in w.ref_last
    assert not any(k[0] is None for k in w.ref_last)
