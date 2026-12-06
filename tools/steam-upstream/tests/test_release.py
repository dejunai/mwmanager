"""release.py: notes at the zip root, missing notes fail, and --check of that layout."""
import zipfile

import pytest

import mwdialog_version
import release


def _zip(path, *names):
    with zipfile.ZipFile(path, "w") as zf:
        for n in names:
            zf.writestr(n, b"")


def test_release_notes_name():
    assert release.release_notes_name("v0.97.1-beta") == "Release Notes v0.97.1 Beta.md"
    assert release.release_notes_name("0.97.1-beta") == "Release Notes v0.97.1 Beta.md"
    assert release.release_notes_name("v0.97-beta") == "Release Notes v0.97 Beta.md"
    assert release.release_notes_name("v0.9-beta") == "Release Notes v0.9 Beta.md"


def test_check_accepts_notes_at_the_root(tmp_path, capsys):
    z = tmp_path / "good.zip"
    _zip(z, "conflict-tools/mwdialog_check.py", "Release Notes v0.97.1 Beta.md")
    assert release.zip_problems(str(z)) == []
    assert release.main(["--check", str(z)]) == 0
    assert "one conflict-tools/ tree and release notes" in capsys.readouterr().out


def test_check_rejects_a_zip_without_notes(tmp_path):
    z = tmp_path / "none.zip"
    _zip(z, "conflict-tools/mwdialog_check.py")
    problems = release.zip_problems(str(z))
    assert any("missing Release Notes" in p for p in problems)
    assert release.main(["--check", str(z)]) == 1


def test_check_rejects_a_second_notes_file(tmp_path):
    z = tmp_path / "two.zip"
    _zip(z, "conflict-tools/mwdialog_check.py",
         "Release Notes v0.97 Beta.md", "Release Notes v0.97.1 Beta.md")
    problems = release.zip_problems(str(z))
    assert any("once, at the zip root" in p for p in problems)
    assert release.main(["--check", str(z)]) == 1


def test_check_rejects_other_root_files(tmp_path):
    z = tmp_path / "extra.zip"
    _zip(z, "conflict-tools/mwdialog_check.py", "Release Notes v0.97.1 Beta.md", "README.md")
    problems = release.zip_problems(str(z))
    assert any("outside conflict-tools/: README.md" in p for p in problems)
    assert release.main(["--check", str(z)]) == 1


def test_check_rejects_a_no_pack_path(tmp_path):
    z = tmp_path / "nopack.zip"
    _zip(z, "conflict-tools/mwdialog_check.py", "Release Notes v0.97.1 Beta.md",
         "conflict-tools/docs/dev/No-Pack/SEAMS_PLAN.md")
    problems = release.zip_problems(str(z))
    assert any("docs/dev/No-Pack should not be in the zip" in p for p in problems)
    assert release.main(["--check", str(z)]) == 1


def test_missing_notes_file_fails_the_build(tmp_path, monkeypatch):
    monkeypatch.setattr(release, "DIST", str(tmp_path))
    ver = "v" + mwdialog_version.__version__
    with pytest.raises(SystemExit) as exc:
        release.main([ver])
    assert "missing release notes" in str(exc.value)
    assert release.release_notes_name(ver) in str(exc.value)
    assert list(tmp_path.glob("*.zip")) == []


def test_build_puts_notes_at_the_root(tmp_path, monkeypatch):
    ver = "v" + mwdialog_version.__version__
    name = release.release_notes_name(ver)
    body = b"# notes body\n"
    monkeypatch.setattr(release, "DIST", str(tmp_path))
    (tmp_path / name).write_bytes(body)
    assert release.main([ver]) == 0
    zpath = tmp_path / f"conflict-tools-{ver}.zip"
    with zipfile.ZipFile(zpath) as zf:
        assert zf.read(name) == body
        assert "conflict-tools/mwdialog_check.py" in zf.namelist()
        assert not any(n.replace("\\", "/").startswith("conflict-tools/gui/") for n in zf.namelist())
        names = [n.replace("\\", "/") for n in zf.namelist()]
        assert not any(release._is_nopack_path(n) for n in names)
    assert release.zip_problems(str(zpath)) == []
    assert release.main(["--check", str(zpath)]) == 0
