"""Tidy's loading-screen handling: wrapped Splash folders are recognized before the screenshot rule, and every selected
splash goes through ONE normalization step (mwdialog_assets.splash_tga): 24-bit TGA with no alpha, the longer edge at
most 2048 with the aspect ratio kept, RLE only when it saves MORE than 10% of the file. Name collisions never lose a
custom screen, and a retry with the same source reuses the identical TGA already there."""
import os
import shutil
import struct
import subprocess

import pytest

from conftest import ah, m, vt

GAME = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEXCONV = os.path.join(GAME, "tools", "texconv.exe")
needs_texconv = pytest.mark.skipif(os.name != "nt" or not os.path.isfile(TEXCONV),
                                   reason="texconv.exe (Windows) not available")


# ------------------------------------------------------------------------------------------------ helpers
def tga(path, w, h, depth=24, rows=None, rle=False, desc=None, pixel=(40, 80, 120)):
    """A TGA: rows (top to bottom, raw pixel bytes) or one colour; stored bottom-up, RLE when asked."""
    path.parent.mkdir(parents=True, exist_ok=True)
    bpp = (depth + 7) // 8
    if rows is None:
        px = bytes(list(pixel) + [200])[:bpp] if depth != 16 else struct.pack("<H", 0x8000 | 0x1F)
        rows = [px * w] * h
    bottom_up = rows[::-1]
    body = b"".join(ah._tga_rle_row(r, bpp) for r in bottom_up) if rle else b"".join(bottom_up)
    if desc is None:
        desc = 8 if depth == 32 else (1 if depth == 16 else 0)
    path.write_bytes(struct.pack("<BBBHHBHHHHBB", 0, 0, 10 if rle else 2, 0, 0, 0, 0, 0, w, h, depth, desc) + body)
    return path


def noisy_rows(w, h, seed=0, bpp=3):
    """Rows whose neighbouring pixels all differ: RLE stores each as 1 + bpp * w bytes."""
    return [b"".join(bytes(((i * 16 + r * 3 + seed) % 256, (i * 5 + r) % 256, (i * 7 + seed) % 256))
                     + (b"\x80" if bpp == 4 else b"") for i in range(w)) for r in range(h)]


def flat_row(w, bpp=3):
    return bytes((10, 20, 30, 255)[:bpp]) * w


def boundary_rows(flat, w=16, h=54):
    """h rows, `flat` of them one colour (4 bytes in RLE) and the rest noisy: w=16, h=54 gives an RLE file that is
    8.28% smaller than the raw one at flat=6, exactly 10.00% at 7 and 11.72% at 8."""
    noisy = noisy_rows(w, h)
    return [flat_row(w) if r < flat else noisy[r] for r in range(h)]


def head(path):
    data = path.read_bytes()
    return struct.unpack_from("<HH", data, 12) + (data[16], data[2])


def jpeg(path, w, h, noisy=False):
    """A JPEG made by texconv from a TGA."""
    path.parent.mkdir(parents=True, exist_ok=True)
    work = path.parent / "_jpeg_work"
    work.mkdir(exist_ok=True)
    src = tga(work / (path.stem + ".tga"), w, h, rows=noisy_rows(w, h) if noisy else None)
    subprocess.run([TEXCONV, "-nologo", "-y", "-ft", "jpg", "-o", str(work), str(src)], check=True, capture_output=True)
    shutil.copy2(work / (path.stem + ".jpg"), path)
    shutil.rmtree(work)
    return path


@pytest.fixture
def game(tmp_path):
    (tmp_path / "Data Files").mkdir()
    if os.path.isfile(TEXCONV):
        shutil.copy2(TEXCONV, tmp_path / "texconv.exe")
    return tmp_path


def check(game, mod):
    return ah.check_folder(str(mod), m, str(game / "Data Files"))


def splash_fixes(fixes):
    return sorted(rel.replace("\\", "/") for kind, _f, rel, _j in fixes if kind == "splash")


def repair(game, mod, name="Pack"):
    _issues, fixes = check(game, mod)
    return ah.apply_folder(str(mod), [f for f in fixes if f[0] == "splash"], m, str(game), name)


def off_files(mod):
    return sorted(str(p.relative_to(mod / "Off")).replace("\\", "/") for p in (mod / "Off").rglob("*")
                  if p.is_file() and not p.name.endswith(".sha256"))


# ------------------------------------------------------------------------------------------------ the step itself
def test_the_tidy_list_of_splash_extensions_is_the_asset_checks():
    assert vt.SPLASH_EXT == ah.SPLASH_IMAGE_EXTS


def test_rle_is_used_only_when_it_saves_more_than_ten_percent(game):
    mod = game / "staging" / "Pack"
    sizes = {}
    for flat in (6, 7, 8):                                  # 8.28%, exactly 10.00%, 11.72% smaller
        raw = tga(mod / "Splash" / f"raw{flat}.tga", 16, 54, rows=boundary_rows(flat))
        sizes[flat] = ah._splash_sizes(boundary_rows(flat))
        assert head(raw)[3] == 2
    assert [ah._splash_rle_wins(*sizes[f]) for f in (6, 7, 8)] == [False, False, True]
    assert round((1 - sizes[7][1] / sizes[7][0]) * 100, 2) == 10.0
    _issues, fixes = check(game, mod)
    assert splash_fixes(fixes) == ["Splash/raw8.tga"]        # only the one that saves MORE than 10%
    done, skipped = repair(game, mod)
    assert (done, skipped) == (1, [])
    assert [head(mod / "Splash" / f"raw{f}.tga")[3] for f in (6, 7, 8)] == [2, 2, 10]
    _issues, again = check(game, mod)
    assert splash_fixes(again) == []                         # what the step wrote needs nothing more


def test_a_24_bit_rle_file_is_left_alone_whatever_rle_saves(game):
    """Undoing RLE that saves under 10% only makes the file bigger: an RLE splash that is otherwise fine stays."""
    mod = game / "staging" / "Pack"
    for flat in (6, 7, 8):
        tga(mod / "Splash" / f"rle{flat}.tga", 16, 54, rows=boundary_rows(flat), rle=True)
    _issues, fixes = check(game, mod)
    assert splash_fixes(fixes) == []
    assert [head(mod / "Splash" / f"rle{f}.tga")[3] for f in (6, 7, 8)] == [10, 10, 10]


def test_a_32_bit_splash_loses_its_alpha_and_keeps_its_colours(game):
    mod = game / "staging" / "Pack"
    rows = noisy_rows(32, 8, bpp=4)
    tga(mod / "Splash" / "alpha32.tga", 32, 8, depth=32, rows=rows)
    tga(mod / "Splash" / "alpha32rle.tga", 32, 8, depth=32, rows=rows, rle=True)
    done, skipped = repair(game, mod)
    assert (done, skipped) == (2, [])
    for name in ("alpha32", "alpha32rle"):
        assert head(mod / "Splash" / f"{name}.tga")[:3] == (32, 8, 24)
        assert ah._tga_read((mod / "Splash" / f"{name}.tga").read_bytes())[3] == \
            [b"".join(r[i:i + 3] for i in range(0, len(r), 4)) for r in rows]


def test_a_16_bit_splash_with_alpha_bits_becomes_24_bit(game):
    mod = game / "staging" / "Pack"
    # 5-5-5 + 1 alpha bit: blue 0x1F, green 0x1F << 5, red 0x1F << 10, mid grey 0x4210, black with alpha 0x8000
    row = b"".join(struct.pack("<H", v) for v in (0x801F, 0x03E0, 0x7C00, 0x4210, 0x8000, 0x0000, 0xFFFF, 0x0001))
    tga(mod / "Splash" / "short.tga", 8, 2, depth=16, rows=[row, row])
    tga(mod / "Splash" / "shortrle.tga", 8, 2, depth=16, rows=[row, row], rle=True)
    issues, fixes = check(game, mod)
    assert splash_fixes(fixes) == ["Splash/short.tga", "Splash/shortrle.tga"]
    assert any("16-bit colour with alpha bits" in msg for _s, _r, msg in issues)
    done, skipped = repair(game, mod)
    assert (done, skipped) == (2, [])
    expect = b"".join(bytes(c) for c in ((255, 0, 0), (0, 255, 0), (0, 0, 255), (132, 132, 132), (0, 0, 0),
                                         (0, 0, 0), (255, 255, 255), (8, 0, 0)))
    for name in ("short", "shortrle"):
        assert head(mod / "Splash" / f"{name}.tga")[:3] == (8, 2, 24)
        assert ah._tga_read((mod / "Splash" / f"{name}.tga").read_bytes())[3] == [expect, expect]
    assert [os.path.basename(p) for p in off_files(mod)] == ["short.tga", "shortrle.tga"]       # the originals


def test_a_splash_cached_clean_by_an_earlier_rule_is_looked_at_again(game, monkeypatch):
    """Reused staging: a 16-bit TGA with alpha that an earlier check passed (and cached) is flagged once the rule moves."""
    mod = game / "staging" / "Pack"
    tga(mod / "Splash" / "short.tga", 8, 2, depth=16)
    monkeypatch.setattr(ah, "splash_tga_finding", lambda full: "")                  # the old blind spot
    monkeypatch.setattr(ah, "SPLASH_RULE", 3)
    _issues, fixes = check(game, mod)
    assert splash_fixes(fixes) == []
    monkeypatch.undo()
    assert ah.SPLASH_RULE != 3
    _issues, fixes = check(game, mod)
    assert splash_fixes(fixes) == ["Splash/short.tga"]


# ------------------------------------------------------------------------------------------------ sizes (texconv)
@needs_texconv
def test_the_longer_edge_is_clamped_whether_wide_or_tall(game):
    mod = game / "staging" / "Pack"
    tga(mod / "Splash" / "wide.tga", 4096, 16)
    tga(mod / "Splash" / "tall.tga", 16, 4096)
    tga(mod / "Splash" / "tall16.tga", 40, 3000, depth=16)
    tga(mod / "Splash" / "ok.tga", 2048, 16, rows=noisy_rows(2048, 16))          # 24-bit, at the cap, RLE no help
    jpeg(mod / "Splash" / "jwide.jpg", 4000, 40)
    jpeg(mod / "Splash" / "jtall.jpg", 40, 3000)
    jpeg(mod / "Splash" / "jsmall.jpg", 64, 32)
    _issues, fixes = check(game, mod)
    assert "Splash/ok.tga" not in splash_fixes(fixes)       # already what the step writes
    done, skipped = repair(game, mod)
    assert skipped == []
    assert head(mod / "Splash" / "wide.tga")[:3] == (2048, 8, 24)
    assert head(mod / "Splash" / "tall.tga")[:3] == (8, 2048, 24)
    assert head(mod / "Splash" / "tall16.tga")[:3] == (27, 2048, 24)             # 40 * 2048 / 3000 = 27.3
    assert head(mod / "Splash" / "jwide.tga")[:3] == (2048, 20, 24)              # 40 * 2048 / 4000 = 20.5 -> 20
    assert head(mod / "Splash" / "jtall.tga")[:3] == (27, 2048, 24)
    assert head(mod / "Splash" / "jsmall.tga")[:3] == (64, 32, 24)               # under the cap: its own size
    assert not list((mod / "Splash").glob("*.jpg"))
    assert len([p for p in off_files(mod) if p.endswith(".jpg")]) == 3             # every JPEG original kept
    _issues, again = check(game, mod)
    assert splash_fixes(again) == []


def test_the_cap_is_off_with_no_reduce_splash_and_alpha_still_goes(game, monkeypatch):
    mod = game / "staging" / "Pack"
    tga(mod / "Splash" / "tall.tga", 16, 4096, rows=noisy_rows(16, 4096))
    tga(mod / "Splash" / "alpha.tga", 16, 4, depth=32, rows=noisy_rows(16, 4, bpp=4))
    monkeypatch.setattr(ah, "SPLASH_MAX_WIDTH", None)
    _issues, fixes = check(game, mod)
    assert splash_fixes(fixes) == ["Splash/alpha.tga"]


# ------------------------------------------------------------------------------------------------ names, backups, retries
@needs_texconv
def test_a_custom_screen_of_the_same_name_is_kept_and_a_retry_adds_no_copy(game):
    mod = game / "staging" / "Pack"
    custom = tga(mod / "Splash" / "dawn.tga", 16, 8, rows=noisy_rows(16, 8, seed=5))      # the mod's own dawn.tga
    jpeg(mod / "Splash" / "dawn.jpg", 64, 32, noisy=True)                                  # another picture, same name
    custom_bytes = custom.read_bytes()
    done, skipped = repair(game, mod)
    assert (done, skipped) == (1, [])
    assert custom.read_bytes() == custom_bytes                      # never overwritten
    assert head(mod / "Splash" / "dawn_01.tga")[:3] == (64, 32, 24)
    assert not (mod / "Splash" / "dawn.jpg").exists()
    made = (mod / "Splash" / "dawn_01.tga").read_bytes()
    kept = off_files(mod)
    # a retry: the same source arrives again
    jpeg(mod / "Splash" / "dawn.jpg", 64, 32, noisy=True)
    done, skipped = repair(game, mod)
    assert (done, skipped) == (1, [])
    assert sorted(p.name for p in (mod / "Splash").iterdir()) == ["dawn.tga", "dawn_01.tga"]    # no dawn_02
    assert (mod / "Splash" / "dawn_01.tga").read_bytes() == made
    assert off_files(mod) == kept                                   # the same original: no dated copy


@needs_texconv
def test_an_identical_tga_that_is_already_there_is_reused(game):
    mod = game / "staging" / "Pack"
    jpeg(mod / "Splash" / "mist.jpg", 64, 32)
    (game / "t").mkdir()
    made = ah.splash_tga(str(mod / "Splash" / "mist.jpg"), str(game / "texconv.exe"), str(game / "t"))
    (mod / "Splash" / "mist.tga").write_bytes(made)                  # an earlier run's result
    done, skipped = repair(game, mod)
    assert (done, skipped) == (1, [])
    assert sorted(p.name for p in (mod / "Splash").iterdir()) == ["mist.tga"]
    assert (mod / "Splash" / "mist.tga").read_bytes() == made
    assert [p for p in off_files(mod) if p.endswith("mist.jpg")]


def test_the_stock_original_stays_in_off_and_an_interrupted_run_is_finished(game):
    mod = game / "staging" / "Pack"
    stock = tga(mod / "Splash" / "Splash_stock.tga", 32, 8, depth=32, rows=noisy_rows(32, 8, bpp=4))
    original = stock.read_bytes()
    # an earlier run that stopped after the backup, before the repair: the same original is in Off already
    first = ah._backup_in_mod(str(mod), "Splash/Splash_stock.tga", str(stock), "Pack", "converted splash screens")
    assert open(first, "rb").read() == original
    done, skipped = repair(game, mod)
    assert (done, skipped) == (1, [])
    assert head(stock)[:3] == (32, 8, 24)
    assert [p for p in off_files(mod) if "Splash_stock" in p] == [os.path.relpath(first, mod / "Off").replace("\\", "/")]
    assert open(first, "rb").read() == original                     # the stock original, byte for byte


def test_a_new_original_of_a_backed_up_stock_name_is_kept_beside_the_first(game):
    mod = game / "staging" / "Pack"
    stock = tga(mod / "Splash" / "Splash_stock.tga", 32, 8, depth=32, rows=noisy_rows(32, 8, bpp=4))
    old = stock.read_bytes()
    assert repair(game, mod)[0] == 1
    # the mod is updated: a different 32-bit original takes the name
    stock.write_bytes(tga(game / "x.tga", 32, 8, depth=32, rows=noisy_rows(32, 8, seed=9, bpp=4)).read_bytes())
    new = stock.read_bytes()
    assert repair(game, mod)[0] == 1
    kept = {p.name: p.read_bytes() for p in (mod / "Off").rglob("Splash_stock*") if not p.name.endswith(".sha256")}
    assert len(kept) == 2 and old in kept.values() and new in kept.values()


# ------------------------------------------------------------------------------------------------ Tidy's plan
def plan(mod, monkeypatch, tmp_path):
    monkeypatch.setattr(vt, "HERE", str(tmp_path))
    vt.NOTES.clear()
    return [(s, d, w) for s, d, w in vt.plan_mod(str(mod))]


def put(path, data=b"x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def test_wrapped_loading_screens_are_splash_files_not_screenshots(tmp_path, monkeypatch):
    mod = tmp_path / "staging" / "Loading Pack-1234-1-0"
    jpgs = [put(mod / "Loading Pack" / "splash" / f"{n:02d}.jpg", bytes([n])) for n in range(1, 6)]
    deep = put(mod / "Loading Pack" / "splash" / "regional" / "mine.png", b"deep")
    preview = put(mod / "Loading Pack" / "Preview.jpg", b"preview")                 # a screenshot, not a loading screen
    root_shot = put(mod / "Shot.jpg", b"shot")
    put(mod / "Pack.esp", b"TES3")
    moves = plan(mod, monkeypatch, tmp_path)
    to = {s: d for s, d, _w in moves}
    for n, p in enumerate(jpgs, 1):
        assert to[str(p)] == str(mod / "Splash" / f"{n:02d}.jpg")
    assert to[str(deep)] == str(mod / "Splash" / "regional" / "mine.png")
    assert os.path.dirname(to[str(root_shot)]) == str(mod / "Screenshots")        # a real screenshot: as before
    assert str(preview) not in to                                                 # moves with its wrapper, not as a splash
    assert to[str(mod / "Loading Pack")].startswith(str(mod / "Extras"))          # the rest of the wrapper: as before


def test_a_wrapper_with_only_loading_screens_is_removed_when_empty(tmp_path, monkeypatch):
    mod = tmp_path / "staging" / "Screens"
    a = put(mod / "Screens Wrapper" / "Splash" / "a.jpg")
    moves = plan(mod, monkeypatch, tmp_path)
    assert (str(a), str(mod / "Splash" / "a.jpg")) in [(s, d) for s, d, _w in moves]
    assert (str(mod / "Screens Wrapper"), None) in [(s, d) for s, d, _w in moves]
    assert not any(d and "Extras" in d for _s, d, _w in moves)


def test_a_splashes_folder_at_the_root_and_two_wrappers_deep_are_picked_but_not_deeper(tmp_path, monkeypatch):
    mod = tmp_path / "staging" / "Deep"
    root = put(mod / "Splashes" / "r.png")
    two = put(mod / "A" / "B" / "Splash" / "two.jpg")
    three = put(mod / "A" / "B" / "C" / "Splash" / "three.jpg")
    moves = {s: d for s, d, _w in plan(mod, monkeypatch, tmp_path)}
    assert moves[str(root)] == str(mod / "Splash" / "r.png")
    assert moves[str(two)] == str(mod / "Splash" / "two.jpg")
    assert str(three) not in moves                                   # the wrapper A moves whole, as before
    assert moves[str(mod / "A")] and "Extras" in moves[str(mod / "A")]


def test_game_folders_and_unsupported_files_are_left_out(tmp_path, monkeypatch):
    mod = tmp_path / "staging" / "Mixed"
    tex = put(mod / "W" / "Textures" / "Splash" / "ui.jpg")           # a texture folder
    gif = put(mod / "W" / "SPLASH" / "anim.gif")                      # not a supported loading-screen format
    txt = put(mod / "W" / "SPLASH" / "readme.txt")
    ok = put(mod / "W" / "SPLASH" / "x.TGA")                          # any spelling of the folder name
    moves = {s: d for s, d, _w in plan(mod, monkeypatch, tmp_path)}
    assert str(ok) in moves and moves[str(ok)] == str(mod / "Splash" / "x.TGA")
    for p in (tex, gif, txt):
        assert str(p) not in moves


def test_images_a_fomod_declares_stay_where_they_are(tmp_path, monkeypatch):
    mod = tmp_path / "staging" / "Choice"
    xml = ('<config><moduleImage path="splash/preview.jpg"/><installStep><optionalFileGroups><plugin>'
           '<description>d</description><image path="Splash\\banner.png"/></plugin></optionalFileGroups>'
           '</installStep></config>')
    (mod / "W" / "fomod").mkdir(parents=True)
    (mod / "W" / "fomod" / "ModuleConfig.xml").write_text(xml, encoding="utf-16")
    prev = put(mod / "W" / "splash" / "preview.jpg")
    banner = put(mod / "W" / "splash" / "banner.png")
    real = put(mod / "W" / "splash" / "real.jpg")
    moves = {s: d for s, d, _w in plan(mod, monkeypatch, tmp_path)}
    assert moves[str(real)] == str(mod / "Splash" / "real.jpg")
    assert str(prev) not in moves and str(banner) not in moves


def test_a_declared_image_with_an_xml_entity_in_its_name_stays(tmp_path, monkeypatch):
    mod = tmp_path / "staging" / "Amp"
    (mod / "W" / "fomod").mkdir(parents=True)
    (mod / "W" / "fomod" / "ModuleConfig.xml").write_text('<config><moduleImage path="splash/A &amp; B.png"/></config>',
                                                          encoding="utf-8")
    art = put(mod / "W" / "splash" / "A & B.png")
    real = put(mod / "W" / "splash" / "real.jpg")
    moves = {s: d for s, d, _w in plan(mod, monkeypatch, tmp_path)}
    assert str(art) not in moves
    assert moves[str(real)] == str(mod / "Splash" / "real.jpg")


def test_mixed_wrapper_moves_only_loose_splashes_and_keeps_installer_sources(tmp_path, monkeypatch):
    monkeypatch.setattr(vt, "JOURNAL", str(tmp_path / "journal.jsonl"))
    mod = tmp_path / "staging" / "Mixed"
    wrap = mod / "Mixed"
    installer = put(wrap / "fomod" / "ModuleConfig.xml", b"""<config>
        <file source="Splash/A &amp; B.jpg" destination="Splash/Optional.jpg"/>
        <folder source="Splash/Optional" destination="Splash"/>
        </config>""")
    option = put(wrap / "Splash" / "A & B.jpg", b"option")
    alternate = put(wrap / "Splash" / "Optional" / "alternate.jpg", b"alternate")
    readme = put(wrap / "readme.txt", b"readme")
    put(wrap / "Splash" / "loose.jpg", b"loose")

    assert vt.apply(plan(mod, monkeypatch, tmp_path), str(mod.parent)) == []
    assert (mod / "Splash" / "loose.jpg").read_bytes() == b"loose"
    assert all(path.is_file() for path in (installer, option, alternate, readme))
    assert plan(mod, monkeypatch, tmp_path) == []


def test_fomod_docs_and_quoted_splash_sources_survive_apply_and_undo(tmp_path, monkeypatch):
    monkeypatch.setattr(vt, "JOURNAL", str(tmp_path / "journal.jsonl"))
    mod = tmp_path / "staging" / "Mixed"
    manual = put(mod / "Docs" / "manual.txt", b"manual")
    art = put(mod / "Archive" / "Splash" / "Hero's Rest.dds", b"installer asset")
    loose = put(mod / "Archive" / "Splash" / "loose.jpg", b"loose")
    config = put(mod / "fomod" / "ModuleConfig.xml", b"""<config>
        <file source="Docs/manual.txt" destination="manual.txt"/>
        <file source="Archive/Splash/Hero's Rest.dds" destination="Splash/art.dds"/>
        </config>""")
    original = config.read_bytes()
    assert vt.apply(plan(mod, monkeypatch, tmp_path), str(mod.parent)) == []
    assert manual.read_bytes() == b"manual" and art.read_bytes() == b"installer asset"
    assert config.read_bytes() == original
    assert not loose.exists() and (mod / "Splash" / loose.name).read_bytes() == b"loose"
    assert vt.undo() == 0
    assert loose.read_bytes() == b"loose" and not (mod / "Splash" / loose.name).exists()


def test_a_malformed_installer_leaves_the_package_layout_alone(tmp_path):
    mod = tmp_path / "Mixed"
    put(mod / "fomod" / "ModuleConfig.xml", b"<config><file")
    put(mod / "Archive" / "Splash" / "loose.jpg")
    assert "FOMOD layout left alone" in vt.plan_mod(str(mod))


def test_a_taken_name_keeps_the_custom_screen_and_an_identical_one_goes_to_off(tmp_path, monkeypatch):
    mod = tmp_path / "staging" / "Names-9-1"
    put(mod / "Names.esp", b"TES3")
    put(mod / "Splash" / "same.jpg", b"same")
    put(mod / "Splash" / "other.jpg", b"mine")
    put(mod / "Splash" / "other_01.jpg", b"first collision")
    same = put(mod / "W" / "splash" / "same.jpg", b"same")             # a retry: identical to what is there
    other = put(mod / "W" / "splash" / "other.jpg", b"theirs")         # a different picture with the same name
    retry = put(mod / "W" / "splash" / "again.jpg", b"first collision")
    put(mod / "Splash" / "again_01.jpg", b"first collision")
    moves = {s: d for s, d, _w in plan(mod, monkeypatch, tmp_path)}
    assert moves[str(same)] == str(mod / "Off" / "Names" / "redundant splash sources" / "same.jpg")
    assert moves[str(other)] == str(mod / "Splash" / "other_02.jpg")  # _01 is taken by yet another file
    assert moves[str(retry)] == str(mod / "Splash" / "again.jpg")


def test_the_same_name_from_two_wrappers_is_planned_once_each(tmp_path, monkeypatch):
    mod = tmp_path / "staging" / "Two"
    a = put(mod / "A" / "splash" / "x.jpg", b"one")
    b = put(mod / "B" / "splash" / "x.jpg", b"two")
    c = put(mod / "C" / "splash" / "x.jpg", b"one")
    moves = {s: d for s, d, _w in plan(mod, monkeypatch, tmp_path)}
    assert moves[str(a)] == str(mod / "Splash" / "x.jpg")
    assert moves[str(b)] == str(mod / "Splash" / "x_01.jpg")
    assert "redundant splash sources" in moves[str(c)]


def test_a_second_plan_after_the_moves_changes_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(vt, "JOURNAL", str(tmp_path / "journal.jsonl"))
    mod = tmp_path / "staging" / "Again"
    put(mod / "Wrap" / "splash" / "a.jpg", b"a")
    put(mod / "Wrap" / "splash" / "b.jpg", b"b")
    moves = plan(mod, monkeypatch, tmp_path)
    assert vt.apply(moves, str(tmp_path / "staging")) == []
    assert sorted(p.name for p in (mod / "Splash").iterdir()) == ["a.jpg", "b.jpg"]
    assert not (mod / "Wrap").exists()
    assert plan(mod, monkeypatch, tmp_path) == []


@needs_texconv
def test_wrapped_jpegs_are_moved_by_tidy_then_normalized_by_the_asset_check(game, monkeypatch):
    monkeypatch.setattr(vt, "JOURNAL", str(game / "journal.jsonl"))
    staging = game / "staging"
    mod = staging / "Wrapped Screens"
    jpeg(mod / "Wrapped Screens" / "splash" / "1.jpg", 3000, 40)
    jpeg(mod / "Wrapped Screens" / "splash" / "2.jpg", 64, 32)
    jpeg(mod / "Wrapped Screens" / "splash" / "3.jpg", 64, 32, noisy=True)
    moves = plan(mod, monkeypatch, game)
    assert vt.apply(moves, str(staging)) == []
    assert sorted(p.name for p in (mod / "Splash").iterdir()) == ["1.jpg", "2.jpg", "3.jpg"]
    done, skipped = repair(game, mod, "Wrapped Screens")
    assert (done, skipped) == (3, [])
    assert sorted(p.name for p in (mod / "Splash").iterdir()) == ["1.tga", "2.tga", "3.tga"]
    assert head(mod / "Splash" / "1.tga")[:3] == (2048, 27, 24)
    assert head(mod / "Splash" / "2.tga")[:3] == (64, 32, 24)