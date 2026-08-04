# Flipkart GRiD 8.0: Root Cause Taxonomy & Policy Table

## 1. Overview
This document defines the official 6-class **Root Cause Taxonomy**, the priority-ordered weak-supervision rules, empirical percentile thresholds, and the ground-truth intervention policy for the Flipkart GRiD 8.0 Cart Abandonment Prediction system.

---

## 2. Priority-Ordered Taxonomy Hierarchy

Evaluation proceeds sequentially in top-down priority order. The first rule whose conditions are met assigns the Root Cause label.

| Priority | Root Cause ID | Root Cause Label | Behavioral Signal Rule & Empirical Thresholds | Defense / Rationale | Recommended Intervention |
|---|---|---|---|---|---|
| **P1** | `RC_PRICE` | **Price Sensitivity** | `remove_from_cart_count >= 1` | Explicit item removal is the strongest direct friction / budget recalculation signal. | **Price-Drop Notification & EMI Suggestion** |
| **P2** | `RC_QUALITY` | **Product Quality Uncertainty** | `detail_views >= 5` AND `unique_skus_viewed <= 3` AND `session_duration_sec >= 180` AND `search_count == 0` | Deep, repeated scrutiny on 1-3 specific products without searching signals quality hesitation or review verification. | **Summarized Customer Reviews & Rating Breakdown** |
| **P3** | `RC_COMPARISON` | **Comparison Shopping** | `search_count >= 1` OR `unique_skus_viewed >= 4` | Performing search queries or viewing 4+ distinct products signals active comparison between alternatives. | **Product Comparison Widget & Key Feature Highlight** |
| **P4** | `RC_PRICE` | **Price Sensitivity** | `max_price_bucket >= 8.0` (Top 25% price quantile) | High-ticket items introduce budget barriers even without explicit cart removals. | **Price-Drop Notification & EMI Suggestion** |
| **P5** | `RC_DELIVERY` | **Delivery/Timing Concern** | `max_price_bucket <= 6.0` AND `detail_views <= 3` AND `session_duration_sec > 60` | Low-basket items where unexpected shipping fees or delivery timelines exceed item value (Proxy Signal). | **Delivery Reassurance Message & Fast Shipping Guarantee** |
| **P6** | `RC_LOW_INTENT` | **Low Intent / Casual Browsing** | `session_duration_sec <= 60` OR `total_product_actions <= 2` | Brief visits or minimal page activity indicate casual window shopping. | **Wishlist Reminder (Non-intrusive nudge)** |
| **P7** | `RC_GENERIC` | **General Hesitation** | Default fallback for remaining abandoned sessions | Covers unclassified or subtle friction patterns. | **Save Cart for Later & Support Assistant Nudge** |

---

## 3. Empirical Class Distribution (Dataset: 168,546 Abandoned Sessions)

| Root Cause ID | Root Cause Label | Count | Share (%) | Status |
|---|---|---|---|---|
| `RC_PRICE` | Price Sensitivity | **66,104** | **39.2%** | Primary Driver |
| `RC_COMPARISON` | Comparison Shopping | **61,780** | **36.7%** | Secondary Driver |
| `RC_DELIVERY` | Delivery/Timing Concern | **14,721** | **8.7%** | Low-Basket Proxy |
| `RC_LOW_INTENT` | Low Intent / Casual Browsing | **10,698** | **6.3%** | Window Shopping |
| `RC_GENERIC` | General Hesitation | **7,772** | **4.6%** | Default Fallback |
| `RC_QUALITY` | Product Quality Uncertainty | **7,471** | **4.4%** | Deep Scrutiny |
| **Total** | **All Abandoned Carts** | **168,546** | **100.0%** | **Balanced Spectrum** |

---

## 4. Intervention Guardrail Policy

```python
if confidence_score < 0.60:
    # Trigger low-cost, non-intrusive default (avoids margin erosion)
    intervention = "Wishlist Reminder / Save Cart for Later"
    guardrail_applied = True
else:
    # Deploy high-impact taxonomy-matched intervention
    intervention = POLICY_TABLE[root_cause_id]
    guardrail_applied = False
```

---

## 5. Multi-Agent JSON Contract

### Output of Feature Agent & Classifier Pipeline:
```json
{
  "session_id_hash": "8256e7aaf7ade5e68787f3118077de97ae8eec18f47f97dec999b8016b874d10",
  "features": {
    "session_duration_sec": 1107.37,
    "total_product_actions": 4,
    "detail_views": 2,
    "add_to_cart_count": 1,
    "remove_from_cart_count": 1,
    "unique_skus_viewed": 2,
    "search_count": 1,
    "max_price_bucket": 8.0
  },
  "abandonment_probability": 0.84,
  "root_cause_id": "RC_PRICE",
  "root_cause_label": "Price Sensitivity",
  "confidence_score": 0.89
}
```

### Output of Reasoning & Recommendation Agents:
```json
{
  "session_id_hash": "8256e7aaf7ade5e68787f3118077de97ae8eec18f47f97dec999b8016b874d10",
  "abandonment_probability": "84%",
  "likely_reason": "Customer removed an item from cart and is evaluating a high-tier price product.",
  "explanation": "User performed 1 cart removal on an item in price bucket 8 after 18 minutes of browsing.",
  "recommended_intervention": "Display Price-Drop Notification & EMI Suggestion.",
  "confidence_score": "89%",
  "guardrail_applied": false
}
```
