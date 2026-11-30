"""Lua fingerprints: normalized exact/near hashes, event hooks, and a tight cache."""
import io
import os
import re
import ast
from contextlib import redirect_stdout
from pathlib import Path

import lua_fingerprint as LF


SAMPLE_A = '''
-- hook item sounds
local function playClink(ref, kind)
    local volume = 0.8
    if not ref or not kind then
        return
    end
    tes3.playSound({ sound = "Item " .. kind, volume = volume, reference = ref })
    tes3.playSound({ sound = "Item " .. kind .. " extra", volume = volume * 0.5, reference = ref })
end

local function onItemSound(e)
    if e.item then
        playClink(e.reference, e.item.id)
    end
end

event.register("playItemSound", onItemSound, { filter = tes3.effect.sound })
'''

SAMPLE_B = '''
-- same work, different local names and spacing
local function playClink(object, typ)
    local vol = 0.8
    if not object or not typ then
        return
    end
    tes3.playSound({ sound = "Item " .. typ, volume = vol, reference = object })
    tes3.playSound({ sound = "Item " .. typ .. " extra", volume = vol * 0.5, reference = object })
end

local function onItemSound(ev)
    if ev.item then
        playClink(ev.reference, ev.item.id)
    end
end

event.register("playItemSound", onItemSound, { filter = tes3.effect.sound })
'''

SAMPLE_OTHER = '''
local function greet(name)
    tes3.messageBox("Hello " .. name)
end

local function onLoaded()
    greet("world")
end

event.register("initialized", function()
    tes3.messageBox("ready")
end)
'''


def write_mod(root, name, source, rel="main.lua"):
    folder = Path(root) / "mods" / name
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding="utf-8")
    return path


def test_locals_and_whitespace_do_not_change_the_exact_hash():
    fa = list(LF.iter_functions(SAMPLE_A))
    fb = list(LF.iter_functions(SAMPLE_B))
    assert len(fa) >= 2
    assert len(fa) == len(fb)
    hashes_a = [LF.exact_hash(LF.canonicalize(body, params)) for _n, params, body, _s in fa]
    hashes_b = [LF.exact_hash(LF.canonicalize(body, params)) for _n, params, body, _s in fb]
    assert hashes_a == hashes_b


def test_comments_are_ignored():
    left = "local function f(x)\n  return x + 1 -- increment\nend\n"
    right = "local function f(x)\n  -- increment\n  return x + 1\nend\n"
    ha = LF.exact_hash(LF.canonicalize(list(LF.iter_functions(left))[0][2], ["x"]))
    hb = LF.exact_hash(LF.canonicalize(list(LF.iter_functions(right))[0][2], ["x"]))
    assert ha == hb


def test_api_names_and_event_strings_are_kept():
    src = 'function hook(e)\n  tes3.playSound({sound="click"})\n  event.register("addSound", hook)\nend\n'
    norm = LF.canonicalize(list(LF.iter_functions(src))[0][2], ["e"])
    assert "tes3" in norm
    assert "playSound" in norm
    assert "addSound" in norm
    assert "local e" not in norm


def test_different_apis_are_not_exact_matches():
    a = "function hook(e)\n  tes3.playSound({sound=e.id})\nend\n"
    b = "function hook(e)\n  tes3.addSound({sound=e.id})\nend\n"
    ha = LF.exact_hash(LF.canonicalize(list(LF.iter_functions(a))[0][2], ["e"]))
    hb = LF.exact_hash(LF.canonicalize(list(LF.iter_functions(b))[0][2], ["e"]))
    assert ha != hb


def test_near_hash_is_close_for_a_small_edit_and_far_otherwise():
    base = "function work(ref)\n  local n = 0\n  for i = 1, 20 do\n    n = n + i\n    tes3.playSound({reference=ref, sound='chime', volume=i/20})\n  end\n  return n\nend\n"
    edit = base.replace("volume=i/20", "volume=i/19")
    other = "function greet(name)\n  tes3.messageBox('hi '..name)\n  return name\nend\n"
    sa = LF.simhash64(LF.canonicalize(list(LF.iter_functions(base))[0][2], ["ref"]))
    sb = LF.simhash64(LF.canonicalize(list(LF.iter_functions(edit))[0][2], ["ref"]))
    sc = LF.simhash64(LF.canonicalize(list(LF.iter_functions(other))[0][2], ["name"]))
    assert LF.hamming64(sa, sb) <= LF.NEAR_HAMMING
    assert LF.hamming64(sa, sc) > LF.NEAR_HAMMING


def test_register_call_and_filter_are_captured():
    events = LF.extract_events(SAMPLE_A)
    assert len(events) == 1
    assert events[0]["event"] == "playItemSound"
    assert "tes3.effect.sound" in events[0]["filter"].replace(" ", "")


def test_table_form_register_is_captured():
    src = 'event.register{ event = "damage", callback = onHit, filter = tes3.player }'
    events = LF.extract_events(src)
    assert events[0]["event"] == "damage"
    assert "tes3.player" in events[0]["filter"]


def test_cache_defaults_to_generated_without_hardcoded_paths():
    source = Path(LF.__file__).read_text(encoding="utf-8")
    assert re.search(r"[A-Za-z]:\\\\", source) is None
    assert re.search(r"[A-Za-z]:/", source) is None
    path = LF.cache_path()
    assert path == LF.default_cache_dir() / LF.CACHE_FILENAME
    assert path.name == LF.CACHE_FILENAME
    assert path.parent.name == "generated"
    assert path.parent.parent == Path(LF.__file__).resolve().parent


def test_import_has_no_top_level_project_imports():
    tree = ast.parse(Path(LF.__file__).read_text(encoding="utf-8"))
    top = []
    for node in tree.body:
        if isinstance(node, ast.Import):
            top.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            top.append(node.module or "")
    assert all(not (name or "").startswith("mwdialog") for name in top)
    assert all("mwmanager" not in (name or "").casefold() for name in top)


def test_cache_skips_parse_when_size_and_mtime_match(tmp_path):
    tree = tmp_path / "mwse"
    cache_dir = tmp_path / "cache"
    write_mod(tree, "Alpha", SAMPLE_A)
    write_mod(tree, "Other", SAMPLE_OTHER)
    first = LF.scan_mwse_tree(tree, cache_dir=cache_dir, tree_id="t")
    assert first["parsed"] > 0
    assert first["reused"] == 0
    second = LF.scan_mwse_tree(tree, cache_dir=cache_dir, tree_id="t")
    assert second["parsed"] == 0
    assert second["reused"] == first["files"]
    assert second["functions"] == first["functions"]


def test_content_change_reparses_even_if_size_could_collide(tmp_path):
    tree = tmp_path / "mwse"
    cache_dir = tmp_path / "cache"
    path = write_mod(tree, "Alpha", SAMPLE_A)
    LF.scan_mwse_tree(tree, cache_dir=cache_dir, tree_id="t")
    path.write_text(SAMPLE_OTHER, encoding="utf-8")
    again = LF.scan_mwse_tree(tree, cache_dir=cache_dir, tree_id="t")
    assert again["parsed"] >= 1


def test_cache_stores_fingerprints_never_source(tmp_path):
    tree = tmp_path / "mwse"
    cache_dir = tmp_path / "cache"
    marker = "UNIQUE_CLINK_TOKEN_SHOULD_NOT_BE_CACHED"
    write_mod(tree, "Alpha", SAMPLE_A.replace("Item ", marker + " "))
    LF.scan_mwse_tree(tree, cache_dir=cache_dir, tree_id="t")
    raw = (cache_dir / LF.CACHE_FILENAME).read_bytes()
    assert marker.encode("utf-8") not in raw
    assert b"tes3.playSound" not in raw


def test_two_mods_with_the_same_hook_get_one_actionable_line(tmp_path):
    tree = tmp_path / "mwse"
    cache_dir = tmp_path / "cache"
    write_mod(tree, "Character Sound Overhaul", SAMPLE_A)
    write_mod(tree, "Impact Sounds", SAMPLE_B)
    write_mod(tree, "Unrelated Greetings", SAMPLE_OTHER)
    result = LF.scan_mwse_tree(tree, cache_dir=cache_dir, tree_id="t")
    messages = [c["message"] for c in result["conflicts"]]
    assert any("Character Sound Overhaul" in m and "Impact Sounds" in m for m in messages), messages
    hit = next(
        c for c in result["conflicts"]
        if {c["mod_a"], c["mod_b"]} == {"Character Sound Overhaul", "Impact Sounds"}
    )
    assert len(hit["exact"]) >= 1
    assert "playitemsound" in [e.casefold() for e in hit["events"]]
    assert "enable only one or review" in hit["message"]
    assert hit["kind"] == "shared-functions"
    assert all("Unrelated Greetings" not in m or "playItemSound" not in m for m in messages)


def test_detail_goes_to_the_log_not_the_user_line(tmp_path):
    tree = tmp_path / "mwse"
    cache_dir = tmp_path / "cache"
    write_mod(tree, "A", SAMPLE_A)
    write_mod(tree, "B", SAMPLE_B)
    result = LF.scan_mwse_tree(tree, cache_dir=cache_dir, tree_id="t")
    buf = io.StringIO()
    with redirect_stdout(buf):
        LF.log_conflicts(result["conflicts"])
    text = buf.getvalue()
    user = [line for line in text.splitlines() if not line.startswith(LF.DETAIL_PREFIX)]
    detail = [line for line in text.splitlines() if line.startswith(LF.DETAIL_PREFIX)]
    assert len(user) == 1
    assert user[0]
    assert len(detail) >= 1
    assert "main.lua" not in user[0]
    assert any("main.lua" in line or "identical" in line or "events:" in line for line in detail)


def test_distinctive_event_hooks_flag_a_remake_without_copied_source(tmp_path):
    """A remake can hook the same rare events without copying function bodies."""
    tree = tmp_path / "mwse"
    cache_dir = tmp_path / "cache"
    remake = """
local function onItem(e)
    tes3.removeSound({ reference = e.reference })
    tes3.playItemSound({ item = e.item, state = e.state })
end
local function onAdd(e)
    tes3.playSound({ sound = e.sound })
end
event.register("playItemSound", onItem)
event.register("addSound", onAdd)
"""
    original = SAMPLE_A + '\nevent.register("addSound", onItemSound)\n'
    write_mod(tree, "Character Sound Overhaul", original)
    write_mod(tree, "Impact Sounds", remake)
    result = LF.scan_mwse_tree(tree, cache_dir=cache_dir, tree_id="t")
    hit = next(
        c for c in result["conflicts"]
        if {c["mod_a"], c["mod_b"]} == {"Character Sound Overhaul", "Impact Sounds"}
    )
    assert hit["exact"] == []
    ev = {e.casefold() for e in hit["events"]}
    assert {"playitemsound", "addsound"} <= ev
    assert "both hook" in hit["message"]
    assert hit["kind"] == "remake"
    assert hit["message"].startswith("remake:")
    assert "supersede" in hit["message"]
    text = LF.format_report(result)
    assert "## Remakes or superseded mods" in text
    assert "remake:" in text


def test_a_function_in_three_mods_is_treated_as_library_code(tmp_path):
    tree = tmp_path / "mwse"
    cache_dir = tmp_path / "cache"
    write_mod(tree, "One", SAMPLE_A)
    write_mod(tree, "Two", SAMPLE_B)
    write_mod(tree, "Three", SAMPLE_A)
    result = LF.scan_mwse_tree(tree, cache_dir=cache_dir, tree_id="t")
    assert result["conflicts"] == []
    assert len(result["libraries"]) >= 1
    mods = set()
    for item in result["libraries"]:
        mods.update(item["mods"])
        assert "shared library" in item["message"]
    assert {"One", "Two", "Three"} <= mods
    text = LF.format_report(result)
    assert "## Shared library code" in text
    assert "shared library:" in text


def test_core_is_not_paired_against_a_user_mod(tmp_path):
    tree = tmp_path / "mwse"
    cache_dir = tmp_path / "cache"
    core = tree / "core" / "event.lua"
    core.parent.mkdir(parents=True)
    core.write_text(SAMPLE_A, encoding="utf-8")
    write_mod(tree, "Impact Sounds", SAMPLE_B)
    result = LF.scan_mwse_tree(tree, cache_dir=cache_dir, tree_id="t")
    assert result["conflicts"] == []


def test_cli_writes_report_outside_the_game_and_does_not_touch_mods(tmp_path):
    game = tmp_path / "game"
    mwse = game / "Data Files" / "MWSE"
    write_mod(mwse, "Character Sound Overhaul", SAMPLE_A + '\nevent.register("addSound", onItemSound)\n')
    remake = """
local function onItem(e)
    tes3.removeSound({ reference = e.reference })
    tes3.playItemSound({ item = e.item, state = e.state })
end
local function onAdd(e)
    tes3.playSound({ sound = e.sound })
end
event.register("playItemSound", onItem)
event.register("addSound", onAdd)
"""
    write_mod(mwse, "Impact Sounds", remake)
    before = {
        path: (path.stat().st_mtime_ns, path.read_bytes())
        for path in mwse.rglob("*.lua")
    }
    cache_dir = tmp_path / "cache"
    out = tmp_path / "reports" / "lua_dupes.md"
    rc = LF.main([
        "--lua-dupes",
        "--mwse", str(mwse),
        "--cache-dir", str(cache_dir),
        "--out", str(out),
    ])
    assert rc == 0
    assert out.is_file()
    text = out.read_text(encoding="utf-8")
    assert "remake:" in text
    assert "Character Sound Overhaul" in text
    assert "Impact Sounds" in text
    assert (cache_dir / LF.CACHE_FILENAME).is_file()
    assert not list(game.rglob("*.sqlite"))
    after = {
        path: (path.stat().st_mtime_ns, path.read_bytes())
        for path in mwse.rglob("*.lua")
    }
    assert after == before


def test_cli_refuses_a_cache_under_data_files(tmp_path):
    mwse = tmp_path / "Data Files" / "MWSE"
    write_mod(mwse, "Alpha", SAMPLE_A)
    rc = LF.main([
        "--mwse", str(mwse),
        "--cache-dir", str(tmp_path / "Data Files" / "cache"),
        "--no-out",
    ])
    assert rc == 2
    assert not list((tmp_path / "Data Files").rglob("*.sqlite"))


def test_cli_resolves_data_files_to_mwse(tmp_path):
    data = tmp_path / "Data Files"
    mwse = data / "MWSE"
    write_mod(mwse, "A", SAMPLE_A)
    write_mod(mwse, "B", SAMPLE_B)
    out = tmp_path / "out.md"
    rc = LF.main([str(data), "--cache-dir", str(tmp_path / "cache"), "--out", str(out), "--no-out"])
    # --out plus --no-out: --no-out wins, still exit 0
    assert rc == 0
    assert not out.exists()
