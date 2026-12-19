"""--redundant: a plugin that adds only records nothing else uses (usually a patch for a mod that isn't installed,
like a tes3cmd "- Script Fix" with no masters) is found, explained and turned off like an exact duplicate.
Everything else (a record someone uses, an override, a type whose uses aren't followed, a master, this tool's own
plugins) is never an orphan. Temporary folders only."""
import os
import struct

from conftest import fold, lev, m, misc, rec, sub, z
from test_redundant import BASE, MW, find, game, order, run
from test_redundant_prompt_detail import console


def scpt(name, text=None):
    text = text or f"Begin {name}\nEnd {name}\n"
    return rec("SCPT", sub("SCHD", name.encode().ljust(32, b"\0") + b"\0" * 20) + sub("SCTX", text.encode()))


def glob(name):
    return rec("GLOB", sub("NAME", z(name)) + sub("FNAM", b"s") + sub("FLTV", struct.pack("<f", 0)))


def cont(name, scri=None, items=()):
    body = sub("NAME", z(name)) + sub("MODL", z("c.nif")) + sub("FNAM", z("Box")) + sub("CNDT", struct.pack("<f", 1)) \
        + sub("FLAG", struct.pack("<I", 8))
    if scri:
        body += sub("SCRI", z(scri))
    for it in items:
        body += sub("NPCO", struct.pack("<i", 1) + it.encode().ljust(32, b"\0"))
    return rec("CONT", body)


def npc(name, scri=None):
    return rec("NPC_", sub("NAME", z(name)) + sub("FNAM", z("Bob")) + (sub("SCRI", z(scri)) if scri else b""))


def cell(name, refs=()):
    body = sub("NAME", z(name)) + sub("DATA", struct.pack("<Iii", 1, 0, 0))
    for i, r in enumerate(refs, 1):
        body += sub("FRMR", struct.pack("<I", i)) + sub("NAME", z(r)) + sub("DATA", b"\0" * 24)
    return rec("CELL", body)


def dial(name):
    return rec("DIAL", sub("NAME", z(name)) + sub("DATA", b"\0"))


def info(inam, who=None, where=None):
    """An INFO: ONAM is the actor who says it, ANAM the cell it is said in."""
    return rec("INFO", sub("INAM", z(inam)) + sub("PNAM", z("")) + sub("NNAM", z("")) + sub("DATA", b"\0" * 12)
               + (sub("ONAM", z(who)) if who else b"") + (sub("ANAM", z(where)) if where else b"")
               + sub("NAME", z("hello")))


def body_part(name):
    return rec("BODY", sub("NAME", z(name)) + sub("MODL", z("b.nif")) + sub("FNAM", z("x")) + sub("BYDT", b"\0" * 4))


NAMES = ["Morrowind.esm", "Mod.esp", "Orph.esp"]
def summary_lines(out):
    """The 'N mod(s) disabled as unneeded' lines in the output (the output is folded, so no line anchors)."""
    import re
    return [f"{n} mod{'' if n == '1' else 's'} disabled as unneeded"
            for n in re.findall(r"(\d+) mods? disabled as unneeded", out)]


ANCHOR = ("Mod.esp", [cell("Home", ["x"]), misc("x", 5)], MW, "")     # a cell: never an orphan itself


def orphans(tmp_path, spec, names=None, **kw):
    df, _p = game(tmp_path, spec)
    r = find(df, names or [s[0] for s in spec], **kw)
    return [e["plugin"] for e in r["orphan"]], r


def test_unreferenced_script_is_an_orphan_and_a_user_makes_it_live(tmp_path):
    """The "Clean_Mines & Caverns - Script Fix" case: a script nothing attaches or starts. An NPC, a container, or
    another script naming it makes it used."""
    spec = [BASE, ANCHOR, ("Orph.esp", [scpt("darkdwemerarmor")], [], "")]
    got, r = orphans(tmp_path, spec)
    assert got == ["orph.esp"]
    e = r["orphan"][0]
    assert (e["confidence"], e["keep"], e["records"], e["itm"], e["orphans"]) == \
        ("high", "", 1, 0, [("SCPT", "darkdwemerarmor")])
    for user in (npc("guy", scri="DarkDwemerArmor"), cont("box", scri="darkdwemerarmor"),
                 scpt("starter", "Begin starter\nStartScript, darkdwemerarmor\nEnd starter\n")):
        spec[1] = ("Mod.esp", [user, cell("Home", ["guy"]), rec("SSCR", sub("DATA", b"1") + sub("NAME", z("starter")))],
                   MW, "")
        sub_path = tmp_path / ("t%d" % id(user))
        sub_path.mkdir()
        assert orphans(sub_path, spec)[0] == []


def test_global_used_in_script_text_or_a_dialogue_condition_is_live(tmp_path):
    spec = [BASE, ANCHOR, ("Orph.esp", [glob("enablehunger")], [], "")]
    assert orphans(tmp_path, spec)[0] == ["orph.esp"]
    live = tmp_path / "live"
    live.mkdir()
    spec[1] = ("Mod.esp", [scpt("s", "Begin s\nif ( enablehunger == 1 )\nendif\nEnd s\n"),
                           rec("SSCR", sub("DATA", b"1") + sub("NAME", z("s")))], MW, "")
    assert orphans(live, spec)[0] == []


def test_topic_with_no_dialogue_is_an_orphan_but_one_with_a_line_is_not(tmp_path):
    spec = [BASE, ANCHOR, ("Orph.esp", [dial("benefaction")], [], "")]
    assert orphans(tmp_path, spec)[0] == ["orph.esp"]
    other = tmp_path / "other"
    other.mkdir()
    spec[1] = ("Mod.esp", [dial("benefaction"), info("1")], MW, "")
    spec[2] = ("Orph.esp", [dial("benefaction")], [], "")   # same topic: identical (ITM), nothing new at all
    assert orphans(other, spec)[0] == []
    own = tmp_path / "own"
    own.mkdir()
    spec[1] = ANCHOR
    spec[2] = ("Orph.esp", [dial("benefaction"), info("7")], [], "")   # a line with no speaker named could be said
    assert orphans(own, spec)[0] == []


def test_line_for_a_speaker_nobody_defines_is_an_orphan(tmp_path):
    spec = [("Morrowind.esm", [misc("a", 1), dial("greeting 1")], [], ""),
            ("Mod.esp", [npc("realguy"), cell("Home", ["realguy"])], MW, ""),
            ("Orph.esp", [dial("greeting 1"), info("9", "ghostguy")], MW, "")]
    got, r = orphans(tmp_path, spec)
    assert got == ["orph.esp"]
    assert (r["orphan"][0]["itm"], r["orphan"][0]["orphans"]) == (1, [("INFO", "9")])
    live = tmp_path / "live"
    live.mkdir()
    spec[2] = ("Orph.esp", [dial("greeting 1"), info("9", "RealGuy")], MW, "")
    assert orphans(live, spec)[0] == []


def test_object_placed_listed_or_carried_is_used(tmp_path):
    """Placed in a cell, in a leveled list, in a container, or on an NPC's body: used. Otherwise an orphan."""
    base = [BASE, ANCHOR, ("Orph.esp", [misc("orphthing", 3)], [], "")]
    assert orphans(tmp_path, base)[0] == ["orph.esp"]
    users = {"cell": cell("Somewhere", ["OrphThing"]), "list": rec("LEVI", lev(["orphthing"], b"lst")),
             "box": cont("bx", items=["orphthing"])}
    for what, user in users.items():
        d = tmp_path / what
        d.mkdir()
        spec = list(base)
        spec[1] = ("Mod.esp", [user, cell("Home", ["x"])], MW, "")
        assert "orph.esp" not in orphans(d, spec)[0], what


def test_chain_of_unused_records_in_one_plugin_is_still_an_orphan(tmp_path):
    """The script is named only by an NPC that nothing places: both are unused. Placing the NPC makes both live."""
    spec = [BASE, ANCHOR,
            ("Orph.esp", [scpt("tmscript"), npc("tmnpc", scri="tmscript")], [], "")]
    got, r = orphans(tmp_path, spec)
    assert got == ["orph.esp"] and len(r["orphan"][0]["orphans"]) == 2
    live = tmp_path / "live"
    live.mkdir()
    spec[1] = ("Mod.esp", [cell("Somewhere", ["tmnpc"])], MW, "")
    assert orphans(live, spec)[0] == []


def test_a_real_change_to_something_else_is_never_an_orphan(tmp_path):
    spec = [BASE, ANCHOR,
            ("Orph.esp", [misc("orphthing", 3), misc("a", 99)], MW, "")]      # it also changes Morrowind.esm's "a"
    assert orphans(tmp_path, spec)[0] == []


def test_itm_records_next_to_unused_new_ones_still_count(tmp_path):
    spec = [BASE, ANCHOR,
            ("Orph.esp", [misc("a", 1), misc("orphthing", 3)], MW, "")]        # "a" is identical to the master's
    got, r = orphans(tmp_path, spec)
    assert got == ["orph.esp"] and r["orphan"][0]["itm"] == 1 and r["orphan"][0]["orphans"] == [("MISC", "orphthing")]


def test_types_whose_uses_are_not_followed_are_never_orphans(tmp_path):
    """Body parts, cells and the like are used through races, travel, regions...: not judged here."""
    for what, rec_ in (("body", body_part("bp_one")), ("cell", cell("Lonely Place"))):
        d = tmp_path / what
        d.mkdir()
        spec = [BASE, ANCHOR, ("Orph.esp", [rec_], [], "")]
        assert orphans(d, spec)[0] == [], what


def test_a_master_is_never_an_orphan_candidate(tmp_path):
    spec = [BASE, ANCHOR, ("Orph.esm", [scpt("unusedscript")], [], "")]
    got, r = orphans(tmp_path, spec)
    assert got == []
    assert not any(e["plugin"].endswith(".esm") for e in r["orphan"])


def test_our_own_patches_are_never_candidates_and_never_count_as_users(tmp_path):
    """The Multipatch lists and places things (its job): a record only it names is still unused. And an unused
    script in one of our plugins is not reported at all."""
    mp = m.OUR_PATCHES[2]
    spec = [BASE, ANCHOR, ("Orph.esp", [misc("orphthing", 3)], [], ""),
            (mp, [cell("Somewhere", ["orphthing"]), scpt("ourscript")], MW, "")]
    got, _r = orphans(tmp_path, spec)
    assert got == ["orph.esp"]                        # not "mwdialog_check multipatch.esp", and its cell doesn't use it
    named = tmp_path / "named"
    named.mkdir()
    spec2 = [BASE, ANCHOR, ("Merged.esp", [scpt("aa")], [], "")]
    assert orphans(named, spec2, no_candidates={"merged.esp"})[0] == []       # a plugin the caller knows is its own


def test_lua_named_and_needed_plugins_are_never_orphans(tmp_path):
    spec = [BASE, ANCHOR, ("Orph.esp", [scpt("s")], [], ""),
            ("Child.esp", [misc("q", 1)], MW + [("Orph.esp", 0)], "")]
    assert "orph.esp" not in orphans(tmp_path, spec, lua={"orph.esp"})[0]
    d = tmp_path / "needed"
    d.mkdir()
    assert "orph.esp" not in orphans(d, spec)[0]      # Child.esp needs it as a master


def test_a_keep_it_answer_is_remembered(tmp_path):
    spec = [BASE, ANCHOR, ("Orph.esp", [scpt("s")], [], "")]
    df, _p = game(tmp_path, spec)
    r = find(df, NAMES, keep_both={frozenset(("orph.esp", m.ORPHAN_PARTNER))})
    assert r["orphan"] == []


def test_the_explanation_names_unused_records_and_the_patch_hint(tmp_path, capsys, monkeypatch):
    spec = [BASE, ANCHOR,
            ("Wanderers of Solstheim - Script Fix.esp", [scpt("wsfscript"), glob("wsfglob")], [], "")]
    game(tmp_path, spec)
    monkeypatch.setattr("sys.stdin.isatty", lambda: False, raising=False)
    run(tmp_path, "--redundant", "--no-interactive")
    out = fold(capsys.readouterr().out)
    assert "Adding only records nothing else uses (1)" in out
    assert "[high] Wanderers of Solstheim - Script Fix.esp -> turn off (it adds only records nothing else uses)" in out
    assert "why: 2 of its 2 records are new and nothing in the active plugins uses them (SCPT 1, GLOB 1; e.g." in out
    assert "wsfscript" in out and "wsfglob" in out
    assert "Looks like a patch for 'Wanderers of Solstheim', which isn't installed" in out
    assert "Taking it out changes no record's winner and loses nothing that is used." in out
    assert order(tmp_path).count("Wanderers of Solstheim - Script Fix.esp") == 0       # disabled in every mode
    assert summary_lines(out) == ["1 mod disabled as unneeded"]


def test_the_hint_notes_when_a_plugin_of_that_name_is_active(tmp_path, capsys, monkeypatch):
    spec = [BASE, ("Wanderers of Solstheim.esp", [misc("x", 5), cell("Home", ["x"])], MW, ""),
            ("Wanderers of Solstheim - Script Fix.esp", [scpt("wsfscript")], [], "")]
    game(tmp_path, spec)
    monkeypatch.setattr("sys.stdin.isatty", lambda: False, raising=False)
    run(tmp_path, "--redundant", "--no-interactive")
    out = fold(capsys.readouterr().out)
    assert "Its name says it patches 'Wanderers of Solstheim'; Wanderers of Solstheim.esp is active, but nothing uses" in out
    assert "which isn't installed" not in out


def test_redundant_auto_turns_an_orphan_off_and_undo_puts_it_back(tmp_path, capsys, monkeypatch):
    spec = [BASE, ANCHOR, ("Orph - Script Fix.esp", [scpt("s")], [], "")]
    game(tmp_path, spec)
    monkeypatch.setattr("sys.stdin.isatty", lambda: False, raising=False)
    run(tmp_path, "--redundant-auto")
    assert order(tmp_path) == ["Morrowind.esm", "Mod.esp"]
    text = open(m.MP.state_path(str(tmp_path), m.REDUNDANT_RECORD), encoding="utf-8").read()
    assert "off\tOrph - Script Fix.esp\t\t" in text and "adds only records nothing else uses" in text
    # the kept-plugin-is-gone release must not bring it back: there is no kept plugin
    run(tmp_path, "--redundant", "--no-interactive")
    assert "Orph - Script Fix.esp" not in order(tmp_path)
    run(tmp_path, "--redundant-undo")
    assert "Orph - Script Fix.esp" in order(tmp_path)


def test_an_interactive_run_does_not_ask_about_an_orphan_and_disables_it(tmp_path, monkeypatch, capsys):
    spec = [BASE, ANCHOR, ("Orph.esp", [scpt("s")], [], "")]
    game(tmp_path, spec)
    asked = console(monkeypatch, [], capsys)
    run(tmp_path, "--redundant")
    assert not [p for p, _b in asked if "turn it off" in p]                  # listed, never asked
    out = fold(capsys.readouterr().out)
    assert "[high] Orph.esp -> turn off (it adds only records nothing else uses)" in out
    assert "Orph.esp" not in order(tmp_path)
    assert summary_lines(out) == ["1 mod disabled as unneeded"]
    run(tmp_path, "--redundant-undo")
    assert "Orph.esp" in order(tmp_path)


def test_a_remembered_keep_choice_still_wins(tmp_path, monkeypatch, capsys):
    spec = [BASE, ANCHOR, ("Orph.esp", [scpt("s")], [], "")]
    game(tmp_path, spec)
    rec = m.MP.state_path(str(tmp_path), m.REDUNDANT_RECORD)
    os.makedirs(os.path.dirname(rec), exist_ok=True)
    with open(rec, "w", encoding="utf-8") as f:
        f.write(f"both\tOrph.esp\t{m.ORPHAN_PARTNER}\n")
    monkeypatch.setattr("sys.stdin.isatty", lambda: False, raising=False)
    run(tmp_path, "--redundant")
    out = fold(capsys.readouterr().out)
    assert "Orph.esp" in order(tmp_path)
    assert "Orphans kept (1)" in out and "you chose to keep it" in out
    assert summary_lines(out) == ["0 mods disabled as unneeded"]
    text = open(m.MP.state_path(str(tmp_path), m.UNNEEDED_REPORT), encoding="utf-8").read()
    assert "Kept (1):" in text and "Orph.esp  (kept)" in text and "kept because: you chose to keep it" in text


def test_the_report_lists_disabled_plugins_with_why_records_and_hint(tmp_path, monkeypatch, capsys):
    spec = [BASE, ANCHOR, ("Wanderers of Solstheim - Script Fix.esp", [scpt("wsfscript"), glob("wsfglob")], [], "")]
    game(tmp_path, spec)
    monkeypatch.setattr("sys.stdin.isatty", lambda: False, raising=False)
    run(tmp_path, "--redundant", "--no-interactive")
    text = open(m.MP.state_path(str(tmp_path), m.UNNEEDED_REPORT), encoding="utf-8").read()
    assert "Disabled as unneeded (1):" in text
    assert "Wanderers of Solstheim - Script Fix.esp  (disabled)" in text
    assert "why: 2 of its 2 records are new" in text
    assert "records: 2 (SCPT 1, GLOB 1)" in text
    assert "name hint: Looks like a patch for 'Wanderers of Solstheim', which isn't installed" in text
    assert "Kept (0):" in text
    assert text.rstrip().endswith("1 mod disabled as unneeded")


def test_the_summary_line_is_singular_plural_and_zero(tmp_path, monkeypatch, capsys):
    assert m.unneeded_line(0) == "0 mods disabled as unneeded"
    assert m.unneeded_line(1) == "1 mod disabled as unneeded"
    assert m.unneeded_line(4) == "4 mods disabled as unneeded"
    game(tmp_path, [BASE, ANCHOR])
    monkeypatch.setattr("sys.stdin.isatty", lambda: False, raising=False)
    run(tmp_path, "--redundant", "--no-interactive")
    assert summary_lines(capsys.readouterr().out) == ["0 mods disabled as unneeded"]


def test_a_dry_run_disables_nothing_and_says_zero(tmp_path, monkeypatch, capsys):
    spec = [BASE, ANCHOR, ("Orph.esp", [scpt("s")], [], "")]
    game(tmp_path, spec)
    monkeypatch.setattr("sys.stdin.isatty", lambda: False, raising=False)
    run(tmp_path, "--redundant", "--no-interactive", "--dry-run")
    out = capsys.readouterr().out
    assert "Orph.esp" in order(tmp_path)
    assert summary_lines(out) == ["0 mods disabled as unneeded"]
    assert not os.path.exists(m.MP.state_path(str(tmp_path), m.UNNEEDED_REPORT))     # a dry run writes nothing
    assert "was not written" in out


def _cli_keeps(tmp_path, monkeypatch, spec, keep, lua=None, files=None):
    """Run the real --redundant and return whether `keep` is still in the saved load order."""
    df, _p = game(tmp_path, spec)
    for name, text in ({"main.lua": lua} if lua else files or {}).items():
        path = os.path.join(df, "MWSE", "mods", "questmod", name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
    monkeypatch.setattr("sys.stdin.isatty", lambda: False, raising=False)
    run(tmp_path, "--redundant", "--no-interactive")
    return keep in order(tmp_path)


def test_a_greeting_with_a_valid_actor_and_or_cell_filter_stays_on(tmp_path, monkeypatch):
    """ONAM is the actor, ANAM the cell: a greeting for an existing actor, the same one limited to a cell, and a
    cell-only greeting are all live (a cell filter was read as the speaker, and the plugin was turned off)."""
    master = ("Morrowind.esm", [misc("a", 1), dial("greeting 0"), npc("guide"), cell("Balmora")], [], "")
    for what, line in (("actor", info("9", "guide")), ("actor_cell", info("9", "guide", "Balmora")),
                       ("cell", info("9", None, "Balmora"))):
        d = tmp_path / what
        d.mkdir()
        spec = [master, ANCHOR, ("Greet.esp", [dial("greeting 0"), line], MW, "")]
        assert _cli_keeps(d, monkeypatch, spec, "Greet.esp"), what


def test_a_provider_used_by_a_later_plugin_stays_on(tmp_path, monkeypatch):
    """A region's sleep list, an AI activate target and a placed object's owner name records of an earlier plugin
    the consumer doesn't list as a master: the provider is used."""
    regn = rec("REGN", sub("NAME", z("myregion")) + sub("FNAM", z("R")) + sub("WEAT", b"\0" * 8)
               + sub("BNAM", z("sleepers")) + sub("CNAM", b"\0" * 4))
    lvc = rec("LEVC", sub("NAME", z("sleepers")) + sub("DATA", struct.pack("<I", 0)) + sub("NNAM", b"\0")
              + sub("INDX", struct.pack("<I", 0)))
    actor = rec("NPC_", sub("NAME", z("worker")) + sub("FNAM", z("W")) + sub("AI_A", b"lever".ljust(32, b"\0") + b"\1"))
    acti = rec("ACTI", sub("NAME", z("lever")) + sub("MODL", z("l.nif")))
    owned = rec("CELL", sub("NAME", z("Shop")) + sub("DATA", struct.pack("<Iii", 1, 0, 0))
                + sub("FRMR", struct.pack("<I", 1)) + sub("NAME", z("x")) + sub("ANAM", z("shopkeep"))
                + sub("DATA", b"\0" * 24) + sub("FRMR", struct.pack("<I", 2)) + sub("NAME", z("worker"))
                + sub("DATA", b"\0" * 24))
    for what, provided, used in (("sleep_list", lvc, regn), ("activate_target", acti, actor),
                                 ("owner", npc("shopkeep"), misc("x", 5))):
        d = tmp_path / what
        d.mkdir()
        spec = [BASE, ("Provider.esp", [provided], MW, ""), ("Consumer.esp", [used, owned], MW, "")]
        assert _cli_keeps(d, monkeypatch, spec, "Provider.esp"), what


def test_a_record_an_mwse_lua_mod_names_stays_on(tmp_path, monkeypatch):
    spec = [BASE, ANCHOR, ("Token.esp", [misc("quest_token", 1)], MW, "")]
    lua = 'tes3.addItem({ reference = tes3.player, item = "Quest_Token" })\n'
    assert _cli_keeps(tmp_path, monkeypatch, spec, "Token.esp", lua=lua)
    other = tmp_path / "other"
    other.mkdir()
    assert not _cli_keeps(other, monkeypatch, spec, "Token.esp", lua='tes3.messageBox("hi")\n')


def test_a_record_a_lua_mods_json_data_names_stays_on(tmp_path, monkeypatch):
    """Immersive Travel names its boats in .json data beside its Lua (and a file's name can be the id)."""
    spec = [BASE, ANCHOR, ("Token.esp", [misc("quest_token", 1)], MW, "")]
    for what, files in (("value", {"services/boats.json": '{"mount": ["Quest_Token"]}'}),
                        ("file name", {"mounts/quest_token.json": '{"speed": 4}'})):
        d = tmp_path / what
        d.mkdir()
        assert _cli_keeps(d, monkeypatch, spec, "Token.esp", files=files), what
    other = tmp_path / "other"
    other.mkdir()
    assert not _cli_keeps(other, monkeypatch, spec, "Token.esp", files={"data.json": '{"x": "hi"}'})


def test_a_second_run_still_counts_the_plugins_still_off_as_unneeded(tmp_path, monkeypatch, capsys):
    spec = [BASE, ANCHOR, ("Orph.esp", [scpt("s")], [], "")]
    game(tmp_path, spec)
    monkeypatch.setattr("sys.stdin.isatty", lambda: False, raising=False)
    run(tmp_path, "--redundant", "--no-interactive")
    capsys.readouterr()
    run(tmp_path, "--redundant", "--no-interactive")              # nothing new: Orph.esp is already off
    assert summary_lines(fold(capsys.readouterr().out)) == ["1 mod disabled as unneeded"]
    text = open(m.MP.state_path(str(tmp_path), m.UNNEEDED_REPORT), encoding="utf-8").read()
    assert "Disabled as unneeded (0):" in text
    assert "Disabled as unneeded by an earlier run, still off (1):\n  Orph.esp" in text
    assert text.rstrip().endswith("1 mod disabled as unneeded")


# --- an orphan used only by a plugin that may stay on is not turned off ---

TD_BOXES = ("TD.esm", [cont(f"c{i}") for i in range(5)], [], "")


def _torches_game(tmp_path):
    """Torches.esp attaches script "darkscript" to five containers; Flames.esp (later) changes the same field of all
    five, so Torches has no effect left (superseded, high confidence). Orph.esp adds only that script: it is
    unused only if Torches goes."""
    td = [("TD.esm", 0)]
    return game(tmp_path, [TD_BOXES,
                           ("Torches.esp", [cont(f"c{i}", scri="darkscript") for i in range(5)], td, ""),
                           ("Flames.esp", [cont(f"c{i}", scri="otherscript") for i in range(5)], td, ""),
                           ("Orph.esp", [scpt("darkscript")], [], "")])


def test_an_orphan_records_the_redundant_plugins_that_use_it(tmp_path):
    df, _p = _torches_game(tmp_path)
    r = find(df, ["TD.esm", "Torches.esp", "Flames.esp", "Orph.esp"])
    assert [e["plugin"] for e in r["superseded"]] == ["torches.esp"]
    assert [(e["plugin"], e["pending"]) for e in r["orphan"]] == [("orph.esp", ["torches.esp"])]


def _order_after(tmp_path, monkeypatch, answers, *flags):
    asked = console(monkeypatch, answers)
    run(tmp_path, "--redundant", *flags)
    return asked, order(tmp_path)


def test_answering_keep_keeps_the_orphan_only_that_plugin_uses(tmp_path, monkeypatch, capsys):
    _torches_game(tmp_path)
    asked, got = _order_after(tmp_path, monkeypatch, ["k"])
    assert len(asked) == 1 and "Torches.esp" in str(asked[0])
    assert got == ["TD.esm", "Torches.esp", "Flames.esp", "Orph.esp"]
    assert "records it adds are used by Torches.esp, which stays on" in fold(capsys.readouterr().out)


def test_answering_turn_off_takes_the_orphan_with_it(tmp_path, monkeypatch):
    _torches_game(tmp_path)
    _asked, got = _order_after(tmp_path, monkeypatch, ["o"])
    assert got == ["TD.esm", "Flames.esp"]


def test_a_report_only_run_turns_nothing_off(tmp_path, monkeypatch):
    _torches_game(tmp_path)
    monkeypatch.setattr("sys.stdin.isatty", lambda: False, raising=False)
    run(tmp_path, "--redundant", "--no-interactive")
    assert order(tmp_path) == ["TD.esm", "Torches.esp", "Flames.esp", "Orph.esp"]


def test_the_auto_run_turns_both_off(tmp_path, monkeypatch):
    _torches_game(tmp_path)
    monkeypatch.setattr("sys.stdin.isatty", lambda: False, raising=False)
    run(tmp_path, "--redundant-auto", "--no-interactive")
    assert order(tmp_path) == ["TD.esm", "Flames.esp"]


def test_stopping_the_questions_keeps_the_orphan_too(tmp_path, monkeypatch):
    _torches_game(tmp_path)
    _asked, got = _order_after(tmp_path, monkeypatch, ["q"])
    assert got == ["TD.esm", "Torches.esp", "Flames.esp", "Orph.esp"]


def test_a_remembered_keep_both_plugin_stays_a_version_and_a_user(tmp_path):
    df, _p = game(tmp_path, [BASE, ("Small.esp", [misc("a", 7)], MW, ""), ("Big.esp", [misc("a", 7), misc("b", 9)], MW, "")])
    names = ["Morrowind.esm", "Small.esp", "Big.esp"]
    assert [e["plugin"] for e in find(df, names)["exact"]] == ["small.esp"]
    r = find(df, names, keep_both={frozenset(("small.esp", "big.esp"))})
    assert r["exact"] == [] and r["covered"] == []


# --- JSON data of a Lua mod: a byte order mark is fine, keys are not ids ---

def test_a_json_file_with_a_byte_order_mark_still_protects_its_ids(tmp_path, monkeypatch):
    spec = [BASE, ANCHOR, ("Token.esp", [misc("quest_token", 1)], MW, "")]
    assert _cli_keeps(tmp_path, monkeypatch, spec, "Token.esp",
                      files={"services/boats.json": '\ufeff{"mount": ["Quest_Token"]}'})


def test_a_json_key_is_not_a_record_id_but_a_value_and_the_file_name_are(tmp_path):
    df = tmp_path / "Data Files"
    for rel, text in (("MWSE/mods/m/a.json", '{"quest_key": 1, "list": [{"deep_key": "Value_Id"}]}'),
                      ("MWSE/mods/m/file_name_id.json", "[1, 2]"),
                      ("MWSE/mods/m/broken.json", '{"x": ')):
        f = df / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")
    _names, ids = m.lua_mentions(str(df))
    assert {"value_id", "file_name_id", "broken"} <= ids
    assert not ({"quest_key", "deep_key", "list", "x"} & ids)
