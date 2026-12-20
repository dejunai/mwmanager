"""0.100.4 audits: a failed in-place write puts the old bytes back; a broken \\x escape is not a crash."""
import os

import pytest

import mwdialog_lua as L
import mwdialog_tes3 as T


def test_a_failed_in_place_write_keeps_the_old_bytes(tmp_path, monkeypatch):
    p = tmp_path / "Mod.esp"
    p.write_bytes(b"old bytes, a whole plugin")
    calls = []
    real = os.fsync

    def failing(fd):
        calls.append(fd)
        if len(calls) == 2:                      # the first is the temporary copy, the second the plugin itself
            raise OSError("disk full")
        return real(fd)

    monkeypatch.setattr(T.os, "fsync", failing)
    monkeypatch.setattr(T.MS, "must_replace", lambda path: False)
    with pytest.raises(OSError):
        T.safe_write_bytes(str(p), b"new and longer bytes that did not make it")
    assert p.read_bytes() == b"old bytes, a whole plugin"


@pytest.mark.parametrize("raw", [r'"\xZZ"', r'"\x"', r'"\x4"'])
def test_a_broken_hex_escape_has_no_value(raw):
    assert L.string_value(raw) is None
    assert L.string_value(r'"\x41"') == "A"
