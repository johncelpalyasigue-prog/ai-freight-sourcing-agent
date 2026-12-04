import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from fb_nudge import is_nudge_eligible
from health_watchdog import active_checkpoint_pause


def test_48h_nudge_eligibility_rules():
    now = datetime(2026, 12, 5, 10, 0, tzinfo=timezone.utc)

    # Eligible: INITIAL_SENT, >=48h ago, no reply, nudge_count=0, has fb_thread_id
    ok_fwd = {
        "state": "INITIAL_SENT",
        "last_reply_at": None,
        "nudge_count": 0,
        "fb_thread_id": "1194878150383155",
        "last_contacted_at": (now - timedelta(hours=50)).isoformat(),
    }
    assert is_nudge_eligible(ok_fwd, now_utc=now) is True

    # Too soon (<48h)
    too_soon = {**ok_fwd, "last_contacted_at": (now - timedelta(hours=24)).isoformat()}
    assert is_nudge_eligible(too_soon, now_utc=now) is False

    # Already nudged once (max 1x strict cap)
    already_nudged = {**ok_fwd, "nudge_count": 1}
    assert is_nudge_eligible(already_nudged, now_utc=now) is False

    # Already replied
    replied = {**ok_fwd, "last_reply_at": (now - timedelta(hours=10)).isoformat()}
    assert is_nudge_eligible(replied, now_utc=now) is False

    # Missing fb_thread_id / fb_page_id
    no_tid = {**ok_fwd, "fb_thread_id": None, "fb_page_id": None}
    assert is_nudge_eligible(no_tid, now_utc=now) is False

    # Silent PARTIAL_QUOTE_FOLLOWUP (we sent last message >=48h ago after their first reply -> ELIGIBLE!)
    silent_partial = {
        "state": "PARTIAL_QUOTE_FOLLOWUP",
        "last_reply_at": (now - timedelta(hours=51)).isoformat(),
        "last_contacted_at": (now - timedelta(hours=50)).isoformat(),
        "nudge_count": 0,
        "fb_thread_id": "1194878150383155",
    }
    assert is_nudge_eligible(silent_partial, now_utc=now) is True

    # PARTIAL_QUOTE_FOLLOWUP where forwarder replied AFTER our last outbound -> NOT eligible (watcher should reply!)
    pending_inbound = {
        **silent_partial,
        "last_reply_at": (now - timedelta(hours=49)).isoformat(),
    }
    assert is_nudge_eligible(pending_inbound, now_utc=now) is False


def test_watchdog_checkpoint_pause_detection(tmp_path: Path):
    st = tmp_path / "state.json"
    future = (datetime.now(timezone.utc) + timedelta(hours=6)).isoformat()
    st.write_text(json.dumps({"account_pause_until": future}), encoding="utf-8")
    assert active_checkpoint_pause(st) == future

    past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    st.write_text(json.dumps({"account_pause_until": past}), encoding="utf-8")
    assert active_checkpoint_pause(st) is None
