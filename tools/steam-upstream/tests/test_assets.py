"""Regression tests for mwdialog_assets.py (I4, I5, I6, M13)."""
import os
import struct

from conftest import _load, ah, m, plugin, rec, records_of, sub, tes3, z


# ---------------------------------------------------------------- I4: --restore-unused
def test_I4_orphaned_and_unused_go_back_into_the_mod(tmp_path):
    g = tmp_path
    data = g / "Data Files"
    data.mkdir()
    mod = g / "staging" / "SomeMod"
    for kind in ("unused", "orphaned"):
        rel = os.path.join("meshes", "x", f"x{kind}.kf")
        dest = m.off_dest(str(mod), kind, "SomeMod.esp", rel)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "w") as f:
            f.write(kind)
        with open(g / ah.UNUSED_RECORD, "a") as f:
            f.write(f"2026-11-11 06:00:00\t{rel}\t{dest}\t{kind}\n")
    ah.restore_unused(str(g), str(data))
    for kind in ("unused", "orphaned"):
        rel = os.path.join("meshes", "x", f"x{kind}.kf")
        staged, deployed = mod / rel, data / rel
        assert staged.read_text() == kind, f"{kind}: not back in the mod folder"
        assert deployed.exists() and os.path.samefile(staged, deployed), f"{kind}: not linked into Data Files"
    assert (g / (ah.UNUSED_RECORD + ".restored")).exists()


def test_I4_failed_line_keeps_the_record(tmp_path, monkeypatch):
    g = tmp_path
    data = g / "Data Files"
    data.mkdir()
    src = g / "elsewhere.kf"
    src.write_text("x")
    with open(g / ah.UNUSED_RECORD, "w") as f:
        f.write(f"t\tmeshes/a.kf\t{src}\tunused\n")
    real = os.replace

    def boom(a, b):
        if str(a) == str(src):
            raise OSError("locked")
        return real(a, b)
    monkeypatch.setattr(os, "replace", boom)
    ah.restore_unused(str(g), str(data))
    assert (g / ah.UNUSED_RECORD).exists()


# ---------------------------------------------------------------- I5: a new original after a mod update
def test_I5_new_original_kept_after_mod_update(tmp_path):
    data = tmp_path / "Data Files"
    (data / "Textures").mkdir(parents=True)
    rel = os.path.join("Textures", "a.dds")
    full = data / rel
    full.write_bytes(b"original v1")
    first = m.backup_asset_original(str(data), rel)
    assert open(first, "rb").read() == b"original v1"
    m.replace_asset_in_place(str(full), b"repaired v1")
    # a second repair run: the file is our repair, so no new copy
    assert m.backup_asset_original(str(data), rel) == first
    # the mod is updated: a new file arrives at the same path
    full.write_bytes(b"original v2")
    second = m.backup_asset_original(str(data), rel)
    assert second != first and open(second, "rb").read() == b"original v2"
    assert open(first, "rb").read() == b"original v1"


def test_I5_replace_in_place_keeps_hard_link(tmp_path):
    a, b = tmp_path / "a.dds", tmp_path / "staged.dds"
    a.write_bytes(b"old")
    os.link(a, b)
    m.replace_asset_in_place(str(a), b"new contents")
    assert b.read_bytes() == b"new contents" and os.path.samefile(a, b)


# ---------------------------------------------------------------- I6: renaming non-ASCII files
def test_I6_only_whole_path_values_change(tmp_path):
    root = tmp_path / "Mod"
    (root / "Meshes" / "x").mkdir(parents=True)
    (root / "Meshes" / "x" / "café.nif").write_bytes(b"NIF")
    book = rec("BOOK", sub("NAME", z("bk")) + sub("MODL", z("x\\café.nif"))
               + sub("TEXT", z("I drank at the café.nif bar; see x\\café.nif")))
    other = rec("MISC", sub("NAME", z("m")) + sub("MODL", z("y\\café.nif")))
    p = root / "Mod.esp"
    plugin(p, [], [book, other])
    msgs = []
    ah.rename_ascii(str(root), str(root / "Meshes" / "x" / "café.nif"), "Meshes/x/café.nif",
                    "Meshes/x/cafe.nif", msgs.append)
    recs = {t: b for _o, t, _f, b in records_of(p)}
    assert m.first_sub(recs["BOOK"], b"MODL") == b"x\\cafe.nif\0"
    assert b"caf\xe9.nif bar; see x\\caf\xe9.nif" in bytes(m.first_sub(recs["BOOK"], b"TEXT"))
    assert m.first_sub(recs["MISC"], b"MODL") == "y\\café.nif".encode("cp1252") + b"\0"
    assert (root / "Meshes" / "x" / "cafe.nif").exists()


def test_I6_script_text_full_path_changes():
    scpt = rec("SCPT", sub("SCHD", b"s".ljust(52, b"\0")) + sub("SCTX", b'PlaySound3D "x\\caf\xe9.wav"'))
    data = tes3(count=1) + scpt
    new, hits = ah.plugin_path_rename(data, [(b"x\\caf\xe9.wav", b"x\\cafe.wav"), (b"sound\\x\\caf\xe9.wav",
                                                                                 b"sound\\x\\cafe.wav")])
    assert hits == 1 and b'"x\\cafe.wav"' in new


def test_I6_model_naming_the_file_blocks_rename(tmp_path):
    root = tmp_path / "Mod"
    (root / "Meshes").mkdir(parents=True)
    (root / "Meshes" / "a.nif").write_bytes(b"NetImmerse\x00\x00\x00textures\\caf\xe9.dds\x00")
    assert ah._models_naming(b"caf\xe9.dds", str(root))
    assert not ah._models_naming(b"th\xe9.dds", str(root))


# ---------------------------------------------------------------- M13: DX10 alpha
def dx10_head(dxgi, alpha_mode=0):
    head = bytearray(148)
    head[:4] = b"DDS "
    head[84:88] = b"DX10"
    struct.pack_into("<I", head, 128, dxgi)
    struct.pack_into("<I", head, 144, alpha_mode)
    return bytes(head)


def test_M13_dx10_alpha_detection():
    assert ah.dx10_has_alpha(dx10_head(71)) is False      # BC1
    assert ah.dx10_has_alpha(dx10_head(98)) is True       # BC7
    assert ah.dx10_has_alpha(dx10_head(98, 3)) is False   # BC7, opaque
    assert ah.dx10_has_alpha(b"DDS ") is True             # unknown: keep alpha


def test_check_folder_leaves_a_plain_wav_alone(tmp_path):
    # the game does not fall back from a missing .wav to an .mp3: no conversion until plugins are repathed
    import struct
    fmt = struct.pack("<HHIIHH", 1, 1, 44100, 88200, 2, 16)              # mono, 44.1 kHz, 16-bit PCM
    wav = b"RIFF" + struct.pack("<I", 36) + b"WAVE" + b"fmt " + struct.pack("<I", 16) + fmt + b"data" + b"\0" * 4
    (tmp_path / "Sound" / "fx").mkdir(parents=True)
    (tmp_path / "Sound" / "fx" / "a.wav").write_bytes(wav)
    issues, fixes = ah.check_folder(str(tmp_path), m, str(tmp_path / "Data Files"))
    assert [f for f in fixes if f[0] == "snd"] == []


# the splash rule (TGA only, at most 1024 wide, RLE) is in test_splash_screens.py


def test_apply_folder_turns_a_wav_into_a_same_stem_mp3_and_keeps_the_wav_in_off(tmp_path, monkeypatch):
    import struct
    import subprocess
    fmt = struct.pack("<HHIIHH", 1, 1, 44100, 88200, 2, 16)
    wav = b"RIFF" + struct.pack("<I", 36) + b"WAVE" + b"fmt " + struct.pack("<I", 16) + fmt + b"data" + b"\0" * 4
    sound = tmp_path / "mod" / "Sound" / "fx"
    sound.mkdir(parents=True)
    (sound / "a.wav").write_bytes(wav)
    fixes = [("snd", str(sound / "a.wav"), "Sound\\fx\\a.wav", {"mp3": True})]

    def fake(cmd, **_kw):
        open(cmd[-1], "wb").write(b"ID3mp3 audio")
        return subprocess.CompletedProcess(cmd, 0, "", "")
    monkeypatch.setattr(ah, "find_ffmpeg", lambda: "ffmpeg.exe")
    monkeypatch.setattr(ah.subprocess, "run", fake)
    done, skipped = ah.apply_folder(str(tmp_path / "mod"), fixes, m, str(tmp_path), "mod")
    assert (done, skipped) == (1, [])
    assert (sound / "a.mp3").read_bytes() == b"ID3mp3 audio" and not (sound / "a.wav").exists()
    assert list((tmp_path / "mod" / "Off").rglob("a.wav"))                    # the original is kept


def test_check_folder_survives_a_non_ascii_name_that_is_not_utf8_in_cp1252(tmp_path):
    # Tamriel Rebuilt: os.path.basename on the cp1252 bytes raised UnicodeDecodeError and stopped the mod's check
    (tmp_path / "Textures" / "x").mkdir(parents=True)
    (tmp_path / "Textures" / "x" / "café.tga").write_bytes(b"\0" * 12 + struct.pack("<HH", 64, 64) + b"\x20\0px")
    issues, _fixes = ah.check_folder(str(tmp_path), m, str(tmp_path / "Data Files"))
    assert any("non-ASCII" in i[2] for i in issues)


# ---------------------------------------------------------------- broken models: a link past the header's count
def _nif(count, child):
    """A header claiming `count` blocks, then one NiNode with one child link and one NiTriShape."""
    def s(b):
        return struct.pack("<I", len(b)) + b
    node = s(b"NiNode") + s(b"Root") + b"\0" * 8 + b"\0" * (2 + 52 + 12) + struct.pack("<II", 0, 0) + struct.pack("<Ii", 1, child)
    shape = s(b"NiTriShape") + s(b"Mesh") + b"\0" * 8 + b"\0" * (2 + 52 + 12) + struct.pack("<II", 0, 0) + struct.pack("<i", -1)
    return ah.NIF_HEAD + b"\n" + struct.pack("<II", 0x04000002, count) + node + shape


def test_nif_links_past_end():
    assert ah.nif_links_past_end(_nif(2, 1)) is None                 # the child is block 1 of 2: fine
    assert ah.nif_links_past_end(_nif(2, 7)) == [2, 7]                # the child is past the end: the game crashes
    assert ah.nif_links_past_end(_nif(2, -5)) is None                 # a mislaid block's bytes: not a link
    assert ah.nif_links_past_end(b"not a model") is None


def test_tidy_moves_a_broken_model_out_and_announces_it(tmp_path, capsys):
    mod = tmp_path / "mod"
    (mod / "Meshes" / "x").mkdir(parents=True)
    (mod / "Meshes" / "x" / "bad.nif").write_bytes(_nif(2, 7))
    (mod / "Meshes" / "x" / "good.nif").write_bytes(_nif(2, 1))
    ah.BROKEN_MODELS.clear()
    issues, fixes = ah.check_folder(str(mod), m, str(tmp_path / "Data Files"))
    assert [(f[0], f[2]) for f in fixes] == [("brokenout", "Meshes\\x\\bad.nif")]
    ah.apply_folder(str(mod), fixes, m, str(tmp_path), "mod")
    assert not (mod / "Meshes" / "x" / "bad.nif").exists()                  # no stand-in: the next mod's copy wins
    assert (mod / "Off" / "mod" / "broken" / "Meshes" / "x" / "bad.nif").read_bytes() == _nif(2, 7)
    ah.broken_models_notice()
    err = capsys.readouterr().err
    assert "1 broken model(s)" in err and "Meshes\\x\\bad.nif" in err and not ah.BROKEN_MODELS


def test_tidy_removes_the_stand_in_fix_put_over_a_broken_model(tmp_path, monkeypatch):
    # --full puts a stand-in in place (through Vortex's hard link, so it lands in the mod); tidy then takes it
    # out so that the next mod's copy of the model wins
    monkeypatch.setattr(m, "stand_in_bytes", lambda rel: _nif(2, 1))      # the real one is a game file
    mod = tmp_path / "mod"
    rel = os.path.join("Meshes", "x", "bad.nif")
    (mod / "Meshes" / "x").mkdir(parents=True)
    (mod / rel).write_bytes(m.stand_in_bytes(rel))
    (mod / "Off" / "mod" / "broken" / "Meshes" / "x").mkdir(parents=True)
    (mod / "Off" / "mod" / "broken" / rel).write_bytes(_nif(2, 7))
    issues, fixes = ah.check_folder(str(mod), m, str(tmp_path / "Data Files"))
    assert [(f[0], f[3]) for f in fixes] == [("brokenout", "stand-in")]
    ah.apply_folder(str(mod), fixes, m, str(tmp_path), "mod")
    assert not (mod / rel).exists() and (mod / "Off" / "mod" / "broken" / rel).read_bytes() == _nif(2, 7)


def test_I6_a_master_is_never_edited_and_a_file_it_names_is_still_renamed(tmp_path):
    """We never edit an .esm: rename_ascii leaves the mod's master as it is, and journals an override
    for the ESM fixes patch so the renamed file is still named."""
    root = tmp_path / "Mod"
    (root / "Meshes" / "x").mkdir(parents=True)
    (root / "Meshes" / "x" / "caf\u00e9.nif").write_bytes(b"NIF")
    master = root / "Mod.esm"
    plugin(master, [], [rec("MISC", sub("NAME", z("m")) + sub("MODL", z("x\\caf\u00e9.nif")))])
    before = master.read_bytes()
    assert ah._own_masters_naming("x\\caf\u00e9.nif".encode("cp1252"), str(root)) == ["Mod.esm"]
    assert ah._own_masters_naming(b"x\\other\xe9.nif", str(root)) == []
    issues, fixes = ah.check_folder(str(root), m, str(tmp_path / "Data Files"))
    assert [f for f in fixes if f[0] == "ascii"]
    assert any("Mod.esm" in i[2] and "ESM fixes" in i[2] for i in issues)
    ah.rename_ascii(str(root), str(root / "Meshes" / "x" / "caf\u00e9.nif"), "Meshes/x/caf\u00e9.nif",
                    "Meshes/x/cafe.nif", lambda _t: None,
                    data_dir=str(tmp_path / "Data Files"), run_id="t-master")
    assert master.read_bytes() == before
    assert (root / "Meshes" / "x" / "cafe.nif").exists()


def test_write_inplace_refuses_a_master(tmp_path):
    import mwdialog_masters as MM
    master = tmp_path / "Base.esm"
    plugin(master, [], [rec("MISC", sub("NAME", z("m")))])
    before = master.read_bytes()
    recs = [before[o:o + 16 + len(b)] for o, _t, _f, b in m.iter_records(before)]
    try:
        MM.write_inplace(str(master), recs)
    except OSError as e:
        assert "never edited" in str(e)
    else:
        raise AssertionError("an .esm was written")
    assert master.read_bytes() == before and not list(tmp_path.glob("*.bak*"))



def _slash(p):
    return p.replace("/", "\\").lower()


def test_I6_file_in_non_ascii_folder_is_planned_and_folder_is_gone_after_rename(tmp_path):
    root = tmp_path / "Mod"
    (root / "meshes" / "caf\u00e9").mkdir(parents=True)
    (root / "meshes" / "caf\u00e9" / "a.nif").write_bytes(b"NIF")
    issues, fixes = ah.check_folder(str(root), m, str(root / "Data Files"))
    ascii_fixes = [f for f in fixes if f[0] == "ascii"]
    assert len(ascii_fixes) == 1
    assert _slash(ascii_fixes[0][2]) == "meshes\\caf\u00e9\\a.nif"
    assert _slash(ascii_fixes[0][3]) == "meshes\\cafe\\a.nif"
    assert any("file or folder name" in i[2] for i in issues)
    ah.rename_ascii(str(root), ascii_fixes[0][1], ascii_fixes[0][2], ascii_fixes[0][3], lambda _t: None)
    assert not (root / "meshes" / "caf\u00e9").exists()
    assert (root / "meshes" / "cafe" / "a.nif").exists()


def test_I6_non_ascii_file_only_keeps_file_name_wording(tmp_path):
    root = tmp_path / "Mod"
    (root / "meshes" / "x").mkdir(parents=True)
    (root / "meshes" / "x" / "caf\u00e9.nif").write_bytes(b"NIF")
    issues, fixes = ah.check_folder(str(root), m, str(root / "Data Files"))
    msgs = [i[2] for i in issues if "non-ASCII" in i[2]]
    assert msgs and all("file or folder name" not in msg for msg in msgs)
    assert any("non-ASCII file name" in msg for msg in msgs)
    ascii_fixes = [f for f in fixes if f[0] == "ascii"]
    assert len(ascii_fixes) == 1
    assert _slash(ascii_fixes[0][3]).endswith("\\cafe.nif")


def test_I6_empty_non_ascii_folder_is_planned_and_renamed(tmp_path):
    root = tmp_path / "Mod"
    (root / "meshes" / "caf\u00e9").mkdir(parents=True)
    issues, fixes = ah.check_folder(str(root), m, str(root / "Data Files"))
    ascii_fixes = [f for f in fixes if f[0] == "ascii"]
    assert len(ascii_fixes) == 1
    assert _slash(ascii_fixes[0][2]) == "meshes\\caf\u00e9"
    assert _slash(ascii_fixes[0][3]) == "meshes\\cafe"
    assert any("file or folder name" in i[2] for i in issues)
    done, skipped = ah.apply_folder(str(root), fixes, m, str(tmp_path), "Mod")
    assert skipped == [] and done == 1
    assert not (root / "meshes" / "caf\u00e9").exists()
    assert (root / "meshes" / "cafe").is_dir()
    assert list((root / "meshes" / "cafe").iterdir()) == []


def test_I6_non_ascii_top_folder_is_planned_and_renamed(tmp_path):
    root = tmp_path / "Mod"
    (root / "Text\u00fares" / "x").mkdir(parents=True)
    (root / "Text\u00fares" / "x" / "a.dds").write_bytes(b"DDS")
    issues, fixes = ah.check_folder(str(root), m, str(root / "Data Files"))
    ascii_fixes = [f for f in fixes if f[0] == "ascii"]
    assert len(ascii_fixes) == 1
    assert _slash(ascii_fixes[0][2]) == "text\u00fares\\x\\a.dds"
    assert _slash(ascii_fixes[0][3]) == "textures\\x\\a.dds"
    assert any("file or folder name" in i[2] for i in issues)
    walked = [(t, _slash(r)) for t, r, _f in ah._walk(str(root), ah.ASSET_DIRS)]
    assert ("textures", "text\u00fares\\x\\a.dds") in walked
    ah.rename_ascii(str(root), ascii_fixes[0][1], ascii_fixes[0][2], ascii_fixes[0][3], lambda _t: None)
    assert not (root / "Text\u00fares").exists()
    assert (root / "Textures" / "x" / "a.dds").exists() or (root / "textures" / "x" / "a.dds").exists()


def test_I6_plugin_naming_a_folder_is_edited(tmp_path):
    root = tmp_path / "Mod"
    (root / "meshes" / "caf\u00e9").mkdir(parents=True)
    (root / "meshes" / "caf\u00e9" / "a.nif").write_bytes(b"NIF")
    data = tmp_path / "Data Files"
    data.mkdir()
    other = data / "Other.esp"
    plugin(other, [], [rec("MISC", sub("NAME", z("m")) + sub("MODL", z("caf\u00e9\\a.nif")))])
    ah._PLUGIN_TEXT.clear()
    issues, fixes = ah.check_folder(str(root), m, str(data))
    assert [f for f in fixes if f[0] == "ascii"]
    msgs = [i[2] for i in issues if "non-ASCII" in i[2]]
    assert any("Other.esp changed to name it so" in msg for msg in msgs)
    assert any("file or folder name" in msg for msg in msgs)
    ah.apply_folder(str(root), fixes, m, str(tmp_path), "Mod", data_dir=str(data), run_id="t-esp")
    assert (root / "meshes" / "cafe" / "a.nif").exists()
    assert b"cafe\\a.nif" in other.read_bytes()


def test_asset_walk_collects_only_empty_ascii_rename_candidates(tmp_path):
    top = tmp_path / "Text\u00fares"
    (tmp_path / "Meshes" / "plain").mkdir(parents=True)
    for leaf in ("caf\u00e9", "d\u00e9cor/Off", "ombr\u00e9/.Orphaned", "for\u00eat"):
        (top / leaf).mkdir(parents=True)
    (top / "for\u00eat" / "a.dds").touch()
    empty = []

    files = list(ah._walk(str(tmp_path), ah.ASSET_DIRS, empty))
    assert [full for _, _, full in files] == [str(top / "for\u00eat" / "a.dds")]
    assert empty == [(os.path.join(top.name, "caf\u00e9"), str(top / "caf\u00e9"))]


def test_I6_plugin_naming_an_empty_folder_is_edited(tmp_path):
    root = tmp_path / "Mod"
    (root / "meshes" / "caf\u00e9").mkdir(parents=True)
    data = tmp_path / "Data Files"
    data.mkdir()
    other = data / "Other.esp"
    plugin(other, [], [rec("MISC", sub("NAME", z("m")) + sub("MODL", z("caf\u00e9\\a.nif")))])
    ah._PLUGIN_TEXT.clear()
    issues, fixes = ah.check_folder(str(root), m, str(data))
    assert [f for f in fixes if f[0] == "ascii"]
    assert any("Other.esp changed to name it so" in i[2] for i in issues)
    ah.apply_folder(str(root), fixes, m, str(tmp_path), "Mod", data_dir=str(data), run_id="t-empty")
    assert (root / "meshes" / "cafe").is_dir()
    assert not (root / "meshes" / "caf\u00e9").exists()
    assert b"cafe\\a.nif" in other.read_bytes()


def test_I6_model_naming_a_folder_blocks_the_empty_folder_rename(tmp_path):
    root = tmp_path / "Mod"
    (root / "meshes" / "caf\u00e9").mkdir(parents=True)
    (root / "meshes" / "x").mkdir(parents=True)
    (root / "meshes" / "x" / "a.nif").write_bytes(b"NetImmerse\x00\x00\x00meshes\\caf\xe9\\a.nif\x00")
    ah._MODEL_TEXT.clear()
    issues, fixes = ah.check_folder(str(root), m, str(root / "Data Files"))
    assert [f for f in fixes if f[0] == "ascii"] == []
    assert any("named so by a model" in i[2] and "left as it is" in i[2] for i in issues)
    assert (root / "meshes" / "caf\u00e9").is_dir()


def test_I6_bug_report_strips_the_folder_rename_decision():
    message = ("non-ASCII file or folder name, named so by Other.esp; left as it is "
               "(renaming it would break that plugin)")
    assert ah.asset_bug_message(message) == "non-ASCII file or folder name"

def test_tidy_strips_the_tag_from_the_file_that_has_it_when_an_ascii_twin_is_kept(tmp_path):
    # café.mp3 (tagged) and cafe.mp3 (clean, different): both kept, so the strip stays on café.mp3 (Codex, 2026-12-10)
    frame = b"\xff\xfb\x90\x00" + b"\x00" * 413                         # MPEG-1 layer 3, 128 kbps, 44.1 kHz
    tag = b"ID3\x03\x00\x00" + bytes([0, 0, 40, 0]) + b"\x00" * 5120
    sound = tmp_path / "mod" / "Sound" / "x"
    sound.mkdir(parents=True)
    (sound / "café.mp3").write_bytes(tag + frame * 3)
    (sound / "cafe.mp3").write_bytes(frame * 5)
    fixes = [("ascii", str(sound / "café.mp3"), "Sound\\x\\café.mp3", "Sound\\x\\cafe.mp3"),
             ("snd", str(sound / "café.mp3"), "Sound\\x\\café.mp3", {"strip": len(tag)})]
    ah.apply_folder(str(tmp_path / "mod"), fixes, m, str(tmp_path), "mod")
    assert (sound / "cafe.mp3").read_bytes() == frame * 5
    assert (sound / "café.mp3").read_bytes() == frame * 3


def test_tidy_does_not_strip_a_tag_that_is_already_gone(tmp_path):
    frame = b"\xff\xfb\x90\x00" + b"\x00" * 413
    sound = tmp_path / "mod" / "Sound" / "x"
    sound.mkdir(parents=True)
    (sound / "a.mp3").write_bytes(frame * 20)
    ah.apply_folder(str(tmp_path / "mod"), [("snd", str(sound / "a.mp3"), "Sound\\x\\a.mp3", {"strip": 5130})],
                    m, str(tmp_path), "mod")
    assert (sound / "a.mp3").read_bytes() == frame * 20


# ---------------------------------------------------------------- inspection-report fixes

def test_a_failed_asset_pass_is_reported_not_hidden(capsys):
    class Report:
        def __init__(self):
            self.issues = []

        def add(self, *a):
            self.issues.append(a)
    r = Report()

    def boom():
        raise ValueError("bad model")
    assert ah._pass_or_warn(r, "actor model check", boom, ([], [])) == ([], [])
    assert len(r.issues) == 1 and r.issues[0][0] == "WARN"
    assert "actor model check did not run" in r.issues[0][4]
    assert "actor model check skipped (bad model)" in capsys.readouterr().err


def test_an_asset_move_is_journaled_before_it_is_made(tmp_path, monkeypatch):
    game = tmp_path / "game"
    data = game / "Data Files"
    (data / "Meshes").mkdir(parents=True)
    rel = os.path.join("Meshes", "x.nif")
    full = data / rel
    full.write_bytes(b"copy")
    monkeypatch.setattr(m, "asset_owner_folder", lambda d, r: (None, None))
    monkeypatch.setattr(ah.MB, "backup_root", lambda g: str(tmp_path / "bk"))

    def crash(a, b):
        raise OSError("disk full")
    monkeypatch.setattr(os, "replace", crash)
    ah.apply([("unused", str(full), rel, "unused")], str(data), str(game), m, [])
    record = (game / ah.UNUSED_RECORD).read_text(encoding="utf-8")
    assert rel in record                       # recorded before the move, so a crash still leaves it findable


def test_a_broken_model_repair_keeps_a_dated_copy_of_a_new_original(tmp_path, monkeypatch):
    game = tmp_path / "game"
    data = game / "Data Files"
    (data / "Meshes").mkdir(parents=True)
    rel = os.path.join("Meshes", "x.nif")
    full = data / rel
    full.write_bytes(b"broken v2")
    G = _load("mwdialog_generated")
    monkeypatch.setattr(G, "asset_owner_folder", lambda d, r: (None, None))
    monkeypatch.setattr(G, "backup_root", lambda g: str(tmp_path / "bk"))
    orig = tmp_path / "bk" / "asset_originals" / "broken" / rel
    orig.parent.mkdir(parents=True)
    orig.write_bytes(b"broken v1")
    monkeypatch.setattr(m, "stand_in_bytes", lambda r: b"stand-in")
    ah.apply([("broken", str(full), rel, "broken model")], str(data), str(game), m, [])
    assert full.read_bytes() == b"stand-in"
    assert orig.read_bytes() == b"broken v1"                  # the first original is not overwritten
    dated = [p for p in orig.parent.iterdir() if p != orig and p.read_bytes() == b"broken v2"]
    assert len(dated) == 1                                     # the new original is kept beside it


def test_tidy_broken_repair_keeps_a_dated_copy_of_a_new_original(tmp_path, monkeypatch):
    mod = tmp_path / "mod"
    rel = os.path.join("Meshes", "x", "bad.nif")
    full = mod / rel
    full.parent.mkdir(parents=True)
    full.write_bytes(b"new broken")
    dest = mod / "Off" / "mod" / "broken" / rel
    dest.parent.mkdir(parents=True)
    dest.write_bytes(b"old broken")
    monkeypatch.setattr(m, "stand_in_bytes", lambda r: b"stand-in")
    ah.apply_folder(str(mod), [("broken", str(full), rel, "broken model")], m, str(tmp_path), "mod")
    assert full.read_bytes() == b"stand-in" and dest.read_bytes() == b"old broken"
    dated = [p for p in dest.parent.iterdir() if p != dest and p.read_bytes() == b"new broken"]
    assert len(dated) == 1


def test_an_unknown_asset_fix_kind_is_left_as_it_is(tmp_path, monkeypatch):
    game = tmp_path / "game"
    data = game / "Data Files"
    (data / "Meshes").mkdir(parents=True)
    rel = os.path.join("Meshes", "x.nif")
    full = data / rel
    full.write_bytes(b"keep me")
    monkeypatch.setattr(m, "asset_owner_folder", lambda d, r: (None, None))
    msg = ah.apply([("weird", str(full), rel, "why")], str(data), str(game), m, [])
    assert full.read_bytes() == b"keep me" and "unknown repair kind" in msg
