"""
test_pipeline_e2e.py
─────────────────────────────────────────────────────────────────────────────
End-to-End Pipeline Integration Tests.
Simulates event lifecycles across simulators, stream ingestion, and persistence.
─────────────────────────────────────────────────────────────────────────────
"""

import base64
import json
import os
import sys
import unittest
from unittest.mock import MagicMock, patch

root_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "../.."))
drone_sim_dir = os.path.join(root_dir, "projects", "drone-telemetry-pipeline", "device-simulator")
drone_lambda_dir = os.path.join(root_dir, "projects", "drone-telemetry-pipeline", "lambda")
iot_lambda_dir = os.path.join(root_dir, "projects", "iot-anomaly-detection", "lambda")

for p in [root_dir, drone_sim_dir, drone_lambda_dir, iot_lambda_dir]:
    if p not in sys.path:
        sys.path.append(p)

# Mock boto3 before lambda imports
mock_boto3 = MagicMock()
sys.modules["boto3"] = mock_boto3

mock_s3 = MagicMock()
mock_dynamodb = MagicMock()
mock_sns = MagicMock()

mock_boto3.client.side_effect = lambda service, **kwargs: mock_s3 if service == "s3" else mock_sns
mock_boto3.resource.side_effect = lambda service, **kwargs: mock_dynamodb

from physics_engine import DronePhysicsEngine
import lambda_function as drone_lambda


class TestPipelineEndToEnd(unittest.TestCase):

    def setUp(self):
        mock_s3.reset_mock()
        mock_sns.reset_mock()
        mock_dynamodb.reset_mock()
        self.mock_table = MagicMock()
        mock_dynamodb.Table.return_value = self.mock_table

    def test_drone_telemetry_kinesis_to_s3_e2e(self):
        # 1. Generate live telemetry from 6-DoF simulator
        physics = DronePhysicsEngine(start_lat=37.7749, start_lon=-122.4194)
        for _ in range(5):
            state = physics.step(dt=1.0)

        telemetry_payload = {
            "drone_id": "DRONE-ALPHA",
            "timestamp": "2026-09-02T09:00:00Z",
            "latitude": state.latitude,
            "longitude": state.longitude,
            "altitude_m": state.altitude_m,
            "speed_kmh": state.ground_speed_kmh,
            "vertical_speed_mps": state.vertical_speed_mps,
            "pitch_deg": state.pitch_deg,
            "roll_deg": state.roll_deg,
            "battery_pct": state.battery_pct,
            "battery_voltage_v": state.battery_voltage_v,
            "battery_temp_c": state.battery_temp_c,
            "flight_mode": state.flight_mode.value,
        }

        # 2. Package as AWS Kinesis streaming event
        raw_bytes = json.dumps(telemetry_payload).encode("utf-8")
        b64_data = base64.b64encode(raw_bytes).decode("utf-8")
        kinesis_event = {
            "Records": [
                {"kinesis": {"data": b64_data, "partitionKey": "DRONE-ALPHA"}}
            ]
        }

        # 3. Invoke Drone Lambda Processor
        result = drone_lambda.lambda_handler(kinesis_event, None)

        # 4. Verify successful ingestion and S3 persistence
        self.assertEqual(result["statusCode"], 200)
        self.assertEqual(result["success_count"], 1)
        self.assertEqual(result["error_count"], 0)
        mock_s3.put_object.assert_called_once()
        call_kwargs = mock_s3.put_object.call_args[1]
        self.assertEqual(call_kwargs["Bucket"], "drone-telemetry-data")
        self.assertTrue(call_kwargs["Key"].startswith("telemetry/2026/09/02/09/DRONE-ALPHA_"))


if __name__ == "__main__":
    unittest.main()
