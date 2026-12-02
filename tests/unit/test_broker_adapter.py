"""
test_broker_adapter.py
─────────────────────────────────────────────────────────────────────────────
Unit tests for Unified Telemetry Broker Abstraction Layer.
─────────────────────────────────────────────────────────────────────────────
"""

import os
import sys
import unittest
from unittest.mock import MagicMock

root_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "../.."))
gateway_dir = os.path.join(root_dir, "services", "api_gateway")
for p in [root_dir, gateway_dir]:
    if p not in sys.path:
        sys.path.insert(0, p)

from broker_adapter import (
    InMemoryEventBus,
    KafkaBrokerAdapter,
    KinesisBrokerAdapter,
    MQTTBrokerAdapter,
    create_broker_adapter,
)


class TestBrokerAdapter(unittest.TestCase):

    def test_in_memory_event_bus_pub_sub(self):
        bus = InMemoryEventBus()
        bus.connect()

        received_events = []

        def on_telemetry(channel, data):
            received_events.append((channel, data))

        bus.subscribe("drone/telemetry/DRONE-01", on_telemetry)

        payload = {"drone_id": "DRONE-01", "lat": 37.77, "alt": 100.0}
        success = bus.publish("drone/telemetry/DRONE-01", payload, partition_key="DRONE-01")

        self.assertTrue(success)
        self.assertEqual(len(received_events), 1)
        self.assertEqual(received_events[0][0], "drone/telemetry/DRONE-01")
        self.assertEqual(received_events[0][1]["drone_id"], "DRONE-01")

    def test_kinesis_adapter_mock_publish(self):
        mock_kinesis_client = MagicMock()
        adapter = KinesisBrokerAdapter(stream_name="DroneStream", client=mock_kinesis_client)
        adapter.connect()

        payload = {"drone_id": "DRONE-02", "speed": 45.0}
        ok = adapter.publish("DroneStream", payload, partition_key="DRONE-02")

        self.assertTrue(ok)
        mock_kinesis_client.put_record.assert_called_once()

    def test_mqtt_adapter_mock_publish(self):
        mock_mqtt_client = MagicMock()
        adapter = MQTTBrokerAdapter(client=mock_mqtt_client)
        adapter.connect()

        payload = {"device_id": "SENSOR-01", "temp": 24.5}
        ok = adapter.publish("iot/sensors", payload)

        self.assertTrue(ok)
        mock_mqtt_client.publish.assert_called_once()

    def test_mqtt_wildcard_callback_dispatch(self):
        mock_mqtt_client = MagicMock()
        adapter = MQTTBrokerAdapter(client=mock_mqtt_client)
        adapter.connect()

        received = []
        adapter.subscribe("drones/+/telemetry", lambda ch, data: received.append((ch, data)))

        fake_msg = MagicMock()
        fake_msg.topic = "drones/DRONE-07/telemetry"
        fake_msg.payload = b'{"drone_id": "DRONE-07", "altitude_m": 42.0}'
        adapter._on_mqtt_message(mock_mqtt_client, None, fake_msg)

        self.assertEqual(len(received), 1)
        self.assertEqual(received[0][0], "drones/DRONE-07/telemetry")
        self.assertEqual(received[0][1]["altitude_m"], 42.0)

    def test_kafka_adapter_and_factory(self):
        mock_producer = MagicMock()
        kafka = KafkaBrokerAdapter(producer=mock_producer)
        kafka.connect()
        self.assertTrue(kafka.publish("drone-events", {"drone_id": "DRONE-9"}))
        mock_producer.send.assert_called_once()

        self.assertIsInstance(create_broker_adapter("memory"), InMemoryEventBus)
        self.assertIsInstance(
            create_broker_adapter("kafka", producer=mock_producer), KafkaBrokerAdapter
        )
        with self.assertRaises(ValueError):
            create_broker_adapter("unknown-backend")


if __name__ == "__main__":
    unittest.main()
