# 0008 — Multi-Agent Pipeline & Stateless Gemini Integration

> **Document ID**: `0008_MULTI_AGENT_PIPELINE_AND_STATELESS_LLM`  
> **Target Scripts**: [src/agents/pipeline.py](file:///home/pranav/del/grid/src/agents/pipeline.py) & [src/agents/test_scenarios.py](file:///home/pranav/del/grid/src/agents/test_scenarios.py)  
> **Key Artifacts**: `src/models/saved_models/`, `data/processed/feedback_logs.csv`  
> **Local LLM Server**: `http://127.0.0.1:8081/v1beta/models/gemini-3.6-flash:generateContent`  
> **Status**: **Fully Built, Integrated & Verified**  

---

## 1. Executive Summary

This document details the design, architecture, and verification of **Phase 3: The Multi-Agent Orchestration Pipeline**. 

The system connects 5 specialized autonomous agents into a real-time execution chain that evaluates incoming shopping sessions, predicts abandonment risk, infers the underlying root cause, enforces margin guardrails, generates natural language justification trails, and provides Hindi translation via a local **Stateless Gemini Web Server** — all without creating chat history clutter in the Gemini Web UI sidebar.

---

## 2. 5-Agent Architecture Diagram

```
                 Incoming Real-Time Session Payload (JSON)
                                   │
                                   ▼
 ┌──────────────────────────────────────────────────────────────────┐
 │ AGENT 1: FEATURE AGENT                                           │
 │ Constructs 21 engineered ratio features (actions_per_sec, etc.)  │
 └─────────────────────────────────┬────────────────────────────────┘
                                   │
                                   ▼
 ┌──────────────────────────────────────────────────────────────────┐
 │ AGENT 2: RISK & INTENT ML AGENT                                  │
 │ • Model A: P(abandon) vs Youden's J Threshold (0.7801)           │
 │ • Model B: 6-Class Root Cause ID & Max Class Confidence Score    │
 └─────────────────────────────────┬────────────────────────────────┘
                                   │
                                   ▼
 ┌──────────────────────────────────────────────────────────────────┐
 │ AGENT 3: RECOMMENDATION & GUARDRAIL AGENT                        │
 │ • If P(abandon) < 0.7801 -> "None (Organic purchase likely)"      │
 │ • If Confidence < 60%    -> Fallback Non-Intrusive Nudge         │
 │ • Else                   -> Taxonomy Policy Intervention         │
 └─────────────────────────────────┬────────────────────────────────┘
                                   │
                                   ▼
 ┌──────────────────────────────────────────────────────────────────┐
 │ AGENT 4: REASONING AGENT (Gemini Stateless generateContent)      │
 │ Generates 1-sentence natural evidence -> root cause explanation  │
 └─────────────────────────────────┬────────────────────────────────┘
                                   │
                                   ▼
 ┌──────────────────────────────────────────────────────────────────┐
 │ AGENT 5: MULTILINGUAL AGENT (Gemini Stateless generateContent)   │
 │ Translates intervention text into Hindi (Bonus Feature)          │
 └─────────────────────────────────┬────────────────────────────────┘
                                   │
                                   ▼
 ┌──────────────────────────────────────────────────────────────────┐
 │ STEP 6: FEEDBACK LOGGER                                          │
 │ Appends interaction log to data/processed/feedback_logs.csv      │
 └──────────────────────────────────────────────────────────────────┘
```

---

## 3. Stateless Gemini Web Server Fix (`gemini_web_server`)

### The Problem Identified:
Default requests to `gemini_web_server` created persistent chat history threads in the user's Google Account Gemini Web UI sidebar, cluttering the account with hundreds of test interactions.

### The Technical Fix:
In `/home/pranav/del/gemini_web_server/gemini_web_server/gemini.py`:
- Updated `_build_headers` to read `CONFIG["gemini_temporary"]`:
  ```python
  temp_flag = 1 if CONFIG.get("gemini_temporary", False) else 0
  jspb = [1, None, None, None, model_id, None, None, temp_flag, [4, 5, 6, 8], ...]
  ```
- Enabled `"gemini_temporary": true` in `/home/pranav/del/gemini_web_server/config.json`.

### Result:
Setting `temp_flag = 1` forces Google Gemini's web RPC interface to execute in **Temporary / Incognito Chat Mode**. The LLM generates text responses for the pipeline statelessly while **creating ZERO chat history entries in the Web UI sidebar**.

---

## 4. Empirical Test Scenario Outputs

Four distinct shopping profiles were executed through `src/agents/test_scenarios.py`:

### Scenario 1: High-Price Cart Removal (Price Sensitivity)
- **Signal**: Duration 240s, 6 actions, 1 cart removal, price bucket 9.0.
- **Inferred Cause**: `RC_PRICE` (Price Sensitivity)
- **Intervention**: `"Price-Drop Notification & EMI Suggestion"`
- **Hindi Translation**: `"कीमत में गिरावट की सूचना और EMI विकल्प"`
- **Guardrail**: Not applied (Confidence = 100%).

### Scenario 2: Multi-SKU Searcher (Comparison Shopping)
- **Signal**: Duration 320s, 12 actions, 6 unique SKUs, 3 searches.
- **Inferred Cause**: `RC_COMPARISON` (Comparison Shopping)
- **Intervention**: `"Product Comparison Widget & Key Feature Highlight"`
- **Reasoning**: *"The customer spent over five minutes searching and comparing six distinct products..."*

### Scenario 3: Fast Single-View Visitor (Low Intent)
- **Signal**: Duration 45s, 1 detail view, 0 searches, 0 removals.
- **Inferred Cause**: `RC_LOW_INTENT` (Casual Browsing)
- **Intervention**: `"Wishlist Reminder (Non-intrusive nudge)"`
- **Hindi Translation**: `"विशलिस्ट रिमाइंडर (सौम्य इशारा)"`

### Scenario 4: Quick Exit Low-Basket Item (Delivery Concern Proxy)
- **Signal**: Duration 90s, 2 detail views, price bucket 3.0.
- **Inferred Cause**: `RC_DELIVERY` (Delivery Concern)
- **Intervention**: `"Free Delivery Reassurance Message & Fast Shipping Guarantee"`
- **Hindi Translation**: `"मुफ़्त डिलीवरी का भरोसा और तेज़ शिपिंग की गारंटी"`

---

## 5. Artifact Directory Tree

```
grid/
├── data/processed/
│   ├── realtime_cart_sessions_120s.csv
│   ├── sessions_with_root_causes.csv
│   └── feedback_logs.csv                  (Logged real-time pipeline calls)
├── src/
│   ├── agents/
│   │   ├── pipeline.py                    (MultiAgentPipeline implementation)
│   │   └── test_scenarios.py              (4-scenario test suite)
│   └── models/saved_models/
│       ├── model_a_abandonment.joblib
│       ├── best_threshold.joblib
│       ├── model_b_root_cause.joblib
│       └── feature_names.joblib
└── docs/
    ├── 0000_MASTER_INDEX_AND_PROJECT_SUMMARY.md
    ├── 0001_TAXONOMY_POLICY_TABLE.md
    ├── 0002_DATASET_SPECIFICATION.md
    ├── 0003_TRUNCATED_FEATURE_EXTRACTION.md
    ├── 0004_MODEL_EVALUATION_REPORT.md
    ├── 0005_MODEL_REFACTORING_AND_CORRECTIONS.md
    ├── 0006_FEATURE_ENGINEERING_AND_GBM_EVALUATION.md
    ├── 0007_FINAL_LEAK_PURGE_AND_YOUDEN_J_THRESHOLD.md
    └── 0008_MULTI_AGENT_PIPELINE_AND_STATELESS_LLM.md
```
