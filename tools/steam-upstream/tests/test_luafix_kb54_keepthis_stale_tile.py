"""KB54: Keep This 2.13 crash on the mark key (F4) from cached tile itemData.

refreshVisibleTilesForItem read .owner etc. from the itemData of every tile it had ever drawn; one freed since
(the stack was used or merged) access-violated (MWSE.log 2026-12-04, keepthis/main.lua:88). The fixture is the
2.13 main.lua as shipped. In the harness a freed itemData raises on any read, so the unpatched file fails where the
game crashed.
"""
import os
import subprocess

import pytest

from conftest import _load

lf = _load("mwdialog_luafix")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
FIXTURE = os.path.join(ROOT, "tests", "fixtures", "mwse", "keepthis_main_2_13.lua")
CFG = dict(lf.DEFAULTS)


def fixture_text():
    with open(FIXTURE, encoding="utf-8") as f:
        return f.read()


def patched(tmp_path, text):
    mods = tmp_path / "Data Files" / "MWSE" / "mods"
    path = mods / "KeepThis" / "main.lua"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    rep = lf.check_paths([str(mods)], CFG, checker=None, use_cache=False, data_dir=str(tmp_path / "Data Files"))
    ent = next(e for p, e in rep.files.items() if p.lower().endswith("main.lua"))
    assert ent["error"] is None, ent["error"]
    return ent


def test_KB54_applies_once_and_second_run_changes_nothing(tmp_path):
    ent = patched(tmp_path, fixture_text())
    assert ent["patch"] and ent["patch"]["ok"] and "KB54" in ent["patch"]["rules"], ent.get("patch")
    text = ent["patch"]["text"]
    assert "local fix (KB54)" in text and "getObjectKey(tileInfo.object, tileInfo.itemData)" not in text
    again = patched(tmp_path / "2", text)
    assert again["patch"] is None or "KB54" not in (again["patch"]["rules"] or [])


HARNESS = r"""
local updated = 0
local handlers = {}
package.loaded["KeepThis.config"] = { config = { enabled = true, markKeyCombo = { keyCode = 62 } } }
package.loaded["KeepThis.mcm"] = true
local gone = false
local freed = setmetatable({}, { __index = function() if gone then error("freed itemData read") end end })
local nirnroot = { id = "ingred_nirnroot", name = "Nirnroot", objectType = 1 }
tes3 = {
  event = setmetatable({}, { __index = function(_, k) return k end }),
  objectType = setmetatable({ ingredient = 1 }, { __index = function() return -1 end }),
  scanCode = { F3 = 61 }, player = { data = {} }, messageBox = function() end,
}
tes3ui = { findMenu = function() end, updateInventoryTiles = function() updated = updated + 1 end }
mwse = { log = function() end }
event = { register = function(n, f) handlers[n] = f end }
local tile = { findChild = function() end }
assert(loadstring(SOURCE))()
handlers.itemTileUpdated({ element = tile, item = nirnroot, itemData = freed })   -- drawn, then the stack went
gone = true
handlers.uiObjectTooltip({ object = nirnroot, tooltip = { findChild = function() end, createBlock = function() error("x") end } })
local ok, err = pcall(handlers.keyDown, { keyCode = 62 })
print(ok and ("ok " .. updated) or ("fail " .. tostring(err)))
"""


def run_mark(text):
    script = "local SOURCE = " + lua_long(text) + "\n" + HARNESS
    out = subprocess.run([LUAJIT, "-"], input=script, capture_output=True, text=True, cwd=ROOT)
    assert out.returncode == 0, out.stderr
    return out.stdout.strip().splitlines()[-1]


def lua_long(s):
    eq = "=" * 3
    assert "]" + eq + "]" not in s
    return "[" + eq + "[" + s + "]" + eq + "]"


@pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")
def test_mark_key_reads_no_cached_itemData_after_KB54(tmp_path):
    assert "freed itemData read" in run_mark(fixture_text()), "harness must reproduce the crash path"
    assert run_mark(patched(tmp_path, fixture_text())["patch"]["text"]) == "ok 1"
