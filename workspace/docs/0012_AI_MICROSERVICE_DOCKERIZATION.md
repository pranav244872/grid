# 0012 — AI Microservice Docker Containerization & Architecture Refactoring

> **Document ID**: `0012_AI_MICROSERVICE_DOCKERIZATION`  
> **Target Container**: `cartflip-ai-microservice:latest` (Port 8000)  
> **Key Artifacts**: [ai_microservice/Dockerfile](file:///home/pranav/del/grid/ai_microservice/Dockerfile), `/home/pranav/Downloads/grid.zip`  
> **Status**: **Containerized & Tested** (compose wrapper removed — plain `docker build` + `docker run`, published port 8000; see §6)  

---

## 1. Executive Summary

This document records the Docker containerization of the **AI + ML Decision Engine** into an isolated container (`ai_microservice/`) and the root project restructuring into a modular microservices pattern.

1. **Docker Containerization (`ai_microservice/Dockerfile`)**: Built a `python:3.11-slim` container hosting the FastAPI server, Model A (HistGBM), Model B (RandomForest), Canonical Feature Builder, and Gemini Web Server Client.
2. **Microservices Root Directory Structure**:
   - `ai_microservice/` (Port 8000 AI Decision Engine)
   - `store_backend/` (Port 5000 E-Commerce Store Backend Service)
   - `frontend/` (Port 5173 CartFlip React SPA)
   - `data/` (`catalog.db` SQLite database)
   - `docs/` (Sequential Documentation Suite)
3. **Container Health & Scenario Verification**: Verified container endpoints (`GET /`, `POST /api/evaluate_session`, `POST /api/feedback`) on Port 8000 with 100% test pass rate.

---

## 2. Refactored Microservice Architecture Tree

```
grid/
├── ai_microservice/                 (AI + ML Decision Engine Service — Port 8000)
│   ├── Dockerfile                   (Python 3.11-slim Container Specification)
│   ├── requirements.txt             (FastAPI, scikit-learn, joblib, requests)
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
│
├── store_backend/                   (E-Commerce Store Backend Service — Port 5000)
├── frontend/                        (CartFlip React + Vite SPA — Port 5173)
├── data/
│   └── catalog.db                   (SQLite Database)
├── docs/                            (Sequential Documentation Suite)
└── ai_microservice/Dockerfile       (Standalone image — built directly, no compose)
```

---

## 3. Container Verification Output (`POST /api/evaluate_session`)

Tested on container running at `http://localhost:8000/api/evaluate_session`:

```json
{
  "session_id_hash": "docker_test_tv",
  "abandonment_probability": "85%",
  "abandonment_probability_raw": 0.8561,
  "at_risk": true,
  "likely_reason": "Price Sensitivity",
  "root_cause_id": "RC_PRICE",
  "explanation": "User performed 1 cart removal(s) on a price tier 10.0 product, indicating active budget hesitation.",
  "recommended_intervention": "Price-Drop Notification & EMI Suggestion",
  "recommended_intervention_hi": "मूल्य में गिरावट की अधिसूचना और आसान ईएमआई का सुझाव।",
  "confidence_score": "100%",
  "confidence_score_raw": 1.0,
  "guardrail_applied": false
}
```
