"""
Prompt builders for the two LLM features (moved verbatim from
ai_microservice/agents/pipeline.py):

  * chat_answer        - storefront assistant drawer (grounded, cited)
  * explain_for_admin  - analyst narrative for the admin panel

The narrative grounding (risk, confidence, SHAP, features) comes from the
SESSION dict the storefront passes in - the stored trail row - never from a
model recompute here. That keeps this service a pure LLM service with zero
ML dependencies, and both inference modes narrate their own honest numbers.
"""

import json

# Single source of policy labels for narration (parity with pipeline.POLICY_TABLE)
POLICY_TABLE = {
    "RC_PRICE": {"label": "Price Sensitivity"},
    "RC_QUALITY": {"label": "Product Quality Uncertainty"},
    "RC_COMPARISON": {"label": "Comparison Shopping"},
    "RC_DELIVERY": {"label": "Delivery/Timing Concern"},
    "RC_LOW_INTENT": {"label": "Low Intent / Casual Browsing"},
    "RC_GENERIC": {"label": "General Hesitation"},
}


def chat_prompt(message: str, mode: str, product: dict | None,
                similar: list | None, history: list | None,
                sources: list | None) -> str:
    """Prompt for the storefront assistant drawer - grounded, stateless,
    cited. Returns None handled by the caller when Gemini is unavailable."""

    def _fmt(p: dict) -> str:
        if not p:
            return "n/a"
        try:
            specs = p.get("specs_json") or {}
            top = " | ".join(f"{k}: {v}" for k, v in list(specs.items())[:6])
        except Exception:
            top = ""
        rs = p.get("review_summary") or {}
        pros = " | ".join(rs.get("pros", [])[:3]) or "n/a"
        cons = " | ".join(rs.get("cons", [])[:3]) or "n/a"
        return (f"- Title: {p.get('title', 'n/a')}\n"
                f"- Brand: {p.get('brand', 'n/a')} | Price: {p.get('price_inr', 'n/a')} INR\n"
                f"- EMI available: {p.get('emi_available')}\n"
                f"- Shipping: {p.get('shipping_timeline', 'n/a')}\n"
                f"- Rating: {p.get('rating', 'n/a')}/5 from {p.get('review_count', 'n/a')} reviews\n"
                f"- Key specs: {top or 'n/a'}\n"
                f"- Review pros: {pros}\n"
                f"- Review cons: {cons}")

    sim_block = ""
    if similar:
        lines = []
        for s in similar:
            lines.append(f"- {s.get('title', '?')}: {s.get('price_inr', '?')} INR, "
                         f"rating {s.get('rating', '?')}, EMI {'yes' if s.get('emi_available') else 'no'}, "
                         f"delivery {s.get('shipping_timeline', '?')}")
        sim_block = "Similar products under comparison:\n" + "\n".join(lines)

    src_block = "\n".join(f"{s['n']}. {s['source']}" for s in (sources or []))

    hist_block = ""
    if history:
        hist_block = "Conversation so far:\n" + "\n".join(
            f"- {'Customer' if h.get('role') == 'user' else 'You'}: {h.get('text', '')}"
            for h in history[-6:]
        )

    mode_hint = {
        "compare": "The customer is deciding between products. Compare them honestly, highlight trade-offs, and ALWAYS end with an explicit final recommendation on one line: '**Recommendation: <product title>** (one-line reason).' Name exactly one product, never 'either/or'.",
        "support": "The customer needs help (payments, delivery, returns, or a human). Reassure, be concrete, and give exact next steps.",
        "product": "The customer asks about a specific product. Answer from the given facts only.",
    }.get(mode, "Answer from the given facts only.")

    prompt = f"""You are the CartFlip shopping assistant in a live storefront drawer. Be warm, concise, and 100% grounded in the facts below. NEVER invent prices, specs, reviews, or policies. If a fact is not provided, say so honestly and offer the next best step.

{mode_hint}

Facts:
{_fmt(product)}
{sim_block}

Citation sources you may reference inline as [1], [2], … exactly as numbered:
{src_block}

{hist_block}

Customer's message: {message}

Rules:
- Answer in plain markdown: **bold** for the key point, "- " bullet lists where useful. No headings.
- Put the most useful answer first; keep it under ~90 words unless the customer asked for detail.
- Cite inline with [n] right after any claim that comes from a source (e.g. "...on no-cost EMI [1]"). Use at most 2-3 citations.
- Never use citations for generic advice.
- If the question is about your behavior/explainability (why an assist appeared, risk models), explain: the storefront runs a risk model + root-cause classifier, one assist per cart epoch, and every assist is logged with a user response and action trail.
"""
    if mode == "compare":
        prompt += """
- MANDATORY when comparing: your very last line must be exactly '**Recommendation: <exact product title>** (<one-line reason>)'. Pick ONE product from the facts. Never answer 'it depends', never name two products, never omit the line, even if the customer only asked a narrow follow-up."""
    return prompt


def explain_admin_prompt(session: dict) -> str:
    """Analyst narrative prompt grounded in the STORED trail row (risk,
    confidence, SHAP drivers, engineered features) - never recomputed here."""
    proba = session.get("abandonment_probability_raw")
    proba_txt = f"{float(proba):.3f}" if proba is not None else "n/a"
    threshold = session.get("decision_threshold")
    threshold_txt = f" (threshold {threshold})" if threshold else ""
    cause_id = session.get("root_cause_id", "RC_GENERIC")
    cause_label = POLICY_TABLE.get(cause_id, {}).get("label", "General Hesitation")
    conf_raw = session.get("confidence_score_raw")
    conf_txt = f"{float(conf_raw):.3f}" if conf_raw is not None else "n/a"
    top_shap = session.get("shap_drivers") or "N/A"
    x = session  # the session dict IS the engineered feature vector

    return f"""You are an analytics engine writing a brief, analyst-facing note for a merchant ops dashboard.

Explain in 2-3 plain sentences why this shopping session was flagged for cart-abandonment risk.
Tone: factual, business-analytics. No marketing fluff. Write like you're briefing a data-literate ops analyst.

Data:
- Risk probability (Model A): {proba_txt}{threshold_txt}
- Likely cause (Model B): {cause_id}, "{cause_label}", confidence {conf_txt}
- SHAP top drivers: {top_shap}
- Engineered features: active dwell={x.get('session_duration_sec','?')}s, removes={x.get('remove_from_cart_count', 0)}, detail views={x.get('detail_views', 0)}, unique SKUs={x.get('unique_skus_viewed', 0)}, searches={x.get('search_count', 0)}, has removal={x.get('has_removal', 0)}, multi-SKU flag={x.get('multi_sku', 0)}, price band hi/lo={x.get('is_high_price', 0)}/{x.get('is_low_price', 0)}

Do not quote these field names literally; narrate the story. For example: 'The session was removed 1 item mid-window, a hard price-friction signal; combined with a top-quartile price product, Model A scored it 0.94 → price sensitivity was the dominant factor.'"""


def _short_title(title: str, max_words: int = 4) -> str:
    """First-max_words of a product title for tight UI copy (kept for
    completeness; user copy is static in the storefront, not generated here)."""
    words = title.split("(")[0].strip().split()
    return " ".join(words[:max_words]) + ("…" if len(words) > max_words else "")
