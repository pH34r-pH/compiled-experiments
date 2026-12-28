"""Regression tests for the archive publication preflight."""

import io
import json
import subprocess
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import check_release_candidate as release
from archive_linkage import LINKAGE, RADIX, REQUEST, load_json, sha256
from test_materialize_archive import (
    BUILD_COMMIT,
    BUILDER,
    DATA_USE_FILE,
    StagedExperiment,
)
from verify_radix_scope import RELEASED_PACKAGE_SHA256


def verified_attestation(command, **_kwargs):
    digest = sha256(Path(command[3]))
    signer = command[command.index("--signer-workflow") + 1]
    builder_commit = command[command.index("--signer-digest") + 1]
    repo, path = signer.split("/", 1)
    statement = {"predicateType": "https://slsa.dev/provenance/v1",
                 "subject": [{"name": "package.zip", "digest": {"sha256": digest}}],
                 "predicate": {"buildDefinition": {
                     "externalParameters": {"workflow": {"repository": f"https://github.com/{repo}",
                                                           "path": path, "ref": "refs/heads/main"}},
                     "resolvedDependencies": [{"uri": f"git+https://github.com/{repo}@refs/heads/main",
                                                "digest": {"gitCommit": builder_commit}}]}}}
    return SimpleNamespace(stdout=json.dumps([{"verificationResult": {"statement": statement}}]))


class ReleaseCandidateTest(StagedExperiment):
    archive_commit = "a" * 40
    builder_workflow = BUILDER
    builder_commit = BUILD_COMMIT

    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(release, "check_reviewed_files"))
        native = self.enterContext(patch.object(release, "subprocess"))
        native.check_output.return_value = self.archive_commit + "\n"
        self.attestation = native.run
        self.attestation.side_effect = self.verified_provenance
        self.enterContext(patch("materialize_archive.subprocess.run", side_effect=self.compile_receipt))

    def verified_provenance(self, command, **_kwargs):
        return verified_attestation(command)

    def check(self, **changes):
        self.stage()
        values = {
            "experiment_id": self.experiment.name,
            "sha256": sha256(self.package),
            "archive_commit": self.archive_commit,
            "builder_workflow": self.builder_workflow,
            "builder_commit": self.builder_commit,
        }
        with patch.object(release.verify_archive, "EXPERIMENTS", self.experiment.parent):
            release.check_candidate(**(values | changes))

    def test_historical_readback_has_no_grants_or_new_release_authority(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(release.verify_archive.main(inspect_sha256=RELEASED_PACKAGE_SHA256), 0)
        self.assertEqual(json.loads(out.getvalue())["matches"][0]["dataUse"],
                         {"status": "unassessed", "packageSha256": RELEASED_PACKAGE_SHA256})
        with self.assertRaisesRegex(ValueError, "data.use"):
            release.check_candidate(RADIX, RELEASED_PACKAGE_SHA256, self.archive_commit,
                                    self.builder_workflow, self.builder_commit)
        self.attestation.assert_not_called()

    def test_preflight_rechecks_evidence_and_refuses_legacy_requests_before_attestation(self):
        self.stage()
        evidence = self.experiment / DATA_USE_FILE
        request = self.experiment / REQUEST
        args = self.experiment.name, sha256(self.package), self.archive_commit, self.builder_workflow, self.builder_commit
        with patch.object(release.verify_archive, "EXPERIMENTS", self.experiment.parent), \
                patch.object(release.verify_archive, "main", return_value=0):
            evidence.write_bytes(evidence.read_bytes() + b"\n")
            with self.assertRaisesRegex(ValueError, "data.use"):
                release.check_candidate(*args)
            evidence.unlink()
            legacy = load_json(request)
            legacy["schemaVersion"] = 3
            del legacy["dataUse"]
            request.write_bytes(json.dumps(legacy).encode())
            with self.assertRaisesRegex(ValueError, "v4"):
                release.check_candidate(*args)
            self.attestation.assert_not_called()

    def test_verifies_exact_archive_and_pins_upstream_signer(self):
        self.check()
        self.attestation.assert_called_once_with(
            [
                "gh", "attestation", "verify", str(self.package),
                "--repo", "pH34r-pH/experiment-compiler",
                "--signer-workflow", "pH34r-pH/experiment-compiler/.github/workflows/lifecycle.yml",
                "--source-ref", "refs/heads/main",
                "--source-digest", self.builder_commit,
                "--signer-digest", self.builder_commit,
                "--deny-self-hosted-runners",
                "--hostname", "github.com",
                "--predicate-type", "https://slsa.dev/provenance/v1",
                "--format", "json",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=120,
        )

    def test_verified_provenance_must_match_subject_digest(self):
        def wrong_subject(command, **kwargs):
            result = self.verified_provenance(command, **kwargs)
            payload = json.loads(result.stdout)
            payload[0]["verificationResult"]["statement"]["subject"][0]["digest"]["sha256"] = "0" * 64
            return SimpleNamespace(stdout=json.dumps(payload))

        self.attestation.side_effect = wrong_subject
        with self.assertRaisesRegex(ValueError, "does not bind"):
            self.check()

    def test_verified_provenance_must_match_builder_workflow(self):
        def wrong_workflow(command, **kwargs):
            result = self.verified_provenance(command, **kwargs)
            payload = json.loads(result.stdout)
            (payload[0]["verificationResult"]["statement"]["predicate"]["buildDefinition"]
             ["externalParameters"]["workflow"]["path"]) = ".github/workflows/other.yml"
            return SimpleNamespace(stdout=json.dumps(payload))

        self.attestation.side_effect = wrong_workflow
        with self.assertRaisesRegex(ValueError, "does not bind"):
            self.check()

    def test_verified_provenance_must_match_builder_commit(self):
        def wrong_commit(command, **kwargs):
            result = self.verified_provenance(command, **kwargs)
            payload = json.loads(result.stdout)
            (payload[0]["verificationResult"]["statement"]["predicate"]["buildDefinition"]
             ["resolvedDependencies"][0]["digest"]["gitCommit"]) = "0" * 40
            return SimpleNamespace(stdout=json.dumps(payload))

        self.attestation.side_effect = wrong_commit
        with self.assertRaisesRegex(ValueError, "does not bind"):
            self.check()

    def test_wrong_archive_commit_stops_before_signature_check(self):
        with self.assertRaisesRegex(ValueError, "differs from the reviewed commit"):
            self.check(archive_commit="c" * 40)
        self.attestation.assert_not_called()

    def test_wrong_package_digest_stops_before_signature_check(self):
        with self.assertRaisesRegex(ValueError, "differs from the reviewed digest"):
            self.check(sha256="0" * 64)
        self.attestation.assert_not_called()

    def test_unavailable_or_invalid_provenance_blocks_release(self):
        self.attestation.side_effect = subprocess.CalledProcessError(1, ["gh", "attestation", "verify"])
        with self.assertRaises(subprocess.CalledProcessError):
            self.check()

    def test_retracted_or_superseded_package_is_not_release_eligible(self):
        self.stage()
        digest = sha256(self.package)
        common = {"schemaVersion": 1, "experimentId": self.experiment.name, "packageSha256": digest,
                  "date": "2026-12-01", "decisionSha256": "d" * 64}
        records = (
            {**common, "state": "retracted"},
            {**common, "state": "superseded", "successorPackageSha256": "e" * 64},
        )
        with patch.object(release.verify_archive, "EXPERIMENTS", self.experiment.parent), \
                patch.object(release.verify_archive, "main", return_value=0):
            for record in records:
                with self.subTest(state=record["state"]):
                    (self.experiment / "receipts/2026-12-01-release-status.json").write_text(json.dumps(record))
                    args = (self.experiment.name, digest, self.archive_commit, self.builder_workflow, self.builder_commit)
                    with self.assertRaisesRegex(ValueError, record["state"]):
                        release.check_candidate(*args)
        self.attestation.assert_not_called()

    def test_verified_archive_can_report_retraction_without_rewriting_history(self):
        self.stage()
        digest = sha256(self.package)
        out = io.StringIO()
        (self.experiment / "receipts/2026-12-01-release-status.json").write_text(json.dumps({
            "schemaVersion": 1, "experimentId": self.experiment.name, "packageSha256": digest,
            "date": "2026-12-01", "state": "retracted", "decisionSha256": "d" * 64,
        }))
        with patch.object(release.verify_archive, "EXPERIMENTS", self.experiment.parent), redirect_stdout(out):
            self.assertEqual(release.verify_archive.main(inspect_sha256=digest), 0)
        readback = json.loads(out.getvalue())
        self.assertEqual(readback["status"], "verified")
        match, = readback["matches"]
        self.assertEqual(match["releaseLifecycle"]["state"], "retracted")
        self.assertEqual(match["releaseLifecycle"]["packageSha256"], digest)
        self.assertEqual(match["dataUse"]["status"], "source-declared")
        self.assertEqual(sha256(self.package), digest)
        self.attestation.assert_not_called()

    def test_terminal_record_added_during_signature_check_stops_publication(self):
        def retract(*args, **kwargs):
            (self.experiment / "receipts/2026-12-01-release-status.json").write_text(json.dumps({
                "schemaVersion": 1, "experimentId": self.experiment.name, "packageSha256": sha256(self.package),
                "date": "2026-12-01", "state": "retracted", "decisionSha256": "c" * 64,
            }))

        def retract_with_provenance(command, **kwargs):
            retract()
            return self.verified_provenance(command, **kwargs)
        self.attestation.side_effect = retract_with_provenance
        with self.assertRaisesRegex(ValueError, "retracted"):
            self.check()
        self.attestation.assert_called_once()

    def test_source_repository_can_sign_its_compiled_package(self):
        signer = "pH34r-pH/domain-scaling-lab/.github/workflows/example.yml"
        reviewed = load_json(self.request)
        reviewed["cleanRebuild"]["builderWorkflow"] = signer
        self.request.write_bytes(json.dumps(reviewed).encode())
        self.check(builder_workflow=signer)
        command = self.attestation.call_args.args[0]
        self.assertEqual(command[command.index("--repo") + 1], "pH34r-pH/domain-scaling-lab")
        self.assertEqual(command[command.index("--signer-workflow") + 1], signer)

    def test_builder_outside_archive_owner_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "reviewed builder workflow"):
            self.check(builder_workflow="other/experiment-compiler/.github/workflows/lifecycle.yml")
        self.attestation.assert_not_called()


class ReviewedGitTreeTest(StagedExperiment):
    def setUp(self):
        super().setUp()
        with patch("materialize_archive.subprocess.run", side_effect=self.compile_receipt):
            self.stage()
        (self.root / ".zenodo.json").write_text("{}")
        attributes = Path(__file__).resolve().parents[1] / ".gitattributes"
        (self.root / ".gitattributes").write_bytes(attributes.read_bytes())
        hooks = self.root / "empty-hooks"
        hooks.mkdir()
        self.git = ["git", "-c", "core.autocrlf=false", "-c", f"core.hooksPath={hooks}", "-c", "commit.gpgsign=false",
                    "-c", "core.fsmonitor=false", "-c", "user.name=Fixture",
                    "-c", "user.email=fixture@example.invalid"]
        for args in (("init", "-q"), ("add", "-f", "--all"), ("commit", "-qm", "synthetic reviewed archive")):
            subprocess.run([*self.git, *args], cwd=self.root, check=True, capture_output=True)
        self.commit = subprocess.check_output([*self.git, "rev-parse", "HEAD"], cwd=self.root, text=True).strip()
        self.attestation = Mock()
        self.attestation.side_effect = verified_attestation
        self.enterContext(patch.object(release, "subprocess", SimpleNamespace(
            check_output=subprocess.check_output, run=self.attestation)))
        self.enterContext(patch.object(release.verify_archive, "ROOT", self.root))
        self.enterContext(patch.object(release.verify_archive, "EXPERIMENTS", self.experiment.parent))

        def inspect(root, package, digest):
            result = self.compile_receipt(
                ["python", "-P", "-m", "experiment_compiler", "inspect-lineage", str(package),
                 "--expected-sha256", digest, "--recipe", str(root / "source/experiment.json")],
                env={"PYTHONNOUSERSITE": "1"})
            return json.loads(result.stdout)

        self.enterContext(patch("archive_linkage.inspect_package", side_effect=inspect))

    def check(self):
        release.check_candidate(self.experiment.name, sha256(self.package), self.commit, BUILDER, BUILD_COMMIT)

    def change_policy_and_repin(self):
        declaration_path = self.experiment / DATA_USE_FILE
        declaration = load_json(declaration_path)
        declaration["actions"]["ai-training"] = "allow"
        declaration_path.write_text(json.dumps(declaration))
        request = load_json(self.request)
        request["dataUse"]["actions"] = declaration["actions"]
        request["dataUse"]["evidenceSha256"] = sha256(declaration_path)
        raw = json.dumps(request).encode()
        self.request.write_bytes(raw)
        (self.experiment / REQUEST).write_bytes(raw)
        linkage = self.experiment / LINKAGE
        record = load_json(linkage)
        record["releaseRequestSha256"] = sha256(self.request)
        linkage.write_text(json.dumps(record))

    def test_clean_reviewed_tree_passes(self):
        self.check()
        self.attestation.assert_called_once()

    def test_clean_checkout_preserves_reviewed_bytes_with_autocrlf(self):
        checkout = self.root / "fresh-checkout"
        subprocess.run([*self.git, "-c", "core.autocrlf=true", "clone", "--local", "--no-hardlinks",
                        "-q", str(self.root), str(checkout)], cwd=self.root, check=True, capture_output=True)
        directory = checkout / self.experiment.relative_to(self.root)
        self.assertEqual((directory / REQUEST).read_bytes(), self.request.read_bytes())
        release.check_reviewed_files(directory, self.commit)

    def test_coordinated_policy_and_request_changes_cannot_replace_reviewed_tree(self):
        self.change_policy_and_repin()
        with self.assertRaisesRegex(ValueError, "reviewed archive"):
            self.check()
        self.attestation.assert_not_called()

    def test_reviewed_file_change_during_attestation_is_rejected(self):
        def change_during_verify(command, **_kwargs):
            self.change_policy_and_repin()
            return verified_attestation(command)
        self.attestation.side_effect = change_during_verify
        with self.assertRaisesRegex(ValueError, "reviewed archive"):
            self.check()
        self.attestation.assert_called_once()

    def test_unrelated_local_files_are_outside_the_selected_release(self):
        (self.root / "scratch.txt").write_bytes(b"local notes")
        self.check()
        self.attestation.assert_called_once()

    def test_deleted_reviewed_retraction_cannot_restore_release_eligibility(self):
        path = self.experiment / "receipts/2026-12-01-release-status.json"
        path.write_text(json.dumps({
            "schemaVersion": 1, "experimentId": self.experiment.name, "packageSha256": sha256(self.package),
            "date": "2026-12-01", "state": "retracted", "decisionSha256": "d" * 64,
        }))
        subprocess.run([*self.git, "add", "-f", "--", str(path)], cwd=self.root, check=True, capture_output=True)
        subprocess.run([*self.git, "commit", "-qm", "reviewed retraction"], cwd=self.root, check=True, capture_output=True)
        self.commit = subprocess.check_output([*self.git, "rev-parse", "HEAD"], cwd=self.root, text=True).strip()
        path.unlink()
        with self.assertRaisesRegex(ValueError, "reviewed archive"):
            self.check()
        self.attestation.assert_not_called()

    def test_extra_experiment_files_are_not_reviewed(self):
        (self.experiment / "receipts/extra.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "reviewed archive"):
            self.check()
        self.attestation.assert_not_called()
