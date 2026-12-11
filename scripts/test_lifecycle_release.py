"""Offline cross-repository tests. Synthetic replay claims never execute research."""
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import verify_archive
from archive_linkage import (
    GENERATED, LINKAGE, METADATA, RADIX, RECIPE, REPLAY, REQUEST, REQUIREMENTS,
    VERIFICATION, load_json, sha256,
)
from materialize_archive import materialize
from test_materialize_archive import replay_record, request_record
from verify_radix_scope import RELEASED_PACKAGE_SHA256 as RADIX_SHA256

SOURCE = os.environ.get("EXPERIMENT_COMPILER_ROOT")
HISTORICAL = os.environ.get("HISTORICAL_COMPILER_ROOT")
STUDY = "muon-unit-hypersphere-depth3-multiseed-v1"
FINAL = STUDY + "-final-87409154"
PACKAGE = "28d2d6c6dba2ff2370b9536c4428f40dd23de4ea42a26c98f3e8225b4dd9a8c4"
ATTEMPT = "0fb8db51740f3f48e2bbcf20b4cbb0cbbe6ac9dc2b931439ba71617c3fb94b89"
PLAN = "fec4f9d2270a40deebe580e376dfbf23ddb799059b4b67cadef211fa4d9c833a"
LINEAGE = {"attemptId": "87409154e60d", "attemptPackageSha256": ATTEMPT, "planPackageSha256": PLAN}
OUTPUT = "evidence/attempts/87409154e60d/pilot-result.json"
OUTPUT_SHA = "f0f50040638411905a6501b968feb6c939d9d5a7d460d017374fad27479be137"


@unittest.skipUnless(SOURCE, "set EXPERIMENT_COMPILER_ROOT to the reviewed Compiler checkout")
class LifecycleReleaseTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / "release-requests").mkdir()
        (self.root / ".zenodo.json").write_bytes(b"{}")
        self.examples = Path(SOURCE) / "examples"
        self.fixture = self.examples / FINAL
        self.assertEqual(sha256(self.fixture / "final.zip"), PACKAGE)
        self.enterContext(patch.dict(os.environ, {"PYTHONPATH": str(Path(SOURCE).resolve())}))

    def stage(self, package, recipe, *, lineage=LINEAGE, study=STUDY, target="selected-attempt",
              output=OUTPUT, expected=OUTPUT_SHA):
        name = load_json(recipe)["id"]
        experiment = self.root / "experiments" / name
        for directory in ("source", "artifacts", "receipts"):
            (experiment / directory).mkdir(parents=True)
        (experiment / "README.md").write_bytes(b"Synthetic staging test only. No replay was run.\n")
        (experiment / REQUIREMENTS).write_bytes(b"# Synthetic environment for linkage tests only\n")
        shutil.copyfile(recipe, experiment / RECIPE)
        destination = experiment / "artifacts/package.zip"
        shutil.copyfile(package, destination)
        digest = sha256(package) if target == "released-package" else ATTEMPT
        receipt = replay_record(experiment, study, target, digest, output, expected)
        (experiment / REPLAY).write_bytes(json.dumps(receipt).encode())
        request = self.root / "release-requests" / (name + ".json")
        request.write_bytes(json.dumps(request_record(experiment, study, destination, lineage)).encode())
        return experiment, request

    def stage_muon(self):
        return self.stage(self.fixture / "final.zip", self.fixture / "experiment.json")

    def materialize(self, experiment, request):
        materialize(self.root, experiment.name, request.name)

    def query(self, digest):
        out = io.StringIO()
        with patch.object(verify_archive, "ROOT", self.root), \
                patch.object(verify_archive, "EXPERIMENTS", self.root / "experiments"), redirect_stdout(out):
            self.assertEqual(verify_archive.main(inspect_sha256=digest), 0, out.getvalue())
        return json.loads(out.getvalue())

    def test_retained_parent_replay_and_all_sidecars_are_rechecked(self):
        experiment, request = self.stage_muon()
        self.materialize(experiment, request)
        self.assertEqual(verify_archive.verify_experiment(experiment), [])
        self.assertEqual((experiment / REQUEST).read_bytes(), request.read_bytes())
        self.assertEqual(load_json(experiment / VERIFICATION)["scientificReproduction"], "not-run")
        self.assertEqual(self.query(PLAN)["matches"][0]["matchedRoles"], ["plan"])
        self.assertEqual(self.query("f" * 64)["status"], "missing")
        for name in (*METADATA, RECIPE, REQUEST, VERIFICATION, LINKAGE, REPLAY, REQUIREMENTS):
            with self.subTest(sidecar=name):
                path = experiment / name
                raw = path.read_bytes()
                path.write_bytes(b"{}")
                self.assertTrue(verify_archive.verify_experiment(experiment))
                path.write_bytes(raw)
        self.assertEqual(verify_archive.verify_experiment(experiment), [])

    def test_wrong_replay_target_parent_plan_or_output_is_rejected_even_when_reviewed(self):
        experiment, request_path = self.stage_muon()
        request = load_json(request_path)
        original = load_json(experiment / REPLAY)
        for change, receipt_change, reason in (
            ({}, {"packageSha256": "0" * 64}, "target"),
            ({}, {"target": "released-package"}, "target"),
            ({}, {"comparison": {**original["comparison"], "path": "experiment/protocol.md"}}, "comparison"),
            ({"lineage": {**LINEAGE, "attemptPackageSha256": PACKAGE}}, {}, "parent or plan"),
            ({"lineage": {**LINEAGE, "planPackageSha256": ATTEMPT}}, {}, "parent or plan"),
            ({"lineage": {**LINEAGE, "attemptId": "unrelated"}}, {}, "parent or plan"),
            ({"studyId": "another-study"}, {}, "Study or closure"),
        ):
            with self.subTest(change=change, receipt_change=receipt_change):
                (experiment / REPLAY).write_bytes(json.dumps({**original, **receipt_change}).encode())
                request_path.write_bytes(json.dumps({
                    **request, **change, "offlineReplayReceiptSha256": sha256(experiment / REPLAY),
                }).encode())
                with self.assertRaisesRegex(ValueError, reason):
                    self.materialize(experiment, request_path)
                self.assertFalse(any((experiment / name).exists() for name in GENERATED))

    def test_unfinalized_attempt_cannot_replace_a_reviewed_finalization(self):
        with ZipFile(self.fixture / "final.zip") as archive:
            parent = self.root / "parent.zip"
            parent.write_bytes(archive.read(f"evidence/finalization/{ATTEMPT}/parent-attempt-package.zip"))
        with ZipFile(parent) as archive:
            manifest = json.loads(archive.read(METADATA[0]))
        members = [{**row, "source": row["path"]} for row in manifest.pop("members")]
        recipe = self.root / "parent.json"
        recipe.write_bytes(json.dumps({
            "buildRecipeVersion": 1, "id": "unfinished-attempt", "title": "Synthetic test attempt",
            "profile": manifest["profile"], "manifest": manifest, "members": members,
            "expectedPackage": {"sha256": ATTEMPT, "size": parent.stat().st_size},
        }).encode())
        experiment, request = self.stage(parent, recipe)
        with self.assertRaisesRegex(ValueError, "must retain the selected attempt"):
            self.materialize(experiment, request)
        self.assertFalse(any((experiment / name).exists() for name in GENERATED))

    def test_second_finalization_of_the_same_study_preserves_both_identities(self):
        experiment, request = self.stage_muon()
        self.materialize(experiment, request)
        with ZipFile(self.fixture / "final.zip") as archive:
            parent = self.root / "parent.zip"
            parent.write_bytes(archive.read(f"evidence/finalization/{ATTEMPT}/parent-attempt-package.zip"))
        decision, review = self.root / "decision.md", self.root / "review.md"
        decision.write_bytes(b"Synthetic fixture preserving a different finalization.\n")
        review.write_bytes(b"Synthetic fixture only. No disclosure approval.\n")
        other = self.root / "second.zip"
        subprocess.run([
            sys.executable, "-P", "-m", "experiment_compiler", "finalize", str(parent),
            "--expected-sha256", ATTEMPT, "--attempt-id", LINEAGE["attemptId"], "--id", "synthetic-second-final",
            "--title", "Synthetic second finalization", "--decision", str(decision),
            "--decision-summary", "Synthetic result", "--review", str(review), "--review-summary", "Fixture only",
            "--reviewer-name", "Synthetic reviewer", "--output", str(other),
        ], check=True, stdout=subprocess.DEVNULL, timeout=180)
        second, second_request = self.stage(other, other.with_suffix(".source") / "experiment.json",
                                            target="released-package")
        self.materialize(second, second_request)
        self.assertEqual(sha256(experiment / "artifacts/package.zip"), PACKAGE)
        self.assertNotEqual(sha256(second / "artifacts/package.zip"), PACKAGE)
        result = self.query(ATTEMPT)
        self.assertEqual(result["status"], "verified")
        self.assertEqual({m["experimentId"] for m in result["matches"]}, {FINAL, second.name})
        self.assertEqual({m["studyId"] for m in result["matches"]}, {STUDY})
        self.assertEqual(result["scientificAcceptance"], "outside-this-check")

    def test_real_legacy_profile_accepts_only_the_retained_reference_output(self):
        recipe = self.examples / "linear-regression-v1/experiment.json"
        package = self.root / "legacy.zip"
        subprocess.run([sys.executable, "-P", "-m", "experiment_compiler", "compile", str(recipe),
                        "--output", str(package)], check=True, stdout=subprocess.DEVNULL, timeout=180)
        self.assertEqual(sha256(package), "251a43f8719a17bb0898a5e5e51f4d8c22f9280b29febadd72d98ffbba20e544")
        path = "evidence/expected-result.json"
        row = next(item for item in load_json(recipe)["members"] if item["path"] == path)
        experiment, request = self.stage(package, recipe, lineage=None, study="stdlib-linear-regression-v1",
                                         target="released-package", output=path, expected=row["sha256"])
        self.materialize(experiment, request)
        self.assertEqual(verify_archive.verify_experiment(experiment), [])

    @unittest.skipUnless(HISTORICAL, "set HISTORICAL_COMPILER_ROOT to the previous integrity reader")
    def test_both_compiler_pins_verify_frozen_packages_and_refuse_wrong_sha(self):
        radix = next((verify_archive.EXPERIMENTS / RADIX / "artifacts").glob("*.zip"))
        for source in (SOURCE, HISTORICAL):
            for package, digest in ((radix, RADIX_SHA256), (self.fixture / "final.zip", PACKAGE)):
                with self.subTest(source=source, package=package.name):
                    env = {**os.environ, "PYTHONPATH": str(Path(source).resolve())}
                    command = [sys.executable, "-P", "-m", "experiment_compiler", "verify",
                               str(package), "--expected-sha256"]
                    result = json.loads(subprocess.check_output([*command, digest], env=env, timeout=180))
                    self.assertEqual(result["packageSha256"], digest)
                    self.assertEqual(result["scientificReproduction"], "not-run")
                    wrong = subprocess.run([*command, "0" * 64], env=env, capture_output=True, timeout=180)
                    self.assertNotEqual(wrong.returncode, 0)
                    self.assertEqual(sha256(package), digest)
