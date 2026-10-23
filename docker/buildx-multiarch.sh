#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────────────────────
# buildx-multiarch.sh
# Multi-Architecture Docker Buildx Cross-Compilation Script
# Targets: linux/amd64 (Cloud/x86_64 servers) and linux/arm64 (Edge/Raspberry Pi)
# ─────────────────────────────────────────────────────────────────────────────

set -euo pipefail

IMAGE_PREFIX=${IMAGE_PREFIX:-"melvinjosec"}
TAG=${TAG:-"v2.5.0"}

echo "[*] Creating multi-arch buildx instance..."
docker buildx create --use --name drone-multiarch-builder || docker buildx use drone-multiarch-builder
docker buildx inspect --bootstrap

echo "[*] Building and pushing API Gateway multi-arch image..."
docker buildx build \
  --platform linux/amd64,linux/arm64 \
  -t "${IMAGE_PREFIX}/drone-telemetry-gateway:${TAG}" \
  -t "${IMAGE_PREFIX}/drone-telemetry-gateway:latest" \
  -f services/api_gateway/Dockerfile \
  .

echo "[*] Building and pushing Mission Dashboard multi-arch image..."
docker buildx build \
  --platform linux/amd64,linux/arm64 \
  -t "${IMAGE_PREFIX}/drone-dashboard:${TAG}" \
  -t "${IMAGE_PREFIX}/drone-dashboard:latest" \
  -f dashboard/Dockerfile \
  .

echo "[+] Multi-arch container images successfully compiled for linux/amd64 and linux/arm64."
