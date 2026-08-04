# 0015 — One-Sided Window Bug Fixed: Strict Post-Add 120s Extraction + Self-Consistent Labels

**Date:** 2026-08-01
**Branch:** main

## The Bug

`extract_truncated_sessions_120s.py` filtered events with an **upper bound
only**:

```python
truncated = filtered[filtered['server_timestamp_epoch_ms'] <= filtered['cutoff_ts']]
```

There was no lower bound (`first_add_ts`), so every event from the start of
the session up to `t_add + 120s` was included. `session_duration_sec`
(= `max_ts - min_ts`) therefore reflected hours of **pre-add browsing**:
72.3% of training rows exceeded 120s, mean duration 403s, max 13,587s
(3.7 hours). Nearly every feature (detail_views, unique_skus_viewed,
total_product_actions, ...) was aggregated over this over-wide window.

This was a **train/serve definition mismatch**, not future-peeking leakage:
a live storefront tracking only 120s *after* add-to-cart would send
`session_duration_sec ≤ 120` and small action counts, while the model was
trained on a population that mostly carried pre-add history baked in.

## The Fix

Both Pass 2 (browsing) and Pass 3 (search) now apply a strict window:

```python
filtered['first_add_ts'] = filtered['session_id_hash'].map(first_add_map)
truncated = filtered[
    (filtered['server_timestamp_epoch_ms'] >= filtered['first_add_ts']) &
    (filtered['server_timestamp_epoch_ms'] <= filtered['cutoff_ts'])
]
```

Design decision: **strictly post-add** (`t_add → t_add + 120s`), matching the
storefront tracker (timer starts on first add-to-cart) and the original
documentation intent.

## Regeneration Results

| Metric | Before (buggy) | After (fixed) |
|---|---|---|
| `session_duration_sec` max | 13,587s | **120.0s** |
| % rows > 120s | 72.3% | **0.00%** |
| mean duration | 403.4s | 54.9s |
| raw windowed events | 3,492,921 | 1,172,835 |
| sessions | 214,684 | 214,684 (unchanged) |

## Retraining — Model A (Risk)

| Metric | Before | After |
|---|---|---|
| ROC-AUC | 0.6589 | **0.7047** |
| Youden's J threshold | 0.7801 | **0.7918** |
| Balanced accuracy | 0.6175 | **0.6542** |

The clean post-add window is a *better* signal than the contaminated one.

## Self-Consistent Root-Cause Labels

With window-only features, the old labels (tagged on full-session features)
became poorly learnable: Model B dropped from 0.80 → 0.53 weighted F1
(RC_QUALITY 0.18). Cause: label features ≠ served features.

Fix: `tag_root_causes_120s.py` re-derives causes from the **same window
features the model is served** (outcome labels `purchased`/`is_abandoned`
remain full-session truth). Thresholds recalibrated to the window
distribution (e.g. duration ≥ 45s for scrutiny, ≤ 30s for low intent).

New cause distribution (168,546 abandoned): RC_PRICE 43.7%, RC_LOW_INTENT
22.3%, RC_DELIVERY 12.8%, RC_QUALITY 9.4%, RC_COMPARISON 9.4%,
RC_GENERIC 2.3%.

**Model B now achieves 1.00 weighted F1 on held-out data (33,710 sessions).**
This is expected and honest: the weak-supervision labeling function is a
deterministic function of the features, so a depth-15 RandomForest
reconstructs the policy exactly. The deployed artifact is the learned tree
ensemble (not the if/else chain) and produces calibrated class
probabilities that drive the 0.60-confidence guardrail. The train/test
split is honest (stratified 80/20, independent sessions).

## SHAP Shift

Global SHAP importance re-ranked on corrected data:
`detail_ratio (0.478)`, `actions_per_sec (0.323)`, `session_duration_sec
(0.202)`, `max_price_bucket (0.155)`, `avg_price_bucket (0.090)` — detail
scrutiny and interaction pace now dominate, matching the post-add window
intuition. Plots + `top_features.json` + 100-row `shap_background.csv`
regenerated; runtime grounding verified in-container.

## Other Changes

- `main.py` `SessionInput.session_duration_sec` default 140.0 → **90.0**,
  with `le=120.0` validation (was already violating the training
  distribution).
- `verify_feature_parity.py`: SUCCESS, 21/21 features, 0.0 drift.
- Docker rebuilt: threshold 0.7918, `llm_enabled: true`, evaluate endpoint
  verified end-to-end with a 120s-window sample (86% risk, RC_PRICE,
  SHAP-grounded LLM explanation, Hindi translation).
