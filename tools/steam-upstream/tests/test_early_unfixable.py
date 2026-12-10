"""--full's mid-run check: an .esp that places an object a later plugin defines is fixed by the last --fix (an
early copy in the ESM fixes patch), so it is not unfixable. A master that does the same stays unfixable."""
import os
import struct
import time

from conftest import m, misc, plugin, rec, sub, z
from nif_fixture import deck


def cellrec(name, *refs):
    return rec("CELL", sub("NAME", z(name)) + sub("DATA", struct.pack("<Iii", 1, 0, 0)) + b"".join(refs))


def ref(num, obj):
    return (sub("FRMR", struct.pack("<I", num)) + sub("NAME", z(obj))
            + sub("DATA", struct.pack("<6f", 0, 0, 0, 0, 0, 0)))


def game(tmp_path, master_places=False, esp_places=True):
    """Base.esm, then a plugin that places 'late_thing', then Later.esp which defines it (older date on the placer,
    so the sort keeps this order)."""
    g = tmp_path / "Morrowind"
    df = g / "Data Files"
    (df / "Meshes" / "m").mkdir(parents=True)
    (df / "Meshes" / "m" / "misc.nif").write_bytes(deck(10, 0))
    base = [misc("zz_base"), cellrec("Vault")]
    if master_places:
        base = [misc("zz_base"), cellrec("Vault", ref(1, "late_thing"))]
    plugin(df / "Base.esm", [], base)
    names = ["Base.esm"]
    if esp_places:
        plugin(df / "Places.esp", [("Base.esm", (df / "Base.esm").stat().st_size)],
               [cellrec("Vault", ref(1, "late_thing"))])
        old = time.time() - 86400
        os.utime(df / "Places.esp", (old, old))
        names.append("Places.esp")
    plugin(df / "Later.esp", [("Base.esm", (df / "Base.esm").stat().st_size)], [misc("late_thing")])
    names.append("Later.esp")
    (g / "Morrowind.ini").write_text("[Game Files]\n" + "".join(
        f"GameFile{i}={n}\n" for i, n in enumerate(names)))
    return g, df, names


def classified(df, names):
    plugins = [(n, str(df / n)) for n in names]
    args = m.parse_check_argv([str(df), "--no-vortex"], m.check_parser())
    report = m.Report()
    world = m.scan(args, plugins, [], [str(df)], report)
    world.check(None)
    errors = [i for i in report.issues if i[0] == "ERROR" and "isn't defined yet" in i[4]]
    return errors, m._unfixable_errors(args, (report, world, plugins)), world


def test_an_esp_placing_an_object_a_later_plugin_defines_is_not_unfixable(tmp_path):
    _g, df, names = game(tmp_path)
    errors, unfix, world = classified(df, names)
    assert errors and {e[1] for e in errors} == {"Places.esp"}
    assert "late_thing" in world.early_needed
    assert not (df / m.PATCH_NAME).exists()                    # no ESM fixes patch on disk yet
    assert unfix == []


def test_a_master_placing_an_object_a_later_esp_defines_stays_unfixable(tmp_path):
    _g, df, names = game(tmp_path, master_places=True, esp_places=True)   # an .esp places it too
    errors, unfix, _world = classified(df, names)
    assert {e[1] for e in errors} == {"Base.esm", "Places.esp"}
    assert {u[0] for u in unfix} == {"Base.esm"}


def test_full_passes_the_mid_check_and_the_last_fix_defines_the_object_early(tmp_path, monkeypatch):
    g, df, _names = game(tmp_path)
    monkeypatch.setattr(m.subprocess, "Popen", lambda *_a, **_k: None)
    rc = m.main([str(df), "--full", "--yes", "--no-vortex", "--no-archive-lookup", "--no-sounds", "--no-doubled",
                 "--no-redundant", "--no-mlox-rules", "--no-content-order", "--no-interactive"])
    assert rc in (0, 1)
    order = [n for n in m.read_load_order(m.argparse.Namespace(data_dir=str(df), ini=None))
             if n in ("Places.esp", "Later.esp")]
    assert order == ["Places.esp", "Later.esp"]
    data = (df / m.PATCH_NAME).read_bytes()
    early = [m.cstr(m.first_sub(b, b"NAME")) for _o, t, _f, b in m.iter_records(data)
             if t == "MISC" and m.first_sub(b, b"NAME") is not None]
    assert "late_thing" in early

# --- dangling-reference errors the Multipatch removes ------------------------------------------------------

SKY_BAD = [
    ("Sky_xRE_LH_TroTrangLongbow", "Sky_xRe_LH_En_TroTrangLongbow", None),
    ("Sky_iRe_DH37_Staff_uni", "Sky_iRe_DH37_Staff_uni_ench", None),
    ("Sky_iRe_kw1_HiZhang-ga", "Sky_iRe_kw1_hizhang-gaen", None),
    ("Sky_qRe_DSTG02_Longsword", "Sky_qRe_DSTG02_Longsword_enc", "Sky_qRe_DSTG02_Sword_sc"),
    ("Sky_qRe_DSTG07_Tangra", None, "Sky_qRe_DSTG07_Orichalc_sc"),
]
AATL_LATE = ["AATL_a_buck_chitin_EN2", "AATL_a_buck_chitin_h_EN1", "AATL_a_buck_glass_EN1"]


def weap(id_, enam=None, scri=None):
    body = sub("NAME", z(id_)) + sub("FNAM", z(id_)) + sub("WPDT", struct.pack("<fiH", 1.0, 1, 0).ljust(32, b"\0"))
    if scri:
        body += sub("SCRI", z(scri))
    if enam:
        body += sub("ENAM", z(enam))
    return rec("WEAP", body)


def scan_world(df, names):
    plugins = [(n, str(df / n)) for n in names]
    args = m.parse_check_argv([str(df), "--no-vortex"], m.check_parser())
    report = m.Report()
    world = m.scan(args, plugins, [], [str(df)], report)
    return report, world, m._unfixable_errors(args, (report, world, plugins))


def dangling_game(tmp_path, weapons=True, early=False, report_only=False, master_dangling=False):
    """Scratch game: Price Balance SHotN.ESP-shaped weapons with dangling ENAM/SCRI, Undercity.esp placing three
    objects that PriceBalanceAATL.ESP defines later, an NPC whose race is missing (report-only)."""
    g = tmp_path / "Morrowind"
    df = g / "Data Files"
    (df / "Meshes" / "m").mkdir(parents=True)
    (df / "Meshes" / "m" / "misc.nif").write_bytes(deck(10, 0))
    base = [misc("zz_base"), cellrec("Vault")]
    if master_dangling:
        base.append(weap("Master_Sword", enam="gone_master_ench"))
    plugin(df / "Base.esm", [], base)
    names = ["Base.esm"]
    mas = [("Base.esm", (df / "Base.esm").stat().st_size)]
    if early:
        plugin(df / "Undercity.esp", mas, [cellrec("Vault", *[ref(i + 1, o) for i, o in enumerate(AATL_LATE)])])
        old = time.time() - 86400
        os.utime(df / "Undercity.esp", (old, old))
        names.append("Undercity.esp")
    if weapons:
        plugin(df / "Price Balance SHotN.ESP", mas, [weap(i, e, s) for i, e, s in SKY_BAD])
        names.append("Price Balance SHotN.ESP")
    if report_only:
        plugin(df / "NpcMod.esp", mas, [rec("NPC_", sub("NAME", z("npc_a")) + sub("FNAM", z("A"))
                                            + sub("RNAM", z("gone_race")))])
        names.append("NpcMod.esp")
    if early:
        plugin(df / "PriceBalanceAATL.ESP", mas, [misc(o) for o in AATL_LATE])
        names.append("PriceBalanceAATL.ESP")
    (g / "Morrowind.ini").write_text("[Game Files]\n" + "".join(
        f"GameFile{i}={n}\n" for i, n in enumerate(names)))
    return g, df, names


def test_dangling_enchantment_and_script_on_an_esp_weapon_are_fixable(tmp_path):
    _g, df, names = dangling_game(tmp_path)
    report, world, unfix = scan_world(df, names)
    errors = [i[4] for i in report.issues if i[0] == "ERROR"]
    assert "WEAP 'Sky_xRE_LH_TroTrangLongbow': enchantment 'Sky_xRe_LH_En_TroTrangLongbow' doesn't exist" in errors
    assert "WEAP 'Sky_qRe_DSTG07_Tangra': script 'Sky_qRe_DSTG07_Orichalc_sc' doesn't exist" in errors
    assert len(errors) == 6
    assert unfix == []


def test_a_report_only_dangling_field_is_not_counted_as_fixed(tmp_path):
    _g, df, names = dangling_game(tmp_path, weapons=False, report_only=True)
    report, world, unfix = scan_world(df, names)
    warns = [i for i in report.issues if "race 'gone_race' doesn't exist" in i[4]]
    assert warns and all(i[0] == "WARN" and "reported only" in i[4] for i in warns)
    assert not any(fx.get("dangling") for fx in world.item_fixes)      # the Multipatch does not touch it
    assert unfix == []                                                 # a WARN never stops --full


def test_a_dangling_reference_in_a_master_is_fixable_when_the_multipatch_overrides_it(tmp_path):
    _g, df, names = dangling_game(tmp_path, weapons=False, master_dangling=True)
    report, world, unfix = scan_world(df, names)
    errors = [i for i in report.issues if i[0] == "ERROR" and "gone_master_ench" in i[4]]
    assert errors and {i[1] for i in errors} == {"Base.esm"}
    assert any(fx.get("dangling") and fx["plugin"] == "Base.esm" for fx in world.item_fixes)
    assert unfix == []


def test_the_nine_errors_of_the_full_run_are_all_fixable(tmp_path):
    """Dej's --full stopped on 9: 3 Undercity.esp early-object errors (PriceBalanceAATL.ESP defines them later) and
    6 dangling enchantment/script references in Price Balance SHotN.ESP."""
    _g, df, names = dangling_game(tmp_path, weapons=True, early=True)
    report, world, unfix = scan_world(df, names)
    early = [i for i in report.issues if i[0] == "ERROR" and "isn't defined yet" in i[4]]
    dangling = [i for i in report.issues if i[0] == "ERROR" and i[1] == "Price Balance SHotN.ESP"
                and "doesn't exist" in i[4]]
    assert {i[1] for i in early} == {"Undercity.esp"} and len({i[3].lower() for i in early}) == 3
    assert len(dangling) == 6
    assert unfix == []
