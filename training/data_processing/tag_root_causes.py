import os
import pandas as pd
import numpy as np

PROCESSED_DIR = os.path.join("data", "processed")
INPUT_CSV = os.path.join(PROCESSED_DIR, "active_cart_sessions.csv")
OUTPUT_CSV = os.path.join(PROCESSED_DIR, "sessions_with_root_causes.csv")

def assign_root_cause(row):
    """
    Priority-Ordered Taxonomy Logic using Dynamic Empirical Thresholds.
    
    Order of Evaluation:
      1. Explicit Cart Removal -> RC_PRICE (Explicit budget / price friction)
      2. Focused Single-Product Scrutiny -> RC_QUALITY (Repeated views on 1-3 items, long duration, no search)
      3. Comparison Shopping -> RC_COMPARISON (Searches or >=4 unique SKUs viewed)
      4. High Price Barrier -> RC_PRICE (Top price bucket >=8.0)
      5. Low-Basket Shipping Friction -> RC_DELIVERY (Low price bucket <=6.0, quick exit)
      6. Minimal Engagement -> RC_LOW_INTENT (Duration <=60s or <=2 actions)
      7. Default -> RC_GENERIC (General hesitation)
    """
    if row['is_abandoned'] == 0:
        return "RC_NONE", "Converted / Purchased", "None"
        
    duration = row['session_duration_sec']
    detail_views = row['detail_views']
    unique_skus = row['unique_skus_viewed']
    removes = row['remove_from_cart_count']
    max_price = row['max_price_bucket'] if pd.notna(row['max_price_bucket']) else 7.0
    search_count = row['search_count']
    total_actions = row.get('total_product_actions', row.get('total_events', 0))
    
    # Priority 1: Explicit Cart Removal (strongest price friction signal)
    if removes >= 1:
        return "RC_PRICE", "Price Sensitivity", "Price-drop notification & EMI suggestion"
        
    # Priority 2: Product Quality Uncertainty (Repeated detail views on 1-3 SKUs, >3 min, no search)
    if detail_views >= 5 and unique_skus <= 3 and duration >= 180 and search_count == 0:
        return "RC_QUALITY", "Product Quality Uncertainty", "Summarized customer reviews & rating breakdown"

    # Priority 3: Active Comparison Shopping (Searched or viewed >=4 distinct SKUs)
    if search_count >= 1 or unique_skus >= 4:
        return "RC_COMPARISON", "Comparison Shopping", "Product comparison widget & key feature highlight"
        
    # Priority 4: Premium Price Barrier (Max price tier >= 8.0)
    if max_price >= 8.0:
        return "RC_PRICE", "Price Sensitivity", "Price-drop notification & EMI suggestion"
        
    # Priority 5: Delivery/Shipping Concern (Low price tier <= 6.0 + low detail views + quick exit)
    if max_price <= 6.0 and detail_views <= 3 and duration > 60:
        return "RC_DELIVERY", "Delivery/Timing Concern", "Delivery reassurance message & fast shipping guarantee"
        
    # Priority 6: Low Intent / Window Shopping (Duration <=60s or <=2 total actions)
    if duration <= 60 or total_actions <= 2:
        return "RC_LOW_INTENT", "Low Intent / Casual Browsing", "Wishlist reminder (non-intrusive nudge)"
        
    # Priority 7: General / Ambiguous Hesitation
    return "RC_GENERIC", "General Hesitation", "Save cart for later & support assistant nudge"

def tag_dataset():
    if not os.path.exists(INPUT_CSV):
        raise FileNotFoundError(f"Input file {INPUT_CSV} not found. Run extract_sessions.py first.")
        
    print("=" * 60)
    print("REDEFINED TAXONOMY TAGGER (FIXED PRIORITY & BALANCED SPECTRUM)")
    print("=" * 60)
    
    df = pd.read_csv(INPUT_CSV)
    print(f"Loaded {len(df):,} sessions from {INPUT_CSV}")

    # Apply tagging function
    results = df.apply(assign_root_cause, axis=1)
    df['root_cause_id'] = [r[0] for r in results]
    df['root_cause_label'] = [r[1] for r in results]
    df['recommended_intervention'] = [r[2] for r in results]
    
    # Save tagged dataset
    df.to_csv(OUTPUT_CSV, index=False)
    print(f"Saved tagged dataset to: {OUTPUT_CSV}")
    print(f"Output dataset size: {os.path.getsize(OUTPUT_CSV) / 1024 / 1024:.1f} MB\n")
    
    # Print Distribution Analysis
    print("─── Final Root Cause Breakdown (Abandoned Sessions: 168,546) ───")
    abandoned_df = df[df['is_abandoned'] == 1]
    total_abandoned = len(abandoned_df)
    
    vc = abandoned_df['root_cause_label'].value_counts()
    for label, count in vc.items():
        pct = (count / total_abandoned) * 100
        rc_id = abandoned_df[abandoned_df['root_cause_label'] == label]['root_cause_id'].iloc[0]
        print(f"  [{rc_id:13s}] {label:32s}: {count:7,} ({pct:5.1f}%)")
        
    print(f"\nTotal Abandoned Sessions: {total_abandoned:,}\n")

    return df

if __name__ == '__main__':
    tag_dataset()
