"""Independent cases for the archive verification specification (spec/features/archive-verification).

Cases are named ``test_av_<nnn>_...`` after the cases in ``build/archive-verification/tests.md``. Everything is synthetic:
temporary experiment directories with an invented ZIP, digests and receipts. The radix replay archive and its scope
record are deliberately not used; they are specified by their own checks.
"""
import contextlib
import hashlib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import verify_archive
from verify_archive import verify_experiment

REQUIRED = ("README.md", "experiment-package-manifest.json", "ro-crate-metadata.json", "dependency-closure.json",
            "artifacts/SHA256SUMS", "receipts/experiment-compiler-verify-receipt.json",
            "receipts/offline-replay-receipt.json", "source/requirements.txt")
NAME = "synthetic-experiment-v1"
DIGEST = "[0-9a-f]{64}"


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def build_experiment(parent, name=NAME, profile="compiled-experiment-v1"):
    """A released synthetic experiment that satisfies every generic check."""
    root = parent / name
    (root / "artifacts").mkdir(parents=True)
    (root / "receipts").mkdir()
    (root / "source").mkdir()
    (root / "README.md").write_text("# Synthetic\n", encoding="utf-8")
    (root / "source" / "requirements.txt").write_text("example==1.0\n", encoding="utf-8")
    write_json(root / "experiment-package-manifest.json", {"packageType": "compiled-experiment", "profile": profile})
    write_json(root / "ro-crate-metadata.json", {})
    write_json(root / "dependency-closure.json", {"experimentId": name})
    archive = root / "artifacts" / f"{name}.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("payload.txt", "invented bytes")
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    (root / "artifacts" / "SHA256SUMS").write_text(f"{digest}  {archive.name}\n", encoding="utf-8")
    write_json(root / "receipts" / "experiment-compiler-verify-receipt.json",
               {"status": "integrity-verified", "packageSha256": digest, "packageSizeBytes": archive.stat().st_size})
    write_json(root / "receipts" / "offline-replay-receipt.json", {"status": "matched"})
    return root


class ArchiveCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.root = build_experiment(self.base)
        self.archive = self.root / "artifacts" / f"{NAME}.zip"
        self.sums = self.root / "artifacts" / "SHA256SUMS"
        self.digest = hashlib.sha256(self.archive.read_bytes()).hexdigest()

    def edit(self, relative, **changes):
        path = self.root / relative
        value = json.loads(path.read_text(encoding="utf-8"))
        value.update(changes)
        write_json(path, value)

    def errors(self):
        return verify_experiment(self.root)


class ExperimentTests(ArchiveCase):
    def test_av_001_a_valid_experiment_has_no_errors_under_either_profile(self):
        self.assertEqual(self.errors(), [])
        lifecycle = build_experiment(self.base / "other", "lifecycle-experiment", "compiled-experiment-lifecycle-v1")
        self.assertEqual(verify_experiment(lifecycle), [])

    def test_av_002_every_required_file_must_exist_and_a_missing_one_ends_the_check(self):
        for relative in REQUIRED:
            with self.subTest(relative=relative):
                root = build_experiment(self.base / relative.replace("/", "_"))
                (root / relative).unlink()
                self.assertEqual(verify_experiment(root), [f"{NAME}: missing {relative}"])
        (self.root / "README.md").unlink()
        (self.root / "source" / "requirements.txt").unlink()
        self.edit("dependency-closure.json", experimentId="another")
        self.edit("experiment-package-manifest.json", packageType="other")
        self.assertEqual(self.errors(), [f"{NAME}: missing README.md", f"{NAME}: missing source/requirements.txt"])
        directory = build_experiment(self.base / "directory")
        (directory / "ro-crate-metadata.json").unlink()
        (directory / "ro-crate-metadata.json").mkdir()
        self.assertEqual(verify_experiment(directory), [f"{NAME}: missing ro-crate-metadata.json"])

    def test_av_003_the_manifest_declares_a_compiled_experiment_with_a_known_profile(self):
        self.edit("experiment-package-manifest.json", packageType="source-package")
        self.assertEqual(self.errors(), [f"{NAME}: package manifest is not a compiled experiment"])
        self.edit("experiment-package-manifest.json", packageType="compiled-experiment", profile="compiled-experiment-v2")
        self.assertEqual(self.errors(), [f"{NAME}: unexpected package profile 'compiled-experiment-v2'"])
        write_json(self.root / "experiment-package-manifest.json", {})
        self.assertEqual(self.errors(), [f"{NAME}: package manifest is not a compiled experiment",
                                         f"{NAME}: unexpected package profile None"])
        for profile in ("compiled-experiment-v1", "compiled-experiment-lifecycle-v1"):
            self.edit("experiment-package-manifest.json", packageType="compiled-experiment", profile=profile)
            self.assertEqual(self.errors(), [])

    def test_av_004_the_dependency_closure_names_the_experiment_directory(self):
        for value in ("another", "", None, 5):
            with self.subTest(value=value):
                self.edit("dependency-closure.json", experimentId=value)
                self.assertEqual(self.errors(), [f"{NAME}: dependency closure experimentId differs"])
        write_json(self.root / "dependency-closure.json", {})
        self.assertEqual(self.errors(), [f"{NAME}: dependency closure experimentId differs"])

    def test_av_005_the_checksum_file_names_exactly_one_well_formed_zip(self):
        for text in ("", "\n\n", f"{self.digest}  a.zip\n{self.digest}  b.zip\n", f"{self.digest}  a.zip\n\n{self.digest}  b.zip"):
            with self.subTest(text=text[:12]):
                self.sums.write_text(text, encoding="utf-8")
                self.assertEqual(self.errors(), [f"{NAME}: artifacts/SHA256SUMS must name exactly one canonical ZIP"])
        malformed = (self.digest.upper() + f"  {self.archive.name}", self.digest[:-1] + f"  {self.archive.name}",
                     self.digest + "0" + f"  {self.archive.name}", self.digest, f"{self.digest}  {self.archive.name}.txt",
                     f"{self.digest}  .hidden.zip", f"{self.digest}  archive-zip", f"{self.digest}  sub/{self.archive.name}", f"{self.digest}  two words.zip",
                     f"{self.digest}{self.archive.name}", f"{self.digest}  {self.archive.name} extra")
        for text in malformed:
            with self.subTest(text=text[64:80]):
                self.sums.write_text(text + "\n", encoding="utf-8")
                self.assertEqual(self.errors(), [f"{NAME}: malformed canonical ZIP checksum"])
        for separator in (" ", "  ", "\t", " \t ", " *", "  *"):
            with self.subTest(separator=separator):
                self.sums.write_text(f"{self.digest}{separator}{self.archive.name}\n\n", encoding="utf-8")
                self.assertEqual(self.errors(), [])

    def test_av_006_the_named_zip_must_be_a_regular_file_with_the_listed_digest(self):
        self.sums.write_text(f"{self.digest}  absent.zip\n", encoding="utf-8")
        self.assertEqual(self.errors(), [f"{NAME}: canonical ZIP missing or indirect: absent.zip"])
        (self.root / "artifacts" / "folder.zip").mkdir()
        self.sums.write_text(f"{self.digest}  folder.zip\n", encoding="utf-8")
        self.assertEqual(self.errors(), [f"{NAME}: canonical ZIP missing or indirect: folder.zip"])
        link = self.root / "artifacts" / "link.zip"
        self.sums.write_text(f"{self.digest}  link.zip\n", encoding="utf-8")
        try:
            link.symlink_to(self.archive)
        except OSError:
            # This host cannot create links, so a copy stands in for the link and the link test is simulated.
            link.write_bytes(self.archive.read_bytes())
            with mock.patch.object(Path, "is_symlink", lambda path: path.name == "link.zip"):
                self.assertEqual(self.errors(), [f"{NAME}: canonical ZIP missing or indirect: link.zip"])
        else:
            self.assertEqual(self.errors(), [f"{NAME}: canonical ZIP missing or indirect: link.zip"])
        other = "f" * 64
        self.sums.write_text(f"{other}  {self.archive.name}\n", encoding="utf-8")
        self.assertEqual(self.errors(), [f"{NAME}: SHA-256 mismatch for {self.archive.name}: expected {other}, got {self.digest}"])
        self.archive.write_bytes(self.archive.read_bytes() + b"x")
        self.sums.write_text(f"{self.digest}  {self.archive.name}\n", encoding="utf-8")
        self.assertRegex(self.errors()[0], rf"^{NAME}: SHA-256 mismatch for {self.archive.name}: expected {DIGEST}, got {DIGEST}$")

    def test_av_007_the_receipts_must_agree_with_the_artifact(self):
        self.edit("receipts/experiment-compiler-verify-receipt.json", status="failed")
        self.assertEqual(self.errors(), [f"{NAME}: Compiler verify receipt is not integrity-verified"])
        self.edit("receipts/experiment-compiler-verify-receipt.json", status="integrity-verified", packageSha256="a" * 64)
        self.assertEqual(self.errors(), [f"{NAME}: Compiler receipt digest differs from artifact checksum"])
        self.edit("receipts/experiment-compiler-verify-receipt.json", packageSha256=self.digest, packageSizeBytes=1)
        self.assertEqual(self.errors(), [f"{NAME}: Compiler receipt size differs from canonical artifact"])
        self.edit("receipts/experiment-compiler-verify-receipt.json", packageSizeBytes=str(self.archive.stat().st_size))
        self.assertEqual(self.errors(), [f"{NAME}: Compiler receipt size differs from canonical artifact"])
        self.edit("receipts/experiment-compiler-verify-receipt.json", packageSizeBytes=self.archive.stat().st_size)
        for status in ("mismatch", "", None):
            with self.subTest(status=status):
                self.edit("receipts/offline-replay-receipt.json", status=status)
                self.assertEqual(self.errors(), [f"{NAME}: offline replay receipt is not matched"])
        write_json(self.root / "receipts" / "offline-replay-receipt.json", {})
        self.assertEqual(self.errors(), [f"{NAME}: offline replay receipt is not matched"])

    def test_av_008_independent_defects_are_all_reported_in_the_order_the_checks_run(self):
        self.edit("experiment-package-manifest.json", packageType="x", profile="y")
        self.edit("dependency-closure.json", experimentId="z")
        self.edit("receipts/experiment-compiler-verify-receipt.json", status="failed", packageSha256="a" * 64, packageSizeBytes=1)
        self.edit("receipts/offline-replay-receipt.json", status="no")
        self.assertEqual(self.errors(), [
            f"{NAME}: package manifest is not a compiled experiment", f"{NAME}: unexpected package profile 'y'",
            f"{NAME}: dependency closure experimentId differs", f"{NAME}: Compiler verify receipt is not integrity-verified",
            f"{NAME}: offline replay receipt is not matched", f"{NAME}: Compiler receipt digest differs from artifact checksum",
            f"{NAME}: Compiler receipt size differs from canonical artifact"])
        self.sums.write_text("not a checksum\n", encoding="utf-8")
        self.assertEqual(self.errors(), [
            f"{NAME}: package manifest is not a compiled experiment", f"{NAME}: unexpected package profile 'y'",
            f"{NAME}: dependency closure experimentId differs", f"{NAME}: malformed canonical ZIP checksum"])

    def test_av_009_every_json_file_must_be_an_object(self):
        for relative in ("experiment-package-manifest.json", "dependency-closure.json",
                         "receipts/experiment-compiler-verify-receipt.json", "receipts/offline-replay-receipt.json"):
            for text, error in (("[]", ValueError), ('"text"', ValueError), ("null", ValueError), ("{", ValueError)):
                with self.subTest(relative=relative, text=text):
                    root = build_experiment(self.base / ("json-" + relative.replace("/", "_") + str(len(text))))
                    (root / relative).write_text(text, encoding="utf-8")
                    with self.assertRaises(error):
                        verify_experiment(root)
        (self.root / "dependency-closure.json").write_text("[]", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, r"dependency-closure\.json: expected JSON object$"):
            verify_experiment(self.root)


class ArchiveWideTests(ArchiveCase):
    def run_main(self, root):
        out = io.StringIO()
        with mock.patch.object(verify_archive, "ROOT", root), mock.patch.object(verify_archive, "EXPERIMENTS", root / "experiments"):
            with contextlib.redirect_stdout(out):
                status = verify_archive.main()
        return status, out.getvalue()

    def repository(self):
        root = self.base / "repository"
        (root / "experiments").mkdir(parents=True)
        write_json(root / ".zenodo.json", {"title": "Synthetic"})
        return root

    def test_av_010_the_repository_check_separates_released_from_staging_experiments(self):
        root = self.repository()
        self.assertEqual(self.run_main(root), (0, "archive verification passed for 0 released experiment(s); 0 staging\n"))
        build_experiment(root / "experiments", "b-released")
        build_experiment(root / "experiments", "a-released")
        (root / "experiments" / "z-staging").mkdir()
        (root / "experiments" / "n-staging").mkdir()
        (root / "experiments" / "m-staging" / "artifacts").mkdir(parents=True)
        (root / "experiments" / "stray-file.txt").write_text("not an experiment", encoding="utf-8")
        status, output = self.run_main(root)
        self.assertEqual(status, 0)
        self.assertEqual(output, "staging experiment (no canonical artifact declared yet): m-staging\n"
                                 "staging experiment (no canonical artifact declared yet): n-staging\n"
                                 "staging experiment (no canonical artifact declared yet): z-staging\n"
                                 "archive verification passed for 2 released experiment(s); 3 staging\n")

    def test_av_011_a_released_defect_fails_the_repository_with_one_line_per_error(self):
        root = self.repository()
        good = build_experiment(root / "experiments", "a-good")
        bad = build_experiment(root / "experiments", "b-bad")
        (root / "experiments" / "c-staging").mkdir()
        write_json(bad / "dependency-closure.json", {"experimentId": "other"})
        write_json(bad / "receipts" / "offline-replay-receipt.json", {"status": "no"})
        status, output = self.run_main(root)
        self.assertEqual(status, 1)
        self.assertEqual(output, "staging experiment (no canonical artifact declared yet): c-staging\n"
                                 "b-bad: dependency closure experimentId differs\nb-bad: offline replay receipt is not matched\n")
        self.assertTrue(good.is_dir())

    def test_av_012_the_zenodo_metadata_must_exist_and_be_an_object(self):
        root = self.repository()
        (root / ".zenodo.json").unlink()
        with self.assertRaises(OSError):
            self.run_main(root)
        for text in ("[]", "null", "{"):
            with self.subTest(text=text):
                (root / ".zenodo.json").write_text(text, encoding="utf-8")
                with self.assertRaises(ValueError):
                    self.run_main(root)


if __name__ == "__main__":
    unittest.main()
