"""Run the release ref guard with synthetic, read-only Git responses."""
import os
from pathlib import Path
import shutil
import subprocess
import textwrap
import unittest


WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/publish-release.yml"
MAIN = "refs/heads/main"
TAG = "refs/tags/sample-v1"
HEAD = "a" * 40


class PublicationRefTests(unittest.TestCase):
    def setUp(self):
        source = textwrap.dedent(WORKFLOW.read_text(encoding="utf-8").split("      - name: Create GitHub release\n")[1]
                                 .split("        run: |\n")[1])
        start = source.index("require_reviewed_ref() {")
        end = source.index("\n}", start) + 2
        self.guard = source[start:end]
        self.commands = source[end:]

    def test_order_of_ref_reads_and_writes(self):
        before_tag, after_tag = self.commands.split('git push origin "$ARCHIVE_COMMIT:refs/tags/$TAG"')
        before_release, after_release = after_tag.split("gh release create --verify-tag")
        self.assertEqual(before_tag.strip(), "require_reviewed_ref refs/heads/main")
        self.assertTrue(before_release.endswith(
            'require_reviewed_ref "refs/tags/$TAG"\nrequire_reviewed_ref refs/heads/main\n'))
        self.assertNotIn("git push", after_release)

    def test_ref_must_be_available_unambiguous_and_unchanged(self):
        bash = shutil.which("bash")
        if os.name == "nt":
            git = shutil.which("git")
            binary = Path(git).parents[1] / "bin/bash.exe" if git else None
            bash = str(binary) if binary and binary.is_file() else None
        if not bash:
            self.skipTest("Bash required to run the workflow guard")
        stub = """
set -euo pipefail
ARCHIVE_COMMIT="$1"
expected_ref="$2"
response="$3"
rc="$4"
git() {
  [[ "$*" == "ls-remote --exit-code --refs origin $expected_ref" ]] || return 20
  printf '%s\\n' "$response"
  return "$rc"
}
"""
        for ref in (MAIN, TAG):
            line = HEAD + "\t" + ref
            for response, rc, valid in (
                (line, 0, True), ("", 0, False), (line, 2, False),
                ("b" * 40 + "\t" + ref, 0, False), (line + "-other", 0, False),
                (line + "\n" + line, 0, False),
            ):
                with self.subTest(ref=ref, response=response, rc=rc):
                    command = stub + self.guard + '\nrequire_reviewed_ref "$expected_ref"\n'
                    result = subprocess.run(
                        [bash, "--noprofile", "--norc", "-c", command, "guard", HEAD, ref, response, str(rc)],
                        capture_output=True, timeout=10, env={k: os.environ[k] for k in ("SYSTEMROOT", "PATH") if k in os.environ},
                    )
                    self.assertEqual(result.returncode == 0, valid, result.stderr)
