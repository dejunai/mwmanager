"""Open issue 3: an OpenMW-only package Vortex still deploys is never moved out of staging."""
import json
import sys

from conftest import vt


def setup(tmp_path, monkeypatch, deployed):
    game = tmp_path / "game"
    (game / "Data Files").mkdir(parents=True)
    staging = tmp_path / "staging"
    mod = staging / "OmwOnly-1-1"
    mod.mkdir(parents=True)
    files = [{"relPath": "x.omwaddon", "source": "OmwOnly-1-1"}] if deployed else []
    (game / "Data Files" / "vortex.deployment.json").write_text(
        json.dumps({"stagingPath": str(staging), "files": files}), encoding="utf-8")
    monkeypatch.setattr(vt, "HERE", str(game))
    monkeypatch.setattr(vt, "REVIEW", {str(mod): (["x.omwaddon"], ["scripts/a.lua"])})
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    answers = iter(["d", "yes"])
    monkeypatch.setattr("builtins.input", lambda *_a: next(answers))
    return str(staging)


def test_a_deployed_package_is_kept(tmp_path, monkeypatch, capsys):
    staging = setup(tmp_path, monkeypatch, True)
    _moves, gone = vt.review(staging, [])
    assert gone == [] and "still has it deployed" in capsys.readouterr().out


def test_a_purged_package_can_go(tmp_path, monkeypatch):
    staging = setup(tmp_path, monkeypatch, False)
    _moves, gone = vt.review(staging, [])
    assert len(gone) == 1


def test_a_manifest_for_another_staging_folder_is_ignored(tmp_path):
    (tmp_path / "Data Files").mkdir()
    (tmp_path / "Data Files" / "vortex.deployment.json").write_text(
        json.dumps({"stagingPath": "C:/elsewhere", "files": [{"source": "A"}]}), encoding="utf-8")
    assert vt.deployed_by_vortex(str(tmp_path / "staging"), str(tmp_path)) is None
