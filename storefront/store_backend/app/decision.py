"""
Decision engine — single intervention per cart-epoch, 120s window anchored at first add.

Model:
  * Every meaningful event is logged to session_events (admin trail).
  * EVERY decisive event triggers an evaluation (copy is static → eval is <10ms):
      - remove_from_cart  -> immediately, every time (strongest signal, can't un-happen)
      - heartbeat dwell   -> once per SKU when it crosses 50s dwell (per-SKU "fired"
                              flag; later beats on the same SKU are logged, not decisive)
      - window_close      -> once, 120s after the epoch's first add; this is the EPOCH'S
                              FINAL evaluation — after window_close the epoch closes and
                              no further events evaluate until reset/checkout rolls a
                              fresh cart_epoch
  * Single intervention per epoch: any at-risk verdict (model or deterministic)
    closes the epoch — at most one intervention row per epoch (RC_PAYMENT_ISSUE is the
    sole exception: a checkout-time event that may coexist with the shopping row).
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
HEARTBEAT_DECISIVE_MS = 50_000 # >= 50s dwell on ONE SKU => decisive

STATE_ALL_CLEAR = "all_clear"
STATE_GUARDRAIL = "guardrail_default"
STATE_SPECIFIC = "specific"
STATE_EVALUATING = "evaluating"

GUARDRAIL_COPY = {
    "headline": "Need a bit more time?",
    "body": "We'll save this for later — your cart is safe.",
}

DECISIVE_TRIGGERS = ("remove_from_cart", "heartbeat_dwell", "window_close")

_lock = threading.Lock()
_last_request = {}       # session_id -> (monotonic, trigger, user_id)
_epoch_done = {}         # session_id -> cart_epoch already evaluated (legacy; kept for status)
_epoch_closed = {}       # session_id -> cart_epoch whose window_close already evaluated (TRUE close)
_close_timer = {}        # session_id -> threading.Timer scheduled at anchor+WINDOW_MS
_heartbeat_seen = {}     # session_id -> {sku_id: {"first": ts_ms, "fired": bool}}
_window_anchor = {}      # session_id -> anchor_ts (to re-arm the close timer after epoch roll)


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
             epoch_ts, similar_products_json, anchor_product_json)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(session_id) DO UPDATE SET
            ts=excluded.ts, state=excluded.state, at_risk=excluded.at_risk,
            risk_score=excluded.risk_score, root_cause_id=excluded.root_cause_id,
            confidence=excluded.confidence, guardrail_applied=excluded.guardrail_applied,
            headline=excluded.headline, body=excluded.body,
            explanation=excluded.explanation, shap_drivers=excluded.shap_drivers,
            intervention_id=excluded.intervention_id, epoch_ts=excluded.epoch_ts,
            similar_products_json=excluded.similar_products_json,
            anchor_product_json=excluded.anchor_product_json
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
    if len(by_cat[comp_cat]) < 2:
        # No category has 2+ distinct touches — comparison can't fire off this
        # window, fall back to the anchor's static similar list.
        comp_cat = p["category"]

    comp_skus = by_cat.get(comp_cat, [])
    if len(comp_skus) < 2:
        try:
            similar = json.loads(p["similar_skus"] or "[]")
        except (ValueError, TypeError):
            similar = []
        comp_skus = [s for s in similar if s != most_recent_sku and _category_of(conn, s) == comp_cat][:3]

    anchor_sku = comp_skus[0]  # most recently touched within the comparison set
    alt_skus = comp_skus[1:3]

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


def _evaluate(session_id: str, trigger: str, user_id: int,
              epoch: int | None = None, epoch_start_ts: int | None = None) -> None:
    conn = db.get_conn()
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

        # Decisive triggers evaluate immediately. Non-decisive triggers (like product_detail_view
        # or search) also evaluate immediately if active comparison (viewing more distinct products
        # than categories — i.e. browsing within the same category) or quality scrutiny
        # (detail_views >= 2 and duration >= 15) thresholds are met. A bare search with no
        # same-category browsing is NOT a comparison signal.
        is_comparison_signal = feats.get("unique_skus_viewed", 0) > feats.get("unique_categories_viewed", 1)
        is_quality_signal = feats.get("detail_views", 0) >= 2 and feats.get("session_duration_sec", 0) >= 15
        
        if trigger not in DECISIVE_TRIGGERS and not (is_comparison_signal or is_quality_signal):
            _schedule_close(conn, session_id, user_id, anchor)
            conn.commit()
            return
        
        if trigger not in DECISIVE_TRIGGERS:
            logger.info("[%s] IMMEDIATE SIGNAL EVAL: trigger=%s, skus=%s, search=%s, details=%s",
                        session_id[:12], trigger, feats.get("unique_skus_viewed"),
                        feats.get("search_count"), feats.get("detail_views"))

        if trigger == "window_close":
            _mark_closed(session_id, epoch)

        # ── Evaluating state (frontend shows the composing bar while this call runs)
        ts = time.strftime("%Y-%m-%d %H:%M:%S")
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
        cause = result.get("root_cause_id", "RC_GENERIC")
        confidence = float(result.get("confidence_score_raw", 0.5))
        guardrail = bool(result.get("guardrail_applied"))
        risk = float(result.get("abandonment_probability_raw", 0.0))
        copy_source = result.get("copy_source", "template")
        decision_source = "model"

        # ── Phase 2: Post-model override for "Available Offers" interaction ──
        # If user expanded the offers section on a high-price product, override
        # Model B's cause to RC_PRICE regardless of what the classifier said.
        # risk_score stays (real Model A output); confidence is nulled because
        # Model B never scored RC_PRICE — carrying its stale number would be fabrication.
        if at_risk:
            offer_views = conn.execute(
                "SELECT COUNT(*) AS c FROM session_events WHERE session_id = ? "
                "AND event_type = 'view_offers' AND ts_epoch_ms >= ? AND ts_epoch_ms <= ?",
                (session_id, anchor, anchor + WINDOW_MS),
            ).fetchone()["c"]
            if offer_views > 0 and feats.get("max_price_bucket", 0) >= 7:
                cause = "RC_PRICE"
                result["root_cause_id"] = cause
                confidence = None
                result["confidence_score_raw"] = None
                decision_source = "deterministic_override"
                copy_source = "template"
                explanation = "Offers override: user expanded the available-offers section on a high-price item while at-risk — deterministic RC_PRICE verdict (bypasses Model B)."
                result["explanation"] = explanation
                # Offer interaction is itself the price signal — render RC_PRICE copy
                # from catalog context instead of carrying Model B's original-cause copy.
                price = int(product_ctx.get("price_inr") or 0) if product_ctx else 0
                brand = (product_ctx.get("brand") or "").strip() if product_ctx else ""
                short = "this item"
                title = (product_ctx or {}).get("title") or ""
                words = title.split("(")[0].strip().split()
                short = " ".join(words[:4]) + ("…" if len(words) > 4 else "") if words else short
                if price >= 1000:
                    monthly = max(int(round(price / 3 / 10) * 10), 0)
                    result["intervention_headline"] = f"Split ₹{price:,} into 3 easy EMIs of ₹{monthly:,}"
                    result["intervention_body"] = (
                        f"Zero interest, no cost EMI on {brand} {short} — pay over time instead of all at once."
                    )
                logger.info("[%s] POST-MODEL OVERRIDE: view_offers + high price → RC_PRICE", session_id[:12])
        ts = time.strftime("%Y-%m-%d %H:%M:%S")

        logger.info("[%s] EVAL: at_risk=%s cause=%s conf=%s risk=%s guardrail=%s copy=%s trigger=%s source=%s",
                    session_id[:12], at_risk, cause,
                    f"{confidence:.3f}" if confidence is not None else "None",
                    f"{risk:.3f}", guardrail, copy_source, trigger, decision_source)
        _log_eval_row(conn, session_id, trigger, result, decision_source)

        base = {
            "ts": ts, "at_risk": int(at_risk), "risk_score": risk,
            "root_cause_id": cause, "confidence": confidence,
            "guardrail_applied": int(guardrail),
            "explanation": result.get("explanation", ""),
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
            words = title.split("(")[0].strip().split()
            short = " ".join(words[:4]) + ("…" if len(words) > 4 else "") if words else "this item"
            removal_body = (
                f"Changed your mind? {short} is a quick search away — "
                "and we'll flag you the moment its price drops."
            )

        if not at_risk:
            # Organic / not at risk: verdict recorded, nothing shown.
            _upsert_decision(conn, session_id, {**base, "state": STATE_ALL_CLEAR,
                                                "headline": "", "body": ""}, epoch)
            # Non-risky verdict on window_close still closes the epoch (already done above).
            # For other triggers, epoch stays open to allow re-evaluation.
        elif guardrail or (confidence is not None and confidence < 0.60):
            # Genuine low-confidence guardrail: honest soft nudge.
            body = removal_body or GUARDRAIL_COPY["body"]
            iv_id = _upsert_intervention(conn, session_id, ts, cause, base["explanation"],
                                         GUARDRAIL_COPY["headline"], body,
                                         features_json=json.dumps(feats) if feats else None,
                                         shap_drivers=result.get("shap_drivers"),
                                         decision_source=decision_source, cart_epoch=epoch)
            _upsert_decision(conn, session_id, {**base, "state": STATE_GUARDRAIL,
                                                "headline": GUARDRAIL_COPY["headline"],
                                                "body": body,
                                                "intervention_id": iv_id}, epoch)
            # Phase 1: Single intervention per epoch — close after any at-risk verdict.
            _mark_closed(session_id, epoch)
        else:
            # Specific cause with high confidence.
            body = removal_body or result.get("intervention_body")
            iv_id = _upsert_intervention(conn, session_id, ts, cause, base["explanation"],
                                         result.get("intervention_headline"), body,
                                         features_json=json.dumps(feats) if feats else None,
                                         shap_drivers=result.get("shap_drivers"),
                                         decision_source=decision_source, cart_epoch=epoch)
            llm_used = 1 if copy_source == "gemini" else 0
            conn.execute(
                "UPDATE intervention_log SET llm_used = ? WHERE session_id = ? AND root_cause_id = ?",
                (llm_used, session_id, cause),
            )
            _upsert_decision(conn, session_id, {**base, "state": STATE_SPECIFIC,
                                                "headline": result.get("intervention_headline"),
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
    """Immediate evaluation for decisive triggers (remove_from_cart, heartbeat_dwell, window_close);
    debounced evaluation for non-decisive events."""
    if trigger in DECISIVE_TRIGGERS:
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
            return
        trigger, user_id = req[1], req[2]
    _evaluate(session_id, trigger, user_id)


def register_heartbeat(user_id: int, session_id: str, sku_id: str, ts_ms: int | None = None) -> bool:
    """A 10s dwell beat for a single SKU. Decisive ONCE per SKU per epoch: the
    first beat that crosses >= HEARTBEAT_DECISIVE_MS dwell triggers evaluation,
    every later beat on the same SKU is logged but NOT decisive. Never pooled
    across SKUs. Registry cleared only by reset_session (cart empty/checkout)."""
    now = ts_ms or _now_ms()
    with _lock:
        d = _heartbeat_seen.setdefault(session_id, {})
        rec = d.get(sku_id)
        if rec is None:
            rec = {"first": now, "fired": False}
            d[sku_id] = rec
        dwell = now - rec["first"]
        decisive = (not rec["fired"]) and dwell >= HEARTBEAT_DECISIVE_MS
        if decisive:
            rec["fired"] = True
    if decisive:
        request_evaluation(user_id, session_id, "heartbeat_dwell")
    return decisive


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
        # Admin trail: preview evals were invisible before — log every one.
        _log_eval_row(conn, session_id, "remove_preview", result)
        if not bool(result.get("at_risk")) or result.get("root_cause_id", "RC_GENERIC") != "RC_PRICE":
            conn.commit()  # persist the eval trail only; no intervention rows pending
            return None

        # ── Modal path: the epoch's single intervention ──
        ts = time.strftime("%Y-%m-%d %H:%M:%S")
        price = int(p["price_inr"])
        monthly = monthly_emi(price)
        words = str(p["title"] or "").split("(")[0].strip().split()
        short = " ".join(words[:4]) + ("…" if len(words) > 4 else "") if words else "this item"
        tier = "emi" if p["emi_available"] else "low"
        if tier == "emi":
            headline = f"Split ₹{price:,} into 3 EMIs of ₹{monthly:,}/mo"
            body = f"No-cost EMI on {short} — keep it and pay over time instead of all at once."
        else:
            headline = f"Remove {short}?"
            body = "We'll flag you the moment the price drops below what you're seeing now."
        explanation = "Signal: remove_from_cart with RC_PRICE verdict — blocking removal modal (confidence gate bypassed)."

        iv_id = _upsert_intervention(conn, session_id, ts, "RC_PRICE", explanation, headline, body,
                                     decision_source="model", cart_epoch=epoch)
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


def create_price_alert(user_id: int, session_id: str, sku_id: str, target_price_inr: float) -> dict:
    """Set a price-drop alert for a SKU. If the target is already >= the current
    price, the alert fires immediately (honest behaviour — no waiting)."""
    conn = db.get_conn()
    try:
        p = conn.execute("SELECT price_inr, title FROM products WHERE sku_id = ?", (sku_id,)).fetchone()
        if not p:
            raise ValueError("product not found")
        conn.execute(
            "INSERT INTO price_alerts (session_id, user_id, sku_id, target_price_inr, created_ts, status) "
            "VALUES (?, ?, ?, ?, ?, 'active')",
            (session_id, user_id, sku_id, target_price_inr, _now_ms()),
        )
        fired = []
        if p["price_inr"] <= target_price_inr:
            fired = _fire_price_alerts(conn)
        conn.commit()
        return {"sku_id": sku_id, "title": p["title"], "target_price_inr": target_price_inr,
                "current_price_inr": p["price_inr"], "fired": bool(fired)}
    finally:
        conn.close()


def _fire_price_alerts(conn) -> list[dict]:
    """Flip active alerts whose catalog price has hit the target. Returns the
    triggered alerts for WS delivery."""
    rows = conn.execute(
        "SELECT pa.id, pa.session_id, pa.sku_id, pa.target_price_inr, p.title, p.price_inr "
        "FROM price_alerts pa JOIN products p ON p.sku_id = pa.sku_id "
        "WHERE pa.status = 'active' AND p.price_inr <= pa.target_price_inr"
    ).fetchall()
    fired = []
    for r in rows:
        conn.execute(
            "UPDATE price_alerts SET status = 'triggered', triggered_ts = ? WHERE id = ?",
            (_now_ms(), r["id"]),
        )
        fired.append({
            "session_id": r["session_id"], "sku_id": r["sku_id"], "title": r["title"],
            "target_price_inr": r["target_price_inr"], "new_price_inr": r["price_inr"],
        })
    return fired


def check_price_alerts(conn) -> list[dict]:
    return _fire_price_alerts(conn)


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
    """Background housekeeping: resolve stale open rows to 'ignored' (600s) and
    fire due price alerts. Returns triggered alerts for WS delivery."""
    conn = db.get_conn()
    try:
        _sweep_ignored(conn)
        fired = _fire_price_alerts(conn)
        conn.commit()
        return fired
    finally:
        conn.close()

