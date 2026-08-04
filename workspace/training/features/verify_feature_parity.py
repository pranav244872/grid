import os
import sys
import pandas as pd
import numpy as np

# Add ai_microservice (canonical feature_builder) and this repo to sys.path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "ai_microservice")))
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from features.feature_builder import compute_features_dict, compute_features_vectorized, FEATURE_NAMES

DATA_PATH = os.path.join("data", "processed", "realtime_cart_sessions_120s.csv")

def run_feature_parity_check():
    print("=" * 70)
    print("FEATURE PARITY & EQUIVALENCE VERIFICATION")
    print("=" * 70)

    if os.path.exists(DATA_PATH):
        print(f"Loading real dataset from: {DATA_PATH}")
        df_raw = pd.read_csv(DATA_PATH, nrows=20)
    else:
        print("Using 10 synthetic test rows for feature parity check...")
        df_raw = pd.DataFrame([
            {
                "session_id_hash": f"sess_{i}",
                "session_duration_sec": 10.0 * i + 15.0,
                "total_product_actions": i + 1,
                "detail_views": i,
                "remove_from_cart_count": 1 if i % 2 == 0 else 0,
                "unique_skus_viewed": (i % 3) + 1,
                "search_count": i % 2,
                "search_click_count": (i % 2),
                "avg_price_bucket": 5.0 + (i % 5),
                "max_price_bucket": 6.0 + (i % 5),
                "unique_categories_viewed": (i % 2),
                "same_category_ratio": 0.5,
                "search_result_ctr": 0.25
            }
            for i in range(10)
        ])

    # 1. Compute vectorized features via Pandas
    df_vectorized = compute_features_vectorized(df_raw)

    # 2. Compute scalar features via Dictionary loop
    scalar_rows = []
    for _, row in df_raw.iterrows():
        feat_dict = compute_features_dict(row.to_dict())
        scalar_rows.append(feat_dict)

    df_scalar = pd.DataFrame(scalar_rows)[FEATURE_NAMES]

    # 3. Assert absolute and relative equivalence across all 21 features and all rows
    mismatches = 0
    for col in FEATURE_NAMES:
        vec_vals = df_vectorized[col].values.astype(float)
        sca_vals = df_scalar[col].values.astype(float)
        
        diff = np.abs(vec_vals - sca_vals)
        max_diff = np.max(diff)
        
        if max_diff > 1e-7:
            print(f"❌ MISMATCH in feature '{col}': Max Diff = {max_diff}")
            mismatches += 1
        else:
            print(f"  {col:<22}:  [MATCH] (Max Diff: {max_diff:.2e})")

    print("─" * 70)
    if mismatches == 0:
        print(f" SUCCESS: All {len(FEATURE_NAMES)} engineered features match exactly (0.00000000 drift).")
    else:
        raise ValueError(f"Feature parity failed with {mismatches} mismatched features!")

    # 4. Live base features are pass-through (extraction-computed, no serving-side
    #    formula to duplicate): value must survive base -> model pipeline unchanged.
    for col in ['unique_categories_viewed', 'same_category_ratio', 'search_result_ctr']:
        same = np.allclose(df_vectorized[col].values.astype(float),
                           df_raw[col].values.astype(float), atol=1e-12)
        status = "[MATCH] pass-through preserved" if same else "[FAIL] value altered!"
        print(f"  pass-through {col:<22}: {status}")
        if not same:
            raise ValueError(f"Pass-through base feature '{col}' was altered by the pipeline!")

if __name__ == "__main__":
    run_feature_parity_check()
