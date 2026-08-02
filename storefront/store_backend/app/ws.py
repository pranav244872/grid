import asyncio
import json
import logging
from typing import Dict, List
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from app import auth, db

logger = logging.getLogger("ws")

router = APIRouter(prefix="/ws", tags=["ws"])

class ConnectionManager:
    def __init__(self):
        # session_id -> list of WebSockets
        self.active_sessions: Dict[str, List[WebSocket]] = {}
        self.admin_connections: List[WebSocket] = []
        self.main_loop = None

    def set_loop(self, loop):
        self.main_loop = loop

    def get_loop(self):
        try:
            return asyncio.get_running_loop()
        except RuntimeError:
            return self.main_loop

    async def connect_session(self, session_id: str, websocket: WebSocket):
        self.main_loop = asyncio.get_running_loop()
        await websocket.accept()
        if session_id not in self.active_sessions:
            self.active_sessions[session_id] = []
        self.active_sessions[session_id].append(websocket)
        logger.info("[WS] Client connected for session: %s", session_id)

    def disconnect_session(self, session_id: str, websocket: WebSocket):
        if session_id in self.active_sessions:
            if websocket in self.active_sessions[session_id]:
                self.active_sessions[session_id].remove(websocket)
            if not self.active_sessions[session_id]:
                del self.active_sessions[session_id]

    async def broadcast_session(self, session_id: str, data: dict):
        if session_id in self.active_sessions:
            logger.info("[WS] Broadcasting decision update to session %s: state=%s, cause=%s",
                        session_id, data.get("state"), data.get("root_cause_id"))
            for ws in list(self.active_sessions[session_id]):
                try:
                    await ws.send_json(data)
                except Exception as e:
                    logger.error("[WS] Failed to send json to websocket: %s", e)
                    self.disconnect_session(session_id, ws)

    def notify_session_sync(self, session_id: str, data: dict):
        """Thread-safe sync wrapper for decision.py thread calls."""
        loop = self.get_loop()
        if loop and loop.is_running():
            asyncio.run_coroutine_threadsafe(self.broadcast_session(session_id, data), loop)
        else:
            logger.error("[WS] Cannot push sync notification — event loop is not captured or running!")

manager = ConnectionManager()


@router.websocket("/session")
async def websocket_session(websocket: WebSocket, token: str = ""):
    if not token:
        await websocket.close(code=4001)
        return
    try:
        payload = auth.decode_token(token)
        user_id = int(payload["sub"])
    except Exception as e:
        logger.error("[WS] Auth failed for WebSocket: %s", e)
        await websocket.close(code=4002)
        return

    conn = db.get_conn()
    try:
        row = conn.execute("SELECT session_id FROM user_state WHERE user_id = ?", (user_id,)).fetchone()
        session_id = row["session_id"] if row and row["session_id"] else f"user_{user_id}"
    finally:
        conn.close()

    await manager.connect_session(session_id, websocket)

    # Immediately send current decision state on connect
    conn = db.get_conn()
    try:
        decision_row = conn.execute("SELECT * FROM current_decision WHERE session_id = ?", (session_id,)).fetchone()
        initial_state = {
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
        }
        if decision_row:
            initial_state.update({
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
            })
        await websocket.send_json(initial_state)
    except Exception as e:
        logger.error("[WS] Error sending initial state: %s", e)
    finally:
        conn.close()

    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect_session(session_id, websocket)
        logger.info("[WS] Client disconnected for session: %s", session_id)
