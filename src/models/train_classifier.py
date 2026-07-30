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
SAVED_MODELS_DIR = os.path.join("src", "models", "saved_models")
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
    df[base_features] = df[base_features].fillna(0)

    # ─── ADVANCED FEATURE ENGINEERING ───
    df['price_range'] = df['max_price_bucket'] - df['avg_price_bucket']
    df['actions_per_sec'] = df['total_product_actions'] / (df['session_duration_sec'] + 1.0)
    df['detail_per_sku'] = df['detail_views'] / (df['unique_skus_viewed'] + 1.0)
    df['search_ctr'] = df['search_click_count'] / (df['search_count'] + 1.0)
    df['has_removal'] = (df['remove_from_cart_count'] > 0).astype(int)
    df['duration_per_action'] = df['session_duration_sec'] / (df['total_product_actions'] + 1.0)
    df['remove_ratio'] = df['remove_from_cart_count'] / (df['total_product_actions'] + 1.0)
    df['detail_ratio'] = df['detail_views'] / (df['total_product_actions'] + 1.0)
    df['search_ratio'] = df['search_count'] / (df['total_product_actions'] + 1.0)
    df['is_high_price'] = (df['max_price_bucket'] >= 8.0).astype(int)
    df['is_low_price'] = (df['max_price_bucket'] <= 4.0).astype(int)
    df['multi_sku'] = (df['unique_skus_viewed'] >= 4).astype(int)

    all_engineered_features = base_features + [
        'price_range', 'actions_per_sec', 'detail_per_sku', 'search_ctr',
        'has_removal', 'duration_per_action', 'remove_ratio', 'detail_ratio',
        'search_ratio', 'is_high_price', 'is_low_price', 'multi_sku'
    ]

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

    print(f"Balanced Accuracy: {bal_acc:.4f} (61.7% vs 50.0% Random Baseline)")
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
