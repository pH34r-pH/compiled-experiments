---
schema_version: 1
document_id: compiled-experiments/archive-verification
role: feature
feature_id: archive-verification
revision: 1
target_status: mature-complete-product
approval_status: proposed
artifact_acceptance: candidate-review
delivery_status: designed-only
delivery_evidence: []
qualifiers: [living-spec-paradigm, brownfield-characterized]
---

# Archive verification: the generic integrity check of a released experiment

This feature characterizes the check that every released compiled experiment in the archive must pass before it is accepted. It describes `scripts/verify_archive.py` as it behaves today for the generic checks that apply to any experiment, including its error messages, which workflows and reviewers match by text. Examples use invented experiment names, bytes and digests.

## Product description

The archive preserves exact reviewed bytes: a compiled ZIP, the package manifest, the dependency closure, retained receipts and a source snapshot. A reader must be able to tell, offline, that those files belong together: the ZIP is the one whose digest is recorded, the receipts describe that ZIP, and the manifest declares a compiled experiment of a known profile. The verification fails closed on a missing file, a mismatched digest or a receipt that does not match.

An experiment is **released** once it has an `artifacts/SHA256SUMS` file and **staging** before that. The check verifies every released experiment and merely reports staging ones. It reads only the files in the experiment directory and the repository's `.zenodo.json`, writes nothing and never runs the packaged experiment. The additional scope record and clean-replay record of the one experiment that carries them are verified by `scripts/verify_radix_scope.py` and are not specified here.

## Actors and acceptance scenarios

| Story | Actor and outcome | Independent acceptance scenarios |
| --- | --- | --- |
| AV-US1 | A reviewer confirms a release is internally consistent | AS1: an experiment with all required files, a matching ZIP digest and agreeing receipts has no errors. AS2: each missing file, wrong digest or disagreeing receipt is reported by name. |
| AV-US2 | A maintainer stages work before release | AS1: an experiment without a checksum file is staging, reported and not verified. AS2: the check passes with only staging experiments. |
| AV-US3 | A gate blocks a bad release | AS1: any released defect fails the repository check with one line per error. AS2: the artifact cannot be a link, a directory or a stray file. |

## Functional requirements

| ID | Required observable behavior |
| --- | --- |
| AV-FR-001 | An experiment directory that has the eight required files (`README.md`, `experiment-package-manifest.json`, `ro-crate-metadata.json`, `dependency-closure.json`, `artifacts/SHA256SUMS`, `receipts/experiment-compiler-verify-receipt.json`, `receipts/offline-replay-receipt.json` and `source/requirements.txt`), a declared compiled-experiment manifest with a known profile, a matching dependency closure, one well-formed checksum line naming a regular ZIP whose digest matches, and agreeing receipts has no errors, under either known profile. |
| AV-FR-002 | Each required file that is not a regular file is reported as `<experiment>: missing <relative path>`, in the order listed in AV-FR-001, and no other check runs when any is missing. A directory in place of a file counts as missing. |
| AV-FR-003 | The package manifest's `packageType` must be `compiled-experiment`, otherwise `<experiment>: package manifest is not a compiled experiment`. Its `profile` must be `compiled-experiment-v1` or `compiled-experiment-lifecycle-v1`, otherwise `<experiment>: unexpected package profile <value>` with the value shown as in Python's `repr`, `None` when absent. Both errors are reported when both apply. |
| AV-FR-004 | The dependency closure's `experimentId` must equal the experiment's directory name, otherwise `<experiment>: dependency closure experimentId differs`. |
| AV-FR-005 | `artifacts/SHA256SUMS` must contain exactly one line once blank lines are ignored, otherwise `<experiment>: artifacts/SHA256SUMS must name exactly one canonical ZIP`. The line is 64 lowercase hexadecimal digits, one or more spaces or tabs, an optional `*` and a file name that starts with a letter or digit, continues with letters, digits, dots, underscores or hyphens and ends with `.zip`, with nothing after it, otherwise `<experiment>: malformed canonical ZIP checksum`. A line with trailing text, a path separator or a different extension is malformed. |
| AV-FR-006 | The named ZIP must be a regular file in the `artifacts` directory and not a symbolic link, otherwise `<experiment>: canonical ZIP missing or indirect: <name>`. Its SHA-256 must equal the listed digest, otherwise `<experiment>: SHA-256 mismatch for <name>: expected <listed>, got <observed>`. Either failure ends the check with the errors found so far. |
| AV-FR-007 | The Compiler verify receipt's `status` must be `integrity-verified`, otherwise `<experiment>: Compiler verify receipt is not integrity-verified`. The offline replay receipt's `status` must be `matched`, otherwise `<experiment>: offline replay receipt is not matched`. The Compiler receipt's `packageSha256` must equal the listed digest, otherwise `<experiment>: Compiler receipt digest differs from artifact checksum`, and its `packageSizeBytes` must equal the ZIP's size in bytes, otherwise `<experiment>: Compiler receipt size differs from canonical artifact`; a size given as text is a mismatch. |
| AV-FR-008 | Independent defects are all reported, in the order the checks run: manifest type, manifest profile, closure identity, then the checksum errors of AV-FR-005 and AV-FR-006, which end the check, then the Compiler receipt status, the replay status, the receipt digest and the receipt size. |
| AV-FR-009 | The manifest, closure and both receipts must parse as JSON objects. A file that is not an object raises `ValueError` naming its path and ending `expected JSON object`, and a file that is not valid JSON raises the JSON error; neither is reported as an ordinary error line. |
| AV-FR-010 | The repository check lists the directories under `experiments/` in sorted order. A directory with `artifacts/SHA256SUMS` is released and verified; any other directory is staging and is reported as `staging experiment (no canonical artifact declared yet): <name>`. Files in `experiments/` are ignored. When there are no errors it prints `archive verification passed for <n> released experiment(s); <m> staging` and returns 0; it passes with only staging experiments or none. |
| AV-FR-011 | When any released experiment has an error, the check prints the staging lines and then each error on its own line, in experiment order, prints no success line and returns 1. |
| AV-FR-012 | The repository's `.zenodo.json` must exist and parse as a JSON object, otherwise the check raises before verifying any experiment: an operating-system error when it is absent or `ValueError` otherwise. |

## Success criteria

| ID | Observable measure |
| --- | --- |
| AV-SC-001 | Every independent case in the archive-verification test contract passes. |

## Boundaries

The feature does not verify the scientific content of an experiment, the replay itself, the radix experiment's scope record and clean-replay record (checked by `scripts/verify_radix_scope.py`), the NumPy consistency check that applies to that one experiment, the release candidate, the materialization workflow or the publication to GitHub and Zenodo. It does not decide that an experiment should be released and does not modify any file.
