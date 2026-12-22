"""mwdialog_console.py - talking to the person at the keyboard: questions with a default, the window title,
and the dated fix log.
"""
import builtins
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mwdialog_text as MT  # noqa: E402
from mwdialog_backup import (  # noqa: E402
    backup_root, game_dir_of)
import mwdialog_paths as MP  # noqa: E402
print = MT.printer()  # noqa: A001


GUI_ENV = "CONFLICT_TOOLS_GUI"
GUI_PROMPT_PREFIX = "[[GUI_PROMPT]] "
_ORIG_INPUT = builtins.input
_INPUT_HOOK_INSTALLED = False


def is_gui_mode():
    """True when running under the Conflict Tools GUI in-window prompt bridge."""
    return os.environ.get(GUI_ENV) == "1"


def stdin_interactive():
    """True when stdin can answer prompts: a real tty, or the GUI in-window prompt bridge."""
    if is_gui_mode():
        return True
    try:
        return sys.stdin is not None and sys.stdin.isatty()
    except (AttributeError, ValueError, OSError):
        return False


def configure_stdio():
    """Configure UTF-8 line-buffered stdout/stderr when supported (for piped GUI / CLI runs)."""
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name, None)
        if stream is not None and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
            except (OSError, ValueError, AttributeError):
                pass


def _gui_input(prompt=""):
    """Replacement for builtins.input when stdin is piped or CONFLICT_TOOLS_GUI=1."""
    text = "" if prompt is None else str(prompt)
    try:
        sys.stdout.flush()
    except (AttributeError, ValueError, OSError):
        pass
    if is_gui_mode():
        norm = text.replace("\r\n", "\n").replace("\r", "\n")
        if "\n" in norm:
            head, last_line = norm.rsplit("\n", 1)
            sys.stdout.write(head + "\n")
        else:
            last_line = norm
        sys.stdout.write(f"{GUI_PROMPT_PREFIX}{last_line}\n")
        sys.stdout.flush()
    else:
        if text:
            sys.stdout.write(text)
            sys.stdout.flush()
    line = sys.stdin.readline()
    if line == "":
        raise EOFError("EOF when reading a line")
    return line.rstrip("\r\n")


def install_input_hook(force=False):
    """Wrap builtins.input for piped stdin or CONFLICT_TOOLS_GUI=1. Respects test monkeypatches unless force=True."""
    global _INPUT_HOOK_INSTALLED
    configure_stdio()
    should_hook = force or is_gui_mode()
    if not should_hook:
        try:
            should_hook = sys.stdin is not None and not sys.stdin.isatty()
        except (AttributeError, ValueError, OSError):
            should_hook = False
    if should_hook and (force or builtins.input is _ORIG_INPUT):
        builtins.input = _gui_input
        _INPUT_HOOK_INSTALLED = True
    return _INPUT_HOOK_INSTALLED


def uninstall_input_hook():
    """Restore the original builtins.input (for tests)."""
    global _INPUT_HOOK_INSTALLED
    if builtins.input is _gui_input:
        builtins.input = _ORIG_INPUT
    _INPUT_HOOK_INSTALLED = False


def console_interactive():
    """(True, "") when questions can be answered here: stdin is a console, the GUI in-window bridge
    is active, or on Windows output is on screen and CONIN$ can be opened. Else (False, why not)."""
    if is_gui_mode():
        return True, ""
    try:
        if sys.stdin is not None and sys.stdin.isatty():
            return True, ""
    except (AttributeError, ValueError, OSError):
        pass
    try:
        out_tty = sys.stdout.isatty()
    except (AttributeError, ValueError, OSError):
        out_tty = False
    if os.name == "nt" and out_tty:
        try:
            with open("CONIN$", "r"):
                return True, ""
        except OSError:
            pass
    return False, ("the input isn't a console (redirected, or run by another program)" if out_tty else
                   "the output isn't on screen (redirected to a file or a pipe)")


def ask(prompt):
    """One answer from the console (lowercased, stripped); None when there is no answer to read. Output is
    flushed first so the prompt and everything before it is on screen."""
    try:
        sys.stdout.flush()
        sys.stderr.flush()
    except (AttributeError, ValueError, OSError):
        pass
    try:
        if stdin_interactive():
            return input(prompt).strip().lower()
        if os.name == "nt":                          # stdin redirected: read the console directly
            sys.stdout.write(prompt)
            sys.stdout.flush()
            with open("CONIN$", "r") as con:
                return con.readline().strip().lower()
        return input(prompt).strip().lower()
    except (EOFError, OSError, KeyboardInterrupt):
        print()
        return None


def fix_log_line(args, game_dir, text):
    """One dated line in the fix log (mwdialog_fixes.log next to the game, unless --fix-log says otherwise)."""
    try:
        with MT.open_log(MP.state_path(game_dir, getattr(args, "fix_log", "") or "mwdialog_fixes.log"), "a",
                  encoding="utf-8") as lf:
            lf.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {text}\n")
    except OSError:
        pass


_current_title = None                    # last title this process set (tests and end_count)
_title_hook = None                       # tests: called with each title; the Windows call is unchanged
_saved_titles = []                       # titles to put back when a counted phase ends


def set_title(text):
    """The console window's title bar (Windows), so you can see what a long run is doing.
    Elsewhere this only remembers the title (a no-op on the real window)."""
    global _current_title
    _current_title = text
    hook = _title_hook
    if hook is not None:
        hook(text)
    if os.name != "nt":
        return
    try:
        import ctypes
        ctypes.windll.kernel32.SetConsoleTitleW(text)
    except (ImportError, AttributeError, OSError, ValueError, TypeError):
        pass


def current_title():
    """The last title set_title was given in this process, or None."""
    return _current_title


def begin_count():
    """Remember the current title so end_count() can put it back when a counted phase finishes."""
    _saved_titles.append(_current_title)


def count_title(prefix, done, total):
    """Title for a counted phase: 'prefix done/total' (Windows), a no-op elsewhere."""
    set_title("%s %s/%s" % (prefix, done, total))


def end_count(fallback="mwdialog_check"):
    """Restore the title from before the counted phase. If none was set, use fallback so a finished
    count such as 'pathgrids 1233/1233' does not stay in the title bar."""
    prev = _saved_titles.pop() if _saved_titles else None
    set_title(prev if prev else fallback)


FIX_LOG_CAP = 20 * 1024 * 1024

FIX_LOG_ARCHIVE = "fixes.archive.txt"            # in the backups folder


def cap_fix_log(args):
    """Keep the fix log at 20 MB or less: its oldest runs (whole "==== date ====" sections) are moved, in
    order, to the end of fixes.archive.txt in the backups folder."""
    if args is None:
        return
    for path in {os.path.abspath(getattr(args, "fix_log", "") or "mwdialog_fixes.log"),
                 os.path.abspath(MP.state_path(os.path.dirname(os.path.abspath(args.data_dir)),
                                              getattr(args, "fix_log", "") or "mwdialog_fixes.log"))}:
        if not os.path.isfile(path) or os.path.getsize(path) <= FIX_LOG_CAP:
            continue
        with open(path, "rb") as f:
            data = f.read()
        cut = len(data) - FIX_LOG_CAP
        k = data.find(b"\n==== ", cut)              # start of the first whole run within the last 20 MB
        k = k + 1 if k >= 0 else data.find(b"\n", cut) + 1
        if k <= 0:
            continue
        arch = os.path.join(backup_root(game_dir_of(path)), FIX_LOG_ARCHIVE)
        os.makedirs(os.path.dirname(arch), exist_ok=True)
        with open(arch, "ab") as f:
            f.write(data[:k])
        with open(path + ".tmp", "wb") as f:
            f.write(data[k:])
        os.replace(path + ".tmp", path)
        print(f"Fix log trimmed to {(len(data) - k) / 1048576:.1f} MB; {k / 1048576:.1f} MB of older runs moved to "
                      f"{arch}")
