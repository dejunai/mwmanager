"""Security regressions for mwdialog_scriptfix / mwdialog_bsa.

F-034/F-035/F-036: separator regexes repartitioned whitespace (catastrophic backtracking on malformed plugin source).
F-015: nested guards rescanned and retained every enclosed play (quadratic work and memory).
F-037: an archive member range past the archive end was read in full without validation.
"""
import struct
import time
import types

import pytest

import mwdialog_bsa as BSA
import mwdialog_scriptfix as SF


def _quick(fn, *args, limit=1.0):
    """Run fn and return its result; fail if it takes longer than `limit` seconds."""
    t = time.perf_counter()
    got = fn(*args)
    dt = time.perf_counter() - t
    assert dt < limit, f"took {dt:.3f}s (limit {limit}s)"
    return got


# ---------------------------------------------------------------- F-034: GetSoundPlaying condition parsing

def test_gsp_regex_does_not_backtrack_cubically_on_whitespace():
    assert _quick(SF.GSP_RE.match, "GetSoundPlaying x" + " " * 60000 + "== 0") is not None
    assert _quick(SF.GSP_RE.match, "GetSoundPlaying x" + " " * 60000 + "junk") is None
    assert _quick(SF.GSP_RE.match, "GetSoundPlaying " + " " * 60000 + '"unclosed') is None
    assert _quick(SF.guard_kind, "( GetSoundPlaying " + " " * 60000 + '"unclosed )') is None


def test_gsp_regex_still_parses_valid_conditions():
    assert SF.guard_kind('( GetSoundPlaying "boat creak" == 0 )') == ("", "boat creak", "off")
    assert SF.guard_kind('GetSoundPlaying, "bell"') == ("", "bell", "on")
    assert SF.guard_kind('Player->GetSoundPlaying "plainsNL" = 1') == ("player", "plainsnl", "on")
    assert SF.guard_kind('GetSoundPlaying "x"   ==   0  ') == ("", "x", "off")


# ---------------------------------------------------------------- F-035: PlaySound command parsing

def test_play_regex_does_not_backtrack_on_whitespace():
    assert _quick(SF.PLAY_RE.match, "PlaySound " + " " * 60000 + '"unclosed') is None
    assert _quick(SF.PLAY_RE.match, "PlaySound, " + " " * 60000) is None
    assert _quick(SF.weather_loop, ["PlayLoopSound3D " + " " * 60000], {}) is None


def test_play_regex_still_parses_valid_commands():
    m = SF.PLAY_RE.match('PlayLoopSound3DVP "Boat Creak" 0.4, 1.0')
    assert (SF._unquote(m.group(1)), m.group(2).lower(), SF._unquote(m.group(3))) == ("", "playloopsound3dvp", "boat creak")
    assert SF.play_args("playloopsound3dvp", m.group(4)) == 1.0
    m = SF.PLAY_RE.match('Player->PlaySound, "bell" , 1.0')
    assert SF._unquote(m.group(1)) == "player" and SF._unquote(m.group(3)) == "bell"
    assert SF.PLAY_RE.match('PlaySound "bell"').group(3) == '"bell"'


# ---------------------------------------------------------------- F-036: StopSound command parsing

def test_stop_regex_does_not_backtrack_on_whitespace():
    assert _quick(SF.STOP_RE.match, "StopSound " + " " * 60000) is None
    assert _quick(SF.STOP_RE.match, 'StopSound "x" ' + " " * 60000 + "y") is None


def test_stop_regex_still_parses_valid_commands():
    assert SF._unquote(SF.STOP_RE.match('StopSound, "WIND"').group(2)) == "wind"
    assert SF._unquote(SF.STOP_RE.match("StopSound wind").group(2)) == "wind"
    m = SF.STOP_RE.match('Player->StopSound "wind"')
    assert SF._unquote(m.group(1)) == "player" and SF._unquote(m.group(2)) == "wind"


# ---------------------------------------------------------------- F-015: nested guards

def _nested(n, sounds=None):
    """n nested guards, one sound/play per guard."""
    sounds = sounds or [f"s{i}" for i in range(n)]
    lines = ["begin Deep"]
    for i, s in enumerate(sounds):
        lines.append("\t" * i + f'if ( GetSoundPlaying "{s}" == 0 )')
    for s in reversed(sounds):
        lines.append(f'\tPlayLoopSound3D "{s}"')
    for i in reversed(range(len(sounds))):
        lines.append("\t" * i + "endif")
    lines.append("end")
    return "\n".join(lines) + "\n"


def test_nested_guards_are_rewritten_and_bounded():
    src = _nested(12)
    new, groups = _quick(lambda t: SF.rewrite(t.replace("\n", "\r\n"), lambda _s: 10.0), src, limit=2.0)
    assert len(groups) == 12 and all(g["kind"] == "loop" for g in groups)
    assert len({g["var"] for g in groups}) == 12


def test_deeply_nested_guards_hit_the_work_budget_and_are_left_alone():
    # 150 nested guards each enclosing a play: the old code copied ~11k play tuples; the budget skips the script
    src = _nested(150, sounds=["same"] * 150)
    with pytest.raises(SF.Skip, match="too many"):
        _quick(lambda t: SF.rewrite(t.replace("\n", "\r\n"), lambda _s: 10.0), src, limit=2.0)


# ---------------------------------------------------------------- F-037: BSA member ranges

def _bsa(files, declared=None):
    """A small TES3 BSA. `declared` optionally overrides each member's (size, offset) pair."""
    c = len(files)
    names = b"".join(n.encode() + b"\0" for n, _d in files)
    noffs, o = [], 0
    for n, _d in files:
        noffs.append(o)
        o += len(n) + 1
    so, doff = b"", 0
    for i, (_n, d) in enumerate(files):
        size, off = (declared[i] if declared else (len(d), doff))
        so += struct.pack("<II", size, off)
        doff += len(d)
    dir_ = so + struct.pack(f"<{c}I", *noffs) + names
    return struct.pack("<III", 0x100, len(dir_), c) + dir_ + b"\0" * 8 * c + b"".join(d for _n, d in files)


def test_bsa_member_past_the_archive_end_is_rejected(tmp_path):
    p = tmp_path / "bad.bsa"
    # claims 100000 bytes where only 4 exist
    p.write_bytes(_bsa([("sound\\a.wav", b"RIFF")], declared=[(100000, 0)]))
    with pytest.raises(BSA.FormatError, match="outside"):
        BSA.bsa_index(str(p))


def test_valid_bsa_member_range_still_reads(tmp_path):
    p = tmp_path / "ok.bsa"
    p.write_bytes(_bsa([("sound\\a.wav", b"RIFFdata")]))
    off, size = BSA.bsa_index(str(p))["sound\\a.wav"]
    assert p.read_bytes()[off:off + size] == b"RIFFdata"


def _lengths(tmp_path, bsas, measured):
    sl = SF.SoundLengths.__new__(SF.SoundLengths)
    sl.files = {"bell": "a.wav"}
    sl.data_dir = str(tmp_path / "Data Files")
    sl.bsas = bsas
    sl.memo, sl.cache, sl.ffprobe = {}, {}, None
    sl.SC = types.SimpleNamespace(sound_duration=lambda path, probe: (measured.append(open(path, "rb").read()), 10.0)[1])
    return sl


def test_sound_lengths_skips_a_bad_bsa_member_and_copies_valid_bytes(tmp_path):
    bad = tmp_path / "bad.bsa"
    bad.write_bytes(_bsa([("sound\\a.wav", b"RIFF")], declared=[(50000, 0)]))
    good = tmp_path / "good.bsa"
    good.write_bytes(_bsa([("sound\\a.wav", b"RIFFdata")]))
    seen = []
    assert _lengths(tmp_path, [str(bad)], seen)("bell") is None and not seen
    assert _lengths(tmp_path, [str(bad), str(good)], seen)("bell") == 10.0
    assert seen == [b"RIFFdata"]


def test_sound_lengths_skips_members_over_the_copy_limit(tmp_path, monkeypatch):
    good = tmp_path / "good.bsa"
    good.write_bytes(_bsa([("sound\\a.wav", b"RIFFdata")]))
    monkeypatch.setattr(SF, "MAX_SOUND_BYTES", 4)
    seen = []
    assert _lengths(tmp_path, [str(good)], seen)("bell") is None and not seen
