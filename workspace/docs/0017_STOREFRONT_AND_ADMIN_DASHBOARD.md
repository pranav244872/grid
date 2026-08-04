# 0017 — Storefront Container, Intervention Engine & Admin Dashboard

> **Target**: `storefront/` (self-contained Docker unit: FastAPI backend + React/Vite SPA in one image), `ai_microservice/` (Tier 1/2 split, Option-A copy agent)
> **Key Artifacts**: `storefront/store_backend/data/catalog.db`, `storefront/docker-compose.yml`, `docs/0016` (model side), `ai_microservice/agents/pipeline.py`
> **Status**: In progress

---

## 1. Architecture

```
browser ──► storefront container (:5000, FastAPI serves React SPA + API)
                │  joins shared cartflip_network
                ▼
        ai_microservice container (:8000) — untouched, built from repo-root compose
```

- The storefront is a **single container** — multi-stage image (node builds the SPA, python serves API + statics on :5000) — with **its own `docker-compose.yml`**. One command brings up the entire store app independently.
- **Frontend → store_backend only. Never frontend → ai_microservice.** The storefront owns session event history, cart, auth, catalog and logs; it is the only feature-computer.
- Failure isolation: if `ai_microservice` is unreachable mid-demo, cart/checkout/browsing keep working; the intervention panel simply shows nothing (all-clear semantics). Demonstrated live by `docker stop/start` of the AI container.
- Native run (same `.venv` + Vite dev server :5173) is dev-iteration only; the container is the demo target.

## 2. Session/window rule (verbatim — the single source of truth for features.py)

> **One active evaluation window per session, never per item.** The window opens at `first_add_ts` = the timestamp of the first `add_to_cart` event recorded since the cart was last emptied (session start, `POST /cart/reset`, or checkout). It closes at `first_add_ts + 120s`. Every event of any SKU — add, remove, detail view, search, search-result click — with `first_add_ts <= ts <= first_add_ts + 120s` feeds the **single** feature vector (SKUs from multiple items accumulate in `unique_skus_viewed`; a second add inside the window is just another event contributing to `total_product_actions`). An `add_to_cart` arriving when **no window is open** — including after a previous window closed, whether or not the cart is still populated — anchors a **new** window at that add, exactly matching training semantics (`first_add_ts` per `session_id_hash` in `extract_truncated_sessions_120s.py`). There is no per-item clock anywhere in the system.

Browsing before `first_add_ts` is logged for context only and **never** enters the feature vector (the historical leak bug, fixed once, stays fixed).

## 3. Feature aggregation — exact port of training semantics

`features.py` aggregates `session_events` rows windowed to `[first_add_ts, first_add_ts+120s]`, matching `extract_truncated_sessions_120s.py`:

| SessionInput field | Ported semantics |
|---|---|
| `session_duration_sec` | `(max_ts − min_ts) / 1000` over windowed events (0 if a single event) |
| `total_product_actions` | count of add/detail/remove events (no purchase events live) |
| `detail_views` | count of `product_detail_view` events |
| `remove_from_cart_count` | removes after 5s same-SKU dedup (SIGIR artifact) |
| `unique_skus_viewed` | distinct SKUs across windowed events |
| `unique_categories_viewed` | distinct `products.category` (live ~100% coverage, unlike 48% training coverage) |
| `avg_price_bucket` / `max_price_bucket` | mean / max of `products.price_bucket`; defaults 7.0 when none |
| `same_category_ratio` | `1 − distinct_cats / K` when `K ≥ 2` (K = distinct known-category SKUs), else 0.5 |
| `search_count` | search events in window |
| `search_click_count` | searches with ≥ 1 click |
| `search_result_ctr` | `Σclicks / Σshown`, 0 when no results shown |

`avg_product_similarity` has **no live path** (training-only validation column). The 5s remove-dedup rule is applied per (session, sku).

## 4. Decision engine (`decision.py` + `ai_client.py`)

- **Trigger**: on `add_to_cart` (window opens, first evaluation) and on every subsequent meaningful event within the window, **debounced 800ms** (burst clicks collapse into one recompute).
- **Tier 1** — `POST /api/evaluate_session` with `full_explain=False, log_interaction=False`: Model A + Model B only (sub-10ms), static copy, no SHAP, no LLM, no feedback-log write. Runs on every recompute; every result appended to `evaluation_log`.
- **Tier 2** — `full_explain=True`: SHAP drivers + Gemini customer copy (English). Fires on **the first stable confident root cause** (confidence ≥ 0.60, same `root_cause_id` on two consecutive Tier 1 recomputes), including a transition from guardrail-default to a specific cause; then on each **stable transition to a different confident cause**. **Budget: max 3 Tier 2 calls per session/window.** The stability gate (two consecutive reads) prevents boundary flapping from burning calls; guardrail-default periods and post-budget transitions use static templates.
- **Circuit breaker**: 3 consecutive Tier 2 failures → skip Gemini attempts for 60s cooldown (straight to static copy); any success resets.
- **Timing**: the AI request is fired in a background task. Static copy renders instantly; Gemini copy swaps in when the response arrives. The UI never blocks on the LLM.
- **Window close**: evaluation stops at `first_add_ts + 120s`; the last shown intervention persists naturally (no disappearing act).
- **Third state**: `at_risk=True, confidence < 0.60` → `guardrail_default`: internally distinct, externally identical in copy to RC_LOW_INTENT ("Need a bit more time? We'll save this for later"). `all_clear` (`at_risk=False`) renders **nothing** user-facing — unmodified page, optional always-true trust badges ("Secure checkout") never derived from evaluation. Both states visible only in logs + admin dashboard.

## 5. Copy rules (governing — every user-facing string, static AND Gemini)

- Customer-facing strings reference **only the product/offer**; never the customer's actions, browsing, cart contents, or inferred state; never "we noticed / you seem / based on your activity".
- Gemini prompts are fed **product/offer data only** (`product_context`), never the clickstream; output must be `HEADLINE:`/`BODY:` lines, validated against `COPY_DENY_LIST` in `pipeline.py`; rejected output falls back to static templates.
- Static templates (`COPY_TEMPLATES`) are written deny-list-clean by construction and are the always-safe fallback.
- **Explainability is internal-only**: the "why we intervened + what caused it" trail (root cause, confidence, SHAP drivers, risk score, trigger event, admin explanation) lives in `evaluation_log` / `intervention_log` and is rendered **only** in the admin dashboard drill-down.

## 6. Data model (store_backend tables in `storefront/store_backend/data/catalog.db`)

Existing: `products` (102 SKUs, `price_bucket`, `emi_available`, `shipping_timeline`, `review_summary`, `similar_skus` JSON), `users` (role: customer/admin), `orders`. New:

- `session_events(id, session_id, user_id, event_type, sku_id, query, results_shown_json, clicked_skus_json, ts_epoch_ms)` — raw rows, never pre-aggregated.
- `cart_items(user_id, sku_id, qty, added_ts, emi_enabled)` — `emi_enabled` marks an EMI-applied line (1-of-3 instalment pricing)
- `evaluation_log(id, ts, session_id, trigger_event, at_risk, risk_score, root_cause_id, confidence, guardrail_applied, decision_source)` — every Tier 1 call (+ `remove_preview` trigger)
- `intervention_log(id, ts, session_id, root_cause_id, explanation, headline, body, llm_used, llm_latency_ms, decision_source, user_response, action, responded_ts, order_id, features_json, shap_drivers)` — every Tier 2 call, 3-state response model

## 7. Auth

- bcrypt-hashed passwords in `users.password_hash` (seed rows re-hashed by `seed.py`), PyJWT HS256 (12h) with `role` claim; `get_current_user` + `require_admin` dependencies.
- Seeds (all `password123`): `admin_grid` (admin) + 20 customer accounts (`priya.sharma`, `arjun.mehta`, …). The legacy `demo_customer` / `judge_account` accounts and their data are **deleted** by `seed.py` at boot.
- `seed.py` resolves all accounts at boot; `POST /auth/register` creates customers.

## 8. Endpoints

`POST /auth/register|login|logout` · `GET /products?q=&category=` · `GET /products/{sku}` · `POST /cart/add|remove|remove-preview|emi|checkout|reset` (remove-preview = blocking RC_PRICE gate; emi = 1-of-3 instalment price drop; checkout inserts a real `orders` row and converts open interventions; reset = Shift+R shortcut / judge re-run) · `GET /products/{sku}/delivery` · `POST /products/{sku}/heartbeat` · `GET /cart` · `POST /search` · `POST /search/click` · `GET /session/current` (polled by UI) · `POST /session/intervention/respond` (3-state: `interact` / `ignore` / `dismiss`) · `POST /chat/start|message|cancel|compare` · admin-only `GET /admin/overview|evaluations|interventions|sessions|session/{id}`.

## 9. Interventions (inline, functional-first, each dismissible)

| Cause | Widget | Placement |
|---|---|---|
| RC_PRICE (removal) | **blocking removal modal** — "Split ₹X into 3 EMIs of ₹Y/mo" (Apply EMI / price-drop watch) | replaces the removal action; item stays until resolved |
| RC_PRICE (dwell/offers) | EMI widget / price-drop watch (3 × `price/3`, rounded to 10) | toast / inline |
| RC_COMPARISON | side-by-side table from the SKUs actually touched (price/rating) | toast / cart page |
| RC_QUALITY | review-summary panel (pros/cons) | product detail page |
| RC_LOW_INTENT / guardrail default | "Need a bit more time? We'll save this for later" | toast / cart page |
| RC_GENERIC | save-cart + support entry | cart page |

Widgets render inline in existing page sections or as global toasts (removal evals push removal-aware copy — never "your cart is safe"); the RC_PRICE removal path is the one blocking modal. Single intervention per cart epoch; every row carries a `decision_source` (`model` / `deterministic_override`) and resolves via `interact` / `ignore` / checkout conversion.

## 10. Admin dashboard (role=admin, poll 3s)

Overview cards (total evaluations, intervention CTR from `/api/analytics_summary`, guardrail rate, LLM avg/max latency) · live evaluation feed (the real-time proof of work) · root-cause breakdown · per-session drill-down = the full explainability trail (every Tier 1 row → Tier 2 call → user response).

## 11. Feedback lifecycle

Widget shown → `pending`. Dismiss → `dismissed`. Checkout with open interventions → `converted`. Session goes cold (no events for 60s) → `ignored`. All responses proxy to `ai_microservice /api/feedback` so `feedback_logs.csv` and `/api/analytics_summary` remain the single truth.

## 12. Docker packaging

- `storefront/store_backend/Dockerfile`: stage 1 node:20-alpine builds the SPA; stage 2 python:3.11-slim copies `dist/` into statics + backend, runs uvicorn :5000.
- `storefront/docker-compose.yml`: own compose, service `store_backend`, port 5000, `catalog.db` mounted from the image copy (volume for persistence), env `AI_BASE_URL=http://host.docker.internal:8000` (reaches the AI container through its published port, same pattern as gemini-web-api → no shared network), `extra_hosts: host.docker.internal:host-gateway`.
- AI microservice has no compose file (repo-root one removed): build its Dockerfile (`docker build -t grid-ai_microservice ai_microservice`) and run with `docker run -d --name cartflip_ai_microservice -p 8000:8000 -e LOCAL_GEMINI_URL=http://host.docker.internal:8081/v1beta/models/gemini-3.6-flash:generateContent -e SHAP_GROUNDING=1 --add-host host.docker.internal:host-gateway --restart unless-stopped grid-ai_microservice:latest`. Run order: gemini-web-api compose → AI docker run → `cd storefront && docker compose up -d --build`.

## 13. Verification checklist

1. Aggregation parity hand-check (doc-0016 discipline) · 2. ≤ 3 Tier 2 calls/session; boundary flap costs zero; budget-exhaust renders static · 3. Guardrail session → neutral save-for-later copy · 4. Passive session → unmodified page; admin feed shows all-clear rows · 5. Deny-list assertion over all user-facing strings + Gemini output · 6. Scripted flows (comparison/price/passive) with expected widgets/timings · 7. Auth (bad password, customer→admin 403, 3 seeds) · 8. Feedback loop (dismiss/converted/ignored; CTR moves) · 9. Containerized failure isolation (stop/start AI container) · 10. `storefront/` compose up standalone · 11. `test_live_endpoint.py` 11/11 (AI defaults unchanged — verified post-Tier-split).
