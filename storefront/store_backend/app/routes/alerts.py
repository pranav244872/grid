from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app import auth, db, decision

router = APIRouter(prefix="/price_alerts", tags=["price_alerts"])


class AlertRequest(BaseModel):
    sku_id: str
    target_price_inr: float


@router.post("")
def create_alert(req: AlertRequest, user: dict = Depends(auth.get_current_user)):
    """Set a price-drop alert. Fires immediately if the target already meets
    the current price (honest — no fake waiting)."""
    conn = db.get_conn()
    try:
        row = conn.execute(
            "SELECT session_id FROM user_state WHERE user_id = ?", (user["user_id"],)
        ).fetchone()
        if not row or not row["session_id"]:
            raise HTTPException(status_code=400, detail="No browsing session; log in again")
        if req.target_price_inr <= 0:
            raise HTTPException(status_code=400, detail="Target price must be positive")
        try:
            result = decision.create_price_alert(user["user_id"], row["session_id"],
                                                 req.sku_id, req.target_price_inr)
        except ValueError:
            raise HTTPException(status_code=404, detail="Product not found")
        return result
    finally:
        conn.close()


@router.get("")
def list_alerts(user: dict = Depends(auth.get_current_user)):
    conn = db.get_conn()
    try:
        rows = conn.execute(
            "SELECT id, sku_id, target_price_inr, created_ts, triggered_ts, status "
            "FROM price_alerts WHERE user_id = ? ORDER BY id DESC LIMIT 50",
            (user["user_id"],),
        ).fetchall()
        return {"alerts": [dict(r) for r in rows]}
    finally:
        conn.close()
