"""
Ultra-fast vectorized extraction of real-time / truncated session features up to the first 'add' event.

- Features: Computed ONLY from events timestamp <= first add event timestamp.
- Labels: Joined from ground-truth full-session outcome & root cause labels.
"""

import os
import time
import pandas as pd
import numpy as np

RAW_TRAIN = os.path.join("data", "raw", "train")
PROCESSED_DIR = os.path.join("data", "processed")
TAGGED_CSV = os.path.join(PROCESSED_DIR, "sessions_with_root_causes.csv")
OUTPUT_CSV = os.path.join(PROCESSED_DIR, "realtime_cart_sessions.csv")

CHUNK_SIZE = 2_000_000

def extract_truncated_sessions():
    if not os.path.exists(TAGGED_CSV):
        raise FileNotFoundError(f"Tagged CSV {TAGGED_CSV} not found. Run tag_root_causes.py first.")
        
    print("=" * 60)
    print("EXTRACTING TRUNCATED / REAL-TIME FEATURES (VECTORIZED ANTI-LEAKAGE)")
    print("=" * 60)
    
    # 1. Load target sessions and ground-truth labels
    print("[1/5] Loading tagged session targets...")
    targets_df = pd.read_csv(TAGGED_CSV, usecols=[
        'session_id_hash', 'purchased', 'is_abandoned', 
        'root_cause_id', 'root_cause_label', 'recommended_intervention'
    ])
    target_sessions = set(targets_df['session_id_hash'].unique())
    print(f"Target population: {len(target_sessions):,} active cart sessions.")
    
    # 2. Vectorized Pass 1: Find timestamp of first 'add' event per target session
    print("[2/5] Pass 1 — Finding timestamp of first 'add' event per session...")
    t0 = time.time()
    add_ts_list = []
    
    for chunk in pd.read_csv(os.path.join(RAW_TRAIN, "browsing_train.csv"),
                              chunksize=CHUNK_SIZE,
                              usecols=['session_id_hash', 'product_action', 'server_timestamp_epoch_ms']):
        
        adds = chunk[(chunk['product_action'] == 'add') & (chunk['session_id_hash'].isin(target_sessions))]
        if not adds.empty:
            min_adds = adds.groupby('session_id_hash')['server_timestamp_epoch_ms'].min().reset_index()
            add_ts_list.append(min_adds)

    first_add_df = pd.concat(add_ts_list, ignore_index=True).groupby('session_id_hash')['server_timestamp_epoch_ms'].min().reset_index()
    first_add_df.rename(columns={'server_timestamp_epoch_ms': 'first_add_ts'}, inplace=True)
    first_add_map = first_add_df.set_index('session_id_hash')['first_add_ts'].to_dict()

    print(f"Pass 1 done in {time.time()-t0:.1f}s — Mapped first 'add' timestamp for {len(first_add_map):,} sessions.")

    # 3. Vectorized Pass 2: Extract browsing events registered <= first_add_ts
    print("[3/5] Pass 2 — Extracting browsing events (timestamp <= first_add_ts)...")
    t0 = time.time()
    aggregated_browsing_chunks = []
    
    for chunk in pd.read_csv(os.path.join(RAW_TRAIN, "browsing_train.csv"),
                              chunksize=CHUNK_SIZE,
                              usecols=['session_id_hash', 'product_action', 
                                       'product_sku_hash', 'server_timestamp_epoch_ms']):
        
        filtered = chunk[chunk['session_id_hash'].isin(target_sessions)].copy()
        if filtered.empty:
            continue
            
        filtered['first_add_ts'] = filtered['session_id_hash'].map(first_add_map)
        # Vectorized filter: keep only events <= first_add_ts
        truncated = filtered[filtered['server_timestamp_epoch_ms'] <= filtered['first_add_ts']]
        if not truncated.empty:
            aggregated_browsing_chunks.append(truncated)

    print(f"Concatenating truncated browsing event logs...")
    all_truncated_browsing = pd.concat(aggregated_browsing_chunks, ignore_index=True)
    print(f"Pass 2 done in {time.time()-t0:.1f}s — Total truncated browsing events: {len(all_truncated_browsing):,}")

    # 4. Vectorized Pass 3: Extract search events registered <= first_add_ts
    print("[4/5] Step 3 — Joining search queries registered <= first_add_ts...")
    t0 = time.time()
    aggregated_search_chunks = []
    
    for chunk in pd.read_csv(os.path.join(RAW_TRAIN, "search_train.csv"),
                              chunksize=500_000,
                              usecols=['session_id_hash', 'clicked_skus_hash', 'server_timestamp_epoch_ms']):
        
        filtered = chunk[chunk['session_id_hash'].isin(target_sessions)].copy()
        if filtered.empty:
            continue
            
        filtered['first_add_ts'] = filtered['session_id_hash'].map(first_add_map)
        truncated_search = filtered[filtered['server_timestamp_epoch_ms'] <= filtered['first_add_ts']]
        if not truncated_search.empty:
            aggregated_search_chunks.append(truncated_search)

    if aggregated_search_chunks:
        all_truncated_search = pd.concat(aggregated_search_chunks, ignore_index=True)
        search_agg = all_truncated_search.groupby('session_id_hash').agg(
            search_count=('server_timestamp_epoch_ms', 'count'),
            search_click_count=('clicked_skus_hash', 'count')
        ).reset_index()
    else:
        search_agg = pd.DataFrame(columns=['session_id_hash', 'search_count', 'search_click_count'])

    print(f"Step 3 done in {time.time()-t0:.1f}s — Processed search logs.")

    # 5. Step 4: SKU metadata & Vectorized Aggregation
    print("[5/5] Step 4 — Aggregating truncated session features & joining targets...")
    t0 = time.time()
    
    # Load SKU prices
    sku_df = pd.read_csv(os.path.join(RAW_TRAIN, "sku_to_content.csv"),
                          usecols=["product_sku_hash", "price_bucket"])
    sku_df["price_bucket"] = pd.to_numeric(sku_df["price_bucket"], errors="coerce")
    sku_price_map = sku_df.set_index("product_sku_hash")["price_bucket"].to_dict()

    # Map price bucket on truncated events
    all_truncated_browsing['price_bucket'] = all_truncated_browsing['product_sku_hash'].map(sku_price_map)

    # Fast Vectorized GroupBy Aggregations
    browsing_agg = all_truncated_browsing.groupby('session_id_hash').agg(
        min_ts=('server_timestamp_epoch_ms', 'min'),
        max_ts=('server_timestamp_epoch_ms', 'max'),
        total_product_actions=('product_action', 'count'),
        detail_views=('product_action', lambda x: (x == 'detail').sum()),
        add_to_cart_count=('product_action', lambda x: (x == 'add').sum()),
        remove_from_cart_count=('product_action', lambda x: (x == 'remove').sum()),
        unique_skus_viewed=('product_sku_hash', 'nunique'),
        avg_price_bucket=('price_bucket', 'mean'),
        max_price_bucket=('price_bucket', 'max')
    ).reset_index()

    browsing_agg['session_duration_sec'] = ((browsing_agg['max_ts'] - browsing_agg['min_ts']) / 1000.0).round(2)
    browsing_agg.drop(columns=['min_ts', 'max_ts'], inplace=True)
    
    # Fill price nulls with default median 7.0
    browsing_agg['avg_price_bucket'] = browsing_agg['avg_price_bucket'].fillna(7.0).round(2)
    browsing_agg['max_price_bucket'] = browsing_agg['max_price_bucket'].fillna(7.0)

    # Merge search features
    feature_df = pd.merge(browsing_agg, search_agg, on='session_id_hash', how='left')
    feature_df['search_count'] = feature_df['search_count'].fillna(0).astype(int)
    feature_df['search_click_count'] = feature_df['search_click_count'].fillna(0).astype(int)

    # Merge with target labels
    final_df = pd.merge(feature_df, targets_df, on='session_id_hash', how='inner')
    
    final_df.to_csv(OUTPUT_CSV, index=False)
    print(f"\nDone in {time.time()-t0:.1f}s.")
    print(f"Saved leak-free dataset to: {OUTPUT_CSV}")
    print(f"Shape: {final_df.shape[0]:,} rows × {final_df.shape[1]} columns")
    print(f"File size: {os.path.getsize(OUTPUT_CSV) / 1024 / 1024:.1f} MB")
    
    return final_df

if __name__ == '__main__':
    extract_truncated_sessions()
