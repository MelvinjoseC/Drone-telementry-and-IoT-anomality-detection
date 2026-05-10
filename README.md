# 🌐 AWS IoT Projects Collection

Welcome to the **AWS IoT Projects Collection**! This repository serves as a portfolio of real-world Internet of Things (IoT) cloud architectures. It demonstrates how to securely ingest, process, store, and act upon real-time telemetry and sensor data from edge devices (like Raspberry Pi, ESP32, or drones) using Amazon Web Services (AWS).

---

## 🚀 Projects Included

This repository contains two complete end-to-end IoT cloud pipelines:

### 1. 🚨 [IoT Anomaly Detection System](./projects/iot-anomaly-detection)
An intelligent monitoring system that analyzes live sensor data and triggers instant alerts when values exceed safe thresholds.

*   **Data Source:** Environmental sensors (Temperature, Humidity, Pressure).
*   **Architecture:** AWS IoT Core → AWS Lambda → DynamoDB & SNS.
*   **Key Feature:** Real-time anomaly detection with automated Email/SMS alerting.

### 2. 🚁 [Drone Telemetry Data Pipeline](./projects/drone-telemetry-pipeline)
A high-throughput data streaming pipeline designed to handle live drone flight telemetry for monitoring and visualization.

*   **Data Source:** Drone telemetry (GPS, Altitude, Speed, Battery, Flight Mode).
*   **Architecture:** AWS IoT Core → Kinesis Data Streams → AWS Lambda → Amazon S3.
*   **Key Feature:** Streaming data ingestion and storage for visualization via AWS QuickSight.

---

## 🛠️ Common Technologies & AWS Services

Both projects leverage industry-standard protocols and cloud services to ensure scalability, security, and low latency:

*   **Protocols:** MQTT (Message Queuing Telemetry Transport) over TLS.
*   **Edge/Simulation:** Python-based device simulators (can be adapted for Raspberry Pi or microcontrollers).
*   **Data Ingestion:** AWS IoT Core, Amazon Kinesis.
*   **Compute:** AWS Lambda (Serverless processing).
*   **Storage:** Amazon DynamoDB (NoSQL), Amazon S3 (Object Storage).
*   **Notifications & Monitoring:** Amazon SNS, Amazon CloudWatch.

---

## 📁 Repository Structure

```text
iot-projects/
│
└── projects/
    ├── iot-anomaly-detection/     # Anomaly detection & alerting pipeline
    │   ├── device-simulator/      # Python MQTT sensor simulator
    │   ├── lambda/                # Processing logic
    │   ├── infrastructure/        # AWS setup guides
    │   └── docs/                  # Architecture diagrams
    │
    └── drone-telemetry-pipeline/  # High-throughput data streaming pipeline
        ├── device-simulator/      # Python MQTT drone simulator
        ├── lambda/                # Stream processing logic
        ├── infrastructure/        # AWS setup guides
        └── docs/                  # Architecture diagrams
```

---

## 🚀 How to Use

Each project is self-contained with its own specific setup instructions, AWS infrastructure guide, and device simulators. 

To get started, navigate to the specific project folder and follow its `README.md`:
*   [Setup IoT Anomaly Detection](./projects/iot-anomaly-detection/README.md)
*   [Setup Drone Telemetry Pipeline](./projects/drone-telemetry-pipeline/README.md)

---

## 👤 Author

**Melvin Chacko Jose**
*   **Email:** melvinjose025@gmail.com

---

## 📄 License
This repository is licensed under the MIT License.
