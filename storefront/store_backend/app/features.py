"""
Feature aggregation - EXACT port of training/data_processing/extract_truncated_sessions_120s.py
semantics (window [first_add_ts, first_add_ts + 120s], 5s same-SKU remove dedup, K>=2
category-ratio guard). The model must see live features computed exactly as it was trained on.
"""

import json

WINDOW_MS = 120_000
REMOVE_DEDUP_GAP_MS = 5_000

BROWSE_EVENTS = ("add_to_cart", "remove_from_cart", "product_detail_view")


def _sku_info(conn, skus):
    """sku -> (price_bucket, category) for all SKUs seen in this session's window."""
    info = {}
    for sku in skus:
        row = conn.execute(
            "SELECT price_bucket, category FROM products WHERE sku_id = ?", (sku,)
        ).fetchone()
        if row:
            info[sku] = (row["price_bucket"], row["category"])
    return info


def compute_features(conn, session_id: str, anchor_ts: int, now_ts: int) -> dict | None:
    """Aggregates windowed raw events into the 12 SessionInput fields.

    Returns None when there is no browsing event in the window (nothing to evaluate).
    """
    cutoff = anchor_ts + WINDOW_MS
    rows = conn.execute(
        """
        SELECT event_type, sku_id, query, results_shown_json, clicked_skus_json, ts_epoch_ms
        FROM session_events
        WHERE session_id = ? AND ts_epoch_ms >= ? AND ts_epoch_ms <= ?
        ORDER BY ts_epoch_ms
        """,
        (session_id, anchor_ts, cutoff),
    ).fetchall()

    browse = [r for r in rows if r["event_type"] in BROWSE_EVENTS]
    if not browse:
        return None

    ts_list = [r["ts_epoch_ms"] for r in browse]
    info = _sku_info(conn, {r["sku_id"] for r in browse})

    # 5s same-SKU remove dedup (SIGIR README artifact): a remove counts only if it is
    # the first for that SKU or >5s after the previous remove of the same SKU.
    remove_count = 0
    prev_remove_ts = {}
    for r in browse:
        if r["event_type"] != "remove_from_cart":
            continue
        sku = r["sku_id"]
        prev = prev_remove_ts.get(sku)
        if prev is None or r["ts_epoch_ms"] - prev > REMOVE_DEDUP_GAP_MS:
            remove_count += 1
        prev_remove_ts[sku] = r["ts_epoch_ms"]

    unique_skus = {r["sku_id"] for r in browse}
    buckets = [info[r["sku_id"]][0] for r in browse if r["sku_id"] in info]

    # same_category_ratio over KNOWN-category SKUs only (K); neutral 0.5 when K < 2.
    known_skus = {s for s in unique_skus if s in info}
    k = len(known_skus)
    if k >= 2:
        same_category_ratio = round(1.0 - len({info[s][1] for s in known_skus}) / k, 4)
    else:
        same_category_ratio = 0.5

    searches = [r for r in rows if r["event_type"] == "search"]
    search_count = len(searches)
    search_click_count = 0
    shown_total = clicked_total = 0
    for s in searches:
        try:
            shown = json.loads(s["results_shown_json"] or "[]")
            clicked = json.loads(s["clicked_skus_json"] or "[]")
        except (ValueError, TypeError):
            shown, clicked = [], []
        if clicked:
            search_click_count += 1
        shown_total += len(shown)
        clicked_total += len(clicked)

    # offer_views: how many times the user opened an intervention/offer widget
    # this window (view_offers events).
    offer_views = sum(1 for r in rows if r["event_type"] == "view_offers")

    features = {
        "session_duration_sec": round((max(ts_list) - min(ts_list)) / 1000.0, 2),
        "total_product_actions": len(browse),
        "detail_views": sum(1 for r in browse if r["event_type"] == "product_detail_view"),
        "remove_from_cart_count": remove_count,
        "unique_skus_viewed": len(unique_skus),
        "unique_categories_viewed": len({info[s][1] for s in known_skus}),
        "same_category_ratio": same_category_ratio,
        "search_result_ctr": round(clicked_total / shown_total, 4) if shown_total > 0 else 0.0,
        "search_count": search_count,
        "search_click_count": search_click_count,
        "avg_price_bucket": round(sum(buckets) / len(buckets), 2) if buckets else 7.0,
        "max_price_bucket": max(buckets) if buckets else 7.0,
        "offer_views": offer_views,
    }
    return features
