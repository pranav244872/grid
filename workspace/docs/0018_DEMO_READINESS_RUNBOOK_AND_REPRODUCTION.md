# 0018 — Demo-Readiness Runbook & Full Scenario Reproduction Guide (v4)

> **Target**: `storefront/` (intervention engine + cart economics), `demo_microservice/` (port 8000: rules + faked SHAP), `ai_microservice/` (port 8000: real models + SHAP), `chat_microservice/` (port 8001: Gemini LLM + admin explainability)
> **Status**: ✅ Complete — multi-microservice architecture verified with `./switch-inference.sh rule|model`; per-session SHA-256 rule randomization (`p2_floor`, `p2`, `p4`, `offers`, `p3`); additive faked SHAP driver parity in rule mode.
> **Verified**: `2026-08-04`

---

## 1. Executive Summary

The system is decoupled into containerized microservices operating over a **120s cart-epoch**:

1. **Multi-Microservice Architecture**:
   - **`demo_microservice`** (`:8000` in `rule` mode): Deterministic taxonomy rules P1–P4 with **per-session SHA-256 coin-flip randomization** (`p2_floor`, `p2`, `p4`, `offers`, `p3`), calibrated fake models, and **additive faked SHAP drivers** (`shap_drivers` top-3 feature contribution string).
   - **`ai_microservice`** (`:8000` in `model` mode): HistGBM Model A risk gate + Random Forest Model B root cause fallback + real `shap` TreeExplainer drivers.
   - **`chat_microservice`** (`:8001` in both modes): Gemini LLM assistant drawer + admin session narration (`/api/explain_admin`).
   - **`storefront`** (`:5000` backend + `:5173` React Vite frontend): Storefront cart economics, WS notifications, and UI components.
2. **Inference Mode Toggle**:
   - `./switch-inference.sh rule` $\rightarrow$ Switches port 8000 to `demo_microservice` (per-session randomized rules + faked SHAP).
   - `./switch-inference.sh model` $\rightarrow$ Switches port 8000 to `ai_microservice` (real trained ML models).
3. **Sticker-shock cart economics**:
   - `Total = Subtotal + GST (18%) + Delivery (10% of subtotal, uncapped, half-up)`.
4. **RC_PRICE offers matrix**:
   - ≥ 2 distinct SKUs in cart $\rightarrow$ **Free Delivery Waiver Offer, today only** (`POST /cart/waive_delivery`, valid until midnight).
   - 1 SKU, `emi_available=1`, not on EMI $\rightarrow$ **No-Cost EMI Offer** (3 instalments, nearest ₹10).
   - 1 SKU non-EMI $\rightarrow$ **Free Delivery Waiver Offer** (fallback).
5. **Per-Session Deterministic Rule Randomization (`rules.py`)**:
   - Each session draws deterministic SHA-256 Bernoulli coin flips (`_coin(sid, key, prob)`):
     - `P1 Removal`: Instant on 1st cart removal (`RC_PRICE`).
     - `P2 Comparison`: Dwell floor (50% 30s / 50% 40s) AND SKU threshold (30% 2 SKUs / 70% 3 SKUs) (`RC_COMPARISON`).
     - `P4 Quality`: Detail view threshold (50% 4 views / 50% 5 views) without search (`RC_QUALITY`).
     - `Offers Override`: Dwell floor (50% 30s / 50% 40s) when `offer_views > 0` (`RC_PRICE` override).
     - `P3 High-Ticket`: Dwell floor (50% 30s / 50% 40s) when price bucket $\ge 8$ (`RC_PRICE`).
     - `120s Window Close`: Model B fallback (`RC_LOW_INTENT` / `RC_GENERIC`).
     - `Payment Failure`: Direct checkout event (`RC_PAYMENT_ISSUE`).

---

## 2. Microservice Container Alignment

| Microservice | Port | Role | Inference Mode |
|---|---|---|---|
| `cartflip_demo_microservice` | `8000` | Randomized taxonomy rules P1–P4 + faked additive SHAP drivers | Active during `./switch-inference.sh rule` |
| `cartflip_ai_microservice` | `8000` | HistGBM Model A risk gate + Random Forest Model B fallback + TreeExplainer | Active during `./switch-inference.sh model` |
| `cartflip_chat_microservice` | `8001` | Gemini LLM assistant drawer + admin session narration (`/api/explain_admin`) | Active in both modes |
| `cartflip_storefront` | `5000` | Storefront FastAPI backend (SQLite DB, WS events, cart economics) | Active in both modes |

---

## 3. Detailed Rule Specifications & Timeline Traces

### Rule Chain & Randomization Matrix

| Rule | Scope | Condition | Randomization |
|---|---|---|---|
| P1 removal | Instant | `removes >= 1` | None (User-driven) |
| P2 comparison | Dwell | `duration >= min_dur_p2` AND `skus >= threshold` AND same category | Dwell floor: 30s/40s (50/50); SKUs: 2 (30%) / 3 (70%) |
| P4 quality | Dwell | `views >= views_floor` AND `skus <= 2` AND `search == 0` | View threshold: 4 / 5 (50/50) |
| Offers override | Dwell | `duration >= min_dur_offers` AND `offer_views > 0` AND `bucket >= 7` | Dwell floor: 30s/40s (50/50) |
| P3 high-ticket | Dwell | `duration >= min_dur_p3` AND `bucket >= 8` | Dwell floor: 30s/40s (50/50) |
| Window Close | 120s Close | No rule fired during 120s window | Model B fallback (`RC_LOW_INTENT` / `RC_GENERIC`) |

Model accuracy (why the rules are hardcoded): Model B = **80% overall / 0.80 weighted F1** (per-class
0.76–0.83, docs/0004); Model A = ROC-AUC 0.6589, balanced accuracy 61.75% (docs/0007). The taxonomy is
the labels the models were trained on — running the rules directly gives deterministic, explainable
demos (P6/P7 are model-only labels, unreachable live by construction).

### Rule chain (P1–P4, checked in order)

| Rule | Condition (taxonomy) | Fires |
|---|---|---|
| P1 | removes ≥ 1 | RC_PRICE |
| P2 | skus ≥ 2 && skus > categories | RC_COMPARISON |
| P3 | price bucket ≥ 8 | RC_PRICE |
| P4 | views ≥ 2 && skus ≤ 2 && dwell ≥ 30s && no search | RC_QUALITY |
| Offers override | `view_offers` + bucket ≥ 7 | RC_PRICE (checked between P3 and P4) |
| Close fallback | no rule fired at 120s window close | Model B decides (RC_DELIVERY remapped → RC_GENERIC) |

P5 (low-basket delivery concern: bucket ≤ 5 && views ≤ 2 && dwell > 20s) was **removed** — that profile
now falls through to the Model B fallback at close; the delivery-timing label can never surface.

## 4. Prerequisites (bring the stack up)

```bash
# 1. local Gemini server (needs valid config.json + cookie.json — see /home/pranav/del/gemini_web_server)
cd /home/pranav/del/gemini_web_server && docker compose up -d --build     # gemini-web-api :8081

# 2. AI microservice (plain run from its Dockerfile — no compose, no shared network;
#    published port 8000 + host.docker.internal route everything like gemini-web-api)
cd /home/pranav/del/grid && docker build -t grid-ai_microservice ai_microservice && \
docker run -d --name cartflip_ai_microservice -p 8000:8000 \
  -e LOCAL_GEMINI_URL=http://host.docker.internal:8081/v1beta/models/gemini-3.6-flash:generateContent \
  -e SHAP_GROUNDING=1 --add-host host.docker.internal:host-gateway \
  --restart unless-stopped grid-ai_microservice:latest                  # cartflip_ai_microservice :8000

# 3. storefront (frontend + backend, volume /app/data persists the DB; reaches the
#    AI service through the host port, AI_BASE_URL=http://host.docker.internal:8000)
cd /home/pranav/del/grid/storefront && docker compose up -d --build       # cartflip_storefront :5000
```

**Post-rebuild note**: the first AI evaluation after a storefront rebuild takes ~11s (model warm-up).
Live probes run inside that window will show a false `all_clear` — wait ~15s before testing.

**Accounts** (all `password123`): admin `admin_grid` · customer `priya.sharma` · hermetic test
`arjun.mehta` (`demo_customer`/`judge_account` deleted by seed — do not use).

**SKU cheat-sheet** (bucket = pricing tier, 1 cheapest … 10 premium):

| SKU | Item | Price | Bucket | EMI |
|---|---|---|---|---|
| `SKU-TVS-001` | LG 55″ OLED EVO C3 TV | ₹1,24,990 | 10 | yes |
| `SKU-CAM-003` | PS5 Slim Disc | ₹38,999 | 8 | yes |
| `SKU-AUD-002` | Bose QC Ultra (offers overlay) | ₹35,900 | 7 | yes |
| `SKU-AUD-003` | AirPods Pro 2 | ₹24,900 | 6 | yes |
| `SKU-BOK-001` | Kindle Paperwhite | ₹14,999 | 5 | yes |
| `SKU-FAS-004` | Asics sneaker | ₹15,999 | 5 | yes |
| `SKU-BOK-002` | Atomic Habits (book) | ₹799 | 1 | no |

**DB reset between harness runs** (clears verdicts, keeps users/cart SKUs):

```sql
DELETE FROM intervention_log; DELETE FROM intervention_actions;
DELETE FROM evaluation_log;   DELETE FROM session_events;
DELETE FROM current_decision;
UPDATE user_state SET cart_epoch = 1, last_epoch_start_ts = 0, delivery_waived_until = NULL;
```

## 5. Verified Results (automated dry-run A–G7, two consecutive runs ALL PASS)

| # | Scenario | Do this | Expected |
|---|---|---|---|
| A | FAST RC_PRICE | add PS5 → remove (decisive) | RC_PRICE, conf `None`, `taxonomy_rule`, ~1.4s (P1) |
| C | Close fallback, no RC_DELIVERY leak | add book → 50s → one PDP view → 66s (120s close) | `window_close`, `decision_source=model`, verdict cause **never** RC_DELIVERY (remap → RC_GENERIC); eval/intervention rows consistent |
| D | COMPARISON native | add book → open same-category SKU-BOK-003 | RC_COMPARISON instant, `taxonomy_rule`, similar_products includes Atomic Habits (P2) |
| D2 | Negative | add book → bare search | no widget, no new interventions (eval runs, quiet) |
| E | Reset lifecycle | reset | state `none`, headline cleared |
| F1 | Remove-preview tier | single PS5 remove-preview | `tier=emi`, "Split ₹38,999 into 3 EMIs of ₹13,000/mo" |
| F2 | Multi-SKU offer | PS5 + Asics remove-preview | `offer_type=free_delivery`, expires = server-local midnight (> now) |
| F3 | Single non-EMI | book-only remove-preview | `offer_type=free_delivery` |
| F4 | Cart math | PS5 only | subtotal 38,999 / GST 7,020 / fee 3,900 / total 49,919 |
| F5 | Waiver claim | waive via modal intervention | fee 0, total 46,019; new add (Asics) still free |
| F6 | Claim log | inspect `intervention_actions` | `action=checkout_now`, row `interacted` |
| F7 | Expired waiver | force `delivery_waived_until=1` | fee returns: 5,500 on 2-SKU cart, total 70,398 |
| G1 | FreeDeliveryWidget via beats | 2-SKU cart → open PDP → 3 beats (~31.5s) | RC_PRICE `free_delivery`, headline "Free delivery on this order — today only", `taxonomy_rule` (P3); first 2 beats stay quiet (30s dwell floor) |
| G2 | EMI via beats | single PS5 → PDP → 3 beats (~31.5s) | RC_PRICE `emi`, headline has ₹13,000, `anchor_product.sku_id=SKU-CAM-003` (never a stale anchor) |
| G3 | RC_QUALITY | Kindle → PDP → 3 beats (~31.5s) | RC_QUALITY at 3rd beat (30s floor), `taxonomy_rule`, "Quality-check Kindle…" (P4) |
| G4 | Offers override | Bose → view_offers → 3 beats (~31.5s) | RC_PRICE `deterministic_override`, conf `None` |
| G5a | Quiet beats | Bose → PDP → search → 3 beats (~31.5s) | no widget even past the 30s floor; beats logged `taxonomy_rule`, cause `None` (search blocks P4; bucket 7 blocks P3) |
| G5b | Model B fallback | …then idle to 120s close | +1 intervention, eval+intervention both `decision_source=model` (GENERIC 0.71) |
| G6 | Free-delivery at close | 2-SKU cart, no beats, idle 123s | RC_PRICE `free_delivery`, `taxonomy_rule` (P3 at close) |
| G7a | Original-bug repro | add PS5 → open Asics PDP | **SILENT**: no widget, no interventions, view evals cause `None` (old bug: EMI at 2s) |
| G7b | Cart-anchored EMI | dwell beats on Asics PDP (31.5s) | RC_PRICE `emi`, anchor SKU-CAM-003, ₹13,000, no stale-copy / Nike copy |

`RESULT: ALL PASS` is printed twice; `FAILS` list is otherwise printed with the failing tag.
(Scenarios B "Delivery override" and the old C "DELIVERY native" were removed with RC_DELIVERY;
C is now the close-fallback remap check.)

## 6. Verification Test Guidelines (check after every demo / before sign-off)

- **Eval row**: `evaluation_log.trigger_event` ∈ `remove_from_cart` / `heartbeat_dwell` / `window_close` /
  `remove_preview` / `product_detail_view` / `event`; `decision_source` ∈ `model` | `taxonomy_rule` | `deterministic_override`.
- **Copy honesty**: rule/override paths log `confidence=None` (never a stale Model B number); model paths carry real conf.
- **Race-freedom**: `docker logs cartflip_storefront` shows zero exceptions and zero
  raced/dropped-verdict warnings; quiet-epoch heartbeats must NOT create interventions
  (`frozen`/closed semantics, DB-backed `_epoch_has_intervention`).
- **Close verdict never self-drops**: a window-close intervention row always survives (exempt from the
  write-time race check) — C, G5b, G6 all end `specific`.
- **RC_DELIVERY never surfaces**: taxonomy P5 removed, `delivery_info` route deleted, Model B close
  output remapped to RC_GENERIC — no eval/intervention row may ever contain RC_DELIVERY (scenario C asserts).
- **RC_PRICE offer fields**: `current_decision.offer_type ∈ {emi, free_delivery}`; `offer_expires_at` =
  midnight for free_delivery, `None` for emi. Widget type matches `offer_type` (InterventionPanel routes on it).
- **EMI anchor**: `anchor_product.sku_id` = the cart's first-added eligible item; the widget CTA renders
  on every page (PDP toast included) and `/cart/emi` re-validates; a removal between verdict and click
  flips the widget to the honest stale copy.
- **Waiver lifecycle**: cart JSON `delivery_waived=true, delivery_fee=0, delivery_waived_until=midnight`;
  `POST /cart/waive_delivery` idempotent (never re-grants); `cart/reset` clears it; a manual
  `UPDATE user_state SET delivery_waived_until=1` → fee returns at next cart fetch.
- **Cart math** (spot-check any cart): `tax = half_up(subtotal*0.18)`, `fee = half_up(subtotal*0.10)`
  uncapped, `total = subtotal+tax+fee (waived → fee 0)`. EMI never shrinks the tax base.
- **3-state resolution**: open → `interacted` (CTA/keep) | `ignored` (remove-anyway, modal close,
  logout) | `converted` (checkout) | `ignored` (600s inactivity sweep).
- **Interaction log**: every claim leaves `intervention_actions` (action `checkout_now` |
  `claimed_free_delivery` | `dismissed` | `ignored`).

## 7. Automated Harness & Live Probes

```bash
# hermetic account arjun.mehta — never the demo account; ~9 min, expects ALL PASS ×2
PYTHONPATH=ai_microservice .venv/bin/python3 storefront/store_backend/scratch/demo_dry_run.py

# live spot-checks (probes live in /tmp/opencode — not committed)
python3 /tmp/opencode/g1_repro.py    # 2-SKU cart + beat → FreeDeliveryWidget (RC_PRICE free_delivery)
python3 /tmp/opencode/g4_repro.py    # Bose + view_offers + beat → deterministic_override, instant

# bundle sanity (frontend rebuild must bump the hash)
curl -s http://localhost:5000/ | grep -oE 'assets/index-[A-Z0-9]+\.js'

# admin drill-down
curl -u admin_grid:password123 http://localhost:5000/api/admin/interventions
```

## 8. Manual Demo Walkthrough (follow in order; `Shift+R` or `/api/cart/reset` between demos)

Timing constants: **10s heartbeats** while the PDP stays open; **dwell rules need ≥ 30s session
dwell (~3rd beat — never instant on add)**, P1/P2 stay instant, **120s epoch close**, **0.8s debounce**,
verdict lands **~0.1s after the last action**.

### Demo 1 — Sticker shock + Free Delivery widget (the headline demo)
1. `priya.sharma` → add **PS5** → cart: Subtotal ₹38,999 · GST ₹7,020 · Delivery ₹3,900 · **Total ₹49,919**.
2. Add **Asics** (2 SKUs) → dwell PS5 PDP ≥ 30s (3 heartbeats) → RC_PRICE → **FreeDeliveryWidget**:
   "Free delivery on this order — today only", countdown to midnight, CTA **Checkout now**.
3. Click it → `/cart`: fee ₹0 (struck-through ₹5,500), green waiver strip, total ₹46,019.
4. Admin: `checkout_now` action, row `interacted`, `offer_type=free_delivery`, expiry = midnight.

### Demo 2 — EMI widget (single eligible SKU)
1. Reset. Add **PS5 only** → dwell its PDP ≥ 30s → RC_PRICE `offer_type=emi` → EmiWidget
   "Split ₹38,999 into 3 EMIs of ₹13,000/mo" with **Activate No-Cost EMI** CTA (works on the PDP toast —
   anchored to the cart item; clicking it applies EMI and **redirects to /cart**).
   (EmiWidget = EMI only; free delivery is a separate widget — user decision.)

### Demo 3 — Remove-modal tiers (fast path)
1. Reset. Add PS5 → remove → blocking modal "Split ₹38,999 into 3 EMIs of ₹13,000/mo" (`tier=emi`).
   Apply EMI → row `interacted`, item kept, **redirected to /cart**; Remove anyway → row `ignored`, item gone.
2. Reset. Add **book only** → remove → `tier=free_delivery` modal. Keep-path **"Keep it — get free
   delivery"** waives delivery (`claimed_free_delivery`).

### Demo 4 — Cause from taxonomy, offer from cart
1. Reset. Add `SKU-BOK-002` + `SKU-TVS-001`. Dwell **TV** PDP ≥ 30s → RC_PRICE → **free_delivery**
   widget (2 SKUs — TV's EMI eligibility is irrelevant). Dwell **book** PDP instead → same widget
   (matrix ignores the page).

### Demo 5 — Offers override (deterministic RC_PRICE)
1. Reset. Add Bose (b7) → PDP → expand **Available Offers** → dwell ≥ 30s → RC_PRICE override,
   conf `None`, `decision_source=deterministic_override`, copy "Split ₹35,900 into 3 EMIs of ₹11,970/mo".

### Demo 6 — RC_COMPARISON (instant P2)
1. Add book → open same-category recommended card (`SKU-BOK-003`) → RC_COMPARISON, side-by-side grid
   of what you actually touched. Negative: bare search stays quiet.

### Demo 7 — RC_QUALITY (P4, 3rd beat)
1. Add Kindle → open its PDP, stay ≥ 31.5s (3 heartbeats, ≥ 30s dwell) → RC_QUALITY
   "Quality-check Kindle…", reviews-summary widget.

### Demo 8 — RC_LOW_INTENT
1. Add AirPods → idle until 120s window close → RC_LOW_INTENT conf 1.00, "save for later" copy
   (Model B path — no rule fires for bucket 6 single item without views).

### Demo 9 — Guardrail honesty
1. Book-only cart → remove → Model A risk below gate → soft nudge, `guardrail_applied=1` → widget
   renders as `guardrail_default` NudgeWidget, never the cause widget.

### Demo 10 — Payment failure
1. Checkout with a failing card → RC_PAYMENT_ISSUE "Payment didn't go through" — coexists even after
   epoch closed. Admin "Explain with AI" on the payment row shows the fixed analyst note
   ("checkout payment failure — direct trigger"), not a Gemini story from zero signals.

### Demo 11 — Reset lifecycle
1. After any intervention: **Shift+R** → state `none`, headline cleared; re-add re-arms a fresh epoch.

### Demo 12 — Admin drill-down
1. `admin_grid` → `/admin/interventions`: cause chip + `classifier`/`override`/`event` source chip;
   session trail: every evaluation_log row (trigger, cause, risk, conf, source, guardrail) →
   intervention → response; `/admin/session/{id}` SHAP.

## 9. Demo-timing traps (learned the hard way)

- Verdicts land **~100ms after the first `all_clear` poll** — poll the full window, never read once
  (a single `/session/current` read can return `all_clear` right before the verdict lands).
- **First AI eval after a rebuild takes ~11s** (model warm-up) — probes during that window mislead; wait.
- Heartbeat dwell is **cumulative**; beats post only on the PDP and fire once per epoch.
- Delivery **Learn More** is pure UI (opens the delivery modal) — it never triggers an intervention;
  RC_DELIVERY was removed (P5 dropped; Model B's label remapped to RC_GENERIC at close).
- The 120s close timer is set at the epoch anchor and **never resets between scenarios** in a harness
  run — always `reset()` between; a standalone scenario run after a prior fire must reset first.
- A remove that empties the cart still evaluates (decisive) — great for the fast PS5 modal.
- After one intervention, everything is quiet until checkout/reset — that's the epoch, not a bug.
- The offer matrix reads the **cart** (distinct SKU count + `emi_enabled`), never the page you're on.
- Waiver is cart-scoped, survives adds/removes, dies at server-local midnight or on reset.
- Cart page embeds the panel inline; global toast suppressed there (no double widget).
- The EMI CTA needs the cart anchor: verdicts carry it (`anchor_product`); the widget falls back to
  honest copy only when the cart is visible and the item is truly gone, or the click was rejected.

## 10. Rollback
`cp ai_microservice/models/saved_models/backup_working/* ai_microservice/models/saved_models/` then
rebuild the AI image (`docker build -t grid-ai_microservice ai_microservice`) and recreate both
containers (`docker stop/rm cartflip_ai_microservice`, `docker compose -f storefront/docker-compose.yml up -d --build`).
