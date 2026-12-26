"""Archive-owned policy for exact public package, lineage and replay joins."""
from __future__ import annotations

from datetime import date
import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
from zipfile import ZipFile

COMPILER = "e624b57865e21c524bc1ac2d515d5d539a625041"
NAME = r"[a-z0-9][a-z0-9._-]*"
DIGEST = re.compile(r"[0-9a-f]{64}")
BUILDER_WORKFLOW = re.compile(
    r"(pH34r-pH/[A-Za-z0-9][A-Za-z0-9_.-]*)/\.github/workflows/[A-Za-z0-9][A-Za-z0-9_.-]*\.ya?ml"
)
METADATA = ("experiment-package-manifest.json", "ro-crate-metadata.json", "dependency-closure.json")
CHECKSUM = "artifacts/SHA256SUMS"
VERIFICATION = "receipts/experiment-compiler-verify-receipt.json"
REPLAY = "receipts/offline-replay-receipt.json"
REBUILD = "receipts/clean-rebuild.json"
DATA_USE = "source/data-use.json"
RELEASE_STATUS_SUFFIX = "-release-status.json"
RELEASE_STATUS_PATH = re.compile(r"receipts/([0-9]{4}-[0-9]{2}-[0-9]{2})-release-status\.json")
RECIPE = "source/experiment.json"
REQUIREMENTS = "source/requirements.txt"
REQUEST = "receipts/reviewed-release-request.json"
LINKAGE = "receipts/archive-linkage.json"
GENERATED = (*METADATA, VERIFICATION, REQUEST, LINKAGE, CHECKSUM)
RADIX = "dsl-issue-152-heldout-radix-replay-v1"


def sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def _unique(pairs: list) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON field: {key}")
        result[key] = value
    return result


def _number(raw: str) -> float:
    value = float(raw)
    if not math.isfinite(value):
        raise ValueError("Non-finite JSON number")
    return value


def json_object(raw: bytes) -> dict:
    value = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique, parse_float=_number, parse_constant=_number)
    if not isinstance(value, dict):
        raise ValueError("Expected a JSON object")
    return value


def load_json(path: Path) -> dict:
    return json_object(path.read_bytes())


def local_file(root: Path, relative: str) -> Path:
    path = root / relative
    if (not path.is_relative_to(root) or ".." in Path(relative).parts or not path.is_file()
            or any(item.is_symlink() for item in (path, *path.parents) if item.is_relative_to(root))):
        raise ValueError(f"Expected an ordinary staged file at {relative}")
    return path


def _digest(value: object) -> bool:
    return isinstance(value, str) and DIGEST.fullmatch(value) is not None


def _text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _schema(record: dict, version: int) -> bool:
    return type(record.get("schemaVersion")) is int and record["schemaVersion"] == version


def compiler_environment() -> dict[str, str]:
    """Give offline readers the reviewed import path and no publication credentials."""
    names = ("PYTHONPATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR", "LANG", "LC_ALL")
    return {**{name: os.environ[name] for name in names if name in os.environ},
            "PYTHONNOUSERSITE": "1", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUTF8": "1"}


def _check_rebuild(request: dict, root: Path, package: Path) -> None:
    """Bind the reviewed upstream rebuild without running it or inferring a signature."""
    review = request.get("cleanRebuild")
    if not isinstance(review, dict) or set(review) != {
        "receiptSha256", "recipe", "builderWorkflow", "builderSourceCommit"
    }:
        raise ValueError("Expected a reviewed clean rebuild identity")
    recipe = review["recipe"]
    if (not _text(recipe) or not recipe.isprintable() or "\\" in recipe or ":" in recipe
            or PurePosixPath(recipe).is_absolute() or ".." in PurePosixPath(recipe).parts
            or not PurePosixPath(recipe).name or PurePosixPath(recipe).as_posix() != recipe
            or not _text(review["builderWorkflow"]) or not BUILDER_WORKFLOW.fullmatch(review["builderWorkflow"])
            or not _text(review["builderSourceCommit"]) or not re.fullmatch("[0-9a-f]{40}", review["builderSourceCommit"])):
        raise ValueError("Invalid reviewed rebuild recipe or builder")
    path = local_file(root, REBUILD)
    raw = path.read_bytes()
    if review["receiptSha256"] != hashlib.sha256(raw).hexdigest():
        raise ValueError("Clean rebuild receipt differs from the reviewed bytes")
    receipt = json_object(raw)
    if (not _schema(receipt, 1) or receipt.get("scope") != "exact-source-clean-rebuild"
            or receipt.get("status") != "verified" or receipt.get("scientificReproduction") != "not-run"
            or receipt.get("publicationAuthorized") is not False
            or receipt.get("builderSourceCommit") != review["builderSourceCommit"]
            or receipt.get("recipe") != recipe or receipt.get("recipeSha256") != request["sourceRecipeSha256"]
            or receipt.get("packageSha256") != request["canonicalPackageSha256"]
            or type(receipt.get("packageSizeBytes")) is not int
            or receipt["packageSizeBytes"] != package.stat().st_size):
        raise ValueError("Clean rebuild does not identify the reviewed builder, recipe and ZIP")
    source = receipt.get("sourceReconstruction")
    environment = receipt.get("environment")
    if (not _digest(receipt.get("compilerModuleSha256"))
            or not isinstance(source, dict) or not _text(source.get("method"))
            or not all(_digest(source.get(key)) for key in ("archiveSha256", "gitExecutableSha256"))
            or not isinstance(environment, dict) or environment.get("recipeSha256") != receipt["recipeSha256"]
            or not all(_text(environment.get(key)) for key in ("compilerVersion", "python", "zlib", "profile"))):
        raise ValueError("Clean rebuild needs consistent source and environment evidence")


def _check_data_use(request: dict, root: Path) -> None:
    """Compare a reviewed declaration with the source bytes. This cannot authenticate their author."""
    review = request.get("dataUse")
    fields = {"sourceAuthority", "actions", "privacy", "retention", "decontamination"}
    if not isinstance(review, dict) or set(review) != fields | {"evidenceSha256"}:
        raise ValueError("Expected a complete reviewed data-use summary")
    authority = review["sourceAuthority"]
    if (not isinstance(authority, dict) or set(authority) != {"repository", "commit", "path"}
            or not _text(authority["repository"])
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,38}/[A-Za-z0-9][A-Za-z0-9_.-]{0,99}",
                                authority["repository"])
            or not _text(authority["commit"]) or not re.fullmatch("[0-9a-f]{40}", authority["commit"])
            or authority["commit"] == "0" * 40
            or not _text(authority["path"]) or not re.fullmatch(r"[A-Za-z0-9._/-]{1,256}", authority["path"])
            or any(part in ("", ".", "..") for part in authority["path"].split("/"))):
        raise ValueError("Invalid data-use source authority")
    actions = review["actions"]
    required = {"distribute", "publish", "retain"}
    if (not isinstance(actions, dict)
            or set(actions) != required | {"evaluate", "ai-augment", "ai-training", "generative-ai-training", "derive"}
            or any(value not in ("allow", "review", "deny") for value in actions.values())
            or any(actions[key] != "allow" for key in required)
            or review["retention"] != "immutable-public-archive"
            or review["privacy"] not in ("public-no-personal-data", "public-redacted")
            or review["decontamination"] not in ("not-assessed", "not-applicable", "checked-no-overlap-detected",
                                                 "overlap-reported")):
        raise ValueError("Incomplete data-use decisions or incompatible public archive terms")
    limit = 16 * 1024
    with local_file(root, DATA_USE).open("rb") as handle:
        raw = handle.read(limit + 1)
    if len(raw) > limit or hashlib.sha256(raw).hexdigest() != review["evidenceSha256"]:
        raise ValueError("Expected compact data-use evidence with the reviewed digest")
    declaration = json_object(raw)
    expected = {
        "schemaVersion": 1, "scope": "released-package", "experimentId": request["experimentId"],
        "studyId": request["studyId"], "packageSha256": request["canonicalPackageSha256"],
        "recipeSha256": request["sourceRecipeSha256"], **{key: review[key] for key in fields},
    }
    if not _schema(declaration, 1) or declaration != expected:
        raise ValueError("Source data-use declaration differs from the reviewed release or decisions")


def _status_paths(directory: Path):
    # Explicit traversal propagates unreadable subdirectories instead of
    # treating a failed glob as evidence of no terminal decision.
    for path in sorted(directory.iterdir()):
        if path.is_symlink():
            raise ValueError("Expected ordinary archive receipts")
        if path.name.casefold().endswith(RELEASE_STATUS_SUFFIX):
            yield path
        elif path.is_dir():
            yield from _status_paths(path)


def release_lifecycle(root: Path, package_sha256: str) -> dict:
    """Read the optional single terminal status without changing package identity."""
    directory = root / "receipts"
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError("Expected an ordinary receipts directory")
    records = []
    for path in _status_paths(directory):
        relative = path.relative_to(root).as_posix()
        match = RELEASE_STATUS_PATH.fullmatch(relative)
        if match is None:
            raise ValueError("Malformed release status receipt path")
        record = load_json(local_file(root, relative))
        common = {"schemaVersion", "experimentId", "packageSha256", "date", "state", "decisionSha256"}
        state = record.get("state")
        expected = common | ({"successorPackageSha256"} if state == "superseded" else set())
        if (set(record) != expected or not _schema(record, 1)
                or record.get("experimentId") != root.name or record.get("packageSha256") != package_sha256
                or record.get("date") != match[1] or not _digest(record.get("decisionSha256"))
                or not isinstance(state, str) or state not in {"retracted", "superseded"}):
            raise ValueError("Release status does not identify this package and decision reference")
        try:
            if date.fromisoformat(record["date"]).isoformat() != record["date"]:
                raise ValueError
        except ValueError as error:
            raise ValueError("Invalid release status date") from error
        if state == "superseded" and (
                not _digest(record.get("successorPackageSha256"))
                or record["successorPackageSha256"] == package_sha256):
            raise ValueError("Supersession requires a distinct successor package digest")
        records.append(record)
    if len(records) > 1:
        raise ValueError("Duplicate or conflicting terminal release status receipts")
    if not records:
        return {"state": "active", "packageSha256": package_sha256}
    return {key: value for key, value in records[0].items() if key != "schemaVersion"}


def require_active_release(root: Path, package_sha256: str) -> None:
    status = release_lifecycle(root, package_sha256)
    if status["state"] != "active":
        raise ValueError(f"Archive package is {status['state']} and cannot be released again")


def check_request(request: dict, root: Path, package: Path, *, allow_v3_readback: bool = False) -> None:
    legacy = allow_v3_readback and _schema(request, 3) and "dataUse" not in request
    if (not (legacy or _schema(request, 4)) or request.get("experimentId") != root.name
            or not _text(request.get("studyId")) or "lineage" not in request
            or request.get("requestedAction") != "publish-reviewed-compiled-experiment-release"):
        raise ValueError("Expected a v4 release request for this exact experiment and study")
    pins = {"canonicalPackageSha256": package, "offlineReplayReceiptSha256": local_file(root, REPLAY),
            "sourceRecipeSha256": local_file(root, RECIPE)}
    for key, path in pins.items():
        if not _digest(request.get(key)) or request[key] != sha256(path):
            raise ValueError(f"Staged file differs from the reviewed release request: {key}")
    _check_rebuild(request, root, package)
    if not legacy:
        _check_data_use(request, root)


def inspect_package(root: Path, package: Path, digest: str) -> dict:
    """Read the selected attempt and plan through the pinned Compiler's offline CLI."""
    result = subprocess.run(
        [sys.executable, "-P", "-m", "experiment_compiler", "inspect-lineage", str(package),
         "--expected-sha256", digest, "--recipe", str(local_file(root, RECIPE))],
        check=True, stdout=subprocess.PIPE, timeout=300, env=compiler_environment(),
    )
    return json_object(result.stdout)


def compare_metadata(root: Path, package: Path) -> None:
    """Independent standalone readback, including the legacy archive."""
    with ZipFile(package) as archive:
        for name in METADATA:
            path = local_file(root, name)
            if archive.namelist().count(name) != 1 or archive.getinfo(name).file_size != path.stat().st_size:
                raise ValueError(f"Metadata differs from canonical ZIP: {name}")
            with archive.open(name) as member, path.open("rb") as sidecar:
                for chunk in iter(lambda: member.read(1024 * 1024), b""):
                    if sidecar.read(len(chunk)) != chunk:
                        raise ValueError(f"Metadata differs from canonical ZIP: {name}")
                if sidecar.read(1):
                    raise ValueError(f"Metadata differs from canonical ZIP: {name}")


def _check_identity(root: Path, request: dict, report: dict, verification: dict) -> None:
    if (not _schema(report, 1) or report.get("scope") != "offline-package-lineage"
            or report.get("status") != "inspected" or report.get("scientificReproduction") != "not-run"
            or report.get("packageSha256") != request["canonicalPackageSha256"]
            or report.get("manifestSha256") != sha256(root / METADATA[0])
            or report.get("matchedReviewedRecipe") is not True or report.get("matchedExpectedPackage") is not True):
        raise ValueError("Compiler inspection does not identify the reviewed ZIP and recipe")
    integrity = {key: value for key, value in report.items() if key not in {"relationships", "role"}}
    integrity.update(status="integrity-verified", scope="package-integrity-only")
    if json.dumps(integrity, sort_keys=True) != json.dumps(verification, sort_keys=True):
        raise ValueError("Compiler receipt differs from independent package inspection")
    edges = report["relationships"]
    if edges["recipe"] != {"status": "verified", "id": root.name, "sha256": request["sourceRecipeSha256"]}:
        raise ValueError("Archive directory must identify the reviewed recipe")
    study = edges["study"]
    if (study["status"] != "verified" or study.get("id") != request["studyId"]
            or not _text(study.get("closureId"))
            or study["closureId"] != load_json(root / METADATA[2]).get("experimentId")):
        raise ValueError("Study or closure identifier differs from retained metadata")


def _expected_outputs(request: dict, report: dict, manifest: dict) -> dict[str, str]:
    if report["profile"] == "compiled-experiment-v1":
        if report["role"] != "legacy" or request["lineage"] is not None:
            raise ValueError("A legacy package cannot claim a lifecycle parent")
        return {row["path"]: row["sha256"] for row in manifest["members"]
                if row["path"] == "evidence/expected-result.json"}
    edges = report["relationships"]
    if (report["profile"] != "compiled-experiment-lifecycle-v1" or report["role"] != "finalization"
            or request["experimentId"] == request["studyId"]
            or any(edges[key]["status"] != "verified" for key in ("localPublication", "attempt", "plan"))
            or edges["coverage"]["status"] not in {"verified", "missing"}):
        raise ValueError("Lifecycle archive must retain the selected attempt, plan, decision and review")
    revision = edges.get("revision")
    # The previous reader also returned 'missing' with an unresolved reference.
    # Only a genuinely absent edge is optional.
    if revision != {"status": "missing"}:
        if not isinstance(revision, dict) or revision.get("status") != "superseded":
            raise ValueError("Unresolved lifecycle revision")
        digest, path = revision.get("packageSha256"), revision.get("reference")
        if (not _digest(digest)
                or path not in (f"evidence/revisions/{digest}/parent-plan-package.zip",
                                f"evidence/revisions/{digest}/parent-attempt-package.zip")
                or not any(row["path"] == path and row["sha256"] == digest for row in manifest["members"])):
            raise ValueError("Lifecycle revision differs from the retained parent package")
    attempt = edges["attempt"]
    if request["lineage"] != {"attemptId": attempt["id"], "attemptPackageSha256": attempt["packageSha256"],
                              "planPackageSha256": edges["plan"]["packageSha256"]}:
        raise ValueError("Reviewed parent or plan differs from verified lineage")
    return {row["path"]: row["sha256"] for row in attempt["outputs"]}


def _check_performer(root: Path, replay: dict) -> None:
    producer = replay.get("producer")
    if (not isinstance(producer, dict) or not _text(producer.get("repository")) or not _text(producer.get("commit"))
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9][A-Za-z0-9_.-]*", producer["repository"])
            or not re.fullmatch(r"[0-9a-f]{40}", producer["commit"]) or producer["commit"] == "0" * 40
            or not _text(producer.get("entrypoint"))):
        raise ValueError("Replay must identify a producer repository, commit and entrypoint")
    environment = replay.get("environment")
    if (not isinstance(environment, dict) or not _text(environment.get("runtime"))
            or not _text(environment.get("platform"))
            or environment.get("requirementsSha256") != sha256(local_file(root, REQUIREMENTS))):
        raise ValueError("Replay environment must identify runtime, platform and retained requirements")


def _check_replay(root: Path, request: dict, outputs: dict[str, str]) -> dict:
    replay = load_json(local_file(root, REPLAY))
    if replay.get("status") != "matched":
        raise ValueError("offline replay receipt is not matched")
    if (not _schema(replay, 2) or replay.get("experimentId") != root.name
            or replay.get("studyId") != request["studyId"]):
        raise ValueError("Replay must name the reviewed experiment and study")
    targets = {"released-package": request["canonicalPackageSha256"]}
    if request["lineage"] is not None:
        targets["selected-attempt"] = request["lineage"]["attemptPackageSha256"]
    if not _digest(replay.get("packageSha256")) or targets.get(replay.get("target")) != replay["packageSha256"]:
        raise ValueError("Replay target does not identify the reviewed ZIP or its verified selected parent")
    comparison = replay.get("comparison")
    if (not isinstance(comparison, dict) or comparison.get("kind") != "exact-sha256"
            or not _text(comparison.get("path")) or not _digest(comparison.get("expectedSha256"))
            or outputs.get(comparison["path"]) != comparison["expectedSha256"]
            or comparison.get("observedSha256") != comparison["expectedSha256"]):
        raise ValueError("Replay comparison must match an exact retained output and observed digest")
    _check_performer(root, replay)
    return replay


def check_linkage(root: Path, package: Path, manifest: dict, verification: dict) -> tuple[dict, dict]:
    """Recheck all relationships from local bytes. No scientific code runs."""
    request_path = local_file(root, REQUEST)
    request = load_json(request_path)
    check_request(request, root, package, allow_v3_readback=True)
    linkage = load_json(local_file(root, LINKAGE))
    filename = linkage.get("releaseRequest")
    if (not _schema(linkage, 1) or linkage.get("requiredCompilerCommit") != COMPILER
            or not isinstance(filename, str) or not re.fullmatch(rf"{NAME}\.json", filename)
            or linkage.get("releaseRequestSha256") != sha256(request_path)):
        raise ValueError("Invalid retained release request binding")
    if root.parent.name == "experiments":
        reviewed = local_file(root.parent.parent, f"release-requests/{filename}")
        if sha256(reviewed) != linkage["releaseRequestSha256"]:
            raise ValueError("Retained release request differs from reviewed checkout")
    report = inspect_package(root, package, request["canonicalPackageSha256"])
    _check_identity(root, request, report, verification)
    outputs = _expected_outputs(request, report, manifest)
    return request, _check_replay(root, request, outputs)
