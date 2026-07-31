import os
import sys
import pandas as pd
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

# Ensure ai_microservice root directory is in Python path for imports
BASE_DIR = os.path.dirname(__file__)
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)
from agents.pipeline import MultiAgentPipeline

# Shared feedback log location: anchored to the repository data/processed/
# (identical resolution to agents/pipeline.py so /api/feedback always finds it)
PROJECT_ROOT = os.path.abspath(os.path.join(BASE_DIR, ".."))
LOGS_DIR = os.getenv("LOGS_DIR", os.path.join(PROJECT_ROOT, "data", "processed"))
FEEDBACK_LOG_CSV = os.path.join(LOGS_DIR, "feedback_logs.csv")
os.makedirs(LOGS_DIR, exist_ok=True)

app = FastAPI(
    title="Flipkart GRiD 8.0 — Cart Abandonment Decision Microservice",
    description="Isolated microservice for real-time risk prediction, root cause inference, Gemini explanation, and feedback logging.",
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

class FeedbackInput(BaseModel):
    session_id_hash: str
    user_response: str = Field(..., description="Values: 'clicked', 'ignored', 'converted', 'dismissed'")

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
    """
    try:
        raw_dict = session.model_dump()
        result = pipeline.run(raw_dict, translate_hi=True)
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/feedback")
def record_feedback(feedback: FeedbackInput):
    """
    Feedback Endpoint:
    Updates user response in feedback_logs.csv to track intervention effectiveness.
    """
    if not os.path.exists(FEEDBACK_LOG_CSV):
        raise HTTPException(status_code=404, detail="No feedback log file found.")

    try:
        df_logs = pd.read_csv(FEEDBACK_LOG_CSV)
        mask = df_logs["session_id_hash"] == feedback.session_id_hash
        
        if not mask.any():
            new_row = {
                "timestamp": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M:%S"),
                "session_id_hash": feedback.session_id_hash,
                "abandonment_probability": 0.0,
                "root_cause_id": "UNKNOWN",
                "recommended_intervention": "UNKNOWN",
                "guardrail_applied": False,
                "user_response": feedback.user_response
            }
            df_logs = pd.concat([df_logs, pd.DataFrame([new_row])], ignore_index=True)
        else:
            df_logs.loc[mask, "user_response"] = feedback.user_response

        df_logs.to_csv(FEEDBACK_LOG_CSV, index=False)
        return {
            "status": "success",
            "message": f"Recorded feedback '{feedback.user_response}' for session '{feedback.session_id_hash}'"
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/analytics_summary")
def get_analytics_summary():
    """Analytics Endpoint: Aggregates metrics for the Admin View Dashboard."""
    if not os.path.exists(FEEDBACK_LOG_CSV):
        return {"total_evaluations": 0, "interventions_clicked": 0, "click_through_rate": "0.0%", "root_cause_breakdown": {}}

    df_logs = pd.read_csv(FEEDBACK_LOG_CSV)
    total = len(df_logs)
    clicked = len(df_logs[df_logs["user_response"].isin(["clicked", "converted"])])
    ctr = (clicked / total * 100) if total > 0 else 0.0

    cause_counts = df_logs["root_cause_id"].value_counts().to_dict()

    return {
        "total_evaluations": total,
        "interventions_clicked": clicked,
        "click_through_rate": f"{ctr:.1f}%",
        "guardrails_applied_count": int(df_logs["guardrail_applied"].sum()),
        "root_cause_breakdown": cause_counts
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
