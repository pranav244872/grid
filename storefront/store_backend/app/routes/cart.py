import json
import random
import time
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app import auth, db, decision

router = APIRouter(prefix="/cart", tags=["cart"])


def _now_ms() -> int:
    return int(time.time() * 1000)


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
    for r in rows:
        d = dict(r)
        d["emi_installment"] = decision.monthly_emi(d["price_inr"]) if d["emi_available"] else None
        # EMI on: the user actually pays 1 of 3 instalments today (real price drop);
        # the catalog price stays untouched, the order records the remaining plan.
        d["emi_price_inr"] = d["emi_installment"] if d["emi_enabled"] and d["emi_available"] else None
        items.append(d)
    total = round(sum((i["emi_price_inr"] or i["price_inr"]) * i["qty"] for i in items), 2)
    return {"items": items, "count": sum(i["qty"] for i in items), "total": total}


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
    """Applies no-cost EMI to a cart item — a REAL change: the cart now shows
    the monthly installment breakdown (price itself is unchanged, as no-cost
    EMI should be)."""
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
        # the order is NOT created — the user can retry or contact support.
        if req.payment_method in ("UPI", "CARD") and (req.simulate_failure or random.random() < 0.10):
            iv = decision.trigger_payment_intervention(user["user_id"], session_id)
            return {
                "payment_failed": True,
                "message": "Your payment was declined. Please retry or contact support — your cart is safe.",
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
        # (uniform — the cart converted). Must run before the epoch roll below.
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
    conn = db.get_conn()
    try:
        session_id = _get_session(conn, user["user_id"])
        epoch_row = conn.execute(
            "SELECT cart_epoch FROM user_state WHERE user_id = ?", (user["user_id"],)
        ).fetchone()
        if epoch_row:
            conn.execute(
                "UPDATE intervention_log SET user_response = 'ignored', responded_ts = ? "
                "WHERE session_id = ? AND cart_epoch = ? AND user_response IS NULL",
                (_now_ms(), session_id, epoch_row["cart_epoch"]),
            )
        conn.execute("DELETE FROM cart_items WHERE user_id = ?", (user["user_id"],))
        conn.execute("DELETE FROM session_events WHERE session_id = ?", (session_id,))
        conn.execute("DELETE FROM current_decision WHERE session_id = ?", (session_id,))
        conn.execute("UPDATE user_state SET cart_epoch = cart_epoch + 1, last_epoch_start_ts = ? "
                     "WHERE user_id = ?", (_now_ms(), user["user_id"]))
        conn.commit()
        decision.reset_session(user["user_id"], session_id)
        # Push the cleared state on the WS so any open tab drops its toasts
        # instantly — reset must look like a clean slate for the demo.
        try:
            from app import ws
            ws.manager.notify_session_sync(session_id, {
                "session_id": session_id, "state": "none", "at_risk": False,
                "root_cause_id": None, "confidence": None, "guardrail_applied": False,
                "headline": "", "body": "", "explanation": "",
                "shap_drivers": None, "intervention_id": None,
            })
        except Exception:
            pass
        return {"status": "reset", "session_id": session_id}
    finally:
        conn.close()
