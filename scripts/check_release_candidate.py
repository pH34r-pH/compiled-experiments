#!/usr/bin/env python3
"""Verify a reviewed archive checkout and upstream signed build provenance."""

import argparse
import json
import re
import subprocess

import verify_archive
from archive_linkage import (
    BUILDER_WORKFLOW,
    RADIX,
    REQUEST,
    check_request,
    load_json,
    local_file,
    require_active_release,
)
from reviewed_candidate import check_reviewed_files


def _validate_selection(
    experiment_id: str, sha256: str, archive_commit: str, builder_workflow: str, builder_commit: str
) -> str:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", experiment_id):
        raise ValueError("Expected one archive experiment directory name")
    if not re.fullmatch(r"[0-9a-f]{64}", sha256):
        raise ValueError("Expected a full lowercase package SHA-256")
    if not all(re.fullmatch(r"[0-9a-f]{40}", value) for value in (archive_commit, builder_commit)):
        raise ValueError("Expected full lowercase archive and builder commit SHAs")
    builder = BUILDER_WORKFLOW.fullmatch(builder_workflow)
    if builder is None:
        raise ValueError("Expected a reviewed builder workflow in a pH34r-pH repository")
    return builder.group(1)


def _validate_provenance(output: str, package_sha256: str, builder_workflow: str, builder_commit: str) -> None:
    """Bind GitHub's cryptographically verified statement to the reviewed artifact and builder."""
    try:
        attestations = json.loads(output)
    except (TypeError, json.JSONDecodeError) as exc:
        raise ValueError("GitHub returned invalid verified provenance JSON") from exc
    if not isinstance(attestations, list):
        raise TypeError("GitHub returned no verified provenance statements")
    builder_repo, workflow_path = builder_workflow.split("/", 1)[0], builder_workflow.split("/", 1)[1]
    for entry in attestations:
        statement = entry.get("verificationResult", {}).get("statement") if isinstance(entry, dict) else None
        if not isinstance(statement, dict) or statement.get("predicateType") != "https://slsa.dev/provenance/v1":
            continue
        subjects = statement.get("subject")
        if not isinstance(subjects, list) or not any(
            isinstance(subject, dict) and isinstance(subject.get("digest"), dict)
            and subject["digest"].get("sha256") == package_sha256 for subject in subjects
        ):
            continue
        predicate = statement.get("predicate")
        build = predicate.get("buildDefinition") if isinstance(predicate, dict) else None
        external = build.get("externalParameters") if isinstance(build, dict) else None
        workflow = external.get("workflow") if isinstance(external, dict) else None
        if not isinstance(workflow, dict):
            continue
        if (workflow.get("repository") != f"https://github.com/{builder_repo}"
                or workflow.get("path", "").lstrip("/") != workflow_path
                or workflow.get("ref") != "refs/heads/main"):
            continue
        dependencies = build.get("resolvedDependencies")
        expected_uri = f"git+https://github.com/{builder_repo}@refs/heads/main"
        if isinstance(dependencies, list) and any(
            isinstance(item, dict) and item.get("uri") == expected_uri
            and isinstance(item.get("digest"), dict)
            and item["digest"].get("gitCommit") == builder_commit for item in dependencies
        ):
            return
    raise ValueError("Verified provenance does not bind the reviewed package, workflow, and builder commit")


def check_candidate(
    experiment_id: str, sha256: str, archive_commit: str, builder_workflow: str, builder_commit: str
) -> None:
    repository = _validate_selection(experiment_id, sha256, archive_commit, builder_workflow, builder_commit)
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=verify_archive.ROOT, text=True).strip()
    if head != archive_commit:
        raise ValueError("Archive checkout differs from the reviewed commit")
    if verify_archive.main() != 0:
        raise ValueError("Archive verification failed")

    directory = verify_archive.EXPERIMENTS / experiment_id
    checksum = directory / "artifacts" / "SHA256SUMS"
    if directory.is_symlink() or not checksum.is_file():
        raise ValueError("Experiment has no canonical archived package")
    digest, filename = checksum.read_text(encoding="utf-8").strip().split(maxsplit=1)
    if digest != sha256:
        raise ValueError("Canonical package SHA-256 differs from the reviewed digest")

    # Archive verification has checked this checksum, filename, and the exact ZIP bytes.
    package = checksum.parent / filename.lstrip("*")
    if experiment_id == RADIX:
        raise ValueError("Historical #152 has no reviewed data-use declaration for a new release")
    request = load_json(local_file(directory, REQUEST))
    check_request(request, directory, package)
    require_active_release(directory, sha256)
    reviewed = request["cleanRebuild"]
    if (reviewed["builderWorkflow"], reviewed["builderSourceCommit"]) != (builder_workflow, builder_commit):
        raise ValueError("Selected builder differs from the reviewed clean rebuild")
    check_reviewed_files(directory, archive_commit)
    verified = subprocess.run(
        [
            "gh", "attestation", "verify", str(package),
            "--repo", repository,
            "--signer-workflow", builder_workflow,
            "--source-ref", "refs/heads/main",
            "--source-digest", builder_commit,
            "--signer-digest", builder_commit,
            "--deny-self-hosted-runners",
            "--hostname", "github.com",
            "--predicate-type", "https://slsa.dev/provenance/v1",
            "--format", "json",
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=120,
    )
    _validate_provenance(verified.stdout, sha256, builder_workflow, builder_commit)
    if verify_archive.sha256(package) != sha256:
        raise ValueError("Canonical package changed during provenance verification")
    require_active_release(directory, sha256)
    check_reviewed_files(directory, archive_commit)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--experiment-id", required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--archive-commit", required=True)
    parser.add_argument("--builder-workflow", required=True)
    parser.add_argument("--builder-commit", required=True)
    args = parser.parse_args()
    try:
        check_candidate(args.experiment_id, args.sha256, args.archive_commit, args.builder_workflow, args.builder_commit)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Release candidate verification failed: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
