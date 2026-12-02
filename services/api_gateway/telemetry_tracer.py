"""
telemetry_tracer.py
─────────────────────────────────────────────────────────────────────────────
OpenTelemetry Distributed Tracing & Structured Audit Logging Engine.

Implements:
1. W3C TraceContext standard (traceparent: 00-{trace_id}-{span_id}-{flags})
2. Distributed Context Propagation across REST, WebSockets, and Message Queues
3. Structured JSON Logging with correlation tags (trace_id, span_id, entity_id)
─────────────────────────────────────────────────────────────────────────────
"""

import json
import time
import uuid
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any, Dict, Optional


@dataclass
class SpanContext:
    trace_id: str
    span_id: str
    parent_span_id: Optional[str] = None
    operation_name: str = "telemetry_operation"
    start_time: float = field(default_factory=time.time)
    attributes: Dict[str, Any] = field(default_factory=dict)
    status: str = "OK"


# Thread-safe context storage for active span
_current_span: ContextVar[Optional[SpanContext]] = ContextVar("current_span", default=None)


class TelemetryTracer:
    """
    OpenTelemetry-compatible tracer with W3C context injection & extraction.
    """

    @staticmethod
    def generate_id(num_bytes: int = 16) -> str:
        """Generate hex-encoded random ID (16 bytes for trace_id, 8 bytes for span_id)."""
        return uuid.uuid4().hex[: num_bytes * 2]

    @classmethod
    def start_span(
        cls,
        name: str,
        parent_context: Optional[SpanContext] = None,
        attributes: Optional[Dict[str, Any]] = None,
    ) -> SpanContext:
        """Start a new span as a child of parent_context or as a new root trace."""
        if parent_context:
            trace_id = parent_context.trace_id
            parent_id = parent_context.span_id
        else:
            trace_id = cls.generate_id(16)
            parent_id = None

        span_id = cls.generate_id(8)
        ctx = SpanContext(
            trace_id=trace_id,
            span_id=span_id,
            parent_span_id=parent_id,
            operation_name=name,
            attributes=attributes or {},
        )
        _current_span.set(ctx)
        return ctx

    @classmethod
    def get_current_span(cls) -> Optional[SpanContext]:
        return _current_span.get()

    @classmethod
    def inject_w3c_header(cls, span: SpanContext) -> str:
        """Inject W3C traceparent header format: 00-{trace_id}-{span_id}-01."""
        return f"00-{span.trace_id}-{span.span_id}-01"

    @classmethod
    def extract_w3c_header(
        cls, header_val: str, name: str = "ingest_child"
    ) -> Optional[SpanContext]:
        """Extract W3C traceparent header into child SpanContext."""
        if not header_val:
            return None
        parts = header_val.strip().split("-")
        if len(parts) >= 4 and parts[0] == "00":
            trace_id = parts[1]
            parent_span_id = parts[2]
            return cls.start_span(
                name=name,
                parent_context=SpanContext(trace_id=trace_id, span_id=parent_span_id),
            )
        return None

    @classmethod
    def format_log_record(
        cls, message: str, level: str = "INFO", extra: Optional[Dict[str, Any]] = None
    ) -> str:
        """Format structured JSON log record with distributed trace correlation tags."""
        current = cls.get_current_span()
        record = {
            "timestamp": time.time(),
            "level": level,
            "message": message,
            "trace_id": current.trace_id if current else None,
            "span_id": current.span_id if current else None,
        }
        if extra:
            record.update(extra)
        return json.dumps(record)
