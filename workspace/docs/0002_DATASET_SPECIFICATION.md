# SIGIR E-Commerce Dataset — Complete Raw Data Report

> **Source**: Coveo SIGIR 2021 E-Commerce Data Challenge  
> **Location**: Raw → `data/raw/train/` | Processed → `data/processed/`  
> **Purpose**: Foundation dataset for Flipkart GRiD 8.0 Cart Abandonment Prediction  
> **Analysis date**: 2026-07-30  

---

## 1. Raw Files (Input — used once, then archived)

| File | Rows | Size | What it is |
|---|---|---|---|
| `browsing_train.csv` | **36,079,307** | 6.37 GB | Every click, pageview, add, remove, purchase event |
| `search_train.csv` | **819,516** | 1.72 GB | Search queries with impression lists and clicks |
| `sku_to_content.csv` | **66,386** | 74.1 MB | Product catalog (price tiers, categories, embeddings) |

### What we kept from each raw file

| Raw File | What we extracted | What we threw away |
|---|---|---|
| `browsing_train.csv` | Events for the 214,684 sessions with an `add` action | 4.7M sessions (95.6%) that never touched a cart. `hashed_url` column (uninterpretable). |
| `search_train.csv` | Search count & click count per active cart session | 761K search rows belonging to non-cart sessions. `query_vector` embeddings (not human-readable, not needed for count features). |
| `sku_to_content.csv` | `price_bucket` and `category_hash` for the 53,150 SKUs seen in active cart sessions | 13,236 unused SKUs. `description_vector` and `image_vector` embeddings (50-dim dense vectors — only useful for bonus RAG features). |

---

## 2. Processed Output — The Actual Working Dataset

**File**: `data/processed/active_cart_sessions.csv`  
**Shape**: **214,684 rows × 13 columns**  
**Size**: **20.3 MB**  

One row = one shopping session that had at least one add-to-cart event.

### Column Definitions

| Column | Type | Nulls | Description |
|---|---|---|---|
| `session_id_hash` | string | 0 | Unique session identifier |
| `session_duration_sec` | float | 0 | Time between first and last event in session (seconds) |
| `total_product_actions` | int | 0 | Total count of detail + add + remove + purchase actions |
| `detail_views` | int | 0 | Number of product detail page views |
| `add_to_cart_count` | int | 0 | Number of add-to-cart events |
| `remove_from_cart_count` | int | 0 | Number of remove-from-cart events (**hesitation signal**) |
| `unique_skus_viewed` | int | 0 | Count of distinct products interacted with (**comparison signal**) |
| `search_count` | int | 0 | Number of searches performed in session |
| `search_click_count` | int | 0 | Number of search results clicked |
| `avg_price_bucket` | float | 196 | Mean price tier (1-10) of products in session |
| `max_price_bucket` | float | 196 | Highest price tier product in session |
| `purchased` | int (0/1) | 0 | 1 if session contains a purchase event |
| `is_abandoned` | int (0/1) | 0 | **Target variable**. 1 if no purchase. |

### Class Balance (Ground Truth)

| Label | Count | % |
|---|---|---|
| **Abandoned** (`is_abandoned = 1`) | 168,546 | **78.5%** |
| **Converted** (`purchased = 1`) | 46,138 | **21.5%** |

> 78.5% abandonment rate — consistent with industry benchmarks (70-80%).

### Feature Statistics

| Feature | Mean | Std | Min | 25% | Median | 75% | Max |
|---|---|---|---|---|---|---|---|
| `session_duration_sec` | 949.3 | 1066.0 | 0.0 | 230.2 | 593.7 | 1299.5 | 18,767.8 |
| `total_product_actions` | 9.6 | 10.9 | 1 | 3 | 6 | 12 | 188 |
| `detail_views` | 6.4 | 8.2 | 0 | 2 | 4 | 8 | 98 |
| `add_to_cart_count` | 1.5 | 1.2 | 1 | 1 | 1 | 2 | 51 |
| `remove_from_cart_count` | 1.4 | 5.2 | 0 | 0 | 0 | 0 | 186 |
| `unique_skus_viewed` | 4.5 | 5.1 | 1 | 1 | 3 | 5 | 88 |
| `search_count` | 0.5 | 1.2 | 0 | 0 | 0 | 1 | 56 |
| `search_click_count` | 0.2 | 0.5 | 0 | 0 | 0 | 0 | 28 |
| `avg_price_bucket` | 6.8 | 2.2 | 1.0 | 5.3 | 7.0 | 8.5 | 10.0 |
| `max_price_bucket` | 7.5 | 2.2 | 1 | 6 | 8 | 9 | 10 |

### Notable Patterns (useful for root-cause tagging)

- **75% of sessions have zero removals** — but the ones that do have removals average 1.4 per session, with outliers up to 186. Strong friction signal.
- **Median unique SKUs = 3** — most users look at a few products. Sessions with 5+ SKUs are comparison shoppers.
- **73% of sessions have zero searches** — but 57,957 sessions (27%) did search, giving us a comparison-shopping signal.
- **Price skews high** — median `avg_price_bucket` is 7.0 (above midpoint). Higher-priced items correlate with more cart friction.
- **Only 196 sessions** (~0.09%) have null price data — negligible, safe to fill with median (7.0).

---

## 3. What's NOT In This Dataset (Gaps)

| Signal Flipkart Mentions | Available? | Strategy |
|---|---|---|
| Reviews viewed count | ❌ | Synthesize: correlate with `detail_views` + noise |
| Device type (mobile/desktop) | ❌ | Synthesize or drop |
| Delivery estimate / shipping cost | ❌ | Synthesize: slight correlation to price tier |
| User demographics | ❌ | Drop — not needed for behavioral inference |
| Previous abandonment history | ❌ | Synthesize: random realistic distribution |
| **Root Cause label** | ❌ | **Tag via rule-based script** (next step) |

---

## 4. Directory Layout After Cleanup

```
grid/
├── data/
│   ├── raw/
│   │   └── train/
│   │       ├── browsing_train.csv       (6.37 GB — archive, not used at runtime)
│   │       ├── search_train.csv         (1.72 GB — archive, not used at runtime)
│   │       └── sku_to_content.csv       (74.1 MB — archive, not used at runtime)
│   └── processed/
│       └── active_cart_sessions.csv     (20.3 MB — THE working dataset, 214K rows × 13 cols)
├── docs/
│   ├── DATASET_SPECIFICATION.md         (this document)
│   └── TAXONOMY_POLICY_TABLE.md
├── src/
│   └── data_processing/
│       ├── extract_sessions.py          (produced active_cart_sessions.csv)
│       └── tag_root_causes.py           (next step: labels root causes)
└── ...
```

---

## 5. Next Step

Run `src/data_processing/tag_root_causes.py` on `active_cart_sessions.csv` to apply the 6-class root cause taxonomy and produce the final training-ready dataset.
