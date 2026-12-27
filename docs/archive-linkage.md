# Archive linkage

To check an existing ZIP first, follow the [offline verification and architecture guide](architecture-guide.md). It walks through the historical #152 evidence and explains where the version 4 request applies.

## What the archive checks

The Archive consumes an exact reviewed ZIP. It checks its bytes, its
relationships and the source owner's replay record offline. It never
executes a packaged file or rebuilds the candidate. The owner still decides
disclosure, scientific interpretation, attestation and release. A source
claim that a replay matched does not establish who performed it, whether it
was independent, or whether it reproduced every stage of the study.

New materializations require a version 4 request, source-owned data-use
decisions, a reviewed upstream clean rebuild and a matched, exact-output
replay. Integrity-only packages can remain staged. They cannot pass this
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
| `source/data-use.json` | Exact public declaration from the source owner for this ZIP and recipe. |
| `receipts/clean-rebuild.json` | Exact original successful Compiler clean rebuild receipt for the submitted ZIP and recipe. |
| `receipts/offline-replay-receipt.json` | A reviewed replay record in the shape below. |

All file digests use lowercase SHA-256 of exact bytes. Preserve line endings.

Before and after checking the build attestation, the release preflight
compares the selected experiment directory and its named request under
`release-requests/` with the reviewed Git commit. Use a clean checkout
of those inputs. A changed receipt, missing retraction, extra file in the
experiment, or coordinated edit to the request copies stops the check.
Unrelated working files are outside this comparison. A successful check
leaves publication and release metadata review with the owner.

The reviewed JSON file under `release-requests/` must supply these fields.

| Field | Meaning |
| --- | --- |
| `schemaVersion` | Integer 4. The replay receipt keeps its own version 2. |
| `requestedAction` | `publish-reviewed-compiled-experiment-release`. |
| `experimentId`, `studyId` | The specific reviewed recipe ID and the Compiler's study ID. |
| `canonicalPackageSha256`, `sourceRecipeSha256`, `offlineReplayReceiptSha256` | The three independently reviewed byte identities. |
| `cleanRebuild` | Reviewed upstream build identity and receipt digest as described below. |
| `dataUse` | Independently reviewed source decisions and exact declaration digest. |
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

## Source-owned data use

Obtain the original, public-safe `source/data-use.json` from the source
owner. Keep its exact UTF-8 JSON bytes, up to 16 KiB. This version covers
one complete released ZIP. The reviewer must check every included corpus,
model-derived artifact and third-party dependency against the applicable
terms. If the decisions cannot describe the whole ZIP, hold the submission.
Keep sensitive evidence and source material with the owner.

The declaration has integer `schemaVersion` 1 and `scope` equal to
`released-package`. Its `experimentId` and `studyId` match the request.
`packageSha256` and `recipeSha256` identify the exact reviewed ZIP and
retained recipe. The five remaining fields below must also appear in the
request's `dataUse` object. That object has one additional field,
`evidenceSha256`, the independently reviewed digest of the complete
source declaration. Both records use exactly the listed fields.

| Shared field | What the source declares and the reviewer checks |
| --- | --- |
| `sourceAuthority` | The `repository` in owner/repository form, nonzero lowercase 40-character Git `commit` and relative POSIX `path` of the source policy or decision underlying the declaration. Use public identifiers only. The path contains ASCII letters, digits, dots, underscores, hyphens and slashes, up to 256 characters, with no empty, dot or parent components. |
| `actions` | Separate `allow`, `review` or `deny` for each of `evaluate`, `ai-augment`, `ai-training`, `generative-ai-training`, `derive`, `distribute`, `publish` and `retain`. Public archival requires explicit `allow` for distribution, publication and retention. No choice implies any other choice. |
| `privacy` | `public-no-personal-data` or `public-redacted` after disclosure review. |
| `retention` | `immutable-public-archive`, including the permanent public record. |
| `decontamination` | `checked-no-overlap-detected`, `overlap-reported`, `not-assessed` or `not-applicable`. Preserve unassessed or adverse findings. The archive performs no test for overlap. |

The source authority identifies the basis for the decision and can differ
from the builder and replay producer. Check the upstream revision and the
identity and authority of the source owner independently before recording
these pins. The offline check compares the declaration, the reviewed request
and the retained bytes. It cannot authenticate the author, grant rights,
replace licensing review or approve a release. Public visibility and the
repository license supply no missing decisions.

Digest lookup exposes `dataUse.status` as `source-declared` for the exact
ZIP. A plan or selected attempt gets no rights from that ZIP. These lookups,
the historical #152 ZIP and retained version 3 records report `unassessed`
with the queried digest. Version 3 readback continues to require its clean
rebuild and replay. Only version 4 is eligible for new materialization or
publication. Preserve historical records unchanged.

## Retraction and supersession

Keep a released ZIP, checksum, and existing receipts unchanged. A reviewed
terminal lifecycle decision is recorded in an additional append-only
`receipts/YYYY-MM-DD-release-status.json` record. The filename date must
match the record's `date`. A retraction uses these fields.

```json
{
  "schemaVersion": 1,
  "experimentId": "sample-v1",
  "packageSha256": "<exact released ZIP SHA-256>",
  "date": "2026-12-01",
  "state": "retracted",
  "decisionSha256": "<reviewed decision file SHA-256>"
}
```

Use `state: "superseded"` only when the record also includes
`successorPackageSha256` with a different exact package digest. A package
has at most one terminal record. Duplicate, conflicting, malformed, renamed
reserved-suffix, or identity-mismatched status records invalidate archive
readback. `decisionSha256` is an asserted reference to a separately held
decision. The owner must inspect those bytes, check their digest and
authority, and verify any successor before approving the receipt. This
reader checks the reference format only. Do not include restricted source
material or the private decision in the public archive.

Digest lookup reports `releaseLifecycle` for the **released package** in
each matching experiment, including when a query matched a parent or plan.
An `active` result means no terminal record was found in the inspected
checkout. It supplies no rights, attestation or evidence of publication.
Retraction leaves the ZIP's integrity result intact. Both terminal states
block materialization and new-release preflight. Hosted releases and
Zenodo records require [separate owner action](../RELEASING.md#human-publication-boundary).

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
synthetic replay and data-use claims and a second disposable finalization. They provide
interoperability evidence only.
