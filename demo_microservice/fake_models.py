"""
Fake Model A (abandonment risk) + Fake Model B (root cause) for the demo
microservice. Deterministic, calibrated to the real models' observed outputs,
and ADDITIVE: risk = BASE_RISK + sum(feature contributions), so the SHAP
drivers mathematically explain the risk score exactly like a real
TreeExplainer with check_additivity - the top drivers always tell the story
of the rule that fired.

Calibration anchors (observed real outputs the fake mimics):
  * remove_preview -> risk ~0.6-0.9, RC_PRICE, conf 0.55-0.97
  * comparison (2 same-category SKUs) -> risk ~0.8-0.9, RC_COMPARISON, conf 0.94
  * LOW_INTENT idle close -> risk ~0.9, conf ~0.99
  * GENERIC close -> risk ~0.6-0.7, conf 0.71
  * low-price close (GENERIC, conf < 0.60) -> guardrail soft nudge
"""

import rules

BASE_RISK = 0.42     # Model A expected value on the background sample
RISK_GATE = 0.55     # demo-mode threshold (storefront STORE_DEMO_MODE=1)
CLIP_MIN, CLIP_MAX = 0.03, 0.97

CLASS_ORDER = [
    "RC_GENERIC", "RC_PRICE", "RC_QUALITY", "RC_COMPARISON",
    "RC_LOW_INTENT", "RC_DELIVERY",
]

POLICY_TABLE = {
    "RC_PRICE": {"label": "Price Sensitivity",
                 "intervention": "No-Cost EMI / Today-Only Free Delivery Offer"},
    "RC_QUALITY": {"label": "Product Quality Uncertainty",
                   "intervention": "Summarized Customer Reviews & Rating Breakdown"},
    "RC_COMPARISON": {"label": "Comparison Shopping",
                      "intervention": "Product Comparison Widget & Key Feature Highlight"},
    "RC_DELIVERY": {"label": "Delivery/Timing Concern",
                    "intervention": "Delivery Assurance Message & Fast Shipping Guarantee"},
    "RC_LOW_INTENT": {"label": "Low Intent / Casual Browsing",
                      "intervention": "Wishlist Reminder (Non-intrusive nudge)"},
    "RC_GENERIC": {"label": "General Hesitation",
                   "intervention": "Save Cart for Later & Support Assistant Nudge"},
}

# Static copy for at-risk verdicts (pipeline COPY_VARIANTS[0] parity). The
# storefront overrides RC_PRICE copy with its offer matrix; rule rows use the
# storefront template renderer; these only surface for Model B rows.
COPY = {
    "RC_PRICE": ("Split ₹{price} into 3 easy EMIs of ₹{monthly}",
                 "Zero interest, no cost EMI on this item. Pay over time instead of all at once."),
    "RC_QUALITY": ("Rated {rating}★ by {n_buyers} verified buyers",
                   "See the full rating breakdown and real owner reviews before you decide."),
    "RC_COMPARISON": ("{short} vs another pick, side by side",
                      "Compare these two picks on price, rating and key specs in one glance."),
    "RC_DELIVERY": ("Arriving fast ({shipping}), free returns",
                    "Order today; returns are on us if it's not right for you."),
    "RC_LOW_INTENT": ("Need a bit more time?",
                      "We'll save this for later. Your cart is safe and ready when you are."),
    "RC_GENERIC": ("Save your cart, keep shopping",
                   "Everything in your cart is safe. Come back and finish whenever."),
}

ADMIN_EXPLANATION = {
    "RC_PRICE": "Signal: cart removal(s) and/or high price tier. Budget-hesitation profile.",
    "RC_QUALITY": "Signal: repeated detail-page scrutiny with few distinct SKUs. Quality-uncertainty profile.",
    "RC_COMPARISON": "Signal: multiple SKUs and/or search activity concentrated in one category. Comparison profile.",
    "RC_DELIVERY": "Signal: low basket value with extended linger past quick-exit band. Delivery-timing profile.",
    "RC_LOW_INTENT": "Signal: dense quick-exit behaviour. Low-intent profile.",
    "RC_GENERIC": "Signal: no dominant specific cause. Generic hesitation profile.",
    "RC_PAYMENT_ISSUE": "Checkout-time payment failure. Direct RC_PAYMENT_ISSUE trigger (bypasses ML, no feature vector).",
}

GUARDRAIL_COPY = COPY["RC_LOW_INTENT"]


def _derived(f: dict) -> dict:
    """Rule-only features the storefront does not send, derived from the
    feature vector it does (is_high/is_low/multi_sku/has_removal)."""
    bucket = float(f.get("max_price_bucket") or 7.0)
    return {
        "has_removal": 1 if int(f.get("remove_from_cart_count") or 0) > 0 else 0,
        "multi_sku": 1 if int(f.get("unique_skus_viewed") or 1) > 1 else 0,
        "is_high_price": 1 if bucket >= 9 else 0,
        "is_low_price": 1 if bucket <= 4 else 0,
    }


def _contributions(f: dict) -> dict:
    """Per-feature SHAP-style contributions. Positive = pushes risk up."""
    d = _derived(f)
    removes = int(f.get("remove_from_cart_count") or 0)
    bucket = float(f.get("max_price_bucket") or 7.0)
    avg = float(f.get("avg_price_bucket") or 7.0)
    duration = float(f.get("session_duration_sec") or 0.0)
    views = int(f.get("detail_views") or 0)
    skus = int(f.get("unique_skus_viewed") or 1)
    cats = int(f.get("unique_categories_viewed") or 1)
    ratio = float(f.get("same_category_ratio") or 0.5)
    searches = int(f.get("search_count") or 0)
    clicks = int(f.get("search_click_count") or 0)
    actions = int(f.get("total_product_actions") or 0)
    offers = int(f.get("offer_views") or 0)

    c: dict[str, float] = {}
    if removes:
        c["remove_from_cart_count"] = round(0.30 * removes, 4)
        c["has_removal"] = 0.06
    if bucket >= 9:
        c["max_price_bucket"] = 0.09
    elif bucket >= 7:
        c["max_price_bucket"] = 0.03
    elif bucket <= 5:
        c["max_price_bucket"] = -0.04
    if avg >= 9:
        c["avg_price_bucket"] = 0.04
    elif avg <= 5:
        c["avg_price_bucket"] = -0.02
    if duration >= 90:
        c["session_duration_sec"] = 0.05
    elif duration >= 30:
        c["session_duration_sec"] = 0.02
    else:
        c["session_duration_sec"] = -0.04
    if views > 1:
        c["detail_views"] = round(0.05 * (views - 1), 4)
    if skus > 1:
        c["unique_skus_viewed"] = round(0.055 * (skus - 1), 4)
    if cats > 1:
        c["unique_categories_viewed"] = round(-0.045 * (cats - 1), 4)
    if ratio >= 0.75:
        c["same_category_ratio"] = 0.08
    elif ratio <= 0.25:
        c["same_category_ratio"] = -0.06
    if searches:
        c["search_count"] = round(-0.08 * min(searches, 3), 4)
    if clicks:
        c["search_click_count"] = round(0.03 * clicks, 4)
    if actions:
        c["total_product_actions"] = round(0.006 * actions, 4)
    if d["is_high_price"]:
        c["is_high_price"] = 0.05
    if d["is_low_price"]:
        c["is_low_price"] = -0.02
    if d["multi_sku"]:
        c["multi_sku"] = 0.05
    if offers:
        c["offer_views"] = round(0.09 * min(offers, 2), 4)
    return c


def _shap_drivers(contributions: dict) -> str | None:
    """Top-3 by |contribution|, formatted exactly like the real SHAP runtime
    (shap_runtime.top_shap_drivers): 'name (+0.312); name (-0.145); …'."""
    items = sorted(contributions.items(), key=lambda kv: -abs(kv[1]))[:3]
    if not items:
        return None
    parts = []
    for name, val in items:
        sign = "+" if val > 0 else ""
        parts.append(f"{name} ({sign}{val:.3f})")
    return "; ".join(parts)


def _classify_close(f: dict) -> tuple[str, float]:
    """Fake Model B's final-verdict family when no taxonomy rule fires at
    window close. LOW_INTENT = idle low-action window on a mid/high-price
    product; low-price idle windows are GENERIC at low confidence, which the
    guardrail turns into a soft nudge (conf < 0.60)."""
    duration = float(f.get("session_duration_sec") or 0.0)
    actions = int(f.get("total_product_actions") or 0)
    views = int(f.get("detail_views") or 0)
    searches = int(f.get("search_count") or 0)
    if (duration >= 90 and actions <= 2 and views <= 1
            and searches == 0 and not _derived(f)["is_low_price"]):
        return "RC_LOW_INTENT", 0.99
    return "RC_GENERIC", (0.55 if _derived(f)["is_low_price"] else 0.71)


def _conf_for(cause: str, f: dict) -> float:
    """Fake Model B posterior for a taxonomy-fired cause, driven by the same
    features that fired the rule (price band / removal / comparison depth)."""
    bucket = float(f.get("max_price_bucket") or 7.0)
    removes = int(f.get("remove_from_cart_count") or 0)
    skus = int(f.get("unique_skus_viewed") or 1)
    if cause == "RC_PRICE":
        return round(0.58 + 0.04 * max(0.0, bucket - 4.0) + 0.05 * min(removes, 2), 4)
    if cause == "RC_COMPARISON":
        return round(0.90 + 0.04 * min(max(skus - 1, 0), 2), 4)
    if cause == "RC_QUALITY":
        return 0.84
    return 0.71


def _class_probas(cause: str, conf: float) -> dict:
    """Model B-style posterior distribution with the emitted cause on top and
    the remaining mass spread triangularly over the other classes (sum ≈ 1)."""
    others = [c for c in CLASS_ORDER if c != cause]
    rest = max(0.0, 1.0 - conf)
    n = len(others)
    denom = n * (n + 1) / 2.0
    probas = {cls: round(rest * (n - i) / denom, 4) for i, cls in enumerate(others)}
    probas[cause] = round(conf, 4)
    return probas


def _explanation(f: dict, cause: str) -> str:
    """Deterministic admin note - mirrors the real pipeline's _admin_explanation
    ('Signal: … Raw signals: …') so the admin trail reads identically in both
    modes."""
    removes = int(f.get("remove_from_cart_count") or 0)
    searches = int(f.get("search_count") or 0)
    skus = int(f.get("unique_skus_viewed") or 1)
    details = int(f.get("detail_views") or 0)
    price = float(f.get("max_price_bucket") or 7.0)
    dur = float(f.get("session_duration_sec") or 0.0)
    if removes > 0:
        signal = f"{removes} cart removal(s) on a price tier {price:.0f} product"
    elif searches > 0 or skus >= 4:
        signal = f"{searches} search(es) and {skus} distinct SKUs evaluated"
    elif details >= 4:
        signal = f"{details} detail-page views"
    else:
        signal = f"{dur:.0f}s browsing, {skus} SKU(s), {details} detail view(s)"
    base = ADMIN_EXPLANATION.get(cause, ADMIN_EXPLANATION["RC_GENERIC"])
    return f"{base} Raw signals: {signal}."


def fake_evaluate(f: dict, trigger: str) -> dict:
    """Full fake pipeline - mirrors MultiAgentPipeline.run's response schema,
    plus a decision_source field so the storefront logs the same sources it
    used to compute (taxonomy_rule / deterministic_override / model)."""
    cause, source = rules.verdict(f, trigger)
    conf = None

    if cause is not None:
        conf = _conf_for(cause, f)
        if source == "deterministic_override":
            conf = max(conf, 0.70)
    elif trigger == "window_close":
        cause, conf = _classify_close(f)
        source = "model"
    else:
        source = "taxonomy_rule"          # quiet instant/beat - legacy trail semantics

    contributions = _contributions(f)
    if cause == "RC_QUALITY":
        # Quality-scrutiny elevation lives in the repeated-detail-views feature.
        contributions["detail_views"] = round(
            contributions.get("detail_views", 0.0) + 0.10, 4)
    elif cause == "RC_LOW_INTENT":
        # Idle-window elevation lives in the long-dwell feature.
        contributions["session_duration_sec"] = round(
            contributions.get("session_duration_sec", 0.0) + 0.45, 4)
    elif cause == "RC_GENERIC" and trigger == "window_close":
        contributions["session_duration_sec"] = round(
            contributions.get("session_duration_sec", 0.0) + 0.17, 4)

    risk = BASE_RISK + sum(contributions.values())
    risk = round(min(max(risk, CLIP_MIN), CLIP_MAX), 4)
    # at_risk is rule/close-driven, not raw-risk-driven: in rule mode the fake
    # model echoes the rules (verdict -> at-risk) and only adds the close-time
    # classification. A quiet beat never trips at-risk, so the demo trail
    # stays faithful to the dry-run expectations even when the additive risk
    # alone would brush past the gate.
    at_risk = cause is not None

    if not at_risk:
        # Organic high-intent profile - the real pipeline reports this shape.
        cause, conf = None, None
        source = "model" if trigger == "window_close" else "taxonomy_rule"

    guardrail = bool(at_risk and source == "model" and conf is not None and conf < 0.60)
    shap = _shap_drivers(contributions) if at_risk else None

    label = POLICY_TABLE.get(cause, {}).get("label", "General Hesitation")
    if not at_risk:
        label = "Organic High-Intent Session"
    intervention = "None (Organic purchase likely)" if not at_risk else (
        POLICY_TABLE.get(cause, {}).get("intervention", "Save Cart for Later & Support Assistant Nudge"))
    headline = body = None
    if at_risk:
        if guardrail:
            headline, body = GUARDRAIL_COPY
        else:
            headline, body = COPY.get(cause, COPY["RC_GENERIC"])

    probas = _class_probas(cause, conf) if (at_risk and cause and conf is not None) else None
    return {
        "session_id_hash": f.get("session_id_hash", "demo_session"),
        "abandonment_probability": f"{int(risk * 100)}%",
        "abandonment_probability_raw": risk,
        "at_risk": at_risk,
        "likely_reason": label,
        "root_cause_id": cause,
        "explanation": _explanation(f, cause),
        "shap_drivers": shap,
        "recommended_intervention": intervention,
        "intervention_headline": headline,
        "intervention_body": body,
        "copy_source": "static",
        "confidence_score": f"{int(conf * 100)}%" if conf is not None else None,
        "confidence_score_raw": conf,
        "class_probabilities": probas,
        "guardrail_applied": guardrail,
        "decision_source": source,
    }
