# Archive linkage

To check an existing ZIP first, follow the [offline verification and architecture guide](architecture-guide.md). It walks through the historical #152 evidence and explains where the version 3 request applies.

## What the archive checks

The Archive consumes an exact reviewed ZIP. It checks its bytes, its
relationships and the source owner's replay record offline. It never
executes a packaged file or rebuilds the candidate. The owner still decides
disclosure, scientific interpretation, attestation and release. A source
claim that a replay matched does not establish who performed it, whether it
was independent, or whether it reproduced every stage of the study.

New materializations require a version 3 request, a reviewed upstream clean
rebuild and a matched, exact-output replay. Integrity-only packages can remain staged. They cannot pass this
release profile. The existing #152 files, release request and dedicated
scope checks stay in place, including their explicit unavailable screening
inputs and numerical differences. A check of the retained trace analysis
does not recreate those inputs.

## Reviewed inputs

Place each version under `experiments/<experimentId>/`. The directory name
is the complete source-owned recipe ID. A study can have multiple finalized
versions. Its stable RO-Crate identifier and a revision's closure identifier
can also differ. The Compiler checks that the selected attempt and plan have
the same study and closure identities as their finalization.

| File | Required evidence |
| --- | --- |
| `README.md` | Reviewed scope, provenance, licensing, reproduction instructions and limitations. |
| `artifacts/<name>.zip` | Exactly one reviewed package. The accepted lifecycle role is a finalization. |
| `source/experiment.json` | Reviewed recipe with a complete ZIP SHA-256 and byte length. Its ID is outside the ZIP and requires its own review. Review source paths and publication metadata for disclosure before staging. |
| `source/requirements.txt` | Retained replay environment requirements, including an explicit empty set when appropriate. |
| `receipts/clean-rebuild.json` | Exact original successful Compiler clean rebuild receipt for the submitted ZIP and recipe. |
| `receipts/offline-replay-receipt.json` | A reviewed replay record in the shape below. |

All file digests use lowercase SHA-256 of exact bytes. Preserve line endings.
The reviewed JSON file under `release-requests/` must supply these fields.

| Field | Meaning |
| --- | --- |
| `schemaVersion` | Integer 3. The replay receipt keeps its own version 2. |
| `requestedAction` | `publish-reviewed-compiled-experiment-release`. |
| `experimentId`, `studyId` | The specific reviewed recipe ID and the Compiler's study ID. |
| `canonicalPackageSha256`, `sourceRecipeSha256`, `offlineReplayReceiptSha256` | The three independently reviewed byte identities. |
| `cleanRebuild` | Reviewed upstream build identity and receipt digest as described below. |
| `lineage` | An object with `attemptId`, `attemptPackageSha256` and `planPackageSha256` for lifecycle finalizations. Use JSON null for new legacy-profile packages. |

The `cleanRebuild` object has exactly four fields.

| Field | Source |
| --- | --- |
| `receiptSha256` | Digest of the original upstream receipt bytes. |
| `builderWorkflow` | Reviewed `pH34r-pH/<repository>/.github/workflows/<file>.yml` identity. |
| `builderSourceCommit` | The builder's exact 40-character lowercase Git commit. |
| `recipe` | Relative POSIX recipe path in the builder's source, before copying to `source/experiment.json`. |

Review the original evidence before pinning these fields. The builder can
differ from the pinned Compiler reader. Production preflight requires the
chosen workflow and commit to agree with the request and independently runs
native attestation verification against the ZIP. It does not treat the
receipt as a signature or as proof of who controlled the rebuild environment.

The receipt must report `exact-source-clean-rebuild` version 1, status
`verified`, scientific reproduction `not-run` and publication authorization
`false`. Archive checks the commit, recipe path and digest, ZIP length and
digest, compiler module digest, source reconstruction metadata and environment
record. Keep failed and incomplete results in their upstream evidence store.
Obtain a fresh reviewed request for a replacement. Earlier version 2 requests
cannot supply this proof. No historical #152 record is rewritten.

The request cannot turn an arbitrary parent into the selected one. The
Compiler checks the finalization's decision and review, selected action,
retained parent, runner receipt, outputs, embedded plan and local file
references. A declared revision must resolve to a same-study predecessor
in the selected plan and survive the attempt and finalization. Archive
matches its path and digest to the manifest. Only a plain missing status
without a reference means no revision was claimed. Conflicting coverage or
revision evidence fails. Missing campaign coverage remains unassessed.
A partial census has an unknown denominator.

## Offline replay receipt

Use the following fields from an actual reviewed replay. The Archive does
not synthesize or fill in missing observations.

| Field | Meaning |
| --- | --- |
| `schemaVersion`, `status` | Integer 2 and `matched`. |
| `experimentId`, `studyId` | Exactly the values in the reviewed request. |
| `target`, `packageSha256` | `released-package` and the reviewed canonical ZIP digest, or `selected-attempt` and its verified parent ZIP digest. A plan or a sibling attempt cannot substitute. |
| `comparison` | An object with `kind` equal to `exact-sha256`, a packaged `path`, `expectedSha256` and `observedSha256`. Both digests must match that retained output. A lifecycle output must appear in the selected receipt. The legacy reference path is `evidence/expected-result.json`. |
| `producer` | An object with `repository` in owner/repository form, exact 40-character lowercase Git `commit`, and nonblank `entrypoint`. This is declarative evidence. |
| `environment` | An object with nonblank `runtime` and `platform`, and the exact `requirementsSha256` of the retained requirements. |

Tolerance-based and decision-only comparisons need their own reviewed
profile. They cannot be represented as exact byte matches. Historical
study-specific checks retain their prior meaning.

## Offline verification

Use Python 3.12 and a trusted, clean checkout of
[Experiment Compiler at the reviewed revision](https://github.com/pH34r-pH/experiment-compiler/tree/e624b57865e21c524bc1ac2d515d5d539a625041).
The checkout is required for new packages. The original #152 verifier
remains usable with the standard library alone.

```sh
export EXPERIMENT_COMPILER_ROOT=/absolute/path/to/experiment-compiler
test "$(git -C "$EXPERIMENT_COMPILER_ROOT" rev-parse HEAD)" = e624b57865e21c524bc1ac2d515d5d539a625041
export PYTHONPATH="$EXPERIMENT_COMPILER_ROOT"
python scripts/verify_archive.py
python scripts/verify_archive.py --inspect-sha256 25612d81a480dd5f8148a0dc247db58cb2fd719fe619e75ef0cd4945b3c1364b
```

The digest lookup reports `verified`, `missing` or `conflicting`, with the
matching IDs, package roles and replay targets. Conflicts produce a nonzero
exit code. A malformed digest is a usage error. Hosted release state and
scientific acceptance remain outside this local query.

The owner workflow materializes a preview, verifies all inputs, then
publishes the sidecars and marks the directory complete by writing
`artifacts/SHA256SUMS` last. The retained `receipts/reviewed-release-request.json`
is a byte copy. `receipts/archive-linkage.json` records its filename and digest
and the required Compiler revision. Verification compares the request
against the checkout, reopens the canonical ZIP, byte-compares every
metadata sidecar and independently queries the lineage with the complete
recipe and ZIP pins. Verify in a bounded environment appropriate for the
reviewed nested package sizes.

For the cross-repository tests, also set `HISTORICAL_COMPILER_ROOT` to a
checkout of [the prior integrity reader](https://github.com/pH34r-pH/experiment-compiler/tree/499dd4793e866b6677c4a228c8d6ebc0c9bbdd28)
and run `python -m unittest discover -s scripts -p 'test_*.py'`. CI supplies
both revisions. The tests use real retained Muon parent and plan bytes,
synthetic replay claims and a second disposable finalization. They provide
interoperability evidence only.
