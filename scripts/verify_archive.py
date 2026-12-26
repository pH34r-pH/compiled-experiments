#!/usr/bin/env python3
"""Fail closed on incomplete or internally inconsistent public experiment artifacts."""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import zlib
from pathlib import Path
from zipfile import BadZipFile

from archive_linkage import (
    CHECKSUM, DIGEST, LINKAGE, METADATA, RADIX, RECIPE, REPLAY, REQUEST,
    REQUIREMENTS, VERIFICATION, check_linkage, release_lifecycle,
    compare_metadata, load_json, local_file, sha256,
)
from verify_radix_scope import CLEAN_REPLAY_RECORD, RECORD, RELEASED_PACKAGE_SHA256, verify_scope

ROOT = Path(__file__).resolve().parents[1]
EXPERIMENTS = ROOT / "experiments"


def verify_experiment(root: Path) -> list[str]:
    return _inspect_experiment(root)[1]


def _inspect_experiment(root: Path) -> tuple[dict | None, list[str]]:
    try:
        return _verify_experiment(root), []
    except (AttributeError, BadZipFile, KeyError, OSError, TypeError, ValueError, RecursionError,
            EOFError, RuntimeError, subprocess.SubprocessError, zlib.error) as exc:
        return None, [f"{root.name}: invalid archived evidence: {exc}"]


def _verify_experiment(root: Path) -> dict:
    required = ("README.md", *METADATA, CHECKSUM, VERIFICATION, REPLAY, REQUIREMENTS)
    required += (RECORD, CLEAN_REPLAY_RECORD) if root.name == RADIX else (RECIPE, REQUEST, LINKAGE)
    for rel in required:
        local_file(root, rel)
    artifact, digest = _canonical_package(root)
    compare_metadata(root, artifact)
    manifest = load_json(root / METADATA[0])
    if manifest.get("packageType") != "compiled-experiment":
        raise ValueError("Package manifest is not a compiled experiment")
    profiles = {"compiled-experiment-v1"}
    if root.name != RADIX:
        profiles.add("compiled-experiment-lifecycle-v1")
    if manifest.get("profile") not in profiles:
        raise ValueError(f"Unexpected package profile {manifest.get('profile')!r}")
    verification = _integrity_receipt(root, artifact, digest)
    if root.name == RADIX:
        _radix_prerequisites(root)
        verify_scope(root, artifact, digest)
        return _relationships(root, digest)
    request, replay = check_linkage(root, artifact, manifest, verification)
    return _relationships(root, digest, request, replay)


def _radix_prerequisites(root: Path) -> None:
    closure = load_json(root / METADATA[2])
    if closure.get("experimentId") != root.name:
        raise ValueError("Dependency closure experimentId differs")
    prerequisites = {
        item.get("item"): item.get("requirement")
        for item in closure.get("classifications", {}).get("hostPrerequisites", [])
        if isinstance(item, dict)
    }
    requirements = (root / REQUIREMENTS).read_text(encoding="utf-8").splitlines()
    numpy_requirements = [line.split("==", 1)[1] for line in requirements if line.startswith("numpy==")]
    if len(numpy_requirements) != 1:
        raise ValueError("source/requirements.txt must pin exactly one NumPy version")
    if prerequisites.get("NumPy") != numpy_requirements[0]:
        raise ValueError("Dependency closure NumPy differs from replay requirement")
    if load_json(root / REPLAY).get("status") != "matched":
        raise ValueError("offline replay receipt is not matched")


def _canonical_package(root: Path) -> tuple[Path, str]:
    sums_path = root / CHECKSUM
    artifact_lines = [line for line in sums_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if len(artifact_lines) != 1:
        raise ValueError("artifacts/SHA256SUMS must name exactly one canonical ZIP")
    checksum = re.fullmatch(r"([0-9a-f]{64})[ \t]+\*?([A-Za-z0-9][A-Za-z0-9._-]*\.zip)", artifact_lines[0])
    if checksum is None:
        raise ValueError("Malformed canonical ZIP checksum")
    expected, filename = checksum.groups()
    artifact = sums_path.parent / filename
    if artifact.is_symlink() or not artifact.is_file():
        raise ValueError(f"Canonical ZIP missing or indirect: {filename}")
    if [path for path in artifact.parent.iterdir() if path.suffix.casefold() == ".zip"] != [artifact]:
        raise ValueError("Expected one canonical ZIP")
    observed = sha256(artifact)
    if observed != expected:
        raise ValueError(f"SHA-256 mismatch for {filename}: expected {expected}, got {observed}")
    if root.name == RADIX and observed != RELEASED_PACKAGE_SHA256:
        raise ValueError("Original #152 ZIP digest changed")
    return artifact, observed


def _integrity_receipt(root: Path, artifact: Path, expected: str) -> dict:
    verify = load_json(root / VERIFICATION)
    if verify.get("status") != "integrity-verified":
        raise ValueError("Compiler verify receipt is not integrity-verified")
    if verify.get("packageSha256") != expected:
        raise ValueError("Compiler receipt digest differs from artifact checksum")
    if type(verify.get("packageSizeBytes")) is not int or verify["packageSizeBytes"] != artifact.stat().st_size:
        raise ValueError("Compiler receipt size differs from canonical artifact")
    return verify


def _relationships(root: Path, package: str, request: dict | None = None, record: dict | None = None) -> dict:
    roles = {"released-package": package}
    data_use = {"status": "unassessed", "packageSha256": package}
    if request is None or record is None:
        study = root.name
        replay = {"scope": "historical-retained-trace-analysis", "status": "matched"}
    else:
        study = request["studyId"]
        if request["schemaVersion"] == 4:
            data_use.update(request["dataUse"], status="source-declared", scope="released-package")
        replay = {"scope": "source-reported-exact-output", "status": record["status"],
                  "target": record["target"], "packageSha256": record["packageSha256"]}
        roles["replay-target"] = record["packageSha256"]
        if request["lineage"] is not None:
            roles.update({"selected-attempt": request["lineage"]["attemptPackageSha256"],
                          "plan": request["lineage"]["planPackageSha256"]})
    return {"experimentId": root.name, "studyId": study, "packageSha256": package,
            "roles": roles, "replay": replay, "dataUse": data_use,
            "releaseLifecycle": release_lifecycle(root, package)}


def main(*, inspect_sha256: str | None = None) -> int:
    errors: list[str] = []
    load_json(ROOT / ".zenodo.json")
    directories = sorted(path for path in EXPERIMENTS.iterdir() if path.is_dir())
    released = [
        directory
        for directory in directories
        if (directory / "artifacts" / "SHA256SUMS").exists()
        or (directory / "artifacts" / "SHA256SUMS").is_symlink()
        or (directory / LINKAGE).exists()
        or directory.name == RADIX
    ]
    staging = [directory for directory in directories if directory not in released]
    matches = []
    for directory in released:
        record, failures = _inspect_experiment(directory)
        errors.extend(failures)
        if record is not None and inspect_sha256 is not None:
            matched = [role for role, value in record["roles"].items() if value == inspect_sha256]
            if matched:
                if "released-package" not in matched:
                    # A declaration for a final ZIP does not travel to its parent or plan.
                    record["dataUse"] = {"status": "unassessed", "packageSha256": inspect_sha256}
                matches.append({**record, "matchedRoles": matched})
    if inspect_sha256 is not None:
        status = "conflicting" if errors else "verified" if matches else "missing"
        print(json.dumps({"schemaVersion": 1, "sha256": inspect_sha256, "status": status,
                          "scope": "local-archive-relationships", "matches": matches, "errors": errors,
                          "release": "outside-this-check", "scientificAcceptance": "outside-this-check"},
                         indent=2, sort_keys=True))
        return int(bool(errors))
    for directory in staging:
        print(f"staging experiment (no canonical artifact declared yet): {directory.name}")
    if errors:
        for error in errors:
            print(error)
        return 1
    print(
        f"archive verification passed for {len(released)} released experiment(s); "
        f"{len(staging)} staging"
    )
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inspect-sha256", help="find a retained package, selected attempt or plan by exact digest")
    args = parser.parse_args()
    if args.inspect_sha256 is not None and not DIGEST.fullmatch(args.inspect_sha256):
        parser.error("expected a full lowercase SHA-256")
    raise SystemExit(main(inspect_sha256=args.inspect_sha256))
