"""
CartFlip LLM Microservice (:8001) - the only Gemini-adjacent microservice.

Endpoints (wire-compatible with the old ai_microservice routes):
  GET  /                  health + llm_enabled
  POST /api/chat          grounded storefront assistant turn
  POST /api/explain_admin analyst narrative for the admin panel

Gemini-down behaviour: when Gemini is unavailable, /api/chat returns
{"reply": None, "source": "unavailable"} (storefront falls back to static
answers) and /api/explain_admin returns {"explanation": "",
"source": "gemini_down"} so the admin UI never shows a fabricated note.
"""

import os
import re
import sys

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

BASE_DIR = os.path.dirname(__file__)
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from llm_client import GeminiClient  # noqa: E402
from prompts import chat_prompt, explain_admin_prompt  # noqa: E402

app = FastAPI(
    title="Flipkart GRiD 8.0: Gemini Chat & Admin Explainability Microservice",
    description="All LLM features: assistant chat + analyst explainability. Pure inference services on :8000 never touch Gemini.",
    version="1.0.0",
)


def _strip_xml_tags(text: str) -> str:
    """Belt-and-braces: drop stray angle-bracket XML/HTML the model might
    emit (e.g. legacy FollowUp-style tags) before the text reaches the UI."""
    return re.sub(r"<[^>]{1,120}>", "", text)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize the Gemini client once on startup (includes connectivity check)
client = GeminiClient()


# --- Schemas ---
class ChatRequest(BaseModel):
    message: str
    mode: str = "product"  # compare | support | product
    product: dict | None = None
    similar: list | None = None
    history: list | None = None  # [{"role": "user"|"assistant", "text": …}]
    sources: list | None = None  # [{"n": 1, "source": "…"}]


class AdminExplainRequest(BaseModel):
    session: dict  # stored trail row: features + cause + shap + risk/conf
    product_context: dict | None = None


# --- Endpoints ---
@app.get("/")
def health_check():
    """System Health Check."""
    return {
        "status": "online",
        "service": "Flipkart GRiD 8.0 - LLM (Gemini) Microservice",
        "llm_enabled": client.use_llm,
    }


@app.post("/api/chat")
def chat(req: ChatRequest):
    """Grounded Gemini assistant chat for the storefront drawer. Stateless
    single-turn generation with inline citation markers; returns
    {"reply": str | None, "source": "gemini"|"unavailable"} - the storefront
    falls back to deterministic answers when Gemini is down."""
    try:
        prompt = chat_prompt(req.message, req.mode, req.product,
                             req.similar, req.history, req.sources)
        text = client._call_gemini_stateless(prompt)
        if text is None:
            return {"reply": None, "source": "unavailable"}
        return {"reply": text.strip(), "source": "gemini"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/explain_admin")
def explain_admin(req: AdminExplainRequest):
    """On-demand Gemini analyst explanation of a previously evaluated session.
    Grounded in the stored trail row (risk/conf/SHAP/features/event trail) -
    never a recompute. Only invoked from the storefront admin panel when an
    operator drills in; user-facing copy is always static templates.

    When Gemini is unavailable this reports source="gemini_down" with an empty
    explanation: the admin UI shows a clear "Gemini is down" state instead of a
    fabricated note."""
    try:
        session = req.session
        if not client.use_llm:
            return {"explanation": "", "source": "gemini_down"}
        prompt = explain_admin_prompt(session)
        text = client._call_gemini_stateless(prompt)
        if not text:
            return {"explanation": "", "source": "gemini_down"}
        return {"explanation": _strip_xml_tags(text.strip()), "source": "gemini"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8001, reload=True)
