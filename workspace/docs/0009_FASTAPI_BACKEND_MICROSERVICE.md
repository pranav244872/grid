# 0009 — FastAPI Decision Intelligence Microservice

> **Document ID**: `0009_FASTAPI_BACKEND_MICROSERVICE`  
> **Target Script**: [src/api/main.py](file:///home/pranav/del/grid/src/api/main.py)  
> **Key Endpoints**: `GET /`, `POST /api/evaluate_session`, `POST /api/feedback`, `GET /api/analytics_summary`  
> **Swagger UI Docs**: `http://localhost:8000/docs`  
> **Status**: **Fully Built, Tested & Verified**  

---

## 1. Executive Summary

This document records the implementation and verification of **Phase 4: The FastAPI Decision Intelligence Microservice** (`src/api/main.py`).

The microservice wraps the Multi-Agent Pipeline (`src/agents/pipeline.py`) into a high-performance REST API with CORS middleware, enabling frontend web applications, mobile apps, or e-commerce event streams to trigger real-time risk evaluations, store user feedback responses, and fetch analytics summaries.

---

## 2. API Endpoints Specification

### 1. `GET /` — Health & Parameters Check
- **Description**: Returns microservice online status, loaded decision threshold (`0.7801`), and Gemini server status.
- **Sample Response**:
  ```json
  {
    "status": "online",
    "service": "Flipkart GRiD 8.0 Decision Intelligence Microservice",
    "optimal_threshold": 0.7801,
    "llm_enabled": true
  }
  ```

---

### 2. `POST /api/evaluate_session` — Real-Time Evaluation
- **Description**: Ingests raw session features, constructs 21 engineered ratios, executes Model A (Abandonment Risk), Model B (Root Cause ID), Guardrails, Reasoning Agent (Stateless Gemini), and Multilingual Agent (Hindi Translation).
- **Request Body**:
  ```json
  {
    "session_id_hash": "test_session_demo",
    "session_duration_sec": 140,
    "total_product_actions": 5,
    "detail_views": 3,
    "remove_from_cart_count": 1,
    "unique_skus_viewed": 2,
    "search_count": 1,
    "search_click_count": 1,
    "avg_price_bucket": 8.0,
    "max_price_bucket": 9.0
  }
  ```
- **Response**:
  ```json
  {
    "session_id_hash": "test_session_demo",
    "abandonment_probability": "78%",
    "abandonment_probability_raw": 0.7816,
    "at_risk": true,
    "likely_reason": "Price Sensitivity",
    "root_cause_id": "RC_PRICE",
    "explanation": "The customer removed an item from their cart after comparing two premium options, hesitating due to the high price tag.",
    "recommended_intervention": "Price-Drop Notification & EMI Suggestion",
    "recommended_intervention_hi": "कीमत में गिरावट का अलर्ट और EMI का सुझाव",
    "confidence_score": "100%",
    "confidence_score_raw": 1.0,
    "guardrail_applied": false
  }
  ```

---

### 3. `POST /api/feedback` — Continuous Learning Feedback Logger
- **Description**: Records real-time user interaction feedback (`clicked`, `ignored`, `converted`, `dismissed`) in `data/processed/feedback_logs.csv`.
- **Request Body**:
  ```json
  {
    "session_id_hash": "test_session_demo",
    "user_response": "clicked"
  }
  ```
- **Response**:
  ```json
  {
    "status": "success",
    "message": "Recorded feedback 'clicked' for session 'test_session_demo'"
  }
  ```

---

### 4. `GET /api/analytics_summary` — Admin Dashboard Metrics
- **Description**: Computes aggregate metrics from `feedback_logs.csv` for the Admin Dashboard view.
- **Sample Response**:
  ```json
  {
    "total_evaluations": 7,
    "interventions_clicked": 3,
    "click_through_rate": "42.9%",
    "guardrails_applied_count": 0,
    "root_cause_breakdown": {
      "RC_PRICE": 3,
      "RC_GENERIC": 2,
      "RC_LOW_INTENT": 1,
      "RC_DELIVERY": 1
    }
  }
  ```

---

## 3. Directory Tree

```
grid/
├── data/processed/
│   ├── realtime_cart_sessions_120s.csv
│   └── feedback_logs.csv                  (Continuous feedback CSV log)
├── src/
│   ├── agents/
│   │   └── pipeline.py                    (MultiAgentPipeline implementation)
│   ├── api/
│   │   └── main.py                        (FastAPI REST microservice)
│   └── models/saved_models/
│       ├── model_a_abandonment.joblib
│       ├── best_threshold.joblib
│       ├── model_b_root_cause.joblib
│       └── feature_names.joblib
└── docs/
    ├── 0000_MASTER_INDEX_AND_PROJECT_SUMMARY.md
    ├── ...
    └── 0009_FASTAPI_BACKEND_MICROSERVICE.md
```
