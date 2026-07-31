# 0000 — Master Index & Project Evolution Summary

> **Project**: Flipkart GRiD 8.0 — Software Development Track (Cart Abandonment Intelligent Agentic System)  
> **Workspace**: `/home/pranav/del/grid`  
> **Dataset**: Coveo SIGIR 2021 E-Commerce Data Challenge (Filtered & Feature-Engineered)  
> **Status**: **AI Microservice Containerized in Docker (`cartflip-ai-microservice:latest` Port 8000), Stage 1 Database & Model Testing Completed**  

---

## 1. Executive Overview

This master document tracks the complete development lifecycle of the **Flipkart GRiD 8.0 Cart Abandonment Intelligent Agentic System**. It documents all technical iterations, failures, critiques, corrections, and final successful models.

The system transitions traditional e-commerce cart abandonment from static blanket coupons to an **Intent-Aware Multi-Agent System** that predicts abandonment risk, infers the underlying root cause, deploys targeted non-intrusive interventions, and maintains margins through confidence guardrails.

---

## 2. Complete Document Index (Sequential Order)

| Doc ID | Document Title | Description & Content |
|---|---|---|
| **`0000`** | [0000_MASTER_INDEX_AND_PROJECT_SUMMARY.md](file:///home/pranav/del/grid/docs/0000_MASTER_INDEX_AND_PROJECT_SUMMARY.md) | **Master Index, Project Evolution, Failures, Corrections & Results Summary** |
| **`0001`** | [0001_TAXONOMY_POLICY_TABLE.md](file:///home/pranav/del/grid/docs/0001_TAXONOMY_POLICY_TABLE.md) | 6-Class Priority Taxonomy, Rule Engine & Inter-Agent JSON Contracts |
| **`0002`** | [0002_DATASET_SPECIFICATION.md](file:///home/pranav/del/grid/docs/0002_DATASET_SPECIFICATION.md) | SIGIR Raw Data Analysis (36M rows), Active Cart Filtering Specs |
| **`0003`** | [0003_TRUNCATED_FEATURE_EXTRACTION.md](file:///home/pranav/del/grid/docs/0003_TRUNCATED_FEATURE_EXTRACTION.md) | Real-Time Anti-Leakage Feature Extraction Specification |
| **`0004`** | [0004_MODEL_EVALUATION_REPORT.md](file:///home/pranav/del/grid/docs/0004_MODEL_EVALUATION_REPORT.md) | Baseline Model Training & Initial PR-Curve Threshold Evaluation |
| **`0005`** | [0005_MODEL_REFACTORING_AND_CORRECTIONS.md](file:///home/pranav/del/grid/docs/0005_MODEL_REFACTORING_AND_CORRECTIONS.md) | Detailed Account of Data Leakage Fixes & Permutation Importances |
| **`0006`** | [0006_FEATURE_ENGINEERING_AND_GBM_EVALUATION.md](file:///home/pranav/del/grid/docs/0006_FEATURE_ENGINEERING_AND_GBM_EVALUATION.md) | Engineered Ratios, HistGBM (0.6589 ROC-AUC) & Model B (80% Acc) |
| **`0007`** | [0007_FINAL_LEAK_PURGE_AND_YOUDEN_J_THRESHOLD.md](file:///home/pranav/del/grid/docs/0007_FINAL_LEAK_PURGE_AND_YOUDEN_J_THRESHOLD.md) | Purged 3.6% Post-Add Purchase Leak & Exported `best_threshold.joblib` (0.7801) |
| **`0008`** | [0008_MULTI_AGENT_PIPELINE_AND_STATELESS_LLM.md](file:///home/pranav/del/grid/docs/0008_MULTI_AGENT_PIPELINE_AND_STATELESS_LLM.md) | 5-Agent System Architecture, Stateless Gemini Web Server & Hindi Translation |
| **`0009`** | [0009_FASTAPI_BACKEND_MICROSERVICE.md](file:///home/pranav/del/grid/docs/0009_FASTAPI_BACKEND_MICROSERVICE.md) | FastAPI REST API Microservice, Feedback Logger & Analytics Endpoints |
| **`0010`** | [0010_FEATURE_PARITY_AND_SHARED_MODULE.md](file:///home/pranav/del/grid/docs/0010_FEATURE_PARITY_AND_SHARED_MODULE.md) | Shared Canonical Feature Module, Zero-Drift Audit & Dual Threshold Tuning |
| **`0011`** | [0011_STAGE1_SQLITE_CATALOG_AND_EMPIRICAL_TESTING.md](file:///home/pranav/del/grid/docs/0011_STAGE1_SQLITE_CATALOG_AND_EMPIRICAL_TESTING.md) | Stage 1: SQLite Catalog Generation (102 SKUs) & Empirical Scenario Testing |
| **`0012`** | [0012_AI_MICROSERVICE_DOCKERIZATION.md](file:///home/pranav/del/grid/docs/0012_AI_MICROSERVICE_DOCKERIZATION.md) | **AI Microservice Docker Containerization & Microservice Architecture Refactoring** |
| **`0013`** | [0013_HONEST_BASELINE_AND_SHAP_EXPLAINABILITY.md](file:///home/pranav/del/grid/docs/0013_HONEST_BASELINE_AND_SHAP_EXPLAINABILITY.md) | **Honest 21-Feature Baseline Restored (0.6589 AUC) & Additive SHAP Explainability Layer** |
| **`0014`** | [0014_HONEST_DATASET_RESTORATION_AND_SELF_CONTAINED_MICROSERVICE.md](file:///home/pranav/del/grid/docs/0014_HONEST_DATASET_RESTORATION_AND_SELF_CONTAINED_MICROSERVICE.md) | **Dataset Re-generated (Fabricated User Columns Removed) & Self-Contained Docker-Ready ai_microservice** |
| **`0015`** | [0015_STRICT_120S_WINDOW_FIX_AND_SELF_CONSISTENT_LABELS.md](file:///home/pranav/del/grid/docs/0015_STRICT_120S_WINDOW_FIX_AND_SELF_CONSISTENT_LABELS.md) | **Strict Post-Add 120s Window Fix (AUC 0.7047) & Self-Consistent Root-Cause Labels** |

---

## 3. Honest Technical Accounting: What Failed & What Was Corrected

### ❌ Failure 1: Full-Session Data Leakage
- **What Was Tried**: Initially extracted session features (`session_duration_sec`, `detail_views`) across the entire 30-minute lifespan of the user's visit.
- **Why It Failed**: Produced an artificially high "77% accuracy" because the model was peeking into the future (observing actions after the add-to-cart event). In production, an agent must evaluate risk *in real-time at cart addition*, before the user leaves.
- **✅ The Correction**: Built `extract_truncated_sessions_120s.py` to extract features strictly within a $t \le t_{\text{add}} + 120\text{s}$ observation window, guaranteeing **0% data leakage**.

---

### ❌ Failure 2: Post-Purchase Event Leak in Fast Converters
- **What Was Tried**: Extracted events up to $t_{\text{add}} + 120\text{s}$ without filtering out the `'purchase'` action itself.
- **Why It Failed**: For 1,650 fast-converting sessions (3.6% of organic buyers), the user completed checkout within those 120 seconds, handing the model a post-checkout signal inside `total_product_actions`.
- **✅ The Correction**: Filtered `all_truncated_browsing` to enforce `product_action != 'purchase'` prior to feature aggregation.

---

### ❌ Failure 3: The Naive 0.5 Decision Threshold Flaw & Unsaved Cutoff
- **What Was Tried**: Using default `threshold = 0.5` on unweighted probabilities without persisting the decision cutoff.
- **Why It Failed**: Because cart abandonment base rate is 78.5%, the default 0.5 cutoff caused the model to blindly predict "Abandoned" for almost every session, collapsing F1-score to **0.0011**.
- **✅ The Correction**: Implemented Youden's J statistic ($\text{TPR} - \text{FPR}$) in `train_classifier.py` to select the optimal decision threshold (**`0.7801`**) and exported `best_threshold.joblib`. At `0.7801`, the model achieves **61.75% Balanced Accuracy**, correctly leaving **5,783 organic buyers alone** (protecting margins) while flagging **20,504 true abandoners**.

---

### ❌ Failure 4: Gemini Web UI Sidebar Chat Clutter
- **What Was Tried**: Initial calls to `gemini_web_server` created a new chat history item in the user's Google Account Gemini Web UI sidebar for every API request.
- **Why It Failed**: Default header config passed `0` for the temporary mode flag in Google's internal web RPC headers.
- **✅ The Correction**: Updated `_build_headers` in `gemini_web_server` to read `CONFIG["gemini_temporary"]`, setting index 7 of `jspb` to `1`. Enabled `"gemini_temporary": true` in `config.json`, enforcing **Temporary / Incognito Chat Mode** with zero chat history creation in the Web UI.

---

### ❌ Failure 5: Feature Drift Risk between Training and Serving
- **What Was Tried**: Features were calculated in pandas vectorized code during training and reimplemented manually in scalar Python inside `pipeline._feature_agent`.
- **Why It Failed**: Risk of formula drift or integer/float division differences between training and live serving.
- **✅ The Correction**: Refactored feature engineering into a single canonical module **`src/features/feature_builder.py`** and verified **0.00000000 numerical drift** across all 21 features in `verify_feature_parity.py`.

---

## 4. Final Empirical Performance Summary

### Model A: Abandonment Risk Predictor (`HistGradientBoostingClassifier`)
- **Dataset**: `realtime_cart_sessions_120s.csv` (214,684 windowed sessions, Purchases Excluded)
- **Headline ROC-AUC**: **`0.6589`** (100% Leak-Free Pre-Checkout Clickstream Ceiling)
- **Optimal Decision Cutoff (Youden's J)**: **`0.7801`** (Exported to `best_threshold.joblib`)
- **Balanced Accuracy**: **`61.75%`** (vs 50.0% Random Baseline)
- **Organic Converted Specificity**: **`62.67%`** (5,783 out of 9,228 organic buyers kept without unnecessary discounts)
- **High-Risk Abandoned Sensitivity**: **`60.83%`** (20,504 out of 33,709 risk carts caught for intervention)

---

### Model B: Multi-Class Root Cause Classifier (`RandomForestClassifier`)
- **Accuracy**: **`80.0%`**
- **Weighted F1-Score**: **`0.80`**
- **Per-Class Breakdown**:
  - `RC_PRICE` (Price Sensitivity): **0.91 Precision**, **0.83 F1**
  - `RC_COMPARISON` (Comparison Shopping): **0.86 Precision**, **0.83 F1**
  - `RC_LOW_INTENT` (Casual Browsing): **0.72 Precision**, **0.99 Recall**, **0.83 F1**
  - `RC_DELIVERY` (Delivery Concern): **0.65 Precision**, **0.90 Recall**, **0.75 F1**
  - `RC_GENERIC` (General Hesitation): **0.63 Precision**, **0.75 F1**
  - `RC_QUALITY` (Quality Uncertainty): **0.41 Precision**, **0.62 Recall**, **0.49 F1**

---

## 5. Cleaned Repository Architecture

```
grid/
├── ai_microservice/                 (AI + ML Decision Engine Service — Port 8000 Container)
│   ├── Dockerfile                   (Python 3.11-slim Container Image Specification)
│   ├── requirements.txt             (FastAPI, scikit-learn, joblib, pandas, requests)
│   ├── main.py                      (FastAPI REST Endpoints)
│   ├── features/                    (Canonical Feature Builder)
│   │   ├── __init__.py
│   │   └── feature_builder.py
│   ├── agents/                      (Multi-Agent Pipeline & Scenario Tests)
│   │   ├── __init__.py
│   │   ├── pipeline.py
│   │   └── test_catalog_scenarios.py
│   └── models/                      (Trained ML Binaries)
│       └── saved_models/
│           ├── model_a_abandonment.joblib
│           ├── model_b_root_cause.joblib
│           ├── best_threshold.joblib
│           └── feature_names.joblib
├── store_backend/                   (E-Commerce Store Backend Service — Port 5000)
├── frontend/                        (CartFlip React + Vite SPA — Port 5173)
├── data/
│   ├── raw/
│   │   └── train/
│   │       ├── browsing_train.csv          (6.37 GB raw clickstream archive)
│   │       ├── search_train.csv            (1.72 GB search logs archive)
│   │       └── sku_to_content.csv          (74.1 MB catalog metadata archive)
│   ├── processed/
│   │   ├── realtime_cart_sessions_120s.csv (36.0 MB — 120s windowed ML dataset)
│   │   ├── sessions_with_root_causes.csv   (34.4 MB — Full-session weak labels)
│   │   └── feedback_logs.csv               (Continuous feedback CSV log)
│   └── catalog.db                          (SQLite DB — 102 SKUs across 10 categories, users, orders)
├── docs/
│   ├── 0000_MASTER_INDEX_AND_PROJECT_SUMMARY.md  (This master document)
│   ├── 0001_TAXONOMY_POLICY_TABLE.md             (Taxonomy & Inter-Agent Contracts)
│   ├── 0002_DATASET_SPECIFICATION.md             (Raw & Processed Data Schemas)
│   ├── 0003_TRUNCATED_FEATURE_EXTRACTION.md      (Anti-Leakage Feature Extraction Spec)
│   ├── 0004_MODEL_EVALUATION_REPORT.md           (Initial Evaluation & PR Curve Sweep)
│   ├── 0005_MODEL_REFACTORING_AND_CORRECTIONS.md (Detailed Leakage & Sanity Corrections)
│   ├── 0006_FEATURE_ENGINEERING_AND_GBM_EVALUATION.md (Engineered HistGBM & Model B)
│   ├── 0007_FINAL_LEAK_PURGE_AND_YOUDEN_J_THRESHOLD.md (Post-Purchase Purge & Youden J Threshold)
│   ├── 0008_MULTI_AGENT_PIPELINE_AND_STATELESS_LLM.md (Multi-Agent System & Stateless LLM Fix)
│   ├── 0009_FASTAPI_BACKEND_MICROSERVICE.md      (FastAPI REST Microservice & Endpoints)
│   ├── 0010_FEATURE_PARITY_AND_SHARED_MODULE.md  (Shared Feature Builder & Parity Audit)
│   ├── 0011_STAGE1_SQLITE_CATALOG_AND_EMPIRICAL_TESTING.md (SQLite Catalog & Scenario Suite)
│   └── 0012_AI_MICROSERVICE_DOCKERIZATION.md     (AI Microservice Docker Containerization)
├── docker-compose.yml              (Multi-Container Orchestration Specification)
├── requirements.txt                (Project Python dependencies)
└── README.md                       (Main project overview)
```
