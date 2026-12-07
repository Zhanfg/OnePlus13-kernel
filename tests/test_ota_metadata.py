import base64
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
import warnings
import zipfile


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/inspect-ota-metadata.py"
META_PATH = "META-INF/com/android/metadata"
FINGERPRINT = "Test/vendor/device:17/MOCK/123:user/release-keys"
META = f"ota-type=AB\npre-device=fixture|secondary\npost-build={FINGERPRINT}\npost-build-incremental=123\n"
PAYLOAD = b"CrAU" + b"synthetic placeholder"
HASH = base64.b64encode(b"x" * 32).decode()
PROPS = f"FILE_SIZE={len(PAYLOAD)}\nMETADATA_SIZE=4\nFILE_HASH={HASH}\nMETADATA_HASH={HASH}\n"


class OtaMetadata(unittest.TestCase):
    def run_fixture(self, *flags, meta=META, props=PROPS, payload=PAYLOAD, duplicate=False):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "fixture.zip"
            with zipfile.ZipFile(path, "w") as z:
                z.writestr(META_PATH, meta)
                if duplicate:
                    with warnings.catch_warnings():
                        warnings.simplefilter("ignore", UserWarning)
                        z.writestr(META_PATH, meta)
                z.writestr("payload_properties.txt", props)
                z.writestr("payload.bin", payload)
            return subprocess.run(["python3", SCRIPT, path, *flags],
                                  text=True, capture_output=True)

    def test_metadata_is_not_authentication(self):
        out = self.run_fixture("--expect-device", "secondary", "--expect-post-build",
                               FINGERPRINT, "--expect-incremental", "123",
                               "--require-no-source-build")
        self.assertEqual(out.returncode, 0, out.stderr)
        report = json.loads(out.stdout)
        self.assertTrue(report["expected_identity_matched"])
        for key in ("signature_verified", "payload_hash_verified", "module_imports_verified"):
            self.assertFalse(report[key])

    def test_no_expected_identity_is_not_a_match(self):
        out = self.run_fixture()
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertFalse(json.loads(out.stdout)["expected_identity_matched"])

    def test_wrong_device_and_incremental_each_fail(self):
        for flag in ("--expect-device", "--expect-incremental", "--expect-post-build"):
            with self.subTest(flag=flag):
                out = self.run_fixture(flag, "wrong")
                self.assertEqual(out.returncode, 1)
                self.assertEqual(out.stdout, "")

    def test_incremental_constraint_is_reported_and_optionally_rejected(self):
        meta = META + "pre-build-incremental=122\n"
        run = self.run_fixture(meta=meta)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertTrue(json.loads(run.stdout)["source_build_declared"])
        out = self.run_fixture("--require-no-source-build", meta=meta)
        self.assertEqual(out.returncode, 1)

    def test_rejects_duplicate_entry_and_duplicate_key(self):
        self.assertEqual(self.run_fixture(duplicate=True).returncode, 1)
        self.assertEqual(self.run_fixture(meta=META + "ota-type=AB\n").returncode, 1)

    def test_rejects_non_ab_and_invalid_payload(self):
        self.assertEqual(self.run_fixture(meta=META.replace("=AB", "=BLOCK")).returncode, 1)
        self.assertEqual(self.run_fixture(payload=b"FAIL" + PAYLOAD[4:]).returncode, 1)
        self.assertEqual(self.run_fixture(payload=PAYLOAD + b"x").returncode, 1)

    def test_rejects_oversized_metadata_and_invalid_hash(self):
        self.assertEqual(self.run_fixture(meta=META + "\n" * 65536).returncode, 1)
        self.assertEqual(self.run_fixture(props=PROPS.replace(HASH, "!")).returncode, 1)
