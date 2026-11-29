r"""Shared test setup: tests use a temporary folder of their own (TEMP/TMP, inherited by the processes they
start), so their game locks never land in the user's shared %TEMP%\mwmanager-locks, where each temporary game
would leave a lock file for good."""
import os
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import mwdialog_paths  # noqa: E402


@pytest.fixture(autouse=True)
def _reap_tk_after_test():
    """Free every test's Tcl interpreters on this thread before the next test can call update()."""
    yield
    from tk_lifetime import reap_tk
    reap_tk()


@pytest.fixture(autouse=True)
def _private_temp(tmp_path, monkeypatch):
    temp = tmp_path / "temp"
    temp.mkdir()
    for var in ("TEMP", "TMP"):
        monkeypatch.setenv(var, str(temp))
    monkeypatch.setattr(tempfile, "tempdir", str(temp))
    import mwdialog_paths as paths               # the copy this test sees (the root conftest may switch copies)
    monkeypatch.setattr(paths, "GAME_LOCK_DIR", str(temp / "mwmanager-locks"))


_REAL_LOCAL_APPDATA = os.path.normcase(os.path.abspath(
    os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")))


@pytest.fixture(autouse=True)
def _private_nexus_browser(tmp_path, monkeypatch):
    """No test reaches the user's real MWManager Nexus browser (%LOCALAPPDATA%\\MWManager\\NexusBrowser): a test
    that finishes an options dialog used to send the running browser a close command, and page reads would use its
    cache. While LOCALAPPDATA is still the real one, the browser folder is a private one under the test's tmp_path;
    a test that points LOCALAPPDATA at its own folder keeps that folder."""
    try:
        import mwnexus_browser
    except Exception:
        yield
        return
    original = mwnexus_browser._root
    private = tmp_path / "localappdata"

    def guarded_root():
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        if os.path.normcase(os.path.abspath(base)) == _REAL_LOCAL_APPDATA:
            path = private / "MWManager" / "NexusBrowser"
            path.mkdir(parents=True, exist_ok=True)
            return path
        return original()
    monkeypatch.setattr(mwnexus_browser, "_root", guarded_root)
    yield


SHOW_GUI_ENV = "MWMANAGER_TEST_SHOW_GUI"


@pytest.fixture(autouse=True)
def _hide_gui_windows(monkeypatch):
    """Do not flash Tk or WebView windows during the suite.

    New roots and dialogs are parked off-screen (and made fully transparent when
    the platform allows it). deiconify/show also re-park before mapping, so tests
    can still layout, grab, and use winfo_viewable. A WebView show is left hidden.
    Set MWMANAGER_TEST_SHOW_GUI=1 to see the windows.
    """
    if os.environ.get(SHOW_GUI_ENV) == "1":
        yield
        return
    import tkinter as tk

    orig_tk_init = tk.Tk.__init__
    orig_top_init = tk.Toplevel.__init__
    orig_deiconify = tk.Wm.deiconify

    def _park(win):
        try:
            win.geometry("+10000+10000")
        except tk.TclError:
            pass
        try:
            win.attributes("-alpha", 0)
        except tk.TclError:
            pass

    def tk_init(self, *args, **kwargs):
        orig_tk_init(self, *args, **kwargs)
        _park(self)

    def top_init(self, *args, **kwargs):
        orig_top_init(self, *args, **kwargs)
        _park(self)

    def deiconify(self):
        # Do not move a window that already chose its position (themed
        # prompts centre on their parent). New windows were parked at init.
        return orig_deiconify(self)

    def show(self, *args, **kwargs):
        return deiconify(self)

    monkeypatch.setattr(tk.Tk, "__init__", tk_init)
    monkeypatch.setattr(tk.Toplevel, "__init__", top_init)
    monkeypatch.setattr(tk.Wm, "deiconify", deiconify)
    for cls in (tk.Tk, tk.Toplevel, tk.Wm):
        if hasattr(cls, "show"):
            monkeypatch.setattr(cls, "show", show)

    def hidden_show(*args, **kwargs):
        return None

    webview = sys.modules.get("webview")
    if webview is None:
        try:
            import webview as _webview
            webview = _webview
        except Exception:
            webview = None
    if webview is not None:
        for name in ("Window", "NativeWindow"):
            cls = getattr(webview, name, None)
            if cls is not None and hasattr(cls, "show"):
                monkeypatch.setattr(cls, "show", hidden_show)
        orig_create = getattr(webview, "create_window", None)
        if orig_create is not None:
            def create_window(*args, **kwargs):
                kwargs["hidden"] = True
                window = orig_create(*args, **kwargs)
                if window is not None and hasattr(window, "show"):
                    try:
                        window.show = hidden_show
                    except Exception:
                        pass
                return window
            monkeypatch.setattr(webview, "create_window", create_window)
    yield
