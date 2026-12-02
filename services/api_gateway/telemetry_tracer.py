"""
telemetry_tracer.py
─────────────────────────────────────────────────────────────────────────────
OpenTelemetry Distributed Tracing & Structured Audit Logging Engine.

Implements:
1. W3C TraceContext standard (traceparent: 00-{trace_id}-{span_id}-{flags})
2. Distributed Context Propagation across REST, WebSockets, and Message Queues
3. Structured JSON Logging with correlation tags (trace_id, span_id, entity_id)
4. Scoped span context manager with automatic duration and context restoration
─────────────────────────────────────────────────────────────────────────────
"""

import json
import re
import time
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any, Dict, Iterator, Optional

_TRACE_ID_RE = re.compile(r"^[0-9a-f]{32}$")
_SPAN_ID_RE = re.compile(r"^[0-9a-f]{16}$")


@dataclass
class SpanContext:
    trace_id: str
    span_id: str
    parent_span_id: Optional[str] = None
    operation_name: str = "telemetry_operation"
    start_time: float = field(default_factory=time.time)
    attributes: Dict[str, Any] = field(default_factory=dict)
    status: str = "OK"
    duration_ms: Optional[float] = None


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
    @contextmanager
    def span(
        cls,
        name: str,
        parent_context: Optional[SpanContext] = None,
        attributes: Optional[Dict[str, Any]] = None,
    ) -> Iterator[SpanContext]:
        """Scoped span context manager restoring prior active span on exit."""
        parent = parent_context or cls.get_current_span()
        ctx = SpanContext(
            trace_id=parent.trace_id if parent else cls.generate_id(16),
            span_id=cls.generate_id(8),
            parent_span_id=parent.span_id if parent else None,
            operation_name=name,
            attributes=attributes or {},
        )
        token = _current_span.set(ctx)
        start = time.perf_counter()
        try:
            yield ctx
        except Exception:
            ctx.status = "ERROR"
            raise
        finally:
            ctx.duration_ms = round((time.perf_counter() - start) * 1000.0, 3)
            _current_span.reset(token)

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
        """Extract and validate W3C traceparent header into child SpanContext."""
        if not header_val:
            return None
        parts = header_val.strip().lower().split("-")
        if len(parts) < 4 or parts[0] != "00":
            return None
        trace_id, parent_span_id, flags = parts[1], parts[2], parts[3]
        if (
            not _TRACE_ID_RE.match(trace_id)
            or trace_id == "0" * 32
            or not _SPAN_ID_RE.match(parent_span_id)
            or parent_span_id == "0" * 16
            or not re.fullmatch(r"[0-9a-f]{2}", flags)
        ):
            return None
        return cls.start_span(
            name=name,
            parent_context=SpanContext(trace_id=trace_id, span_id=parent_span_id),
        )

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
