#!/usr/bin/env python3
"""Stage metadata for an exact reviewed package using its retained replay receipt."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import zlib
from zipfile import BadZipFile, ZipFile

from archive_linkage import (
    CHECKSUM, COMPILER, DATA_USE, GENERATED, LINKAGE, METADATA, NAME, REBUILD, RECIPE, REPLAY, REQUEST,
    REQUIREMENTS, VERIFICATION, check_request, compiler_environment, load_json, local_file, require_active_release,
    sha256,
)
from verify_archive import ROOT, verify_experiment


def reviewed_inputs(root: Path, experiment_id: str, request_name: str) -> tuple[Path, Path, Path, str]:
    if not re.fullmatch(NAME, experiment_id) or not re.fullmatch(rf"{NAME}\.json", request_name):
        raise ValueError("Expected an experiment ID and a release request JSON filename")
    request = local_file(root, f"release-requests/{request_name}")
    request_digest = sha256(request)
    experiment = root / "experiments" / experiment_id
    for member in GENERATED:
        output = experiment / member
        if output.exists() or output.is_symlink():
            raise ValueError(f"Generated archive file already exists at {member}")
    artifacts = experiment / "artifacts"
    if artifacts.is_symlink() or experiment.is_symlink() or experiment.parent.is_symlink():
        raise ValueError("Expected an ordinary staged experiment")
    packages = [path for path in artifacts.iterdir() if path.suffix.casefold() == ".zip"]
    if len(packages) != 1 or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*\.zip", packages[0].name):
        raise ValueError("Expected exactly one staged ZIP")
    package = local_file(experiment, f"artifacts/{packages[0].name}")
    reviewed = load_json(request)
    check_request(reviewed, experiment, package)
    require_active_release(experiment, reviewed["canonicalPackageSha256"])
    return experiment, package, request, request_digest


def prepare_preview(experiment: Path, package: Path, request: Path, request_digest: str, preview: Path) -> None:
    package_member = f"artifacts/{package.name}"
    for member in ("README.md", REQUIREMENTS, RECIPE, REPLAY, REBUILD, DATA_USE, package_member):
        target = preview / member
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(local_file(experiment, member), target)
    shutil.copyfile(request, preview / REQUEST)
    if sha256(preview / REQUEST) != request_digest:
        raise ValueError("Release request changed while preparing the preview")
    binding = {"schemaVersion": 1, "requiredCompilerCommit": COMPILER,
               "releaseRequest": request.name, "releaseRequestSha256": request_digest}
    (preview / LINKAGE).write_bytes((json.dumps(binding, indent=2, sort_keys=True) + "\n").encode())
    reviewed = load_json(preview / REQUEST)
    staged_package = preview / package_member
    check_request(reviewed, preview, staged_package)
    digest = reviewed["canonicalPackageSha256"]
    subprocess.run(
        [sys.executable, "-P", "-m", "experiment_compiler", "verify", str(staged_package),
         "--expected-sha256", digest, "--receipt", str(preview / VERIFICATION),
         "--recipe", str(preview / RECIPE)],
        check=True, stdout=subprocess.DEVNULL, timeout=300, env=compiler_environment(),
    )
    with ZipFile(staged_package) as archive:
        for member in METADATA:
            (preview / member).write_bytes(archive.read(member))
    (preview / CHECKSUM).write_text(f"{digest}  {package.name}\n", encoding="utf-8", newline="\n")
    if errors := verify_experiment(preview):
        raise ValueError("\n".join(errors))


def materialize(root: Path, experiment_id: str, request_name: str) -> None:
    experiment, package, request, request_digest = reviewed_inputs(root, experiment_id, request_name)
    with TemporaryDirectory(prefix="reviewed-archive-") as temporary:
        preview = Path(temporary) / experiment_id
        prepare_preview(experiment, package, request, request_digest, preview)
        if sha256(request) != request_digest:
            raise ValueError("Release request changed after review")
        reviewed = load_json(preview / REQUEST)
        check_request(reviewed, experiment, package)
        require_active_release(experiment, reviewed["canonicalPackageSha256"])
        if sha256(local_file(experiment, REQUIREMENTS)) != sha256(preview / REQUIREMENTS):
            raise ValueError("Requirements changed after review")
        created = []
        try:
            # Publish the checksum last. A partial set cannot declare a release.
            for member in GENERATED:
                if member == CHECKSUM:
                    require_active_release(experiment, reviewed["canonicalPackageSha256"])
                output = experiment / member
                with output.open("xb") as destination:
                    created.append(output)
                    destination.write((preview / member).read_bytes())
        except BaseException:
            for output in reversed(created):
                output.unlink(missing_ok=True)
            raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("experiment_id")
    parser.add_argument("release_request")
    args = parser.parse_args()
    try:
        materialize(ROOT, args.experiment_id, args.release_request)
    except (OSError, ValueError, KeyError, BadZipFile, subprocess.SubprocessError, RuntimeError, EOFError, zlib.error) as error:
        parser.exit(1, f"Archive materialization failed: {error}\n")
    print("Reviewed archive metadata staged")
    return 0


if __name__ == "__main__":
    sys.exit(main())
