"""--fix (Cell Fixes): outdoor references a later plugin put in another cell (mwdialog_crosscell).
Two known cases, both "Unable to find referenced object" after a save and load: Relyn Sarano, whom
Concept_Arts_plantations.esp at load order slot 396 moves from Arvel Plantation (2,-6) into Dren Plantation (2,-7),
and Adondasi Sadalvel, whom Vivec Striderport.ESP at slot 3 here (178 in the real order) moves from Vivec (3,-9) to
its strider port in (4,-9); the slot doesn't matter. Both are listed on every --fix. --cross-cell-moves (included in
--all and --full) keeps them where the mod put them through a new reference of the patch's own;
--cross-cell-unmove cancels the move; the two can't be used together. The new references are numbered from 1, as
the Construction Set numbers a plugin's own (numbered from 0x700000 the game rejected them: "missing in master
file"), and a cell head Cell Fixes copies from an .esp that blanked the cell's name carries the name --fix gives
back (Cell Fixes is built before that fix is written). Objects a later plugin positions outside
their cell without moving them there are listed; --cross-cell=clamp pulls them back inside, --cross-cell=move
files them where they stand."""
import inspect
import struct
import types

import pytest

from conftest import m, plugin, rec, sub, z

RELYN, ADONDASI = 0x2F4AE, 0x58B4C
RELYN_AT = (20370.87, -46537.31, 899.42, 0.0, 0.0, 3.6)
RELYN_MOVED = (18351.23, -49670.52, 1351.4, 0.0, 0.0, 0.985)
ADONDASI_AT = (28000.0, -70000.0, 900.0, 0.0, 0.0, 1.0)
ADONDASI_MOVED = (33021.45, -72339.15, 832.15, 0.0, 0.0, 2.0)
FILLERS = 392                                    # Concept Arts lands at slot 396 (1-based), past 255


def data(pos):
    return sub("DATA", struct.pack("<6f", *pos))


def ref(index, oid, pos, moved_to=None):
    frmr = struct.pack("<I", index)
    head = sub("MVRF", frmr) + sub("CNDT", struct.pack("<ii", *moved_to)) if moved_to else b""
    return head + sub("FRMR", frmr) + sub("NAME", z(oid)) + data(pos)


def cell(x, y, refs, name=""):
    return rec("CELL", sub("NAME", z(name)) + sub("DATA", struct.pack("<Iii", 0, x, y)) + b"".join(refs))


def stat(oid):
    return rec("STAT", sub("NAME", z(oid)) + sub("MODL", z("rock.nif")))


def npc(oid, name):
    return rec("NPC_", sub("NAME", z(oid)) + sub("FNAM", z(name)))


def script(sid, *names):
    text = f"begin {sid}\n" + "".join(f'"{n}"->disable\n' for n in names) + "end\n"
    return rec("SCPT", sub("SCHD", z(sid).ljust(32, b"\0") + bytes(20)) + sub("SCTX", text.encode()))


def build(tmp_path):
    d = tmp_path / "Data Files"
    d.mkdir()
    master = [npc("relyn sarano", "Relyn Sarano"), npc("Adondasi Sadalvel", "Adondasi Sadalvel")]
    master += [stat(o) for o in ("rock_a", "lamp_named", "wall_far", "wall_parked", "chair_ok")]
    master += [cell(2, -6, [ref(RELYN, "relyn sarano", RELYN_AT)], "Arvel Plantation"),
               cell(3, -9, [ref(ADONDASI, "Adondasi Sadalvel", ADONDASI_AT)], "Vivec"),
               cell(4, -9, [], ""),
               cell(2, -7, [], "Dren Plantation"),
               cell(0, 0, [ref(1, "rock_a", (1000, 1000, 50, 0, 0, 0)), ref(2, "lamp_named", (2000, 2000, 50, 0, 0, 0)),
                           ref(3, "wall_far", (3000, 3000, 10, 0, 0, 0)), ref(5, "chair_ok", (5000, 5000, 0, 0, 0, 0))]),
               cell(1, 1, [ref(4, "wall_parked", (9000, 9000, 100, 0, 0, 0))])]
    names = ["Morrowind.esm"]
    mw = [("Morrowind.esm", len(plugin(d / "Morrowind.esm", [], master)))]
    names.append("Temple Master.ESP")
    plugin(d / names[-1], mw, [script("mdTemp_investmentsRUN_s", "Adondasi Sadalvel")])
    names.append("Vivec Striderport.ESP")               # slot 3: well under 255
    plugin(d / names[-1], mw, [
        cell(3, -9, [ref((1 << 24) | ADONDASI, "Adondasi Sadalvel", ADONDASI_MOVED, (4, -9))], "Vivec")])
    for i in range(FILLERS):
        names.append(f"Filler{i:03d}.esp")
        plugin(d / names[-1], mw, [])
    names.append("Concept_Arts_plantations.esp")
    plugin(d / names[-1], mw, [
        cell(2, -6, [ref((1 << 24) | RELYN, "relyn sarano", RELYN_MOVED, (2, -7))], "Arvel Plantation")])
    names.append("Blanker.esp")                         # saves Dren Plantation blank, as ST Alchemy Replacer does
    plugin(d / names[-1], mw, [cell(2, -7, [], "")])
    names.append("Mover.esp")
    plugin(d / names[-1], mw, [
        cell(0, 0, [ref((1 << 24) | 1, "rock_a", (8292, 1000, 77, 0, 0, 1.5)),        # 100 over into (1, 0)
                    ref((1 << 24) | 2, "lamp_named", (2000, -50, 60, 0, 0, 0)),       # 50 over into (0, -1)
                    ref((1 << 24) | 3, "wall_far", (11192, 3000, 10, 0, 0, 0)),       # 3000 over
                    ref((1 << 24) | 5, "chair_ok", (5100, 5100, 0, 0, 0, 0))]),       # moved, still inside
        cell(1, 1, [ref((1 << 24) | 4, "wall_parked", (0, 0, -5000, 0, 0, 0))])])     # parked at the origin
    names.append("NPC_Schedule(beta).esp")
    plugin(d / names[-1], mw, [
        script("1gr_arvel_1Script", "relyn sarano", "lamp_named"),
        rec("SSCR", sub("DATA", z("1")) + sub("NAME", z("1gr_arvel_1Script")))])
    assert names.index("Concept_Arts_plantations.esp") + 1 == 396
    (tmp_path / "Morrowind.ini").write_text("[Game Files]\n" + "".join(f"GameFile{i}={n}\n" for i, n in enumerate(names)))
    m.write_load_order(str(tmp_path), names, "test")
    return d, [(n, str(d / n)) for n in names]


def args_for(tmp_path, d, **kw):
    return types.SimpleNamespace(data_dir=str(d), dry_run=False, ini=str(tmp_path / "Morrowind.ini"),
                                 fix_log="fix.log", fix=False, **kw)


def patch_of(d):
    """[(grid, block)] of every reference in the Cell Fixes patch, and its masters."""
    blocks, masters = [], []
    patch = d / m.CELL_WINNER_PATCH
    if patch.exists():
        for _o, t, _f, body in m.iter_records(patch.read_bytes()):
            if t == "TES3":
                masters = [m.cstr(v) for n, v in m.iter_subs(body) if n == "MAST"]
            elif t == "CELL":
                head, pers, _n0, temp = m.split_cell(body)
                grid = struct.unpack_from("<ii", dict(head)["DATA"], 4)
                blocks += [(grid, b) for b in pers + temp]
    return blocks, masters


def run(tmp_path, **kw):
    d, plugins = build(tmp_path)
    m.fix_cell_winners(args_for(tmp_path, d, **kw), plugins)
    blocks, _masters = patch_of(d)
    return {m.cstr(dict(b)["NAME"]).lower(): (g, b) for g, b in blocks}


def pos_of(b):
    return struct.unpack_from("<6f", dict(b)["DATA"])


def test_listed_only_by_default(tmp_path, capsys):
    assert run(tmp_path) == {}                                             # --fix alone changes nothing here
    out = " ".join(capsys.readouterr().out.split())
    assert "Moved by another plugin: 2" in out
    assert "[HIGH] 'relyn sarano' (morrowind.esm #0x2f4ae) moved by concept_arts_plantations.esp (slot 396)" in out
    assert "[HIGH] 'adondasi sadalvel' (morrowind.esm #0x58b4c) moved by vivec striderport.esp (slot 3)" in out
    assert "from (2, -6) to (2, -7)" in out and "from (3, -9) to (4, -9) at (33021, -72339)" in out
    assert "run by 1gr_arvel_1script" in out and "named by mdtemp_investmentsrun_s" in out
    assert "--cross-cell-moves keeps them" in out and "--cross-cell-unmove" in out
    assert "Outside their cell: 4" in out
    assert out.index("'lamp_named'") < out.index("'rock_a'")          # named by a script: first
    assert "[WARN] 'lamp_named'" in out and "[INFO] 'rock_a'" in out and "100 over" in out
    assert "only --cross-cell=move" in out and "parked at the world's origin" in out
    assert "'chair_ok'" not in out


def test_ranking_ignores_the_load_order_slot():
    xc = m.XC
    base = {"key": ("a.esm", 1), "oid": "x", "owner": "a.esm", "mover": "b.esp", "src": (0, 0), "dst": (1, 0),
            "pos": (9000, 10, 0, 0, 0, 0), "names": ["s"], "active": [], "parked": False}
    low, high = dict(base, slot=3, scripted=True, unique=True, rank=2), dict(base, slot=400, scripted=True,
                                                                              unique=True, rank=2)
    assert xc.moved_line(low).startswith("[HIGH]") and xc.moved_line(high).startswith("[HIGH]")
    dia = dict(base, slot=400, names=["dialogue"], scripted=False, unique=False, rank=0)
    assert xc.moved_line(dia).startswith("[LOW]")


def test_moves_keeps_them_where_the_mod_put_them(tmp_path, capsys):
    d, plugins = build(tmp_path)
    m.fix_cell_winners(args_for(tmp_path, d, cross_cell_moves=True), plugins)
    blocks, masters = patch_of(d)
    assert m.CELL_WINNER_PATCH not in masters and masters == ["Morrowind.esm"]
    own = sorted(struct.unpack("<I", dict(b)["FRMR"])[0] for _g, b in blocks if "DELE" not in dict(b))
    assert own == [1, 2]                                  # as the CS numbers a plugin's own: no huge numbers
    for oid, idx, src, dst, at in (("relyn sarano", RELYN, (2, -6), (2, -7), RELYN_MOVED),
                                   ("adondasi sadalvel", ADONDASI, (3, -9), (4, -9), ADONDASI_MOVED)):
        mine = [(g, b) for g, b in blocks if m.cstr(dict(b)["NAME"]).lower() == oid]
        assert len(mine) == 2, oid
        (g1, gone), = [x for x in mine if "DELE" in dict(x[1])]
        (g2, new), = [x for x in mine if "DELE" not in dict(x[1])]
        # the moved reference deleted, as a move to the same cell
        assert g1 == src and gone[0][0] == "MVRF" and struct.unpack("<ii", dict(gone)["CNDT"]) == dst
        assert struct.unpack("<I", dict(gone)["FRMR"])[0] == (1 << 24) | idx == struct.unpack("<I", dict(gone)["MVRF"])[0]
        # an equal one of the patch's own, in the cell it was moved to, no move record, where the mod put it
        ref_no = struct.unpack("<I", dict(new)["FRMR"])[0]
        assert g2 == dst and ref_no == (1 if oid == "relyn sarano" else 2)  # in the originals' order
        assert "MVRF" not in dict(new) and "CNDT" not in dict(new) and new[0][0] == "FRMR"
        assert pos_of(new) == pytest.approx(at, abs=0.01)
    assert "kept where the mod put them (--cross-cell-moves)" in " ".join(capsys.readouterr().out.split())
    # a rebuild gives the new references the same numbers
    first = sorted(dict(b)["FRMR"] for _g, b in blocks)
    m.fix_cell_winners(args_for(tmp_path, d, cross_cell_moves=True), plugins)
    assert sorted(dict(b)["FRMR"] for _g, b in patch_of(d)[0]) == first


def test_copied_head_keeps_the_name_fix_gives_back(tmp_path):
    """Cell Fixes runs before the scan that gives Blanker.esp its blanked name back, and loads after it: the
    head it copies for Dren Plantation must carry the name, not Blanker's blank."""
    d, plugins = build(tmp_path)
    m.fix_cell_winners(args_for(tmp_path, d, cross_cell_moves=True), plugins)
    names = {}
    for _o, t, _f, body in m.iter_records((d / m.CELL_WINNER_PATCH).read_bytes()):
        if t == "CELL":
            head = dict(m.split_cell(body)[0])
            names[struct.unpack_from("<ii", head["DATA"], 4)] = m.cstr(head["NAME"])
    assert names[(2, -7)] == "Dren Plantation" and names[(2, -6)] == "Arvel Plantation"
    assert names[(4, -9)] == ""                            # nothing ever named it


def test_head_with_final_name():
    named = {}
    head = lambda n: [["NAME", n.encode() + b"\0"], ["DATA", struct.pack("<Iii", 0, 1, 1)]]
    assert m.head_with_final_name(("e", 1, 1), head("Gnisis"), "a.esm", named) == head("Gnisis")
    assert m.head_with_final_name(("e", 1, 1), head("  "), "b.esp", named)[0] == ["NAME", b"Gnisis\0"]
    assert m.head_with_final_name(("e", 1, 1), head(""), "c.esm", named) == head("")     # a master's: as it is
    assert m.head_with_final_name(("e", 1, 1), head(""), m.CELL_WINNER_PATCH, named) == head("")
    assert m.head_with_final_name(("e", 2, 2), head(""), "d.esp", named) == head("")     # never named
    assert m.head_with_final_name(("i", "x"), head(""), "e.esp", {("i", "x"): "y"}) == head("")


def test_unmove_cancels_the_move_in_the_patch(tmp_path, capsys):
    blocks = run(tmp_path, cross_cell_unmove=True)
    assert set(blocks) == {"relyn sarano", "adondasi sadalvel"}
    grid, b = blocks["relyn sarano"]
    assert grid == (2, -6) and [s for s, _d in b][:2] == ["FRMR", "NAME"] and "MVRF" not in dict(b)
    assert pos_of(b) == pytest.approx(RELYN_AT, abs=0.01)                # where its owner put it
    assert blocks["adondasi sadalvel"][0] == (3, -9)
    assert "check" in capsys.readouterr().out.lower()


def test_moves_and_unmove_exclude_each_other(tmp_path, capsys):
    d, plugins = build(tmp_path)
    assert m.fix_cell_winners(args_for(tmp_path, d, cross_cell_moves=True, cross_cell_unmove=True), plugins) == 2
    assert not (d / m.CELL_WINNER_PATCH).exists()
    assert "can't both be used" in capsys.readouterr().out
    for extra in (["--fix", "--cross-cell-moves"], ["--all"], ["--full"]):
        with pytest.raises(SystemExit) as e:
            m._main([str(tmp_path / "nowhere" / "Data Files"), "--cross-cell-unmove"] + extra)
        assert e.value.code == 2, extra
        assert "--cross-cell-unmove can't be used with --cross-cell-moves" in capsys.readouterr().err


def test_all_and_full_include_moves():
    assert "--cross-cell-moves" in m.INCLUDES["--all"] and "--cross-cell-moves" in m.INCLUDES["--full"]
    assert '["--fix", "--multipatch", "--cross-cell-moves"]' in inspect.getsource(m.full_steps)
    args = m.parse_check_argv(["x", "--all"], m.check_parser())
    for flag in m.INCLUDES["--all"]:                                      # as main() expands --all
        setattr(args, flag[2:].replace("-", "_"), True)
    assert args.cross_cell_moves and args.fix and not args.cross_cell_unmove
    assert not m.parse_check_argv(["x", "--fix"], m.check_parser()).cross_cell_moves


def test_clamp_pulls_back_inside(tmp_path):
    blocks = run(tmp_path, cross_cell="clamp")
    assert set(blocks) == {"rock_a", "lamp_named"}                         # too far and parked: left
    grid, b = blocks["rock_a"]
    assert grid == (0, 0) and "MVRF" not in dict(b)
    assert pos_of(b) == pytest.approx((8128, 1000, 77, 0, 0, 1.5))       # height and rotation kept
    assert pos_of(blocks["lamp_named"][1])[:2] == pytest.approx((2000, 64))


def test_move_files_them_where_they_stand(tmp_path):
    blocks = run(tmp_path, cross_cell="move")
    assert set(blocks) == {"rock_a", "lamp_named", "wall_far"}
    for oid, to in (("rock_a", (1, 0)), ("lamp_named", (0, -1)), ("wall_far", (1, 0))):
        grid, b = blocks[oid]
        assert grid == (0, 0) and b[0][0] == "MVRF" and struct.unpack("<ii", dict(b)["CNDT"]) == to, oid
        assert dict(b)["MVRF"] == dict(b)["FRMR"]
    assert pos_of(blocks["rock_a"][1])[:3] == pytest.approx((8292, 1000, 77))


def test_dry_run_writes_nothing(tmp_path):
    d, plugins = build(tmp_path)
    for kw in ({"cross_cell": "move", "cross_cell_unmove": True}, {"cross_cell_moves": True}):
        a = args_for(tmp_path, d, **kw)
        a.dry_run = True
        m.fix_cell_winners(a, plugins)
        assert not (d / m.CELL_WINNER_PATCH).exists(), kw


def test_helpers():
    xc = m.XC
    assert xc.grid_of(-1, 8192) == (-1, 1)
    assert xc.over_border(8292, 1000, (0, 0)) == pytest.approx(100)
    assert xc.over_border(100, 100, (0, 0)) == 0
    assert xc.clamp_into((-50, 9000, 5, 1, 2, 3), (0, 0)) == pytest.approx((64, 8128, 5, 1, 2, 3))
