# ADR 0004: Integrated Gateway Resilience, Zero-Trust Verification, and Binary Ingestion

## Status
**Accepted** (v2.6.0)

## Context
In v2.5.0, the platform introduced individual security (`HMACAuthManager`), resilience (`TokenBucketRateLimiter`, `CircuitBreaker`), distributed tracing (`TelemetryTracer`), swarm de-confliction (`SwarmCoordinationEngine`), time-series downsampling (`TimeSeriesAggregator`), and binary framing (`TelemetryBinaryCodec`). However, these components remained decoupled from the FastAPI ingestion gateway and edge simulator runtime.

## Decision
1. **Gateway Middleware Pipeline**:
   - Request-scoped W3C `traceparent` extraction/injection (`TelemetryTracer`) and `X-Trace-Id` correlation headers on all HTTP responses.
   - Bounded LRU/TTL `TokenBucketRateLimiter` guarding `/api/v1/*` routes with HTTP `429` + `Retry-After` backpressure.
   - `CircuitBreaker` isolation wrapping anomaly evaluation paths to prevent cascading latency degradation.
   - Configurable Zero-Trust HMAC-SHA256 verification (`ENABLE_HMAC_AUTH=true`) with anti-replay nonce caching, device revocation, and key rotation.
2. **Real-Time Swarm, Rollup, & Binary Endpoints**:
   - Every drone frame updates `SwarmCoordinationEngine`, exposing `/api/v1/swarm/status` and `/api/v1/swarm/alerts`.
   - History endpoints support `?downsample=N` via LTTB and `/summary` statistical rollups.
   - `POST /api/v1/telemetry/binary` decodes compact `TelemetryBinaryCodec` frames (>70% wire size reduction) directly into the unified ingestion pipeline and `TelemetryBrokerAdapter` event bus.
3. **Edge Store-and-Forward Spooling**:
   - `OfflineTelemetrySpooler` persists undelivered MQTT frames atomically under `OFFLINE_SPOOL_DIR` with bounded ring-buffer eviction and FIFO flush upon reconnection.

## Consequences
- **Positive**: End-to-end observability, DDoS/replay protection, real-time swarm collision visibility, and zero-loss edge buffering across intermittent links.
- **Negative**: Additional configuration surface (`ENABLE_HMAC_AUTH`, `ENABLE_RATE_LIMIT`, `BROKER_BACKEND`, `OFFLINE_SPOOL_DIR`); mitigated via safe defaults and `.env.example` documentation.
