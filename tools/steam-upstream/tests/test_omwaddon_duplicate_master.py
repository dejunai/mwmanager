"""--fix: a patch naming both "X.omwaddon" and "X.esp" as masters (made for both games) loses the .omwaddon entry,
and its references that used the .omwaddon's number point at the .esp's (Diverse Draugrs' patches)."""
import contextlib
import io
import struct
from types import SimpleNamespace

from conftest import m, misc, plugin, rec, sub, z
from test_master_sync import _game


def _masters_and_refs(path):
    data = path.read_bytes()
    recs = list(m.iter_records(data))
    names = [m.cstr(d) for n, d in m.iter_subs(recs[0][3]) if n == "MAST"]
    refs = [struct.unpack_from("<I", d)[0] for _o, t, _f, b in recs[1:] if t == "CELL"
            for n, d in m.iter_subs(b) if n == "FRMR"]
    return names, [(v >> 24, v & 0xFFFFFF) for v in refs]


def test_a_duplicate_omwaddon_master_is_dropped_and_its_references_renumbered(tmp_path):
    g, d = _game(tmp_path)
    plugin(d / "Base.esm", [], [misc("base_thing")])
    plugin(d / "Mod.esp", [("Base.esm", (d / "Base.esm").stat().st_size)], [misc("mod_thing")])
    cell = rec("CELL", sub("NAME", z("Test Cell")) + sub("DATA", struct.pack("<Iii", 1, 0, 0))
               + sub("FRMR", struct.pack("<I", (2 << 24) | 5)) + sub("NAME", z("mod_thing"))
               + sub("FRMR", struct.pack("<I", (3 << 24) | 6)) + sub("NAME", z("mod_thing"))
               + sub("FRMR", struct.pack("<I", (1 << 24) | 7)) + sub("NAME", z("base_thing")))
    plugin(d / "Patch.esp", [("Base.esm", (d / "Base.esm").stat().st_size), ("Mod.omwaddon", 9163),
                             ("Mod.esp", (d / "Mod.esp").stat().st_size)], [cell])
    args = SimpleNamespace(data_dir=str(d), only=None, dry_run=False, preserve_saves=None, fix_log="mwdialog_fixes.log")
    order = [(n, str(d / n)) for n in ("Base.esm", "Mod.esp", "Patch.esp")]
    with contextlib.redirect_stdout(io.StringIO()):
        assert m.fix_omwaddon_masters(args, order) == 1
    names, refs = _masters_and_refs(d / "Patch.esp")
    assert names == ["Base.esm", "Mod.esp"]
    assert refs == [(2, 5), (2, 6), (1, 7)]                 # .omwaddon #2 and .esp #3 are both the .esp, now #2
