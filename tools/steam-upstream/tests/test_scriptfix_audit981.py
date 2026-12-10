"""--scriptfix fixes from the 0.98.1 audits: a script the patch rewrites is not also listed as left as is, only a
chain still open is labeled unclosed, a report-only run shows the conditionals, and a scan that finds nothing
still writes mwconditionals_data.json (zero counts)."""
import json
import os
import subprocess
import types

import pytest

import mwdialog_scriptfix as SF  # noqa: E402
from conftest import m, plugin, rec, sub, z  # noqa: F401
from test_scriptfix_build import DANGLE, EXE, scpt, soun

# a sound guard (the sound rule gives up on it: "'elseif' without 'if'" inside the while) and an elseif that opens
# a conditional in the while body (elseif_open rewrites it)
WHILE = ('Begin WhileScript\r\nshort n\r\nif ( GetSoundPlaying "Hum" == 0 )\r\n\tPlayLoopSound3DVP "Hum" 0.5, 1.0\r\n'
         'endif\r\nwhile ( n < 2 )\r\n\telseif ( n == 0 )\r\n\t\tset n to 1\r\n\tendif\r\n\tset n to ( n + 1 )\r\n'
         'endwhile\r\nEnd\r\n')


def test_the_sound_rule_gives_up_on_the_while_script():
    with pytest.raises(SF.Skip, match="'elseif' without 'if'"):
        SF.rewrite(WHILE, lambda s: 1.0, "flag")
    assert SF.elseif_scan(WHILE)[1:] == ([(7, "opens")], [])


# MWRecompile refuses an elseif inside a while, so the built test uses an opening elseif at the top, which it compiles
# (and elseif_open rewrites), beside a sound guard the sound rule is made to give up on
OPEN_TOP = ('Begin WhileScript\r\nshort n\r\nelseif ( n == 0 )\r\n\tset n to 1\r\nendif\r\n'
            'if ( GetSoundPlaying "Hum" == 0 )\r\n\tPlayLoopSound3DVP "Hum" 0.5, 1.0\r\nendif\r\nEnd\r\n')


@pytest.mark.skipif(not __import__("os").path.isfile(EXE), reason="MWRecompile (Windows) not available")
def test_a_rewritten_script_is_not_also_left_as_is(tmp_path, monkeypatch):
    game = tmp_path / "Morrowind"
    data = game / "Data Files"
    data.mkdir(parents=True)
    src = data / "src.esm"
    plugin(src, [], [soun("Hum", "fx\\hum.wav"), scpt("WhileScript", OPEN_TOP)])
    r = subprocess.run([EXE, str(src), "-o", str(data / "Morrowind.esm"), "--no-backup", "-q", "-d", str(data)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    src.unlink()

    def give_up(text, length_of, loop_mode="flag"):
        raise SF.Skip("'elseif' without 'if'")
    monkeypatch.setattr(SF, "rewrite", give_up)
    args = types.SimpleNamespace(data_dir=str(data), ini=None, dry_run=False, scriptfix_report=False,
                                 scriptfix_loop_mode="flag", mwrecompile=EXE)
    cond = []
    _records, _masters, patched, skipped = SF.build(args, [("Morrowind.esm", str(data / "Morrowind.esm"))], [], EXE,
                                                    cond)
    assert "whilescript" in patched and "whilescript" not in skipped
    assert patched["whilescript"]["elseifOpen"] == 1
    assert "'elseif' without 'if'" in patched["whilescript"]["soundLeft"]
    report = open(SF.write_report(str(game), patched, skipped, "flag", True, cond), encoding="utf-8").read()
    assert "sound loop left as is" in report and "LEFT AS THEY ARE (class X)\n\n" in report
    assert [e["script"] for e in cond[0]] == ["WhileScript"]


def test_only_a_chain_still_open_is_labeled_unclosed():
    src = ("Begin A\n"
           "elseif ( x == 1 )\nset x to 2\nendif\n"           # opens, and is closed
           "while ( x == 2 )\nelseif ( x == 3 )\nset x to 4\n"  # opens, never closed
           "endwhile\nEnd\n")
    new, fixed, left = SF.elseif_scan(src)
    assert new == src and fixed == []
    assert left == [(2, "other_unclosed"), (6, "unclosed")]
    found = {"a": {"owner": "x.esp", "name": "A", "fixed": fixed, "left": left}}
    _f, _r, rows = SF.conditional_entries(found, {}, {})
    assert [(e["reason"], e["status"], e["lines"]) for e in rows] == [("other_unclosed", "left", [2]),
                                                                       ("unclosed", "left", [6])]
    assert rows[0]["why"] == SF.COND_WHY["other_unclosed"] and all(ord(c) < 128 for c in rows[0]["why"])


COND = [[{"script": "OpenScript", "plugin": "a.esp", "status": "fixed", "reason": "opens",
          "why": SF.COND_WHY["opens"], "lines": [3]}],
        [{"script": "DangleScript", "plugin": "a.esp", "status": "reported", "reason": "after_endif",
          "why": SF.COND_WHY["after_endif"], "lines": [6, 9]}],
        []]


def test_a_report_only_run_lists_and_counts_the_conditionals(tmp_path, monkeypatch, capsys):
    data = tmp_path / "Data Files"
    data.mkdir()
    monkeypatch.setattr(SF.MP, "find_mwrecompile", lambda game, given=None: "MWRecompile.exe")

    def fake_build(args, plugins, bsas, exe, conditionals=None):
        conditionals[:] = COND
        return [], [], {}, {}

    monkeypatch.setattr(SF, "build", fake_build)
    args = types.SimpleNamespace(data_dir=str(data), ini=None, dry_run=False, scriptfix_report=True,
                                 scriptfix_loop_mode="flag", mwrecompile=None)
    assert SF.run_scriptfix(args, [("Demo.esp", "unused")], []) == 0
    out = capsys.readouterr().out
    assert "0 script(s) rewritten, 0 left as they are; conditionals: 1 fixed, 1 reported, 0 left" in out
    report = (tmp_path / SF.REPORT_FILE).read_text(encoding="utf-8")
    assert "; conditionals: 1 fixed, 1 reported" in report
    assert "CONDITIONALS REPORTED (report-only, never rewritten)\n  a.esp\tDangleScript\tlines 6, 9: " in report
    assert "CONDITIONALS FIXED\n  a.esp\tOpenScript\tline 3: " in report
    assert not (data / "MWSE" / "config" / SF.CONDITIONALS_DATA).exists()    # report-only: nothing in the game



@pytest.mark.parametrize("order_problem", ["split", "cutoff"])
@pytest.mark.parametrize("flags", [["--scriptfix-report"], ["--soundfix-report", "--dry-run"]])
def test_report_preserves_the_load_order(tmp_path, monkeypatch, capsys, order_problem, flags):
    import mwdialog_loadorder as LO

    game = tmp_path / "Game"
    data = game / "Data Files"
    data.mkdir(parents=True)
    for i, name in enumerate(("A.esp", "B.esp", "C.esp")):
        path = data / name
        plugin(path, [], [scpt("DangleScript", DANGLE)] if i == 0 else [])
        stamp = 1_600_000_000 + i * 100
        os.utime(path, (stamp, stamp))
    ini = game / "Morrowind.ini"
    (game / "Morrowind.exe").touch()
    cache = tmp_path / "cache"
    monkeypatch.setenv(SF.MP.CACHE_DIR_ENV, str(cache))
    monkeypatch.setattr(SF.MP, "find_mwrecompile", lambda *a: "MWRecompile.exe")
    order = game / m.LOAD_ORDER_FILE
    if order_problem == "split":
        ini.write_text("[Game Files]\nGameFile0=A.esp\nGameFile1=B.esp\nGameFile2=C.esp\n")
        order.write_text("A.esp\nB.esp\nC.esp\n")
        (game / m.RULES_FILE).write_text("[Exact]\nA.esp\nC.esp\n")
        assert m.split_exact_groups(types.SimpleNamespace(data_dir=str(data), ini=str(ini), plugins=None,
                                                          openmw_cfg=None))
    else:
        ini.write_text("[Game Files]\nGameFile0=A.esp\nGameFile1=B.esp\nGameFile2=C.es\n")
        monkeypatch.setattr(LO, "INI_SECTION_LIMIT", 100)
        assert m.truncated_game_files(types.SimpleNamespace(data_dir=str(data), ini=str(ini)))[:2] == (
            "C.es", "C.esp")

    def snapshot():
        return {p.relative_to(game): (p.read_bytes(), p.stat().st_mtime_ns)
                for p in game.rglob("*") if p.is_file()}

    before = snapshot()
    assert m.main([str(data), "--ini", str(ini), "--no-vortex", "--no-archive-lookup", *flags]) == 0
    assert snapshot() == before
    report, = cache.rglob(SF.REPORT_FILE)
    assert "DangleScript" in report.read_text(encoding="utf-8")
    output = capsys.readouterr()
    assert "Full report:" in output.out
    assert ("plugin list is cut off" in output.err) == (order_problem == "cutoff")


@pytest.mark.parametrize("present", [False, True])
def test_scriptfix_report_marks_missing_plugins(tmp_path, monkeypatch, capsys, present):
    data = tmp_path / "Data Files"
    data.mkdir()
    names = ["Missing.esp"]
    if present:
        plugin(data / "Found.esp", [], [])
        names.append("Found.esp")
    monkeypatch.setattr(SF.MP, "find_mwrecompile", lambda *a: "unused.exe")
    assert m.main([str(data), "--scriptfix-report", "--plugins", *names]) == (0 if present else 2)
    report = (tmp_path / SF.REPORT_FILE).read_text(encoding="utf-8")
    assert "Missing.esp" in report
    assert f"{int(present)} plugin(s) scanned" in report
    assert "Missing.esp" in capsys.readouterr().err


def test_scriptfix_report_refuses_a_write_action(tmp_path, capsys):
    data = tmp_path / "Data Files"
    data.mkdir()
    with pytest.raises(SystemExit) as caught:
        m.main([str(data), "--scriptfix-report", "--full"])
    assert caught.value.code == 2
    assert "run separately: --full" in capsys.readouterr().err
    assert not (tmp_path / SF.REPORT_FILE).exists()


def test_an_empty_scan_writes_zero_counts_instead_of_deleting(tmp_path):
    data = tmp_path / "Data Files"
    (data / "MWSE" / "config").mkdir(parents=True)
    path = data / "MWSE" / "config" / SF.CONDITIONALS_DATA
    path.write_text('{"old": true}', encoding="utf-8")
    SF.write_conditionals(str(data), [[], [], []], "")
    got = json.loads(path.read_text(encoding="utf-8"))
    assert got["counts"] == {"fixed": 0, "reported": 0, "left": 0}
    assert got["fixed"] == got["reported"] == got["left"] == [] and "old" not in got
    path.unlink()
    SF.write_conditionals(str(data), None, "")
    assert json.loads(path.read_text(encoding="utf-8"))["counts"]["reported"] == 0
