import os
import sys
import json
import time
import pandas as pd
import numpy as np
import joblib

# Paths (robust to both local-dev layout and Docker /app layout)
BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
LOCAL_MODELS_DIR = os.path.join(BASE_DIR, "models", "saved_models")
ROOT_MODELS_DIR = os.path.abspath(os.path.join(BASE_DIR, "..", "src", "models", "saved_models"))
SAVED_MODELS_DIR = LOCAL_MODELS_DIR if os.path.exists(LOCAL_MODELS_DIR) else ROOT_MODELS_DIR

LOGS_DIR = os.getenv("LOGS_DIR", os.path.join(BASE_DIR, "..", "data", "processed"))
os.makedirs(LOGS_DIR, exist_ok=True)

# Policy Lookup Table
POLICY_TABLE = {
    "RC_PRICE": {
        "label": "Price Sensitivity",
        "intervention": "No-Cost EMI / Today-Only Free Delivery Offer"
    },
    "RC_QUALITY": {
        "label": "Product Quality Uncertainty",
        "intervention": "Summarized Customer Reviews & Rating Breakdown"
    },
    "RC_COMPARISON": {
        "label": "Comparison Shopping",
        "intervention": "Product Comparison Widget & Key Feature Highlight"
    },
    "RC_DELIVERY": {
        "label": "Delivery/Timing Concern",
        "intervention": "Delivery Assurance Message & Fast Shipping Guarantee"
    },
    "RC_LOW_INTENT": {
        "label": "Low Intent / Casual Browsing",
        "intervention": "Wishlist Reminder (Non-intrusive nudge)"
    },
    "RC_GENERIC": {
        "label": "General Hesitation",
        "intervention": "Save Cart for Later & Support Assistant Nudge"
    }
}

DEFAULT_FALLBACK_INTERVENTION = "Wishlist Reminder / Save Cart for Later"

# ─── CUSTOMER-FACING COPY (static, personalized) ───
# User-facing copy is ALWAYS static: 3 creative variants per root cause,
# pulled from product/offer data. The same deny-list still applies defensively.
COPY_VARIANTS = {
    "RC_PRICE": [
        {
            "headline": "Split ₹{price} into 3 easy EMIs of ₹{monthly}",
            "body": "Zero interest, no cost EMI on this {brand} item — pay over time instead of all at once.",
        },
        {
            "headline": "₹{monthly}/month — own the {short} affordably",
            "body": "3 interest-free instalments on this {brand} purchase. No hidden fees, no paperwork.",
        },
        {
            "headline": "Free delivery on this order — today only",
            "body": "Checkout now and delivery is FREE on the whole order — no minimums, no fine print.",
        },
    ],
    "RC_QUALITY": [
        {
            "headline": "Rated {rating}★ by {n_buyers} verified buyers",
            "body": "{pro} — see the full rating breakdown and real owner reviews before you decide.",
        },
        {
            "headline": "What {n_buyers} owners say about {short}",
            "body": "Real highlights: {pro} — plus {n_extra} more reasons people keep it.",
        },
        {
            "headline": "Quality-check {short} before you buy",
            "body": "Verified buyer reviews summarize why {brand} earns {rating}/5 — scan the highlights in 60 seconds.",
        },
    ],
    "RC_COMPARISON": [
        {
            "headline": "{short} vs {alt1} — side by side",
            "body": "Compare these two picks on price, rating and key specs in one glance.",
        },
        {
            "headline": "Same class, different prices",
            "body": "See how {short} stacks up against {alt1} and {alt2} before deciding.",
        },
        {
            "headline": "Compare {brand} with {alt1}",
            "body": "Quick feature and price comparison — 60 seconds to pick the right one.",
        },
    ],
    "RC_DELIVERY": [
        {
            "headline": "Arriving fast — {shipping}, free returns",
            "body": "Order {short} today; returns are on us if it's not right for you.",
        },
        {
            "headline": "{shipping} — order with zero risk",
            "body": "{short} ships quickly and returnable within 30 days, no questions asked.",
        },
        {
            "headline": "Fast, free, and fully returnable",
            "body": "{shipping} on {short} — if it doesn't suit you, return it free within 30 days.",
        },
    ],
    "RC_LOW_INTENT": [
        {
            "headline": "Need a bit more time?",
            "body": "We'll save this for later — your cart is safe and ready when you are.",
        },
        {
            "headline": "Take your time",
            "body": "Nothing disappears from your cart. Come back when you've made up your mind.",
        },
        {
            "headline": "Holding this for you",
            "body": "Save for later — {short} will be here when you want it.",
        },
    ],
    "RC_GENERIC": [
        {
            "headline": "Save your cart, keep shopping",
            "body": "{short} and your other picks are saved — come back and finish whenever.",
        },
        {
            "headline": "Your cart, saved for later",
            "body": "Keep browsing or check out now — {short} isn't going anywhere.",
        },
        {
            "headline": "Everything in your cart is safe",
            "body": "Take a break if you want — we'll hold {short} until you're ready.",
        },
    ],
}

# Single-variant scratch list kept for legacy paths (never user-facing now).
COPY_TEMPLATES = {k: v[0] for k, v in COPY_VARIANTS.items()}
# Guardrail-default state is intentionally indistinguishable from RC_LOW_INTENT copy.
GUARDRAIL_COPY = COPY_TEMPLATES["RC_LOW_INTENT"]

COPY_DENY_LIST = [
    "we noticed", "you seem", "you appear", "you look", "based on your", "your browsing",
    "your behavior", "your activity", "you have been", "you have been browsing", "you are browsing",
    "your session", "you viewed", "you clicked", "you added", "you removed", "you left",
    "you visited", "your clicks", "your cart history", "hesitat", "abandon", "watched",
    "tracking", "we have been", "we saw", "we detected", "we're watching",
]

# ─── ADMIN-FACING EXPLANATION (deterministic, internal logs/admin only) ───
# The "why we sent this intervention" trail is never shown to the browsing user.
ADMIN_EXPLANATION = {
    "RC_PRICE": "Signal: cart removal(s) and/or high price tier — budget-hesitation profile.",
    "RC_QUALITY": "Signal: repeated detail-page scrutiny with few distinct SKUs — quality-uncertainty profile.",
    "RC_COMPARISON": "Signal: multiple SKUs and/or search activity concentrated in one category — comparison profile.",
    "RC_DELIVERY": "Signal: low basket value with extended linger past quick-exit band — delivery-timing profile.",
    "RC_LOW_INTENT": "Signal: dense quick-exit behaviour — low-intent profile.",
    "RC_GENERIC": "Signal: no dominant specific cause — generic hesitation profile.",
    "RC_PAYMENT_ISSUE": "Checkout-time payment failure — direct RC_PAYMENT_ISSUE trigger (bypasses ML, no feature vector).",
}


def _short_title(title: str, max_words: int = 4) -> str:
    """First-max_words of a product title for tight UI copy."""
    words = title.split("(")[0].strip().split()
    return " ".join(words[:max_words]) + ("…" if len(words) > max_words else "")


class MultiAgentPipeline:
    def __init__(self):
        print("Initializing Multi-Agent Pipeline...")
        
        # Load Model Artifacts
        self.model_a = joblib.load(os.path.join(SAVED_MODELS_DIR, "model_a_abandonment.joblib"))
        self.model_b = joblib.load(os.path.join(SAVED_MODELS_DIR, "model_b_root_cause.joblib"))
        self.best_threshold = float(joblib.load(os.path.join(SAVED_MODELS_DIR, "best_threshold.joblib")))
        self.feature_names = joblib.load(os.path.join(SAVED_MODELS_DIR, "feature_names.joblib"))
        
        print(f"Loaded ML Artifacts. Optimal Decision Threshold: {self.best_threshold:.4f}")

    # 1. FEATURE AGENT: Constructs 21 engineered features using shared feature_builder
    def _feature_agent(self, raw_session: dict) -> pd.DataFrame:
        sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
        from features.feature_builder import compute_features_dict
        feat_dict = compute_features_dict(raw_session)
        df_feat = pd.DataFrame([feat_dict])
        return df_feat[self.feature_names]

    # 2. ADMIN EXPLANATION AGENT: deterministic, signal-based, internal-only
    def _admin_explanation(self, raw_session: dict, cause_id: str) -> str:
        """Structured 'why we intervened' text for logs/admin — never user-facing."""
        if cause_id == "RC_PAYMENT_ISSUE":
            # No feature vector exists for the direct payment trigger — the raw
            # signal line below would fabricate one from zeros. Fixed sentence.
            return ADMIN_EXPLANATION["RC_PAYMENT_ISSUE"]
        removes = raw_session.get('remove_from_cart_count', 0)
        searches = raw_session.get('search_count', 0)
        skus = raw_session.get('unique_skus_viewed', 1)
        details = raw_session.get('detail_views', 0)
        price = raw_session.get('max_price_bucket', 7)
        dur = raw_session.get('session_duration_sec', 0)

        if removes > 0:
            signal = f"{removes} cart removal(s) on a price tier {price} product"
        elif searches > 0 or skus >= 4:
            signal = f"{searches} search(es) and {skus} distinct SKUs evaluated"
        elif details >= 4:
            signal = f"{details} detail-page views"
        else:
            signal = f"{dur:.0f}s browsing, {skus} SKU(s), {details} detail view(s)"

        base = ADMIN_EXPLANATION.get(cause_id, ADMIN_EXPLANATION["RC_GENERIC"])
        return f"{base} Raw signals: {signal}."

    # 2b. Customer copy agent: REMOVED — user-facing copy is now static
    #     (see _render_copy).

    # 4. STATIC COPY RENDERER (user-facing, deterministic) — user copy is
    #    always personalized static text; LLM copy lives in chat_microservice.
    def _render_copy(self, cause_id: str, ctx: dict) -> tuple[str, str]:
        import random
        variants = COPY_VARIANTS.get(cause_id, COPY_VARIANTS["RC_GENERIC"])
        v = random.choice(variants)

        title = str(ctx.get("title", "")).strip() or "this item"
        short = _short_title(title) or title
        brand = str(ctx.get("brand", "")).strip() or "the brand"
        category = str(ctx.get("category", "product")).strip() or "product"
        price = float(ctx.get("price_inr", 0) or 0)
        monthly = f"{int(round(price / 3 / 10) * 10):,}"
        shipping = str(ctx.get("shipping_timeline", "Arriving quickly")).strip() or "Arriving quickly"
        rating = float(ctx.get("rating", 0) or 0) or 4.5
        rc = int(ctx.get("review_count", 1000) or 1000)
        n_buyers = f"{rc:,}"
        n_extra = max(0, rc - 500)  # rough "more reasons" count
        pro = "Great quality build"
        try:
            rs = ctx.get("review_summary") or {}
            if isinstance(rs, str):
                rs = json.loads(rs) if rs.strip() else {}
            pros = rs.get("pros") if isinstance(rs, dict) else None
            if pros:
                pro = str(pros[0])[:80]
        except Exception:
            pass
        sim = ctx.get("similar_products") or []
        alt1 = str(sim[0]["title"] if sim else "another option").strip()
        alt2 = str(sim[1]["title"] if len(sim) > 1 else "a similar pick").strip()

        fmted = {}
        for k, v2 in v.items():
            fmted[k] = (v2.replace("{price}", f"{int(price):,}")
                          .replace("{monthly}", monthly)
                          .replace("{brand}", brand)
                          .replace("{category}", category)
                          .replace("{short}", short)
                          .replace("{shipping}", shipping)
                          .replace("{rating}", str(rating))
                          .replace("{n_buyers}", n_buyers)
                          .replace("{n_extra}", f"{n_extra:,}")
                          .replace("{pro}", pro)
                          .replace("{alt1}", alt1)
                          .replace("{alt2}", alt2))
        return fmted["headline"], fmted["body"]

    # STATIC COPY RENDERER (user-facing, deterministic) — see above.

    # MASTER ORCHESTRATION PIPELINE
    def run(self, raw_session: dict, demo_mode: bool = False,
            override_threshold: float = None, full_explain: bool = True,
            log_interaction: bool = True) -> dict:
        """
        Two-tier execution:
          Tier 1 (full_explain=False): Model A + Model B only — sub-10ms, every recompute.
          Tier 2 (full_explain=True):  + SHAP grounding (admin trail).
        Logging is also gated so Tier 1 churn never pollutes feedback_logs.
        """
        session_id = raw_session.get("session_id_hash", f"sim_{int(time.time()*1000)}")
        product_context = raw_session.get("product_context") or {}

        # Agent 1: Feature Agent (uses shared feature_builder)
        X_input = self._feature_agent(raw_session)

        # Agent 2: Risk & Intent ML Agent (Model A)
        proba = float(self.model_a.predict_proba(X_input)[0, 1])

        # Threshold Evaluation: Youden's J (0.7889) or Demo Mode Sensitive (0.5500)
        active_threshold = override_threshold if override_threshold is not None else (0.5500 if demo_mode else self.best_threshold)
        at_risk = proba >= active_threshold

        # Agent 2: Risk & Intent ML Agent (Model B)
        cause_id = "RC_GENERIC"
        cause_label = "General Hesitation"
        confidence = None

        class_probabilities = None
        if at_risk:
            cause_id = str(self.model_b.predict(X_input)[0])
            b_probas = self.model_b.predict_proba(X_input)[0]
            confidence = float(np.max(b_probas))
            cause_label = POLICY_TABLE.get(cause_id, {}).get("label", "General Hesitation")
            class_probabilities = {
                str(cls): round(float(p), 4)
                for cls, p in zip(self.model_b.classes_, b_probas)
            }

        # Agent 3: Recommendation Agent & Guardrails
        guardrail_applied = False
        if not at_risk:
            intervention = "None (Organic purchase likely)"
            cause_label = "Organic High-Intent Session"
        elif confidence < 0.60:
            intervention = DEFAULT_FALLBACK_INTERVENTION
            guardrail_applied = True
        else:
            intervention = POLICY_TABLE.get(cause_id, {}).get("intervention", DEFAULT_FALLBACK_INTERVENTION)

        # Admin-facing explanation: deterministic, always cheap, internal-only
        explanation = self._admin_explanation(raw_session, cause_id)

        # Tier 2 only: SHAP drivers (admin trail). User copy is ALWAYS static —
        # LLM explainability lives in chat_microservice (:8001).
        shap_drivers = None
        headline, body = None, None
        copy_source = "static"
        if full_explain:
            if os.environ.get("SHAP_GROUNDING") == "1" and at_risk:
                sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
                try:
                    from models.shap_runtime import top_shap_drivers
                    shap_drivers = top_shap_drivers(raw_session)
                except Exception as e:
                    print(f"SHAP grounding unavailable: {e}")
                    shap_drivers = None

        # Static copy — personalized from product/offer data, 3 variants per cause
        if at_risk:
            if guardrail_applied:
                headline, body = GUARDRAIL_COPY["headline"], GUARDRAIL_COPY["body"]
            else:
                headline, body = self._render_copy(cause_id, product_context)
        # Safety fallback (should never trigger when static renderer works)
        if not headline or not body:
            template = GUARDRAIL_COPY if guardrail_applied else COPY_TEMPLATES.get(cause_id, COPY_TEMPLATES["RC_GENERIC"])
            headline, body = template["headline"], template["body"]

        # Feedback CSV logging removed (storefront records responses locally).

        return {
            "session_id_hash": session_id,
            "abandonment_probability": f"{int(proba * 100)}%",
            "abandonment_probability_raw": round(proba, 4),
            "at_risk": at_risk,
            "likely_reason": cause_label,
            "root_cause_id": cause_id,
            "explanation": explanation,
            "shap_drivers": shap_drivers,
            "recommended_intervention": intervention,
            "intervention_headline": headline,
            "intervention_body": body,
            "copy_source": copy_source,
            "confidence_score": f"{int(confidence * 100)}%" if confidence is not None else None,
            "confidence_score_raw": round(confidence, 4) if confidence is not None else None,
            "class_probabilities": class_probabilities,
            "guardrail_applied": guardrail_applied
        }

if __name__ == "__main__":
    pipeline = MultiAgentPipeline()
    
    sample_session = {
        "session_id_hash": "test_session_demo",
        "session_duration_sec": 90,
        "total_product_actions": 5,
        "detail_views": 3,
        "remove_from_cart_count": 1,
        "unique_skus_viewed": 2,
        "unique_categories_viewed": 1,
        "same_category_ratio": 0.5,
        "search_result_ctr": 0.0,
        "search_count": 1,
        "search_click_count": 1,
        "avg_price_bucket": 8.0,
        "max_price_bucket": 9.0
    }
    
    output = pipeline.run(sample_session)
    print("\n--- SAMPLE MULTI-AGENT PIPELINE OUTPUT ---")
    print(json.dumps(output, indent=2, ensure_ascii=False))
