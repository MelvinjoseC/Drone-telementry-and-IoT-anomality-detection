import os
import sys
import unittest
from unittest.mock import MagicMock, patch

# Ensure lambda dir and engine dir are on path
_dir = os.path.dirname(os.path.abspath(__file__))
_engine_dir = os.path.abspath(os.path.join(_dir, "..", "engine"))
for p in [_dir, _engine_dir]:
    if p not in sys.path:
        sys.path.insert(0, p)

# Mock boto3 before import
mock_boto3 = MagicMock()
sys.modules["boto3"] = mock_boto3
mock_dynamodb_resource = MagicMock()
mock_sns_client = MagicMock()
mock_boto3.resource.return_value = mock_dynamodb_resource
mock_boto3.client.return_value = mock_sns_client

import iot_lambda


class TestIoTAnomalyLambda(unittest.TestCase):

    def setUp(self):
        # Reset mocks before each test
        mock_dynamodb_resource.reset_mock()
        mock_sns_client.reset_mock()

        # Mock the DynamoDB table
        self.mock_table = MagicMock()
        mock_dynamodb_resource.Table.return_value = self.mock_table

        # Reset composite detector state between test runs
        if hasattr(iot_lambda, "_composite_detector") and iot_lambda._composite_detector:
            iot_lambda._composite_detector.reset()

    def test_detect_anomalies_normal(self):
        # Test normal reading
        normal_data = {
            "device_id": "Test-Device",
            "timestamp": "2024-01-15T10:00:00Z",
            "temperature": 25.0,
            "humidity": 50.0,
            "pressure": 1013.25,
        }
        anomalies = iot_lambda.detect_anomalies(normal_data)
        self.assertEqual(len(anomalies), 0)

    def test_detect_anomalies_temperature_high(self):
        # Test high temperature anomaly
        high_temp_data = {
            "device_id": "Test-Device",
            "timestamp": "2024-01-15T10:00:00Z",
            "temperature": 45.0,  # Max is 40.0
            "humidity": 50.0,
            "pressure": 1013.25,
        }
        anomalies = iot_lambda.detect_anomalies(high_temp_data)
        self.assertEqual(len(anomalies), 1)
        self.assertEqual(anomalies[0]["type"], "HIGH_TEMPERATURE")
        self.assertEqual(anomalies[0]["value"], 45.0)

    def test_detect_anomalies_multiple(self):
        # Test multiple anomalies
        multiple_anomaly_data = {
            "device_id": "Test-Device",
            "timestamp": "2024-01-15T10:00:00Z",
            "temperature": 5.0,  # Min is 10.0
            "humidity": 95.0,  # Max is 90.0
            "pressure": 1013.25,
        }
        anomalies = iot_lambda.detect_anomalies(multiple_anomaly_data)
        self.assertEqual(len(anomalies), 2)
        anomaly_types = [a["type"] for a in anomalies]
        self.assertIn("LOW_TEMPERATURE", anomaly_types)
        self.assertIn("HIGH_HUMIDITY", anomaly_types)

    @patch("iot_lambda.send_alert")
    @patch("iot_lambda.store_reading")
    def test_lambda_handler_normal_flow(self, mock_store, mock_alert):
        event = {
            "device_id": "Test-Device",
            "timestamp": "2024-01-15T10:00:00Z",
            "temperature": 25.0,
            "humidity": 50.0,
            "pressure": 1013.25,
        }

        response = iot_lambda.lambda_handler(event, None)

        self.assertEqual(response["statusCode"], 200)
        self.assertFalse(response["is_anomaly"])
        mock_alert.assert_not_called()
        mock_store.assert_called_once_with(event, [], False)

    @patch("iot_lambda.send_alert")
    @patch("iot_lambda.store_reading")
    def test_lambda_handler_anomaly_flow(self, mock_store, mock_alert):
        event = {
            "device_id": "Test-Device",
            "timestamp": "2024-01-15T10:00:00Z",
            "temperature": 50.0,  # Anomaly!
            "humidity": 50.0,
            "pressure": 1013.25,
        }

        response = iot_lambda.lambda_handler(event, None)

        self.assertEqual(response["statusCode"], 200)
        self.assertTrue(response["is_anomaly"])
        mock_alert.assert_called_once()
        mock_store.assert_called_once()

    def test_lambda_handler_missing_fields(self):
        # Missing required fields should return 400
        event = {
            "device_id": "Test-Device",
            "temperature": 25.0,
        }
        response = iot_lambda.lambda_handler(event, None)
        self.assertEqual(response["statusCode"], 400)
        self.assertIn("Missing field", response["error"])


if __name__ == "__main__":
    unittest.main()
