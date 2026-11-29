"""Deploy-blocked dialog text follows the actual problem, not a generic path review."""
import unittest

from plugin_install import blocked_deploy_notice


class BlockedDeployNotice(unittest.TestCase):
    def test_missing_masters_do_not_mention_path_review(self):
        title, body = blocked_deploy_notice([
            {"archive": r"C:\\dl\\EstrangedSpirits.zip",
             "problem": "Missing required master(s): tr_mainland.esm"},
        ])
        self.assertEqual(title, "Missing required masters")
        self.assertIn("required masters are installed", body)
        self.assertNotIn("paths are reviewed", body)
        self.assertIn("EstrangedSpirits.zip: Missing required master(s): tr_mainland.esm", body)

    def test_path_problems_still_ask_for_a_path_review(self):
        title, body = blocked_deploy_notice([
            {"archive": "LongPaths.7z", "problem": "Payload path exceeds the Windows limit"},
        ])
        self.assertEqual(title, "Archive needs review")
        self.assertIn("paths are reviewed", body)
        self.assertIn("LongPaths.7z: Payload path exceeds the Windows limit", body)

    def test_mixed_problems_use_a_neutral_lead(self):
        title, body = blocked_deploy_notice([
            {"archive": "Quest.7z", "problem": "Missing required master(s): oaab_data.esm"},
            {"archive": "Risky.7z", "problem": "Archive contains symbolic links or junctions: foo"},
        ])
        self.assertEqual(title, "Archives cannot be deployed")
        self.assertNotIn("paths are reviewed", body)
        self.assertIn("Quest.7z", body)
        self.assertIn("Risky.7z", body)

    def test_exclusive_mods_are_not_a_path_review(self):
        line = "Impact Sounds 2.5 replaces Character Sound Overhaul - enable only one"
        title, body = blocked_deploy_notice([
            {"archive": "Impact Sounds-52747-2-5-7654321.zip",
             "problem": line, "exclusive_conflict": True},
            {"archive": "Character Sound Overhaul-49654-2-5-1234567.zip",
             "problem": line, "exclusive_conflict": True},
        ])
        self.assertEqual(title, "Incompatible mods")
        self.assertEqual(body, line)
        self.assertNotIn("paths are reviewed", body)


    def test_utility_archives_are_not_a_path_review(self):
        title, body = blocked_deploy_notice([
            {"archive": "Vurt Breezify V1.0.zip",
             "problem": "Breezify belongs in the Morrowind root; root utility deployment is not available yet.",
             "utility_route": "root"},
        ])
        self.assertEqual(title, "Standalone utility")
        self.assertIn("standalone utilities", body)
        self.assertNotIn("paths are reviewed", body)

    def test_payload_archives_are_not_a_path_review(self):
        title, body = blocked_deploy_notice([
            {"archive": "Helper.zip",
             "problem": "Helper.zip contains a Morrowind plugin or game assets plus executable, library, or script files: uninstall.bat. You can approve all of it, decline the archive, or install without those files.",
             "blocked_payloads": ["uninstall.bat"],
             "payload_kind": "plugin"},
        ])
        self.assertEqual(title, "Archive contains programs or scripts")
        self.assertIn("install without the executable files", body)
        self.assertNotIn("paths are reviewed", body)


if __name__ == "__main__":
    unittest.main()
