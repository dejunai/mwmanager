"""Lua fingerprints: normalized exact/near hashes, event hooks, and a tight cache."""
from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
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


def write_mod(root: Path, name: str, source: str, rel: str = "main.lua") -> Path:
    folder = root / "mods" / name
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding="utf-8")
    return path


class NormalizeTests(unittest.TestCase):
    def test_locals_and_whitespace_do_not_change_the_exact_hash(self):
        fa = list(LF.iter_functions(SAMPLE_A))
        fb = list(LF.iter_functions(SAMPLE_B))
        self.assertGreaterEqual(len(fa), 2)
        self.assertEqual(len(fa), len(fb))
        hashes_a = [LF.exact_hash(LF.canonicalize(body, params)) for _n, params, body, _s in fa]
        hashes_b = [LF.exact_hash(LF.canonicalize(body, params)) for _n, params, body, _s in fb]
        self.assertEqual(hashes_a, hashes_b)

    def test_comments_are_ignored(self):
        left = "local function f(x)\n  return x + 1 -- increment\nend\n"
        right = "local function f(x)\n  -- increment\n  return x + 1\nend\n"
        ha = LF.exact_hash(LF.canonicalize(list(LF.iter_functions(left))[0][2], ["x"]))
        hb = LF.exact_hash(LF.canonicalize(list(LF.iter_functions(right))[0][2], ["x"]))
        self.assertEqual(ha, hb)

    def test_api_names_and_event_strings_are_kept(self):
        src = 'function hook(e)\n  tes3.playSound({sound="click"})\n  event.register("addSound", hook)\nend\n'
        norm = LF.canonicalize(list(LF.iter_functions(src))[0][2], ["e"])
        self.assertIn("tes3", norm)
        self.assertIn("playSound", norm)
        self.assertIn("addSound", norm)
        self.assertNotIn("local e", norm)

    def test_different_apis_are_not_exact_matches(self):
        a = "function hook(e)\n  tes3.playSound({sound=e.id})\nend\n"
        b = "function hook(e)\n  tes3.addSound({sound=e.id})\nend\n"
        ha = LF.exact_hash(LF.canonicalize(list(LF.iter_functions(a))[0][2], ["e"]))
        hb = LF.exact_hash(LF.canonicalize(list(LF.iter_functions(b))[0][2], ["e"]))
        self.assertNotEqual(ha, hb)

    def test_near_hash_is_close_for_a_small_edit_and_far_otherwise(self):
        base = "function work(ref)\n  local n = 0\n  for i = 1, 20 do\n    n = n + i\n    tes3.playSound({reference=ref, sound='chime', volume=i/20})\n  end\n  return n\nend\n"
        edit = base.replace("volume=i/20", "volume=i/19")
        other = "function greet(name)\n  tes3.messageBox('hi '..name)\n  return name\nend\n"
        sa = LF.simhash64(LF.canonicalize(list(LF.iter_functions(base))[0][2], ["ref"]))
        sb = LF.simhash64(LF.canonicalize(list(LF.iter_functions(edit))[0][2], ["ref"]))
        sc = LF.simhash64(LF.canonicalize(list(LF.iter_functions(other))[0][2], ["name"]))
        self.assertLessEqual(LF.hamming64(sa, sb), LF.NEAR_HAMMING)
        self.assertGreater(LF.hamming64(sa, sc), LF.NEAR_HAMMING)


class EventTests(unittest.TestCase):
    def test_register_call_and_filter_are_captured(self):
        events = LF.extract_events(SAMPLE_A)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["event"], "playItemSound")
        self.assertIn("tes3.effect.sound", events[0]["filter"].replace(" ", ""))

    def test_table_form_register_is_captured(self):
        src = 'event.register{ event = "damage", callback = onHit, filter = tes3.player }'
        events = LF.extract_events(src)
        self.assertEqual(events[0]["event"], "damage")
        self.assertIn("tes3.player", events[0]["filter"])


class CacheAndConflictTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "local"
        self.home.mkdir()
        self.cache_dir = self.home / "MWManager"
        self.tree = Path(self.tmp.name) / "mwse"
        self.env = mock.patch.dict(os.environ, {"LOCALAPPDATA": str(self.home)})
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_cache_defaults_under_localappdata_without_hardcoded_paths(self):
        source = Path(LF.__file__).read_text(encoding="utf-8")
        self.assertNotRegex(source, r"[A-Za-z]:\\\\")
        self.assertNotRegex(source, r"[A-Za-z]:/")
        self.assertIn("LOCALAPPDATA", source)
        path = LF.cache_path()
        self.assertEqual(path, self.cache_dir / LF.CACHE_FILENAME)

    def test_cache_skips_parse_when_size_and_mtime_match(self):
        write_mod(self.tree, "Alpha", SAMPLE_A)
        write_mod(self.tree, "Other", SAMPLE_OTHER)
        first = LF.scan_mwse_tree(self.tree, cache_dir=self.cache_dir, tree_id="t")
        self.assertGreater(first["parsed"], 0)
        self.assertEqual(first["reused"], 0)
        second = LF.scan_mwse_tree(self.tree, cache_dir=self.cache_dir, tree_id="t")
        self.assertEqual(second["parsed"], 0)
        self.assertEqual(second["reused"], first["files"])
        self.assertEqual(second["functions"], first["functions"])

    def test_content_change_reparses_even_if_size_could_collide(self):
        path = write_mod(self.tree, "Alpha", SAMPLE_A)
        LF.scan_mwse_tree(self.tree, cache_dir=self.cache_dir, tree_id="t")
        # keep size similar enough; always bump mtime by rewriting
        time.sleep(0.02)
        path.write_text(SAMPLE_OTHER, encoding="utf-8")
        again = LF.scan_mwse_tree(self.tree, cache_dir=self.cache_dir, tree_id="t")
        self.assertGreaterEqual(again["parsed"], 1)

    def test_cache_stores_fingerprints_never_source(self):
        marker = "UNIQUE_CLINK_TOKEN_SHOULD_NOT_BE_CACHED"
        write_mod(self.tree, "Alpha", SAMPLE_A.replace("Item ", marker + " "))
        LF.scan_mwse_tree(self.tree, cache_dir=self.cache_dir, tree_id="t")
        raw = (self.cache_dir / LF.CACHE_FILENAME).read_bytes()
        self.assertNotIn(marker.encode("utf-8"), raw)
        self.assertNotIn(b"tes3.playSound", raw)

    def test_two_mods_with_the_same_hook_get_one_actionable_line(self):
        write_mod(self.tree, "Character Sound Overhaul", SAMPLE_A)
        write_mod(self.tree, "Impact Sounds", SAMPLE_B)
        write_mod(self.tree, "Unrelated Greetings", SAMPLE_OTHER)
        result = LF.scan_mwse_tree(self.tree, cache_dir=self.cache_dir, tree_id="t")
        messages = [c["message"] for c in result["conflicts"]]
        self.assertTrue(any("Character Sound Overhaul" in m and "Impact Sounds" in m for m in messages), messages)
        hit = next(c for c in result["conflicts"]
                   if {c["mod_a"], c["mod_b"]} == {"Character Sound Overhaul", "Impact Sounds"})
        self.assertGreaterEqual(len(hit["exact"]), 1)
        self.assertIn("playitemsound", [e.casefold() for e in hit["events"]])
        self.assertIn("enable only one or review", hit["message"])
        self.assertTrue(all("Unrelated Greetings" not in m or "playItemSound" not in m
                            for m in messages))

    def test_detail_goes_to_the_log_not_the_user_line(self):
        write_mod(self.tree, "A", SAMPLE_A)
        write_mod(self.tree, "B", SAMPLE_B)
        result = LF.scan_mwse_tree(self.tree, cache_dir=self.cache_dir, tree_id="t")
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf):
            LF.log_conflicts(result["conflicts"])
        text = buf.getvalue()
        user = [line for line in text.splitlines() if not line.startswith("MWMANAGER-DETAIL:")]
        detail = [line for line in text.splitlines() if line.startswith("MWMANAGER-DETAIL:")]
        self.assertEqual(len(user), 1)
        self.assertTrue(user[0])
        self.assertGreaterEqual(len(detail), 1)
        self.assertNotIn("main.lua", user[0])
        self.assertTrue(any("main.lua" in line or "identical" in line or "events:" in line for line in detail))



    def test_distinctive_event_hooks_flag_a_remake_without_copied_source(self):
        """A remake can hook the same rare events without copying function bodies."""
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
        write_mod(self.tree, "Character Sound Overhaul", original)
        write_mod(self.tree, "Impact Sounds", remake)
        result = LF.scan_mwse_tree(self.tree, cache_dir=self.cache_dir, tree_id="t")
        hit = next(c for c in result["conflicts"]
                   if {c["mod_a"], c["mod_b"]} == {"Character Sound Overhaul", "Impact Sounds"})
        self.assertEqual(hit["exact"], [])
        ev = {e.casefold() for e in hit["events"]}
        self.assertTrue({"playitemsound", "addsound"} <= ev)
        self.assertIn("both hook", hit["message"])

    def test_a_function_in_three_mods_is_treated_as_library_code(self):
        write_mod(self.tree, "One", SAMPLE_A)
        write_mod(self.tree, "Two", SAMPLE_B)
        write_mod(self.tree, "Three", SAMPLE_A)
        result = LF.scan_mwse_tree(self.tree, cache_dir=self.cache_dir, tree_id="t")
        self.assertEqual(result["conflicts"], [])

    def test_core_is_not_paired_against_a_user_mod(self):
        core = self.tree / "core" / "event.lua"
        core.parent.mkdir(parents=True)
        core.write_text(SAMPLE_A, encoding="utf-8")
        write_mod(self.tree, "Impact Sounds", SAMPLE_B)
        result = LF.scan_mwse_tree(self.tree, cache_dir=self.cache_dir, tree_id="t")
        self.assertEqual(result["conflicts"], [])


if __name__ == "__main__":
    unittest.main()
