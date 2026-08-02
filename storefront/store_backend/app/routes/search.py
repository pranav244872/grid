import json
import time

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app import auth, db, decision

router = APIRouter(prefix="/search", tags=["search"])


class SearchRequest(BaseModel):
    query: str


class ClickRequest(BaseModel):
    sku_id: str
    query: str = ""


def _now_ms() -> int:
    return int(time.time() * 1000)


@router.post("")
def search(req: SearchRequest, user: dict = Depends(auth.get_current_user)):
    q = req.query.strip()
    conn = db.get_conn()
    try:
        row = conn.execute("SELECT session_id FROM user_state WHERE user_id = ?",
                           (user["user_id"],)).fetchone()
        if not row or not row["session_id"]:
            raise HTTPException(status_code=400, detail="No browsing session")
        if q:
            like = f"%{q}%"
            products = conn.execute(
                "SELECT * FROM products WHERE title LIKE ? OR brand LIKE ? OR category LIKE ? "
                "ORDER BY rating DESC, review_count DESC LIMIT 40",
                (like, like, like),
            ).fetchall()
        else:
            products = conn.execute("SELECT * FROM products ORDER BY rating DESC LIMIT 40").fetchall()

        shown_skus = [p["sku_id"] for p in products]
        conn.execute(
            "INSERT INTO session_events (session_id, user_id, event_type, query, "
            "results_shown_json, ts_epoch_ms) VALUES (?, ?, 'search', ?, ?, ?)",
            (row["session_id"], user["user_id"], q, json.dumps(shown_skus), _now_ms()),
        )
        conn.commit()
        decision.request_evaluation(user["user_id"], row["session_id"], "search")
        return {"query": q, "products": [dict(p) for p in products]}
    finally:
        conn.close()


@router.post("/click")
def search_click(req: ClickRequest, user: dict = Depends(auth.get_current_user)):
    conn = db.get_conn()
    try:
        row = conn.execute("SELECT session_id FROM user_state WHERE user_id = ?",
                           (user["user_id"],)).fetchone()
        if not row or not row["session_id"]:
            raise HTTPException(status_code=400, detail="No browsing session")
        session_id = row["session_id"]
        conn.execute(
            "INSERT INTO session_events (session_id, user_id, event_type, sku_id, query, "
            "ts_epoch_ms) VALUES (?, ?, 'search_result_click', ?, ?, ?)",
            (session_id, user["user_id"], req.sku_id, req.query, _now_ms()),
        )
        # Append the click to the most recent matching search row so search_click_count
        # and search_result_ctr follow training semantics.
        search_row = conn.execute(
            "SELECT id, clicked_skus_json FROM session_events "
            "WHERE session_id = ? AND event_type = 'search' ORDER BY id DESC LIMIT 1",
            (session_id,),
        ).fetchone()
        if search_row:
            try:
                clicked = json.loads(search_row["clicked_skus_json"] or "[]")
            except (ValueError, TypeError):
                clicked = []
            if req.sku_id not in clicked:
                clicked.append(req.sku_id)
            conn.execute("UPDATE session_events SET clicked_skus_json = ? WHERE id = ?",
                         (json.dumps(clicked), search_row["id"]))
        conn.commit()
        decision.request_evaluation(user["user_id"], session_id, "search_click")
        return {"status": "ok"}
    finally:
        conn.close()
