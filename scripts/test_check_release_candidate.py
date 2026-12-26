"""Regression tests for the archive publication preflight."""

from contextlib import redirect_stdout
import io
import json
import subprocess
from unittest.mock import patch

import check_release_candidate as release
from archive_linkage import RADIX, REQUEST, load_json, sha256
from test_materialize_archive import BUILD_COMMIT, BUILDER, DATA_USE_FILE, StagedExperiment
from verify_radix_scope import RELEASED_PACKAGE_SHA256


class ReleaseCandidateTest(StagedExperiment):
    archive_commit = "a" * 40
    builder_workflow = BUILDER
    builder_commit = BUILD_COMMIT

    def setUp(self):
        super().setUp()
        native = self.enterContext(patch.object(release, "subprocess"))
        native.check_output.return_value = self.archive_commit + "\n"
        self.attestation = native.run
        self.enterContext(patch("materialize_archive.subprocess.run", side_effect=self.compile_receipt))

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
            ],
            check=True,
            timeout=120,
        )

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
