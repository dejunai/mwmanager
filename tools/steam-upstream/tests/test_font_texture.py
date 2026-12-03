r"""A Morrowind .fnt names the texture it draws its letters from (byte 12, the game adds .tex and looks in Fonts\).
Better Daedric Font installed without its daedric_font_obw.tex left every magic scroll blank (2026-11-29): the
asset check now reports a font whose texture isn't there."""
import struct

from conftest import m


def fnt(texture):
    return struct.pack("<fii", 16.0, 1, 1) + texture.encode().ljust(128, b"\0") + b"\0" * (14632 - 140)


def data(tmp_path, files):
    df = tmp_path / "Morrowind" / "Data Files"
    for rel, body in files.items():
        p = df / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(body)
    df.mkdir(parents=True, exist_ok=True)
    return df


def test_font_texture_name_is_read_from_the_file():
    assert m.ModelAssets.font_texture_name(fnt("daedric_font_obw")) == "daedric_font_obw"
    assert m.ModelAssets.font_texture_name(b"short") is None


def test_a_font_whose_texture_is_missing_is_reported(tmp_path):
    df = data(tmp_path, {"Fonts/daedric_font.fnt": fnt("daedric_font_obw"),
                         "Fonts/daedric_font_0_Lod_A.tex": b"TEX",           # the vanilla texture stays behind
                         "Fonts/magic_cards_regular.fnt": fnt("Magic_Cards_Regular_0_Lod_A"),
                         "Fonts/Magic_Cards_Regular_0_Lod_A.tex": b"TEX"})
    a = m.ModelAssets([str(df)], [])
    prob = a.field_problem("font", "daedric_font.fnt")
    assert prob and "daedric_font_obw.tex" in prob and "doesn't exist" in prob
    assert a.field_problem("font", "magic_cards_regular.fnt") is None   # texture there, any case
    assert "doesn't exist" in a.field_problem("font", "century_gothic.fnt")   # a missing font is still reported
    (df / "Fonts" / "daedric_font_obw.tex").write_bytes(b"TEX")
    assert m.ModelAssets([str(df)], []).field_problem("font", "daedric_font.fnt") is None
