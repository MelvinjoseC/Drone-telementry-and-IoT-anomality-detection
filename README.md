# 🌐 Autonomous Drone Fleet Telemetry & Multi-Tier IoT Anomaly Detection Platform

[![CI/CD & DevSecOps](https://github.com/MelvinjoseC/Drone-telementry-and-IoT-anomality-detection/actions/workflows/ci.yml/badge.svg)](https://github.com/MelvinjoseC/Drone-telementry-and-IoT-anomality-detection/actions/workflows/ci.yml)
[![Python: 3.10 | 3.11 | 3.12](https://img.shields.io/badge/Python-3.10%20%7C%203.11%20%7C%203.12-3776AB.svg?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.110+-009688.svg?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Streamlit](https://img.shields.io/badge/Streamlit-1.32+-FF4B4B.svg?logo=streamlit&logoColor=white)](https://streamlit.io/)
[![Docker](https://img.shields.io/badge/Docker-Ready-2496ED.svg?logo=docker&logoColor=white)](https://www.docker.com/)
[![Terraform: AWS](https://img.shields.io/badge/Terraform-IaC%20AWS-7B42BC.svg?logo=terraform&logoColor=white)](https://www.terraform.io/)
[![Security: Bandit](https://img.shields.io/badge/Security-Bandit%20SAST-black.svg)](https://github.com/PyCQA/bandit)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

An enterprise-grade, event-driven streaming and telemetry analytics platform for **Autonomous Drone Fleets** and **Industrial IoT Sensors**. Features 6-Degrees-of-Freedom (6-DoF) flight simulation, multi-tier real-time statistical anomaly detection, interactive Streamlit Mission Control, high-throughput FastAPI/WebSocket gateways, and production-hardened Infrastructure-as-Code (IaC).

---

## 🏛️ System Architecture

```mermaid
graph TD
    subgraph Edge & Flight Dynamics Layer
        D1[🚁 Drone 6-DoF Physics Simulator<br/>Pitch / Roll / Yaw / 4-Motors / LiPo Sag] -->|mTLS MQTT 8883| IOT[🌐 AWS IoT Core]
        S1[🌡️ IoT Environmental Sensors<br/>Temp / Humidity / Barometric Pressure] -->|mTLS MQTT 8883| IOT
    end

    subgraph Streaming Telemetry Pipeline
        IOT -->|Topic: 'drones/telemetry'| R1[⚙️ IoT Topic Rule]
        R1 --> KIN[🌪️ Amazon Kinesis Data Stream]
        KIN --> L1[⚡ Drone Telemetry Lambda]
        L1 --> GEOFENCE[🛡️ Spatial-Temporal Safety Engine<br/>Geofencing & Freefall Detection]
        GEOFENCE --> S3[🪣 Amazon S3 Partitioned Data Lake<br/>telemetry/YYYY/MM/DD/HH/]
        L1 -.->|Dead Letter Queue| DLQ1[📬 SQS Drone DLQ]
    end

    subgraph IoT Anomaly Intelligence Pipeline
        IOT -->|Topic: 'sensors/environment'| R2[⚙️ IoT Topic Rule]
        R2 --> L2[⚡ Sensor Anomaly Lambda]
        L2 --> ENGINE[🧠 Multi-Tier Anomaly Engine<br/>1. Static Bounds | 2. Z-Score<br/>3. Surge dx/dt | 4. EWMA Drift]
        ENGINE --> DDB[(📦 DynamoDB Table<br/>Point-In-Time Recovery + KMS)]
        ENGINE -->|Critical Alerts| SNS[📣 Amazon SNS Topic]
        SNS --> NOTIFY[📧 Email / SMS Push Alerts]
        R2 -.->|Error Action| DLQ2[📬 SQS Sensor DLQ]
    end

    subgraph Microservices & Mission Control
        S3 & DDB --> API[🚀 FastAPI Telemetry Gateway<br/>REST APIs & WebSocket Broadcast]
        API --> DASH[🖥️ Streamlit Mission Control 2.0<br/>Live Map / Gauges / Fault Injections]
    end
```

---

## 🚀 Key Features

### 1. 🚁 6-DoF Autonomous Drone Physics Engine
- **Flight Dynamics**: Simulates 6-Degrees-of-Freedom kinematics (Position, Ground Speed, Climb Rate, Pitch, Roll, Yaw rate).
- **Quadcopter Motor Distribution**: Dynamic thrust calculation distributing RPMs across 4 brushless motors (0 – 8,000 RPM).
- **Battery Chemical Model**: Simulates 4S LiPo discharge voltage curves (16.8V $\rightarrow$ 13.2V) and thermal dissipation under throttle load.
- **Dynamic Fault Injection**: On-demand simulation of **GPS spoofing/jumps**, **rotor stalls**, **battery thermal runaways**, and **geofence breaches**.

### 2. 🛡️ Spatial-Temporal Flight Safety & Anomaly Engine
- **Geofencing**: Haversine distance tracking enforcing lateral perimeters and FAA Part 107 legal airspace altitude ceilings.
- **Kinematic Anomaly Detection**: Instant identification of freefall descent ($v_z < -8.0\text{ m/s}$), excessive attitude tilt ($> 45^\circ$), and GPS teleportation glitches.

### 3. 🧠 Multi-Tier IoT Environmental Anomaly Engine
- **Tier 1: Static Thresholds**: Evaluates operational warning and critical limits for Temperature, Humidity, and Pressure.
- **Tier 2: Rolling Z-Score Filter**: Evaluates statistical outliers ($Z = \frac{|x - \mu|}{\sigma} \ge 3.0\sigma$) over sliding observation windows.
- **Tier 3: Rate-of-Change Surge Detector**: Evaluates first derivatives ($\frac{\Delta x}{\Delta t}$) to flag sudden physical spikes.
- **Tier 4: EWMA Baseline Drift Tracker**: Monitors subtle long-term sensor degradation and calibration drift.

### 4. 🖥️ Interactive Streamlit Mission Control UI
- **Live Drone Fleet Map**: Real-time GPS tracking with waypoint navigation trails, altitude heatmaps, and geofence overlays.
- **Flight Instruments**: Real-time Attitude Gauges, Ground Speed dials, Altitude profiles, and 4-motor RPM distribution bars.
- **Multi-Sensor Charts**: Interactive Plotly time-series with highlighted safe operating bands.
- **Live Anomaly Incident Feed**: Real-time event feed with severity tagging (INFO, WARNING, CRITICAL).

### 5. 🚀 High-Throughput FastAPI & WebSocket Gateway
- Direct JSON (`POST /api/v1/telemetry/drone`, `/api/v1/telemetry/sensor`) and compact binary (`POST /api/v1/telemetry/binary`) ingestion endpoints.
- Integrated **W3C TraceContext** (`traceparent` / `X-Trace-Id`), **Token Bucket** rate limiting (`429 Retry-After`), **Circuit Breaker** fault isolation, and optional **Zero-Trust HMAC** device verification (`ENABLE_HMAC_AUTH=true`).
- Live swarm airspace endpoints (`/api/v1/swarm/status`, `/api/v1/swarm/alerts`), LTTB downsampled history (`?downsample=N`), and statistical `/summary` rollups.
- Real-time WebSocket broadcasting (`/ws/telemetry`) streaming live updates to connected mission control dashboards.
- Prometheus metrics endpoint (`/metrics`) and `/healthz` uptime probes.
- Auto-generated interactive OpenAPI Swagger documentation at `/docs`.


### 7. 🤖 v2.5.0 Advanced Aerospace & Distributed Systems Upgrades
- **Extended Kalman Filter (EKF) Sensor Fusion**: 9-State filter fusing IMU acceleration and gyro rates with GPS/barometer measurements; provides dead reckoning during GPS blackouts and rejects spoofing spikes using innovation residual gating.
- **Unsupervised Isolation Forest (AI Engine)**: Multivariate recursive hyperplane partitioning detecting subtle correlated multi-sensor equipment degradations with zero labeled training data.
- **3D Polyhedral Geofencing**: Arbitrary 2D polygon boundary containment using Ray-Casting algorithm + vertical corridor floors/ceilings and No-Fly Zone (NFZ) intrusion alarms.
- **Thevenin Battery Model & Thermal Runaway Preemption**: LiPo 4S electrochemical equivalent circuit tracking internal resistance $R_0$, terminal voltage under load, and Arrhenius chemical thermal runaway predictions.
- **Multi-Agent Swarm Radar**: Computes pairwise 3D Euclidean distances, closing rates, Time-to-Closest-Point-of-Approach (TCPA), and generates automated collision de-confliction vector advisories.
- **Zero-Trust HMAC Request Signing**: HMAC-SHA256 device authentication with sliding window freshness and anti-replay nonce deduplication cache.
- **Distributed Resilience Patterns**: Circuit Breaker state machine (Closed, Open, Half-Open) and Token Bucket rate limiter mitigating cascading downstream failures and DDoS storms.
- **Protocol Buffers & Binary Serialization**: Compact IEEE 754 bit-packed binary codec (`telemetry_proto`) reducing network payload by >80% with microsecond serialization latency.
- **OpenTelemetry Distributed Tracing**: W3C TraceContext (`traceparent`) context propagation across gateways and message queues with structured JSON audit logging.
- **Cloud-Native Kubernetes & Helm**: Production deployment manifests, HPA autoscaling (2-10 replicas), PodDisruptionBudget, and Helm v3 chart.
- **Edge Deployment Profile**: `docker-compose.edge.yml` with offline store-and-forward telemetry buffering for field gateways (Raspberry Pi / Jetson).

### 6. 🏗️ Production-Hardened Infrastructure as Code (Terraform)
- **Security & Encryption**: AWS KMS Customer Managed Keys (CMK) with automated key rotation encrypting S3, DynamoDB, SNS, and SQS.
- **Reliability & Resilience**: SQS Dead Letter Queues (DLQs) for failed Kinesis batches and unhandled IoT events.
- **Data Lifecycle**: S3 Lifecycle rules archiving telemetry to Glacier after 90 days.
- **Observability**: CloudWatch Alarms for stream iterator lag, Lambda errors, and active AWS X-Ray distributed tracing.

---

## 📁 Repository Structure

```text
├── .github/
│   └── workflows/
│       └── ci.yml                     # Multi-OS DevSecOps pipeline (Lint, SAST, Tests)
├── dashboard/                         # Real-Time Streamlit Mission Control
│   ├── app.py                         # Mission control UI application
│   ├── Dockerfile                     # Container definition
│   └── requirements.txt
├── docker/
│   └── mosquitto/
│       └── mosquitto.conf             # Local Eclipse Mosquitto broker configuration
├── projects/
│   ├── drone-telemetry-pipeline/      # Drone streaming pipeline
│   │   ├── device-simulator/          # 6-DoF Physics simulator & publisher
│   │   ├── engine/                    # Spatial-temporal flight anomaly engine
│   │   ├── lambda/                    # Kinesis stream processor Lambda
│   │   ├── infrastructure/            # Terraform IaC & deployment guides
│   │   └── docs/                      # Architecture & sequence diagrams
│   └── iot-anomaly-detection/         # Environmental anomaly pipeline
│       ├── device-simulator/          # Sensor simulator & mTLS publisher
│       ├── engine/                    # Multi-tier statistical anomaly engine
│       ├── lambda/                    # IoT Rule anomaly trigger Lambda
│       ├── infrastructure/            # Terraform IaC & deployment guides
│       └── docs/                      # Architecture & detection methodology
├── services/
│   └── api_gateway/                   # FastAPI REST & WebSocket microservice
│       ├── main.py                    # App entrypoint & WebSocket broadcaster
│       ├── models.py                  # Pydantic v2 schemas
│       ├── Dockerfile
│       └── requirements.txt
├── tests/                             # Comprehensive test suites
│   ├── unit/                          # Unit tests (Physics, Engines, Logic)
│   └── integration/                   # Integration tests (FastAPI, E2E Streams)
├── tools/
│   └── iot_cli.py                     # Operator CLI for missions, faults, & telemetry
├── docker-compose.yml                 # Local multi-service testbed
├── Makefile                           # Developer task automation
├── pyproject.toml                     # Black, Isort, Mypy, Pytest configurations
└── README.md
```

---

## ⚡ Quick Start & Local Execution

### Option 1: Run Full Local Stack via Docker Compose
Run the entire microservices stack (Mosquitto MQTT broker, FastAPI Gateway, Streamlit Mission Control, and Simulators) locally with a single command:

```bash
# Clone the repository
git clone https://github.com/MelvinjoseC/Drone-telementry-and-IoT-anomality-detection.git
cd Drone-telementry-and-IoT-anomality-detection

# Launch all services
docker compose up --build
```

Access the interfaces:
- **Streamlit Mission Control UI**: [http://localhost:8501](http://localhost:8501)
- **FastAPI Gateway Swagger Docs**: [http://localhost:8000/docs](http://localhost:8000/docs)
- **Prometheus Gateway Metrics**: [http://localhost:8000/metrics](http://localhost:8000/metrics)
- **Eclipse Mosquitto Broker**: `localhost:1883`

---

### Option 2: Run Operator CLI Tools
Simulate flight missions or stream sensor telemetry directly from your terminal:

```bash
# Simulate a 6-DoF drone flight mission
python tools/iot_cli.py drone-fly --steps 20 --speed 45

# Simulate a flight with an injected Rotor Stall fault
python tools/iot_cli.py drone-fly --steps 20 --fault rotor_stall

# Stream environmental sensor telemetry with live anomaly alarms
python tools/iot_cli.py sensor-stream --count 20 --inject-anomalies

# Benchmark TelemetryBinaryCodec vs JSON throughput and payload reduction
python tools/iot_cli.py proto-bench --iterations 1000
```

---

## 🧪 Testing & Quality Assurance

Run the automated test suites, code formatting checks, static type analysis, and SAST security scans:

```bash
# Run all unit and integration tests with coverage
make test
# OR: python -m pytest tests/ -v --cov=projects --cov=services --cov=tools

# Run code style and type checkers
make lint
# OR: black --check . && isort --check-only . && flake8 . && mypy projects/ services/ tools/

# Run Bandit SAST Security Vulnerability Scan
make security-scan
# OR: bandit -r projects/ services/ tools/ -ll
```

---

## ☁️ Deploying to AWS via Terraform

Each pipeline includes turnkey Terraform configurations to provision all AWS resources:

```bash
# 1. Deploy Drone Telemetry Streaming Pipeline
cd projects/drone-telemetry-pipeline/infrastructure/terraform
terraform init
terraform plan
terraform apply

# 2. Deploy IoT Environmental Anomaly Pipeline
cd ../../../iot-anomaly-detection/infrastructure/terraform
terraform init
terraform plan
terraform apply
```

---

## 👤 Author

**Melvin Chacko Jose**
- **Email**: melvinjose025@gmail.com
- **GitHub**: [@MelvinjoseC](https://github.com/MelvinjoseC)

---

## 📄 License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.
