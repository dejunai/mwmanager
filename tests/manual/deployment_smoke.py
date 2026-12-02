"""Opt-in Windows deployment smoke test using a fresh copy of a clean game."""
import argparse
import json
import os
import random
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[2]
REAL_MASTER = "AATL_Data.esm"
REAL_CHOSEN = "AATL_Data.esp"


def create_fixtures(run):
    def plugin(master=False):
        header = struct.pack("<fI32s256sI", 1.3, int(master), b"MWManager smoke", b"Disposable fixture", 0)
        body = b"HEDR" + struct.pack("<I", len(header)) + header
        return b"TES3" + struct.pack("<III", len(body), 0, 0) + body

    for index in range(17):
        with zipfile.ZipFile(run / "plugins" / f"G6 plugin {index:02}.zip", "x") as archive:
            archive.writestr(f"G6Plugin{index:02}.esp", plugin())
    config = run / "app" / "mwmanager_core_addons.json"
    data = json.loads(config.read_text(encoding="utf-8"))
    for name in ("Alpha", "Beta", "Gamma"):
        esm = f"G6 Master {name}.esm"
        data[esm] = [f"g6 master {name.lower()}"]
        with zipfile.ZipFile(run / "downloads" / f"G6 Master {name}.zip", "x") as archive:
            archive.writestr(esm, plugin(master=True))
            if name == "Alpha":
                archive.writestr("Extras/Choice A/G6 Choice A.esp", plugin())
                archive.writestr("Extras/Choice B/G6 Choice B.esp", plugin())
                archive.writestr("fomod/ModuleConfig.xml", """<config><installSteps><installStep name="Compatibility">
                  <optionalFileGroups><group name="Choose one" type="SelectExactlyOne"><plugins>
                    <plugin name="Variant A"><files><file source="Extras/Choice A/G6 Choice A.esp" destination="G6 Choice A.esp"/></files></plugin>
                    <plugin name="Variant B"><files><file source="Extras/Choice B/G6 Choice B.esp" destination="G6 Choice B.esp"/></files></plugin>
                  </plugins></group></optionalFileGroups></installStep></installSteps></config>""")
    config.write_text(json.dumps(data, indent=2), encoding="utf-8")
    (run / "app" / "mwmanager.ini").write_text(
        f"[Paths]\ngame_dir = {run / 'game'}\narchive_downloads_dir = {run / 'downloads'}\n"
        "[MWSE]\noffer_update_on_full = false\n[Staging]\noffer_bsa_when_assets_found=1000000\n",
        encoding="utf-8",
    )
    (run / "app" / "mwmanager_gui_settings.json").write_text(json.dumps(
        {"archive_source": "unmanaged", "first_run": 0, "init_complete": 1}
    ), encoding="utf-8")


def run_smoke():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game_source", type=Path, help="Clean, fully patched classic Morrowind install to copy")
    parser.add_argument("--scratch-parent", required=True, type=Path, help="Existing directory for an isolated run")
    parser.add_argument("--seed", type=int, default=5)
    parser.add_argument("--show-windows", action="store_true", help="Show the automated Tk windows when debugging")
    parser.add_argument("--aatl-archive", type=Path, help="Optional local AATL Data 0.8a1 archive")
    args = parser.parse_args()
    if os.name != "nt":
        parser.error("The smoke test requires Windows.")
    source = args.game_source.resolve()
    parent = args.scratch_parent.resolve()
    data = source / "Data Files"
    bundled = ("Morrowind.esm", "Tribunal.esm", "Bloodmoon.esm")
    if not (source / "Morrowind.exe").is_file() or not all((data / n).is_file() for n in bundled):
        parser.error("game_source must contain Morrowind.exe and the three shipped masters.")
    if not parent.is_dir() or parent.is_relative_to(source):
        parser.error("scratch-parent must be an existing directory outside the source game's tree.")
    if args.aatl_archive and not args.aatl_archive.is_file():
        parser.error("--aatl-archive must name a local archive.")
    run = Path(tempfile.mkdtemp(prefix="mwsmoke-", dir=parent))
    print(f"Smoke directory {run}", flush=True)
    for name in ("app", "cache", "downloads", "hooks", "plugins", "profile"):
        (run / name).mkdir()
    result = subprocess.run(
        ["robocopy", str(source), str(run / "game"), "/E", "/COPY:DAT", "/DCOPY:T", "/XJ",
         "/R:1", "/W:1", "/NFL", "/NDL", "/NJH", "/NJS", "/NP"], check=False
    )
    if result.returncode >= 8:
        raise RuntimeError(f"Game copy failed with Robocopy exit code {result.returncode}")

    tracked = subprocess.check_output(["git", "-C", str(SOURCE), "ls-files", "-z"]).decode("utf-8").split("\0")
    native = ("7z", "luajit", "texconv.exe", "ffmpeg.exe", "ffprobe.exe", "bsapack.dej.exe")
    for name in filter(None, tracked):
        if (SOURCE / name).is_file():
            target = run / "app" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(SOURCE / name, target)
    for name in native:
        tool = SOURCE / "tools" / name
        target = run / "app" / "tools" / name
        if tool.is_dir():
            shutil.copytree(tool, target, dirs_exist_ok=True)
        elif tool.is_file():
            shutil.copy2(tool, target)
    create_fixtures(run)
    if args.aatl_archive:
        shutil.copy2(args.aatl_archive, run / "downloads")

    (run / "hooks" / "sitecustomize.py").write_text(
        "from deployment_smoke import install_hooks\ninstall_hooks()\n", encoding="utf-8"
    )
    env = os.environ.copy()
    env.update(
        APPDATA=str(run / "profile"), LOCALAPPDATA=str(run / "profile"),
        MWMANAGER_SMOKE_DIR=str(run), MWMANAGER_SMOKE_SEED=str(args.seed),
        MWMANAGER_SMOKE_VISIBLE=str(int(args.show_windows)), MWMANAGER_SMOKE_REAL=str(int(bool(args.aatl_archive))),
        PYTHONPATH=os.pathsep.join((str(run / "hooks"), str(Path(__file__).resolve().parent))),
        PYTHONUTF8="1",
    )
    cli = ["mwmanager.py", str(run / "game" / "Data Files")]

    def phase(name, command):
        print(f"Running {name}", flush=True)
        with (run / f"{name}.log").open("w", encoding="utf-8") as log:
            subprocess.run([sys.executable, "-B", "-u", *command], cwd=run / "app", env=env,
                           stdout=log, stderr=subprocess.STDOUT, check=True, timeout=1200)

    phase("baseline", [*cli, "--capture-baseline", "--no-vortex"])
    phase("init", [*cli, "--init", "--yes", "--no-mlox-rules", "--no-vortex",
                   "--downloads-dir", str(run / "downloads")])
    phase("deployment", [str(Path(__file__).resolve()), "--drive"])
    if args.aatl_archive:
        phase("sort", [*cli, "--sort", "--yes", "--no-mlox-rules", "--no-vortex", "--no-follow-up"])
        ini = (run / "game" / "Morrowind.ini").read_text(encoding="cp1252").casefold()
        game_files = ini.split("[game files]", 1)[1].split("[", 1)[0]
        names = [line.split("=", 1)[1].strip() for line in game_files.splitlines() if "=" in line]
        assert names.index(REAL_MASTER.casefold()) < names.index(REAL_CHOSEN.casefold()), names
    print(f"Smoke passed. Logs and disposable game are in {run}", flush=True)

def walk(root):
    yield root
    for child in root.winfo_children():
        yield from walk(child)


def button(root, text):
    return next((w for w in walk(root) if w.winfo_class() == "TButton" and w.cget("text") == text), None)


def install_hooks():
    run = Path(os.environ["MWMANAGER_SMOKE_DIR"]).resolve()
    if Path.cwd().resolve() != run / "app":
        return
    assert run.name.startswith("mwsmoke-"), run
    app, game = run / "app", run / "game"
    sys.path.insert(0, str(app))
    os.environ["MWDIALOG_CACHE_DIR"] = str(run / "cache")
    os.environ["LOCALAPPDATA"] = str(run / "profile")
    os.environ["MWMANAGER_NEXUS_SEARCH"] = "0"
    seed = int(os.environ["MWMANAGER_SMOKE_SEED"])
    rng = random.Random(seed)
    import tkinter as tk
    import mwmanager_dialogs as dialogs
    import mwmanager_mwse_core
    import core_addons
    import mwnexus_browser
    import nexus_updates

    # Map the real Tk widgets so their callbacks and geometry work, while
    # keeping every window outside the desktop during unattended tests.
    original_geometry = tk.Wm.geometry

    def offscreen_geometry(window, spec=None):
        if spec is None:
            return original_geometry(window)
        if os.environ["MWMANAGER_SMOKE_VISIBLE"] == "1":
            return original_geometry(window, spec)
        window.wm_attributes("-alpha", 0.0)
        size = re.match(r"=?\d+x\d+", spec)
        return original_geometry(window, (size.group(0) if size else "") + "+32000+32000")

    tk.Wm.geometry = tk.Wm.wm_geometry = offscreen_geometry
    original_root = tk.Tk.__init__

    def init_root(window, *args, **kwargs):
        original_root(window, *args, **kwargs)
        offscreen_geometry(window, "")

    tk.Tk.__init__ = init_root
    original_toplevel = tk.Toplevel.__init__

    def toplevel(window, *a, **kw):
        original_toplevel(window, *a, **kw)
        offscreen_geometry(window, "")

    tk.Toplevel.__init__ = toplevel

    def startfile(path, *a, **kw):
        candidate = Path(path).resolve()
        if run in candidate.parents and candidate.is_dir():
            return  # No Explorer windows for scratch staging reviews.
        raise OSError(f"Skipped external launch during stress test: {candidate}")

    os.startfile = startfile

    def note(*values):
        line = " ".join(map(str, values))
        with (run / "events.log").open("a", encoding="utf-8") as f:
            print(line, file=f)

    # Only substitute external services and setup utilities. The data and widgets exercise product code.
    mwmanager_mwse_core.offer_mwse_update = lambda *a, **k: {"status": "current"}
    core_addons.verify_nexus_versions = lambda plan, *a, **k: plan
    mwnexus_browser.capture_page_background = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("offline stress run"))
    mwnexus_browser.close_browser_in_background = lambda *a, **k: None
    nexus_updates.check_and_offer_update = lambda *a, **k: False
    if "--init" in sys.argv:
        core_addons.review_core_master_install = lambda *a, **k: []

    confirm = dialogs.confirm_deployment
    batch_reviews = []

    def confirm_deployment(title, message, *, parent):
        if title == "Review staged mods before deployment":
            names = re.findall(r"^  • (G6Plugin\d+\.esp)$", message, re.M)
            batch_reviews.append(names)
            (run / "batch-reviews.json").write_text(json.dumps(batch_reviews), encoding="utf-8")
            accepted = len(batch_reviews) != 2
        else:
            accepted = True
            names = message.splitlines()
            if sum(name in names for name in ("G6 Choice A.esp", "G6 Choice B.esp")) != 1:
                note("ERROR", "Expected one synthetic FOMOD variant in review", names)
            if os.environ["MWMANAGER_SMOKE_REAL"] == "1" and REAL_CHOSEN not in names:
                note("ERROR", "Real option missing from deployment review", names)

        def choose():
            window = next(w for w in walk(parent._root())
                          if isinstance(w, tk.Toplevel) and w.title() == title)
            button(window, "Deploy" if accepted else "Leave Staged").invoke()

        note("CONFIRM", title, accepted, json.dumps(names, ensure_ascii=False))
        parent.after(100, choose)
        return confirm(title, message, parent=parent)

    dialogs.confirm_deployment = confirm_deployment
    dialogs.askyesno = lambda *a, **k: False
    dialogs.askyesnocancel = lambda title=None, *a, **k: True if title == "Deploy Plugins" else None

    def notice(kind):
        def show(title=None, message=None, **kw):
            note(kind, title, str(message).replace("\n", " ")[:1100])
            return "ok"
        return show

    dialogs.showinfo = notice("INFO")
    dialogs.showwarning = notice("WARNING")
    dialogs.showerror = notice("ERROR")
    old_mainloop = tk.Tk.mainloop

    def mainloop(root, *a, **kw):
        if root.title().startswith("MWManager options"):
            def choose():
                rows = [w for w in walk(root) if w.winfo_class() in {"TCheckbutton", "TRadiobutton"}
                        and "disabled" not in w.state() and w.cget("text") != "Select all"]
                selected = {}
                radios = {}
                for w in rows:
                    label = w.cget("text")
                    if w.winfo_class() == "TRadiobutton":
                        radios.setdefault(str(w.cget("variable")), []).append(w)
                    elif str(w.cget("variable")):
                        labels = [x.cget("text") for x in w.master.winfo_children() if x.winfo_class() == "TLabel"]
                        label = labels[0] if labels else label
                        if root.title().startswith("MWManager options — AATL Data"):
                            chosen = label == "02 Resource ESPs"
                        else:
                            chosen = rng.random() < .4
                        if ("selected" in w.state()) != chosen:
                            w.invoke()
                        selected[label] = "selected" in w.state()
                for choices in radios.values():
                    w = rng.choice(choices)
                    w.invoke()
                    selected[w.cget("text")] = True
                note("OPTIONS", root.title(), json.dumps(selected, ensure_ascii=False))
                button(root, "Apply selected options").invoke()
                try:
                    still_open = root.winfo_exists()
                except tk.TclError:
                    still_open = False
                if still_open:
                    note("ERROR", "FOMOD selections did not close", root.title())
                    root.destroy()

            root.after(50, choose)
        return old_mainloop(root, *a, **kw)

    tk.Tk.mainloop = mainloop


def main(run):
    import tkinter as tk
    import mwmanager_gui as gui
    import preinstall
    app_dir, game = run / "app", run / "game"
    assert gui.APP_DIR.resolve() == app_dir and (game / "Morrowind.exe").is_file()
    assert Path(gui.read_settings()["game_dir"]).resolve() == game
    preinstall.run_preinstall = lambda *a, **k: True  # The caller supplies a fully patched game.
    root = gui.ManagerGUI()
    rng = random.Random(int(os.environ["MWMANAGER_SMOKE_SEED"]))
    state = {"phase": "stage"}
    selected_masters = set()
    initial_masters = {p.name.casefold() for p in (game / "Data Files").glob("*.esm")}
    real_archive = os.environ["MWMANAGER_SMOKE_REAL"] == "1"
    expected_plugins = set()
    dropped_plugins = set()
    deadline = time.monotonic() + 900
    failure = []
    events = run / "events.log"
    existing_events = len(events.read_text(encoding="utf-8").splitlines()) if events.exists() else 0

    def tick():
        try:
            drive()
        except BaseException as exc:
            failure.append(exc)
            gui._end_children()
            root.destroy()
            return
        if state["phase"] != "done":
            root.after(150, tick)
        else:
            root.destroy()

    def drive():
        assert time.monotonic() < deadline, (state, root.status.get())
        events = run / "events.log"
        if events.exists():
            errors = [line for line in events.read_text(encoding="utf-8").splitlines()[existing_events:]
                      if line.startswith("ERROR ")]
            assert not errors, errors
        windows = [w for w in walk(root) if isinstance(w, tk.Toplevel) and w.winfo_viewable()]
        phase = state["phase"]
        if phase == "stage":
            state["phase"] = "stage_review"
            root.after_idle(lambda: root.stage_major_masters(force_scan=True))
        elif phase == "stage_review":
            review = next((w for w in windows if w.title() == "Review major masters"), None)
            if review is None:
                return
            tree = next(w for w in walk(review) if w.winfo_class() == "Treeview")
            rows = [iid for iid in tree.get_children() if str(tree.item(iid, "values")[0]) == "☑"]
            assert len(rows) >= 2, [(tree.item(iid, "text"), tree.item(iid, "values")) for iid in tree.get_children()]
            if real_archive:
                assert any(tree.item(iid, "text").casefold() == REAL_MASTER.casefold() for iid in rows), (
                    REAL_MASTER, [tree.item(iid) for iid in tree.get_children()]
                )
            # Toggle an independent ready master off in the real review, then let the GUI enforce dependencies.
            independent = [iid for iid in rows if not str(tree.item(iid, "values")[1]).startswith("Required")
                           and tree.item(iid, "text").casefold() not in
                           {"g6 master alpha.esm", REAL_MASTER.casefold()}]
            iid = rng.choice(independent)
            tree.focus(iid)
            tree.focus_force()
            tree.event_generate("<KeyPress-space>", when="now")
            assert str(tree.item(iid, "values")[0]) == "☐", tree.item(iid)
            selected_masters.update(tree.item(iid, "text") for iid in rows if tree.item(iid, "values")[0] == "☑")
            print("STAGING", sorted(selected_masters), "UNSELECTED", tree.item(iid, "text"), flush=True)
            state["phase"] = "wait_stage"
            confirm = button(review, "Confirm selected")
            assert confirm is not None, [w.cget("text") for w in walk(review) if w.winfo_class() == "TButton"]
            confirm.invoke()
        elif phase == "wait_stage":
            if root._active_job:
                return
            staged = root._staged_major_master_names()
            if not staged:
                return
            if root._unfinished_master_stages(staged):
                return
            assert {x.casefold() for x in selected_masters} <= staged, staged
            assert not any((game / "Data Files" / name).exists() for name in selected_masters)
            state["phase"] = "deploy_picker"
            root.after_idle(root.open_major_masters)
        elif phase == "deploy_picker":
            if root._active_job:
                return
            review = next((w for w in windows if w.title() == "Major Masters"), None)
            if review is None:
                return
            tree = next(w for w in walk(review) if w.winfo_class() == "Treeview")
            staged = root._staged_major_master_names()
            rows = [iid for iid in tree.get_children() if iid.casefold() in staged and
                    iid.casefold() not in {"g6 master alpha.esm", REAL_MASTER.casefold()}
                    and tree.item(iid, "values")[0] == "☑"
                    and "locked" not in tree.item(iid, "tags")]
            if not rows:
                return
            iid = rng.choice(rows)
            tree.see(iid)
            root.update_idletasks()
            x, y, _, h = tree.bbox(iid, "active")
            tree.event_generate("<Button-1>", x=x + 10, y=y + h // 2, when="now")
            assert iid.casefold() not in root.selected_major_masters, tree.item(iid)
            print("EXCLUDED STAGED MASTER", iid, flush=True)
            state["expected_masters"] = sorted(root.selected_major_masters & staged)
            state["phase"] = "wait_masters"
            assert root.deploy_master_button.instate(["!disabled"]), root.status.get()
            root.deploy_master_button.invoke()
            assert root._active_job, (root.status.get(), root.deploy_master_button.state())
        elif phase == "wait_masters":
            if root._active_job:
                return
            live = {p.name.casefold() for p in (game / "Data Files").glob("*.esm")}
            assert live - initial_masters == set(state["expected_masters"]), (state["expected_masters"], live)
            if real_archive:
                assert REAL_MASTER.casefold() in live, live
                assert (game / "Data Files" / REAL_CHOSEN).is_file(), REAL_CHOSEN
                assert REAL_CHOSEN.casefold() in {name.casefold() for name in gui.read_order()}
                print("DEPLOYED REAL OPTIONAL ESP", REAL_CHOSEN, flush=True)
            print("DEPLOYED MASTERS", state["expected_masters"], flush=True)
            if "g6 master alpha.esm" in state["expected_masters"]:
                live_picks = [p.name for p in (game / "Data Files").glob("G6 Choice *.esp")]
                assert len(live_picks) == 1, live_picks
                assert live_picks[0].casefold() in {name.casefold() for name in gui.read_order()}
                print("DEPLOYED OPTIONAL ESP", live_picks[0], flush=True)
            root.settings["archive_downloads_dir"] = str(run / "plugins")
            gui.write_settings(root.settings)
            state["phase"] = "plugin_picker"
            root.after_idle(root.install_plugins)
        elif phase == "plugin_picker":
            picker = next((w for w in windows if w.title() == "Deploy Plugins"
                           and button(w, "Deploy All Except Selected")), None)
            if picker is None:
                return
            tree = next(w for w in walk(picker) if w.winfo_class() == "Treeview")
            candidates = [iid for iid in tree.get_children() if tree.item(iid, "text").startswith("G6 plugin ")]
            assert len(candidates) == 17, len(candidates)
            excluded = rng.choice(candidates)
            dropped_plugins.add(tree.item(excluded, "values")[1])
            expected_plugins.update(tree.item(row, "values")[1] for row in candidates if row != excluded)
            tree.selection_set(excluded)
            state["phase"] = "wait_plugins"
            button(picker, "Deploy All Except Selected").invoke()
        elif phase == "wait_plugins":
            if root._active_job:
                return
            data = game / "Data Files"
            installed = {p.name for p in data.glob("G6Plugin*.esp")}
            first, declined = json.loads((run / "batch-reviews.json").read_text(encoding="utf-8"))
            assert len(first) == 15 and len(declined) == 1, (first, declined)
            assert set(first + declined) == expected_plugins and installed == set(first), installed
            state["installed"] = installed
            state["declined"] = declined[0]
            order = {name.casefold() for name in gui.read_order()}
            assert {name.casefold() for name in installed} <= order, order
            assert state["declined"].casefold() not in order, order
            assert {name.casefold() for name in installed} <= root.active_names, root.active_names
            assert not any((data / x).exists() for x in dropped_plugins)
            print("FIRST BATCH DEPLOYED, SECOND DECLINED", sorted(installed), flush=True)
            state["phase"] = "second_picker"
            root.after_idle(root.install_plugins)
        elif phase == "second_picker":
            picker = next((w for w in windows if w.title() == "Deploy Plugins"
                           and button(w, "Deploy Selected")), None)
            if picker is None:
                return
            tree = next(w for w in walk(picker) if w.winfo_class() == "Treeview")
            row = next(iid for iid in tree.get_children()
                       if tree.item(iid, "values")[1] == state["declined"])
            tree.selection_set(row)
            state["last_plugin"] = tree.item(row, "values")[1]
            state["phase"] = "verify"
            button(picker, "Deploy Selected").invoke()
        elif phase == "verify":
            if root._active_job:
                return
            installed = {p.name for p in (game / "Data Files").glob("G6Plugin*.esp")}
            assert installed == state["installed"] | {state["last_plugin"]}, installed
            order = [name.casefold() for name in gui.read_order()]
            assert set(state["expected_masters"]) <= set(order), order
            choice = next(name for name in order if name in {"g6 choice a.esp", "g6 choice b.esp"})
            assert order.index("g6 master alpha.esm") < order.index(choice), order
            assert {name.casefold() for name in installed} <= set(order), order
            assert not {name.casefold() for name in dropped_plugins} & set(order), order
            from mwdialog_loadorder import ini_game_files
            ini_order = {name.casefold() for name in ini_game_files(game / "Morrowind.ini")}
            assert {name.casefold() for name in installed} <= ini_order, ini_order
            assert not {name.casefold() for name in dropped_plugins} & ini_order, ini_order
            print("SECOND DEPLOYMENT CONFIRMED", state["last_plugin"], flush=True)
            state["phase"] = "done"

    root.after(100, tick)
    root.mainloop()
    if failure:
        raise failure[0]
    assert state["phase"] == "done", state


if __name__ == "__main__":
    if sys.argv[1:] == ["--drive"]:
        main(Path(os.environ["MWMANAGER_SMOKE_DIR"]).resolve())
    else:
        run_smoke()
