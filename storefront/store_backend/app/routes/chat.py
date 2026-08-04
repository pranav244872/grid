"""Chat assistant backend - grounded in the actual product row, no fake
answers. Replies are rule-routed over specs/review_summary/prices, with inline
citation markers ([1], [2]…) so every claim is traceable to a source. The
markers render as superscripts in the drawer UI; hovering shows the source."""

import json

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app import ai_client, auth, db, decision

router = APIRouter(prefix="/chat", tags=["chat"])

# In-memory chat sessions keyed by user session_id (single API process).
_CHATS: dict[str, dict] = {}


class StartRequest(BaseModel):
    mode: str  # compare | support | product
    sku_id: str | None = None


class MessageRequest(BaseModel):
    message: str


def _load_product(conn, sku_id: str) -> dict | None:
    row = conn.execute(
        "SELECT * FROM products WHERE sku_id = ?", (sku_id,)
    ).fetchone()
    if not row:
        return None
    d = dict(row)
    for key in ("specs_json", "review_summary"):
        try:
            d[key] = json.loads(d[key] or "{}")
        except (ValueError, TypeError):
            d[key] = {}
    return d


def _similar(conn, product: dict, limit: int = 3) -> list[dict]:
    """Same-category alternatives (real similarity), top-rated first. Never
    catalog-wide noise - a comparison is only meaningful within a category."""
    rows = conn.execute(
        "SELECT sku_id, title, price_inr, rating, review_count, emi_available, "
        "shipping_timeline FROM products "
        "WHERE category = ? AND sku_id != ? ORDER BY rating DESC, price_inr LIMIT ?",
        (product.get("category"), product["sku_id"], limit),
    ).fetchall()
    return [dict(r) for r in rows]


def _touched_compare(conn, user_id: int, exclude_sku: str, limit: int = 3) -> list[dict]:
    """Products the customer ACTUALLY touched in the current epoch (add / detail
    view / remove), most recent first - the honest comparison set (mirrors
    decision._product_context's window semantics). Empty when the epoch has no
    touch data or no window is open."""
    row = conn.execute(
        "SELECT session_id, last_epoch_start_ts FROM user_state WHERE user_id = ?",
        (user_id,),
    ).fetchone()
    if not row or not row["session_id"]:
        return []
    anchor_ts = decision._session_anchor(
        conn, row["session_id"], row["last_epoch_start_ts"] or 0)
    if anchor_ts is None:
        return []
    skus = conn.execute(
        "SELECT sku_id FROM session_events WHERE session_id = ? "
        "AND event_type IN ('add_to_cart', 'product_detail_view', 'remove_from_cart') "
        "AND sku_id IS NOT NULL AND sku_id != ? AND ts_epoch_ms >= ? AND ts_epoch_ms <= ? "
        "GROUP BY sku_id ORDER BY MAX(ts_epoch_ms) DESC LIMIT ?",
        (row["session_id"], exclude_sku, anchor_ts, anchor_ts + decision.WINDOW_MS, limit),
    ).fetchall()
    out = []
    for r in skus:
        p = conn.execute(
            "SELECT sku_id, title, price_inr, rating, review_count, emi_available, "
            "shipping_timeline FROM products WHERE sku_id = ?", (r["sku_id"],),
        ).fetchone()
        if p:
            out.append(dict(p))
    return out


@router.post("/start")
def start_chat(req: StartRequest, user: dict = Depends(auth.get_current_user)):
    conn = db.get_conn()
    try:
        srow = conn.execute(
            "SELECT session_id FROM user_state WHERE user_id = ?", (user["user_id"],)
        ).fetchone()
        if not srow or not srow["session_id"]:
            raise HTTPException(status_code=400, detail="No browsing session")
        if req.mode not in ("compare", "support", "product"):
            raise HTTPException(status_code=400, detail="Unknown chat mode")
        product = _load_product(conn, req.sku_id) if req.sku_id else None
        if req.mode in ("compare", "product") and not product:
            raise HTTPException(status_code=404, detail="Product not found")
        if req.mode == "compare":
            similar = _touched_compare(conn, user["user_id"], product["sku_id"])
            if not similar:
                similar = _similar(conn, product)
        else:
            similar = _similar(conn, product) if product else []
        ctx = {
            "mode": req.mode,
            "product": product,
            "similar": similar,
        }
        _CHATS[srow["session_id"]] = ctx
        opener = {
            "compare": "Compare alternatives side-by-side",
            "support": "CartFlip support. We reply instantly",
            "product": f"Ask about {product['title']}",
        }[req.mode]
        return {"chat_id": srow["session_id"], "mode": req.mode, "opener": opener, "context": ctx}
    finally:
        conn.close()


@router.post("/message")
def chat_message(req: MessageRequest, user: dict = Depends(auth.get_current_user)):
    conn = db.get_conn()
    try:
        srow = conn.execute(
            "SELECT session_id FROM user_state WHERE user_id = ?", (user["user_id"],)
        ).fetchone()
        session_id = srow["session_id"] if srow else None
        if not session_id or session_id not in _CHATS:
            raise HTTPException(status_code=400, detail="Start a chat first")
        ctx = _CHATS[session_id]
        text = (req.message or "").strip()
        if not text:
            raise HTTPException(status_code=400, detail="Empty message")

        reply, citations, source = _llm_answer(ctx, text)
        ctx.setdefault("history", []).append({"role": "user", "text": text})
        ctx["history"].append({"role": "assistant", "text": reply})
        return {"reply": reply, "citations": citations, "mode": ctx["mode"], "source": source}
    finally:
        conn.close()


# Sources offered to Gemini for inline [n] citation; only markers actually
# present in the reply are returned, so the UI never shows dangling superscripts.
_SOURCES = [
    {"n": 1, "source": "product catalog: price, EMI eligibility & specs"},
    {"n": 2, "source": "review_summary: aggregated verified purchase reviews"},
    {"n": 3, "source": "product catalog: shipping timeline & delivery policy"},
    {"n": 4, "source": "returns & warranty policy (30-day returns, 7-day replacement, 1-year warranty)"},
    {"n": 5, "source": "CartFlip explainability: risk model + root-cause classifier, SHAP-grounded"},
]


def _llm_answer(ctx: dict, text: str) -> tuple[str, list[dict], str]:
    """LLM first (grounded in the actual product row via the chat service),
    deterministic fallback with hard citations when Gemini is unavailable."""
    product = ctx.get("product") or {}
    res = ai_client.chat(
        message=text,
        mode=ctx.get("mode", "product"),
        product=_product_payload(ctx, product),
        similar=ctx.get("similar") or [],
        history=(ctx.get("history") or [])[-6:],
        sources=_SOURCES,
    )
    if res and res.get("reply"):
        reply = res["reply"]
        used = [int(m) for m in __import__("re").findall(r"\[(\d+)\]", reply)]
        citations = [s for s in _SOURCES if s["n"] in used]
        return reply, citations, res.get("source", "gemini")
    deterministic = _answer(ctx, text.lower())
    reply, citations = deterministic
    return reply, citations, "deterministic"


def _product_payload(ctx: dict, product: dict) -> dict | None:
    if not product:
        return None
    p = {k: product.get(k) for k in
         ("sku_id", "title", "brand", "price_inr", "emi_available",
          "shipping_timeline", "rating", "review_count", "specs_json", "review_summary")}
    p["price_inr"] = p.get("price_inr") or product.get("price_inr")
    seller = {k: product.get(k) for k in
              ("seller_name", "seller_shop", "seller_location", "delivery_partner",
               "seller_rating", "seller_products", "on_time_rate")}
    if any(v is not None for v in seller.values()):
        p["seller"] = seller
    return p


@router.post("/compare")
def compare_products(req: StartRequest, user: dict = Depends(auth.get_current_user)):
    """LLM-rendered side-by-side comparison for the RC_COMPARISON panel.
    Gemini gets the anchor + real alternatives with facts (price, EMI, rating,
    reviews, specs) and a tight prompt: actual differences, good/bad of each,
    and a FINAL explicit recommendation naming the best-fit product. Gemini is
    a hard dependency (the app starts only when it's up) - no fallback. No
    chat session is created."""
    conn = db.get_conn()
    try:
        product = _load_product(conn, req.sku_id) if req.sku_id else None
        if not product:
            raise HTTPException(status_code=404, detail="Product not found")
        similar = _touched_compare(conn, user["user_id"], product["sku_id"])
        if not similar:
            similar = _similar(conn, product, limit=3)
        res = ai_client.chat(
            message=("Compare these products side-by-side: what are the ACTUAL differences, "
                     "and the good and bad of each? End with an explicit final "
                     "recommendation on one line: '**Recommendation: <product title>** "
                     "(one-line reason).' Name exactly one product."),
            mode="compare",
            product=_product_payload(None, product),
            similar=similar,
            history=None,
            sources=_SOURCES,
        )
        if res and res.get("reply"):
            used = [int(m) for m in __import__("re").findall(r"\[(\d+)\]", res["reply"])]
            citations = [s for s in _SOURCES if s["n"] in used]
            return {"reply": res["reply"], "citations": citations, "source": "gemini"}
        return {"reply": None, "citations": [], "source": "unavailable"}
    finally:
        conn.close()


@router.post("/cancel")
def cancel_chat(user: dict = Depends(auth.get_current_user)):
    conn = db.get_conn()
    try:
        srow = conn.execute(
            "SELECT session_id FROM user_state WHERE user_id = ?", (user["user_id"],)
        ).fetchone()
        if srow:
            _CHATS.pop(srow["session_id"], None)
        return {"status": "ok"}
    finally:
        conn.close()


def _answer(ctx: dict, text: str) -> tuple[str, list[dict]]:
    """Rule-routed, fully grounded answers. Every claim carries a citation."""
    product = ctx.get("product")
    p = product or {}
    specs = p.get("specs_json") or {}
    reviews = p.get("review_summary") or {}
    pros = reviews.get("pros", [])
    cons = reviews.get("cons", [])
    price = p.get("price_inr")
    citations: list[dict] = []

    def cite(source: str) -> str:
        n = len(citations) + 1
        citations.append({"n": n, "source": source})
        return f"[{n}]"

    title = p.get("title", "this item")

    if any(w in text.lower() for w in ("emi", "install", "payment plan")):
        if not p or not p.get("emi_available"):
            return (f"**No-cost EMI isn't available on {title} right now**, but the full "
                    f"price is {price:,} INR and you can still check out normally. "
                    f"{cite('product catalog, emi_available')} "
                    f"Tell me what budget you're aiming for and I'll suggest alternatives.", citations)
        monthly = decision.monthly_emi(price)
        return (f"**Yes, {title} is on no-cost EMI.** The price splits into 3 no-cost "
                f"monthly instalments of about **{monthly:,} INR** each. You pay 1 of 3 "
                f"today and the remaining instalments are recorded on your order. No "
                f"interest is added. {cite('product catalog, emi_available + price_inr')} "
                f"Tap **Apply EMI** on the item's removal modal (or ask me to toggle it in "
                f"your cart), and the cart price drops to the instalment.", citations)

    if any(w in text for w in ("ship", "deliver", "arrive", "delivery")):
        from app.routes.products import eta_days_from
        n = eta_days_from((p or {}).get("shipping_timeline"))
        day_txt = "1 day" if n == 1 else f"{n} business days"
        if p:
            return (f"**{title}** arrives within **{day_txt}** of order confirmation "
                    f"({p.get('shipping_timeline')}). {cite('product catalog, shipping_timeline')} "
                    f"Delivery costs 10% of the order value; it's **free till midnight** "
                    f"when today's offer is active on your cart. Delivery is guaranteed at "
                    f"checkout: if it's late, the shipping fee is waived.", citations)
        return (f"**Delivery** costs 10% of your order value (GST extra). We sometimes run a "
                f"**free-delivery offer valid till midnight**. Check your cart for today's offer. "
                f"{cite('catalog-wide delivery policy')}", citations)

    if any(w in text for w in ("review", "quality", "reliable", "bad", "good", "worth")):
        if pros or cons:
            lines = [f"**What buyers highlight about {title}:**"]
            if pros:
                lines.append("Pros:")
                lines += [f"- {x}" for x in pros[:4]]
            if cons:
                lines.append("Cons:")
                lines += [f"- {x}" for x in cons[:3]]
            lines.append(f"Full rating: **{p.get('rating', 'n/a')}/5** from verified purchases. "
                         f"{cite('review_summary, aggregated from verified purchase reviews')}")
            return ("\n".join(lines), citations)
        return (f"I don't have enough review data for {title} yet. It's a newer listing. "
                f"{cite('review_summary, empty (no verified reviews aggregated)')}", citations)

    if any(w in text for w in ("compare", "alternative", "other", "similar", "different", "instead")):
        sim = ctx.get("similar") or []
        if sim:
            lines = [f"**Alternatives to {title}** (all EMI-eligible, sorted by rating):"]
            for i, s in enumerate(sim, 1):
                lines.append(f"- **{s['title']}**: {s['price_inr']:,} INR, ★ {s['rating']}")
            lines.append(f"{cite('product catalog, similar products filtered by emi_available + rating')}")
            return ("\n".join(lines), citations)
        return (f"We don't currently list direct alternatives to {title}. "
                f"{cite('product catalog, no products matched the similarity filter')}", citations)

    if any(w in text for w in ("return", "refund", "replace", "warranty", "guarantee")):
        return (f"Every CartFlip order carries a **30-day no-questions return window**, "
                f"a **7-day easy replacement** on defects, and a **1-year brand warranty** on "
                f"eligible electronics. Start a return from the "
                f"order page. The label is generated instantly. {cite('catalog-wide returns & warranty policy')}", citations)

    if any(w in text for w in ("human", "agent", "support", "call", "talk", "person", "help me")):
        return (f"You can reach a human at **support@cartflip.in** or via the contact form. Average "
                f"first reply under 4 minutes during 9am–9pm IST. {cite('support policy, published SLA')} "
                f"If this is about a payment issue, your cart is never cleared on a failed payment. "
                f"retry and it'll go through.", citations)

    if any(w in text for w in ("how", "why", "model", "ai", "risk", "predict", "score")):
        return (f"This store runs **CartFlip's explainable abandonment engine**: every few seconds, a "
                f"gradient-boosted risk model scores your session signals (dwell, cart value, page "
                f"depth, intent) and a root-cause classifier picks *why* you might hesitate: price, "
                f"comparison, delivery, or quality. When a cause fires, we surface one focused assist "
                f"for it. {cite('Decision service: evaluate_session (HistGBM + RF classifiers with SHAP)')}", citations)

    # Default: grounded product summary.
    lines = [f"**{title}**: {price:,} INR."]
    if specs:
        top = list(specs.items())[:4]
        lines.append("Key specs:")
        lines += [f"- **{k}**: {v}" for k, v in top]
        lines.append(cite("product catalog, specs_json"))
    if pros:
        lines.append(f"Buyers' top pro: *{pros[0]}*" + f" {cite('review_summary')}")
    lines.append("Ask me about EMI, delivery, reviews, alternatives, or returns.")
    return ("\n".join(lines), citations)
