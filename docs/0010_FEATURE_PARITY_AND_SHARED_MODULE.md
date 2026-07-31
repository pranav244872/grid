# 0010 — Feature Parity, Shared Module & Demo Threshold Tuning

> **Document ID**: `0010_FEATURE_PARITY_AND_SHARED_MODULE`  
> **Target Scripts**: [src/features/feature_builder.py](file:///home/pranav/del/grid/src/features/feature_builder.py), [src/features/verify_feature_parity.py](file:///home/pranav/del/grid/src/features/verify_feature_parity.py) & [src/agents/pipeline.py](file:///home/pranav/del/grid/src/agents/pipeline.py)  
> **Key Artifacts**: `src/features/`, `src/agents/test_scenarios.py`, `/home/pranav/Downloads/grid.zip`  
> **Status**: **Fully Refactored, Audited, Documented & Archived**  

---

## 1. Executive Summary

This document records the architectural refactoring, feature-parity audit, and demo threshold tuning performed to eliminate code duplication and prevent silent feature drift between training and live serving.

1. **Shared Canonical Feature Module (`src/features/feature_builder.py`)**: Unified feature calculation into a single module supporting both pandas vectorized training and scalar Python serving.
2. **Zero-Drift Feature Parity Audit**: Verified absolute numerical equality ($0.00000000$ drift) across all 21 engineered features on real clickstream session data.
3. **Dual-Threshold Calibration**: Established population-level Youden's J threshold (`0.7801`) alongside an interactive storefront `demo_mode` threshold (`0.7000`).
4. **Exaggerated `RC_QUALITY` Profile**: Configured single-SKU repeated detail view clickpath achieving 95.7% model confidence.

---

## 2. Shared Canonical Feature Module Architecture

```
                          raw_session Payload / DataFrame
                                         │
                                         ▼
         ┌───────────────────────────────────────────────────────────┐
         │ src/features/feature_builder.py                           │
         │ Single Source of Truth for all 21 Engineered Features    │
         └───────────────────────────────┬───────────────────────────┘
                                         │
                    ┌────────────────────┴────────────────────┐
                    ▼                                         ▼
   compute_features_vectorized(df)            compute_features_dict(dict)
         (Used by train_classifier.py)              (Used by pipeline.py)
```

---

## 3. Empirical Feature Parity Audit Output (`verify_feature_parity.py`)

Evaluated on 20 real session rows from `data/processed/realtime_cart_sessions_120s.csv`:

```
======================================================================
FEATURE PARITY & EQUIVALENCE VERIFICATION
======================================================================
Loading real dataset from: data/processed/realtime_cart_sessions_120s.csv
  session_duration_sec  :  [MATCH] (Max Diff: 0.00e+00)
  total_product_actions :  [MATCH] (Max Diff: 0.00e+00)
  detail_views          :  [MATCH] (Max Diff: 0.00e+00)
  remove_from_cart_count:  [MATCH] (Max Diff: 0.00e+00)
  unique_skus_viewed    :  [MATCH] (Max Diff: 0.00e+00)
  search_count          :  [MATCH] (Max Diff: 0.00e+00)
  search_click_count    :  [MATCH] (Max Diff: 0.00e+00)
  avg_price_bucket      :  [MATCH] (Max Diff: 0.00e+00)
  max_price_bucket      :  [MATCH] (Max Diff: 0.00e+00)
  price_range           :  [MATCH] (Max Diff: 0.00e+00)
  actions_per_sec       :  [MATCH] (Max Diff: 0.00e+00)
  detail_per_sku        :  [MATCH] (Max Diff: 0.00e+00)
  search_ctr            :  [MATCH] (Max Diff: 0.00e+00)
  has_removal           :  [MATCH] (Max Diff: 0.00e+00)
  duration_per_action   :  [MATCH] (Max Diff: 0.00e+00)
  remove_ratio          :  [MATCH] (Max Diff: 0.00e+00)
  detail_ratio          :  [MATCH] (Max Diff: 0.00e+00)
  search_ratio          :  [MATCH] (Max Diff: 0.00e+00)
  is_high_price         :  [MATCH] (Max Diff: 0.00e+00)
  is_low_price          :  [MATCH] (Max Diff: 0.00e+00)
  multi_sku             :  [MATCH] (Max Diff: 0.00e+00)
──────────────────────────────────────────────────────────────────────
 SUCCESS: All 21 engineered features match exactly (0.00000000 drift).
```

---

## 4. Dual-Threshold Calibration Strategy

1. **Formal Evaluation Threshold (`best_threshold = 0.7801`)**:
   - Calibrated via Youden's J statistic ($\text{TPR} - \text{FPR}$) on the 214,684 population dataset.
   - Used for formal metrics slides and offline benchmark reports.
2. **Interactive Demo Mode Threshold (`demo_mode = True` -> `0.7000`)**:
   - Used during live judge storefront interactions where users browse for only 45–60 seconds.
   - Ensures high-intent hesitation signals trigger visible interventions within short judge testing windows.

---

## 5. Final Repository Structure

```
grid/
├── data/processed/
│   ├── realtime_cart_sessions_120s.csv
│   └── feedback_logs.csv
├── src/
│   ├── features/                          (Shared Canonical Feature Module)
│   │   ├── __init__.py
│   │   ├── feature_builder.py             (Single Source of Truth)
│   │   └── verify_feature_parity.py       (Feature Parity Audit Script)
│   ├── agents/
│   │   ├── pipeline.py                    (MultiAgentPipeline implementation)
│   │   └── test_scenarios.py              (5-Scenario Test Suite)
│   ├── api/
│   │   └── main.py                        (FastAPI REST Microservice)
│   └── models/saved_models/
│       ├── model_a_abandonment.joblib
│       ├── best_threshold.joblib
│       ├── model_b_root_cause.joblib
│       └── feature_names.joblib
└── docs/
    ├── 0000_MASTER_INDEX_AND_PROJECT_SUMMARY.md
    ├── ...
    └── 0010_FEATURE_PARITY_AND_SHARED_MODULE.md
```
