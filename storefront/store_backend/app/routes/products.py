import json

from fastapi import APIRouter, Depends, HTTPException

from app import auth, db

router = APIRouter(prefix="/products", tags=["products"])


def _get_images_for_sku(sku_id: str, default_url: str) -> list:
    import os
    base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    folder_path = os.path.join(base_dir, "product_images", sku_id)
    if os.path.exists(folder_path) and os.path.isdir(folder_path):
        valid_exts = {".jpg", ".jpeg", ".png", ".webp", ".svg"}
        files = [
            f for f in sorted(os.listdir(folder_path))
            if os.path.splitext(f)[1].lower() in valid_exts
        ]
        if files:
            return [f"/product_images/{sku_id}/{f}" for f in files[:5]]
    return [default_url] if default_url else []


def _to_dict(p) -> dict:
    d = dict(p)
    d["similar_products"] = []
    d["images"] = _get_images_for_sku(p["sku_id"], d.get("image_url", ""))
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
        rows = conn.execute(sql + " ORDER BY rating DESC, review_count DESC LIMIT 200", params).fetchall()
        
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
    10s). Logs a real product_detail_view so the dwell signals see the same-SKU
    view count climb, then triggers a beat-scope evaluation - EVERY beat
    evaluates; the decision service decides whether anything is due at that
    dwell depth."""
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
        decision.register_heartbeat(user["user_id"], session_id, sku_id, now)
        ep_status = decision.get_epoch_status(user["user_id"], session_id)
        dwell_ms = decision.heartbeat_dwell(session_id, sku_id)
        # Persist the beat itself so the admin timeline can show a "heartbeat"
        # row with the current dwell depth (all beats are tagged 'heartbeat';
        # the evaluation trail lives in evaluation_log.trigger_event).
        conn.execute(
            "INSERT INTO session_events (session_id, user_id, event_type, sku_id, query, ts_epoch_ms) "
            "VALUES (?, ?, 'heartbeat', ?, ?, ?)",
            (session_id, user["user_id"], sku_id, f"dwell {dwell_ms/1000.0:.0f}s", now),
        )
        conn.commit()
        log.info(
            "[HB %s] sku=%s beat dwell=%.1fs epoch=%s closed=%s",
            session_id[:12], sku_id, dwell_ms / 1000.0,
            ep_status.get("epoch"), ep_status.get("epoch_closed"),
        )
        return {
            "ok": True,
            "evaluated": True,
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
    """Logs a view_offers event when the user expands the Available Offers
    accordion - the next beat/close evaluation picks it up as an offers-interest
    signal."""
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


def eta_days_from(timeline: str | None) -> int:
    """Canonical ETA derivation from a shipping_timeline label - the ONE place
    delivery-day counts are computed, so the modal timeline, chat answers and
    any ETA surface stay consistent (e.g. '1-Day Express Shipping' → 1)."""
    import re as _re
    if not timeline:
        return 3
    m = _re.search(r"(\d+)\s*-?\s*(\d+)?\s*(?:day|Day|business|week)", timeline)
    if m:
        return int(m.group(2) or m.group(1))
    m = _re.search(r"(\d+)", timeline)
    return int(m.group(1)) if m else 3


def _delivery_details(p) -> dict:
    """Data-backed delivery/seller card for the modal. seller_rating is a real
    aggregate (avg over the seller's catalog rows); on_time_rate is the
    seller-level fulfilment record shown as an assurance stat."""
    return {
        "sku_id": p["sku_id"],
        "title": p["title"],
        "brand": p["brand"],
        "shipping_timeline": p["shipping_timeline"],
        "eta_days": eta_days_from(p["shipping_timeline"]),
        "seller": {
            "name": p["seller_name"],
            "shop": p["seller_shop"],
            "location": p["seller_location"],
            "rating": p["seller_rating"],
            "products": p["seller_products"],
            "tenure_years": p["seller_tenure_years"],
            "delivery_partner": p["delivery_partner"],
            "on_time_rate": p["on_time_rate"],
        },
        "dispatch_timeline": "Dispatched within 24 hours",
        "cod_available": True,
        "free_delivery": True,
        "return_days": 30,
        "replacement_days": 7,
        "warranty": "1 year brand warranty",
    }


@router.get("/{sku_id}/delivery")
def get_delivery_details(sku_id: str, user: dict = Depends(auth.get_current_user)):
    """Pure delivery details - no events, no intervention side effects. Used by
    the delivery details modal."""
    conn = db.get_conn()
    try:
        p = conn.execute("SELECT * FROM products WHERE sku_id = ?", (sku_id,)).fetchone()
        if not p:
            raise HTTPException(status_code=404, detail="Product not found")
        return {"ok": True, "details": _delivery_details(p)}
    finally:
        conn.close()

