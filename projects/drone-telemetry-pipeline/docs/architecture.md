# 🚁 Drone Flight Telemetry Streaming Architecture

## 1. System Overview

The **Drone Telemetry Data Pipeline** is an enterprise-grade, high-throughput streaming architecture engineered to ingest, analyze, enrich, and archive real-time flight telemetry from autonomous aerial vehicle fleets operating in mission environments.

```mermaid
graph TD
    subgraph Aerial Edge Layer
        D1[🚁 Drone Alpha - 6-DoF Simulator] -->|mTLS MQTT 8883| IOT[🌐 AWS IoT Core]
        D2[🚁 Drone Bravo - Fleet Node] -->|mTLS MQTT 8883| IOT
    end

    subgraph Streaming Ingestion Layer
        IOT -->|Topic: 'drones/telemetry'| RULE[⚙️ AWS IoT Topic Rule]
        RULE -->|Partition Key: drone_id| KIN[🌪️ Amazon Kinesis Data Stream]
    end

    subgraph Processing & Anomaly Intelligence
        KIN -->|Batch Size: 100| LAMBDA[⚡ Drone Telemetry Lambda]
        LAMBDA --> ANOM[🛡️ Spatial-Temporal Anomaly Engine]
        ANOM -->|Geofence / Freefall / Jitter| FLAG[Enriched JSON Payload]
        LAMBDA -.->|Failure Event| DLQ[📬 SQS Dead Letter Queue]
    end

    subgraph Analytics Data Lake & Presentation
        FLAG -->|Partitioned Key / YYYY/MM/DD/HH| S3[🪣 S3 Data Lake - KMS Encrypted]
        S3 --> ATHENA[🔍 AWS Athena / QuickSight]
        FLAG --> API[🚀 FastAPI Gateway & WebSocket Stream]
        API --> DASH[🖥️ Streamlit Mission Control 2.0]
    end
```

---

## 2. Key Architectural Components

### A. 6-DoF Aerodynamic Physics Simulation
- **Attitude Dynamics**: Simulates Euler angles (Pitch, Roll, Yaw) and yaw rate derivative.
- **4-Motor Distribution**: Quadcopter thrust allocation with motor speeds up to 8,000 RPM.
- **Battery Chemistry**: 4S LiPo voltage sag curve ($V = 13.2\text{V} \rightarrow 16.8\text{V}$) with dynamic thermal modeling under high amp draw.
- **Fault Injection Engine**: Dynamically triggers GPS spoofing jumps, rotor stall failures, and battery thermal runaways.

### B. Spatial-Temporal Anomaly Detection Engine
- **Geofence Envelopes**: Haversine distance tracking against cylindrical perimeters and FAA Part 107 120m altitude ceilings.
- **Kinematic Integrity**: Freefall alerts ($v_z < -8\text{ m/s}$), excessive attitude tilt ($> 45^\circ$), and spatial teleportation filtering ($> 60\text{m/step}$).

### C. Partitioned Storage Schema (S3 Data Lake)
Telemetry payloads are partitioned by UTC date and hour for optimal Athena querying performance:
```text
s3://drone-telemetry-data/
  └── telemetry/
      └── YYYY/
          └── MM/
              └── DD/
                  └── HH/
                      └── <drone_id>_<ISO_TIMESTAMP>.json
```

---

## 3. Telemetry Data Dictionary

| Field | Type | Unit | Description | Example |
| :--- | :--- | :--- | :--- | :--- |
| `drone_id` | `string` | - | Unique drone fleet identifier | `"DRONE-001"` |
| `timestamp` | `string` | ISO 8601 | UTC timestamp of flight frame | `"2026-09-02T09:00:00Z"` |
| `latitude` | `float` | deg | GPS WGS84 Latitude | `37.774900` |
| `longitude` | `float` | deg | GPS WGS84 Longitude | `-122.419400` |
| `altitude_m` | `float` | meters | Altitude Above Ground Level (AGL) | `112.5` |
| `speed_kmh` | `float` | km/h | Horizontal ground speed | `45.2` |
| `vertical_speed_mps` | `float` | m/s | Climb (+) or descent (-) velocity | `0.4` |
| `pitch_deg` | `float` | deg | Pitch attitude angle | `-2.5` |
| `roll_deg` | `float` | deg | Roll attitude angle | `1.2` |
| `motor_rpms` | `list[float]` | RPM | 4-rotor quadcopter RPM speeds | `[5400, 5420, 5390, 5410]` |
| `battery_pct` | `float` | % | State of Charge (SoC) | `84.5` |
| `battery_voltage_v` | `float` | Volts | 4S LiPo battery pack voltage | `15.3` |
| `battery_temp_c` | `float` | °C | Core battery pack temperature | `34.0` |
| `flight_mode` | `string` | - | Operational autopilot flight mode | `"WAYPOINT"` |
| `is_anomaly` | `bool` | - | Flag indicating safety envelope breach | `false` |

---

## 4. Incident Response & Troubleshooting Runbook

### Issue: Kinesis Iterator Age Alarm Triggered
1. **Symptom**: CloudWatch alarm `drone-kinesis-iterator-lag` fires.
2. **Diagnosis**:
   - Check Lambda concurrency limits and throttle metrics in CloudWatch.
   - Inspect Lambda execution duration vs. timeout (default 30s).
3. **Remediation**:
   - Scale Kinesis shard count: `aws kinesis update-shard-count --stream-name DroneDataStream --scaling-type UNIFORM_SCALING --target-shard-count 2`
   - Adjust Lambda batch size in Terraform `aws_lambda_event_source_mapping`.
