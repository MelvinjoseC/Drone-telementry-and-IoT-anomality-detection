"""
main.py
─────────────────────────────────────────────────────────────────────────────
High-Throughput FastAPI Ingestion & Real-Time WebSocket Gateway.

Endpoints:
- GET  /healthz                           : Service health check
- GET  /metrics                           : System telemetry counters
- POST /api/v1/telemetry/drone            : Direct HTTP ingestion for Drone Telemetry
- POST /api/v1/telemetry/sensor           : Direct HTTP ingestion for IoT Sensor Telemetry
- GET  /api/v1/drones/{drone_id}/history  : Historical drone flight positions
- GET  /api/v1/sensors/{device_id}/history: Historical sensor metrics
- GET  /api/v1/anomalies                  : Active anomaly alerts feed
- POST /api/v1/drones/{drone_id}/fault    : Trigger dynamic fault injection
- WS   /ws/telemetry                      : Real-time broadcast stream for Dashboards
─────────────────────────────────────────────────────────────────────────────
"""

import logging
import math
import os
import sys
import time
from collections import deque
from datetime import datetime, timezone
from typing import Any, Deque, Dict, List, Optional, Set

from fastapi import Depends, FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse, Response

# Add project engine paths to sys.path
root_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "../.."))
drone_engine_dir = os.path.join(root_dir, "projects", "drone-telemetry-pipeline", "engine")
iot_engine_dir = os.path.join(root_dir, "projects", "iot-anomaly-detection", "engine")

for p in [root_dir, drone_engine_dir, iot_engine_dir]:
    if p not in sys.path:
        sys.path.append(p)

CompositeFlightAnomalyDetector: Any
try:
    from flight_anomaly_detector import CompositeFlightAnomalyDetector as _FlightDet

    CompositeFlightAnomalyDetector = _FlightDet
except Exception:
    CompositeFlightAnomalyDetector = None

CompositeAnomalyDetector: Any
try:
    from anomaly_detector import CompositeAnomalyDetector as _SensorDet

    CompositeAnomalyDetector = _SensorDet
except Exception:
    CompositeAnomalyDetector = None

SwarmCoordinationEngine: Any
try:
    from swarm_engine import SwarmCoordinationEngine as _SwarmEngine

    SwarmCoordinationEngine = _SwarmEngine
except Exception:
    SwarmCoordinationEngine = None

TelemetryBinaryCodec: Any
try:
    from telemetry_proto.telemetry_codec import TelemetryBinaryCodec as _BinaryCodec

    TelemetryBinaryCodec = _BinaryCodec
except Exception:
    TelemetryBinaryCodec = None

from .broker_adapter import create_broker_adapter
from .models import (
    DroneTelemetryInput,
    FaultInjectionRequest,
    HealthResponse,
    IngestResponse,
    SensorReadingInput,
)
from .resilience import CircuitBreaker, CircuitBreakerOpenException, TokenBucketRateLimiter
from .security import HMACAuthManager
from .telemetry_tracer import TelemetryTracer
from .timeseries_aggregator import TimeSeriesAggregator

# ── Logging ───────────────────────────────────────
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("TelemetryGateway")

API_VERSION = "2.6.0"
VALID_FAULT_TYPES = {
    "NONE",
    "GPS_JUMP",
    "ROTOR_STALL",
    "BATTERY_RUNAWAY",
    "GEOFENCE_BREACH",
    "SENSOR_DESYNC",
}

# ── FastAPI App ───────────────────────────────────
app = FastAPI(
    title="Drone & IoT Telemetry Gateway API",
    description="Enterprise Ingestion & Real-time WebSocket Streaming Service for Drone Fleet and IoT Sensors.",
    version=API_VERSION,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def rate_limit_middleware(request: Request, call_next: Any) -> Response:
    """Apply token bucket rate limiting on ingestion and API endpoints."""
    if os.environ.get(
        "ENABLE_RATE_LIMIT", "true"
    ).lower() == "true" and request.url.path.startswith("/api/v1/"):
        client_key = request.headers.get("X-Device-Id") or (
            request.client.host if request.client else "anonymous"
        )
        if not rate_limiter.acquire(client_key, 1.0):
            metrics["rate_limited_requests"] += 1
            retry_after = max(1, int(rate_limiter.retry_after_seconds(client_key, 1.0)))
            return JSONResponse(
                status_code=429,
                content={"detail": "Telemetry ingestion rate limit exceeded"},
                headers={"Retry-After": str(retry_after)},
            )
    res: Response = await call_next(request)
    return res


@app.middleware("http")
async def trace_context_middleware(request: Request, call_next: Any) -> Response:
    """Propagate W3C traceparent spans and attach trace correlation headers."""
    incoming_tp = request.headers.get("traceparent", "")
    extracted = TelemetryTracer.extract_w3c_header(
        incoming_tp, name=f"{request.method} {request.url.path}"
    )
    span = extracted or TelemetryTracer.start_span(
        f"{request.method} {request.url.path}",
        attributes={"method": request.method, "path": request.url.path},
    )
    response: Response = await call_next(request)
    response.headers["traceparent"] = TelemetryTracer.inject_w3c_header(span)
    response.headers["X-Trace-Id"] = span.trace_id
    return response


# ── In-Memory Telemetry State & Metric Buffers ────
START_TIME = time.time()
drone_history: Dict[str, Deque[Dict[str, Any]]] = {}
sensor_history: Dict[str, Deque[Dict[str, Any]]] = {}
recent_anomalies: Deque[Dict[str, Any]] = deque(maxlen=200)

metrics = {
    "drone_frames_ingested": 0,
    "sensor_frames_ingested": 0,
    "anomalies_detected": 0,
    "rate_limited_requests": 0,
    "auth_failures": 0,
}

# ── Resilience & Anomaly Detectors ────────────────
rate_limiter = TokenBucketRateLimiter(
    capacity=float(os.environ.get("RATE_LIMIT_CAPACITY", "200")),
    refill_rate_per_sec=float(os.environ.get("RATE_LIMIT_RPS", "100")),
)
detector_circuit = CircuitBreaker(
    name="anomaly_detector", failure_threshold=5, recovery_timeout_sec=10.0
)
auth_manager = HMACAuthManager()
broker_adapter = create_broker_adapter(os.environ.get("BROKER_BACKEND", "memory"))
broker_adapter.connect()
flight_detector = CompositeFlightAnomalyDetector() if CompositeFlightAnomalyDetector else None
sensor_detector = CompositeAnomalyDetector() if CompositeAnomalyDetector else None
swarm_engine = SwarmCoordinationEngine() if SwarmCoordinationEngine else None


async def verify_device_signature(request: Request) -> None:
    """Enforce Zero-Trust HMAC-SHA256 verification when ENABLE_HMAC_AUTH=true."""
    if os.environ.get("ENABLE_HMAC_AUTH", "false").lower() != "true":
        return
    device_id = request.headers.get("X-Device-Id", "")
    ts_raw = request.headers.get("X-Device-Timestamp", "")
    nonce = request.headers.get("X-Device-Nonce", "")
    signature = request.headers.get("X-Device-Signature", "")
    try:
        timestamp = int(ts_raw)
    except ValueError:
        raise HTTPException(status_code=401, detail="Invalid or missing X-Device-Timestamp header")

    body = await request.body()
    valid, reason = auth_manager.verify_request(device_id, body, signature, timestamp, nonce)
    if not valid:
        metrics["auth_failures"] += 1
        raise HTTPException(status_code=401, detail=reason or "HMAC authentication failed")


# ── WebSocket Connection Manager ──────────────────
class ConnectionManager:
    def __init__(self) -> None:
        self.active_connections: Set[WebSocket] = set()

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self.active_connections.add(websocket)
        logger.info(f"WebSocket client connected. Total clients: {len(self.active_connections)}")

    def disconnect(self, websocket: WebSocket) -> None:
        self.active_connections.discard(websocket)
        logger.info(f"WebSocket client disconnected. Total clients: {len(self.active_connections)}")

    async def broadcast(self, message: Dict[str, Any]) -> None:
        for connection in list(self.active_connections):
            try:
                await connection.send_json(message)
            except Exception:
                self.active_connections.discard(connection)


manager = ConnectionManager()


# ── REST Endpoints ────────────────────────────────
@app.get("/healthz", response_model=HealthResponse)
async def health_check() -> HealthResponse:
    """Service health check and uptime probe."""
    return HealthResponse(
        status="healthy",
        version=API_VERSION,
        service="drone-iot-telemetry-gateway",
        uptime_seconds=round(time.time() - START_TIME, 2),
        active_websockets=len(manager.active_connections),
        total_drone_frames_ingested=metrics["drone_frames_ingested"],
        total_sensor_frames_ingested=metrics["sensor_frames_ingested"],
        total_anomalies_detected=metrics["anomalies_detected"],
    )


@app.get("/metrics")
async def get_metrics() -> PlainTextResponse:
    """Prometheus-compatible plain text metrics."""
    uptime = time.time() - START_TIME
    lines = [
        "# HELP telemetry_uptime_seconds Total runtime of the gateway service in seconds.",
        "# TYPE telemetry_uptime_seconds gauge",
        f"telemetry_uptime_seconds {uptime:.2f}",
        "# HELP telemetry_drone_frames_total Total drone telemetry frames ingested.",
        "# TYPE telemetry_drone_frames_total counter",
        f"telemetry_drone_frames_total {metrics['drone_frames_ingested']}",
        "# HELP telemetry_sensor_frames_total Total environmental sensor frames ingested.",
        "# TYPE telemetry_sensor_frames_total counter",
        f"telemetry_sensor_frames_total {metrics['sensor_frames_ingested']}",
        "# HELP telemetry_anomalies_total Total anomalies detected by engines.",
        "# TYPE telemetry_anomalies_total counter",
        f"telemetry_anomalies_total {metrics['anomalies_detected']}",
        "# HELP telemetry_active_websockets Currently connected WebSocket clients.",
        "# TYPE telemetry_active_websockets gauge",
        f"telemetry_active_websockets {len(manager.active_connections)}",
        "# HELP telemetry_rate_limited_total Total requests rejected by token bucket limiter.",
        "# TYPE telemetry_rate_limited_total counter",
        f"telemetry_rate_limited_total {metrics['rate_limited_requests']}",
    ]
    return PlainTextResponse("\n".join(lines), media_type="text/plain")


@app.post(
    "/api/v1/telemetry/drone",
    response_model=IngestResponse,
    dependencies=[Depends(verify_device_signature)],
)
async def ingest_drone_telemetry(payload: DroneTelemetryInput) -> IngestResponse:
    """Ingest drone flight telemetry, run safety checks, and broadcast over WebSockets."""
    metrics["drone_frames_ingested"] += 1
    data = payload.model_dump() if hasattr(payload, "model_dump") else payload.dict()

    anomalies: List[Dict[str, Any]] = []
    if flight_detector:
        try:
            detected = detector_circuit.call(flight_detector.evaluate, data)
        except CircuitBreakerOpenException:
            detected = []
        for a in detected:
            item = {
                "source": "drone",
                "entity_id": payload.drone_id,
                "type": a.anomaly_type,
                "severity": a.severity.value,
                "metric": a.metric,
                "value": a.observed_value,
                "threshold": a.threshold,
                "message": a.message,
                "timestamp": payload.timestamp,
            }
            anomalies.append(item)
            recent_anomalies.append(item)
            metrics["anomalies_detected"] += 1

    data["is_anomaly"] = len(anomalies) > 0
    data["anomalies"] = anomalies

    # Store to history
    if payload.drone_id not in drone_history:
        drone_history[payload.drone_id] = deque(maxlen=500)
    drone_history[payload.drone_id].append(data)

    # Update swarm airspace state
    if swarm_engine:
        speed_mps = float(payload.speed_kmh) / 3.6
        heading_rad = math.radians(float(payload.heading_deg or 0.0))
        swarm_engine.update_drone(
            payload.drone_id,
            lat=payload.latitude,
            lon=payload.longitude,
            alt=payload.altitude_m,
            vx=speed_mps * math.cos(heading_rad),
            vy=speed_mps * math.sin(heading_rad),
            vz=float(payload.vertical_speed_mps or 0.0),
        )

    # Publish to telemetry event bus and broadcast to real-time WebSockets
    broker_adapter.publish("drones/telemetry", data, partition_key=payload.drone_id)
    await manager.broadcast(
        {
            "type": "drone_telemetry",
            "data": data,
            "is_anomaly": len(anomalies) > 0,
            "anomalies": anomalies,
        }
    )

    return IngestResponse(
        status="acknowledged",
        message_id=f"drone-{payload.drone_id}-{int(time.time() * 1000)}",
        is_anomaly=len(anomalies) > 0,
        anomalies=anomalies,
    )


@app.post(
    "/api/v1/telemetry/sensor",
    response_model=IngestResponse,
    dependencies=[Depends(verify_device_signature)],
)
async def ingest_sensor_telemetry(payload: SensorReadingInput) -> IngestResponse:
    """Ingest IoT sensor telemetry, run multi-tier anomaly detection, and broadcast."""
    metrics["sensor_frames_ingested"] += 1
    data = payload.model_dump() if hasattr(payload, "model_dump") else payload.dict()

    anomalies: List[Dict[str, Any]] = []
    if sensor_detector:
        try:
            detected = detector_circuit.call(sensor_detector.analyze, data)
        except CircuitBreakerOpenException:
            detected = []
        for a in detected:
            item = {
                "source": "sensor",
                "entity_id": payload.device_id,
                "type": a.anomaly_type,
                "severity": a.severity.value,
                "sensor": a.sensor,
                "value": a.value,
                "unit": a.unit,
                "score": a.score,
                "description": a.description,
                "recommendation": a.recommendation,
                "timestamp": payload.timestamp,
            }
            anomalies.append(item)
            recent_anomalies.append(item)
            metrics["anomalies_detected"] += 1

    data["is_anomaly"] = len(anomalies) > 0
    data["anomalies"] = anomalies

    if payload.device_id not in sensor_history:
        sensor_history[payload.device_id] = deque(maxlen=500)
    sensor_history[payload.device_id].append(data)

    # Publish to telemetry event bus and broadcast to real-time WebSockets
    broker_adapter.publish("sensors/environment", data, partition_key=payload.device_id)
    await manager.broadcast(
        {
            "type": "sensor_reading",
            "data": data,
            "is_anomaly": len(anomalies) > 0,
            "anomalies": anomalies,
        }
    )

    return IngestResponse(
        status="acknowledged",
        message_id=f"sensor-{payload.device_id}-{int(time.time() * 1000)}",
        is_anomaly=len(anomalies) > 0,
        anomalies=anomalies,
    )


@app.post(
    "/api/v1/telemetry/binary",
    response_model=IngestResponse,
    dependencies=[Depends(verify_device_signature)],
)
async def ingest_binary_telemetry(request: Request) -> IngestResponse:
    """Ingest compact binary-encoded drone or sensor frames via TelemetryBinaryCodec."""
    if TelemetryBinaryCodec is None:
        raise HTTPException(status_code=501, detail="TelemetryBinaryCodec is unavailable")
    raw = await request.body()
    try:
        kind, decoded = TelemetryBinaryCodec.decode_frame(raw)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"Invalid binary telemetry frame: {exc}")

    ts_ms = int(decoded.pop("timestamp_ms", int(time.time() * 1000)))
    decoded["timestamp"] = (
        datetime.fromtimestamp(ts_ms / 1000.0, tz=timezone.utc).isoformat().replace("+00:00", "Z")
    )
    if kind == "drone":
        return await ingest_drone_telemetry(DroneTelemetryInput(**decoded))
    return await ingest_sensor_telemetry(SensorReadingInput(**decoded))


@app.get("/api/v1/drones/{drone_id}/history")
async def get_drone_history(
    drone_id: str,
    limit: int = Query(50, ge=1, le=500),
    downsample: Optional[int] = Query(None, ge=3, le=500),
) -> Dict[str, Any]:
    """Get recent flight trajectory breadcrumbs for a drone, with optional LTTB downsampling."""
    if drone_id not in drone_history:
        raise HTTPException(status_code=404, detail=f"Drone '{drone_id}' not found")

    items = list(drone_history[drone_id])[-limit:]
    if downsample is not None and len(items) > downsample:
        series = [(float(i), float(row.get("altitude_m", 0.0))) for i, row in enumerate(items)]
        sampled_pts = TimeSeriesAggregator.lttb_downsample(series, downsample)
        indices = {int(pt[0]) for pt in sampled_pts}
        items = [items[idx] for idx in sorted(indices) if idx < len(items)]
    return {"drone_id": drone_id, "count": len(items), "history": items}


@app.get("/api/v1/drones/{drone_id}/summary")
async def get_drone_summary(drone_id: str) -> Dict[str, Any]:
    """Compute statistical rollup summary for a drone's buffered telemetry."""
    if drone_id not in drone_history:
        raise HTTPException(status_code=404, detail=f"Drone '{drone_id}' not found")
    items = list(drone_history[drone_id])
    return {
        "drone_id": drone_id,
        "frames": len(items),
        "altitude_m": TimeSeriesAggregator.compute_summary_stats(
            [float(x.get("altitude_m", 0.0)) for x in items]
        ),
        "speed_kmh": TimeSeriesAggregator.compute_summary_stats(
            [float(x.get("speed_kmh", 0.0)) for x in items]
        ),
        "battery_pct": TimeSeriesAggregator.compute_summary_stats(
            [float(x.get("battery_pct", 0.0)) for x in items]
        ),
    }


@app.get("/api/v1/sensors/{device_id}/history")
async def get_sensor_history(
    device_id: str,
    limit: int = Query(50, ge=1, le=500),
    downsample: Optional[int] = Query(None, ge=3, le=500),
) -> Dict[str, Any]:
    """Get recent sensor telemetry readings, with optional LTTB downsampling."""
    if device_id not in sensor_history:
        raise HTTPException(status_code=404, detail=f"Device '{device_id}' not found")

    items = list(sensor_history[device_id])[-limit:]
    if downsample is not None and len(items) > downsample:
        series = [(float(i), float(row.get("temperature", 0.0))) for i, row in enumerate(items)]
        sampled_pts = TimeSeriesAggregator.lttb_downsample(series, downsample)
        indices = {int(pt[0]) for pt in sampled_pts}
        items = [items[idx] for idx in sorted(indices) if idx < len(items)]
    return {"device_id": device_id, "count": len(items), "history": items}


@app.get("/api/v1/sensors/{device_id}/summary")
async def get_sensor_summary(device_id: str) -> Dict[str, Any]:
    """Compute statistical rollup summary for an IoT sensor's buffered readings."""
    if device_id not in sensor_history:
        raise HTTPException(status_code=404, detail=f"Device '{device_id}' not found")
    items = list(sensor_history[device_id])
    return {
        "device_id": device_id,
        "frames": len(items),
        "temperature": TimeSeriesAggregator.compute_summary_stats(
            [float(x.get("temperature", 0.0)) for x in items]
        ),
        "humidity": TimeSeriesAggregator.compute_summary_stats(
            [float(x.get("humidity", 0.0)) for x in items]
        ),
        "pressure": TimeSeriesAggregator.compute_summary_stats(
            [float(x.get("pressure", 0.0)) for x in items]
        ),
    }


@app.get("/api/v1/anomalies")
async def get_recent_anomalies(limit: int = Query(50, ge=1, le=500)) -> Dict[str, Any]:
    """Retrieve global recent anomaly alerts feed."""
    items = list(recent_anomalies)[-limit:]
    return {"total_count": len(items), "anomalies": items}


@app.get("/api/v1/swarm/status")
async def get_swarm_status() -> Dict[str, Any]:
    """Retrieve live 3D swarm spatial grid, separation metrics, and active alerts."""
    if not swarm_engine:
        return {"active_drones": 0, "stale_drones": [], "active_spatial_cells": 0, "alerts": []}
    summary: Dict[str, Any] = swarm_engine.get_swarm_summary()
    return summary


@app.get("/api/v1/swarm/alerts")
async def get_swarm_alerts() -> Dict[str, Any]:
    """Evaluate and return current pairwise swarm proximity collision alerts."""
    if not swarm_engine:
        return {"count": 0, "alerts": []}
    summary = swarm_engine.get_swarm_summary()
    return {"count": len(summary["alerts"]), "alerts": summary["alerts"]}


@app.get("/api/v1/security/status")
async def get_security_status() -> Dict[str, Any]:
    """Return Zero-Trust HMAC security posture and anti-replay cache metrics."""
    return {
        "hmac_auth_enabled": os.environ.get("ENABLE_HMAC_AUTH", "false").lower() == "true",
        "max_drift_seconds": auth_manager.max_drift_seconds,
        "cached_nonces": len(auth_manager.seen_nonces),
        "revoked_devices": len(auth_manager.revoked_devices),
        "auth_failures": metrics["auth_failures"],
    }


@app.post("/api/v1/drones/{drone_id}/fault")
async def inject_fault_command(drone_id: str, request: FaultInjectionRequest) -> Dict[str, Any]:
    """Broadcast a fault injection instruction to connected simulators and dashboards."""
    normalized_fault = request.fault_type.strip().upper()
    if normalized_fault not in VALID_FAULT_TYPES:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported fault_type '{request.fault_type}'. Allowed: {sorted(VALID_FAULT_TYPES)}",
        )
    msg = {
        "type": "fault_command",
        "drone_id": drone_id,
        "fault_type": normalized_fault,
        "duration": request.duration_seconds,
        "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }
    await manager.broadcast(msg)
    return {"status": "command_dispatched", "command": msg}


# ── WebSocket Broadcast Endpoint ──────────────────
@app.websocket("/ws/telemetry")
async def websocket_telemetry_endpoint(websocket: WebSocket) -> None:
    """Real-time streaming WebSocket endpoint."""
    await manager.connect(websocket)
    try:
        while True:
            data = await websocket.receive_text()
            if data == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        manager.disconnect(websocket)
    except Exception as e:
        logger.warning(f"WebSocket connection error: {e}")
        manager.disconnect(websocket)


if __name__ == "__main__":
    import uvicorn

    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8000"))
    uvicorn.run("services.api_gateway.main:app", host=host, port=port, reload=True)
