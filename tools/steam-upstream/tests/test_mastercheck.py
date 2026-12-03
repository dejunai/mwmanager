"""Master mismatch guard: a patch made for a different master (or another version of it) than the installed one."""
import json
import os
import struct
import zipfile

import pytest

from conftest import m, plugin, rec, sub, z, misc

mc = m.mastercheck_module()


def cache_file(g):
    """mwdialog_mastercheck_cache.json: where the tools keep their caches, never in the game folder itself."""
    import pathlib
    return pathlib.Path(mc.MP.cache_path(str(g), mc.CACHE_FILE))


def cont(id_, items, script=None):
    b = sub("NAME", z(id_)) + sub("MODL", z("m\\box.nif")) + sub("CNDT", struct.pack("<f", 10.0))
    b += sub("FLAG", struct.pack("<I", 8))
    if script:
        b += sub("SCRI", z(script))
    for it in items:
        b += sub("NPCO", struct.pack("<i", 1) + it.encode().ljust(32, b"\0"))
    return rec("CONT", b)


@pytest.fixture
def game(tmp_path):
    g = tmp_path / "Morrowind"
    df = g / "Data Files"
    df.mkdir(parents=True)
    (g / "Morrowind.ini").write_text("[Game Files]\n")
    plugin(df / "Morrowind.esm", [], [misc("gold_001")])
    plugin(df / "Fooland.esp", [("Morrowind.esm", os.path.getsize(df / "Morrowind.esm"))],
           [misc(f"zz_{c}") for c in "abcdef"])
    return g, df


def run(df, *extra, plugins=("Morrowind.esm", "Fooland.esp", "Fooland Patch.esp")):
    return m.main([str(df), "--plugins", *plugins, "--no-vortex", "--no-archive-lookup",
                   "--fix-log", str(df.parent / "mwdialog_fixes.log")] + list(extra))


def header(path):
    return mc.header_masters(open(path, "rb").read())


def verdicts(g):
    return json.load(open(cache_file(g)))["verdicts"]


def test_different_mod_is_not_synced_or_stripped_and_can_be_disabled(game, capsys):
    g, df = game
    mor = os.path.getsize(df / "Morrowind.esm")
    plugin(df / "Fooland Patch.esp", [("Morrowind.esm", mor), ("Fooland.esp", 123456)],
           [cont("pt_box", ["zz_x", "zz_y", "zz_q", "zz_w"], script="zz_boxscript")])
    run(df, "--fix", "--yes")
    out = capsys.readouterr().out
    v = verdicts(g)["fooland patch.esp|fooland.esp"]
    assert v["kind"] == "different mod" and v["confidence"] >= 0.75
    assert "made for a different 'Fooland.esp'" in out and "not synced" in out
    assert dict(header(df / "Fooland Patch.esp"))["Fooland.esp"] == 123456            # header left as evidence
    data = open(df / "Fooland Patch.esp", "rb").read()
    assert b"zz_q" in data                                                      # dead references kept
    # the original size was noted before anything could rewrite it
    rec_ = json.load(open(g / mc.SIZES_RECORD))
    assert rec_["fooland patch.esp"]["masters"]["fooland.esp"]["original"] == 123456
    run(df, "--disable-mismatched")
    order = [x.strip() for x in (g / m.LOAD_ORDER_FILE).read_text().splitlines() if x.strip() and x[0] != ";"]
    assert "Fooland.esp" in order and "Fooland Patch.esp" not in order
    assert "taken out of the load order" in (g / "mwdialog_fixes.log").read_text()


def test_different_mod_whose_header_was_synced_before_is_kept_in_step(game, capsys):
    """Telvanni Teleport Network_TR.ESP / Sky_Main_greeting.esp: synced on an earlier run, then the master was
    reinstalled at another size. The header holds our earlier sync, not the size the plugin was saved with (that
    is in the fix log), so it is no evidence: it is synced again and the game does not warn."""
    g, df = game
    mor = os.path.getsize(df / "Morrowind.esm")
    plugin(df / "Fooland Patch.esp", [("Morrowind.esm", mor), ("Fooland.esp", 123456)],
           [cont("pt_box", ["zz_x", "zz_y", "zz_q", "zz_w"], script="zz_boxscript")])
    (g / "mwdialog_fixes.log").write_text(
        "Fooland Patch.esp: master 'Fooland.esp' has changed size since this plugin was saved; the game warns at "
        "startup -> synced the size recorded for 'Fooland.esp' (111111 -> 123456); its references all line up "
        "with the current master\n", encoding="utf-8")
    run(df, "--fix", "--yes", "--sync-master-sizes")
    out = " ".join(capsys.readouterr().out.split())
    v = verdicts(g)["fooland patch.esp|fooland.esp"]
    assert v["kind"] == "different mod" and v["original_size"] == 111111 and v["size_source"] == "fix log"
    assert "made for a different 'Fooland.esp'" in out
    assert dict(header(df / "Fooland Patch.esp"))["Fooland.esp"] == os.path.getsize(df / "Fooland.esp")   # synced
    assert "the header held an earlier sync" in (g / "mwdialog_fixes.log").read_text(encoding="utf-8")


def test_header_size_rewritten_needs_a_known_original_that_differs():
    f = m.header_size_rewritten
    assert f({"original_size": 1, "size_source": "fix log"}, 2)
    assert f({"original_size": 1, "size_source": mc.SIZES_RECORD}, 2)
    assert not f({"original_size": 2, "size_source": "fix log"}, 2)          # the header is the original
    assert not f({"original_size": 1, "size_source": "header"}, 2)
    assert not f({"original_size": None, "size_source": None}, 2) and not f(None, 2)


def test_other_version_is_reported_and_synced_as_before(game, capsys):
    g, df = game
    mor = os.path.getsize(df / "Morrowind.esm")
    plugin(df / "Fooland Patch.esp", [("Morrowind.esm", mor), ("Fooland.esp", 123456)],
           [cont("pt_box", ["zz_a", "zz_b", "zz_c", "zz_gone"])])
    run(df, "--fix", "--yes", "--sync-master-sizes", "--min-severity", "INFO")
    out = " ".join(capsys.readouterr().out.split())
    v = verdicts(g)["fooland patch.esp|fooland.esp"]
    assert v["kind"] == "other version" and v["confidence"] < 0.75 and v["misses"] == ["zz_gone"]
    assert "INFO made for another version of 'Fooland.esp'" in out           # stays enabled: nothing to act on
    assert dict(header(df / "Fooland Patch.esp"))["Fooland.esp"] == os.path.getsize(df / "Fooland.esp")   # synced


def test_merged_master_guard_uses_input_masters_and_names(game, capsys):
    g, df = game
    mor = os.path.getsize(df / "Morrowind.esm")
    foo = os.path.getsize(df / "Fooland.esp")
    good = cont("good_box", ["zz_a"])
    unrelated = cont("other_box", ["zz_unrelated_" + str(i) for i in range(10)])
    plugin(df / "Good.esp", [("Morrowind.esm", mor), ("Fooland.esp", foo)], [good])
    plugin(df / "Other.esp", [("Morrowind.esm", mor)], [unrelated])
    merge = m.AUTO_MERGE_NAME
    plugin(df / merge, [("Morrowind.esm", mor), ("Fooland.esp", foo)], [good, unrelated])
    (g / m.MERGE_RECORD).write_text(f"[{merge}]\nGood.esp\nOther.esp\n")
    run(df, plugins=("Morrowind.esm", "Fooland.esp", merge))
    assert verdicts(g).get("good.esp|fooland.esp") is None
    assert "made for a different 'Fooland.esp'" not in capsys.readouterr().out
    bad = cont("bad_box", ["zz_missing_" + str(i) for i in range(10)])
    plugin(df / "Bad.esp", [("Morrowind.esm", mor), ("Fooland.esp", 123456)], [bad])
    plugin(df / merge, [("Morrowind.esm", mor), ("Fooland.esp", foo)], [good, bad])
    (g / m.MERGE_RECORD).write_text(f"[{merge}]\nGood.esp\nBad.esp\n")
    run(df, plugins=("Morrowind.esm", "Fooland.esp", merge))
    out = capsys.readouterr().out
    assert "=== Bad.esp ===" in out and "merged into" in out
    assert verdicts(g)["bad.esp|fooland.esp"]["kind"] == "different mod"


def test_auto_merge_rejects_mismatched_input(game, capsys):
    g, df = game
    mor = os.path.getsize(df / "Morrowind.esm")
    for n in ("Good A.esp", "Good B.esp"):
        plugin(df / n, [("Morrowind.esm", mor)], [misc(n.replace(" ", "_"))])
    plugin(df / "Bad.esp", [("Morrowind.esm", mor), ("Fooland.esp", 123456)],
           [cont("bad_box", ["zz_missing_" + str(i) for i in range(10)])])
    run(df, "--auto-merge", "--dry-run", "--yes",
        plugins=("Morrowind.esm", "Fooland.esp", "Good A.esp", "Good B.esp", "Bad.esp"))
    out = capsys.readouterr().out
    assert "+ Good A.esp" in out and "+ Good B.esp" in out
    assert "+ Bad.esp" not in out and "master mismatch: Fooland.esp" in out


def test_master_named_in_the_file_name_and_removed_refs_from_the_log(game):
    g, df = game
    # no masters at all (tes3cmd-made patch); a --fix already removed the references Fooland.esp doesn't have
    plugin(df / "Fooland Patch.esp", [], [cont("pt_box", ["zz_a"])])
    (g / "mwdialog_backup").mkdir()
    (g / "mwdialog_backup" / "fixes.archive.txt").write_text(
        "".join(f"Fooland Patch.esp: CONT 'pt_box': inventory item 'zz_{x}' doesn't exist -> remove it from the inventory\n"
                for x in ("p", "q", "r", "s", "t")))
    run(df)
    v = verdicts(g)["fooland patch.esp|fooland.esp"]
    assert v["why"] == "named in the file name"
    assert v["kind"] == "different mod" and sorted(v["misses"]) == [f"zz_{x}" for x in "pqrst"]


def test_sync_line_in_the_log_gives_the_original_size_and_parsing_is_incremental(game, tmp_path):
    g, df = game
    log = g / "mwdialog_fixes.log"
    log.write_text("\n==== 2026-11-01 10:00:00 ====\n"
                   "Fooland Patch.esp: master 'Fooland.esp' has changed size since this plugin was saved; the game warns at "
                   "startup -> synced the size recorded for 'Fooland.esp' (111 -> 222); its references all line up\n")
    cache = {}
    f1 = mc.log_facts(str(g), cache)
    assert f1["syncs"]["fooland patch.esp"]["fooland.esp"] == [111, 222]
    off = cache["logs"][os.path.normcase(os.path.abspath(log))]["offset"]
    with open(log, "a") as f:
        f.write("Fooland Patch.esp: master 'Fooland.esp' has changed size since this plugin was saved; the game warns "
                "at startup -> synced the size recorded for 'Fooland.esp' (222 -> 333); ok\n"
                "Bar.esp: [cell X] door: changes reference #5 in master 'Fooland.esp', which no longer exists there "
                "-> removed the reference\n")
    seen = []
    real = mc._merge_line
    mc._merge_line = lambda facts, line: (seen.append(line), real(facts, line))
    try:
        f2 = mc.log_facts(str(g), cache)
    finally:
        mc._merge_line = real
    assert len(seen) == 2                                    # only the new lines were read
    assert f2["syncs"]["fooland patch.esp"]["fooland.esp"] == [111, 333]     # the oldest value is the original
    assert f2["refgone"]["bar.esp"]["fooland.esp"] == 1
    assert cache["logs"][os.path.normcase(os.path.abspath(log))]["offset"] > off
    # a rotated log (head cut) is parsed again from the start
    log.write_text("Fooland Patch.esp: x -> synced the size recorded for 'Fooland.esp' (444 -> 555); ok\n")
    assert mc.log_facts(str(g), cache)["syncs"]["fooland patch.esp"]["fooland.esp"] == [444, 555]


def test_rewritten_header_original_from_the_download_archive(game, tmp_path):
    g, df = game
    mor = os.path.getsize(df / "Morrowind.esm")
    foo = os.path.getsize(df / "Fooland.esp")
    recs = [cont("pt_box", ["zz_a", "zz_b", "zz_c", "zz_d"])]
    # as downloaded: saved against a Fooland.esp of another size; installed: header rewritten to the current size
    orig = plugin(tmp_path / "orig.esp", [("Morrowind.esm", mor), ("Fooland.esp", 999)], recs)
    plugin(df / "Fooland Patch.esp", [("Morrowind.esm", mor), ("Fooland.esp", foo)], recs)
    (g / "mwdialog_fixes.log").write_text("Fooland Patch.esp: x -> synced the size recorded for 'Morrowind.esm' (1 -> 2)\n")
    staging, dl = tmp_path / "staging", tmp_path / "dl"
    (staging / "Fooland Patch-123-1-0-1700000000").mkdir(parents=True)
    (staging / "Fooland Patch-123-1-0-1700000000" / "Fooland Patch.esp").write_bytes(open(df / "Fooland Patch.esp", "rb").read())
    dl.mkdir()
    with zipfile.ZipFile(dl / "Fooland Patch-123-1-0-1700000000.zip", "w") as zf:
        zf.writestr("00 Core/Fooland Patch.esp", orig)
    m.main([str(df), "--plugins", "Morrowind.esm", "Fooland.esp", "Fooland Patch.esp", "--no-vortex",
            "--vortex-dir", str(staging), "--vortex-downloads", str(dl), "--fix-log", str(g / "mwdialog_fixes.log")])
    cache = json.load(open(cache_file(g)))
    assert any(c["masters"][1] == ["Fooland.esp", 999] for v in cache["archives"].values() for c in v)
    v = cache["verdicts"].get("fooland patch.esp|fooland.esp")
    # all its references line up: a matching master (just another size) is not reported as a mismatch
    assert v is None


def test_unrelated_archive_copy_is_not_used(game, tmp_path):
    _g, df = game
    installed = open(df / "Fooland.esp", "rb").read()
    other = plugin(tmp_path / "other.esp", [], [misc("completely_different")])
    dl = tmp_path / "dl"
    dl.mkdir()
    with zipfile.ZipFile(dl / "Fooland-999-1-0.zip", "w") as zf:
        zf.writestr("Fooland.esp", other)
    assert mc.original_from_archive("Fooland.esp", installed, "Fooland-999-1-0", str(dl), {}) is None


def test_assess_scores():
    prof = {"ids": {"zz_a", "zz_b", "zz_c", "zz_d"}, "dials": set(), "prefixes": {"zz"}}
    facts = lambda refs: {"defs": set(), "refs": set(refs), "dials": set(), "links": []}
    assert mc.assess(facts(["zz_a", "zz_b"]), prof, set())[1] == "matches"
    c, k, _ = mc.assess(facts(["zz_a", "zz_b", "zz_c", "zz_x"]), prof, set())
    assert k == "other version" and c == 0.25
    c, k, _ = mc.assess(facts(["zz_x", "zz_y", "zz_w", "zz_v"]), prof, set())
    assert k == "different mod" and c == 1.0
    # saved against a master of exactly the installed size: a few misses make it "other version" at most
    c, k, info = mc.assess(facts(["zz_x", "zz_y", "zz_w", "zz_v"]), prof, set(), original_size=5, installed_size=5)
    assert k == "other version" and c < mc.DIFFERENT_AT and info["size"] == "same size"
    many = [f"zz_m{i}" for i in range(9)] + ["zz_a", "zz_b", "zz_c"]          # 9 of 12 missing: 75%
    assert mc.assess(facts(many), prof, set())[1] == "different mod"
    assert mc.assess(facts(many), prof, set(), original_size=5, installed_size=5)[1] == "other version"
    # ... unless the misses are overwhelming (>= 90% of them, at least 8)
    c, k, _ = mc.assess(facts([f"zz_m{i}" for i in range(10)]), prof, set(), original_size=5, installed_size=5)
    assert k == "different mod" and c == 1.0
    assert mc.assess(facts([f"zz_m{i}" for i in range(7)]), prof, set(), original_size=5, installed_size=5)[1] \
        == "other version"
    # a different size keeps the plain verdict
    assert mc.assess(facts(["zz_x", "zz_y", "zz_w", "zz_v"]), prof, set(), original_size=5, installed_size=6)[1] \
        == "different mod"
    # ids defined by some other loaded plugin are not counted against the master
    assert mc.assess(facts(["zz_x"]), prof, {"zz_x"})[2]["total"] == 0


def test_wrapped_fix_log_lines_are_rejoined(tmp_path):
    """Human fix-log lines may wrap at 115 chars; parse_log must rejoin continuations."""
    import mwdialog_text as MT
    log = tmp_path / "mwdialog_fixes.log"
    msg = ("Fooland Patch.esp: master 'Fooland.esp' has changed size since this plugin was saved; "
           "the game warns at startup -> synced the size recorded for 'Fooland.esp' (111 -> 222); "
           "its references all line up")
    with MT.open_log(log, "w") as f:
        f.write("==== 2026-11-01 10:00:00 ====\n")
        f.write("2026-11-01 10:00:00  " + msg + "\n")
    text = log.read_text(encoding="utf-8")
    assert "\n" in text.rstrip() and "synced the size" in text
    facts = mc.parse_log(str(log))["facts"]
    assert facts["syncs"]["fooland patch.esp"]["fooland.esp"] == [111, 222]


@pytest.mark.parametrize("n", [12000, 100000])
def test_large_plugin_matches_its_downloaded_original(tmp_path, n):
    """Every defined ID is kept for the archive copy, so a Tamriel Rebuilt-sized plugin finds its original."""
    data = plugin(tmp_path / "Big.esp", [("Morrowind.esm", 1)], [misc(f"big_{i:06d}") for i in range(n)])
    dl = tmp_path / "dl"
    dl.mkdir()
    with zipfile.ZipFile(dl / "Big-1-1-0.zip", "w") as zf:
        zf.writestr("Big.esp", data)
    cache = {}
    got = mc.original_from_archive("Big.esp", data, "Big-1-1-0", str(dl), cache)
    assert got is not None and len(got["defs"]) == n
    assert cache["archives_version"] == mc.ARCHIVE_CACHE_VERSION
    (key,) = cache["archives"]
    assert key.split("|")[2] == str(os.stat(dl / "Big-1-1-0.zip").st_mtime_ns)          # nanosecond mtime
    # the cached copy (read back, no archive access) gives the same answer
    os.remove(dl / "Big-1-1-0.zip")
    with zipfile.ZipFile(dl / "Big-1-1-0.zip", "w") as zf:
        zf.writestr("Big.esp", data)
    st = os.stat(dl / "Big-1-1-0.zip")
    cache["archives"] = {f"{os.path.normcase(str(dl / 'Big-1-1-0.zip'))}|{st.st_size}|{st.st_mtime_ns}|big.esp":
                         list(cache["archives"].values())[0]}
    assert mc.original_from_archive("Big.esp", data, "Big-1-1-0", str(dl), cache) is not None


def test_unversioned_archive_cache_is_dropped_and_rebuilt(tmp_path):
    data = plugin(tmp_path / "Fooland.esp", [("Morrowind.esm", 1)], [misc("zz_a"), misc("zz_b")])
    dl = tmp_path / "dl"
    dl.mkdir()
    arc = dl / "Fooland-1-1-0.zip"
    with zipfile.ZipFile(arc, "w") as zf:
        zf.writestr("Fooland.esp", data)
    st = os.stat(arc)
    stale = {"archive": str(arc), "entry": "Fooland.esp", "masters": [["Other.esm", 5]],
             "refs": [], "defs": ["zz_a", "zz_b"], "links": []}
    old_key = f"{os.path.normcase(str(arc))}|{st.st_size}|{int(st.st_mtime)}|fooland.esp"
    cache = {"archives": {old_key: [stale]}}                       # written by a build without archives_version
    got = mc.original_from_archive("Fooland.esp", data, "Fooland-1-1-0", str(dl), cache)
    assert got["masters"] == [("Morrowind.esm", 1)]                # read from the archive, not the stale entry
    assert old_key not in cache["archives"] and cache["archives_version"] == mc.ARCHIVE_CACHE_VERSION


def test_archive_cache_round_trips_tagged_and_versioned(tmp_path):
    g = tmp_path / "Morrowind"
    dl = tmp_path / "dl"
    (g / "Data Files").mkdir(parents=True)
    dl.mkdir()
    bases = mc.MP.path_bases(str(g), downloads=str(dl))
    arc = os.path.join(str(dl), "Fooland-1-1-0.zip")
    cache = {"archives_version": mc.ARCHIVE_CACHE_VERSION,
             "archives": {f"{os.path.normcase(arc)}|10|1700000000123456789|fooland.esp":
                          [{"archive": arc, "entry": "Fooland.esp", "masters": [], "refs": [], "defs": [],
                            "links": []}]}}
    path = str(cache_file(g))
    assert mc.save_cache(path, cache, bases) == []
    raw = open(path, encoding="utf-8").read()
    assert str(dl) not in raw and "downloads:" in raw and '"archives_version": 2' in raw
    back = mc.load_cache(path, bases)
    assert back["archives_version"] == mc.ARCHIVE_CACHE_VERSION
    (k,) = back["archives"]
    assert k == f"{os.path.normcase(arc)}|10|1700000000123456789|fooland.esp"


def test_bad_record_does_not_hide_the_rest_of_the_plugin():
    good = misc("zz_after")
    broken_sub = rec("MISC", sub("NAME", z("zz_broken")) + b"MODL" + struct.pack("<I", 999) + b"x")
    from conftest import tes3
    data = tes3([], 3) + misc("zz_before") + broken_sub + good
    f = mc.plugin_facts(data)
    assert {"zz_before", "zz_broken", "zz_after"} <= f["defs"]      # subrecords before the bad size still count
    assert mc._subs(sub("NAME", z("a")) + b"XXXX" + struct.pack("<I", 50)) == [("NAME", b"a\0")]


def test_staging_index_and_profiles_can_be_refreshed(tmp_path):
    st = tmp_path / "staging"
    (st / "ModA").mkdir(parents=True)
    (st / "ModA" / "A.esp").write_bytes(b"x")
    assert mc._staging_index(str(st)).get("a.esp") == "ModA"
    (st / "ModB").mkdir()
    (st / "ModB" / "B.esp").write_bytes(b"x")
    assert mc._staging_index(str(st)).get("b.esp") is None                   # built once per root
    assert mc._staging_index(str(st), refresh=True).get("b.esp") == "ModB"
    p = tmp_path / "M.esm"
    plugin(p, [], [misc("zz_one")])
    assert "zz_one" in mc.master_profile(str(p))["ids"]
    (st / "ModC").mkdir()
    (st / "ModC" / "C.esp").write_bytes(b"x")
    mc.clear_caches()
    assert not mc._PROFILE_MEMO and mc._staging_index(str(st)).get("c.esp") == "ModC"


def test_a_plugin_with_nothing_left_in_a_master_stays_if_it_has_content_of_its_own(game, capsys):
    g, df = game
    mor = os.path.getsize(df / "Morrowind.esm")
    plugin(df / "Fooland Patch.esp", [("Morrowind.esm", mor), ("Fooland.esp", 123456)],
           [cont("pt_box", ["zz_x", "zz_y"])])
    run(df)
    out = " ".join(capsys.readouterr().out.split())
    assert "none of them are left, but it has 1 record(s) and cell(s) of its own, so it stays enabled" in out
    assert "taken out of the load order" not in out and not (g / m.LOAD_ORDER_FILE).exists()


def test_a_plugin_with_nothing_left_and_nothing_of_its_own_is_taken_out_on_every_run(game, capsys, monkeypatch):
    g, df = game
    mor = os.path.getsize(df / "Morrowind.esm")
    plugin(df / "Fooland Patch.esp", [("Morrowind.esm", mor), ("Fooland.esp", 123456)],
           [cont("pt_box", ["zz_x", "zz_y"])])
    real = mc.plugin_facts
    monkeypatch.setattr(mc, "plugin_facts", lambda data: (
        {"defs": set(), "refs": {"zz_x", "zz_y"}, "dials": set(), "links": []} if b"pt_box" in data else real(data)))
    run(df, "--dry-run")
    assert not (g / m.LOAD_ORDER_FILE).exists()                                  # a dry run changes nothing
    run(df)                                                                      # no --disable-mismatched
    out = " ".join(capsys.readouterr().out.split())
    assert "none of its 2 references into 'Fooland.esp' exist any more" in out
    order = [s for s in (g / m.LOAD_ORDER_FILE).read_text().splitlines() if s and not s.startswith(";")]
    assert "Fooland Patch.esp" not in order and "Fooland.esp" in order


def test_a_patch_whose_every_change_is_now_in_the_updated_master_is_taken_out(game, capsys):
    g, df = game
    mor = os.path.getsize(df / "Morrowind.esm")
    plugin(df / "Fooland Patch.esp", [("Morrowind.esm", mor), ("Fooland.esp", 123456)], [misc("zz_a"), misc("zz_b")])
    run(df, "--dry-run")
    assert not (g / m.LOAD_ORDER_FILE).exists()
    run(df)
    out = " ".join(capsys.readouterr().out.split())
    assert "obsolete: 'Fooland.esp' was updated, and all 2 change(s) it makes to 'Fooland.esp' are in the installed" in out
    order = [s for s in (g / m.LOAD_ORDER_FILE).read_text().splitlines() if s and not s.startswith(";")]
    assert "Fooland Patch.esp" not in order and "Fooland.esp" in order


def test_a_patch_with_changes_of_its_own_stays_and_says_how_much_is_in_the_master(game, capsys):
    g, df = game
    mor = os.path.getsize(df / "Morrowind.esm")
    plugin(df / "Fooland Patch.esp", [("Morrowind.esm", mor), ("Fooland.esp", 123456)],
           [misc("zz_a"), misc("pt_own")])
    run(df, "--min-severity", "INFO")
    out = " ".join(capsys.readouterr().out.split())
    assert "INFO 1 of the 1 change(s) it makes to 'Fooland.esp' are already in the updated 'Fooland.esp'" in out
    assert "obsolete" not in out and not (g / m.LOAD_ORDER_FILE).exists()
