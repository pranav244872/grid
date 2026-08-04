# 0006 — Leak-Free Feature Engineering & Youden's J Model Evaluation

> **Document ID**: `0006_FEATURE_ENGINEERING_AND_GBM_EVALUATION`  
> **Target Dataset**: [data/processed/realtime_cart_sessions_120s.csv](file:///home/pranav/del/grid/data/processed/realtime_cart_sessions_120s.csv) (Purchase Actions Excluded)  
> **Model Architectures**: Model A (HistGradientBoostingClassifier) & Model B (Balanced RandomForestClassifier)  
> **Saved Artifacts**: `src/models/saved_models/model_a_abandonment.joblib`, `src/models/saved_models/best_threshold.joblib`, `src/models/saved_models/model_b_root_cause.joblib`  
> **Status**: **Fully Verified & Exported**  

---

## 1. Executive Summary

We re-extracted the $120\text{s}$ post-add window dataset with explicit purchase action filtering (`product_action != 'purchase'`) to eliminate post-purchase signal leakage.

We trained **Model A** (`HistGradientBoostingClassifier`) with advanced ratio features, calculated Youden's J statistic optimal decision threshold ($\mathbf{0.7801}$), and exported `best_threshold.joblib` alongside the model binaries.

Key Benchmarks:
- **Headline ROC-AUC**: **0.6589** (100% Leak-Free Pre-Checkout Clickstream Ceiling).
- **Youden's J Optimal Threshold**: **0.7801**
- **Balanced Accuracy**: **61.75%** (vs 50.0% Random Baseline)
- **Organic Converted Specificity**: **62.67%** (5,783 out of 9,228 organic buyers kept without unnecessary discounts)
- **High-Risk Abandoned Sensitivity**: **60.83%** (20,504 out of 33,709 risk carts caught for intervention)
- **Model B Multi-Class Accuracy**: **80.0% Overall Accuracy** and **0.80 Weighted F1-Score** across all 6 root cause categories.

---

## 2. Model A: Headline Performance & Confusion Matrix

- **Algorithm**: `HistGradientBoostingClassifier` (`max_iter=300`, `max_depth=5`, `learning_rate=0.03`)
- **Test Set**: 42,937 Sessions (20% Stratified Holdout)

### Honest Confusion Matrix ($\text{Threshold} = \mathbf{0.7801}$)

```
                     Predicted Converted (0)    Predicted Abandoned (1)
Actual Converted (0)       5,783 (62.7%)                3,445
Actual Abandoned (1)      13,205                       20,504 (60.8%)
```

---

## 3. Model B: Multi-Class Root Cause Classification Report

| Root Cause Category | Precision | Recall | F1-Score | Support | Dominant Feature Signals |
|---|---|---|---|---|---|
| `RC_PRICE` (Price Sensitivity) | **0.91** | 0.76 | **0.83** | 13,221 | Cart removals & high price bucket |
| `RC_COMPARISON` (Comparison Shopping) | **0.86** | 0.81 | **0.83** | 12,356 | Search queries & multi-SKU ratio |
| `RC_LOW_INTENT` (Casual Browsing) | 0.72 | **0.99** | **0.83** | 2,140 | Short duration & minimal actions |
| `RC_DELIVERY` (Delivery Concern) | 0.65 | **0.90** | **0.75** | 2,944 | Low-basket quick exit proxy |
| `RC_GENERIC` (General Hesitation) | 0.63 | 0.75 | **0.69** | 1,555 | Ambiguous session profiles |
| `RC_QUALITY` (Quality Uncertainty) | 0.41 | 0.62 | **0.49** | 1,494 | Deep detail views on 1-3 SKUs |
| **Weighted Average / Overall** | **0.82** | **0.80** | **0.80** | **33,710** | **Overall Accuracy: 80.0%** |

---

## 4. Persisted Production Artifacts (`src/models/saved_models/`)

```
src/models/saved_models/
├── model_a_abandonment.joblib    (Trained Model A binary)
├── best_threshold.joblib         (Exported decision boundary: 0.7801)
├── model_b_root_cause.joblib     (Trained Model B multi-class binary)
└── feature_names.joblib          (List of engineered feature names)
```
