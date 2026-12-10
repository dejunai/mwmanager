"""--full's stop report: the error gate stays, and the stop says plainly that automerge is still pending, groups the
errors by plugin, installed master version and repair action, tells repairs the last --fix will make from repairs
declined because they could break gameplay, and lists unresolved ids. Also: a plugin that looks obsolete is named
with its active dependents before it is suggested for deactivation (never an .esm); a stale master reference is
remapped only to one same object in the same cell; a renamed enchantment is inherited from the master, and an
override no other record owns is kept (the dead pointer goes) with its active references listed."""
import struct
from types import SimpleNamespace

import mwdialog_fullreport as FR
from conftest import fold, m, misc, plugin, rec, sub, z
from test_master_guard_dangling import PB, load, setup as pb_setup, weap as pb_weap


def args_for(df):
    return m.parse_check_argv([str(df), "--no-vortex"], m.check_parser())


def classified(df, plugins, world=None):
    """(ctx, rows) for the scanned load order, as --full's check would hand them over."""
    args = args_for(df)
    if world is None:
        world = load(df, plugins)
    scanned = (world.r, world, plugins)
    report, world, plugins, rows = m._classify_errors(args, scanned)
    return FR.Context(m, report, world, plugins), rows, args, scanned


def text_of(df, plugins, world=None):
    ctx, rows, args, scanned = classified(df, plugins, world)
    return fold("\n".join(FR.build_lines(ctx, rows)))


def by_action(findings, prefix):
    return [f for f in findings if f.action.startswith(prefix)]


# --- the different-mod plugin of the --full run: grouped, with applied and declined told apart ------------------

def test_stop_report_says_automerge_is_pending_and_groups_by_plugin_master_and_action(tmp_path):
    _g, df, plugins = pb_setup(tmp_path)
    out = text_of(df, plugins)
    assert "Automerge has NOT run" in out and "still pending" in out
    assert PB in out
    assert "into Sky_Main.esm [installed version:" in out and "rated 'different mod'" in out
    assert "queued - the last --fix repairs these" in out
    # the longbow's renamed enchantment comes from the master that gives it; the rest only lose the dead pointer
    assert "inherit the valid enchantment from Sky_Main.esm" in out
    assert "Sky_xRE_LH_TroTrangLongbow: Sky_xRe_LH_En_TroTrangLongbow -> Sky_xRe_LH_TroTrangLongbow_en" in out
    assert "dead enchantment pointer" in out


def test_a_repair_held_back_for_a_different_mod_is_declined_with_its_reason(tmp_path):
    _g, df, plugins = pb_setup(tmp_path)
    w = load(df, plugins)
    ctx, rows, _a, _s = classified(df, plugins, w)
    assert w.declined_fixes and all(d[0] == PB for d in w.declined_fixes)
    findings = FR.classify_all(ctx, rows)
    declined = [f for f in findings if f.status == FR.DECLINED]
    assert declined and all(f.plugin == PB for f in declined)
    assert "different 'Sky_Main.esm'" in declined[0].reason and "wrong object" in declined[0].reason
    out = fold("\n".join(FR.build_lines(ctx, rows)))
    assert "declined - repairing these could break gameplay" in out
    assert "why: Price Balance for Tamriel.ESP was made for a different 'Sky_Main.esm'" in out
    # a queued repair is never listed as declined, and the other way round
    assert not {id(f.issue) for f in findings if f.status == FR.QUEUED} & {id(f.issue) for f in declined}


# --- an obsolete variant: dependents first, never an .esm ---------------------------------------------------------

def test_an_obsolete_looking_plugin_names_its_active_dependents_before_deactivation(tmp_path):
    g, df, plugins = pb_setup(tmp_path)
    pb_size = (df / PB).stat().st_size
    plugin(df / "Needs PB.esp", [(PB, pb_size)], [pb_weap("needs_pb_item", 1)])
    plugins = plugins + [("Needs PB.esp", str(df / "Needs PB.esp"))]
    ctx, rows, _a, _s = classified(df, plugins)
    obs = FR.obsolete_candidates(ctx, [PB])
    assert [(p, deps) for p, _why, deps in obs] == [(PB, ["Needs PB.esp"])]
    out = fold("\n".join(FR.build_lines(ctx, rows)))
    assert "Plugins that look obsolete" in out and "Active dependents: Needs PB.esp" in out
    assert "Turning it off turns them off too" in out


def test_an_obsolete_looking_plugin_nothing_needs_can_be_turned_off(tmp_path):
    _g, df, plugins = pb_setup(tmp_path)
    ctx, rows, _a, _s = classified(df, plugins)
    out = fold("\n".join(FR.build_lines(ctx, rows)))
    assert f"{PB}: made for a different 'Sky_Main.esm'" in out and "No active plugin depends on it" in out


def test_a_master_is_never_offered_for_deactivation(tmp_path):
    world = SimpleNamespace(master_verdicts={("big.esm", "base.esm"): {"kind": "different mod", "confidence": 0.9,
                                                                       "obsolete": True}},
                            paths={"big.esm": "Big.esm", "base.esm": "Base.esm"}, loaded=["base.esm", "big.esm"],
                            masters={"big.esm": ["Base.esm"]})
    ctx = FR.Context(m, SimpleNamespace(bug_context={}), world, [])
    assert FR.obsolete_candidates(ctx, ["Big.esm"]) == []


# --- stale master references ---------------------------------------------------------------------------------

def cell(refs, name="Vault"):
    return rec("CELL", sub("NAME", z(name)) + sub("DATA", struct.pack("<Iii", 1, 0, 0)) + b"".join(refs))


def mref(num, obj, x, master_index=0):
    return (sub("FRMR", struct.pack("<I", (master_index << 24) | num)) + sub("NAME", z(obj))
            + sub("DATA", struct.pack("<6f", x, 0, 0, 0, 0, 0)))


def stale_game(tmp_path):
    """Master M.esm today: chest_x #9 (one), barrel_a #10 and #11 (two, side by side), lamp_q in another cell. The
    plugin's edits name the numbers an older M.esm used."""
    g = tmp_path / "Morrowind"
    df = g / "Data Files"
    df.mkdir(parents=True)
    (g / "Morrowind.ini").write_text("[Game Files]\n")
    plugin(df / "M.esm", [], [misc(o) for o in ("chest_x", "barrel_a", "lamp_q", "gone_thing")] + [cell([mref(9, "chest_x", 100.0), mref(10, "barrel_a", 200.0), mref(11, "barrel_a", 210.0)]),
                              cell([mref(12, "lamp_q", 5.0)], "Cellar")])
    size = (df / "M.esm").stat().st_size
    plugin(df / "Edits.esp", [("M.esm", size)],
           [cell([mref(5, "chest_x", 102.0, 1), mref(6, "barrel_a", 205.0, 1), mref(7, "lamp_q", 5.0, 1),
                  mref(8, "gone_thing", 5.0, 1)])])
    plugins = [(n, str(df / n)) for n in ("M.esm", "Edits.esp")]
    return df, plugins


def test_a_stale_master_reference_is_remapped_only_to_one_same_object_in_the_same_cell(tmp_path):
    df, plugins = stale_game(tmp_path)
    ctx, rows, _a, _s = classified(df, plugins)
    outcomes = {(o["object"]): o for o in ctx.world.ref_outcomes.values()}
    assert outcomes["chest_x"]["kind"] == "remap" and outcomes["chest_x"]["new"] == 9
    assert outcomes["barrel_a"]["kind"] == "drop" and outcomes["barrel_a"]["near"] == 2
    assert outcomes["lamp_q"]["kind"] == "drop" and outcomes["lamp_q"]["same_in_cell"] == 0
    assert outcomes["gone_thing"]["kind"] == "drop"
    findings = FR.classify_all(ctx, rows)
    assert [f.what for f in findings if f.action == "remap"] == ["chest_x (reference #5, Vault) -> #9"]
    reasons = {f.what.split(" ")[0]: f.reason for f in findings if f.action == "drop-ref"}
    assert len(findings) == 4                                       # nothing else is wrong in the fixture
    assert "2 same objects stand near it" in reasons["barrel_a"]
    assert "no same object stands in that cell" in reasons["lamp_q"]
    assert all(f.status == FR.QUEUED for f in findings)          # the edits are removed by the last --fix
    out = fold("\n".join(FR.build_lines(ctx, rows)))
    assert "into M.esm [installed version:" in out
    assert "remap the edit to the master's current reference" in out
    assert "remove the edit (the master no longer has that reference" in out
    assert "barrel_a (reference #6, Vault) (2 same objects stand near it, so none can be told apart)" in out
    assert "lamp_q (reference #7, Vault) (no same object stands in that cell)" in out


# --- weapons: a renamed enchantment, and overrides no record owns --------------------------------------------

def ench(id_):
    return rec("ENCH", sub("NAME", z(id_)) + sub("ENDT", bytes(16)))


def npc_with(id_, item):
    return rec("NPC_", sub("NAME", z(id_)) + sub("FNAM", z(id_)) + sub("NPCO", struct.pack("<i", 1) + z(item).ljust(32, b"\0")))


def weapon_game(tmp_path):
    g = tmp_path / "Morrowind"
    df = g / "Data Files"
    df.mkdir(parents=True)
    (g / "Morrowind.ini").write_text("[Game Files]\n")
    plugin(df / "Base.esm", [], [ench("blade_ench_new"), pb_weap("Blade", 100, enam="blade_ench_new"),
                                 pb_weap("Master_Orphan", 1, enam="gone_master_ench")])
    size = (df / "Base.esm").stat().st_size
    mas = [("Base.esm", size)]
    plugin(df / "Over.esp", mas, [pb_weap("Blade", 900, enam="blade_ench_old"),          # renamed enchantment
                                  pb_weap("Used_Orphan", 5, enam="gone_a"),               # nobody else defines it
                                  pb_weap("Unused_Orphan", 5, enam="gone_b")])
    plugin(df / "Holder.esp", mas, [npc_with("holder_npc", "Used_Orphan")])
    names = ["Base.esm", "Over.esp", "Holder.esp"]
    return df, [(n, str(df / n)) for n in names]


def weapon_findings(tmp_path):
    df, plugins = weapon_game(tmp_path)
    ctx, rows, _a, _s = classified(df, plugins)
    return ctx, rows, FR.classify_all(ctx, rows)


def test_a_renamed_enchantment_is_inherited_from_the_active_master(tmp_path):
    _ctx, _rows, findings = weapon_findings(tmp_path)
    got = [f for f in findings if f.action.startswith("inherit-enchantment")]
    assert [(f.action, f.what, f.status) for f in got] == [
        ("inherit-enchantment:Base.esm", "WEAP Blade: blade_ench_old -> blade_ench_new", FR.QUEUED)]


def test_an_override_no_record_owns_keeps_the_item_and_lists_its_active_references(tmp_path):
    ctx, rows, findings = weapon_findings(tmp_path)
    used = [f for f in findings if f.action == "orphan-used"]
    assert [f.what for f in used] == ["WEAP Used_Orphan"] and used[0].status == FR.DECIDE
    assert "held or listed by Holder.esp" in used[0].reason
    # the dead pointer still goes (the item stays), and the override is not offered for removal
    assert [f.what for f in findings if f.action == "orphan-enchantment"] == [
        "WEAP Master_Orphan: gone_master_ench", "WEAP Used_Orphan: gone_a", "WEAP Unused_Orphan: gone_b"]
    assert [f.what for f in findings if f.action == "orphan-unused"] == ["WEAP Unused_Orphan"]
    out = fold("\n".join(FR.build_lines(ctx, rows)))
    assert "in use: kept, only the dead pointer goes" in out
    assert "active: held or listed by Holder.esp" in out


def test_an_unused_override_is_offered_for_removal_but_a_master_one_never_is(tmp_path):
    _ctx, _rows, findings = weapon_findings(tmp_path)
    unused = [f for f in findings if f.action == "orphan-unused"]
    assert [(f.plugin, f.what, f.status) for f in unused] == [("Over.esp", "WEAP Unused_Orphan", FR.DECIDE)]
    in_master = [f for f in findings if f.action == "orphan-unused-master"]
    assert [(f.plugin, f.what) for f in in_master] == [("Base.esm", "WEAP Master_Orphan")]
    out = fold("\n".join(FR.build_lines(*weapon_ctx_rows(tmp_path / "again"))))
    assert "you can remove them from the plugin (not done)" in out
    assert "which is never edited" in out


def weapon_ctx_rows(tmp_path):
    df, plugins = weapon_game(tmp_path)
    ctx, rows, _a, _s = classified(df, plugins)
    return ctx, rows


# --- the gate and the pieces around it -----------------------------------------------------------------------

def test_the_gate_still_stops_and_the_stop_report_follows_the_error_list(tmp_path, monkeypatch, capsys):
    from test_dialogue import dial, info
    df = tmp_path / "Data Files"
    df.mkdir()
    plugin(df / "a.esp", [], [dial("foo"), info("1", prev="2"), info("2", prev="1")])
    m.write_load_order(str(tmp_path), ["a.esp", "Gone.esp"])
    monkeypatch.setattr(m.subprocess, "Popen", lambda *_a, **_k: None)
    args = m.parse_check_argv([str(df)], m.check_parser())
    assert m.full_check(args, str(tmp_path), "the first fix", allow_fixable=True) == 1
    out = fold(capsys.readouterr().out)
    assert "1 unfixable error(s)" in out and "Gone.esp: listed in the load order but not found in Data Files" in out
    assert "Automerge has NOT run" in out
    assert out.index("unfixable error(s)") < out.index("Automerge has NOT run") < out.index("Errors by plugin")
    assert "Gone.esp its own records" in out
    assert "unresolved - no safe automatic repair" in out


def test_a_plain_stop_groups_its_errors_too(tmp_path, monkeypatch, capsys):
    """A stage whose errors all stop it (no fixable allowance) prints the grouped report from the check's own scan."""
    from test_dialogue import dial, info
    df = tmp_path / "Data Files"
    df.mkdir()
    plugin(df / "a.esp", [], [dial("foo"), info("1", prev="2"), info("2", prev="1")])
    m.write_load_order(str(tmp_path), ["a.esp", "Gone.esp"])
    monkeypatch.setattr(m.subprocess, "Popen", lambda *_a, **_k: None)
    args = m.parse_check_argv([str(df)], m.check_parser())
    assert m.full_check(args, str(tmp_path), "the first fix") >= 1
    out = fold(capsys.readouterr().out)
    assert "stopping here" in out and "Automerge has NOT run" in out and "Errors by plugin" in out
    assert "Gone.esp its own records" in out


def test_a_failing_report_never_hides_the_stop(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(FR, "stop_report", lambda *_a, **_k: 1 / 0)
    lines = m._stop_report_lines(SimpleNamespace(data_dir=str(tmp_path)), None)
    assert "Automerge has NOT run" in lines[0] and "failed" in lines[1]


def test_a_new_kind_of_repair_slots_in_through_a_classifier(tmp_path):
    """The dialogue response chain (a deleted response and the PNAM/NNAM links to it) will register like this."""
    df, plugins = stale_game(tmp_path)
    ctx, rows, _a, _s = classified(df, plugins)

    def chain(_ctx, issue, _route):
        if issue[3] == "gone_thing":
            return [FR.Finding(issue[1], "M.esm", FR.UNRESOLVED, "chain", "topic 'x': 2 plausible predecessors",
                               reason="ambiguous: the chain is left as it is", issue=issue)]
        return None

    FR.register_classifier(chain, {"chain": "relink the response chain"})
    try:
        out = fold("\n".join(FR.build_lines(ctx, rows)))
    finally:
        FR.CLASSIFIERS.remove(chain)
        FR.ACTION_HEADINGS.pop("chain", None)
    assert "unresolved - no safe automatic repair (ids listed):" in out
    assert "1x relink the response chain: topic 'x': 2 plausible predecessors" in out
    assert "why: ambiguous: the chain is left as it is" in out
