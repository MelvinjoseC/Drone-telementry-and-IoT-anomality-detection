# Stage 1: Build & dependency caching
FROM python:3.11-slim AS builder

WORKDIR /app
COPY projects/drone-telemetry-pipeline/device-simulator/requirements.txt .
RUN pip install --no-cache-dir --user -r requirements.txt

# Stage 2: Minimal runtime image
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH=/home/appuser/.local/bin:$PATH \
    CERT_DIR=/app/certs

WORKDIR /app

# Create non-root user
RUN groupadd -r appuser && useradd -r -g appuser -m appuser

# Copy installed packages from builder
COPY --from=builder /root/.local /home/appuser/.local

# Copy application files
COPY projects/drone-telemetry-pipeline/device-simulator/ ./
COPY telemetry_proto/ ./telemetry_proto/
RUN mkdir -p /app/certs /var/spool/telemetry && chown -R appuser:appuser /app /home/appuser /var/spool/telemetry

USER appuser

HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
    CMD python -c "import paho.mqtt.client; print('MQTT library functional')" || exit 1

CMD ["python", "drone_publisher.py"]
