"""A TGA/BMP texture a mod's own world model draws gets a mipmapped DXT DDS beside it (the game loads the .dds in
its place), unless a .dds of that name exists anywhere already."""
import os
import struct

import pytest

from conftest import ah, m
from test_cache import nif
from test_mipmaps import game, put


def tga(w, h, bpp=24):
    return struct.pack("<BBBHHBHHHHBB", 0, 0, 2, 0, 0, 0, 0, 0, w, h, bpp, 0) + bytes(w * h * bpp // 8)


def bmp(w, h):
    row = (w * 3 + 3) & ~3
    return (b"BM" + struct.pack("<IHHI", 54 + row * h, 0, 0, 54)
            + struct.pack("<IiiHHIIiiII", 40, w, h, 1, 24, 0, row * h, 0, 0, 0, 0) + bytes(row * h))


def todds(fixes):
    return {f[2].replace("\\", "/"): f[3] for f in fixes if f[0] == "tex" and f[3].get("convert") == ".dds"}


def test_world_model_tga_and_bmp_get_a_dds(tmp_path):
    g, df = game(tmp_path)
    mod = g / "staging" / "Gauntlets"
    put(mod, "Meshes/a/gauntlet.nif", nif("tx_iron.bmp", "tx_strap.tga", "tx_odd.tga", "tx_has.tga", "tx_else.tga"))
    put(mod, "Textures/tx_iron.bmp", bmp(128, 128))
    put(mod, "Textures/tx_strap.tga", tga(64, 64, 32))
    put(mod, "Textures/tx_odd.tga", tga(100, 60))
    put(mod, "Textures/tx_has.tga", tga(64, 64))
    put(mod, "Textures/tx_has.dds", b"DDS " + bytes(200))             # the mod ships its own .dds
    put(mod, "Textures/tx_else.tga", tga(64, 64))
    put(df, "Textures/tx_else.dds", b"DDS " + bytes(200))             # another copy wins already
    put(mod, "Textures/menu_thing.tga", tga(64, 64))                  # no world model draws it
    st = {}
    issues, fixes = ah.check_folder(str(mod), m, str(df), set(), stats=st)
    got = todds(fixes)
    assert sorted(got) == ["Textures/tx_iron.bmp", "Textures/tx_odd.tga", "Textures/tx_strap.tga"]
    assert got["Textures/tx_iron.bmp"] == {"convert": ".dds", "alpha": False}
    assert got["Textures/tx_strap.tga"]["alpha"] is True
    assert got["Textures/tx_odd.tga"]["size"] == (128, 64)
    assert st["mips_skipped"] == 1
    # a .dds in a BSA counts too
    _i, fixes = ah.check_folder(str(mod), m, str(df), {"textures\\tx_iron.dds"})
    assert "Textures/tx_iron.bmp" not in todds(fixes)


def junk_cmap_rle_tga(w, h):
    """RLE, no colour map, but junk in the colour-map fields and a 1-byte image id (as Sable Dragon's)."""
    px = bytes([10, 20, 30])
    body = (bytes([0x80 | (w - 1)]) + px) * h
    return struct.pack("<BBBHHBHHHHBB", 1, 0, 10, 0, 18988, 24, 0, 0, w, h, 24, 32) + b"x" + body


def palette_rle_tga(w, h):
    """8-bit RLE with a 256-entry 24-bit colour map (as Better Heads' vampire textures): index 5 everywhere."""
    pal = b"".join(bytes([i, i, i]) for i in range(256))
    pal = pal[:15] + bytes([10, 20, 30]) + pal[18:]                   # entry 5
    body = (bytes([0x80 | (w - 1), 5])) * h
    return struct.pack("<BBBHHBHHHHBB", 1, 1, 9, 0, 256, 24, 0, 0, w, h, 8, 0) + b"x" + pal + body


def test_tga_read_expands_a_palette():
    w, h, bpp, rows = ah._tga_read(palette_rle_tga(64, 64))
    assert (w, h, bpp) == (64, 64, 3) and set(rows) == {bytes([10, 20, 30]) * 64}
    bad = bytearray(palette_rle_tga(4, 4))
    struct.pack_into("<H", bad, 5, 4)                                 # a 4-colour map: index 5 is outside it
    with pytest.raises(ValueError):
        ah._tga_read(bytes(bad[:18 + 1 + 12]) + bytes([0x83, 5]) * 4)


def test_tga_read_ignores_colour_map_fields_without_a_colour_map():
    w, h, bpp, rows = ah._tga_read(junk_cmap_rle_tga(64, 64))
    assert (w, h, bpp) == (64, 64, 3) and rows[0][:3] == bytes([10, 20, 30]) and len(rows) == 64


@pytest.mark.parametrize("name,data", [("tx_iron.bmp", bmp(128, 128)), ("tx_odd.tga", junk_cmap_rle_tga(128, 128)),
                                       ("tx_pal.tga", palette_rle_tga(128, 128))],
                         ids=["bmp", "tga-junk-colour-map", "tga-palette"])   # short: pytest puts the id in the env
def test_apply_writes_a_mipmapped_dds_and_moves_the_original_to_off(tmp_path, name, data):
    g, df = game(tmp_path)
    if os.name != "nt" or not ah.MP.find_texconv(str(g)):
        pytest.skip("texconv.exe (Windows) not found")
    mod = g / "staging" / "Gauntlets"
    put(mod, "Meshes/a/gauntlet.nif", nif(name))
    src = put(mod, "Textures/" + name, data)
    _i, fixes = ah.check_folder(str(mod), m, str(df), set())
    done, skipped = ah.apply_folder(str(mod), fixes, m, str(g), "Gauntlets")
    assert (done, skipped) == (1, [])
    out = (mod / "Textures" / (name[:-4] + ".dds")).read_bytes()
    w, h, mips = m.dds_info(out[:148])[:3]
    assert (w, h) == (128, 128) and mips == 8 and out[84:88] == b"DXT1"
    assert not src.exists()
    kept = ah.OL.find_original(str(mod), "Textures\\" + name)
    assert kept and open(kept, "rb").read() == data
    assert todds(ah.check_folder(str(mod), m, str(df), set())[1]) == {}


def test_animation_frames_keep_their_format(tmp_path):
    # open issue 10: Inscribed Enchantments' 192 rune frames are a flip-book, not a world surface
    g, df = game(tmp_path)
    mod = g / "staging" / "Runes"
    frames = [f"ie\\azure\\rune{i:03d}.tga" for i in range(12)]
    put(mod, "Meshes/ie/azure.nif", nif(*frames, "ie\\azure_base.tga"))
    for f in frames + ["ie\\azure_base.tga"]:
        put(mod, "Textures/" + f.replace("\\", "/"), tga(64, 64))
    _issues, fixes = ah.check_folder(str(mod), m, str(df), set())
    assert sorted(todds(fixes)) == ["Textures/ie/azure_base.tga"]


def test_a_short_numbered_run_is_still_a_world_texture(tmp_path):
    g, df = game(tmp_path)
    mod = g / "staging" / "Rocks"
    names = [f"rock{i:02d}.tga" for i in range(1, ah.ANIM_FRAMES_MIN)]
    put(mod, "Meshes/r/rocks.nif", nif(*names))
    for n in names:
        put(mod, "Textures/" + n, tga(64, 64))
    _issues, fixes = ah.check_folder(str(mod), m, str(df), set())
    assert len(todds(fixes)) == len(names)
