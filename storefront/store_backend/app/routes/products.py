import json

from fastapi import APIRouter, Depends, HTTPException

from app import auth, db

router = APIRouter(prefix="/products", tags=["products"])


def _to_dict(p) -> dict:
    d = dict(p)
    d["similar_products"] = []
    try:
        similar = json.loads(p["similar_skus"] or "[]")
    except (ValueError, TypeError):
        similar = []
    for key in ("specs_json", "reviews_json"):
        try:
            d[key.replace("_json", "")] = json.loads(p[key] or "[]")
        except (ValueError, TypeError):
            d[key.replace("_json", "")] = []
    try:
        d["review_summary"] = json.loads(p["review_summary"] or "{}")
    except (ValueError, TypeError):
        d["review_summary"] = {}
    return d, similar


@router.get("")
def list_products(q: str = "", category: str = "", user: dict = Depends(auth.get_current_user)):
    conn = db.get_conn()
    try:
        sql = "SELECT * FROM products WHERE 1=1"
        params = []
        if q:
            sql += " AND (title LIKE ? OR brand LIKE ? OR category LIKE ?)"
            like = f"%{q}%"
            params += [like, like, like]
        if category:
            sql += " AND category = ?"
            params.append(category)
        rows = conn.execute(sql + " ORDER BY rating DESC, review_count DESC LIMIT 60", params).fetchall()
        
        # Log the search event to session_events so search_count reflects user action
        if q:
            import time as _t
            row = conn.execute("SELECT session_id FROM user_state WHERE user_id = ?",
                               (user["user_id"],)).fetchone()
            if row and row["session_id"]:
                shown_skus = [r["sku_id"] for r in rows]
                conn.execute(
                    "INSERT INTO session_events (session_id, user_id, event_type, query, "
                    "results_shown_json, ts_epoch_ms) VALUES (?, ?, 'search', ?, ?, ?)",
                    (row["session_id"], user["user_id"], q, json.dumps(shown_skus), int(_t.time() * 1000)),
                )
                conn.commit()
                from app import decision
                decision.request_evaluation(user["user_id"], row["session_id"], "search")
                
        out = []
        for p in rows:
            d, _ = _to_dict(p)
            out.append(d)
        return {"products": out, "count": len(out)}
    finally:
        conn.close()


@router.get("/categories")
def list_categories(user: dict = Depends(auth.get_current_user)):
    conn = db.get_conn()
    try:
        rows = conn.execute("SELECT DISTINCT category FROM products ORDER BY category").fetchall()
        return {"categories": [r["category"] for r in rows]}
    finally:
        conn.close()


@router.get("/{sku_id}")
def get_product(sku_id: str, user: dict = Depends(auth.get_current_user)):
    conn = db.get_conn()
    try:
        p = conn.execute("SELECT * FROM products WHERE sku_id = ?", (sku_id,)).fetchone()
        if not p:
            raise HTTPException(status_code=404, detail="Product not found")
        d, similar = _to_dict(p)
        d["similar_products"] = []
        for s in similar:
            sp = conn.execute("SELECT sku_id, title, brand, price_inr, rating, review_count "
                              "FROM products WHERE sku_id = ?", (s,)).fetchone()
            if sp:
                d["similar_products"].append(dict(sp))
        # Log the detail view (windowed event, feeds feature computation) and re-evaluate.
        import time as _t
        row = conn.execute("SELECT session_id FROM user_state WHERE user_id = ?",
                           (user["user_id"],)).fetchone()
        if row and row["session_id"]:
            conn.execute(
                "INSERT INTO session_events (session_id, user_id, event_type, sku_id, ts_epoch_ms) "
                "VALUES (?, ?, 'product_detail_view', ?, ?)",
                (row["session_id"], user["user_id"], sku_id, int(_t.time() * 1000)),
            )
            conn.commit()
            from app import decision
            decision.request_evaluation(user["user_id"], row["session_id"], "product_detail_view")
        return d
    finally:
        conn.close()


@router.post("/{sku_id}/heartbeat")
def heartbeat(sku_id: str, user: dict = Depends(auth.get_current_user)):
    """Dwell beat while the user stays on this product page (frontend fires every
    10s). Logs a real product_detail_view so Model B sees the same-SKU view count
    climb, and registers the per-SKU dwell — decisive at >= 50s on ONE SKU."""
    conn = db.get_conn()
    try:
        p = conn.execute("SELECT sku_id FROM products WHERE sku_id = ?", (sku_id,)).fetchone()
        if not p:
            raise HTTPException(status_code=404, detail="Product not found")
        row = conn.execute("SELECT session_id FROM user_state WHERE user_id = ?",
                           (user["user_id"],)).fetchone()
        if not row or not row["session_id"]:
            return {"ok": True, "evaluated": False}
        import time as _t
        session_id = row["session_id"]
        now = int(_t.time() * 1000)
        conn.execute(
            "INSERT INTO session_events (session_id, user_id, event_type, sku_id, ts_epoch_ms) "
            "VALUES (?, ?, 'product_detail_view', ?, ?)",
            (session_id, user["user_id"], sku_id, now),
        )
        conn.commit()
        from app import decision
        import logging
        log = logging.getLogger("decision")
        decisive = decision.register_heartbeat(user["user_id"], session_id, sku_id, now)
        ep_status = decision.get_epoch_status(user["user_id"], session_id)
        dwell_ms = decision.heartbeat_dwell(session_id, sku_id)
        # Persist the beat itself so the admin timeline can show a "heartbeat"
        # row (the toggle on the session page). Beat 5+ (decisive dwell) is
        # tagged heartbeat_dwell; earlier beats stay a plain "heartbeat".
        conn.execute(
            "INSERT INTO session_events (session_id, user_id, event_type, sku_id, query, ts_epoch_ms) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                session_id, user["user_id"],
                "heartbeat_dwell" if decisive else "heartbeat",
                sku_id,
                f"dwell {dwell_ms/1000.0:.0f}s{' · fired decisive evaluation' if decisive else ''}",
                now,
            ),
        )
        conn.commit()
        log.info(
            "[HB %s] sku=%s beat dwell=%.1fs decisive=%s epoch=%s closed=%s",
            session_id[:12], sku_id, dwell_ms / 1000.0, decisive,
            ep_status.get("epoch"), ep_status.get("epoch_closed"),
        )
        return {
            "ok": True,
            "evaluated": decisive,
            "frozen": ep_status.get("frozen", False),
            "epoch": ep_status.get("epoch", 1),
            "epoch_closed": ep_status.get("epoch_closed", False),
            "root_cause_id": ep_status.get("root_cause_id"),
            "headline": ep_status.get("headline"),
            "intervention_id": ep_status.get("intervention_id")
        }
    finally:
        conn.close()


@router.post("/{sku_id}/view_offers")
def view_offers(sku_id: str, user: dict = Depends(auth.get_current_user)):
    """Logs a view_offers event when user expands the Available Offers accordion.
    Non-decisive — the heartbeat at 50s picks it up via post-model override."""
    conn = db.get_conn()
    try:
        row = conn.execute("SELECT session_id FROM user_state WHERE user_id = ?",
                           (user["user_id"],)).fetchone()
        if not row or not row["session_id"]:
            return {"ok": True}
        import time as _t
        session_id = row["session_id"]
        conn.execute(
            "INSERT INTO session_events (session_id, user_id, event_type, sku_id, ts_epoch_ms) "
            "VALUES (?, ?, 'view_offers', ?, ?)",
            (session_id, user["user_id"], sku_id, int(_t.time() * 1000)),
        )
        conn.commit()
        return {"ok": True, "event": "view_offers"}
    finally:
        conn.close()


@router.post("/{sku_id}/delivery_info")
def delivery_info(sku_id: str, user: dict = Depends(auth.get_current_user)):
    """Manual RC_DELIVERY trigger — bypasses ML pipeline entirely.
    Fires immediately when user clicks 'Learn More' on delivery section."""
    conn = db.get_conn()
    try:
        p = conn.execute("SELECT * FROM products WHERE sku_id = ?", (sku_id,)).fetchone()
        if not p:
            return {"ok": False, "detail": "Product not found"}
        row = conn.execute("SELECT session_id FROM user_state WHERE user_id = ?",
                           (user["user_id"],)).fetchone()
        if not row or not row["session_id"]:
            return {"ok": True, "triggered": False}
        import time as _t
        session_id = row["session_id"]
        # Log the event
        conn.execute(
            "INSERT INTO session_events (session_id, user_id, event_type, sku_id, query, ts_epoch_ms) "
            "VALUES (?, ?, 'delivery_learn_more', ?, 'manual trigger', ?)",
            (session_id, user["user_id"], sku_id, int(_t.time() * 1000)),
        )
        conn.commit()
        # Direct trigger
        from app import decision
        product_ctx = {
            "title": p["title"], "brand": p["brand"], "price_inr": p["price_inr"],
            "shipping_timeline": p["shipping_timeline"],
        }
        result = decision.trigger_delivery_intervention(user["user_id"], session_id, product_ctx)
        return {"ok": True, "triggered": result is not None, "result": result}
    finally:
        conn.close()

