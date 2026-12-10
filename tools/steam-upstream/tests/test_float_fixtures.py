"""--fix puts a small static down when a mod its plugin doesn't know lowered what it rested on (the Seyda Neen chargen
oar: Damp Little Squat set it on the vanilla dock, Ports Of Vvardenfell rebuilt the dock 24 units lower). Only small
statics that rested where their author put them: a hanging one (a rope, a sign, a chimney) or a big one is left."""
import struct
import types

import pytest

from conftest import m, plugin, rec, sub, z
from nif_fixture import deck
import test_float_drops as FD

X, Y = FD.X, FD.Y
REST = FD.OLD_DOCK + FD.DECK                       # on the vanilla deck


def run(tmp_path, oar_z=REST, half=40, new_dock=FD.NEW_DOCK, oar_text=None):
    data = tmp_path / "Data Files"
    (data / "Meshes").mkdir(parents=True)
    (data / "Meshes" / "dock.nif").write_bytes(deck(256, FD.DECK))
    (data / "Meshes" / "oar.nif").write_bytes(deck(half, 0, extra_text=oar_text))
    size = len(plugin(data / "Master.esm", [], [
        rec("STAT", sub("NAME", z("ex_de_docks_center")) + sub("MODL", z("dock.nif"))),
        rec("STAT", sub("NAME", z("ex_de_docks_centerb")) + sub("MODL", z("dock.nif"))),
        rec("STAT", sub("NAME", z("ex_de_oar")) + sub("MODL", z("oar.nif"))),
        FD.land(-200), FD.cell(FD.ref(1, "ex_de_docks_center", X, Y, FD.OLD_DOCK))]))
    plugin(data / "Squat.esp", [("Master.esm", size)], [FD.cell(FD.ref(263, "ex_de_oar", X - 10, Y, oar_z))])
    plugin(data / "Ports.esp", [("Master.esm", size)], [FD.cell(
        sub("FRMR", struct.pack("<I", (1 << 24) | 1)) + sub("NAME", z("ex_de_docks_center"))
        + sub("DELE", struct.pack("<I", 0)), FD.ref(2, "ex_de_docks_centerb", X, Y, new_dock))])
    order = ["Master.esm", "Ports.esp", "Squat.esp"]
    (tmp_path / "Morrowind.ini").write_text("[Game Files]\n" + "".join(f"GameFile{i}={n}\n" for i, n in enumerate(order)))
    m.write_load_order(str(tmp_path), order, "test")
    args = types.SimpleNamespace(data_dir=str(data), dry_run=False, ini=str(tmp_path / "Morrowind.ini"),
                                 fix_log="fix.log", fix=False)
    m.fix_cell_winners(args, [(n, str(data / n)) for n in order])
    if not (data / m.CELL_WINNER_PATCH).exists():
        return None
    for _o, t, _f, body in m.iter_records((data / m.CELL_WINNER_PATCH).read_bytes()):
        if t == "CELL":
            _head, pers, _n0, temp = m.split_cell(body)
            for blk in pers + temp:
                d = dict(blk)
                if "DATA" in d and m.cstr(d["NAME"]) == "ex_de_oar":
                    return struct.unpack_from("<6f", d["DATA"])
    return None


def test_the_oar_is_put_down_on_the_lower_dock(tmp_path, capsys):
    pos = run(tmp_path)
    assert pos[0] == pytest.approx(X - 10) and pos[1] == pytest.approx(Y)
    assert pos[2] == pytest.approx(FD.NEW_DOCK + FD.DECK + 0.5, abs=0.01)
    out = " ".join(capsys.readouterr().out.split())
    assert "Floating fixtures: 1 small static(s) put down" in out and "ex_de_oar" in out
    log = (tmp_path / m.CELL_FIXES_REPORT).read_text(encoding="utf-8").splitlines()
    assert [ln for ln in log if ln.startswith("floating fixture\t") and "ex_de_oar" in ln]   # listed in the log too


def test_a_static_left_alone_writes_no_log_line(tmp_path):
    assert run(tmp_path, oar_z=REST + 20) is None
    log = tmp_path / m.CELL_FIXES_REPORT
    assert not log.exists() or "floating fixture" not in log.read_text(encoding="utf-8")


def test_a_static_that_never_rested_is_left_hanging(tmp_path):
    # a rope or sign 20 over the deck: hung there on purpose. 44 over the new deck would be in reach, so only the
    # "rested where its author put it" check keeps it up.
    assert run(tmp_path, oar_z=REST + 20) is None


def test_a_big_static_is_left(tmp_path):
    assert run(tmp_path, half=200) is None                 # 400 across: not clutter


def test_a_static_still_resting_or_too_far_down_is_left(tmp_path):
    assert run(tmp_path, new_dock=FD.OLD_DOCK + 1.0) is None
    assert run(tmp_path / "b", new_dock=FD.OLD_DOCK - 100) is None    # more than FIXTURE_MAX_DROP down


def test_a_no_collision_oar_is_put_down_too(tmp_path):
    # the real oar's mesh is marked NCO: nothing to stand on, but what is shown still rests on the dock
    pos = run(tmp_path, oar_text=b"NCO")
    assert pos[2] == pytest.approx(FD.NEW_DOCK + FD.DECK + 0.5, abs=0.01)
