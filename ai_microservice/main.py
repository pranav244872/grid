import os
import sys
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

# Ensure ai_microservice root directory is in Python path for imports
BASE_DIR = os.path.dirname(__file__)
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)
from agents.pipeline import MultiAgentPipeline

app = FastAPI(
    title="Flipkart GRiD 8.0 — Cart Abandonment Decision Microservice",
    description="Isolated microservice for real-time risk prediction, root cause inference, Gemini explanation.",
    version="1.0.0"
)

# Enable CORS for any frontend origin
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize Multi-Agent Pipeline once on startup
pipeline = MultiAgentPipeline()

# --- Schemas ---
class SessionInput(BaseModel):
    session_id_hash: str = Field(default="test_session_demo")
    session_duration_sec: float = Field(default=90.0, ge=0, le=120.0)
    total_product_actions: int = Field(default=5, ge=0)
    detail_views: int = Field(default=3, ge=0)
    remove_from_cart_count: int = Field(default=1, ge=0)
    unique_skus_viewed: int = Field(default=2, ge=1)
    unique_categories_viewed: int = Field(default=1, ge=0)
    same_category_ratio: float = Field(default=0.5, ge=0.0, le=1.0)
    search_result_ctr: float = Field(default=0.0, ge=0.0, le=1.0)
    search_count: int = Field(default=1, ge=0)
    search_click_count: int = Field(default=1, ge=0)
    avg_price_bucket: float = Field(default=8.0, ge=1.0, le=10.0)
    max_price_bucket: float = Field(default=9.0, ge=1.0, le=10.0)
    # Tier 2 switch: False runs Model A+B only (sub-10ms, no LLM/SHAP) — used by the
    # storefront on every event recompute; True adds SHAP + Gemini copy + translation.
    full_explain: bool = Field(default=True)
    # Gate feedback_logs writes: Tier 1 churn must never pollute decision logs.
    log_interaction: bool = Field(default=True)
    # Optional catalog context (title/price/emi/shipping/reviews) supplied by the
    # storefront for product-grounded customer copy. Never used for scoring.
    product_context: dict | None = Field(default=None)
    # Live-interaction knob: lowers the at_risk threshold (0.70) so a live demo
    # visibly reacts. Reported metrics keep the honest Youden's J threshold —
    # this only gates what the UI shows, not what the model reports.
    demo_mode: bool = Field(default=True)

# --- Endpoints ---

@app.get("/")
def health_check():
    """System Health Check & Model Parameters."""
    return {
        "status": "online",
        "service": "Flipkart GRiD 8.0 Decision Intelligence Microservice",
        "optimal_threshold": pipeline.best_threshold,
        "llm_enabled": pipeline.use_llm
    }

@app.post("/api/evaluate_session")
def evaluate_session(session: SessionInput):
    """
    Core Evaluation Endpoint:
    Takes live session features -> runs Multi-Agent pipeline -> returns decision JSON.

    full_explain is always True: the storefront decides once per epoch, so the
    single call runs Model A + B + SHAP + Gemini copy; pipeline never writes a
    feedback CSV (storefront records responses locally).
    """
    try:
        raw_dict = session.model_dump()
        result = pipeline.run(
            raw_dict,
            demo_mode=session.demo_mode,
            full_explain=True,
            log_interaction=False,
        )
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

class AdminExplainRequest(BaseModel):
    session: dict  # {"session_id_hash", risk proba, cause, conf, shap, engineered dict…}
    product_context: dict | None = None

class ChatRequest(BaseModel):
    message: str
    mode: str = "product"  # compare | support | product
    product: dict | None = None
    similar: list | None = None
    history: list | None = None  # [{"role": "user"|"assistant", "text": …}]
    sources: list | None = None  # [{"n": 1, "source": "…"}]

@app.post("/api/chat")
def chat(req: ChatRequest):
    """Grounded Gemini assistant chat for the storefront drawer. Stateless
    single-turn generation with inline citation markers; returns
    {"reply": str | None, "source": "gemini"|"unavailable"} — the storefront
    falls back to deterministic answers when Gemini is down."""
    try:
        text = pipeline.chat_answer(
            req.message, req.mode, req.product, req.similar, req.history, req.sources
        )
        if text is None:
            return {"reply": None, "source": "unavailable"}
        return {"reply": text.strip(), "source": "gemini"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/explain_admin")
def explain_admin(req: AdminExplainRequest):
    """On-demand Gemini analyst explanation of a previously evaluated session.
    Only invoked from the storefront admin panel when an operator drills in —
    NOT used for user-facing copy; that path is always static templates."""
    try:
        session = req.session
        session.setdefault("product_context", req.product_context or {})
        out = pipeline.explain_session_for_admin(session)
        if out is None:
            # Gemini unavailable → deterministic analyst narrative.
            cause_id = session.get("root_cause_id", "RC_GENERIC")
            return {"explanation": pipeline._admin_explanation(session, cause_id), "source": "deterministic"}
        text, src = out
        return {"explanation": text, "source": src}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
