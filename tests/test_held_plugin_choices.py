"""A chosen root plugin waiting on a missing master stays at the package root."""
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mock_fomod  # noqa: E402


def _sub(tag, data):
    return tag + struct.pack("<I", len(data)) + data


def _record(rtype, body):
    return rtype + struct.pack("<I", len(body)) + b"\x00" * 8 + body


def make_plugin(path, masters):
    header = _sub(b"HEDR", struct.pack("<fI", 1.3, 0) + b"\x00" * 288 + struct.pack("<I", 0))
    for master in masters:
        header += _sub(b"MAST", master.encode() + b"\x00") + _sub(b"DATA", struct.pack("<Q", 0))
    path.write_bytes(_record(b"TES3", header))
    return path


class HeldPluginChoiceStaysAtRoot(unittest.TestCase):
    def test_process_staging_does_not_park_a_chosen_plugin_that_is_still_held(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            package = root / "stage" / "Region Patch"
            package.mkdir(parents=True)
            waiting = package / "Needs Extra Master.esp"
            leftover = package / "Other Plugin.esp"
            make_plugin(waiting, ["Morrowind.esm", "ExtraMaster.esm"])
            make_plugin(leftover, ["Morrowind.esm"])
            data = root / "game" / "Data Files"
            data.mkdir(parents=True)
            (data / "Morrowind.esm").write_bytes(b"esm")
            records = mock_fomod._discover_plugin_choices(package, {"morrowind.esm"})
            self.assertEqual(len(records), 2)
            chosen_item = next(item for item in records if item["payload_files"]
                               and Path(next(iter(item["payload_files"].values()))).name == waiting.name)
            self.assertIn("extramaster.esm", {name.casefold() for name in chosen_item["missing_masters"]})
            chosen = {chosen_item["key"]}
            self.assertEqual(mock_fomod.held_options(records, chosen, {"morrowind.esm"}), chosen)
            with mock.patch("nexus_updates.check_and_offer_update", return_value=False), mock.patch.object(mock_fomod, "_show_selector", return_value=chosen):
                mock_fomod.process_staging(package.parent, data, root / "outputs")
            self.assertTrue(waiting.is_file(), "chosen held plugin must stay at the package root")
            parked = package / "Extras" / package.name / "unused-at-install" / leftover.name
            self.assertTrue(parked.is_file(), "the unselected plugin is parked as unused")
            self.assertFalse(leftover.exists())
            journal = (root / "outputs" / "mwmanager_compatibility_journal.json")
            # held is still recorded so a later pass can note that the master arrived
            entry = __import__("json").loads(journal.read_text(encoding="utf-8"))
            mod = next(iter(entry["mods"].values()))
            self.assertEqual(set(mod["held"]), chosen)


if __name__ == "__main__":
    unittest.main()
