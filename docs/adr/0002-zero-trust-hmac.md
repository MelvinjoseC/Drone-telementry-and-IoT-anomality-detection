# ADR 0002: Zero-Trust HMAC-SHA256 Request Signing and Anti-Replay

## Status
**Accepted** (v2.5.0)

## Context
IoT edge devices (drones, weather stations, environmental sensors) stream critical physical operational data over cellular, satellite, and WiFi networks. Traditional static bearer tokens (e.g. `Authorization: Bearer <API_KEY>`) present severe security vulnerabilities:
1. If intercepted over unpinned TLS or misconfigured proxies, tokens grant full impersonation access indefinitely.
2. They do not ensure cryptographic message integrity; intermediate proxies or corrupted cellular repeaters could alter altitude or battery values without invalidating the token.
3. They allow replay attacks: an attacker capturing a legitimate telemetry frame can re-transmit it repeatedly, poisoning anomaly models or blinding operators.

## Decision
We implemented a zero-trust per-request authentication framework (`HMACAuthManager`) based on:
1. **Cryptographic Signing**: Every ingest payload is signed with $\text{HMAC-SHA256}(K_{device}, \text{device\_id} : \text{timestamp} : \text{nonce} : \text{SHA256(payload)})$.
2. **Deterministic Key Derivation**: Per-device keys ($K_{device}$) are derived cryptographically from a secure master key using HKDF-style HMAC hashing, avoiding manual preshared key provisioning bottlenecks.
3. **Sliding Window Freshness**: Requests with timestamps drifting more than $\pm 300\text{s}$ from gateway UTC clock are rejected.
4. **Bounded Nonce Deduplication Cache**: Nonces are stored in an in-memory queue to guarantee idempotency and detect replay attacks immediately.

## Consequences
- **Positive**: Complete payload integrity verification, zero replay vulnerability, and robust authentication without TLS client cert provisioning overhead on constrained microcontrollers.
- **Negative**: Requires devices to maintain NTP time synchronization; mitigated by generous 5-minute drift allowance.
