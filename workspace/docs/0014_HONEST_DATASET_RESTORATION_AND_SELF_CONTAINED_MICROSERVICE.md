# 0014 — Honest Dataset Restoration + Self-Contained ai_microservice

**Date:** 2026-07-31
**Branch:** main

## Problem

The feature branch work (`feature/relational-db-users`) rewrote
`data/processed/realtime_cart_sessions_120s.csv` to include **fabricated
user-profile columns** (`persona`, `past_abandonment_rate`,
`past_purchases_count`, `is_plus_member`, `time_of_day`, ...). Because
`*.csv` is gitignored, the contaminated file **survived the branch
revert** and remained the training + SHAP source dataset on main.

Model A training was unaffected (it selects only the 21 canonical
features), which is why the honest baseline (0.6589 AUC / 0.7801
threshold / Model B 0.80) reproduced exactly — but the dataset itself
was wrong: parity checks, any future retrain reading other columns,
and judge inspection would all hit fabricated signal.

## Decision

Regenerate the dataset with the canonical leak-free pipeline:
`extract_truncated_sessions_120s.py` over the raw SIGIR browsing +
search CSVs, using the (honest) `sessions_with_root_causes.csv`
intermediate for targets.

## Verification

| Check | Result |
|---|---|
| Row count | 214,684 sessions (matches original) |
| Columns | 16 honest columns, 0 user-profile fields |
| Model A | 0.6589 AUC, threshold 0.7801 (exact baseline) |
| Model B | 80% acc / 0.80 weighted F1 (exact baseline) |
| Feature parity | SUCCESS — 21/21 features, 0.0 drift |

## ai_microservice — self-contained deployment

Cleaned for Docker-only deployment (no repo-tree dependencies):

- **Deleted:** `agents/test_scenarios.py`, `agents/test_catalog_scenarios.py`,
  `features/verify_feature_parity.py`, all `__pycache__/`, empty `data/`,
  orphaned `mock_storefront_backend/` (source-less `.pyc` files)
- **Fixed:** `models/shap_runtime.py` was missing from the container and
  used cwd-relative paths + the 56MB training CSV for its SHAP background.
  Now: dual-path model resolution (local `models/saved_models` first,
  repo `src/models/saved_models` fallback) and a **shipped 100-row
  `shap_background.csv`** (11KB) so SHAP grounding works in-container
  with zero external data.
- **Deps:** added `shap>=0.45.0` to requirements.txt.
- **compose:** `SHAP_GROUNDING=1`, `LOGS_DIR=/app/data/processed`,
  named volume `ai_feedback_data` so `/api/feedback` + `/api/analytics_summary`
  persist across container recreation.

## Notes

- `gemini-web-api` (LLM bridge) has an upstream DNS issue on its own
  pre-rotation health check (pre-existing, unrelated to this change);
  the pipeline degrades to template fallback by design. SHAP grounding
  is independent of the LLM and verified loading cleanly in-container.
- Final `ai_microservice/` layout:

```
ai_microservice/
  Dockerfile
  requirements.txt
  main.py
  agents/            pipeline.py (multi-agent core)
  features/          feature_builder.py (canonical, parity-verified)
  models/
    shap_runtime.py
    saved_models/    model_a, model_b, feature_names, threshold,
                     shap_background.csv
```
