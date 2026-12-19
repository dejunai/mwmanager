"""Regression tests for the security fixes in the misc module group (CodeRabbit findings)."""
import os
import re
import struct
import time
import zipfile

import pytest

from conftest import _load, plugin, rec, sub, z, tes3

LF = _load("lua_fingerprint")
MC = _load("mwdialog_mastercheck")
MP = _load("mwdialog_multipatch")
MS = _load("mwdialog_staged")
MSV = _load("mwdialog_saves")
Q = _load("mwdialog_quests")
RD = _load("mwdialog_redundant")
RP = _load("mwdialog_report")
T3 = _load("mwdialog_tes3")
TD = _load("tes3diff")
LFIX = _load("mwdialog_luafix")


# ---------------------------------------------------------------------------------------------- F-030
def test_quest_rules_skips_an_empty_topic_without_looping():
    infos = [
        {"plugin": "Bad.esm", "topic": "", "kind": 0, "actor": "giver", "conds": ["04JX3q_note"],
         "result": "Journal q_note 10", "text": "hello", "index": None, "finished": False, "restart": False},
        {"plugin": "Bad.esm", "topic": "", "kind": 4, "actor": "", "conds": [], "result": "Journal q_note 10",
         "text": "", "index": 10, "finished": True, "restart": False},
    ]
    assert Q.quest_rules(infos, [])["topics"] == {}


# ---------------------------------------------------------------------------------------------- F-016
def test_replace_bytes_does_not_write_through_a_planted_temp_link(tmp_path):
    target = tmp_path / "main.lua"
    target.write_bytes(b"old")
    outside = tmp_path / "outside.txt"
    outside.write_bytes(b"safe")
    planted = tmp_path / "main.lua.ctstmp"
    os.link(outside, planted)                      # a pre-made link under the old predictable temp name
    MS.replace_bytes(str(target), b"new")
    assert target.read_bytes() == b"new"
    assert outside.read_bytes() == b"safe"
    assert planted.read_bytes() == b"safe"


# ---------------------------------------------------------------------------------------------- F-017
def test_safe_write_bytes_does_not_write_through_a_planted_temp_link(tmp_path):
    target = tmp_path / "thing.dds"
    target.write_bytes(b"old")
    outside = tmp_path / "outside.bin"
    outside.write_bytes(b"safe")
    os.link(outside, tmp_path / "thing.dds.mwdtmp")
    T3.safe_write_bytes(str(target), b"new")
    assert target.read_bytes() == b"new"
    assert outside.read_bytes() == b"safe"


def test_safe_write_bytes_in_place_removes_its_temp_and_keeps_the_hard_link(tmp_path):
    target = tmp_path / "thing.dds"
    target.write_bytes(b"old")
    other = tmp_path / "other_link"
    os.link(target, other)
    T3.safe_write_bytes(str(target), b"new")
    assert target.read_bytes() == b"new" and other.read_bytes() == b"new"
    assert not [n for n in os.listdir(tmp_path) if n.endswith(".mwdtmp")]


def test_safe_write_bytes_refuses_a_symlinked_target(tmp_path):
    outside = tmp_path / "outside.bin"
    outside.write_bytes(b"safe")
    target = tmp_path / "thing.dds"
    try:
        os.symlink(str(outside), str(target))
    except (OSError, NotImplementedError):
        pytest.skip("no file symlinks here")
    with pytest.raises(OSError):
        T3.safe_write_bytes(str(target), b"new")
    assert outside.read_bytes() == b"safe"


# ---------------------------------------------------------------------------------------------- F-018
def test_discovered_relative_tes3conv_is_returned_absolute(tmp_path, monkeypatch):
    exe = tmp_path / "tes3conv"
    exe.write_text("#!/bin/sh\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    found = TD.find_tes3conv(explicit="./tes3conv", environ={"TES3CONV": "off"})
    assert found == exe.resolve() and found.is_absolute()
    found2 = TD.find_tes3conv(environ={}, which=lambda _n: "./tes3conv", vendored=[], search_dirs=[])
    assert found2 == exe.resolve() and found2.is_absolute()


# ---------------------------------------------------------------------------------------------- F-012
def test_archive_member_reads_have_a_budget(tmp_path, monkeypatch):
    data = tes3([("Morrowind.esm", 1)], 0) + rec("MISC", sub("NAME", z("thing")))
    arc = tmp_path / "Mod.zip"
    with zipfile.ZipFile(arc, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("Fooland.esp", data)
    got = MC.plugins_in_archive(str(arc), "Fooland.esp")
    assert got == [("Fooland.esp", data)]
    monkeypatch.setattr(MC, "ARCHIVE_MEMBER_LIMIT", 32)
    assert MC.plugins_in_archive(str(arc), "Fooland.esp") == []


# ---------------------------------------------------------------------------------------------- F-013
def test_beast_pose_model_paths_must_stay_plain():
    assert not MP._safe_pose_model("..\\..\\evil.nif")
    assert not MP._safe_pose_model("C:\\evil.nif")
    assert not MP._safe_pose_model("\\evil.nif")
    assert not MP._safe_pose_model("a/../b.nif")
    assert MP._safe_pose_model("base_animkna.nif")
    assert MP._safe_pose_model("meshes\\r\\base_animkna_x.nif")


def test_write_beast_pose_files_refuses_to_escape_the_pose_folder(tmp_path):
    df = tmp_path / "Data Files"
    (df / "Meshes").mkdir(parents=True)
    fixes = [{"files": {"..\\evil_animkna.nif": b"bad",
                        "mwdialog_beastpose\\ok_animkna.nif": b"good"}}]
    made = MP.write_beast_pose_files(str(df), fixes)
    assert made == ["meshes\\mwdialog_beastpose\\ok_animkna.nif"]
    assert not (df / "evil_animkna.nif").exists()
    assert (df / "Meshes" / "mwdialog_beastpose" / "ok_animkna.nif").read_bytes() == b"good"


# ---------------------------------------------------------------------------------------------- F-014
def test_cell_uses_ignores_oversized_identifier_lengths():
    body = b"FRMR\x04\x00\x00\x00....NAME" + struct.pack("<I", 0xFFFFFFF0) + b"x" * 200
    out = set()
    RD._cell_uses(body, out)
    assert out == set()
    good = b"FRMR\x04\x00\x00\x00....NAME" + struct.pack("<I", 5) + b"abcde"
    out2 = set()
    RD._cell_uses(good, out2)
    assert out2 == {b"abcde"}


# ---------------------------------------------------------------------------------------------- F-031
def test_read_checked_masters_rejects_an_impossible_header_length(tmp_path):
    tiny = tmp_path / "tiny.esp"
    tiny.write_bytes(b"TES3" + struct.pack("<III", 0xFFFFFF00, 0, 0))
    with pytest.raises(RD.FormatError):
        RD.read_checked_masters(str(tiny))
    ok = tmp_path / "ok.esp"
    ok.write_bytes(tes3([("A.esm", 1)]))
    assert RD.read_checked_masters(str(ok)) == ["A.esm"]


# ---------------------------------------------------------------------------------------------- F-032
def test_path_regex_unc_and_extended_unc_are_equivalent():
    rx_plain = re.compile(RP._path_regex(r"\\server\share\mods"), re.I)
    rx_ext = re.compile(RP._path_regex(r"\\?\UNC\server\share\mods"), re.I)
    for s in (r"\\server\share\mods", r"\\?\UNC\server\share\mods"):
        assert rx_plain.search(s) and rx_ext.search(s)
    assert not rx_plain.search(r"\\server\share\mods2")


def test_scrubber_removes_the_extended_unc_spelling():
    sc = RP.Scrubber(r"C:\Games\Morrowind", staging=[r"\\server\share\mods"])
    for src in (r"\\server\share\mods\A\x.lua", r"\\?\UNC\server\share\mods\A\x.lua"):
        got, n = sc.scrub(src)
        assert got.startswith("<STAGING>") and n
    got, _ = sc.scrub(r"\\server\share\mods2\x")
    assert got == r"\\server\share\mods2\x"


# ---------------------------------------------------------------------------------------------- F-033
def test_pad_locals_refuses_absurd_counts():
    subs = [("SLCS", struct.pack("<3I", 1, 0, 0)), ("SLSD", b"\x01\x00")]
    assert MSV.pad_locals(subs, (1, 0, 0), (0xFFFFFFF0, 0, 0)) is None
    assert MSV.paddable("s", (1, 0, 0), {"counts": {"s": (0xFFFFFFF0, 0, 0)}, "scriptfix": {"s"}}) is False
    assert MSV.paddable("s", (1, 0, 0), {"counts": {"s": (2, 0, 0)}, "scriptfix": {"s"}}) is True
    assert MSV.pad_locals(subs, (1, 0, 0), (2, 0, 0)) is not None


# ---------------------------------------------------------------------------------------------- F-002
def test_extract_events_is_fast_on_unclosed_register_calls():
    bad = "event.register('x', " + " " * 2000 + "{" + "a" * 20000
    t = time.perf_counter()
    assert LF.extract_events(bad) == []
    assert time.perf_counter() - t < 1.0
    src = '-- event.register("commented", cb)\n' \
          'event.register("playItemSound", cb, { filter = tes3.player })'
    assert LF.extract_events(src) == [{"event": "playItemSound", "filter": "tes3.player"}]


# ---------------------------------------------------------------------------------------------- F-029
def test_luafix_write_in_place_refuses_a_symlinked_folder(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "main.lua").write_bytes(b"old")
    mod = tmp_path / "Staging" / "Mod"
    mod.mkdir(parents=True)
    link = mod / "sub"
    try:
        os.symlink(str(outside), str(link), target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("no directory symlinks here")
    with LFIX.MS.staged_run(str(tmp_path / "Staging"), str(tmp_path)):
        with pytest.raises(OSError):
            LFIX.write_in_place(str(link / "main.lua"), b"new")
    assert (outside / "main.lua").read_bytes() == b"old"


def test_luafix_write_in_place_keeps_a_plain_hard_link(tmp_path):
    a = tmp_path / "Mod" / "main.lua"
    a.parent.mkdir()
    a.write_bytes(b"old")
    b = tmp_path / "other.lua"
    os.link(a, b)
    LFIX.write_in_place(str(a), b"new")
    assert b.read_bytes() == b"new" and os.path.samefile(a, b)


def test_luafix_restore_refuses_a_symlinked_target(tmp_path):
    root = tmp_path / "Mod" / "MWSE" / "mods" / "x"
    root.mkdir(parents=True)
    p = root / "main.lua"
    outside = tmp_path / "outside.lua"
    outside.write_bytes(b"patched")
    try:
        os.symlink(str(outside), str(p))
    except (OSError, NotImplementedError):
        pytest.skip("no file symlinks here")
    backup = tmp_path / "b"
    backup.write_bytes(b"orig")
    op = {"luafix": str(p), "backup": str(backup), "before": LFIX.sha(b"orig"), "after": LFIX.sha(b"patched")}
    ok, msg = LFIX.restore_op(op)
    assert not ok and "link" in msg
    assert outside.read_bytes() == b"patched"
