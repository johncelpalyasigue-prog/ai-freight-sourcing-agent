---
title: Railway Single-Container Cloud Deployment Guide
date: 2026-12-04
tags:
  - freight-agent
  - railway
  - docker
  - deployment
status: active
---

# Railway Single-Container Cloud Deployment Guide

> Related notes: [[How It Works]] | [[Session Log & Changelog - 2026-12-04]] | [[Setup & Configuration]]

Runs **everything inside ONE Railway Service** (`Dockerfile` + `railway.json`):
- **FastAPI Backend + React Dashboard** (on Railway's public `$PORT`)
- **Dual Persistent Chromium Browsers** (`:9222` Facebook & `:9223` Alibaba) inside Xvfb
- **Built-in Web Screen (`noVNC`)** at `https://<your-railway-domain>/vnc/` so you can log in once to Facebook & Alibaba (or solve any CAPTCHA/2FA) straight from your browser or phone
- **24/7 Cloud Autopilot Scheduler + Telegram Boss Bot** (`scripts/cloud_scheduler.py`, `Asia/Manila` time)
- **HTTP Basic Auth protection** (`DASHBOARD_PASSWORD`) covering both the Dashboard and `/vnc/`

---

## Step 1 — Push Repo to GitHub (Private Repo Recommended)

Make sure `.env` and `data/` are **not** committed (already excluded in `.dockerignore`).

## Step 2 — Create 1 Railway Service + 1 Persistent Volume

1. In [Railway](https://railway.com), click **New Project → Deploy from GitHub Repo** and select this repo.
   - Railway automatically detects `railway.json` and `Dockerfile`.
2. **Attach Persistent Volume (CRITICAL — preserves SQLite DB & FB/Alibaba logins across redeploys):**
   - Open your service → **Volumes → Add Volume**
   - Mount Path: **`/data`** (size `2 GB`–`5 GB` is plenty)
3. **Set Service Memory Limit:** Recommend at least **`4 GB RAM`** (2 Chromium browsers + FastAPI + Xvfb).

## Step 3 — Set Railway Environment Variables

Open your service → **Variables** and add:

| Variable | Value / Example | Required? |
|---|---|---|
| `TZ` | `Asia/Manila` | Yes |
| `LLM_API_KEY` | Your Qwen / DashScope API key | Yes |
| `LLM_BASE_URL` | `https://dashscope-intl.aliyuncs.com/compatible-mode/v1` | Yes |
| `LLM_MODEL` | `qwen3.8-flash` | Yes |
| `DASHBOARD_USER` | `admin` | Strongly recommended |
| `DASHBOARD_PASSWORD` | Strong password (protects Dashboard + `/vnc/`) | Strongly recommended |
| `TELEGRAM_BOT_TOKEN` | Your `@hc_freight_ph_bot` token | Yes (for Telegram alerts & bot) |
| `TELEGRAM_CHAT_ID` | Your Telegram chat ID (`7787491984`) | Yes |
| `TELEGRAM_ENABLED` | `true` | Yes |
| `PROXY_URL` | Sticky PH Residential Proxy (`http://user:pass@host:port` or `http://host:port`) | **Strongly recommended** (prevents FB/Alibaba datacenter IP checkpoints!) |
| `FB_PROXY_URL` | Optional FB-only proxy override | Optional |
| `ALIBABA_PROXY_URL` | Optional Alibaba-only proxy override | Optional |
| `CLOUD_TELEGRAM_POLLER` | `1` (set to `0` if local Hermes is still polling the same Telegram token!) | Important |

> [!warning] Never Run Two Telegram Pollers on the Same Bot Token!
> Before turning on `CLOUD_TELEGRAM_POLLER=1` on Railway, stop your local Windows Hermes Gateway (`hermes gateway uninstall` or stop `Hermes_Gateway` task), otherwise Telegram will throw a `409 Conflict` between local PC and Railway!

## Step 4 — Generate Domain & Log In Once via `/vnc/`

1. In Railway Service → **Settings → Networking → Generate Domain** (e.g. `freight-agent.up.railway.app`).
2. Open **`https://<your-railway-domain>/`** → sign in with `DASHBOARD_USER` / `DASHBOARD_PASSWORD`.
3. Open **`https://<your-railway-domain>/vnc/`** → you will see both Chromium windows inside the virtual desktop:
   - Log in **once** to **Facebook** (window `:9222`)
   - Log in **once** to **Alibaba** (window `:9223`)
4. Cookies are automatically stored in `/data/chrome_fb` and `/data/chrome_alibaba` on your Persistent Volume — you do **not** need to log in again after redeploys!

## Step 5 — Optional: Copy Your Existing Local Database (`freight_agent.db`)

If you want to keep all 60+ leads and quotes from your local PC:
- Either export/upload `data/freight_agent.db` into `/data/app_data/freight_agent.db` via Railway SSH (`railway ssh`), OR start fresh (all settings & campaign seed automatically on first boot).

## Built-In 24/7 Cloud Schedule (`Asia/Manila`)
- **FB Harvest:** `9:00 AM & 2:00 PM` (AI Search Strategist)
- **FB Auto-Chat:** `11:00 AM & 3:00 PM` (AI Lead Judge + warm-up cap `5→8→12/day`)
- **FB Watcher + Idle-Fill:** Every `5m` (`9 AM–8 PM`)
- **FB Organic Browse:** `10:15 AM, 1:15 PM & 4:15 PM`
- **Alibaba Harvest:** `9:33 AM & 2:33 PM` (AI Search Strategist)
- **Alibaba Auto-Chat:** `10:33 AM, 1:33 PM & 4:33 PM` (AI Lead Judge + warm-up `6→8→12/day`)
- **Alibaba Watcher + Idle-Fill:** Every `5m` (`9 AM–8 PM`, incl. 4h follow-ups & profile enrichment)
- **Daily 6:00 PM Report + Harness² Self-Training:** Sends Excel comparison to Telegram automatically!
