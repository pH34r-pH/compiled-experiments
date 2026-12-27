"""Compare the selected release inputs to ordinary blobs in the reviewed archive commit."""

import os
from pathlib import Path
import re
import subprocess

from archive_linkage import LINKAGE, NAME, load_json, local_file


def _git(root: Path, *args: str, data: bytes | None = None) -> bytes:
    return subprocess.check_output(
        ["git", "--no-replace-objects", "--literal-pathspecs", *args],
        cwd=root, input=data, timeout=60,
    )


def _reviewed_tree(root: Path, commit: str, experiment: str, request: str) -> dict[bytes, bytes]:
    raw = _git(root, "ls-tree", "--full-tree", "-rz", commit, "--", experiment, request)
    result = {}
    for row in raw.split(b"\0"):
        if not row:
            continue
        header, name = row.split(b"\t", 1)
        mode, kind, object_id = header.split()
        if mode not in {b"100644", b"100755"} or kind != b"blob" or name in result:
            raise ValueError("Expected ordinary files in reviewed archive")
        result[name] = object_id
    return result


def _working_paths(root: Path, directory: Path, request: str) -> list[bytes]:
    local_file(root, request)
    paths = [request.encode("utf-8")]
    if directory.parent.is_symlink() or directory.is_symlink() or not directory.is_dir():
        raise ValueError("Expected ordinary reviewed archive directory")
    for item in directory.rglob("*"):
        if item.is_symlink() or not (item.is_dir() or item.is_file()):
            raise ValueError("Expected ordinary reviewed archive inputs")
        if item.is_file():
            path = item.relative_to(root).as_posix()
            if "\n" in path or "\r" in path:
                raise ValueError("Invalid reviewed archive path")
            paths.append(os.fsencode(path))
    return paths


def check_reviewed_files(directory: Path, commit: str) -> None:
    """Check raw file bytes, including release status receipts, independently of the index."""
    root = directory.parent.parent
    if (not re.fullmatch(r"[0-9a-f]{40}", commit)
            or _git(root, "rev-parse", "HEAD").strip() != commit.encode("ascii")):
        raise ValueError("Checkout differs from the reviewed archive commit")
    filename = load_json(local_file(directory, LINKAGE)).get("releaseRequest")
    if not isinstance(filename, str) or not re.fullmatch(rf"{NAME}\.json", filename):
        raise ValueError("Invalid reviewed archive request name")
    request = "release-requests/" + filename
    expected = _reviewed_tree(root, commit, directory.relative_to(root).as_posix(), request)
    paths = _working_paths(root, directory, request)
    if set(paths) != expected.keys():
        raise ValueError("Selected file inventory differs from the reviewed archive")
    # Raw hashing avoids trusting clean filters, index flags or cached stat information.
    hashes = _git(root, "hash-object", "--no-filters", "--stdin-paths", data=b"\n".join(paths) + b"\n")
    if hashes.splitlines() != [expected[path] for path in paths]:
        raise ValueError("Selected file bytes differ from the reviewed archive")
