import base64
import json
import os
import sys
import unittest
from unittest.mock import MagicMock, patch

# Add the device-simulator directory to sys.path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

# Mock paho module before importing sensor_publisher
mock_mqtt = MagicMock()
sys.modules["paho"] = MagicMock()
sys.modules["paho.mqtt"] = MagicMock()
sys.modules["paho.mqtt.client"] = mock_mqtt

import sensor_publisher


class TestSensorPublisher(unittest.TestCase):

    def test_read_sensors_simulation_fields(self):
        sensor_publisher.USE_REAL_SENSOR = False
        data = sensor_publisher.read_sensors()

        self.assertIsNotNone(data)
        self.assertEqual(data["device_id"], "RaspberryPi-Sensor-01")
        self.assertIn("timestamp", data)
        self.assertIn("temperature", data)
        self.assertIn("humidity", data)
        self.assertIn("pressure", data)
        self.assertEqual(data["unit_temp"], "Celsius")
        self.assertEqual(data["unit_press"], "hPa")
        self.assertEqual(data["status"], "ok")

    def test_read_sensors_anomaly_injection(self):
        sensor_publisher.read_sensors.tick = 9
        sensor_publisher.USE_REAL_SENSOR = False

        data = sensor_publisher.read_sensors()
        self.assertIsNotNone(data)

        temp = data["temperature"]
        humi = data["humidity"]
        press = data["pressure"]

        is_temp_anomaly = 42 <= temp <= 50
        is_humi_anomaly = 5 <= humi <= 12
        is_press_anomaly = 1085 <= press <= 1100

        self.assertTrue(is_temp_anomaly or is_humi_anomaly or is_press_anomaly)

    @patch("sensor_publisher.os.path.exists", return_value=True)
    @patch("sensor_publisher.mqtt.Client")
    def test_setup_mqtt_tls(self, mock_client_class, mock_exists):
        mock_client_instance = MagicMock()
        mock_client_class.return_value = mock_client_instance

        client = sensor_publisher.setup_mqtt(use_tls=True)

        mock_client_class.assert_called_once_with(client_id="RaspberryPi-Sensor-01")
        mock_client_instance.tls_set.assert_called_once()
        self.assertEqual(client, mock_client_instance)

    @patch("sensor_publisher.mqtt.Client")
    def test_setup_mqtt_local(self, mock_client_class):
        mock_client_instance = MagicMock()
        mock_client_class.return_value = mock_client_instance

        client = sensor_publisher.setup_mqtt(use_tls=False)
        mock_client_instance.tls_set.assert_not_called()
        self.assertEqual(client, mock_client_instance)


if __name__ == "__main__":
    unittest.main()
