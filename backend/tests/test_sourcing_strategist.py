import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.sourcing_strategist import (
    _pick_fallback_queries,
    parse_ranked_ids,
    validate_ai_search_query,
)


def test_validate_ai_search_query_guardrails():
    # Valid China -> PH queries (including Chinese direct-line Facebook patterns!)
    assert validate_ai_search_query("Guangzhou to Manila air cargo door to door", "facebook") is True
    assert validate_ai_search_query("Shenzhen to Philippines LCL DDP sea freight", "alibaba") is True
    assert validate_ai_search_query("Yiwu to Binondo cargo forwarder DDP", "facebook") is True
    assert validate_ai_search_query("China-Philippines DDP 国际", "facebook") is True
    assert validate_ai_search_query("中国到菲律宾 双清 专线", "facebook") is True
    assert validate_ai_search_query("Guangzhou Supply Chain Philippines DDP", "facebook") is True
    assert validate_ai_search_query("PHP/CBM China Philippines door to door", "facebook") is True
    # Facebook allows FCL query intents; Alibaba still bans FCL (channel-conditional).
    assert validate_ai_search_query("China to Philippines 40ft FCL container freight", "facebook") is True
    assert validate_ai_search_query("China to Manila FCL 20ft 40HQ forwarder", "facebook") is True
    assert validate_ai_search_query("中国到菲律宾 整柜 海运 双清", "facebook") is True
    assert validate_ai_search_query("China to Philippines 40ft FCL container freight", "alibaba") is False
    assert validate_ai_search_query("China to Manila FCL 20ft 40HQ forwarder", "alibaba") is False
    assert validate_ai_search_query("China to Philippines 40HQ container DDP rates", "facebook", ) is True

    # Must reject LED/lighting, HC, inspection, off-country, non-PH on both channels
    assert validate_ai_search_query("China to Manila LCL DDP lighting fixtures", "facebook") is False
    assert validate_ai_search_query("China to Philippines LED air cargo", "alibaba") is False
    assert validate_ai_search_query("China to HC warehouse Manila DDP", "facebook") is False
    assert validate_ai_search_query("China to Dubai air cargo DDP", "facebook") is False
    assert validate_ai_search_query("China to Nigeria sea freight forwarder", "facebook") is False
    assert validate_ai_search_query("China to Philippines cargo inspection service", "alibaba") is False
    # Alibaba must stay ASCII English
    assert validate_ai_search_query("中国到菲律宾 Manila air freight DDP", "alibaba") is False


def test_parse_ranked_ids_dedupes_and_preserves_tail():
    raw = '```json\n{"ranked_ids": [62, 59, 999, 62], "top_reason": "Verified Air+LCL PH lane"}\n```'
    ranked, reason = parse_ranked_ids(raw, [54, 59, 60, 62], limit=4)
    assert ranked == [62, 59, 54, 60]
    assert "Verified" in reason


def test_fallback_queries_avoid_recent():
    recent = ["Guangzhou to Manila air cargo door to door", "China to Manila LCL DDP sea freight"]
    picked = _pick_fallback_queries("facebook", recent, count=2)
    assert len(picked) == 2
    assert all(q not in recent for q in picked)
    fb_pool = _pick_fallback_queries("facebook", [], count=12)
    assert any("fcl" in q.lower() for q in fb_pool)
    ali_pool = _pick_fallback_queries("alibaba", [], count=8)
    assert all("fcl" not in q.lower() for q in ali_pool)
