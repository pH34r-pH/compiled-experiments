"""Terminal release status is separate from immutable package identity."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from archive_linkage import release_lifecycle
from verify_archive import _relationships


class ReleaseLifecycleStatusTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / "sample-v1"
        (self.root / "receipts").mkdir(parents=True)
        self.package = "a" * 64
        self.record = {
            "schemaVersion": 1, "experimentId": self.root.name, "packageSha256": self.package,
            "date": "2026-12-01", "state": "retracted", "decisionSha256": "b" * 64,
        }

    def write(self, name="2026-12-01-release-status.json", record=None):
        path = self.root / "receipts" / name
        path.write_text(json.dumps(self.record if record is None else record), encoding="utf-8")
        return path

    def test_absent_status_is_active_and_keeps_package_identity(self):
        self.assertEqual(release_lifecycle(self.root, self.package),
                         {"state": "active", "packageSha256": self.package})
        self.assertEqual(_relationships(self.root, self.package)["packageSha256"], self.package)
        self.assertEqual(_relationships(self.root, self.package)["releaseLifecycle"]["state"], "active")

    def test_terminal_status_is_reported_separately_from_byte_verification(self):
        self.write()
        relationship = _relationships(self.root, self.package)
        self.assertEqual(relationship["packageSha256"], self.package)
        self.assertEqual(relationship["releaseLifecycle"], {
            "experimentId": self.root.name, "packageSha256": self.package, "date": "2026-12-01",
            "state": "retracted", "decisionSha256": "b" * 64,
        })
        superseded = {**self.record, "state": "superseded", "successorPackageSha256": "c" * 64}
        self.write(record=superseded)
        self.assertEqual(release_lifecycle(self.root, self.package)["successorPackageSha256"], "c" * 64)

    def test_mismatched_and_malformed_terminal_records_fail_closed(self):
        changes = (
            {"schemaVersion": True}, {"state": []},
            {"experimentId": "other"}, {"packageSha256": "d" * 64}, {"date": "2026-02-30"},
            {"decisionSha256": "not-a-digest"}, {"state": "active"},
            {"state": "superseded"},
            {"state": "superseded", "successorPackageSha256": self.package},
            {"successorPackageSha256": "c" * 64},
        )
        for change in changes:
            with self.subTest(change=change):
                self.write(record={**self.record, **change})
                with self.assertRaises(ValueError):
                    release_lifecycle(self.root, self.package)

    def test_duplicate_and_conflicting_statuses_are_rejected(self):
        self.write()
        self.write("2026-12-02-release-status.json", {**self.record, "date": "2026-12-02"})
        with self.assertRaisesRegex(ValueError, "Duplicate or conflicting"):
            release_lifecycle(self.root, self.package)

    def test_invalid_calendar_date_is_not_a_terminal_record(self):
        self.write("2026-02-30-release-status.json", {**self.record, "date": "2026-02-30"})
        with self.assertRaisesRegex(ValueError, "Invalid release status date"):
            release_lifecycle(self.root, self.package)

    def test_reserved_status_in_a_nested_directory_is_rejected(self):
        (self.root / "receipts/nested").mkdir()
        self.write("nested/2026-12-01-release-status.json")
        with self.assertRaisesRegex(ValueError, "receipt path"):
            release_lifecycle(self.root, self.package)

    def test_duplicate_json_fields_are_rejected_by_the_strict_reader(self):
        path = self.root / "receipts/2026-12-01-release-status.json"
        path.write_text(
            '{"schemaVersion":1,"schemaVersion":1,"experimentId":"sample-v1",'
            '"packageSha256":"' + self.package + '","date":"2026-12-01",'
            '"state":"retracted","decisionSha256":"' + "b" * 64 + '"}',
            encoding="utf-8",
        )
        with self.assertRaisesRegex(ValueError, "Duplicate JSON field"):
            release_lifecycle(self.root, self.package)

    def test_reserved_suffix_is_validated_even_after_rename(self):
        self.write("2026-12-01-renamed-release-status.json")
        with self.assertRaisesRegex(ValueError, "receipt path"):
            release_lifecycle(self.root, self.package)
        (self.root / "receipts/2026-12-01-renamed-release-status.json").unlink()
        self.write("2026-12-01-release-status.JSON")
        with self.assertRaisesRegex(ValueError, "receipt path"):
            release_lifecycle(self.root, self.package)


if __name__ == "__main__":
    unittest.main()
