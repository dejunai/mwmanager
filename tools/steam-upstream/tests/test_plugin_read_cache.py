"""Plugin-read cache: ESM-only retention, the 640 MB cap, invalidation, and routed readers."""
import os
import stat
import struct

import pytest

import mwdialog_tes3 as T
from conftest import m, misc, plugin, tes3


def _write(path, data):
    path.write_bytes(data)
    return str(path)


@pytest.fixture(autouse=True)
def _clean_cache():
    T.clear_read_cache()
    yield
    T.clear_read_cache()


def test_read_cache_keeps_esm_and_omwgame_not_esp(tmp_path, monkeypatch):
    monkeypatch.setattr(T, "_READ_CACHE_MAX", 2048)
    esm = _write(tmp_path / "Master.esm", tes3())
    omw = _write(tmp_path / "Master.omwgame", tes3())
    esp = _write(tmp_path / "Patch.esp", tes3())
    esm_data, omw_data, esp_data = T.read_plugin_bytes(esm), T.read_plugin_bytes(omw), T.read_plugin_bytes(esp)
    assert esm_data == tes3() and omw_data == tes3() and esp_data == tes3()
    assert T._READ_CACHE_BYTES == len(tes3()) * 2
    assert len(T._READ_CACHE) == 2
    assert os.path.normcase(os.path.abspath(esp)) not in T._READ_CACHE
    # a second read of the masters does not reopen them
    opened = []
    real_open = open

    def wrap(f, *a, **k):
        opened.append(os.path.basename(str(f)))
        return real_open(f, *a, **k)

    import builtins
    monkeypatch.setattr(builtins, "open", wrap)
    assert T.read_plugin_bytes(esm) == tes3()
    assert T.read_plugin_bytes(omw) == tes3()
    assert T.read_plugin_bytes(esp) == tes3()
    assert opened == ["Patch.esp"]


def test_read_cache_cap_is_respected_for_esms(tmp_path, monkeypatch):
    monkeypatch.setattr(T, "_READ_CACHE_MAX", 8)
    a = _write(tmp_path / "a.esm", b"aaaa")
    b = _write(tmp_path / "b.esm", b"bbbb")
    c = _write(tmp_path / "c.esm", b"ccccc")
    T.read_plugin_bytes(a)
    T.read_plugin_bytes(b)
    assert T._READ_CACHE_BYTES == 8
    assert T.read_plugin_bytes(c) == b"ccccc"
    assert T._READ_CACHE_BYTES == 8
    assert os.path.normcase(os.path.abspath(c)) not in T._READ_CACHE
    # earlier masters stay; ESPs never take their room
    esp = _write(tmp_path / "x.esp", b"xx")
    T.read_plugin_bytes(esp)
    assert T._READ_CACHE_BYTES == 8
    assert os.path.normcase(os.path.abspath(a)) in T._READ_CACHE


def test_read_cache_rereads_after_size_or_mtime_change(tmp_path, monkeypatch):
    monkeypatch.setattr(T, "_READ_CACHE_MAX", 1024)
    p = tmp_path / "Master.esm"
    first, second = tes3(), tes3(count=1) + misc("x")
    _write(p, first)
    assert T.read_plugin_bytes(str(p)) == first
    p.write_bytes(second)
    assert T.read_plugin_bytes(str(p)) == second
    # same size, new date: still re-read
    same = tes3(count=2)  # tes3() size may differ from tes3(count=2); use equal-length bodies
    # use an explicit payload so size can stay the same
    body = b"A" * 16
    q = tmp_path / "Same.esm"
    q.write_bytes(body)
    assert T.read_plugin_bytes(str(q)) is not None
    # bump mtime only
    st = q.stat()
    os.utime(q, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))
    opened = []
    real_open = open

    def wrap(f, *a, **k):
        opened.append(os.path.basename(str(f)))
        return real_open(f, *a, **k)

    import builtins
    monkeypatch.setattr(builtins, "open", wrap)
    assert T.read_plugin_bytes(str(q)) == body
    assert opened == ["Same.esm"]


def test_read_cache_rereads_after_write_plugin_bytes(tmp_path):
    p = tmp_path / "Master.esm"
    first, second = tes3(), tes3(count=1) + misc("x")
    _write(p, first)
    assert T.read_plugin_bytes(str(p)) == first
    T.write_plugin_bytes(str(p), second)
    assert T.read_plugin_bytes(str(p)) == second
    # keep_times would otherwise leave size+mtime unchanged
    st = p.stat()
    third = tes3(count=2) + misc("y")
    # pad not needed: write_plugin_bytes forgets even when dates are put back
    T.write_plugin_bytes(str(p), third, keep_times=st)
    # mtime was restored; size may differ, but forget_cached must have dropped the entry
    assert T.read_plugin_bytes(str(p)) == third


def test_read_cache_rereads_after_os_replace(tmp_path):
    p = tmp_path / "Master.esm"
    first, second = tes3(), tes3(count=1) + misc("x")
    _write(p, first)
    assert T.read_plugin_bytes(str(p)) == first
    tmp = tmp_path / "Master.esm.tmp"
    tmp.write_bytes(second)
    st = p.stat()
    os.replace(tmp, p)
    os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns))
    # without forget_cached this would be stale when size happens to match; after forget, it's fresh
    T.forget_cached(str(p))
    assert T.read_plugin_bytes(str(p)) == second


def test_routed_readers_return_identical_bytes(tmp_path):
    """The helpers that used to open plugins directly now go through read_plugin_bytes."""
    import mwdialog_records as recs
    import mwdialog_sortcheck as SC
    import mwdialog_mergeplan as MP
    import mwdialog_patchfile as PF
    import mwdialog_redundant as RD
    import mwdialog_mgeghosts as MG

    rec = misc("widget")
    data = tes3(count=1) + rec
    path = tmp_path / "Thing.esm"
    path.write_bytes(data)
    raw = path.read_bytes()
    got = T.read_plugin_bytes(str(path))
    assert got == raw == data

    extracted = recs.extract_record(str(path), "MISC", "widget")
    assert extracted == rec

    digests = SC.record_digests(str(path), "Thing.esm")
    assert digests  # at least the MISC

    foot = MP.cell_footprint(str(path))
    assert isinstance(foot, dict) and "interiors" in foot

    covered = m.patch_contents(str(path))
    assert isinstance(covered, set)

    keys = m._cell_keys_of(str(path))
    assert keys == set()

    profile = RD.plugin_profile(str(path))
    assert profile["size"] == len(data)

    ids, doors = MG.exterior_placements([("Thing.esm", str(path))])
    assert isinstance(ids, dict)
