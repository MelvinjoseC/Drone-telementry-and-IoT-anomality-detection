import random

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

import math
from collections import deque
from dataclasses import dataclass, field
from enum import Enum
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
    score: float
    description: str
    recommendation: str


# ── 1. Static Threshold Detector ──────────────────────────────────────────
class StaticThresholdDetector:
    """Evaluates sensor readings against defined physical safe operating limits."""

    DEFAULT_LIMITS: Dict[str, Dict[str, Any]] = {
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
        unit = str(lim["unit"])
        crit_max = float(lim["critical_max"])
        crit_min = float(lim["critical_min"])
        warn_max = float(lim["warning_max"])
        warn_min = float(lim["warning_min"])

        if value > crit_max:
            return AnomalyResult(
                sensor=sensor,
                value=value,
                unit=unit,
                detector="StaticThreshold",
                anomaly_type=f"HIGH_{sensor.upper()}",
                severity=AnomalySeverity.CRITICAL,
                score=1.0,
                description=f"{sensor.capitalize()} ({value}{unit}) exceeded critical maximum limit ({crit_max}{unit}).",
                recommendation=f"Immediate thermal/environmental shutdown or isolation required for {sensor}.",
            )
        elif value < crit_min:
            return AnomalyResult(
                sensor=sensor,
                value=value,
                unit=unit,
                detector="StaticThreshold",
                anomaly_type=f"LOW_{sensor.upper()}",
                severity=AnomalySeverity.CRITICAL,
                score=1.0,
                description=f"{sensor.capitalize()} ({value}{unit}) fell below critical minimum limit ({crit_min}{unit}).",
                recommendation=f"Inspect power and sensor line integrity for {sensor}.",
            )
        elif value > warn_max:
            return AnomalyResult(
                sensor=sensor,
                value=value,
                unit=unit,
                detector="StaticThreshold",
                anomaly_type=f"HIGH_{sensor.upper()}",
                severity=AnomalySeverity.WARNING,
                score=0.75,
                description=f"{sensor.capitalize()} ({value}{unit}) exceeded warning threshold ({warn_max}{unit}).",
                recommendation=f"Schedule environmental control check for {sensor}.",
            )
        elif value < warn_min:
            return AnomalyResult(
                sensor=sensor,
                value=value,
                unit=unit,
                detector="StaticThreshold",
                anomaly_type=f"LOW_{sensor.upper()}",
                severity=AnomalySeverity.WARNING,
                score=0.75,
                description=f"{sensor.capitalize()} ({value}{unit}) fell below warning threshold ({warn_min}{unit}).",
                recommendation="Monitor sensor trend closely for persistent deviation.",
            )

        return None


# ── 2. Rolling Z-Score Anomaly Detector ───────────────────────────────────
class ZScoreAnomalyDetector:
    """Computes running mean and variance to detect statistical deviations (> Z_THRESHOLD)."""

    def __init__(self, window_size: int = 30, z_threshold: float = 3.0) -> None:
        self.window_size = window_size
        self.z_threshold = z_threshold
        self.history: Dict[str, Deque[float]] = {}

    def update_and_evaluate(
        self, device_id: str, sensor: str, value: float, unit: str = ""
    ) -> Optional[AnomalyResult]:
        key = f"{device_id}:{sensor}"
        if key not in self.history:
            self.history[key] = deque(maxlen=self.window_size)

        buf = self.history[key]
        buf.append(value)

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
                description=f"{sensor.capitalize()} reading ({value}{unit}) deviated by {z_score:.2f} standard deviations.",
                recommendation="Investigate transient interference or abrupt process state change.",
            )

        return None

    def reset(self) -> None:
        self.history.clear()


# ── 3. Rate-of-Change (Spike) Detector ────────────────────────────────────
class RateOfChangeDetector:
    """Detects physically impossible or sharp sudden rate-of-change surges between consecutive samples."""

    DEFAULT_MAX_RATES = {
        "temperature": 15.0,
        "humidity": 35.0,
        "pressure": 50.0,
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
            severity = (
                AnomalySeverity.CRITICAL if delta > (limit * 2.0) else AnomalySeverity.WARNING
            )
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


# ── 5. Isolation Forest Unsupervised ML Anomaly Detector ──────────────────
class IsolationTreeNode:
    """Node in an isolation tree representing a recursive feature split."""

    def __init__(
        self,
        left: Optional["IsolationTreeNode"] = None,
        right: Optional["IsolationTreeNode"] = None,
        split_feature: str = "",
        split_val: float = 0.0,
        size: int = 1,
    ) -> None:
        self.left = left
        self.right = right
        self.split_feature = split_feature
        self.split_val = split_val
        self.size = size


class IsolationForestAnomalyDetector:
    """
    Unsupervised Multivariate Isolation Forest Anomaly Detector.
    Detects complex multi-sensor outliers without requiring labeled historical datasets.
    """

    def __init__(
        self,
        n_trees: int = 20,
        subsample_size: int = 64,
        anomaly_threshold: float = 0.60,
        min_samples_to_train: int = 15,
        seed: Optional[int] = 42,
    ) -> None:
        self.n_trees = n_trees
        self.subsample_size = subsample_size
        self.anomaly_threshold = anomaly_threshold
        self.min_samples_to_train = min_samples_to_train
        self.seed = seed
        self._rng = random.Random(seed)  # nosec B311
        self.history: Dict[str, Deque[Dict[str, float]]] = {}
        self.trees: Dict[str, List[IsolationTreeNode]] = {}
        self.forest_sample_sizes: Dict[str, int] = {}
        self._init_default_priors()

    def _init_default_priors(self) -> None:
        """Seed initial typical operational baseline to allow instant cold-start detection."""
        priors = []
        for _ in range(30):
            priors.append(
                {
                    "temperature": 25.0 + self._rng.uniform(-4.0, 4.0),
                    "humidity": 50.0 + self._rng.uniform(-10.0, 10.0),
                    "pressure": 1013.25 + self._rng.uniform(-5.0, 5.0),
                }
            )
        self._build_forest("default", priors)

    @staticmethod
    def _c_factor(n: int) -> float:
        """Average path length of unsuccessful search in a Binary Search Tree (BST)."""
        if n <= 1:
            return 0.0
        if n == 2:
            return 1.0
        euler_mascheroni = 0.5772156649
        return 2.0 * (math.log(n - 1) + euler_mascheroni) - (2.0 * (n - 1) / n)

    def _build_tree(
        self, data: List[Dict[str, float]], depth: int, max_depth: int
    ) -> IsolationTreeNode:
        n = len(data)
        if depth >= max_depth or n <= 1:
            return IsolationTreeNode(size=n)

        features = list(data[0].keys())
        valid_feats = [f for f in features if min(d[f] for d in data) < max(d[f] for d in data)]
        if not valid_feats:
            return IsolationTreeNode(size=n)

        feat = self._rng.choice(valid_feats)
        min_v = min(d[feat] for d in data)
        max_v = max(d[feat] for d in data)
        split_val = self._rng.uniform(min_v, max_v)

        left_data = [d for d in data if d[feat] < split_val]
        right_data = [d for d in data if d[feat] >= split_val]

        if not left_data or not right_data:
            return IsolationTreeNode(size=n)

        return IsolationTreeNode(
            left=self._build_tree(left_data, depth + 1, max_depth),
            right=self._build_tree(right_data, depth + 1, max_depth),
            split_feature=feat,
            split_val=split_val,
            size=n,
        )

    def _build_forest(self, device_id: str, data: List[Dict[str, float]]) -> None:
        # If all features have near zero variance, maintain default priors
        features = list(data[0].keys()) if data else []
        has_variance = any(
            max(d[f] for d in data) - min(d[f] for d in data) > 1e-4 for f in features
        )
        if not has_variance:
            return

        trees: List[IsolationTreeNode] = []
        sample_size = min(len(data), self.subsample_size)
        max_depth = int(math.ceil(math.log2(max(sample_size, 2))))
        for _ in range(self.n_trees):
            sample = self._rng.sample(data, sample_size) if len(data) > sample_size else list(data)
            trees.append(self._build_tree(sample, 0, max_depth))
        self.trees[device_id] = trees
        self.forest_sample_sizes[device_id] = sample_size

    def _path_length(
        self, node: IsolationTreeNode, vector: Dict[str, float], current_depth: int = 0
    ) -> float:
        if node.left is None or node.right is None:
            return current_depth + self._c_factor(node.size)
        feat = node.split_feature
        val = vector.get(feat, 0.0)
        if val < node.split_val:
            return self._path_length(node.left, vector, current_depth + 1)
        return self._path_length(node.right, vector, current_depth + 1)

    def compute_anomaly_score(self, device_id: str, vector: Dict[str, float]) -> float:
        """Compute the Isolation Forest anomaly score between 0.0 (normal) and 1.0 (anomalous)."""
        forest_key = device_id if device_id in self.trees else "default"
        trees = self.trees.get(forest_key, [])
        if not trees:
            return 0.0
        avg_path = sum(self._path_length(t, vector) for t in trees) / len(trees)
        sample_size = self.forest_sample_sizes.get(forest_key, self.subsample_size)
        c = self._c_factor(sample_size)
        score = 2.0 ** (-avg_path / c) if c > 0 else 0.0
        return score

    def get_stats(self, device_id: str) -> Dict[str, Any]:
        """Return training and forest diagnostics for a specific device."""
        forest_key = device_id if device_id in self.trees else "default"
        return {
            "device_id": device_id,
            "samples_recorded": len(self.history.get(device_id, ())),
            "has_custom_forest": device_id in self.trees,
            "forest_sample_size": self.forest_sample_sizes.get(forest_key, 0),
        }

    def evaluate(self, device_id: str, vector: Dict[str, float]) -> Optional[AnomalyResult]:
        """Record reading, re-tune forest when sufficient history exists, and detect multivariate anomalies."""
        if device_id not in self.history:
            self.history[device_id] = deque(maxlen=200)
        self.history[device_id].append(vector)

        if (
            len(self.history[device_id]) >= self.min_samples_to_train
            and len(self.history[device_id]) % 20 == 0
        ):
            self._build_forest(device_id, list(self.history[device_id]))

        score = self.compute_anomaly_score(device_id, vector)
        if score >= self.anomaly_threshold:
            severity = AnomalySeverity.CRITICAL if score > 0.82 else AnomalySeverity.WARNING
            return AnomalyResult(
                sensor="multivariate",
                value=round(score, 3),
                unit="score",
                detector="IsolationForest",
                anomaly_type="MULTIVARIATE_ISOLATION_OUTLIER",
                severity=severity,
                score=round(score, 3),
                description=f"Multivariate sensor anomaly detected by Isolation Forest (score: {score:.3f}).",
                recommendation="Inspect joint sensor readings for correlated HVAC/system equipment failure.",
            )
        return None

    def reset(self) -> None:
        self.history.clear()
        self.trees.clear()
        self.forest_sample_sizes.clear()
        self._rng = random.Random(self.seed)  # nosec B311
        self._init_default_priors()


# ── 6. Composite Orchestrator ─────────────────────────────────────────────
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
        self.iforest_detector = IsolationForestAnomalyDetector()

    def reset(self) -> None:
        self.zscore_detector.reset()
        self.rate_detector.reset()
        self.ewma_detector.reset()
        self.iforest_detector.reset()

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
            res_z = self.zscore_detector.update_and_evaluate(
                device_id, sensor, val_float, unit=unit
            )
            if res_z:
                anomalies.append(res_z)

            # 4. EWMA drift check
            res_ewma = self.ewma_detector.update_and_evaluate(
                device_id, sensor, val_float, unit=unit
            )
            if res_ewma:
                anomalies.append(res_ewma)

        # 5. Multivariate Isolation Forest check
        vec = {
            s: float(reading_dict[s])
            for s in ["temperature", "humidity", "pressure"]
            if s in reading_dict
        }
        if len(vec) == 3:
            res_if = self.iforest_detector.evaluate(device_id, vec)
            if res_if:
                anomalies.append(res_if)

        return anomalies
