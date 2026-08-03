"""
Decision engine — single intervention per cart-epoch, 120s window anchored at first add.

Taxonomy engine (deterministic P1–P7 verdicts, the exact chain the models were
trained on — tag_root_causes_120s.py):
  * Every meaningful event is logged to session_events (admin trail).
  * Evaluations run on:
      - remove_from_cart  -> immediately, every time (strongest signal, can't un-happen)
      - heartbeat beat    -> debounced, EVERY 10s dwell beat (P3/P4 need dwell — never
                              instant on add; the ~2nd beat ≈ 20s is the quality dwell)
      - product_detail_view / add_to_cart / search -> debounced, but ONLY the P1/P2
                              rules can fire instantly (2nd same-category product
                              opened → RC_COMPARISON). Everything else stays quiet.
      - window_close      -> once, 120s after the epoch's first add; full P1–P7 chain
                              first, Model A/B fallback when no rule fires
                              (LOW_INTENT idle / GENERIC).
  * Verdicts = taxonomy priority chain (P1 remove→PRICE, P2 comparison, P3 bucket≥8→
    PRICE, P4 quality, P5 delivery) evaluated on live features; the offers override
    (view_offers on bucket ≥ 7) sits between P3 and P4 on dwell evals. Model A is the
    at-risk gate on every eval; Model B is the honest fallback at window close only.
  * Single intervention per epoch: any at-risk verdict (rule or model) closes the
    epoch — at most one intervention row per epoch (RC_PAYMENT_ISSUE is the sole
    exception: a checkout-time event that may coexist with the shopping row).
  * 3-state logging: user_response ∈ {NULL (open), 'converted', 'interacted', 'ignored'}.
    Checkout converts every open/interacted row of the epoch; logout or 600s inactivity
    resolves open rows to 'ignored'; CTA clicks/interactions flip rows to 'interacted'
    and append to intervention_actions.
  * Cart emptied via reset/checkout rolls cart_epoch -> next epoch re-arms from scratch.
"""

import json
import time
import threading

from app import ai_client, db, features

import logging

logger = logging.getLogger("decision")
logger.setLevel(logging.INFO)
if not logger.handlers:
    h = logging.StreamHandler()
    h.setFormatter(logging.Formatter("%(asctime)s | %(name)s | %(levelname)s | %(message)s"))
    logger.addHandler(h)

WINDOW_MS = 120_000            # fixed: matches training semantics (t_add .. t_add+120s)
DEBOUNCE_S = 0.8               # debounce on non-decisive event streams
IGNORE_AFTER_S = 600           # unresponded interventions -> 'ignored' (10-min inactivity)
HEARTBEAT_BEAT_MS = 10_000     # frontend posts a heartbeat every 10s on the open PDP

STATE_ALL_CLEAR = "all_clear"
STATE_GUARDRAIL = "guardrail_default"
STATE_SPECIFIC = "specific"
STATE_EVALUATING = "evaluating"

GUARDRAIL_COPY = {
    "headline": "Need a bit more time?",
    "body": "We'll save this for later — your cart is safe.",
}

DECISIVE_TRIGGERS = ("remove_from_cart", "window_close")

_lock = threading.Lock()
_last_request = {}       # session_id -> (monotonic, trigger, user_id)
_epoch_done = {}         # session_id -> cart_epoch already evaluated (legacy; kept for status)
_epoch_closed = {}       # session_id -> cart_epoch whose window_close already evaluated (TRUE close)
_close_timer = {}        # session_id -> threading.Timer scheduled at anchor+WINDOW_MS
_heartbeat_seen = {}     # session_id -> {sku_id: {"first": ts_ms}} (per-SKU dwell registry)
_window_anchor = {}      # session_id -> anchor_ts (to re-arm the close timer after epoch roll)
_eval_serials = {}       # session_id -> Lock: per-session eval serialization
_eval_serials_guard = threading.Lock()


def _eval_serial(session_id: str) -> threading.Lock:
    """Per-session eval mutex: beats, debounced instant evals and the close
    timer for the SAME session never overlap, so their DB writes cannot race
    (SQLite 'database is locked' / verdict-clobbering all-clear upserts)."""
    with _eval_serials_guard:
        return _eval_serials.setdefault(session_id, threading.Lock())


def _epoch_has_intervention(conn, session_id: str, epoch: int) -> bool:
    """True when an intervention row already exists for this epoch — the epoch's
    single verdict has landed. DB truth beats the in-memory _epoch_closed flag:
    it survives eval-thread crashes and is visible to every connection."""
    return conn.execute(
        "SELECT 1 FROM intervention_log WHERE session_id = ? AND cart_epoch = ? LIMIT 1",
        (session_id, epoch),
    ).fetchone() is not None


def _now_ms() -> int:
    return int(time.time() * 1000)


def _epoch_of(conn, user_id: int) -> tuple[str, int] | None:
    row = conn.execute(
        "SELECT cart_epoch, last_epoch_start_ts, session_id FROM user_state WHERE user_id = ?",
        (user_id,),
    ).fetchone()
    if not row or not row["session_id"]:
        return None
    return row["session_id"], row["cart_epoch"]


def _session_anchor(conn, session_id: str, epoch_start_ts: int) -> int | None:
    """first add_to_cart since the last cart-empty event (reset/checkout)."""
    add = conn.execute(
        """
        SELECT MIN(ts_epoch_ms) AS anchor FROM session_events
        WHERE session_id = ? AND event_type = 'add_to_cart' AND ts_epoch_ms > ?
        """,
        (session_id, epoch_start_ts),
    ).fetchone()
    return add["anchor"] if add and add["anchor"] is not None else None


def _upsert_decision(conn, session_id: str, decision: dict, epoch: int) -> None:
    conn.execute(
        """
        INSERT INTO current_decision
            (session_id, ts, state, at_risk, risk_score, root_cause_id, confidence,
             guardrail_applied, headline, body, explanation, shap_drivers, intervention_id,
             epoch_ts, similar_products_json, anchor_product_json, offer_type, offer_expires_at,
             decision_source)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(session_id) DO UPDATE SET
            ts=excluded.ts, state=excluded.state, at_risk=excluded.at_risk,
            risk_score=excluded.risk_score, root_cause_id=excluded.root_cause_id,
            confidence=excluded.confidence, guardrail_applied=excluded.guardrail_applied,
            headline=excluded.headline, body=excluded.body,
            explanation=excluded.explanation, shap_drivers=excluded.shap_drivers,
            intervention_id=excluded.intervention_id, epoch_ts=excluded.epoch_ts,
            similar_products_json=excluded.similar_products_json,
            anchor_product_json=excluded.anchor_product_json,
            offer_type=excluded.offer_type, offer_expires_at=excluded.offer_expires_at,
            decision_source=excluded.decision_source
        """,
        (
            session_id,
            decision.get("ts"),
            decision.get("state"),
            decision.get("at_risk", 0),
            decision.get("risk_score", 0.0),
            decision.get("root_cause_id"),
            decision.get("confidence"),
            decision.get("guardrail_applied", 0),
            decision.get("headline", ""),
            decision.get("body", ""),
            decision.get("explanation", ""),
            decision.get("shap_drivers"),
            decision.get("intervention_id"),
            epoch,
            json.dumps(decision.get("similar_products") or []),
            json.dumps(decision.get("anchor_product") or None),
            decision.get("offer_type"),
            decision.get("offer_expires_at"),
            decision.get("decision_source"),
        ),
    )
    try:
        from app import ws
        payload = {"session_id": session_id, **decision}
        ws.manager.notify_session_sync(session_id, payload)
    except Exception as e:
        logger.debug("[WS] Push failed: %s", e)


def _upsert_intervention(conn, session_id: str, ts: str, cause: str,
                         explanation: str, headline: str, body: str,
                         features_json: str | None = None, shap_drivers: str | None = None,
                         decision_source: str = "model", cart_epoch: int = 1) -> int:
    """Insert (or update, per session+cause+epoch) the intervention row and return its id.
    features_json caches the exact evaluated feature vector so on-demand admin
    explainability (Gemini) can replug it later without recomputation.
    NOTE: cart_epoch must be passed explicitly — the column default is only a
    backstop; relying on it would pin every epoch to 1."""
    conn.execute(
        """
        INSERT INTO intervention_log
            (ts, session_id, cart_epoch, root_cause_id, explanation, headline, body, llm_used, features_json, shap_drivers, decision_source)
        VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?)
        ON CONFLICT(session_id, root_cause_id, cart_epoch) DO UPDATE SET
            ts=excluded.ts, explanation=excluded.explanation,
            headline=excluded.headline, body=excluded.body,
            features_json=excluded.features_json, shap_drivers=excluded.shap_drivers,
            decision_source=excluded.decision_source
        """,
        (ts, session_id, cart_epoch, cause, explanation, headline, body,
         features_json, shap_drivers, decision_source),
    )
    return conn.execute(
        "SELECT id FROM intervention_log WHERE session_id = ? AND root_cause_id = ? "
        "ORDER BY id DESC LIMIT 1",
        (session_id, cause),
    ).fetchone()["id"]


def _product_context(conn, session_id: str, anchor_ts: int) -> dict | None:
    """Product/offer context for the most recently touched SKU in the window
    (feeds the Gemini copy prompt — catalog data only, never the clickstream).

    The comparison set is built from the products the customer ACTUALLY touched
    in this window: the comparison category is the one with the most distinct
    SKUs touched (the group they're deciding between), the anchor is the most
    recently touched product IN that category, and the alternatives are the
    other same-category touches (most recent first). A static similar_skus list
    is only a fallback when nothing was touched in a shared category."""
    row = conn.execute(
        """
        SELECT sku_id FROM session_events
        WHERE session_id = ? AND event_type != 'search' AND sku_id IS NOT NULL
          AND ts_epoch_ms >= ? AND ts_epoch_ms <= ?
        ORDER BY ts_epoch_ms DESC LIMIT 1
        """,
        (session_id, anchor_ts, anchor_ts + WINDOW_MS),
    ).fetchone()
    if not row:
        return None
    most_recent_sku = row["sku_id"]
    p = conn.execute("SELECT * FROM products WHERE sku_id = ?", (most_recent_sku,)).fetchone()
    if not p:
        return None

    # Distinct SKUs touched in this window with their latest touch timestamp.
    touched = conn.execute(
        """
        SELECT sku_id, MAX(ts_epoch_ms) AS last_ts FROM session_events
        WHERE session_id = ? AND event_type IN ('add_to_cart', 'product_detail_view', 'remove_from_cart')
          AND sku_id IS NOT NULL AND ts_epoch_ms >= ? AND ts_epoch_ms <= ?
        GROUP BY sku_id ORDER BY MAX(ts_epoch_ms) DESC
        """,
        (session_id, anchor_ts, anchor_ts + WINDOW_MS),
    ).fetchall()
    if not touched:
        return None

    # Group touched SKUs by category; the comparison category is the one with
    # the most distinct SKUs (>= 2 means the customer is deciding between them).
    by_cat: dict[str, list[str]] = {}
    for t in touched:
        cat = _category_of(conn, t["sku_id"])
        by_cat.setdefault(cat, []).append(t["sku_id"])

    comp_cat = max(by_cat.items(), key=lambda kv: len(kv[1]))[0]
    comp_skus = by_cat.get(comp_cat, [])
    if len(comp_skus) >= 2:
        # Real comparison set — products the customer ACTUALLY touched.
        anchor_sku = comp_skus[0]  # most recently touched within the set
        alt_skus = comp_skus[1:3]
    else:
        # No same-category comparison: the anchor is the product the customer
        # actually touched. The catalog's static similar_skus list is noise —
        # NEVER a fallback for the anchor or the alternatives grid (a similar
        # product is not in the cart and must never drive offer copy).
        anchor_sku = most_recent_sku
        alt_skus = []

    anchor = conn.execute(
        "SELECT sku_id, title, price_inr, rating, brand, category, review_count, "
        "emi_available, shipping_timeline, review_summary FROM products WHERE sku_id = ?",
        (anchor_sku,),
    ).fetchone()
    if not anchor:
        return None

    sim_products = []
    for sku in alt_skus:
        s = conn.execute(
            "SELECT sku_id, title, price_inr, rating, review_count, emi_available, "
            "shipping_timeline FROM products WHERE sku_id = ?", (sku,),
        ).fetchone()
        if s:
            sim_products.append({
                "sku_id": s["sku_id"], "title": s["title"],
                "price_inr": s["price_inr"], "rating": s["rating"],
                "review_count": s["review_count"], "emi_available": s["emi_available"],
                "shipping_timeline": s["shipping_timeline"],
            })
    return {
        "title": anchor["title"],
        "brand": anchor["brand"],
        "price_inr": anchor["price_inr"],
        "category": anchor["category"],
        "rating": anchor["rating"],
        "review_count": anchor["review_count"],
        "emi_available": anchor["emi_available"],
        "shipping_timeline": anchor["shipping_timeline"],
        "review_summary": anchor["review_summary"],
        "anchor_product": {"sku_id": anchor["sku_id"], "title": anchor["title"],
                           "price_inr": anchor["price_inr"], "rating": anchor["rating"],
                           "review_count": anchor["review_count"],
                           "emi_available": anchor["emi_available"],
                           "shipping_timeline": anchor["shipping_timeline"]},
        "similar_products": sim_products,
    }


def _category_of(conn, sku_id: str) -> str | None:
    r = conn.execute("SELECT category FROM products WHERE sku_id = ?", (sku_id,)).fetchone()
    return r["category"] if r else None


def _sweep_ignored(conn) -> None:
    """Open interventions older than IGNORE_AFTER_S become 'ignored' — the
    10-minute inactivity resolution rule of the 3-state model."""
    cutoff = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(time.time() - IGNORE_AFTER_S))
    rows = conn.execute(
        "SELECT id FROM intervention_log WHERE user_response IS NULL AND ts < ?",
        (cutoff,),
    ).fetchall()
    now = _now_ms()
    for r in rows:
        conn.execute(
            "UPDATE intervention_log SET user_response = 'ignored', responded_ts = ? WHERE id = ?",
            (now, r["id"]),
        )


def _cancel_close_timer(session_id: str) -> None:
    with _lock:
        t = _close_timer.pop(session_id, None)
    if t:
        t.cancel()


def _schedule_close(conn, session_id: str, user_id: int, anchor_ts: int) -> None:
    """One-shot timer that fires the window-close evaluation 120s after the epoch
    anchor — only if no decisive evaluation has already resolved the epoch."""
    with _lock:
        if _window_anchor.get(session_id) == anchor_ts and session_id in _close_timer:
            return
        _window_anchor[session_id] = anchor_ts
    _cancel_close_timer(session_id)
    delay_s = (anchor_ts + WINDOW_MS - _now_ms()) / 1000.0 + DEBOUNCE_S
    t = threading.Timer(max(delay_s, 0.5), _evaluate, args=[session_id, "window_close", user_id])
    t.daemon = True
    with _lock:
        _close_timer[session_id] = t
    t.start()
    logger.info("[%s] close timer set for +%.1fs (anchor=%d)",
                session_id[:12], max(delay_s, 0.5), anchor_ts)


def _log_eval_row(conn, session_id: str, trigger: str, result: dict,
                  decision_source: str = "model") -> None:
    risk = result.get("abandonment_probability_raw")
    conf = result.get("confidence_score_raw")
    conn.execute(
        "INSERT INTO evaluation_log (ts, session_id, trigger_event, at_risk, risk_score, "
        "root_cause_id, confidence, guardrail_applied, decision_source) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            time.strftime("%Y-%m-%d %H:%M:%S"),
            session_id,
            trigger,
            int(result.get("at_risk", 0)),
            float(risk) if risk is not None else None,
            result.get("root_cause_id", "RC_GENERIC"),
            float(conf) if conf is not None else None,
            int(result.get("guardrail_applied", 0)),
            decision_source,
        ),
    )


def _mark_closed(session_id: str, epoch: int) -> None:
    """Closes the epoch after its single intervention verdict lands (window_close,
    any at-risk model verdict, or a deterministic trigger). The epoch is DONE —
    later events are logged to session_events only (admin trail) until cart reset
    or checkout rolls cart_epoch, which clears this flag via reset_session()."""
    with _lock:
        _epoch_done[session_id] = epoch
        _epoch_closed[session_id] = epoch
        _heartbeat_seen.pop(session_id, None)
    _cancel_close_timer(session_id)


def _instant_verdict(feats: dict) -> tuple[str, str] | tuple[None, None]:
    """Instant-scope taxonomy rules (add/view/search events, debounced):
    P1 (explicit removal) and P2 (comparison) only — everything else needs
    dwell and stays quiet."""
    if feats.get("remove_from_cart_count", 0) >= 1:
        return "RC_PRICE", "taxonomy_rule"
    skus = feats.get("unique_skus_viewed", 0)
    if skus >= 2 and skus > feats.get("unique_categories_viewed", 1):
        return "RC_COMPARISON", "taxonomy_rule"
    return None, None


def _taxonomy_verdict(conn, session_id: str, feats: dict, anchor: int,
                      beat_scope: bool, close_scope: bool) -> tuple[str, str] | tuple[None, None]:
    """Dwell/close-scope taxonomy chain — live tagger semantics
    (tag_root_causes_120s.py), with the offers override between P3 and P4.
    Returns (cause, decision_source) or (None, None) when no rule fires
    (window close then falls back to Model A/B)."""
    removes = feats.get("remove_from_cart_count", 0)
    skus = feats.get("unique_skus_viewed", 0)
    cats = feats.get("unique_categories_viewed", 1)
    bucket = float(feats.get("max_price_bucket") or 7.0)
    views = feats.get("detail_views", 0)
    duration = feats.get("session_duration_sec", 0) or 0
    search = feats.get("search_count", 0)

    if removes >= 1:
        return "RC_PRICE", "taxonomy_rule"          # P1
    if skus >= 2 and skus > cats:
        return "RC_COMPARISON", "taxonomy_rule"     # P2
    if beat_scope or close_scope:
        offer_views = conn.execute(
            "SELECT COUNT(*) AS c FROM session_events WHERE session_id = ? "
            "AND event_type = 'view_offers' AND ts_epoch_ms >= ? AND ts_epoch_ms <= ?",
            (session_id, anchor, anchor + WINDOW_MS),
        ).fetchone()["c"]
        if offer_views > 0 and bucket >= 7.0:
            return "RC_PRICE", "deterministic_override"  # offers override (P3 zone)
        if bucket >= 8.0:
            return "RC_PRICE", "taxonomy_rule"      # P3 — high-ticket price friction
    if views >= 2 and skus <= 2 and duration >= 15 and search == 0:
        return "RC_QUALITY", "taxonomy_rule"        # P4 — quality scrutiny (dwell)
    if bucket <= 5.0 and views <= 2 and duration > 20:
        return "RC_DELIVERY", "taxonomy_rule"       # P5 — low-basket delivery concern
    # P6/P7 unreachable on live timed evals (first beat >= 10s; close is 120s):
    # Model A/B owns LOW_INTENT/GENERIC at window close.
    return None, None


def _rule_copy(conn, cause: str, product_ctx: dict | None) -> tuple[str, str]:
    """Deterministic template copy for taxonomy verdicts (pipeline COPY_VARIANTS
    parity) — built from catalog data only, never fabricated."""
    anchor = product_ctx or {}
    short = _short_title(anchor.get("title") or "")
    brand = anchor.get("brand") or ""
    rating = anchor.get("rating") or "n/a"
    shipping = anchor.get("shipping_timeline") or "1-Day Express Shipping"
    if cause == "RC_COMPARISON":
        alts = anchor.get("similar_products") or []
        alt1 = _short_title(alts[0]["title"]) if alts else "your other pick"
        alt2 = _short_title(alts[1]["title"]) if len(alts) > 1 else None
        if alt2:
            body = f"See how {short} stacks up against {alt1} and {alt2} before deciding."
        else:
            body = f"See how {short} stacks up against {alt1} before deciding."
        return "Same class, different prices", body
    if cause == "RC_QUALITY":
        return (f"Quality-check {short} before you buy",
                f"Verified buyer reviews summarize why {brand} earns {rating}/5 — "
                "scan the highlights in 60 seconds.")
    if cause == "RC_DELIVERY":
        return (f"{shipping} — order with zero risk",
                f"{short} ships quickly and returnable within 30 days, no questions asked.")
    return ("We noticed you're hesitating",
            "Tell us what's holding you back and we'll help.")


def _evaluate(session_id: str, trigger: str, user_id: int,
              epoch: int | None = None, epoch_start_ts: int | None = None) -> None:
    with _eval_serial(session_id):
        _evaluate_locked(session_id, trigger, user_id, epoch, epoch_start_ts)


def _evaluate_locked(session_id: str, trigger: str, user_id: int,
                     epoch: int | None = None, epoch_start_ts: int | None = None) -> None:
    conn = db.get_conn()
    is_close_trigger = trigger == "window_close"
    try:
        if epoch is None:
            ep = _epoch_of(conn, user_id)
            if ep is None or ep[0] != session_id:
                return
            session_id, epoch = ep
        epoch_start_ts = epoch_start_ts if epoch_start_ts is not None else _epoch_start(conn, user_id)

        # ── Epoch-closed check: after window_close evaluated, this epoch has
        # delivered its final verdict. No further events evaluate until
        # reset/checkout rolls a fresh cart_epoch (handled by reset_session).
        if _epoch_closed.get(session_id) == epoch:
            if trigger in DECISIVE_TRIGGERS:
                logger.info("[%s] epoch %s closed — %s logged but not evaluated",
                            session_id[:12], epoch, trigger)
            return

        anchor = _session_anchor(conn, session_id, epoch_start_ts)
        if anchor is None:
            _sweep_ignored(conn)
            conn.commit()
            return

        # Empty cart: no epoch is active (only reset/checkout can empty it — and a
        # remove that empties the cart STILL evaluates: every remove is decisive).
        empty = conn.execute(
            "SELECT COUNT(*) AS c FROM cart_items WHERE user_id = ?", (user_id,)
        ).fetchone()["c"] == 0
        if empty and trigger not in DECISIVE_TRIGGERS:
            # Nothing to nudge; the epoch's single eval has not fired yet but the
            # cart is empty outside a decisive event — stay quiet and re-arm.
            _sweep_ignored(conn)
            conn.commit()
            return

        now = _now_ms()
        feats = features.compute_features(conn, session_id, anchor, now)
        if feats is None:
            _schedule_close(conn, session_id, user_id, anchor)
            conn.commit()
            return

        # Trigger scope is decided in the verdict phase below: instant events
        # (add/view/search) check only P1/P2; heartbeat beats and window close
        # run the full taxonomy chain. No heuristic gates — the rules own it.

        if trigger == "window_close":
            _mark_closed(session_id, epoch)

        # ── Evaluating state (frontend shows the composing bar while this call runs).
        # Heartbeat beats are background checks: they never flash the composing
        # bar or touch current_decision unless they land a verdict.
        ts = time.strftime("%Y-%m-%d %H:%M:%S")
        if trigger != "heartbeat":
            _upsert_decision(conn, session_id, {
                "ts": ts, "state": STATE_EVALUATING, "at_risk": 0, "risk_score": 0.0,
                "root_cause_id": None, "confidence": None, "guardrail_applied": 0,
                "headline": "", "body": "", "explanation": "", "shap_drivers": None,
                "intervention_id": None,
            }, epoch)
            conn.commit()

        product_ctx = _product_context(conn, session_id, anchor)
        try:
            result = ai_client.evaluate(session_id, feats, product_ctx)
        except Exception as e:
            logger.error("[%s] evaluate failed: %s — fail open (no widget)", session_id[:12], e)
            _log_eval_row(conn, session_id, trigger, {"at_risk": 0, "root_cause_id": "ERROR",
                                                      "abandonment_probability_raw": 0.0,
                                                      "confidence_score_raw": 0.5,
                                                      "guardrail_applied": 0})
            _upsert_decision(conn, session_id, {
                "ts": ts, "state": STATE_ALL_CLEAR, "at_risk": 0, "risk_score": 0.0,
                "root_cause_id": "ERROR", "confidence": 0.5, "guardrail_applied": 0,
                "headline": "", "body": "", "explanation": "ai unavailable",
                "shap_drivers": None, "intervention_id": None,
            }, epoch)
            conn.commit()
            return

        at_risk = bool(result.get("at_risk"))
        risk = float(result.get("abandonment_probability_raw", 0.0))

        # ── Verdict phase ────────────────────────────────────────────────────
        # The taxonomy owns the cause: instant events (add/view/search) check
        # only P1/P2; heartbeat beats and window close run the full chain.
        # Model A is the at-risk gate on every eval; Model B is the honest
        # fallback ONLY at window close when no rule fires (P6/P7 — LOW_INTENT /
        # GENERIC — are unreachable on live timed evals, so the model owns them).
        instant_scope = trigger not in ("heartbeat", "window_close")
        is_beat = trigger == "heartbeat"
        is_close = trigger == "window_close"

        cause = None
        decision_source = None
        if at_risk:
            if instant_scope:
                cause, decision_source = _instant_verdict(feats)
            else:
                cause, decision_source = _taxonomy_verdict(
                    conn, session_id, feats, anchor, is_beat, is_close)

        confidence = None
        guardrail = False
        copy_source = "template"
        if cause is None:
            if not is_close:
                # No rule in scope on an instant/beat event — stay quiet and
                # keep the epoch armed (the 120s close is the final verdict).
                scope_name = "instant" if instant_scope else "beat"
                logger.info("[%s] EVAL: at_risk=%s no rule in %s scope — quiet",
                            session_id[:12], at_risk, scope_name)
                _log_eval_row(conn, session_id, trigger, {
                    "at_risk": int(at_risk), "abandonment_probability_raw": risk,
                    "root_cause_id": None, "confidence_score_raw": None,
                    "guardrail_applied": 0,
                }, "taxonomy_rule")
                if not is_beat and not _epoch_has_intervention(conn, session_id, epoch):
                    _upsert_decision(conn, session_id, {
                        "ts": ts, "state": STATE_ALL_CLEAR, "at_risk": int(at_risk),
                        "risk_score": risk, "root_cause_id": None, "confidence": None,
                        "guardrail_applied": 0, "headline": "", "body": "",
                        "explanation": f"No taxonomy rule fired in {scope_name} scope — quiet.",
                        "shap_drivers": result.get("shap_drivers"),
                        "intervention_id": None,
                    }, epoch)
                _schedule_close(conn, session_id, user_id, anchor)
                _sweep_ignored(conn)
                conn.commit()
                return

            # Window close, no rule fired → Model A/B fallback (honest final verdict).
            cause = result.get("root_cause_id", "RC_GENERIC")
            decision_source = "model"
            confidence = float(result.get("confidence_score_raw", 0.5))
            guardrail = bool(result.get("guardrail_applied"))
            copy_source = result.get("copy_source", "template")

        if decision_source == "model":
            explanation = result.get("explanation", "")
        else:
            explanation = (
                f"Taxonomy verdict: {cause} matched live features "
                f"({'instant' if instant_scope else 'beat' if is_beat else 'close'} scope) — "
                "deterministic P1–P7 chain (bypasses Model B)."
            )

        logger.info("[%s] EVAL: at_risk=%s cause=%s conf=%s risk=%s guardrail=%s copy=%s trigger=%s source=%s",
                    session_id[:12], at_risk, cause,
                    f"{confidence:.3f}" if confidence is not None else "None",
                    f"{risk:.3f}", guardrail, copy_source, trigger, decision_source)
        _log_eval_row(conn, session_id, trigger, {
            "at_risk": int(at_risk), "abandonment_probability_raw": risk,
            "root_cause_id": cause, "confidence_score_raw": confidence,
            "guardrail_applied": int(guardrail),
        }, decision_source)

        base = {
            "ts": ts, "at_risk": int(at_risk), "risk_score": risk,
            "root_cause_id": cause, "confidence": confidence,
            "guardrail_applied": int(guardrail),
            "explanation": explanation,
            "shap_drivers": result.get("shap_drivers"),
            "decision_source": decision_source,
            "similar_products": (product_ctx or {}).get("similar_products") or [],
            "anchor_product": (product_ctx or {}).get("anchor_product") or None,
        }

        # Removal-triggered widgets: the item is already gone — the standard
        # "your cart is safe" copy would lie. Use removal-aware body instead.
        removal_body = None
        if trigger == "remove_from_cart" and at_risk:
            title = (product_ctx or {}).get("title") or ""
            short = _short_title(title)
            removal_body = (
                f"Changed your mind? {short} is a quick search away — "
                "add it back and today's offer stays alive."
            )

        if not at_risk:
            # Organic / not at risk: verdict recorded, nothing shown.
            if not is_beat and not _epoch_has_intervention(conn, session_id, epoch):
                _upsert_decision(conn, session_id, {**base, "state": STATE_ALL_CLEAR,
                                                    "headline": "", "body": ""}, epoch)
            if not is_close:
                _schedule_close(conn, session_id, user_id, anchor)
            _sweep_ignored(conn)
            conn.commit()
            return

        # ── Widget path (single intervention per epoch — closes after this) ──
        offer_type = offer_expires_at = None
        if cause == "RC_PRICE":
            # Storefront is authoritative for RC_PRICE copy — regardless of
            # whether the cause came from the taxonomy or the Model B fallback:
            # the matrix picks EMI or free-delivery deterministically, anchored
            # on the CART (the item that would pay) — never the context anchor,
            # which may not be in the cart.
            headline, body, offer_type, offer_expires_at = _offer_copy(conn, user_id)
            base["offer_type"] = offer_type
            base["offer_expires_at"] = offer_expires_at
            base["anchor_product"] = _cart_anchor_product(conn, user_id)
            if removal_body:
                body = removal_body
        elif decision_source == "model":
            if guardrail or (confidence is not None and confidence < 0.60):
                # Genuine low-confidence guardrail: honest soft nudge.
                body = removal_body or GUARDRAIL_COPY["body"]
                iv_id = _upsert_intervention(conn, session_id, ts, cause, base["explanation"],
                                             GUARDRAIL_COPY["headline"], body,
                                             features_json=json.dumps(feats) if feats else None,
                                             shap_drivers=result.get("shap_drivers"),
                                             decision_source="model", cart_epoch=epoch)
                _upsert_decision(conn, session_id, {**base, "state": STATE_GUARDRAIL,
                                                    "headline": GUARDRAIL_COPY["headline"],
                                                    "body": body,
                                                    "intervention_id": iv_id}, epoch)
                # Phase 1: Single intervention per epoch — close after any at-risk verdict.
                _mark_closed(session_id, epoch)
                _sweep_ignored(conn)
                conn.commit()
                return
            headline = result.get("intervention_headline")
            body = removal_body or result.get("intervention_body")
            if copy_source == "gemini":
                conn.execute(
                    "UPDATE intervention_log SET llm_used = 1 WHERE session_id = ? AND root_cause_id = ?",
                    (session_id, cause),
                )
        else:
            headline, body = _rule_copy(conn, cause, product_ctx)

        # Single-intervention guarantee, enforced at WRITE time too: if another
        # eval landed a verdict while this one was in flight, the epoch is
        # closed — this verdict loses the race and is dropped. The window-close
        # eval is exempt: it closed the epoch at entry (its own final verdict)
        # and is the only eval that can reach this point with the epoch closed.
        if not is_close_trigger and _epoch_has_intervention(conn, session_id, epoch):
            logger.info("[%s] eval raced a delivered epoch — verdict dropped (trigger=%s)",
                        session_id[:12], trigger)
            _sweep_ignored(conn)
            conn.commit()
            return

        iv_id = _upsert_intervention(conn, session_id, ts, cause, base["explanation"],
                                     headline, body,
                                     features_json=json.dumps(feats) if feats else None,
                                     shap_drivers=result.get("shap_drivers"),
                                     decision_source=decision_source, cart_epoch=epoch)
        _upsert_decision(conn, session_id, {**base, "state": STATE_SPECIFIC,
                                            "headline": headline,
                                            "body": body,
                                            "intervention_id": iv_id}, epoch)
        # Phase 1: Single intervention per epoch — close after any at-risk verdict.
        _mark_closed(session_id, epoch)

        _sweep_ignored(conn)
        conn.commit()
    finally:
        conn.close()


def _epoch_start(conn, user_id: int) -> int:
    row = conn.execute("SELECT last_epoch_start_ts FROM user_state WHERE user_id = ?", (user_id,)).fetchone()
    return row["last_epoch_start_ts"] if row else 0


def request_evaluation(user_id: int, session_id: str, trigger: str) -> None:
    """Immediate evaluation for decisive triggers (remove_from_cart, window_close)
    and dwell beats (heartbeat); debounced evaluation for non-decisive events
    (add_to_cart, product_detail_view, search, search_click)."""
    if trigger in DECISIVE_TRIGGERS or trigger == "heartbeat":
        threading.Thread(target=_evaluate, args=[session_id, trigger, user_id]).start()
    else:
        with _lock:
            _last_request[session_id] = (time.monotonic(), trigger, user_id)
        threading.Timer(DEBOUNCE_S, _debounced_eval, args=[session_id]).start()


def _debounced_eval(session_id: str) -> None:
    with _lock:
        req = _last_request.pop(session_id, None)
        if req is None:
            return
        age = time.monotonic() - req[0]
        if age < DEBOUNCE_S - 0.05:
            _last_request[session_id] = req  # superseded by a newer request
            # Re-arm: the request still owes an evaluation — schedule the next
            # debounce tick instead of stranding it until another timer fires.
            threading.Timer(max(DEBOUNCE_S - age, 0.05), _debounced_eval,
                            args=[session_id]).start()
            return
        trigger, user_id = req[1], req[2]
    _evaluate(session_id, trigger, user_id)


def register_heartbeat(user_id: int, session_id: str, sku_id: str, ts_ms: int | None = None) -> bool:
    """A 10s dwell beat for a single SKU. EVERY beat triggers an evaluation
    (trigger='heartbeat'); the taxonomy decides whether anything is due at this
    dwell depth (P3 high-ticket ~10s, P4 quality ~20s, offers override, …).
    Dwell is tracked per SKU (never pooled) for heartbeat_dwell()/admin, and
    the registry is cleared only by reset_session (cart empty/checkout)."""
    now = ts_ms or _now_ms()
    with _lock:
        rec = _heartbeat_seen.setdefault(session_id, {}).setdefault(sku_id, {"first": now})
        if not rec.get("first"):
            rec["first"] = now
    request_evaluation(user_id, session_id, "heartbeat")
    return True


def heartbeat_dwell(session_id: str, sku_id: str) -> int:
    """Current dwell (ms) for a SKU in this session — used for logging/admin."""
    with _lock:
        rec = _heartbeat_seen.get(session_id, {}).get(sku_id)
    return (_now_ms() - rec["first"]) if rec else 0


def get_epoch_status(user_id: int, session_id: str) -> dict:
    conn = db.get_conn()
    try:
        ep = _epoch_of(conn, user_id)
        if ep is None:
            return {"epoch_closed": False, "frozen": False, "epoch": 0, "status": "no_history"}
        _, epoch = ep
        closed = _epoch_closed.get(session_id) == epoch
        dec = conn.execute(
            "SELECT state, root_cause_id, headline, intervention_id FROM current_decision WHERE session_id = ?",
            (session_id,),
        ).fetchone()
        return {
            "epoch_closed": closed,
            "frozen": closed,  # back-compat with heartbeat route / PDP log tone
            "epoch": epoch,
            "status": f"epoch_{epoch}_{'closed' if closed else 'active'}",
            "root_cause_id": dec["root_cause_id"] if dec else None,
            "headline": dec["headline"] if dec else None,
            "intervention_id": dec["intervention_id"] if dec else None,
        }
    finally:
        conn.close()


def reset_session(user_id: int, session_id: str) -> None:
    """Cart reset / new epoch: clears closure + heartbeat history so the next
    add-to-cart re-arms a fresh 120s window."""
    with _lock:
        _epoch_done.pop(session_id, None)
        _epoch_closed.pop(session_id, None)
        _heartbeat_seen.pop(session_id, None)
        _window_anchor.pop(session_id, None)
        _last_request.pop(session_id, None)
    # _cancel_close_timer takes _lock itself — must run OUTSIDE the block above
    # (non-reentrant Lock: nested acquisition self-deadlocks, wedging every
    # subsequent cart POST while holding _lock forever).
    _cancel_close_timer(session_id)


def trigger_delivery_intervention(user_id: int, session_id: str, product_ctx: dict | None = None) -> dict | None:
    """Direct RC_DELIVERY intervention — bypasses Model A/B entirely.
    Fires immediately when user clicks 'Learn More' on the delivery section.
    Marks epoch closed after pushing."""
    conn = db.get_conn()
    try:
        ep = _epoch_of(conn, user_id)
        if ep is None or ep[0] != session_id:
            return None
        _, epoch = ep

        # Don't fire if epoch is already closed
        if _epoch_closed.get(session_id) == epoch:
            logger.info("[%s] delivery trigger skipped — epoch already closed", session_id[:12])
            return None

        ts = time.strftime("%Y-%m-%d %H:%M:%S")
        cause = "RC_DELIVERY"

        # Build copy from product context
        shipping = "Arriving quickly"
        short = "this item"
        if product_ctx:
            shipping = product_ctx.get("shipping_timeline") or shipping
            title = product_ctx.get("title") or ""
            words = title.split("(")[0].strip().split()
            short = " ".join(words[:4]) + ("…" if len(words) > 4 else "") if words else short

        headline = f"Arriving fast — {shipping}, free returns"
        body = f"Order {short} today; returns are on us if it's not right for you."
        explanation = "Signal: user explicitly clicked Delivery Learn More — direct RC_DELIVERY trigger (bypasses ML)."

        iv_id = _upsert_intervention(conn, session_id, ts, cause, explanation, headline, body,
                                     decision_source="deterministic_override", cart_epoch=epoch)

        decision = {
            "ts": ts, "state": STATE_SPECIFIC, "at_risk": 1, "risk_score": None,
            "root_cause_id": cause, "confidence": None, "guardrail_applied": 0,
            "headline": headline, "body": body, "explanation": explanation,
            "shap_drivers": None, "intervention_id": iv_id,
            "decision_source": "deterministic_override",
        }
        if product_ctx and product_ctx.get("sku_id"):
            decision["anchor_product"] = {
                "sku_id": product_ctx["sku_id"],
                "title": product_ctx.get("title"),
                "brand": product_ctx.get("brand"),
                "price_inr": product_ctx.get("price_inr"),
                "shipping_timeline": product_ctx.get("shipping_timeline"),
            }
        _upsert_decision(conn, session_id, decision, epoch)
        _mark_closed(session_id, epoch)

        conn.commit()
        logger.info("[%s] DIRECT DELIVERY TRIGGER: iv_id=%d — epoch closed", session_id[:12], iv_id)
        return {"intervention_id": iv_id, "headline": headline, "body": body}
    finally:
        conn.close()


def _cart_anchor_product(conn, user_id: int) -> dict | None:
    """First cart item as the offer anchor (RC_PRICE verdicts) — the product
    the offer actually touches: the EMI item, or part of the free-delivery
    order. Never a product that isn't in the cart."""
    row = conn.execute(
        "SELECT c.sku_id, p.title, p.price_inr, p.emi_available, p.shipping_timeline "
        "FROM cart_items c JOIN products p ON p.sku_id = c.sku_id "
        "WHERE c.user_id = ? ORDER BY c.added_ts LIMIT 1", (user_id,),
    ).fetchone()
    if not row:
        return None
    return {
        "sku_id": row["sku_id"], "title": row["title"], "price_inr": row["price_inr"],
        "emi_available": row["emi_available"], "shipping_timeline": row["shipping_timeline"],
    }


def monthly_emi(price_inr: float) -> int:
    """No-cost EMI installment: price split into 3, rounded to the nearest 10."""
    return max(int(round(int(price_inr) / 3 / 10) * 10), 0)


def preview_remove_intervention(user_id: int, session_id: str, sku_id: str) -> dict | None:
    """Synchronous RC_PRICE removal gate (blocking modal). Evaluates BEFORE the
    item is deleted — with the removal counted as if it already happened (temp
    in-transaction event), so the verdict matches the real post-delete eval;
    the frontend only performs the real remove after the modal resolves.
    Returns a modal payload when the removal should be blocked
    (at-risk + RC_PRICE cause). The 0.60 confidence guardrail gate is
    deliberately bypassed here: the guardrail exists to avoid wrong-copy
    widgets, but the modal copy is removal-context-specific, so a low-
    confidence RC_PRICE removal still gets the modal. Creates the epoch's
    single intervention row and closes the epoch; the row resolves via the
    modal actions (interact / ignore) or checkout conversion."""
    conn = db.get_conn()
    try:
        ep = _epoch_of(conn, user_id)
        if ep is None or ep[0] != session_id:
            return None
        _, epoch = ep
        if _epoch_closed.get(session_id) == epoch:
            return None  # single intervention per epoch already delivered

        p = conn.execute("SELECT * FROM products WHERE sku_id = ?", (sku_id,)).fetchone()
        if not p:
            return None

        epoch_start_ts = _epoch_start(conn, user_id)
        anchor = _session_anchor(conn, session_id, epoch_start_ts)
        if anchor is None:
            return None

        # Evaluate the session AS IF the removal already happened: the removal
        # is the strongest at-risk signal and the real post-delete eval sees it
        # — the preview must produce the same verdict. The temp event lives in
        # this transaction only (deleted before any commit, so it never persists
        # when the modal's keep-path resolves).
        now = _now_ms()
        cur = conn.execute(
            "INSERT INTO session_events (session_id, user_id, event_type, sku_id, ts_epoch_ms) "
            "VALUES (?, ?, 'remove_from_cart', ?, ?)",
            (session_id, user_id, sku_id, now),
        )
        feats = features.compute_features(conn, session_id, anchor, now)
        conn.execute("DELETE FROM session_events WHERE id = ?", (cur.lastrowid,))
        if feats is None:
            return None
        product_ctx = _product_context(conn, session_id, anchor)
        try:
            result = ai_client.evaluate(session_id, feats, product_ctx)
        except Exception as e:
            logger.error("[%s] remove-preview evaluate failed: %s — plain remove", session_id[:12], e)
            return None
        # P1 verdict: a removal is RC_PRICE by definition (taxonomy priority 1).
        # Model A still gates the modal; Model B's cause is never consulted.
        _log_eval_row(conn, session_id, "remove_preview", {
            "at_risk": int(bool(result.get("at_risk"))),
            "abandonment_probability_raw": float(result.get("abandonment_probability_raw", 0.0)),
            "root_cause_id": "RC_PRICE",
            "confidence_score_raw": None,
            "guardrail_applied": 0,
        }, "taxonomy_rule")
        if not bool(result.get("at_risk")):
            conn.commit()  # persist the eval trail only; no intervention rows pending
            return None

        # ── Modal path: the epoch's single intervention ──
        ts = time.strftime("%Y-%m-%d %H:%M:%S")
        price = int(p["price_inr"])
        monthly = monthly_emi(price)
        short = _short_title(p["title"])
        offer_type, offer_expires_at = select_offer(conn, user_id)
        if offer_type == "emi":
            tier = "emi"
            headline = f"Split ₹{price:,} into 3 EMIs of ₹{monthly:,}/mo"
            body = f"No-cost EMI on {short} — keep it and pay over time instead of all at once."
        else:
            # Single non-EMI-eligible item (or EMI already on): the keep-path is
            # today's free-delivery offer — no price-drop reminders anymore.
            tier = "free_delivery"
            headline = f"Remove {short}?"
            body = "Keep it and delivery on this order is FREE — today only. Remove it and the offer is gone."
        explanation = "Signal: remove_from_cart with RC_PRICE verdict — blocking removal modal (confidence gate bypassed)."

        iv_id = _upsert_intervention(conn, session_id, ts, "RC_PRICE", explanation, headline, body,
                                     decision_source="taxonomy_rule", cart_epoch=epoch)
        _mark_closed(session_id, epoch)
        conn.commit()
        logger.info("[%s] REMOVE-PREVIEW MODAL: iv_id=%d tier=%s — item kept, epoch closed",
                    session_id[:12], iv_id, tier)
        return {
            "intervention_id": iv_id,
            "sku_id": sku_id,
            "title": p["title"],
            "brand": p["brand"],
            "image_url": p["image_url"],
            "price_inr": price,
            "monthly": monthly,
            "emi_available": int(p["emi_available"] or 0),
            "tier": tier,
            "offer_type": offer_type,
            "offer_expires_at": offer_expires_at,
            "headline": headline,
            "body": body,
        }
    finally:
        conn.close()


def record_interaction(conn, intervention_id: int, response: str,
                       action: str | None = None, payload: dict | None = None) -> dict:
    """3-state respond handler. Every call appends to intervention_actions;
    'interact' additionally flips the open row to 'interacted'. 'dismiss' leaves
    the row open (converted wins later). Returns {session_id, state}."""
    row = conn.execute(
        "SELECT session_id, cart_epoch, user_response FROM intervention_log WHERE id = ?",
        (intervention_id,),
    ).fetchone()
    if not row:
        raise ValueError("intervention not found")
    act = action or ("dismissed" if response == "dismiss" else "interacted")
    conn.execute(
        "INSERT INTO intervention_actions (intervention_id, session_id, cart_epoch, action, action_ts, payload_json) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (intervention_id, row["session_id"], row["cart_epoch"], act, _now_ms(),
         json.dumps(payload) if payload else None),
    )
    state = row["user_response"]
    if response == "interact" and state is None:
        conn.execute(
            "UPDATE intervention_log SET user_response = 'interacted', responded_ts = ?, action = ? "
            "WHERE id = ?",
            (_now_ms(), act, intervention_id),
        )
        state = "interacted"
    if response == "ignore" and state is None:
        # Explicit ignored (removal modal close / remove-anyway): unlike
        # 'dismiss', the row is RESOLVED — it can no longer convert.
        conn.execute(
            "UPDATE intervention_log SET user_response = 'ignored', responded_ts = ?, action = ? "
            "WHERE id = ?",
            (_now_ms(), act, intervention_id),
        )
        state = "ignored"
    return {"session_id": row["session_id"], "state": state}


def mark_converted(conn, user_id: int, session_id: str, order_id: str) -> None:
    """Checkout success: every open or interacted row of the CURRENT cart epoch
    becomes 'converted' (uniform — the cart converted, no cause attribution).
    Rows already 'ignored' stay ignored. Call BEFORE the cart_epoch roll."""
    epoch_row = conn.execute(
        "SELECT cart_epoch FROM user_state WHERE user_id = ?", (user_id,)
    ).fetchone()
    if not epoch_row:
        return
    conn.execute(
        "UPDATE intervention_log SET user_response = 'converted', responded_ts = ?, order_id = ? "
        "WHERE session_id = ? AND cart_epoch = ? "
        "AND (user_response IS NULL OR user_response = 'interacted')",
        (_now_ms(), order_id, session_id, epoch_row["cart_epoch"]),
    )


def mark_ignored_for_logout(conn, session_id: str) -> None:
    """Logout ends the session: all open rows resolve to 'ignored'."""
    conn.execute(
        "UPDATE intervention_log SET user_response = 'ignored', responded_ts = ? "
        "WHERE session_id = ? AND user_response IS NULL",
        (_now_ms(), session_id),
    )


def select_offer(conn, user_id: int) -> tuple[str | None, int | None]:
    """Deterministic RC_PRICE offer selector (SKU-count based):
      • >= 2 distinct SKUs  -> free_delivery (always — delivery is one cart line,
        so the waiver covers the whole order; new items stay covered)
      • 1 SKU, EMI-eligible (products.emi_available) and not already on EMI -> emi
      • 1 SKU, not eligible, OR already on EMI -> free_delivery (fallback)
    Returns (offer_type, offer_expires_at). free_delivery expires at the active
    waiver deadline, or server-local midnight when not yet claimed."""
    rows = conn.execute(
        "SELECT sku_id, emi_enabled FROM cart_items WHERE user_id = ?", (user_id,)
    ).fetchall()
    if not rows:
        return None, None
    wrow = conn.execute(
        "SELECT delivery_waived_until FROM user_state WHERE user_id = ?", (user_id,)
    ).fetchone()
    waiver_until = None
    if wrow and wrow["delivery_waived_until"] and int(wrow["delivery_waived_until"]) > _now_ms():
        waiver_until = int(wrow["delivery_waived_until"])
    from app.routes.cart import _end_of_today_ms
    if len(rows) >= 2:
        return "free_delivery", waiver_until or _end_of_today_ms()
    item = rows[0]
    p = conn.execute(
        "SELECT emi_available FROM products WHERE sku_id = ?", (item["sku_id"],)
    ).fetchone()
    eligible = bool(p and p["emi_available"]) and not item["emi_enabled"]
    if eligible:
        return "emi", None
    return "free_delivery", waiver_until or _end_of_today_ms()


FREE_DELIVERY_COPY = {
    "headline": "Free delivery on this order — today only",
    "body": "Checkout now and delivery is FREE. Add more to your cart — it stays free.",
}


def _short_title(title: str) -> str:
    words = str(title or "").split("(")[0].strip().split()
    return " ".join(words[:4]) + ("…" if len(words) > 4 else "") if words else "this item"


def _offer_copy(conn, user_id: int) -> tuple[str, str, str, int | None]:
    """Builds the RC_PRICE headline/body + offer_type/expires from the matrix,
    anchored on the CART — the item that would actually pay the EMI. Never the
    context anchor: that product may not be in the cart (the Nike-AF1-EMI bug
    class), and EMI copy about a product the user isn't buying is a lie."""
    offer_type, expires = select_offer(conn, user_id)
    if offer_type == "emi":
        rows = conn.execute(
            "SELECT sku_id FROM cart_items WHERE user_id = ?", (user_id,)
        ).fetchall()
        price = 0
        title = "this item"
        if rows:
            p = conn.execute(
                "SELECT price_inr, title FROM products WHERE sku_id = ?", (rows[0]["sku_id"],)
            ).fetchone()
            if p:
                price = int(p["price_inr"] or 0)
                title = p["title"] or title
        monthly = monthly_emi(price)
        headline = f"Split ₹{price:,} into 3 EMIs of ₹{monthly:,}/mo"
        body = f"No-cost EMI on {_short_title(title)} — pay over time instead of all at once."
    else:
        headline = FREE_DELIVERY_COPY["headline"]
        body = FREE_DELIVERY_COPY["body"]
    return headline, body, offer_type, expires


def trigger_payment_intervention(user_id: int, session_id: str) -> dict | None:
    """RC_PAYMENT_ISSUE — checkout-time technical event. NOT subject to the
    epoch-closed gate (payment can fail after the shopping epoch already closed),
    but DOES close the epoch on the way out so no further shopping widget can
    fire alongside the payment-failure UI. Coexists with the shopping row in the
    same epoch via UNIQUE(session_id, root_cause_id, cart_epoch)."""
    conn = db.get_conn()
    try:
        ep = _epoch_of(conn, user_id)
        if ep is None or ep[0] != session_id:
            return None
        _, epoch = ep

        ts = time.strftime("%Y-%m-%d %H:%M:%S")
        cause = "RC_PAYMENT_ISSUE"
        headline = "Payment didn't go through"
        body = "Your payment was declined — contact support to complete your order. Your cart is safe."
        explanation = "Signal: checkout payment failure — direct RC_PAYMENT_ISSUE trigger (bypasses ML, exempt from epoch-closed gate)."

        iv_id = _upsert_intervention(conn, session_id, ts, cause, explanation, headline, body,
                                     decision_source="event", cart_epoch=epoch)
        # No current_decision upsert: the shopping decision (if any) must stay
        # visible; the payment failure surfaces via the checkout response.
        _mark_closed(session_id, epoch)

        conn.commit()
        logger.info("[%s] PAYMENT TRIGGER: iv_id=%d — epoch closed", session_id[:12], iv_id)
        return {"intervention_id": iv_id, "headline": headline, "body": body}
    finally:
        conn.close()


def run_sweep() -> list[dict]:
    """Background housekeeping: resolve stale open rows to 'ignored' (600s).
    Price-drop alerts were removed — nothing to fire, return empty for the
    WS loop's back-compat."""
    conn = db.get_conn()
    try:
        _sweep_ignored(conn)
        conn.commit()
        return []
    finally:
        conn.close()

