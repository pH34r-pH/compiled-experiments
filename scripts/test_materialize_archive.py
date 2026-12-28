"""Validate materialization without a hosted push or scientific execution."""
import hashlib
import json
import os
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from archive_linkage import COMPILER, RECIPE, REQUEST, REQUIREMENTS
from materialize_archive import (
    CHECKSUM,
    GENERATED,
    METADATA,
    REPLAY,
    VERIFICATION,
    materialize,
)
from verify_archive import sha256, verify_experiment

REBUILD_FILE = "receipts/clean-rebuild.json"
DATA_USE_FILE = "source/data-use.json"
BUILDER = "pH34r-pH/experiment-compiler/.github/workflows/lifecycle.yml"
BUILD_COMMIT = "b" * 40


def stage_synthetic_rebuild(experiment, package):
    """Source-reported fixture only. No attribution to a real signer or build."""
    recipe = sha256(experiment / RECIPE)
    record = {
        "schemaVersion": 1, "scope": "exact-source-clean-rebuild", "status": "verified",
        "builderSourceCommit": BUILD_COMMIT, "recipe": f"examples/{experiment.name}/experiment.json",
        "recipeSha256": recipe, "compilerModuleSha256": "1" * 64,
        "sourceReconstruction": {"gitExecutableSha256": "2" * 64, "archiveSha256": "3" * 64,
                                 "method": "synthetic fixture"},
        "packageSha256": sha256(package), "packageSizeBytes": package.stat().st_size,
        "environment": {"recipeSha256": recipe, "compilerVersion": "synthetic", "python": "fixture",
                        "zlib": "fixture", "profile": "fixture"},
        "scientificReproduction": "not-run", "publicationAuthorized": False,
    }
    (experiment / REBUILD_FILE).write_bytes(json.dumps(record).encode())


def replay_record(experiment, study, target, digest, path, output):
    """Synthetic relationship fixture only. No experiment is replayed."""
    return {
        "schemaVersion": 2, "status": "matched", "experimentId": experiment.name, "studyId": study,
        "target": target, "packageSha256": digest,
        "comparison": {"kind": "exact-sha256", "path": path, "expectedSha256": output, "observedSha256": output},
        "producer": {"repository": "example/synthetic", "commit": "1" * 40, "entrypoint": "fixtures/synthetic.py"},
        "environment": {"runtime": "synthetic", "platform": "fixture",
                        "requirementsSha256": sha256(experiment / REQUIREMENTS)},
    }


def synthetic_decisions():
    """Exercise separate choices only. No real artifact or owner grants rights."""
    return {
        "sourceAuthority": {"repository": "example/synthetic-owner", "commit": "c" * 40,
                            "path": "review/fixture.json"},
        "actions": {"evaluate": "allow", "ai-augment": "deny", "ai-training": "review", "generative-ai-training": "deny",
                    "derive": "deny", "distribute": "allow", "publish": "allow", "retain": "allow"},
        "privacy": "public-redacted", "retention": "immutable-public-archive",
        "decontamination": "not-assessed",
    }


def stage_synthetic_data_use(experiment, study, package):
    declaration = {
        "schemaVersion": 1, "scope": "released-package", "experimentId": experiment.name,
        "studyId": study, "packageSha256": sha256(package), "recipeSha256": sha256(experiment / RECIPE),
        **synthetic_decisions(),
    }
    (experiment / DATA_USE_FILE).write_bytes(json.dumps(declaration).encode())


def request_record(experiment, study, package, lineage):
    return {
        "schemaVersion": 4, "experimentId": experiment.name, "studyId": study, "lineage": lineage,
        "dataUse": {**synthetic_decisions(), "evidenceSha256": sha256(experiment / DATA_USE_FILE)},
        "cleanRebuild": {"receiptSha256": sha256(experiment / REBUILD_FILE),
                         "recipe": f"examples/{experiment.name}/experiment.json",
                         "builderWorkflow": BUILDER, "builderSourceCommit": BUILD_COMMIT},
        "requestedAction": "publish-reviewed-compiled-experiment-release",
        "canonicalPackageSha256": sha256(package), "offlineReplayReceiptSha256": sha256(experiment / REPLAY),
        "sourceRecipeSha256": sha256(experiment / RECIPE),
    }


class StagedExperiment(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.experiment = self.root / "experiments/sample-v2"
        for directory in ("artifacts", "source", "receipts"):
            (self.experiment / directory).mkdir(parents=True)
        (self.experiment / "README.md").write_text("# Synthetic staging fixture\n")
        (self.experiment / "source/requirements.txt").write_text("# No extra Python requirements\n")
        self.package = self.experiment / "artifacts/frozen.zip"
        self.study = "legacy-study"
        output = b'{"synthetic":true}\n'
        path = "evidence/expected-result.json"
        result_digest = hashlib.sha256(output).hexdigest()
        self.profile = "compiled-experiment-v1"
        self.members = {
            METADATA[0]: {"packageType": "compiled-experiment", "profile": self.profile,
                          "members": [{"path": path, "sha256": result_digest, "size": len(output)}]},
            METADATA[1]: {},
            METADATA[2]: {"experimentId": self.study},
        }
        with ZipFile(self.package, "w") as archive:
            for name, data in self.members.items():
                archive.writestr(name, json.dumps(data))
            archive.writestr(path, output)
        (self.experiment / RECIPE).write_text(json.dumps({"id": self.experiment.name}))
        self.replay = self.experiment / REPLAY
        self.original = replay_record(self.experiment, self.study, "released-package",
                                      sha256(self.package), path, result_digest)
        self.replay.write_text(json.dumps(self.original))
        self.request = self.root / "release-requests/sample-v2.json"
        self.request.parent.mkdir()
        stage_synthetic_rebuild(self.experiment, self.package)
        stage_synthetic_data_use(self.experiment, self.study, self.package)
        self.write_request()

    def write_request(self, **changes):
        self.request.write_text(json.dumps({**request_record(self.experiment, self.study, self.package, None),
                                            **changes}))

    def compile_receipt(self, args, **kwargs):
        self.assertNotIn("GH_TOKEN", kwargs["env"])
        self.assertNotIn("GITHUB_TOKEN", kwargs["env"])
        self.assertEqual(kwargs["env"]["PYTHONNOUSERSITE"], "1")
        self.assertEqual(args[1:4], ["-P", "-m", "experiment_compiler"])
        package = Path(args[5])
        self.assertEqual(args[6:8], ["--expected-sha256", sha256(self.package)])
        self.assertEqual(args[-2:], ["--recipe", str(package.parent.parent / RECIPE)])
        with ZipFile(package) as archive:
            digest = hashlib.sha256(archive.read(METADATA[0])).hexdigest()
        identity = {
            "schemaVersion": 1, "profile": self.profile, "scientificReproduction": "not-run",
            "packageSha256": sha256(package), "packageSizeBytes": package.stat().st_size,
            "manifestSha256": digest, "matchedExpectedPackage": True, "matchedReviewedRecipe": True,
        }
        if args[4] == "verify":
            self.assertEqual(args[8], "--receipt")
            Path(args[9]).write_text(json.dumps({
                **identity, "status": "integrity-verified", "scope": "package-integrity-only",
            }))
            return
        self.assertEqual(args[4], "inspect-lineage")
        report = {
            **identity, "status": "inspected", "scope": "offline-package-lineage", "role": "legacy",
            "relationships": {
                "recipe": {"id": self.experiment.name, "status": "verified", "sha256": sha256(Path(args[-1]))},
                "study": {"id": self.study, "closureId": self.study, "status": "verified"},
            },
        }
        return subprocess.CompletedProcess(args, 0, stdout=json.dumps(report).encode())

    def stage(self):
        materialize(self.root, self.experiment.name, self.request.name)


class MaterializationTests(StagedExperiment):
    def write_terminal_status(self, state):
        record = {
            "schemaVersion": 1, "experimentId": self.experiment.name,
            "packageSha256": sha256(self.package), "date": "2026-12-01",
            "state": state, "decisionSha256": "a" * 64,
        }
        if state == "superseded":
            record["successorPackageSha256"] = "b" * 64
        path = self.experiment / "receipts/2026-12-01-release-status.json"
        path.write_text(json.dumps(record), encoding="utf-8")

    def assert_status_blocks_before_compiler(self):
        with patch("materialize_archive.subprocess.run", side_effect=self.compile_receipt) as compiler:
            with self.assertRaises(ValueError):
                self.stage()
            compiler.assert_not_called()
        self.assertFalse(any((self.experiment / member).exists() for member in GENERATED))

    def test_retracted_status_blocks_materialization_before_compiler(self):
        self.write_terminal_status("retracted")
        self.assert_status_blocks_before_compiler()

    def test_superseded_status_blocks_materialization_before_compiler(self):
        self.write_terminal_status("superseded")
        self.assert_status_blocks_before_compiler()

    def test_malformed_reserved_status_blocks_materialization_before_compiler(self):
        path = self.experiment / "receipts/2026-12-01-renamed-release-status.json"
        path.write_text("{}", encoding="utf-8")
        self.assert_status_blocks_before_compiler()

    def test_status_added_during_preview_blocks_all_generated_files(self):
        def compile_then_retract(args, **kwargs):
            result = self.compile_receipt(args, **kwargs)
            if args[4] == "verify":
                self.write_terminal_status("retracted")
            return result

        with patch("materialize_archive.subprocess.run", side_effect=compile_then_retract) as compiler:
            with self.assertRaises(ValueError):
                self.stage()
            self.assertTrue(compiler.called)
        self.assertFalse(any((self.experiment / member).exists() for member in GENERATED))

    def test_no_source_decisions_cannot_be_promoted_by_a_v3_request(self):
        request = json.loads(self.request.read_bytes())
        request.pop("dataUse", None)
        request["schemaVersion"] = 3
        self.request.write_bytes(json.dumps(request).encode())
        (self.experiment / DATA_USE_FILE).unlink()
        with patch("materialize_archive.subprocess.run", side_effect=self.compile_receipt) as compiler:
            with self.assertRaises(ValueError):
                self.stage()
            compiler.assert_not_called()
        self.assertFalse(any((self.experiment / member).exists() for member in GENERATED))

    def test_no_rebuild_evidence_cannot_be_promoted_by_a_legacy_request(self):
        request = json.loads(self.request.read_bytes())
        request.pop("cleanRebuild", None)
        request["schemaVersion"] = 2
        self.request.write_text(json.dumps(request))
        with patch("materialize_archive.subprocess.run", side_effect=self.compile_receipt) as compiler:
            with self.assertRaises(ValueError):
                self.stage()
            compiler.assert_not_called()
        self.assertFalse(any((self.experiment / member).exists() for member in GENERATED))

    def test_stages_metadata_for_verified_package_and_preserves_replay(self):
        replay = self.replay.read_bytes()
        rebuild = (self.experiment / REBUILD_FILE).read_bytes()
        declaration = (self.experiment / DATA_USE_FILE).read_bytes()
        with patch.dict(os.environ, {"GH_TOKEN": "synthetic", "GITHUB_TOKEN": "synthetic"}), \
                patch("materialize_archive.subprocess.run", side_effect=self.compile_receipt):
            self.stage()
            self.assertEqual(verify_experiment(self.experiment), [])
        self.assertEqual((self.experiment / CHECKSUM).read_text(), f"{sha256(self.package)}  frozen.zip\n")
        self.assertEqual(self.replay.read_bytes(), replay)
        self.assertEqual((self.experiment / REBUILD_FILE).read_bytes(), rebuild)
        self.assertEqual((self.experiment / DATA_USE_FILE).read_bytes(), declaration)
        self.assertTrue((self.experiment / VERIFICATION).is_file())
        self.assertEqual((self.experiment / REQUEST).read_bytes(), self.request.read_bytes())
        with self.assertRaisesRegex(ValueError, "already exists"):
            self.stage()

    def test_rejects_wrong_request_and_digest_before_compiler(self):
        for changes in ({"experimentId": "other-v2"}, {"canonicalPackageSha256": "a" * 64},
                        {"offlineReplayReceiptSha256": "b" * 64}, {"sourceRecipeSha256": "f" * 64},
                        {"schemaVersion": True}, {"schemaVersion": 1}, {"schemaVersion": 2},
                        {"cleanRebuild": None}, {"cleanRebuild": {}}):
            with self.subTest(changes=changes), patch("materialize_archive.subprocess.run") as compiler:
                self.write_request(**changes)
                with self.assertRaises(ValueError):
                    self.stage()
                compiler.assert_not_called()
        self.assertFalse(any((self.experiment / path).exists() for path in GENERATED))

    def test_rebuilt_package_recipe_scope_and_source_must_match_even_with_new_pins(self):
        path = self.experiment / REBUILD_FILE
        receipt = json.loads(path.read_bytes())
        for change in ({"schemaVersion": True}, {"scope": "other"}, {"status": "failed"},
                       {"builderSourceCommit": "a" * 40}, {"recipe": "another.json"},
                       {"recipeSha256": "a" * 64}, {"compilerModuleSha256": "unknown"},
                       {"packageSha256": "0" * 64}, {"packageSizeBytes": True}, {"packageSizeBytes": 1},
                       {"scientificReproduction": "verified"}, {"publicationAuthorized": 0},
                       {"sourceReconstruction": {}}, {"environment": None},
                       {"environment": {**receipt["environment"], "recipeSha256": "c" * 64}}):
            with self.subTest(change=change), patch("materialize_archive.subprocess.run") as compiler:
                path.write_bytes(json.dumps({**receipt, **change}).encode())
                self.write_request()
                with self.assertRaisesRegex(ValueError, "rebuild"):
                    self.stage()
                compiler.assert_not_called()
        self.assertFalse(any((self.experiment / name).exists() for name in GENERATED))

    def test_missing_or_changed_rebuild_is_rejected_before_publication(self):
        path = self.experiment / REBUILD_FILE
        original = path.read_bytes()
        path.unlink()
        with self.assertRaises(ValueError):
            self.stage()
        path.write_bytes(original + b" ")
        with self.assertRaises(ValueError):
            self.stage()
        path.write_bytes(original)
        with patch("materialize_archive.subprocess.run", side_effect=self.compile_receipt):
            self.stage()
            path.write_bytes(original + b" ")
            self.assertTrue(verify_experiment(self.experiment))

    def test_local_recipe_identity_and_builder_cannot_be_replaced_even_in_both_records(self):
        path = self.experiment / REBUILD_FILE
        receipt = json.loads(path.read_bytes())
        original = json.loads(self.request.read_bytes())["cleanRebuild"]
        for changes in ({"recipe": "../outside.json"}, {"recipe": "/absolute.json"},
                        {"recipe": "C:\\outside.json"}, {"recipe": "source//recipe.json"},
                        {"builderWorkflow": "other/source/.github/workflows/lifecycle.yml"},
                        {"builderSourceCommit": "main"}):
            with self.subTest(changes=changes), patch("materialize_archive.subprocess.run") as compiler:
                path.write_bytes(json.dumps({**receipt, **changes}).encode())
                self.write_request(cleanRebuild={**original, **changes, "receiptSha256": sha256(path)})
                with self.assertRaisesRegex(ValueError, "rebuild"):
                    self.stage()
                compiler.assert_not_called()

    def test_release_preflight_requires_the_reviewed_builder_before_native_verification(self):
        import check_release_candidate as release

        with patch("materialize_archive.subprocess.run", side_effect=self.compile_receipt):
            self.stage()
            self.assertEqual(verify_experiment(self.experiment), [])
        commit = "f" * 40
        args = self.experiment.name, sha256(self.package), commit
        with patch.object(release.verify_archive, "EXPERIMENTS", self.experiment.parent), \
                patch.object(release.verify_archive, "main", return_value=0), \
                patch.object(release, "check_reviewed_files") as reviewed_files, \
                patch.object(release.subprocess, "check_output", return_value=commit), \
                patch.object(release.subprocess, "run") as native:
            for workflow, builder in ((BUILDER, "a" * 40), (BUILDER.replace("lifecycle", "other"), BUILD_COMMIT)):
                with self.subTest(workflow=workflow, builder=builder), self.assertRaisesRegex(ValueError, "builder"):
                    release.check_candidate(*args, workflow, builder)
            native.assert_not_called()
            reviewed_files.assert_not_called()
            signer_repo, signer_path = BUILDER.split("/", 1)
            native.return_value.stdout = json.dumps([{"verificationResult": {"statement": {
                "predicateType": "https://slsa.dev/provenance/v1",
                "subject": [{"digest": {"sha256": sha256(self.package)}}],
                "predicate": {"buildDefinition": {
                    "externalParameters": {"workflow": {"repository": f"https://github.com/{signer_repo}",
                                                          "path": signer_path, "ref": "refs/heads/main"}},
                    "resolvedDependencies": [{"uri": f"git+https://github.com/{signer_repo}@refs/heads/main",
                                               "digest": {"gitCommit": BUILD_COMMIT}}]}}}}}])
            release.check_candidate(*args, BUILDER, BUILD_COMMIT)
            native.assert_called_once()
            self.assertEqual(reviewed_files.call_count, 2)
            reviewed_files.assert_called_with(self.experiment, commit)

    def test_compiler_failure_or_nonmatching_replay_yields_no_outputs(self):
        with patch("materialize_archive.subprocess.run", side_effect=subprocess.CalledProcessError(1, "verify")), \
                self.assertRaises(subprocess.CalledProcessError):
            self.stage()
        self.replay.write_text('{"status":"failed"}\n')
        self.write_request()
        with patch("materialize_archive.subprocess.run", side_effect=self.compile_receipt), \
                self.assertRaisesRegex(ValueError, "offline replay receipt is not matched"):
            self.stage()
        self.assertFalse(any((self.experiment / path).exists() for path in GENERATED))

    def test_pinning_an_inconsistent_replay_does_not_authorize_it(self):
        comparison = self.original["comparison"]
        for changes, reason in (
            ({"packageSha256": "0" * 64}, "target"),
            ({"target": "selected-attempt"}, "target"),
            ({"studyId": "different"}, "experiment and study"),
            ({"comparison": {**comparison, "observedSha256": "b" * 64}}, "comparison"),
            ({"comparison": {**comparison, "path": METADATA[1]}}, "comparison"),
            ({"comparison": {**comparison, "kind": "unreviewed"}}, "comparison"),
            ({"producer": None}, "producer"),
            ({"environment": {}}, "environment"),
        ):
            with self.subTest(changes=changes), patch("materialize_archive.subprocess.run", side_effect=self.compile_receipt):
                self.replay.write_text(json.dumps({**self.original, **changes}))
                self.write_request()
                with self.assertRaisesRegex(ValueError, reason):
                    self.stage()
                self.assertFalse(any((self.experiment / path).exists() for path in GENERATED))

    def test_standalone_verifier_rechecks_the_authority_and_all_sidecars(self):
        with patch("materialize_archive.subprocess.run", side_effect=self.compile_receipt):
            self.stage()
            for name in METADATA:
                path = self.experiment / name
                original = path.read_bytes()
                path.write_bytes(b"{ }")
                self.assertIn("canonical ZIP", "\n".join(verify_experiment(self.experiment)))
                path.write_bytes(original)
            self.write_request(studyId="other")
            self.assertIn("reviewed checkout", "\n".join(verify_experiment(self.experiment)))

    def test_duplicate_json_field_is_rejected_before_compiler(self):
        self.request.write_text(self.request.read_text().replace("{", '{"studyId":"conflicting",', 1))
        with patch("materialize_archive.subprocess.run") as compiler, self.assertRaisesRegex(ValueError, "Duplicate"):
            self.stage()
        compiler.assert_not_called()

    def test_publication_gates_share_one_exact_compiler_revision(self):
        workflows = Path(__file__).resolve().parents[1] / ".github/workflows"
        for name in ("verify.yml", "materialize-archive.yml", "publish-release.yml"):
            text = (workflows / name).read_text(encoding="utf-8")
            with self.subTest(name=name):
                if name == "materialize-archive.yml":
                    self.assertIn("ref: ${{ env.COMPILER_REVISION }}", text)
                    pin = json.loads((workflows.parent.parent / "compiler-pin.json").read_text())
                    self.assertEqual(pin["revision"], COMPILER)
                    self.assertEqual(pin["producer_revision"], "f47ac10a8f9b954911518e823bc6a35df06041e7")
                    self.assertIn("$COMPILER_REVISION", text)
                else:
                    self.assertIn("ref: " + COMPILER, text)
                    self.assertIn('test "$(git -C .compiler rev-parse HEAD)" = ' + repr(COMPILER), text)
                self.assertIn("PYTHONPATH: ${{ github.workspace }}/.compiler", text)

    def test_publish_collision_preserves_concurrent_file_and_rolls_back_own_outputs(self):
        target = self.experiment / VERIFICATION
        original = Path.open

        def collide(path, mode="r", *args, **kwargs):
            if path == target and mode == "xb":
                path.write_bytes(b"other writer")
            return original(path, mode, *args, **kwargs)

        with patch("materialize_archive.subprocess.run", side_effect=self.compile_receipt), \
                patch.object(Path, "open", new=collide), self.assertRaises(FileExistsError):
            self.stage()
        self.assertEqual(target.read_bytes(), b"other writer")
        target.unlink()
        self.assertFalse(any((self.experiment / path).exists() for path in GENERATED))


if __name__ == "__main__":
    unittest.main()
