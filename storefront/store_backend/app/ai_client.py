"""
Thin HTTP clients for the decision service (:8000) and the chat service (:8001).
"""

import logging
import os
import time
import httpx

logger = logging.getLogger("ai_client")
logger.setLevel(logging.INFO)
if not logger.handlers:
    h = logging.StreamHandler()
    h.setFormatter(logging.Formatter("%(asctime)s | %(name)s | %(levelname)s | %(message)s"))
    logger.addHandler(h)

AI_BASE_URL = os.getenv("AI_BASE_URL", os.getenv("AI_MICROSERVICE_URL", "http://ai_microservice:8000"))
CHAT_BASE_URL = os.getenv("CHAT_BASE_URL", "http://chat_microservice:8001")
EVALUATE_URL = f"{AI_BASE_URL}/api/evaluate_session"
EVALUATE_TIMEOUT = 30.0
DEMO_MODE = os.getenv("STORE_DEMO_MODE", "1") == "1"


def evaluate(session_id: str, features: dict, product_context: dict | None,
             trigger_event: str = "") -> dict:
    """Full single-shot evaluation. Raises on failure (caller fails open)."""
    payload = {
        **features,
        "session_id_hash": session_id,
        "full_explain": True,
        "log_interaction": False,
        "demo_mode": DEMO_MODE,
        "trigger_event": trigger_event,
        "product_context": product_context,
    }
    t0 = time.time()
    logger.info("[%s] 🚀 Sending decision service evaluation request to %s (trigger=%s)...",
                session_id[:12], EVALUATE_URL, trigger_event)
    r = httpx.post(EVALUATE_URL, json=payload, timeout=EVALUATE_TIMEOUT)
    r.raise_for_status()
    duration_ms = int((time.time() - t0) * 1000)
    data = r.json()
    conf = data.get("confidence_score_raw")
    conf_txt = f"{float(conf):.2f}" if conf is not None else "None"
    logger.info(
        "[%s] ✅ AI evaluation response received in %dms: at_risk=%s, cause=%s, conf=%s, risk=%.2f, source=%s",
        session_id[:12],
        duration_ms,
        data.get("at_risk"),
        data.get("root_cause_id"),
        conf_txt,
        float(data.get("abandonment_probability_raw", 0.0)),
        data.get("decision_source", "model"),
    )
    return data


EXPLAIN_ADMIN_URL = f"{CHAT_BASE_URL}/api/explain_admin"


def explain_admin(session: dict, product_context: dict | None = None) -> tuple[str, str]:
    """Lazy admin explainability (Gemini narrates signals for the analyst).
    Returns (explanation_text, source) where source ∈ {'gemini','deterministic'}.
    Raises on transport failure so callers can fail-open."""
    session = dict(session)
    session["decision_threshold"] = 0.55 if DEMO_MODE else 0.7889
    r = httpx.post(
        EXPLAIN_ADMIN_URL,
        json={"session": session, "product_context": product_context or {}},
        timeout=35.0,  # gemini generation inside chat microservice can take ~10-25s
    )
    r.raise_for_status()
    d = r.json()
    return d.get("explanation", ""), d.get("source", "deterministic")


CHAT_URL = f"{CHAT_BASE_URL}/api/chat"


def chat(message: str, mode: str, product: dict | None, similar: list | None,
         history: list | None, sources: list | None) -> dict | None:
    """Grounded Gemini chat turn. Returns {"reply", "source"} or None when
    Gemini (or the microservice) is unavailable - caller falls back."""
    try:
        r = httpx.post(
            CHAT_URL,
            json={
                "message": message,
                "mode": mode,
                "product": product,
                "similar": similar,
                "history": history,
                "sources": sources,
            },
            timeout=40.0,  # gemini generation can take ~10-25s
        )
        r.raise_for_status()
        d = r.json()
        if not d.get("reply"):
            return None
        return d
    except Exception as e:
        logger.warning("chat: LLM unavailable (%s) - deterministic fallback", e)
        return None
