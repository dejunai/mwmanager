"""Security regressions for generated files: F-008 (BSA alias dedupe), F-009/F-010/F-011 (generated asset
destinations must stay under Data Files) and F-027 (record format and cleanup proof)."""
import hashlib
import os
import struct
import types

import mwdialog_datatree as DT
import mwdialog_generated as G
import mwdialog_state as ST


def _sha(b):
    return hashlib.sha256(b).hexdigest()


def _nif(*names):
    b = b"NetImmerse File Format, Version 4.0.0.2\n" + struct.pack("<I", 0x04000002)
    for n in names:
        b += struct.pack("<I", len(n)) + n.encode() + b"\x01\x00\x00\x00"
    return b


def _bsa_payload(names, payload, size=None, off=0):
    """A TES3 BSA where every name in `names` points at the same payload range."""
    c = len(names)
    namebytes = b"".join(n.encode() + b"\0" for n in names)
    noffs, o = [], 0
    for n in names:
        noffs.append(o)
        o += len(n) + 1
    sz = len(payload) if size is None else size
    so = b"".join(struct.pack("<II", sz, off) for _ in names)
    dir_ = so + struct.pack(f"<{c}I", *noffs) + namebytes
    return struct.pack("<III", 0x100, len(dir_), c) + dir_ + b"\0" * 8 * c + payload


# ---------------------------------------------------------------- F-009 / F-010 / F-011
def test_write_generated_refuses_traversal_and_bad_names(tmp_path):
    data = tmp_path / "Data Files"
    data.mkdir()
    log = []
    bad = [
        "Textures\\..\\..\\pwned.dds",
        "..\\pwned.dds",
        "C:\\Windows\\pwned.dds",
        "Textures\\a.dds:stream",
        "\\Textures\\a.dds",
        "Textures\\.\\a.dds",
        "Textures\\\\a.dds",
        "Textures\\a.dds ",
        "Sound\\bad\nname.wav",
        "Other\\not_an_asset.dds",
    ]
    made = G.write_generated(str(data), str(tmp_path), [(r, "why", None, "A.esp") for r in bad], log)
    assert made == []
    assert not (tmp_path / "pwned.dds").exists()
    assert not (tmp_path / "Data Files" / "pwned.dds").exists()
    assert not list(tmp_path.rglob("*.dds"))
    assert len(log) == len(bad) and all("NOT created" in x[2] for x in log)


def test_write_generated_refuses_a_linked_parent_folder(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    data = tmp_path / "Data Files"
    data.mkdir()
    link = data / "Textures"
    try:
        os.symlink(str(outside), str(link), target_is_directory=True)
    except (OSError, NotImplementedError):
        import pytest
        pytest.skip("no directory symlinks here")
    log = []
    made = G.write_generated(str(data), str(tmp_path), [("Textures\\a.dds", "why", None, "A.esp")], log)
    assert made == []
    assert not (outside / "a.dds").exists()
    assert "NOT created" in log[0][2]


# ---------------------------------------------------------------- F-027
def test_generated_record_writes_sha_and_roundtrips(tmp_path):
    rec = str(tmp_path / "mwdialog_generated_files.txt")
    entries = {
        "sound\\a.wav": ("Sound\\a.wav", "4", "A.esp", _sha(b"abcd")),
        "textures\\b.dds": ("Textures\\b.dds", "2", "A.esp", _sha(b"xy")),
    }
    ST.write_generated_record(rec, entries)
    full = ST.read_generated_entries(rec)
    assert full["sound\\a.wav"] == ("Sound\\a.wav", "4", "A.esp", _sha(b"abcd"))
    assert ST.read_generated_record(rec)["sound\\a.wav"] == ("Sound\\a.wav", "4", "A.esp")
    # unsafe names are never written
    entries["sound\\evil\nIcons\\x.dds"] = ("Sound\\evil\nIcons\\x.dds", "4", "A.esp", "")
    entries["..\\..\\x.dds"] = ("..\\..\\x.dds", "4", "A.esp", _sha(b"abcd"))
    ST.write_generated_record(rec, entries)
    text = open(rec, encoding="utf-8").read()
    assert "evil" not in text and ".." not in text.replace("...", "")


def test_cleanup_refuses_paths_outside_data_files_and_unsafe_folders(tmp_path):
    game = tmp_path / "Morrowind"
    data = game / "Data Files"
    data.mkdir(parents=True)
    (tmp_path / "pwned.txt").write_bytes(b"abc")
    (data / "Morrowind.ini").write_bytes(b"abc")
    (data / "Sound").mkdir()
    (data / "Sound" / "ok.wav").write_bytes(b"abc")
    rec = G.MP.state_path(str(game), G.GENERATED_RECORD)
    os.makedirs(os.path.dirname(rec), exist_ok=True)
    good_sha = _sha(b"abc")
    lines = [
        "; header",
        "[A.esp]",
        "  ..\\..\\pwned.txt\t3\t" + good_sha,
        "  Sound\\..\\..\\pwned.txt\t3\t" + good_sha,
        "  C:\\pwned.txt\t3\t" + good_sha,
        "  Morrowind.ini\t3\t" + good_sha,
        "  Sound\\bad:stream.wav\t3\t" + good_sha,
        "  Sound\\incomplete.wav",
        "  Sound\\ok.wav\t3\t" + good_sha,
    ]
    with open(rec, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    G.run_remove_generated(types.SimpleNamespace(data_dir=str(data), dry_run=False))
    assert (tmp_path / "pwned.txt").exists()
    assert (data / "Morrowind.ini").exists()
    assert not (data / "Sound" / "ok.wav").exists()


def test_cleanup_keeps_a_file_whose_hash_changed(tmp_path):
    game = tmp_path / "Morrowind"
    data = game / "Data Files"
    data.mkdir(parents=True)
    log = []
    made = G.write_generated(str(data), str(game), [("Sound\\s.wav", "why", None, "A.esp")], log)
    assert made == ["Sound\\s.wav"]
    target = data / "Sound" / "s.wav"
    orig = target.read_bytes()
    rec = G.MP.state_path(str(game), G.GENERATED_RECORD)
    assert _sha(orig) in open(rec, encoding="utf-8").read()
    # a later mod put a different same-size file there: keep it
    target.write_bytes(b"Z" * len(orig))
    G.run_remove_generated(types.SimpleNamespace(data_dir=str(data), dry_run=False))
    assert target.exists()
    # unchanged generated file: removed
    G.write_generated(str(data), str(game), [("Sound\\t.wav", "why", None, "A.esp")], log)
    G.run_remove_generated(types.SimpleNamespace(data_dir=str(data), dry_run=False))
    assert not (data / "Sound" / "t.wav").exists()


def test_upgrade_only_replaces_a_recorded_hash_match(tmp_path):
    data = tmp_path / "Data Files"
    data.mkdir()
    log = []
    rel = "Textures\\tx.dds"
    assert G.write_generated(str(data), str(tmp_path), [(rel, "why", None, "A.esp")], log) == [rel]
    src = tmp_path / "real.dds"
    src.write_bytes(b"DDS real data")
    # file changed by hand (same size as placeholder? write new bytes, different content)
    full = data / "Textures" / "tx.dds"
    ph = full.read_bytes()
    changed = b"X" + ph[1:]
    full.write_bytes(changed)
    assert G.write_generated(str(data), str(tmp_path), [(rel, "why", str(src), "A.esp")], log) == []
    assert full.read_bytes() == changed


# ---------------------------------------------------------------- F-008
def test_bsa_facts_parses_a_shared_range_once(tmp_path, monkeypatch):
    payload = _nif("textures\\tx_a.dds")
    bsa = tmp_path / "Mod.bsa"
    bsa.write_bytes(_bsa_payload(["meshes\\a.nif", "meshes\\b.nif"], payload))
    calls = []
    real = DT.nif_texture_refs
    monkeypatch.setattr(DT, "nif_texture_refs", lambda data: (calls.append(1), real(data))[1])
    monkeypatch.setattr(DT, "asset_health_module",
                        lambda: types.SimpleNamespace(names_by_ext=lambda data, exts: []))
    A = DT.ModelAssets([], [])
    facts = A.bsa_facts(str(bsa))
    assert len(calls) == 1
    assert facts["tn"]["a.nif"] is facts["tn"]["b.nif"]
    assert list(facts["tn"]["a.nif"]) == ["tx_a.dds"]


def test_bsa_facts_skips_ranges_past_the_archive(tmp_path, monkeypatch):
    payload = _nif("textures\\tx_a.dds")
    bsa = tmp_path / "Bad.bsa"
    bsa.write_bytes(_bsa_payload(["meshes\\a.nif"], payload, size=10 ** 6))
    calls = []
    monkeypatch.setattr(DT, "nif_texture_refs", lambda data: (calls.append(1), [])[1])
    monkeypatch.setattr(DT, "asset_health_module",
                        lambda: types.SimpleNamespace(names_by_ext=lambda data, exts: []))
    A = DT.ModelAssets([], [])
    facts = A.bsa_facts(str(bsa))
    assert calls == []
    assert facts["tn"] == {}
