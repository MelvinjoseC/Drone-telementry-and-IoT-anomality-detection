import unittest
from unittest.mock import MagicMock, patch
import os
import sys
import base64
import json

# Add the lambda directory to sys.path so lambda_function can be imported
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

# Mock boto3 entirely before importing the lambda handler
mock_boto3 = MagicMock()
sys.modules['boto3'] = mock_boto3

mock_s3_client = MagicMock()
mock_boto3.client.return_value = mock_s3_client

# Now import the lambda_function
import lambda_function

class TestDroneTelemetryLambda(unittest.TestCase):

    def setUp(self):
        # Reset mocks before each test
        mock_s3_client.reset_mock()

    def test_build_s3_key_valid(self):
        # Test partitioning key builder
        key = lambda_function.build_s3_key("DRONE-999", "2024-01-15T10:30:00Z")
        self.assertEqual(key, "telemetry/2024/01/15/10/DRONE-999_2024-01-15T10-30-00Z.json")

    def test_build_s3_key_invalid_fallback(self):
        # Invalid timestamp should fallback to current UTC time without crashing
        key = lambda_function.build_s3_key("DRONE-999", "invalid-timestamp")
        self.assertTrue(key.startswith("telemetry/"))
        self.assertTrue(key.endswith(".json"))

    def test_process_record_valid(self):
        # Valid kinesis record structure
        telemetry = {
            "drone_id": "DRONE-001",
            "timestamp": "2024-01-15T10:30:00Z",
            "latitude": 10.8505,
            "longitude": 76.2711,
            "altitude_m": 120.5,
            "speed_kmh": 45.2,
            "battery_pct": 78.0
        }
        raw_data = json.dumps(telemetry).encode("utf-8")
        encoded_data = base64.b64encode(raw_data).decode("utf-8")
        
        record = {
            "kinesis": {
                "data": encoded_data
            }
        }
        
        payload = lambda_function.process_record(record)
        self.assertEqual(payload["drone_id"], "DRONE-001")
        self.assertEqual(payload["source"], "kinesis-lambda-pipeline")
        self.assertIn("processed_at", payload)

    def test_process_record_missing_field(self):
        # Missing battery_pct should throw ValueError
        telemetry = {
            "drone_id": "DRONE-001",
            "timestamp": "2024-01-15T10:30:00Z",
            "latitude": 10.8505,
            "longitude": 76.2711,
            "altitude_m": 120.5,
            "speed_kmh": 45.2
        }
        raw_data = json.dumps(telemetry).encode("utf-8")
        encoded_data = base64.b64encode(raw_data).decode("utf-8")
        
        record = {
            "kinesis": {
                "data": encoded_data
            }
        }
        
        with self.assertRaises(ValueError) as context:
            lambda_function.process_record(record)
        self.assertIn("Missing field: battery_pct", str(context.exception))

    def test_store_to_s3(self):
        payload = {
            "drone_id": "DRONE-001",
            "timestamp": "2024-01-15T10:30:00Z",
            "latitude": 10.8505,
            "longitude": 76.2711,
            "altitude_m": 120.5,
            "speed_kmh": 45.2,
            "battery_pct": 78.0
        }
        
        key = lambda_function.store_to_s3(payload)
        self.assertEqual(key, "telemetry/2024/01/15/10/DRONE-001_2024-01-15T10-30-00Z.json")
        mock_s3_client.put_object.assert_called_once()
        args, kwargs = mock_s3_client.put_object.call_args
        self.assertEqual(kwargs["Bucket"], "drone-telemetry-data")
        self.assertEqual(kwargs["Key"], key)
        self.assertEqual(kwargs["ContentType"], "application/json")

    @patch('lambda_function.process_record')
    @patch('lambda_function.store_to_s3')
    def test_lambda_handler_batch(self, mock_store, mock_process):
        # Mock processing outputs with all fields needed for logging
        mock_process.side_effect = [
            {"drone_id": "DRONE-001", "altitude_m": 100, "speed_kmh": 45, "battery_pct": 90, "timestamp": "2024-01-15T10:30:00Z"},
            {"drone_id": "DRONE-002", "altitude_m": 120, "speed_kmh": 50, "battery_pct": 80, "timestamp": "2024-01-15T10:30:00Z"}
        ]
        mock_store.side_effect = ["key1", "key2"]
        
        event = {
            "Records": [
                {"kinesis": {"data": "dummy1"}},
                {"kinesis": {"data": "dummy2"}}
            ]
        }
        
        result = lambda_function.lambda_handler(event, None)
        
        self.assertEqual(result["statusCode"], 200)
        self.assertEqual(result["success_count"], 2)
        self.assertEqual(result["error_count"], 0)
        self.assertEqual(mock_process.call_count, 2)
        self.assertEqual(mock_store.call_count, 2)

if __name__ == '__main__':
    unittest.main()
