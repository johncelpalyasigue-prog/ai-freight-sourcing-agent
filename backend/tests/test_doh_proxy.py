"""Unit tests for scripts/doh_proxy.py pure helpers."""
import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = BACKEND_DIR.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import doh_proxy  # noqa: E402


def test_needs_doh_matches_storefront_suffix_only():
    assert doh_proxy.needs_doh("hstgjwl.en.alibaba.com") is True
    assert doh_proxy.needs_doh("HSTGJWL.EN.ALIBABA.COM.") is True
    assert doh_proxy.needs_doh("www.alibaba.com") is False
    assert doh_proxy.needs_doh("en.alibaba.com.evil.test") is False
    assert doh_proxy.needs_doh("23.35.148.158") is False
    assert doh_proxy.needs_doh("") is False


def test_parse_doh_a_follows_answer_list_and_dedupes():
    payload = json.dumps(
        {
            "Status": 0,
            "Answer": [
                {"name": "hstgjwl.en.alibaba.com", "type": 5, "TTL": 86400, "data": "wildcard.en.alibaba.com.edgekey.net."},
                {"name": "wildcard.en.alibaba.com.edgekey.net", "type": 5, "TTL": 21600, "data": "e234849.a.akamaiedge.net."},
                {"name": "e234849.a.akamaiedge.net", "type": 1, "TTL": 20, "data": "23.35.148.158"},
                {"name": "e234849.a.akamaiedge.net", "type": 1, "TTL": 20, "data": "23.35.148.166"},
                {"name": "e234849.a.akamaiedge.net", "type": 1, "TTL": 20, "data": "23.35.148.158"},
                {"name": "e234849.a.akamaiedge.net", "type": 28, "TTL": 20, "data": "64:ff9b::7a02:d13a"},
                {"name": "e234849.a.akamaiedge.net", "type": 1, "TTL": 20, "data": "not-an-ip"},
            ],
        }
    ).encode("utf-8")
    ips, ttl = doh_proxy._parse_doh_a(payload)
    assert ips == ["23.35.148.158", "23.35.148.166"]
    assert ttl == 20.0


def test_parse_doh_a_empty_answers():
    ips, ttl = doh_proxy._parse_doh_a(b'{"Status": 0, "Answer": []}')
    assert ips == []
    assert ttl == 20.0


def test_split_target_handles_host_port_and_ipv6():
    assert doh_proxy._split_target("hstgjwl.en.alibaba.com:443") == ("hstgjwl.en.alibaba.com", 443)
    assert doh_proxy._split_target("[2001:db8::1]:8443") == ("2001:db8::1", 8443)
    assert doh_proxy._split_target("example.test") == ("example.test", 443)
