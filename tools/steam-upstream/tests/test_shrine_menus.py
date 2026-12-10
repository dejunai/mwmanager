"""mwpluginpatches shrine menus: a blessing box without a way out gets a Cancel that resets the shrine's
QuestionState; every blessing button gets a spell tooltip (from the shrine script's Cast or AddSpell, or
from the button's name, id, or a short alias); boxes that have Cancel/No, or shrines without QuestionState,
get no Cancel."""
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
MOD = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite", "mwpluginpatches").replace("\\", "/")
pytestmark = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")

BOOT = r"""
handlers, left, tooltip, tooltipCustom, tooltipLabels = {}, false, nil, false, {}
package.loaded["suitelog"] = { info = function() end }
package.loaded["mwpluginpatches.config"] = { enabled = true, shrineMenusEnabled = true }
local catalog = {
  { objectType = "spell", id = "Almsivi Restoration", name = "Almsivi Restoration" },
  { objectType = "spell", id = "Cure Common Disease Other", name = "Cure Common Disease on Other" },
  { objectType = "spell", id = "Cure Blight Disease", name = "Cure Blight Disease" },
  { objectType = "spell", id = "Cure Poison Touch", name = "Cure Poison on Touch" },
  { objectType = "spell", id = "Veloth's Indwelling", name = "Veloth's Indwelling" },
  { objectType = "spell", id = "Lady's Grace shrine", name = "Lady's Grace" },
  { objectType = "spell", id = "AAkarAO_ladys_grace", name = "Lady's Grace" },
  { objectType = "spell", id = "Restore Attributes", name = "Restore Attributes" },
  { objectType = "spell", id = "Restore Fighter", name = "Restore Fighter" },
  { objectType = "spell", id = "Restore Mage", name = "Restore Mage" },
  { objectType = "spell", id = "Restore Stealth", name = "Restore Stealth" },
  { objectType = "spell", id = "Restore Other", name = "Restore Other" },
  { objectType = "spell", id = "SSEperyitegift", name = "The Blessings of Peryite" },
}
local function byKey(s)
  if not s then return end
  s = s:lower()
  for _, sp in ipairs(catalog) do
    if sp.id:lower() == s or sp.name:lower() == s then return sp end
  end
end
tes3 = { player = {}, objectType = { spell = "spell" }, event = { activate = "activate", uiActivated = "ui" },
  uiEvent = { help = "help", mouseClick = "click" },
  getObject = function(id) return byKey(id) end,
  iterateObjects = function() local i = 0 return function() i = i + 1 return catalog[i] end end }
tes3ui = { registerID = function(s) return s end, leaveMenuMode = function() left = true end,
  createTooltipMenu = function(p)
    if p and p.spell then tooltip = p.spell; tooltipCustom = false; return end
    tooltip, tooltipCustom, tooltipLabels = nil, true, {}
    local e = {}
    function e:createLabel(a) table.insert(tooltipLabels, a.text) end
    function e:createDivider() end
    function e:updateLayout() end
    return e
  end }
package.preload["suitescript"] = function() return { context = function(ref) return ref and ref.context end } end  -- script instances are suitescript's test (test_fnf_lore)
event = { register = function(name, fn) handlers[name] = fn end }
function el(text) local e = { text = text, children = {}, ev = {} }
  function e:register(n, f) self.ev[n] = f end
  function e:createButton(p) local b = el(p.text) b.id = p.id table.insert(self.children, b) return b end
  return e end
function box(msg, buttons, layoutless)
  local row = el() for _, t in ipairs(buttons) do table.insert(row.children, el(t)) row.children[#row.children].parent = row end
  local m = { destroyed = false }
  function m:findChild(id) if id == "MenuMessage_message" then return { text = msg } end
    if id == "MenuMessage_button_layout" and not layoutless then return row end
    if id == "MenuMessage_button" then return row.children[1] end end
  function m:destroy() self.destroyed = true end
  function m:updateLayout() end
  return m, row
end
patch = assert(loadfile([[@@MOD@@/patches/shrineMenus.lua]]))()
assert(patch.init())
"""


def run(script):
    out = subprocess.run([LUAJIT, "-"], input=BOOT.replace("@@MOD@@", MOD) + script, capture_output=True, text=True,
                         cwd=ROOT)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr


def lua_string(s):
    """Wrap a script fixture as a Lua long string, picking a bracket level that does not collide."""
    for n in range(1, 6):
        open_b = "[" + "=" * n + "["
        close_b = "]" + "=" * n + "]"
        if open_b not in s and close_b not in s:
            return open_b + s + close_b
    raise ValueError("could not wrap Lua string")


VELOTH = r'''Begin shrineVeloth
short button
short donation
short QuestionState
if ( QuestionState == 0 )
	MessageBox "Would you like to make a donation of %.0f and receive a blessing?" donation "Yes" "No"
	set QuestionState to 10
endif
if ( QuestionState == 10 )
	Set button to GetButtonPressed
	if ( button == 0 )
		MessageBox "What blessing do you ask for?" "Cure Disease" "Cure Blight" "Cure Poison" "Veloth's Indwelling" "Almsivi Restoration"
		set QuestionState to 20
	elseif ( button == 1 )
		set QuestionState to 0
	endif
	Return
endif
if ( QuestionState == 20 )
	Set button to GetButtonPressed
	if ( button == 0 )
		Cast "Cure Common Disease Other" Player
		Set QuestionState to 0
	endif
	if ( button == 1 )
		Cast "Cure Blight Disease" Player
		Set QuestionState to 0
	endif
	if ( button == 2 )
		Cast "Cure Poison Touch" Player
		Set QuestionState to 0
	endif
	if ( button == 3 )
		Cast "Veloth's Indwelling" Player
		Set QuestionState to 0
	endif
	if ( button == 4 )
		Cast "Almsivi Restoration" Player
		Set QuestionState to 0
	endif
endif
End shrineVeloth'''

IMPERIAL = r'''Begin shrineImperial
short button
short QuestionState
if ( QuestionState == 10 )
	Set button to GetButtonPressed
	if ( button == 0 )
		MessageBox "What blessing do you ask for?" "Cure Disease" "Cure Blight" "Cure Poison" "Restore Attributes"
		set QuestionState to 20
	elseif ( button == 1 )
		set QuestionState to 0
	endif
	Return
endif
if ( QuestionState == 20 )
	Set button to GetButtonPressed
	if ( button == 0 )
		Cast "Cure Common Disease Other" Player
		Set QuestionState to 0
	endif
	if ( button == 1 )
		Cast "Cure Blight Disease" Player
		Set QuestionState to 0
	endif
	if ( button == 2 )
		Cast "Cure Poison Touch" Player
		Set QuestionState to 0
	endif
	if ( button == 3 )
		Cast "Restore Attributes" Player
		Cast "Restore Fighter" Player
		Cast "Restore Mage" Player
		Cast "Restore Stealth" Player
		Cast "Restore Other" Player
		Set QuestionState to 0
	endif
endif
End shrineImperial'''

GRACE = r'''Begin AB_ShrineAlma_s
short button
short QuestionState
if ( QuestionState == 10 )
	Set button to GetButtonPressed
	if ( button == 0 )
		MessageBox "What blessing do you ask for?" "Cure Disease" "Lady's Grace"
		set QuestionState to 20
	endif
	Return
endif
if ( QuestionState == 20 )
	Set button to GetButtonPressed
	if ( button == 0 )
		Cast "Cure Common Disease Other" Player
	endif
	if ( button == 1 )
		Cast "Lady's Grace shrine" Player
	endif
endif
End AB_ShrineAlma_s'''

PERYITE = r'''Begin SSEShrinegiftPeryite
short button
short QuestionState
if ( QuestionState == 10 )
	Set button to GetButtonPressed
	if ( button == 0 )
		MessageBox "What blessing seek of Peryite?" "Cure Infection" "The Blessings of Peryite"
		set QuestionState to 20
	endif
	Return
endif
if ( QuestionState == 20 )
	Set button to GetButtonPressed
	if ( button == 0 )
		Cast "Cure Common Disease Other" Player
	endif
	if ( button == 1 )
		Player->addspell SSEperyitegift
	endif
endif
End SSEShrinegiftPeryite'''

AAKAR = r'''Begin AAkarAO_Alm_Shrine
short button
short QuestionState
if ( QuestionState == 10 )
	MessageBox "Would you like a blessing from the shrine?", "Blessing", "Pick Up"
	set QuestionState to 20
endif
if ( QuestionState == 20 )
	Set button to GetButtonPressed
	if ( button == 0 )
		MessageBox "What blessing would you like?" "Cure Common Disease" "Cure Blight Disease" "Lady's Grace" "Cancel"
		set QuestionState to 30
	elseif ( button == 1 )
		Set QuestionState to 0
	endif
endif
if ( QuestionState == 30 )
	Set button to GetButtonPressed
	if ( button == 0 )
		Cast "Cure Common Disease Other" Player
	endif
	if ( button == 1 )
		Cast "Cure Blight Disease" Player
	endif
	if ( button == 2 )
		Cast "AAkarAO_ladys_grace" Player
	endif
	if ( button == 3 )
		Set QuestionState to 0
	endif
endif
End AAkarAO_Alm_Shrine'''


def test_cancel_resets_shrine_and_spell_buttons_get_tooltips():
    # no script on the shrine: Almsivi Restoration matches by name, Cure Disease uses the alias table
    run(r"""
local shrine = { context = { QuestionState = 20 } }
handlers.activate({ activator = tes3.player, target = shrine })
local m, row = box("What blessing do you ask for?", { "Cure Disease", "Almsivi Restoration" })
handlers.ui({ newlyCreated = true, element = m })
assert(#row.children == 3 and row.children[3].text == "Cancel", "cancel added")
row.children[1].ev.help()
assert(tooltip and tooltip.id == "Cure Common Disease Other", "cure disease alias")
row.children[2].ev.help()
assert(tooltip and tooltip.name == "Almsivi Restoration", "spell tooltip")
row.children[3].ev.click()
assert(shrine.context.QuestionState == 0 and m.destroyed and left, "cancel resets and closes")
assert(row.children[3].ev.help == nil, "cancel has no spell tooltip")
print("ok")
""")


def test_no_cancel_when_one_exists_or_shrine_cannot_reset():
    run(r"""
handlers.activate({ activator = tes3.player, target = { context = { QuestionState = 20 } } })
local m, row = box("What blessing do you ask for?", { "Cure Disease", "Cancel" })
handlers.ui({ newlyCreated = true, element = m })
assert(#row.children == 2, "has cancel already")
assert(row.children[1].ev.help, "cure disease still gets a tooltip")
assert(row.children[2].ev.help == nil, "existing cancel has no tooltip")
local m2, row2 = box("Would you like to make a donation and receive a blessing?", { "Yes", "No" })
handlers.ui({ newlyCreated = true, element = m2 })
assert(#row2.children == 2, "donation box has No")
assert(row2.children[1].ev.help == nil and row2.children[2].ev.help == nil, "yes/no get no tooltip")
handlers.activate({ activator = tes3.player, target = { context = {} } })
local m3, row3 = box("What blessing do you ask for?", { "Cure Disease" })
handlers.ui({ newlyCreated = true, element = m3 })
assert(#row3.children == 1, "no QuestionState: no cancel")
assert(row3.children[1].ev.help, "the blessing still gets a tooltip")
print("ok")
""")


def test_finds_buttons_by_the_engines_ids_not_a_nonexistent_button_0():
    # Morrowind.exe has MenuMessage_button_layout and MenuMessage_button; MenuMessage_button_0 never exists, so a
    # lookup by it left every shrine box alone (Furn_shrineVelothcure_Elayne_U, 2026-12-06)
    run(r"""
local shrine = { context = { QuestionState = 20 } }
handlers.activate({ activator = tes3.player, target = shrine })
local m, row = box("What blessing do you ask for?", { "Cure Disease", "Almsivi Restoration" })
local ids = {}
local find = m.findChild
function m:findChild(id) ids[id] = true return find(self, id) end
handlers.ui({ newlyCreated = true, element = m })
assert(not ids["MenuMessage_button_0"], "does not look for MenuMessage_button_0")
assert(#row.children == 3 and row.children[3].text == "Cancel", "cancel added via the layout")
local m2, row2 = box("What blessing do you ask for?", { "Cure Disease", "Almsivi Restoration" }, true)
handlers.ui({ newlyCreated = true, element = m2 })
assert(#row2.children == 3 and row2.children[3].text == "Cancel", "cancel added via the button's parent")
print("ok")
""")


def test_script_maps_veloth_and_qcvl_buttons_to_their_cast_ids():
    run("local text = " + lua_string(VELOTH) + r"""
local labels = { "Cure Disease", "Cure Blight", "Cure Poison", "Veloth's Indwelling", "Almsivi Restoration" }
local ids = patch.spellsFromScript(text, labels)
assert(ids and #ids == 5, "five buttons")
assert(ids[1][1] == "Cure Common Disease Other", "cure disease")
assert(ids[2][1] == "Cure Blight Disease", "cure blight")
assert(ids[3][1] == "Cure Poison Touch", "cure poison")
assert(ids[4][1] == "Veloth's Indwelling", "veloth")
assert(ids[5][1] == "Almsivi Restoration", "restoration")
local yesno = patch.spellsFromScript(text, { "Yes", "No" })
assert(yesno and #yesno[1] == 0 and #yesno[2] == 0, "donation buttons grant no spell")
print("ok")
""")


def test_script_maps_restore_attributes_to_all_five_casts():
    run("local text = " + lua_string(IMPERIAL) + r"""
local labels = { "Cure Disease", "Cure Blight", "Cure Poison", "Restore Attributes" }
local ids = patch.spellsFromScript(text, labels)
assert(#ids[4] == 5, "five restore spells")
assert(ids[4][1] == "Restore Attributes" and ids[4][5] == "Restore Other")
print("ok")
""")


def test_script_maps_ladys_grace_to_the_shrine_spell_id():
    run("local text = " + lua_string(GRACE) + r"""
local ids = patch.spellsFromScript(text, { "Cure Disease", "Lady's Grace" })
assert(ids[2][1] == "Lady's Grace shrine", "id is not the button label")
print("ok")
""")


def test_script_maps_unquoted_addspell():
    run("local text = " + lua_string(PERYITE) + r"""
local ids = patch.spellsFromScript(text, { "Cure Infection", "The Blessings of Peryite" })
assert(ids[1][1] == "Cure Common Disease Other")
assert(ids[2][1] == "SSEperyitegift", "unquoted Player->addspell")
print("ok")
""")


def test_script_skips_submenu_buttons_and_maps_aakar_second_box():
    run("local text = " + lua_string(AAKAR) + r"""
local first = patch.spellsFromScript(text, { "Blessing", "Pick Up" })
assert(first and #first[1] == 0 and #first[2] == 0, "Blessing/Pick Up grant no spell")
local ids = patch.spellsFromScript(text, { "Cure Common Disease", "Cure Blight Disease", "Lady's Grace", "Cancel" })
assert(ids[1][1] == "Cure Common Disease Other")
assert(ids[2][1] == "Cure Blight Disease")
assert(ids[3][1] == "AAkarAO_ladys_grace")
assert(#ids[4] == 0, "script Cancel grants no spell")
print("ok")
""")


def test_hover_uses_the_activator_script_and_lists_every_spell():
    run("local text = " + lua_string(IMPERIAL) + r"""
local shrine = { context = { QuestionState = 20 }, object = { script = { id = "shrineImperial", text = text } } }
handlers.activate({ activator = tes3.player, target = shrine })
local m, row = box("What blessing do you ask for?", { "Cure Disease", "Cure Blight", "Cure Poison", "Restore Attributes" })
handlers.ui({ newlyCreated = true, element = m })
row.children[1].ev.help()
assert(tooltip and tooltip.id == "Cure Common Disease Other", "script wins over the alias for the same id")
row.children[4].ev.help()
assert(tooltipCustom, "several spells use a custom tooltip")
assert(tooltipLabels[1] == "Restore Attributes" and tooltipLabels[5] == "Restore Other", table.concat(tooltipLabels, ","))
print("ok")
""")
