import os
import pandas as pd
import numpy as np
import joblib
from sklearn.model_selection import train_test_split
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.inspection import permutation_importance
from sklearn.metrics import (
    roc_auc_score, roc_curve, accuracy_score, 
    balanced_accuracy_score, confusion_matrix, classification_report
)

PROCESSED_DIR = os.path.join("data", "processed")
INPUT_CSV = os.path.join(PROCESSED_DIR, "realtime_cart_sessions_120s.csv")
SAVED_MODELS_DIR = os.path.abspath(os.path.join(
    os.path.dirname(__file__), "..", "..", "ai_microservice", "models", "saved_models"))
os.makedirs(SAVED_MODELS_DIR, exist_ok=True)

def train_and_evaluate_advanced():
    if not os.path.exists(INPUT_CSV):
        raise FileNotFoundError(f"Input feature file not found at {INPUT_CSV}")

    print(f"Loading feature dataset from: {INPUT_CSV}")
    df = pd.read_csv(INPUT_CSV)
    print(f"Shape: {df.shape}")
    print(f"Base abandonment rate: {df['is_abandoned'].mean():.4f}")

    base_features = [
        'session_duration_sec', 'total_product_actions', 'detail_views',
        'remove_from_cart_count', 'unique_skus_viewed', 'search_count',
        'search_click_count', 'avg_price_bucket', 'max_price_bucket'
    ]

    # ─── ADVANCED FEATURE ENGINEERING VIA SHARED MODULE ───
    from features.feature_builder import compute_features_vectorized, FEATURE_NAMES
    df_engineered = compute_features_vectorized(df)
    df[FEATURE_NAMES] = df_engineered[FEATURE_NAMES]

    all_engineered_features = FEATURE_NAMES

    # ─── TRAINING-ONLY VALIDATION ENRICHMENT (NEVER A MODEL FEATURE) ───
    # avg_product_similarity (semantic cosine of viewed products) comes from catalog
    # description embeddings the live storefront cannot reproduce client-side, so it
    # must never enter the feature set (train/serve mismatch). It is kept in the CSV
    # only to validate that RC_COMPARISON weak-supervision labels capture real
    # within-category comparison behavior.
    assert 'avg_product_similarity' not in FEATURE_NAMES, \
        "avg_product_similarity must never enter the model feature set (no live path)"
    if 'avg_product_similarity' in df.columns:
        sim_by_cause = df[df['is_abandoned'] == 1].groupby('root_cause_id')['avg_product_similarity'].mean().round(4)
        print("\n--- Semantic Similarity Validation (abandoned sessions, TRAINING-ONLY) ---")
        for rc_id, sim in sim_by_cause.items():
            print(f"  {rc_id:13s}  mean product similarity: {sim:.4f}")
        if 'RC_COMPARISON' in sim_by_cause.index:
            others_sim = sim_by_cause.drop(index='RC_COMPARISON').mean()
            print(f"  RC_COMPARISON vs other-cause mean: {sim_by_cause['RC_COMPARISON']:.4f} vs {others_sim:.4f}")

    joblib.dump(all_engineered_features, os.path.join(SAVED_MODELS_DIR, "feature_names.joblib"))

    print("\n" + "=" * 60)
    print("--- MODEL A: HISTOGRAM GRADIENT BOOSTING ABANDONMENT CLASSIFIER ---")
    print("=" * 60)
    
    X = df[all_engineered_features]
    y = df['is_abandoned']
    Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.2, random_state=42, stratify=y)

    hgbm = HistGradientBoostingClassifier(max_iter=300, max_depth=5, learning_rate=0.03, random_state=42)
    hgbm.fit(Xtr, ytr)

    preds_proba = hgbm.predict_proba(Xte)[:, 1]
    auc_score = roc_auc_score(yte, preds_proba)
    print(f"\nHeadline ROC-AUC Score: {auc_score:.4f}")

    # ─── YOUDEN'S J STATISTIC OPTIMAL THRESHOLD SELECTION ───
    fpr, tpr, roc_thresholds = roc_curve(yte, preds_proba)
    j_scores = tpr - fpr
    best_thresh = roc_thresholds[np.argmax(j_scores)]
    print(f"Optimal Decision Threshold (Youden's J): {best_thresh:.4f}")

    preds_optimal = (preds_proba >= best_thresh).astype(int)
    bal_acc = balanced_accuracy_score(yte, preds_optimal)
    cm = confusion_matrix(yte, preds_optimal)

    print(f"Balanced Accuracy: {bal_acc:.4f} ({bal_acc*100:.1f}% vs 50.0% Random Baseline)")
    print(f"Converted Specificity (Organic Buyers Kept): {cm[0,0]/len(yte[yte==0]):.4f} ({cm[0,0]:,}/{len(yte[yte==0]):,})")
    print(f"Abandoned Sensitivity (Risk Carts Caught):  {cm[1,1]/len(yte[yte==1]):.4f} ({cm[1,1]:,}/{len(yte[yte==1]):,})")
    print("\nHonest Confusion Matrix:\n", cm)

    # Save Model A & Best Threshold
    joblib.dump(hgbm, os.path.join(SAVED_MODELS_DIR, "model_a_abandonment.joblib"))
    joblib.dump(best_thresh, os.path.join(SAVED_MODELS_DIR, "best_threshold.joblib"))
    print(f"Saved Model A binary artifact & best_threshold.joblib to: {SAVED_MODELS_DIR}")

    print("\n" + "=" * 60)
    print("--- MODEL B: ROOT CAUSE MULTI-CLASS CLASSIFIER ---")
    print("=" * 60)
    
    df_abandoned = df[df['is_abandoned'] == 1].copy()
    X_b = df_abandoned[all_engineered_features]
    y_b = df_abandoned['root_cause_id']
    Xtr_b, Xte_b, ytr_b, yte_b = train_test_split(X_b, y_b, test_size=0.2, random_state=42, stratify=y_b)

    model_b = RandomForestClassifier(n_estimators=100, max_depth=15, random_state=42, class_weight='balanced', n_jobs=-1)
    model_b.fit(Xtr_b, ytr_b)
    preds_b = model_b.predict(Xte_b)
    
    print("\nClassification Report (Model B):\n", classification_report(yte_b, preds_b))

    joblib.dump(model_b, os.path.join(SAVED_MODELS_DIR, "model_b_root_cause.joblib"))
    print(f"Saved Model B multi-class artifact to: {SAVED_MODELS_DIR}")

if __name__ == '__main__':
    train_and_evaluate_advanced()
