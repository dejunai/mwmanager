"""Dialogue checks on the merged topics (World._load_dial/_load_info, _check_chain, _check_info,
_check_condition, _check_result), each on a small generated plugin."""
import struct
import types

from conftest import m, plugin, rec, sub, z


def dial(name, dtype=0, deleted=False):
    body = (sub("NAME", z(name)) if name is not None else b"") + sub("DATA", bytes([dtype]))
    if deleted:
        body += sub("DELE", b"\0\0\0\0")
    return rec("DIAL", body)


def info(iid, prev="", nxt="", disp=0, text="Hello.", actor=None, conds=(), result=None, deleted=False,
         extra=b""):
    body = b""
    if iid is not None:
        body += sub("INAM", z(iid))
    body += sub("PNAM", z(prev)) + sub("NNAM", z(nxt))
    body += sub("DATA", struct.pack("<B3xibbbx", 0, disp, -1, -1, -1))
    if actor:
        body += sub("ONAM", z(actor))
    body += sub("NAME", text.encode("cp1252"))
    for raw, value in conds:
        body += sub("SCVR", raw.encode("cp1252"))
        if value is not None:
            body += sub("INTV", struct.pack("<i", value))
    if result is not None:
        body += sub("BNAM", result.encode("cp1252"))
    if deleted:
        body += sub("DELE", b"\0\0\0\0")
    return rec("INFO", body + extra)


def npc(id_, script=None):
    body = sub("NAME", z(id_)) + sub("FNAM", z("Someone"))
    if script:
        body += sub("SCRI", z(script))
    return rec("NPC_", body)


def script(id_, locals_=(), deleted=False):
    schd = id_.encode("cp1252").ljust(32, b"\0") + struct.pack("<5I", len(locals_), 0, 0, 0, 0)
    body = sub("SCHD", schd) + sub("SCVR", b"".join(n.encode("cp1252") + b"\0" for n in locals_))
    if deleted:
        body += sub("DELE", b"\0\0\0\0")
    return rec("SCPT", body)


def load(tmp_path, *files):
    """files: (file name, [records]); loaded in this order, then checked (no sound files)."""
    report = m.Report()
    world = m.World(report)
    for name, records in files:
        path = tmp_path / name
        plugin(path, [], records)
        world.load_plugin(str(path), name)
    world.check(None)
    return world, report


def issues(report, needle=""):
    return [i for i in report.issues if needle in i[4]]


def fix_for(report, needle):
    hits = [f for f in report.fixes if needle in f[4]]
    assert len(hits) == 1, (needle, report.fixes)
    return hits[0]


# ---------------------------------------------------------------- response chain (PNAM/NNAM)

def test_a_plugins_own_pnam_loop_is_an_error_with_a_relink_fix(tmp_path):
    _w, r = load(tmp_path, ("a.esp", [dial("foo"), info("1", prev="2"), info("2", prev="1")]))
    hit = issues(r, "form a loop of 2 response(s)")
    assert len(hit) == 1 and hit[0][0] == "ERROR" and hit[0][1] == "a.esp"
    op = fix_for(r, "form a loop")[2]
    assert op[0] == "relink" and op[1] == frozenset({"1", "2"})


def test_links_from_different_plugins_never_count_as_a_loop(tmp_path):
    # b.esp moves the master's response 1 after 2: normal re-ordering, not a circle of b's own links
    _w, r = load(tmp_path, ("a.esp", [dial("foo"), info("1"), info("2", prev="1")]),
                 ("b.esp", [dial("foo"), info("1", prev="2")]))
    assert not issues(r, "loop")


def test_self_link_and_missing_links(tmp_path):
    _w, r = load(tmp_path, ("a.esp", [dial("foo"), info("1", prev="1"), info("2", prev="nosuch"),
                                      info("3", prev="2", nxt="gone")]))
    assert fix_for(r, "previous (PNAM) link points to itself")[2][0] == "relink"
    missing = issues(r, "points to 'nosuch', which does not exist")
    assert missing[0][0] == "ERROR" and fix_for(r, "'nosuch'")[2][0] == "relink"
    nnam = issues(r, "next (NNAM) link points to 'gone'")
    assert nnam[0][0] == "INFO"                  # the game places responses by PNAM; NNAM is advisory


def test_a_link_to_a_deleted_response_walks_back_to_the_last_live_one(tmp_path):
    _w, r = load(tmp_path,
                 ("a.esp", [dial("foo"), info("1"), info("2", prev="1"), info("3", prev="2"), info("4", prev="3")]),
                 ("b.esp", [dial("foo"), info("2", prev="1", deleted=True), info("3", prev="2", deleted=True)]))
    hit = issues(r, "points to '3', which has been deleted")
    assert len(hit) == 1 and hit[0][0] == "ERROR" and hit[0][3] == "4"
    assert r.bug_context[hit[0]][0] == frozenset({"b.esp"})
    assert fix_for(r, "points to '3'")[2] == ("set_prev", "1")


def test_a_deleted_first_response_moves_the_next_one_to_the_top(tmp_path):
    _w, r = load(tmp_path, ("a.esp", [dial("foo"), info("1"), info("2", prev="1")]),
                 ("b.esp", [dial("foo"), info("1", deleted=True)]))
    assert fix_for(r, "points to '1', which has been deleted")[2] == ("set_prev", "")


def test_a_next_link_to_a_deleted_response_is_only_info(tmp_path):
    _w, r = load(tmp_path, ("a.esp", [dial("foo"), info("1", nxt="2"), info("2", prev="1")]),
                 ("b.esp", [dial("foo"), info("2", prev="1", deleted=True)]))
    hit = issues(r, "next (NNAM) link points to '2', which has been deleted")
    assert hit and hit[0][0] == "INFO" and not r.fixes


# ---------------------------------------------------------------- conditions

def cond(idx, ctype, op, name, func="XX"):
    return f"{idx}{ctype}{func}{op}{name}"


def test_missing_item_condition_that_always_passes_drops_the_condition(tmp_path):
    raw = cond(0, "5", "0", "no_such_item")        # count == 0: a missing item's count is always 0
    _w, r = load(tmp_path, ("a.esp", [dial("foo"), info("1", conds=[(raw, 0)])]))
    assert fix_for(r, "item condition names 'no_such_item'")[2] == ("drop_cond", raw)


def test_missing_item_condition_that_never_passes_deletes_the_response(tmp_path):
    raw = cond(0, "5", "2", "no_such_item")        # count > 0: never, for a missing item
    _w, r = load(tmp_path, ("a.esp", [dial("foo"), info("1", conds=[(raw, 0)])]))
    assert fix_for(r, "item condition names 'no_such_item'")[2] == ("delete",)


def test_an_item_condition_naming_an_npc_is_a_warning(tmp_path):
    _w, r = load(tmp_path, ("a.esp", [npc("some_npc"), dial("foo"),
                                      info("1", conds=[(cond(0, "5", "0", "some_npc"), 1)])]))
    hit = issues(r, "which is a NPC_ rather than an item")
    assert hit and hit[0][0] == "WARN"


def test_missing_quest_condition(tmp_path):
    never = cond(0, "4", "2", "no_quest")          # index > 10: never, for a missing quest (always 0)
    always = cond(1, "4", "4", "no_quest")         # index < 10: always
    _w, r = load(tmp_path, ("a.esp", [dial("foo"), info("1", conds=[(never, 10)]), info("2", prev="1", conds=[(always, 10)])]))
    ops = sorted(f[2][0] for f in r.fixes if "journal 'no_quest'" in f[4])
    assert ops == ["delete", "drop_cond"]


def test_a_journal_condition_on_a_plain_topic_is_an_error(tmp_path):
    _w, r = load(tmp_path, ("a.esp", [dial("plain"), info("p1"),
                                      dial("foo"), info("1", conds=[(cond(0, "4", "0", "plain"), 1)])]))
    hit = issues(r, "condition checks journal 'plain', but that topic is a Topic")
    assert hit and hit[0][0] == "ERROR"


def test_global_and_malformed_and_valueless_conditions(tmp_path):
    _w, r = load(tmp_path, ("a.esp", [dial("foo"), info("1", conds=[(cond(0, "2", "0", "no_global"), 1)]),
                                      info("2", prev="1", conds=[("0Z", 1)]),
                                      info("3", prev="2", conds=[(cond(0, "5", "0", "gold_001"), None)])]))
    assert fix_for(r, "global 'no_global'")[2] == ("delete",)
    assert fix_for(r, "malformed condition '0Z'")[2] == ("drop_cond", "0Z")
    assert fix_for(r, "has no comparison value")[2][0] == "drop_cond"


def local_world(tmp_path, ctype, var, speaker="talker", with_script=True):
    records = [npc("talker", "talkerscript" if with_script else None), script("talkerscript", ["myvar"]),
               dial("foo"), info("1", actor=speaker, conds=[(cond(0, ctype, "0", var), 1)])]
    return load(tmp_path, ("a.esp", records))


def test_local_on_an_undeclared_variable_can_never_pass(tmp_path):
    _w, r = local_world(tmp_path, "3", "othervar")
    assert fix_for(r, "not declared in speaker's script 'talkerscript'")[2] == ("delete",)


def test_missing_local_names_winning_script_plugin_without_changing_the_fix_key(tmp_path):
    _w, r = load(tmp_path,
                 ("Actor.esp", [npc("talker", "talkerscript"), script("talkerscript", ["oldvar"])]),
                 ("Dialogue.esp", [dial("foo"),
                                   info("1", actor="talker", conds=[(cond(0, "3", "0", "oldvar"), 1)]),
                                   info("2", prev="1", actor="talker", conds=[(cond(0, "C", "0", "oldvar"), 1)])]),
                 ("Override.esp", [script("talkerscript", ["newvar"])]))
    findings = issues(r, "not declared in speaker's script")
    assert {finding[0] for finding in findings} == {"INFO", "ERROR"}
    assert all(finding[4].endswith("(script supplied by Override.esp)") for finding in findings)
    fix = fix_for(r, "not declared in speaker's script")
    assert fix[4] == "[foo] 1: Local condition on 'oldvar', which is not declared in speaker's script 'talkerscript'"


def test_not_local_on_an_undeclared_variable_is_only_info(tmp_path):
    _w, r = local_world(tmp_path, "C", "othervar")
    hit = issues(r, "not declared in speaker's script")
    assert hit and hit[0][0] == "INFO" and not r.fixes


def test_local_on_a_declared_variable_is_fine(tmp_path):
    _w, r = local_world(tmp_path, "3", "MyVar")              # case-insensitive
    assert not issues(r, "condition")


def test_local_when_the_speaker_has_no_script(tmp_path):
    (tmp_path / "local").mkdir()
    (tmp_path / "notlocal").mkdir()
    _w, r = local_world(tmp_path / "local", "3", "myvar", with_script=False)
    assert fix_for(r, "but speaker 'talker' has no script")[2] == ("delete",)
    _w, r = local_world(tmp_path / "notlocal", "C", "myvar", with_script=False)
    hit = issues(r, "but speaker 'talker' has no script")
    assert hit and hit[0][0] == "INFO" and not r.fixes


def test_a_deleted_speaker_and_script_leave_no_stale_script_data(tmp_path):
    w, r = load(tmp_path, ("a.esp", [npc("talker", "talkerscript"), script("talkerscript", ["myvar"])]),
                ("b.esp", [rec("NPC_", sub("NAME", z("talker")) + sub("DELE", b"\0\0\0\0")),
                           script("talkerscript", deleted=True),
                           dial("foo"), info("1", actor="talker", conds=[(cond(0, "3", "0", "othervar"), 1)])]))
    assert "talker" not in w.actor_script and "talkerscript" not in w.script_locals
    # the missing speaker is the one thing reported, not a second, misleading "has no script"
    assert issues(r, "speaker ID (ONAM) 'talker' is not an NPC or creature")
    assert not issues(r, "Local condition")


# ---------------------------------------------------------------- result scripts

def test_result_script_addtopic_and_journal(tmp_path):
    result = "\n".join([
        'AddTopic "nosuch"',              # missing: commented out by the fix
        'addtopic "REAL TOPIC"',          # any case, quoted with a space: fine
        "AddTopic greet",                 # a Greeting, not a Topic
        '; AddTopic "commented"',         # already a comment: ignored
        'Journal "myquest" 20',           # quest exists, stage 20 doesn't
        "SetJournalIndex, myquest, 10",   # fine
        'Journal "real topic" 10',        # not a journal
        'GetJournalIndex "nosuchquest"',  # a function, not Journal: ignored
    ])
    _w, r = load(tmp_path, ("a.esp", [dial("real topic"), info("t1"), dial("greet", 2), info("g1"),
                                      dial("myquest", 4), info("q1", disp=10),
                                      dial("foo"), info("1", result=result)]))
    msgs = sorted(i[4] for i in r.issues if "result script" in i[4])
    assert msgs == ["result script adds topic 'greet', which is a Greeting, not a Topic",
                    "result script adds topic 'nosuch', which does not exist",
                    "result script sets journal 'myquest' to index 20, which has no entry",
                    "result script sets journal 'real topic', which is a Topic"]
    op = fix_for(r, "adds topic 'nosuch'")[2]
    assert op == ("comment", 'AddTopic "nosuch"')


# ---------------------------------------------------------------- topics and records

def test_unknown_dialogue_type(tmp_path):
    _w, r = load(tmp_path, ("a.esp", [dial("foo", 7), info("1")]))
    assert issues(r, "topic has unknown dialogue type 7")


def test_topic_type_change_current_behavior(tmp_path):
    """Documents CURRENT behavior only: the change is reported, and the topic keeps the first plugin's type
    for every later response. Which type the game itself uses is unverified; don't read this as the spec."""
    w, r = load(tmp_path, ("a.esp", [dial("foo", 0), info("1")]),
                ("b.esp", [dial("foo", 4), info("2", disp=10)]))
    hit = issues(r, "changes topic type from Topic (set by a.esp) to Journal")
    assert hit and hit[0][0] == "ERROR" and hit[0][1] == "b.esp"
    assert w.topics["foo"].dtype == 0 and w.topics["foo"].infos["2"].dtype == 0


def test_deleted_then_re_added_topic_current_behavior(tmp_path):
    """Documents CURRENT behavior only: responses from before the topic was deleted stay in it once a later
    plugin adds the topic back, so a link to them is not flagged. Whether the game drops them is unverified."""
    w, r = load(tmp_path, ("a.esp", [dial("foo"), info("1")]),
                ("b.esp", [dial("foo", deleted=True)]),
                ("c.esp", [dial("foo"), info("2", prev="1")]))
    assert list(w.topics["foo"].infos) == ["1", "2"] and not w.topics["foo"].deleted
    assert not issues(r, "link")


def test_a_deleted_topic_is_not_checked(tmp_path):
    _w, r = load(tmp_path, ("a.esp", [dial("foo"), info("1", prev="nosuch")]),
                 ("b.esp", [dial("foo", deleted=True)]))
    assert not issues(r, "nosuch") and not issues(r, "no live responses")


def test_duplicate_response_in_one_dial_block(tmp_path):
    _w, r = load(tmp_path, ("a.esp", [dial("foo"), info("1"), info("1")]))
    f = fix_for(r, "response ID appears twice under this topic in the same file")
    first_info_off = [off for off, tag, _f, _b in m.iter_records((tmp_path / "a.esp").read_bytes()) if tag == "INFO"][0]
    assert f[1] == first_info_off and f[2] == ("delete", "local")


def test_duplicate_response_across_two_blocks_of_one_topic_in_one_file(tmp_path):
    _w, r = load(tmp_path, ("a.esp", [dial("foo"), info("1"), dial("bar"), info("x"), dial("FOO"), info("1")]))
    assert len(issues(r, "appears twice under this topic in the same file")) == 1


def test_same_id_in_another_topic_or_file_is_not_a_duplicate(tmp_path):
    _w, r = load(tmp_path, ("a.esp", [dial("foo"), info("1"), dial("bar"), info("1")]),
                 ("b.esp", [dial("foo"), info("1")]))
    assert not issues(r, "appears twice")
    hit = issues(r, "response ID is also used under topic 'foo' (harmless)")
    assert hit and hit[0][0] == "INFO"


def test_orphaned_response_and_response_without_id(tmp_path):
    glob = rec("GLOB", sub("NAME", z("g")) + sub("FNAM", b"s") + sub("FLTV", struct.pack("<f", 0)))
    _w, r = load(tmp_path, ("a.esp", [info("lost"), dial("foo"), info("1"), glob, info("2"), dial("bar"), info(None)]))
    orphans = issues(r, "is not preceded by a DIAL topic")
    assert len(orphans) == 2 and all(f[2] == ("delete", "local") for f in r.fixes if "orphaned" in f[4])
    assert fix_for(r, "has no INAM")[2] == ("delete", "local")


def test_nameless_topics_get_placeholder_names(tmp_path):
    _w, r = load(tmp_path, ("a.esp", [dial(None), info("1"), dial(None), info("2")]))
    names = [f[2] for f in r.fixes if f[2][0] == "set_name"]
    assert names == [("set_name", "error topic name"), ("set_name", "error topic name 2")]


def test_a_nameless_topic_in_a_master_is_moved_by_the_patch(tmp_path):
    _w, r = load(tmp_path, ("a.esm", [dial(None), info("1")]))
    hit = issues(r, "has no name (shown here as 'error topic name (a.esm)')")
    assert hit and "moved its responses" in fix_for(r, "has no name")[3]


# ---------------------------------------------------------------- plugin count limits

def test_plugin_limit_notes():
    assert m.plugin_limit_notes(m.VANILLA_PLUGIN_LIMIT) == []
    assert "MWSE is needed" in m.plugin_limit_notes(m.VANILLA_PLUGIN_LIMIT + 1)[0]
    assert m.plugin_limit_notes(m.PLUGIN_LIMIT)[0].startswith("Note:")
    over = m.plugin_limit_notes(m.PLUGIN_LIMIT + 3)
    assert over[0].startswith("WARNING:") and "the last 3 won't load" in over[0]


def test_load_order_past_the_plugin_limit_is_reported(tmp_path):
    data = tmp_path / "Data Files"
    data.mkdir()
    names = [f"p{i:04d}.esm" for i in range(m.PLUGIN_LIMIT + 2)]
    for n in names:
        (data / n).write_bytes(b"")
    args = types.SimpleNamespace(data_dir=str(data), plugins=names, openmw_cfg=None)
    r = m.Report()
    plugins = m.resolve(args, r)[0]
    assert len(plugins) == m.PLUGIN_LIMIT + 2
    hit = issues(r, f"MWSE/MGE XE load at most {m.PLUGIN_LIMIT}")
    assert len(hit) == 1 and hit[0][0] == "WARN" and hit[0][1] == names[m.PLUGIN_LIMIT]
    r2 = m.Report()
    m.resolve(types.SimpleNamespace(data_dir=str(data), plugins=names[:m.PLUGIN_LIMIT], openmw_cfg=None), r2)
    assert not r2.issues


# ---------------------------------------------------------------- responses another plugin's response hides

ULVIL = [npc("ulvil"), rec("CELL", sub("NAME", z("Town, Home")) + sub("DATA", struct.pack("<Iii", 1, 0, 0))
                           + sub("FRMR", struct.pack("<I", 1)) + sub("NAME", z("ulvil"))
                           + sub("DATA", struct.pack("<6f", 0, 0, 0, 0, 0, 0)))]

def test_a_looser_response_from_another_plugin_above_hides_the_one_below(tmp_path):
    # a.esp: "proposal" for Ulvil only; b.esp adds a line for everyone, placed first: Ulvil's is never shown
    _w, r = load(tmp_path, ("a.esp", ULVIL + [dial("proposal"), info("1", actor="ulvil", text="Mine."),
                                      info("2", prev="1", disp=50, text="Mine too.")]),
                 ("b.esp", [dial("proposal"), info("9", text="Anyone's.")]))
    hidden = issues(r, "never shown")
    assert sorted(i[3] for i in hidden) == ["1", "2"] and all("'9' from b.esp" in i[4] for i in hidden)


def test_a_response_lua_names_by_id_hides_nothing_and_is_never_moved(tmp_path):
    # Bardic Inspiration: condition-free "give a performance" lines its Lua filters by response id (infoFilter).
    # Moving one saves it under a new id the Lua doesn't know, and every NPC then offers the topic.
    import mwdialog_multipatch as MP
    report = m.Report()
    world = m.World(report)
    world.lua_ids = frozenset({"9"})
    for name, records in (("a.esp", ULVIL + [dial("proposal"), info("1", actor="ulvil", text="Mine.")]),
                          ("b.esp", [dial("proposal"), info("9", text="Thanks for playing!")])):
        plugin(tmp_path / name, [], records)
        world.load_plugin(str(tmp_path / name), name)
    world.check(None)
    assert not issues(report, "never shown") and world.hidden_moves == []
    entries = []
    MP.hidden_line_moves(world, [(n, str(tmp_path / n)) for n in ("a.esp", "b.esp")], entries)
    assert entries == []


def test_a_stricter_response_above_or_one_plugin_ordering_its_own_lines_is_fine(tmp_path):
    # b.esp's line, placed first, needs disposition 80: stricter than a.esp's, so it hides nothing; a.esp's own
    # catch-all below its specific line is that plugin's choice
    _w, r = load(tmp_path, ("a.esp", ULVIL + [dial("proposal"), info("1", actor="ulvil"), info("2", prev="1")]),
                 ("b.esp", [dial("proposal"), info("9", disp=80)]))
    assert not issues(r, "never shown")


def test_a_line_placed_below_a_catch_all_is_hidden(tmp_path):
    _w, r = load(tmp_path, ("a.esp", ULVIL + [dial("proposal"), info("1")]),
                 ("b.esp", [dial("proposal"), info("9", prev="1", actor="ulvil")]))
    assert [i[3] for i in issues(r, "never shown")] == ["9"]


def test_a_marker_line_for_an_actor_placed_nowhere_hides_nothing(tmp_path):
    # TR/Sky/Cyr section markers ("BEGIN CYRODIIL GREETING 7") filter on "dialog placeholder", which is never placed
    _w, r = load(tmp_path, ("a.esp", [dial("rumors"), info("1", actor="dialog placeholder", text="BEGIN")]),
                 ("b.esp", [dial("rumors"), info("9", prev="1", actor="dialog placeholder", text="BEGIN 2")]))
    assert not issues(r, "never shown")


def _patched_world(tmp_path, files, entries):
    import mwdialog_multipatch as MP
    from mwdialog_patchfile import write_patch
    mp = tmp_path / MP.MULTI_PATCH_NAME
    write_patch(str(mp), entries, [], [], backup=False)
    report = m.Report()
    world = m.World(report)
    for n in files + [MP.MULTI_PATCH_NAME]:
        world.load_plugin(str(tmp_path / n), n)
    world.check(None)
    return world, report, [(n, str(tmp_path / n)) for n in files + [MP.MULTI_PATCH_NAME]]


def test_the_multipatch_moves_a_catch_all_below_the_lines_it_hid_and_keeps_the_move_on_a_rebuild(tmp_path):
    import mwdialog_multipatch as MP
    a = ("a.esp", ULVIL + [dial("proposal"), info("1", actor="ulvil", text="Mine."),
                           info("2", prev="1", actor="ulvil", disp=50, text="Mine too.")])
    b = ("b.esp", [dial("proposal"), info("9", text="Anyone's.")])
    w, _r = load(tmp_path, a, b)
    plugins = [(n, str(tmp_path / n)) for n in ("a.esp", "b.esp")]
    entries = []
    notes = MP.hidden_line_moves(w, plugins, entries)
    new = MP.moved_id("proposal", "9")
    assert len(entries) == 2 and f"'9' (b.esp) moved below '2' as '{new}'" in notes[0]
    world, report, plugins = _patched_world(tmp_path, ["a.esp", "b.esp"], entries)
    t = world.topics["proposal"]
    # the game keeps a response it already has in place: 9 is deleted and comes back under a new id after 2
    assert world._merged_order(t) == ["1", "2", new] and not issues(report, "never shown")
    again = []
    MP.hidden_line_moves(world, plugins, again)
    assert [m.cstr(m.first_sub(r[16:], b"INAM")) for _d, r in again] == ["9", new]


def test_a_response_linked_after_a_moved_one_is_re_linked_to_the_one_before_it(tmp_path):
    import mwdialog_multipatch as MP
    # c.esp's 5 names b.esp's catch-all 9 as its previous; the Multipatch deletes 9 to move it, so 5 is saved again
    # linked to what is above 9 (nothing: the top), where the game already has it
    a = ("a.esp", ULVIL + [dial("proposal"), info("1", actor="ulvil", text="Mine."),
                           info("2", prev="1", actor="ulvil", disp=50, text="Mine too.")])
    b = ("b.esp", [dial("proposal"), info("9", text="Anyone's.")])
    c = ("c.esp", [dial("proposal"), info("5", prev="9", actor="ulvil", disp=60, text="Mine as well.")])
    w, _r = load(tmp_path, a, b, c)
    names = ["a.esp", "b.esp", "c.esp"]
    entries = []
    notes = MP.hidden_line_moves(w, [(n, str(tmp_path / n)) for n in names], entries)
    assert any("'5' (c.esp) re-linked to ''" in n for n in notes)
    world, report, _p = _patched_world(tmp_path, names, entries)
    t = world.topics["proposal"]
    assert not issues(report, "which has been deleted")
    assert world._merged_order(t)[:3] == ["5", "1", "2"] and MP.moved_id("proposal", "9") in world._merged_order(t)


def test_the_game_changes_a_response_where_it_stands_and_puts_one_with_an_unknown_previous_last(tmp_path):
    w, _r = load(tmp_path, ("a.esp", [dial("t"), info("1"), info("2", prev="1"), info("3", prev="2")]),
                 ("b.esp", [dial("t"), info("1", prev="3"), info("7", prev="8"), info("8", prev="2")]))
    assert w._merged_order(w.topics["t"]) == ["1", "2", "8", "3", "7"]


def test_a_response_re_linked_after_the_plugins_own_new_line_is_moved_there(tmp_path):
    import mwdialog_multipatch as MP
    # Improved Inns Expanded's bed question: a vanilla answer (1) re-written into the question and linked below
    # the plugin's new answers (5, 6); the game leaves it on top, so every answer loops back to it
    a = ("a.esp", ULVIL + [dial("beds"), info("1", actor="ulvil", text="Very good."),
                           info("2", prev="1", actor="ulvil", disp=50)])
    b = ("b.esp", [dial("beds"), info("5", prev="2", text="Answer."), info("6", prev="5", text="Answer 2."),
                   info("1", prev="6", actor="ulvil", text="How many days?")])
    w, _r = load(tmp_path, a, b)
    assert w._merged_order(w.topics["beds"]) == ["1", "2", "5", "6"]
    entries = []
    MP.hidden_line_moves(w, [(n, str(tmp_path / n)) for n in ("a.esp", "b.esp")], entries)
    world, _report, _p = _patched_world(tmp_path, ["a.esp", "b.esp"], entries)
    assert world._merged_order(world.topics["beds"]) == ["2", "5", "6", MP.moved_id("beds", "1")]


def test_a_catch_all_is_not_moved_past_a_line_it_never_beat(tmp_path):
    # 9 (b.esp, needs global G == 1) hides Ulvil's 1, which needs the same; c.esp's 5 sits between them and doesn't
    # need G: 9 never beat 5 everywhere, so moving 9 below it would change who answers - 9 stays
    g = cond("0", "2", "0", "G")
    _w, r = load(tmp_path, ("a.esp", ULVIL + [dial("proposal"), info("1", actor="ulvil", conds=[(g, 1)])]),
                 ("c.esp", [dial("proposal"), info("5", actor="ulvil", disp=20)]),
                 ("b.esp", [dial("proposal"), info("9", conds=[(g, 1)])]))
    assert [i[3] for i in issues(r, "never shown")] == ["1"]
    assert _w.hidden_moves == []


def _shared_x(tmp_path):
    """Master.esm and Mod.esp both have response X (Mod overrides it); Mod's own A links to it. A later plugin
    deletes Master's B, the response after X; Mod's script override drops the variable X's Local condition uses."""
    c = [(cond(0, "3", "0", "v"), 1)]
    w, r = load(tmp_path,
                ("Master.esm", [npc("talker", "s"), script("s", ["v"]), dial("foo"), info("A", nxt="X"),
                                info("X", prev="A", nxt="B", actor="talker", conds=c), info("B", prev="X")]),
                ("Mod.esp", [script("s", ["w"]), dial("foo"), info("A", nxt="X", text="Mine."),
                             info("X", prev="A", nxt="B", actor="talker", conds=c, text="Mine too.")]),
                ("Later.esp", [dial("foo"), info("B", prev="X", deleted=True)]))
    return w, r, w.topics["foo"].infos["x"]


def test_a_refused_delete_of_a_shared_response_leaves_it_and_its_links_alone(tmp_path):
    w, _r, x = _shared_x(tmp_path)
    path = str(tmp_path / "Mod.esp")
    before = open(path, "rb").read()
    log = []
    assert m.apply_plan(path, "Mod.esp", {x.off: [(("delete",), "deleted response", "bad Local")]}, w, log,
                        backup=False) == 0
    assert open(path, "rb").read() == before          # A's NNAM still points at X: nothing re-linked past it
    assert [d for _p, _m, d in log] == ["left in place, not deleted: other plugins have this response too, and "
                                        "deleting it can freeze the game's response list (it still can never play)"]


def test_the_gate_counts_a_delete_the_writer_refuses_as_unresolved(tmp_path):
    w, r, x = _shared_x(tmp_path)
    issue = "Local condition on 'v', which is not declared in speaker's script 's'"
    r.add("ERROR", "Mod.esp", "foo", "X", issue, fix=(x.off, ("delete",), "deleted response"))
    args = types.SimpleNamespace(data_dir=str(tmp_path))
    plugins = [(n, str(tmp_path / n)) for n in ("Master.esm", "Mod.esp", "Later.esp")]
    rows = m._classify_errors(args, (r, w, plugins))[3]
    assert [route for i, route in rows if i[4] == issue] == [None]


def _written_chain(entries):
    """[(response id, previous id or None when deleted)] of the INFO records written, in file order."""
    out = []
    for _d, raw in entries:
        if raw is None:
            continue
        subs = dict(m.iter_subs(raw[16:]))
        out.append((m.cstr(subs["INAM"]), None if "DELE" in subs else m.cstr(subs.get("PNAM", b""))))
    return out


def test_chained_moves_never_link_to_a_deleted_response_and_save_the_target_first(tmp_path):
    import mwdialog_multipatch as MP
    # b.esp's 9 and 8 and c.esp's 7 (linked below 9, so the order is 9, 7, 8). A plan moving 9 below 7 and then 7
    # below 8 makes the second move take away the response the first one was linked to
    a = ("a.esp", ULVIL + [dial("proposal"), info("1", actor="ulvil", text="Mine.")])
    b = ("b.esp", [dial("proposal"), info("9", prev="1", text="Anyone's."), info("8", prev="9", text="Anyone's 2.")])
    c = ("c.esp", [dial("proposal"), info("7", prev="9", text="Anyone's 3.")])
    w, _r = load(tmp_path, a, b, c)
    names = ["a.esp", "b.esp", "c.esp"]
    # (the planner only moves a line below one it strictly covers, so it no longer plans this chain; the writer
    # must still never produce a dangling link from any plan it is given)
    assert w.hidden_moves == []
    w.hidden_moves = [(w.topics["proposal"], [("9", "7"), ("7", "8")])]
    entries = []
    MP.hidden_line_moves(w, [(n, str(tmp_path / n)) for n in names], entries)
    chain = _written_chain(entries)
    deleted = {i for i, p in chain if p is None}
    assert deleted == {"9", "7"}
    copies = {MP.moved_id("proposal", "9"), MP.moved_id("proposal", "7")}
    saved = []
    for iid, prev in chain:
        if prev is None:
            continue
        assert prev not in deleted, (iid, prev)                  # no previous link names a deleted response
        assert prev not in copies or prev in saved, (iid, prev)                # a moved copy is saved before its follower
        saved.append(iid)
    # the order the planner meant is what the game ends with
    world, report, _p = _patched_world(tmp_path, names, entries)
    assert not issues(report, "which has been deleted")
    got = world._merged_order(world.topics["proposal"])
    assert got[0] == "1" and sorted(got) == sorted(["1", "8", MP.moved_id("proposal", "9"), MP.moved_id("proposal", "7")])


def _beds(tmp_path):
    a = ("a.esp", [dial("beds"), info("1", text="Rent it?", result="Set rent to 1")])
    b = ("b.esp", [dial("beds"), info("2", text="Rent it?", result="Set rent to 2")])
    return load(tmp_path, a, b)


def test_two_mods_unconditional_lines_are_reported_but_never_moved(tmp_path):
    """Equal filters: neither line is more specific, so moving one below the other would only reverse the load
    order's winner. It stays reported (never shown), and nothing is planned."""
    import mwdialog_multipatch as MP
    w, r = _beds(tmp_path)
    before = w._merged_order(w.topics["beds"])
    assert before == ["2", "1"]                                     # b.esp's line (no previous) loads on top
    assert [i[3] for i in issues(r, "never shown")] == ["1"]        # and hides a.esp's
    assert w.hidden_moves == []
    entries = []
    assert MP.hidden_line_moves(w, [(n, str(tmp_path / n)) for n in ("a.esp", "b.esp")], entries) == []
    assert entries == []


def test_a_specific_line_below_a_fallback_still_moves_and_a_rebuild_changes_nothing(tmp_path):
    import mwdialog_multipatch as MP
    a = ("a.esp", ULVIL + [dial("proposal"), info("1", actor="ulvil", text="Mine.")])
    b = ("b.esp", [dial("proposal"), info("9", text="Anyone's.")])        # the fallback loads above Ulvil's line
    w, _r = load(tmp_path, a, b)
    names = ["a.esp", "b.esp"]
    assert len(w.hidden_moves) == 1
    entries = []
    MP.hidden_line_moves(w, [(n, str(tmp_path / n)) for n in names], entries)
    world, report, plugins = _patched_world(tmp_path, names, entries)
    new = MP.moved_id("proposal", "9")
    assert world._merged_order(world.topics["proposal"]) == ["1", new] and not issues(report, "never shown")
    again = []
    MP.hidden_line_moves(world, plugins, again)
    assert world.hidden_moves == [] or [m.cstr(m.first_sub(r[16:], b"INAM")) for _d, r in again] == ["9", new]
    # the second build from the same load order writes the same records as the first
    assert [(d, r) for d, r in again] == [(d, r) for d, r in entries]


def test_a_moved_copy_that_is_still_hidden_is_reported_under_the_multipatch(tmp_path):
    """A copy the Multipatch saved is no longer skipped by the hidden-line report."""
    import mwdialog_multipatch as MP
    a = ("a.esp", [dial("beds"), info("1", text="One.")])
    b = ("b.esp", [dial("beds"), info("2", prev="1", text="Two.")])
    load(tmp_path, a, b)                                            # writes both plugins
    entries = [(dial("beds"), info(MP.moved_id("beds", "2"), prev="1", text="Two moved."))]
    world, report, _p = _patched_world(tmp_path, ["a.esp", "b.esp"], entries)
    hidden = issues(report, "never shown")
    assert any(i[1] == MP.MULTI_PATCH_NAME for i in hidden), report.issues


def test_a_plugin_changed_after_the_scan_leaves_its_hidden_response_alone(tmp_path):
    import mwdialog_multipatch as MP
    a = ("a.esp", ULVIL + [dial("proposal"), info("1", actor="ulvil", text="Mine."),
                           info("2", prev="1", actor="ulvil", disp=50, text="Mine too.")])
    b = ("b.esp", [dial("proposal"), info("9", text="Anyone's.")])
    w, _r = load(tmp_path, a, b)
    plugin(tmp_path / "b.esp", [], [dial("proposal"), info("9", text="Changed.")])   # rewritten after the scan
    entries = []
    assert MP.hidden_line_moves(w, [(n, str(tmp_path / n)) for n in ("a.esp", "b.esp")], entries) == []


def test_a_response_offset_past_a_truncated_plugin_is_left_alone(tmp_path):
    import mwdialog_multipatch as MP
    a = ("a.esp", ULVIL + [dial("proposal"), info("1", actor="ulvil", text="Mine."),
                           info("2", prev="1", actor="ulvil", disp=50, text="Mine too.")])
    b = ("b.esp", [dial("proposal"), info("9", text="Anyone's.")])
    w, _r = load(tmp_path, a, b)
    w.file_sha.pop("b.esp", None)                    # pretend the scan did not record the hash
    plugin(tmp_path / "b.esp", [], [dial("proposal")])   # the response at its old offset is gone
    entries = []
    assert MP.hidden_line_moves(w, [(n, str(tmp_path / n)) for n in ("a.esp", "b.esp")], entries) == []
