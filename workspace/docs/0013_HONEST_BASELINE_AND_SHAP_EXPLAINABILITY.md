# 0013 — Honest Baseline Restore & SHAP Explainability Layer

> **Document ID**: `0013_HONEST_BASELINE_AND_SHAP_EXPLAINABILITY`  
> **Key Artifacts**: `src/models/shap_explain.py`, `src/models/shap_runtime.py`, `src/models/saved_models/shap_outputs/`  
> **Status**: **Verified**

---

## 1. Executive Summary

Two outcomes recorded in this note:

1. **Honest baseline restored.** The shipped codebase on `main` was verified end-to-end after re-establishing the canonical 21-feature model: ROC-AUC **0.6589**, Youden's-J threshold **0.7801**, balanced accuracy **0.6175**, Model B root-cause accuracy **80%** (weighted F1 0.80) — exactly matching the documented numbers in docs 0006/0007.
2. **SHAP (XAI) layer added as an additive, non-replacement explainability tool.** Global attribution plots + per-session attribution JSON + an optional runtime Gemini-grounding hook.

---

## 2. Why a Separate Explainability Layer (Not a Model Replacement)

SHAP explains **why the model predicts a risk score**. It does not invent root-cause labels, and it was deliberately NOT used to replace Model B:

- Root-cause labels are produced by weak supervision (rule tagging → Model B), the industry-standard approach for unlabelled data, with an auditable classification report.
- Mapping "top SHAP feature → root cause" would itself be an ad-hoc rule, with no ground truth to validate it against, and would discard the only defensible per-class metrics we can show a judge.
- SHAP therefore sits **on top of** Model A/B: it makes the *abandonment probability* explainable, which is the question SHAP is actually answering.

---

## 3. Global Analysis Outputs (`src/models/saved_models/shap_outputs/`)

| Artifact | Description |
|---|---|
| `shap_global_bar_model_a.png` | Mean \|SHAP\| bar chart — global feature importance for Model A |
| `shap_global_beeswarm_model_a.png` | Beeswarm summary — feature value vs direction of impact |
| `top_features.json` | Machine-readable top-15 attributions for dashboards/docs |

Top features by mean |SHAP| on the honest 21-feature model:

```
 1. detail_ratio         0.1781     6. search_ratio         0.0732
 2. avg_price_bucket     0.1677     7. unique_skus_viewed   0.0554
 3. actions_per_sec      0.1648     8. price_range          0.0546
 4. max_price_bucket     0.1419     9. detail_per_sku       0.0504
 5. session_duration_sec 0.0894    10. total_product_actions 0.0462
```

All top drivers are genuine 120s-window clickstream signals — no user-profile or
post-hoc fields enter the model, so the attributions are fully defensible.

---

## 4. Runtime Gemini Grounding (Optional)

`src/models/shap_runtime.py` computes per-session SHAP attributions (TreeExplainer
on HistGBM, ~ms per row, no matplotlib import at runtime).

Enable in the pipeline via environment variable:

```bash
SHAP_GROUNDING=1 python src/agents/pipeline.py
```

When enabled, the Reasoning Agent's Gemini prompt is augmented with the exact
feature attributions, e.g.:

```
Mathematical feature attributions (SHAP, additive logit scale):
search_ratio (-0.225); avg_price_bucket (-0.151); detail_ratio (+0.130)
```

The Gemini explanation becomes mathematically grounded ("your 74% risk is driven
by detail_ratio (+0.13) while search activity pushes toward purchase") instead
of paraphrasing raw counts. Any failure degrades gracefully to the template
fallback — the base pipeline never depends on SHAP.

Per-session local explanation (offline):

```bash
PYTHONPATH=src python src/models/shap_explain.py --session '{"session_duration_sec": 195, ...}'
```

---

## 5. Verification Performed

- [x] `verify_feature_parity.py` — all 21 features exact (0.0 drift)
- [x] `test_scenarios.py` — 5/5 root causes correct (RC_PRICE, RC_COMPARISON, RC_QUALITY, RC_DELIVERY, RC_LOW_INTENT)
- [x] `GET /` — online, threshold 0.7801
- [x] `POST /api/evaluate_session` — valid decision JSON
- [x] `GET /api/analytics_summary` — valid aggregation
- [x] SHAP global plots + JSON generated from the honest model
- [x] SHAP runtime grounding path executes without errors
