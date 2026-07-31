import os
import time
import pandas as pd
import numpy as np

RAW_TRAIN = os.path.join("data", "raw", "train")
PROCESSED_DIR = os.path.join("data", "processed")
TAGGED_CSV = os.path.join(PROCESSED_DIR, "sessions_with_root_causes.csv")
OUTPUT_CSV = os.path.join(PROCESSED_DIR, "realtime_cart_sessions_120s.csv")

CHUNK_SIZE = 2_000_000
WINDOW_MS = 120_000  # 120 seconds post-add observation window

def extract_truncated_sessions():
    print("=" * 60)
    print(f"EXTRACTING FEATURES (WINDOW: t_add + {WINDOW_MS/1000}s, LEAK-FREE)")
    print("=" * 60)
    
    targets_df = pd.read_csv(TAGGED_CSV, usecols=[
        'session_id_hash', 'purchased', 'is_abandoned', 
        'root_cause_id', 'root_cause_label', 'recommended_intervention'
    ])
    target_sessions = set(targets_df['session_id_hash'].unique())
    
    # Pass 1: Find first 'add' timestamp
    t0 = time.time()
    add_ts_list = []
    for chunk in pd.read_csv(os.path.join(RAW_TRAIN, "browsing_train.csv"), chunksize=CHUNK_SIZE, usecols=['session_id_hash', 'product_action', 'server_timestamp_epoch_ms']):
        adds = chunk[(chunk['product_action'] == 'add') & (chunk['session_id_hash'].isin(target_sessions))]
        if not adds.empty:
            add_ts_list.append(adds.groupby('session_id_hash')['server_timestamp_epoch_ms'].min().reset_index())

    first_add_df = pd.concat(add_ts_list, ignore_index=True).groupby('session_id_hash')['server_timestamp_epoch_ms'].min().reset_index()
    first_add_df.rename(columns={'server_timestamp_epoch_ms': 'first_add_ts'}, inplace=True)
    first_add_df['cutoff_ts'] = first_add_df['first_add_ts'] + WINDOW_MS
    cutoff_map = first_add_df.set_index('session_id_hash')['cutoff_ts'].to_dict()
    first_add_map = first_add_df.set_index('session_id_hash')['first_add_ts'].to_dict()
    print(f"Pass 1 done in {time.time()-t0:.1f}s — Mapped cutoff timestamps for {len(cutoff_map):,} sessions.")

    # Pass 2: Browsing Events Within [first_add_ts, first_add_ts + WINDOW_MS]
    t0 = time.time()
    aggregated_browsing = []
    for chunk in pd.read_csv(os.path.join(RAW_TRAIN, "browsing_train.csv"), chunksize=CHUNK_SIZE, usecols=['session_id_hash', 'product_action', 'product_sku_hash', 'server_timestamp_epoch_ms']):
        filtered = chunk[chunk['session_id_hash'].isin(target_sessions)].copy()
        if not filtered.empty:
            filtered['cutoff_ts'] = filtered['session_id_hash'].map(cutoff_map)
            filtered['first_add_ts'] = filtered['session_id_hash'].map(first_add_map)
            # Strictly post-add window: first_add_ts <= t <= first_add_ts + 120000
            truncated = filtered[
                (filtered['server_timestamp_epoch_ms'] >= filtered['first_add_ts']) &
                (filtered['server_timestamp_epoch_ms'] <= filtered['cutoff_ts'])
            ]
            if not truncated.empty:
                aggregated_browsing.append(truncated)
    all_truncated_browsing = pd.concat(aggregated_browsing, ignore_index=True)
    print(f"Pass 2 done in {time.time()-t0:.1f}s — Raw windowed events: {len(all_truncated_browsing):,}")

    # EXCLUDE PURCHASE ACTIONS TO PREVENT POST-PURCHASE SIGNAL LEAKAGE
    all_truncated_browsing = all_truncated_browsing[all_truncated_browsing['product_action'] != 'purchase']

    # Pass 3: Search Events Within [first_add_ts, first_add_ts + WINDOW_MS]
    t0 = time.time()
    aggregated_search = []
    for chunk in pd.read_csv(os.path.join(RAW_TRAIN, "search_train.csv"), chunksize=500_000, usecols=['session_id_hash', 'clicked_skus_hash', 'server_timestamp_epoch_ms']):
        filtered = chunk[chunk['session_id_hash'].isin(target_sessions)].copy()
        if not filtered.empty:
            filtered['cutoff_ts'] = filtered['session_id_hash'].map(cutoff_map)
            filtered['first_add_ts'] = filtered['session_id_hash'].map(first_add_map)
            truncated_search = filtered[
                (filtered['server_timestamp_epoch_ms'] >= filtered['first_add_ts']) &
                (filtered['server_timestamp_epoch_ms'] <= filtered['cutoff_ts'])
            ]
            if not truncated_search.empty:
                aggregated_search.append(truncated_search)

    search_agg = pd.concat(aggregated_search, ignore_index=True).groupby('session_id_hash').agg(
        search_count=('server_timestamp_epoch_ms', 'count'),
        search_click_count=('clicked_skus_hash', 'count')
    ).reset_index() if aggregated_search else pd.DataFrame(columns=['session_id_hash', 'search_count', 'search_click_count'])
    print(f"Step 3 done in {time.time()-t0:.1f}s.")

    # Step 4: Aggregate Features
    t0 = time.time()
    sku_price_map = pd.read_csv(os.path.join(RAW_TRAIN, "sku_to_content.csv"), usecols=["product_sku_hash", "price_bucket"]).set_index("product_sku_hash")["price_bucket"].to_dict()
    all_truncated_browsing['price_bucket'] = all_truncated_browsing['product_sku_hash'].map(sku_price_map)

    browsing_agg = all_truncated_browsing.groupby('session_id_hash').agg(
        min_ts=('server_timestamp_epoch_ms', 'min'), max_ts=('server_timestamp_epoch_ms', 'max'),
        total_product_actions=('product_action', 'count'),
        detail_views=('product_action', lambda x: (x == 'detail').sum()),
        add_to_cart_count=('product_action', lambda x: (x == 'add').sum()),
        remove_from_cart_count=('product_action', lambda x: (x == 'remove').sum()),
        unique_skus_viewed=('product_sku_hash', 'nunique'),
        avg_price_bucket=('price_bucket', 'mean'), max_price_bucket=('price_bucket', 'max')
    ).reset_index()

    browsing_agg['session_duration_sec'] = ((browsing_agg['max_ts'] - browsing_agg['min_ts']) / 1000.0).round(2)
    browsing_agg.drop(columns=['min_ts', 'max_ts'], inplace=True)
    browsing_agg['avg_price_bucket'] = browsing_agg['avg_price_bucket'].fillna(7.0).round(2)
    browsing_agg['max_price_bucket'] = browsing_agg['max_price_bucket'].fillna(7.0)

    feature_df = pd.merge(browsing_agg, search_agg, on='session_id_hash', how='left').fillna({'search_count': 0, 'search_click_count': 0})
    final_df = pd.merge(feature_df, targets_df, on='session_id_hash', how='inner')
    
    final_df.to_csv(OUTPUT_CSV, index=False)
    print(f"Extraction complete in {time.time()-t0:.1f}s! Saved leak-free dataset to {OUTPUT_CSV}")
    return final_df

if __name__ == '__main__':
    extract_truncated_sessions()
