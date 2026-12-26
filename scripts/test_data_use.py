"""Exercise source-declared use decisions with synthetic evidence and no release."""
import json
from unittest.mock import patch

from archive_linkage import GENERATED, LINKAGE, REQUEST, load_json, sha256
from test_materialize_archive import DATA_USE_FILE, StagedExperiment, synthetic_decisions
from verify_archive import verify_experiment


class DataUseTests(StagedExperiment):
    def setUp(self):
        super().setUp()
        self.path = self.experiment / DATA_USE_FILE
        self.declaration = load_json(self.path)

    def reject(self):
        with patch("materialize_archive.subprocess.run") as compiler, self.assertRaises(ValueError):
            self.stage()
        compiler.assert_not_called()
        self.assertFalse(any((self.experiment / member).exists() for member in GENERATED))

    def test_missing_or_byte_different_source_evidence_stops_before_compiler(self):
        raw = self.path.read_bytes()
        self.path.unlink()
        self.reject()
        self.path.write_bytes(raw + b"\n")
        self.reject()
        self.path.write_bytes(raw.replace(b"{", b'{"privacy":"restricted",', 1))
        self.write_request()
        self.reject()
        self.path.write_bytes(raw + b" " * (16 * 1024))
        self.write_request()
        self.reject()

    def test_source_declaration_alone_cannot_supply_missing_review_decisions(self):
        original = load_json(self.request)
        summary = original["dataUse"]
        for field in summary:
            with self.subTest(field=field):
                self.write_request(dataUse={k: v for k, v in summary.items() if k != field})
                self.reject()
        del original["dataUse"]
        self.request.write_bytes(json.dumps(original).encode())
        self.reject()

    def test_adverse_findings_and_different_reuse_choices_survive_materialization(self):
        summary = synthetic_decisions()
        summary["actions"].update({"evaluate": "deny", "ai-augment": "allow", "ai-training": "deny",
                                   "generative-ai-training": "review", "derive": "allow"})
        summary["decontamination"] = "overlap-reported"
        self.path.write_bytes(json.dumps({**self.declaration, **summary}).encode())
        reviewed = {**summary, "evidenceSha256": sha256(self.path)}
        self.write_request(dataUse=reviewed)
        with patch("materialize_archive.subprocess.run", side_effect=self.compile_receipt):
            self.stage()
            self.assertEqual(verify_experiment(self.experiment), [])
        self.assertEqual(load_json(self.experiment / REQUEST)["dataUse"], reviewed)

    def test_evidence_must_identify_the_exact_release_even_after_repinning(self):
        for change in ({"schemaVersion": True}, {"scope": "selected-attempt"}, {"experimentId": "sibling"},
                       {"studyId": "other"}, {"packageSha256": "f" * 64}, {"recipeSha256": "e" * 64},
                       {"publicationAuthorized": True}, {"sourceAuthority": None},
                       {"decontamination": "overlap-reported"}, {"privacy": "public-no-personal-data"},
                       {"actions": {**self.declaration["actions"], "ai-training": "allow"}},
                       {"actions": {**self.declaration["actions"], "ai-augment": "allow"}},
                       {"sourceAuthority": {**self.declaration["sourceAuthority"], "commit": "d" * 40}}):
            with self.subTest(change=change):
                self.path.write_bytes(json.dumps({**self.declaration, **change}).encode())
                self.write_request()
                self.reject()

    def test_even_matching_records_cannot_omit_decisions_or_authorize_restricted_publication(self):
        decisions = synthetic_decisions()
        actions = decisions["actions"]
        authority = decisions["sourceAuthority"]
        cases = [
            {"privacy": "private"}, {"retention": "temporary"}, {"decontamination": True},
            {"publicationAuthorized": True}, {"actions": {**actions, "reuse": "allow"}},
            {"sourceAuthority": {**authority, "repository": "https://example.invalid/source"}},
            {"sourceAuthority": {**authority, "commit": "0" * 40}},
            {"sourceAuthority": {**authority, "path": "../review.json"}},
            {"sourceAuthority": {**authority, "path": "C:\\private.json"}},
        ]
        for key in actions:
            cases.append({"actions": {k: v for k, v in actions.items() if k != key}})
            cases.append({"actions": {**actions, key: True}})
        for key in ("publish", "distribute", "retain"):
            for decision in ("review", "deny"):
                cases.append({"actions": {**actions, key: decision}})
        for change in cases:
            with self.subTest(change=change):
                self.path.write_bytes(json.dumps({**self.declaration, **change}).encode())
                self.write_request(dataUse={**decisions, **change, "evidenceSha256": sha256(self.path)})
                self.reject()

    def test_source_substitution_after_preview_leaves_no_generated_files(self):
        def change_input(*args, **kwargs):
            self.path.write_bytes(self.path.read_bytes() + b" ")
            return self.compile_receipt(*args, **kwargs)

        with patch("materialize_archive.subprocess.run", side_effect=change_input) as compiler:
            with self.assertRaisesRegex(ValueError, "data.use"):
                self.stage()
            self.assertEqual(compiler.call_count, 2)
        self.assertFalse(any((self.experiment / member).exists() for member in GENERATED))

    def test_rewriting_all_retained_pins_cannot_replace_the_reviewed_request(self):
        with patch("materialize_archive.subprocess.run", side_effect=self.compile_receipt):
            self.stage()
        declaration = self.declaration
        declaration["actions"]["generative-ai-training"] = "allow"
        self.path.write_bytes(json.dumps(declaration).encode())
        request = self.experiment / REQUEST
        review = load_json(request)
        review["dataUse"].update(evidenceSha256=sha256(self.path), actions=declaration["actions"])
        request.write_bytes(json.dumps(review).encode())
        linkage = self.experiment / LINKAGE
        linkage.write_bytes(json.dumps({**load_json(linkage), "releaseRequestSha256": sha256(request)}).encode())
        with patch("archive_linkage.inspect_package") as compiler:
            self.assertIn("reviewed checkout", "\n".join(verify_experiment(self.experiment)))
            compiler.assert_not_called()
