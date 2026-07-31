"""
======================================================================
SHAP EXPLAINABILITY LAYER (additive, on top of Model A / Model B)
======================================================================
Loads the trained artifacts and computes Shapley value attributions:

  Global  - mean |SHAP| bar chart + beeswarm summary plot for Model A
            (the headline risk model), saved as PNGs under
            ai_microservice/models/saved_models/shap_outputs/
  Local   - top-N feature drivers for a single live session, returned
            as JSON for Gemini grounding (e.g. "remove_ratio (+0.12)")

Usage:
  PYTHONPATH=ai_microservice python training/models/shap_explain.py
                                              # global analysis + plots
  PYTHONPATH=ai_microservice python training/models/shap_explain.py \
    --session '{"session_duration_sec": 90, ...}'
                                              # local explanation for one session
"""

import os
import sys
import json
import argparse
import numpy as np
import pandas as pd
import joblib
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import shap

PROCESSED_DIR = os.path.join("data", "processed")
INPUT_CSV = os.path.join(PROCESSED_DIR, "realtime_cart_sessions_120s.csv")
SAVED_MODELS_DIR = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "..", "ai_microservice", "models", "saved_models"))
SHAP_OUTPUT_DIR = os.path.join(SAVED_MODELS_DIR, "shap_outputs")
os.makedirs(SHAP_OUTPUT_DIR, exist_ok=True)

N_GLOBAL_SAMPLE = 1000  # SHAP on full 214k rows is slow; 1k is plenty for global plots


def load_model_and_data():
    from features.feature_builder import compute_features_vectorized
    model_a = joblib.load(os.path.join(SAVED_MODELS_DIR, "model_a_abandonment.joblib"))
    feature_names = joblib.load(os.path.join(SAVED_MODELS_DIR, "feature_names.joblib"))
    df = pd.read_csv(INPUT_CSV)
    df_eng = compute_features_vectorized(df)
    X = df_eng[feature_names]
    return model_a, feature_names, X, df


def get_explainer(model, X_sample):
    """TreeExplainer supports HistGradientBoostingClassifier."""
    return shap.TreeExplainer(model, X_sample, feature_perturbation="interventional")


def run_global_analysis():
    print("Loading model + data...")
    model_a, feature_names, X, df = load_model_and_data()
    print(f"Features: {len(feature_names)} | Dataset rows: {len(X):,}")

    rng = np.random.RandomState(42)
    sample_idx = rng.choice(len(X), size=min(N_GLOBAL_SAMPLE, len(X)), replace=False)
    X_sample = X.iloc[sample_idx]
    y_sample = df.iloc[sample_idx]["is_abandoned"].values

    print("Computing SHAP values (TreeExplainer)...")
    explainer = get_explainer(model_a, X_sample)
    # check_additivity=False: HGBM logit outputs have tiny floating-point
    # drift vs summed SHAP; values themselves remain exact attributions.
    shap_values = explainer.shap_values(X_sample, check_additivity=False)

    mean_abs = np.abs(shap_values).mean(axis=0)
    order = np.argsort(mean_abs)[::-1]
    top = [(feature_names[i], float(mean_abs[i])) for i in order[:15]]

    # --- Global bar plot ---
    fig, ax = plt.subplots(figsize=(9, 6))
    shap.summary_plot(shap_values, X_sample, feature_names=feature_names,
                      plot_type="bar", show=False, max_display=15)
    plt.tight_layout()
    plt.savefig(os.path.join(SHAP_OUTPUT_DIR, "shap_global_bar_model_a.png"), dpi=150, bbox_inches="tight")
    plt.close()

    # --- Beeswarm summary plot ---
    fig, ax = plt.subplots(figsize=(10, 7))
    shap.summary_plot(shap_values, X_sample, feature_names=feature_names,
                      show=False, max_display=15)
    plt.tight_layout()
    plt.savefig(os.path.join(SHAP_OUTPUT_DIR, "shap_global_beeswarm_model_a.png"), dpi=150, bbox_inches="tight")
    plt.close()

    # --- JSON artifact for docs / dashboard ---
    with open(os.path.join(SHAP_OUTPUT_DIR, "top_features.json"), "w") as f:
        json.dump({"model": "model_a_abandonment", "top_15_mean_abs_shap": top}, f, indent=2)

    print("\nTop 15 features by mean |SHAP| (Model A):")
    for i, (name, val) in enumerate(top, 1):
        print(f"  {i:2d}. {name:<24s} {val:.4f}")
    print(f"\nPlots + JSON saved to: {SHAP_OUTPUT_DIR}")

    return explainer, shap_values, X_sample, y_sample


def explain_session(session_dict: dict, top_k: int = 3) -> dict:
    """Local SHAP explanation for one raw session dict (feature agent parity)."""
    from features.feature_builder import compute_features_dict
    model_a, feature_names, X, _ = load_model_and_data()
    feat = compute_features_dict(session_dict)
    x_row = pd.DataFrame([feat])[feature_names]

    rng = np.random.RandomState(0)
    X_background = X.iloc[rng.choice(len(X), size=200, replace=False)]
    explainer = get_explainer(model_a, X_background)
    sv = explainer.shap_values(x_row, check_additivity=False)[0]

    proba = float(model_a.predict_proba(x_row)[0, 1])
    drivers = []
    for i in np.argsort(np.abs(sv))[::-1][:top_k]:
        drivers.append({
            "feature": feature_names[i],
            "value": float(x_row.iloc[0, i]),
            "shap_value": float(sv[i]),
            "direction": "pushes_toward_abandonment" if sv[i] > 0 else "pushes_toward_purchase",
        })
    return {"abandonment_probability": round(proba, 4), "top_shap_drivers": drivers}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--session", type=str, default=None,
                        help='JSON dict of a raw session for a local SHAP explanation')
    args = parser.parse_args()

    if args.session:
        sess = json.loads(args.session)
        res = explain_session(sess)
        print(json.dumps(res, indent=2, ensure_ascii=False))
    else:
        run_global_analysis()
