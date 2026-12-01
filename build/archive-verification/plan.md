---
artifact: implementation-plan
revision: 1
acceptance: candidate-review
---

# Archive verification implementation plan

This plan owns the technical choices for the generic archive verification. Behavior and acceptance live in the feature specification; requirements are referenced by ID. `README.md`, `RELEASING.md` and `governance/repository-profile.json` stay the authority for what a release is and how it is published.

## Implementation targets and direct path

**Component and consumers.** `scripts/verify_archive.py` implements AV-FR-001 through AV-FR-012 as one standard-library Python module with a command-line entry point. It imports `CLEAN_REPLAY_RECORD`, `RECORD` and `verify_scope` from `scripts/verify_radix_scope.py` for the one experiment with a scope record. Its consumers are the `archive verification` workflow, which runs it on every push and pull request, and maintainers who run it before a release.

**Current and target implementation.** The implementation is Python 3.12 using `hashlib`, `json`, `re` and `pathlib`. This is the accepted implementation decision; no port is planned.

**Reuse.** `hashlib.sha256` streams the ZIP, `re.fullmatch` reads the checksum line, and `json` reads the manifest, closure and receipts. The radix scope module owns that experiment's extra checks.

**Direct path and state.** `main` reads `.zenodo.json`, partitions the experiment directories into released and staging, and calls `verify_experiment` for each released one. `verify_experiment` checks the required files, then the manifest, closure and checksum file, then the ZIP digest and finally the receipts, accumulating error lines and returning early on a missing file or a checksum failure. Nothing is written.

**Layer dispositions.**

| Layer | Disposition | Duty |
| --- | --- | --- |
| Required files, manifest and closure | Retain | AV-FR-001 to AV-FR-004. |
| Checksum file and ZIP | Retain | Format, regular file and digest (AV-FR-005, AV-FR-006). |
| Receipts and result order | Retain | AV-FR-007 to AV-FR-009. |
| Repository check | Retain | Released and staging partition, output and exit status (AV-FR-010 to AV-FR-012). |
| Radix scope and clean-replay verification | Preserve as an external boundary | Owned by `verify_radix_scope.py` and its tests. |

**Objective and preserved acceptance.** Preserve every requirement. A missing file, a linked or altered ZIP, or a receipt that disagrees with the artifact must never pass, and the archive check must remain offline and read-only; any doubt fails closed.

**Unresolved decisions and local discretion.** Local discretion covers helper names and message order within one check. Four observations are left to the owner and are recorded rather than changed. First, the check hard-codes the identifier of the one experiment whose scope record is verified, so a second such experiment needs a code change. Second, an experiment becomes released merely by having a checksum file, so a stray `SHA256SUMS` in a draft turns on full verification. Third, the `README.md` and `ro-crate-metadata.json` files must exist but are not read, and the other manifest fields are not checked. Fourth, the ZIP's contents are not opened; its identity rests entirely on the digest and the receipts.

## Public interface

Other code relies on these names and formats.

- **Functions and constants.** `verify_experiment(root: Path) -> list[str]`, `main() -> int`, `sha256(path)`, `load_json(path)`, `ROOT` and `EXPERIMENTS`.
- **Command line.** `python scripts/verify_archive.py` with no arguments; the output and exit codes in AV-FR-010 and AV-FR-011.
- **Experiment layout.** The eight required files in AV-FR-001 and the checksum line in AV-FR-005, produced by Experiment Compiler and the materialization workflow.
- **Error text.** The messages quoted in the feature specification, which workflows and reviewers match by substring.
- **Change gate.** The `archive verification` workflow runs `scripts/test_*.py`, which includes the specification cases, and the `Specification layout` workflow checks the specification layout and onboarding record.

## Prior-art decisions

Recording a content digest beside an artifact and cross-checking independently generated receipts against it is the usual way to keep an archive honest, and failing closed on any missing or inconsistent part keeps the verdict simple. No code is copied.
