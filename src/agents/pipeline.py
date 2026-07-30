import os
import json
import time
import requests
import pandas as pd
import numpy as np
import joblib

# Endpoint for Local Gemini Web Server Native Stateless API
LOCAL_GEMINI_URL = os.getenv("LOCAL_GEMINI_URL", "http://127.0.0.1:8081/v1beta/models/gemini-3.6-flash:generateContent")
DEFAULT_MODEL = "gemini-3.6-flash"

# Paths
SAVED_MODELS_DIR = os.path.join("src", "models", "saved_models")
LOGS_DIR = os.path.join("data", "processed")
FEEDBACK_LOG_CSV = os.path.join(LOGS_DIR, "feedback_logs.csv")
os.makedirs(LOGS_DIR, exist_ok=True)

# Policy Lookup Table
POLICY_TABLE = {
    "RC_PRICE": {
        "label": "Price Sensitivity",
        "intervention": "Price-Drop Notification & EMI Suggestion"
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
        "intervention": "Free Delivery Reassurance Message & Fast Shipping Guarantee"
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

class MultiAgentPipeline:
    def __init__(self, gemini_server_url=LOCAL_GEMINI_URL):
        print("Initializing Multi-Agent Pipeline...")
        self.gemini_url = gemini_server_url
        
        # Load Model Artifacts
        self.model_a = joblib.load(os.path.join(SAVED_MODELS_DIR, "model_a_abandonment.joblib"))
        self.model_b = joblib.load(os.path.join(SAVED_MODELS_DIR, "model_b_root_cause.joblib"))
        self.best_threshold = float(joblib.load(os.path.join(SAVED_MODELS_DIR, "best_threshold.joblib")))
        self.feature_names = joblib.load(os.path.join(SAVED_MODELS_DIR, "feature_names.joblib"))
        
        print(f"Loaded ML Artifacts. Optimal Decision Threshold: {self.best_threshold:.4f}")
        
        # Verify Local Gemini Web Server Connectivity
        self.use_llm = self._check_gemini_server()

    def _check_gemini_server(self) -> bool:
        """Verifies if local gemini_web_server is up and responding."""
        try:
            health_url = "http://127.0.0.1:8081/"
            res = requests.get(health_url, timeout=2.0)
            if res.status_code == 200:
                print(f"Connected to local Gemini Web Server at {self.gemini_url}")
                return True
        except Exception:
            pass
        print(f"Local Gemini Web Server not responding at {self.gemini_url} — running in template fallback mode.")
        return False

    def _call_gemini_stateless(self, prompt: str) -> str | None:
        """
        Sends a native Google Gemini stateless generateContent request to local gemini_web_server.
        No chat thread or conversation history is created.
        """
        if not self.use_llm:
            return None

        payload = {
            "contents": [
                {"parts": [{"text": prompt}]}
            ]
        }

        try:
            resp = requests.post(self.gemini_url, json=payload, timeout=10.0)
            if resp.status_code == 200:
                data = resp.json()
                return data["candidates"][0]["content"]["parts"][0]["text"].strip()
            else:
                print(f"Gemini generateContent error {resp.status_code}: {resp.text}")
        except Exception as e:
            print(f"Stateless Gemini call failed: {e}")
        return None

    # 1. FEATURE AGENT: Constructs 21 engineered features in real-time
    def _feature_agent(self, raw_session: dict) -> pd.DataFrame:
        s_dur = float(raw_session.get('session_duration_sec', 0.0))
        t_act = float(raw_session.get('total_product_actions', 0.0))
        d_view = float(raw_session.get('detail_views', 0.0))
        r_cart = float(raw_session.get('remove_from_cart_count', 0.0))
        u_skus = float(raw_session.get('unique_skus_viewed', 1.0))
        s_cnt = float(raw_session.get('search_count', 0.0))
        s_clk = float(raw_session.get('search_click_count', 0.0))
        a_price = float(raw_session.get('avg_price_bucket', 7.0))
        m_price = float(raw_session.get('max_price_bucket', 7.0))

        feat = {
            'session_duration_sec': s_dur,
            'total_product_actions': t_act,
            'detail_views': d_view,
            'remove_from_cart_count': r_cart,
            'unique_skus_viewed': u_skus,
            'search_count': s_cnt,
            'search_click_count': s_clk,
            'avg_price_bucket': a_price,
            'max_price_bucket': m_price,
            'price_range': m_price - a_price,
            'actions_per_sec': t_act / (s_dur + 1.0),
            'detail_per_sku': d_view / (u_skus + 1.0),
            'search_ctr': s_clk / (s_cnt + 1.0),
            'has_removal': 1 if r_cart > 0 else 0,
            'duration_per_action': s_dur / (t_act + 1.0),
            'remove_ratio': r_cart / (t_act + 1.0),
            'detail_ratio': d_view / (t_act + 1.0),
            'search_ratio': s_cnt / (t_act + 1.0),
            'is_high_price': 1 if m_price >= 8.0 else 0,
            'is_low_price': 1 if m_price <= 4.0 else 0,
            'multi_sku': 1 if u_skus >= 4 else 0
        }
        
        df_feat = pd.DataFrame([feat])
        return df_feat[self.feature_names]

    # 2. REASONING AGENT: Uses Gemini native generateContent for stateless justification
    def _reasoning_agent(self, raw_session: dict, proba: float, cause_label: str, confidence: float) -> str:
        prompt = f"""
You are an AI Shopping Assistant for Flipkart. Explain in 1 clear, natural sentence why this customer is hesitating.
Evidence Signals:
- Session Duration: {raw_session.get('session_duration_sec', 0)}s
- Detail Page Views: {raw_session.get('detail_views', 0)}
- Distinct SKUs Viewed: {raw_session.get('unique_skus_viewed', 1)}
- Cart Removals: {raw_session.get('remove_from_cart_count', 0)}
- Searches Performed: {raw_session.get('search_count', 0)}
- Max Price Tier: {raw_session.get('max_price_bucket', 7)} / 10

Predicted Abandonment Risk: {int(proba * 100)}%
Inferred Root Cause: {cause_label}

Output ONLY 1 concise sentence connecting the evidence to the root cause. Do NOT include markdown formatting or quotes.
Example Output: User viewed similar products 8 times and performed 2 searches before hesitating over price.
        """.strip()

        llm_output = self._call_gemini_stateless(prompt)
        if llm_output:
            return llm_output

        # Template fallback explanation
        removes = raw_session.get('remove_from_cart_count', 0)
        searches = raw_session.get('search_count', 0)
        skus = raw_session.get('unique_skus_viewed', 1)
        price = raw_session.get('max_price_bucket', 7)
        
        if removes > 0:
            return f"User performed {removes} cart removal(s) on a price tier {price} product, indicating active budget hesitation."
        elif searches > 0 or skus >= 4:
            return f"User performed {searches} search(es) and evaluated {skus} distinct SKUs, indicating active comparison shopping."
        elif raw_session.get('detail_views', 0) >= 4:
            return f"User inspected product pages {raw_session.get('detail_views')} times without buying, signaling quality uncertainty."
        else:
            return f"User browsed for {int(raw_session.get('session_duration_sec', 0))} seconds before dropping session activity."

    # 3. MULTILINGUAL AGENT: Translates intervention into target language (Bonus Feature)
    def _multilingual_agent(self, text: str, target_lang: str = "hi") -> str:
        prompt = f"""
Translate the following e-commerce offer/intervention message into natural, user-friendly {target_lang} (Hindi).
Return ONLY the translated sentence with no extra text or quotes.

English: "{text}"
        """.strip()

        llm_translation = self._call_gemini_stateless(prompt)
        if llm_translation:
            return llm_translation

        # Fallback Hindi Translations
        translations = {
            "Price-Drop Notification & EMI Suggestion": "मूल्य में गिरावट की अधिसूचना और आसान ईएमआई का सुझाव।",
            "Summarized Customer Reviews & Rating Breakdown": "ग्राहक समीक्षाओं का सारांश और रेटिंग विवरण।",
            "Product Comparison Widget & Key Feature Highlight": "उत्पाद तुलना विगेट्स और प्रमुख विशेषताओं का विवरण।",
            "Free Delivery Reassurance Message & Fast Shipping Guarantee": "मुफ्त डिलीवरी का आश्वासन और तेज शिपिंग की गारंटी।",
            "Wishlist Reminder (Non-intrusive nudge)": "विशलिस्ट रिमाइंडर (अपनी पसंदीदा वस्तु सहेजें)।",
            "Save Cart for Later & Support Assistant Nudge": "बाद के लिए कार्ट सहेजें और सहायता सहायक से बात करें।"
        }
        return translations.get(text, text)

    # 4. FEEDBACK LOGGER: Appends interaction for continuous improvement
    def _log_interaction(self, session_id: str, proba: float, cause_id: str, intervention: str, guardrail: bool):
        log_entry = {
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "session_id_hash": session_id,
            "abandonment_probability": round(proba, 4),
            "root_cause_id": cause_id,
            "recommended_intervention": intervention,
            "guardrail_applied": guardrail,
            "user_response": "pending"
        }
        df_log = pd.DataFrame([log_entry])
        hdr = not os.path.exists(FEEDBACK_LOG_CSV)
        df_log.to_csv(FEEDBACK_LOG_CSV, mode='a', index=False, header=hdr)

    # MASTER ORCHESTRATION PIPELINE
    def run(self, raw_session: dict, translate_hi: bool = True) -> dict:
        session_id = raw_session.get("session_id_hash", f"sim_{int(time.time()*1000)}")
        
        # Agent 1: Feature Agent
        X_input = self._feature_agent(raw_session)
        
        # Agent 2: Risk & Intent ML Agent (Model A)
        proba = float(self.model_a.predict_proba(X_input)[0, 1])
        at_risk = proba >= self.best_threshold
        
        # Agent 2: Risk & Intent ML Agent (Model B)
        cause_id = "RC_GENERIC"
        cause_label = "General Hesitation"
        confidence = 0.50
        
        if at_risk:
            cause_id = str(self.model_b.predict(X_input)[0])
            b_probas = self.model_b.predict_proba(X_input)[0]
            confidence = float(np.max(b_probas))
            cause_label = POLICY_TABLE.get(cause_id, {}).get("label", "General Hesitation")
            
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
            
        # Agent 4: Reasoning Agent (Gemini Native generateContent Stateless Call)
        explanation = self._reasoning_agent(raw_session, proba, cause_label, confidence)
        
        # Agent 5: Multilingual Agent (Hindi Translation Bonus)
        intervention_hi = self._multilingual_agent(intervention, target_lang="hi") if translate_hi and at_risk else ""

        # Step 6: Feedback Logger
        self._log_interaction(session_id, proba, cause_id, intervention, guardrail_applied)

        return {
            "session_id_hash": session_id,
            "abandonment_probability": f"{int(proba * 100)}%",
            "abandonment_probability_raw": round(proba, 4),
            "at_risk": at_risk,
            "likely_reason": cause_label,
            "root_cause_id": cause_id,
            "explanation": explanation,
            "recommended_intervention": intervention,
            "recommended_intervention_hi": intervention_hi,
            "confidence_score": f"{int(confidence * 100)}%",
            "confidence_score_raw": round(confidence, 4),
            "guardrail_applied": guardrail_applied
        }

if __name__ == "__main__":
    pipeline = MultiAgentPipeline()
    
    sample_session = {
        "session_id_hash": "test_session_demo",
        "session_duration_sec": 140,
        "total_product_actions": 5,
        "detail_views": 3,
        "remove_from_cart_count": 1,
        "unique_skus_viewed": 2,
        "search_count": 1,
        "search_click_count": 1,
        "avg_price_bucket": 8.0,
        "max_price_bucket": 9.0
    }
    
    output = pipeline.run(sample_session)
    print("\n--- SAMPLE MULTI-AGENT PIPELINE OUTPUT ---")
    print(json.dumps(output, indent=2, ensure_ascii=False))
