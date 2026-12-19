"""mwmanagermenu puts the suite mods' settings pages under one Mod Config Menu entry, without changing them."""
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
MENU = ROOT / "reference" / "mwmanager-menu" / "mods" / "mwmanagermenu" / "main.lua"
SUITE = ROOT / "reference" / "mwse-lua-guards" / "mods"
LUAJIT = ROOT / "tools" / "luajit" / ("luajit.exe" if os.name == "nt" else "luajit")



def _registers_own_mcm(mod_dir: Path) -> bool:
    """True when this mod registers its own Mod Config page, not a UI widget or another mod's page."""
    owns = re.compile(r"(?:^|\W)(?:[\w.]+):register\s*\(\s*\)|mwse\.registerModConfig\s*\(")
    for path in mod_dir.rglob("*.lua"):
        if owns.search(path.read_text(encoding="utf-8")):
            return True
    return False

def _settings_still_in_folder(mod_dir: Path) -> bool:
    """The hosted mod still ships its own settings (an mcm.lua, or settings built in main.lua)."""
    return (mod_dir / "mcm.lua").is_file() or "createTableVariable" in (mod_dir / "main.lua").read_text(encoding="utf-8")


def _host_includes_guest_settings(host_dir: Path, guest: str) -> bool:
    """The host's Lua loads the guest's settings module (include/require), so the guest is on its tab."""
    wanted = re.compile(rf"""(?:include|require)\(\s*["']{re.escape(guest)}(?:\.mcm)?["']\s*\)""")
    return any(wanted.search(path.read_text(encoding="utf-8")) for path in host_dir.rglob("*.lua"))



class UnifiedMenu(unittest.TestCase):
    def test_its_tab_list_is_the_suite(self):
        text = MENU.read_text("utf-8")
        block = text[text.index("local SUITE = {"):]
        block = block[:block.index("}")]
        listed = sorted(n for n in re.findall(r'"([^"]+)"', block) if "/" not in n)   # "mod/2": a second page
        # A suite mod gets a tab when it registers its own MCM page (template:register or
        # mwse.registerModConfig). A mod the menu declares as "has no tab of its own: its
        # settings are in <host>'s ... menu" is still part of the suite: its settings file
        # stays in its own folder and the host's tab includes it, so the guest is covered
        # rather than omitted.
        own_page = sorted(p.name for p in SUITE.iterdir()
                          if p.name != MENU.parent.name and (p / "main.lua").is_file() and _registers_own_mcm(p))
        self.assertEqual(listed, own_page)
        hosted = re.findall(r"(\w+) has no tab of its own:\s*its settings are in (\w+)'s", text)
        on_disk = {p.name for p in SUITE.iterdir() if p.name != MENU.parent.name and (p / "main.lua").is_file()}
        covered = set(listed)
        for guest, host in hosted:
            self.assertIn(guest, on_disk)
            self.assertIn(host, listed, f"{guest}'s settings should be on {host}'s tab")
            self.assertNotIn(guest, listed)
            self.assertFalse(_registers_own_mcm(SUITE / guest), guest)
            self.assertTrue(_settings_still_in_folder(SUITE / guest),
                            f"{guest} must keep its own settings file")
            self.assertTrue(_host_includes_guest_settings(SUITE / host, guest),
                            f"{host} should include {guest}'s settings on its tab")
            covered.add(guest)
        self.assertEqual(sorted(covered), sorted(on_disk))

    def test_it_ships_with_a_metadata_file_that_loads_it_before_the_suite(self):
        import mwmanager_upstream
        menu_metadata = ROOT / "reference" / "mwmanager-menu" / "metadata" / "mwmanagermenu-metadata.toml"
        _, _, metadata = mwmanager_upstream.compose()._suite_source()
        self.assertEqual([p for p in metadata if p.name == menu_metadata.name], [menu_metadata])
        mine = int(re.search(r"load-priority\s*=\s*(\d+)", menu_metadata.read_text("utf-8")).group(1))
        for other in metadata:
            m = re.search(r"load-priority\s*=\s*(\d+)", other.read_text("utf-8"))
            if m and other.name not in {menu_metadata.name, "mwguard-metadata.toml", "mwsuite-metadata.toml"}:          # mwguard goes first, and registers later
                self.assertGreater(mine, int(m.group(1)), other.name)

    def test_bootstrap_loads_first_and_resolves_unqualified_suite_modules(self):
        if not LUAJIT.is_file():
            self.skipTest("needs tools/luajit")
        metadata = ROOT / "reference" / "mwmanager-menu" / "metadata" / "mwsuite-metadata.toml"
        priority = int(re.search(r"load-priority\s*=\s*(\d+)", metadata.read_text("utf-8")).group(1))
        for directory in (ROOT / "reference" / "mwmanager-menu" / "metadata",
                          ROOT / "reference" / "mwse-lua-guards" / "metadata"):
            for other in directory.glob("*-metadata.toml"):
                text = other.read_text("utf-8")
                if other != metadata:
                    self.assertIn(f'lua-mod = "mwsuite.{other.name.removesuffix("-metadata.toml")}"', text)
                match = re.search(r"load-priority\s*=\s*(\d+)", text)
                if match and other != metadata:
                    self.assertGreater(priority, int(match.group(1)), other.name)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "Data Files" / "MWSE" / "mods" / "mwsuite"
            (root / "sample").mkdir(parents=True)
            (root / "sample" / "config.lua").write_text("return 42", encoding="utf-8")
            bootstrap = ROOT / "reference" / "mwmanager-menu" / "bootstrap" / "main.lua"
            script = f"dofile([[{bootstrap}]]); assert(require('sample.config') == 42)"
            result = subprocess.run([str(LUAJIT), "-"], input=script, cwd=temp, capture_output=True,
                                    text=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_suite_pages_go_under_one_entry_and_other_mods_keep_theirs(self):
        if not LUAJIT.is_file():
            self.skipTest("needs tools/luajit")
        import mwmanager_upstream

        with tempfile.TemporaryDirectory() as temp:
            data = Path(temp) / "Data Files"
            (data / "MWSE").mkdir(parents=True)
            with mwmanager_upstream.use_manager_dir(Path(temp) / "manager") as scanner:
                self.assertEqual(scanner.install_mwse_lua_guards(SimpleNamespace(data_dir=str(data), dry_run=False)), 0)
            out = subprocess.run([str(LUAJIT), str(Path(__file__).with_name("unified_menu_driver.lua"))],
                                 cwd=temp, capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        lines = out.stdout.splitlines()
        # Unrelated and personal mods keep their own entries.
        self.assertEqual([ln for ln in lines if ln.startswith("registered")],
                         ["registered Other Mod", "registered Standalone Mod", "registered MW Conflict Tools"])
        # tabs (labelled "Save Guard" and "Doubled Objects") in the suite's order (mwsaveguard is listed before
        # mwcollide), the first one open; the tooltip names the mod's registered name
        self.assertIn("tabs 2 Save Guard Doubled Objects", lines)
        self.assertIn("open tab state 4 nil", lines)
        self.assertIn("tooltip Open mwsaveguard settings.", lines)
        # opening shows the first mod's own page; switching closes it (its own save) and shows the second;
        # closing the menu closes the page that is open
        flow = [ln for ln in lines if ln.split()[0] in ("create", "close")]
        self.assertEqual(flow, ["create mwsaveguard", "close mwsaveguard", "create Doubled Objects",
                                "close Doubled Objects"])
        self.assertIn("search true false", lines)


if __name__ == "__main__":
    unittest.main()
