"""A Lua file luafix cannot read, decode or parse is listed after the findings, with a count.

Parse errors used to appear only under that file, mixed into the findings; a read error could stop the run.
The section is omitted when every file is read and parsed (check and apply reports use the same helper).
"""
import os

from conftest import _load

lf = _load("mwdialog_luafix")
CFG = dict(lf.DEFAULTS)

FINDING_SRC = "event.register('enterFrame', function(e) local p = tes3.player.position end)\n"
GARBAGE = "this is not lua @@@@ {{\n"


def write_mod(root, rel, text, data=None):
    path = root / "Data Files" / "MWSE" / "mods" / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    if data is not None:
        path.write_bytes(data)
    else:
        path.write_bytes(text.encode("latin-1"))
    return path


def check(tmp_path, files):
    mods = tmp_path / "Data Files" / "MWSE" / "mods"
    for rel, payload in files.items():
        if isinstance(payload, bytes):
            write_mod(tmp_path, rel, None, payload)
        else:
            write_mod(tmp_path, rel, payload)
    return lf.check_paths([str(mods)], CFG, checker=None, use_cache=False,
                          data_dir=str(tmp_path / "Data Files"))


def test_a_garbage_file_is_listed_after_the_findings(tmp_path):
    rep = check(tmp_path, {"good/main.lua": FINDING_SRC, "broken/main.lua": GARBAGE})
    by_rel = {e["rel"]: e for e in rep.files.values()}
    assert by_rel["broken/main.lua"]["error"].startswith("parse error:")
    assert by_rel["good/main.lua"]["error"] is None
    assert any(f["rule"] == "M1" for f in by_rel["good/main.lua"]["findings"])
    lines, _c = lf.format_report(rep)
    text = "\n".join(lines)
    assert "lua good/main.lua" in text
    assert "M1" in text
    assert "lua broken/main.lua" not in text          # only in the trailing section
    assert "    ! " not in text
    i_section = next(i for i, ln in enumerate(lines) if ln.strip().startswith("could not be parsed ("))
    i_finding = next(i for i, ln in enumerate(lines) if "lua good/main.lua" in ln)
    assert i_finding < i_section
    assert lines[i_section] == "  could not be parsed (1):"
    assert lines[i_section + 1].startswith("    broken/main.lua: parse error:")
    assert "this is not lua" in lines[i_section + 1] or "unexpected" in lines[i_section + 1]


def test_a_good_run_has_no_unparsed_section(tmp_path):
    rep = check(tmp_path, {"good/main.lua": FINDING_SRC, "ok/main.lua": "local x = 1\n"})
    assert all(not e["error"] for e in rep.files.values())
    lines, _c = lf.format_report(rep)
    assert not any("could not be parsed" in ln for ln in lines)
    assert lf.unparsed_entries(rep) == []
    assert lf.unparsed_lines(rep) == []
    doc = lf.report_json(rep)
    assert doc["unparsed"] == []
    assert "files" in doc and len(doc["files"]) == 2


def test_an_unreadable_file_is_collected_the_same_way(tmp_path, monkeypatch):
    path = write_mod(tmp_path, "locked/main.lua", "local x = 1\n")
    write_mod(tmp_path, "good/main.lua", FINDING_SRC)
    real_open = open

    def flaky(name, *a, **k):
        if os.path.normcase(os.path.abspath(name)) == os.path.normcase(os.path.abspath(path)) and (
                (a and a[0] == "rb") or k.get("mode") == "rb"):
            raise OSError("simulated read failure")
        return real_open(name, *a, **k)

    monkeypatch.setattr("builtins.open", flaky)
    mods = tmp_path / "Data Files" / "MWSE" / "mods"
    rep = lf.check_paths([str(mods)], CFG, checker=None, use_cache=False,
                         data_dir=str(tmp_path / "Data Files"))
    ent = next(e for e in rep.files.values() if e["rel"] == "locked/main.lua")
    assert ent["error"] == "could not be read: simulated read failure"
    lines = lf.format_report(rep)[0]
    assert "  could not be parsed (1):" in lines
    assert "    locked/main.lua: could not be read: simulated read failure" in lines
    # the good file's finding still comes first
    assert any("lua good/main.lua" in ln for ln in lines)
    assert lines.index("  could not be parsed (1):") > next(i for i, ln in enumerate(lines) if "lua good/main.lua" in ln)


def test_the_applied_report_and_json_use_the_same_section(tmp_path):
    rep = check(tmp_path, {"good/main.lua": FINDING_SRC, "a broken/main.lua": GARBAGE,
                           "z last/main.lua": "function (\n"})
    lines, _c = lf.format_report(rep, done=[], refused={})
    assert "  could not be parsed (2):" in lines
    # report order is by mod, then rel
    i = lines.index("  could not be parsed (2):")
    assert lines[i + 1].startswith("    a broken/main.lua: parse error:")
    assert lines[i + 2].startswith("    z last/main.lua: parse error:")
    doc = lf.report_json(rep)
    assert [u["rel"] for u in doc["unparsed"]] == ["a broken/main.lua", "z last/main.lua"]
    assert all(u["reason"].startswith("parse error:") for u in doc["unparsed"])
    assert all(doc["files"][p]["error"] == u["reason"]
               for p, e in ((p, doc["files"][p]) for p in doc["files"])
               for u in doc["unparsed"] if u["rel"] == e["rel"])


def test_a_utf8_bom_file_still_parses(tmp_path):
    """luafix reads as latin-1 and the tokenizer skips the UTF-8 BOM bytes; this is not a decode bug."""
    bom = b"\xef\xbb\xbf" + b"local x = 1\n"
    rep = check(tmp_path, {"bom/main.lua": bom})
    ent = next(iter(rep.files.values()))
    assert ent["error"] is None and ent["rel"] == "bom/main.lua"
    assert lf.unparsed_lines(rep) == []