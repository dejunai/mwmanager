"""Icons follow the game's lookup: a .tga or .bmp name is also found as .dds, but a .dds name is never found as
.tga (a rebalance mod naming x.dds over Tamriel_Data's x.tga showed the default icon). --fix gives such a
record the icon an earlier plugin's version uses, else the same path with the extension of the file there."""
import struct

from conftest import m, plugin, rec, sub, z

NIF = b"NetImmerse File Format, Version 4.0.0.2\n" + b"\0" * 64


def data(tmp_path, files):
    df = tmp_path / "Morrowind" / "Data Files"
    for rel, body in files.items():
        p = df / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(body)
    df.mkdir(parents=True, exist_ok=True)
    return df


def item(id_, icon):
    return rec("MISC", sub("NAME", z(id_)) + sub("MODL", z("m\\misc.nif")) + sub("FNAM", z("Thing"))
               + sub("MCDT", struct.pack("<fii", 1.0, 1, 0)) + sub("ITEX", z(icon)))


def test_a_dds_name_is_missing_when_only_the_tga_is_there(tmp_path):
    df = data(tmp_path, {"Icons/pc/a/shield.tga": b"TGA"})
    a = m.ModelAssets([str(df)], [])
    assert not a.file_exists("icon", "pc\\a\\shield.dds")
    assert a.image_twin("icon", "pc\\a\\shield.dds") == ".tga"
    prob = a.field_problem("icon", "pc\\a\\shield.dds")
    assert "doesn't exist" in prob and "only as .tga" in prob and a.fatal(prob)
    assert a.file_exists("icon", "pc\\a\\shield.tga") and a.image_twin("icon", "pc\\a\\shield.tga") is None


def test_a_tga_or_bmp_name_is_found_as_dds(tmp_path):
    df = data(tmp_path, {"Icons/a/x.dds": b"DDS ", "BookArt/pic.dds": b"DDS "})
    a = m.ModelAssets([str(df)], [])
    assert a.file_exists("icon", "a\\x.tga") and a.file_exists("icon", "icons\\a\\X.BMP")
    assert a.field_problem("icon", "a\\x.tga") is None
    assert a.file_exists("bookart", "pic.tga")


def test_icons_and_book_art_are_never_looked_for_under_textures(tmp_path):
    df = data(tmp_path, {"Textures/k.dds": b"DDS ", "Textures/sub/c.dds": b"DDS ", "BookArt/b.tga": b"TGA"})
    a = m.ModelAssets([str(df)], [])
    assert not a.file_exists("icon", "k.dds") and not a.file_exists("icon", "k.tga")
    assert not a.file_exists("bookart", "b.dds")                     # .dds name, only .tga: missing too
    assert a.file_exists("bookart", "textures\\sub\\c.tga")           # book art may name Textures\ itself
    assert not a.file_exists("bookart", "sub\\c.dds")


def test_textures_still_match_any_image_extension(tmp_path):
    df = data(tmp_path, {"Textures/land/dirt.tga": b"TGA"})
    a = m.ModelAssets([str(df)], [])
    assert a.file_exists("texture", "land\\dirt.dds") and a.file_exists("texture", "land\\dirt.bmp")


def world(tmp_path, files, plugins):
    df = data(tmp_path, dict({"Meshes/m/misc.nif": NIF}, **files))
    w = m.World(m.Report())
    w.file_sizes = {}
    w.args_data_dir = str(df)
    masters, paths = [], []
    for name, recs in plugins:
        p = df / name
        plugin(p, [(mn, (df / mn).stat().st_size) for mn in masters], recs)
        masters.append(name)
        paths.append(str(p))
        w.load_plugin(str(p), name)
    w.plugin_paths = paths
    w.assets = m.ModelAssets([str(df)], [])
    return w


def fix_for(w, id_):
    return next(f for f in w.item_fixes if f["tag"] == "MISC" and f["id"].lower() == id_)


def test_the_earlier_plugins_working_icon_is_carried_forward(tmp_path):
    w = world(tmp_path, {"Icons/pc/a/shield.tga": b"TGA"},
              [("Tamriel_Data.esm", [item("t_shield", "pc\\a\\shield.tga")]),
               ("Rebalance.esp", [item("t_shield", "pc\\a\\shield.dds")])])
    w.placed["t_shield"] = 1
    w._check_models()
    fx = fix_for(w, "t_shield")
    assert fx["set"] == {"ITEX": "pc\\a\\shield.tga"} and fx["plugin"] == "Rebalance.esp"
    assert "Tamriel_Data.esm gives it" in fx["msgs"][0][1]
    assert not any("shield" in g[0].lower() for g in w.generated)    # no placeholder icon made over it


def test_without_an_earlier_version_the_twin_extension_is_used(tmp_path):
    w = world(tmp_path, {"Icons/x/ring.tga": b"TGA"}, [("Mod.esp", [item("my_ring", "x\\Ring.dds")])])
    w.placed["my_ring"] = 1
    w._check_models()
    assert fix_for(w, "my_ring")["set"] == {"ITEX": "x\\Ring.tga"}
    assert not any("ring" in g[0].lower() for g in w.generated)


def test_a_tga_name_with_only_the_dds_is_left_alone(tmp_path):
    w = world(tmp_path, {"Icons/x/cup.dds": b"DDS "}, [("Mod.esp", [item("my_cup", "x\\cup.tga")])])
    w.placed["my_cup"] = 1
    w._check_models()
    assert not [f for f in w.item_fixes if f["tag"] == "MISC"]
