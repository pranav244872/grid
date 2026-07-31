"""
======================================================================
SHAP RUNTIME GROUNDING (matplotlib-free, for the live pipeline)
======================================================================
Lightweight per-session SHAP attribution used by MultiAgentPipeline when
SHAP_GROUNDING=1. Importing this module does NOT pull in matplotlib, so
the Docker image stays lean.

Self-contained: model + background paths resolve relative to this file
(LOCAL_MODELS_DIR first, repo src/models/saved_models fallback). The
TreeExplainer background is a small shipped sample (shap_background.csv,
100 rows) instead of the full 56MB training CSV, so it works inside a
container with no external data.

Usage in pipeline._reasoning_agent():
    if os.environ.get("SHAP_GROUNDING") == "1":
        from models.shap_runtime import top_shap_drivers
        drivers = top_shap_drivers(raw_session)
        if drivers:
            prompt += "\\nMathematical feature attributions (SHAP): " + drivers
"""

import os
import numpy as np
import pandas as pd
import joblib

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
LOCAL_MODELS_DIR = os.path.join(BASE_DIR, "models", "saved_models")
ROOT_MODELS_DIR = os.path.abspath(os.path.join(BASE_DIR, "src", "models", "saved_models"))
SAVED_MODELS_DIR = LOCAL_MODELS_DIR if os.path.exists(LOCAL_MODELS_DIR) else ROOT_MODELS_DIR

_model_a = None
_feature_names = None
_X_background = None
_explainer = None


def _ensure_loaded():
    global _model_a, _feature_names, _X_background, _explainer
    if _explainer is not None:
        return
    import shap
    from features.feature_builder import compute_features_vectorized

    _model_a = joblib.load(os.path.join(SAVED_MODELS_DIR, "model_a_abandonment.joblib"))
    _feature_names = joblib.load(os.path.join(SAVED_MODELS_DIR, "feature_names.joblib"))

    bg_csv = os.path.join(SAVED_MODELS_DIR, "shap_background.csv")
    if os.path.exists(bg_csv):
        df = pd.read_csv(bg_csv)
        X_bg = compute_features_vectorized(df)[_feature_names]
    else:
        train_csv = os.path.join("data", "processed", "realtime_cart_sessions_120s.csv")
        df = pd.read_csv(train_csv)
        X = compute_features_vectorized(df)[_feature_names]
        rng = np.random.RandomState(0)
        X_bg = X.iloc[rng.choice(len(X), size=100, replace=False)]

    _X_background = X_bg
    _explainer = shap.TreeExplainer(_model_a, _X_background,
                                    feature_perturbation="interventional")


def top_shap_drivers(raw_session: dict, top_k: int = 3) -> str | None:
    """Returns a compact SHAP grounding string for a raw session dict,
    or None on any failure (never breaks the pipeline)."""
    try:
        _ensure_loaded()
        import shap
        from features.feature_builder import compute_features_dict
        feat = compute_features_dict(raw_session)
        x_row = pd.DataFrame([feat])[_feature_names]
        sv = _explainer.shap_values(x_row, check_additivity=False)[0]

        parts = []
        for i in np.argsort(np.abs(sv))[::-1][:top_k]:
            sign = "+" if sv[i] > 0 else ""
            parts.append(f"{_feature_names[i]} ({sign}{sv[i]:.3f})")
        return "; ".join(parts)
    except Exception as e:  # graceful degradation
        print(f"SHAP grounding unavailable: {e}")
        return None


if __name__ == "__main__":
    sample = {"session_id_hash": "x", "session_duration_sec": 195,
              "total_product_actions": 6, "detail_views": 4,
              "remove_from_cart_count": 1, "unique_skus_viewed": 2,
              "search_count": 1, "search_click_count": 1,
              "avg_price_bucket": 8.0, "max_price_bucket": 9.0}
    print(top_shap_drivers(sample))
