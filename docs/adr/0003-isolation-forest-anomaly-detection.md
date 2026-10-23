# ADR 0003: Unsupervised Isolation Forest for Multivariate Anomaly Detection

## Status
**Accepted** (v2.5.0)

## Context
Industrial IoT sensor telemetry (temperature, humidity, pressure, vibration) and drone flight metrics frequently experience subtle equipment degradations that evade traditional univariate threshold rules. For instance, a bearing overheating slightly while vibration increases marginally may each stay within nominal 3-sigma Z-score bounds, yet their joint distribution represents an imminent mechanical breakdown.

Furthermore, labeled failure datasets are rarely available in real-world deployments.

## Decision
We implemented a native unsupervised **Isolation Forest Anomaly Detector** (`IsolationForestAnomalyDetector`):
1. **Multivariate Tree Ensembles**: Partitions multidimensional feature spaces using recursive random split hyperplanes.
2. **Path-Length Anomaly Scoring**: Anomalous vectors isolate near root nodes, yielding average path lengths significantly lower than the BST average factor $c(n) = 2 \ln(n - 1) + 2\gamma - 2(n-1)/n$.
3. **Adaptive Sliding-Window Re-tuning**: Maintains rolling window histories per device, automatically re-building isolation forests as ambient environmental baselines evolve.
4. **Cold-Start Operational Priors**: Pre-seeded with typical operational ranges to ensure zero-day protection before historical telemetry accumulates.

## Consequences
- **Positive**: Detects complex multi-sensor correlated failures with zero labeled training data and minimal memory footprint.
- **Negative**: Requires careful variance checking to prevent tree collapse on zero-variance identical samples; handled via variance gating.
