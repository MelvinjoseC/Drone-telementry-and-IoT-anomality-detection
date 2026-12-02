"""
test_edge_spool.py
─────────────────────────────────────────────────────────────────────────────
Unit tests for Disk-Backed Store-and-Forward Edge Telemetry Spooler.
─────────────────────────────────────────────────────────────────────────────
"""

import os
import sys
import tempfile
import unittest
from unittest.mock import MagicMock

root_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "../.."))
drone_sim_dir = os.path.join(root_dir, "projects", "drone-telemetry-pipeline", "device-simulator")
for p in [root_dir, drone_sim_dir]:
    if p not in sys.path:
        sys.path.insert(0, p)

from telemetry_proto.edge_spool import OfflineTelemetrySpooler


class TestEdgeSpooler(unittest.TestCase):

    def test_disabled_spooler_is_noop(self):
        spooler = OfflineTelemetrySpooler(spool_dir="")
        self.assertFalse(spooler.enabled)
        self.assertIsNone(spooler.enqueue("drones/telemetry", {"drone_id": "D1"}))
        self.assertEqual(spooler.pending_count(), 0)
        self.assertEqual(spooler.flush(lambda _t, _p: True), 0)

    def test_fifo_spool_and_partial_flush_recovery(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            spooler = OfflineTelemetrySpooler(spool_dir=tmpdir, max_files=10)
            self.assertTrue(spooler.enabled)

            for seq in (1, 2, 3):
                spooler.enqueue("drones/telemetry", {"seq": seq})
            self.assertEqual(spooler.pending_count(), 3)

            delivered = []

            def flaky_publish(topic, payload):
                if payload["seq"] == 3:
                    return False  # Simulate transient backhaul drop on 3rd item
                delivered.append((topic, payload["seq"]))
                return True

            flushed_first = spooler.flush(flaky_publish)
            self.assertEqual(flushed_first, 2)
            self.assertEqual([seq for _, seq in delivered], [1, 2])
            self.assertEqual(spooler.pending_count(), 1)

            # Recover connection and flush remaining frame
            flushed_second = spooler.flush(
                lambda topic, payload: delivered.append((topic, payload["seq"])) or True
            )
            self.assertEqual(flushed_second, 1)
            self.assertEqual(spooler.pending_count(), 0)
            self.assertEqual([seq for _, seq in delivered], [1, 2, 3])

    def test_bounded_ring_buffer_eviction(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            spooler = OfflineTelemetrySpooler(spool_dir=tmpdir, max_files=3)
            for seq in range(5):
                spooler.enqueue("sensors/environment", {"seq": seq})
            self.assertEqual(spooler.pending_count(), 3)

            replayed = []
            spooler.flush(lambda _t, p: replayed.append(p["seq"]) or True)
            self.assertEqual(replayed, [2, 3, 4])

    def test_publisher_spool_fallback(self):
        sys.modules.setdefault("paho", MagicMock())
        sys.modules.setdefault("paho.mqtt", MagicMock())
        sys.modules.setdefault("paho.mqtt.client", MagicMock())
        import drone_publisher

        with tempfile.TemporaryDirectory() as tmpdir:
            spooler = OfflineTelemetrySpooler(spool_dir=tmpdir, max_files=5)
            mock_client = MagicMock()
            mock_client.publish.return_value = MagicMock(rc=1)  # Simulate MQTT error

            ok_fail = drone_publisher.publish_with_spool(
                mock_client, "drones/telemetry", {"seq": 10}, spooler=spooler
            )
            self.assertFalse(ok_fail)
            self.assertEqual(spooler.pending_count(), 1)

            mock_client.publish.return_value = MagicMock(rc=0)
            ok_recover = drone_publisher.publish_with_spool(
                mock_client, "drones/telemetry", {"seq": 11}, spooler=spooler
            )
            self.assertTrue(ok_recover)
            self.assertEqual(spooler.pending_count(), 0)


if __name__ == "__main__":
    unittest.main()
