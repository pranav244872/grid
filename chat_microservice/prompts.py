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
    confidence, SHAP drivers, engineered features, raw event trail, products,
    assist shown) - never recomputed here.

    Gemini receives the internal policy context so it can reason about why the
    assist fired, but is strictly forbidden from quoting rule internals in its
    answer: the narrative is a merchant-facing artifact."""
    proba = session.get("abandonment_probability_raw")
    proba_txt = f"{float(proba):.3f}" if proba is not None else "n/a"
    threshold = session.get("decision_threshold")
    threshold_txt = f"{threshold}" if threshold else "n/a"
    cause_id = session.get("root_cause_id", "RC_GENERIC")
    cause_label = POLICY_TABLE.get(cause_id, {}).get("label", "General Hesitation")
    conf_raw = session.get("confidence_score_raw")
    conf_txt = f"{float(conf_raw):.3f}" if conf_raw is not None else "n/a"
    top_shap = session.get("shap_drivers") or "N/A"
    x = session  # the session dict IS the engineered feature vector

    trail = session.get("event_trail") or []
    trail_lines = "\n".join(
        f"- {t.get('event_type')}"
        + (f" SKU {t.get('sku_id')}" if t.get("sku_id") else "")
        + (f" query \"{t.get('query')}\"" if t.get("query") else "")
        + f" at {t.get('ts_epoch_ms')}"
        for t in trail
    ) or "- (no events logged)"
    products = session.get("products") or []
    prod_lines = "\n".join(
        f"- {p.get('sku_id')}: {p.get('title')} | {p.get('brand')} | "
        f"INR {p.get('price_inr')} | rating {p.get('rating')}/5"
        for p in products
    ) or "n/a"
    iv = session.get("intervention") or {}
    iv_block = (f"- Assist shown to the shopper: \"{iv.get('headline')}\" - "
                f"{iv.get('body')}") if iv.get("headline") else "- (no assist shown)"

    return f"""You are a senior analytics analyst at an e-commerce company, writing an internal ops briefing for the merchant who runs the storefront.

Explain WHY this shopping session was flagged for cart-abandonment risk, what specifically caused the trigger, and what it means. Be as detailed as the data allows.

=== INTERNAL CONTEXT (for your reasoning only. NEVER quote any of this verbatim) ===
- Policy/rule that fired: {cause_id} ("{cause_label}"), Model B classification confidence {conf_txt}
- At-risk threshold: {threshold_txt}; this session's risk probability: {proba_txt}
- SHAP top drivers: {top_shap}
- Engineered features: active dwell={x.get('session_duration_sec', '?')}s, removes={x.get('remove_from_cart_count', 0)}, detail views={x.get('detail_views', 0)}, unique SKUs={x.get('unique_skus_viewed', 0)}, searches={x.get('search_count', 0)}, price band hi/lo={x.get('is_high_price', 0)}/{x.get('is_low_price', 0)}, adds={session.get('add_to_cart_count', 0)}

=== SHOPPER ACTIVITY LOG (chronological, oldest first) ===
{trail_lines}

=== PRODUCTS THE SHOPPER ENGAGED WITH ===
{prod_lines}

=== WHAT WAS SHOWN TO THE SHOPPER ===
{iv_block}

=== STRICT OUTPUT RULES ===
1. NEVER reveal internals: do not mention rule IDs (like RC_PRICE), the threshold value, SHAP driver field names, engineered feature names, or any policy/taxonomy mechanics. Describe causes in plain merchant language instead: "price sensitivity", "comparison shopping", "quality uncertainty", "delivery concern", "low intent browsing", "general hesitation".
2. Ground every claim in the activity log, the products list, or the numbers above. NEVER invent events, products, prices, ratings, or numbers that are not listed.
3. If the log shows an add_to_cart, mention it explicitly, e.g. "the shopper added <product> to the cart". If they only viewed without acting, say exactly that. Be precise about what the shopper actually did and when.
4. Answer in markdown with this exact structure:
   ## Summary
   (2-3 sentences: what the shopper did overall, what the risk assessment concluded, and what was shown to them)
   ## Why this was flagged
   (the specific signals from the activity log and context that drove the risk decision, and the likely cause in merchant language)
   ## Evidence
   (3-6 bullet points, each grounded in the activity log only)
   ## What this means
   (what the merchant can infer and one concrete recommended next step)
5. ~180-250 words. Plain, factual, business-analytics tone. No XML, no tags, no "FollowUp", no em dashes (use colons or periods instead)."""


def _short_title(title: str, max_words: int = 4) -> str:
    """First-max_words of a product title for tight UI copy (kept for
    completeness; user copy is static in the storefront, not generated here)."""
    words = title.split("(")[0].strip().split()
    return " ".join(words[:max_words]) + ("…" if len(words) > max_words else "")
