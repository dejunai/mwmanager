"""HK1: a hotkey handler with world work and no menu guard gets one (Abot's Smart Intervention, Shift+Z).

Keyboard and mouse events fire in menu mode too. Pressing a key to bind it in the QuickLoot MCM ran Smart
Intervention's keyDown handler, whose tes3.findClosestExteriorReferenceOfObject access-violated (MWSE.log
2026-12-06 17:30:49). HK1 is a general luafix rule, not a Known Bugs entry: any keyDown / keyUp / mouseButtonDown /
mouseButtonUp / mouseWheel handler that does world work and has no menu check returns in menu mode. The fixture is
Smart Intervention's main.lua as deployed (see tests/fixtures/mwse/README.md); the other cases are small sources.
"""
import hashlib
import os
import re
import subprocess

import pytest

from conftest import _load

lf = _load("mwdialog_luafix")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
need_luajit = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")
FIX = os.path.join(ROOT, "tests", "fixtures", "mwse")
FIXTURE = os.path.join(FIX, "abot_smart_intervention_main.lua")
FIXTURE_SHA256 = "c797a8f78707609c68f53104902c4dbbdec07560d727afbba971a274c1f5c7bd"
REL = "abot/smart intervention/main.lua"
GUARD = "if tes3ui.menuMode() then return end"
CFG = dict(lf.DEFAULTS)


def fixture_text():
    with open(FIXTURE, "rb") as f:
        return f.read().decode("utf-8")


def analyse(src, rel="testmod/main.lua"):
    a = lf.FileAnalysis(src, "testmod", rel, CFG)
    a.run()
    return a


def hk1(a):
    return [f for f in a.findings if f["rule"] == "HK1"]


def patch(src, level="high", shim=False, rel="testmod/main.lua"):
    a = analyse(src, rel)
    new, _rules = lf.build_patch(src, a.findings, "testmod", CFG, level, shim)
    return src if new is None else new                              # None: nothing to patch


# ---------------------------------------------------------------------------------------------- the fixture
def test_fixture_is_the_deployed_smart_intervention_file():
    with open(FIXTURE, "rb") as f:
        data = f.read()
    assert hashlib.sha256(data).hexdigest() == FIXTURE_SHA256
    assert data.count(b"\r\n") == 380 and b"localpatch" not in data
    assert b"event.register('keyDown',keyDown)" in data
    assert b"menuMode" not in data


def test_smart_intervention_is_caught_by_the_general_rule_not_a_known_bug():
    a = analyse(fixture_text(), REL)
    found = hk1(a)
    assert len(found) == 1, a.findings
    f = found[0]
    assert f["conf"] == "high" and f["line"] == 371
    assert "keyDown handler keyDown" in f["what"]
    assert "tes3.findClosestExteriorReferenceOfObject" in f["what"]
    assert not [k for k in lf.KNOWN_BUGS if "smart intervention" in k[2]]      # no per-plugin entry
    assert "HK1" not in {k[0] for k in lf.KNOWN_BUGS}


def test_smart_intervention_patch_guards_the_handler_keeps_lines_and_endings():
    src = fixture_text()
    new = patch(src, rel=REL)
    assert "local function keyDown(e) " + GUARD + "\r\n\tif config.disableMessage then" in new
    assert new.count(GUARD) == 1
    assert new.count("\r\n") == src.count("\r\n") and "\n" not in new.replace("\r\n", "")
    assert new.count("\n") == src.count("\n")                                   # every line number stays
    b = analyse(new, REL)
    assert not hk1(b)                                                           # idempotent
    assert patch(new, rel=REL) == new


@pytest.mark.parametrize("eol", ["\n", "\r\n"])
def test_the_guard_goes_in_with_either_line_end(eol):
    src = fixture_text().replace("\r\n", "\n").replace("\n", eol)
    new = patch(src, rel=REL)
    assert "local function keyDown(e) " + GUARD + eol in new


def test_a_file_carrying_our_log_shim_header_is_patched_and_stays_stable():
    src = fixture_text()
    shimmed = patch(src, shim=True, rel=REL)                       # the log shim on line 1, HK1 as well
    assert "localpatch" in shimmed.splitlines()[0] and lf.SHIM_END in shimmed
    assert shimmed.count(GUARD) == 1
    only_shim = patch(src.replace("local function keyDown(e)", "local function keyDown(e) " + GUARD), shim=True, rel=REL)
    assert only_shim.count(GUARD) == 1
    a = analyse(only_shim, REL)                                    # a shimmed file without the guard still gets it
    assert a.shim_state in ("current", "old") and not hk1(a)
    bare_shim = only_shim.replace(" " + GUARD, "", 1)
    c = analyse(bare_shim, REL)
    assert len(hk1(c)) == 1 and hk1(c)[0]["conf"] == "high"
    again = patch(bare_shim, shim=True, rel=REL)
    assert again.count(GUARD) == 1 and not hk1(analyse(again, REL))


def test_check_paths_on_a_mods_folder_applies_hk1_to_the_plain_and_the_shimmed_copy(tmp_path):
    mods = tmp_path / "Data Files" / "MWSE" / "mods"
    for name, text in (("plain", fixture_text()), ("shimmed", patch(fixture_text(), shim=True, rel=REL).replace(GUARD, ""))):
        d = mods / "abot" / ("smart intervention" if name == "plain" else "smart intervention shimmed")
        d.mkdir(parents=True)
        (d / "main.lua").write_bytes(text.replace(" " + GUARD, "").encode("utf-8"))
    rep = lf.check_paths([str(mods)], CFG, checker=None, use_cache=False, data_dir=str(tmp_path / "Data Files"))
    ents = [e for p, e in rep.files.items() if p.lower().endswith("main.lua")]
    assert len(ents) == 2
    for ent in ents:
        assert ent["error"] is None, ent["error"]
        assert ent["patch"] and ent["patch"]["ok"] and "HK1" in ent["patch"]["rules"], ent.get("patch")
        assert ent["patch"]["text"].count(GUARD) == 1


# ---------------------------------------------------------------------------------------------- what it leaves alone
WORLD = "  local r = tes3.findClosestExteriorReferenceOfObject({ object = o })\n  if r then tes3.messageBox('x') end\n"


def handler(body, ev="keyDown", name="onKey"):
    return f"local o = tes3.getObject('x')\nlocal function {name}(e)\n{body}end\nevent.register('{ev}', {name})\n"


@pytest.mark.parametrize("ev", ["keyDown", "keyUp", "mouseButtonDown", "mouseButtonUp", "mouseWheel"])
def test_every_hotkey_event_is_covered(ev):
    a = analyse(handler(WORLD, ev))
    assert len(hk1(a)) == 1 and hk1(a)[0]["conf"] == "high"
    assert patch(handler(WORLD, ev)).count(GUARD) == 1


def test_the_events_are_real_mwse_events():
    with open(os.path.join(FIX, "tes3_event.lua"), encoding="utf-8") as f:
        names = set(re.findall(r'\["(\w+)"\]\s*=', f.read()))
    assert set(lf.HOTKEY_EVENTS) <= names
    assert "mouseAxis" not in lf.HOTKEY_EVENTS                      # per frame: G2 / M1 territory


def test_tes3_event_form_and_an_inline_handler_are_found():
    src = "event.register(tes3.event.keyDown, function(e)\n" + WORLD + "end)\n"
    assert len(hk1(analyse(src))) == 1
    assert "event.register(tes3.event.keyDown, function(e) " + GUARD + "\n" in patch(src)


LEFT_ALONE = {
    "guarded by a leading return": "  if tes3.menuMode() then return end\n" + WORLD,
    "guarded by tes3ui.menuMode": "  if tes3ui.menuMode() then return end\n" + WORLD,
    "guarded further down": "  if e.keyCode ~= 1 then return end\n  if tes3ui.menuMode() then return end\n" + WORLD,
    "guarded inside the condition": "  if not tes3ui.menuMode() then\n" + WORLD + "  end\n",
    "guarded by onMainMenu": "  if tes3.onMainMenu() then return end\n" + WORLD,
    "menu work (findMenu)": "  local m = tes3ui.findMenu('MenuInventory')\n" + WORLD,
    "menu work (a menu name)": "  tes3.closeAllMenus = nil\n  local id = 'MenuMap'\n" + WORLD,
    "menu work (a message with buttons)": "  tes3.messageBox({ message = 'x', buttons = { 'a' } })\n" + WORLD,
    "key binder": "  local binder = nil\n  if binder then return end\n" + WORLD,
    "harmless (message and log only)": "  tes3.messageBox('x')\n  mwse.log('y')\n",
    "harmless (math)": "  local v = math.floor(1.5)\n  mwse.log('%d', v)\n",
}


@pytest.mark.parametrize("why", sorted(LEFT_ALONE))
def test_handlers_that_are_guarded_menu_work_or_harmless_are_left_alone(why):
    src = handler(LEFT_ALONE[why])
    assert not hk1(analyse(src)), why
    assert patch(src, level="medium") == src, why


def test_a_comment_that_says_menu_does_not_count_as_a_guard_or_as_menu_work():
    src = handler("  -- tes3ui.menuMode() menu\n" + WORLD)
    assert len(hk1(analyse(src))) == 1


def test_a_corner_message_is_not_menu_work():
    src = handler(WORLD + "  tes3ui.showNotifyMenu('x')\n")
    assert len(hk1(analyse(src))) == 1                                         # Smart Intervention shows its text so


def test_a_handler_that_also_serves_another_event_is_left_alone():
    src = ("local o = tes3.getObject('x')\nlocal function f(e)\n" + WORLD + "end\n"
           "event.register('keyDown', f)\nevent.register('loaded', f)\n")
    assert not hk1(analyse(src))


def test_a_file_of_an_mcm_is_left_alone():
    assert not hk1(analyse(handler(WORLD), "testmod/mcm.lua"))
    assert not hk1(analyse(handler(WORLD), "testmod/mcm/config.lua"))
    assert hk1(analyse(handler(WORLD), "testmod/mcmath.lua")) == []             # a name starting mcm...: also left alone
    assert len(hk1(analyse(handler(WORLD), "testmod/hotkeys.lua"))) == 1


def test_a_handler_the_rule_cannot_resolve_is_left_alone():
    src = "event.register('keyDown', mod.onKey)\nevent.register('keyDown', getHandler())\n"
    assert not hk1(analyse(src))


def test_a_shared_handler_gets_one_guard():
    src = handler(WORLD).replace("event.register('keyDown', onKey)\n",
                                 "event.register('keyDown', onKey)\nevent.register('keyUp', onKey)\n")
    assert patch(src).count(GUARD) == 1


def test_code_the_rule_cannot_see_is_medium_and_applies_only_at_level_medium():
    src = handler("  other.doIt(e)\n")
    found = hk1(analyse(src))
    assert len(found) == 1 and found[0]["conf"] == "medium"
    assert patch(src) == src
    assert patch(src, level="medium").count(GUARD) == 1


def test_skipRules_reports_without_applying():
    cfg = dict(CFG, skipRules=["HK1"])
    a = lf.FileAnalysis(handler(WORLD), "testmod", "testmod/main.lua", cfg)
    a.run()
    f = hk1(a)
    assert len(f) == 1 and f[0]["conf"] == "report" and not f[0]["edits"]


def test_a_second_pass_over_every_case_changes_nothing():
    for body in (WORLD, "  other.doIt(e)\n"):
        once = patch(handler(body), level="medium")
        assert once != handler(body)
        assert patch(once, level="medium") == once


# ---------------------------------------------------------------------------------------------- LuaJIT
def run_luajit(args, script=None):
    return subprocess.run([LUAJIT] + args, input=script, capture_output=True, text=True, cwd=ROOT)


@need_luajit
def test_the_patched_smart_intervention_loads_in_luajit(tmp_path):
    for shim in (False, True):
        new = patch(fixture_text(), shim=shim, rel=REL)
        assert GUARD in new
        path = tmp_path / ("shimmed.lua" if shim else "plain.lua")
        path.write_bytes(new.encode("utf-8"))
        out = run_luajit(["-e", "assert(loadfile(" + lua_long(str(path)) + "))"])      # compile only, run nothing
        assert out.returncode == 0, out.stderr


HARNESS = r"""
local menu, searches, handlers = false, 0, {}
tes3 = { scanCode = { z = 44 }, messageBox = function() end, getObject = function() return {} end,
  findClosestExteriorReferenceOfObject = function() searches = searches + 1
    if menu then error("access violation") end end }
tes3ui = { menuMode = function() return menu end }
event = { register = function(n, f) handlers[n] = f end }
mwse = { log = function() end }
assert(loadstring(SOURCE))()
menu = false
assert(pcall(handlers.keyDown, { keyCode = 44 }))
local before = searches
menu = true
local ok = pcall(handlers.keyDown, { keyCode = 44 })
print(ok and ("ok " .. before .. " " .. searches) or "crashed")
"""


def lua_long(s):
    assert "]===]" not in s
    return "[===[" + s + "]===]"


@need_luajit
def test_the_hotkey_no_longer_runs_in_a_menu_but_still_runs_outside_one():
    src = handler("  if e.keyCode ~= tes3.scanCode.z then return end\n" + WORLD)
    plain = run_luajit(["-"], "local SOURCE = " + lua_long(src) + HARNESS)
    assert plain.stdout.strip() == "crashed", plain.stderr           # the harness reproduces the menu crash
    fixed = run_luajit(["-"], "local SOURCE = " + lua_long(patch(src)) + HARNESS)
    assert fixed.stdout.strip() == "ok 1 1", fixed.stderr            # the search ran outside a menu, not inside one