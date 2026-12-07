import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/audit-oem-overlay.py"
MODULE = importlib.util.spec_from_file_location("oem_overlay", SCRIPT)
AUDIT = importlib.util.module_from_spec(MODULE)
MODULE.loader.exec_module(AUDIT)
FIXTURES = json.loads(AUDIT.FIXTURES.read_text())
DMA = "include/linux/dma-map-ops.h"


def inputs(failed=False):
    common, msm = {}, dict(FIXTURES["vendor_wrapper"])
    for group in FIXTURES["groups"].values():
        for path, (origin, official, mixed) in group.items():
            (common if origin == "common" else msm)[path] = mixed if failed else official
    return common, msm


def commit_for(repo, paths, use_symlink=False):
    def git(*args, data=b""):
        return subprocess.run(
            ["git", "-C", repo, *args], input=data, capture_output=True, check=True,
        ).stdout.strip()

    def tree(entries):
        root, dirs = [], {}
        for path, oid in entries.items():
            first, sep, rest = path.partition("/")
            if sep:
                dirs.setdefault(first, {})[rest] = oid
            else:
                mode = "120000" if use_symlink and first == "dma-map-ops.h" else "100644"
                root.append(f"{mode} blob {oid}\t{first}")
        for dirname, children in dirs.items():
            root.append(f"040000 tree {tree(children)}\t{dirname}")
        return git("mktree", "--missing", data=("\n".join(root) + "\n").encode()).decode()

    git("init", "-q", "--object-format=sha1")
    return git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
               "commit-tree", tree(paths), "-m", "metadata-only fixture").decode()


class OverlayTests(unittest.TestCase):
    def check_states(self, pair, code, states):
        actual, result = AUDIT.evaluate(FIXTURES, *pair)
        self.assertEqual(actual, code)
        self.assertEqual({n: item["state"] for n, item in result["groups"].items()}, states)

    def test_official(self):
        self.check_states(inputs(), 0, dict.fromkeys(FIXTURES["groups"], "official-fixture-match"))

    def test_mixed(self):
        self.check_states(inputs(True), 1, dict.fromkeys(FIXTURES["groups"], "known-conflict"))

    def test_unreviewed_wrapper(self):
        common, msm = inputs(True)
        msm["build_with_bazel.py"] = "a" * 40
        self.check_states((common, msm), 2, dict.fromkeys(FIXTURES["groups"], "unknown"))

    def test_missing_input(self):
        common, msm = inputs()
        common.pop(DMA)
        self.check_states((common, msm), 2, {
            "scheduler": "official-fixture-match", "hibernate": "official-fixture-match", "dma": "unknown",
        })

    def test_known_conflict_is_not_hidden_by_an_unknown(self):
        common, msm = inputs(True)
        common[DMA] = "a" * 40
        self.check_states((common, msm), 1, {
            "scheduler": "known-conflict", "hibernate": "known-conflict", "dma": "unknown",
        })

    def run_cli(self, failed=False, symlink=False, bad_revision=False):
        common, msm = inputs(failed)
        with tempfile.TemporaryDirectory() as c, tempfile.TemporaryDirectory() as m:
            csha = commit_for(c, common, symlink)
            msha = commit_for(m, msm)
            # A dirty working-tree copy must not replace the commit identity.
            p = Path(c) / DMA
            p.parent.mkdir(parents=True)
            p.write_text("uncommitted worktree input")
            return subprocess.run(
                ["python3", SCRIPT, "--common-repo", c, "--common-commit",
                 "HEAD" if bad_revision else csha, "--msm-repo", m, "--msm-commit", msha],
                capture_output=True, text=True,
            )

    def test_cli_official_and_mixed_committed_paths(self):
        for failed in (False, True):
            with self.subTest(failed=failed):
                run = self.run_cli(failed)
                self.assertEqual(run.returncode, int(failed), run.stderr)
                evidence = json.loads(run.stdout)
                self.assertEqual(evidence["scope"], "committed-input-identities-only")
                self.assertTrue(evidence["wrapper_matches"])

    def test_cli_rejects_non_commit_ref(self):
        run = self.run_cli(bad_revision=True)
        self.assertEqual(run.returncode, 2)
        self.assertEqual(run.stdout, "")

    def test_cli_treats_symlink_as_unknown(self):
        run = self.run_cli(symlink=True)
        self.assertEqual(run.returncode, 2)
        self.assertEqual(json.loads(run.stdout)["groups"]["dma"]["state"], "unknown")


if __name__ == "__main__":
    unittest.main()
