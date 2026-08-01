import unittest
from unittest.mock import MagicMock, patch
import os
import sys

# Add the device-simulator directory to sys.path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

# Mock paho module and submodules before importing sensor_publisher
mock_mqtt = MagicMock()
sys.modules['paho'] = MagicMock()
sys.modules['paho.mqtt'] = MagicMock()
sys.modules['paho.mqtt.client'] = mock_mqtt

import sensor_publisher

class TestSensorPublisher(unittest.TestCase):

    def test_read_sensors_simulation_fields(self):
        # Ensure simulator is not set to real hardware for the test
        sensor_publisher.USE_REAL_SENSOR = False
        
        # Take a reading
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
        # We want to force tick to be 10 to check if anomaly gets injected
        sensor_publisher.read_sensors.tick = 9
        sensor_publisher.USE_REAL_SENSOR = False
        
        data = sensor_publisher.read_sensors()
        self.assertIsNotNone(data)
        
        # Check if temperature, humidity, or pressure is outside normal bounds
        temp = data["temperature"]
        humi = data["humidity"]
        press = data["pressure"]
        
        # Normal bounds are: temp: 20-32, humi: 40-75, press: 1000-1025
        # Anomaly limits are: temp: 42-50, humi: 5-12, press: 1085-1100
        is_temp_anomaly = 42 <= temp <= 50
        is_humi_anomaly = 5 <= humi <= 12
        is_press_anomaly = 1085 <= press <= 1100
        
        self.assertTrue(is_temp_anomaly or is_humi_anomaly or is_press_anomaly)

    @patch('sensor_publisher.mqtt.Client')
    def test_setup_mqtt(self, mock_client_class):
        mock_client_instance = MagicMock()
        mock_client_class.return_value = mock_client_instance
        
        client = sensor_publisher.setup_mqtt()
        
        mock_client_class.assert_called_once_with(client_id="RaspberryPi-Sensor-01")
        mock_client_instance.tls_set.assert_called_once()
        self.assertEqual(client, mock_client_instance)

if __name__ == '__main__':
    unittest.main()
