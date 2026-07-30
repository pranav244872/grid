"""
Full pipeline: raw SIGIR data → clean 214K-row session table.

Steps:
  1. Stream browsing_train.csv → collect only sessions with an 'add' event
  2. Count searches per session from search_train.csv
  3. Load only relevant SKU metadata from sku_to_content.csv
  4. Aggregate to one row per session with clean numeric features
  5. Output to data/processed/active_cart_sessions.csv
"""
import pandas as pd
import numpy as np
import os
import time

RAW_TRAIN = os.path.join("data", "raw", "train")
PROCESSED = os.path.join("data", "processed")
os.makedirs(PROCESSED, exist_ok=True)

CHUNK = 2_000_000

# ══════════════════════════════════════════════════════════
# PASS 1: Identify which sessions have an 'add' event
# ══════════════════════════════════════════════════════════
print("=" * 60)
print("PASS 1 — Finding active cart sessions")
print("=" * 60)
t0 = time.time()

add_sessions = set()
n = 0
for chunk in pd.read_csv(os.path.join(RAW_TRAIN, "browsing_train.csv"),
                          chunksize=CHUNK,
                          usecols=["session_id_hash", "product_action"]):
    n += len(chunk)
    mask = chunk["product_action"] == "add"
    add_sessions.update(chunk.loc[mask, "session_id_hash"].unique())
    print(f"  {n:,} rows | {len(add_sessions):,} cart sessions found", end="\r")

print(f"\nPass 1 done in {time.time()-t0:.0f}s — {len(add_sessions):,} active cart sessions identified.\n")

# ══════════════════════════════════════════════════════════
# PASS 2: Collect all events for those sessions only
# ══════════════════════════════════════════════════════════
print("=" * 60)
print("PASS 2 — Extracting events for active cart sessions only")
print("=" * 60)
t0 = time.time()

session_events = {}  # session_id -> list of (timestamp, action, sku)
n = 0
for chunk in pd.read_csv(os.path.join(RAW_TRAIN, "browsing_train.csv"),
                          chunksize=CHUNK,
                          usecols=["session_id_hash", "product_action",
                                   "product_sku_hash", "server_timestamp_epoch_ms"]):
    n += len(chunk)
    # Keep only rows belonging to active cart sessions
    filtered = chunk[chunk["session_id_hash"].isin(add_sessions)]
    
    for _, row in filtered.iterrows():
        sid = row["session_id_hash"]
        if sid not in session_events:
            session_events[sid] = {"timestamps": [], "actions": [], "skus": []}
        session_events[sid]["timestamps"].append(row["server_timestamp_epoch_ms"])
        if pd.notna(row["product_action"]):
            session_events[sid]["actions"].append(row["product_action"])
        if pd.notna(row["product_sku_hash"]):
            session_events[sid]["skus"].append(row["product_sku_hash"])
    
    print(f"  {n:,} rows scanned | {len(session_events):,} sessions collected", end="\r")

print(f"\nPass 2 done in {time.time()-t0:.0f}s — {len(session_events):,} sessions with events.\n")

# ══════════════════════════════════════════════════════════
# STEP 3: Count searches per session from search_train.csv
# ══════════════════════════════════════════════════════════
print("=" * 60)
print("STEP 3 — Counting searches per active cart session")
print("=" * 60)
t0 = time.time()

search_counts = {}
search_click_counts = {}
n = 0
for chunk in pd.read_csv(os.path.join(RAW_TRAIN, "search_train.csv"),
                          chunksize=500_000,
                          usecols=["session_id_hash", "clicked_skus_hash"]):
    n += len(chunk)
    filtered = chunk[chunk["session_id_hash"].isin(add_sessions)]
    for _, row in filtered.iterrows():
        sid = row["session_id_hash"]
        search_counts[sid] = search_counts.get(sid, 0) + 1
        if pd.notna(row["clicked_skus_hash"]):
            search_click_counts[sid] = search_click_counts.get(sid, 0) + 1
    print(f"  {n:,} search rows scanned", end="\r")

print(f"\nStep 3 done in {time.time()-t0:.0f}s — {len(search_counts):,} sessions have search data.\n")

# ══════════════════════════════════════════════════════════
# STEP 4: Load relevant SKU metadata (price_bucket, category)
# ══════════════════════════════════════════════════════════
print("=" * 60)
print("STEP 4 — Loading SKU price & category metadata")
print("=" * 60)

# Collect all SKUs seen across active sessions
all_skus = set()
for s in session_events.values():
    all_skus.update(s["skus"])

sku_df = pd.read_csv(os.path.join(RAW_TRAIN, "sku_to_content.csv"),
                      usecols=["product_sku_hash", "price_bucket", "category_hash"])
sku_df = sku_df[sku_df["product_sku_hash"].isin(all_skus)]
sku_df["price_bucket"] = pd.to_numeric(sku_df["price_bucket"], errors="coerce")
sku_price = sku_df.set_index("product_sku_hash")["price_bucket"].to_dict()
sku_category = sku_df.set_index("product_sku_hash")["category_hash"].to_dict()

print(f"Loaded metadata for {len(sku_price):,} SKUs (out of {len(all_skus):,} seen in sessions).")
print(f"SKUs with price data: {sum(1 for v in sku_price.values() if not np.isnan(v)):,}")
print()

# ══════════════════════════════════════════════════════════
# STEP 5: Aggregate to one row per session
# ══════════════════════════════════════════════════════════
print("=" * 60)
print("STEP 5 — Aggregating session-level features")
print("=" * 60)
t0 = time.time()

records = []
for sid, data in session_events.items():
    ts = data["timestamps"]
    actions = data["actions"]
    skus = data["skus"]
    
    duration_sec = round((max(ts) - min(ts)) / 1000.0, 2) if len(ts) > 1 else 0.0
    
    detail_count = actions.count("detail")
    add_count = actions.count("add")
    remove_count = actions.count("remove")
    purchase_count = actions.count("purchase")
    total_product_actions = len(actions)
    unique_skus = len(set(skus))
    
    # Price info from SKU join
    prices = [sku_price[s] for s in set(skus) if s in sku_price and not np.isnan(sku_price.get(s, np.nan))]
    avg_price_bucket = round(float(np.mean(prices)), 2) if prices else None
    max_price_bucket = int(np.max(prices)) if prices else None
    
    # Search info
    s_count = search_counts.get(sid, 0)
    s_click_count = search_click_counts.get(sid, 0)
    
    # Ground truth
    purchased = 1 if purchase_count > 0 else 0
    is_abandoned = 1 - purchased
    
    records.append({
        "session_id_hash": sid,
        "session_duration_sec": duration_sec,
        "total_product_actions": total_product_actions,
        "detail_views": detail_count,
        "add_to_cart_count": add_count,
        "remove_from_cart_count": remove_count,
        "unique_skus_viewed": unique_skus,
        "search_count": s_count,
        "search_click_count": s_click_count,
        "avg_price_bucket": avg_price_bucket,
        "max_price_bucket": max_price_bucket,
        "purchased": purchased,
        "is_abandoned": is_abandoned,
    })

df = pd.DataFrame(records)

# ══════════════════════════════════════════════════════════
# STEP 6: Summary stats & save
# ══════════════════════════════════════════════════════════
out_path = os.path.join(PROCESSED, "active_cart_sessions.csv")
df.to_csv(out_path, index=False)

print(f"\nDone in {time.time()-t0:.0f}s.")
print(f"\nSaved: {out_path}")
print(f"Shape: {df.shape[0]:,} rows × {df.shape[1]} columns")
print(f"File size: {os.path.getsize(out_path) / 1024 / 1024:.1f} MB")
print()
print("─── Class Balance ───")
print(f"Abandoned: {df['is_abandoned'].sum():,} ({df['is_abandoned'].mean()*100:.1f}%)")
print(f"Converted: {df['purchased'].sum():,} ({df['purchased'].mean()*100:.1f}%)")
print()
print("─── Feature Summary ───")
print(df.describe().round(2).to_string())
print()
print("─── Null Counts ───")
print(df.isnull().sum().to_string())
