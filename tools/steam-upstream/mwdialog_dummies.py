"""mwdialog_dummies.py - stand-in files for broken assets, and core game file lookups.

Used by vortex_tidy.py (the asset check) and re-exported there, so every name stays callable from it.
A broken file the asset check can't repair gets a dummy put in its place: made in code for textures,
icons and sounds; the game's Dwemer coin (or an empty invisible model) for models; for any other type,
a copy of a core game file from Morrowind.bsa, Tribunal.bsa, Bloodmoon.bsa or the core loose Video and
Fonts folders.

The host module (vortex_tidy) shares its settings: HERE, NO_COINS, CORE_MISSING and _reference_text.
Call bind(vortex_tidy) once at import so the moved code reads the host's values, not a copy.
"""
import hashlib
import json
import os
import struct

import mwdialog_paths as MP
import mwdialog_staged as MS
import mwdialog_text as MT
print = MT.printer()                             # noqa: A001

_HOST = None


def bind(host):
    """Share the host module's settings: HERE, NO_COINS, CORE_MISSING and _reference_text."""
    global _HOST
    _HOST = host


def _host():
    if _HOST is not None:
        return _HOST
    import vortex_tidy
    return vortex_tidy


# A file the asset check finds broken (empty, not the format its name says, truncated, a model the game crashes
# on, an MP3 with no audio) can't be repaired: the original goes to <mod>\Off\broken\<plugin>\<path> (where the
# asset tools already keep broken originals) and a small valid file of the same format takes its place, so the
# plugins and models naming it still find one. Beside the kept original, <original>.tidy-dummy records the
# dummy's path and SHA-256: a later run knows the file at that path is tidy's dummy (while it is unchanged) and
# neither reports it nor replaces it again. Like every repair, it is journaled: --undo puts the original back and
# removes the dummy's Off copy and its mark.
DUMMY_MARK = ".tidy-dummy"


def _rk(rel):
    return rel.replace("/", "\\").strip("\\").lower()


def _placeholder_bgra(rel):
    """The colour mwdialog_media's placeholder textures use: a flat normal map for *_n / *_nm..., black for
    glow, reflection and specular maps (so they add nothing), plain grey otherwise."""
    stem = os.path.splitext(os.path.basename(rel.replace("\\", "/")).lower())[0]
    if stem.endswith(("_nm", "_n", "_normal", "_nrm")):
        return (255, 128, 128, 255)
    if stem.endswith(("_glow", "_g", "_ref", "_spec", "_s", "_em", "_lum")):
        return (0, 0, 0, 255)
    return (128, 128, 128, 255)


def dummy_tga(rel):
    """A 4x4 uncompressed 24-bit TGA in the placeholder colour."""
    b, g, r, _a = _placeholder_bgra(rel)
    head = struct.pack("<BBBHHBHHHHBB", 0, 0, 2, 0, 0, 0, 0, 0, 4, 4, 24, 0)
    return head + bytes((b, g, r)) * 16


def dummy_bmp(rel):
    """A 4x4 24-bit BMP in the placeholder colour (rows of 12 bytes: no padding needed)."""
    b, g, r, _a = _placeholder_bgra(rel)
    px = bytes((b, g, r)) * 16
    return (struct.pack("<2sIHHI", b"BM", 54 + len(px), 0, 0, 54)
            + struct.pack("<IiiHHIIiiII", 40, 4, 4, 1, 24, 0, len(px), 2835, 2835, 0, 0) + px)


def dummy_png(rel):
    """A 4x4 8-bit RGB PNG in the placeholder colour."""
    import zlib
    b, g, r, _a = _placeholder_bgra(rel)

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    rows = b"".join(b"\0" + bytes((r, g, b)) * 4 for _ in range(4))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 4, 4, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b""))


def dummy_dds(rel):
    """A 4x4 uncompressed DDS in the placeholder colour (as mwdialog_media's placeholder_dds)."""
    w = h = 4
    head = struct.pack("<4sIIIIIII44sIIIIIIIIIIIII", b"DDS ", 124, 0x100F, h, w, w * 4, 0, 0, bytes(44),
                       32, 0x41, 0, 32, 0x00FF0000, 0x0000FF00, 0x000000FF, 0xFF000000, 0x1000, 0, 0, 0, 0)
    return head + bytes(_placeholder_bgra(rel)) * (w * h)


def dummy_icon():
    """A 32x32 inventory icon (as mwdialog_media's placeholder_icon): a grey square with a red "!", so a missing
    icon is visible."""
    w = h = 32
    head = struct.pack("<4sIIIIIII44sIIIIIIIIIIIII", b"DDS ", 124, 0x100F, h, w, w * 4, 0, 0, bytes(44),
                       32, 0x41, 0, 32, 0x00FF0000, 0x0000FF00, 0x000000FF, 0xFF000000, 0x1000, 0, 0, 0, 0)
    px = bytearray()
    for y in range(h):
        for x in range(w):
            edge = x in (0, w - 1) or y in (0, h - 1)
            bar = 13 <= x <= 18 and 4 <= y <= 20 and not (y >= 17 and x in (13, 18))
            dot = 13 <= x <= 18 and 23 <= y <= 27
            px += bytes((40, 40, 210, 255)) if bar or dot else \
                bytes((60, 60, 60, 255)) if edge else bytes((110, 110, 110, 255))
    return head + bytes(px)


def dummy_jpg(rel):
    """An 8x8 greyscale baseline JPEG, flat, in the placeholder colour's brightness: one block whose only
    coefficient is its DC term (quantisation 1), with one-code Huffman tables."""
    b, g, r, _a = _placeholder_bgra(rel)
    dc = 8 * (int(round(0.299 * r + 0.587 * g + 0.114 * b)) - 128)    # a flat block's DC term is 8x its level
    cat = abs(dc).bit_length()
    bits = "0"                                                         # the DC table's one code: category `cat`
    if cat:
        bits += format(dc if dc > 0 else dc + (1 << cat) - 1, f"0{cat}b")
    bits += "0"                                                        # the AC table's one code: end of block
    bits += "1" * (-len(bits) % 8)
    scan = bytearray()
    for i in range(0, len(bits), 8):
        scan.append(int(bits[i:i + 8], 2))
        if scan[-1] == 0xFF:
            scan.append(0)                                             # byte stuffing

    def seg(marker, body):
        return struct.pack(">BBH", 0xFF, marker, len(body) + 2) + body

    def dht(cls, sym):
        return seg(0xC4, bytes((cls << 4,)) + bytes((1,)) + bytes(15) + bytes((sym,)))
    return (b"\xff\xd8" + seg(0xDB, b"\0" + b"\1" * 64)
            + seg(0xC0, struct.pack(">BHHB", 8, 8, 8, 1) + b"\x01\x11\x00")
            + dht(0, cat) + dht(1, 0)
            + seg(0xDA, b"\x01\x01\x00\x00\x3f\x00") + bytes(scan) + b"\xff\xd9")


def dummy_wav():
    """0.2 s of silence: 22,050 Hz mono 16-bit PCM."""
    rate, n = 22050, 4410
    data = bytes(2 * n)
    return (b"RIFF" + struct.pack("<I", 36 + len(data)) + b"WAVEfmt "
            + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16) + b"data" + struct.pack("<I", len(data)) + data)


def dummy_mp3():
    """Silence: 8 MPEG-1 Layer III frames (128 kbit/s, 44.1 kHz, 417 bytes each) whose side information is all
    zero - no audio data, so every frame decodes as silence."""
    return (b"\xff\xfb\x90\x64" + bytes(413)) * 8


NIF_HEAD = b"NetImmerse File Format, Version 4.0.0.2\n"


def dummy_nif():
    """The smallest model the game loads: a NIF 4.0.0.2 with one empty NiNode (no name links, identity transform,
    no properties, children or effects) as its root. It draws nothing - the asset tools treat a lone empty node
    as made so on purpose."""
    def s(t):
        return struct.pack("<I", len(t)) + t
    node = (s(b"NiNode") + s(b"vortex_tidy dummy") + struct.pack("<ii", -1, -1) + struct.pack("<H", 0)
            + struct.pack("<3f", 0, 0, 0) + struct.pack("<9f", 1, 0, 0, 0, 1, 0, 0, 0, 1) + struct.pack("<f", 1)
            + struct.pack("<3f", 0, 0, 0) + struct.pack("<IIII", 0, 0, 0, 0))   # properties, bbox, children, effects
    return NIF_HEAD + struct.pack("<II", 0x04000002, 1) + node + struct.pack("<Ii", 1, 0)


GENERATED = {".dds": "a 4x4 placeholder texture", ".tga": "a 4x4 placeholder TGA", ".bmp": "a 4x4 placeholder BMP",
             ".png": "a 4x4 placeholder PNG", ".jpg": "an 8x8 placeholder JPEG", ".jpeg": "an 8x8 placeholder JPEG",
             ".wav": "a silent WAV", ".mp3": "a silent MP3", ".nif": "an empty, invisible model (one empty node)"}

# Models: by default a missing or broken mesh gets the game's Dwemer coin (the stand-in mwdialog_check --fix uses,
# read out of the core Morrowind.bsa), so the gap is easy to spot in the game without its giant error marker.
# --no-coins (NO_COINS) uses the empty, invisible model made in code instead; so does a game without the coin in
# its Morrowind.bsa, and the plan says so. The plan line says which ({"dummy": "coin"} or "empty"), so --apply
# refuses a plan made in the other mode. Either kind is marked the same way (.tidy-dummy, by its SHA-256), so a
# later run in the other mode leaves the dummies already there alone.
NO_COINS = False
COIN_NIF = "meshes\\m\\misc_dwrv_coin00.nif"
COIN_WHAT = "the game's Dwemer coin (misc_dwrv_coin00.nif from Morrowind.bsa)"
NO_COIN_NOTE = "the Dwemer coin isn't in Morrowind.bsa here"


# Core game files tidy looks for by name and expects as shipped: Morrowind.bsa itself, the coin in it and the
# .kf stand-in in it. One that is missing or changed is collected here (CORE_MISSING: key -> [what is wrong,
# [what tidy did instead]]) and shown once per run as a warning that the core files were altered (core_warning,
# printed at the end of the run and written at the end of the plan file). It never stops anything. Tribunal.bsa
# and Bloodmoon.bsa are optional sources (a copy may come from them when there): never warned about. Without a
# Data Files folder at all tidy is simply not in a game folder: not warned about either (assets_check notes it).
CORE_MISSING = {}
CORE_WARN_HEAD = "WARNING: THE CORE MORROWIND GAME FILES HAVE BEEN ALTERED"


def _core_missing(key, what, instead):
    if os.path.isdir(_data_dir()):
        got = _host().CORE_MISSING.setdefault(key, [what, []])
        if instead not in got[1]:
            got[1].append(instead)


def core_warning():
    """The core-files warning (lines, no trailing newline), or [] when nothing core was found missing."""
    missing = _host().CORE_MISSING
    if not missing:
        return []
    bar = "!" * 78
    out = [bar, CORE_WARN_HEAD, ""]
    for what, instead in missing.values():
        out += [f"  - {what}", f"    ({'; '.join(instead)})"]
    out += ["",
            "  The game's own archives must stay exactly as shipped: mods override them, they never replace",
            "  them. A modified, replaced or missing core file can break the game and every mod built on it,",
            "  in ways no tool can detect. vortex_tidy carried on (nothing was blocked), but you should restore",
            "  the original files now: in Steam, right-click Morrowind > Properties > Installed Files > Verify",
            "  integrity of game files (GOG Galaxy: Manage installation > Verify / Repair), or reinstall the",
            "  game's original Morrowind.bsa. Then run vortex_tidy again.",
            bar]
    return out


def print_core_warning():
    lines = core_warning()
    if lines:
        print("\n" + "\n".join(lines))


def coin_nif():
    """The Dwemer coin model out of the core Morrowind.bsa (nothing written anywhere), or None (and the core
    files warning: the coin is a known core file)."""
    import mwdialog_bsa as BSA
    bsa = os.path.join(_data_dir(), "Morrowind.bsa")
    instead = "broken models get the empty, invisible model instead of the Dwemer coin"
    if not os.path.isfile(bsa):
        _core_missing("Morrowind.bsa", "Morrowind.bsa is missing from Data Files", instead)
        return None
    try:
        entry = BSA.bsa_index(bsa).get(COIN_NIF)
        if entry is None:
            _core_missing(COIN_NIF, f"{COIN_NIF} is not in Morrowind.bsa", instead)
            return None
        with open(bsa, "rb") as f:
            f.seek(entry[0])
            b = f.read(entry[1])
    except (OSError, ValueError, struct.error, BSA.FormatError) as e:
        _core_missing("Morrowind.bsa", f"Morrowind.bsa can't be read ({e})", instead)
        return None
    if len(b) == entry[1] and b.startswith(NIF_HEAD):
        return b
    _core_missing(COIN_NIF, f"{COIN_NIF} in Morrowind.bsa is not a Morrowind model any more", instead)
    return None


def nif_dummy(kind=None):
    """(bytes, what, kind "coin"/"empty") of a model dummy: kind None follows NO_COINS (the coin, else - or
    without one in Morrowind.bsa - the empty model); "coin" is the coin or (None, why, "coin")."""
    want = kind or ("empty" if _host().NO_COINS else "coin")
    if want == "coin":
        b = coin_nif()
        if b is not None:
            return b, COIN_WHAT, "coin"
        if kind == "coin":
            return None, f"{NO_COIN_NOTE} any more", "coin"
        return dummy_nif(), f"{GENERATED['.nif']}, as {NO_COIN_NOTE}", "empty"
    return dummy_nif(), GENERATED[".nif"], "empty"


def generate_dummy(rel):
    """(bytes, what) of a dummy made in code for rel's type, or None."""
    ext = os.path.splitext(rel)[1].lower()
    if ext == ".dds" and _rk(rel).startswith("icons\\"):
        return dummy_icon(), "a 32x32 placeholder icon"
    make = {".dds": dummy_dds, ".tga": dummy_tga, ".bmp": dummy_bmp, ".png": dummy_png, ".jpg": dummy_jpg,
            ".jpeg": dummy_jpg, ".wav": lambda r: dummy_wav(), ".mp3": lambda r: dummy_mp3(),
            ".nif": lambda r: dummy_nif()}.get(ext)
    return (make(rel), GENERATED[ext]) if make else None


# A type no dummy can be made for in code (.kf animations, .bik videos, .fnt/.tex fonts...) gets a copy of a core
# game file of that type: from Morrowind.bsa, Tribunal.bsa, Bloodmoon.bsa, or core loose files in Data Files (the
# Video and Fonts folders; a file Vortex deployed, a hard link, never counts). First choice: the core file at the
# same path (the one the mod replaces); then one nothing uses (its name appears in none of the active plugins nor
# in Morrowind.ini); for a .kf then the small animation the asset tools always used (xin_dagoth_bridge00.kf);
# then any core file of the type. Each type's pick is cached in vortex_tidy_dummy_sources.json until the plugins,
# Morrowind.ini or the archives change. Nothing is copied out ahead of time and no dummy file is shipped.
CORE_BSAS = ("Morrowind.bsa", "Tribunal.bsa", "Bloodmoon.bsa")
CORE_LOOSE_DIRS = ("video", "fonts")
KF_FALLBACK = "meshes\\i\\xin_dagoth_bridge00.kf"
DUMMY_SOURCES = "vortex_tidy_dummy_sources.json"


def _data_dir():
    return os.path.join(_host().HERE, "Data Files")


def _ini_plugins(game_dir):
    """The plugins Morrowind.ini loads ([Game Files] GameFileN=), or None without an ini."""
    try:
        with open(os.path.join(game_dir, "Morrowind.ini"), encoding="cp1252", errors="replace") as f:
            text = f.read()
    except OSError:
        return None
    out, on = [], False
    for ln in text.splitlines():
        s = ln.strip()
        if s.startswith("["):
            on = s.lower() == "[game files]"
        elif on and s.lower().startswith("gamefile") and "=" in s:
            out.append(s.split("=", 1)[1].strip())
    return out


def _reference_files(staging):
    """The files whose text says what the game uses: Morrowind.ini, the base game's masters it loads (Morrowind,
    Tribunal, Bloodmoon .esm: a read-only exception, mwdialog_staged) and every staged mod's plugins (which may be
    active once deployed). No other plugin in Data Files is read before deploy."""
    data = _data_dir()
    out = [os.path.join(_host().HERE, "Morrowind.ini")]
    names = _ini_plugins(_host().HERE)
    if names is None:
        names = ["Morrowind.esm", "Tribunal.esm", "Bloodmoon.esm"]
    out += [os.path.join(data, n) for n in names if n.lower() in MS.CORE_MASTERS]
    for d in (os.listdir(staging) if staging and os.path.isdir(staging) else ()):
        md = os.path.join(staging, d)
        if os.path.isdir(md):
            out += [os.path.join(md, e) for e in os.listdir(md) if os.path.splitext(e)[1].lower() in (".esm", ".esp")]
    return [p for p in out if os.path.isfile(p)]


def _stat_sig(paths):
    rows = []
    for p in paths:
        try:
            st = os.stat(p)
            rows.append([os.path.normcase(p), st.st_size, st.st_mtime_ns])
        except OSError:
            pass
    return hashlib.sha1(json.dumps(sorted(rows)).encode()).hexdigest()


def _core_candidates(ext):
    """[(kind "bsa"/"loose", archive or "", path under Data Files, offset, size)] of the core files of a type."""
    import mwdialog_bsa as BSA
    data, out = _data_dir(), []
    instead = f"a {ext} dummy is copied from the other core files, if any"
    for name in CORE_BSAS:
        p = os.path.join(data, name)
        if not os.path.isfile(p):
            if name == "Morrowind.bsa":
                _core_missing(name, "Morrowind.bsa is missing from Data Files", instead)
            continue
        try:
            idx = BSA.bsa_index(p)
        except (OSError, ValueError, struct.error, BSA.FormatError) as e:
            if name == "Morrowind.bsa":
                _core_missing(name, f"Morrowind.bsa can't be read ({e})", instead)
            continue
        if name == "Morrowind.bsa" and ext == ".kf" and KF_FALLBACK not in idx:
            _core_missing(KF_FALLBACK, f"{KF_FALLBACK} is not in Morrowind.bsa",
                          "a .kf dummy is copied from the other core animations, if any")
        out += [("bsa", name, n, off, size) for n, (off, size) in sorted(idx.items()) if n.endswith(ext) and size > 0]
    relative = MP.relative_to(data)
    for top in (os.listdir(data) if os.path.isdir(data) else ()):
        if top.lower() not in CORE_LOOSE_DIRS:
            continue
        for dp, _ds, fns in os.walk(os.path.join(data, top)):
            for fn in sorted(fns):
                if not fn.lower().endswith(ext):
                    continue
                p = os.path.join(dp, fn)
                try:
                    st = os.stat(p)
                except OSError:
                    continue
                if st.st_nlink == 1 and st.st_size > 0:        # a Vortex-deployed file is a hard link: not core
                    out.append(("loose", "", relative(p).lower(), 0, st.st_size))
    return out


def _read_core(c):
    kind, bsa, rel, off, size = c
    data = _data_dir()
    if kind == "bsa":
        with open(os.path.join(data, bsa), "rb") as f:
            f.seek(off)
            b = f.read(size)
    else:
        with open(os.path.join(data, rel), "rb") as f:
            b = f.read()
    if len(b) != size:
        raise OSError(f"{rel}: read {len(b)} of {size} bytes")
    return b


def _core_label(c, how):
    kind, bsa, rel, _off, _size = c
    name = rel.replace("\\", "/").rsplit("/", 1)[-1]
    return f"a copy of the game's {name} ({bsa if kind == 'bsa' else 'Data Files'}; {how})"


def _used(c, ext, text):
    stem = os.path.splitext(c[2].replace("/", "\\").split("\\")[-1])[0].lower()
    if ext == ".kf" and stem.startswith("x"):
        stem = stem[1:]                               # x<model>.kf plays for <model>.nif
    return stem.encode("cp1252", "replace") in text


_REF_TEXT = {}


def _reference_text(files):
    key = _stat_sig(files)
    if key not in _REF_TEXT:
        parts = []
        for p in files:
            try:
                with open(p, "rb") as f:
                    parts.append(f.read().lower())
            except OSError:
                pass
        _REF_TEXT.clear()
        _REF_TEXT[key] = b"\n".join(parts)
    return _REF_TEXT[key]


def core_dummy(rel, staging=None):
    """(bytes, what) of a core game file to stand in for a broken file at rel, or None (see above)."""
    ext = os.path.splitext(rel)[1].lower()
    if not ext:
        return None
    cands = _core_candidates(ext)
    if not cands:
        return None
    k = _rk(rel)
    for c in cands:                                   # the core file the mod's file replaces
        if c[2].replace("/", "\\").lower() == k:
            return _read_core(c), _core_label(c, "the original this file replaces")
    files = _reference_files(staging)
    sig = hashlib.sha1((_stat_sig(files) + _stat_sig([os.path.join(_data_dir(), n) for n in CORE_BSAS])).encode()
                       ).hexdigest()
    cache_path = MP.state_path(_host().HERE, DUMMY_SOURCES)
    try:
        with open(cache_path, encoding="utf-8") as f:
            cache = json.load(f)
    except (OSError, ValueError):
        cache = {}
    hit = cache.get(ext) if isinstance(cache, dict) else None
    if isinstance(hit, dict) and hit.get("sig") == sig:
        c = next((x for x in cands if list(x[:3]) == hit.get("pick")), None)
        if c is not None:
            try:
                b = _read_core(c)
                if _sha256_bytes(b) == hit.get("sha"):
                    return b, _core_label(c, hit.get("how", "cached choice"))
            except OSError:
                pass
    text = _host()._reference_text(files)
    pick = how = None
    unused = sorted((c for c in cands if not _used(c, ext, text)), key=lambda c: (c[4], c[2]))
    if unused:
        pick, how = unused[0], "nothing in your plugins uses it"
    elif ext == ".kf":
        pick = next((c for c in cands if c[2] == KF_FALLBACK), None)
        how = "the small animation the asset tools use as a stand-in"
    if pick is None:
        pick, how = sorted(cands, key=lambda c: (c[4], c[2]))[0], "no unused one was found, so a used one"
    b = _read_core(pick)
    cache[ext] = {"sig": sig, "pick": list(pick[:3]), "sha": _sha256_bytes(b), "how": how}
    try:
        os.makedirs(os.path.dirname(os.path.abspath(cache_path)), exist_ok=True)
        with open(cache_path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(cache, f, indent=1, sort_keys=True)
        os.replace(cache_path + ".tmp", cache_path)
    except OSError:
        pass                                          # only the cache: the pick stands
    return b, _core_label(pick, how)


def dummy_bytes(rel, m=None, staging=None, nif=None):
    """(bytes, what it is) of the dummy for a broken file at rel, or (None, why there is none): a model gets the
    coin or the empty model (nif_dummy; nif: the kind the plan named), another type one made in code when it
    can be (GENERATED), else a copy of a core game file. m is not used (kept for callers)."""
    if os.path.splitext(rel)[1].lower() == ".nif":
        return nif_dummy(nif)[:2]
    got = generate_dummy(rel)
    if got:
        return got
    ext = os.path.splitext(rel)[1].lower()
    try:
        got = core_dummy(rel, staging)
    except OSError as e:
        return None, f"no dummy for {ext} files: the core game file couldn't be read ({e})"
    if got:
        return got
    return None, (f"no dummy for {ext or 'extension-less'} files: none can be made in code and the game data has "
                  f"no core file of that type to copy (it would need a dummy shipped with the tools)")


def _sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()
