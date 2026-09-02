# ─────────────────────────────────────────────────────────────────────────────
# Drone Telemetry & IoT Anomaly Detection Platform - Developer Automation
# ─────────────────────────────────────────────────────────────────────────────

.PHONY: help setup test test-unit test-integration lint format security-scan run-local clean

help:
	@echo "Available commands:"
	@echo "  make setup            Install all runtime and development dependencies"
	@echo "  make test             Run full test suite (Unit & Integration)"
	@echo "  make test-unit        Run unit tests with code coverage"
	@echo "  make test-integration Run FastAPI & pipeline integration tests"
	@echo "  make lint             Run Flake8, Black check, and Mypy"
	@echo "  make format           Automatically format code using Black and Isort"
	@echo "  make security-scan    Run Bandit SAST vulnerability scan"
	@echo "  make run-local        Start local testbed (Mosquitto, Gateway, Dashboard)"
	@echo "  make run-dashboard    Launch local Streamlit Mission Control UI"
	@echo "  make run-gateway      Launch local FastAPI Ingestion Gateway"
	@echo "  make cli-drone        Run CLI simulated drone flight mission"
	@echo "  make cli-sensor       Run CLI environmental sensor stream"

setup:
	pip install --upgrade pip
	pip install -r services/api_gateway/requirements.txt
	pip install -r dashboard/requirements.txt
	pip install black isort flake8 mypy bandit pytest pytest-cov httpx

test:
	python -m pytest tests/ -v --cov=projects --cov=services --cov=tools --cov-report=term-missing

test-unit:
	python -m unittest discover -s tests/unit -p "test_*.py"

test-integration:
	python -m unittest discover -s tests/integration -p "test_*.py"

lint:
	black --check .
	isort --check-only .
	flake8 . --count --max-line-length=120 --statistics
	mypy projects/ services/ tools/

format:
	black .
	isort .

security-scan:
	bandit -r projects/ services/ tools/ -ll

run-local:
	docker compose up --build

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
