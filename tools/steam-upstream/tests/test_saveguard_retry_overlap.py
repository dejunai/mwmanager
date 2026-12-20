"""mwsaveguard (0.100.3 release audit A3-A5): an unrelated deferred autosave does not end the retry of a blocked
manual save, two saves in one frame each keep their own watch, and a deferred save waits out a new settling
window and is kept when the game refuses it."""
from test_saveguard_travel_autosave import run

DRIVER = r"""
timers = {}
timer.start = function(p) local t = { cb = p.callback, duration = p.duration, cancel = function(self) self.dead = true end }
  timers[#timers + 1] = t; return t end
function fireTimers()
  local list = timers; timers = {}
  for _, t in ipairs(list) do if not t.dead then t.cb() end end
end
saves = {}
refuse = false
tes3.mobilePlayer = { isDead = false, health = { current = 10 } }
tes3.saveGame = function(p)
  if refuse then return false end
  if fireSave({ filename = p.file, name = p.name }) == false then return true end
  saves[#saves + 1] = p.file
  for _, h in ipairs(handlers["saved"] or {}) do h.fn({ filename = p.file, name = p.name }) end
  return true
end
event.register("save", function(e) if e.filename == "quiksave" then return false end end, { priority = 0 })
"""


def test_a_deferred_autosave_does_not_end_a_manual_retry(tmp_path):
    out = run(tmp_path, DRIVER + r"""
fireSave({ filename = "quiksave", name = "Quick" })
flushFrames()                              -- swallowed: the retry starts
fireTimers(); flushFrames()                -- try 1, held back again
tes3.dataHandler.nonDynamicData.isSavingOrLoading = true
fireSave({ filename = "autosave", name = "Auto" })      -- deferred
tes3.dataHandler.nonDynamicData.isSavingOrLoading = false
fireTimers(); flushFrames()                -- the deferred autosave goes through, and the retry ticks again
for _, b in ipairs(boxes) do assert(b ~= "mwsaveguard: saved.", "the autosave was taken for the retry") end
local armed = false
for _, t in ipairs(timers) do if not t.dead then armed = true end end
assert(armed, "the manual save is still being retried")
""")
    assert "Asking again for save 'quiksave' (try 2)" in out


def test_two_saves_in_one_frame_keep_their_own_watch(tmp_path):
    out = run(tmp_path, DRIVER + r"""
fireSave({ filename = "quiksave", name = "Quick" })     -- swallowed
fireSave({ filename = "autosave", name = "Auto" })      -- goes through in the same frame
flushFrames()
""")
    assert "ERROR: save 'quiksave' was blocked by another mod" in out
    assert "another mod is holding saves back" in out


def test_a_deferred_save_waits_for_a_new_settling_window_and_survives_a_refusal(tmp_path):
    out = run(tmp_path, DRIVER + r"""
local config = mwse.loadConfig("x", {})
tes3.dataHandler.nonDynamicData.isSavingOrLoading = true
fireSave({ filename = "save1", name = "One" })
tes3.dataHandler.nonDynamicData.isSavingOrLoading = false
refuse = true
fireTimers()                               -- the game says no before any save event: kept and tried again
assert(#timers == 1, "rearmed after a refusal")
refuse = false
fireTimers()
assert(saves[1] == "save1", "saved on the next try")
""")
    assert "refused deferred save 'save1'" in out


def test_a_cell_change_after_the_request_holds_the_deferred_save_back(tmp_path, monkeypatch):
    import test_saveguard_travel_autosave as T
    monkeypatch.setattr(T, "STUBS", T.STUBS.replace("c.settleWindow = 0", "c.settleWindow = 5")
                        .replace("local function stub()", "clockNow = 0\nos.clock = function() return clockNow end\n"
                                 "local function stub()"))
    T.run(tmp_path, DRIVER + r"""
clockNow = 100
tes3.dataHandler.nonDynamicData.isSavingOrLoading = true
clockNow = 101
fireSave({ filename = "save1", name = "One" })
tes3.dataHandler.nonDynamicData.isSavingOrLoading = false
clockNow = 104.9
for _, h in ipairs(handlers["cellChanged"] or {}) do h.fn({}) end
clockNow = 105
fireTimers()
assert(saves[1] == nil and #timers == 1, "a cell change 0.1 s ago: rearmed, not saved")
""")
