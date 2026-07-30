"""
Quick analysis of SIGIR raw data files to get real stats for the report.
"""
import pandas as pd
import numpy as np
import sys

print("=" * 60)
print("SIGIR E-Commerce Dataset — Raw Data Analysis")
print("=" * 60)

# ─── 1. SKU CATALOG (small, load fully) ───
print("\n\n### sku_to_content.csv ###")
sku = pd.read_csv("data/raw/train/sku_to_content.csv")
print(f"Total rows: {len(sku):,}")
print(f"Columns: {list(sku.columns)}")
print(f"\nNull counts per column:")
print(sku.isnull().sum())
print(f"\nprice_bucket stats (non-null):")
sku['price_bucket'] = pd.to_numeric(sku['price_bucket'], errors='coerce')
print(sku['price_bucket'].describe())
print(f"\nprice_bucket value distribution:")
print(sku['price_bucket'].value_counts().sort_index())
print(f"\nUnique categories: {sku['category_hash'].nunique()}")
print(f"SKUs with description_vector: {sku['description_vector'].notna().sum():,}")
print(f"SKUs with image_vector: {sku['image_vector'].notna().sum():,}")
print(f"SKUs with price_bucket: {sku['price_bucket'].notna().sum():,}")
print(f"SKUs with category_hash: {sku['category_hash'].notna().sum():,}")

# ─── 2. BROWSING EVENTS (huge, sample + streaming counts) ───
print("\n\n### browsing_train.csv ###")
# Get exact counts via streaming
event_type_counts = {}
product_action_counts = {}
session_ids = set()
total_rows = 0

for chunk in pd.read_csv("data/raw/train/browsing_train.csv", chunksize=2_000_000):
    total_rows += len(chunk)
    
    for val, cnt in chunk['event_type'].value_counts().items():
        event_type_counts[val] = event_type_counts.get(val, 0) + cnt
    
    for val, cnt in chunk['product_action'].dropna().value_counts().items():
        product_action_counts[val] = product_action_counts.get(val, 0) + cnt
    
    session_ids.update(chunk['session_id_hash'].unique())
    
    print(f"  Processed {total_rows:,} rows, {len(session_ids):,} unique sessions...", end="\r")

print(f"\nTotal rows: {total_rows:,}")
print(f"Unique sessions: {len(session_ids):,}")
print(f"\nevent_type distribution:")
for k, v in sorted(event_type_counts.items(), key=lambda x: -x[1]):
    print(f"  {k}: {v:,} ({v/total_rows*100:.1f}%)")

print(f"\nproduct_action distribution:")
for k, v in sorted(product_action_counts.items(), key=lambda x: -x[1]):
    print(f"  {k}: {v:,} ({v/total_rows*100:.1f}%)")

# Count sessions with add-to-cart
print("\n\nCounting sessions with add-to-cart events...")
add_sessions = set()
purchase_sessions = set()
remove_sessions = set()

for chunk in pd.read_csv("data/raw/train/browsing_train.csv", chunksize=2_000_000,
                          usecols=['session_id_hash', 'product_action']):
    mask_add = chunk['product_action'] == 'add'
    mask_purchase = chunk['product_action'] == 'purchase'
    mask_remove = chunk['product_action'] == 'remove'
    
    add_sessions.update(chunk.loc[mask_add, 'session_id_hash'].unique())
    purchase_sessions.update(chunk.loc[mask_purchase, 'session_id_hash'].unique())
    remove_sessions.update(chunk.loc[mask_remove, 'session_id_hash'].unique())

print(f"Sessions with at least one 'add': {len(add_sessions):,}")
print(f"Sessions with at least one 'purchase': {len(purchase_sessions):,}")
print(f"Sessions with at least one 'remove': {len(remove_sessions):,}")

abandoned = add_sessions - purchase_sessions
converted = add_sessions & purchase_sessions
print(f"\nActive cart sessions (has add): {len(add_sessions):,}")
print(f"  → Converted (add + purchase): {len(converted):,} ({len(converted)/len(add_sessions)*100:.1f}%)")
print(f"  → Abandoned (add, no purchase): {len(abandoned):,} ({len(abandoned)/len(add_sessions)*100:.1f}%)")

# ─── 3. SEARCH LOGS ───
print("\n\n### search_train.csv ###")
search_total = 0
search_sessions = set()
has_click = 0
no_click = 0

for chunk in pd.read_csv("data/raw/train/search_train.csv", chunksize=500_000,
                          usecols=['session_id_hash', 'clicked_skus_hash']):
    search_total += len(chunk)
    search_sessions.update(chunk['session_id_hash'].unique())
    has_click += chunk['clicked_skus_hash'].notna().sum()
    no_click += chunk['clicked_skus_hash'].isna().sum()
    print(f"  Processed {search_total:,} search rows...", end="\r")

print(f"\nTotal search events: {search_total:,}")
print(f"Unique sessions with searches: {len(search_sessions):,}")
print(f"Searches with a click: {has_click:,} ({has_click/search_total*100:.1f}%)")
print(f"Searches without a click: {no_click:,} ({no_click/search_total*100:.1f}%)")

overlap = add_sessions & search_sessions
print(f"\nSessions with BOTH add-to-cart AND search: {len(overlap):,}")

print("\n\n" + "=" * 60)
print("ANALYSIS COMPLETE")
print("=" * 60)
