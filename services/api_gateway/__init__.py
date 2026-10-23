"""
API Gateway Package.
"""

from .broker_adapter import (
    InMemoryEventBus,
    KinesisBrokerAdapter,
    MQTTBrokerAdapter,
    TelemetryBrokerAdapter,
)
from .resilience import (
    CircuitBreaker,
    CircuitBreakerOpenException,
    CircuitState,
    TokenBucketRateLimiter,
)
from .security import HMACAuthManager
from .telemetry_tracer import SpanContext, TelemetryTracer
from .timeseries_aggregator import TimeSeriesAggregator

__all__ = [
    "HMACAuthManager",
    "CircuitBreaker",
    "CircuitState",
    "CircuitBreakerOpenException",
    "TokenBucketRateLimiter",
    "TelemetryTracer",
    "SpanContext",
    "TelemetryBrokerAdapter",
    "InMemoryEventBus",
    "KinesisBrokerAdapter",
    "MQTTBrokerAdapter",
    "TimeSeriesAggregator",
]
