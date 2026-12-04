# Stage 1: Build React/Vite Dashboard
FROM node:20-slim AS frontend-builder
WORKDIR /build/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Stage 2: Single-Container Production Runtime (FastAPI + Dual Chromium :9222/:9223 + noVNC + Cloud Scheduler)
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    DEBIAN_FRONTEND=noninteractive \
    TZ=Asia/Manila \
    DISPLAY=:99 \
    ENABLE_VNC_PROXY=1 \
    PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1

# System packages: Chromium + Xvfb + fluxbox + x11vnc + noVNC + timezone + fonts (EN + CJK for Chinese forwarders)
RUN apt-get update && apt-get install -y --no-install-recommends \
    chromium \
    xvfb \
    fluxbox \
    x11vnc \
    novnc \
    websockify \
    tzdata \
    ca-certificates \
    curl \
    fonts-liberation \
    fonts-noto-cjk \
    libnss3 \
    libatk-bridge2.0-0 \
    libdrm2 \
    libxkbcommon0 \
    libgbm1 \
    libasound2 \
    && ln -snf /usr/share/zoneinfo/$TZ /etc/localtime && echo $TZ > /etc/timezone \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python dependencies
COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip install --no-cache-dir -r /app/backend/requirements.txt

# Copy backend, automation scripts, Hermes skills/prompts, docs (Learned Playbook), and built frontend
COPY backend/ /app/backend/
COPY scripts/ /app/scripts/
COPY hermes-profiles/ /app/hermes-profiles/
COPY docs/ /app/docs/
COPY --from=frontend-builder /build/frontend/dist /app/frontend/dist
COPY docker/entrypoint.sh /app/docker/entrypoint.sh

# Normalize line endings (Windows CRLF -> Unix LF) and make entrypoint executable
RUN sed -i 's/\r$//' /app/docker/entrypoint.sh && chmod +x /app/docker/entrypoint.sh

EXPOSE 8000

ENTRYPOINT ["/app/docker/entrypoint.sh"]
