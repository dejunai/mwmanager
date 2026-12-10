"""Report structural record problems without choosing an author's fix."""
import struct
from types import SimpleNamespace

import pytest

from conftest import m, misc, plugin, rec, sub, z
from mwdialog_pathgrid import pack_pgrd, parse_pgrd, repair_pathgrids


def scan(tmp_path, *files, dangling=False):
    report = m.Report()
    world = m.World(report)
    world.file_sizes = {}
    for name, records, masters in files:
        path = tmp_path / name
        plugin(path, masters, records)
        world.load_plugin(path, name)
    world.check(None)
    assert not report.fixes
    assert all(fx.get("dangling") for fx in world.item_fixes) if dangling else not world.item_fixes
    return report.issues


def grid(name="", count=1, connections=1, links=(0,)):
    return (sub("NAME", z(name)) + sub("DATA", struct.pack("<iiHH", -2, 3, 256, count))
            + sub("PGRP", struct.pack("<iiiBBh", 0, 0, 16, 1, connections, 0))
            + sub("PGRC", struct.pack(f"<{len(links)}I", *links)))


def test_pathgrids_report_and_refuse_bad_records(tmp_path):
    interiors = grid("Cave", count=2)
    exterior = grid(links=(9,))
    bad_count = grid(connections=2)
    misaligned = grid().removesuffix(sub("PGRC", bytes(4))) + sub("PGRC", bytes(3))
    trailing_data = grid() + b"BAD"
    records = [rec("PGRD", body) for body in (interiors, exterior, bad_count, misaligned, trailing_data)]
    records.extend((rec("PGRD", grid(connections=0, links=())), rec("PGRD", sub("DELE", bytes(4)))))
    issues = scan(tmp_path, ("Grids.esp", records, []))
    malformed = [(topic, msg) for _sev, _p, topic, _id, msg in issues if "malformed pathgrid" in msg]
    assert len(malformed) == 5
    assert any("Cave" in topic and "declares 2 points" in msg for topic, msg in malformed)
    assert any("(-2, 3)" in topic and "nonexistent point 9" in msg for topic, msg in malformed)
    assert any("declares 2 connections" in msg for _topic, msg in malformed)

    for body in (interiors, exterior, bad_count, misaligned, trailing_data):
        with pytest.raises(m.FormatError):
            parse_pgrd(body)
    with pytest.raises(m.FormatError, match="nonexistent point"):
        pack_pgrd(list(m.iter_subs(exterior)), [[0, 0, 16, 1, 0]], [[]])
    world = SimpleNamespace(names=["Grids.esp"], _record=lambda *_: exterior)
    written, fixed, left, _reused = repair_pathgrids(world, {(-2, 3): (0, 0)}, {}, {}, {}, None)
    assert not written and not fixed and "nonexistent point 9" in left[0]


def cell(name, *refs, interior=True, deleted=False):
    body = sub("NAME", z(name)) + sub("DATA", struct.pack("<Iii", int(interior), 0, 0))
    if deleted:
        body += sub("DELE", bytes(4))
    return rec("CELL", body + b"".join(refs))


def door(index, destination=None, *, deleted=False):
    ref = sub("FRMR", struct.pack("<I", index)) + sub("NAME", z("portal"))
    if deleted:
        return ref + sub("DELE", bytes(4))
    ref += sub("DODT", bytes(24)) + sub("DATA", bytes(24))
    return ref if destination is None else ref + sub("DNAM", z(destination))


def test_winning_door_resolves_only_live_interiors(tmp_path):
    master = [rec("DOOR", sub("NAME", z("portal"))),
              cell("Entrance", door(1, "Old broken"), door(2, "Removed door target"), door(3, "Gone room"),
                   door(4, "Live Room"), door(5)),
              cell("Gone room"), cell("Live Room")]
    edit = [cell("Entrance", door(0x1000001, "Exterior only"), door(0x1000002, deleted=True)),
            cell("Exterior only", interior=False), cell("Gone room", deleted=True)]
    forwarded = [cell("Entrance", door(0x1000001, "Exterior only"))]
    issues = scan(tmp_path, ("Base.esm", master, []), ("Doors.esp", edit, [("Base.esm", 0)]),
                  ("Forwarded.esp", forwarded, [("Base.esm", 0)]))
    destinations = [(p, label, oid, msg) for _sev, p, label, oid, msg in issues if "door destination interior" in msg]
    assert len(destinations) == 2
    assert any(p == "Forwarded.esp" and "Entrance" in label and "#0x1" in oid
               and "Exterior only" in msg and "last set by 'Doors.esp'" in msg
               for p, label, oid, msg in destinations)
    assert any(p == "Base.esm" and "'Gone room' was deleted by 'Doors.esp'" in msg
               for p, _label, _oid, msg in destinations)


def test_npc_checks_winning_typed_links_and_load_order(tmp_path):
    def named(tag, name, extra=b""):
        return rec(tag, sub("NAME", z(name)) + extra)

    defs = [named("CLAS", "Early class"), named("FACT", "Removed faction"), misc("Wrong race")]
    stale_npc = named("NPC_", "Example", sub("CNAM", z("Old error")))
    npc = named("NPC_", "Example", sub("CNAM", z("Late class")) + sub("RNAM", z("Wrong race"))
                + sub("ANAM", z("Removed faction")) + sub("NPCS", z("Missing spell")))
    final = [named("CLAS", "Late class"), named("FACT", "Removed faction", sub("DELE", bytes(4)))]
    issues = scan(tmp_path, ("Base.esm", defs + [stale_npc], []), ("NPCs.esp", [npc], []),
                  ("Later.esp", final, []), dangling=True)
    links = [msg for _sev, p, label, _id, msg in issues if p == "NPCs.esp" and label == "NPC 'Example'"]
    assert len(links) == 1                 # what is there but loads too late
    assert "Late class" in links[0] and "loads too late" in links[0] and "Later.esp" in links[0]
    # What doesn't exist at all is the dangling-reference pass's (the Multipatch removes it, see test_dangling_refs)
    gone = [(sev, msg) for sev, p, _label, _id, msg in issues if p == "NPCs.esp" and "doesn't exist" in msg]
    assert len(gone) == 3
    assert any(sev == "WARN" and "race 'Wrong race'" in msg and "is a MISC" in msg and "reported only" in msg
               for sev, msg in gone)
    assert any(sev == "ERROR" and "faction 'Removed faction'" in msg and "deleted by 'Later.esp'" in msg
               for sev, msg in gone)
    assert any(sev == "ERROR" and "spell 'Missing spell'" in msg for sev, msg in gone)


def land(x, y, base, change_at=None):
    deltas = bytearray(4225)
    if change_at is not None:
        deltas[change_at] = 2
    return rec("LAND", sub("INTV", struct.pack("<ii", x, y))
               + sub("VHGT", struct.pack("<f", base) + deltas + bytes(3)))


def test_land_uses_winning_edges_and_reports_each_neighbor_once(tmp_path):
    base = [land(-1, -1, 0), land(0, -1, 1), land(-1, 0, 0)]
    winner = [land(0, -1, 0), land(-1, 0, 0, change_at=30)]
    issues = scan(tmp_path, ("Base.esm", base, []), ("Terrain.esp", winner, []))
    seams = [(p, label, msg) for _sev, p, label, _id, msg in issues if "shared edge differs" in msg]
    assert len(seams) == 1
    assert seams[0][0] == "Terrain.esp" and "(-1, -1) / (-1, 0)" in seams[0][1]
    assert "16 game units" in seams[0][2] and "Base.esm" in seams[0][2] and "Terrain.esp" in seams[0][2]


@pytest.mark.parametrize("malformed", [False, True])
def test_interior_patch_restoration_refuses_malformed_grid(tmp_path, capsys, malformed):
    data = tmp_path / "Data Files"
    data.mkdir()
    master = plugin(data / "Base.esm", [], [cell("Club")])
    master_link = [("Base.esm", len(master))]
    winner_grid = grid("Club", links=(7,) if malformed else (0,))
    winner = plugin(data / "Winner.esp", master_link, [cell("Club"), rec("PGRD", winner_grid)])
    plugin(data / "Loser.esp", master_link, [cell("Club", door(1)), rec("PGRD", grid("Club"))])
    names = ["Base.esm", "Winner.esp", "Loser.esp"]
    ini = tmp_path / "Morrowind.ini"
    ini.write_text("[Game Files]\n")
    m.write_load_order(str(tmp_path), names, "test")
    m.write_cell_winners(str(tmp_path), {"club": ("Club", "Winner.esp", "Loser.esp")})
    args = SimpleNamespace(data_dir=str(data), dry_run=False, ini=str(ini), fix_log="fix.log", fix=False)
    m.fix_cell_winners(args, [(n, str(data / n)) for n in names])
    patch = (data / m.CELL_WINNER_PATCH).read_bytes()
    restored = [body for _o, tag, _f, body in m.iter_records(patch) if tag == "PGRD"]
    assert restored == ([] if malformed else [winner_grid])
    assert ("cannot restore its malformed pathgrid" in capsys.readouterr().out) == malformed
    assert (data / "Winner.esp").read_bytes() == winner


@pytest.mark.parametrize("delete_flag", [False, True])
def test_multipatch_excludes_deleted_fog_cells(tmp_path, delete_flag):
    data = tmp_path / "Data Files"
    data.mkdir()
    (tmp_path / "Morrowind.ini").write_text("[Game Files]\n")
    ambi = sub("AMBI", bytes(16))
    base = data / "Base.esm"
    deleted = data / "Delete.esp"
    plugin(base, [], [cell("Udok", ambi), cell("Live fog", ambi)])
    header = sub("NAME", z("Udok")) + sub("DATA", struct.pack("<Iii", 1, 0, 0)) + ambi
    if not delete_flag:
        header += sub("DELE", bytes(4))
    plugin(deleted, [(base.name, base.stat().st_size)], [rec("CELL", header, 0x20 if delete_flag else 0)])
    world = m.World(m.Report())
    world.file_sizes = {p.name.lower(): p.stat().st_size for p in (base, deleted)}
    plugins = [(p.name, str(p)) for p in (base, deleted)]
    for name, path in plugins:
        world.load_plugin(path, name)
    assert "udok" not in world.fogcells
    args = SimpleNamespace(data_dir=str(data), dry_run=False, ini=str(tmp_path / "Morrowind.ini"),
                           fix_log=str(tmp_path / "fix.log"), no_merge_objects=True, no_beast_skeleton=True)
    m.run_multipatch(args, plugins, world)
    patch = m.iter_records((data / m.MULTI_PATCH_NAME).read_bytes())
    cells = [dict(m.iter_subs(body)) for _off, tag, _flags, body in patch if tag == "CELL"]
    assert [m.cstr(fields["NAME"]) for fields in cells] == ["Live fog"]
    assert struct.unpack_from("<f", cells[0]["AMBI"], 12)[0] == pytest.approx(0.01)
