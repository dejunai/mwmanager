"""Mutually exclusive mods are declared in mock FOMOD notes and keyed by Nexus id."""
import io
import json
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import exclusive_mods
import plugin_install


USER_LINE = "Impact Sounds 2.5 replaces Character Sound Overhaul - enable only one"
CSO_ID = 49654
IS_ID = 52747


def _write_zip(path: Path, members: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as archive:
        for name, payload in members.items():
            archive.writestr(name, payload)
    return path


class ExclusiveNotesTests(unittest.TestCase):
    def test_shipped_notes_declare_impact_sounds_replaces_cso(self):
        notes = Path(__file__).resolve().parents[1] / "mock_fomod_notes.json"
        data = json.loads(notes.read_text(encoding="utf-8"))
        impact = next(mod for mod in data["mods"] if mod.get("nexus_id") == IS_ID)
        cso = next(mod for mod in data["mods"] if mod.get("nexus_id") == CSO_ID)
        self.assertEqual(impact["name"], "Impact Sounds")
        self.assertEqual(cso["name"], "Character Sound Overhaul")
        peer = impact["replaces"][0]
        self.assertEqual(peer["nexus_id"], CSO_ID)
        self.assertEqual(peer["message"], USER_LINE)
        self.assertIn("complete remake", peer["detail"])
        self.assertEqual(cso["incompatible"][0]["nexus_id"], IS_ID)
        self.assertEqual(cso["incompatible"][0]["message"], USER_LINE)

    def test_shipped_pairs_are_keyed_by_nexus_id(self):
        pairs = exclusive_mods.load_exclusive_pairs()
        match = [pair for pair in pairs if pair["ids"] == frozenset({CSO_ID, IS_ID})]
        self.assertEqual(len(match), 1)
        self.assertEqual(match[0]["message"], USER_LINE)
        self.assertIn("176", match[0]["detail"])
        self.assertTrue(match[0]["replaces"])


class ExclusiveConflictTests(unittest.TestCase):
    def test_both_ids_return_the_user_line(self):
        conflicts = exclusive_mods.exclusive_conflicts([
            {"nexus_id": IS_ID, "name": "Impact Sounds 2.5"},
            {"nexus_id": CSO_ID, "name": "Character Sound Overhaul"},
        ])
        self.assertEqual([c["message"] for c in conflicts], [USER_LINE])
        self.assertEqual(conflicts[0]["ids"], {CSO_ID, IS_ID})

    def test_one_id_alone_is_not_a_conflict(self):
        self.assertEqual(exclusive_mods.exclusive_conflicts([{"nexus_id": IS_ID}]), [])
        self.assertEqual(exclusive_mods.exclusive_conflicts([{"nexus_id": CSO_ID}]), [])
        self.assertEqual(exclusive_mods.exclusive_conflicts([]), [])

    def test_similar_names_without_the_ids_do_not_match(self):
        self.assertEqual(
            exclusive_mods.exclusive_conflicts([
                {"nexus_id": 11111, "name": "Impact Sounds Remix"},
                {"nexus_id": 22222, "name": "Character Sound Overhaul"},
            ]),
            [],
        )

    def test_generic_notes_declaration_is_honored(self):
        with tempfile.TemporaryDirectory() as tmp:
            notes = Path(tmp) / "notes.json"
            notes.write_text(json.dumps({
                "mods": [{
                    "name": "Mod A",
                    "nexus_id": 101,
                    "options": {},
                    "incompatible": [{
                        "name": "Mod B",
                        "nexus_id": 202,
                        "message": "Mod A and Mod B are incompatible - enable only one",
                        "detail": "Shared hooks.",
                    }],
                }]
            }), encoding="utf-8")
            conflicts = exclusive_mods.exclusive_conflicts(
                [{"nexus_id": 101}, {"nexus_id": 202, "name": "Mod B"}],
                notes=notes,
            )
            self.assertEqual(len(conflicts), 1)
            self.assertEqual(conflicts[0]["message"], "Mod A and Mod B are incompatible - enable only one")
            self.assertEqual(conflicts[0]["ids"], {101, 202})
            self.assertEqual(
                exclusive_mods.exclusive_conflicts([{"nexus_id": 101}], notes=notes),
                [],
            )

    def test_user_line_goes_to_stdout_and_detail_to_the_log(self):
        conflicts = exclusive_mods.exclusive_conflicts([CSO_ID, IS_ID])
        buf = io.StringIO()
        with redirect_stdout(buf):
            exclusive_mods.log_exclusive_conflicts(conflicts)
        text = buf.getvalue()
        self.assertIn(USER_LINE, text)
        self.assertTrue(any(line.startswith("MWMANAGER-DETAIL:") for line in text.splitlines()))
        self.assertIn("Neither was disabled", text)
        # The WAV / hook explanation is not the user-facing line
        user_lines = [line for line in text.splitlines() if not line.startswith("MWMANAGER-DETAIL:")]
        self.assertEqual(user_lines, [USER_LINE])


class ExclusiveScanTests(unittest.TestCase):
    def _scan(self, root: Path, names_and_members):
        downloads = root / "downloads"
        for name, members in names_and_members:
            _write_zip(downloads / name, members)
        with mock.patch.object(plugin_install, "_archive_esm_masters", return_value=([], None)):
            buf = io.StringIO()
            with redirect_stdout(buf):
                items = plugin_install.scan_archives(downloads, root)
        return items, buf.getvalue()

    def test_scan_marks_both_pluginless_archives_without_dropping_either(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            items, log = self._scan(root, [
                ("Character Sound Overhaul-49654-2-5-1234567.zip", {
                    "MWSE/mods/Character Sound Overhaul/main.lua": b"return",
                    "Sound/CSO/foot.wav": b"RIFF",
                }),
                ("Impact Sounds-52747-2-5-7654321.zip", {
                    "MWSE/mods/Impact Sounds/main.lua": b"return",
                    "MWSE/mods/4NM/main.lua": b"return",
                    "Sound/4NM/foot.wav": b"RIFF",
                }),
            ])
            self.assertEqual(len(items), 2)
            ids = {str(item.get("nexus_mod_id")) for item in items}
            self.assertEqual(ids, {"49654", "52747"})
            for item in items:
                self.assertTrue(item["blocked"], item)
                self.assertTrue(item.get("exclusive_conflict"), item)
                self.assertEqual(item["problem"], USER_LINE)
            self.assertIn(USER_LINE, log)
            self.assertIn("MWMANAGER-DETAIL:", log)
            self.assertIn("Neither was disabled", log)

    def test_scan_of_impact_sounds_is_blocked_when_cso_is_already_deployed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plugin_install._write_deployment_state(root, {"version": 1, "deployments": [{
                "id": "already",
                "label": "Character Sound Overhaul-49654-2-5-1234567.zip",
                "nexus_mod_id": "49654",
                "staging_package": str(root / "staging" / "plugins" / "Character Sound Overhaul-49654"),
            }]})
            items, log = self._scan(root, [
                ("Impact Sounds-52747-2-5-7654321.zip", {
                    "MWSE/mods/Impact Sounds/main.lua": b"return",
                    "Sound/4NM/foot.wav": b"RIFF",
                }),
            ])
            self.assertEqual(len(items), 1)
            self.assertEqual(str(items[0]["nexus_mod_id"]), "52747")
            self.assertTrue(items[0]["blocked"])
            self.assertTrue(items[0]["exclusive_conflict"])
            self.assertEqual(items[0]["problem"], USER_LINE)
            self.assertIn(USER_LINE, log)

    def test_scan_of_only_impact_sounds_is_not_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            items, log = self._scan(root, [
                ("Impact Sounds-52747-2-5-7654321.zip", {
                    "MWSE/mods/Impact Sounds/main.lua": b"return",
                    "Sound/4NM/foot.wav": b"RIFF",
                }),
            ])
            self.assertEqual(len(items), 1)
            self.assertFalse(items[0]["blocked"], items[0].get("problem"))
            self.assertFalse(items[0].get("exclusive_conflict"))
            self.assertNotIn(USER_LINE, log)

    def test_staged_peer_folder_is_enough_to_block_the_incoming_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            staged = root / "staging" / "plugins" / "Character Sound Overhaul-49654"
            staged.mkdir(parents=True)
            items, log = self._scan(root, [
                ("Impact Sounds-52747-2-5-7654321.zip", {
                    "MWSE/mods/Impact Sounds/main.lua": b"return",
                    "Sound/4NM/foot.wav": b"RIFF",
                }),
            ])
            self.assertEqual(len(items), 1)
            self.assertTrue(items[0]["blocked"])
            self.assertEqual(items[0]["problem"], USER_LINE)
            self.assertIn(USER_LINE, log)

    def test_extract_refuses_an_exclusive_conflict_and_does_not_drop_the_item(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            items, _log = self._scan(root, [
                ("Character Sound Overhaul-49654-2-5-1234567.zip", {
                    "Sound/CSO/foot.wav": b"RIFF",
                }),
                ("Impact Sounds-52747-2-5-7654321.zip", {
                    "Sound/4NM/foot.wav": b"RIFF",
                }),
            ])
            self.assertEqual(len(items), 2)
            dest = root / "staging" / "impact"
            with self.assertRaises(Exception) as raised:
                plugin_install.extract_archive(items[0], dest, root)
            self.assertIn("enable only one", str(raised.exception).lower() + str(items[0]["problem"]).lower())
            self.assertEqual(len(items), 2)
            self.assertTrue(all(item.get("exclusive_conflict") for item in items))


class ExclusiveDeployNoticeTests(unittest.TestCase):
    def test_notice_is_the_one_user_line_not_a_path_review(self):
        title, body = plugin_install.blocked_deploy_notice([
            {"archive": "Impact Sounds-52747-2-5-7654321.zip",
             "problem": USER_LINE, "exclusive_conflict": True},
            {"archive": "Character Sound Overhaul-49654-2-5-1234567.zip",
             "problem": USER_LINE, "exclusive_conflict": True},
        ])
        self.assertEqual(title, "Incompatible mods")
        self.assertEqual(body, USER_LINE)
        self.assertNotIn("paths are reviewed", body)
        self.assertNotIn("required masters", body.lower())


if __name__ == "__main__":
    unittest.main()
