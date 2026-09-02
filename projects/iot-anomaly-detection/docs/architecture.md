# 🚨 IoT Environmental Anomaly Detection Architecture

## 1. System Overview

The **IoT Anomaly Detection System** is an event-driven industrial IoT architecture that performs real-time multi-tier statistical and rate-of-change anomaly detection on high-frequency environmental sensor streams, persisting telemetry into DynamoDB and broadcasting alerts via SNS and WebSockets.

```mermaid
graph TD
    subgraph Edge Sensor Layer
        S1[🌡️ Sensor Node 1 - Raspberry Pi / DHT22] -->|mTLS MQTT 8883| IOT[🌐 AWS IoT Core]
        S2[🌡️ Sensor Node 2 - Industrial Gauge] -->|mTLS MQTT 8883| IOT
    end

    subgraph Event-Driven Ingestion
        IOT -->|Topic: 'sensors/environment'| RULE[⚙️ AWS IoT Topic Rule]
        RULE --> LAMBDA[⚡ Anomaly Detection Lambda]
        RULE -.->|Error Fallback| DLQ[📬 SQS Dead Letter Queue]
    end

    subgraph Multi-Tier Anomaly Intelligence
        LAMBDA --> TIER1[1. Static Threshold Engine]
        LAMBDA --> TIER2[2. Rolling Z-Score Statistical Filter]
        LAMBDA --> TIER3[3. Rate-of-Change Surge Detector]
        LAMBDA --> TIER4[4. EWMA Baseline Drift Tracker]
    end

    subgraph Storage & Alert Dispatch
        LAMBDA -->|All Readings + Metadata| DDB[(📦 DynamoDB Table - KMS + PITR)]
        TIER1 & TIER2 & TIER3 & TIER4 -->|Critical Anomaly Detected| SNS[📣 Amazon SNS Topic - Encrypted]
        SNS --> EMAIL[📧 Operations Email / SMS Alert]
        DDB --> API[🚀 FastAPI Telemetry Gateway]
        API --> DASH[🖥️ Streamlit Mission Control UI]
    end
```

---

## 2. Multi-Tier Anomaly Detection Methodology

### Tier 1: Static Safety Limit Checking
Evaluates absolute physical safety boundaries:
- **Temperature**: Warning: 10°C – 40°C | Critical: < 0°C or > 50°C
- **Humidity**: Warning: 15% – 90% | Critical: < 5% or > 95%
- **Pressure**: Warning: 950 hPa – 1080 hPa | Critical: < 900 hPa or > 1120 hPa

### Tier 2: Rolling Statistical Z-Score Detection
Computes dynamic running mean $\mu$ and standard deviation $\sigma$ over a sliding window of $N=30$ observations:
$$Z = \frac{|x - \mu|}{\sigma}$$
- If $Z \ge 3.0$, a statistical outlier alarm is raised.
- If $Z \ge 4.0$, severity escalates to **CRITICAL**.

### Tier 3: Rate-of-Change (Surge) Analysis
Calculates the first derivative with respect to time $\frac{\Delta x}{\Delta t}$:
- Detects physical containment ruptures, electrical spikes, or hardware failures when the parameter delta between consecutive samples exceeds physical feasibility limits (e.g. $\Delta \text{Temp} > 15^\circ\text{C/step}$).

### Tier 4: Exponentially Weighted Moving Average (EWMA) Drift
Tracks subtle degradation and calibration drift:
$$\text{EWMA}_t = \alpha \cdot x_t + (1 - \alpha) \cdot \text{EWMA}_{t-1}$$
Alarms when long-term baseline departs by $> 15^\circ\text{C}$ from initial calibrated operational state.

---

## 3. Telemetry Payload & Database Schema

### DynamoDB Table Schema (`SensorReadings`)
- **Partition Key (HASH)**: `device_id` (String)
- **Sort Key (RANGE)**: `timestamp` (String, ISO 8601 UTC)
- **Attributes**:
  - `temperature`: Decimal
  - `humidity`: Decimal
  - `pressure`: Decimal
  - `is_anomaly`: Boolean
  - `anomaly_count`: Number
  - `anomaly_types`: List[String]
  - `alert_sent`: Boolean
  - `stored_at`: String (ISO 8601 UTC)
  - `ttl_expiry`: Number (Unix epoch for auto-expiry)
