import os
import json
import random
import re
from pathlib import Path
from typing import Any
from openai import AsyncOpenAI
from app.config import BUNDLE_DIR, ROOT_DIR
from app.models import AppSettings, Campaign, Forwarder, Quote
from app.services.chat_reviewer import review_outbound_draft
from app.services.learning_engine import load_active_learned_rules
from app.services.message_diversity import check_message_uniqueness, pick_recipe

_SKILL_REL = Path("hermes-profiles") / "freight-automation" / "skills" / "freight-negotiation" / "SKILL.md"
NEGOTIATION_SKILL_PATH = (ROOT_DIR / _SKILL_REL) if (ROOT_DIR / _SKILL_REL).exists() else (BUNDLE_DIR / _SKILL_REL)


def _fb_include_fcl_enabled() -> bool:
    return os.environ.get("FREIGHT_FB_INCLUDE_FCL", "1").strip().lower() not in ("0", "false", "no", "off")


def _normalized_service_modes(forwarder: Any) -> set[str]:
    return {p.strip().lower() for p in str(getattr(forwarder, "service_modes", "") or "").split(",") if p.strip()}


def fb_fcl_policy(channel: str, forwarder: Any) -> str:
    """Channel-conditional FCL permission. Returns 'fcl_only' | 'air_lcl_fcl' | 'air_lcl'."""
    if channel not in ("facebook", "fb") or not _fb_include_fcl_enabled():
        return "air_lcl"
    modes = _normalized_service_modes(forwarder)
    if "fcl" not in modes:
        return "air_lcl"
    return "fcl_only" if modes <= {"fcl"} else "air_lcl_fcl"


def load_product_facts_from_skill(extra_rules: list[str] | None = None) -> str:
    """Single-source-of-truth loader: reads '## Product Facts' from freight-negotiation/SKILL.md + live Active Learned Rules from docs/Learned Playbook.md."""
    fallback = (
        "- Product: Unbranded lighting fixtures (general cargo: no brand, NO batteries, no magnets, no chemicals/liquids).\n"
        "- Packaging: Corrugated box packaging (corrugated cartons).\n"
        "- Terms: DDP free door-to-door (CN supplier -> CN WH -> PH WH -> Baesa, Quezon City, Philippines); delivery first before payment (COD).\n"
        "- Dimensions / Airfreight photo request: No fixed PO/dimensions/photos yet since lighting sizes vary per order; confirm general cargo (no brand/battery/magnet) and ask for standard general-cargo airfreight rate/kg + volumetric divisor (5000 or 6000)."
    )
    base = fallback
    try:
        if NEGOTIATION_SKILL_PATH.exists():
            text = NEGOTIATION_SKILL_PATH.read_text(encoding="utf-8")
            marker = "## Product Facts"
            idx = text.find(marker)
            if idx != -1:
                rest = text[idx + len(marker) :]
                nxt = rest.find("\n## ")
                block = (rest[:nxt] if nxt != -1 else rest).strip()
                if block:
                    base = block[:900]
    except Exception:
        base = fallback

    merged_rules: list[str] = []
    try:
        learned = load_active_learned_rules()
        if learned:
            merged_rules.extend(learned[:15])
    except Exception:
        pass
    for r in (extra_rules or []):
        clean = (r or "").strip()
        if clean and clean.lower() not in {x.lower() for x in merged_rules}:
            merged_rules.append(clean)
    if merged_rules:
        rules_block = "\n".join(f"- {r}" for r in merged_rules[:18])
        return f"{base}\n\nLEARNED PLAYBOOK RULES (LIVE FROM OBSIDIAN):\n{rules_block[:1500]}"
    return base


STAGE1_LABELS = {
    "lcl_rate_per_cbm": ("LCL sea rate per CBM (100% all-in DDP to Baesa, Quezon City — target PHP 7,000/CBM or below, ~USD 120/CBM, zero hidden port/customs/trucking fees)", "海运散货(LCL)全包双清到门每立方米(CBM)价格（目标7,000比索/约120美金或以下，无隐藏目的港或派送费）"),
    "lcl_pro_rata_status": ("Pro-rata CBM pricing / minimum CBM rule", "是否按实际体积比例(Pro-rata)计费或最低起运CBM"),
    "air_rate_per_kg": ("Airfreight DDP rate per kg for general unbranded lighting (minimum kg, actual vs. volumetric divisor 5000 or 6000)", "空运双清包税每公斤价格（普货无牌灯具、最低起运公斤数、泡重除数5000还是6000）"),
    "free_inspection_status": ("Cargo inspection service at China warehouse (whether free or with an inspection fee quote)", "中国仓库是否提供验货服务（免费还是收费，收费请报价）"),
    "containers_per_week": ("Number of containers shipped per week", "每周发往菲律宾的装柜数量/船期频率"),
    "transit_days": ("Estimated transit days (LCL sea & airfreight)", "海运LCL和空运预计时效（天数）"),
    "fragile_tape_status": ("Fragile tape / fragile sticker labeling", "是否可免费粘贴易碎标签/易碎胶带"),
    "ddp_to_hc_status": ("100% all-in DDP door-to-door delivery to Baesa, Quezon City, Metro Manila (customs, tax, Manila port THC, and local trucking included)", "是否支持100%全包双清包税(DDP)派送到马尼拉奎松市仓库（含清关、税金、目的港杂费及尾程派送）"),
    "cod_delivery_first_status": ("Payment upon delivery (delivery goods first before payment / COD or Trade Assurance)", "是否支持货到付款（先送货到仓再付款）或阿里信用保障"),
}

STAGE2_LABELS = {
    "china_warehouse_address": ("China warehouse address", "贵司中国仓库详细地址及收货联系人/电话"),
    "ph_warehouse_address": ("Philippines warehouse address", "贵司菲律宾仓库地址"),
    "ph_contact_person": ("Philippines contact person", "菲律宾对接联系人姓名"),
    "ph_contact_number": ("Philippines contact number", "菲律宾联系电话/WhatsApp"),
}


def _has_chinese(text: str) -> bool:
    return bool(re.search(r"[\u4e00-\u9fff]", text or ""))


def _make_client(settings: AppSettings) -> AsyncOpenAI | None:
    if not settings.llm_api_key or not settings.llm_api_key.strip():
        return None
    return AsyncOpenAI(
        api_key=settings.llm_api_key.strip(),
        base_url=(settings.llm_base_url or "https://dashscope-intl.aliyuncs.com/compatible-mode/v1").strip(),
        timeout=45.0,
    )


def build_initial_bilingual_outreach(
    campaign: Campaign,
    forwarder: Forwarder,
    sender_name: str = "Procurement Team",
) -> tuple[str, str]:
    """Deterministic bilingual EN + ZH initial inquiry covering all requirements."""
    subject = f"Inquiry: China to Philippines DDP LCL & Airfreight Quote ({campaign.product_name}) / 中国到菲律宾双清包税海运拼箱及空运询价"
    body = f"""Dear {forwarder.company_name} Team,

We are looking for a reliable China-to-Philippines freight forwarder for regular shipments of {campaign.product_name} ({campaign.product_specs}).

Shipping Route & Terms:
- Our China supplier will deliver the goods to your China warehouse (preferred hubs: {campaign.preferred_china_hubs}).
- Your company will handle DDP (door-to-door, customs cleared) LCL Sea Freight and/or Airfreight to your Philippines warehouse and deliver to our {campaign.ph_destination_name} ({campaign.ph_destination_address}).
- Payment preference: Delivery of goods first before payment (COD upon delivery to {campaign.ph_destination_name}).

Could you please provide the following details?
1. LCL Sea Freight rate per CBM (and whether you charge pro-rata or your minimum CBM rule).
2. Airfreight rate per kg (actual weight vs. volumetric weight divisor).
3. How many containers you ship to the Philippines per week, and estimated transit days (LCL sea & airfreight).
4. Do you offer cargo inspection service at your China warehouse (simple open-box damage check with photo/video — free or with a fee quote?) and fragile tape / fragile sticker labeling?
5. Do you support DDP delivery to {campaign.ph_destination_name} ({campaign.ph_destination_address}) and delivery-first-before-payment (COD)?

Once you share these details, we will request your China & Philippines warehouse addresses and contact person to proceed.

Best regards,
{sender_name}

============================================================

您好 {forwarder.company_name} 团队：

我们正在寻找长期合作的【中国到菲律宾】双清包税门到门（DDP）海运拼箱（LCL）及空运货代。
产品信息：{campaign.product_name}（无品牌、非危险品，不含化学品、电池或液体）。

运输流程与要求：
- 我们的中国供应商会将货物发至贵司中国仓库（优先区域：{campaign.preferred_china_hubs}）。
- 贵司负责双清包税（海运散货LCL / 空运）运至菲律宾仓库，并派送至我们的 {campaign.ph_destination_name}（{campaign.ph_destination_address}）。
- 付款方式需求：货到付款（先送货至 {campaign.ph_destination_name} 签收后再付款）。

请报价并回复以下信息：
1. 海运散货（LCL）每立方米（CBM）价格、是否按实际比例（Pro-rata）计费或最低起运CBM。
2. 空运价格（每公斤价格及实重/泡重计费标准，如除5000或6000）。
3. 贵司每周发往菲律宾的装柜数量（几条柜/周）以及海运、空运预计时效（天数）。
4. 贵司中国仓库是否提供验货服务（开箱检查货物是否破损并拍照或拍视频，免费还是收费报价？）以及粘贴易碎胶带/易碎标签服务？
5. 是否支持双清包税派送到 {campaign.ph_destination_name}，以及是否接受货到付款（先送货后付款）？

收到以上报价与详情后，我们会进一步向您索取贵司中国仓库地址及菲律宾联系人/电话以便安排发货。

谢谢！
{sender_name}
"""
    return subject, body.strip()


def build_stage2_warehouse_request(
    campaign: Campaign,
    forwarder: Forwarder,
    missing_stage2: list[str],
    language: str,
    sender_name: str = "Procurement Team",
) -> str:
    lang = language if language in ("en", "zh") else "bilingual"
    en_items = [f"- {STAGE2_LABELS[k][0]}" for k in missing_stage2 if k in STAGE2_LABELS]
    zh_items = [f"- {STAGE2_LABELS[k][1]}" for k in missing_stage2 if k in STAGE2_LABELS]
    if not en_items:
        en_items = [f"- {v[0]}" for v in STAGE2_LABELS.values()]
        zh_items = [f"- {v[1]}" for v in STAGE2_LABELS.values()]

    en_block = (
        f"Hi {forwarder.company_name} Team,\n\n"
        f"Thank you for sharing your rates and service details for shipping our {campaign.product_name} to {campaign.ph_destination_name}.\n\n"
        f"To proceed with our evaluation and prepare supplier drop-off, could you please share:\n"
        + "\n".join(en_items)
        + f"\n\nBest regards,\n{sender_name}"
    )
    zh_block = (
        f"您好 {forwarder.company_name} 团队：\n\n"
        f"感谢您提供详细的报价与服务信息！为了进一步评估并方便我们的中国供应商安排送货，请提供以下信息：\n"
        + "\n".join(zh_items)
        + f"\n\n非常感谢！\n{sender_name}"
    )
    if lang == "zh":
        return zh_block
    if lang == "en":
        return en_block
    return f"{en_block}\n\n---\n\n{zh_block}"


def build_missing_stage1_followup(
    campaign: Campaign,
    forwarder: Forwarder,
    missing_stage1: list[str],
    language: str,
    sender_name: str = "Procurement Team",
) -> str:
    lang = language if language in ("en", "zh") else "bilingual"
    en_items = [f"- {STAGE1_LABELS[k][0]}" for k in missing_stage1 if k in STAGE1_LABELS]
    zh_items = [f"- {STAGE1_LABELS[k][1]}" for k in missing_stage1 if k in STAGE1_LABELS]

    en_block = (
        f"Hi {forwarder.company_name} Team,\n\n"
        f"Thank you for your reply! Could you also confirm a few remaining details for our {campaign.product_name} DDP shipments to {campaign.ph_destination_name}?\n"
        + "\n".join(en_items)
        + f"\n\nOnce confirmed, we would also appreciate your China & Philippines warehouse addresses and contact person.\n\nBest regards,\n{sender_name}"
    )
    zh_block = (
        f"您好 {forwarder.company_name} 团队：\n\n"
        f"感谢您的回复！关于我们发往菲律宾 {campaign.ph_destination_name} 的灯具双清包税运输，能否再确认以下几项细节：\n"
        + "\n".join(zh_items)
        + f"\n\n确认后也欢迎一并提供贵司的中国仓库地址及菲律宾联系人/电话。谢谢！\n{sender_name}"
    )
    if lang == "zh":
        return zh_block
    if lang == "en":
        return en_block
    return f"{en_block}\n\n---\n\n{zh_block}"


async def test_llm_connection(settings: AppSettings) -> dict[str, Any]:
    client = _make_client(settings)
    if client is None:
        return {"ok": False, "error": "LLM API Key is empty. Enter your Qwen Cloud API key in Settings."}
    try:
        resp = await client.chat.completions.create(
            model=settings.llm_model,
            messages=[{"role": "user", "content": "Reply with exactly: OK"}],
            max_tokens=10,
            temperature=0,
            extra_body={"enable_thinking": False},
        )
        content = (resp.choices[0].message.content or "").strip()
        return {"ok": True, "model": settings.llm_model, "reply": content}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def _extract_json_object(raw: str) -> dict[str, Any]:
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        return json.loads(text[start : end + 1])
    return json.loads(text)


def _heuristic_extract_reply(reply_text: str, attachment_text: str, existing_quote: Quote | None) -> dict[str, Any]:
    """Fallback parser when LLM API key is not configured (supports Dry-Run / local tests)."""
    combined = f"{reply_text}\n{attachment_text}".strip()
    lower = combined.lower()
    lang = "zh" if _has_chinese(reply_text) else "en"

    extracted: dict[str, Any] = {
        "detected_language": lang,
        "english_translation": reply_text if lang == "en" else f"[Chinese reply — configure Qwen API key for auto-translation]\n{reply_text}",
        "hard_disqualify": False,
        "hard_disqualify_reason": None,
        "ai_summary_en": "Parsed via local fallback parser (configure Qwen API key for full AI analysis).",
        "quote_updates": {},
    }
    updates: dict[str, Any] = {}

    # Hard disqualify check
    if any(p in lower for p in ["do not ship to philippines", "don't ship to philippines", "cannot ship lighting", "不做菲律宾", "不接灯具"]):
        extracted["hard_disqualify"] = True
        extracted["hard_disqualify_reason"] = "Forwarder stated they do not support China-to-PH DDP or lighting fixtures."

    # LCL CBM rate
    cbm_match = re.search(
        r"(?:php|₱|usd|\$|rmb|cny|¥)?\s*(\d[\d,]*(?:\.\d+)?)\s*(?:php|usd|rmb|cny|元)?\s*(?:/|per\s+)?\s*(?:cbm|立方|方)",
        combined,
        re.IGNORECASE,
    )
    if cbm_match:
        updates["lcl_rate_per_cbm"] = cbm_match.group(0).strip()
        for cur, token in [("PHP", "php"), ("PHP", "₱"), ("USD", "usd"), ("USD", "$"), ("RMB", "rmb"), ("RMB", "¥"), ("RMB", "元")]:
            if token in cbm_match.group(0).lower():
                updates["lcl_currency"] = cur
                break

    # Air rate
    air_match = re.search(
        r"(?:air|空运)[^\n]{0,40}?(?:php|₱|usd|\$|rmb|cny|¥)?\s*(\d[\d,]*(?:\.\d+)?)\s*(?:php|usd|rmb|cny|元)?\s*(?:/|per\s+)?\s*(?:kg|公斤)",
        combined,
        re.IGNORECASE,
    )
    if not air_match:
        air_match = re.search(
            r"(?:php|₱|usd|\$|rmb|cny|¥)?\s*(\d[\d,]*(?:\.\d+)?)\s*(?:php|usd|rmb|cny|元)?\s*(?:/|per\s+)?\s*(?:kg|公斤)",
            combined,
            re.IGNORECASE,
        )
    if air_match:
        updates["air_rate_per_kg"] = air_match.group(0).strip()

    div_match = re.search(r"(?:divide|divisor|/|除)\s*(5000|6000)", combined, re.IGNORECASE)
    if div_match:
        updates["air_volumetric_divisor"] = div_match.group(1)

    # FCL 20ft / 40ft / 40HQ rates (marker-first AND amount-first: 'USD 1800/40HQ', '20GP $950')
    def _find_fcl(spec_re: str) -> str | None:
        marker_first = re.search(
            rf"(?:{spec_re})[^\n]{{0,35}}?(?:php|₱|usd|\$|rmb|cny|¥)?\s*\d[\d,]*(?:\.\d+)?(?:\s*(?:php|usd|rmb|cny|元|k))?",
            combined,
            re.IGNORECASE,
        )
        if marker_first:
            return marker_first.group(0).strip()
        amount_first = re.search(
            rf"(?:php|₱|usd|\$|rmb|cny|¥)?\s*\d[\d,]*(?:\.\d+)?\s*(?:php|usd|rmb|cny|元|k)?\s*(?:/|per\s+)?\s*(?:{spec_re})",
            combined,
            re.IGNORECASE,
        )
        return amount_first.group(0).strip() if amount_first else None

    fcl20 = _find_fcl(r"20\s*(?:ft|feet|gp|'|’|尺)")
    if fcl20:
        updates["fcl_20ft_rate"] = fcl20
    fcl40hq = _find_fcl(r"40\s*(?:hq|hc)")
    if fcl40hq:
        updates["fcl_40hq_rate"] = fcl40hq
    fcl40 = _find_fcl(r"40\s*(?:ft|feet|gp|'|’|尺)")
    if fcl40:
        updates["fcl_40ft_rate"] = fcl40

    # Pro-rata
    if any(k in lower for k in ["pro rata", "pro-rata", "prorata", "按实际比例", "按实际体积"]):
        if any(neg in lower for neg in ["no pro rata", "not pro rata", "no pro-rata", "不按比例"]):
            updates["lcl_pro_rata_status"] = "no"
        else:
            updates["lcl_pro_rata_status"] = "yes"
    min_cbm = re.search(r"(?:min(?:imum)?|最低)\s*(\d+(?:\.\d+)?\s*cbm|\d+(?:\.\d+)?\s*方)", combined, re.IGNORECASE)
    if min_cbm:
        updates["lcl_min_cbm"] = min_cbm.group(1)
        if "lcl_pro_rata_status" not in updates:
            updates["lcl_pro_rata_status"] = "partial"

    # Containers per week
    cont_match = re.search(r"(\d+(?:\s*[-~]\s*\d+)?)\s*(?:containers?|柜|条柜)\s*(?:per\s*week|/\s*week|weekly|每周)?", combined, re.IGNORECASE)
    if cont_match and any(w in lower for w in ["week", "weekly", "每周", "周"]):
        updates["containers_per_week"] = cont_match.group(0).strip()

    # Transit days
    sea_days = re.search(r"(?:sea|lcl|海运)[^\n]{0,30}?(\d+(?:\s*[-~]\s*\d+)?)\s*(?:days?|天)", combined, re.IGNORECASE)
    if sea_days:
        updates["lcl_transit_days"] = f"{sea_days.group(1)} days"
    air_days = re.search(r"(?:air|空运)[^\n]{0,30}?(\d+(?:\s*[-~]\s*\d+)?)\s*(?:days?|天)", combined, re.IGNORECASE)
    if air_days:
        updates["air_transit_days"] = f"{air_days.group(1)} days"
    if "lcl_transit_days" not in updates:
        any_days = re.search(r"(\d+\s*[-~]\s*\d+)\s*(?:days?|天)", combined, re.IGNORECASE)
        if any_days:
            updates["lcl_transit_days"] = f"{any_days.group(1)} days"

    # Cargo inspection service & fee (free = include, paid = note fee quote for boss, no = red)
    if any(k in lower for k in ["free inspection", "免费验货", "免费检查"]):
        updates["free_inspection_status"] = "yes"
        updates["free_inspection_notes"] = "Free inspection included"
    elif any(k in lower for k in ["inspection fee", "paid inspection", "charge for inspection", "extra fee for inspection", "验货收费", "收费验货", "验货费"]):
        updates["free_inspection_status"] = "paid"
        updates["free_inspection_notes"] = "Paid inspection — request fee quote"
    elif any(k in lower for k in ["no inspection", "don't inspect", "do not inspect", "no cargo inspection", "不提供验货", "不验货"]):
        updates["free_inspection_status"] = "no"
        updates["free_inspection_notes"] = "No inspection service"

    # Fragile tape
    if any(k in lower for k in ["fragile tape", "fragile sticker", "易碎标签", "易碎胶带"]):
        if any(k in lower for k in ["no fragile", "cannot label", "不贴", "不支持易碎"]):
            updates["fragile_tape_status"] = "no"
        elif any(k in lower for k in ["extra fee for fragile", "paid fragile", "收费"]):
            updates["fragile_tape_status"] = "paid"
        else:
            updates["fragile_tape_status"] = "yes"

    # DDP
    if any(k in lower for k in ["ddp", "door to door", "door-to-door", "双清包税", "门到门"]):
        if any(k in lower for k in ["no ddp", "cannot do ddp", "不支持双清"]):
            updates["ddp_to_hc_status"] = "no"
        else:
            updates["ddp_to_hc_status"] = "yes"

    # COD
    if any(k in lower for k in ["cod", "delivery first", "pay upon delivery", "cash on delivery", "货到付款", "先送货后付款"]):
        if any(k in lower for k in ["no cod", "cannot accept cod", "pay before delivery", "payment before", "prepay", "不支持货到付款", "先付款后派送", "付款后派送"]):
            updates["cod_delivery_first_status"] = "no"
            updates["cod_notes"] = "Forwarder requires payment before dispatch/delivery."
        elif any(k in lower for k in ["deposit", "negotiable", "50%", "定金", "可协商"]):
            updates["cod_delivery_first_status"] = "negotiable"
        else:
            updates["cod_delivery_first_status"] = "yes"

    # China & PH warehouse addresses
    cn_wh = re.search(r"(?:china\s*warehouse|中国仓库(?:地址)?|广州仓|义乌仓|深圳仓)[:：\s]+([^\n]+)", combined, re.IGNORECASE)
    if cn_wh:
        updates["china_warehouse_address"] = cn_wh.group(1).strip()

    ph_wh = re.search(r"(?:ph(?:ilippines?)?\s*warehouse|manila\s*warehouse|菲律宾仓库(?:地址)?|马尼拉仓)[:：\s]+([^\n]+)", combined, re.IGNORECASE)
    if ph_wh:
        updates["ph_warehouse_address"] = ph_wh.group(1).strip()

    ph_person = re.search(r"(?:ph(?:ilippines?)?\s*contact(?:\s*person)?|contact\s*person|菲律宾联系人|联系人)[:：\s]+([^\n,]+)", combined, re.IGNORECASE)
    if ph_person:
        updates["ph_contact_person"] = ph_person.group(1).strip()

    ph_phone = re.search(r"(\+?63[\s\-]?\d[\d\s\-]{7,13}|09\d{2}[\s\-]?\d{3}[\s\-]?\d{4})", combined)
    if ph_phone:
        updates["ph_contact_number"] = ph_phone.group(1).strip()

    cn_phone = re.search(r"(\+?86[\s\-]?1\d{2}[\s\-]?\d{4}[\s\-]?\d{4})", combined)
    if cn_phone:
        updates["china_contact_number"] = cn_phone.group(1).strip()

    extracted["quote_updates"] = updates
    return extracted


async def extract_reply_with_llm(
    settings: AppSettings,
    campaign: Campaign,
    forwarder: Forwarder,
    existing_quote: Quote | None,
    reply_text: str,
    attachment_text: str = "",
    extra_extraction_rules: list[str] | None = None,
) -> dict[str, Any]:
    """Use Qwen Cloud API (qwen-3.8-flash) to parse reply + attachments into structured quote updates."""
    client = _make_client(settings)
    if client is None:
        return _heuristic_extract_reply(reply_text, attachment_text, existing_quote)

    prior_snapshot = {}
    if existing_quote is not None:
        prior_snapshot = {
            "lcl_rate_per_cbm": existing_quote.lcl_rate_per_cbm,
            "lcl_currency": existing_quote.lcl_currency,
            "lcl_min_cbm": existing_quote.lcl_min_cbm,
            "lcl_pro_rata_status": existing_quote.lcl_pro_rata_status,
            "air_rate_per_kg": existing_quote.air_rate_per_kg,
            "air_currency": existing_quote.air_currency,
            "air_volumetric_divisor": existing_quote.air_volumetric_divisor,
            "containers_per_week": existing_quote.containers_per_week,
            "lcl_transit_days": existing_quote.lcl_transit_days,
            "air_transit_days": existing_quote.air_transit_days,
            "free_inspection_status": existing_quote.free_inspection_status,
            "fragile_tape_status": existing_quote.fragile_tape_status,
            "ddp_to_hc_status": existing_quote.ddp_to_hc_status,
            "cod_delivery_first_status": existing_quote.cod_delivery_first_status,
            "china_warehouse_address": existing_quote.china_warehouse_address,
            "china_contact_person": existing_quote.china_contact_person,
            "china_contact_number": existing_quote.china_contact_number,
            "ph_warehouse_address": existing_quote.ph_warehouse_address,
            "ph_contact_person": existing_quote.ph_contact_person,
            "ph_contact_number": existing_quote.ph_contact_number,
        }

    system_prompt = """You are a logistics procurement analyst extracting China-to-Philippines LCL Sea Freight and Airfreight quote details from forwarder emails/chats (English or Simplified Chinese) and attached rate sheets.

Return ONLY valid JSON with this exact schema:
{
  "detected_language": "en" | "zh",
  "english_translation": "Clean, accurate English translation of the reply message (keep exact numbers, rates, addresses, and phone numbers).",
  "hard_disqualify": false,
  "hard_disqualify_reason": null,
  "ai_summary_en": "2-sentence English summary of the forwarder's offer, key rates, and any caveats (like non-COD or fees).",
  "quote_updates": {
    "lcl_rate_per_cbm": string or null,
    "lcl_currency": "PHP" | "USD" | "RMB" | null,
    "lcl_min_cbm": string or null,
    "lcl_pro_rata_status": "yes" | "no" | "partial" | "unknown",
    "lcl_pro_rata_notes": string or null,
    "air_rate_per_kg": string or null,
    "air_currency": "PHP" | "USD" | "RMB" | null,
    "air_volumetric_divisor": string or null,
    "air_notes": string or null,
    "fcl_20ft_rate": string or null,
    "fcl_40ft_rate": string or null,
    "fcl_40hq_rate": string or null,
    "fcl_demurrage_free_days": string or null,
    "fcl_notes": string or null,
    "containers_per_week": string or null,
    "lcl_transit_days": string or null,
    "air_transit_days": string or null,
    "free_inspection_status": "yes" | "paid" | "no" | "unknown",
    "free_inspection_notes": string or null,
    "fragile_tape_status": "yes" | "paid" | "no" | "unknown",
    "fragile_tape_notes": string or null,
    "ddp_to_hc_status": "yes" | "no" | "unknown",
    "ddp_notes": string or null,
    "cod_delivery_first_status": "yes" | "negotiable" | "no" | "unknown",
    "cod_notes": string or null,
    "china_warehouse_address": string or null,
    "china_contact_person": string or null,
    "china_contact_number": string or null,
    "ph_warehouse_address": string or null,
    "ph_contact_person": string or null,
    "ph_contact_number": string or null
  }
}

Rules:
- Only populate fields actually mentioned in the new message or attachments (leave unmentioned fields null or "unknown").
- Do NOT set hard_disqualify=true just because they decline COD or charge for inspection/fragile tape. Set hard_disqualify=true ONLY if they explicitly cannot ship China-to-Philippines DDP or explicitly refuse lighting fixtures.
- For cargo inspection: if free, set free_inspection_status="yes" and free_inspection_notes="Free inspection included" (mention photo/video if they offer it). If paid, set free_inspection_status="paid" and record the exact fee or "Paid inspection — request fee quote" in free_inspection_notes so the buyer can decide whether to avail it. If not offered, set free_inspection_status="no".
- Preserve exact addresses and phone numbers verbatim.
- If the rep says to contact them directly for Philippines delivery (e.g. "contact me directly", "you can have Baesa contact me", "same contact"), populate BOTH china_contact_person/china_contact_number AND ph_contact_person/ph_contact_number using the rep's name and phone number (including from prior quote or image OCR).
- If the forwarder explicitly states they do not give a separate local PH driver/agent phone number before shipment (e.g. "trucking company will contact you after goods arrive", "local colleague calls upon delivery"), set ph_contact_person to "Local delivery team (assigned on arrival)" and ph_contact_number to their china_contact_number (or "Provided upon arrival") so we stop asking.
- Never put the buyer's destination address ("Baesa, Quezon City, Metro Manila 1106") into ph_warehouse_address; use their own PH hub address or "Direct DDP door delivery"."""
    if extra_extraction_rules:
        extra_lines = "\n".join(f"- {r.strip()}" for r in extra_extraction_rules if r and r.strip())
        if extra_lines:
            system_prompt = f"{system_prompt}\n\nAdditional Extraction Guidance:\n{extra_lines[:1000]}"

    user_prompt = (
        f"Campaign Cargo: {campaign.product_name} ({campaign.product_specs})\n"
        f"Destination: {campaign.ph_destination_name} — {campaign.ph_destination_address}\n"
        f"Forwarder: {forwarder.company_name}\n"
        f"Previously Known Quote State: {json.dumps(prior_snapshot, ensure_ascii=False)}\n\n"
        f"=== NEW REPLY MESSAGE ===\n{reply_text}\n\n"
        f"=== ATTACHED RATE CARD TEXT ===\n{attachment_text[:10000] if attachment_text else '(none)'}"
    )

    try:
        resp = await client.chat.completions.create(
            model=settings.llm_model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.1,
            response_format={"type": "json_object"},
            extra_body={"enable_thinking": False},
        )
        raw = resp.choices[0].message.content or "{}"
        parsed = _extract_json_object(raw)
        if "quote_updates" not in parsed:
            parsed["quote_updates"] = {}
        return parsed
    except Exception:
        return _heuristic_extract_reply(reply_text, attachment_text, existing_quote)


async def generate_unique_reply_with_meta(
    settings: AppSettings,
    campaign: Campaign,
    forwarder: Forwarder,
    stage: str,
    missing_fields: list[str],
    language: str,
    channel: str = "email",
    recent_outbound_samples: list[str] | None = None,
    thread_history: list[dict[str, str]] | None = None,
    opening_mode: str = "short_2step",
    extra_rules: list[str] | None = None,
) -> dict[str, Any]:
    """
    6-Layer Anti-Repetition & Natural Conversation Generator powered by Qwen 3.8 Flash.
    Uses rolling negative examples, 5-axis recipe rotation, thread history, and a
    deterministic trigram/opening similarity gate with up to 3 auto-regeneration attempts.
    """
    recent = [s for s in (recent_outbound_samples or []) if s and len(s.strip()) > 15]
    history = thread_history or []

    if stage == "stage2_warehouse":
        if channel in ("facebook", "alibaba"):
            fallback = (
                "Thank you for the rates! Our receiving warehouse is in Baesa, Quezon City, Philippines. "
                "Could you share your China warehouse address and Philippines warehouse address?"
            )
        else:
            fallback = build_stage2_warehouse_request(campaign, forwarder, missing_fields, language, settings.sender_name)
    elif stage == "initial_messenger":
        if opening_mode == "one_shot_all_in_one":
            contact_ask = "WhatsApp/Viber" if channel == "facebook" else "WhatsApp/WeChat"
            fallback = (
                "Hi! We regularly ship unbranded lighting fixtures (general cargo, no batteries/magnets/liquids, corrugated boxes) "
                "from China to Baesa, Quezon City, Metro Manila 1106, Philippines via DDP (supplier delivers to your China warehouse). "
                f"Could you share your standard Air Freight rate/kg + volumetric divisor, LCL sea rate/CBM, transit days, and China warehouse city or {contact_ask}?"
            )
        else:
            fallback = (
                "Hi! Do you handle China-to-Quezon City DDP shipping for unbranded lighting fixtures? "
                "Could you share your Air/kg and LCL/CBM rates?"
            )
    else:
        if channel in ("facebook", "alibaba"):
            fallback = (
                "Hi! We're shipping unbranded lighting fixtures (non-hazmat) from China to Baesa, Quezon City, Philippines. "
                "Since sizes vary per order we don't have fixed dimensions yet — what's your LCL rate per CBM and Airfreight rate per kg?"
            )
        else:
            fallback = build_missing_stage1_followup(campaign, forwarder, missing_fields, language, settings.sender_name)

    client = _make_client(settings)
    if client is None:
        return {"text": fallback, "style_used": "fallback_no_key", "similarity_score": 0.0, "attempts": 0}

    last_inbound = ""
    for h in reversed(history):
        if h.get("direction") == "inbound" and h.get("body"):
            last_inbound = h["body"].strip()
            break
    fcl_policy = fb_fcl_policy(channel, forwarder)

    recipe = pick_recipe(
        company_name=forwarder.company_name,
        notes=forwarder.notes,
        maps_address=forwarder.maps_address,
        language=language,
        allow_taglish=(channel == "facebook"),
        recent_inbound=last_inbound,
    )

    neg_block = ""
    if recent:
        snippets = [f'- "{s.strip().replace(chr(10), " ")[:110]}"' for s in recent[:8]]
        neg_block = (
            "\nRECENT MESSAGES SENT TO OTHER FORWARDERS (DO NOT reuse any of these openings, phrasing, or sentence skeletons):\n"
            + "\n".join(snippets)
            + "\n"
        )

    thread_block = ""
    if history:
        lines = []
        for h in history[-4:]:
            who = "US" if h.get("direction") == "outbound" else "FORWARDER"
            lines.append(f"[{who}]: {(h.get('body') or '').strip()[:320]}")
        thread_block = "\nRECENT CONVERSATION WITH THIS FORWARDER:\n" + "\n".join(lines) + "\n"

    best_text = fallback
    best_sim = 1.0
    retry_feedback = ""

    for attempt in range(1, 4):
        if attempt > 1:
            recipe = pick_recipe(
                company_name=forwarder.company_name,
                notes=forwarder.notes,
                maps_address=forwarder.maps_address,
                language=language,
                allow_taglish=(channel == "facebook"),
                recent_inbound=last_inbound,
            )

        is_ph_style = recipe["id"].startswith("taglish") or recipe["id"] == "ph_english_casual"
        intl_en_guard = (
            "- Write in pure International English ONLY (ZERO Chinese characters, and do NOT use Filipino/Tagalog words like 'po', 'salamat', 'pwede', 'walang', or 'lang').\n"
            if (not is_ph_style and language != "zh")
            else "- ZERO Chinese characters on Messenger/Alibaba chat.\n"
        )

        if stage == "initial_messenger":
            rate_lines = "\n".join(f"- {t}" for t in recipe["shuffled_rate_topics"])
            if opening_mode == "one_shot_all_in_one":
                contact_ask = "WhatsApp/Viber" if channel == "facebook" else "WhatsApp/WeChat"
                if fcl_policy == "fcl_only":
                    rate_ask = (
                        "Ask ONLY for: FCL 20ft/40ft/40HQ container rates (DDP), transit days, "
                        f"and their China warehouse city / {contact_ask} or rate card."
                    )
                    mode_rule = (
                        "- This lead advertises FCL containers ONLY: ask for FCL 20ft/40ft/40HQ rates; "
                        "do NOT demand Air or LCL rates.\n"
                    )
                elif fcl_policy == "air_lcl_fcl":
                    rate_ask = (
                        "Ask for: standard Air Freight rate/kg (+ volumetric divisor), LCL sea rate/CBM (pro-rata?), "
                        f"FCL 20ft/40ft/40HQ container rates, transit days, and their China warehouse city / {contact_ask} or rate card."
                    )
                    mode_rule = (
                        "- This lead advertises Air + LCL + FCL: ask naturally for Air/kg, LCL/CBM, "
                        "and FCL 20ft/40ft/40HQ rates.\n"
                    )
                else:
                    rate_ask = (
                        "Ask ONLY for: standard Air Freight rate/kg (+ volumetric divisor), LCL sea rate/CBM (pro-rata?), "
                        f"transit days, and their China warehouse city / {contact_ask} or rate card."
                    )
                    mode_rule = "- Air Freight + LCL Sea ONLY (NEVER mention FCL, 20ft, 40ft, or 40HQ).\n"
                prompt = (
                    f"Write ONE complete, self-contained, natural first-contact message (variation #{recipe['nonce']}-{attempt}) "
                    f"to freight forwarder '{forwarder.company_name}' in pure International English.\n"
                    f"Style: {recipe['instruction']}\n"
                    f"GOAL (STRICTLY 34 to 55 WORDS MAX — 2 short natural sentences ONLY, NO bullet list!):\n"
                    f"This is our ONLY automated message (our human team will handle their reply), so give key cargo/route facts upfront AND ask for their rates cleanly:\n"
                    f"- Cargo: unbranded lighting fixtures (general cargo: no batteries, magnets, or liquids; corrugated boxes)\n"
                    f"- Route: our China supplier drops off at their China warehouse -> DDP delivery to Baesa, Quezon City, Metro Manila 1106, Philippines\n"
                    f"- {rate_ask}\n"
                    f"STRICT RULES:\n"
                    f"- MAX 55 WORDS. Pure International English ONLY (NO Tagalog 'po', NO Chinese, NEVER abbreviate 'QC' alone — write 'Quezon City'!).\n"
                    f"{mode_rule}"
                    f"- NEVER mention 'HC' or 'HC Warehouse', NEVER invent weights/dimensions/volumes/photos/packing lists, NEVER say cargo is ready to book.\n"
                    f"- NEVER use 'Dear ... Team', 'Best regards', or formal email sign-offs.\n"
                    f"{neg_block}{retry_feedback}"
                    f"Return ONLY the message text."
                )
            elif opening_mode == "short_2step":
                if fcl_policy == "fcl_only":
                    rate_parenthetical = "(and if available, their FCL 20ft/40ft/40HQ container rates)"
                elif fcl_policy == "air_lcl_fcl":
                    rate_parenthetical = "(and if available, their Air/kg, LCL/CBM, and FCL 20ft/40ft/40HQ rates)"
                else:
                    rate_parenthetical = "(and if available, their Air/kg and LCL/CBM rates)"
                prompt = (
                    f"Write ONE super-short, natural greeting & first inquiry (variation #{recipe['nonce']}-{attempt}) "
                    f"to freight forwarder '{forwarder.company_name}' in pure International English.\n"
                    f"Style: {recipe['instruction']}\n"
                    f"GOAL (STRICTLY 12 to 28 WORDS MAX — 1 or 2 short sentences ONLY!):\n"
                    f"Start with a warm brief greeting ('Hi!' / 'Hello!'), and casually ask if they handle China-to-Philippines DDP shipping to Quezon City, Metro Manila (1106) for unbranded lighting fixtures {rate_parenthetical}.\n"
                    f"STRICT RULES:\n"
                    f"- MAX 28 WORDS. Pure International English ONLY (NO Tagalog 'po', NO Chinese, and NEVER abbreviate 'QC' alone — write 'Quezon City'!).\n"
                    f"- No bullet lists. No long explanations — text like a real human starting a chat!\n"
                    f"- NEVER mention the word 'HC' or 'HC Warehouse'.\n"
                    f"- NEVER use 'Dear ... Team', 'Best regards', or formal sign-offs.\n"
                    f"{neg_block}{retry_feedback}"
                    f"Return ONLY the message text."
                )
            else:
                prompt = (
                    f"Write ONE fresh, uniquely paraphrased Facebook Messenger inquiry (variation #{recipe['nonce']}-{attempt}) "
                    f"to freight forwarder '{forwarder.company_name}'.\n"
                    f"Personalization context: {recipe['context_hint']}\n"
                    f"Style & Language: {recipe['instruction']}\n"
                    f"Cargo: Unbranded lighting fixtures (non-hazmat: no batteries, liquids, or chemicals), China warehouse -> DDP to {campaign.ph_destination_name}.\n"
                    f"Ask naturally for:\n{rate_lines}\n"
                    f"- Weekly departures & transit days, cargo inspection service (free or with a fee?), fragile tape/sticker labeling, DDP to {campaign.ph_destination_name}, and COD (delivery first before payment).\n"
                    f"STRICT RULES: Under 95 words. NEVER mention 'HC' or use 'Dear ... Team' or email signatures.\n"
                    f"{neg_block}{retry_feedback}"
                    f"Return ONLY the Messenger message text."
                )
            temp = min(0.95, 0.85 + 0.05 * (attempt - 1))
        elif stage == "nudge_48h":
            prompt = (
                f"Write ONE super short, polite 1-sentence Facebook Messenger follow-up bump (variation #{recipe['nonce']}-{attempt}) "
                f"to freight forwarder '{forwarder.company_name}' who hasn't replied yet to our China-to-PH lighting fixtures DDP inquiry.\n"
                f"Style & Language: {recipe['instruction']}\n"
                f"Keep it under 22 words, warm and zero pressure. NEVER mention 'HC' or use 'Dear ... Team'.\n"
                f"{neg_block}{retry_feedback}"
                f"Return ONLY the message text."
            )
            temp = 0.85
        else:
            label_map = STAGE2_LABELS if stage == "stage2_warehouse" else STAGE1_LABELS
            items = [label_map[k][1 if language == "zh" else 0] for k in missing_fields if k in label_map]
            if not items:
                return {"text": fallback, "style_used": recipe["id"], "similarity_score": 0.0, "attempts": attempt}

            # Ask ONLY 1 focused topic per chat bubble (max 2 if closely paired) so it feels like real human texting!
            focused_items = list(items)
            is_chat_channel = channel in ("facebook", "alibaba")
            if is_chat_channel:
                if stage == "stage2_warehouse":
                    focused_items = focused_items[:2]
                else:
                    rate_first = [it for it in focused_items if any(k in it.lower() for k in ("rate", "cbm", "airfreight", "价格", "空运", "海运"))]
                    insp_first = [it for it in focused_items if any(k in it.lower() for k in ("inspection", "验货"))]
                    if rate_first:
                        focused_items = rate_first[:2]
                    elif insp_first:
                        focused_items = insp_first[:1]
                    else:
                        focused_items = focused_items[:1]
            else:
                random.shuffle(focused_items)

            if is_chat_channel:
                facts_md = load_product_facts_from_skill(extra_rules=extra_rules)
                chat_platform = "Alibaba TradeManager" if channel == "alibaba" else "Facebook Messenger"
                if channel == "alibaba":
                    fb_rules = ""
                elif fcl_policy == "fcl_only":
                    fb_rules = (
                        "- FACEBOOK MESSENGER PRO-BUYER RULES: this lead advertises FCL containers ONLY "
                        "(20ft/40ft/40HQ). Ask or confirm FCL 20ft/40ft/40HQ container rates DDP; do NOT demand Air or LCL rates. "
                        "Confirm 100% all-in DDP to Baesa, Quezon City, Metro Manila 1106 (zero hidden Manila port THC, arrastre, "
                        "customs, or trucking fees), transit days, and WhatsApp/Viber.\n"
                        "- SMART PH/CN TONE: If the forwarder wrote Tagalog/Taglish (e.g. 'po', 'salamat', 'pwede', 'magkano'), mirror warm light PH-Taglish naturally. "
                        "If they wrote pure English or are a Chinese Co., Ltd. page, reply in friendly, crisp International English with ZERO Tagalog words and ZERO Chinese characters.\n"
                    )
                elif fcl_policy == "air_lcl_fcl":
                    fb_rules = (
                        "- FACEBOOK MESSENGER PRO-BUYER RULES: this lead advertises Air + LCL + FCL. "
                        "Ask or confirm Air rate/kg + volumetric divisor (÷5000 or ÷6000) + min kg, LCL rate/CBM (pro-rata?), "
                        "and FCL 20ft/40ft/40HQ container rates as relevant. "
                        "Confirm 100% all-in DDP to Baesa, Quezon City, Metro Manila 1106 (zero hidden Manila port THC, arrastre, "
                        "customs, or trucking fees), transit days, Cargo Inspection (free/paid), Fragile Tape, and WhatsApp/Viber.\n"
                        "- SMART PH/CN TONE: If the forwarder wrote Tagalog/Taglish (e.g. 'po', 'salamat', 'pwede', 'magkano'), mirror warm light PH-Taglish naturally. "
                        "If they wrote pure English or are a Chinese Co., Ltd. page, reply in friendly, crisp International English with ZERO Tagalog words and ZERO Chinese characters.\n"
                    )
                else:
                    fb_rules = (
                        "- FACEBOOK MESSENGER PRO-BUYER RULES: Air Freight + LCL Sea Freight ONLY (never ask for FCL/20ft/40ft — this lead does not advertise FCL). "
                        "Confirm 100% all-in DDP to Baesa, Quezon City, Metro Manila 1106 (zero hidden Manila port THC, arrastre, customs, or trucking fees), "
                        "Air rate/kg + volumetric divisor (÷5000 or ÷6000) + min kg, LCL rate/CBM (pro-rata?), transit days, Cargo Inspection (free/paid), Fragile Tape, and WhatsApp/Viber.\n"
                        "- SMART PH/CN TONE: If the forwarder wrote Tagalog/Taglish (e.g. 'po', 'salamat', 'pwede', 'magkano'), mirror warm light PH-Taglish naturally. "
                        "If they wrote pure English or are a Chinese Co., Ltd. page, reply in friendly, crisp International English with ZERO Tagalog words and ZERO Chinese characters.\n"
                    )
                alibaba_b2b_block = (
                    "- ALIBABA B2B RULES: Always write full destination 'Baesa, Quezon City, Metro Manila 1106, Philippines' (NEVER abbreviate 'QC' alone!).\n"
                    "- When confirming DDP or payment terms on Alibaba: keep written quotes on Alibaba chat, confirm 100% all-in DDP (customs, Manila port THC/arrastre, and delivery to Baesa, Quezon City 1106 with zero hidden destination fees), and ask if they support Alibaba Trade Assurance.\n"
                    "- If the supplier or their Alibaba AI Assistant mentions an unrelated product card/listing, asks for a product link/quantity/postal code, or says 'add WhatsApp/WeChat': clarify to ignore the attached listing (our China supplier delivers general-cargo unbranded lighting fixtures to your China warehouse; recurring orders, postal code 1106) and ask for their standard Air/kg + LCL/CBM DDP rate sheet (or a human logistics specialist).\n"
                    if channel == "alibaba"
                    else fb_rules
                )
                prompt = (
                    f"Write ONE ultra-short, natural {chat_platform} chat reply (variation #{recipe['nonce']}-{attempt}) "
                    f"to freight forwarder '{forwarder.company_name}'.\n"
                    f"Style & Language: {recipe['instruction']}\n"
                    f"{thread_block}"
                    f"FORWARDER'S LATEST MESSAGE TO ANSWER DIRECTLY:\n\"{last_inbound or '(see thread above)'}\"\n\n"
                    f"OUR FACTS (from freight-negotiation/SKILL.md — use ONLY what directly answers their question!):\n"
                    f"{facts_md}\n\n"
                    f"GOAL (STRICTLY 15 to 40 WORDS TOTAL — 1 or 2 short sentences ONLY!):\n"
                    f"1. Acknowledge or directly answer the forwarder's exact latest message above using OUR FACTS (ONLY mention batteries/packaging/dims if they actually asked about them — do NOT repeat facts you already told them!).\n"
                    f"2. Ask ONLY this single next question (do NOT pile on multiple questions or bullets):\n"
                    + "\n".join(f"- {it}" for it in focused_items)
                    + "\nSTRICT RULES:\n"
                    "- HARD LIMIT: UNDER 44 WORDS TOTAL. No bullet lists. Text like a real human chatting!\n"
                    f"{intl_en_guard}"
                    f"{alibaba_b2b_block}"
                    "- NEVER argue or reject their terms — if they decline COD or state payment rules, simply say 'Noted on your payment terms, thank you!' and move to the next question.\n"
                    "- If they REFUSE or DEFLECT a detail ('cannot provide before shipping', 'ask Yuki'), NEVER drop it and NEVER re-ask it the same way: give ONE short reason we need it, offer an easier alternative (name only, their colleague's direct contact, or a small 1-2 CBM pilot shipment first), then ask a different easy question so the conversation stays alive. Keep persuading — getting the answer is our job.\n"
                    "- NEVER claim our cargo is ready, never agree to booking/reserving a shipment, and never promise photos, packing lists, weights or dimensions — we only collect rates and contact details.\n"
                    "- NEVER say we are Chinese or located in China (we are a Philippine buyer in Quezon City).\n"
                    "- NEVER repeat or write the letters 'HC' anywhere in your reply (even if the forwarder wrote 'HC' — just say 'our warehouse in Baesa, Quezon City').\n"
                    "- NEVER invent or agree to payment days, deposits, or pricing terms not stated in OUR FACTS.\n"
                    "- LCL PRICE TARGET (<= PHP 7,000/CBM, ~USD 120/CBM, ~RMB 860/CBM): NEVER say 'sounds fair', 'good price', or accept a rate above PHP 7,000/CBM (~USD 120/CBM). If their LCL quote is above PHP 7,000/CBM (~USD 120/CBM), politely counter that we currently pay PHP 7,000/CBM (~USD 120/CBM) and are looking for PHP 7,000/CBM or below for recurring orders, and ask if they can lower it.\n"
                    "- CARGO INSPECTION SERVICE & FAQ: Always ask if they offer cargo inspection at their China warehouse and whether it is free or has a fee (if paid, ask for the fee quote — still keep the forwarder either way). If they ask what kind of cargo inspection we need, reply simply: just open the box to check if the item is damaged and take photos (or a short video if they can offer video — photo or video is great).\n"
                    "- NEVER use 'Dear ... Team', 'Best regards', or formal sign-offs.\n"
                    f"{neg_block}{retry_feedback}"
                    "Return ONLY the message text."
                )
                temp = min(0.85, 0.72 + 0.06 * (attempt - 1))
            else:
                target_lang = "Simplified Chinese (中文)" if language == "zh" else "English"
                prompt = (
                    f"Write a short, polite, freshly paraphrased business email reply (variation #{recipe['nonce']}-{attempt}) in {target_lang} "
                    f"to freight forwarder '{forwarder.company_name}'.\n"
                    f"Context: Unbranded lighting fixtures (non-hazmat), China warehouse -> DDP to {campaign.ph_destination_name} ({campaign.ph_destination_address}).\n"
                    f"Target LCL sea DDP benchmark: PHP 7,000/CBM or below (~USD 120/CBM). Never praise or accept rates above PHP 7,000/CBM. If asked what kind of cargo inspection, say simple open-box damage check with photo (or video if available).\n"
                    f"{thread_block}"
                    f"Goal: Acknowledge their reply and politely ask ONLY for these remaining items:\n"
                    + "\n".join(f"- {it}" for it in focused_items)
                    + f"\nIf they asked for dimensions/weight/CBM, clarify that we have no fixed dimensions since it depends on the lighting fixture size per order, and ask for their standard per-kg/volumetric and per-CBM rates. Sign off as '{settings.sender_name}'.{neg_block}{retry_feedback} Return ONLY the email body."
                )
                temp = 0.72

        try:
            resp = await client.chat.completions.create(
                model=settings.llm_model,
                messages=[{"role": "user", "content": prompt}],
                temperature=temp,
                max_tokens=420,
                extra_body={"enable_thinking": False},
            )
            cand = (resp.choices[0].message.content or "").strip()
        except Exception:
            cand = ""

        if not cand:
            continue

        check = check_message_uniqueness(cand, recent, channel=channel)
        if check.max_similarity < best_sim:
            best_text = cand
            best_sim = check.max_similarity
        if check.passed:
            final_text = cand
            if channel in ("facebook", "alibaba"):
                last_our_out = next(
                    (h.get("body", "") for h in reversed(history) if h.get("direction") == "outbound" and h.get("body")),
                    "",
                )
                rev = await review_outbound_draft(
                    settings=settings,
                    draft=cand,
                    company_name=forwarder.company_name,
                    forwarder_latest_inbound=last_inbound,
                    last_our_outbound=last_our_out,
                    product_facts=load_product_facts_from_skill(extra_rules=extra_rules),
                    channel=channel,
                    lead_service_modes=getattr(forwarder, "service_modes", "") or "",
                )
                if rev.get("text"):
                    final_text = rev["text"].strip()
            return {
                "text": final_text,
                "style_used": recipe["id"],
                "similarity_score": round(check.max_similarity, 3),
                "attempts": attempt,
            }

        overlap_hint = ", ".join(check.overlapping_phrases[:5]) or check.reason
        retry_feedback = (
            f"\nPREVIOUS DRAFT WAS REJECTED ({check.reason}). Overlapping/banned phrases: [{overlap_hint}]. "
            f"Rewrite completely from scratch with a totally different greeting, structure, and wording!\n"
        )

    return {
        "text": best_text,
        "style_used": recipe["id"],
        "similarity_score": round(best_sim, 3),
        "attempts": 3,
    }


async def generate_contextual_reply_with_llm(
    settings: AppSettings,
    campaign: Campaign,
    forwarder: Forwarder,
    stage: str,
    missing_fields: list[str],
    language: str,
    channel: str = "email",
    recent_outbound_samples: list[str] | None = None,
    thread_history: list[dict[str, str]] | None = None,
    opening_mode: str = "short_2step",
) -> str:
    """Backwards-compatible string wrapper over generate_unique_reply_with_meta."""
    res = await generate_unique_reply_with_meta(
        settings=settings,
        campaign=campaign,
        forwarder=forwarder,
        stage=stage,
        missing_fields=missing_fields,
        language=language,
        channel=channel,
        recent_outbound_samples=recent_outbound_samples,
        thread_history=thread_history,
        opening_mode=opening_mode,
    )
    return res["text"]
