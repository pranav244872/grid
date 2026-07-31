"""
Live-container scenario suite: exercises ALL six root-cause paths against the
running Docker microservice (http://localhost:8000), including the new
same_category_ratio RC_COMPARISON path and the recalibrated LOW_INTENT
7.5s / 30s boundaries.

Run:  .venv/bin/python training/agents/test_live_endpoint.py
Requires: cartflip_ai_microservice container healthy.
"""

import json
import requests

BASE = "http://localhost:8000/api/evaluate_session"

def base_session(**overrides):
    s = {
        "session_id_hash": "live_test",
        "session_duration_sec": 50.0,
        "total_product_actions": 4,
        "detail_views": 1,
        "remove_from_cart_count": 0,
        "unique_skus_viewed": 2,
        "unique_categories_viewed": 1,
        "same_category_ratio": 0.5,
        "search_result_ctr": 0.0,
        "search_count": 0,
        "search_click_count": 0,
        "avg_price_bucket": 6.5,
        "max_price_bucket": 6.5,
    }
    s.update(overrides)
    return s

SCENARIOS = [
    ("S1 PRICE (removal, Priority 1)", "RC_PRICE", True,
     base_session(session_duration_sec=60, total_product_actions=4, detail_views=2,
                  remove_from_cart_count=1, unique_skus_viewed=2)),
    ("S2 QUALITY (scrutiny)", "RC_QUALITY", True,
     base_session(session_duration_sec=60, total_product_actions=4, detail_views=3,
                  unique_skus_viewed=2)),
    ("S3 COMPARISON (same_category_ratio NEW path)", "RC_COMPARISON", True,
     base_session(session_duration_sec=20, total_product_actions=12, detail_views=1,
                  unique_skus_viewed=3, unique_categories_viewed=1,
                  same_category_ratio=0.6667)),
    ("S4 COMPARISON (search)", "RC_COMPARISON", True,
     base_session(session_duration_sec=20, total_product_actions=12, detail_views=1,
                  search_count=1, search_click_count=1, search_result_ctr=0.3)),
    ("S5 DELIVERY (low basket, lingered)", "RC_DELIVERY", True,
     base_session(session_duration_sec=40, total_product_actions=3, detail_views=1,
                  avg_price_bucket=3.0, max_price_bucket=3.0)),
    ("S6 LOW_INTENT (7s < p25 quick-exit, dense)", "RC_LOW_INTENT", True,
     base_session(session_duration_sec=7.0, total_product_actions=6, detail_views=2)),
    ("S7 GENERIC (8s — just past 7.5s boundary, dense)", "RC_GENERIC", True,
     base_session(session_duration_sec=8.0, total_product_actions=6, detail_views=2)),
    ("S8 LOW_INTENT 30s-cap (act<=1) — FINDING: unreachable live", "RC_GENERIC", None,
     base_session(session_duration_sec=25.0, total_product_actions=1, detail_views=0)),
    ("S9 GENERIC (31s, 1 action — past 30s cap)", "RC_GENERIC", None,
     base_session(session_duration_sec=31.0, total_product_actions=1, detail_views=0)),
    ("S10 PRICE (premium tier >= 8)", "RC_PRICE", True,
     base_session(session_duration_sec=40, total_product_actions=3, detail_views=1,
                  avg_price_bucket=8.5, max_price_bucket=9.0)),
    ("S11 Organic (low risk, no cause)", None, None,
     base_session(session_duration_sec=90, total_product_actions=8, detail_views=4,
                  unique_skus_viewed=2, search_count=1, search_click_count=1,
                  search_result_ctr=0.25)),
]

def main():
    print("=" * 78)
    print("LIVE CONTAINER ROOT-CAUSE SCENARIO SUITE (6 classes + boundaries + guardrail)")
    print("=" * 78)
    failures = 0
    confidences = {}
    for name, expected, expect_at_risk, payload in SCENARIOS:
        payload["session_id_hash"] = name.split(" ")[0].lower()
        r = requests.post(BASE, json=payload, timeout=30)
        body = r.json()
        actual = body.get("root_cause_id")
        conf = body.get("confidence_score_raw")
        guardrail = body.get("guardrail_applied")
        at_risk = body.get("at_risk")
        status = "OK"
        if expected is not None and actual != expected:
            status = "FAIL"
        if expect_at_risk is True and at_risk is not True:
            status = "FAIL"
        if status == "FAIL":
            failures += 1
        confidences[name] = conf
        print(f"\n[{status}] {name}")
        print(f"  at_risk={at_risk}  root_cause={actual}  (expected {expected}, at_risk={expect_at_risk})  "
              f"confidence={conf:.3f}  guardrail={guardrail}")
        if status == "FAIL" or name.startswith("S6") or name.startswith("S7") or name.startswith("S8"):
            print(f"  risk_raw={body.get('abandonment_probability_raw')}  explanation: {body.get('explanation', '')[:150]}")

    print("\n" + "-" * 78)
    print("GUARDRAIL CHECK — confidence near recalibrated boundaries (mentor review):")
    for pair in [("S6 LOW_INTENT (7s < p25 quick-exit, dense)", "S7 GENERIC (8s — just past 7.5s boundary, dense)")]:
        c1, c2 = confidences.get(pair[0], 0), confidences.get(pair[1], 0)
        delta = abs(c1 - c2)
        print(f"  {pair[0].split('(')[0].strip():<8} conf={c1:.3f} | "
              f"{pair[1].split('(')[0].strip():<8} conf={c2:.3f} | boundary delta={delta:.3f}")
        if c1 > 0.999 or c2 > 0.999:
            print("    WARNING: confidence pinned near 1.0 — guardrail may be vacuous")
    print("-" * 78)
    print("RESULT:", "ALL SCENARIOS PASSED" if failures == 0 else f"{failures} SCENARIO(S) FAILED")
    return 1 if failures else 0

if __name__ == "__main__":
    raise SystemExit(main())
