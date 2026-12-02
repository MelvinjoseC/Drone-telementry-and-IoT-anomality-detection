"""
test_tracing.py
─────────────────────────────────────────────────────────────────────────────
Unit tests for OpenTelemetry Distributed Tracing and Structured Logging.
─────────────────────────────────────────────────────────────────────────────
"""

import json
import os
import sys
import unittest

root_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "../.."))
gateway_dir = os.path.join(root_dir, "services", "api_gateway")
for p in [root_dir, gateway_dir]:
    if p not in sys.path:
        sys.path.insert(0, p)

from telemetry_tracer import SpanContext, TelemetryTracer


class TestTracing(unittest.TestCase):

    def test_root_span_creation_and_attributes(self):
        span = TelemetryTracer.start_span(
            "ingest_drone_telemetry", attributes={"drone_id": "DRONE-01"}
        )
        self.assertIsNotNone(span.trace_id)
        self.assertIsNotNone(span.span_id)
        self.assertIsNone(span.parent_span_id)
        self.assertEqual(span.attributes["drone_id"], "DRONE-01")

    def test_w3c_header_injection_and_extraction(self):
        root_span = TelemetryTracer.start_span("root_http_request")
        w3c_header = TelemetryTracer.inject_w3c_header(root_span)

        self.assertTrue(w3c_header.startswith("00-"))
        self.assertIn(root_span.trace_id, w3c_header)

        # Extract in downstream service
        child_span = TelemetryTracer.extract_w3c_header(w3c_header, name="process_stream")
        self.assertIsNotNone(child_span)
        self.assertEqual(child_span.trace_id, root_span.trace_id)
        self.assertEqual(child_span.parent_span_id, root_span.span_id)
        self.assertNotEqual(child_span.span_id, root_span.span_id)

    def test_structured_json_audit_logging(self):
        span = TelemetryTracer.start_span("evaluate_safety_envelope")
        log_str = TelemetryTracer.format_log_record(
            "Anomaly evaluation passed",
            level="INFO",
            extra={"duration_ms": 1.45, "entity_id": "DRONE-01"},
        )
        record = json.loads(log_str)

        self.assertEqual(record["level"], "INFO")
        self.assertEqual(record["message"], "Anomaly evaluation passed")
        self.assertEqual(record["trace_id"], span.trace_id)
        self.assertEqual(record["span_id"], span.span_id)
        self.assertEqual(record["entity_id"], "DRONE-01")

    def test_w3c_validation_rejects_malformed_headers(self):
        self.assertIsNone(
            TelemetryTracer.extract_w3c_header(
                "00-00000000000000000000000000000000-1234567890abcdef-01"
            )
        )
        self.assertIsNone(TelemetryTracer.extract_w3c_header("00-not-hex-1234-01"))
        self.assertIsNone(TelemetryTracer.extract_w3c_header("01-abcd-1234-01"))

    def test_scoped_span_nesting_and_error_recording(self):
        with TelemetryTracer.span("parent_op") as parent:
            with TelemetryTracer.span("child_op") as child:
                self.assertEqual(child.trace_id, parent.trace_id)
                self.assertEqual(child.parent_span_id, parent.span_id)
                self.assertIs(TelemetryTracer.get_current_span(), child)
            self.assertIs(TelemetryTracer.get_current_span(), parent)
            self.assertIsNotNone(child.duration_ms)
            self.assertEqual(child.status, "OK")

        with self.assertRaises(RuntimeError):
            with TelemetryTracer.span("failing_op") as err_span:
                raise RuntimeError("boom")
        self.assertEqual(err_span.status, "ERROR")
        self.assertIsNotNone(err_span.duration_ms)


if __name__ == "__main__":
    unittest.main()
