#!/usr/bin/env bash
set -euo pipefail

export DISPLAY="${DISPLAY:-:99}"
export PORT="${PORT:-8000}"
export FREIGHT_API_BASE="http://127.0.0.1:${PORT}"
export ENABLE_VNC_PROXY="${ENABLE_VNC_PROXY:-1}"
export NO_PROXY="127.0.0.1,localhost"

# 1. Wire Railway Persistent Volume (/data) so SQLite DB, logs, and Chrome login cookies survive redeploys
if [ -d "/data" ]; then
  mkdir -p /data/app_data /data/chrome_fb /data/chrome_alibaba /data/app_data/attachments
  rm -rf /app/data
  ln -s /data/app_data /app/data
  # Persist Learned Playbook.md on /data volume so live AI rules & approvals survive redeploys!
  if [ ! -f "/data/app_data/Learned Playbook.md" ] && [ -f "/app/docs/Learned Playbook.md" ]; then
    cp "/app/docs/Learned Playbook.md" "/data/app_data/Learned Playbook.md"
  fi
  if [ -f "/data/app_data/Learned Playbook.md" ]; then
    rm -f "/app/docs/Learned Playbook.md"
    ln -s "/data/app_data/Learned Playbook.md" "/app/docs/Learned Playbook.md"
  fi
  FB_PROFILE="/data/chrome_fb"
  ALI_PROFILE="/data/chrome_alibaba"
else
  mkdir -p /app/data /app/data/attachments /tmp/chrome_fb /tmp/chrome_alibaba
  FB_PROFILE="/tmp/chrome_fb"
  ALI_PROFILE="/tmp/chrome_alibaba"
fi

# Clean stale Chromium Singleton locks after container restart
rm -f "${FB_PROFILE}/SingletonLock" "${FB_PROFILE}/SingletonCookie" "${FB_PROFILE}/SingletonSocket" || true
rm -f "${ALI_PROFILE}/SingletonLock" "${ALI_PROFILE}/SingletonCookie" "${ALI_PROFILE}/SingletonSocket" || true
rm -f /app/data/fb_browser.lock /app/data/alibaba_browser.lock || true

# 2. Virtual X11 Display + Window Manager + noVNC (accessible via https://<railway-domain>/vnc/)
Xvfb "${DISPLAY}" -screen 0 1280x800x24 -ac +extension GLX +render -noreset >/tmp/xvfb.log 2>&1 &
sleep 1
fluxbox >/tmp/fluxbox.log 2>&1 &
x11vnc -display "${DISPLAY}" -rfbport 5900 -shared -forever -nopw -quiet >/tmp/x11vnc.log 2>&1 &
websockify --web=/usr/share/novnc/ 127.0.0.1:6080 127.0.0.1:5900 >/tmp/novnc.log 2>&1 &

# 3. Auto-restarting Dual Chromium Browsers (:9222 Facebook & :9223 Alibaba) with optional PH Residential Proxy
CHROME_BIN="$(command -v chromium || command -v chromium-browser || command -v google-chrome)"

launch_browser_loop() {
  local name="$1"
  local port="$2"
  local profile="$3"
  local start_url="$4"
  local proxy_url="$5"

  while true; do
    echo "[ENTRYPOINT] Starting ${name} Chromium on CDP :${port} (profile=${profile})..."
    local args=(
      "--remote-debugging-port=${port}"
      "--remote-debugging-address=127.0.0.1"
      "--user-data-dir=${profile}"
      "--no-sandbox"
      "--disable-dev-shm-usage"
      "--disable-gpu"
      "--disable-blink-features=AutomationControlled"
      "--window-size=1280,800"
      "--no-first-run"
      "--no-default-browser-check"
    )
    if [ -n "${proxy_url}" ]; then
      args+=("--proxy-server=${proxy_url}")
    fi
    "${CHROME_BIN}" "${args[@]}" "${start_url}" >>"/tmp/chrome_${name}.log" 2>&1 || true
    echo "[ENTRYPOINT] ${name} Chromium exited — restarting in 5s..."
    sleep 5
  done
}

FB_PROXY="${FB_PROXY_URL:-${PROXY_URL:-}}"
ALI_PROXY="${ALIBABA_PROXY_URL:-${PROXY_URL:-}}"

launch_browser_loop "fb" "9222" "${FB_PROFILE}" "https://www.facebook.com/" "${FB_PROXY}" &
sleep 2
launch_browser_loop "alibaba" "9223" "${ALI_PROFILE}" "https://message.alibaba.com/" "${ALI_PROXY}" &

# 4. Start Cloud Autopilot Scheduler + Telegram Poller in background
python /app/scripts/cloud_scheduler.py &

# 5. Run FastAPI + Dashboard + noVNC proxy in foreground on Railway's $PORT
echo "[ENTRYPOINT] Launching FreightAgent PH Dashboard on 0.0.0.0:${PORT} ..."
cd /app/backend
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT}"
