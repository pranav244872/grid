"""
Decision engine — multi-intervention per cart-epoch, 120s window anchored at first add.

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
  * Each at-risk verdict pushes a new intervention (toast stacks in the UI).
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
IGNORE_AFTER_S = 60            # unresponded interventions -> 'ignored' (local admin state)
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


def _supersede_open(conn, session_id: str, only_cause: str | None = None) -> None:
    """Mark still-open interventions as superseded. With stacked toasts, only the
    SAME cause is superseded (the toast we're about to re-push) — other causes'
    open toasts stay answerable in the UI and admin funnel."""
    if only_cause is not None:
        conn.execute(
            "UPDATE intervention_log SET user_response = 'superseded' "
            "WHERE session_id = ? AND user_response IS NULL AND root_cause_id = ?",
            (session_id, only_cause),
        )
    else:
        conn.execute(
            "UPDATE intervention_log SET user_response = 'superseded' "
            "WHERE session_id = ? AND user_response IS NULL",
            (session_id,),
        )


def _upsert_intervention(conn, session_id: str, ts: str, cause: str,
                         explanation: str, headline: str, body: str,
                         features_json: str | None = None, shap_drivers: str | None = None,
                         decision_source: str = "model") -> int:
    """Insert (or update, per session+cause) the intervention row and return its id.
    features_json caches the exact evaluated feature vector so on-demand admin
    explainability (Gemini) can replug it later without recomputation."""
    conn.execute(
        """
        INSERT INTO intervention_log
            (ts, session_id, root_cause_id, explanation, headline, body, llm_used, features_json, shap_drivers, decision_source)
        VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?, ?)
        ON CONFLICT(session_id, root_cause_id) DO UPDATE SET
            ts=excluded.ts, explanation=excluded.explanation,
            headline=excluded.headline, body=excluded.body,
            features_json=excluded.features_json, shap_drivers=excluded.shap_drivers,
            decision_source=excluded.decision_source
        """,
        (ts, session_id, cause, explanation, headline, body, features_json, shap_drivers, decision_source),
    )
    return conn.execute(
        "SELECT id FROM intervention_log WHERE session_id = ? AND root_cause_id = ?",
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
        s = conn.execute("SELECT sku_id, title, price_inr, rating FROM products WHERE sku_id = ?", (sku,)).fetchone()
        if s:
            sim_products.append({"sku_id": s["sku_id"], "title": s["title"],
                                 "price_inr": s["price_inr"], "rating": s["rating"]})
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
                           "price_inr": anchor["price_inr"], "rating": anchor["rating"]},
        "similar_products": sim_products,
    }


def _category_of(conn, sku_id: str) -> str | None:
    r = conn.execute("SELECT category FROM products WHERE sku_id = ?", (sku_id,)).fetchone()
    return r["category"] if r else None


def _sweep_ignored(conn) -> None:
    """Unresponded interventions older than IGNORE_AFTER_S become 'ignored'
    (purely local admin state — no feedback export)."""
    cutoff = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(time.time() - IGNORE_AFTER_S))
    rows = conn.execute(
        "SELECT id FROM intervention_log WHERE user_response IS NULL AND ts < ?",
        (cutoff,),
    ).fetchall()
    for r in rows:
        conn.execute("UPDATE intervention_log SET user_response = 'ignored' WHERE id = ?", (r["id"],))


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
    """Called when an epoch's window_close lands — the epoch is DONE. All later
    events are logged to session_events only (admin trail) until cart reset or
    checkout rolls cart_epoch, which clears this flag via reset_session()."""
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

        if not at_risk:
            # Organic / not at risk: verdict recorded, nothing shown.
            _upsert_decision(conn, session_id, {**base, "state": STATE_ALL_CLEAR,
                                                "headline": "", "body": ""}, epoch)
            # Non-risky verdict on window_close still closes the epoch (already done above).
            # For other triggers, epoch stays open to allow re-evaluation.
        elif guardrail or (confidence is not None and confidence < 0.60):
            # Genuine low-confidence guardrail: honest soft nudge.
            _supersede_open(conn, session_id, only_cause=cause)
            iv_id = _upsert_intervention(conn, session_id, ts, cause, base["explanation"],
                                         GUARDRAIL_COPY["headline"], GUARDRAIL_COPY["body"],
                                         features_json=json.dumps(feats) if feats else None,
                                         shap_drivers=result.get("shap_drivers"),
                                         decision_source=decision_source)
            _upsert_decision(conn, session_id, {**base, "state": STATE_GUARDRAIL,
                                                **GUARDRAIL_COPY,
                                                "intervention_id": iv_id}, epoch)
            # Phase 1: Single intervention per epoch — close after any at-risk verdict.
            _mark_closed(session_id, epoch)
        else:
            # Specific cause with high confidence.
            _supersede_open(conn, session_id, only_cause=cause)
            iv_id = _upsert_intervention(conn, session_id, ts, cause, base["explanation"],
                                         result.get("intervention_headline"),
                                         result.get("intervention_body"),
                                         features_json=json.dumps(feats) if feats else None,
                                         shap_drivers=result.get("shap_drivers"),
                                         decision_source=decision_source)
            llm_used = 1 if copy_source == "gemini" else 0
            conn.execute(
                "UPDATE intervention_log SET llm_used = ? WHERE session_id = ? AND root_cause_id = ?",
                (llm_used, session_id, cause),
            )
            _upsert_decision(conn, session_id, {**base, "state": STATE_SPECIFIC,
                                                "headline": result.get("intervention_headline"),
                                                "body": result.get("intervention_body"),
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

        _supersede_open(conn, session_id, only_cause=cause)
        iv_id = _upsert_intervention(conn, session_id, ts, cause, explanation, headline, body,
                                     decision_source="deterministic_override")

        decision = {
            "ts": ts, "state": STATE_SPECIFIC, "at_risk": 1, "risk_score": None,
            "root_cause_id": cause, "confidence": None, "guardrail_applied": 0,
            "headline": headline, "body": body, "explanation": explanation,
            "shap_drivers": None, "intervention_id": iv_id,
            "decision_source": "deterministic_override",
        }
        _upsert_decision(conn, session_id, decision, epoch)
        _mark_closed(session_id, epoch)

        conn.commit()
        logger.info("[%s] DIRECT DELIVERY TRIGGER: iv_id=%d — epoch closed", session_id[:12], iv_id)
        return {"intervention_id": iv_id, "headline": headline, "body": body}
    finally:
        conn.close()

