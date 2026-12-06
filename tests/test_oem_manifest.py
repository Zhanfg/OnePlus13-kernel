#!/usr/bin/env python3
"""Exercise the OEM entry point's manifest gate without fetching kernel trees."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = Path("manifests/oem-container-pinned.xml")
SCRIPT = Path("scripts/build-oem-container.sh")


class ManifestGate(unittest.TestCase):
    def run_fixture(self, mode):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for path in (MANIFEST, SCRIPT, Path('scripts/verify-resolved-manifest.py')):
                (root / path).parent.mkdir(exist_ok=True)
                shutil.copyfile(ROOT / path, root / path)

            def git(*args):
                return subprocess.check_output(["git", "-C", temp, *args], text=True).strip()

            git("init", "-q")
            git("config", "user.name", "Manifest gate test")
            git("config", "user.email", "fixture@example.invalid")
            git("add", ".")
            git("commit", "-qm", "pinned manifest")
            pinned_sha = git("rev-parse", "HEAD")
            bin_dir = root / "bin"
            bin_dir.mkdir()
            stub = bin_dir / "repo"
            stub.write_text("""#!/usr/bin/env bash
set -euo pipefail
if [[ "$1" == init ]]; then
    [[ "$4" == -b && "$5" == "$EXPECTED_SHA" ]]
    [[ "$6" == -m && "$7" == manifests/oem-container-pinned.xml ]]
    git clone -q "$FIXTURE_ROOT" .repo/manifests
    if [[ "$FIXTURE_MODE" == wrong-head ]]; then
        git -C .repo/manifests -c user.name=fixture -c user.email=fixture@example.invalid commit --allow-empty -qm wrong
    elif [[ "$FIXTURE_MODE" == wrong-xml ]]; then
        printf '\\n' >> ".repo/manifests/$7"
    fi
elif [[ "$1" == sync ]]; then
    touch "$FIXTURE_ROOT/sync-started"
    if [[ "$FIXTURE_MODE" == drift-after-sync ]]; then
        git -C .repo/manifests -c user.name=fixture -c user.email=fixture@example.invalid commit --allow-empty -qm drift
    fi
elif [[ "$1" == manifest ]]; then
    touch "$FIXTURE_ROOT/manifest-requested"
    cp ".repo/manifests/manifests/oem-container-pinned.xml" "$4"
fi
""")
            stub.chmod(0o755)
            env = dict(os.environ, EXPECTED_SHA=pinned_sha, FIXTURE_ROOT=temp, FIXTURE_MODE=mode)
            env["PATH"] = f"{bin_dir}:{env['PATH']}"
            run = subprocess.run(["bash", root / SCRIPT], env=env, capture_output=True, text=True)
            self.assertEqual((root / "evidence/control.sha").read_text().strip(), pinned_sha)
            return run, (root / "sync-started").exists(), (root / "manifest-requested").exists()

    def test_pinned_checkout_reaches_sync_and_resolved_manifest(self):
        _, synced, exported = self.run_fixture("pinned")
        self.assertTrue(synced)
        self.assertTrue(exported)

    def test_wrong_manifest_commit_stops_before_sync(self):
        run, synced, _ = self.run_fixture("wrong-head")
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("Manifest commit mismatch", run.stderr)
        self.assertFalse(synced)

    def test_changed_manifest_bytes_stop_before_sync(self):
        run, synced, _ = self.run_fixture("wrong-xml")
        self.assertNotEqual(run.returncode, 0)
        self.assertFalse(synced)

    def test_manifest_drift_after_sync_stops_before_build(self):
        run, synced, exported = self.run_fixture("drift-after-sync")
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("Manifest commit mismatch", run.stderr)
        self.assertTrue(synced)
        self.assertFalse(exported)


if __name__ == "__main__":
    unittest.main()
