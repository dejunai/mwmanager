"""mwdialog_logcapture.py - mwdialog_check --play --capture-logs.

When Morrowind closes, archives the game's logs to conflict-tools\\reports\\log-captures\\<stamp>[-crash]\\,
so the next launch does not overwrite them. --play starts a hidden watcher (this file with
--watch) right after the game; the watcher only waits for the game to exit, it never touches it.

Copied: MWSE.log, Data Files\\MWSE\\logs\\, Warnings.txt, the MGE XE / mgeHost64 / d3d / MSOC logs, Morrowind.ini, and
the Windows "Application Error" events for the game (windows-events.txt). Logs only, and every file is
scrubbed as it is written, the same scrub as --pack-report (game folder, Vortex staging and downloads folders,
user folder and name, PC name, account SID). A capture is marked -crash when the exit code isn't 0, MWSE.log says
"Morrowind has crashed!", or Windows logged an Application Error for the game. The newest KEEP captures are kept;
pruning deletes only folders named like its own captures. watcher.log is cut back to its newest lines past
WATCHER_LOG_MAX bytes. Stdlib only, Python 3.9+.
"""
import argparse
import datetime
import fnmatch
import json
import os
import re
import shutil
import subprocess
import sys
import time

import mwdialog_paths as MP
import mwdialog_report as MR

CRASH_TEXT = "Morrowind has crashed!"
ROOT_LOGS = ("MWSE.log", "Warnings.txt", "mgeXE.log", "mgeHost64.log", "*_d3d*.log", "*_dxgi.log", "MSOC*.log",
             "MSOC*.txt", "Morrowind.ini")
KEEP = 20
STAMP_RE = re.compile(r"^\d{8}-\d{6}(-\d+)?(-crash)?$")     # only folders named like this are ever pruned
WATCHER_LOG_MAX = 256 * 1024                                # watcher.log past this: cut back to its newest half
FIRST_EXIT_DIR = "first-exit"                             # MWSE.log as a quick first exit left it (see watch)
JOURNAL_NAME = "vortex_tidy_journal.jsonl"                # vortex_tidy's journal: the staging folders it worked on


def prune_watcher_log(path, max_bytes=WATCHER_LOG_MAX):
    """Cut watcher.log back to its newest lines (about half of max_bytes) once it is bigger than max_bytes."""
    try:
        if os.path.getsize(path) <= max_bytes:
            return False
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return False
    tail = data[-(max_bytes // 2):]
    cut = tail.find(b"\n")
    tail = tail[cut + 1:] if cut >= 0 else tail
    try:
        tmp = path + ".tmp"
        with open(tmp, "wb") as f:
            f.write(tail)
        os.replace(tmp, path)
    except OSError:
        return False
    return True


def log_line(out, msg):
    """The hidden watcher has no console: its lines go to <out>\\watcher.log (kept under WATCHER_LOG_MAX)."""
    try:
        os.makedirs(out, exist_ok=True)
        path = os.path.join(out, "watcher.log")
        prune_watcher_log(path)
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"[{datetime.datetime.now():%Y-%m-%d %H:%M:%S}] {msg}\n")
    except OSError:
        pass


def _unique(paths):
    out = []
    for p in paths:
        if p and os.path.normcase(os.path.abspath(p)) not in [os.path.normcase(q) for q in out]:
            out.append(os.path.abspath(p))
    return out


def journal_stagings(game):
    """The staging folders vortex_tidy's journal names (what --pack-report adds to its scrub). Read only."""
    names = [os.path.join(game, JOURNAL_NAME)]
    if os.path.normcase(os.path.abspath(game)) == os.path.normcase(os.path.dirname(MP.TOOL_DIR)):
        names.insert(0, os.path.join(MP.GENERATED_DIR, JOURNAL_NAME))     # installed in the game (state_path)
    out = []
    for path in names:
        try:
            with open(path, encoding="utf-8") as f:
                lines = f.read().splitlines()
        except OSError:
            continue
        for line in lines:
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            st = rec.get("staging") if isinstance(rec, dict) and "run" in rec else None
            if isinstance(st, str) and st and os.path.isdir(st) and st not in out:
                out.append(st)
        break
    return out


def scrub_paths(game, staging=(), downloads=()):
    """(staging folders, downloads folders) to scrub, as --pack-report finds them (vortex_tidy.pack_report_main):
    the ones given (--play passes its --vortex-dir / --vortex-downloads), Vortex's own settings, and the staging
    folders vortex_tidy's journal names. Nothing found: empty lists."""
    st = list(staging or ())
    try:
        st.append(MP.resolve_staging(required=False))
    except (OSError, MP.VortexPathError):
        pass
    st += journal_stagings(game)
    dl = list(downloads or ())
    try:
        dl.append(MP.resolve_downloads(required=False))
    except (OSError, MP.VortexPathError):
        pass
    return _unique(st), _unique(dl)


def snapshot_logs(game):
    """[(name, bytes)] of the logs a relaunch rewrites at once (MWSE.log), read at a quick first exit."""
    try:
        with open(os.path.join(game, "MWSE.log"), "rb") as f:
            return [("MWSE.log", f.read())]
    except OSError:
        return []


def mwse_log_crashed(game):
    try:
        with open(os.path.join(game, "MWSE.log"), "rb") as f:
            return CRASH_TEXT.encode() in f.read()
    except OSError:
        return False


def app_error_events(process, since):
    """Windows Application Error / WER events naming the game since `since` (a time.time()), as text blocks."""
    if os.name != "nt" or not since:
        return []
    ms = int((time.time() - since) * 1000) + 120_000
    q = ("*[System[(Provider[@Name='Application Error'] or Provider[@Name='Windows Error Reporting'] or "
         f"Provider[@Name='Application Hang']) and TimeCreated[timediff(@SystemTime) <= {ms}]]]")
    try:
        r = subprocess.run(["wevtutil", "qe", "Application", "/q:" + q, "/f:text", "/rd:true", "/c:40"],
                           capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return []
    text = r.stdout.decode("mbcs", "replace")
    return [b.strip() for b in re.split(r"(?m)^Event\[\d+\]:?\s*$", text) if process.lower() in b.lower()]


def unique_dir(out, stamp, crash):
    tag = "-crash" if crash else ""
    d, i = os.path.join(out, stamp + tag), 1
    while os.path.exists(d):
        i += 1
        d = os.path.join(out, f"{stamp}-{i}{tag}")
    return d


def _put(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)


def capture(game, out, exit_code=None, started=None, process="Morrowind.exe", events=True, keep=KEEP, who=None,
            staging=None, downloads=None, earlier=None):
    """Copy the logs into a new capture folder, scrubbed by --pack-report's Scrubber, then prune. Returns the
    folder. who: (profiles, user names, PC names) in place of mwdialog_report.identity(), for tests. staging,
    downloads: the folders to scrub as <STAGING> / <DOWNLOADS>; None: found as --pack-report finds them
    (scrub_paths). earlier: snapshot_logs() of a first process that exited quickly before the one waited on; a log
    that differs from the file now is kept under first-exit\\."""
    profiles, names, computers = who or MR.identity()
    if staging is None or downloads is None:
        found_st, found_dl = scrub_paths(game)
        staging = found_st if staging is None else staging
        downloads = found_dl if downloads is None else downloads
    sc = MR.Scrubber(game, staging=staging, downloads=downloads, profiles=profiles, names=names, computers=computers)
    reasons = []
    if exit_code not in (0, None):
        reasons.append("exit code 0x%08X" % (exit_code & 0xFFFFFFFF))
    if mwse_log_crashed(game):
        reasons.append(f'MWSE.log says "{CRASH_TEXT}"')
    if any(CRASH_TEXT.encode() in data for _n, data in earlier or []):
        reasons.append(f'the first exit\'s MWSE.log says "{CRASH_TEXT}"')
    ev = app_error_events(process, started) if events else []
    if any("Application Error" in e for e in ev):
        reasons.append(f"Windows logged an Application Error for {process}")
    dest = unique_dir(out, datetime.datetime.now().strftime("%Y%m%d-%H%M%S"), bool(reasons))
    os.makedirs(dest)
    srcs = []
    try:
        srcs = [(n, os.path.join(game, n)) for n in sorted(os.listdir(game))
                if any(fnmatch.fnmatch(n.lower(), p.lower()) for p in ROOT_LOGS)]
    except OSError:
        pass
    logs = os.path.join(game, "Data Files", "MWSE", "logs")
    for root, _dirs, files in os.walk(logs):
        srcs += [(os.path.join("logs", os.path.relpath(os.path.join(root, n), logs)), os.path.join(root, n))
                 for n in sorted(files)]
    copied, left_out = [], []
    for rel, src in srcs:
        if not os.path.isfile(src):
            continue
        try:
            with open(src, "rb") as f:
                data = f.read()
        except OSError:
            continue
        if b"\0" in data:                          # binary or UTF-16: can't be scrubbed, so never written
            left_out.append(rel)
            continue
        try:
            _put(os.path.join(dest, rel), sc.scrub_bytes(data)[0])
            shutil.copystat(src, os.path.join(dest, rel))
            copied.append(rel)
        except OSError:
            pass
    for name, data in earlier or []:
        rel = os.path.join(FIRST_EXIT_DIR, name)
        try:
            with open(os.path.join(game, name), "rb") as f:
                if f.read() == data:                 # nothing rewrote it: the copy above is the same log
                    continue
        except OSError:
            pass
        if b"\0" in data:
            left_out.append(rel)
            continue
        try:
            _put(os.path.join(dest, rel), sc.scrub_bytes(data)[0])
            copied.append(rel)
        except OSError:
            pass
    if ev:
        _put(os.path.join(dest, "windows-events.txt"), sc.scrub("\n\n".join(ev) + "\n")[0].encode("utf-8"))
        copied.append("windows-events.txt")
    lines = ["mwdialog_check --play --capture-logs",
             "scrubbed as --pack-report does: game folder, Vortex staging and downloads folders, user folder and name, "
             "PC name, account id (SID)",
             f"game folder:  {game}"]
    if started:
        lines.append(f"game started: {datetime.datetime.fromtimestamp(started):%Y-%m-%d %H:%M:%S}")
    lines += [f"captured:     {datetime.datetime.now():%Y-%m-%d %H:%M:%S}",
              "exit code:    " + ("unknown" if exit_code is None else "%d (0x%08X)" % (exit_code, exit_code & 0xFFFFFFFF)),
              "crash:        " + ("yes: " + "; ".join(reasons) if reasons else "no"),
              "", f"files ({len(copied)}):"] + [f"  {c}" for c in copied]
    if any(c.startswith(FIRST_EXIT_DIR) for c in copied):
        lines += ["", f"{FIRST_EXIT_DIR}\\: the logs as the first {process} left them: it exited cleanly within "
                      f"seconds and another one started, which rewrote them"]
    if left_out:
        lines += ["", "left out (not plain text, so they can't be scrubbed):"] + [f"  {c}" for c in left_out]
    _put(os.path.join(dest, "capture.txt"), sc.scrub("\n".join(lines) + "\n")[0].encode("utf-8"))
    prune(out, keep)
    return dest


def _capture_order(name):
    """Sort key of a capture folder name: its stamp, then its number (-2 before -10; none counts as 1)."""
    m = STAMP_RE.match(name)
    return name[:15], int(m.group(1)[1:]) if m and m.group(1) else 1


def prune(out, keep=KEEP):
    """Keep the newest `keep` captures. Only folders named like a capture (STAMP_RE) are looked at or deleted."""
    try:
        dirs = sorted((d for d in os.listdir(out) if STAMP_RE.match(d) and os.path.isdir(os.path.join(out, d))),
                      key=_capture_order)
    except OSError:
        return []
    gone = dirs[:-keep] if keep > 0 else []
    for d in gone:
        shutil.rmtree(os.path.join(out, d), ignore_errors=True)
    return gone


# ---------------------------------------------------------------- waiting for the game (Windows; never touches it)

SYNCHRONIZE, QUERY_LIMITED = 0x00100000, 0x1000


def _k32():
    import ctypes
    from ctypes import wintypes as w
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = w.HANDLE
    k.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
    k.QueryFullProcessImageNameW.argtypes = [w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)]
    k.WaitForSingleObject.argtypes = [w.HANDLE, w.DWORD]
    k.WaitForSingleObject.restype = w.DWORD
    k.GetExitCodeProcess.argtypes = [w.HANDLE, ctypes.POINTER(w.DWORD)]
    k.CloseHandle.argtypes = [w.HANDLE]
    return k


def _open_game(k, pid, process, game):
    """A wait-only handle to pid when it is `process` of this game folder, else None."""
    import ctypes
    from ctypes import wintypes as w
    h = k.OpenProcess(SYNCHRONIZE | QUERY_LIMITED, False, pid)
    if not h:
        return None
    buf, size = ctypes.create_unicode_buffer(32768), w.DWORD(32768)
    p = buf.value if k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)) else ""
    if os.path.basename(p).lower() == process.lower() and os.path.normcase(os.path.dirname(p)) == os.path.normcase(game):
        return h
    k.CloseHandle(h)
    return None


def _find_game(k, process, game, skip):
    import ctypes
    from ctypes import wintypes as w
    arr, got = (w.DWORD * 8192)(), w.DWORD()
    if not ctypes.WinDLL("psapi").EnumProcesses(arr, ctypes.sizeof(arr), ctypes.byref(got)):
        return None
    for pid in arr[:got.value // ctypes.sizeof(w.DWORD)]:
        if pid and pid not in skip:
            h = _open_game(k, pid, process, game)
            if h:
                return pid, h
    return None


def wait_for_exit(k, h):
    import ctypes
    from ctypes import wintypes as w
    k.WaitForSingleObject(h, 0xFFFFFFFF)
    code = w.DWORD()
    rc = code.value if k.GetExitCodeProcess(h, ctypes.byref(code)) else None
    k.CloseHandle(h)
    return rc


def watch(pid, game, process, out, started=None, staging=(), downloads=()):
    """Wait for the game (pid) to exit, then capture. started: when --play started it (time.time() at the Popen),
    else now. staging, downloads: the folders --play knew of, added to the ones the scrub finds itself."""
    started = started or time.time()
    earlier = None
    k = _k32()
    h = _open_game(k, pid, process, game)
    seen = {pid}
    if h is None:                                  # already gone (an instant crash): its logs are still there
        log_line(out, f"{process} (pid {pid}) had exited before the watcher started; capturing now")
        code = None
    else:
        code = wait_for_exit(k, h)
        # a copy that hands off to another one and exits cleanly within seconds: follow the real run for 30 s
        # (or a quick exit and a relaunch: the first run's MWSE.log is read now, before the next one rewrites it)
        if code == 0 and time.time() - started < 15:
            first = snapshot_logs(game)
            deadline = time.time() + 30
            while time.time() < deadline:
                got = _find_game(k, process, game, seen)
                if got:
                    pid, h = got
                    seen.add(pid)
                    earlier = first
                    code = wait_for_exit(k, h)
                    break
                time.sleep(0.5)
    st, dl = scrub_paths(game, staging, downloads)
    dest = capture(game, out, code, started, process, staging=st, downloads=dl, earlier=earlier)
    log_line(out, f"{process} (pid {pid}) exited, code {code}; logs saved to {dest}")


def start_watcher(game, pid, process="Morrowind.exe", out=None, started=None, staging=(), downloads=()):
    """Start the hidden watcher for the game's pid and return at once. Returns the capture folder. started: the
    time.time() of the game's start (capture.txt's "game started", and the Windows events window). staging,
    downloads: folders --play knows of, scrubbed as --pack-report does (None entries are skipped)."""
    out = out or MP.LOG_CAPTURES_DIR
    kw = {"close_fds": True, "stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if os.name == "nt":
        kw["creationflags"] = 0x00000008 | 0x00000200 | 0x08000000  # DETACHED | NEW_PROCESS_GROUP | NO_WINDOW
    else:
        kw["start_new_session"] = True
    if MP.is_frozen():
        cmd = [MP.cli_executable(), "logcapture", "--watch", str(pid), "--game-dir", game,
               "--process", process, "--out", out]
    else:
        exe = sys.executable
        pyw = os.path.join(os.path.dirname(exe), "pythonw.exe")
        if os.name == "nt" and os.path.isfile(pyw):
            exe = pyw
        cmd = [exe, os.path.abspath(__file__), "--watch", str(pid), "--game-dir", game,
               "--process", process, "--out", out]
    if started:
        cmd += ["--started", repr(float(started))]
    for s in staging or ():
        if s:
            cmd += ["--staging", s]
    for d in downloads or ():
        if d:
            cmd += ["--downloads", d]
    subprocess.Popen(cmd, **kw)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="the --play --capture-logs watcher (started by mwdialog_check)")
    ap.add_argument("--watch", type=int, required=True, metavar="PID", help="the game's process id")
    ap.add_argument("--game-dir", required=True)
    ap.add_argument("--process", default="Morrowind.exe")
    ap.add_argument("--out", default=MP.LOG_CAPTURES_DIR)
    ap.add_argument("--started", type=float, default=None, help=argparse.SUPPRESS)  # internal: when --play started the game
    ap.add_argument("--staging", action="append", default=[], help="a Vortex staging folder to scrub (repeatable)")
    ap.add_argument("--downloads", action="append", default=[], help="a Vortex downloads folder to scrub (repeatable)")
    a = ap.parse_args(argv)
    try:
        watch(a.watch, os.path.abspath(a.game_dir), a.process, a.out, a.started, a.staging, a.downloads)
    except Exception as e:                         # no console to show it: the log says what went wrong
        log_line(a.out, f"error: {e!r}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
