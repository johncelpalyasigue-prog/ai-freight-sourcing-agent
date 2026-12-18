"""
Modular Vision/OCR Rate-Card Reader for JPG/PNG/WEBP screenshots sent on Facebook Messenger.
Calls the configured OpenAI-compatible Qwen endpoint with base64 data URI to transcribe
Airfreight/LCL/FCL rate tables, transit times, and China/PH warehouse addresses.
"""
from __future__ import annotations

import base64
from pathlib import Path
from typing import Any

from openai import AsyncOpenAI
from app.models import AppSettings

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}

MIME_MAP = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}

MAX_IMAGE_BYTES = 15 * 1024 * 1024

VISION_PROMPT = (
    "Transcribe all freight shipping rate card details visible in this image cleanly as plain text. "
    "Include: Airfreight rate/kg & volumetric divisor, LCL sea rate/CBM & minimum CBM, "
    "FCL 20ft/40ft/40HQ rates, transit days, weekly departures, fragile tape/handling fees, "
    "DDP / COD terms, China warehouse address, Philippines warehouse address, and phone/WeChat/email contacts. "
    "Output concise plain text only."
)


def detect_image_mime(raw: bytes) -> str | None:
    """Returns image/png|jpeg|webp from magic bytes, else None."""
    if not raw or len(raw) < 12:
        return None
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if raw.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    return None


def _result(ok: bool, reason: str, text: str = "", model: str | None = None) -> dict[str, Any]:
    return {"ok": ok, "reason": reason, "text": text, "model": model}


async def transcribe_rate_card_image_result(path: Path, settings: AppSettings) -> dict[str, Any]:
    """Structured OCR result: {ok, reason, text, model}. Never echoes API keys."""
    ext = path.suffix.lower()
    if ext not in IMAGE_EXTENSIONS or not path.exists():
        return _result(False, "unsupported_type")
    if not settings.llm_api_key or not settings.llm_api_key.strip():
        return _result(False, "no_api_key")

    try:
        raw = path.read_bytes()
    except OSError:
        return _result(False, "read_error")
    if len(raw) > MAX_IMAGE_BYTES:
        return _result(False, "too_large")
    mime = detect_image_mime(raw)
    if mime is None:
        return _result(False, "invalid_image")

    b64 = base64.b64encode(raw).decode("ascii")
    data_uri = f"data:{mime};base64,{b64}"

    client = AsyncOpenAI(
        api_key=settings.llm_api_key.strip(),
        base_url=(settings.llm_base_url or "https://dashscope-intl.aliyuncs.com/compatible-mode/v1").strip(),
        timeout=45.0,
    )

    # Try configured model first (qwen3.8-flash supports multimodal on DashScope), then qwen-vl-plus fallback
    configured = (settings.llm_model or "").strip()
    models_to_try: list[str] = []
    for name in (configured, "qwen-vl-plus"):
        if name and name not in models_to_try:
            models_to_try.append(name)

    for model_name in models_to_try:
        try:
            resp = await client.chat.completions.create(
                model=model_name,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": VISION_PROMPT},
                            {"type": "image_url", "image_url": {"url": data_uri}},
                        ],
                    }
                ],
                temperature=0.1,
                max_tokens=900,
                extra_body={"enable_thinking": False},
            )
            txt = (resp.choices[0].message.content or "").strip()
            if txt:
                return _result(True, "ok", txt, model_name)
        except Exception:
            continue

    return _result(False, "vision_error")


async def transcribe_rate_card_image(path: Path, settings: AppSettings) -> str:
    """Compatibility wrapper: legacy string output for paste-reply / watcher callers."""
    res = await transcribe_rate_card_image_result(path, settings)
    if res.get("ok"):
        return f"[Image Rate Card ({path.name})]\n{res.get('text', '')}"
    reason = res.get("reason")
    if reason == "no_api_key":
        return "[Image rate card saved — configure Qwen API key for vision transcription]"
    if reason in ("unsupported_type", "read_error"):
        return ""
    if reason == "invalid_image":
        return f"[Image rate card saved at {path.name}; file is not a valid image]"
    return f"[Image rate card saved at {path.name}; vision extraction unavailable for current model]"
