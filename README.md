# 🌐 AWS IoT Projects Collection

[![CI Data Pipeline](https://github.com/MelvinjoseC/Drone-telementry-and-IoT-anomality-detection/actions/workflows/ci.yml/badge.svg)](https://github.com/MelvinjoseC/Drone-telementry-and-IoT-anomality-detection/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

Welcome to the **AWS IoT Projects Collection**! This repository serves as a production-grade portfolio of real-world Internet of Things (IoT) cloud architectures. It demonstrates how to securely ingest, stream, process, store, and alert on real-time telemetry and sensor data from edge devices (like Raspberry Pi, drones, or ESP32) using Amazon Web Services (AWS) and modern DevOps practices.

---

## 🚀 Projects Included

This repository contains two complete end-to-end IoT cloud pipelines:

### 1. 🚨 [IoT Anomaly Detection System](./projects/iot-anomaly-detection)
An intelligent environmental monitoring system that processes incoming sensor telemetry and triggers instant alerts when values exceed safe thresholds.

*   **Data Source:** Environmental sensors (Temperature, Humidity, Pressure).
*   **Architecture:** AWS IoT Core → AWS Lambda → DynamoDB & SNS.
*   **Key Feature:** Real-time anomaly detection with automated Email/SMS alerting.
*   **Terraform IaC:** [`projects/iot-anomaly-detection/infrastructure/terraform/`](./projects/iot-anomaly-detection/infrastructure/terraform/)

### 2. 🚁 [Drone Telemetry Data Pipeline](./projects/drone-telemetry-pipeline)
A high-throughput telemetry ingestion pipeline built to buffer and process streaming data from a drone flight simulation.

*   **Data Source:** Flight telemetry (GPS, Altitude, Speed, Battery, Flight Mode).
*   **Architecture:** AWS IoT Core → Kinesis Data Streams → AWS Lambda → Amazon S3.
*   **Key Feature:** High-speed streaming data ingestion, S3 partitioning, and visualization-ready storage.
*   **Terraform IaC:** [`projects/drone-telemetry-pipeline/infrastructure/terraform/`](./projects/drone-telemetry-pipeline/infrastructure/terraform/)

---

## 🛠️ DevOps & Software Engineering Standards

This project has been updated with modern DevOps standards:
*   **Infrastructure as Code (IaC):** Complete Terraform configurations to provision all AWS resources automatically.
*   **Containerization:** Multi-platform Dockerfiles for simulators and a root `docker-compose.yml` for unified local testing.
*   **CI/CD Pipeline:** GitHub Actions workflow (`ci.yml`) performing automated code formatting, linting, type-checking, and unit tests.
*   **Quality Assurance:** Code formatting via `black` and `isort`, linting via `flake8`, type-checking via `mypy`, and unit testing with mocked AWS integrations using `unittest` and `unittest.mock`.
*   **Robust Simulators:** Upgraded with structured logging, configuration via environment variables, type safety, and exponential backoff MQTT reconnection logic.

---

## 📁 Repository Structure

```text
iot-projects/
├── .github/workflows/
│   └── ci.yml                     # GitHub Actions CI pipeline
├── projects/
│   ├── iot-anomaly-detection/     # Anomaly detection pipeline
│   │   ├── device-simulator/      # Publisher simulator (Docker, config, tests)
│   │   ├── lambda/                # Alert & processing logic (lambda, tests)
│   │   └── infrastructure/        # Manual setup and Terraform IaC
│   │
│   └── drone-telemetry-pipeline/  # Drone telemetry pipeline
│       ├── device-simulator/      # Drone simulator (Docker, config, tests)
│       ├── lambda/                # Processing logic (lambda, tests)
│       └── infrastructure/        # Manual setup and Terraform IaC
├── docker-compose.yml             # Local multi-simulator runner
├── pyproject.toml                 # Quality tool configurations (black, isort, mypy)
└── .flake8                        # Linter configurations
```

---

## 🚀 Quick Start & Local Execution

### 1. Run Simulators via Docker Compose

Both publishers can be built and run concurrently using Docker.

```bash
# Clone the repository
git clone https://github.com/MelvinjoseC/Drone-telementry-and-IoT-anomality-detection.git
cd Drone-telementry-and-IoT-anomality-detection

# Provide AWS certificates inside:
# - projects/iot-anomaly-detection/device-simulator/certs/
# - projects/drone-telemetry-pipeline/device-simulator/certs/

# Run the publishers
docker compose up --build
```

### 2. Run Local Quality Assurance Checks

You can run local unit tests, formatters, and type checkers using python:

```bash
# Install development dependencies
pip install black flake8 isort mypy pytest paho-mqtt boto3 python-dotenv

# Run all unit tests
python -m unittest discover -s projects -p "test_*.py"

# Run styling/formatting checks
black --check .
isort --check-only .
flake8 .
mypy projects/
```

### 3. Provisioning AWS Resources with Terraform

Navigate to the terraform directory of the desired project:

```bash
cd projects/iot-anomaly-detection/infrastructure/terraform/
# or cd projects/drone-telemetry-pipeline/infrastructure/terraform/

# Initialize and validate
terraform init
terraform validate

# Review the execution plan
terraform plan

# Apply changes to deploy
terraform apply
```

---

## 👤 Author

**Melvin Chacko Jose**
*   **Email:** melvinjose025@gmail.com
*   **GitHub:** [github.com/MelvinjoseC](https://github.com/MelvinjoseC)

---

## 📄 License
This repository is licensed under the MIT License - see the LICENSE file for details.
