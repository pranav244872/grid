import os
import pandas as pd

"""
Self-consistent root-cause tagging for the 120s post-add window.

Labels are re-derived from the SAME features the model will be served at
runtime (the 120s window after first add-to-cart). This closes the
train/serve mismatch that appeared when tagging on full-session features
(causes were unlearnable from window-only signals -> Model B degraded).

The outcome labels (purchased / is_abandoned) remain full-session truth.
Only the CAUSE is inferred from window features, mirroring what a real-time
agent can observe before intervening.
"""

PROCESSED_DIR = os.path.join("data", "processed")
INPUT_CSV = os.path.join(PROCESSED_DIR, "realtime_cart_sessions_120s.csv")


def assign_root_cause(row):
    if row['is_abandoned'] == 0:
        return "RC_NONE", "Converted / Purchased", "None"

    duration = row['session_duration_sec']
    detail_views = row['detail_views']
    unique_skus = row['unique_skus_viewed']
    removes = row['remove_from_cart_count']
    max_price = row['max_price_bucket'] if pd.notna(row['max_price_bucket']) else 7.0
    search_count = row['search_count']
    total_actions = row.get('total_product_actions', 0)
    same_category_ratio = row['same_category_ratio']

    unique_categories = row['unique_categories_viewed'] if 'unique_categories_viewed' in row else 1

    # Priority 1: Explicit cart removal (strongest price friction signal)
    if removes >= 1:
        return "RC_PRICE", "Price Sensitivity", "Price-drop notification & EMI suggestion"

    # Priority 2: Active Comparison Shopping (viewed >= 2 SIMILAR products — i.e. more
    # distinct products than categories). A bare search with no same-category browsing
    # is NOT comparison shopping.
    is_similar_skus = (unique_skus >= 2 and (unique_skus > unique_categories))
    if is_similar_skus:
        return "RC_COMPARISON", "Comparison Shopping", "Product comparison widget & key feature highlight"

    # Priority 3: High-ticket item (bucket >= 8) -> price friction dominates
    if max_price >= 8.0:
        return "RC_PRICE", "Price Sensitivity", "Price-drop notification & EMI suggestion"

    # Priority 4: Product Quality Uncertainty (repeated detail views, dwell >= 15s)
    if detail_views >= 2 and unique_skus <= 2 and duration >= 15 and search_count == 0:
        return "RC_QUALITY", "Product Quality Uncertainty", "Summarized customer reviews & rating breakdown"

    # Priority 5: Delivery/Shipping Concern (low price tier, dwell > 20s)
    if max_price <= 5.0 and detail_views <= 2 and duration > 20:
        return "RC_DELIVERY", "Delivery/Timing Concern", "Delivery reassurance message & fast shipping guarantee"

    # Priority 6: Low Intent / Quick Exit (quick exit <= p25, or <=1 action within 15s)
    if duration <= 7.5 or (total_actions <= 1 and duration <= 15):
        return "RC_LOW_INTENT", "Low Intent / Casual Browsing", "Wishlist reminder (non-intrusive nudge)"

    # Priority 7: General / Ambiguous Hesitation
    return "RC_GENERIC", "General Hesitation", "Save cart for later & support assistant nudge"


def tag_window_dataset():
    print("=" * 60)
    print("SELF-CONSISTENT 120s-WINDOW ROOT CAUSE TAGGER")
    print("=" * 60)

    df = pd.read_csv(INPUT_CSV)
    print(f"Loaded {len(df):,} sessions from {INPUT_CSV}")

    results = df.apply(assign_root_cause, axis=1)
    df['root_cause_id'] = [r[0] for r in results]
    df['root_cause_label'] = [r[1] for r in results]
    df['recommended_intervention'] = [r[2] for r in results]

    df.to_csv(INPUT_CSV, index=False)
    print(f"Re-tagged {INPUT_CSV}")

    abandoned_df = df[df['is_abandoned'] == 1]
    total_abandoned = len(abandoned_df)
    print(f"\n--- Root Cause Breakdown (Abandoned Sessions: {total_abandoned:,}) ---")
    vc = abandoned_df['root_cause_id'].value_counts()
    for rc_id, count in vc.items():
        print(f"  [{rc_id:13s}] {count:7,} ({count / total_abandoned * 100:5.1f}%)")

    return df


if __name__ == '__main__':
    tag_window_dataset()
