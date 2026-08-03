import json

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app import auth, db, decision

router = APIRouter(prefix="/session", tags=["session"])


class RespondRequest(BaseModel):
    intervention_id: int
    response: str  # dismiss | interact | ignore
    action: str | None = None  # dismissed | clicked_emi | set_alert | removed_anyway | chat_opened | asked_question | contacted_support | viewed_seller ...
    payload: dict | None = None


def _get_session_id(conn, user_id: int) -> str | None:
    row = conn.execute("SELECT session_id FROM user_state WHERE user_id = ?", (user_id,)).fetchone()
    if not row or not row["session_id"]:
        return None
    return row["session_id"]


@router.get("/current")
def current_session(user: dict = Depends(auth.get_current_user)):
    conn = db.get_conn()
    try:
        session_id = _get_session_id(conn, user["user_id"])
        state = {
            "session_id": session_id,
            "state": "none",
            "at_risk": False,
            "root_cause_id": None,
            "confidence": None,
            "guardrail_applied": False,
            "headline": "",
            "body": "",
            "explanation": "",
            "shap_drivers": None,
            "intervention_id": None,
            "similar_products": [],
            "anchor_product": None,
            "offer_type": None,
            "offer_expires_at": None,
            "decision_source": None,
        }
        if session_id:
            decision_row = conn.execute(
                "SELECT * FROM current_decision WHERE session_id = ?", (session_id,)
            ).fetchone()
            if decision_row:
                try:
                    similar = json.loads(decision_row["similar_products_json"] or "[]")
                except (ValueError, TypeError):
                    similar = []
                try:
                    anchor = json.loads(decision_row["anchor_product_json"]) if decision_row["anchor_product_json"] else None
                except (ValueError, TypeError):
                    anchor = None
                state.update({
                    "state": decision_row["state"],
                    "at_risk": bool(decision_row["at_risk"]),
                    "root_cause_id": decision_row["root_cause_id"],
                    "confidence": decision_row["confidence"],
                    "guardrail_applied": bool(decision_row["guardrail_applied"]),
                    "headline": decision_row["headline"] or "",
                    "body": decision_row["body"] or "",
                    "explanation": decision_row["explanation"] or "",
                    "shap_drivers": decision_row["shap_drivers"],
                    "intervention_id": decision_row["intervention_id"],
                    "similar_products": similar,
                    "anchor_product": anchor,
                    "offer_type": decision_row["offer_type"],
                    "offer_expires_at": decision_row["offer_expires_at"],
                    "decision_source": decision_row["decision_source"],
                })
        return state
    finally:
        conn.close()


@router.post("/intervention/respond")
def respond(req: RespondRequest, user: dict = Depends(auth.get_current_user)):
    if req.response not in ("dismiss", "interact", "ignore"):
        raise HTTPException(status_code=400, detail="response must be dismiss/interact/ignore")
    conn = db.get_conn()
    try:
        session_id = _get_session_id(conn, user["user_id"])
        try:
            res = decision.record_interaction(conn, req.intervention_id, req.response,
                                              req.action, req.payload)
        except ValueError:
            raise HTTPException(status_code=404, detail="Intervention not found")
        if res["session_id"] != session_id:
            raise HTTPException(status_code=404, detail="Intervention not found for this session")
        # Handled intervention must not re-appear on the next poll — clear or
        # roll back current_decision so the dismissed iv can never resurrect.
        conn.execute(
            "UPDATE current_decision SET state = 'none', headline = '', body = '', "
            "explanation = '', shap_drivers = NULL, intervention_id = NULL, "
            "offer_type = NULL, offer_expires_at = NULL "
            "WHERE session_id = ? AND intervention_id = ?",
            (session_id, req.intervention_id),
        )
        conn.execute(
            "UPDATE current_decision SET state = 'none', headline = '', body = '', "
            "explanation = '', intervention_id = NULL, offer_type = NULL, offer_expires_at = NULL "
            "WHERE session_id = ? AND intervention_id IS NULL AND state IN ('specific', 'guardrail_default')",
            (session_id,),
        )
        conn.commit()
        # Push the cleared state on the WS so any open tab drops the toast instantly.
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
        return {"status": "ok", "response": req.response, "state": res["state"]}
    finally:
        conn.close()
