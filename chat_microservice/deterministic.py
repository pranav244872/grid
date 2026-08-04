"""
Deterministic fallbacks for the chat microservice - used when Gemini is
unavailable, so admin explainability never fails open with nothing.
Moved verbatim from ai_microservice/agents/pipeline.py (ADMIN_EXPLANATION,
_admin_explanation). No LLM involved.
"""

ADMIN_EXPLANATION = {
    "RC_PRICE": "Signal: cart removal(s) and/or high price tier. Budget-hesitation profile.",
    "RC_QUALITY": "Signal: repeated detail-page scrutiny with few distinct SKUs. Quality-uncertainty profile.",
    "RC_COMPARISON": "Signal: multiple SKUs and/or search activity concentrated in one category. Comparison profile.",
    "RC_DELIVERY": "Signal: low basket value with extended linger past quick-exit band. Delivery-timing profile.",
    "RC_LOW_INTENT": "Signal: dense quick-exit behaviour. Low-intent profile.",
    "RC_GENERIC": "Signal: no dominant specific cause. Generic hesitation profile.",
    "RC_PAYMENT_ISSUE": "Checkout-time payment failure. Direct RC_PAYMENT_ISSUE trigger (bypasses ML, no feature vector).",
}


def admin_explanation(session: dict, cause_id: str) -> str:
    """Structured 'why we intervened' text for logs/admin - never user-facing.
    Port of pipeline._admin_explanation over the stored feature vector."""
    if cause_id == "RC_PAYMENT_ISSUE":
        # No feature vector exists for the direct payment trigger - the raw
        # signal line below would fabricate one from zeros. Fixed sentence.
        return ADMIN_EXPLANATION["RC_PAYMENT_ISSUE"]
    removes = session.get('remove_from_cart_count', 0)
    searches = session.get('search_count', 0)
    skus = session.get('unique_skus_viewed', 1)
    details = session.get('detail_views', 0)
    price = session.get('max_price_bucket', 7)
    dur = session.get('session_duration_sec', 0)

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
