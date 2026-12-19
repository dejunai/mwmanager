"""Security regression tests for mwdialog_assets.py and mwdialog_media.py."""
import os
import struct
import types

import pytest

from conftest import ah, m  # noqa: F401  (loads the modules from SRC)

import mwdialog_media as media
import mwdialog_datatree as DT


# ---------------------------------------------------------------- F-001: ASCII rename escapes
def test_ascii_name_never_folds_to_traversal_or_separators():
    assert ah.ascii_name("Meshes/\uff0e\uff0e/\uff0e\uff0e/pwned.nif") == "Meshes/__/__/pwned.nif"
    assert ah.ascii_name("Meshes\uff0fx/a.nif") == "Meshes_x/a.nif"
    assert ah.ascii_name("Meshes\uff3ca.nif") == "Meshes_a.nif"
    assert ah.ascii_name("Meshes\uff1aa.nif") == "Meshes_a.nif"
    assert ah.ascii_name("caf\u00e9.nif") == "cafe.nif"          # ordinary folding unchanged, same length
    assert len(ah.ascii_name("caf\u00e9\uff0e.nif")) == len("caf\u00e9\uff0e.nif")


def test_rename_ascii_refuses_a_destination_outside_the_mod(tmp_path):
    root = tmp_path / "staging" / "EvilMod"
    f = root / "Meshes" / "x.nif"
    f.parent.mkdir(parents=True)
    f.write_bytes(b"data")
    seen = []
    assert ah.rename_ascii(str(root), str(f), "Meshes\\x.nif", "..\\..\\pwned.nif", seen.append) is False
    assert f.exists()
    assert not (tmp_path / "staging" / "pwned.nif").exists()
    assert not (tmp_path / "pwned.nif").exists()
    assert "not renamed" in seen[-1]


def test_check_folder_with_fullwidth_dot_folders_stays_inside_mod(tmp_path):
    root = tmp_path / "staging" / "EvilMod"
    d = root / "Textures" / "\uff0e\uff0e" / "\uff0e\uff0e"
    d.mkdir(parents=True)
    (d / "pwned.dds").write_bytes(m.placeholder_dds("pwned.dds"))
    data = tmp_path / "Data Files"
    data.mkdir()
    issues, fixes = ah.check_folder(str(root), m, str(data))
    assert any(f[0] == "ascii" for f in fixes)
    ah.apply_folder(str(root), fixes, m, str(tmp_path), "EvilMod")
    assert not (tmp_path / "staging" / "pwned.dds").exists()
    assert not (tmp_path / "pwned.dds").exists()
    assert (root / "Textures" / "__" / "__" / "pwned.dds").exists()


# ---------------------------------------------------------------- F-001: restore_unused records
def test_restore_unused_rejects_unsafe_record_entries(tmp_path):
    g = tmp_path
    data = g / "Data Files"
    data.mkdir()
    outside = g / "keep.txt"
    outside.write_text("do not move", encoding="utf-8")
    mod = g / "staging" / "Mod"
    off = mod / "Off" / "Mod.esp" / "unused" / "meshes"
    off.mkdir(parents=True)
    (off / "a.kf").write_text("a", encoding="utf-8")
    lines = [f"t\t..\\escaped.kf\t{off / 'a.kf'}\tunused",
             f"t\tmeshes\\a.kf\t{outside}\tunused",
             f"t\tmeshes\\b.kf\t{(off / 'a.kf').parent / 'lost.kf'}\tunused"]
    (g / ah.UNUSED_RECORD).write_text("\n".join(lines) + "\n", encoding="utf-8")
    ah.restore_unused(str(g), str(data))
    assert (off / "a.kf").exists()
    assert outside.read_text(encoding="utf-8") == "do not move"
    assert not (g / "escaped.kf").exists()
    assert not (data / "escaped.kf").exists()
    assert not (data / "meshes" / "a.kf").exists()
    assert (g / ah.UNUSED_RECORD).exists()               # the bad lines stay in the record


def test_restore_unused_still_puts_back_a_good_record_entry(tmp_path):
    g = tmp_path
    data = g / "Data Files"
    data.mkdir()
    mod = g / "staging" / "SomeMod"
    rel = os.path.join("meshes", "x", "xunused.kf")
    dest = m.off_dest(str(mod), "unused", "SomeMod.esp", rel)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    with open(dest, "w", encoding="utf-8") as f:
        f.write("unused")
    with open(g / ah.UNUSED_RECORD, "a", encoding="utf-8") as f:
        f.write(f"2026-11-11 06:00:00\t{rel}\t{dest}\tunused\n")
    ah.restore_unused(str(g), str(data))
    assert (mod / rel).read_text(encoding="utf-8") == "unused"
    assert (data / rel).exists()


# ---------------------------------------------------------------- F-003: TGA decoded-memory budget
def _tga_header(w, h, depth=32, kind=2, desc=0x20, cmap_type=0, cmap_len=0, cmap_depth=0, first=0):
    return struct.pack("<BBBHHBHHHHBB", 0, cmap_type, kind, first, cmap_len, cmap_depth, 0, 0,
                       w, h, depth, desc)


def test_tga_read_refuses_oversized_dimensions_and_budget():
    with pytest.raises(ValueError):
        ah._tga_read(_tga_header(30000, 30000) + b"\0" * 16)
    with pytest.raises(ValueError):                 # 16384x16384 RGBA = 1 GiB, over the 256 MiB budget
        ah._tga_read(_tga_header(16384, 16384) + b"\0" * 16)
    pal = _tga_header(20000, 20000, depth=8, kind=1, desc=0, cmap_type=1, cmap_len=256, cmap_depth=24)
    with pytest.raises(ValueError):                 # palette expansion budget is checked before expansion
        ah._tga_read(pal + bytes(256 * 3))
    with pytest.raises(ValueError):
        ah._tga_read(_tga_header(4, 4, kind=10) + bytes([0x80 | 3]))     # truncated RLE


def test_tga_read_palette_expansion_is_correct_and_bounded():
    w, h = 64, 64
    pal = b"".join(bytes([i, i, i]) for i in range(256))
    pal = pal[:15] + bytes([10, 20, 30]) + pal[18:]
    body = (bytes([0x80 | (w - 1), 5])) * h
    data = _tga_header(w, h, depth=8, kind=9, desc=0x20, cmap_type=1, cmap_len=256, cmap_depth=24) + pal + body
    ow, oh, bpp, rows = ah._tga_read(data)
    assert (ow, oh, bpp) == (64, 64, 3) and set(rows) == {bytes([10, 20, 30]) * 64}


# ---------------------------------------------------------------- F-004 / F-022 / F-023: DDS mip counts
def _dds_head(w=4, h=4, mips=0):
    head = bytearray(m.placeholder_dds("x.dds")[:128])
    struct.pack_into("<II", head, 12, h, w)
    struct.pack_into("<I", head, 28, mips)
    return bytes(head)


def test_dds_info_rejects_impossible_mip_counts_before_looping():
    bad = _dds_head(4, 4, 0xFFFFFFFF)
    assert media.dds_info(bad) is None
    assert ah.texture_facts(bad, m) == ["?"]
    assert media.dds_info(_dds_head(0, 4, 1)) is None
    assert media.dds_info(_dds_head(4, 4, 3))[:3] == (4, 4, 3)        # the full 4x4 chain is fine
    assert media.dds_info(_dds_head(4, 4, 4)) is None                 # one level more than 4, 2, 1
    new, why = media.dds_reduce(bad + bytes(64))
    assert new is None


def test_dds_total_size_stops_at_the_file_limit():
    assert media.dds_total_size(4, 4, 3, 128, None, 32, limit=212) == 212
    assert media.dds_total_size(4, 4, 3, 128, None, 32, limit=211) is None
    assert media.dds_total_size(4, 4, 3, 128, None, 32) == 128 + 64 + 16 + 4


def test_package_dds_inspection_reports_truncated_without_a_huge_loop(tmp_path):
    p = tmp_path / "a.dds"
    full = m.placeholder_dds("a.dds")
    p.write_bytes(full[:-10])
    msgs, job = ah._examine_dds("Textures\\a.dds", str(p), len(full) - 10, m)
    assert job == "broken" and "truncated" in msgs[0][1]


# ---------------------------------------------------------------- F-008: BSA alias ranges parsed once
def test_actor_box_reads_a_shared_bsa_range_once(tmp_path, monkeypatch):
    data = tmp_path / "Data Files"
    data.mkdir()
    bsa = data / "Mod.bsa"
    bsa.write_bytes(b"\0" * 200)
    calls = []

    def fake_box(raw):
        calls.append(len(raw))
        return ((0.0, 81.60149, 0.0), (100.0, -81.33909, 147.2294))

    class Winner:
        def __init__(self, *a, **k):
            pass

        def names(self):
            return {"r\\alias1.nif", "r\\alias2.nif"}

        def winner(self, rel):
            return ("bsa", (str(bsa), 10, 50))            # both aliases point at one payload range

    monkeypatch.setattr(ah, "WinningFiles", Winner)
    monkeypatch.setattr(ah, "nif_bounding_box", fake_box)
    ah.BROKEN_MODELS.clear()
    world = types.SimpleNamespace(models={
        ("CREA", "a"): [(0, "a.esp", {("MODL", "mesh"): "r\\alias1.nif"}, False, "a")],
        ("CREA", "b"): [(0, "a.esp", {("MODL", "mesh"): "r\\alias2.nif"}, False, "b")],
    })
    A = types.SimpleNamespace(mesh_loose={}, bsa_paths=[str(bsa)], norm=DT.ModelAssets.norm)
    ah.actor_box_check(world, A, str(data))
    assert calls == [50]


def test_actor_box_skips_a_bsa_range_past_the_archive_end(tmp_path, monkeypatch):
    data = tmp_path / "Data Files"
    data.mkdir()
    bsa = data / "Mod.bsa"
    bsa.write_bytes(b"\0" * 100)
    calls = []

    class Winner:
        def __init__(self, *a, **k):
            pass

        def names(self):
            return {"r\\alias1.nif"}

        def winner(self, rel):
            return ("bsa", (str(bsa), 90, 50))            # 90 + 50 > 100: no read

    monkeypatch.setattr(ah, "WinningFiles", Winner)
    monkeypatch.setattr(ah, "nif_bounding_box", lambda raw: calls.append(raw))
    world = types.SimpleNamespace(models={
        ("CREA", "a"): [(0, "a.esp", {("MODL", "mesh"): "r\\alias1.nif"}, False, "a")],
    })
    A = types.SimpleNamespace(mesh_loose={}, bsa_paths=[str(bsa)], norm=DT.ModelAssets.norm)
    assert ah.actor_box_check(world, A, str(data)) == ([], [])
    assert calls == []
