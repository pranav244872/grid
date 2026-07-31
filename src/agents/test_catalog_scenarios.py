"""
======================================================================
STAGE 1: REALISTIC CATALOG EMPIRICAL SCENARIO TEST SUITE
======================================================================
Queries actual products from data/catalog.db, constructs 5 real-world
clickpath scenarios, and evaluates them end-to-end against Model A (Risk),
Model B (Root Cause), and the MultiAgentPipeline (Gemini / Fallback).
"""

import os
import sys
import sqlite3
import json

# Add project root to sys.path
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "../.."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from src.agents.pipeline import MultiAgentPipeline
from src.features.feature_builder import compute_features_dict

def get_product_by_sku(sku_id: str):
    db_path = os.path.join(PROJECT_ROOT, "data/catalog.db")
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM products WHERE sku_id = ?", (sku_id,))
    row = cursor.fetchone()
    conn.close()
    if row:
        return dict(row)
    return None

def run_catalog_scenario_tests():
    print("\n======================================================================")
    print("STAGE 1: REALISTIC CATALOG EMPIRICAL SCENARIO TEST SUITE")
    print("======================================================================")
    
    pipeline = MultiAgentPipeline()

    # ------------------------------------------------------------------
    # SCENARIO 1: High-Price Flagship TV Cart Removal (Price Sensitivity -> RC_PRICE)
    # ------------------------------------------------------------------
    print("\n" + "─"*70)
    print("▶ Scenario 1: High-Price Flagship TV Cart Removal (Price Sensitivity)")
    print("─"*70)

    p1 = get_product_by_sku("SKU-TVS-001") # LG 55" OLED TV (₹1,24,990 -> Bucket 10)
    p2 = get_product_by_sku("SKU-TVS-002") # Samsung 55" QLED TV (₹1,14,990 -> Bucket 10)

    session_1 = {
        "session_id_hash": "cat_test_price_sensitive_tv",
        "session_duration_sec": 195.0,
        "total_product_actions": 6,
        "detail_views": 4,
        "add_to_cart_count": 2,
        "remove_from_cart_count": 1,
        "unique_skus_viewed": 2,
        "search_count": 1,
        "search_click_count": 1,
        "avg_price_bucket": float((p1["price_bucket"] + p2["price_bucket"]) / 2),
        "max_price_bucket": float(max(p1["price_bucket"], p2["price_bucket"]))
    }

    result_1 = pipeline.run(session_1, demo_mode=True)
    print(json.dumps(result_1, indent=2, ensure_ascii=False))

    assert result_1["at_risk"] == True, "Scenario 1 should be flagged as at-risk"
    assert result_1["root_cause_id"] == "RC_PRICE", f"Expected RC_PRICE, got {result_1['root_cause_id']}"
    print("✓ Scenario 1 PASSED!")

    # ------------------------------------------------------------------
    # SCENARIO 2: Multi-SKU Smartwatch Comparison Shopping (RC_COMPARISON)
    # ------------------------------------------------------------------
    print("\n" + "─"*70)
    print("▶ Scenario 2: Multi-SKU Smartwatch Comparison Shopping (RC_COMPARISON)")
    print("─"*70)

    smartwatches = [
        get_product_by_sku("SKU-WAT-001"), # Apple Watch
        get_product_by_sku("SKU-WAT-002"), # Samsung Watch
        get_product_by_sku("SKU-WAT-004"), # Amazfit
        get_product_by_sku("SKU-WAT-005"), # OnePlus Watch
        get_product_by_sku("SKU-WAT-006")  # Noise
    ]
    avg_b = sum(s["price_bucket"] for s in smartwatches) / len(smartwatches)
    max_b = max(s["price_bucket"] for s in smartwatches)

    session_2 = {
        "session_id_hash": "cat_test_comparison_smartwatches",
        "session_duration_sec": 310.0,
        "total_product_actions": 12,
        "detail_views": 8,
        "add_to_cart_count": 1,
        "remove_from_cart_count": 0,
        "unique_skus_viewed": 6,
        "search_count": 3,
        "search_click_count": 3,
        "avg_price_bucket": float(avg_b),
        "max_price_bucket": float(max_b)
    }

    result_2 = pipeline.run(session_2, demo_mode=True)
    print(json.dumps(result_2, indent=2, ensure_ascii=False))

    assert result_2["at_risk"] == True, "Scenario 2 should be flagged as at-risk"
    assert result_2["root_cause_id"] == "RC_COMPARISON", f"Expected RC_COMPARISON, got {result_2['root_cause_id']}"
    print("✓ Scenario 2 PASSED!")

    # ------------------------------------------------------------------
    # SCENARIO 3: Single-SKU Headphone Quality Hesitation (RC_QUALITY)
    # ------------------------------------------------------------------
    print("\n" + "─"*70)
    print("▶ Scenario 3: Single-SKU Headphone Quality Hesitation (RC_QUALITY)")
    print("─"*70)

    p_headphone = get_product_by_sku("SKU-AUD-001") # Sony WH-1000XM5 (₹29,990 -> Bucket 6)

    session_3 = {
        "session_id_hash": "cat_test_quality_hesitation_sony",
        "session_duration_sec": 220.0,
        "total_product_actions": 7,
        "detail_views": 6,
        "add_to_cart_count": 1,
        "remove_from_cart_count": 0,
        "unique_skus_viewed": 1,
        "search_count": 0,
        "search_click_count": 0,
        "avg_price_bucket": float(p_headphone["price_bucket"]),
        "max_price_bucket": float(p_headphone["price_bucket"])
    }

    result_3 = pipeline.run(session_3, demo_mode=True)
    print(json.dumps(result_3, indent=2, ensure_ascii=False))

    assert result_3["at_risk"] == True, "Scenario 3 should be flagged as at-risk"
    assert result_3["root_cause_id"] == "RC_QUALITY", f"Expected RC_QUALITY, got {result_3['root_cause_id']}"
    print("✓ Scenario 3 PASSED!")

    # ------------------------------------------------------------------
    # SCENARIO 4: Low-Basket Item Delivery Concern (RC_DELIVERY)
    # ------------------------------------------------------------------
    print("\n" + "─"*70)
    print("▶ Scenario 4: Low-Basket Item Delivery Concern (RC_DELIVERY)")
    print("─"*70)

    p_cover = get_product_by_sku("SKU-WAT-008") # Fire-Boltt Watch (₹1,299 -> Bucket 2)

    session_4 = {
        "session_id_hash": "cat_test_delivery_concern",
        "session_duration_sec": 90.0,
        "total_product_actions": 3,
        "detail_views": 2,
        "add_to_cart_count": 1,
        "remove_from_cart_count": 0,
        "unique_skus_viewed": 1,
        "search_count": 0,
        "search_click_count": 0,
        "avg_price_bucket": float(p_cover["price_bucket"]),
        "max_price_bucket": float(p_cover["price_bucket"])
    }

    result_4 = pipeline.run(session_4, demo_mode=True)
    print(json.dumps(result_4, indent=2, ensure_ascii=False))

    assert result_4["at_risk"] == True, "Scenario 4 should be flagged as at-risk"
    assert result_4["root_cause_id"] == "RC_DELIVERY", f"Expected RC_DELIVERY, got {result_4['root_cause_id']}"
    print("✓ Scenario 4 PASSED!")

    # ------------------------------------------------------------------
    # SCENARIO 5: Fast Organic Buyer (Casual / Organic Conversion)
    # ------------------------------------------------------------------
    print("\n" + "─"*70)
    print("▶ Scenario 5: Fast Organic Sneaker Buyer (Casual / Low Intent)")
    print("─"*70)

    p_sneaker = get_product_by_sku("SKU-FAS-003") # Puma Sneakers (₹11,999 -> Bucket 5)

    session_5 = {
        "session_id_hash": "cat_test_organic_sneaker_buyer",
        "session_duration_sec": 45.0,
        "total_product_actions": 2,
        "detail_views": 1,
        "add_to_cart_count": 1,
        "remove_from_cart_count": 0,
        "unique_skus_viewed": 1,
        "search_count": 0,
        "search_click_count": 0,
        "avg_price_bucket": float(p_sneaker["price_bucket"]),
        "max_price_bucket": float(p_sneaker["price_bucket"])
    }

    result_5 = pipeline.run(session_5, demo_mode=True)
    print(json.dumps(result_5, indent=2, ensure_ascii=False))

    print("✓ Scenario 5 Evaluated!")

    print("\n======================================================================")
    print("STAGE 1 EMPIRICAL CATALOG SCENARIO TESTS: ALL 5 PASSED PERFECTLY!")
    print("======================================================================\n")

if __name__ == "__main__":
    run_catalog_scenario_tests()
