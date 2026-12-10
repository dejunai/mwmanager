"""--update-saves and a running global script's RNAM: the reference it is attached to is keyed by plugin position
like a cell's FRMR, so it must follow its plugin when the load order changes (it didn't: the game then warned
"Unable to locate reference for global script"). The forms: 4 bytes (position << 24 | number), 8 bytes
(position, number), and ffffffff for a script with no reference."""
import os
import struct

from conftest import plugin, rec, sub, tes3, z, _load

MS = _load("mwdialog_saves")
T = MS.T

SENTINEL = b"\xff\xff\xff\xff"


def schd(name):
    return name.encode().ljust(32, b"\0") + struct.pack("<5I", 0, 0, 0, 0, 0)


def scpt(name):
    return rec("SCPT", sub("SCHD", schd(name)))


def cell(name, refs):
    """A cell whose references the plugin defines itself: FRMR with plugin index 0."""
    return rec("CELL", sub("NAME", z(name)) + sub("DATA", struct.pack("<3I", 1, 0, 0))
               + b"".join(sub("FRMR", struct.pack("<I", r)) + sub("NAME", z("thing")) for r in refs))


def running(name, rnam=None):
    body = sub("SCHD", schd(name)) + sub("SLCS", struct.pack("<3I", 0, 0, 0))
    return rec("SCPT", body + (sub("RNAM", rnam) if rnam is not None else b""))


def narrow(pos, ref):
    return struct.pack("<I", (pos << 24) | ref)


def wide(pos, ref):
    return struct.pack("<II", pos, ref)


SCRIPTS = ("s_narrow", "s_wide", "s_gone", "s_none", "s_noref", "s_game", "s_stale", "s_past", "s_wide_gone")


def game(tmp_path):
    df = tmp_path / "Data Files"
    (tmp_path / "Saves").mkdir(parents=True)
    df.mkdir()
    plugin(df / "Base.esm", [], [scpt(n) for n in SCRIPTS] + [cell("Base cell", [5, 6])])
    plugin(df / "A.esp", [("Base.esm", 1)], [cell("A cell", [3])])
    plugin(df / "B.esp", [("Base.esm", 1)], [cell("B cell", [4])])
    return df


def order(df, names=("Base.esm", "B.esp", "A.esp")):
    return [(n, str(df / n)) for n in names]


def make_save(path, masters, scripts):
    path.write_bytes(tes3(masters) + b"".join(scripts))
    return path


def saved_masters(df):
    size = lambda n: (df / n).stat().st_size
    # the save was made with Base, A, Old (since removed), B
    return [("Base.esm", size("Base.esm")), ("A.esp", size("A.esp")), ("Old.esp", 7), ("B.esp", size("B.esp"))]


def saved_scripts():
    return [running("s_narrow", narrow(4, 4)),          # B.esp's reference 4
            running("s_wide", wide(2, 3)),               # A.esp's reference 3, written the wide way
            running("s_gone", wide(3, 9)),               # Old.esp is gone
            running("s_none", SENTINEL),                 # no reference
            running("s_noref"),                          # no RNAM at all
            running("s_game", narrow(0, 77)),            # a reference made in the game
            running("s_stale", narrow(1, 999)),          # Base.esm doesn't define 999
            running("s_past", wide(9, 1)),               # a position the plugin list doesn't have
            running("s_wide_gone", narrow(3, 1))]


def rnams(path):
    out = {}
    with open(path, "rb") as f:
        data = f.read()
    for off, tag, _fl, body in T.iter_records(data):
        if tag == "SCPT":
            d = dict(T.iter_subs(body, off))
            out[T.cstr(d["SCHD"][:32])] = d.get("RNAM")
    return out


def state(df, save_path, names=("Base.esm", "B.esp", "A.esp")):
    s = MS.read_save(str(save_path))
    return s, MS.current_state(order(df, names), str(df), str(df.parent), set(s["scripts"]))


def test_rnam_key_forms():
    assert MS.rnam_key(narrow(5, 9)) == (5, 9) and MS.rnam_key(wide(700, 9)) == (700, 9)
    assert MS.rnam_key(SENTINEL) is None and MS.rnam_key(b"") is None and MS.rnam_key(b"\0" * 6) is None
    assert MS.rnam_key(wide(0xFFFFFFFF, 0xFFFFFFFF)) is None
    assert MS.rnam_key(narrow(0, 77)) == (0, 77)


def test_remap_rnam_follows_position_and_keeps_the_form_real_saves_use():
    subs = [("SCHD", b"x"), ("RNAM", wide(2, 3)), ("SLCS", b"y")]
    new, what = MS.remap_rnam(subs, [0, 1, 300], 2)
    assert what == "moved" and new == [("SCHD", b"x"), ("RNAM", wide(300, 3)), ("SLCS", b"y")]   # past 255: wide
    new, what = MS.remap_rnam(subs, [0, 1, 7], 2)
    assert what == "moved" and dict(new)["RNAM"] == narrow(7, 3)                                  # up to 255: 4 bytes
    assert MS.remap_rnam(subs, [0, 1, 2], 2) == (subs, None)                                      # same place: untouched
    new, what = MS.remap_rnam(subs, [0, 1, None], 2)
    assert what == "dropped" and new == [("SCHD", b"x"), ("SLCS", b"y")]
    for rn in (SENTINEL, narrow(0, 5), wide(9, 1)):                                              # none, made in game, past the list
        keep = [("RNAM", rn)]
        assert MS.remap_rnam(keep, [0, 5, 6], 2) == (keep, None)
    assert MS.remap_rnam([("SCHD", b"x")], [0, 1], 1) == ([("SCHD", b"x")], None)


def test_read_save_records_each_running_scripts_reference(tmp_path):
    df = game(tmp_path)
    p = make_save(tmp_path / "Saves" / "a.ess", saved_masters(df), saved_scripts())
    s = MS.read_save(str(p))
    assert s["rnams"] == {"s_narrow": (4, 4), "s_wide": (2, 3), "s_gone": (3, 9), "s_game": (0, 77),
                          "s_stale": (1, 999), "s_past": (9, 1), "s_wide_gone": (3, 1)}


def test_assess_flags_references_of_gone_plugins_and_references_that_are_not_there(tmp_path):
    df = game(tmp_path)
    p = make_save(tmp_path / "Saves" / "a.ess", saved_masters(df), saved_scripts())
    s, cur = state(df, p)
    a = MS.assess(s, cur)
    assert a["rnam_gone"] == [("s_gone", "Old.esp"), ("s_wide_gone", "Old.esp")]
    assert a["rnam_stale"] == [("s_past", "position 9 is past the 4 plugins listed"),
                               ("s_stale", "Base.esm has no reference 999")]
    assert MS.fixable(a)
    # the right references are not flagged: B.esp defines 4, A.esp defines 3
    assert "s_narrow" not in dict(a["rnam_stale"]) and "s_wide" not in dict(a["rnam_stale"])


def test_a_stale_reference_alone_is_reported_but_not_a_repair(tmp_path, capsys):
    df = game(tmp_path)
    names = ("Base.esm", "A.esp")
    p = make_save(tmp_path / "Saves" / "a.ess", [("Base.esm", (df / "Base.esm").stat().st_size),
                                                 ("A.esp", (df / "A.esp").stat().st_size)],
                  [running("s_stale", narrow(2, 99))])
    s, cur = state(df, p, names)
    a = MS.assess(s, cur)
    assert a["rnam_stale"] == [("s_stale", "A.esp has no reference 99")] and a["rnam_gone"] == []
    assert not MS.fixable(a)
    MS.report(str(p), a)
    out = capsys.readouterr().out
    assert "Unable to locate reference for global script" in out and "s_stale (A.esp has no reference 99)" in out
    assert "Nothing to repair" not in out


def test_repair_renumbers_drops_and_leaves_the_rest(tmp_path):
    df = game(tmp_path)
    p = make_save(tmp_path / "Saves" / "a.ess", saved_masters(df), saved_scripts())
    s, cur = state(df, p)
    new, did, _dropped = MS.repair(p.read_bytes(), cur, MS.assess(s, cur))
    out = tmp_path / "Saves" / "b.ess"
    out.write_bytes(new)
    r = rnams(out)
    # load order now: Base 1, B 2, A 3
    assert r["s_narrow"] == narrow(2, 4)            # B.esp moved 4 -> 2
    assert r["s_wide"] == narrow(3, 3)              # A.esp moved 2 -> 3; the position fits 4 bytes
    assert r["s_gone"] is None and r["s_wide_gone"] is None     # Old.esp isn't loaded: no RNAM
    assert r["s_none"] == SENTINEL                   # untouched
    assert r["s_noref"] is None
    assert r["s_game"] == narrow(0, 77)
    assert r["s_stale"] == narrow(1, 999) and r["s_past"] == wide(9, 1)
    assert did["rnam"] == 2 and did["gone_rnam"] == 2
    # the references now resolve: the plugin at each position defines the number
    s2 = MS.read_save(str(out))
    assert [n for n, _s in s2["masters"]] == ["Base.esm", "B.esp", "A.esp"]
    assert s2["rnams"]["s_narrow"] == (2, 4) and s2["rnams"]["s_wide"] == (3, 3)
    a2 = MS.assess(s2, state(df, out)[1])
    assert a2["rnam_gone"] == [] and [x for x, _w in a2["rnam_stale"]] == ["s_past", "s_stale"]
    # a second run changes nothing
    again, did2, _d = MS.repair(new, state(df, out)[1], a2)
    assert again == new and not did2["rnam"] and not did2["gone_rnam"]


def test_update_saves_reports_and_repairs_the_reference(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(MS, "game_running", lambda: False)
    df = game(tmp_path)
    p = make_save(tmp_path / "Saves" / "a.ess", saved_masters(df), saved_scripts())
    assert MS.update_saves(order(df), str(df), str(tmp_path), 15) == 0
    out = capsys.readouterr().out
    assert "2 running script(s) kept on their reference" in out
    assert "2 running script(s) cut from a gone plugin's reference" in out
    assert "attached to a reference of a plugin that isn't loaded" in out and "s_gone (Old.esp)" in out
    assert "attached to a reference that isn't there" in out
    assert rnams(p)["s_narrow"] == narrow(2, 4)
