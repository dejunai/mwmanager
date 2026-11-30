"""KB53: Animated Dialogue 2.4.0 particle crash from cached Ni controllers.

particleController.onRender (every tes3.event.render while dialogue is open) caches
niParticleSystemController pointers at dialogue start and calls target:update on them
so particles keep moving while the world is paused. A freed pointer access-violates
(MWSE.log 2026-11-29: particleanimator.lua:12 / particlecontroller.lua:134).

The fixture is a verbatim copy of Animated Dialogue 2.4.0 particleController.lua
(the shipped file; it has no earlier localpatch header). particleAnimator.lua is
not patched: any liveness check on a cached Ni pointer can itself access-violate.
"""
import hashlib
import os

import pytest

from conftest import _load

lf = _load("mwdialog_luafix")

try:
    from lupa import luajit21 as _lj
    HAVE_LUA = True
except Exception:                                    # the execution tests need a real LuaJIT
    HAVE_LUA = False
need_lua = pytest.mark.skipif(not HAVE_LUA, reason="lupa (LuaJIT) not installed")

CFG = dict(lf.DEFAULTS)
FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "mwse")
FIXTURE = os.path.join(FIX, "animated_dialogue_particlecontroller_2_4_0.lua")
# SHA-256 of the 2.4.0 particleController.lua as shipped (CRLF, no localpatch header).
FIXTURE_SHA256 = "0b3a90392e87272922e54e9118267144511a6fd2cbe25855369b5a374e1424b0"
REL = "tauer/animated-dialogue/services/particles/particlecontroller.lua"
NAME = "particleController.lua"
# MWSE's own tes3.event and tes3.uiEvent tables (core/lib/tes3/event.lua, uiEvent.lua), unchanged: the harness
# runs the patch against the real names, so a name MWSE does not have is nil exactly as in the game.
EVENTS_LUA = os.path.join(FIX, "tes3_event.lua")
UI_EVENTS_LUA = os.path.join(FIX, "tes3_uiEvent.lua")


def fixture_bytes():
    with open(FIXTURE, "rb") as f:
        return f.read()


def fixture_text():
    return fixture_bytes().decode("utf-8")


def run_luafix(tmp_path, text, name=NAME):
    """luafix's check over a mods folder holding the one file: its entry (patch, error, ...)."""
    mods = tmp_path / "Data Files" / "MWSE" / "mods"
    path = mods / "tauer" / "animated-dialogue" / "services" / "particles" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    data = text.encode("utf-8") if isinstance(text, str) else text
    path.write_bytes(data)
    rep = lf.check_paths([str(mods)], CFG, checker=None, use_cache=False, data_dir=str(tmp_path / "Data Files"))
    ent = next(e for p, e in rep.files.items() if p.lower().endswith(name.lower()))
    assert ent["error"] is None, ent["error"]
    return ent


def kb53_text(tmp_path, eol=None):
    raw = fixture_bytes()
    if eol == "\n":
        text = raw.replace(b"\r\n", b"\n").decode("utf-8")
    else:
        text = raw.decode("utf-8")
        if eol == "\r\n" and "\r\n" not in text:
            text = text.replace("\n", "\r\n")
    ent = run_luafix(tmp_path, text)
    assert ent["patch"] and ent["patch"]["ok"], ent.get("patch")
    assert "KB53" in ent["patch"]["rules"], ent["patch"]["rules"]
    return ent["patch"]["text"]


# ---------------------------------------------------------------------------------------------- the entry
def test_fixture_is_the_shipped_2_4_0_controller():
    data = fixture_bytes()
    assert hashlib.sha256(data).hexdigest() == FIXTURE_SHA256
    assert data.count(b"\r\n") == 191
    assert b"localpatch" not in data
    assert b"function this.onRender()" in data
    assert b"this.particleAnimator.update(entry.controllers, delta)" in data


def test_KB53_is_one_whole_or_nothing_rule_with_its_reason():
    parts = [k for k in lf.KNOWN_BUGS if k[0] == "KB53"]
    assert len(parts) == 7 and all(p[2] == REL and p[1] == "Animated Dialogue" for p in parts)
    assert "KB53" in lf.KNOWN_BUGS_WHOLE
    what = parts[0][5]
    assert "no rule can express this" in what
    assert "every render frame" in what
    assert "niParticleSystemController" in what
    assert "mwpluginpatches" in what
    for _r, _pl, _path, old, new, _w in parts:
        assert old and old != new


@pytest.mark.parametrize("eol", ["\n", "\r\n"])
def test_KB53_applies_to_the_2_4_0_file_and_keeps_the_line_ends(tmp_path, eol):
    text = kb53_text(tmp_path, eol)
    bare = text.replace("\r\n", "\n")
    assert "function this.stopDialogueParticles()" in bare
    assert "function this.liveSceneNode(reference)" in bare
    assert "function this.onMenuDialogClosed(_)" in bare
    assert "function this.onMenuDialogActivated(e)" in bare
    assert "e.element:registerAfter(tes3.uiEvent.destroy, this.onMenuDialogClosed)" in bare
    assert "[tes3.event.loaded] = this.stopDialogueParticles" in bare
    assert "[tes3.event.cellChanged] = this.stopDialogueParticles" in bare
    assert '[tes3.event.uiActivated] = { this.onMenuDialogActivated, { filter = "MenuDialog" } }' in bare
    assert "tes3.event.uiUnactivated" not in bare          # MWSE has no such event (the first KB53 crashed on it)
    assert "if sceneNode ~= entry.sceneNode then" in bare
    assert "this.particleResolver.resolve(sceneNode)" in bare
    assert "entry.reference.sceneNode then" not in bare   # the unsafe cached-pointer path is gone
    assert bare.count("function this.stopDialogueParticles()") == 1
    assert "--[[localpatch" in bare and "KB53" in bare
    if eol == "\r\n":
        assert "\n" not in text.replace("\r\n", "")
    elif eol == "\n":
        assert "\r\n" not in text


def test_KB53_second_run_changes_nothing(tmp_path):
    first = kb53_text(tmp_path)
    again = run_luafix(tmp_path / "again", first)
    assert again["patch"] is None or "KB53" not in (again["patch"]["rules"] or [])
    assert first.count("function this.stopDialogueParticles()") == 1
    assert first.count("function this.liveSceneNode") == 1


@pytest.mark.parametrize("anchor", [
    "        lifetime = {\n            [events.dialogueStarted] = this.onDialogueStarted,\n            [events.dialogueEnded]   = this.onDialogueEnded,\n        },\n",
    "function this.onRender()\n    if this.dialogueState.paused then\n        return\n    end\n",
    "function this.addEntry(reference)\n    local controllers = this.particleResolver.resolve(reference.sceneNode --[[@as niNode]])\n",
])
def test_KB53_skips_whole_when_an_anchor_is_missing(tmp_path, anchor):
    """A version of the file that moved one anchor gets none of the parts."""
    text = fixture_text().replace("\r\n", "\n")
    assert anchor in text
    changed = text.replace(anchor, anchor.replace("onRender", "onDraw").replace(
        "dialogueEnded", "dialogueFinished").replace("addEntry", "addParticleEntry"), 1)
    ent = run_luafix(tmp_path, changed)
    patched = (ent["patch"] or {}).get("text") or ""
    assert "stopDialogueParticles" not in patched
    assert "KB53" not in ((ent["patch"] or {}).get("rules") or [])


def test_KB53_is_not_applied_to_other_files(tmp_path):
    ent = run_luafix(tmp_path, fixture_text(), name="other.lua")
    assert ent["patch"] is None or "KB53" not in (ent["patch"]["rules"] or [])


def test_KB53_does_not_edit_particle_animator():
    """The crash site in particleAnimator.lua:12 must not grow a liveness check on cached Ni pointers."""
    anim_parts = [k for k in lf.KNOWN_BUGS if k[0] == "KB53" and "particleanimator" in k[2]]
    assert anim_parts == []


# ---------------------------------------------------------------------------------------------- behaviour
LUA_HARNESS = r'''
local src, name, events_src, ui_events_src = ...
local registered = {}   -- ev -> {{fn = fn, filter = filter}, ...} in order, unique
local register_calls, unregister_calls = 0, 0
local resolve_calls, update_calls = 0, 0
local updates = {}
local resolve_nodes = {}

local function key(ev, fn)
    return tostring(ev) .. ":" .. tostring(fn)
end

local function filter_of(opts)
    return opts and opts.filter or nil
end

event = {
    isRegistered = function(ev, fn, opts)
        local list = registered[ev] or {}
        for i = 1, #list do
            if list[i].fn == fn and list[i].filter == filter_of(opts) then return true end
        end
        return false
    end,
    register = function(ev, fn, opts)
        assert(type(ev) == "string", "event.register: event id is not a string")
        assert(type(fn) == "function", "event.register: callback is not a function")
        register_calls = register_calls + 1
        registered[ev] = registered[ev] or {}
        for i = 1, #registered[ev] do
            if registered[ev][i].fn == fn and registered[ev][i].filter == filter_of(opts) then return end
        end
        registered[ev][#registered[ev] + 1] = { fn = fn, filter = filter_of(opts) }
    end,
    unregister = function(ev, fn, opts)
        unregister_calls = unregister_calls + 1
        local list = registered[ev]
        if not list then return end
        for i = #list, 1, -1 do
            if list[i].fn == fn and list[i].filter == filter_of(opts) then table.remove(list, i) end
        end
    end,
}

-- eventRegistrar as Animated Dialogue 2.4.0 ships it: a bare function, a { handler, options } pair, or a list of
-- pairs, each registered once (isRegistered-guarded)
local function normalize(entry)
    if type(entry) ~= "table" then return { entry } end
    if type(entry[1]) == "table" then return entry end
    return { entry }
end
local function resolve(entry)
    if type(entry) == "function" then return entry, nil end
    if type(entry) == "table" then
        return type(entry[1]) == "function" and entry[1] or nil, type(entry[2]) == "table" and entry[2] or nil
    end
    error("eventRegistrar: invalid entry type " .. type(entry))
end
local eventRegistrar = {
    register = function(handlers)
        for ev, entry in pairs(handlers) do
            for _, sub in ipairs(normalize(entry)) do
                local fn, opts = resolve(sub)
                if fn and not event.isRegistered(ev, fn, opts) then
                    event.register(ev, fn, opts)
                end
            end
        end
    end,
    unregister = function(handlers)
        for ev, entry in pairs(handlers) do
            for _, sub in ipairs(normalize(entry)) do
                local fn, opts = resolve(sub)
                if fn and event.isRegistered(ev, fn, opts) then
                    event.unregister(ev, fn, opts)
                end
            end
        end
    end,
}

tes3 = {
    event = assert(loadstring(events_src, "tes3/event.lua"))(),
    uiEvent = assert(loadstring(ui_events_src, "tes3/uiEvent.lua"))(),
    worldController = { deltaTime = 0.016 },
}

local function make_node(id, controllers)
    return { id = id, controllers = controllers or { { id = "c-" .. id } } }
end

local particleResolver = {
    resolve = function(node)
        resolve_calls = resolve_calls + 1
        resolve_nodes[#resolve_nodes + 1] = node
        return node and (node.controllers or {}) or {}
    end,
}

local particleAnimator = {
    update = function(controllers, delta)
        update_calls = update_calls + 1
        for i = 1, #(controllers or {}) do
            local c = controllers[i]
            if c and c.stale then
                error("AV: stale Ni controller")
            end
        end
        updates[#updates + 1] = { controllers = controllers, delta = delta }
    end,
}

local services = {
    eventRegistrar = eventRegistrar,
    settings = {
        particlesEnabled = true,
        effectsMode = "actor",
        effectsCellDistance = 4096,
    },
    particleResolver = particleResolver,
    particleAnimator = particleAnimator,
    constants = {
        events = {
            dialogueStarted = "tauer.animatedDialogue.dialogueStarted",
            dialogueEnded = "tauer.animatedDialogue.dialogueEnded",
        },
        effectModes = {
            actor = "actor",
            currentCell = "currentCell",
            activeCells = "activeCells",
        },
    },
}

local chunk = assert(loadstring(src, name))
local this = chunk()
assert(this.initialize(services))

local function fire(ev, e)
    e = e or {}
    local list = {}
    for i, x in ipairs(registered[ev] or {}) do list[i] = x end
    for _, x in ipairs(list) do
        if x.filter == nil or (e.element and e.element.name == x.filter) then
            x.fn(e)
        end
    end
end

local function nreg(ev)
    return registered[ev] and #registered[ev] or 0
end

local api = {}
function api.make_ref(id, kind)
    -- kind is a string flag: nil/live, "deleted", "disabled", "no_node", "raise".
    -- Do not pass a Python dict: lupa raises KeyError on a missing key instead of nil.
    id = id or "n1"
    kind = kind or "live"
    if kind == "raise" then
        return setmetatable({}, {
            __index = function()
                error("sol: received nil for 'self' argument")
            end,
        }), nil
    end
    local node = make_node(id)
    local ref = {
        deleted = (kind == "deleted"),
        disabled = (kind == "disabled"),
        sceneNode = (kind ~= "no_node") and node or nil,
    }
    return ref, ref.sceneNode
end
function api.replace_node(ref, id)
    local node = make_node(id)
    ref.sceneNode = node
    return node
end
function api.start(ref, paused)
    this.onDialogueStarted({ dialogueState = { actor = ref, paused = paused and true or false } })
end
function api.stop()
    this.onDialogueEnded()
end
function api.render()
    fire("render", {})
end
function api.fire(ev, e)
    fire(ev, e)
end
function api.nreg(ev)
    return nreg(ev)
end
function api.in_dialogue()
    return this.dialogueState ~= nil
end
function api.n_entries()
    return #(this.entries or {})
end
function api.resolve_calls()
    return resolve_calls
end
function api.update_calls()
    return update_calls
end
function api.register_calls()
    return register_calls
end
function api.unregister_calls()
    return unregister_calls
end
function api.last_controllers()
    local u = updates[#updates]
    return u and u.controllers or nil
end
function api.invalidate(e)
    this.onReferenceInvalidated(e)
end
function api.set_enabled(v)
    services.settings.particlesEnabled = v
end
function api.this()
    return this
end
function api.make_menu(menu_name)
    local el = { name = menu_name, after = {} }
    function el:registerAfter(ev, fn)
        assert(type(ev) == "string", "registerAfter: uiEvent id is not a string")
        assert(type(fn) == "function", "registerAfter: callback is not a function")
        self.after[ev] = self.after[ev] or {}
        self.after[ev][#self.after[ev] + 1] = fn
    end
    return el
end
function api.open_menu(el, newly)
    fire(tes3.event.uiActivated, { element = el, newlyCreated = newly and true or false })
end
function api.destroy_menu(el)
    for _, fn in ipairs(el.after[tes3.uiEvent.destroy] or {}) do
        fn({ source = el })
    end
end
function api.n_after(el, ev)
    return #(el.after[ev] or {})
end
return api
'''


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def harness(text, name="particleController"):
    rt = _lj.LuaRuntime(unpack_returned_tuples=True)
    return rt.eval("function(...) " + LUA_HARNESS + " end")(text, name, _read(EVENTS_LUA), _read(UI_EVENTS_LUA))


def earlier_kb53_text(text):
    """What the first KB53 wrote (still on disk where luafix ran before): today's output with the MenuDialog part
    put back the way it was."""
    eol = "\r\n" if "\r\n" in text else "\n"
    for _r, _pl, _path, old, new, _w in lf.KNOWN_BUG_UPGRADES:
        if _r == "KB53":
            assert text.count(new.replace("\n", eol)) == 1
            text = text.replace(new.replace("\n", eol), old.replace("\n", eol))
    return text


@need_lua
def test_patched_and_unpatched_lua_parse_with_luajit(tmp_path):
    rt = _lj.LuaRuntime(unpack_returned_tuples=True)
    def parses(src, name):
        ok, err = rt.eval("function(s, n) local fn, e = loadstring(s, n); return fn ~= nil, e end")(
            src.replace("\r\n", "\n"), name)
        assert ok, err
    parses(fixture_text(), "raw")
    parses(kb53_text(tmp_path), "patched")


@need_lua
def test_without_KB53_render_stays_registered_after_a_load_and_updates_stale_controllers(tmp_path):
    """The bug itself: a load mid-dialogue never unregisters render, and a new sceneNode is ignored."""
    h = harness(fixture_text().replace("\r\n", "\n"))
    ref, node = h.make_ref("n1")
    h.start(ref)
    assert h.nreg("render") == 1
    stale = h.last_controllers()  # none yet until render
    h.render()
    first = h.last_controllers()
    assert first is not None
    # scene graph rebuilt; cached controllers marked stale (Lua 1-based)
    i = 1
    while first[i] is not None:
        first[i].stale = True
        i += 1
    ref.sceneNode = h.replace_node(ref, "n2")
    # unpatched code still hands the stale controllers to update -> AV
    with pytest.raises(Exception) as ev:
        h.render()
    assert "stale Ni controller" in str(ev.value)
    # and a load leaves the handler registered
    h.fire("loaded", {})
    assert h.nreg("render") == 1
    assert h.in_dialogue()


@need_lua
def test_with_KB53_render_is_only_registered_during_dialogue(tmp_path):
    h = harness(kb53_text(tmp_path).replace("\r\n", "\n"))
    assert h.nreg("render") == 0
    ref, _node = h.make_ref("n1")
    h.start(ref)
    assert h.nreg("render") == 1
    assert h.in_dialogue() and h.n_entries() == 1
    # starting again is idempotent: still one render handler
    h.start(ref)
    assert h.nreg("render") == 1
    h.render()
    h.render()
    assert h.update_calls() == 2
    h.stop()
    assert h.nreg("render") == 0
    assert not h.in_dialogue() and h.n_entries() == 0
    before = h.update_calls()
    h.render()
    assert h.update_calls() == before    # handler is not registered


@need_lua
def test_with_KB53_cleanup_events_unregister_render(tmp_path):
    h = harness(kb53_text(tmp_path).replace("\r\n", "\n"))
    ref, _ = h.make_ref()

    def active():
        h.start(ref)
        assert h.nreg("render") == 1

    active()
    h.fire("loaded", {})
    assert h.nreg("render") == 0 and not h.in_dialogue()

    active()
    h.fire("cellChanged", {})
    assert h.nreg("render") == 0 and not h.in_dialogue()

    active()
    menu = h.make_menu("MenuDialog")
    h.open_menu(menu, True)
    assert h.n_after(menu, "destroy") == 1
    assert h.nreg("render") == 1 and h.in_dialogue()       # opening the menu stops nothing
    h.destroy_menu(menu)
    assert h.nreg("render") == 0 and not h.in_dialogue()

    active()
    other = h.make_menu("MenuOptions")                      # the uiActivated filter keeps other menus out
    h.open_menu(other, True)
    assert h.n_after(other, "destroy") == 0
    assert h.nreg("render") == 1 and h.in_dialogue()

    shown = h.make_menu("MenuDialog")                       # shown again, not re-created: one destroy handler
    h.open_menu(shown, True)
    h.open_menu(shown, False)
    assert h.n_after(shown, "destroy") == 1
    h.stop()


@need_lua
def test_with_KB53_re_resolves_only_when_sceneNode_identity_changes(tmp_path):
    h = harness(kb53_text(tmp_path).replace("\r\n", "\n"))
    ref, node1 = h.make_ref("n1")
    h.start(ref)
    assert h.resolve_calls() == 1
    for _ in range(10):
        h.render()
    assert h.resolve_calls() == 1          # same sceneNode: no full walk
    assert h.update_calls() == 10
    node2 = h.replace_node(ref, "n2")
    ref.sceneNode = node2
    h.render()
    assert h.resolve_calls() == 2
    assert h.last_controllers()[1].id == "c-n2"
    # the old controllers were not passed through
    assert h.update_calls() == 11


@need_lua
def test_with_KB53_stale_entries_are_dropped_and_empty_list_unregisters(tmp_path):
    h = harness(kb53_text(tmp_path).replace("\r\n", "\n"))
    ref, _ = h.make_ref()
    h.start(ref)
    assert h.nreg("render") == 1
    ref.deleted = True
    h.render()
    assert h.n_entries() == 0 and h.nreg("render") == 0 and not h.in_dialogue()

    ref2, _ = h.make_ref("alive")
    h.start(ref2)
    assert h.nreg("render") == 1
    ref2.disabled = True
    h.render()
    assert h.n_entries() == 0 and h.nreg("render") == 0

    ref3, _ = h.make_ref("gone")
    h.start(ref3)
    ref3.sceneNode = None
    h.render()
    assert h.n_entries() == 0 and h.nreg("render") == 0

    bad, _ = h.make_ref("bad", "raise")
    # a start that cannot read the reference adds no entries and does not register render
    h.start(bad)
    assert h.n_entries() == 0 and h.nreg("render") == 0


@need_lua
def test_with_KB53_reference_invalidated_unregisters_when_list_is_empty(tmp_path):
    h = harness(kb53_text(tmp_path).replace("\r\n", "\n"))
    ref, _ = h.make_ref()
    h.start(ref)
    h.invalidate({"reference": ref})
    assert h.n_entries() == 0 and h.nreg("render") == 0 and not h.in_dialogue()


@need_lua
def test_with_KB53_lifetime_handlers_are_registered_at_init(tmp_path):
    h = harness(kb53_text(tmp_path).replace("\r\n", "\n"))
    assert h.nreg("tauer.animatedDialogue.dialogueStarted") == 1
    assert h.nreg("tauer.animatedDialogue.dialogueEnded") == 1
    assert h.nreg("loaded") == 1
    assert h.nreg("cellChanged") == 1
    assert h.nreg("uiActivated") == 1
    assert h.nreg("uiUnactivated") == 0
    assert h.nreg("render") == 0


# ---------------------------------------------------------------------------------------------- the earlier KB53
@need_lua
def test_earlier_KB53_output_fails_to_initialize_with_the_real_MWSE_event_names(tmp_path):
    """The bug in MWSE.log 10:49:43: tes3.event.uiUnactivated is nil, so the lifetime table has a nil key."""
    earlier = earlier_kb53_text(kb53_text(tmp_path).replace("\r\n", "\n"))
    assert "[tes3.event.uiUnactivated] = this.onMenuDialogClosed" in earlier
    with pytest.raises(Exception) as ev:
        harness(earlier)
    assert "table index is nil" in str(ev.value)


@pytest.mark.parametrize("eol", ["\n", "\r\n"])
def test_luafix_replaces_the_earlier_KB53_output_on_an_already_patched_file(tmp_path, eol):
    """luafix patches in place, so the deployed file holds the earlier KB53 output under its localpatch header.
    A run turns it into exactly what a fresh run makes from the shipped 2.4.0 file, and a second run does nothing."""
    fresh = kb53_text(tmp_path / "fresh", eol)
    earlier = earlier_kb53_text(fresh)
    assert earlier.startswith("--[[localpatch ") and earlier != fresh
    ent = run_luafix(tmp_path / "deployed", earlier)
    assert ent["patch"] and ent["patch"]["ok"], ent.get("patch")
    assert ent["patch"]["rules"] == ["KB53"]
    assert ent["patch"]["text"] == fresh
    again = run_luafix(tmp_path / "again", ent["patch"]["text"])
    assert again["patch"] is None or "KB53" not in (again["patch"]["rules"] or [])


def test_the_earlier_KB53_is_left_alone_when_only_part_of_it_is_there(tmp_path):
    earlier = earlier_kb53_text(kb53_text(tmp_path / "fresh").replace("\r\n", "\n"))
    half = earlier.replace("[tes3.event.uiUnactivated] = this.onMenuDialogClosed,", "", 1)
    ent = run_luafix(tmp_path / "half", half)
    assert ent["patch"] is None or "KB53" not in (ent["patch"]["rules"] or [])


def test_the_earlier_KB53_upgrade_is_one_rule_for_this_file_only():
    ups = [u for u in lf.KNOWN_BUG_UPGRADES if u[0] == "KB53"]
    assert len(ups) == 2 and all(u[2] == REL and u[1] == "Animated Dialogue" for u in ups)
    for _r, _pl, _path, old, new, _w in ups:
        assert old and old != new and old not in new
