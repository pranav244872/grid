# 0016 — Feature Enrichment, Taxonomy Recalibration & Training/Serving Repo Split

> **Target Scripts**: [training/data_processing/extract_truncated_sessions_120s.py](file:///home/pranav/del/grid/training/data_processing/extract_truncated_sessions_120s.py), [training/data_processing/tag_root_causes_120s.py](file:///home/pranav/del/grid/training/data_processing/tag_root_causes_120s.py), [ai_microservice/features/feature_builder.py](file:///home/pranav/del/grid/ai_microservice/features/feature_builder.py), [training/models/train_classifier.py](file:///home/pranav/del/grid/training/models/train_classifier.py), [training/features/verify_feature_parity.py](file:///home/pranav/del/grid/training/features/verify_feature_parity.py)
> **Key Artifacts**: `data/processed/realtime_cart_sessions_120s.csv` (214,684 × 20), `ai_microservice/models/saved_models/*.joblib`, `shap_background.csv` (24-col), `shap_outputs/`
> **Status**: Complete — model re-trained, container rebuilt, endpoint verified

---

## 1. New Live Features (24-Feature Set)

Three extraction-computed base features were added (12 base + 12 derived = 24 model features):

| Feature | Source | Semantics |
|---|---|---|
| `unique_categories_viewed` | `sku_to_content.category_hash` | Distinct categories among viewed SKUs (known-category only) |
| `same_category_ratio` | extracted (see contract below) | Within-category concentration of viewed products |
| `search_result_ctr` | `search_train.product_skus_hash / clicked_skus_hash` | Result-set engagement: total clicked / total shown |

The `remove` event dedup (`REMOVE_DEDUP_GAP_MS = 5000`, consecutive same-SKU removes within 5s collapse to one) removed 20,779 inflated events (1,172,835 → 1,152,056), confirming the README-documented browsing artifact was real.

### Feature Contract (live storefront MUST reproduce exactly)

```
same_category_ratio:
  K = # distinct viewed SKUs whose category is KNOWN
  if K >= 2: 1 - (distinct categories among those K) / K
  else:      0.5  (neutral — no category evidence)

unique_categories_viewed: distinct categories among viewed SKUs, known-category only
search_result_ctr:        sum(clicked results) / sum(shown results) over searches in window; 0.0 if none
```

- The ratio is computed over **known-category SKUs only** (`K`), NOT over all viewed SKUs — the naive `1 - unique_categories/unique_skus` formula silently inflates toward "same category" when SKUs lack category metadata (48% SKU-level coverage). The neutral `0.5` guard applies when `K < 2`.
- Training vs live difference: training data has 48% SKU-level category coverage → **86.5%** of training sessions hit the neutral fallback (real signal only where comparison happens: ≥3 SKUs). The live storefront controls its own catalog → **~100% coverage**, so live ratios will rarely be neutral.
- `search_result_ctr` in training data can exceed 1.0 (re-clicks, max 20.0); live sessions are bounded `[0, 1]` in `SessionInput` — a one-sided truncation that leaves the model's high-CTR region unused live (harmless).

### Independent Verification (hand-check)

Six non-neutral sessions were recomputed by hand from raw `browsing_train.csv` (window-filtered to `[first_add, first_add+120s]`): **all 6 matched the extraction exactly** (including a 10-SKU session where 1 SKU lacked category data — correctly excluded via `K`). Three neutral-0.5 sessions all correctly had `K < 2`. An initial "FAIL" was traced to the *check's own* methodology (missing window filter), not the extraction.

### Distribution Verification (post-regen)

- `session_duration_sec` max **120.0**, 0 rows > 120 (window bug permanently fixed)
- 99.89% of sessions have ≥1 known category (vs 48% SKU-level — most sessions view a known-category SKU)
- `same_category_ratio`: 86.5% neutral-0.5, max 0.9333
- `avg_product_similarity`: 72% neutral-0.5, real values mean ≈ 0.66 (max 1.0, min −0.57)

---

## 2. `avg_product_similarity` — Training-Only Validation Column (Never a Model Feature)

`avg_product_similarity` (mean pairwise cosine of viewed-SKU description vectors) **cannot be computed by the live storefront** — it requires catalog description embeddings. It was therefore:

1. **Explicitly excluded from the model feature set** — `train_classifier.py` asserts `'avg_product_similarity' not in FEATURE_NAMES` before training (train/serve mismatch guard: the model must never learn weight from a column that does not exist at inference).
2. **Kept in the CSV for offline validation** of the comparison label:

```
Semantic Similarity Validation (abandoned sessions, TRAINING-ONLY):
  RC_COMPARISON  mean product similarity: 0.6330
  RC_QUALITY     mean product similarity: 0.6716
  (others: 0.50-0.56; RC_COMPARISON vs other-cause mean: 0.6330 vs 0.5572)
```

Comparison-shopping sessions show **meaningfully higher semantic similarity** among viewed products — evidence that the weak-supervision rule captures real within-category comparison behavior rather than an arbitrary SKU-count cutoff. (RC_QUALITY highest, consistent with repeated scrutiny of similar products.) This is the deliberate tradeoff: *catalog embeddings validate the semantic signal during training; live inference uses the lighter category-match signal (`same_category_ratio`) for latency and catalog portability.*

---

## 3. Taxonomy Recalibration to 120s-Window Percentiles

**Bug**: tagger thresholds were originally calibrated against full-session data (median duration ~594s). After the strict 120s post-add window (median 49.7s), the hardcoded cutoffs silently drifted: `duration <= 30` caught 40% of the population, `total_actions <= 1` caught 49% — inflating RC_LOW_INTENT (22.2%) almost by construction.

**Fix**: thresholds re-derived as fresh percentiles of the windowed abandoned-session data:

| Threshold | Old (full-session era) | New (120s-window calibrated) | Justification (window percentiles) |
|---|---|---|---|
| Low-intent quick exit | `dur <= 30` OR `actions <= 1` | `dur <= 7.5` OR (`actions <= 1` AND `dur <= 30`) | `dur` p25 = 7.38s; sparse-action cap within 30s |
| Quality scrutiny | `detail >= 2` AND `dur >= 45` | unchanged (already window-appropriate) | `detail` p75+ ; `dur` ≈ p50 |
| Comparison | `skus >= 4` OR `search >= 1` | unchanged | `skus >= 4` = p95 of window |
| Delivery linger | `dur > 30` | unchanged | beyond quick-exit band |

**Resulting distribution (168,546 abandoned)**: RC_PRICE 43.4% · RC_LOW_INTENT 17.6% (was 22.2%) · RC_DELIVERY 12.7% · RC_COMPARISON 10.2% · RC_QUALITY 9.4% · RC_GENERIC 6.8%. LOW_INTENT remains higher than the full-session-era 6.3% — an honest consequence of observing only the 120s post-add window (added-to-cart-then-quiet is genuinely more common there).

---

## 4. Repository Restructure — Single Source of Truth, No Duplicate Code

Prior state duplicated `feature_builder.py` and `pipeline.py` across `src/` and `ai_microservice/` (drift-prone `cp` syncing). New layout:

```
ai_microservice/   SERVING ONLY (Docker build context)  — main.py, agents/pipeline.py,
                   features/feature_builder.py (CANONICAL), models/shap_runtime.py, saved_models/
training/          DEV ONLY (never in the image)        — data_processing/, models/ (train, shap),
                   features/ (parity audit), agents/ (dev scenario tests)
```

- The **canonical `feature_builder.py` lives in `ai_microservice/`** (it must ship at runtime); training imports it via `PYTHONPATH=ai_microservice` — no copy, no sync step.
- Training artifacts are written directly into `ai_microservice/models/saved_models/` (what training produces is what serving consumes).
- Run convention (repo root): `PYTHONPATH=ai_microservice .venv/bin/python training/<...>/<script>.py`.

---

## 5. Final Numbers & Verification

| Metric | Value |
|---|---|
| Model A ROC-AUC (held-out, stratified) | **0.7056** (was 0.7047) |
| Youden's J optimal threshold | **0.7889** |
| Balanced accuracy at J | **65.4%** (print-line bug fixed — was hardcoded "61.7%") |
| Model B held-out macro-F1 | **1.00** (deterministic weak-supervision labels) |
| Feature parity | **24/24 exact match (0.00000000 drift)**, pass-through preserved for the 3 new base features |
| SHAP (Model A, global) | top-3: `detail_ratio` 0.480, `actions_per_sec` 0.266, `session_duration_sec` 0.193 |

**Honest SHAP finding**: the three new features do **not** crack Model A's top-15 SHAP — they are weak *abandonment* predictors. Their value is in **Model B's cause tagging** (RC_COMPARISON now detected via category concentration) and in the **semantic validation evidence** above. The demo narrative should lead with the cause-classification story, not claim the new features drive risk detection.

Endpoint verified post-rebuild: `POST /api/evaluate_session` with `same_category_ratio=0.6667`, `search_result_ctr=0.25` → `at_risk: true` (79% ≥ 0.7889), `RC_PRICE`, Hindi intervention, 82% confidence.

---

## 6. Live-Container Scenario Suite (all 6 causes + boundary + guardrail)

`training/agents/test_live_endpoint.py` POSTs 11 crafted sessions to the running container. **All 6 root causes verified through the live API**, including the brand-new `same_category_ratio >= 0.6 AND skus >= 3` RC_COMPARISON code path (never exercised before outside offline training):

| Scenario | Session shape | Result |
|---|---|---|
| S1 PRICE (removal) | `removes=1` (Priority 1) | RC_PRICE ✓ |
| S2 QUALITY | `det=3, skus=2, dur=60, no search` | RC_QUALITY ✓ |
| S3 COMPARISON — ratio path (NEW) | `skus=3, ratio=0.6667, det=1, no search` | RC_COMPARISON ✓ |
| S4 COMPARISON — search path | `search=1, ctr=0.3` | RC_COMPARISON ✓ |
| S5 DELIVERY | `max=3, det=1, dur=40` | RC_DELIVERY ✓ |
| S6 LOW_INTENT | `dur=7s (< p25), 6 actions` | RC_LOW_INTENT ✓ |
| S7 GENERIC — boundary | `dur=8s (> 7.5s), identical otherwise` | RC_GENERIC ✓ |
| S9 GENERIC — 30s cap boundary | `dur=31s, 1 action` | RC_GENERIC ✓ |
| S10 PRICE (premium) | `max=9` | RC_PRICE ✓ |

### Guardrail evidence (the 0.60 confidence check is NOT vacuous)

Near the recalibrated 7.5s quick-exit boundary, Model B's `max predict_proba` drops **0.630 → 0.490** (delta 0.141) across a 1-second duration change, and the **guardrail fires** on the 8s side (fallback intervention instead of a confident recommendation). This is concrete evidence that confidence is fractional near real decision boundaries — not pinned at 99% everywhere.

### S11 — the "organic" probe was not actually organic

Scenario S11 attempted a low-risk organic session (90s dwell, 8 actions, 4 detail views, one search) as a designed no-cause probe — and the model **flagged it at-risk with RC_COMPARISON** (search + 0.25 CTR crossed the risk threshold and matched the comparison rule). The fixture was riskier than intended, not a bug, but it is recorded here for the same reason as the S8 finding: the model is conservative at its boundaries, and the demo narrative should not imply we demonstrated a "leave organic buyers alone" path live (a genuinely quiet session — e.g., S8's 25s/1-action, 0.67 risk — does clear the threshold).

### Finding: LOW_INTENT 30s-cap branch is unreachable live

Sessions matching the `actions <= 1 AND duration <= 30` branch (e.g., 25s, 1 action) are rated **0.67 risk by Model A — below the 0.7889 threshold**, so Model B never runs and the wishlist-reminder intervention never fires for them. The `duration <= 7.5s` quick-exit branch IS reachable live (dense quick exits like 7s/6-actions rate 0.94 risk). Implication: the low-urgency wishlist nudge effectively serves only dense quick-exit sessions; sparse one-event sessions are treated as organic. This is consistent with the honest threshold tradeoff (Model A sensitivity 0.59 at Youden's J) and is stated here so the demo narrative doesn't overclaim LOW_INTENT coverage.

---

## 7. Model Artifact Tracking & Regeneration (gitignore reality)

The four artifacts in `ai_microservice/models/saved_models/` (`model_a_abandonment.joblib` ~0.85 MB, `model_b_root_cause.joblib` ~8 MB, `feature_names.joblib`, `best_threshold.joblib`) are **gitignored** (`*.joblib`), and so are the input CSVs (`data/raw/*`, `data/processed/*.csv`) — a fresh clone cannot retrain from committed data. The durable, versioned artifact is the **Docker image**: there is no `.dockerignore` in `ai_microservice/`, so `saved_models/` is baked into the build, and `docker commit`/`docker save` preserves the exact weights that passed the 11-scenario live suite.

If a retrain is ever required, the exact chain is (repo root, `.venv`, original raw datasets present in `data/raw/`):

```bash
PYTHONPATH=ai_microservice .venv/bin/python training/data_processing/extract_truncated_sessions_120s.py  # -> data/processed/realtime_cart_sessions_120s.csv
PYTHONPATH=ai_microservice .venv/bin/python training/data_processing/tag_root_causes_120s.py             # re-tags the CSV in place
PYTHONPATH=ai_microservice .venv/bin/python training/models/train_classifier.py                          # -> the 4 .joblib artifacts
docker build -t grid-ai_microservice ai_microservice && \
docker run -d --name cartflip_ai_microservice -p 8000:8000 \
  -e LOCAL_GEMINI_URL=http://host.docker.internal:8081/v1beta/models/gemini-3.6-flash:generateContent \
  -e SHAP_GROUNDING=1 --add-host host.docker.internal:host-gateway \
  --restart unless-stopped grid-ai_microservice:latest
```
