"""
test_api_gateway_integration.py
─────────────────────────────────────────────────────────────────────────────
Integration test suite for FastAPI Telemetry & WebSocket Gateway endpoints.
─────────────────────────────────────────────────────────────────────────────
"""

import os
import sys
import unittest

from fastapi.testclient import TestClient

root_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "../.."))
if root_dir not in sys.path:
    sys.path.append(root_dir)

from services.api_gateway.main import app, flight_detector, sensor_detector


class TestAPIGatewayIntegration(unittest.TestCase):

    def setUp(self):
        self.client = TestClient(app)
        if flight_detector:
            flight_detector.reset()
        if sensor_detector:
            sensor_detector.reset()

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


if __name__ == "__main__":
    unittest.main()
