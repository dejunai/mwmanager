"""--scriptfix end to end with the real MWRecompile: the fidelity gate, the patch plugin, its helper data, its
load-order slot, and undo. Builds a tiny game; skipped when tools\\MWRecompile\\ isn't there."""
import json
import os
import struct
import subprocess
import types
import wave

import pytest

from conftest import m, plugin, rec, sub, z
import mwdialog_scriptfix as SF  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXE = os.path.join(ROOT, "tools", "MWRecompile", "MWRecompile.exe")
pytestmark = pytest.mark.skipif(os.name != "nt" or not os.path.isfile(EXE), reason="MWRecompile (Windows) not available")

LOOP = 'Begin LoopScript\r\nshort done\r\nif ( GetSoundPlaying "Hum" == 0 )\r\n\tPlayLoopSound3DVP "Hum" 0.5, 1.0\r\nendif\r\nEnd\r\n'
SHOT = 'Begin ShotScript\r\nif ( GetSoundPlaying "Bell" == 0 )\r\n\tPlaySound3D "Bell"\r\nendif\r\nEnd\r\n'
# a container's script that names its own container (Stolen Sweetrolls' NV_P_Crate ran the game out of stack), and
# one shared by two containers, where "Box_A"-> means Box_A and is left alone
CRATE = 'Begin CrateScript\r\nif ( GetItemCount "bread" == 0 )\r\n\t"NV_Crate"->AddItem "bread" 3 ; restock\r\nendif\r\nEnd\r\n'
SHARED = 'Begin SharedScript\r\n"Box_A"->AddItem "bread" 1\r\nEnd\r\n'
# attached to Box_C but also started from another script: it may run with no reference, so it is left alone
STARTED = 'Begin StartedScript\r\n"Box_C"->AddItem "bread" 1\r\nEnd\r\n'
STARTER = 'Begin StarterScript\r\nStartScript StartedScript\r\nEnd\r\n'
STALE = 'Begin StaleScript\r\nif ( GetSoundPlaying "Hum" == 0 )\r\n\tPlayLoopSound3DVP "Hum" 0.5, 1.0\r\nendif\r\nEnd\r\n'
# a chain that opens with elseif: compiled as-is (opcode 0x08), then elseif_open turns the first into if
OPEN = 'Begin OpenScript\r\nshort done\r\nelseif ( done == 0 )\r\n\tset done to 1\r\nelseif ( done == 1 )\r\n\tset done to 2\r\nendif\r\nEnd\r\n'
OKIF = 'Begin OkIfScript\r\nshort done\r\nif ( done == 0 )\r\n\tset done to 1\r\nelseif ( done == 1 )\r\n\tset done to 2\r\nendif\r\nEnd\r\n'


# the endif broke this conditional: the elseif after it dangles and stays as it is (Dej: only an opening elseif is fixed)
DANGLE = 'Begin DangleScript\r\nshort done\r\nif ( done == 0 )\r\n\tset done to 1\r\nendif\r\nelseif ( done == 1 )\r\n\tset done to 2\r\nendif\r\nEnd\r\n'


def scpt(name, text):
    return rec("SCPT", sub("SCHD", z(name).ljust(32, b"\0")[:32] + struct.pack("<5I", 0, 0, 0, 0, 0)) + sub("SCTX", text.encode()))


def cont(name, script):
    return rec("CONT", sub("NAME", z(name)) + sub("MODL", z("c.nif")) + sub("CNDT", struct.pack("<f", 50.0))
               + sub("FLAG", struct.pack("<I", 8)) + sub("SCRI", z(script)))


def soun(name, fn):
    return rec("SOUN", sub("NAME", z(name)) + sub("FNAM", z(fn)) + sub("DATA", bytes([200, 0, 255])))


@pytest.fixture
def game(tmp_path):
    game = tmp_path / "Morrowind"
    data = game / "Data Files"
    (data / "Sound" / "fx").mkdir(parents=True)
    with wave.open(str(data / "Sound" / "fx" / "bell.wav"), "wb") as w:   # a 2-second bell
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(22050), w.writeframes(b"\0\0" * 44100)
    src = data / "src.esm"
    plugin(src, [], [soun("Hum", "fx\\hum.wav"), soun("Bell", "fx\\bell.wav"),
                     scpt("LoopScript", LOOP), scpt("ShotScript", SHOT), scpt("StaleScript", STALE),
                     scpt("OpenScript", OPEN), scpt("OkIfScript", OKIF), scpt("DangleScript", DANGLE),
                     rec("MISC", sub("NAME", z("bread")) + sub("MODL", z("b.nif"))),
                     scpt("CrateScript", CRATE), scpt("SharedScript", SHARED), cont("NV_Crate", "CrateScript"),
                     cont("Box_A", "SharedScript"), cont("Box_B", "SharedScript"),
                     scpt("StartedScript", STARTED), scpt("StarterScript", STARTER), cont("Box_C", "StartedScript")])
    r = subprocess.run([EXE, str(src), "-o", str(data / "Morrowind.esm"), "--no-backup", "-q", "-d", str(data)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    src.unlink()
    # a mod edited StaleScript's source after it was compiled: its bytecode no longer matches it
    esm = data / "Morrowind.esm"
    raw = esm.read_bytes()
    stale = STALE.encode()
    assert raw.count(stale) == 1
    raw = raw.replace(stale, stale.replace(b"0.5, 1.0", b"0.9, 1.0"))  # same length: the record stays valid
    esm.write_bytes(raw)
    (game / "Morrowind.ini").write_text("[Game Files]\nGameFile0=Morrowind.esm\n", encoding="utf-8")
    plugin(data / "mwdialog_check Multipatch.esp", [("Morrowind.esm", len(raw))], [])
    m.write_load_order(str(game), ["Morrowind.esm", "mwdialog_check Multipatch.esp"], "test")
    return game


def args_for(game, **kw):
    a = dict(data_dir=str(game / "Data Files"), ini=str(game / "Morrowind.ini"), dry_run=False, scriptfix_report=False,
             scriptfix_loop_mode="flag", mwrecompile=EXE)
    a.update(kw)
    return types.SimpleNamespace(**a)


def plugins_of(game):
    data = game / "Data Files"
    return [(n, str(data / n)) for n in ("Morrowind.esm", "mwdialog_check Multipatch.esp")]


def scripts_in(path):
    out = {}
    for _o, tag, _f, body in SF.iter_records(SF.read_plugin_bytes(str(path))):
        if tag == "SCPT":
            out[SF.cstr(SF.first_sub(body, b"SCHD")[:32]).lower()] = SF.dec(SF.first_sub(body, b"SCTX"))
    return out


def test_patch_built_gated_slotted_and_undone(game):
    # the patch under its name from before the rename is taken out, file and load-order entry
    data = game / "Data Files"
    (data / SF.OLD_NAME).write_bytes((data / "mwdialog_check Multipatch.esp").read_bytes())
    (data / "MWSE" / "config").mkdir(parents=True)
    (data / "MWSE" / "config" / SF.OLD_DATA).write_text("{}", encoding="utf-8")
    m.write_load_order(str(game), ["Morrowind.esm", SF.OLD_NAME, "mwdialog_check Multipatch.esp"], "test")
    assert SF.run_scriptfix(args_for(game), plugins_of(game), []) == 0
    assert not (data / SF.OLD_NAME).exists() and not (data / "MWSE" / "config" / SF.OLD_DATA).exists()
    patch = game / "Data Files" / SF.SCRIPTFIX_NAME
    got = scripts_in(patch)
    assert set(got) == {"loopscript", "shotscript", "cratescript", "openscript"}  # StaleScript failed the gate; OkIfScript needs no change
    assert got["openscript"].split("\r\n")[2] == "if ( done == 0 )"
    assert "elseif ( done == 1 )" in got["openscript"]
    assert '\tAddItem "bread" 3 ; restock' in got["cratescript"] and '"NV_Crate"' not in got["cratescript"]
    assert "if ( mwsfOn1 == 0 )" in got["loopscript"]
    assert "set mwsfT1 to ( 2.0000 - GetSecondsPassed )" in got["shotscript"]
    report = (game / SF.REPORT_FILE).read_text(encoding="utf-8")
    assert "stalescript" in report and "doesn't recompile to the bytecode it ships with" in report
    assert m.read_load_order(args_for(game)) == ["Morrowind.esm", SF.SCRIPTFIX_NAME, "mwdialog_check Multipatch.esp"]
    data = json.loads((game / "Data Files" / "MWSE" / "config" / SF.DATA_JSON).read_text(encoding="utf-8"))
    assert data["scripts"]["loopscript"]["loopFlags"] == ["mwsfOn1"] and data["scripts"]["shotscript"]["loopFlags"] == []
    assert data["scripts"]["loopscript"]["repairs"] == ["loop: hum"]               # shown in its MCM page
    assert data["scripts"]["shotscript"]["repairs"] == ["one-shot: bell"]
    assert data["scripts"]["cratescript"]["repairs"] == ["AddItem/RemoveItem on its own object made implicit (1)"]
    assert data["scripts"]["openscript"]["repairs"] == ["'elseif' opening a chain made 'if' (1)"]
    assert "danglescript" not in got and "okifscript" not in got          # an endif broke it / a normal chain
    cond = json.loads((game / "Data Files" / "MWSE" / "config" / SF.CONDITIONALS_DATA).read_text(encoding="utf-8"))
    assert cond["version"] == 1 and cond["plugin"] == SF.SCRIPTFIX_NAME
    assert cond["counts"] == {"fixed": 1, "reported": 1, "left": 0}
    assert cond["fixed"] == [{"script": "OpenScript", "plugin": "Morrowind.esm", "status": "fixed",
                              "reason": "opens", "why": SF.COND_WHY["opens"], "lines": [3]}]
    assert cond["reported"] == [{"script": "DangleScript", "plugin": "Morrowind.esm", "status": "reported",
                                 "reason": "after_endif", "why": SF.COND_WHY["after_endif"], "lines": [6]}]
    assert cond["left"] == []
    assert all(ord(c) < 128 for c in json.dumps(cond))

    # a second build reads the originals, not its own patch, and gives the same scripts
    assert SF.run_scriptfix(args_for(game), plugins_of(game) + [(SF.SCRIPTFIX_NAME, str(patch))], []) == 0
    assert scripts_in(patch) == got
    SF.undo(args_for(game))
    assert not patch.exists() and m.read_load_order(args_for(game)) == ["Morrowind.esm", "mwdialog_check Multipatch.esp"]
    assert not (game / "Data Files" / "MWSE" / "config" / SF.CONDITIONALS_DATA).exists()      # undo takes it out


def test_conditional_entries_turn_a_gate_failure_into_a_left_case():
    found = {"A": {"owner": "x.esm", "fixed": [(3, "opens")], "left": [(9, "after_endif")]},
             "B": {"owner": "y.esp", "fixed": [(2, "opens"), (7, "opens")], "left": []},
             "C": {"owner": "y.esp", "fixed": [(2, "opens")], "left": []}}
    patched = {"A": {}}
    skipped = {"B": ("y.esp", "its source doesn't recompile to the bytecode it ships with"),
               "C": ("y.esp", "the rewritten script didn't compile (ERROR): x")}
    fixed, reported, left = SF.conditional_entries(found, patched, skipped)
    assert [(e["script"], e["status"], e["lines"]) for e in fixed] == [("A", "fixed", [3])]
    assert [(e["script"], e["status"], e["reason"], e["lines"]) for e in reported] == [
        ("A", "reported", "after_endif", [9])]
    assert [(e["script"], e["status"], e["reason"], e["lines"]) for e in left] == [
        ("B", "left", "gate", [2, 7]), ("C", "left", "compile", [2])]


def test_dry_run_installs_nothing(game):
    assert SF.run_scriptfix(args_for(game, dry_run=True), plugins_of(game), []) == 0
    assert not (game / "Data Files" / SF.SCRIPTFIX_NAME).exists() and not (game / SF.REPORT_FILE).exists()
    assert not os.path.isfile(SF.MP.cache_path(str(game), SF.REPORT_FILE))
