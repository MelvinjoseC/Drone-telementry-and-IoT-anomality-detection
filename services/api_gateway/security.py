"""
security.py
─────────────────────────────────────────────────────────────────────────────
Zero-Trust IoT Device Security, HMAC Request Signing & Anti-Replay Engine.

Protects ingestion endpoints against:
1. Telemetry spoofing and unauthorized drone impersonation (HMAC-SHA256)
2. Man-in-the-middle payload tampering
3. Replay attacks using nonce cache and timestamp drift validation
4. Compromised device revocation and cryptographic key rotation
─────────────────────────────────────────────────────────────────────────────
"""

import hashlib
import hmac
import os
import secrets
import threading
import time
from collections import deque
from typing import Deque, Dict, Optional, Set, Tuple


class HMACAuthManager:
    """
    Cryptographic Device Identity & Integrity Manager.
    Validates per-device pre-shared keys (PSK) or root master keys with SHA-256 HMAC.
    """

    def __init__(
        self,
        master_secret: Optional[str] = None,
        max_drift_seconds: int = 300,
        nonce_cache_size: int = 10000,
    ) -> None:
        resolved_secret = master_secret or os.environ.get(
            "HMAC_MASTER_SECRET", "drone-iot-enterprise-master-key-2026"
        )
        self.master_secret = resolved_secret.encode("utf-8")
        self.max_drift_seconds = max_drift_seconds
        self.seen_nonces: Set[str] = set()
        self.nonce_queue: Deque[str] = deque(maxlen=nonce_cache_size)
        self.device_keys: Dict[str, bytes] = {}
        self.revoked_devices: Set[str] = set()
        self._lock = threading.Lock()

    def register_device(self, device_id: str, secret_key: Optional[str] = None) -> str:
        """Register a device with a dedicated PSK or derive one deterministically from master."""
        if secret_key:
            key_bytes = secret_key.encode("utf-8")
        else:
            key_bytes = hmac.new(
                self.master_secret, device_id.encode("utf-8"), hashlib.sha256
            ).digest()
        with self._lock:
            self.device_keys[device_id] = key_bytes
            self.revoked_devices.discard(device_id)
        return key_bytes.hex()

    def rotate_device_key(self, device_id: str) -> str:
        """Generate and install a fresh cryptographically random PSK for a device."""
        new_secret = secrets.token_hex(32)
        return self.register_device(device_id, secret_key=new_secret)

    def revoke_device(self, device_id: str) -> None:
        """Revoke a device identity so all future signed requests are rejected."""
        with self._lock:
            self.revoked_devices.add(device_id)
            self.device_keys.pop(device_id, None)

    def unrevoke_device(self, device_id: str) -> None:
        """Restore a previously revoked device identity."""
        with self._lock:
            self.revoked_devices.discard(device_id)

    def get_device_key(self, device_id: str) -> bytes:
        """Retrieve or automatically derive key for registered or trusted devices."""
        with self._lock:
            if device_id in self.device_keys:
                return self.device_keys[device_id]
        return hmac.new(self.master_secret, device_id.encode("utf-8"), hashlib.sha256).digest()

    def sign_request(self, device_id: str, payload_bytes: bytes, timestamp: int, nonce: str) -> str:
        """Compute HMAC-SHA256 signature for outgoing payload."""
        key = self.get_device_key(device_id)
        payload_digest = hashlib.sha256(payload_bytes).hexdigest()
        signing_str = f"{device_id}:{timestamp}:{nonce}:{payload_digest}".encode("utf-8")
        return hmac.new(key, signing_str, hashlib.sha256).hexdigest()

    def verify_request(
        self,
        device_id: str,
        payload_bytes: bytes,
        signature: str,
        timestamp: int,
        nonce: str,
    ) -> Tuple[bool, Optional[str]]:
        """
        Verify request signature, device revocation status, freshness, and nonce uniqueness.
        Returns (is_valid, rejection_reason).
        """
        if not device_id or not nonce or not signature:
            return False, "Missing required authentication fields"

        with self._lock:
            if device_id in self.revoked_devices:
                return False, f"Device '{device_id}' has been revoked"

            now = int(time.time())
            if abs(now - timestamp) > self.max_drift_seconds:
                return (
                    False,
                    f"Timestamp drift exceeded ({abs(now - timestamp)}s > {self.max_drift_seconds}s)",
                )

            nonce_id = f"{device_id}:{nonce}"
            if nonce_id in self.seen_nonces:
                return False, "Replay attack detected: duplicate nonce reuse"

        expected_sig = self.sign_request(device_id, payload_bytes, timestamp, nonce)
        if not hmac.compare_digest(expected_sig, signature):
            return False, "Cryptographic signature verification mismatch"

        with self._lock:
            nonce_id = f"{device_id}:{nonce}"
            if nonce_id in self.seen_nonces:
                return False, "Replay attack detected: duplicate nonce reuse"
            if len(self.nonce_queue) == self.nonce_queue.maxlen:
                oldest = self.nonce_queue.popleft()
                self.seen_nonces.discard(oldest)
            self.nonce_queue.append(nonce_id)
            self.seen_nonces.add(nonce_id)
        return True, None
