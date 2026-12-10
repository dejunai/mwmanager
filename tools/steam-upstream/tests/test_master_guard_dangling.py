"""Master-mismatch guard and dangling references: a plugin mastercheck rates "different mod" still gets its
references to records that don't exist (a dangling ENAM/SCRI) removed by the Multipatch with override records. The
guard only drops in-place edits for such a plugin (those would change the mod); the dangling fixes never do."""
import struct
from types import SimpleNamespace

from conftest import m, plugin, rec, sub, z

SKY = "Sky_xRE_LH_TroTrangLongbow"
SKY_EN = "Sky_xRe_LH_TroTrangLongbow_en"
STAFF, HIZ, LONG, TANGRA, GAUNT = ("Sky_iRe_DH37_Staff_uni", "Sky_iRe_kw1_HiZhang-ga", "Sky_qRe_DSTG02_Longsword",
                                   "Sky_qRe_DSTG07_Tangra", "TR_m1_a_gauntlet_poor_r")
PB = "Price Balance for Tamriel.ESP"


def weap(id_, value, enam=None, scri=None):
    body = sub("NAME", z(id_)) + sub("FNAM", z(id_)) + sub("WPDT", struct.pack("<fiH", 1.0, value, 0).ljust(32, b"\0"))
    if scri:
        body += sub("SCRI", z(scri))
    if enam:
        body += sub("ENAM", z(enam))
    return rec("WEAP", body)


def armo(id_, value, enam=None):
    body = sub("NAME", z(id_)) + sub("FNAM", z(id_)) + sub("AODT", struct.pack("<ifi", 0, 1.0, value).ljust(24, b"\0"))
    return rec("ARMO", body + (sub("ENAM", z(enam)) if enam else b""))


def ench(id_):
    return rec("ENCH", sub("NAME", z(id_)) + sub("ENDT", bytes(16)))


def ext_cell(x, y, region=None):
    body = sub("NAME", z("")) + sub("DATA", struct.pack("<Iii", 0, x, y))
    if region:
        body += sub("RGNN", z(region))
    return rec("CELL", body)


def setup(tmp_path):
    g = tmp_path / "Morrowind"
    df = g / "Data Files"
    df.mkdir(parents=True)
    (g / "Morrowind.ini").write_text("[Game Files]\n")
    plugin(df / "Morrowind.esm", [], [])
    mor = (df / "Morrowind.esm").stat().st_size
    plugin(df / "Sky_Main.esm", [("Morrowind.esm", mor)],
           [ench(SKY_EN), weap(SKY, 100, enam=SKY_EN), weap(STAFF, 50), weap(HIZ, 50), weap(LONG, 50),
            weap(TANGRA, 50), armo(GAUNT, 5), weap("Sky_extra_a", 1), weap("Sky_extra_b", 1)])
    # saved against another Sky_Main (header size 123456), and many of its Sky references don't resolve:
    # mastercheck rates it "different mod"
    plugin(df / PB, [("Morrowind.esm", mor), ("Sky_Main.esm", 123456)],
           [weap(SKY, 950, enam="Sky_xRe_LH_En_TroTrangLongbow"),
            weap(STAFF, 450, enam="Sky_iRe_DH37_Staff_uni_ench"),
            weap(HIZ, 450, enam="Sky_iRe_kw1_hizhang-gaen"),
            weap(LONG, 450, enam="Sky_qRe_DSTG02_Longsword_enc", scri="Sky_qRe_DSTG02_Sword_sc"),
            weap(TANGRA, 450, scri="Sky_qRe_DSTG07_Orichalc_sc"),
            armo(GAUNT, 50, enam="TR_m1_R_Gauntlets_Poor_en"),
            ext_cell(3, 4, "sky_gone_region")]
           + [weap(f"PBTamriel_new_{i}", 10, enam=f"Sky_gone_ench_{i}") for i in range(6)])
    plugins = [(n, str(df / n)) for n in ("Morrowind.esm", "Sky_Main.esm", PB)]
    return g, df, plugins


def load(df, plugins):
    w = m.World(m.Report())
    w.args_data_dir = str(df)                     # the master-mismatch guard runs only with a data folder
    w.file_sizes = {}
    for name, path in plugins:
        w.load_plugin(path, name)
    w.check(None)
    return w


def multipatch(g, df, plugins, w):
    args = SimpleNamespace(data_dir=str(df), dry_run=False, ini=str(g / "Morrowind.ini"),
                           fix_log=str(g / "fix.log"), no_merge_objects=True, no_beast_skeleton=True)
    m.run_multipatch(args, plugins, w)
    data = (df / m.MULTI_PATCH_NAME).read_bytes()
    return [(tag, body) for _o, tag, _f, body in m.iter_records(data) if tag != "TES3"]


def fields(body):
    return {n: m.cstr(d) for n, d in m.iter_subs(body) if n in ("NAME", "ENAM", "SCRI", "RGNN")}


def test_dangling_enam_and_scri_in_a_different_mod_plugin_still_get_multipatch_overrides(tmp_path):
    g, df, plugins = setup(tmp_path)
    before = (df / PB).read_bytes()
    w = load(df, plugins)
    assert PB.lower() in w.mismatched_plugins
    verdict = w.master_verdicts[(PB.lower(), "sky_main.esm")]
    assert verdict["kind"] == "different mod" and verdict["confidence"] >= 0.75

    dangling = [fx for fx in w.item_fixes if fx["plugin"] == PB and fx.get("dangling")]
    ids = {fx["id"] for fx in dangling}
    assert {SKY, STAFF, HIZ, LONG, TANGRA, GAUNT} <= ids
    trotrang = next(fx for fx in dangling if fx["id"] == SKY)
    assert trotrang["set"] == {"ENAM": SKY_EN}             # the enchantment Sky_Main.esm gives it
    # the in-place edit (the cell's region, changed in the mod itself) is still dropped for that plugin
    assert not [fx for fx in w.item_fixes if fx["plugin"] == PB and not fx.get("dangling")]
    assert any("region 'sky_gone_region' isn't defined" in i[4] for i in w.r.issues if i[1] == PB)

    recs = multipatch(g, df, plugins, w)
    got = {fields(b)["NAME"]: fields(b) for t, b in recs if t in ("WEAP", "ARMO")}
    assert got[SKY]["ENAM"] == SKY_EN
    for oid in (STAFF, HIZ, GAUNT):
        assert oid in got and "ENAM" not in got[oid]
    assert LONG in got and "ENAM" not in got[LONG] and "SCRI" not in got[LONG]
    assert TANGRA in got and "SCRI" not in got[TANGRA]
    assert not [b for t, b in recs if t == "CELL"]          # the dropped in-place edit is not carried either
    assert (df / PB).read_bytes() == before                # the mod is not changed
