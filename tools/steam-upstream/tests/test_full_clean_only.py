import pytest

from conftest import m, plugin, misc


@pytest.mark.parametrize("in_full", [True, False])
def test_full_clean_only_step_skips_the_report_scan(tmp_path, monkeypatch, in_full):
    data = tmp_path / "Data Files"
    data.mkdir()
    plugin(data / "A.esp", [], [misc("a_thing")])
    (tmp_path / "Morrowind.ini").write_text("[Game Files]\nGameFile0=A.esp\n", encoding="utf-8")
    scanned = []
    real_scan = m.scan
    monkeypatch.setattr(m, "run_clean", lambda *_a: None)
    monkeypatch.setattr(m, "scan", lambda *a: scanned.append(True) or real_scan(*a))
    monkeypatch.setattr(m, "IN_FULL", in_full)
    m.main([str(data), "--clean", "--no-vortex", "--no-sounds"])
    assert bool(scanned) is not in_full
