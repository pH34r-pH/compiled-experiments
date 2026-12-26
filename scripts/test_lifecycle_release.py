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
    COMPILER, GENERATED, LINKAGE, METADATA, RADIX, RECIPE, REPLAY, REQUEST, REQUIREMENTS,
    VERIFICATION, _expected_outputs, inspect_package, load_json, sha256,
)
from materialize_archive import materialize
from test_materialize_archive import (
    DATA_USE_FILE, REBUILD_FILE, replay_record, request_record, stage_synthetic_data_use,
    stage_synthetic_rebuild, synthetic_decisions,
)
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
        stage_synthetic_rebuild(experiment, destination)
        stage_synthetic_data_use(experiment, study, destination)
        request = self.root / "release-requests" / (name + ".json")
        request.write_bytes(json.dumps(request_record(experiment, study, destination, lineage)).encode())
        return experiment, request

    def stage_muon(self):
        return self.stage(self.fixture / "final.zip", self.fixture / "experiment.json")

    @unittest.skipUnless(os.name == "posix", "upstream archive reconstruction requires POSIX Git")
    def test_real_compiler_rebuild_receipt_is_accepted_with_its_exact_source(self):
        # Only this fixture runs the producer. Materialization consumes the existing ZIP.
        experiment, request = self.stage_muon()
        with patch.object(sys, "path", [str(Path(SOURCE).resolve()), *sys.path]):
            from experiment_compiler.clean_rebuild import clean_rebuild

            record = clean_rebuild(Path(SOURCE), COMPILER, f"examples/{FINAL}/experiment.json",
                                   self.fixture / "final.zip", PACKAGE)
        receipt = experiment / REBUILD_FILE
        receipt.write_bytes(json.dumps(record, sort_keys=True).encode())
        reviewed = load_json(request)
        reviewed["cleanRebuild"].update(receiptSha256=sha256(receipt), builderSourceCommit=COMPILER)
        request.write_bytes(json.dumps(reviewed).encode())
        self.materialize(experiment, request)
        self.assertEqual(verify_archive.verify_experiment(experiment), [])
        self.assertEqual(sha256(experiment / "artifacts/package.zip"), PACKAGE)
        self.assertIs(load_json(receipt)["publicationAuthorized"], False)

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
        declaration = self.query(PACKAGE)["matches"][0]["dataUse"]
        self.assertEqual(declaration, {
            "scope": "released-package", "packageSha256": PACKAGE, "status": "source-declared",
            "evidenceSha256": sha256(experiment / DATA_USE_FILE), **synthetic_decisions(),
        })
        for digest, role in ((PLAN, "plan"), (ATTEMPT, "selected-attempt")):
            match = self.query(digest)["matches"][0]
            self.assertIn(role, match["matchedRoles"])
            self.assertEqual(match["dataUse"], {"status": "unassessed", "packageSha256": digest})
        self.assertEqual(self.query("f" * 64)["status"], "missing")
        for name in (*METADATA, RECIPE, REQUEST, VERIFICATION, LINKAGE, REPLAY, REBUILD_FILE, DATA_USE_FILE, REQUIREMENTS):
            with self.subTest(sidecar=name):
                path = experiment / name
                raw = path.read_bytes()
                path.write_bytes(b"{}")
                self.assertTrue(verify_archive.verify_experiment(experiment))
                path.write_bytes(raw)
        self.assertEqual(verify_archive.verify_experiment(experiment), [])

    def test_retained_v3_keeps_its_rebuild_checks_without_inferred_data_use(self):
        experiment, request = self.stage_muon()
        self.materialize(experiment, request)
        historical = load_json(request)
        historical["schemaVersion"] = 3
        del historical["dataUse"]
        (experiment / DATA_USE_FILE).unlink()
        request.write_bytes(json.dumps(historical).encode())
        (experiment / REQUEST).write_bytes(request.read_bytes())
        linkage = experiment / LINKAGE
        linkage.write_bytes(json.dumps({**load_json(linkage), "releaseRequestSha256": sha256(request)}).encode())
        self.assertEqual(self.query(PACKAGE)["matches"][0]["dataUse"],
                         {"status": "unassessed", "packageSha256": PACKAGE})
        (experiment / REBUILD_FILE).write_bytes(b"{}")
        self.assertTrue(verify_archive.verify_experiment(experiment))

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
                # Keep the declaration consistent so the independent Compiler still tests the study.
                stage_synthetic_data_use(experiment, change.get("studyId", STUDY), experiment / "artifacts/package.zip")
                request_path.write_bytes(json.dumps({
                    **request, **change, "offlineReplayReceiptSha256": sha256(experiment / REPLAY),
                    "dataUse": {**request["dataUse"], "evidenceSha256": sha256(experiment / DATA_USE_FILE)},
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

    def test_unresolved_or_mismatched_revision_reports_cannot_authorize_outputs(self):
        experiment, request = self.stage_muon()
        report = inspect_package(experiment, experiment / "artifacts/package.zip", PACKAGE)
        with ZipFile(self.fixture / "final.zip") as archive:
            manifest = json.loads(archive.read(METADATA[0]))
        reviewed = load_json(request)
        self.assertEqual(_expected_outputs(reviewed, report, manifest), {OUTPUT: OUTPUT_SHA})
        path = f"evidence/revisions/{PLAN}/parent-plan-package.zip"
        for edge in ({"status": "missing", "reference": path}, {"status": "conflicting"},
                     {"status": "superseded", "reference": path, "packageSha256": PLAN},
                     {"status": "superseded", "reference": path, "packageSha256": ATTEMPT}):
            with self.subTest(edge=edge), self.assertRaisesRegex(ValueError, "revision"):
                report["relationships"]["revision"] = edge
                _expected_outputs(reviewed, report, manifest)
        for kind in ("plan", "attempt"):
            reference = f"evidence/revisions/{PLAN}/parent-{kind}-package.zip"
            report["relationships"]["revision"] = {
                "status": "superseded", "reference": reference, "packageSha256": PLAN,
            }
            inventory = {**manifest, "members": [*manifest["members"], {"path": reference, "sha256": PLAN}]}
            self.assertEqual(_expected_outputs(reviewed, report, inventory), {OUTPUT: OUTPUT_SHA})

    def test_rehashed_muon_with_an_unrelated_plan_fails_before_sidecars(self):
        source = self.root / "modified"
        source.mkdir()
        recipe = load_json(self.fixture / "experiment.json")
        recipe.pop("expectedPackage")
        for row in recipe["members"]:
            target = source / row["source"]
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(self.fixture / row["source"], target)
        plan = next((self.examples / "linear-regression-podman-lifecycle-v1").rglob("parent-plan-package.zip"))
        path = f"evidence/revisions/{sha256(plan)}/parent-plan-package.zip"
        (source / path).parent.mkdir(parents=True)
        shutil.copyfile(plan, source / path)
        metadata = source / METADATA[1]
        crate = load_json(metadata)
        root = next(node for node in crate["@graph"] if node["@id"] == "./")
        root["https://www.w3.org/ns/prov#wasRevisionOf"] = {"@id": path}
        root["hasPart"].append({"@id": path})
        crate["@graph"].append({"@id": path, "@type": "File", "sha256": sha256(plan),
                                "contentSize": plan.stat().st_size})
        metadata.write_bytes(json.dumps(crate).encode())
        next(row for row in recipe["members"] if row["path"] == METADATA[1]).update(
            sha256=sha256(metadata), size=metadata.stat().st_size)
        recipe["members"].append({"path": path, "source": path, "size": plan.stat().st_size, "sha256": sha256(plan)})
        recipe_path = source / "experiment.json"
        recipe_path.write_bytes(json.dumps(recipe).encode())
        package = self.root / "modified.zip"
        subprocess.run([sys.executable, "-P", "-m", "experiment_compiler", "compile", str(recipe_path),
                        "--output", str(package)], check=True, stdout=subprocess.DEVNULL, timeout=180)
        recipe["expectedPackage"] = {"sha256": sha256(package), "size": package.stat().st_size}
        recipe_path.write_bytes(json.dumps(recipe).encode())
        experiment, request = self.stage(package, recipe_path)
        with self.assertRaisesRegex(ValueError, "revision"):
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
