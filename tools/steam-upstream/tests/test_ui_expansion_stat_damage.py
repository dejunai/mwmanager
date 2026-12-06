"""UI Expansion stat tooltips: damage no listed spell accounts for is added as a Damaged line, and the part UI
Expansion hid for having no spells is shown."""
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
MOD = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite", "mwpluginpatches").replace("\\", "/")
pytestmark = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")

SCRIPT = r"""
tes3ui = { getPalette = function(n) return n end }
local function el(t)
  t = t or {}
  t.children = t.children or {}
  t.createBlock = function(self) local b = el() self.children[#self.children + 1] = b return b end
  t.createLabel = function(self, p) local l = el({ text = p.text }) self.children[#self.children + 1] = l return l end
  t.updateLayout = function() end
  return t
end
local patch = assert(loadfile([[@@MOD@@/patches/uiExpansionStatDamage.lua]]))()

-- Intelligence 4 of 40, no spell: UI Expansion hid its part
local tip = el() tip.children[1] = el({ text = "description" })
local part = tip:createBlock() part:createLabel({ text = "Base value: 40" }) part:createLabel({ text = "Modifiers:" })
part.visible = false
assert(patch.addDamage(tip, { current = 4, base = 40 }))
local row = part.children[3]
assert(part.visible and row.children[1].text == "Damaged" and row.children[2].text == "-36", "damage listed")

-- a drain of 10 listed, 26 more missing
tip = el() part = tip:createBlock() part:createLabel({ text = "Base value: 40" })
local drain = part:createBlock() drain:createBlock() drain:createLabel({ text = "Curse" }) drain:createLabel({ text = "-10" })
assert(patch.addDamage(tip, { current = 4, base = 40 }))
assert(part.children[3].children[2].text == "-26", "only what the list misses")

-- all accounted for: nothing added
tip = el() part = tip:createBlock() part:createLabel({ text = "Base value: 40" })
drain = part:createBlock() drain:createBlock() drain:createLabel({ text = "Curse" }) drain:createLabel({ text = "-36" })
assert(not patch.addDamage(tip, { current = 4, base = 40 }))
print("ok")
"""


def test_damage_no_spell_explains_is_listed():
    out = subprocess.run([LUAJIT, "-"], input=SCRIPT.replace("@@MOD@@", MOD), capture_output=True, text=True, cwd=ROOT)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr
