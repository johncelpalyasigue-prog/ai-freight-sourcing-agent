"""Unit tests for Alibaba Chat/Send button priority, <input type='submit'> support, and inbox Unread+All merge."""
import json
import sqlite3
import sys
import time
from datetime import datetime
from pathlib import Path

SCRIPTS_DIR = str(Path(__file__).resolve().parents[2] / "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import alibaba_human  # noqa: E402
from alibaba_watcher import merge_alibaba_conversations  # noqa: E402
from requeue_unsent_alibaba import requeue_unsent_alibaba  # noqa: E402


class _FakeLocator:
    def __init__(self, items):
        self._items = items

    def count(self):
        return len(self._items)

    def nth(self, idx):
        return self._items[idx]


class _FakeEl:
    def __init__(self, *, name="el", visible=True, attrs=None, text="", on_click=None):
        self.name = name
        self._visible = visible
        self._attrs = attrs or {}
        self._text = text
        self._on_click = on_click
        self.clicked = 0

    def is_visible(self):
        return self._visible

    def get_attribute(self, key):
        return self._attrs.get(key)

    def inner_text(self, timeout=0):
        return self._text

    def click(self, force=False, timeout=0):
        self.clicked += 1
        if self._on_click:
            self._on_click(force=force)

    def evaluate(self, expr):
        return self._text


class _FakeCtx:
    def __init__(self, url, mapping, right_bubbles=None):
        self.url = url
        self._mapping = mapping
        self._right_bubbles = right_bubbles or []

    def locator(self, sel):
        if sel == ".message-item-wrapper.item-right":
            return _FakeLocator(self._right_bubbles)
        return _FakeLocator(self._mapping.get(sel, []))


class _FakePage:
    def __init__(self, url, mapping, *, frames=None, right_bubbles=None):
        self.url = url
        self._mapping = mapping
        self.frames = frames or []
        self._right_bubbles = right_bubbles or []
        self.pressed = []
        self.keyboard = self

    def is_closed(self):
        return False

    def press(self, key):
        self.pressed.append(key)

    def wait_for_timeout(self, ms):
        return None

    def locator(self, sel):
        if sel == ".message-item-wrapper.item-right":
            return _FakeLocator(self._right_bubbles)
        return _FakeLocator(self._mapping.get(sel, []))


def test_find_visible_locator_prefers_chat_now_over_earlier_contact_supplier():
    contact_link = _FakeEl(name="contact_supplier", visible=True)
    chat_btn = _FakeEl(name="chat_now", visible=True)
    page = _FakePage(
        "https://ycexpress.en.alibaba.com/company_profile.html",
        {
            'a:has-text("Contact supplier")': [contact_link],
            'button:has-text("Chat now")': [chat_btn],
        },
    )
    picked = alibaba_human.find_visible_locator(page, alibaba_human.ALIBABA_CONTACT_BUTTON_SELECTORS)
    assert picked is chat_btn


def test_send_clicks_contact_supplier_submit_input_instead_of_enter(monkeypatch):
    monkeypatch.setattr(alibaba_human, "human_click_in_frame", lambda page, loc, timeout_ms=4000: True)
    box = _FakeEl(name="inquiry_box", attrs={"id": "inquiry-content"}, text="")
    page = None

    def _on_submit(force=False):
        page.url = "https://message.alibaba.com/msgsend/success.htm"

    submit_input = _FakeEl(
        name="submit_input",
        attrs={"type": "submit", "value": "Send inquiry now"},
        on_click=_on_submit,
    )
    page = _FakePage(
        "https://message.alibaba.com/msgsend/contact.htm?id=123",
        {
            "textarea#inquiry-content": [box],
            'input[type="submit"][value*="Send" i]': [submit_input],
        },
    )

    def _fake_type(_page, text):
        box._text = text

    # Simulate human_click_in_frame returning False on submit_input so direct click path triggers _on_submit
    def _click_box_only(_pg, loc, timeout_ms=4000):
        if loc is submit_input:
            loc.click()
        return True

    monkeypatch.setattr(alibaba_human, "human_click_in_frame", _click_box_only)
    ok = alibaba_human.send_alibaba_composer_message(page, page, box, "Hello DDP rates?", _fake_type)
    assert ok is True
    assert submit_input.clicked == 1
    assert "Enter" not in page.pressed


def test_send_returns_false_when_message_stays_unsubmitted_in_textarea(monkeypatch):
    monkeypatch.setattr(alibaba_human, "human_click_in_frame", lambda page, loc, timeout_ms=4000: True)
    box = _FakeEl(name="send_textarea", attrs={"class": "send-textarea"}, text="")
    send_btn = _FakeEl(name="send_btn", attrs={"class": "send-tool-button"})
    page = _FakePage(
        "https://ycexpress.en.alibaba.com/company_profile.html",
        {"button.send-tool-button": [send_btn]},
    )

    def _fake_type(_page, text):
        box._text = text

    ok = alibaba_human.send_alibaba_composer_message(page, page, box, "Unsent draft stays here", _fake_type)
    assert ok is False


def test_send_confirms_onetalk_when_bubble_appears_and_box_clears(monkeypatch):
    box = _FakeEl(name="send_textarea", attrs={"class": "send-textarea"}, text="")
    page = None

    def _on_send(force=False):
        page._right_bubbles.append(_FakeEl(name="bubble", text=box._text))
        box._text = ""

    send_btn = _FakeEl(name="send_btn", attrs={"class": "send-tool-button"}, on_click=_on_send)
    page = _FakePage(
        "https://ycexpress.en.alibaba.com/company_profile.html",
        {"button.send-tool-button": [send_btn]},
    )

    def _click_all(_pg, loc, timeout_ms=4000):
        if loc is send_btn:
            loc.click()
        return True

    monkeypatch.setattr(alibaba_human, "human_click_in_frame", _click_all)
    ok = alibaba_human.send_alibaba_composer_message(
        page, page, box, "Hello! Could you share your DDP air and LCL rates?", lambda _p, t: setattr(box, "_text", t)
    )
    assert ok is True
    assert send_btn.clicked == 1
    assert len(page._right_bubbles) == 1


def test_requeue_unsent_alibaba_resets_only_unmessaged_leads(tmp_path: Path):
    db_path = tmp_path / "freight.db"
    state_path = tmp_path / "state.json"
    today = datetime.now().strftime("%Y-%m-%d")

    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        CREATE TABLE forwarders (
            id INTEGER PRIMARY KEY,
            company_name TEXT,
            website_url TEXT,
            source TEXT,
            state TEXT,
            last_contacted_at TEXT,
            last_reply_at TEXT,
            follow_up_count INTEGER,
            next_followup_at TEXT,
            nudge_count INTEGER,
            updated_at TEXT
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE messages (
            id INTEGER PRIMARY KEY,
            forwarder_id INTEGER,
            channel TEXT,
            direction TEXT,
            created_at TEXT
        )
        """
    )
    conn.execute(
        "INSERT INTO forwarders VALUES (55, 'Honourocean Co.', 'https://szhonourocean.en.alibaba.com', 'manual', 'INITIAL_SENT', '2026-12-04 05:00:00', NULL, 0, NULL, 0, '2026-12-04')"
    )
    conn.execute(
        "INSERT INTO forwarders VALUES (69, 'Flydis Logistics', 'https://feidishi2009.en.alibaba.com', 'manual', 'INITIAL_SENT', '2026-12-07 01:22:00', NULL, 0, NULL, 0, '2026-12-07')"
    )
    conn.execute("INSERT INTO messages VALUES (1, 55, 'alibaba', 'outbound', '2026-12-04 05:00:00')")
    conn.execute("INSERT INTO messages VALUES (2, 69, 'alibaba', 'outbound', '2026-12-07 01:22:00')")
    conn.commit()
    conn.close()

    state_path.write_text(
        json.dumps(
            {
                "contacted_ids": [55, 69],
                "nudged_ids": [55],
                "daily_sent": {today: 1},
                "daily_followups": {today: 0},
                "last_idle_dm_at": time.time(),
            }
        ),
        encoding="utf-8",
    )

    # Inbox contains Honourocean (#55), does NOT contain Flydis (#69)
    dry = requeue_unsent_alibaba(
        db_path, state_path, inbox_texts=["helen peng shenzhen honourocean"], apply=False, today_str=today
    )
    assert [c["id"] for c in dry["requeued"]] == [69]

    res = requeue_unsent_alibaba(
        db_path,
        state_path,
        inbox_texts=["helen peng shenzhen honourocean"],
        apply=True,
        today_str=today,
    )
    assert res["applied"] is True
    assert res["deleted_outbound_messages"] == 1
    assert [c["id"] for c in res["requeued"]] == [69]

    conn2 = sqlite3.connect(db_path)
    s55 = conn2.execute("SELECT state, last_contacted_at FROM forwarders WHERE id=55").fetchone()
    s69 = conn2.execute("SELECT state, last_contacted_at FROM forwarders WHERE id=69").fetchone()
    conn2.close()
    assert s55 == ("INITIAL_SENT", "2026-12-04 05:00:00")
    assert s69 == ("DISCOVERED", None)

    st = json.loads(state_path.read_text(encoding="utf-8"))
    assert st["contacted_ids"] == [55]
    assert st["daily_sent"][today] == 0
    assert st["last_idle_dm_at"] == 0


def test_merge_alibaba_conversations_does_not_let_retired_unread_hide_all():
    unread_items = [
        {"idx": 0, "cid": "cid_retired_luna", "unread": 1, "full_text": "Luna Honza ask yuki"},
    ]
    all_items = [
        {"idx": 0, "cid": "cid_helen", "unread": 0, "full_text": "Helen Peng [Unread]"},
        {"idx": 1, "cid": "cid_june", "unread": 0, "full_text": "June Li Zjarun"},
        {"idx": 2, "cid": "cid_retired_luna", "unread": 1, "full_text": "Luna Honza ask yuki"},
    ]
    merged = merge_alibaba_conversations(unread_items, all_items)
    cids = [m["cid"] for m in merged]
    assert cids == ["cid_retired_luna", "cid_helen", "cid_june"]
    assert merged[1]["idx"] == 0 and merged[2]["idx"] == 1
