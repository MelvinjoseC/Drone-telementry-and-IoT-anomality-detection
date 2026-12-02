"""
test_api_gateway_integration.py
─────────────────────────────────────────────────────────────────────────────
Integration test suite for FastAPI Telemetry & WebSocket Gateway endpoints.
─────────────────────────────────────────────────────────────────────────────
"""

import json
import os
import sys
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

root_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "../.."))
if root_dir not in sys.path:
    sys.path.append(root_dir)

from services.api_gateway.main import (
    app,
    auth_manager,
    broker_adapter,
    flight_detector,
    rate_limiter,
    sensor_detector,
    swarm_engine,
)
from telemetry_proto.telemetry_codec import TelemetryBinaryCodec


class TestAPIGatewayIntegration(unittest.TestCase):

    def setUp(self):
        self.client = TestClient(app)
        rate_limiter.reset()
        if flight_detector:
            flight_detector.reset()
        if sensor_detector:
            sensor_detector.reset()
        if swarm_engine:
            swarm_engine.reset()

    def test_health_check_endpoint(self):
        response = self.client.get("/healthz")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "healthy")
        self.assertEqual(data["service"], "drone-iot-telemetry-gateway")
        self.assertIn("uptime_seconds", data)

    def test_metrics_endpoint(self):
        response = self.client.get("/metrics")
        self.assertEqual(response.status_code, 200)
        text = response.text
        self.assertIn("telemetry_uptime_seconds", text)
        self.assertIn("telemetry_drone_frames_total", text)
        self.assertIn("telemetry_sensor_frames_total", text)

    def test_ingest_drone_telemetry_normal(self):
        payload = {
            "drone_id": "DRONE-NORMAL-01",
            "timestamp": "2026-09-02T09:00:00Z",
            "latitude": 37.7749,
            "longitude": -122.4194,
            "altitude_m": 100.0,
            "speed_kmh": 45.0,
            "vertical_speed_mps": 0.2,
            "pitch_deg": 1.5,
            "roll_deg": -0.5,
            "battery_pct": 90.0,
            "flight_mode": "AUTO",
        }
        response = self.client.post("/api/v1/telemetry/drone", json=payload)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "acknowledged")
        self.assertFalse(data["is_anomaly"])

    def test_ingest_drone_telemetry_anomaly(self):
        payload = {
            "drone_id": "DRONE-FAULT-01",
            "timestamp": "2026-09-02T09:00:00Z",
            "latitude": 37.9500,  # Huge geofence jump
            "longitude": -122.4194,
            "altitude_m": 100.0,
            "speed_kmh": 45.0,
            "vertical_speed_mps": -15.0,  # Freefall
            "pitch_deg": 65.0,
            "roll_deg": 0.0,
            "battery_pct": 5.0,  # Critical low battery
        }
        response = self.client.post("/api/v1/telemetry/drone", json=payload)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["is_anomaly"])
        self.assertGreaterEqual(len(data["anomalies"]), 2)

    def test_ingest_sensor_telemetry_normal_and_query(self):
        payload = {
            "device_id": "Sensor-Node-01",
            "timestamp": "2026-09-02T09:00:00Z",
            "temperature": 24.5,
            "humidity": 55.0,
            "pressure": 1013.25,
        }
        response = self.client.post("/api/v1/telemetry/sensor", json=payload)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "acknowledged")

        # Query history
        hist_resp = self.client.get("/api/v1/sensors/Sensor-Node-01/history")
        self.assertEqual(hist_resp.status_code, 200)
        hist_data = hist_resp.json()
        self.assertEqual(hist_data["device_id"], "Sensor-Node-01")
        self.assertGreaterEqual(hist_data["count"], 1)

    def test_anomalies_feed_and_fault_dispatch(self):
        # Query anomalies feed
        feed_resp = self.client.get("/api/v1/anomalies")
        self.assertEqual(feed_resp.status_code, 200)

        # Dispatch fault command
        fault_payload = {"fault_type": "gps_jump", "duration_seconds": 15}
        fault_resp = self.client.post("/api/v1/drones/DRONE-001/fault", json=fault_payload)
        self.assertEqual(fault_resp.status_code, 200)
        self.assertEqual(fault_resp.json()["status"], "command_dispatched")
        self.assertEqual(fault_resp.json()["command"]["fault_type"], "GPS_JUMP")

        # Invalid fault type rejected
        bad_fault = self.client.post(
            "/api/v1/drones/DRONE-001/fault", json={"fault_type": "unknown"}
        )
        self.assertEqual(bad_fault.status_code, 400)

    def test_w3c_tracing_headers_and_limit_validation(self):
        trace_id = "1234567890abcdef1234567890abcdef"
        parent_span = "abcdef1234567890"
        resp = self.client.get(
            "/healthz",
            headers={"traceparent": f"00-{trace_id}-{parent_span}-01"},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.headers.get("X-Trace-Id"), trace_id)
        self.assertTrue(resp.headers.get("traceparent", "").startswith(f"00-{trace_id}-"))

        bad_limit = self.client.get("/api/v1/anomalies?limit=0")
        self.assertEqual(bad_limit.status_code, 422)

    def test_swarm_airspace_lttb_downsampling_and_summary(self):
        for i in range(10):
            self.client.post(
                "/api/v1/telemetry/drone",
                json={
                    "drone_id": "DRONE-SWARM-A",
                    "timestamp": f"2026-09-02T09:00:{i:02d}Z",
                    "latitude": 37.7749,
                    "longitude": -122.4194,
                    "altitude_m": 50.0 + i * 2.0,
                    "speed_kmh": 36.0,
                    "heading_deg": 90.0,
                    "battery_pct": 85.0,
                },
            )
        self.client.post(
            "/api/v1/telemetry/drone",
            json={
                "drone_id": "DRONE-SWARM-B",
                "timestamp": "2026-09-02T09:00:09Z",
                "latitude": 37.7749,
                "longitude": -122.41945,
                "altitude_m": 68.0,
                "speed_kmh": 36.0,
                "heading_deg": 270.0,
                "battery_pct": 85.0,
            },
        )
        swarm_resp = self.client.get("/api/v1/swarm/status")
        self.assertEqual(swarm_resp.status_code, 200)
        self.assertEqual(swarm_resp.json()["active_drones"], 2)

        alerts_resp = self.client.get("/api/v1/swarm/alerts")
        self.assertEqual(alerts_resp.status_code, 200)
        self.assertGreaterEqual(alerts_resp.json()["count"], 1)

        hist_resp = self.client.get("/api/v1/drones/DRONE-SWARM-A/history?limit=10&downsample=5")
        self.assertEqual(hist_resp.status_code, 200)
        self.assertEqual(hist_resp.json()["count"], 5)

        sum_resp = self.client.get("/api/v1/drones/DRONE-SWARM-A/summary")
        self.assertEqual(sum_resp.status_code, 200)
        self.assertEqual(sum_resp.json()["frames"], 10)
        self.assertGreater(sum_resp.json()["altitude_m"]["max"], 60.0)

    def test_hmac_zero_trust_and_rate_limiting(self):
        with patch.dict(os.environ, {"ENABLE_HMAC_AUTH": "true"}):
            sec_resp = self.client.get("/api/v1/security/status")
            self.assertEqual(sec_resp.status_code, 200)
            self.assertTrue(sec_resp.json()["hmac_auth_enabled"])

            payload = {
                "device_id": "HMAC-SENSOR-1",
                "timestamp": "2026-09-02T09:00:00Z",
                "temperature": 23.0,
                "humidity": 50.0,
                "pressure": 1013.0,
            }
            raw_bytes = json.dumps(payload).encode("utf-8")

            # Unsigned request rejected
            unauth = self.client.post("/api/v1/telemetry/sensor", content=raw_bytes)
            self.assertEqual(unauth.status_code, 401)

            # Signed request accepted
            ts = int(time.time())
            nonce = f"gw-nonce-{ts}"
            sig = auth_manager.sign_request("HMAC-SENSOR-1", raw_bytes, ts, nonce)
            auth_ok = self.client.post(
                "/api/v1/telemetry/sensor",
                content=raw_bytes,
                headers={
                    "Content-Type": "application/json",
                    "X-Device-Id": "HMAC-SENSOR-1",
                    "X-Device-Timestamp": str(ts),
                    "X-Device-Nonce": nonce,
                    "X-Device-Signature": sig,
                },
            )
            self.assertEqual(auth_ok.status_code, 200)

        with patch.object(rate_limiter, "acquire", return_value=False):
            rl_resp = self.client.get("/api/v1/anomalies")
            self.assertEqual(rl_resp.status_code, 429)
            self.assertIn("Retry-After", rl_resp.headers)

    def test_binary_telemetry_ingest_and_event_bus(self):
        initial_published = len(getattr(broker_adapter, "published_messages", []))
        frame = TelemetryBinaryCodec.encode_drone(
            {
                "drone_id": "DRONE-BIN-01",
                "latitude": 37.775,
                "longitude": -122.419,
                "altitude_m": 75.0,
                "speed_kmh": 40.0,
                "battery_pct": 88.0,
            }
        )
        resp = self.client.post(
            "/api/v1/telemetry/binary",
            content=frame,
            headers={"Content-Type": "application/octet-stream"},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["status"], "acknowledged")
        self.assertGreater(
            len(getattr(broker_adapter, "published_messages", [])), initial_published
        )

        bad_bin = self.client.post("/api/v1/telemetry/binary", content=b"BAD!")
        self.assertEqual(bad_bin.status_code, 400)


if __name__ == "__main__":
    unittest.main()
