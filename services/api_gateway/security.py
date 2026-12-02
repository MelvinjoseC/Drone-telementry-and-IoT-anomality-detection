"""
security.py
─────────────────────────────────────────────────────────────────────────────
Zero-Trust IoT Device Security, HMAC Request Signing & Anti-Replay Engine.

Protects ingestion endpoints against:
1. Telemetry spoofing and unauthorized drone impersonation (HMAC-SHA256)
2. Man-in-the-middle payload tampering
3. Replay attacks using nonce cache and timestamp drift validation
─────────────────────────────────────────────────────────────────────────────
"""

import hashlib
import hmac
import time
from collections import deque
from typing import Dict, Optional, Set, Tuple


class HMACAuthManager:
    """
    Cryptographic Device Identity & Integrity Manager.
    Validates per-device pre-shared keys (PSK) or root master keys with SHA-256 HMAC.
    """

    def __init__(
        self,
        master_secret: str = "drone-iot-enterprise-master-key-2026",
        max_drift_seconds: int = 300,
        nonce_cache_size: int = 10000,
    ) -> None:
        self.master_secret = master_secret.encode("utf-8")
        self.max_drift_seconds = max_drift_seconds
        self.seen_nonces: Set[str] = set()
        self.nonce_queue: deque = deque(maxlen=nonce_cache_size)
        self.device_keys: Dict[str, bytes] = {}

    def register_device(self, device_id: str, secret_key: Optional[str] = None) -> str:
        """Register a device with a dedicated PSK or derive one deterministically from master."""
        if secret_key:
            key_bytes = secret_key.encode("utf-8")
        else:
            # Deterministic key derivation via HMAC-SHA256(Master, DeviceID)
            key_bytes = hmac.new(
                self.master_secret, device_id.encode("utf-8"), hashlib.sha256
            ).digest()
        self.device_keys[device_id] = key_bytes
        return key_bytes.hex()

    def get_device_key(self, device_id: str) -> bytes:
        """Retrieve or automatically derive key for registered or trusted devices."""
        if device_id in self.device_keys:
            return self.device_keys[device_id]
        # Auto-derive from master secret
        return hmac.new(self.master_secret, device_id.encode("utf-8"), hashlib.sha256).digest()

    def sign_request(self, device_id: str, payload_bytes: bytes, timestamp: int, nonce: str) -> str:
        """Compute HMAC-SHA256 signature for outgoing payload."""
        key = self.get_device_key(device_id)
        payload_digest = hashlib.sha256(payload_bytes).hexdigest()
        signing_str = f"{device_id}:{timestamp}:{nonce}:{payload_digest}".encode("utf-8")
        sig = hmac.new(key, signing_str, hashlib.sha256).hexdigest()
        return sig

    def verify_request(
        self,
        device_id: str,
        payload_bytes: bytes,
        signature: str,
        timestamp: int,
        nonce: str,
    ) -> Tuple[bool, Optional[str]]:
        """
        Verify request signature, freshness, and nonce uniqueness.
        Returns (is_valid, rejection_reason).
        """
        # 1. Anti-replay: Check timestamp drift
        now = int(time.time())
        if abs(now - timestamp) > self.max_drift_seconds:
            return (
                False,
                f"Timestamp drift exceeded ({abs(now - timestamp)}s > {self.max_drift_seconds}s)",
            )

        # 2. Anti-replay: Check nonce uniqueness
        nonce_id = f"{device_id}:{nonce}"
        if nonce_id in self.seen_nonces:
            return False, "Replay attack detected: duplicate nonce reuse"

        # 3. Cryptographic signature check
        expected_sig = self.sign_request(device_id, payload_bytes, timestamp, nonce)
        if not hmac.compare_digest(expected_sig, signature):
            return False, "Cryptographic signature verification mismatch"

        # Record nonce in cache
        if len(self.nonce_queue) == self.nonce_queue.maxlen:
            oldest = self.nonce_queue.popleft()
            self.seen_nonces.discard(oldest)

        self.nonce_queue.append(nonce_id)
        self.seen_nonces.add(nonce_id)
        return True, None
