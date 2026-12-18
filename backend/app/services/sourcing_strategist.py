"""
AI Search Strategist & Lead Priority Judge (Qwen 3.8 Flash non-thinking).
Gives FreightAgent PH a genuine thinking layer (~180-250 tokens/call) BEFORE
deterministic Python browser scripts execute harvesting or cold outreach:

1. propose_search_queries(db, settings, channel, recent_queries, count=2)
   - Reads real SQLite winners (replied/quoted/Step-4 leads) & losers (disqualified/junk)
   - Asks Qwen 3.8 Flash to brainstorm fresh, high-intent China->Philippines Airfreight + LCL
     DDP search queries that avoid stale repeats and off-lane countries.
   - Enforces hard deterministic guardrails (NO FCL, NO LED, NO HC, NO non-PH countries,
     MUST contain PH-lane + Air/LCL freight intent) with instant fallback.

2. rank_uncontacted_leads(db, settings, channel, candidate_ids, limit=5)
   - Evaluates uncontacted candidates from SQLite (company name, trust badges, modes, notes,
     contacts) via Qwen 3.8 Flash so limited daily DM caps (5/day FB, 6-12/day Alibaba) go
     to the highest-probability China->PH Air/LCL DDP forwarders first.
"""
from __future__ import annotations

import json
import os
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import AppSettings, Forwarder
from app.services.llm_client import _make_client

_BANNED_QUERY_TERMS = (
    "led", "lighting", "fixture", "inspection", " hc ",
    "dubai", "uae", "nigeria", "ghana", "kenya", "jamaica",
    "usa", "united states", "canada", "uk", "europe", "india",
    "pakistan", "australia", "singapore", "malaysia", "thailand", "vietnam", "indonesia",
)
_BANNED_FCL_QUERY_TERMS = (
    "fcl", "20ft", "40ft", "40hq", "40hc", "20gp", "40gp", "container", "整柜", "货柜", "20尺", "40尺",
)
_PH_LANE_TERMS = (
    "philippines", "philippine", "manila", "ph", "cebu", "binondo", "pasay", "quezon", "divisoria",
    "菲律宾", "马尼拉", "宿务", "达沃",
)
_FREIGHT_TERMS = (
    "air", "lcl", "fcl", "sea", "cargo", "freight", "forwarder", "ddp", "shipping", "consolidat",
    "logistics", "logistical", "supply chain", "php/cbm", "php/kg", "container",
    "双清", "海运", "空运", "货代", "物流", "供应链", "国际", "专线", "门到门", "拼箱", "整柜", "货柜",
)

FALLBACK_FB_QUERIES = [
    "China to Philippines FCL 20ft 40ft container forwarder",
    "40HQ container shipping China to Manila door to door",
    "China to Philippines FCL DDP forwarder",
    "中国到菲律宾 整柜 海运 双清",
    "菲律宾 20尺 40尺 货柜 海运",
    "China to Manila LCL consolidation per CBM",
    "China to Philippines LCL sea freight door to door",
    "Guangzhou consolidation warehouse Philippines LCL",
    "中国到菲律宾 拼箱 海运 散货",
    "Guangzhou to Manila air cargo door to door",
    "Guangzhou Supply Chain Philippines DDP",
    "China to Manila sea freight per CBM",
]

FALLBACK_ALIBABA_QUERIES = [
    "China to Philippines DDP air freight forwarder",
    "China to Manila sea freight LCL DDP shipping agent",
    "Guangzhou to Manila door to door DDP air cargo",
    "Shenzhen to Philippines LCL consolidation sea freight DDP",
    "Shenzhen to Manila air freight DDP per kg",
    "Yiwu to Manila DDP freight forwarder LCL sea",
    "China Philippines air express DDP shipping agent",
    "Guangzhou to Philippines LCL door to door cargo",
]


def _extract_json_obj(raw: str) -> dict[str, Any]:
    txt = (raw or "").strip()
    if txt.startswith("```"):
        txt = re.sub(r"^```(?:json)?\s*|\s*```$", "", txt, flags=re.I | re.S).strip()
    try:
        obj = json.loads(txt)
        return obj if isinstance(obj, dict) else {}
    except Exception:
        m = re.search(r"\{.*\}", txt, flags=re.S)
        if m:
            try:
                obj = json.loads(m.group(0))
                return obj if isinstance(obj, dict) else {}
            except Exception:
                pass
    return {}


def validate_ai_search_query(query: str, channel: str = "facebook") -> bool:
    """Hard deterministic guardrail on AI-proposed search queries."""
    q = re.sub(r"\s+", " ", (query or "").strip())
    min_len = 6 if re.search(r"[\u4e00-\u9fff]", q) else 10
    if len(q) < min_len or len(q) > 75:
        return False
    low = f" {q.lower()} "
    banned_terms = list(_BANNED_QUERY_TERMS)
    fb_fcl_allowed = channel in ("facebook", "fb") and os.environ.get(
        "FREIGHT_FB_INCLUDE_FCL", "1"
    ).strip().lower() not in ("0", "false", "no", "off")
    if not fb_fcl_allowed:
        banned_terms.extend(_BANNED_FCL_QUERY_TERMS)
    for bad in banned_terms:
        if re.search(rf"[\u4e00-\u9fff]", bad):
            if bad in q:
                return False
        elif bad in low:
            return False
    if re.search(r"\bhc\b", q, re.I):
        return False
    has_ph = any(
        (ph in q) if re.search(r"[\u4e00-\u9fff]", ph) else bool(re.search(rf"\b{re.escape(ph)}\b", q, re.I))
        for ph in _PH_LANE_TERMS
    )
    if not has_ph:
        return False
    if not any(fr in q.lower() for fr in _FREIGHT_TERMS):
        return False
    # Alibaba English B2B queries should stay ASCII-clean
    if channel == "alibaba" and re.search(r"[\u4e00-\u9fff]", q):
        return False
    return True


def _pick_fallback_queries(channel: str, recent_queries: list[str], count: int) -> list[str]:
    pool = FALLBACK_ALIBABA_QUERIES if channel == "alibaba" else FALLBACK_FB_QUERIES
    recent_low = {q.strip().lower() for q in (recent_queries or []) if q}
    fresh = [q for q in pool if q.lower() not in recent_low]
    chosen = fresh[:count]
    for q in pool:
        if len(chosen) >= count:
            break
        if q not in chosen:
            chosen.append(q)
    return chosen[:count]


async def propose_search_queries(
    db: AsyncSession,
    settings: AppSettings,
    *,
    channel: str = "facebook",
    recent_queries: list[str] | None = None,
    count: int = 2,
) -> dict[str, Any]:
    """
    Uses Qwen 3.8 Flash to synthesize fresh, high-converting China->PH Airfreight + LCL DDP
    search queries grounded in real SQLite outcomes. Falls back cleanly if LLM is unavailable.
    """
    recent = [q.strip() for q in (recent_queries or []) if q and q.strip()][-10:]
    count = max(1, min(4, int(count)))

    res = await db.execute(
        select(Forwarder)
        .options(selectinload(Forwarder.quote))
        .order_by(Forwarder.updated_at.desc())
        .limit(80)
    )
    fwds = list(res.scalars().all())

    winners: list[str] = []
    losers: list[str] = []
    for f in fwds:
        is_ali = (f.source or "").startswith("alibaba") or "alibaba.com" in (f.website_url or "").lower()
        if channel == "alibaba" and not is_ali:
            continue
        if channel == "facebook" and is_ali:
            continue
        has_quote = bool(f.quote and (f.quote.air_rate_per_kg or f.quote.lcl_rate_per_cbm))
        if has_quote or f.state in ("COMPLETE_QUALIFIED", "COMPLETE_FLAGGED", "REQUESTING_WAREHOUSE_DETAILS", "PARTIAL_QUOTE_FOLLOWUP"):
            winners.append(f"{f.company_name} ({f.state}; note={(f.notes or '')[:70]})")
        elif f.state in ("DISQUALIFIED", "DISQUALIFIED_HARD") or f.fb_verified_freight is False:
            losers.append(f"{f.company_name} ({f.state})")

    client = _make_client(settings)
    if client is None:
        return {
            "channel": channel,
            "source": "fallback_no_key",
            "queries": _pick_fallback_queries(channel, recent, count),
            "rationale": "LLM key not configured; using curated PH-lane rotation.",
        }

    fcl_allowed = channel in ("facebook", "fb") and os.environ.get(
        "FREIGHT_FB_INCLUDE_FCL", "1"
    ).strip().lower() not in ("0", "false", "no", "off")
    system_prompt = (
        "You are a senior China-to-Philippines freight sourcing strategist for an importer in Baesa, Quezon City.\n"
        "Generate fresh, realistic search queries to discover genuine China-to-Philippines DDP forwarders.\n"
        "STRICT RULES:\n"
        "- Return ONLY valid JSON: {\"queries\": [\"...\", \"...\"], \"rationale\": \"1 short sentence\"}\n"
        + (
            "- Mix the requested queries across FCL (20ft/40ft/40HQ container), LCL consolidation per CBM, and Airfreight per kg — at least one FCL-focused and one LCL-focused query when count >= 2.\n"
            "- FCL/20ft/40ft/40HQ/container terms ARE allowed and encouraged on Facebook.\n"
            if fcl_allowed
            else "- Produce 1 Airfreight-focused query + 1 LCL/door-to-door sea cargo query.\n"
            "- NEVER include FCL, 20ft, 40ft, 40HQ, container, LED, lighting, inspection, HC, or any non-PH country.\n"
        )
        + "- MUST target China -> Philippines / Manila / Pasay / Binondo / Cebu lane (origin hubs: China, Guangzhou, Shenzhen, Yiwu, Quanzhou, Xiamen).\n"
        + (
            ""
            if fcl_allowed
            else "- NEVER include LED, lighting, inspection, HC, or any non-PH country.\n"
        )
        + (
            "- On Facebook, NEVER include LED, lighting, inspection, HC, or any non-PH country.\n"
            if fcl_allowed
            else ""
        )
        + "- Keep each query short (4-8 words), natural like what freight forwarders post on "
        f"{'Alibaba.com' if channel == 'alibaba' else 'Facebook Groups & Pages'}.\n"
        + (
            "- On Facebook, high-value direct Chinese Guangzhou/Shenzhen forwarders often name pages with bilingual/Chinese patterns like "
            "'China-Philippines DDP 国际', 'Guangzhou Supply Chain', '供应链', 'PHP/CBM', '中国到菲律宾双清专线', '整柜 海运', or 'Global Logistical' — include those styles when diversifying!\n"
            if channel in ("facebook", "fb")
            else ""
        )
        + "- Do NOT repeat any recently used query."
    )
    user_prompt = (
        f"Channel: {channel}\n"
        f"Need count: {count}\n"
        f"Recently used queries (DO NOT repeat): {json.dumps(recent)}\n"
        f"Recent winning/responsive leads: {json.dumps(winners[:8])}\n"
        f"Recent junk/disqualified leads to avoid patterns of: {json.dumps(losers[:8])}\n"
        "Output JSON now."
    )

    try:
        resp = await client.chat.completions.create(
            model=settings.llm_model or "qwen3.8-flash",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.65,
            max_tokens=220,
            extra_body={"enable_thinking": False},
        )
        raw = (resp.choices[0].message.content or "").strip()
        parsed = _extract_json_obj(raw)
        cand_qs = parsed.get("queries") if isinstance(parsed.get("queries"), list) else []
        recent_low = {q.lower() for q in recent}
        valid_qs: list[str] = []
        for q in cand_qs:
            if not isinstance(q, str):
                continue
            clean = re.sub(r"\s+", " ", q.strip())
            if validate_ai_search_query(clean, channel=channel) and clean.lower() not in recent_low:
                if clean.lower() not in {x.lower() for x in valid_qs}:
                    valid_qs.append(clean)
        if valid_qs:
            # Top up with fallback only if AI gave fewer than requested
            if len(valid_qs) < count:
                for fb_q in _pick_fallback_queries(channel, recent + valid_qs, count):
                    if len(valid_qs) >= count:
                        break
                    valid_qs.append(fb_q)
            return {
                "channel": channel,
                "source": "ai_qwen",
                "queries": valid_qs[:count],
                "rationale": str(parsed.get("rationale") or "AI-selected fresh China->PH Air/LCL queries.")[:220],
            }
    except Exception as exc:
        return {
            "channel": channel,
            "source": "fallback_error",
            "queries": _pick_fallback_queries(channel, recent, count),
            "rationale": f"AI fallback ({type(exc).__name__}); using curated PH-lane rotation.",
        }

    return {
        "channel": channel,
        "source": "fallback_filtered",
        "queries": _pick_fallback_queries(channel, recent, count),
        "rationale": "AI candidates filtered by guardrails; using curated PH-lane rotation.",
    }


def parse_ranked_ids(raw: str, valid_ids: list[int], limit: int) -> tuple[list[int], str]:
    """Safely extracts and validates LLM-ranked forwarder IDs, preserving any unmentioned valid IDs as tail."""
    parsed = _extract_json_obj(raw)
    raw_ids = parsed.get("ranked_ids") if isinstance(parsed.get("ranked_ids"), list) else []
    valid_set = set(valid_ids)
    ordered: list[int] = []
    for x in raw_ids:
        try:
            fid = int(x)
        except Exception:
            continue
        if fid in valid_set and fid not in ordered:
            ordered.append(fid)
    for fid in valid_ids:
        if fid not in ordered:
            ordered.append(fid)
    reason = str(parsed.get("top_reason") or "").strip()[:220]
    return ordered[:limit], reason


async def rank_uncontacted_leads(
    db: AsyncSession,
    settings: AppSettings,
    *,
    channel: str = "facebook",
    candidate_ids: list[int],
    limit: int = 5,
) -> dict[str, Any]:
    """
    Uses Qwen 3.8 Flash to prioritize which uncontacted leads are the strongest genuine
    China->Philippines Airfreight + LCL DDP forwarders before spending daily DM quota.
    """
    clean_ids = [int(i) for i in candidate_ids if isinstance(i, int) or str(i).isdigit()][:20]
    limit = max(1, min(15, int(limit)))
    if len(clean_ids) <= 1:
        return {
            "channel": channel,
            "source": "skip_single",
            "ranked_ids": clean_ids[:limit],
            "top_reason": "Single candidate; no AI ranking needed (0 tokens).",
        }

    res = await db.execute(select(Forwarder).where(Forwarder.id.in_(clean_ids)))
    by_id = {f.id: f for f in res.scalars().all()}
    ordered_existing = [fid for fid in clean_ids if fid in by_id]
    if len(ordered_existing) <= 1:
        return {
            "channel": channel,
            "source": "skip_single",
            "ranked_ids": ordered_existing[:limit],
            "top_reason": "Single valid candidate in DB.",
        }

    client = _make_client(settings)
    if client is None:
        return {
            "channel": channel,
            "source": "fallback_no_key",
            "ranked_ids": ordered_existing[:limit],
            "top_reason": "LLM key not configured; keeping default order.",
        }

    rows = []
    for fid in ordered_existing:
        f = by_id[fid]
        rows.append(
            {
                "id": fid,
                "name": f.company_name,
                "modes": f.service_modes or "",
                "source": f.source or "",
                "has_contact": bool(f.primary_email or f.whatsapp_number or f.wechat_id),
                "notes": (f.notes or "")[:140],
            }
        )

    system_prompt = (
        "You are a China-to-Philippines freight procurement judge.\n"
        "Rank the candidate forwarders from BEST to WORST for sending a scarce cold inquiry "
        "(cargo: unbranded lighting fixtures, China -> Baesa Quezon City PH, DDP Airfreight + LCL Sea).\n"
        "Prefer: (1) explicit China->PH/Manila DDP lane, (2) Air + LCL capability, (3) Alibaba Verified/Trade Assurance/multi-year trust OR direct Chinese Guangzhou/Shenzhen lines on Facebook (names containing 'Supply Chain', '国际', '供应链', 'PHP/CBM', 'China-Philippines DDP', 'Logistical' are HIGH-VALUE direct lines, NOT junk!), (4) real company name (demote generic/personal/non-PH/product-seller names).\n"
        "Return ONLY valid JSON: {\"ranked_ids\": [id1, id2, ...], \"top_reason\": \"1 short plain sentence explaining #1 pick\"}"
    )
    try:
        resp = await client.chat.completions.create(
            model=settings.llm_model or "qwen3.8-flash",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": f"Channel: {channel}\nCandidates:\n{json.dumps(rows, ensure_ascii=False)}"},
            ],
            temperature=0.2,
            max_tokens=200,
            extra_body={"enable_thinking": False},
        )
        raw = (resp.choices[0].message.content or "").strip()
        ranked, reason = parse_ranked_ids(raw, ordered_existing, limit=limit)
        return {
            "channel": channel,
            "source": "ai_qwen",
            "ranked_ids": ranked,
            "top_reason": reason or "AI ranked by China->PH Air/LCL DDP fit and trust signals.",
        }
    except Exception as exc:
        return {
            "channel": channel,
            "source": "fallback_error",
            "ranked_ids": ordered_existing[:limit],
            "top_reason": f"AI fallback ({type(exc).__name__}); keeping default priority.",
        }
