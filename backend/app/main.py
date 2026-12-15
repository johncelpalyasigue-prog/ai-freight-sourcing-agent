import asyncio
import base64
import hashlib
import hmac
import os
from contextlib import asynccontextmanager
from pathlib import Path
import httpx
import websockets
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from app.api import campaigns, discovery, export, forwarders, settings
from app.config import FRONTEND_DIST
from app.database import AsyncSessionLocal, backup_sqlite_daily, init_db
from app.services.bootstrap import get_or_create_active_campaign, get_or_create_settings
from app.services.scheduler import start_scheduler, stop_scheduler


def _auth_cookie_token() -> str:
    pw = (os.environ.get("DASHBOARD_PASSWORD") or "").strip()
    user = (os.environ.get("DASHBOARD_USER") or "admin").strip()
    if not pw:
        return ""
    return hmac.new(pw.encode("utf-8"), f"freight-vnc:{user}".encode("utf-8"), hashlib.sha256).hexdigest()


def _check_basic_auth(auth_header: str | None, cookie_val: str | None = None) -> bool:
    pw = (os.environ.get("DASHBOARD_PASSWORD") or "").strip()
    if not pw:
        return True
    expected_cookie = _auth_cookie_token()
    if cookie_val and expected_cookie and hmac.compare_digest(cookie_val, expected_cookie):
        return True
    user = (os.environ.get("DASHBOARD_USER") or "admin").strip()
    if not auth_header or not auth_header.lower().startswith("basic "):
        return False
    try:
        decoded = base64.b64decode(auth_header.split(" ", 1)[1].strip()).decode("utf-8")
        u, p = decoded.split(":", 1)
        return hmac.compare_digest(u, user) and hmac.compare_digest(p, pw)
    except Exception:
        return False


@asynccontextmanager
async def lifespan(_app: FastAPI):
    await init_db()
    backup_sqlite_daily()
    async with AsyncSessionLocal() as db:
        await get_or_create_settings(db)
        await get_or_create_active_campaign(db)
    start_scheduler()
    try:
        yield
    finally:
        stop_scheduler()


app = FastAPI(
    title="China-to-PH Freight Forwarder Automation Agent",
    version="1.0.0",
    lifespan=lifespan,
)


@app.middleware("http")
async def optional_dashboard_auth(request: Request, call_next):
    """Protects public Railway deployment with HTTP Basic Auth + HttpOnly cookie (for Brave/Chrome WebSocket noVNC)."""
    pw = (os.environ.get("DASHBOARD_PASSWORD") or "").strip()
    set_cookie = False
    if pw:
        path = request.url.path
        client_host = request.client.host if request.client else ""
        is_local = client_host in ("127.0.0.1", "::1", "localhost") and not request.headers.get("x-forwarded-for")
        if path != "/api/health" and not is_local:
            cookie_val = request.cookies.get("freight_auth")
            if not _check_basic_auth(request.headers.get("authorization"), cookie_val):
                return Response(
                    content="Authentication required",
                    status_code=401,
                    headers={"WWW-Authenticate": 'Basic realm="FreightAgent PH"'},
                )
            if not cookie_val:
                set_cookie = True
    response = await call_next(request)
    if set_cookie:
        response.set_cookie(
            key="freight_auth",
            value=_auth_cookie_token(),
            httponly=True,
            samesite="lax",
            secure=(request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"),
            max_age=60 * 60 * 24 * 7,
        )
    return response


app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(campaigns.router)
app.include_router(discovery.router)
app.include_router(forwarders.router)
app.include_router(export.router)
app.include_router(settings.router)


@app.get("/api/health")
async def health():
    return {"status": "ok"}


# Optional noVNC HTTP + WebSocket reverse proxy (used on Railway single-container deploy to log in / solve CAPTCHA)
if os.environ.get("ENABLE_VNC_PROXY") == "1":
    VNC_UPSTREAM = os.environ.get("VNC_UPSTREAM", "http://127.0.0.1:6080").rstrip("/")
    VNC_WS_UPSTREAM = VNC_UPSTREAM.replace("http://", "ws://").replace("https://", "wss://")

    @app.websocket("/vnc/websockify")
    @app.websocket("/vnc/vnc/websockify")
    async def vnc_websockify_proxy(ws: WebSocket):
        if not _check_basic_auth(ws.headers.get("authorization"), ws.cookies.get("freight_auth")):
            await ws.close(code=1008)
            return
        subprotocols = ws.headers.get("sec-websocket-protocol")
        chosen = subprotocols.split(",")[0].strip() if subprotocols else None
        await ws.accept(subprotocol=chosen)
        try:
            async with websockets.connect(
                f"{VNC_WS_UPSTREAM}/websockify",
                subprotocols=[chosen] if chosen else None,
                max_size=16 * 1024 * 1024,
            ) as upstream:
                async def c2u():
                    try:
                        while True:
                            data = await ws.receive_bytes()
                            await upstream.send(data)
                    except (WebSocketDisconnect, Exception):
                        pass

                async def u2c():
                    try:
                        async for msg in upstream:
                            if isinstance(msg, bytes):
                                await ws.send_bytes(msg)
                            else:
                                await ws.send_text(msg)
                    except Exception:
                        pass

                await asyncio.wait(
                    [asyncio.create_task(c2u()), asyncio.create_task(u2c())],
                    return_when=asyncio.FIRST_COMPLETED,
                )
        except Exception:
            try:
                await ws.close()
            except Exception:
                pass

    @app.get("/vnc")
    @app.get("/vnc/")
    async def vnc_redirect():
        return Response(status_code=302, headers={"Location": "/vnc/vnc.html?path=websockify&autoconnect=true&resize=scale"})

    @app.get("/vnc/{vnc_path:path}")
    async def vnc_http_proxy(vnc_path: str, request: Request):
        qs = f"?{request.url.query}" if request.url.query else ""
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                r = await client.get(f"{VNC_UPSTREAM}/{vnc_path}{qs}")
            return Response(
                content=r.content,
                status_code=r.status_code,
                media_type=r.headers.get("content-type", "application/octet-stream"),
            )
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"noVNC upstream unavailable: {exc}")


if FRONTEND_DIST.exists():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    async def serve_spa(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail=f"API route /{full_path} not found")
        candidate = FRONTEND_DIST / full_path
        if full_path and candidate.is_file():
            return FileResponse(str(candidate))
        return FileResponse(str(FRONTEND_DIST / "index.html"))
