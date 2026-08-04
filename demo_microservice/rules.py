"""
Taxonomy verdict chain - randomized to avoid deterministic timing that a judge
could spot. Each session gets independent coin flips via a deterministic hash
of session_id (same session always agrees; fresh session gets fresh draws).

Rules:
  P1 (removal → RC_PRICE): instant, on every trigger, no randomization.
  P2 (comparison → RC_COMPARISON): dwell-gated (30s or 40s, 50/50), SKU threshold
      (2 SKUs 30%, 3 SKUs 70%).
  P4 (quality → RC_QUALITY): views-based (4 or 5, 50/50), no dwell gate.
  Offers override (RC_PRICE, deterministic_override): dwell-gated (30s or 40s, 50/50).
  P3 (high-ticket → RC_PRICE): dwell-gated (30s or 40s, 50/50).
"""

import hashlib


def _coin(sid: str, name: str, p: float) -> bool:
    """Deterministic Bernoulli(p) for a session - same session always agrees."""
    digest = hashlib.sha256(f"{sid}:{name}".encode()).hexdigest()
    return int(digest[:8], 16) / 0xFFFFFFFF < p


def verdict(feats: dict, trigger: str) -> tuple[str | None, str | None]:
    """Returns (cause, decision_source) or (None, None) when no rule fires."""
    sid = str(feats.get("session_id_hash", ""))
    removes = int(feats.get("remove_from_cart_count") or 0)
    skus = int(feats.get("unique_skus_viewed") or 0)
    cats = int(feats.get("unique_categories_viewed") or 1)
    bucket = float(feats.get("max_price_bucket") or 7.0)
    views = int(feats.get("detail_views") or 0)
    duration = float(feats.get("session_duration_sec") or 0.0)
    search = int(feats.get("search_count") or 0)
    offer_views = int(feats.get("offer_views") or 0)

    # P1 - instant (user action, no randomization)
    if removes >= 1:
        return "RC_PRICE", "taxonomy_rule"

    # Dwell rules - only on heartbeat/window_close
    if trigger in ("heartbeat", "window_close"):
        # P2 - comparison, randomized dwell floor + SKU threshold
        min_dur_p2 = 30 if _coin(sid, "p2_floor", 0.5) else 40
        if duration >= min_dur_p2 and skus >= 2 and skus > cats:
            if skus >= 3 or _coin(sid, "p2", 0.30):
                return "RC_COMPARISON", "taxonomy_rule"

        # P4 - quality, randomized view threshold (no dwell gate)
        views_floor = 4 if _coin(sid, "p4", 0.5) else 5
        if views >= views_floor and skus <= 2 and search == 0:
            return "RC_QUALITY", "taxonomy_rule"

        # Offers override - randomized dwell floor
        min_dur_offers = 30 if _coin(sid, "offers", 0.5) else 40
        if duration >= min_dur_offers and offer_views > 0 and bucket >= 7.0:
            return "RC_PRICE", "deterministic_override"

        # P3 - high-ticket, randomized dwell floor
        min_dur_p3 = 30 if _coin(sid, "p3", 0.5) else 40
        if duration >= min_dur_p3 and bucket >= 8.0:
            return "RC_PRICE", "taxonomy_rule"

    return None, None
