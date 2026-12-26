# Compiled Experiments architecture and first verification

A reader with a ZIP digest can answer two questions here. **Which package does this checkout preserve? What did the recorded replay compare?** The archive keeps the reviewed ZIP intact and checks the surrounding evidence against it. The checks below run offline and never execute the experiment.

## Look up a package by its exact bytes

Use Python 3.12 from the root of this checkout. The historical [#152 experiment](../experiments/dsl-issue-152-heldout-radix-replay-v1/README.md) needs only the standard library for verification. If your checkout includes newer archives, set up the [pinned Compiler](archive-linkage.md#offline-verification) first. Both commands check all materialized directories.

```sh
python scripts/verify_archive.py
python scripts/verify_archive.py --inspect-sha256 25612d81a480dd5f8148a0dc247db58cb2fd719fe619e75ef0cd4945b3c1364b
```

The digest comes from the [historical request](../release-requests/dsl-issue-152-v1.0.0.json). Compare it with the [checksum](../experiments/dsl-issue-152-heldout-radix-replay-v1/artifacts/SHA256SUMS) for the 4,129,679-byte [issue152-replay.zip](../experiments/dsl-issue-152-heldout-radix-replay-v1/artifacts/issue152-replay.zip).

With only #152 in the checkout, the first command reports one released experiment and zero staging. The second returns JSON. Look for these fields together.

| Field | Expected value | What it tells you |
| --- | --- | --- |
| `status`, `errors` | `verified`, `[]` | The local checks passed and at least one record matched. |
| `matches[0].matchedRoles` | `["released-package"]` | The digest identifies the canonical ZIP. A lifecycle lookup can also match a plan or selected attempt shared by multiple records. |
| `matches[0].replay` | `matched` with scope `historical-retained-trace-analysis` | The archived replay used existing measurements. |
| `matches[0].dataUse.status` | `unassessed` | No reviewed use declaration accompanies the historical ZIP. |
| `release`, `scientificAcceptance` | Both `outside-this-check` | The local label `released-package` establishes neither hosted publication nor scientific acceptance. |

## Follow the evidence for #152

[verify_archive.py](../scripts/verify_archive.py) finds one ZIP under `artifacts/`, hashes it and checks the Compiler receipt's digest, size and status. [archive_linkage.py](../scripts/archive_linkage.py) compares the three standalone metadata files byte for byte with their ZIP members. The final checks depend on the experiment.

```mermaid
flowchart TD
  ArcZip["Reviewed ZIP and SHA256SUMS"] --> ArcCheck["Check package identity"]
  ArcReceipt["Compiler integrity receipt"] --> ArcCheck
  ArcCheck --> ArcMirror["Compare manifest, RO-Crate and dependency closure"]
  ArcMirror --> ArcLegacy["Historical 152 scope and decision checks"]
  ArcMirror --> ArcCurrent["New archive request and Compiler lineage checks"]
  ArcLegacy --> ArcReport["Local digest matches and replay scope"]
  ArcCurrent --> ArcReport
```

The historical path explains how **a replay can match a negative result**.

1. Read the [Compiler receipt](../experiments/dsl-issue-152-heldout-radix-replay-v1/receipts/experiment-compiler-verify-receipt.json). It reports 41 ZIP members and `scientificReproduction` of `not-run`. That receipt describes package integrity.
2. Open the separate [replay receipt](../experiments/dsl-issue-152-heldout-radix-replay-v1/receipts/offline-replay-receipt.json). The replay returned `kill`. Zero of four pairs passed, below the three required. The hypothesis remained unsupported.
3. Check the [scope record](../experiments/dsl-issue-152-heldout-radix-replay-v1/receipts/reproduction-scope-v1.json) before generalizing. The two screening CSVs survive as checksums only. The replay reused eight traces. Reconstructing the screening step and collecting fresh measurements are separate tasks.
4. Inspect the [dated comparison](../experiments/dsl-issue-152-heldout-radix-replay-v1/receipts/2026-11-27-independent-comparison.json). [The scope checker](../scripts/verify_radix_scope.py) reads retained outputs and [the decision checker](../scripts/verify_radix_decision.py) applies the frozen rule again. Four metric differences preserved the decision in this comparison. Numerical agreement remains unassessed.

For actual execution, the [experiment's replay instructions](../experiments/dsl-issue-152-heldout-radix-replay-v1/README.md#offline-replay) describe a separate Python and NumPy environment. Verification does not require NumPy.

## How a new archive arrives

[Experiment Compiler](https://github.com/pH34r-pH/experiment-compiler) produces a package and verifies its declared contents. The archive takes the exact approved bytes. A new submission follows the [version 4 contract](archive-linkage.md), while #152 retains its original version 1 request.

```mermaid
flowchart TD
  ArcInput["Approved ZIP, recipe, data-use declaration, rebuild and replay receipts"] --> ArcPreview["Build a temporary preview"]
  ArcRequest["Reviewed request pins all five files and source decisions"] --> ArcPreview
  ArcPreview --> ArcReader["Check rebuild evidence and inspect the ZIP with the pinned Compiler"]
  ArcReader --> ArcReplay["Check the replay target and exact output digest"]
  ArcReplay --> ArcStage["Stage metadata and write SHA256SUMS last"]
  ArcStage --> ArcReview["Separate human release review"]
```

- **Preparation.** [materialize_archive.py](../scripts/materialize_archive.py) copies reviewed inputs into a temporary directory, runs the pinned verifier and reads metadata from the ZIP. It rechecks the preview and inputs before writing new files. An existing generated file blocks a second materialization.
- **Lineage.** For a lifecycle finalization the reviewed recipe identifies this directory. The study ID can span several finalizations. The selected attempt, plan and output must match the Compiler's offline inspection. A replay may address the package or its selected attempt. A plan digest helps find the record but cannot substitute for the replay target.
- **Evidence.** The version 2 receipt compares a retained output with a reported observation by exact SHA-256 and identifies its producer and environment. A decision-only comparison needs different rules. The [cross-repository tests](../scripts/test_lifecycle_release.py) use a frozen Muon package and synthetic replay claims to test the links. They represent no new study run or publication.
- **Preservation.** The [immutability check](../scripts/check_archive_immutability.py) protects files once the base revision contains `artifacts/SHA256SUMS`. A later verification adds a dated receipt and may update the experiment README. Changed scientific bytes belong in a new versioned directory. [Release review](../RELEASING.md) checks provenance and disclosure separately. Confirm any external release and DOI from their own records.

## When a lookup fails

| Symptom | What to check next |
| --- | --- |
| `missing` and exit code 0 | Read `status` even on success. Use the full lowercase ZIP, plan or selected attempt digest. A manifest hash identifies different bytes. |
| `conflicting` and exit code 1 | Read every entry in `errors`. Another directory can invalidate a lookup even when `matches` contains the requested digest. |
| Invalid digest | Supply 64 lowercase hexadecimal characters without a `sha256:` prefix. |
| Checksum or metadata mismatch | Compare a clean checkout of the reviewed revision. Preserve exact line endings and the original ZIP. Regenerating a checksum would hide the discrepancy. |
| Compiler import or lineage failure on a newer archive | Check the revision and import path in [offline verification](archive-linkage.md#offline-verification). Confirm that the reviewed request, replay target and retained recipe belong together. |
