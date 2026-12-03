"""A <plugin>.mwdtmp that safe_write_bytes left (a write that failed or was cut off) is reported at the start of a
run, saying which copy reads as a whole plugin; nothing is changed."""
from conftest import m, plugin


def test_each_leftover_says_which_copy_is_whole(tmp_path):
    whole = plugin(tmp_path / "Good.esp", [], [])
    (tmp_path / "Good.esp.mwdtmp").write_bytes(whole)                       # the plugin is fine
    (tmp_path / "Broken.esp").write_bytes(whole[:10])                       # cut off mid-write
    (tmp_path / "Broken.esp.mwdtmp").write_bytes(whole)
    (tmp_path / "Gone.esp.mwdtmp").write_bytes(whole)                       # the plugin itself missing
    (tmp_path / "Both.esp").write_bytes(b"junk")
    (tmp_path / "Both.esp.mwdtmp").write_bytes(b"junk")
    lines = m.unfinished_writes(str(tmp_path))
    by = {ln.split()[1]: ln for ln in lines}
    assert set(by) == {"Good.esp.mwdtmp", "Broken.esp.mwdtmp", "Gone.esp.mwdtmp", "Both.esp.mwdtmp"}
    assert "can be deleted" in by["Good.esp.mwdtmp"]
    assert "rename this file over it" in by["Broken.esp.mwdtmp"]
    assert "plugin itself is missing" in by["Gone.esp.mwdtmp"]
    assert "neither reads" in by["Both.esp.mwdtmp"]
    assert (tmp_path / "Broken.esp").read_bytes() == whole[:10]             # nothing changed
    assert m.unfinished_writes(str(tmp_path / "nowhere")) == []
