---
title: Runbook - Continuous Automation
date: 2026-12-18
tags:
  - freight-agent
  - runbook
  - operations
  - automation
  - 24-7
  - scheduler
status: active
aliases:
  - How to Run 24/7
  - Continuous Automation Runbook
---

# Runbook — Continuous Automation (24/7)

Back to [[How It Works]] · Related: [[Setup & Configuration]] · [[Live Run Findings & Fix Plan - 2026-12-18]] · [[Alibaba Agent - How It Works]] · [[Parallel Scrape & Ready-to-Chat Pipeline Plan]] · [[Discovery & Outreach Workflow]]

> [!summary] TL;DR (Taglish)
> **Recommended ngayon (source, latest code):** i-double-click ang **`setup_and_run.bat`** (first run / bagong PC) o **`start_autopilot.bat`** (normal run), at **iwanang bukas/minimized ang window**. Ang **`dist\FreightAgentPH\FreightAgentPH.exe`** ang pinaka-madali para sa end-user, pero **i-rebuild muna (`build_exe.bat`)** kung may mga bagong code changes — ang current build ay 2026-12-17 17:42 pa. Para tuloy-tuloy kahit mag-restart ang PC: gawing **Task Scheduler → At log on** at **i-disable ang sleep**. Tandaan: ang health watchdog ay nagre-restart ng backend at Chromes, pero **hindi ang scheduler** — kaya kailangan ng Task Scheduler restart o wrapper para bumalik ito kapag nag-crash.

---

## 1. Pinaka-Madali — Portable EXE

> [!warning] I-rebuild muna kung may bagong code
> Ang current `dist\FreightAgentPH\FreightAgentPH.exe` ay naka-build noong **2026-12-17 17:42**, bago ang mga bagong changes (2Captcha, FB updates, atbp.). Para siguradong latest ang code, patakbuhin muna ang **`build_exe.bat`** bago gamitin ang EXE — o gamitin na lang ang source launcher sa §2.

1. I-double-click: `dist\FreightAgentPH\FreightAgentPH.exe`
2. Piliin sa menu (may 5-second auto-start):
   - **[1] Both** — Facebook + Alibaba (default)
   - **[2] Facebook Only**
   - **[3] Alibaba Only**
3. Iwanang bukas o minimized ang console window.

Ginagawa ng EXE:
- Launch ng `:9222` (FB), `:9223` (Alibaba Chat), at `:9224` (Alibaba Scraper) kung wala pa
- Embedded backend + dashboard sa `http://127.0.0.1:8000`
- Autopilot scheduler (`cloud_scheduler.py`) + Telegram poller sa parehong window

> [!warning] Huwag isara ang window
> Ang scheduler ay tumatakbo sa foreground ng window na iyon. Kapag isinara / na-Ctrl+C, **hihinto ang automation** (mananatili lang ang Chromes at backend kung hiwalay silang naka-launch).

---

## 2. Mula sa Source — Alin ang I-rurun?

| Gusto | I-run | Notes |
|---|---|---|
| **First run / bagong PC** | **`setup_and_run.bat`** | Gagawa ng `.env` kung wala, mag-i-install ng venv/frontend kung kailangan, lahat ng 3 Chrome, backend, scheduler. `start_autopilot.bat` ang tinatawag nito. |
| **Normal daily run** | **`start_autopilot.bat`** | Lahat ng 3 Chrome (`:9222`/`:9223`/`:9224`) + backend + scheduler. Walang setup/notepad flow. |
| **FB only** | `start_autopilot.bat fb` | `start_fb_only.bat` ay gumagana pero dumadaan sa `start_other_pc.bat` (see warning below). |
| **Alibaba only** | `start_autopilot.bat alibaba` | Kasama ang scraper `:9224`; `start_alibaba_only.bat` ay dumadaan sa `start_other_pc.bat`. |
| **Dashboard/API only** | `start.bat` | Walang Chrome at walang scheduler — hindi ito automation. |
| **Portable EXE** | `dist\FreightAgentPH\FreightAgentPH.exe` | Pinaka-angkop para sa end-user / 1-click. |

> [!danger] Huwag muna gamitin ang `start_other_pc.bat`
> Sa current state, **hindi nito ni-la-launch ang `launch_scraper_browser.bat` (`:9224`)** — `:9222` at `:9223` lang. Aasa ka sa health watchdog (hanggang 15 min) bago mag-umpisa ang scraper. May pre-existing uncommitted changes din ito, kaya i-coordinate bago i-edit.
> Dahil dito, ang `start_fb_only.bat` at `start_alibaba_only.bat` (na tumatawag sa `start_other_pc.bat`) ay may parehong isyu — gamitin ang `start_autopilot.bat fb|alibaba` muna.

---

## 3. Manual Equivalent (Kung Ayaw ng Launcher)

```bat
cd /d "C:\Users\Enduser\Desktop\AirFreight Agent"

REM 1) Backend + dashboard
start "FreightAgent PH Server" /D "%~dp0backend" cmd /k ".venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000"

REM 2) Dedicated Chromes
call launch_fb_browser.bat
call launch_alibaba_browser.bat
call launch_scraper_browser.bat

REM 3) Scheduler (keep this window open)
set NO_PROXY=127.0.0.1,localhost
set TZ=Asia/Manila
set CLOUD_TELEGRAM_POLLER=1
backend\.venv\Scripts\python.exe scripts\cloud_scheduler.py --channel both
```

`--channel` values: `both` (default), `fb`, `alibaba`.

---

## 4. Para Tuloy-Tuloy (24/7) — Windows Setup

### 4.1 Auto-start sa pagka-login

1. Buksan **Task Scheduler** → **Create Task** (hindi "Basic Task").
2. **General:** pangalan `FreightAgent PH Autopilot`; piliin **Run only when user is logged on** (kailangan ng interactive desktop para sa Chrome/CDP).
3. **Triggers:** **New → At log on** (piliin ang user).
4. **Actions:** **New → Start a program**
   - Program/script: `C:\Users\Enduser\Desktop\AirFreight Agent\dist\FreightAgentPH\FreightAgentPH.exe`
   - O kaya: `C:\Users\Enduser\Desktop\AirFreight Agent\setup_and_run.bat`
   - Start in: `C:\Users\Enduser\Desktop\AirFreight Agent`
   - Kung EXE: magdagdag ng argument na `--channel both` (o `--channel fb` / `--channel alibaba`) para hindi na mag-menu.
5. **Settings:**
   - ✅ **If the task fails, restart every:** `1 minute`, **Attempt restart up to:** `999` (o hanggang 3 beses kung ayaw ng aggressive retry)
   - ✅ **Stop the task if it runs longer than:** **disabled** (24/7 ito)
   - ❌ Huwag i-check ang "Stop on battery" kung laptop na laging naka-plug.

### 4.2 I-disable ang sleep/hibernate

- Settings → System → Power → **Screen and sleep** → **Sleep: Never** (naka-plug).
- O sa admin PowerShell: `powercfg /change standby-timeout-ac 0` at `powercfg /change hibernate-timeout-ac 0`.

### 4.3 Auto-restart ng scheduler

- Ang `health_watchdog.py` (every 15 min) ay nagre-restart ng **backend `:8000`** at **Chromes `:9222`/`:9223`/`:9224`** kapag down.
- **Hindi nito binabantayan ang `cloud_scheduler.py` mismo.** Kapag nag-crash/na-close ang scheduler window, kailangan ng Task Scheduler restart (4.1) o isang simpleng wrapper:

```bat
@echo off
cd /d "%~dp0"
:loop
backend\.venv\Scripts\python.exe scripts\cloud_scheduler.py --channel both
timeout /t 10 /nobreak >nul
goto loop
```

> [!note] Kung gumagamit ng EXE
> Ang EXE ay may embedded scheduler sa parehong process — kapag nag-crash ang window, i-restart ng Task Scheduler ang buong app (Chromes/backend ay madedetect na running at hindi na duplicate).

### 4.4 Login at profile persistence

- Isang beses lang mag-login manually sa bawat Chrome window (FB `:9222`, Alibaba Chat `:9223`).
- Ang `:9224` scraper ay guest — walang login na kailangan.
- Ang `:9223` at `:9222` ay may `--restore-last-session` para hindi mawala ang session-only cookies sa restart. **Huwag mag-launch ng parehong profile sa dalawang Chrome instance.**
- Kung mag-expire ang login, mag-pause ang lane at kailangan ng manual login/verification.

---

## 5. Ano ang Tumatakbo (Quick Map)

| Port / Process | Purpose |
|---|---|
| `:8000` | FastAPI backend + React dashboard (`http://127.0.0.1:8000`) |
| `:9222` | Facebook Chrome (profile `C:\SBAutomation\FreightFB`) |
| `:9223` | Alibaba Chat Chrome (profile `C:\SBAutomation\FreightAlibaba`) |
| `:9224` | Alibaba Scraper/Pre-Vetter Chrome (profile `C:\SBAutomation\FreightScraper`) |
| `cloud_scheduler.py` | 10 jobs: harvest, prevetter, autochat, watcher, health watchdog, daily learning, atbp. |

Schedule highlights: watchers every 3–5 min, harvest every 20 min, prevetter/autochat every 10 min, health watchdog every 15 min. Active hours: **9:00 AM – 8:00 PM PHT** (subject sa timezone bug — tingnan ang [[Live Run Findings & Fix Plan - 2026-12-18]]).

---

## 6. Health Checks (Mga Dapat Tingnan)

- Dashboard: `http://127.0.0.1:8000`
- Backend: `GET http://127.0.0.1:8000/api/health`
- Pipeline: `GET http://127.0.0.1:8000/api/discovery/pipeline-status`
- Schedule snapshot: `data/cloud_schedule.json` (jobs, last/next run, last_status)
- Logs: `data/alibaba_live.log`, `data/fb_harvester_live.log`, `data/cloud_schedule.json`
- Chrome tabs: `http://127.0.0.1:9222/json/list`, `:9223/json/list`, `:9224/json/list`

Red flags:
- Wala sa ports ang 8000/9222/9223/9224 → patakbuhin ang launcher o health watchdog.
- `last_status` laging `ok` pero walang messages → check logs; maaaring skipped/paused (tingnan ang findings note).
- Slider/CAPTCHA o login wall sa Chrome → manual na i-solve/verify; hihinto ang lane hanggang ma-clear.
- Telegram alerts hindi dumarating → check token/settings (kung wala, desktop/logs lang ang alert).

---

## 7. Paano I-pause / I-stop

- **Dashboard top bar:** Pause Agent / channel mode (`FB + ALI`, `FB ONLY`, `ALIBABA ONLY`, `PAUSED`).
- **Flags:**
  - `data/automation_paused.flag` — lahat
  - `data/fb_paused.flag` — FB only
  - `data/alibaba_paused.flag` — Alibaba only
- **Stop scheduler:** i-close ang scheduler window o `Ctrl+C`.
- **Stop backend:** isara ang "FreightAgent PH Server" window o i-kill ang uvicorn sa `:8000`.
- **Stop Chromes:** isara ang tamang Chrome windows (`:9222`/`:9223`/`:9224`) — huwag isara ang ibang Chrome profiles.

---

## 8. Troubleshooting

| Problem | Fix |
|---|---|
| `cloud_scheduler.py` exited / window closed | I-restart ang launcher; gawing Task Scheduler restart (4.1) |
| Backend `:8000` down | `health_watchdog.py` should restart; manual: `start.bat` o uvicorn command sa §3 |
| Chrome `:9222`/`:9223`/`:9224` down | `launch_*_browser.bat`; watchdog every 15 min |
| `:9224` missing on cold start | Huwag gamitin ang `start_other_pc.bat`; gamitin ang `start_autopilot.bat` / EXE (may `:9224`) |
| Duplicate Chrome tabs / profile lock | Isara ang duplicate; isang Chrome instance per profile lang |
| Slider CAPTCHA / login wall | Manual solve/verify sa visible Chrome window; hintayin ang pause/cooldown o i-resume |
| Walang AI drafts / Telegram alerts | Check `.env` at Settings (`llm_api_key`, Telegram token) |

---

## 9. Recommended Setup para sa PC na Ito

1. **Current status (2026-12-18 13:37 PHT):** wala nang tumatakbo — ports `8000` / `9222` / `9223` / `9224` are all down. Kaya kailangan i-launch muli.
2. **I-run ngayon:** i-double-click ang **`setup_and_run.bat`** (source, latest code) — ito ang recommended. Kung EXE ang gusto, i-rebuild muna via `build_exe.bat`, tapos `dist\FreightAgentPH\FreightAgentPH.exe` → **[1] Both**.
3. **Para tuloy-tuloy:** gawin ang Task Scheduler "At log on" setup (§4.1), i-disable ang sleep (§4.2), at planuhin ang scheduler auto-restart (§4.3).
4. **Bago iwanang unattended:** i-configure ang LLM key at Telegram token sa `.env` o Settings kung gusto ng AI drafts at alerts (sa ngayon, 2Captcha keys lang ang laman ng `.env`); i-verify na naka-login ang `:9222`/`:9223`; i-check na walang gate/CAPTCHA na nakabukas.

---

## 10. Related Notes

- [[Setup & Configuration]] — settings, keys, 2Captcha/gate options, safety guardrails
- [[Live Run Findings & Fix Plan - 2026-12-18]] — actual errors/weirdness at fix plan
- [[Alibaba Agent - How It Works]] — pipeline at browser roles
- [[Parallel Scrape & Ready-to-Chat Pipeline Plan]] — design ng `:9224` → buffer → `:9223`
- [[Discovery & Outreach Workflow]] — lead flow at outreach rules
