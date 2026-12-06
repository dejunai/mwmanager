"""Voice add-ons for companions a later mod copied (mwdialog_voicecarry): the Multipatch puts a voice add-on's
lines back on responses a later plugin re-saved without them (a) and on a copied companion's responses with the
voiced text (b); Cell Fixes deletes the original placed beside its copy."""
import argparse
import struct
import types

from conftest import _load, m, plugin, rec, sub, z

VC = _load("mwdialog_voicecarry")

VOICE_SRC = ("Begin ArranVoScript\r\n; which line\r\nplayer->StopSound \"MCA_Arran_1\"\r\n"
             "if ( MCA_VoState == 1 )\r\nplayer->PlaySound3D \"MCA_Arran_1\"\r\n"
             "elseif ( MCA_VoState == 2 )\r\nplayer->PlaySound3D \"MCA_Arran_2\"\r\nendif\r\n"
             "set MCA_VoState to 0\r\nStopScript ArranVoScript\r\nEnd\r\n")
GREET = "We meet again, mortal."
STORY = "I was the guardian of the shrine at Ularradallaku, until Mehrunes Dagon bound me here."


def race(rid, name):
    return rec("RACE", sub("NAME", z(rid)) + sub("FNAM", z(name)))


def npc(oid, name, race_id, female=False):
    return rec("NPC_", sub("NAME", z(oid)) + sub("FNAM", z(name)) + sub("RNAM", z(race_id))
               + sub("CNAM", z("Warrior")) + sub("FLAG", struct.pack("<I", 0x18 | (1 if female else 0))))


def dial(topic, kind=0):
    return rec("DIAL", sub("NAME", z(topic)) + sub("DATA", bytes([kind])))


def info(iid, speaker, text, result=None, prev="", nxt="", race_id=None):
    body = (sub("INAM", z(iid)) + sub("PNAM", z(prev)) + sub("NNAM", z(nxt))
            + sub("DATA", struct.pack("<IIBBBB", 0, 0, 255, 255, 255, 0)))
    body += sub("ONAM", z(speaker)) if speaker else b""
    body += sub("RNAM", z(race_id)) if race_id else b""
    body += sub("NAME", text.encode("cp1252"))
    body += sub("BNAM", result.encode("cp1252")) if result is not None else b""
    return rec("INFO", body)


def script(name, text):
    return rec("SCPT", sub("SCHD", name.encode().ljust(32, b"\0") + bytes(20)) + sub("SCTX", text.encode()))


def glob(name):
    return rec("GLOB", sub("NAME", z(name)) + sub("FNAM", b"s") + sub("FLTV", struct.pack("<f", 0)))


def cell(name, grid, *refs):
    return rec("CELL", sub("NAME", z(name)) + sub("DATA", struct.pack("<Iii", 0, *grid)) + b"".join(refs))


def ref(index, oid, x):
    return (sub("FRMR", struct.pack("<I", index)) + sub("NAME", z(oid))
            + sub("DATA", struct.pack("<6f", x, -96000.0, 2000.0, 0.0, 0.0, 0.0)))


def voiced(n):
    return f"set MCA_VoState to {n}\r\nStartScript ArranVoScript"


def files(ff_greet=GREET + "!", ff_story=STORY, ff_race="Dremora", ff_masters_mca=False, ff_takes_over=True):
    mca = [race("MCA Dremora", "Dremora"), npc("_MCA_companion_arran", "Arran", "MCA Dremora"),
           dial("Greeting 1", 2), info("100", "_MCA_companion_arran", GREET),
           dial("Background"), info("200", "_MCA_companion_arran", STORY, "choice \"Go on.\" 1"),
           cell("Bal Fell", (9, -12), ref(1, "_MCA_companion_arran", 76000.0))]
    vo = [glob("MCA_VoState"), script("ArranVoScript", VOICE_SRC),
          dial("Greeting 1", 2), info("100", "_MCA_companion_arran", GREET, voiced(1)),
          dial("Background"), info("200", "_MCA_companion_arran", STORY, voiced(2) + "\r\nchoice \"Go on.\" 1")]
    ff = [race("aa_r_Dremora", ff_race), npc("aa_comp_arran", "Arran", "aa_r_Dremora"),
          dial("Greeting 1", 2)]
    if ff_takes_over:
        ff.append(info("100", "aa_comp_arran", ff_greet, "Goodbye", prev="99", nxt="101"))
    ff += [dial("Background"), info("900", "aa_comp_arran", ff_story, "Journal aa_ff_arran 10"),
           info("901", "aa_comp_arran", "Something else entirely, said by Arran.", ""),
           cell("Bal Fell", (9, -12), ref(1, "aa_comp_arran", 73800.0))]
    return [("Morrowind.esm", [], [race("Dark Elf", "Dark Elf")]),
            ("MCA.esm", [("Morrowind.esm", 0)], mca),
            ("MCA_voiceovers.ESP", [("Morrowind.esm", 0), ("MCA.esm", 0)], vo),
            ("FF.esm", [("Morrowind.esm", 0)] + ([("MCA.esm", 0)] if ff_masters_mca else []), ff)]


def write(tmp_path, fs):
    data = tmp_path / "Data Files"
    data.mkdir(exist_ok=True)
    out = []
    for name, masters, records in fs:
        plugin(data / name, masters, records)
        out.append((name, str(data / name)))
    return data, out


def subs_of(raw):
    return {n: d for n, d in m.iter_subs(raw[16:])}


def by_id(vc):
    return {m.cstr(subs_of(raw)["INAM"]): raw for _d, raw in vc.entries}


# ---- what a voice script and a voice line are

def test_a_voice_script_only_plays_sounds_and_stops_itself():
    assert VC.is_voice_script(VOICE_SRC)
    assert not VC.is_voice_script(VOICE_SRC.replace("set MCA_VoState to 0", "player->AddItem gold_001 100"))
    assert not VC.is_voice_script("Begin x\r\nset a to 1\r\nStopScript x\r\nEnd")        # plays nothing
    assert not VC.is_voice_script(VOICE_SRC.replace("StopScript ArranVoScript\r\n", ""))   # runs every frame


def test_voice_lines_are_the_start_and_the_globals_it_reads():
    scripts = {"arranvoscript": VOICE_SRC.lower()}
    got = VC.voice_lines("set MCA_VoState to 3 ; the line\r\nset other to 1\r\nStartScript, \"ArranVoScript\""
                         "\r\nGoodbye", scripts, {"mca_vostate", "other"})
    assert got == ["set MCA_VoState to 3", "StartScript, \"ArranVoScript\""]
    assert VC.voice_lines("set MCA_VoState to 3\r\nStartScript other_script", scripts, {"mca_vostate"}) == []


# ---- the Multipatch: carry_voices

def test_same_id_resave_gets_the_voice_lines_back_and_keeps_the_rest(tmp_path):
    _data, plugins = write(tmp_path, files())
    vc = VC.carry_voices(plugins)
    raw = by_id(vc)["100"]
    s = subs_of(raw)
    assert m.cstr(s["ONAM"]) == "aa_comp_arran" and s["NAME"].decode() == GREET + "!"
    assert s["BNAM"].decode() == voiced(1) + "\r\nGoodbye"
    assert m.cstr(s["PNAM"]) == "99" and m.cstr(s["NNAM"]) == "101"     # the winner's place in the topic
    assert vc.same_id == 1


def test_a_copys_own_response_with_the_voiced_text_gets_the_lines(tmp_path):
    _data, plugins = write(tmp_path, files())
    vc = VC.carry_voices(plugins)
    got = by_id(vc)
    assert subs_of(got["900"])["BNAM"].decode() == voiced(2) + "\r\nJournal aa_ff_arran 10"
    assert "901" not in got and "200" not in got     # another line; the original's own response is still voiced
    assert vc.copied == 1 and vc.unmatched == []
    dials = {m.cstr(subs_of(d)["NAME"]) for d, _r in vc.entries}
    assert dials == {"Greeting 1", "Background"}


def test_a_near_text_matches_but_a_rewrite_does_not(tmp_path):
    _data, plugins = write(tmp_path, files(ff_story=STORY.replace("until", "till")))
    assert VC.carry_voices(plugins).copied == 1
    _data, plugins = write(tmp_path, files(ff_story="Arran tells a wholly different story here."))
    vc = VC.carry_voices(plugins)
    assert vc.copied == 0 and [u[1] for u in vc.unmatched] == ["200"]


def test_a_rewritten_same_id_response_is_left(tmp_path):
    _data, plugins = write(tmp_path, files(ff_greet="Begone. I have nothing to say to the likes of you today."))
    vc = VC.carry_voices(plugins)
    assert vc.same_id == 0 and any(u[1] == "100" and "changed the text" in u[3] for u in vc.unmatched)


def test_no_copy_without_the_same_race_name(tmp_path):
    _data, plugins = write(tmp_path, files(ff_race="Xivilai"))
    vc = VC.carry_voices(plugins)
    assert vc.same_id == 0 and vc.copied == 0          # aa_comp_arran is someone else now


def test_no_voice_rule(tmp_path):
    _data, plugins = write(tmp_path, files())
    vc = VC.carry_voices(plugins, VC.parse_rules("no-voice = aa_comp_arran ; not this one\n"))
    assert vc.entries == []


def test_nothing_without_a_voice_add_on(tmp_path):
    _data, plugins = write(tmp_path, [f for f in files() if f[0] != "MCA_voiceovers.ESP"])
    assert VC.carry_voices(plugins).entries == []


def test_the_multipatch_writes_them(tmp_path, monkeypatch):
    data, plugins = write(tmp_path, files())
    got = {}
    monkeypatch.setattr(m, "write_patch", lambda path, entries, *a, extra=(), **k: got.setdefault("e", list(entries)))
    monkeypatch.setattr(m, "next_free_date", lambda *a, **k: None)
    monkeypatch.setattr(m, "read_load_order", lambda *a, **k: [])
    monkeypatch.setattr(m, "merged_objects", lambda *a, **k: ([], []))
    args = argparse.Namespace(dry_run=False, data_dir=str(data), fix_log=str(tmp_path / "log.txt"),
                              no_merge_objects=True, ini=None)
    m.run_multipatch(args, plugins, m.World(m.Report()))
    assert {m.cstr(subs_of(r)["INAM"]) for _d, r in got["e"]} == {"100", "900"}
    assert "voice lines put back" in (tmp_path / "log.txt").read_text(encoding="utf-8")
    args.no_voice_carry = True
    got.clear()
    m.run_multipatch(args, plugins, m.World(m.Report()))
    assert not got.get("e")                            # nothing to write: not even created


# ---- Cell Fixes: the original beside its copy

def _placed(tmp_path, **kw):
    data, plugins = write(tmp_path, files(**kw))
    order = [n for n, _p in plugins]
    (tmp_path / "Morrowind.ini").write_text("[Game Files]\n" + "".join(f"GameFile{i}={n}\n" for i, n in enumerate(order)))
    m.write_load_order(str(tmp_path), order, "test")
    return data, plugins, types.SimpleNamespace(data_dir=str(data), dry_run=False, ini=str(tmp_path / "Morrowind.ini"),
                                                fix_log="fix.log", fix=False)


def _deleted(data):
    out = data / m.CELL_WINNER_PATCH
    if not out.exists():
        return set()
    raw = out.read_bytes()
    masters = m.plugin_masters(raw)
    gone = set()
    for _o, tag, _f, body in m.iter_records(raw):
        if tag == "CELL":
            for blk in m.split_cell(body)[1] + m.split_cell(body)[3]:
                v = struct.unpack_from("<I", blk[0][1])[0]
                if any(s == "DELE" for s, _d in blk):
                    gone.add((masters[(v >> 24) - 1], v & 0xFFFFFF, m.cstr(dict(blk)["NAME"])))
    return gone


def test_the_original_beside_its_copy_is_deleted(tmp_path):
    data, plugins, args = _placed(tmp_path)
    m.fix_cell_winners(args, plugins)
    assert _deleted(data) == {("MCA.esm", 1, "_MCA_companion_arran")}


def test_left_when_the_copy_is_the_mods_own_second_version(tmp_path):
    data, plugins, args = _placed(tmp_path, ff_masters_mca=True)    # built on MCA: a quest's clone, say
    m.fix_cell_winners(args, plugins)
    assert _deleted(data) == set()


def test_left_when_the_copy_took_over_none_of_its_responses(tmp_path):
    index = VC.CopyIndex().read(write(tmp_path, files(ff_takes_over=False))[1])
    refs = {("mca.esm", 1): (("e", 9, -12), "_mca_companion_arran"), ("ff.esm", 1): (("e", 9, -12), "aa_comp_arran")}
    assert VC.placed_copies(index, refs) == []
    index = VC.CopyIndex().read(write(tmp_path, files())[1])
    assert [r[2] for r in VC.placed_copies(index, refs)] == ["_mca_companion_arran"]
    assert VC.placed_copies(index, refs, VC.parse_rules("keep = _MCA_companion_arran")) == []
    other = dict(refs)
    other[("ff.esm", 1)] = (("e", 8, -12), "aa_comp_arran")                # not in the same cell
    assert VC.placed_copies(index, other) == []


def test_no_copy_dedupe_flag(tmp_path):
    data, plugins, args = _placed(tmp_path)
    args.no_copy_dedupe = True
    m.fix_cell_winners(args, plugins)
    assert _deleted(data) == set()