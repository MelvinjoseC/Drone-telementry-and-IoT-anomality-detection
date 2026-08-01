# ─────────────────────────────────────────────────
#  config.py — IoT Anomaly Detection Config
# ─────────────────────────────────────────────────

import os

# AWS IoT Core endpoint
AWS_IOT_ENDPOINT = os.getenv("AWS_IOT_ENDPOINT", "YOUR_ENDPOINT.iot.us-east-1.amazonaws.com")
AWS_REGION       = os.getenv("AWS_REGION", "us-east-1")

# MQTT
MQTT_TOPIC  = os.getenv("MQTT_TOPIC", "sensors/environment")
DEVICE_NAME = os.getenv("DEVICE_NAME", "RaspberryPi-Sensor-01")

# Certificates
CERT_DIR  = os.getenv("CERT_DIR", "./certs")
ROOT_CA   = os.getenv("ROOT_CA", f"{CERT_DIR}/AmazonRootCA1.pem")
CERT_FILE = os.getenv("CERT_FILE", f"{CERT_DIR}/device-certificate.pem.crt")
KEY_FILE  = os.getenv("KEY_FILE", f"{CERT_DIR}/private.pem.key")

# Publish interval (seconds)
SEND_INTERVAL = int(os.getenv("SEND_INTERVAL", "5"))

# Anomaly thresholds
TEMP_MIN  = float(os.getenv("TEMP_MIN", "10.0"))    # °C
TEMP_MAX  = float(os.getenv("TEMP_MAX", "40.0"))    # °C
HUMI_MIN  = float(os.getenv("HUMI_MIN", "15.0"))    # %
HUMI_MAX  = float(os.getenv("HUMI_MAX", "90.0"))    # %
PRESS_MIN = float(os.getenv("PRESS_MIN", "950.0"))   # hPa
PRESS_MAX = float(os.getenv("PRESS_MAX", "1080.0"))  # hPa

# AWS Resources
DYNAMODB_TABLE = os.getenv("DYNAMODB_TABLE", "SensorReadings")
SNS_TOPIC_ARN  = os.getenv("SNS_TOPIC_ARN", "arn:aws:sns:us-east-1:YOUR_ACCOUNT_ID:SensorAnomalyAlerts")

