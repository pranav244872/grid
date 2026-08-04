from fastapi import APIRouter, Depends, HTTPException

from app import ai_client, auth, db, decision

import json

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/live_feed")
def live_feed(limit: int = 20, user: dict = Depends(auth.require_admin)):
    """Most recent raw events across ALL sessions, newest first, joined with
    username + product info. This shows raw user actions (not AI decisions)."""
    conn = db.get_conn()
    try:
        rows = conn.execute(
            """
            SELECT se.ts_epoch_ms, u.username, se.session_id, se.event_type,
                   se.sku_id, p.title AS product_title, p.brand, se.query
            FROM session_events se
            JOIN users u ON u.id = se.user_id
            LEFT JOIN products p ON p.sku_id = se.sku_id
            ORDER BY se.ts_epoch_ms DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return {"events": [dict(r) for r in rows]}
    finally:
        conn.close()


def _session_is_live(conn, user_id: int, session_id: str) -> bool:
    """Live = cart non-empty AND a 120s window is still open for this session."""
    row = conn.execute("SELECT COUNT(*) AS c FROM cart_items WHERE user_id = ?", (user_id,)).fetchone()
    if not row or row["c"] == 0:
        return False
    ep = conn.execute("SELECT last_epoch_start_ts FROM user_state WHERE user_id = ?", (user_id,)).fetchone()
    epoch_start = ep["last_epoch_start_ts"] if ep else 0
    anchor = conn.execute(
        "SELECT MIN(ts_epoch_ms) AS a FROM session_events "
        "WHERE session_id = ? AND event_type = 'add_to_cart' AND ts_epoch_ms > ?",
        (session_id, epoch_start),
    ).fetchone()
    if not anchor or anchor["a"] is None:
        return False
    import time as _t
    return int(_t.time() * 1000) - anchor["a"] < decision.WINDOW_MS


@router.get("/overview")
def overview(user: dict = Depends(auth.require_admin)):
    conn = db.get_conn()
    try:
        total_evals = conn.execute("SELECT COUNT(*) AS c FROM evaluation_log").fetchone()["c"]
        at_risk = conn.execute("SELECT COUNT(*) AS c FROM evaluation_log WHERE at_risk = 1").fetchone()["c"]
        guardrails = conn.execute(
            "SELECT COUNT(*) AS c FROM evaluation_log WHERE guardrail_applied = 1"
        ).fetchone()["c"]

        shown = conn.execute("SELECT COUNT(*) AS c FROM intervention_log").fetchone()["c"]
        resp_rows = conn.execute(
            "SELECT user_response, COUNT(*) AS c FROM intervention_log GROUP BY user_response"
        ).fetchall()
        responses = {r["user_response"]: r["c"] for r in resp_rows if r["user_response"]}
        # 3-state funnel: converted > interacted > ignored. Dismissals are
        # actions, not terminal states (dismiss-then-checkout still converts).
        # CTR = real CTA clicks on shown interventions (interacted only) -
        # conversions are their own metric, never bundled into click-through.
        interacted = responses.get("interacted", 0)
        converted = responses.get("converted", 0)
        ctr = round(interacted / shown * 100, 1) if shown else 0.0
        conversion_rate = round(converted / shown * 100, 1) if shown else 0.0

        llm = conn.execute(
            "SELECT AVG(llm_latency_ms) AS avg_ms, MAX(llm_latency_ms) AS max_ms "
            "FROM intervention_log WHERE llm_used = 1"
        ).fetchone()
        llm_calls = conn.execute("SELECT COUNT(*) AS c FROM intervention_log WHERE llm_used = 1").fetchone()["c"]

        # Per-cause rates, computed per root cause (a single blended rate would be
        # dragged down by RC_LOW_INTENT's alert path, which is designed to stop at
        # 'interacted' - its payoff is deferred outside the epoch).
        causes = conn.execute(
            """
            SELECT root_cause_id,
                   COUNT(*) AS shown,
                   SUM(CASE WHEN user_response = 'converted' THEN 1 ELSE 0 END) AS converted,
                   SUM(CASE WHEN user_response = 'interacted' THEN 1 ELSE 0 END) AS interacted,
                   SUM(CASE WHEN user_response = 'ignored' THEN 1 ELSE 0 END) AS ignored
            FROM intervention_log GROUP BY root_cause_id
            """
        ).fetchall()
        cause_breakdown = {}
        for c in causes:
            conv = c["converted"] or 0
            cause_breakdown[c["root_cause_id"]] = {
                "shown": c["shown"],
                "converted": conv,
                "interacted": c["interacted"] or 0,
                "ignored": c["ignored"] or 0,
                "conversion_rate": round(conv / c["shown"] * 100, 1) if c["shown"] else 0.0,
            }

        return {
            "total_evaluations": total_evals,
            "at_risk_count": at_risk,
            "guardrail_count": guardrails,
            "guardrail_rate": round(guardrails / at_risk * 100, 1) if at_risk else 0.0,
            "interventions_shown": shown,
            "responses": responses,
            "engaged": interacted,
            "click_through_rate": f"{ctr}%",
            "conversion_rate": f"{conversion_rate}%",
            "llm_calls": llm_calls,
            "llm_avg_ms": round(llm["avg_ms"]) if llm and llm["avg_ms"] else None,
            "llm_max_ms": llm["max_ms"] if llm and llm["max_ms"] else None,
            "root_cause_breakdown": {k: v["shown"] for k, v in cause_breakdown.items()},
            "per_cause_rates": cause_breakdown,
        }
    finally:
        conn.close()


@router.get("/evaluations")
def evaluations(limit: int = 100, user: dict = Depends(auth.require_admin)):
    conn = db.get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM evaluation_log ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return {"evaluations": [dict(r) for r in rows]}
    finally:
        conn.close()


@router.get("/interventions")
def interventions(limit: int = 100, user: dict = Depends(auth.require_admin)):
    conn = db.get_conn()
    try:
        rows = conn.execute(
            "SELECT * FROM intervention_log ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        result = []
        for r in rows:
            d = dict(r)
            acts = conn.execute(
                "SELECT action, action_ts, payload_json FROM intervention_actions "
                "WHERE intervention_id = ? ORDER BY action_ts", (r["id"],)
            ).fetchall()
            d["actions"] = [dict(a) for a in acts]
            result.append(d)
        return {"interventions": result}
    finally:
        conn.close()


@router.get("/interventions/{intervention_id}/explain_ai")
def intervention_explain_ai(intervention_id: int, user: dict = Depends(auth.require_admin)):
    """Lazy admin-only explainability: Gemini narrates why this intervention fired,
    grounded in the stored feature vector. Result is cached in intervention_log
    (explanation_ai column) - subsequent calls are a plain SQLite read."""
    conn = db.get_conn()
    try:
        iv = conn.execute(
            "SELECT * FROM intervention_log WHERE id = ?", (intervention_id,),
        ).fetchone()
        if not iv:
            raise HTTPException(status_code=404, detail="Intervention not found")
        if iv["explanation_ai"]:
            return {"intervention_id": intervention_id, "explanation": iv["explanation_ai"],
                    "source": "cached", "cached": True}

        session: dict = {}
        if iv["features_json"]:
            try:
                session.update(json.loads(iv["features_json"]))
            except (ValueError, TypeError):
                pass
        session.update({
            "session_id_hash": iv["session_id"],
            "root_cause_id": iv["root_cause_id"],
            "shap_drivers": iv["shap_drivers"],
            "intervention": {
                "headline": iv["headline"],
                "body": iv["body"],
            },
        })
        # Narration grounding: the exact evaluation that produced THIS
        # intervention (same session + root cause, most recent at or before the
        # intervention write). Never the last session eval - a later window-close
        # eval would narrate the wrong cause and the wrong numbers.
        ev = conn.execute(
            "SELECT risk_score, confidence, trigger_event, at_risk, guardrail_applied "
            "FROM evaluation_log "
            "WHERE session_id = ? AND root_cause_id = ? AND ts <= ? "
            "ORDER BY id DESC LIMIT 1",
            (iv["session_id"], iv["root_cause_id"], iv["ts"]),
        ).fetchone()
        if ev and ev["risk_score"] is not None:
            session["abandonment_probability_raw"] = ev["risk_score"]
        if ev and ev["confidence"] is not None:
            session["confidence_score_raw"] = ev["confidence"]
        if ev and ev["trigger_event"]:
            session["trigger_event"] = ev["trigger_event"]
        elif iv["root_cause_id"] == "RC_PAYMENT_ISSUE":
            # Payment failures bypass the ML eval (no evaluation_log row): the
            # trigger is the checkout event itself.
            session["trigger_event"] = "payment_failure"
        if ev and ev["at_risk"] is not None:
            session["at_risk"] = bool(ev["at_risk"])
        if ev and ev["guardrail_applied"] is not None:
            session["guardrail_applied"] = bool(ev["guardrail_applied"])
        session["decision_source"] = iv["decision_source"] or "model"
        session["cart_epoch"] = iv["cart_epoch"] or 1
        # Offer type for the guardrail economics: the stored assist copy states
        # it verbatim, so derive it from headline/body (EMI vs free delivery).
        iv_text = f"{iv['headline'] or ''} {iv['body'] or ''}"
        session["offer_type"] = (
            "emi" if "EMI" in iv_text.upper()
            else "free_delivery" if "free" in iv_text.lower() else None
        )
        # Grounding trail: the shopper's actual events + engaged products so the
        # narrative can describe real behaviour (adds, views, removals) instead
        # of guessing from aggregate features alone.
        trail, products = _trail_context_for_session(conn, iv["session_id"])
        session["event_trail"] = trail
        session["products"] = products
        session["add_to_cart_count"] = sum(1 for t in trail if t["event_type"] == "add_to_cart")
        session["checkout_count"] = sum(1 for t in trail if t["event_type"] in ("checkout", "order_placed"))
        explanation, source = ai_client.explain_admin(
            session,
            product_context=_product_context_for_session(conn, iv["session_id"]),
        )
        # Only cache real narratives - a Gemini-down call must retry next time.
        if explanation:
            conn.execute(
                "UPDATE intervention_log SET explanation_ai = ? WHERE id = ?",
                (explanation, intervention_id),
            )
            conn.commit()
        return {"intervention_id": intervention_id, "explanation": explanation,
                "source": source, "cached": False}
    finally:
        conn.close()


def _product_context_for_session(conn, session_id: str) -> dict | None:
    """Most recently touched SKU context (mirrors decision.py for narration grounding)."""
    row = conn.execute(
        "SELECT sku_id FROM session_events WHERE session_id = ? AND sku_id IS NOT NULL "
        "AND event_type != 'search' ORDER BY ts_epoch_ms DESC LIMIT 1",
        (session_id,),
    ).fetchone()
    if not row:
        return None
    p = conn.execute("SELECT * FROM products WHERE sku_id = ?", (row["sku_id"],)).fetchone()
    if not p:
        return None
    try:
        similar = json.loads(p["similar_skus"] or "[]")[:3]
    except (ValueError, TypeError):
        similar = []
    sims = [
        {"title": s["title"], "price_inr": s["price_inr"], "rating": s["rating"]}
        for sku in similar
        if (s := conn.execute(
            "SELECT title, price_inr, rating FROM products WHERE sku_id = ?", (sku,),
        ).fetchone())
    ]
    return {
        "title": p["title"], "brand": p["brand"], "price_inr": p["price_inr"],
        "category": p["category"], "emi_available": p["emi_available"],
        "shipping_timeline": p["shipping_timeline"],
        "review_summary": p["review_summary"], "similar_products": sims,
    }


def _trail_context_for_session(conn, session_id: str) -> tuple[list, list]:
    """Shopper's raw event trail (newest last) plus one product entry per SKU
    touched, for narrative grounding. Read-only - never triggers evaluations."""
    events = conn.execute(
        "SELECT event_type, sku_id, query, ts_epoch_ms FROM session_events "
        "WHERE session_id = ? ORDER BY ts_epoch_ms DESC LIMIT 25",
        (session_id,),
    ).fetchall()
    trail = []
    sku_ids = []
    for e in reversed(events):
        trail.append({
            "event_type": e["event_type"],
            "sku_id": e["sku_id"],
            "query": e["query"],
            "ts_epoch_ms": e["ts_epoch_ms"],
        })
        if e["sku_id"] and e["sku_id"] not in sku_ids:
            sku_ids.append(e["sku_id"])
    products = []
    for sku in sku_ids[:12]:
        p = conn.execute(
            "SELECT sku_id, title, brand, price_inr, rating, category, "
            "shipping_timeline, emi_available, review_summary "
            "FROM products WHERE sku_id = ?",
            (sku,),
        ).fetchone()
        if p:
            products.append(dict(p))
    return trail, products


@router.get("/product/{sku_id}")
def admin_product_lookup(sku_id: str, user: dict = Depends(auth.require_admin)):
    """Side-effect-free product lookup for the admin UI (hover tooltips).
    Never logs events or triggers evaluations - that is products.get_product's
    job, and it must not fire from admin browsing."""
    conn = db.get_conn()
    try:
        p = conn.execute(
            "SELECT sku_id, title, brand, price_inr, rating FROM products WHERE sku_id = ?",
            (sku_id,),
        ).fetchone()
        if not p:
            raise HTTPException(status_code=404, detail="Product not found")
        return dict(p)
    finally:
        conn.close()


@router.get("/session/{session_id}")
def session_trail(session_id: str, user: dict = Depends(auth.require_admin)):
    conn = db.get_conn()
    try:
        evals = conn.execute(
            "SELECT * FROM evaluation_log WHERE session_id = ? ORDER BY id", (session_id,)
        ).fetchall()
        interventions = conn.execute(
            "SELECT * FROM intervention_log WHERE session_id = ? ORDER BY id", (session_id,)
        ).fetchall()
        events = conn.execute(
            "SELECT ts_epoch_ms, event_type, sku_id, query FROM session_events "
            "WHERE session_id = ? ORDER BY ts_epoch_ms", (session_id,)
        ).fetchall()
        user_row = conn.execute(
            "SELECT u.username, se.user_id FROM session_events se "
            "JOIN users u ON u.id = se.user_id WHERE se.session_id = ? LIMIT 1", (session_id,)
        ).fetchone()
        return {
            "session_id": session_id,
            "username": user_row["username"] if user_row else None,
            "is_live": _session_is_live(conn, user_row["user_id"], session_id) if user_row else False,
            "events": [dict(r) for r in events],
            "evaluations": [dict(r) for r in evals],
            "interventions": [dict(r) for r in interventions],
        }
    finally:
        conn.close()


@router.get("/sessions")
def list_sessions(limit: int = 200, user: dict = Depends(auth.require_admin)):
    """One row per observed session, newest activity first - metadata only
    (no embedded events) so the Sessions list page stays one cheap query.
    Outcome per session: 'converted' (any intervention row converted OR an
    order placed during the session window), 'intervened' (shown a widget but
    never converted), 'unsuccessful' (never shown, never bought)."""
    conn = db.get_conn()
    try:
        rows = conn.execute(
            """
            SELECT s.session_id, s.user_id, u.username,
                   s.started_ts, s.last_ts, s.event_count,
                   (SELECT COUNT(*) FROM evaluation_log el WHERE el.session_id = s.session_id) AS evals,
                   (SELECT MAX(el2.risk_score) FROM evaluation_log el2
                    WHERE el2.session_id = s.session_id AND el2.at_risk = 1) AS max_risk,
                   (SELECT el3.root_cause_id FROM evaluation_log el3
                    WHERE el3.session_id = s.session_id AND el3.at_risk = 1
                    ORDER BY el3.id DESC LIMIT 1) AS last_cause,
                   (SELECT COUNT(*) FROM intervention_log il WHERE il.session_id = s.session_id) AS interventions,
                   (SELECT COUNT(*) FROM intervention_log il WHERE il.session_id = s.session_id
                    AND il.user_response = 'converted') AS converted_ivs,
                   (SELECT il.order_id FROM intervention_log il
                    WHERE il.session_id = s.session_id AND il.user_response = 'converted'
                    ORDER BY il.id DESC LIMIT 1) AS order_id,
                   (SELECT COUNT(*) FROM orders o
                    WHERE o.user_id = s.user_id
                      AND CAST(strftime('%s', o.created_at) AS INTEGER) * 1000 BETWEEN s.started_ts AND s.last_ts
                      AND NOT EXISTS (SELECT 1 FROM intervention_log il2
                                      WHERE il2.session_id = s.session_id AND il2.order_id = o.order_id)) AS organic_orders,
                   (SELECT COALESCE(SUM(o.total_amount_inr), 0) FROM orders o
                    WHERE o.user_id = s.user_id
                      AND CAST(strftime('%s', o.created_at) AS INTEGER) * 1000 BETWEEN s.started_ts AND s.last_ts) AS spent_inr
            FROM (SELECT se.session_id, se.user_id,
                         MIN(se.ts_epoch_ms) AS started_ts, MAX(se.ts_epoch_ms) AS last_ts,
                         COUNT(*) AS event_count
                  FROM session_events se
                  GROUP BY se.session_id) s
            JOIN users u ON u.id = s.user_id
            ORDER BY s.last_ts DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        result = []
        for r in rows:
            d = dict(r)
            d["is_live"] = _session_is_live(conn, d["user_id"], d["session_id"])
            if d["converted_ivs"] or d["organic_orders"]:
                d["outcome"] = "converted"
            elif d["interventions"]:
                d["outcome"] = "intervened"
            else:
                d["outcome"] = "unsuccessful"
            result.append(d)
        return {"sessions": result}
    finally:
        conn.close()


@router.get("/users/{user_id}")
def user_profile(user_id: int, user: dict = Depends(auth.require_admin)):
    """Small profile card for the user-detail page header."""
    conn = db.get_conn()
    try:
        u = conn.execute("SELECT id, username, email, role FROM users WHERE id = ?", (user_id,)).fetchone()
        if not u:
            raise HTTPException(status_code=404, detail="User not found")
        cart_items_row = conn.execute(
            "SELECT COALESCE(SUM(qty), 0) AS c FROM cart_items WHERE user_id = ?", (user_id,)
        ).fetchone()
        cart_items = cart_items_row["c"] if cart_items_row else 0

        st = conn.execute(
            "SELECT DISTINCT session_id FROM session_events WHERE user_id = ?", (user_id,)
        ).fetchall()

        first_row = conn.execute(
            "SELECT MIN(ts_epoch_ms) AS t FROM session_events WHERE user_id = ?", (user_id,)
        ).fetchone()
        first_seen = first_row["t"] if (first_row and first_row["t"]) else 0

        evals_atrisk_row = conn.execute(
            """
            SELECT COUNT(*) AS c FROM evaluation_log el
            WHERE el.session_id IN (SELECT session_id FROM session_events WHERE user_id = ?)
              AND el.at_risk = 1
            """,
            (user_id,),
        ).fetchone()
        evals_atrisk = evals_atrisk_row["c"] if evals_atrisk_row else 0

        us = conn.execute(
            "SELECT cart_epoch FROM user_state WHERE user_id = ?", (user_id,)
        ).fetchone()
        cart_epoch = us["cart_epoch"] if (us and us["cart_epoch"] is not None) else 0

        return {
            "id": u["id"],
            "username": u["username"],
            "email": u["email"],
            "role": u["role"],
            "cart_items": cart_items,
            "sessions_count": len(st),
            "at_risk_evals": evals_atrisk,
            "cart_epoch": cart_epoch,
            "first_seen_ts": first_seen,
        }
    finally:
        conn.close()


@router.get("/users/{user_id}/sessions")
def user_sessions(user_id: int, user: dict = Depends(auth.require_admin)):
    """Metadata-only session list for a single user (timeline events are served
    by /admin/session/{id} - no need to embed them here)."""
    conn = db.get_conn()
    try:
        u = conn.execute("SELECT username FROM users WHERE id = ?", (user_id,)).fetchone()
        if not u:
            raise HTTPException(status_code=404, detail="User not found")
        sessions = conn.execute(
            """
            SELECT session_id, MIN(ts_epoch_ms) AS started_ts, MAX(ts_epoch_ms) AS last_ts,
                   COUNT(*) AS event_count
            FROM session_events WHERE user_id = ? GROUP BY session_id ORDER BY last_ts DESC
            """,
            (user_id,),
        ).fetchall()
        result = []
        for s in sessions:
            result.append({
                "session_id": s["session_id"],
                "started_ts": s["started_ts"],
                "last_ts": s["last_ts"],
                "event_count": s["event_count"],
                "is_live": _session_is_live(conn, user_id, s["session_id"]),
            })
        return {"username": u["username"], "user_id": user_id, "sessions": result}
    finally:
        conn.close()


@router.get("/users")
def list_users(user: dict = Depends(auth.require_admin)):
    conn = db.get_conn()
    try:
        users = conn.execute("SELECT id, username, email, role FROM users ORDER BY id").fetchall()
        result = []
        for u in users:
            uid = u["id"]
            cart_count = conn.execute("SELECT SUM(qty) AS c FROM cart_items WHERE user_id = ?", (uid,)).fetchone()["c"] or 0
            session_row = conn.execute(
                "SELECT session_id, MAX(ts_epoch_ms) AS last_ts FROM session_events WHERE user_id = ? GROUP BY session_id ORDER BY last_ts DESC LIMIT 1",
                (uid,)
            ).fetchone()
            s_count = conn.execute("SELECT COUNT(DISTINCT session_id) AS c FROM session_events WHERE user_id = ?", (uid,)).fetchone()["c"] or 0
            result.append({
                "id": uid,
                "username": u["username"],
                "email": u["email"],
                "role": u["role"],
                "cart_items": cart_count,
                "sessions_count": s_count,
                "last_session_id": session_row["session_id"] if session_row else None
            })
        return {"users": result}
    finally:
        conn.close()

