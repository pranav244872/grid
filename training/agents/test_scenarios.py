import json
import time
import os
import sys

# Ensure src root directory is in Python path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from agents.pipeline import MultiAgentPipeline

def run_test_scenarios():
    print("=" * 70)
    print("FLIPKART GRID 8.0 — MULTI-AGENT PIPELINE SCENARIO TEST SUITE")
    print("=" * 70)

    pipeline = MultiAgentPipeline()

    scenarios = [
        {
            "name": "Scenario 1: High-Price Cart Removal (Price Sensitivity)",
            "session": {
                "session_id_hash": "test_price_sensitive_user",
                "session_duration_sec": 240,
                "total_product_actions": 6,
                "detail_views": 4,
                "remove_from_cart_count": 1,
                "unique_skus_viewed": 2,
                "search_count": 1,
                "search_click_count": 1,
                "avg_price_bucket": 8.5,
                "max_price_bucket": 9.0
            }
        },
        {
            "name": "Scenario 2: Multi-SKU Searcher (Comparison Shopping)",
            "session": {
                "session_id_hash": "test_comparison_shopper",
                "session_duration_sec": 320,
                "total_product_actions": 12,
                "detail_views": 8,
                "remove_from_cart_count": 0,
                "unique_skus_viewed": 6,
                "search_count": 3,
                "search_click_count": 2,
                "avg_price_bucket": 6.0,
                "max_price_bucket": 7.0
            }
        },
        {
            "name": "Scenario 3: Single-SKU Repeated Detail Views (Quality Uncertainty Exaggerated)",
            "session": {
                "session_id_hash": "test_quality_uncertainty_user",
                "session_duration_sec": 220,
                "total_product_actions": 7,
                "detail_views": 6,
                "remove_from_cart_count": 0,
                "unique_skus_viewed": 1,
                "search_count": 0,
                "search_click_count": 0,
                "avg_price_bucket": 7.0,
                "max_price_bucket": 7.0
            }
        },
        {
            "name": "Scenario 4: Quick Exit Low-Basket Item (Delivery Concern Proxy)",
            "session": {
                "session_id_hash": "test_delivery_concern_user",
                "session_duration_sec": 90,
                "total_product_actions": 3,
                "detail_views": 2,
                "remove_from_cart_count": 0,
                "unique_skus_viewed": 1,
                "search_count": 0,
                "search_click_count": 0,
                "avg_price_bucket": 3.0,
                "max_price_bucket": 3.0
            }
        },
        {
            "name": "Scenario 5: Fast High-Intent Buyer (Organic Conversion)",
            "session": {
                "session_id_hash": "test_organic_buyer",
                "session_duration_sec": 45,
                "total_product_actions": 2,
                "detail_views": 1,
                "remove_from_cart_count": 0,
                "unique_skus_viewed": 1,
                "search_count": 0,
                "search_click_count": 0,
                "avg_price_bucket": 5.0,
                "max_price_bucket": 5.0
            }
        }
    ]

    for item in scenarios:
        print("\n" + "─" * 70)
        print(f"▶ {item['name']}")
        print("─" * 70)
        t0 = time.time()
        # Test in sensitive Demo Mode (threshold = 0.70)
        result = pipeline.run(item['session'], translate_hi=True, demo_mode=True)
        latency_ms = int((time.time() - t0) * 1000)
        result['pipeline_latency_ms'] = latency_ms
        print(json.dumps(result, indent=2, ensure_ascii=False))

if __name__ == "__main__":
    run_test_scenarios()
