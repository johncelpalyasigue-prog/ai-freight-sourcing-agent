"""
Modular Vision/OCR Rate-Card Reader for JPG/PNG/WEBP screenshots sent on Facebook Messenger.
Calls the configured OpenAI-compatible Qwen endpoint with base64 data URI to transcribe
Airfreight/LCL/FCL rate tables, transit times, and China/PH warehouse addresses.
"""
from __future__ import annotations

import base64
from pathlib import Path
from openai import AsyncOpenAI
from app.models import AppSettings

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}

MIME_MAP = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}

VISION_PROMPT = (
    "Transcribe all freight shipping rate card details visible in this image cleanly as plain text. "
    "Include: Airfreight rate/kg & volumetric divisor, LCL sea rate/CBM & minimum CBM, "
    "FCL 20ft/40ft/40HQ rates, transit days, weekly departures, fragile tape/handling fees, "
    "DDP / COD terms, China warehouse address, Philippines warehouse address, and phone/WeChat/email contacts. "
    "Output concise plain text only."
)


async def transcribe_rate_card_image(path: Path, settings: AppSettings) -> str:
    """Attempts multimodal transcription of a rate-card image via Qwen Vision/Flash."""
    ext = path.suffix.lower()
    if ext not in IMAGE_EXTENSIONS or not path.exists():
        return ""
    if not settings.llm_api_key or not settings.llm_api_key.strip():
        return "[Image rate card saved — configure Qwen API key for vision transcription]"

    raw = path.read_bytes()
    b64 = base64.b64encode(raw).decode("ascii")
    mime = MIME_MAP.get(ext, "image/jpeg")
    data_uri = f"data:{mime};base64,{b64}"

    client = AsyncOpenAI(
        api_key=settings.llm_api_key.strip(),
        base_url=(settings.llm_base_url or "https://dashscope-intl.aliyuncs.com/compatible-mode/v1").strip(),
        timeout=45.0,
    )

    # Try configured model first (qwen3.8-flash supports multimodal on DashScope), then qwen-vl-plus fallback
    models_to_try = [settings.llm_model]
    if "vl" not in (settings.llm_model or "").lower():
        models_to_try.append("qwen-vl-plus")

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
                return f"[Image Rate Card ({path.name})]\n{txt}"
        except Exception:
            continue

    return f"[Image rate card saved at {path.name}; vision extraction unavailable for current model]"
