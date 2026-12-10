"""References to records that don't exist (t500u): --fix reports each one and the Multipatch removes it with an
override record, keeping the record; the mod itself is never changed. Shaped on Price Balance for Tamriel.ESP,
whose Sky weapons name enchantments and scripts no plugin defines."""
import struct
from types import SimpleNamespace

from conftest import lev, m, plugin, rec, sub, z

SKY = "Sky_xRE_LH_TroTrangLongbow"
SKY_EN = "Sky_xRe_LH_TroTrangLongbow_en"
STAFF, HIZ, LONG, TANGRA, GAUNT = ("Sky_iRe_DH37_Staff_uni", "Sky_iRe_kw1_HiZhang-ga", "Sky_qRe_DSTG02_Longsword",
                                   "Sky_qRe_DSTG07_Tangra", "TR_m1_a_gauntlet_poor_r")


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


def game(tmp_path):
    g = tmp_path / "Morrowind"
    df = g / "Data Files"
    df.mkdir(parents=True)
    (g / "Morrowind.ini").write_text("[Game Files]\n")
    return g, df


def write(df, files):
    """files: [(name, records)], each an .esm/.esp mastered on the ones before it. Returns [(name, path)]."""
    out = []
    for name, records in files:
        plugin(df / name, [(n, (df / n).stat().st_size) for n, _p in out], records)
        out.append((name, str(df / name)))
    return out


def price_balance(df):
    return write(df, [
        ("Sky_Main.esm", [ench(SKY_EN), weap(SKY, 100, enam=SKY_EN), weap(STAFF, 50), weap(HIZ, 50),
                          weap(LONG, 50), weap(TANGRA, 50), armo(GAUNT, 5)]),
        ("Price Balance SHotN.ESP", [weap(SKY, 900, enam=SKY_EN), weap(STAFF, 400), weap(HIZ, 400),
                                     weap(LONG, 400), weap(TANGRA, 400)]),
        ("Price Balance for Tamriel.ESP", [
            weap(SKY, 950, enam="Sky_xRe_LH_En_TroTrangLongbow"),
            weap(STAFF, 450, enam="Sky_iRe_DH37_Staff_uni_ench"),
            weap(HIZ, 450, enam="Sky_iRe_kw1_hizhang-gaen"),
            weap(LONG, 450, enam="Sky_qRe_DSTG02_Longsword_enc", scri="Sky_qRe_DSTG02_Sword_sc"),
            weap(TANGRA, 450, scri="Sky_qRe_DSTG07_Orichalc_sc"),
            armo(GAUNT, 50, enam="TR_m1_R_Gauntlets_Poor_en")]),
    ])


def load(plugins):
    w = m.World(m.Report())
    w.file_sizes = {}
    for name, path in plugins:
        w.load_plugin(path, name)
    w.check(None)
    return w


def multipatch(g, df, plugins, w, merge=False):
    args = SimpleNamespace(data_dir=str(df), dry_run=False, ini=str(g / "Morrowind.ini"),
                           fix_log=str(g / "fix.log"), no_merge_objects=not merge, no_beast_skeleton=True)
    m.run_multipatch(args, plugins, w)
    data = (df / m.MULTI_PATCH_NAME).read_bytes()
    return [(tag, body) for _o, tag, _f, body in m.iter_records(data) if tag != "TES3"], data


def fields(body):
    return {n: m.cstr(d) for n, d in m.iter_subs(body) if n in ("NAME", "ENAM", "SCRI")}


def test_price_balance_shaped_plugins_give_six_overrides_and_the_mod_is_untouched(tmp_path, capsys):
    g, df = game(tmp_path)
    plugins = price_balance(df)
    before = (df / "Price Balance for Tamriel.ESP").read_bytes()
    w = load(plugins)
    errors = [i[4] for i in w.r.issues if i[0] == "ERROR" and i[1] == "Price Balance for Tamriel.ESP"]
    assert "WEAP 'Sky_xRE_LH_TroTrangLongbow': enchantment 'Sky_xRe_LH_En_TroTrangLongbow' doesn't exist" in errors
    assert len(errors) == 7
    assert m.dangling_summary(w) == (7, 6, 0)
    recs, data = multipatch(g, df, plugins, w)
    got = {fields(b)["NAME"]: fields(b) for t, b in recs if t in ("WEAP", "ARMO")}
    assert len(got) == 6
    assert got[SKY]["ENAM"] == SKY_EN                     # the enchantment SHotN gives it
    for oid in (STAFF, HIZ, LONG, TANGRA, GAUNT):
        assert "ENAM" not in got[oid] and "SCRI" not in got[oid]
    assert (df / "Price Balance for Tamriel.ESP").read_bytes() == before    # the mod is not changed
    assert not m.plugin_masters(data)                                      # no cell overrides: no masters
    out = capsys.readouterr().out
    assert "7 dangling reference(s) fixed (removed or redirected) in 6 record(s); 0 report-only" in out
    log = " ".join((g / "fix.log").read_text(encoding="utf-8").split())     # the log wraps long lines
    assert (f"{m.MULTI_PATCH_NAME}: WEAP '{SKY}': enchantment 'Sky_xRe_LH_En_TroTrangLongbow' doesn't exist "
            f"(in Price Balance for Tamriel.ESP) -> use '{SKY_EN}'") in log


def test_a_merged_copy_cannot_bring_the_dangling_field_back(tmp_path):
    g, df = game(tmp_path)
    plugins = price_balance(df)
    w = load(plugins)
    recs, _data = multipatch(g, df, plugins, w, merge=True)
    names = [fields(b)["NAME"].lower() for t, b in recs if t in ("WEAP", "ARMO")]
    assert len(names) == len(set(names)) == 6               # one record each: merged or copied, never both
    got = {fields(b)["NAME"]: fields(b) for t, b in recs if t in ("WEAP", "ARMO")}
    assert got[SKY]["ENAM"] == SKY_EN and "ENAM" not in got[STAFF] and "SCRI" not in got[TANGRA]


def test_fix_reports_them_and_the_multipatch_removes_them_without_editing_the_mod(tmp_path, monkeypatch, capsys):
    g, df = game(tmp_path)
    plugins = price_balance(df)
    before = {n: (df / n).read_bytes() for n, _p in plugins}
    real_cc = m.run_cell_conflicts
    monkeypatch.setattr(m, "run_cell_conflicts", lambda *a, **k: None if k.get("aux_only") else real_cc(*a, **k))
    rc = m.main([str(df), "--plugins", *[n for n, _p in plugins], "--fix", "--multipatch", "--yes",
                 "--no-vortex", "--no-archive-lookup", "--no-doubled", "--no-scriptfix", "--no-sounds",
                 "--no-follow-up", "--fix-log", str(g / "fix.log")])
    assert rc in (0, 1)
    assert {n: (df / n).read_bytes() for n, _p in plugins} == before
    out = capsys.readouterr().out
    assert "the Multipatch removes them with override records" in out
    assert out.count("7 dangling reference(s) fixed (removed or redirected) in 6 record(s); 0 report-only") >= 2   # --fix and Multipatch
    recs = [b for _o, t, _f, b in m.iter_records((df / m.MULTI_PATCH_NAME).read_bytes()) if t in ("WEAP", "ARMO")]
    assert len(recs) == 6


def npcs(spell):
    return sub("NPCS", spell.encode().ljust(32, b"\0"))


def ai_f(target, cell=None):
    d = struct.pack("<fffh", 0, 0, 0, 0) + target.encode().ljust(32, b"\0") + struct.pack("<h", 0)
    return sub("AI_F", d) + (sub("CNDT", z(cell)) if cell else b"")


def test_every_table_field_is_checked_and_removed_or_reported(tmp_path):
    g, df = game(tmp_path)
    base = [rec("SPEL", sub("NAME", z("good_spell")) + sub("SPDT", bytes(12))),
            rec("SPEL", sub("NAME", z("trail ")) + sub("SPDT", bytes(12))),
            rec("BODY", sub("NAME", z("good_head")) + sub("BYDT", bytes(4))),
            rec("SOUN", sub("NAME", z("good_sound")) + sub("FNAM", z("a.wav")) + sub("DATA", bytes(3))),
            rec("NPC_", sub("NAME", z("friend")) + sub("FNAM", z("Friend")))]
    npc = rec("NPC_", sub("NAME", z("npc_a")) + sub("FNAM", z("A")) + sub("RNAM", z("gone_race"))
              + sub("CNAM", z("gone_class")) + sub("ANAM", z("gone_faction")) + sub("BNAM", z("good_head"))
              + sub("KNAM", z("gone_hair")) + npcs("Good_Spell") + npcs("trail ") + npcs("gone_spell")
              + ai_f("gone_friend", "Some Cell") + ai_f("player") + ai_f("Friend")
              + sub("AI_A", b"gone_thing".ljust(32, b"\0") + b"\x01"))
    crea = rec("CREA", sub("NAME", z("crea_a")) + sub("CNAM", z("gone_crea")) + npcs("gone_spell"))
    regn = rec("REGN", sub("NAME", z("regn_a")) + sub("SNAM", b"gone_sound".ljust(32, b"\0") + b"\x05")
               + sub("SNAM", b"good_sound".ljust(32, b"\0") + b"\x05") + sub("BNAM", z("gone_list")))
    door = rec("DOOR", sub("NAME", z("door_a")) + sub("SNAM", z("gone_sound")) + sub("ANAM", z("good_sound")))
    ligh = rec("LIGH", sub("NAME", z("ligh_a")) + sub("SNAM", z("gone_sound")))
    body = rec("BODY", sub("NAME", z("body_a")) + sub("FNAM", z("gone_race")) + sub("BYDT", bytes(4)))
    race = rec("RACE", sub("NAME", z("race_a")) + npcs("gone_spell"))
    bsgn = rec("BSGN", sub("NAME", z("bsgn_a")) + npcs("gone_spell"))
    sndg = rec("SNDG", sub("NAME", z("sndg_a")) + sub("CNAM", z("gone_crea")) + sub("SNAM", z("good_sound")))
    ours = rec("NPC_", sub("NAME", z("npc_ours")) + npcs("gone_spell"))
    plugins = write(df, [("Base.esm", base),
                         ("Mod.esp", [npc, crea, regn, door, ligh, body, race, bsgn, sndg]),
                         (m.CELL_WINNER_PATCH, [ours])])
    w = load(plugins)
    errors = sorted(i[4] for i in w.r.issues if i[0] == "ERROR" and i[1] == "Mod.esp")
    warns = [i[4] for i in w.r.issues if i[0] == "WARN" and "doesn't exist" in i[4]]
    assert "NPC_ 'npc_a': spell 'gone_spell' doesn't exist" in errors
    assert not any("Good_Spell" in e or "'trail '" in e or "'player'" in e or "Friend" in e for e in errors)
    assert not any("npc_ours" in i[4] for i in w.r.issues)            # our own patches are left out
    assert len(errors) == 13
    assert sorted(x.split(":")[0] for x in warns) == ["BODY 'body_a'", "NPC_ 'npc_a'", "NPC_ 'npc_a'", "SNDG 'sndg_a'"]
    assert w.dangling_report == 4
    recs, _data = multipatch(g, df, plugins, w)
    by_id = {m.cstr(m.first_sub(b, b"NAME")): list(m.iter_subs(b)) for _t, b in recs}
    a = by_id["npc_a"]
    names = [n for n, _d in a]
    assert "ANAM" not in names and "KNAM" not in names and "BNAM" in names
    assert "RNAM" in names and "CNAM" in names                        # class and race: reported only
    assert [m.cstr(d[:32]) for n, d in a if n == "NPCS"] == ["Good_Spell", "trail "]
    assert [m.cstr(d[14:46]) for n, d in a if n == "AI_F"] == ["player", "Friend"]
    assert "CNDT" not in names and "AI_A" not in names                # the package and its cell go together
    assert [n for n, _d in by_id["crea_a"]] == ["NAME"]
    assert [m.cstr(d[:32]) for n, d in by_id["regn_a"] if n == "SNAM"] == ["good_sound"]
    assert "BNAM" not in dict(by_id["regn_a"])
    assert dict(by_id["door_a"]).keys() == {"NAME", "ANAM"}
    assert dict(by_id["ligh_a"]).keys() == {"NAME"}
    assert "body_a" not in by_id and "sndg_a" not in by_id             # report-only records are not copied
    assert [n for n, _d in by_id["race_a"]] == ["NAME"] and [n for n, _d in by_id["bsgn_a"]] == ["NAME"]
    assert (df / "Mod.esp").read_bytes() == plugin(tmp_path / "again.esp", [("Base.esm", (df / "Base.esm").stat().st_size)],
                                                    [npc, crea, regn, door, ligh, body, race, bsgn, sndg])


def test_a_leveled_list_override_keeps_its_count_and_pairs(tmp_path):
    g, df = game(tmp_path)
    plugins = write(df, [("Base.esm", [rec("MISC", sub("NAME", z("a_thing")))]),
                         ("Mod.esp", [rec("LEVI", lev(["a_thing", "gone_one", "a_thing", "gone_two"]))])])
    w = load(plugins)
    recs, _data = multipatch(g, df, plugins, w)
    subs = [(n, d) for t, b in recs if t == "LEVI" for n, d in m.iter_subs(b)]
    assert [m.cstr(d) for n, d in subs if n == "INAM"] == ["a_thing", "a_thing"]
    assert struct.unpack("<I", dict(subs)["INDX"])[0] == 2
    assert [n for n, _d in subs if n in ("INAM", "INTV")] == ["INAM", "INTV", "INAM", "INTV"]


def cellrec(name, *refs, interior=True):
    return rec("CELL", sub("NAME", z(name)) + sub("DATA", struct.pack("<Iii", int(interior), 0, 0)) + b"".join(refs))


def ref(num, obj, *extra):
    return (sub("FRMR", struct.pack("<I", num)) + sub("NAME", z(obj)) + b"".join(extra)
            + sub("DATA", struct.pack("<6f", 0, 0, 0, 0, 0, 0)))


def test_placed_references_get_a_cell_override_in_the_multipatch(tmp_path):
    g, df = game(tmp_path)
    base = [rec("MISC", sub("NAME", z("a_thing"))), rec("NPC_", sub("NAME", z("an_owner"))),
            cellrec("Vault", ref(1, "a_thing", sub("ANAM", z("gone_owner")), sub("KNAM", z("gone_key"))),
                    ref(2, "gone_object"), ref(3, "a_thing", sub("ANAM", z("an_owner"))))]
    plugins = write(df, [("Base.esm", base), ("Mod.esp", [rec("MISC", sub("NAME", z("other")))])])
    before = (df / "Base.esm").read_bytes()
    w = load(plugins)
    errors = [i[4] for i in w.r.issues if i[0] == "ERROR" and i[1] == "Base.esm"]
    assert any("owner 'gone_owner' doesn't exist" in e for e in errors)
    assert any("key 'gone_key' doesn't exist" in e for e in errors)
    assert any("the Multipatch deletes the reference" in e for e in errors)
    recs, data = multipatch(g, df, plugins, w)
    assert m.plugin_masters(data) == ["Base.esm"]
    cells = [list(m.iter_subs(b)) for t, b in recs if t == "CELL"]
    assert len(cells) == 1
    subs = cells[0]
    frmrs = [struct.unpack("<I", d)[0] for n, d in subs if n == "FRMR"]
    assert frmrs == [(1 << 24) | 1, (1 << 24) | 2]                     # the master's references #1 and #2
    blocks = m.split_cell(b"".join(m.pack_sub(n, d) for n, d in subs))[1]
    first, second = (dict(b) for b in blocks)
    assert "ANAM" not in first and "KNAM" not in first and m.cstr(first["NAME"]) == "a_thing"
    assert "DELE" in second and m.cstr(second["NAME"]) == "gone_object"
    assert (df / "Base.esm").read_bytes() == before


def test_one_placed_reference_with_two_problems_gets_one_override_that_deletes_it(tmp_path):
    """Its object and its owner are both missing: one FRMR with DELE (not a live override and a delete for the
    same reference), both reasons kept, counted as one record."""
    g, df = game(tmp_path)
    base = [rec("MISC", sub("NAME", z("a_thing"))),
            cellrec("Vault", ref(1, "gone_object", sub("ANAM", z("gone_owner"))))]
    plugins = write(df, [("Base.esm", base), ("Mod.esp", [rec("MISC", sub("NAME", z("other")))])])
    w = load(plugins)
    assert m.dangling_summary(w)[1] == 1
    recs, _data = multipatch(g, df, plugins, w)
    subs = [list(m.iter_subs(b)) for t, b in recs if t == "CELL"][0]
    assert [struct.unpack("<I", d)[0] for n, d in subs if n == "FRMR"] == [(1 << 24) | 1]
    assert any(n == "DELE" for n, _d in subs)


def test_many_dangling_references_in_one_cell_split_it_once(tmp_path, monkeypatch):
    g, df = game(tmp_path)
    base = [rec("MISC", sub("NAME", z("a_thing"))),
            cellrec("Vault", *[ref(i, "a_thing", sub("ANAM", z("gone_owner"))) for i in range(1, 101)])]
    plugins = write(df, [("Base.esm", base), ("Mod.esp", [rec("MISC", sub("NAME", z("other")))])])
    w = load(plugins)
    import mwdialog_multipatch as MPT
    calls = []
    real = MPT.split_cell
    monkeypatch.setattr(MPT, "split_cell", lambda *a, **k: calls.append(1) or real(*a, **k))
    recs, _data = multipatch(g, df, plugins, w)
    subs = [list(m.iter_subs(b)) for t, b in recs if t == "CELL"][0]
    assert len([1 for n, _d in subs if n == "FRMR"]) == 100
    assert len(calls) == 1


def test_a_deleted_record_does_not_hide_a_live_one_of_the_same_id(tmp_path):
    """Audit D1: one mod deletes STAT foo, another defines MISC foo as a key: a door locked with foo keeps it."""
    g, df = game(tmp_path)
    base = [rec("STAT", sub("NAME", z("foo"))), rec("MISC", sub("NAME", z("a_thing"))),
            cellrec("Vault", ref(1, "a_thing", sub("KNAM", z("foo"))))]
    plugins = write(df, [("Base.esm", base), ("Key.esp", [rec("MISC", sub("NAME", z("foo")))]),
                         ("Del.esp", [rec("STAT", sub("NAME", z("foo")) + sub("DELE", bytes(4)))])])
    w = load(plugins)
    assert not [i for i in w.r.issues if "key 'foo' doesn't exist" in i[4]]


def test_an_interior_override_keeps_its_lighting_and_a_moved_reference_keeps_its_cell(tmp_path):
    """Audit D2, D5, D6: an interior whose fixes are all deletions keeps its whole header (AMBI, WHGT); removing
    an owner faction takes its rank with it and leaves a moved reference's destination cell (its MVRF CNAM)."""
    g, df = game(tmp_path)
    head = sub("NAME", z("Vault")) + sub("DATA", struct.pack("<Iii", 1, 0, 0)) + sub("AMBI", struct.pack("<IIIf", 1, 2, 3, 1.0)) \
        + sub("WHGT", struct.pack("<f", 5.0))
    base = [rec("MISC", sub("NAME", z("a_thing"))), rec("CELL", head + ref(1, "gone_object"))]
    moved = (sub("MVRF", struct.pack("<I", 2)) + sub("CNAM", z("Elsewhere")) + sub("FRMR", struct.pack("<I", 2))
             + sub("NAME", z("a_thing")) + sub("CNAM", z("gone_faction")) + sub("INDX", struct.pack("<I", 1))
             + sub("DATA", struct.pack("<6f", 0, 0, 0, 0, 0, 0)))
    base.append(rec("CELL", sub("NAME", z("Hall")) + sub("DATA", struct.pack("<Iii", 1, 0, 0)) + moved))
    plugins = write(df, [("Base.esm", base), ("Mod.esp", [rec("MISC", sub("NAME", z("other")))])])
    w = load(plugins)
    recs, _data = multipatch(g, df, plugins, w)
    cells = {m.cstr(m.first_sub(b, b"NAME")): list(m.iter_subs(b)) for t, b in recs if t == "CELL"}
    assert {"AMBI", "WHGT"} <= {n for n, _d in cells["Vault"]}
    hall = cells["Hall"]
    assert [m.cstr(d) for n, d in hall if n == "CNAM"] == ["Elsewhere"]
    assert "INDX" not in {n for n, _d in hall}


def test_the_full_report_keeps_an_apostrophe_in_an_id():
    import mwdialog_fullreport as FR
    assert FR.ID_RE.search("NPC_ 'x': item 'Ra'Virr' doesn't exist").group(1) == "Ra'Virr"
