"""Review and byte-preservation regressions on synthetic plugins."""
import json
from pathlib import Path
import struct

import pytest

from conftest import m, misc, plugin, rec, sub, z
from test_audit_fixes import df, fix, refs

import mwdialog_patchfile as patch


def inventory(item):
    return rec("NPC_", sub("NAME", z("owner"))
               + sub("NPCO", struct.pack("<i", 1) + item.encode().ljust(32, b"\0")))


def test_fix_applies_without_asking_and_keeps_only_an_old_keep_answer(df, monkeypatch, capsys):
    """No prompts (user, 2026-12-03): each change is applied with one line saying what and why. A change answered
    "keep" in an earlier version is still left alone; --discard-fix-answers forgets those. An inventory item that
    exists nowhere is the Multipatch's to remove (2026-12-07): listed, not asked, and the mod is not changed."""
    monkeypatch.setattr("builtins.input", lambda _prompt: pytest.fail("asked a question"))
    p = df / "Mod.esp"
    original = plugin(p, [], [inventory("missing_item")])
    answers = df.parent / m.FIX_ANSWERS_FILE
    fix(df, [p.name], "--only", p.name)
    assert p.read_bytes() == original and not answers.exists()
    out = capsys.readouterr().out
    assert "References to records that don't exist: the Multipatch removes them" in out
    assert "inventory item 'missing_item' doesn't exist" in out and "by hand" not in out

    review = m.FixReview(m.argparse.Namespace(data_dir=str(df), dry_run=False))
    issue, action = "NPC_ owner: inventory names missing_item", "drop it"
    key = m.hashlib.sha256(repr(("mod.esp", ("NPC_", "owner"), issue, action)).encode("utf-8", "surrogatepass"))
    answers.write_text(json.dumps({key.hexdigest(): "keep"}))
    review = m.FixReview(m.argparse.Namespace(data_dir=str(df), dry_run=False))
    assert review.approve("Mod.esp", ("NPC_", "owner"), issue, action) is False
    assert review.approve("Mod.esp", ("NPC_", "other"), issue, action) is True
    assert "answered keep before" in capsys.readouterr().out
    assert m.main([str(df), "--no-vortex", "--discard-fix-answers"]) == 0
    assert not answers.exists()
    assert p.read_bytes() == original


@pytest.mark.parametrize("mode", ["--fix", "--full"])
def test_dry_run_does_not_prompt_or_change_any_files(df, tmp_path, monkeypatch, capsys, mode):
    p = df / "Mod.esp"
    plugin(df / "Base.esm", [], [misc("base")])
    plugin(p, [("Base.esm", 10)], [inventory("missing_item"), refs("missing_object")])
    (df.parent / "Morrowind.ini").write_text("[Game Files]\nGameFile0=Base.esm\nGameFile1=Mod.esp\n")
    staging = tmp_path / "staging"
    staging.mkdir()
    (staging / m.MP.STAGING_MARKER).write_text("{}")
    Path(m.MP.GENERATED_DIR).mkdir()
    (tmp_path / "game-caches").mkdir(exist_ok=True)
    monkeypatch.setenv(m.MP.CACHE_DIR_ENV, str(tmp_path / "game-caches"))
    answers = df.parent / m.FIX_ANSWERS_FILE
    answers.write_text('{"some_old_key": "keep"}\n')
    monkeypatch.setattr("builtins.input", lambda _prompt: pytest.fail("dry run asked a question"))

    def snapshot():
        return {f.relative_to(tmp_path): (f.read_bytes(), f.stat().st_mtime_ns)
                for f in tmp_path.rglob("*") if f.is_file()}

    before = snapshot()
    rc = m.main([str(df), mode, "--dry-run", "--yes", "--staging", str(staging), "--no-archive-lookup",
                 "--no-sounds", "--no-mlox-rules", "--no-content-order", "--discard-fix-answers",
                 "--csv", str(df.parent / "report.csv")])
    assert rc in (0, 1)
    assert snapshot() == before
    out = capsys.readouterr().out
    assert "inventory item 'missing_item' doesn't exist" in out and "Left for you to fix by hand" not in out


def test_result_script_scans_commands_and_preserves_quoted_semicolons():
    findings = []
    m.World(m.Report())._check_result(
        'MessageBox "Journal missing 10"\n; Journal ignored 10\nPlayer->Journal "Quest;Name" 10 ; note',
        {}, lambda *args, **kw: findings.append(args))
    assert len(findings) == 1 and "Quest;Name" in findings[0][1]


def test_missing_or_colliding_short_mesh_keeps_original_model(df):
    name = "a_very_long_mesh_name_for_the_alias_probe.nif"
    p = df / "Body.esp"
    original = plugin(p, [], [rec("BODY", sub("NAME", z("body")) + sub("MODL", z(name)))], count=99)
    args = m.argparse.Namespace(data_dir=str(df), dry_run=False, fix_log=str(df.parent / "fix.log"))
    plugins = [(p.name, str(p))]
    assert m.fix_long_names(args, plugins, []) == 0
    assert p.read_bytes() == original
    short = df / "Meshes" / m._short_mesh(name)
    short.parent.mkdir()
    short.write_bytes(b"different mesh")
    source = df / "Meshes" / name
    source.write_bytes(b"original mesh")
    assert m.fix_long_names(args, plugins, []) == 0
    assert p.read_bytes() == original and short.read_bytes() != source.read_bytes()
    short.unlink()
    assert m.fix_long_names(args, plugins, []) == 1
    header = original[:original.index(b"BODY")]
    assert p.read_bytes() == header + rec("BODY", sub("NAME", z("body")) + sub("MODL", z(short.name)))
    assert short.read_bytes() == source.read_bytes()


def test_hidden_cell_keeps_reference_numbers_across_rebuilds(df):
    path = df / m.PLACE_PATCH_NAME

    def write(ids, migrate=True):
        cell = patch.placeholder_cell(ids, patch_path=str(path) if migrate else None)
        plugin(path, [], [cell])
        _head, block, _n0, _tmp = m.split_cell(cell[16:])
        return {m.cstr(dict(b)["NAME"]): struct.unpack("<I", dict(b)["FRMR"])[0] for b in block}

    assert write(["b", "c"], migrate=False) == {"b": 1, "c": 2}
    assert write(["a", "b"]) == {"a": 3, "b": 1}
    assert write(["d", "c"]) == {"d": 4, "c": 2}


def test_filtered_fix_keeps_shared_patches(df):
    p = df / "Mod.esp"
    plugin(p, [], [refs("missing_object")])
    target = df / m.PLACE_PATCH_NAME
    original = plugin(target, [], [misc("existing")])
    fix(df, [p.name], "--only", p.name)
    assert target.read_bytes() == original
    assert b"missing_object" not in p.read_bytes()


def test_full_applies_a_content_fix_without_asking(df, monkeypatch, capsys):
    p = df / "Mod.esp"
    plugin(p, [], [inventory("missing_item")])
    (df.parent / "Morrowind.ini").write_text("[Game Files]\nGameFile0=Mod.esp\n")
    monkeypatch.setattr(m, "full_check", lambda *_args, **_kwargs: 0)
    monkeypatch.setattr("builtins.input", lambda _prompt: pytest.fail("asked a question"))
    assert m.main([str(df), "--full", "--yes", "--no-vortex", "--no-sounds", "--no-doubled",
                   "--no-redundant", "--no-mlox-rules", "--no-content-order"]) == 0
    assert b"missing_item" in p.read_bytes()                            # the mod is not changed
    mp = [b for _o, t, _f, b in m.iter_records(m.read_plugin_bytes(str(df / m.MULTI_PATCH_NAME))) if t == "NPC_"]
    assert len(mp) == 1 and b"missing_item" not in mp[0]                # the Multipatch's override drops it
    out = capsys.readouterr().out
    assert "by the Multipatch, later in this run" in out and "run --multipatch" not in out
    assert "1 dangling reference(s) fixed (removed or redirected) in 1 record(s); 0 report-only" in out


def test_master_dialogue_fix_goes_through_the_patch_without_asking(df, monkeypatch, capsys):
    monkeypatch.setattr("builtins.input", lambda _prompt: pytest.fail("asked a question"))
    base = df / "Base.esm"
    target = df / m.PATCH_NAME
    topic = rec("DIAL", sub("NAME", z("example")) + sub("DATA", b"\0"))
    fields = sub("INAM", z("response")) + sub("PNAM", b"\0") + sub("NNAM", b"\0")
    line = "Journal missing_quest 10"
    original_master = plugin(base, [], [topic, rec("INFO", fields + sub("BNAM", z(line)))])
    fix(df, [base.name])
    out = capsys.readouterr().out
    assert "existing build retained" not in out and "Fix - Base.esm" in out
    assert base.read_bytes() == original_master                          # a master is fixed in the patch only
    assert m.FIX_TAG.encode() in target.read_bytes()


def test_identical_patch_refreshes_play_inputs_without_rewriting(df, monkeypatch):
    monkeypatch.setattr(m.MH, "WROTE", [])
    path = df / m.PLACE_PATCH_NAME
    patch.write_patch(str(path), [], [], [], extra=[misc("existing")])
    before = path.read_bytes(), path.stat().st_mtime_ns
    m.MH.WROTE.clear()
    patch.write_patch(str(path), [], [], [], extra=[misc("existing")])
    assert (path.read_bytes(), path.stat().st_mtime_ns) == before
    assert not list(m.backup_candidates(str(path)))
    assert m.MH.WROTE == [str(df)]
