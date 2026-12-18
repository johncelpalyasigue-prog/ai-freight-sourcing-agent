"""Phase 2 tests: quote-only Facebook rate-card scan endpoint + vision OCR structured result."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Forwarder, Message  # noqa: E402
from app.services import attachments as attachments_mod  # noqa: E402
from app.services import vision_ocr  # noqa: E402
from app.services.bootstrap import get_or_create_active_campaign, get_or_create_settings  # noqa: E402

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
RATE_CARD_OCR = (
    "China to Philippines Rate Card\n"
    "Air freight PHP 380/kg divisor 6000 air transit 3-5 days\n"
    "LCL PHP 6,800/CBM min 1 CBM pro-rata yes lcl transit 14-18 days\n"
    "FCL 20ft USD 950/20GP\n"
    "40GP USD 1600/40GP\n"
    "40HQ USD 1800/40HQ\n"
    "FCL free days 7 days\n"
)


@pytest_asyncio.fixture
async def scan_client(tmp_path, monkeypatch):
    db_file = tmp_path / "test_rate_card.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_file.as_posix()}", future=True)
    SessionLocal = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    attachments_dir = tmp_path / "attachments"
    monkeypatch.setattr(attachments_mod, "ATTACHMENTS_DIR", attachments_dir)

    async with SessionLocal() as db:
        settings = await get_or_create_settings(db)
        settings.llm_api_key = ""
        await db.commit()
        await get_or_create_active_campaign(db)

    async def override_get_db():
        async with SessionLocal() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client, SessionLocal
    app.dependency_overrides.clear()
    await engine.dispose()


async def _create_forwarder(client: AsyncClient, **extra) -> dict:
    payload = {
        "company_name": "Manila Rate Card Forwarder",
        "website_url": "https://www.facebook.com/manilaratecard",
        "service_modes": "air,lcl",
        "queue_outreach": False,
    }
    payload.update(extra)
    r = await client.post("/api/forwarders", json=payload)
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.asyncio
async def test_rate_card_scan_fills_empty_quote_and_unions_modes(scan_client, monkeypatch):
    client, SessionLocal = scan_client
    monkeypatch.setenv("FREIGHT_FB_RATE_CARD_SCAN", "1")

    fwd = await _create_forwarder(client)
    fid = fwd["id"]
    before_state = fwd["state"]

    async def fake_ocr(path, settings):
        return {"ok": True, "reason": "ok", "text": RATE_CARD_OCR, "model": "qwen-vl-plus"}

    monkeypatch.setattr(vision_ocr, "transcribe_rate_card_image_result", fake_ocr)

    r = await client.post(
        f"/api/forwarders/{fid}/rate-card-scan",
        data={"source_url": "https://www.facebook.com/manilaratecard/posts/123", "source_kind": "fb_post_photo"},
        files={"attachment": ("rate_card.png", PNG_BYTES, "image/png")},
    )
    assert r.status_code == 200, r.text
    res = r.json()
    assert res["ok"] is True
    assert res["ocr_ok"] is True
    assert res["reason"] == "ok"
    assert res["ocr_model"] == "qwen-vl-plus"
    assert res["service_modes"] == "air,lcl,fcl"
    assert res["conflicts"] == []
    parsed = res["parsed_fields"]
    for field in ("air_rate_per_kg", "lcl_rate_per_cbm", "fcl_20ft_rate", "fcl_40ft_rate", "fcl_40hq_rate"):
        assert field in parsed, (field, parsed)
    assert "380" in parsed["air_rate_per_kg"]
    assert "6,800" in parsed["lcl_rate_per_cbm"]
    assert "950" in parsed["fcl_20ft_rate"]
    assert "1600" in parsed["fcl_40ft_rate"]
    assert "1800" in parsed["fcl_40hq_rate"]

    detail = (await client.get(f"/api/forwarders/{fid}")).json()
    assert detail["state"] == before_state
    assert detail["fb_outreach_status"] is None
    assert detail["service_modes"] == "air,lcl,fcl"
    assert detail["messages"] == []
    assert detail["message_count"] == 0
    q = detail["quote"]
    assert "380" in q["air_rate_per_kg"]
    assert "6,800" in q["lcl_rate_per_cbm"]
    assert "950" in q["fcl_20ft_rate"]
    assert "1800" in q["fcl_40hq_rate"]
    assert q["air_volumetric_divisor"] == "6000"

    async with SessionLocal() as db:
        row = (await db.execute(select(Forwarder).where(Forwarder.id == fid))).scalar_one()
        att = json.loads(row.attachments_json)
        assert len(att) == 1
        assert att[0]["source_kind"] == "fb_post_photo"
        assert att[0]["source_url"].endswith("/posts/123")
        assert att[0]["ocr_ok"] is True
        assert "FCL 20ft" in att[0]["extracted_text"]
        assert len(att[0]["sha256"]) == 64
        msgs = (await db.execute(select(Message).where(Message.forwarder_id == fid))).scalars().all()
        assert msgs == []


@pytest.mark.asyncio
async def test_rate_card_scan_no_key_does_not_damage_quote(scan_client, monkeypatch):
    client, SessionLocal = scan_client
    monkeypatch.setenv("FREIGHT_FB_RATE_CARD_SCAN", "1")
    fwd = await _create_forwarder(client, company_name="No Key Scan Forwarder", website_url="https://www.facebook.com/nokeyscan")
    fid = fwd["id"]

    async def fake_no_key(path, settings):
        return {"ok": False, "reason": "no_api_key", "text": "", "model": None}

    monkeypatch.setattr(vision_ocr, "transcribe_rate_card_image_result", fake_no_key)

    r = await client.post(
        f"/api/forwarders/{fid}/rate-card-scan",
        files={"attachment": ("rate_card.png", PNG_BYTES, "image/png")},
    )
    assert r.status_code == 200
    res = r.json()
    assert res["ok"] is True
    assert res["ocr_ok"] is False
    assert res["reason"] == "no_api_key"
    assert res["parsed_fields"] == {}
    assert res["conflicts"] == []
    assert res["service_modes"] == "air,lcl"

    detail = (await client.get(f"/api/forwarders/{fid}")).json()
    assert detail["state"] == fwd["state"]
    assert detail["messages"] == []
    assert detail["service_modes"] == "air,lcl"
    q = detail.get("quote")
    if q is not None:
        assert q.get("air_rate_per_kg") is None
        assert q.get("lcl_rate_per_cbm") is None
        assert q.get("fcl_20ft_rate") is None

    async with SessionLocal() as db:
        row = (await db.execute(select(Forwarder).where(Forwarder.id == fid))).scalar_one()
        att = json.loads(row.attachments_json)
        assert len(att) == 1
        assert att[0]["ocr_ok"] is False
        assert att[0]["ocr_reason"] == "no_api_key"


@pytest.mark.asyncio
async def test_rate_card_scan_conflict_keeps_existing_and_flags(scan_client, monkeypatch):
    client, _ = scan_client
    monkeypatch.setenv("FREIGHT_FB_RATE_CARD_SCAN", "1")
    fwd = await _create_forwarder(client, company_name="Conflict Scan Forwarder", website_url="https://www.facebook.com/conflictscan", service_modes="fcl")
    fid = fwd["id"]

    pre = await client.patch(
        f"/api/forwarders/{fid}/quote",
        json={"fcl_20ft_rate": "USD 900/20GP"},
    )
    assert pre.status_code == 200, pre.text

    async def fake_ocr(path, settings):
        return {"ok": True, "reason": "ok", "text": RATE_CARD_OCR, "model": "qwen-vl-plus"}

    monkeypatch.setattr(vision_ocr, "transcribe_rate_card_image_result", fake_ocr)

    r = await client.post(
        f"/api/forwarders/{fid}/rate-card-scan",
        files={"attachment": ("rate_card.png", PNG_BYTES, "image/png")},
    )
    assert r.status_code == 200, r.text
    res = r.json()
    assert res["ocr_ok"] is True
    conflict_fields = {c["field"]: c for c in res["conflicts"]}
    assert "fcl_20ft_rate" in conflict_fields
    assert conflict_fields["fcl_20ft_rate"]["existing"] == "USD 900/20GP"
    assert "950" in conflict_fields["fcl_20ft_rate"]["incoming"]
    assert "fcl_20ft_rate" not in res["parsed_fields"]
    assert "fcl_40hq_rate" in res["parsed_fields"]
    assert res["service_modes"] == "air,lcl,fcl"

    detail = (await client.get(f"/api/forwarders/{fid}")).json()
    assert detail["quote"]["fcl_20ft_rate"] == "USD 900/20GP"
    assert "rate-card conflict" in (detail["quote"].get("fcl_notes") or "")
    assert detail["messages"] == []


@pytest.mark.asyncio
async def test_rate_card_scan_rejects_bad_extension_magic_and_oversize(scan_client, monkeypatch):
    client, _ = scan_client
    monkeypatch.setenv("FREIGHT_FB_RATE_CARD_SCAN", "1")
    fwd = await _create_forwarder(client)
    fid = fwd["id"]

    r_txt = await client.post(
        f"/api/forwarders/{fid}/rate-card-scan",
        files={"attachment": ("rate_card.txt", b"hello", "text/plain")},
    )
    assert r_txt.status_code == 400

    r_magic = await client.post(
        f"/api/forwarders/{fid}/rate-card-scan",
        files={"attachment": ("rate_card.png", b"not an image at all", "image/png")},
    )
    assert r_magic.status_code == 400

    monkeypatch.setattr(attachments_mod, "MAX_ATTACHMENT_BYTES", 16)
    r_big = await client.post(
        f"/api/forwarders/{fid}/rate-card-scan",
        files={"attachment": ("rate_card.png", PNG_BYTES, "image/png")},
    )
    assert r_big.status_code == 400

    r_bad_kind = await client.post(
        f"/api/forwarders/{fid}/rate-card-scan",
        data={"source_kind": "messenger_inbox"},
        files={"attachment": ("rate_card.png", PNG_BYTES, "image/png")},
    )
    assert r_bad_kind.status_code == 400


@pytest.mark.asyncio
async def test_rate_card_scan_disabled_by_flag_and_paste_reply_still_works(scan_client, monkeypatch):
    client, _ = scan_client
    monkeypatch.setenv("FREIGHT_FB_RATE_CARD_SCAN", "0")
    fwd = await _create_forwarder(client, company_name="Flag Off Forwarder", website_url="https://www.facebook.com/flagoff")
    fid = fwd["id"]

    r_off = await client.post(
        f"/api/forwarders/{fid}/rate-card-scan",
        files={"attachment": ("rate_card.png", PNG_BYTES, "image/png")},
    )
    assert r_off.status_code == 200
    res_off = r_off.json()
    assert res_off["ocr_ok"] is False
    assert res_off["reason"] == "scan_disabled"
    detail = (await client.get(f"/api/forwarders/{fid}")).json()
    assert detail["messages"] == []
    assert detail["state"] == fwd["state"]

    # Existing paste-reply flow is unchanged (still creates a Message row and updates quote).
    reply_txt = (
        "LCL sea PHP 6,800/CBM pro-rata yes min 1 CBM, sea transit 15 days. "
        "Air freight PHP 380/kg divisor 6000, air transit 4 days. "
        "Free inspection and fragile tape. DDP yes. COD delivery first yes."
    )
    r_reply = await client.post(
        f"/api/forwarders/{fid}/paste-reply",
        data={"channel": "facebook", "reply_text": reply_txt, "auto_respond": "false"},
    )
    assert r_reply.status_code == 200, r_reply.text
    detail2 = (await client.get(f"/api/forwarders/{fid}")).json()
    assert len(detail2["messages"]) == 1
    assert detail2["messages"][0]["direction"] == "inbound"
    assert "6,800" in (detail2["quote"]["lcl_rate_per_cbm"] or "")


@pytest.mark.asyncio
async def test_vision_ocr_structured_no_key_invalid_and_model_fallback(tmp_path, monkeypatch):
    img = tmp_path / "rate.png"
    img.write_bytes(PNG_BYTES)
    settings = SimpleNamespace(
        llm_api_key="",
        llm_base_url="https://example.invalid/v1",
        llm_model="qwen3.8-flash",
    )
    res = await vision_ocr.transcribe_rate_card_image_result(img, settings)
    assert res == {"ok": False, "reason": "no_api_key", "text": "", "model": None}

    missing = await vision_ocr.transcribe_rate_card_image_result(tmp_path / "missing.png", settings)
    assert missing["ok"] is False and missing["reason"] == "unsupported_type"

    bad = tmp_path / "bad.png"
    bad.write_bytes(b"not a png image at all")
    settings_key = SimpleNamespace(
        llm_api_key="secret-test-key",
        llm_base_url="https://example.invalid/v1",
        llm_model="qwen3.8-flash",
    )
    invalid = await vision_ocr.transcribe_rate_card_image_result(bad, settings_key)
    assert invalid["ok"] is False and invalid["reason"] == "invalid_image"

    calls = []

    class _Completions:
        async def create(self, **kwargs):
            calls.append(kwargs["model"])
            if kwargs["model"] == "qwen3.8-flash":
                raise RuntimeError("image input unsupported")
            msg = SimpleNamespace(content="Air freight PHP 380/kg\n40HQ USD 1800/40HQ")
            return SimpleNamespace(choices=[SimpleNamespace(message=msg)])

    class _FakeClient:
        def __init__(self, **kwargs):
            self.chat = SimpleNamespace(completions=_Completions())

    monkeypatch.setattr(vision_ocr, "AsyncOpenAI", _FakeClient)
    ok = await vision_ocr.transcribe_rate_card_image_result(img, settings_key)
    assert ok["ok"] is True
    assert ok["reason"] == "ok"
    assert ok["model"] == "qwen-vl-plus"
    assert "380" in ok["text"] and "1800" in ok["text"]
    assert calls == ["qwen3.8-flash", "qwen-vl-plus"]
    assert "secret-test-key" not in json.dumps(ok)

    legacy = await vision_ocr.transcribe_rate_card_image(img, settings)
    assert "configure Qwen API key" in legacy
