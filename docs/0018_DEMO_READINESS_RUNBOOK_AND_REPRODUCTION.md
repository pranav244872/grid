# 0018 — Demo-Readiness Runbook & Full Scenario Reproduction Guide (v3)

> **Target**: `storefront/` (intervention engine + cart economics), `ai_microservice/` (models + copy)
> **Status**: ✅ Complete — taxonomy-engine rework verified: scenarios A–G7 (21 total), two consecutive timed dry-runs **ALL PASS**, zero exceptions / zero raced-or-dropped verdicts in `docker logs cartflip_storefront`
> **Verified**: `2026-08-04`

---

## 1. Executive Summary

The demo exercises **one engine, one 120s cart-epoch**: a **taxonomy-first** pipeline that decides by
deterministic rules (the same ground-truth labels the ML models were trained to predict), with Model A
(HGB risk) gating every evaluation and Model B (RF root cause) as the only fallback — used solely at
window close when no rule fires. One intervention per epoch, deterministic offer copy, honest
confidence reporting.

1. **Sticker-shock cart economics** — Subtotal + `GST (18%)` + `Delivery (10% of subtotal, uncapped, half-up)`.
2. **RC_PRICE offers matrix** (cart-SKU-count based, never the page):
   - ≥ 2 distinct SKUs → **free delivery, today only** (waiver till server-local midnight; new adds stay covered)
   - 1 SKU, `emi_available=1`, not already on EMI → **no-cost EMI** (3 instalments, nearest ₹10)
   - 1 SKU not eligible, or already on EMI → **free delivery** (fallback)
3. **"Checkout now" is the claim** — the FreeDeliveryWidget CTA calls `POST /cart/waive_delivery` once:
   grants the waiver, logs `checkout_now` (or `claimed_free_delivery` from the remove-modal keep-path),
   redirects to `/cart`.
4. **Taxonomy rules P1–P5 fire the exact training label** (`confidence=None`); Model B decides **only** when
   no rule fires at window close (P6/P7 unreachable live; Model B carries real confidence, e.g. GENERIC 0.71).
5. **One intervention per epoch** — DB-backed `_epoch_has_intervention` guard (three race paths), the
   close-verdict is exempt from the write-time race check so it can never self-drop.
6. **Dwell = 10s beats** (frontend auto-posts on the open PDP), immediate evals on remove / 2nd
   same-category view / delivery-info / view-offers, 120s window close, 0.8s debounce coalescing.
7. **EMI widget anchors to the cart item** via the verdict's `anchor_product` — works on every page,
   including PDP toasts where the cart isn't loaded (backend re-validates on click).

## 2. What Changed in This Runbook (engine rework, files touched)

| File | Change |
|---|---|
| `storefront/store_backend/app/decision.py` | Taxonomy rule chain P1–P5 + offers override (`tag_root_causes_120s.py` semantics); Model B fallback only at close; per-session eval serialization (`_eval_serials`/`_eval_serial`, `_evaluate` → `_evaluate_locked`); DB-backed `_epoch_has_intervention` replaces in-memory `_epoch_closed` in all three guards; write-time race check exempts `is_close_trigger`; `_debounced_eval` re-arms a new timer instead of stranding superseded requests; Cyrillic `с` typo fix (all-clear); `WINDOW_MS=120_000`, `DEBOUNCE_S=0.8`, `HEARTBEAT_BEAT_MS=10_000` |
| `storefront/store_backend/app/routes/cart.py` | `TAX_RATE=0.18`, `DELIVERY_RATE=0.10`, `_half_up`, `_end_of_today_ms`, `delivery_waived_until`, `_cart_payload` (subtotal/tax_amount/delivery_fee/delivery_waived(_until)/total), `POST /cart/waive_delivery`, reset clears waiver |
| `storefront/store_backend/app/db.py` | Guarded ALTERs: `current_decision.offer_type`, `offer_expires_at`, `user_state.delivery_waived_until` |
| `storefront/store_backend/app/routes/session.py` | `/current` exposes `offer_type`/`offer_expires_at`/`anchor_product`; respond clears them |
| `storefront/store_backend/app/routes/admin.py` | `/price_drop` removed; `routes/alerts.py` deleted; sweep no longer fires alerts |
| `storefront/store_backend/app/routes/chat.py` | delivery answers: 10% fee; free till midnight via today's offer |
| `ai_microservice/agents/pipeline.py` | RC_PRICE/RC_DELIVERY labels + free-delivery copy variant |
| `storefront/frontend/src/…` | `FreeDeliveryWidget.jsx` (new), `EmiWidget.jsx` (EMI-only, **cart-anchor fix**: uses verdict `anchor_product` when cart isn't loaded, backend re-validates on click, honest stale copy only when provably gone), `InterventionPanel` routes by `offer_type` + forwards `anchorProduct`, `Cart.jsx` summary + waiver strip, `RemoveModal` keep-path, `api.js` `waiveDelivery`/`cartTotal`, price-alert UI removed |
| `storefront/store_backend/scratch/demo_dry_run.py` | Scenarios A–G7 (21); `wait_state` polls the full window (verdicts land ~100ms after the first `all_clear` poll — a single read can miss them); D2/G5a/G7a use `state != "specific"` + intervention-count deltas; `db_sql`/`db_trail_last` commits |

## 3. Pipeline & Model Roles (what decides what)

| Stage | Component | Role | Confidence reported |
|---|---|---|---|
| Gate | **Model A** (HistGBM risk) | Every evaluation. At-risk probability gates whether an intervention is justified. | `risk_score` |
| Decider (primary) | **Taxonomy rules P1–P5 + offers override** (`tag_root_causes_120s.py`) | Deterministic function of the 12 features. Fires the exact training label. This is the models' ground-truth labeler — rules are the taxonomy. | `confidence=None` (honest: no model confidence on a rule path), `decision_source=taxonomy_rule` |
| Decider (fallback) | **Model B** (RF root cause) | Only at window close when no rule fired. | real confidence (e.g. GENERIC 0.71), `decision_source=model` |
| Deterministic overrides | delivery Learn-More · view-offers (bucket ≥ 7) | Immediate, bypass the taxonomy. | `confidence=None`, `decision_source=deterministic_override` |

Model accuracy (why the rules are hardcoded): Model B = **80% overall / 0.80 weighted F1** (per-class
0.76–0.83, docs/0004); Model A = ROC-AUC 0.6589, balanced accuracy 61.75% (docs/0007). The taxonomy is
the labels the models were trained on — running the rules directly gives deterministic, explainable
demos (P6/P7 are model-only labels, unreachable live by construction).

### Rule chain (P1–P5, checked in order)

| Rule | Condition (taxonomy) | Fires |
|---|---|---|
| P1 | removes ≥ 1 | RC_PRICE |
| P2 | skus ≥ 2 && skus > categories | RC_COMPARISON |
| P3 | price bucket ≥ 8 | RC_PRICE |
| P4 | views ≥ 2 && skus ≤ 2 && dwell ≥ 15s && no search | RC_QUALITY |
| P5 | bucket ≤ 5 && views ≤ 2 && dwell > 20s | RC_DELIVERY |
| Offers override | `view_offers` + bucket ≥ 7 | RC_PRICE (checked between P3 and P4) |
| Close fallback | no rule fired at 120s window close | Model B decides |

## 4. Prerequisites (bring the stack up)

```bash
# 1. network (create once)
docker network create cartflip_network 2>/dev/null || true

# 2. local Gemini server (needs valid config.json + cookie.json — see /home/pranav/del/gemini_web_server)
cd /home/pranav/del/gemini_web_server && docker compose up -d --build     # gemini-web-api :8081

# 3. AI microservice (root compose)
cd /home/pranav/del/grid && docker compose up -d --build                  # cartflip_ai_microservice :8000

# 4. storefront (frontend + backend, volume /app/data persists the DB)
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
| B | Delivery override | add book → `delivery_info` | RC_DELIVERY, conf `None`, `deterministic_override`, ~0.3s |
| C | DELIVERY native | add book → 50s → one PDP view → 66s (120s close) | RC_DELIVERY, `taxonomy_rule`, guardrail 0 (P5) |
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
| G1 | FreeDeliveryWidget via beats | 2-SKU cart → open PDP → 10.5s → beat | RC_PRICE `free_delivery`, headline "Free delivery on this order — today only", `taxonomy_rule` (P3) |
| G2 | EMI via beats | single PS5 → PDP → 10.5s → beat | RC_PRICE `emi`, headline has ₹13,000, `anchor_product.sku_id=SKU-CAM-003` (never a stale anchor) |
| G3 | RC_QUALITY | Kindle → PDP → 2 beats (21s) | RC_QUALITY at 2nd beat, `taxonomy_rule`, "Quality-check Kindle…" (P4) |
| G4 | Offers override | Bose → view_offers → 10.5s → beat | RC_PRICE `deterministic_override`, conf `None` |
| G5a | Quiet beats | Bose → PDP → search → 2 beats | no widget; beats logged `taxonomy_rule`, cause `None` (search blocks P4; bucket 7 blocks P3/P5) |
| G5b | Model B fallback | …then idle to 120s close | +1 intervention, eval+intervention both `decision_source=model` (GENERIC 0.71) |
| G6 | Free-delivery at close | 2-SKU cart, no beats, idle 123s | RC_PRICE `free_delivery`, `taxonomy_rule` (P3 at close) |
| G7a | Original-bug repro | add PS5 → open Asics PDP | **SILENT**: no widget, no interventions, view evals cause `None` (old bug: EMI at 2s) |
| G7b | Cart-anchored EMI | dwell beats on Asics PDP (21s) | RC_PRICE `emi`, anchor SKU-CAM-003, ₹13,000, no stale-copy / Nike copy |

`RESULT: ALL PASS` is printed twice; `FAILS` list is otherwise printed with the failing tag.

## 6. Verification Test Guidelines (check after every demo / before sign-off)

- **Eval row**: `evaluation_log.trigger_event` ∈ `remove_from_cart` / `heartbeat_dwell` / `window_close` /
  `remove_preview` / `product_detail_view` / `event`; `decision_source` ∈ `model` | `taxonomy_rule` | `deterministic_override`.
- **Copy honesty**: rule/override paths log `confidence=None` (never a stale Model B number); model paths carry real conf.
- **Race-freedom**: `docker logs cartflip_storefront` shows zero exceptions and zero
  raced/dropped-verdict warnings; quiet-epoch heartbeats must NOT create interventions
  (`frozen`/closed semantics, DB-backed `_epoch_has_intervention`).
- **Close verdict never self-drops**: a window-close intervention row always survives (exempt from the
  write-time race check) — C, G5b, G6 all end `specific`.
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

Timing constants: **10s heartbeats** while the PDP stays open (first verdict ~1 beat after conditions
hold), **120s epoch close**, **0.8s debounce**, verdict lands **~0.1s after the last action**.

### Demo 1 — Sticker shock + Free Delivery widget (the headline demo)
1. `priya.sharma` → add **PS5** → cart: Subtotal ₹38,999 · GST ₹7,020 · Delivery ₹3,900 · **Total ₹49,919**.
2. Add **Asics** (2 SKUs) → dwell PS5 PDP ≥ 10s (1 heartbeat) → RC_PRICE → **FreeDeliveryWidget**:
   "Free delivery on this order — today only", countdown to midnight, CTA **Checkout now**.
3. Click it → `/cart`: fee ₹0 (struck-through ₹5,500), green waiver strip, total ₹46,019.
4. Admin: `checkout_now` action, row `interacted`, `offer_type=free_delivery`, expiry = midnight.

### Demo 2 — EMI widget (single eligible SKU)
1. Reset. Add **PS5 only** → dwell its PDP ≥ 10s → RC_PRICE `offer_type=emi` → EmiWidget
   "Split ₹38,999 into 3 EMIs of ₹13,000/mo" with **Activate No-Cost EMI** CTA (works on the PDP toast —
   anchored to the cart item). (EmiWidget = EMI only; free delivery is a separate widget — user decision.)

### Demo 3 — Remove-modal tiers (fast path)
1. Reset. Add PS5 → remove → blocking modal "Split ₹38,999 into 3 EMIs of ₹13,000/mo" (`tier=emi`).
   Apply EMI → row `interacted`; Remove anyway → row `ignored`, item gone.
2. Reset. Add **book only** → remove → `tier=free_delivery` modal. Keep-path **"Keep it — get free
   delivery"** waives delivery (`claimed_free_delivery`).

### Demo 4 — Cause from taxonomy, offer from cart
1. Reset. Add `SKU-BOK-002` + `SKU-TVS-001`. Dwell **TV** PDP ≥ 10s → RC_PRICE → **free_delivery**
   widget (2 SKUs — TV's EMI eligibility is irrelevant). Dwell **book** PDP instead → same widget
   (matrix ignores the page).

### Demo 5 — Offers override (deterministic RC_PRICE)
1. Reset. Add Bose (b7) → PDP → expand **Available Offers** → dwell ≥ 10s → RC_PRICE override,
   conf `None`, `decision_source=deterministic_override`, copy "Split ₹35,900 into 3 EMIs of ₹11,970/mo".

### Demo 6 — Delivery override (instant)
1. Add book → click delivery **Learn More** → ~0.3s RC_DELIVERY: "Arriving fast — 3-Day Delivery,
   free returns", source override, conf `None`.

### Demo 7 — RC_DELIVERY native (P5)
1. Add book → 50s of spread actions → single PDP view → 120s window close → RC_DELIVERY
   `taxonomy_rule`, guardrail 0.

### Demo 8 — RC_COMPARISON (instant P2)
1. Add book → open same-category recommended card (`SKU-BOK-003`) → RC_COMPARISON, side-by-side grid
   of what you actually touched. Negative: bare search stays quiet.

### Demo 9 — RC_QUALITY (P4, 2nd beat)
1. Add Kindle → open its PDP, stay ≥ 21s (2 heartbeats, ≥ 15s dwell) → RC_QUALITY
   "Quality-check Kindle…", reviews-summary widget.

### Demo 10 — RC_LOW_INTENT
1. Add AirPods → idle until 120s window close → RC_LOW_INTENT conf 1.00, "save for later" copy
   (Model B path — no rule fires for bucket 6 single item without views).

### Demo 11 — Guardrail honesty
1. Book-only cart → remove → Model A risk below gate → soft nudge, `guardrail_applied=1` → widget
   renders as `guardrail_default` NudgeWidget, never the cause widget.

### Demo 12 — Payment failure
1. Checkout with a failing card → RC_PAYMENT_ISSUE "Payment didn't go through" — coexists even after
   epoch closed.

### Demo 13 — Reset lifecycle
1. After any intervention: **Shift+R** → state `none`, headline cleared; re-add re-arms a fresh epoch.

### Demo 14 — Admin drill-down
1. `admin_grid` → `/admin/interventions`: cause chip + `model`/`taxonomy_rule`/`override` source chip;
   session trail: every evaluation_log row (trigger, cause, risk, conf, source, guardrail) →
   intervention → response; `/admin/session/{id}` SHAP.

## 9. Demo-timing traps (learned the hard way)

- Verdicts land **~100ms after the first `all_clear` poll** — poll the full window, never read once
  (a single `/session/current` read can return `all_clear` right before the verdict lands).
- **First AI eval after a rebuild takes ~11s** (model warm-up) — probes during that window mislead; wait.
- Heartbeat dwell is **cumulative**; beats post only on the PDP and fire once per epoch.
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
rebuild both compose projects (root + storefront).
