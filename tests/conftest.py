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
    # the caches of a test game the tools are not installed in (mwdialog_paths.cache_path) go to the test's
    # folder, not to generated\ beside MWManager; through the environment, so both module copies see it
    monkeypatch.setenv("MWDIALOG_CACHE_DIR", str(tmp_path / "game-caches"))
    # and the checkout's generated\ (the ASCII rename journal, vortex_paths.json) is this machine's, as the
    # vendored conftest says: a test gets its own, not yet created
    monkeypatch.setattr(paths, "GENERATED_DIR", str(tmp_path / "generated"))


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
# Requested positions this far (or less) from the origin are treated as on-screen
# and shifted by PARK_OFFSET so the window stays off the desktop.
PARK_OFFSET = 10000


@pytest.fixture(autouse=True)
def _hide_gui_windows(monkeypatch):
    """Do not flash Tk or WebView windows during the suite.

    New roots and dialogs are parked off-screen so tests can still layout, grab,
    and use winfo_viewable. A WebView show is left hidden. Alpha is left alone:
    setting -alpha 0 on Windows can access-violate inside Tk destroy().
    Set MWMANAGER_TEST_SHOW_GUI=1 to see the windows.

    Parking at init is not enough. Product placement (mwmanager_theme.center,
    and geometry() calls that centre on the desktop) then keeps the window on
    the visible screen — center() even clamps a parent-relative off-screen
    position back onto the desktop, which is correct for users and wrong for
    this suite. Rewrite on-screen geometry and skip that clamp here.
    """
    if os.environ.get(SHOW_GUI_ENV) == "1":
        yield
        return
    import ctypes
    import re
    import tkinter as tk

    orig_tk_init = tk.Tk.__init__
    orig_top_init = tk.Toplevel.__init__
    orig_deiconify = tk.Wm.wm_deiconify
    orig_geometry = tk.Wm.wm_geometry
    geom_re = re.compile(r"^(?:(\d+)x(\d+))?(?:([+-]\d+)([+-]\d+))?$")

    def _virtual_screen():
        try:
            user32 = ctypes.windll.user32
            return (user32.GetSystemMetrics(76), user32.GetSystemMetrics(77),
                    user32.GetSystemMetrics(78), user32.GetSystemMetrics(79))
        except Exception:
            return (0, 0, 1920, 1080)

    def _on_screen(x, y, w=1, h=1):
        vx, vy, vw, vh = _virtual_screen()
        return not (x + max(w, 1) < vx or y + max(h, 1) < vy or x > vx + vw or y > vy + vh)

    def _park_pos(x, y, w=1, h=1):
        if _on_screen(x, y, w, h):
            return x + PARK_OFFSET, y + PARK_OFFSET
        return x, y

    def _offscreen_spec(win, spec):
        match = geom_re.match(spec.strip())
        if not match or not any(match.groups()):
            return spec
        w, h, xs, ys = match.groups()
        width = int(w) if w else 1
        height = int(h) if h else 1
        if xs is None:
            try:
                current = orig_geometry(win)
            except tk.TclError:
                current = ""
            parsed = geom_re.match((current or "").strip())
            if parsed and parsed.group(3) is not None:
                x, y = _park_pos(int(parsed.group(3)), int(parsed.group(4)), width, height)
            else:
                x, y = PARK_OFFSET, PARK_OFFSET
        else:
            x, y = _park_pos(int(xs), int(ys), width, height)
        if w:
            return f"{w}x{h}{x:+d}{y:+d}"
        return f"{x:+d}{y:+d}"

    def _park(win):
        try:
            orig_geometry(win, f"+{PARK_OFFSET}+{PARK_OFFSET}")
        except tk.TclError:
            pass

    def _repark_if_on_screen(win):
        try:
            if win.winfo_exists() == 0:
                return
            win.update_idletasks()
            x, y = int(win.winfo_x()), int(win.winfo_y())
            w, h = int(win.winfo_width()), int(win.winfo_height())
            if _on_screen(x, y, w, h):
                px, py = _park_pos(x, y, w, h)
                orig_geometry(win, f"{px:+d}{py:+d}")
        except (tk.TclError, ValueError):
            pass

    def _on_map(event):
        widget = event.widget
        if isinstance(widget, (tk.Tk, tk.Toplevel)):
            _repark_if_on_screen(widget)

    def tk_init(self, *args, **kwargs):
        orig_tk_init(self, *args, **kwargs)
        _park(self)
        self.bind("<Map>", _on_map, add="+")

    def top_init(self, *args, **kwargs):
        orig_top_init(self, *args, **kwargs)
        _park(self)
        self.bind("<Map>", _on_map, add="+")

    def deiconify(self):
        result = orig_deiconify(self)
        _repark_if_on_screen(self)
        return result

    def geometry(self, newGeometry=None):
        if not newGeometry:
            return orig_geometry(self, newGeometry)
        return orig_geometry(self, _offscreen_spec(self, newGeometry))

    def show(self, *args, **kwargs):
        return deiconify(self)

    monkeypatch.setattr(tk.Tk, "__init__", tk_init)
    monkeypatch.setattr(tk.Toplevel, "__init__", top_init)
    monkeypatch.setattr(tk.Wm, "wm_deiconify", deiconify)
    monkeypatch.setattr(tk.Wm, "deiconify", deiconify)
    monkeypatch.setattr(tk.Wm, "wm_geometry", geometry)
    monkeypatch.setattr(tk.Wm, "geometry", geometry)
    for cls in (tk.Tk, tk.Toplevel, tk.Wm):
        if hasattr(cls, "show"):
            monkeypatch.setattr(cls, "show", show)

    try:
        import mwmanager_theme
    except Exception:
        mwmanager_theme = None
    if mwmanager_theme is not None and hasattr(mwmanager_theme, "center"):
        orig_center = mwmanager_theme.center

        def hidden_center(window, parent=None, width=None, height=None):
            # Same placement as the product helper, but do not clamp onto the
            # visible desktop: that clamp is what pulled parked windows back
            # on screen during the suite.
            window.update_idletasks()
            width = width or window.winfo_reqwidth()
            height = height or window.winfo_reqheight()
            x, y = PARK_OFFSET, PARK_OFFSET
            if parent is not None:
                try:
                    top = parent.winfo_toplevel()
                    top.update_idletasks()
                    if top.winfo_viewable():
                        x = top.winfo_rootx() + (top.winfo_width() - width) // 2
                        y = top.winfo_rooty() + (top.winfo_height() - height) // 2
                except tk.TclError:
                    pass
            window.geometry(f"{width}x{height}+{x}+{y}")

        monkeypatch.setattr(mwmanager_theme, "center", hidden_center)
        for mod in list(sys.modules.values()):
            try:
                if getattr(mod, "center", None) is orig_center:
                    monkeypatch.setattr(mod, "center", hidden_center)
            except Exception:
                pass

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
