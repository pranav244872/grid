import json
import random
import time
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app import auth, db, decision

import logging

logger = logging.getLogger("cart")
router = APIRouter(prefix="/cart", tags=["cart"])

TAX_RATE = 0.18          # GST on the catalog subtotal (constant, sticker-shock demo)
DELIVERY_RATE = 0.10     # delivery fee = 10% of catalog subtotal, uncapped


def _now_ms() -> int:
    return int(time.time() * 1000)


def _half_up(n: float) -> int:
    """Round to whole rupees with explicit half-up - Python's round() is
    banker's rounding (round(2.5)=2), which would quietly lose a rupee."""
    return int(n + 0.5)


def _end_of_today_ms() -> int:
    """Server-local midnight (23:59:59.999) - the 'today only' waiver deadline.
    Server time is authoritative; clients only display it."""
    now = time.localtime()
    end = time.mktime((now.tm_year, now.tm_mon, now.tm_mday, 23, 59, 59, 0, 0, -1))
    return int(end * 1000)


def delivery_waived_until(conn, user_id: int) -> int | None:
    """Active waiver deadline (epoch ms) for this user, or None if expired/absent."""
    row = conn.execute(
        "SELECT delivery_waived_until FROM user_state WHERE user_id = ?", (user_id,)
    ).fetchone()
    if not row or not row["delivery_waived_until"]:
        return None
    until = int(row["delivery_waived_until"])
    return until if _now_ms() < until else None


class AddRequest(BaseModel):
    sku_id: str


class RemoveRequest(BaseModel):
    sku_id: str
    skip_eval: bool = False  # set when the remove followed a remove-preview (no double evaluation)


class EmiRequest(BaseModel):
    sku_id: str


class CheckoutRequest(BaseModel):
    payment_method: str = "UPI"
    simulate_failure: bool = False


class WaiveRequest(BaseModel):
    intervention_id: int | None = None
    action: str = "checkout_now"  # checkout_now (widget → cart) | claimed_free_delivery (remove modal)


def _get_session(conn, user_id: int) -> str:
    row = conn.execute("SELECT session_id FROM user_state WHERE user_id = ?", (user_id,)).fetchone()
    if not row or not row["session_id"]:
        raise HTTPException(status_code=400, detail="No browsing session; log in again")
    return row["session_id"]


def _cart_payload(conn, user_id: int) -> dict:
    rows = conn.execute(
        """
        SELECT c.sku_id, c.qty, c.added_ts, c.emi_enabled, p.title, p.brand, p.price_inr, p.image_url,
               p.emi_available, p.shipping_timeline
        FROM cart_items c JOIN products p ON p.sku_id = c.sku_id
        WHERE c.user_id = ? ORDER BY c.added_ts
        """,
        (user_id,),
    ).fetchall()
    items = []
    catalog_total = 0.0
    item_total = 0.0
    for r in rows:
        d = dict(r)
        d["emi_installment"] = decision.monthly_emi(d["price_inr"]) if d["emi_available"] else None
        # EMI on: the user actually pays 1 of 3 instalments today (real price drop);
        # the catalog price stays untouched, the order records the remaining plan.
        d["emi_price_inr"] = d["emi_installment"] if d["emi_enabled"] and d["emi_available"] else None
        # GST + delivery are charged on the CATALOG subtotal - EMI is financing,
        # not a discount, so it must not shrink the tax base.
        catalog_total += d["price_inr"] * d["qty"]
        item_total += (d["emi_price_inr"] or d["price_inr"]) * d["qty"]
        items.append(d)
    # Sticker-shock breakdown: 18% GST + 10% delivery (0 when today's
    # free-delivery waiver is live). Waiver is cart-scoped and covers anything
    # added before it expires - adding more items stays free by design.
    waived_until = delivery_waived_until(conn, user_id)
    subtotal = round(catalog_total, 2)
    tax_amount = _half_up(catalog_total * TAX_RATE)
    delivery_fee = 0 if waived_until else _half_up(catalog_total * DELIVERY_RATE)
    total = round(item_total + tax_amount + delivery_fee, 2)
    return {
        "items": items,
        "count": sum(i["qty"] for i in items),
        "subtotal": subtotal,                 # catalog base (GST + delivery base)
        "item_total": round(item_total, 2),   # what the user actually pays for items
        "tax_amount": tax_amount,             # GST, 18% of catalog subtotal
        "delivery_fee": delivery_fee,         # 10% of catalog subtotal (0 when waived)
        "delivery_waived": waived_until is not None,
        "delivery_waived_until": waived_until,
        "total": total,
    }


@router.post("/add")
def add_to_cart(req: AddRequest, user: dict = Depends(auth.get_current_user)):
    conn = db.get_conn()
    try:
        p = conn.execute("SELECT sku_id FROM products WHERE sku_id = ?", (req.sku_id,)).fetchone()
        if not p:
            raise HTTPException(status_code=404, detail="Product not found")
        session_id = _get_session(conn, user["user_id"])
        now = _now_ms()
        conn.execute(
            "INSERT INTO cart_items (user_id, sku_id, qty, added_ts) VALUES (?, ?, 1, ?) "
            "ON CONFLICT(user_id, sku_id) DO UPDATE SET qty = qty + 1",
            (user["user_id"], req.sku_id, now),
        )
        conn.execute(
            "INSERT INTO session_events (session_id, user_id, event_type, sku_id, ts_epoch_ms) "
            "VALUES (?, ?, 'add_to_cart', ?, ?)",
            (session_id, user["user_id"], req.sku_id, now),
        )
        conn.commit()
        decision.request_evaluation(user["user_id"], session_id, "add_to_cart")
        return _cart_payload(conn, user["user_id"])
    finally:
        conn.close()


@router.post("/remove")
def remove_from_cart(req: RemoveRequest, user: dict = Depends(auth.get_current_user)):
    conn = db.get_conn()
    try:
        row = conn.execute(
            "SELECT qty FROM cart_items WHERE user_id = ? AND sku_id = ?",
            (user["user_id"], req.sku_id),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Item not in cart")
        session_id = _get_session(conn, user["user_id"])
        now = _now_ms()
        if row["qty"] > 1:
            conn.execute("UPDATE cart_items SET qty = qty - 1 WHERE user_id = ? AND sku_id = ?",
                         (user["user_id"], req.sku_id))
        else:
            conn.execute("DELETE FROM cart_items WHERE user_id = ? AND sku_id = ?",
                         (user["user_id"], req.sku_id))
        conn.execute(
            "INSERT INTO session_events (session_id, user_id, event_type, sku_id, ts_epoch_ms) "
            "VALUES (?, ?, 'remove_from_cart', ?, ?)",
            (session_id, user["user_id"], req.sku_id, now),
        )
        conn.commit()
        if not req.skip_eval:
            decision.request_evaluation(user["user_id"], session_id, "remove_from_cart")
        return _cart_payload(conn, user["user_id"])
    finally:
        conn.close()


@router.post("/remove-preview")
def remove_preview(req: RemoveRequest, user: dict = Depends(auth.get_current_user)):
    """Blocking-removal gate: synchronously evaluates the removal BEFORE the
    item is deleted. If the verdict is RC_PRICE (at-risk), returns the modal
    payload and the item stays in the cart; the frontend shows the blocking
    modal and only performs the real remove after it resolves (passing
    skip_eval so the async decisive eval never double-fires)."""
    conn = db.get_conn()
    try:
        row = conn.execute(
            "SELECT qty FROM cart_items WHERE user_id = ? AND sku_id = ?",
            (user["user_id"], req.sku_id),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Item not in cart")
        session_id = _get_session(conn, user["user_id"])
    finally:
        conn.close()
    payload = decision.preview_remove_intervention(user["user_id"], session_id, req.sku_id)
    return {"modal": payload}


@router.get("")
def get_cart(user: dict = Depends(auth.get_current_user)):
    conn = db.get_conn()
    try:
        return _cart_payload(conn, user["user_id"])
    finally:
        conn.close()


@router.post("/emi")
def apply_emi(req: EmiRequest, user: dict = Depends(auth.get_current_user)):
    """Applies no-cost EMI to a cart item - a REAL price drop: the effective
    price becomes 1 of 3 instalments (emi_price_inr, price/3 rounded to the
    nearest 10). The cart line shows the full price struck through, the cart
    total drops to the instalment, and checkout charges the instalment today
    while recording the remaining plan on the order."""
    conn = db.get_conn()
    try:
        row = conn.execute(
            "SELECT c.sku_id, p.emi_available FROM cart_items c "
            "JOIN products p ON p.sku_id = c.sku_id WHERE c.user_id = ? AND c.sku_id = ?",
            (user["user_id"], req.sku_id),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Item not in cart")
        if not row["emi_available"]:
            raise HTTPException(status_code=400, detail="EMI not available on this item")
        conn.execute("UPDATE cart_items SET emi_enabled = 1 WHERE user_id = ? AND sku_id = ?",
                     (user["user_id"], req.sku_id))
        conn.commit()
        return _cart_payload(conn, user["user_id"])
    finally:
        conn.close()


@router.post("/waive_delivery")
def waive_delivery(req: WaiveRequest, user: dict = Depends(auth.get_current_user)):
    """Claim the 'Free delivery - today only' offer. One call does the whole
    claim: grants the waiver (cart-scoped, until server-local midnight),
    logs a session event, and - when an intervention_id is passed - flips the
    RC_PRICE row to 'interacted' with the checkout_now action. Idempotent:
    an active waiver is never extended or double-granted."""
    conn = db.get_conn()
    try:
        cart = _cart_payload(conn, user["user_id"])
        if not cart["items"]:
            raise HTTPException(status_code=400, detail="Cart is empty")
        session_id = _get_session(conn, user["user_id"])
        existing = delivery_waived_until(conn, user["user_id"])
        if existing is not None:
            return {"ok": True, "delivery_waived_until": existing,
                    "already_active": True, "cart": _cart_payload(conn, user["user_id"])}
        until = _end_of_today_ms()
        conn.execute(
            "UPDATE user_state SET delivery_waived_until = ? WHERE user_id = ?",
            (until, user["user_id"]),
        )
        conn.execute(
            "INSERT INTO session_events (session_id, user_id, event_type, query, ts_epoch_ms) "
            "VALUES (?, ?, 'claimed_free_delivery', ?, ?)",
            (session_id, user["user_id"], f"waived_until={until}", _now_ms()),
        )
        if req.intervention_id:
            try:
                decision.record_interaction(conn, req.intervention_id, "interact",
                                            req.action,
                                            {"sku_id": cart["items"][0]["sku_id"],
                                             "waived_until": until})
            except ValueError:
                pass  # stale row - grant stands, logging is best-effort
        conn.commit()
        logger.info("[%s] FREE-DELIVERY CLAIMED: waived until %s - cart stays free on new adds",
                    session_id[:12], until)
        return {"ok": True, "delivery_waived_until": until, "already_active": False,
                "cart": _cart_payload(conn, user["user_id"])}
    finally:
        conn.close()


@router.post("/checkout")
def checkout(req: CheckoutRequest, user: dict = Depends(auth.get_current_user)):
    conn = db.get_conn()
    try:
        cart = _cart_payload(conn, user["user_id"])
        if not cart["items"]:
            raise HTTPException(status_code=400, detail="Cart is empty")
        session_id = _get_session(conn, user["user_id"])

        # ── Payment window: UPI/Card can fail (10% real rate, or forced via the
        # 'Simulate failure' demo checkbox). Failure raises RC_PAYMENT_ISSUE and
        # the order is NOT created - the user can retry or contact support.
        if req.payment_method in ("UPI", "CARD") and (req.simulate_failure or random.random() < 0.10):
            iv = decision.trigger_payment_intervention(user["user_id"], session_id)
            return {
                "payment_failed": True,
                "message": "Your payment was declined. Please retry or contact support. Your cart is safe.",
                "intervention_id": iv["intervention_id"] if iv else None,
            }

        order_id = f"ORD-{uuid.uuid4().hex[:10].upper()}"
        items_json = json.dumps([
            {
                "sku_id": i["sku_id"], "title": i["title"], "qty": i["qty"],
                "price_inr": i["price_inr"], "paid_price_inr": i["emi_price_inr"] or i["price_inr"],
                "emi_enabled": bool(i.get("emi_enabled")),
                **({"emi_plan": {"installments": 3, "monthly": i["emi_price_inr"],
                                 "remaining_inr": round(i["price_inr"] - i["emi_price_inr"], 2)}}
                   if i.get("emi_enabled") and i.get("emi_available") else {}),
            }
            for i in cart["items"]
        ])
        conn.execute(
            "INSERT INTO orders (order_id, user_id, total_amount_inr, payment_method, items_json, status) "
            "VALUES (?, ?, ?, ?, ?, 'COMPLETED')",
            (order_id, str(user["user_id"]), cart["total"], req.payment_method, items_json),
        )
        # 3-state conversion: every open/interacted row of THIS epoch converts
        # (uniform - the cart converted). Must run before the epoch roll below.
        decision.mark_converted(conn, user["user_id"], session_id, order_id)
        conn.execute("DELETE FROM cart_items WHERE user_id = ?", (user["user_id"],))
        conn.execute("UPDATE user_state SET cart_epoch = cart_epoch + 1, last_epoch_start_ts = ? "
                     "WHERE user_id = ?", (_now_ms(), user["user_id"]))
        conn.commit()
        return {"order_id": order_id, "total": cart["total"], "items_count": cart["count"]}
    finally:
        conn.close()


@router.post("/reset")
def reset_cart(user: dict = Depends(auth.get_current_user)):
    """Shift+R / judge re-run: closes the current session and starts a FRESH one.

    The session_id is rotated (same scheme as auth._new_browsing_session) so the
    admin trail separates demo sessions cleanly - session B's page never mixes
    session A's interventions. The old session's rows (intervention_log,
    evaluation_log, session_events) are KEPT: it stays viewable with its full
    timeline; only its current_decision is cleared and open interventions are
    marked 'ignored'."""
    conn = db.get_conn()
    try:
        old_sid = _get_session(conn, user["user_id"])
        epoch_row = conn.execute(
            "SELECT cart_epoch FROM user_state WHERE user_id = ?", (user["user_id"],)
        ).fetchone()
        if epoch_row:
            conn.execute(
                "UPDATE intervention_log SET user_response = 'ignored', responded_ts = ? "
                "WHERE session_id = ? AND cart_epoch = ? AND user_response IS NULL",
                (_now_ms(), old_sid, epoch_row["cart_epoch"]),
            )
        conn.execute("DELETE FROM cart_items WHERE user_id = ?", (user["user_id"],))
        conn.execute("DELETE FROM current_decision WHERE session_id = ?", (old_sid,))
        # Rotate to a fresh session id: admin separation between demo sessions.
        new_sid = f"u{user['user_id']}_{uuid.uuid4().hex[:12]}"
        conn.execute("UPDATE user_state SET session_id = ?, cart_epoch = cart_epoch + 1, "
                     "last_epoch_start_ts = ?, delivery_waived_until = NULL "
                     "WHERE user_id = ?", (new_sid, _now_ms(), user["user_id"]))
        conn.commit()
        decision.reset_session(user["user_id"], old_sid)
        # Push the cleared state on the WS so any open tab drops its toasts
        # instantly - reset must look like a clean slate for the demo.
        try:
            from app import ws
            ws.manager.notify_session_sync(old_sid, {
                "session_id": old_sid, "state": "none", "at_risk": False,
                "root_cause_id": None, "confidence": None, "guardrail_applied": False,
                "headline": "", "body": "", "explanation": "",
                "shap_drivers": None, "intervention_id": None,
            })
        except Exception:
            pass
        return {"status": "reset", "session_id": new_sid}
    finally:
        conn.close()
