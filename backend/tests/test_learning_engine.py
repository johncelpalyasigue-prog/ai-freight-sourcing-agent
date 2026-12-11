"""Unit tests for the Obsidian-Native 4-Loop Learning Engine."""
from __future__ import annotations

import sqlite3
from pathlib import Path

from app.services.learning_engine import (
    AUTO_BEGIN,
    AUTO_END,
    add_active_rule,
    add_custom_blocked_term,
    approve_pending_rule,
    compute_roi_metrics,
    load_active_learned_rules,
    load_custom_blocked_terms,
    refresh_playbook_auto_block,
)
from app.services.message_diversity import pick_recipe


SAMPLE_PLAYBOOK = f"""---
title: Learned Playbook
---

# Learned Playbook

> Note: Everything outside inline `<!-- BEGIN AUTO -->` / `<!-- END AUTO -->` markers is human-owned.

## Active Learned Rules (Human-Approved — Live in Every Reply)
- If a forwarder asks for a photo or packing list, state unbranded indoor LED fixtures with no fixed PO yet.
- Never mention HC warehouse by name in any chat.

## Custom Blocked Groups / Keywords (Human-Maintained — Live in Harvester)
- fake scam cargo group

{AUTO_BEGIN}
## Live ROI & Pending Human Review
### Pending Human Review
1. Ask forwarders for volumetric divisor (5000 vs 6000) whenever airfreight is quoted.
2. Confirm minimum CBM threshold for LCL shipments.
### Daily Learning Log
- `2026-12-02` — Previous day log.
{AUTO_END}

## Footer Notes (Human)
Keep this footer untouched forever.
"""


def test_load_active_rules_filters_forbidden_and_ignores_auto_block(tmp_path: Path):
    pb = tmp_path / "Learned Playbook.md"
    pb.write_text(SAMPLE_PLAYBOOK, encoding="utf-8")

    rules = load_active_learned_rules(pb)
    assert len(rules) == 1
    assert "unbranded indoor LED" in rules[0]
    # Forbidden rule mentioning HC is filtered out automatically
    assert all("hc" not in r.lower() for r in rules)
    # Pending suggestions inside AUTO_BEGIN..AUTO_END must NEVER leak into live rules
    assert all("volumetric divisor" not in r.lower() for r in rules)


def test_refresh_auto_block_preserves_human_sections(tmp_path: Path):
    pb = tmp_path / "Learned Playbook.md"
    pb.write_text(SAMPLE_PLAYBOOK, encoding="utf-8")

    roi = {
        "totals": {"active": 18, "contacted": 4, "replied": 4, "quoted_air": 3, "quoted_lcl": 3, "disqualified": 24},
        "groups": [{"source": "FB Group: China to PH", "leads": 10, "contacted": 4, "replied": 3, "quoted": 3, "rejected": 0}],
        "styles": {"direct_importer": {"sent": 4, "replied": 3}},
    }
    pending = refresh_playbook_auto_block(
        playbook_path=pb,
        roi=roi,
        new_suggestions=[
            "Always confirm Guangzhou vs Shenzhen warehouse cutoff days.",
            "Mention HC warehouse for faster delivery.",  # must be rejected by safety filter!
        ],
        daily_note="Unit test refresh",
    )

    updated = pb.read_text(encoding="utf-8")
    assert "Keep this footer untouched forever." in updated
    assert "fake scam cargo group" in updated
    assert "Always confirm Guangzhou vs Shenzhen warehouse cutoff days." in pending
    assert all("hc" not in p.lower() for p in pending)
    assert "FB Group: China to PH" in updated


def test_approve_pending_and_add_rule_and_block(tmp_path: Path):
    pb = tmp_path / "Learned Playbook.md"
    pb.write_text(SAMPLE_PLAYBOOK, encoding="utf-8")

    ok, approved = approve_pending_rule(1, pb)
    assert ok is True
    assert "volumetric divisor" in approved.lower()

    rules = load_active_learned_rules(pb)
    assert any("volumetric divisor" in r.lower() for r in rules)

    # Hard safety lock still blocks HC rules, while allowing cargo inspection rules
    ok_bad, msg_bad = add_active_rule("Always mention HC warehouse in every reply.", pb)
    assert ok_bad is False
    assert "safety lock" in msg_bad.lower()

    ok_insp, _ = add_active_rule("Always ask if cargo inspection is free or paid.", pb)
    assert ok_insp is True

    # Add custom blocked keyword
    ok_blk, blk = add_custom_blocked_term("Air China Promo", pb)
    assert ok_blk is True
    assert "air china promo" in load_custom_blocked_terms(pb)


def test_compute_roi_metrics_and_weighted_pick_recipe(tmp_path: Path):
    db = tmp_path / "test.db"
    conn = sqlite3.connect(db)
    conn.execute(
        """
        CREATE TABLE forwarders (
            id INTEGER PRIMARY KEY, company_name TEXT, source TEXT, state TEXT,
            notes TEXT, last_contacted_at TEXT, last_reply_at TEXT
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE quotes (
            id INTEGER PRIMARY KEY, forwarder_id INTEGER,
            air_rate_per_kg TEXT, lcl_rate_per_cbm TEXT, compliance_score INTEGER
        )
        """
    )
    conn.execute(
        "INSERT INTO forwarders VALUES (1, 'YC Logistics', 'facebook', 'REQUESTING_WAREHOUSE_DETAILS', 'FB Group: China PH Air | verified', '2026-12-03', '2026-12-03')"
    )
    conn.execute(
        "INSERT INTO forwarders VALUES (2, 'Spam Blog', 'google', 'DISQUALIFIED_HARD', 'blog', NULL, NULL)"
    )
    conn.execute("INSERT INTO quotes VALUES (1, 1, 'PHP 300/kg', 'PHP 7200/CBM', 65)")
    conn.commit()
    conn.close()

    logf = tmp_path / "live.log"
    logf.write_text(
        "[14:00:00] Drafted unique msg for YC Logistics (style=direct_importer, sim=0.05)\n",
        encoding="utf-8",
    )
    weights_f = tmp_path / "weights.json"

    roi = compute_roi_metrics(db_path=db, log_path=logf, style_weights_path=weights_f)
    assert roi["totals"]["active"] == 1
    assert roi["totals"]["disqualified"] == 1
    assert roi["totals"]["quoted_air"] == 1
    assert roi["styles"]["direct_importer"] == {"sent": 1, "replied": 1}
    assert roi["style_weights"]["direct_importer"] == 4.0
    assert weights_f.exists()

    # Weighted recipe selection runs cleanly without error
    recipe = pick_recipe("YC Logistics", language="en", style_weights=roi["style_weights"])
    assert recipe["id"] in {"direct_importer", "short_casual_chat", "conversational_question_first"}
