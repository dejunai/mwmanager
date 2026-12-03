"""mwexitguard / exit.lua: Exit Guard ends Morrowind with TerminateProcess, so no DLL's shutdown code runs.

ExitProcess ran MGE XE's d3d8.dll atexit list, whose static std::thread destructor calls std::terminate; ucrtbase then
fails fast with 0xc0000409 (FAST_FAIL_FATAL_APP_EXIT). Every Exit Guard exit on 2026-11-28/29 crashed that way. These
tests run exit.lua against a stand-in ffi that records the calls and yields out instead of ending the test."""
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUAJIT = os.environ.get("MWMANAGER_LUAJIT", os.path.join(ROOT, "tools", "luajit", "luajit.exe"))
SUITE = os.path.join(ROOT, "lua tools", "MWSE", "mods", "mwsuite")
GUARD = os.path.join(SUITE, "mwexitguard")
needs_luajit = pytest.mark.skipif(not os.path.isfile(LUAJIT), reason="LuaJIT not available")

BOOT = r"""
calls, logs, suiteLogs, cdefs = {}, {}, {}, {}
terminateWorks = true
local function rec(name) calls[#calls + 1] = name end
local C = {
  GetCurrentProcess = function() rec("GetCurrentProcess") return -1 end,
  TerminateProcess = function(h, code)
    rec("TerminateProcess") assert(h == -1 and code == 0, "must end our own process with code 0")
    if terminateWorks then coroutine.yield("process ended") end
    return 0
  end,
  ExitProcess = function(code) rec("ExitProcess") assert(code == 0) coroutine.yield("process ended") end,
}
package.loaded.ffi = {
  cdef = function(s) cdefs[#cdefs + 1] = s end,
  C = C,
  load = function(name)
    if name == "missingcrt" then error("not loaded") end
    return { _flushall = function() rec("flush:" .. name) return 0 end }
  end,
}
mwse = {
  log = function(fmt, ...) logs[#logs + 1] = string.format(fmt, ...) end,
  Logger = { new = function(opts)
    assert(opts.outputFile == "mwsuite.log")
    return { outputFile = true, info = function(_, fmt, ...)
      suiteLogs[#suiteLogs + 1] = string.format(fmt, ...)
      rec("suite log")
    end }
  end },
}
function logged(text) for _, l in ipairs(logs) do if l:find(text, 1, true) then return true end end return false end
function index(name) for i, c in ipairs(calls) do if c == name then return i end end end
package.loaded["mwexitguard.config"] = @@CONFIG@@
ex = assert(loadfile([[@@GUARD@@/exit.lua]]))()
-- the fake TerminateProcess / ExitProcess end the "process" by yielding out of now(), which must never return
function quit(reason)
  local co = coroutine.create(ex.now)
  local ok, why = coroutine.resume(co, reason)
  assert(ok and why == "process ended" and coroutine.status(co) == "suspended", "now() must not return: " .. tostring(why))
end
"""


def run(script, config="{ enabled = true, logToMWSE = true }"):
    script = BOOT.replace("@@CONFIG@@", config).replace("@@GUARD@@", GUARD.replace("\\", "/")) + script
    out = subprocess.run([LUAJIT, "-"], input=script, capture_output=True, text=True, cwd=ROOT)
    assert out.returncode == 0 and out.stdout.strip().endswith("ok"), out.stdout + out.stderr


@needs_luajit
def test_exit_uses_terminate_process_and_never_exit_process():
    run(r"""
quit("Exit Guard")
assert(index("TerminateProcess"), "TerminateProcess must be called")
assert(not index("ExitProcess"), "ExitProcess runs DLL teardown, which crashes in d3d8.dll")
assert(#logs == 0 and #suiteLogs == 1)
assert(suiteLogs[1]:find("TerminateProcess") and suiteLogs[1]:find("Exit Guard"))
print("ok")
""")


@needs_luajit
def test_streams_are_flushed_and_the_log_line_written_before_terminating():
    run(r"""
quit("qqq")
local t = index("TerminateProcess")
assert(index("flush:ucrtbase") and index("flush:ucrtbase") < t, "ucrt streams must be flushed first")
assert(index("flush:msvcrt") and index("flush:msvcrt") < t, "msvcrt streams must be flushed first")
assert(#logs == 0 and #suiteLogs == 1 and suiteLogs[1]:find("qqq", 1, true))
assert(index("suite log") < t, "the notice is written before termination")
print("ok")
""")


@needs_luajit
def test_falls_back_to_exit_process_if_terminate_process_returns():
    run(r"""
terminateWorks = false
quit("Exit Guard")
assert(index("TerminateProcess") < index("ExitProcess"))
assert(logged("falling back to ExitProcess"))
print("ok")
""")


@needs_luajit
def test_switch_off_restores_exit_process():
    run(r"""
quit("Exit Guard")
assert(not index("TerminateProcess") and index("ExitProcess"))
assert(#logs == 0 and suiteLogs[1]:find("via ExitProcess(0)", 1, true))
print("ok")
""", config="{ enabled = true, skipDllTeardown = false }")


@needs_luajit
def test_log_file_failure_cannot_send_a_quit_notice_to_mwse_log():
    run(r"""
mwse.Logger.new = function()
  return { info = function(_, fmt, ...) mwse.log(fmt, ...) end }
end
quit("Exit Guard")
assert(#logs == 0 and #suiteLogs == 0 and index("TerminateProcess"))
print("ok")
""")


@needs_luajit
def test_a_missing_runtime_does_not_stop_the_exit():
    run(r"""
ex.CRT_LIBRARIES = { "missingcrt", "ucrtbase" }
assert(ex.flush() == 1)
quit("Exit Guard")
assert(index("TerminateProcess"))
print("ok")
""")


@needs_luajit
def test_logging_off_writes_nothing():
    run(r"""
quit("Exit Guard")
assert(#logs == 0 and #suiteLogs == 0 and index("TerminateProcess"))
print("ok")
""", config="{ enabled = true, logToMWSE = false }")


def _read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as f:
        return f.read()


def test_main_exits_only_through_exit_lua():
    main = _read(GUARD, "main.lua")
    assert 'require("mwexitguard.exit")' in main and "ExitProcess(0)" not in main.split("]]--", 1)[1]


def test_skip_teardown_defaults_on_and_has_an_mcm_switch():
    assert "skipDllTeardown = true" in _read(GUARD, "config.lua")
    assert 'id = "skipDllTeardown"' in _read(GUARD, "mcm.lua")
