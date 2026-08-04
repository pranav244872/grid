import os
import time
import ast
import pandas as pd
import numpy as np

RAW_TRAIN = os.path.join("data", "raw", "train")
PROCESSED_DIR = os.path.join("data", "processed")
TAGGED_CSV = os.path.join(PROCESSED_DIR, "sessions_with_root_causes.csv")
OUTPUT_CSV = os.path.join(PROCESSED_DIR, "realtime_cart_sessions_120s.csv")

CHUNK_SIZE = 2_000_000
WINDOW_MS = 120_000  # 120 seconds post-add observation window
REMOVE_DEDUP_GAP_MS = 5_000  # consecutive removes of same SKU within 5s = one logical removal


def load_sku_metadata():
    """Load price buckets, top-level category hashes, and description vectors."""
    t0 = time.time()
    sku = pd.read_csv(os.path.join(RAW_TRAIN, "sku_to_content.csv"),
                      usecols=["product_sku_hash", "price_bucket", "category_hash", "description_vector"])
    sku_price_map = sku.set_index("product_sku_hash")["price_bucket"].to_dict()

    # Top-level category = first segment of the '/' separated hierarchy
    cat_map = {}
    for h, cat in zip(sku["product_sku_hash"], sku["category_hash"]):
        if pd.notna(cat) and isinstance(cat, str) and "/" in cat:
            cat_map[h] = cat.split("/")[0]
    print(f"  category coverage: {len(cat_map):,} SKUs")

    vec_map = {}
    for h, v in zip(sku["product_sku_hash"], sku["description_vector"]):
        if pd.notna(v) and isinstance(v, str) and v.strip().startswith("["):
            try:
                vec_map[h] = np.asarray(ast.literal_eval(v), dtype=np.float64)
            except Exception:
                continue
    print(f"  description-vector coverage: {len(vec_map):,} SKUs")

    print(f"SKU metadata loaded in {time.time()-t0:.1f}s")
    return sku_price_map, cat_map, vec_map


def dedupe_consecutive_removes(df):
    """Collapse consecutive remove events of the same SKU within a short gap.

    SIGIR README warns: 'an action involving removing a product from the cart
    might lead to several consecutive remove events'. Without this, the
    remove_from_cart_count feature (Priority 1 in the taxonomy) is inflated.
    """
    removes = df[df['product_action'] == 'remove'].copy()
    if removes.empty:
        return df
    removes = removes.sort_values(['session_id_hash', 'product_sku_hash', 'server_timestamp_epoch_ms'])
    removes['prev_ts'] = removes.groupby(['session_id_hash', 'product_sku_hash'])['server_timestamp_epoch_ms'].shift()
    # Keep a remove only if it's the first for that (session, sku) or > 5s after the previous one
    keep = removes['prev_ts'].isna() | ((removes['server_timestamp_epoch_ms'] - removes['prev_ts']) > REMOVE_DEDUP_GAP_MS)
    dup_ids = removes.index[~keep]
    return df.drop(dup_ids)


def mean_pairwise_cosine(vectors):
    """Mean pairwise cosine similarity of a list of unit-normalized vectors."""
    n = len(vectors)
    if n < 2:
        return 0.5  # neutral: no evidence of comparison
    V = np.vstack(vectors)
    norms = np.linalg.norm(V, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    V = V / norms
    sims = V @ V.T
    iu = np.triu_indices(n, k=1)
    return float(sims[iu].mean())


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

    # Deduplicate consecutive same-SKU removes (README-documented artifact)
    all_truncated_browsing = dedupe_consecutive_removes(all_truncated_browsing)
    print(f"  after remove dedup: {len(all_truncated_browsing):,} events")

    # Pass 3: Search Events Within [first_add_ts, first_add_ts + WINDOW_MS]
    t0 = time.time()
    aggregated_search = []
    for chunk in pd.read_csv(os.path.join(RAW_TRAIN, "search_train.csv"), chunksize=500_000, usecols=['session_id_hash', 'clicked_skus_hash', 'product_skus_hash', 'server_timestamp_epoch_ms']):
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

    if aggregated_search:
        all_truncated_search = pd.concat(aggregated_search, ignore_index=True)
        def _list_len(x):
            if pd.isna(x) or not isinstance(x, str):
                return 0
            try:
                return len(ast.literal_eval(x))
            except Exception:
                return 0
        all_truncated_search['results_shown'] = all_truncated_search['product_skus_hash'].apply(_list_len)
        all_truncated_search['results_clicked'] = all_truncated_search['clicked_skus_hash'].apply(_list_len)
        search_agg = all_truncated_search.groupby('session_id_hash').agg(
            search_count=('server_timestamp_epoch_ms', 'count'),
            search_click_count=('clicked_skus_hash', 'count'),
            results_shown_sum=('results_shown', 'sum'),
            results_clicked_sum=('results_clicked', 'sum')
        ).reset_index()
    else:
        search_agg = pd.DataFrame(columns=['session_id_hash', 'search_count', 'search_click_count',
                                           'results_shown_sum', 'results_clicked_sum'])
    print(f"Pass 3 done in {time.time()-t0:.1f}s.")

    # Step 4: Aggregate Features
    t0 = time.time()
    sku_price_map, cat_map, vec_map = load_sku_metadata()
    all_truncated_browsing['price_bucket'] = all_truncated_browsing['product_sku_hash'].map(sku_price_map)
    all_truncated_browsing['top_category'] = all_truncated_browsing['product_sku_hash'].map(cat_map)

    browsing_agg = all_truncated_browsing.groupby('session_id_hash').agg(
        min_ts=('server_timestamp_epoch_ms', 'min'), max_ts=('server_timestamp_epoch_ms', 'max'),
        total_product_actions=('product_action', 'count'),
        detail_views=('product_action', lambda x: (x == 'detail').sum()),
        add_to_cart_count=('product_action', lambda x: (x == 'add').sum()),
        remove_from_cart_count=('product_action', lambda x: (x == 'remove').sum()),
        unique_skus_viewed=('product_sku_hash', 'nunique'),
        unique_categories_viewed=('top_category', 'nunique'),
        avg_price_bucket=('price_bucket', 'mean'), max_price_bucket=('price_bucket', 'max')
    ).reset_index()

    # avg_product_similarity (TRAINING-ONLY validation column, NOT a model feature):
    #   mean pairwise cosine of description vectors of viewed SKUs; 0.5 neutral when < 2 vectors.
    # same_category_ratio (LIVE base feature): computed over KNOWN-category SKUs only (K),
    #   so sessions with missing category metadata are NOT silently inflated toward
    #   "same category". Neutral 0.5 when K < 2 (no category evidence).
    sku_sets = all_truncated_browsing.groupby('session_id_hash')['product_sku_hash'].unique()
    sim_scores = {}
    ratio_scores = {}
    for sid, skus in sku_sets.items():
        vecs = [vec_map[s] for s in skus if s in vec_map]
        sim_scores[sid] = mean_pairwise_cosine(vecs)
        known = [s for s in skus if s in cat_map]
        k = len(known)
        if k >= 2:
            ratio_scores[sid] = round(1.0 - len({cat_map[s] for s in known}) / k, 4)
        else:
            ratio_scores[sid] = 0.5
    browsing_agg['avg_product_similarity'] = browsing_agg['session_id_hash'].map(sim_scores).fillna(0.5).round(4)
    browsing_agg['same_category_ratio'] = browsing_agg['session_id_hash'].map(ratio_scores).round(4)

    browsing_agg['session_duration_sec'] = ((browsing_agg['max_ts'] - browsing_agg['min_ts']) / 1000.0).round(2)
    browsing_agg.drop(columns=['min_ts', 'max_ts'], inplace=True)
    browsing_agg['avg_price_bucket'] = browsing_agg['avg_price_bucket'].fillna(7.0).round(2)
    browsing_agg['max_price_bucket'] = browsing_agg['max_price_bucket'].fillna(7.0)
    browsing_agg['unique_categories_viewed'] = browsing_agg['unique_categories_viewed'].fillna(0)

    feature_df = pd.merge(browsing_agg, search_agg, on='session_id_hash', how='left')
    feature_df['search_count'] = feature_df['search_count'].fillna(0)
    feature_df['search_click_count'] = feature_df['search_click_count'].fillna(0)
    feature_df['results_shown_sum'] = feature_df['results_shown_sum'].fillna(0)
    feature_df['results_clicked_sum'] = feature_df['results_clicked_sum'].fillna(0)
    # search_result_ctr: engagement with result sets (clicked / shown), 0 when no searches
    feature_df['search_result_ctr'] = np.where(
        feature_df['results_shown_sum'] > 0,
        (feature_df['results_clicked_sum'] / feature_df['results_shown_sum']).round(4),
        0.0
    )
    feature_df.drop(columns=['results_shown_sum', 'results_clicked_sum'], inplace=True)

    final_df = pd.merge(feature_df, targets_df, on='session_id_hash', how='inner')
    final_df.to_csv(OUTPUT_CSV, index=False)
    print(f"Extraction complete in {time.time()-t0:.1f}s! Saved leak-free dataset to {OUTPUT_CSV}")
    return final_df


if __name__ == '__main__':
    extract_truncated_sessions()
