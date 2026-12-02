"""
test_security.py
─────────────────────────────────────────────────────────────────────────────
Unit tests for Zero-Trust HMAC Device Authentication & Anti-Replay Engine.
─────────────────────────────────────────────────────────────────────────────
"""

import json
import os
import sys
import time
import unittest

root_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "../.."))
gateway_dir = os.path.join(root_dir, "services", "api_gateway")
for p in [root_dir, gateway_dir]:
    if p not in sys.path:
        sys.path.insert(0, p)

from security import HMACAuthManager


class TestSecurity(unittest.TestCase):

    def setUp(self):
        self.auth = HMACAuthManager(master_secret="test-secret-suite-2026", max_drift_seconds=60)
        self.device_id = "DRONE-SEC-01"
        self.payload = json.dumps(
            {"drone_id": self.device_id, "lat": 37.77, "battery": 90.0}
        ).encode("utf-8")

    def test_valid_signature_verification(self):
        now = int(time.time())
        nonce = "unique-nonce-001"
        sig = self.auth.sign_request(self.device_id, self.payload, now, nonce)

        is_valid, err = self.auth.verify_request(self.device_id, self.payload, sig, now, nonce)
        self.assertTrue(is_valid)
        self.assertIsNone(err)

    def test_tampered_payload_rejected(self):
        now = int(time.time())
        nonce = "unique-nonce-002"
        sig = self.auth.sign_request(self.device_id, self.payload, now, nonce)

        tampered_payload = json.dumps(
            {"drone_id": self.device_id, "lat": 37.77, "battery": 10.0}
        ).encode("utf-8")
        is_valid, err = self.auth.verify_request(self.device_id, tampered_payload, sig, now, nonce)
        self.assertFalse(is_valid)
        self.assertIn("signature verification mismatch", err)

    def test_anti_replay_duplicate_nonce_rejected(self):
        now = int(time.time())
        nonce = "unique-nonce-003"
        sig = self.auth.sign_request(self.device_id, self.payload, now, nonce)

        # First verification succeeds
        ok1, _ = self.auth.verify_request(self.device_id, self.payload, sig, now, nonce)
        self.assertTrue(ok1)

        # Replay attempt with same nonce rejected
        ok2, err2 = self.auth.verify_request(self.device_id, self.payload, sig, now, nonce)
        self.assertFalse(ok2)
        self.assertIn("duplicate nonce reuse", err2)

    def test_expired_timestamp_rejected(self):
        stale_time = int(time.time()) - 120  # 120s ago (drift threshold is 60s)
        nonce = "unique-nonce-004"
        sig = self.auth.sign_request(self.device_id, self.payload, stale_time, nonce)

        ok, err = self.auth.verify_request(self.device_id, self.payload, sig, stale_time, nonce)
        self.assertFalse(ok)
        self.assertIn("Timestamp drift exceeded", err)


if __name__ == "__main__":
    unittest.main()
