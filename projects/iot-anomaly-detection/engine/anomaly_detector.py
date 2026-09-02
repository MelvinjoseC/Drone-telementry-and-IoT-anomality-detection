"""
anomaly_detector.py
─────────────────────────────────────────────────────────────────────────────
Multi-Tier Industrial IoT Anomaly Detection Engine.

Provides:
1. Static Safety Threshold Detection (Warning vs. Critical bounds)
2. Rolling Statistical Z-Score Outlier Detection (3-sigma rule)
3. Rate-of-Change / Physical Surge Spike Detection (derivative dx/dt)
4. EWMA Baseline Drift Tracking (detects subtle sensor drift)
5. Composite Multi-Tier Anomaly Scoring and Diagnostics
─────────────────────────────────────────────────────────────────────────────
"""

from collections import deque
from dataclasses import dataclass, field
from enum import Enum
import math
from typing import Any, Deque, Dict, List, Optional


class AnomalySeverity(str, Enum):
    INFO = "INFO"
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"


@dataclass
class SensorReading:
    device_id: str
    timestamp: str
    temperature: float
    humidity: float
    pressure: float
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class AnomalyResult:
    sensor: str
    value: float
    unit: str
    detector: str
    anomaly_type: str
    severity: AnomalySeverity
    score: float  # 0.0 to 1.0 confidence score
    description: str
    recommendation: str


# ── 1. Static Threshold Detector ──────────────────────────────────────────
class StaticThresholdDetector:
    """Evaluates sensor readings against defined physical safe operating limits."""

    DEFAULT_LIMITS = {
        "temperature": {
            "warning_min": 10.0,
            "warning_max": 40.0,
            "critical_min": 0.0,
            "critical_max": 50.0,
            "unit": "°C",
        },
        "humidity": {
            "warning_min": 15.0,
            "warning_max": 90.0,
            "critical_min": 5.0,
            "critical_max": 95.0,
            "unit": "%",
        },
        "pressure": {
            "warning_min": 950.0,
            "warning_max": 1080.0,
            "critical_min": 900.0,
            "critical_max": 1120.0,
            "unit": "hPa",
        },
    }

    def __init__(self, limits: Optional[Dict[str, Dict[str, Any]]] = None) -> None:
        self.limits = limits or self.DEFAULT_LIMITS

    def evaluate(self, sensor: str, value: float) -> Optional[AnomalyResult]:
        if sensor not in self.limits:
            return None

        lim = self.limits[sensor]
        unit = lim["unit"]

        if value > lim["critical_max"]:
            return AnomalyResult(
                sensor=sensor,
                value=value,
                unit=unit,
                detector="StaticThreshold",
                anomaly_type=f"HIGH_{sensor.upper()}",
                severity=AnomalySeverity.CRITICAL,
                score=1.0,
                description=f"{sensor.capitalize()} ({value}{unit}) exceeded critical maximum limit ({lim['critical_max']}{unit}).",
                recommendation=f"Immediate thermal/environmental shutdown or isolation required for {sensor}.",
            )
        elif value < lim["critical_min"]:
            return AnomalyResult(
                sensor=sensor,
                value=value,
                unit=unit,
                detector="StaticThreshold",
                anomaly_type=f"LOW_{sensor.upper()}",
                severity=AnomalySeverity.CRITICAL,
                score=1.0,
                description=f"{sensor.capitalize()} ({value}{unit}) fell below critical minimum limit ({lim['critical_min']}{unit}).",
                recommendation=f"Inspect power and sensor line integrity for {sensor}.",
            )
        elif value > lim["warning_max"]:
            return AnomalyResult(
                sensor=sensor,
                value=value,
                unit=unit,
                detector="StaticThreshold",
                anomaly_type=f"HIGH_{sensor.upper()}",
                severity=AnomalySeverity.WARNING,
                score=0.75,
                description=f"{sensor.capitalize()} ({value}{unit}) exceeded warning threshold ({lim['warning_max']}{unit}).",
                recommendation=f"Schedule environmental control check for {sensor}.",
            )
        elif value < lim["warning_min"]:
            return AnomalyResult(
                sensor=sensor,
                value=value,
                unit=unit,
                detector="StaticThreshold",
                anomaly_type=f"LOW_{sensor.upper()}",
                severity=AnomalySeverity.WARNING,
                score=0.75,
                description=f"{sensor.capitalize()} ({value}{unit}) fell below warning threshold ({lim['warning_min']}{unit}).",
                recommendation=f"Monitor sensor trend closely for persistent deviation.",
            )

        return None


# ── 2. Rolling Z-Score Anomaly Detector ───────────────────────────────────
class ZScoreAnomalyDetector:
    """Computes running mean and variance to detect statistical deviations (> Z_THRESHOLD)."""

    def __init__(self, window_size: int = 30, z_threshold: float = 3.0) -> None:
        self.window_size = window_size
        self.z_threshold = z_threshold
        # Keyed by (device_id, sensor)
        self.history: Dict[str, Deque[float]] = {}

    def update_and_evaluate(
        self, device_id: str, sensor: str, value: float, unit: str = ""
    ) -> Optional[AnomalyResult]:
        key = f"{device_id}:{sensor}"
        if key not in self.history:
            self.history[key] = deque(maxlen=self.window_size)

        buf = self.history[key]
        buf.append(value)

        # Minimum observations needed for statistical validity
        if len(buf) < 10:
            return None

        mean = sum(buf) / len(buf)
        variance = sum((x - mean) ** 2 for x in buf) / len(buf)
        std_dev = math.sqrt(variance)

        if std_dev < 1e-6:
            return None

        z_score = abs(value - mean) / std_dev

        if z_score >= self.z_threshold:
            severity = AnomalySeverity.CRITICAL if z_score >= 4.0 else AnomalySeverity.WARNING
            confidence = min(round(z_score / 5.0, 2), 1.0)
            return AnomalyResult(
                sensor=sensor,
                value=value,
                unit=unit,
                detector="ZScoreOutlier",
                anomaly_type=f"STATISTICAL_OUTLIER_{sensor.upper()}",
                severity=severity,
                score=confidence,
                description=f"{sensor.capitalize()} reading ({value}{unit}) deviated by {z_score:.2f} standard deviations (Mean={mean:.2f}, StdDev={std_dev:.2f}).",
                recommendation="Investigate transient interference or abrupt process state change.",
            )

        return None

    def reset(self) -> None:
        self.history.clear()


# ── 3. Rate-of-Change (Spike) Detector ────────────────────────────────────
class RateOfChangeDetector:
    """Detects physically impossible or sharp sudden rate-of-change surges between consecutive samples."""

    DEFAULT_MAX_RATES = {
        "temperature": 15.0,  # Max degrees C per sample
        "humidity": 35.0,     # Max % humidity per sample
        "pressure": 50.0,     # Max hPa per sample
    }

    def __init__(self, max_delta_per_step: Optional[Dict[str, float]] = None) -> None:
        self.max_rates = max_delta_per_step or self.DEFAULT_MAX_RATES
        self.last_values: Dict[str, float] = {}

    def evaluate(
        self, device_id: str, sensor: str, value: float, unit: str = ""
    ) -> Optional[AnomalyResult]:
        if sensor not in self.max_rates:
            return None

        key = f"{device_id}:{sensor}"
        if key not in self.last_values:
            self.last_values[key] = value
            return None

        prev_val = self.last_values[key]
        self.last_values[key] = value

        delta = abs(value - prev_val)
        limit = self.max_rates[sensor]

        if delta > limit:
            severity = AnomalySeverity.CRITICAL if delta > (limit * 2.0) else AnomalySeverity.WARNING
            score = min(round(delta / (limit * 2.0), 2), 1.0)
            return AnomalyResult(
                sensor=sensor,
                value=value,
                unit=unit,
                detector="RateOfChangeSpike",
                anomaly_type=f"RATE_OF_CHANGE_SPIKE_{sensor.upper()}",
                severity=severity,
                score=score,
                description=f"Rapid jump of {delta:.2f}{unit} detected for {sensor} (Max allowed per step: {limit}{unit}).",
                recommendation="Check for hardware glitch, electrical spike, or sudden physical containment breach.",
            )

        return None

    def reset(self) -> None:
        self.last_values.clear()


# ── 4. EWMA Drift Detector ────────────────────────────────────────────────
class EWMADriftDetector:
    """Tracks Exponentially Weighted Moving Average baseline drift over time."""

    def __init__(self, alpha: float = 0.05, max_drift: Optional[Dict[str, float]] = None) -> None:
        self.alpha = alpha
        self.max_drift = max_drift or {"temperature": 15.0, "humidity": 40.0, "pressure": 50.0}
        self.ewma_values: Dict[str, float] = {}
        self.initial_baseline: Dict[str, float] = {}
        self.count: Dict[str, int] = {}

    def update_and_evaluate(
        self, device_id: str, sensor: str, value: float, unit: str = ""
    ) -> Optional[AnomalyResult]:
        key = f"{device_id}:{sensor}"
        if key not in self.ewma_values:
            self.ewma_values[key] = value
            self.initial_baseline[key] = value
            self.count[key] = 1
            return None

        self.count[key] += 1
        prev_ewma = self.ewma_values[key]
        new_ewma = self.alpha * value + (1.0 - self.alpha) * prev_ewma
        self.ewma_values[key] = new_ewma

        # Only check drift after enough observations
        if self.count[key] < 10:
            return None

        baseline = self.initial_baseline[key]
        drift = abs(new_ewma - baseline)
        threshold = self.max_drift.get(sensor, 20.0)

        if drift > threshold:
            score = min(round(drift / (threshold * 1.5), 2), 1.0)
            return AnomalyResult(
                sensor=sensor,
                value=value,
                unit=unit,
                detector="EWMABaselineDrift",
                anomaly_type=f"BASELINE_DRIFT_{sensor.upper()}",
                severity=AnomalySeverity.WARNING,
                score=score,
                description=f"Long-term EWMA baseline for {sensor} drifted by {drift:.2f}{unit} from baseline ({baseline:.2f}{unit}).",
                recommendation="Perform sensor calibration cycle or adjust operational baseline.",
            )

        return None

    def reset(self) -> None:
        self.ewma_values.clear()
        self.initial_baseline.clear()
        self.count.clear()


# ── 5. Composite Orchestrator ─────────────────────────────────────────────
class CompositeAnomalyDetector:
    """
    Unified Multi-Tier Anomaly Engine.
    Executes all detectors across all sensor streams and generates aggregated insights.
    """

    def __init__(self) -> None:
        self.static_detector = StaticThresholdDetector()
        self.zscore_detector = ZScoreAnomalyDetector()
        self.rate_detector = RateOfChangeDetector()
        self.ewma_detector = EWMADriftDetector()

    def reset(self) -> None:
        self.zscore_detector.reset()
        self.rate_detector.reset()
        self.ewma_detector.reset()

    def analyze(self, reading_dict: Dict[str, Any]) -> List[AnomalyResult]:
        """Runs multi-tier pipeline on a telemetry reading dictionary."""
        anomalies: List[AnomalyResult] = []
        device_id = str(reading_dict.get("device_id", "default_device"))
        units = {"temperature": "°C", "humidity": "%", "pressure": "hPa"}

        for sensor in ["temperature", "humidity", "pressure"]:
            val = reading_dict.get(sensor)
            if val is None:
                continue

            try:
                val_float = float(val)
            except (ValueError, TypeError):
                continue

            unit = units.get(sensor, "")

            # 1. Static threshold check
            res_static = self.static_detector.evaluate(sensor, val_float)
            if res_static:
                anomalies.append(res_static)

            # 2. Rate of change check
            res_rate = self.rate_detector.evaluate(device_id, sensor, val_float, unit=unit)
            if res_rate:
                anomalies.append(res_rate)

            # 3. Z-score check
            res_z = self.zscore_detector.update_and_evaluate(device_id, sensor, val_float, unit=unit)
            if res_z:
                anomalies.append(res_z)

            # 4. EWMA drift check
            res_ewma = self.ewma_detector.update_and_evaluate(device_id, sensor, val_float, unit=unit)
            if res_ewma:
                anomalies.append(res_ewma)

        return anomalies
