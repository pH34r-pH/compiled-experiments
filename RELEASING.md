# Release process

This repository is the public archival surface for Compiled Experiments.

For each publication release:

1. Treat the experiment directory as immutable once released.
2. Verify the canonical compiled ZIP against its recorded SHA-256.
3. Verify Compiler integrity, the reviewed upstream clean rebuild and replay receipts, and the source owner's data-use declaration.
4. Update root `.zenodo.json` and `CITATION.cff` for the release being archived.
5. Dispatch the owner-only release workflow with the reviewed archive and builder identities.
6. Let the connected Zenodo GitHub integration archive that release.
7. Record the Zenodo DOI and record URL back in the associated manuscript/publication metadata.

GitHub `main` is a staging surface. The archival identity is the reviewed GitHub Release plus its Zenodo DOI.

## Human publication boundary

Archival promotion is intentionally not an automatic continuation of Fleet execution or Experiment Compiler verification.

Before creating the GitHub Release, confirm that:

- the source owner approved the public disclosure/finalization;
- the artifact bytes are exactly the reviewed finalized package rather than a rebuild in this repository;
- package SHA-256, receipts, RO-Crate/dependency closure, release metadata, and redistribution/licensing agree;
- private runner paths, credentials, non-public evidence, and operational metadata have not crossed the disclosure boundary.

Creating the reviewed GitHub Release is the handoff to the owner-controlled Zenodo integration. This repository does not attempt to mint a DOI itself. After Zenodo archives the release, record the immutable DOI/record identity back in the associated manuscript and authoritative publication metadata; derived public surfaces may then display that relation.

### Check and publish a release candidate

Follow the [Archive linkage contract](docs/archive-linkage.md) to make the
reviewed Compiler checkout available to local verification. Confirm that the
release request and the retained copy agree and review the replay target,
comparison, producer and environment. Archive checks bind reported evidence.
Human review still decides whether the work was independent and whether its
scope supports the intended claims.

Before staging public bytes, obtain the source owner's disclosure decision
for this exact ZIP. Independently check the [data-use declaration](docs/archive-linkage.md#source-owned-data-use)
against the cited authority, upstream terms and each included asset. Record
the approved decisions and exact declaration digest in the version 4
request. Stop if any public disclosure, distribution or immutable retention
decision is unresolved. Keep restricted material upstream. Review the
redacted public summary again on the exact commit chosen for publication.

Use the exact package SHA-256 and review the workflow and commit that built or
finalized it with Experiment Compiler. For a new submission these must match
the reviewed `cleanRebuild` entry. Review the original rebuild environment
and determine who controlled it. A matching receipt alone cannot establish
independence. If a rebuild failed, preserve the failure upstream and hold
the request. Run the following check in a clean checkout of the reviewed archive commit.

```bash
python scripts/check_release_candidate.py \
  --experiment-id="$EXPERIMENT_ID" --sha256="$PACKAGE_SHA256" \
  --archive-commit="$ARCHIVE_COMMIT" --builder-workflow="$BUILDER_WORKFLOW" \
  --builder-commit="$BUILDER_COMMIT"
```

The check verifies the archive and asks GitHub CLI to verify a SLSA provenance
statement for the exact ZIP. It requires a reviewed `pH34r-pH` workflow on
`main`, the reviewed commit as both source and signer, and a GitHub-hosted
runner. The archive's replay records carry scientific evidence. If signed
provenance is unavailable, keep the candidate staged.

After reviewing the disclosure and the preflight result, the repository owner
runs **publish release** on `main` with the tag, experiment ID, ZIP digest,
archive commit, builder workflow, and builder commit. The workflow checks the
dispatched commit, [release status](docs/archive-linkage.md#retraction-and-supersession)
and signature before obtaining write access. It compares the remote `main`
with the reviewed commit before tagging, then checks both the remote tag
and `main` again immediately before creating the release. Keep the archive
stable throughout this interval. Git and GitHub release writes are separate
operations. A stop after tagging leaves the tag for owner inspection.
Never move or force an existing tag. If `main` moved, review the new revision
before dispatching again. Reuse a tag only at the same reviewed commit.

To retract or supersede a release, append its dated status receipt through
review. Confirm digest lookup still identifies the original package and
reports the terminal state. Stop pending publication runs, inspect any
already-created tag or release and handle hosted notices and Zenodo
corrections under the owner's publication process.

The existing #152 releases and any retained version 3 archives remain
readable. Their unassessed data use blocks a new publication through this
gate. Keep historical files intact and use a newly reviewed submission for
any future release.

## Versioning

Experiment directories use stable IDs. A scientific revision that changes evidence, protocol, code, or the canonical artifact must use a new release version and must not silently replace a previously archived artifact.

The first release is:

- experiment: `dsl-issue-152-heldout-radix-replay-v1`
- release version: `1.0.0`
- suggested tag: `dsl-issue-152-v1.0.0`

## Later verification records

Record a later verification as a dated entry beside the original receipts. Identify the released package and protocol by digest, the verification command and environment, the performer and scope of independence, and the input and output receipts. Record missing inputs and failed or incomplete stages explicitly. Provide the applicable comparison rule and record decision agreement and numerical agreement separately.

Preserve the original tag, ZIP, checksum, and historical receipts. A dated verification can link to earlier runs when their scope is known. Archive CI checks these records and their references using the retained files.
