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
import datetime

# Fixed IST offset so narrative times match the admin UI's client-side display
# regardless of the container's timezone.
_IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))


def _fmt_ts(ms) -> str:
    """Epoch-millis event timestamps to human-readable IST (e.g. '04 Aug, 11:19:45 PM')."""
    try:
        return datetime.datetime.fromtimestamp(int(ms) / 1000, _IST).strftime("%d %b, %I:%M:%S %p")
    except (ValueError, TypeError, OSError):
        return str(ms)

# Single source of policy labels for narration (parity with pipeline.POLICY_TABLE)
POLICY_TABLE = {
    "RC_PRICE": {"label": "Price Sensitivity"},
    "RC_QUALITY": {"label": "Product Quality Uncertainty"},
    "RC_COMPARISON": {"label": "Comparison Shopping"},
    "RC_DELIVERY": {"label": "Delivery/Timing Concern"},
    "RC_LOW_INTENT": {"label": "Low Intent / Casual Browsing"},
    "RC_GENERIC": {"label": "General Hesitation"},
    "RC_PAYMENT_ISSUE": {"label": "Payment Issue"},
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

    Gemini receives the model internals (risk, confidence, SHAP, features) so it
    can reason about why the assist fired. It may quote the model's numbers in
    merchant-facing plain language, but must never expose the deterministic
    mechanics underneath: no rule IDs, no policy/rule/taxonomy language."""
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
        + f" at {_fmt_ts(t.get('ts_epoch_ms'))}"
        for t in trail
    ) or "- (no events logged)"
    products = session.get("products") or []
    prod_lines = "\n".join(
        f"- {p.get('sku_id')}: {p.get('title')} | {p.get('brand')} | "
        f"category: {p.get('category')} | INR {p.get('price_inr')} | "
        f"rating {p.get('rating')}/5 | delivery: {p.get('shipping_timeline')} | "
        f"EMI: {'available' if p.get('emi_available') else 'not available'}"
        + (f" | review pros: {'; '.join(_review_pros(p))}" if _review_pros(p) else "")
        for p in products
    ) or "n/a"
    iv = session.get("intervention") or {}
    iv_block = (f"- Assist shown to the shopper: \"{iv.get('headline')}\" - "
                f"{iv.get('body')}") if iv.get("headline") else "- (no assist shown)"
    trigger = session.get("trigger_event") or ""
    trigger_desc = {
        "remove_preview": "the shopper attempted to REMOVE an item from the cart",
        "window_close": "the shopper's tab was closing, i.e. they appeared to be leaving the site",
        "add_to_cart": "the shopper added an item to the cart",
        "checkout_start": "the shopper moved toward checkout",
        "claim_free_delivery": "the shopper claimed the free delivery offer",
        "open_cart": "the shopper opened the cart",
        "view_offers": "the shopper opened the offers panel",
        "heartbeat": "the shopper dwelled on a product page (the tab stayed open past the dwell timer)",
        "payment_failure": "the shopper's payment was declined at checkout",
    }.get(trigger, trigger or "not recorded")
    trigger_block = (f"- What actually triggered the flag: {trigger_desc}\n"
                     f"- Triggering event id (internal, never quote): {trigger or 'n/a'}")
    offer_type = session.get("offer_type")
    offer_txt = {
        "emi": "no-cost EMI: the single cart item's price is split into 3 equal installments (used for higher-value items)",
        "free_delivery": "free delivery: the delivery charge is waived (used for lower-value items or carts with 2+ different items)",
    }.get(offer_type, "not specified in this record")
    at_risk_txt = "at-risk (above the decision threshold)" if session.get("at_risk") else "below the decision threshold"
    guardrail_txt = ("low-confidence guardrail path (soft nudge shown)" if session.get("guardrail_applied")
                     else "standard assist path")
    epoch = session.get("cart_epoch", 1)
    if session.get("confidence_score_raw") is not None:
        class_hint = f"THIS SESSION: classified as {cause_label}, confidence {conf_txt}."
        trace = f"""1. Trigger: {trigger_desc}
2. Model A risk evaluation: {at_risk_txt} (risk {proba_txt} vs threshold {threshold_txt})
3. Model B classification branch: {cause_id} -> {cause_label}, confidence {conf_txt}
4. Assist engine branch: {guardrail_txt}
5. Remedy branch for {cause_label}: {offer_txt}
6. Epoch {epoch} closed after this single assist (one assist per cart epoch)"""
    else:
        class_hint = f"THIS SESSION: {cause_label} - raised directly by a checkout-time detector, not by Model B."
        trace = f"""1. Trigger: {trigger_desc}
2. Checkout-time detector branch: {cause_id} ({cause_label}) raised directly from the checkout event (no Model A/B evaluation)
3. Assist engine branch: support assist carrying the payment-failure message
4. Epoch {epoch} closed (no further shopping assist fires alongside the payment failure)"""

    return f"""You are a senior analytics analyst at an e-commerce company, writing an internal ops briefing for the merchant who runs the storefront.

Explain WHY this shopping session was flagged for cart-abandonment risk, what specifically caused the trigger, why the shown assist was the right response, and what evidence supports it. Be as detailed as the data allows.

=== MODEL INTERNALS (reasoning context. The numbers below are safe to quote in the briefing; the IDs are not) ===
- Model A risk probability this session: {proba_txt}; at-risk decision threshold: {threshold_txt}
- Model B root-cause classification: {cause_id} ("{cause_label}") with confidence {conf_txt}
- SHAP top drivers (feature attribution for the risk score): {top_shap}
- Engineered features: active dwell={x.get('session_duration_sec', '?')}s, removes={x.get('remove_from_cart_count', 0)}, detail views={x.get('detail_views', 0)}, unique SKUs={x.get('unique_skus_viewed', 0)}, searches={x.get('search_count', 0)}, price band hi/lo={x.get('is_high_price', 0)}/{x.get('is_low_price', 0)}, adds={session.get('add_to_cart_count', 0)}
{trigger_block}

=== DECISION TRACE (internal - the exact branch path this session took. Reasoning only; never quote the mechanism in the answer) ===
{trace}

=== MODEL B CLASS DEFINITIONS (internal) ===
Model B assigns each session to exactly ONE of six root-cause classes (a separate checkout-time detector flags payment failures directly, without Model B):
- Price Sensitivity: hesitation over cost. Signals: attempted cart removals, repeated price checks, wavering on cost-relief offers.
- Product Quality Uncertainty: doubt about whether the item is good enough (reviews, specs, ratings).
- Comparison Shopping: the shopper is weighing alternatives before committing.
- Delivery/Timing Concern: shipping cost or speed worries.
- Low Intent / Casual Browsing: browsing without clear purchase intent.
- General Hesitation: residual or mixed signals.
- Payment Issue: the shopper's payment was declined at checkout; the cart is never cleared on a failed payment.
{class_hint}

=== ASSIST ENGINE (internal. Reason with it, but never describe the selection mechanics in the answer) ===
The assist engine pairs the classified cause with a remedy. For cost-related flags the remedy is derived from the shopper's actual cart contents: a cart with 2+ different items gets free delivery on the whole order; a single higher-value item that qualifies for no-cost EMI gets the price split into 3 equal installments; a single lower-value item that does not qualify for EMI financing gets free delivery.
THIS SESSION the remedy shown: {offer_txt}.

=== SHOPPER ACTIVITY LOG (chronological, oldest first) ===
{trail_lines}

=== PRODUCTS THE SHOPPER ENGAGED WITH ===
{prod_lines}

=== WHAT WAS SHOWN TO THE SHOPPER ===
{iv_block}

=== STRICT OUTPUT RULES ===
1. The system is ML-driven: Model A scores abandonment risk, Model B classifies the root cause. It is FINE to quote the model's technical outputs in the briefing: the risk probability, the at-risk threshold, the classification confidence, and the SHAP drivers in plain language (e.g. "the top risk drivers were cart removals and repeated product-page revisits"). NEVER quote rule IDs (like RC_PRICE) and NEVER describe the system as rule-based, deterministic, templated, or policy-driven: no "rule", "taxonomy", "matrix", or "threshold rule" language. Causes are model classifications: say "the model classified the session as price sensitivity", never "the system applied the price-sensitivity rule".
2. Ground every claim in the activity log, the products list, the trigger description, or the numbers above. NEVER invent events, products, prices, ratings, or numbers that are not listed.
3. ALWAYS name the concrete triggering action in plain language in "Why this was flagged". If the trigger says the shopper attempted to remove an item, write it plainly, e.g. "the shopper tried to remove <product title> from the cart" and explain the assist was shown to prevent that removal. If the tab was closing, say "the shopper's tab was closing" / "they appeared to be leaving". Never describe the trigger vaguely as "hesitation" or "stalling".
4. If the log shows an add_to_cart, mention it explicitly with the product title and price, e.g. "the shopper added <product title> (INR <price>) to the cart". If they only viewed without acting, say exactly that. Be precise about what the shopper actually did and when.
5. If the assist shows an offer, briefly tie it to the remedy logic in plain language, e.g. for free delivery: "because this is a lower-value purchase that doesn't qualify for EMI financing, the assist removed the delivery cost entirely"; for EMI: "because this is a higher-value purchase, the assist offered the price split into 3 no-cost installments". Never describe the selection mechanics themselves.
6. Answer in markdown with this exact structure:
   ## Summary
   (2-3 sentences: what the shopper did overall, what actually triggered the flag, and what was shown to them)
   ## Why this was flagged
   (the concrete triggering action, the specific signals from the activity log, the model's classification in merchant language, and why the shown assist was the right response)
   ## Evidence
   (3-6 bullet points, each grounded in the activity log only)
7. ~180-250 words. Plain, factual, business-analytics tone. No XML, no tags, no "FollowUp", no em dashes (use colons or periods instead)."""


def _review_pros(p: dict) -> list:
    """Review pros from a product dict - review_summary may arrive as a parsed
    dict or as a JSON string (SQLite TEXT column)."""
    rs = p.get("review_summary")
    if isinstance(rs, str):
        try:
            rs = json.loads(rs)
        except (ValueError, TypeError):
            rs = {}
    rs = rs or {}
    return list(rs.get("pros", []) or [])[:3]


def _short_title(title: str, max_words: int = 4) -> str:
    """First-max_words of a product title for tight UI copy (kept for
    completeness; user copy is static in the storefront, not generated here)."""
    words = title.split("(")[0].strip().split()
    return " ".join(words[:max_words]) + ("…" if len(words) > max_words else "")
