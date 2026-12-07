# CartFlip — Intent-Aware Cart Abandonment Multi-Agent System

> **Flipkart GRiD 8.0 — Software Development Track** (National Finalist: Top 48 of 170,000+ participants, Top 16 in SDE Track)

CartFlip transitions e-commerce cart abandonment prevention from static, margin-eroding blanket coupons to an **intent-aware, real-time multi-agent system**. Within a strict **120-second post-add-to-cart observation window**, the system predicts abandonment risk, diagnoses the underlying root cause, explains its decision with additive SHAP attributions, and deploys targeted, non-intrusive interventions while protecting conversion margins.

---

## Key Capabilities

- **Zero-Leakage Real-Time Risk Prediction (`Model A`)**: Trained on 214,684 strict 120-second post-add sessions derived from the Coveo SIGIR 2021 E-Commerce Data Challenge (`product_action != 'purchase'`), using a `HistGradientBoostingClassifier` (**0.7056 ROC-AUC**, Youden's J threshold `0.7889`, **71.75% specificity** on organic buyers).
- **Root-Cause Diagnosis (`Model B` + Priority Taxonomy)**: Classifies abandonment drivers across actionable root causes (`RC_PRICE`, `RC_COMPARISON`, `RC_QUALITY`, `RC_DELIVERY`, `RC_LOW_INTENT`, `RC_GENERIC`, `RC_PAYMENT_ISSUE`) with a confidence guardrail (`0.60`).
- **Training/Serving Feature Parity**: Single canonical 24-feature extraction module (`ai_microservice/features/feature_builder.py`) supporting both vectorized DataFrame training and scalar real-time inference with zero numerical drift.
- **SHAP Explainability & LLM Analyst**: Per-session `shap.TreeExplainer` feature attributions (`shap_runtime.py`) paired with a Gemini-backed chat & admin explainability microservice (`chat_microservice`).
- **Dual Inference Modes**: Hot-swap port `8000` between the ML-backed `ai_microservice` and the deterministic/randomized rule-engine `demo_microservice` via `./switch-inference.sh`.
- **Full-Stack Storefront & Admin Dashboard**: FastAPI + SQLite + WebSocket backend with a React + Vite storefront, intervention modals (No-Cost EMI, Free Delivery Waiver), and an admin analytics/session timeline dashboard.

---

## Architecture

The system is decoupled into containerized microservices:

| Service | Port | Directory | Role |
|---|---|---|---|
| **AI Microservice** | `8000` | `ai_microservice/` | HistGBM risk gate, Random Forest root-cause classifier, and `shap.TreeExplainer` runtime (`model` mode) |
| **Demo Microservice** | `8000` | `demo_microservice/` | Deterministic priority rules (`P1`–`P4`) with per-session SHA-256 randomization & additive SHAP drivers (`rule` mode) |
| **Chat Microservice** | `8001` | `chat_microservice/` | Rule-aware customer assistant drawer & admin session narration (`/api/explain_admin`) |
| **Storefront** | `5000` / `5173` | `storefront/` | FastAPI backend (SQLite catalog, cart economics, WebSocket events) & React/Vite frontend |

An interactive system context diagram is available in [`diagrams/cartflip-architecture.html`](diagrams/cartflip-architecture.html).

---

## Repository Structure

```text
grid/
├── ai_microservice/          # Containerized ML inference service (FastAPI, scikit-learn, SHAP)
│   ├── agents/               # Multi-agent inference pipeline
│   ├── features/             # Canonical 24-feature builder (training & serving shared module)
│   └── models/               # Saved model artifacts & SHAP TreeExplainer runtime
├── demo_microservice/        # Deterministic P1-P4 rule engine & calibrated mock models
├── chat_microservice/        # LLM-powered customer chat & admin explainability service
├── storefront/               # E-commerce storefront (FastAPI backend + React/Vite frontend)
├── diagrams/                 # System architecture diagrams
├── workspace/                # Offline data processing, model training, parity checks & docs (0000-0018)
└── switch-inference.sh       # Toggle port 8000 between rule (demo) and model (AI) modes
```

---

## Getting Started

### Prerequisites

- Docker & Docker Compose
- Bash (for `switch-inference.sh`)

### 1. Start the Storefront

```bash
cd storefront
docker compose up -d --build
```

### 2. Start the Chat Microservice

```bash
cd chat_microservice
docker compose up -d --build
```

### 3. Choose an Inference Engine (Port `8000`)

Toggle between the trained ML pipeline (`model`) and the deterministic rule engine (`rule`):

```bash
# Run with trained HistGBM + RandomForest + SHAP TreeExplainer
./switch-inference.sh model --build

# Or run with deterministic P1-P4 rules
./switch-inference.sh rule --build

# Check running containers
./switch-inference.sh status
```

---

## Documentation

Detailed engineering notes, data-leakage post-mortems, feature parity audits, and reproduction runbooks are documented sequentially in [`workspace/docs/`](workspace/docs/):

- [`0000_MASTER_INDEX_AND_PROJECT_SUMMARY.md`](workspace/docs/0000_MASTER_INDEX_AND_PROJECT_SUMMARY.md) — Master index and technical evolution
- [`0001_TAXONOMY_POLICY_TABLE.md`](workspace/docs/0001_TAXONOMY_POLICY_TABLE.md) — Priority taxonomy & inter-agent contracts
- [`0016_FEATURE_ENRICHMENT_TAXONOMY_CALIBRATION_AND_REPO_RESTRUCTURE.md`](workspace/docs/0016_FEATURE_ENRICHMENT_TAXONOMY_CALIBRATION_AND_REPO_RESTRUCTURE.md) — 24-feature set & repo restructure
- [`0018_DEMO_READINESS_RUNBOOK_AND_REPRODUCTION.md`](workspace/docs/0018_DEMO_READINESS_RUNBOOK_AND_REPRODUCTION.md) — End-to-end scenario reproduction guide
