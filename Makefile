# ─────────────────────────────────────────────────────────────────────────────
# Drone Telemetry & IoT Anomaly Detection Platform - Developer Automation
# ─────────────────────────────────────────────────────────────────────────────

.PHONY: help setup test test-unit test-integration lint format security-scan run-local benchmark swarm security-audit edge clean

help:
	@echo "Available commands:"
	@echo "  make setup            Install all runtime and development dependencies"
	@echo "  make test             Run full test suite (Unit & Integration)"
	@echo "  make benchmark        Execute asynchronous ingestion throughput SLA benchmarks"
	@echo "  make swarm            Simulate coordinated multi-drone swarm mission"
	@echo "  make security-audit   Run Zero-Trust HMAC anti-replay cryptographic audit"
	@echo "  make lint             Run Flake8, Black check, and Mypy"
	@echo "  make format           Automatically format code using Black and Isort"
	@echo "  make security-scan    Run Bandit SAST vulnerability scan"
	@echo "  make run-local        Start local testbed (Mosquitto, Gateway, Dashboard)"
	@echo "  make run-dashboard    Launch local Streamlit Mission Control UI"
	@echo "  make run-gateway      Launch local FastAPI Ingestion Gateway"
	@echo "  make edge             Launch ARM64/Edge store-and-forward deployment profile"
	@echo "  make cli-drone        Run CLI simulated drone flight mission"
	@echo "  make cli-sensor       Run CLI environmental sensor stream"

setup:
	pip install --upgrade pip
	pip install -r services/api_gateway/requirements.txt
	pip install -r dashboard/requirements.txt
	pip install black isort flake8 mypy bandit pytest pytest-cov httpx

test:
	python -m pytest --import-mode=importlib -v --cov=projects --cov=services --cov=telemetry_proto --cov-report=term-missing

benchmark:
	python -m pytest tests/unit/test_benchmarks.py -v

swarm:
	python tools/iot_cli.py swarm-simulate --count 4 --steps 15

security-audit:
	python tools/iot_cli.py security-audit

lint:
	black --check .
	isort --check-only .
	flake8 . --count --max-line-length=120 --statistics
	mypy services/ tools/ telemetry_proto/ --ignore-missing-imports
	mypy projects/drone-telemetry-pipeline/ --ignore-missing-imports --explicit-package-bases
	mypy projects/iot-anomaly-detection/ --ignore-missing-imports --explicit-package-bases

format:
	black .
	isort .

security-scan:
	bandit -r projects/ services/ tools/ telemetry_proto/ -ll

run-local:
	docker compose up --build

edge:
	docker compose -f docker-compose.edge.yml up --build

run-dashboard:
	streamlit run dashboard/app.py

run-gateway:
	uvicorn services.api_gateway.main:app --host 0.0.0.0 --port 8000 --reload

cli-drone:
	python tools/iot_cli.py drone-fly --steps 20 --speed 50

cli-sensor:
	python tools/iot_cli.py sensor-stream --count 20 --inject-anomalies

clean:
	find . -type d -name "__pycache__" -exec rm -rf {} +
	find . -type f -name "*.pyc" -delete
	rm -rf .pytest_cache .mypy_cache .coverage htmlcov
