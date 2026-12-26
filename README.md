# Compiled Experiments

![Compiled Experiments — An archive of portable, inspectable research artifacts.](docs/assets/hero.png)

Public, versioned reproducibility artifacts produced by [Experiment Compiler](https://github.com/pH34r-pH/experiment-compiler).

This repository preserves reviewed packages, their checksums and the evidence for each study's replay. The experiment README describes which stages can be reproduced from the retained files.

**[Verify a package offline and follow the archive architecture](docs/architecture-guide.md)** — look up the frozen #152 ZIP, read its replay decision and see how new submissions reach publication review.

## Ecosystem role

This repository is deliberately the **archive, not the lab and not the runner**.

```text
source-owned science (for example Domain Scaling Lab / Long Haul)
  -> Experiment Compiler: compile / verify / finalize exact package identity
  -> qualified execution + retained receipts where required
  -> source-owner disclosure/publication review
  -> compiled-experiments: exact reviewed bytes + release metadata
  -> human-reviewed GitHub Release
  -> Zenodo archive / DOI
  -> DOI/release relation projected back to articles, manuscripts, and experiment pages
```

Responsibility stays separated:

- source repositories own questions, protocols, evidence, interpretation, and disclosure;
- [Experiment Compiler](https://github.com/pH34r-pH/experiment-compiler) owns package/lifecycle semantics and the live [experiments.tyharbin.com](https://experiments.tyharbin.com) reproduction projection;
- private Fleet infrastructure may own authorized execution and operational receipts, but does not authorize public disclosure;
- this repository preserves the exact reviewed public artifact and archival release lineage without rebuilding or rerunning it;
- Portfolio/Research Notes own exposition;
- Zenodo supplies the external archival record and DOI after the explicit human release step.

The cross-repository integration is tracked in [issue #1](https://github.com/pH34r-pH/compiled-experiments/issues/1).

## Layout

```text
experiments/
  <experiment-id>/
    README.md
    experiment-package-manifest.json
    ro-crate-metadata.json
    dependency-closure.json
    artifacts/
      <compiled-experiment>.zip
      SHA256SUMS
    receipts/
      ...
    source/
      ...
```

The canonical scientific artifact is the compiled ZIP named in each experiment README. Its embedded package manifest, RO-Crate metadata, dependency closure, and independently regenerated verification/replay receipts are retained beside it for inspection. Large third-party model or dataset dependencies stay at their canonical immutable upstream locations when redistribution is unnecessary; the experiment records their exact identities.

## Materialize a reviewed archive

Stage the single reviewed ZIP, experiment overview, reviewed source snapshot,
`source/experiment.json`, `source/requirements.txt`, the source owner's
`source/data-use.json`, `receipts/clean-rebuild.json`
and `receipts/offline-replay-receipt.json` on `main`. A new
[version 4 release request](docs/archive-linkage.md) binds the package,
recipe, study, reviewed use decisions, upstream rebuild and replay. Lifecycle requests also identify the exact plan and
selected attempt. Each finalization has a separate archive directory.

The repository owner runs **Materialize reviewed archive** on `main` with
the experiment ID and request filename. The workflow verifies the exact ZIP
with its pinned Compiler and checks the existing matched replay receipt. It
stages the embedded metadata, checksum, Compiler receipt and reviewed request on the branch
listed in the workflow summary. Review that branch before merging. The
separate release process controls publication.

For a local read-only lookup, run `python scripts/verify_archive.py --inspect-sha256 HEX`
with the complete package, selected attempt or plan digest. The report lists
every matching archived finalization and its replay target. A ZIP's
[data-use summary](docs/archive-linkage.md#source-owned-data-use) applies
only to that ZIP. Historical #152 has no such assessment. See the
[verification setup](docs/archive-linkage.md#offline-verification) for the
pinned Compiler and the historical #152 exception.

## Release policy

Each GitHub Release represents one reviewed archival publication event.

1. Add or update the experiment under `experiments/<experiment-id>/`.
2. Update root `.zenodo.json` and `CITATION.cff` for that release.
3. Verify every declared digest and replay receipt.
4. Tag the reviewed commit and create a GitHub Release.
5. Zenodo archives that release and mints the DOI.
6. Record the DOI back in the associated manuscript/artifact metadata.

A release is not considered publication-ready merely because files are present on `main`; the content-addressed artifact, receipts, and release metadata must all agree.

## First artifact

The first publication candidate is:

[`dsl-issue-152-heldout-radix-replay-v1`](experiments/dsl-issue-152-heldout-radix-replay-v1/)

Held-out validation of product-address-aware radix selection for closed logarithmic transformer arithmetic. The reproduced disposition is `kill` / unsupported, with zero of four frozen pairs validated.

## License

Repository-authored code and metadata are Apache-2.0 unless a nested artifact states otherwise. Third-party upstream licenses are preserved in each experiment's provenance.
