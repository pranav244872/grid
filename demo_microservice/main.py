"""
Demo microservice - the RULE-BASED twin of ai_microservice.

Serves the exact same endpoints, payloads and response schema as
ai_microservice (:8000) so the storefront cannot tell the two apart: whatever
container owns the port wins (see microservices/switch-inference.sh). The
hardcoded taxonomy rules that used to live in the storefront moved here
(rules.py), and "Model A"/"Model B" are deterministic fakes calibrated to the
real models' observed outputs (fake_models.py) - including additive SHAP
drivers that explain the synthesized risk score.
"""

import os
import sys

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

BASE_DIR = os.path.dirname(__file__)
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from fake_models import fake_evaluate  # noqa: E402

app = FastAPI(
    title="CartFlip Demo Decision Microservice (rule-based)",
    description="Rule-based twin of ai_microservice. Fake Model A/B, deterministic SHAP, no ML.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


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
    offer_views: int = Field(default=0, ge=0)
    # Which event triggered this evaluation - the taxonomy chain needs the
    # scope (instant vs heartbeat vs window_close).
    trigger_event: str = Field(default="heartbeat")
    full_explain: bool = Field(default=True)
    log_interaction: bool = Field(default=True)
    product_context: dict | None = Field(default=None)
    demo_mode: bool = Field(default=True)


@app.get("/")
def health_check():
    return {
        "status": "online",
        "service": "CartFlip Demo Decision Microservice (rule-based, fake Model A/B)",
        "mode": "rule",
        "risk_gate": 0.55,
    }


@app.post("/api/evaluate_session")
def evaluate_session(session: SessionInput):
    try:
        raw = session.model_dump()
        return fake_evaluate(raw, raw.get("trigger_event", "heartbeat"))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
