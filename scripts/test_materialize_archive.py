"""Validate materialization without a hosted push or scientific execution."""
import json
import hashlib
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from materialize_archive import CHECKSUM, GENERATED, METADATA, REPLAY, VERIFICATION, materialize
from archive_linkage import COMPILER, RECIPE, REQUEST, REQUIREMENTS
from verify_archive import sha256, verify_experiment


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


def request_record(experiment, study, package, lineage):
    return {
        "schemaVersion": 2, "experimentId": experiment.name, "studyId": study, "lineage": lineage,
        "requestedAction": "publish-reviewed-compiled-experiment-release",
        "canonicalPackageSha256": sha256(package), "offlineReplayReceiptSha256": sha256(experiment / REPLAY),
        "sourceRecipeSha256": sha256(experiment / RECIPE),
    }


class MaterializationTests(unittest.TestCase):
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

    def test_stages_metadata_for_verified_package_and_preserves_replay(self):
        replay = self.replay.read_bytes()
        with patch.dict(os.environ, {"GH_TOKEN": "synthetic", "GITHUB_TOKEN": "synthetic"}), \
                patch("materialize_archive.subprocess.run", side_effect=self.compile_receipt):
            self.stage()
            self.assertEqual(verify_experiment(self.experiment), [])
        self.assertEqual((self.experiment / CHECKSUM).read_text(), f"{sha256(self.package)}  frozen.zip\n")
        self.assertEqual(self.replay.read_bytes(), replay)
        self.assertTrue((self.experiment / VERIFICATION).is_file())
        self.assertEqual((self.experiment / REQUEST).read_bytes(), self.request.read_bytes())
        with self.assertRaisesRegex(ValueError, "already exists"):
            self.stage()

    def test_rejects_wrong_request_and_digest_before_compiler(self):
        for changes in ({"experimentId": "other-v2"}, {"canonicalPackageSha256": "a" * 64},
                        {"offlineReplayReceiptSha256": "b" * 64}, {"sourceRecipeSha256": "f" * 64},
                        {"schemaVersion": True}, {"schemaVersion": 1}):
            with self.subTest(changes=changes), patch("materialize_archive.subprocess.run") as compiler:
                self.write_request(**changes)
                with self.assertRaises(ValueError):
                    self.stage()
                compiler.assert_not_called()
        self.assertFalse(any((self.experiment / path).exists() for path in GENERATED))

    def test_compiler_failure_or_nonmatching_replay_yields_no_outputs(self):
        with patch("materialize_archive.subprocess.run", side_effect=subprocess.CalledProcessError(1, "verify")):
            with self.assertRaises(subprocess.CalledProcessError):
                self.stage()
        self.replay.write_text('{"status":"failed"}\n')
        self.write_request()
        with patch("materialize_archive.subprocess.run", side_effect=self.compile_receipt):
            with self.assertRaisesRegex(ValueError, "offline replay receipt is not matched"):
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
