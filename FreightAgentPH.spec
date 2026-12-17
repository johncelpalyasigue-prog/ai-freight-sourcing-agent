# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller --onedir build spec for FreightAgentPH.exe (Portable Windows Desktop Bundle).
Bundles:
  - Embedded FastAPI backend (uvicorn + SQLAlchemy + aiosqlite + OpenAI/Qwen + openpyxl + pdfplumber)
  - Built React Dashboard UI (frontend/dist)
  - All FB + Alibaba automation scripts + Playwright Python driver (connects to system Chrome via CDP)
  - Skills & Playbook fallback docs + tzdata (Asia/Manila)
Writable runtime files (data/freight_agent.db, *.json, *.log, .env) live directly beside FreightAgentPH.exe.
"""
from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = Path(SPECPATH).resolve()

datas = [
    (str(ROOT / "frontend" / "dist"), "frontend/dist"),
    (str(ROOT / "hermes-profiles" / "freight-automation" / "skills" / "freight-negotiation" / "SKILL.md"), "hermes-profiles/freight-automation/skills/freight-negotiation"),
    (str(ROOT / "docs" / "Learned Playbook.md"), "docs"),
]
binaries = []
hiddenimports = [
    # FastAPI / Uvicorn / Starlette / SQLAlchemy / aiosqlite / APScheduler / Email
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.loops.asyncio",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.http.h11_impl",
    "uvicorn.protocols.http.httptools_impl",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.protocols.websockets.websockets_impl",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    "uvicorn.lifespan.off",
    "aiosqlite",
    "sqlite3",
    "sqlalchemy.dialects.sqlite",
    "sqlalchemy.dialects.sqlite.aiosqlite",
    "apscheduler.triggers.cron",
    "apscheduler.triggers.interval",
    "apscheduler.executors.pool",
    "apscheduler.schedulers.background",
    "apscheduler.schedulers.asyncio",
    "aiosmtplib",
    "multipart",
    "python_multipart",
    "email.mime.text",
    "email.mime.multipart",
    "openpyxl",
    "xlrd",
    "pdfplumber",
    "bs4",
    "lxml",
    "lxml.etree",
    "lxml._elementpath",
    "httpx",
    "websockets",
    "websockets.sync.client",
    "ddgs",
    "dotenv",
    "tzdata",
    "zoneinfo",
]

# Collect Playwright driver + package data + tzdata + app modules
for pkg in ("playwright", "tzdata", "certifi"):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h

hiddenimports += collect_submodules("app")

# Explicit script workers bundled into launcher.py
hiddenimports += [
    "runtime_paths",
    "fb_contacts",
    "fb_safety",
    "fb_human",
    "fb_lock",
    "fb_nudge",
    "fb_group_harvester",
    "fb_auto_chatter",
    "fb_messenger_watcher",
    "fb_organic_activity",
    "alibaba_human",
    "alibaba_ip_safety",
    "alibaba_lock",
    "scraper_lock",
    "alibaba_harvester",
    "alibaba_prevetter",
    "alibaba_chatter",
    "alibaba_watcher",
    "wa_lock",
    "wa_chatter",
    "flight_recorder",
    "backfill_contacts_and_urls",
    "idle_worker",
    "cloud_scheduler",
    "health_watchdog",
    "quick_status",
    "daily_learning_digest",
    "sync_existing_chats_blocklist",
    "star_office_sync",
]

a = Analysis(
    [str(ROOT / "launcher.py")],
    pathex=[str(ROOT), str(ROOT / "backend"), str(ROOT / "scripts")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest", "tkinter", "matplotlib", "scipy", "numpy", "pandas"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="FreightAgentPH",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="FreightAgentPH",
)
