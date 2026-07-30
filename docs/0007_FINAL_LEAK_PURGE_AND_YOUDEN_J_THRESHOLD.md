# 0007 — Post-Purchase Leak Purge & Youden's J Threshold Calibration

> **Document ID**: `0007_FINAL_LEAK_PURGE_AND_YOUDEN_J_THRESHOLD`  
> **Target Scripts**: [src/data_processing/extract_truncated_sessions_120s.py](file:///home/pranav/del/grid/src/data_processing/extract_truncated_sessions_120s.py) & [src/models/train_classifier.py](file:///home/pranav/del/grid/src/models/train_classifier.py)  
> **Key Artifacts**: [data/processed/realtime_cart_sessions_120s.csv](file:///home/pranav/del/grid/data/processed/realtime_cart_sessions_120s.csv), `src/models/saved_models/best_threshold.joblib`  
> **Status**: **Fully Corrected, Retrained & Verified**  

---

## 1. Executive Summary

This document records the final two engineering refinements made to lock the data extraction and model training pipelines prior to agent orchestration:

1. **Post-Purchase Feature Leak Purge**: Explicitly filtered out `product_action == 'purchase'` rows prior to feature aggregation in `extract_truncated_sessions_120s.py`. This eliminated a subtle post-purchase event leak present in 3.6% of converted sessions within the 120-second window.
2. **Programmatic Youden's J Threshold Export**: Updated `train_classifier.py` to programmatically calculate, evaluate, and export the optimal decision threshold (`best_threshold = 0.7801`) using Youden's J statistic ($\text{TPR} - \text{FPR}$), eliminating majority-class threshold bias.

---

## 2. Detailed Breakdown of Final Refinements

### Refinement 1: Purging Post-Purchase Actions in Feature Extraction
- **The Bug Identified**: In `extract_truncated_sessions_120s.py`, raw clickstream events were aggregated up to $t_{\text{add}} + 120\text{s}$. For 1,650 fast-converting sessions (3.6% of organic buyers), the user completed checkout within those 120 seconds. Aggregating all events meant `total_product_actions` included the `'purchase'` action itself, handing the model a post-checkout signal.
- **The Fix**: Filtered `all_truncated_browsing` to enforce `product_action != 'purchase'` prior to executing `groupby().agg()`.
- **Validation**:
  - `total_product_actions` now strictly measures pre-purchase detail page views, cart additions, and cart removals.
  - Verified clean, leak-free **Model A ROC-AUC: 0.6589**.

---

### Refinement 2: Programmatic Youden's J Threshold Export (`best_threshold.joblib`)
- **The Bug Identified**: Previous training scripts printed threshold sweeps to stdout but did not save the optimal decision boundary to disk. Live serving environments require an exported cutoff artifact to decide whether to trigger an intervention.
- **The Fix**: Programmatically calculated Youden's J statistic in `train_classifier.py`:
  $$\text{Optimal Threshold} = \arg\max ( \text{True Positive Rate} - \text{False Positive Rate} ) = \mathbf{0.7801}$$
- **Artifact Exported**: `src/models/saved_models/best_threshold.joblib`.

---

## 3. Final Model Benchmarks & Confusion Matrix

### Model A: Abandonment Risk Classifier (`HistGradientBoostingClassifier`)
- **Leak-Free ROC-AUC**: **`0.6589`**
- **Optimal Decision Threshold (Youden's J)**: **`0.7801`**
- **Balanced Accuracy**: **`61.75%`** (vs 50.0% random baseline)
- **Converted Specificity**: **`62.67%`** ($5,783 / 9,228$ organic buyers left alone without intrusive discounts)
- **Abandoned Sensitivity**: **`60.83%`** ($20,504 / 33,709$ high-risk carts captured for intervention)

#### Honest 2x2 Confusion Matrix ($\text{Threshold} = 0.7801$)

```
                     Predicted Converted (0)    Predicted Abandoned (1)
Actual Converted (0)        5,783 (62.7%)                 3,445
Actual Abandoned (1)       13,205                        20,504 (60.8%)
```

---

### Model B: Root Cause Classifier (`RandomForestClassifier`)
- **Overall Accuracy**: **`80.0%`**
- **Weighted F1-Score**: **`0.80`**
- **Precision Highlights**:
  - `RC_PRICE` (Price Sensitivity): **0.91 Precision**, **0.83 F1**
  - `RC_COMPARISON` (Comparison Shopping): **0.86 Precision**, **0.83 F1**
  - `RC_LOW_INTENT` (Casual Browsing): **0.72 Precision**, **0.99 Recall**, **0.83 F1**
  - `RC_DELIVERY` (Delivery Concern): **0.65 Precision**, **0.90 Recall**, **0.75 F1**

---

## 4. Final Directory & Saved Artifacts

```
grid/
├── data/processed/
│   ├── realtime_cart_sessions_120s.csv     (36.0 MB — Leak-free 120s window dataset)
│   └── sessions_with_root_causes.csv        (34.4 MB — Full-session weak supervision)
├── src/
│   ├── data_processing/
│   │   ├── extract_sessions.py
│   │   ├── tag_root_causes.py
│   │   └── extract_truncated_sessions_120s.py (Purchases excluded)
│   └── models/
│       ├── train_classifier.py              (HistGBM + Youden's J export)
│       └── saved_models/
│           ├── model_a_abandonment.joblib   (Trained Risk Predictor)
│           ├── model_b_root_cause.joblib    (Trained Root Cause Classifier)
│           ├── best_threshold.joblib        (Saved Youden's J threshold: 0.7801)
│           └── feature_names.joblib         (21 engineered input feature names)
└── docs/
    ├── 0000_MASTER_INDEX_AND_PROJECT_SUMMARY.md
    ├── 0001_TAXONOMY_POLICY_TABLE.md
    ├── 0002_DATASET_SPECIFICATION.md
    ├── 0003_TRUNCATED_FEATURE_EXTRACTION.md
    ├── 0004_MODEL_EVALUATION_REPORT.md
    ├── 0005_MODEL_REFACTORING_AND_CORRECTIONS.md
    ├── 0006_FEATURE_ENGINEERING_AND_GBM_EVALUATION.md
    └── 0007_FINAL_LEAK_PURGE_AND_YOUDEN_J_THRESHOLD.md
```
