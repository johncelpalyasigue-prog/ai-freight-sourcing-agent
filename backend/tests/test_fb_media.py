"""Phase 3 tests for scripts/fb_media.py: validation, dedupe, scan gating and counters."""
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
for p in (str(BACKEND_DIR), str(SCRIPTS_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

import fb_media  # noqa: E402

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 9000
JPEG_BYTES = b"\xff\xd8\xff\xe0" + b"\x00" * 9000
WEBP_BYTES = b"RIFF" + (9000).to_bytes(4, "little") + b"WEBP" + b"\x00" * 9000


class _FakeResponse:
    def __init__(self, status=200, headers=None, body=b""):
        self.status = status
        self.headers = headers if headers is not None else {"content-type": "image/png", "content-length": str(len(body))}
        self._body = body

    def body(self):
        return self._body


class _FakeRequest:
    def __init__(self, response):
        self.response = response

    def get(self, url, headers=None, timeout=None):
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


class _FakePage:
    def __init__(self, response):
        self.url = "https://www.facebook.com/examplepage"
        self.context = SimpleNamespace(request=_FakeRequest(response))


@pytest.fixture(autouse=True)
def _isolate_state(tmp_path, monkeypatch):
    monkeypatch.setattr(fb_media, "DATA_DIR", tmp_path)
    monkeypatch.setattr(fb_media, "RATE_CARD_STATE_FILE", tmp_path / "fb_rate_card_state.json")


def test_detect_image_extension_magic_bytes():
    assert fb_media.detect_image_extension(PNG_BYTES) == ".png"
    assert fb_media.detect_image_extension(JPEG_BYTES) == ".jpg"
    assert fb_media.detect_image_extension(WEBP_BYTES) == ".webp"
    assert fb_media.detect_image_extension(b"<html>not an image</html>") is None
    assert fb_media.detect_image_extension(b"short") is None


def test_download_rate_card_validates_dedupes_url_and_hash():
    page = _FakePage(_FakeResponse(200, {"content-type": "image/png", "content-length": str(len(PNG_BYTES))}, PNG_BYTES))
    first = fb_media.download_rate_card(page, "https://scontent.example/photo1.png", 5, referer="https://www.facebook.com/examplepage")
    assert first["ok"] is True
    assert first["ext"] == ".png"
    assert first["size_bytes"] == len(PNG_BYTES)
    assert len(first["sha256"]) == 64

    again = fb_media.download_rate_card(page, "https://scontent.example/photo1.png", 5)
    assert again["ok"] is False and again["reason"] == "duplicate_url"

    same_bytes = fb_media.download_rate_card(page, "https://scontent.example/photo1-copy.png", 5)
    assert same_bytes["ok"] is False and same_bytes["reason"] == "duplicate_hash"

    state = fb_media.load_rate_card_state()
    assert first["sha256"] in state["seen_hashes"]
    assert "https://scontent.example/photo1.png" in state["seen_urls"]


def test_download_rate_card_rejects_bad_content():
    html = fb_media.download_rate_card(
        _FakePage(_FakeResponse(200, {"content-type": "text/html", "content-length": "500"}, b"<html>" + b"x" * 9000)),
        "https://scontent.example/page.html",
        5,
    )
    assert html["ok"] is False and html["reason"] == "not_image_content_type"

    bad_magic = fb_media.download_rate_card(
        _FakePage(_FakeResponse(200, {"content-type": "image/png", "content-length": "9000"}, b"not-a-real-png" + b"x" * 9000)),
        "https://scontent.example/fake.png",
        5,
    )
    assert bad_magic["ok"] is False and bad_magic["reason"] == "invalid_magic"

    small = fb_media.download_rate_card(
        _FakePage(_FakeResponse(200, {"content-type": "image/png"}, b"\x89PNG\r\n\x1a\n" + b"x" * 100)),
        "https://scontent.example/tiny.png",
        5,
    )
    assert small["ok"] is False and small["reason"] == "too_small"

    too_big = fb_media.download_rate_card(
        _FakePage(_FakeResponse(200, {"content-type": "image/png", "content-length": str(fb_media.MAX_IMAGE_BYTES + 1)}, PNG_BYTES)),
        "https://scontent.example/huge.png",
        5,
    )
    assert too_big["ok"] is False and too_big["reason"] == "too_large"

    http_error = fb_media.download_rate_card(
        _FakePage(_FakeResponse(404, {"content-type": "text/html"}, b"not found")),
        "https://scontent.example/missing.png",
        5,
    )
    assert http_error["ok"] is False and http_error["reason"] == "http_404"

    err = fb_media.download_rate_card(
        _FakePage(RuntimeError("network down")),
        "https://scontent.example/error.png",
        5,
    )
    assert err["ok"] is False and err["reason"] == "download_error"


def test_scan_rate_cards_disabled_by_flag_makes_no_calls(monkeypatch):
    monkeypatch.setenv("FREIGHT_FB_RATE_CARD_SCAN", "0")
    called = []
    monkeypatch.setattr(fb_media, "collect_photo_candidates", lambda *a, **k: called.append("collect") or [])
    stats = dict(rate_card_candidates=0, photos_opened=0, rate_cards_downloaded=0, rate_cards_ocr_ok=0, rates_parsed=0, skipped=0)
    res = fb_media.scan_rate_cards_on_page(SimpleNamespace(url="https://www.facebook.com/x"), None, 1, "X", stats=stats)
    assert res["ok"] is False and res["reason"] == "scan_disabled"
    assert called == []
    assert stats["rate_cards_downloaded"] == 0


def test_scan_rate_cards_flow_counters_and_submit(monkeypatch):
    monkeypatch.setenv("FREIGHT_FB_RATE_CARD_SCAN", "1")
    monkeypatch.setattr(
        fb_media,
        "collect_photo_candidates",
        lambda page, scope="page", max_candidates=None, exclude_urls=None: [
            {"marker": "m-0", "url": "https://scontent.example/photo1.png"}
        ],
    )
    monkeypatch.setattr(
        fb_media,
        "open_photo_human",
        lambda page, cand, log_fn=None: {"ok": True, "reason": "ok", "urls": ["https://scontent.example/photo1.png"]},
    )
    monkeypatch.setattr(
        fb_media,
        "download_rate_card",
        lambda page, url, fid, referer=None: {
            "ok": True,
            "reason": "ok",
            "url": url,
            "data": PNG_BYTES,
            "size_bytes": len(PNG_BYTES),
            "sha256": "a" * 64,
            "ext": ".png",
            "content_type": "image/png",
        },
    )
    submitted = []

    def fake_submit(client, fid, filename, raw, source_kind, source_url, timeout=50.0):
        submitted.append((fid, filename, source_kind, source_url, timeout, len(raw)))
        return {
            "ok": True,
            "ocr_ok": True,
            "reason": "ok",
            "parsed_fields": {"air_rate_per_kg": "PHP 380/kg", "fcl_20ft_rate": "USD 950/20GP"},
            "service_modes": "air,fcl",
            "conflicts": [],
        }

    monkeypatch.setattr(fb_media, "submit_rate_card_scan", fake_submit)
    logs = []
    stats = dict(rate_card_candidates=0, photos_opened=0, rate_cards_downloaded=0, rate_cards_ocr_ok=0, rates_parsed=0, skipped=0)
    budget = fb_media.new_scan_budget()
    page = SimpleNamespace(url="https://www.facebook.com/ratepage")
    res = fb_media.scan_rate_cards_on_page(
        page,
        object(),
        42,
        "Rate Page",
        scope="page",
        max_photos=2,
        stats=stats,
        run_budget=budget,
        log_fn=logs.append,
        source_kind="fb_page_photo",
        source_url="https://www.facebook.com/ratepage",
    )
    assert res["ok"] is True
    assert stats == {
        "rate_card_candidates": 1,
        "photos_opened": 1,
        "rate_cards_downloaded": 1,
        "rate_cards_ocr_ok": 1,
        "rates_parsed": 2,
        "skipped": 0,
    }
    assert submitted and submitted[0][0] == 42
    assert submitted[0][2] == "fb_page_photo"
    assert submitted[0][1] == f"fbrate_42_{'a' * 12}.png"
    assert any("[RATE CARD]" in ln and "ocr=ok" in ln for ln in logs)


def test_scan_rate_cards_no_api_key_disables_further_ocr(monkeypatch):
    monkeypatch.setenv("FREIGHT_FB_RATE_CARD_SCAN", "1")
    candidates = [
        {"marker": "m-0", "url": "https://scontent.example/one.png"},
        {"marker": "m-1", "url": "https://scontent.example/two.png"},
    ]
    monkeypatch.setattr(fb_media, "collect_photo_candidates", lambda *a, **k: candidates)
    monkeypatch.setattr(
        fb_media,
        "open_photo_human",
        lambda page, cand, log_fn=None: {"ok": True, "reason": "ok", "urls": [cand["url"]]},
    )
    downloads = []

    def fake_download(page, url, fid, referer=None):
        downloads.append(url)
        return {
            "ok": True,
            "reason": "ok",
            "url": url,
            "data": PNG_BYTES,
            "size_bytes": len(PNG_BYTES),
            "sha256": str(len(downloads)) * 64,
            "ext": ".png",
            "content_type": "image/png",
        }

    monkeypatch.setattr(fb_media, "download_rate_card", fake_download)
    submits = []

    def fake_submit(*a, **k):
        submits.append(1)
        return {"ok": True, "ocr_ok": False, "reason": "no_api_key", "parsed_fields": {}, "service_modes": "air,lcl", "conflicts": []}

    monkeypatch.setattr(fb_media, "submit_rate_card_scan", fake_submit)
    logs = []
    stats = dict(rate_card_candidates=0, photos_opened=0, rate_cards_downloaded=0, rate_cards_ocr_ok=0, rates_parsed=0, skipped=0)
    budget = fb_media.new_scan_budget()
    res = fb_media.scan_rate_cards_on_page(
        SimpleNamespace(url="https://www.facebook.com/p"),
        object(),
        7,
        "NoKey Page",
        max_photos=2,
        stats=stats,
        run_budget=budget,
        log_fn=logs.append,
    )
    # Second candidate may download, but OCR is disabled after the first no_api_key response.
    assert len(submits) == 1
    assert budget["ocr_disabled"] is True
    assert stats["rate_cards_downloaded"] == len(downloads)
    assert any("ocr_unavailable reason=no_api_key" in ln for ln in logs)
    assert res["ok"] is True
