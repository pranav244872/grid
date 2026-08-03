import { useEffect, useState } from "react";
import { useParams, Link } from "react-router-dom";
import { api, fmtINR, setPriceAlert, minVisible, removePreview, removeCartItem } from "../api";
import { useCart } from "../components/CartProvider";
import ChatPanel from "../components/ChatPanel";
import { useSession } from "../components/SessionState";
import Stars from "../lib/stars";

function RatingBars({ sku, rating, reviewCount }) {
  // Deterministic pseudo-distribution so the bars look real but stable per SKU.
  const h = (sku || "").split("").reduce((a, c) => a + c.charCodeAt(0), 0);
  const p5 = Math.max(35, Math.min(82, Math.round(15 + rating * 13) + (h % 7)));
  const p4 = Math.max(10, Math.round((100 - p5) * 0.55) + (h % 4));
  const p3 = Math.max(5, Math.round((100 - p5 - p4) * 0.5));
  const p2 = Math.max(2, Math.round((100 - p5 - p4 - p3) * 0.6));
  const p1 = Math.max(1, 100 - p5 - p4 - p3 - p2);
  const levels = [
    { stars: 5, pct: p5 },
    { stars: 4, pct: p4 },
    { stars: 3, pct: p3 },
    { stars: 2, pct: p2 },
    { stars: 1, pct: p1 },
  ];
  return (
    <div className="pd-barlist">
      {levels.map((l) => (
        <div className="pd-bar-row" key={l.stars}>
          <span className="pd-bar-label">{l.stars} ★</span>
          <div className="pd-bar-track">
            <div className="pd-bar-fill" style={{ width: `${l.pct}%` }} />
          </div>
          <span className="pd-bar-count">{Math.round((reviewCount * l.pct) / 100)}</span>
        </div>
      ))}
    </div>
  );
}

function SpecTable({ specs }) {
  if (!specs || specs.length === 0) return null;
  return (
    <section className="pd-card">
      <h2 className="pd-card-title">Specifications</h2>
      {specs.map((g) => (
        <div className="pd-spec-group" key={g.group}>
          <h3 className="pd-spec-group-title">{g.group}</h3>
          <table className="pd-spec-table">
            <tbody>
              {g.items.map((it, i) => (
                <tr key={i}>
                  <td className="pd-spec-label">{it.label}</td>
                  <td className="pd-spec-value">{it.value}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ))}
    </section>
  );
}

function ReviewsSection({ p }) {
  const reviews = p.reviews || [];
  const rs = p.review_summary || {};
  return (
    <section className="pd-card">
      <h2 className="pd-card-title">Ratings &amp; Reviews</h2>
      <div className="pd-reviews-grid">
        <div className="pd-reviews-summary">
          <div className="pd-big-rating">{p.rating}<span>/5</span></div>
          <Stars rating={p.rating} size={17} />
          <div className="pd-review-count">{p.review_count.toLocaleString("en-IN")} ratings</div>
          {rs.overall && <div className="pd-review-overall">“{rs.overall}”</div>}
          <RatingBars sku={p.sku_id} rating={p.rating} reviewCount={p.review_count} />
          <div className="pd-verified-note">
            <span className="pd-verified-tick">✓</span> All from verified buyers
          </div>
        </div>
        <div className="pd-reviews-list">
          {rs.pros?.length > 0 && (
            <div className="pd-rc-card pd-rc-good">
              <strong><span className="pd-rc-mark">+</span> Most helpful positive review</strong>
              <ul>{rs.pros.map((pr, i) => <li key={i}>{pr}</li>)}</ul>
            </div>
          )}
          {rs.cons?.length > 0 && (
            <div className="pd-rc-card pd-rc-bad">
              <strong><span className="pd-rc-mark">−</span> Most helpful critical review</strong>
              <ul>{rs.cons.map((c, i) => <li key={i}>{c}</li>)}</ul>
            </div>
          )}
          {reviews.map((r) => (
            <div className="pd-review" key={r.id}>
              <div className="pd-review-head">
                <div className="pd-review-avatar">{r.author[0]}</div>
                <div>
                  <div className="pd-review-author">{r.author}</div>
                  {r.verified && <span className="pd-verified-note"><span className="pd-verified-tick">✓</span> Certified Buyer</span>}
                </div>
                <time className="pd-review-date">{new Date(r.date + "T00:00:00").toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" })}</time>
              </div>
              <div className="pd-review-title">
                <Stars rating={r.rating} size={12} /> <strong>{r.title}</strong>
              </div>
              <p className="pd-review-text">{r.text}</p>
              <div className="pd-review-helpful">{r.helpful} people found this useful</div>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}

const CATEGORY_FALLBACKS = {
  "Mobiles & Smartphones": "https://images.unsplash.com/photo-1511707171634-5f897ff02aa9?w=600&auto=format&fit=crop",
  "Laptops & Computers": "https://images.unsplash.com/photo-1517336714731-489689fd1ca8?w=600&auto=format&fit=crop",
  "Audio & Headphones": "https://images.unsplash.com/photo-1505740420928-5e560c06d30e?w=600&auto=format&fit=crop",
  "Smartwatches & Wearables": "https://images.unsplash.com/photo-1523275335684-37898b6baf30?w=600&auto=format&fit=crop",
  "Home Electronics & TVs": "https://images.unsplash.com/photo-1593784991095-a205069470b6?w=600&auto=format&fit=crop",
  "Fashion & Sneakers": "https://images.unsplash.com/photo-1542291026-7eec264c27ff?w=600&auto=format&fit=crop",
  "Cameras & Gaming": "https://images.unsplash.com/photo-1606813907291-d86efa9b94db?w=600&auto=format&fit=crop",
  "Home & Kitchen Appliances": "https://images.unsplash.com/photo-1556911220-e15b29be8c8f?w=600&auto=format&fit=crop",
  "Books & Stationery": "https://images.unsplash.com/photo-1544716278-ca5e3f4abd8c?w=600&auto=format&fit=crop",
  "Sports & Fitness": "https://images.unsplash.com/photo-1517838277536-f5f99be501cd?w=600&auto=format&fit=crop"
};

function getCategoryFallback(cat) {
  return CATEGORY_FALLBACKS[cat] || "https://images.unsplash.com/photo-1526170375885-4d8ecf77b99f?w=600&auto=format&fit=crop";
}

function SimCard({ s }) {
  const monthly = Math.round(s.price_inr / 3);
  const fallback = getCategoryFallback(s.category);
  const [imgSrc, setImgSrc] = useState(s.image_url || fallback);

  useEffect(() => {
    setImgSrc(s.image_url || fallback);
  }, [s.image_url, s.category]);

  return (
    <Link to={`/product/${s.sku_id}`} className="pd-sim-card">
      <div className="pd-sim-img">
        <img
          src={imgSrc}
          alt={s.title}
          loading="lazy"
          onError={() => setImgSrc(fallback)}
        />
        {s.emi_available === 1 && <span className="pd-sim-emi">EMI {fmtINR(monthly)}/mo</span>}
      </div>
      <div className="pd-sim-body">
        <div className="pd-sim-brand">{s.brand}</div>
        <div className="pd-sim-title">{s.title}</div>
        <div className="pd-sim-row">
          <span className="pd-sim-price">{fmtINR(s.price_inr)}</span>
          <span className="pd-sim-rating"><span className="icon pd-star-filled">star</span> {s.rating}</span>
        </div>
      </div>
    </Link>
  );
}

function useProductImages(sku_id, defaultUrl, category) {
  const fallback = getCategoryFallback(category);
  const [images, setImages] = useState([defaultUrl || fallback]);

  useEffect(() => {
    if (!sku_id) return;
    const candidates = [1, 2, 3, 4, 5].map((i) => `/product_images/${sku_id}/${i}.jpg`);
    const valid = [];
    let cancelled = false;

    const probeNext = (idx) => {
      if (idx >= candidates.length || cancelled) {
        if (!cancelled) {
          setImages(valid.length > 0 ? valid : [defaultUrl || fallback]);
        }
        return;
      }
      const img = new Image();
      img.onload = () => {
        if (!cancelled) {
          valid.push(candidates[idx]);
          probeNext(idx + 1);
        }
      };
      img.onerror = () => {
        if (!cancelled) {
          probeNext(idx + 1);
        }
      };
      img.src = candidates[idx];
    };

    probeNext(0);

    return () => {
      cancelled = true;
    };
  }, [sku_id, defaultUrl, category]);

  return images;
}

function ProductSkeleton() {
  return (
    <div className="page pd-page pd-skeleton-page">
      <div className="chat-shimmer" style={{ width: "220px", height: "14px", marginBottom: "24px", borderRadius: "6px" }} />
      <div className="pd-top">
        <div className="pd-gallery">
          <div className="pd-hero-wrap">
            <div className="chat-shimmer" style={{ width: "100%", aspectRatio: "1/1", borderRadius: "28px" }} />
          </div>
        </div>
        <div className="pd-info">
          <div className="chat-shimmer" style={{ width: "70px", height: "12px", marginBottom: "12px", borderRadius: "4px" }} />
          <div className="chat-shimmer" style={{ width: "90%", height: "32px", marginBottom: "16px", borderRadius: "8px" }} />
          <div className="chat-shimmer" style={{ width: "140px", height: "16px", marginBottom: "24px", borderRadius: "6px" }} />
          <div className="chat-shimmer" style={{ width: "180px", height: "40px", marginBottom: "32px", borderRadius: "8px" }} />
          <div className="chat-shimmer" style={{ width: "100%", height: "52px", borderRadius: "9999px" }} />
        </div>
      </div>
    </div>
  );
}

export default function Product() {
  const { sku } = useParams();
  const [p, setP] = useState(null);
  const [inCart, setInCart] = useState(false);
  const [cartQty, setCartQty] = useState(0);
  const [adding, setAdding] = useState(false);
  const [activeImgIndex, setActiveImgIndex] = useState(0);
  const [offersOpen, setOffersOpen] = useState(false);
  const [chat, setChat] = useState(null);
  const [alertOpen, setAlertOpen] = useState(false);
  const [alertTarget, setAlertTarget] = useState("");
  const [alertDone, setAlertDone] = useState(false);
  const [deliveryLoading, setDeliveryLoading] = useState(false);
  const { count: cartCount, refresh: refreshCart } = useCart();
  const { openDelivery, openRemoveModal, setRemoveLoading } = useSession();

  // Delivery Learn More: an intervention for this epoch means the button is NOT
  // an intervention trigger — it opens the delivery details modal directly.
  // Only with no intervention yet does the click act as the RC_DELIVERY trigger
  // (backend decides; the toast then pops via WS).
  const learnMoreDelivery = async () => {
    try {
      const res = await api(`/products/${sku}/delivery_info`, { method: "POST" });
      if (!res?.triggered) {
        openDelivery(sku, p?.title || sku);
      }
    } catch (e) {
      openDelivery(sku, p?.title || sku);
    }
  };

  useEffect(() => {
    window.scrollTo(0, 0);
    setActiveImgIndex(0);
    api(`/products/${sku}`).then(setP).catch(() => {});
    api("/cart").then((c) => {
      const item = c.items?.find((i) => i.sku_id === sku);
      if (item) {
        setInCart(true);
        setCartQty(item.qty);
      } else {
        setInCart(false);
        setCartQty(0);
      }
    }).catch(() => {});
  }, [sku]);

  useEffect(() => {
    let beats = 0;
    const sendBeat = async () => {
      beats += 1;
      console.log(
        `%c[Heartbeat 💓]%c beat #${beats} (${beats * 10}s dwell) for ${sku}`,
        "background: #ec4899; color: #fff; font-weight: bold; padding: 2px 6px; border-radius: 4px;",
        "color: #db2777; font-weight: 500;"
      );
      try {
        const res = await api(`/products/${sku}/heartbeat`, { method: "POST" });
        if (res.evaluated) {
          console.log(
            `%c[Heartbeat 🎯]%c dwell crossed 50s — decisive evaluation fired (epoch ${res.epoch})`,
            "background: #5433eb; color: #fff; font-weight: bold; padding: 2px 6px; border-radius: 4px;",
            "color: #1e1b4b;"
          );
        }
        if (res.frozen) {
          console.log(
            `%c[CartFlip ML 💤]%c Epoch ${res.epoch} closed — 120s window completed. Beats still logged.`,
            "background: #6b7280; color: #fff; font-weight: bold; padding: 2px 6px; border-radius: 4px;",
            "color: #9ca3af;"
          );
        }
      } catch (e) { /* fail-open */ }
    };
    const id = setInterval(sendBeat, 10000);
    return () => clearInterval(id);
  }, [sku]);

  const add = async () => {
    setAdding(true);
    try {
      await api("/cart/add", { method: "POST", body: { sku_id: sku } });
      setInCart(true);
      setCartQty((q) => q + 1);
      refreshCart();
    } catch (e) { /* fail-open */ }
    setAdding(false);
  };

  const remove = async () => {
    // Gate full-line removals (qty 1 → 0) through the RC_PRICE preview; the
    // modal blocks the removal and only deletes on resolution. When the
    // preview yields no modal, the remove still evaluates normally
    // (skip_eval=false) so the epoch's single intervention can fire on it.
    if (cartQty === 1) {
      setRemoveLoading(true);
      try {
        const r = await minVisible(removePreview(sku));
        if (r.modal) {
          openRemoveModal(r.modal, () => {
            refreshCart();
            api("/cart").then((c) => {
              const it = c.items?.find((i) => i.sku_id === sku);
              setInCart(!!it);
              setCartQty(it ? it.qty : 0);
            }).catch(() => {});
          });
          return;
        }
        await removeCartItem(sku, false);
        setCartQty(0);
        setInCart(false);
        refreshCart();
        return;
      } catch (e) { /* fall through */ }
      finally { setRemoveLoading(false); }
    }
    try {
      await api("/cart/remove", { method: "POST", body: { sku_id: sku } });
      setCartQty((q) => {
        const next = q - 1;
        if (next <= 0) setInCart(false);
        return Math.max(0, next);
      });
      refreshCart();
    } catch (e) { /* fail-open */ }
  };

  const doAlert = async () => {
    const t = parseFloat(alertTarget);
    if (!Number.isFinite(t) || t <= 0) return;
    await setPriceAlert(sku, t).catch(() => {});
    setAlertDone(true);
  };

  const productImages = useProductImages(p?.sku_id, p?.image_url, p?.category);

  if (!p) return <ProductSkeleton />;

  const similar = p.similar_products || [];
  const monthly = Math.round(p.price_inr / 3);
  const fallback = getCategoryFallback(p.category);
  const currentHeroImg = productImages[activeImgIndex] || productImages[0] || p.image_url || fallback;

  return (
    <div className="page pd-page">
      <nav className="pd-crumb">
        <Link to="/">Home</Link>
        <span className="pd-crumb-sep">/</span>
        <Link to={`/?category=${encodeURIComponent(p.category)}`}>{p.category}</Link>
        <span className="pd-crumb-sep">/</span>
        <span className="pd-crumb-here">{p.title}</span>
      </nav>

      <div className="pd-top">
        {/* ── Gallery ── */}
        <div className="pd-gallery">
          <div className="pd-hero">
            <img
              src={currentHeroImg}
              alt={p.title}
              onError={(e) => { e.target.src = fallback; }}
            />
            {p.emi_available === 1 && <span className="pd-hero-emi">No-cost EMI</span>}
          </div>
          {productImages.length > 1 && (
            <div className="pd-thumbs">
              {productImages.map((img, idx) => (
                <button
                  key={idx}
                  className={`pd-thumb ${activeImgIndex === idx ? "active" : ""}`}
                  onClick={() => setActiveImgIndex(idx)}
                >
                  <img src={img} alt={`${p.title} view ${idx + 1}`} />
                </button>
              ))}
            </div>
          )}
          <div className="pd-assured">
            <span className="pd-assured-badge">Assured</span>
            <span>Delivery &amp; return protection · 7-day easy replacement</span>
          </div>
        </div>

        {/* ── Buy box ── */}
        <div className="pd-buybox">
          <h1 className="pd-title">{p.title}</h1>

          <div className="pd-rate-row">
            <span className="pd-rate-pill">{p.rating} ★</span>
            <Stars rating={p.rating} size={14} />
            <span className="pd-rate-count">{p.review_count.toLocaleString("en-IN")} ratings</span>
          </div>

          <div className="pd-price-row">
            <span className="pd-price">{fmtINR(p.price_inr)}</span>
            {p.emi_available === 1 && <span className="pd-emi-chip">EMI from {fmtINR(monthly)}/mo</span>}
          </div>

          {/* ── Available Offers (accordion — logs view_offers on expand) ── */}
          <div className="pd-offers-accordion">
            <button
              className={`pd-offers-toggle ${offersOpen ? "open" : ""}`}
              onClick={() => {
                if (!offersOpen) {
                  api(`/products/${sku}/view_offers`, { method: "POST" }).catch(() => {});
                }
                setOffersOpen((v) => !v);
              }}
            >
              <span className="pd-offers-toggle-left">
                <span className="icon" style={{ fontSize: 18, color: "var(--color-shop-violet)" }}>local_offer</span>
                <span>Available Offers</span>
              </span>
              <span className={`icon pd-offers-chevron ${offersOpen ? "open" : ""}`}>expand_more</span>
            </button>
            {offersOpen && (
              <div className="pd-offers-body">
                {p.emi_available === 1 && (
                  <div className="pd-offer"><span className="pd-off-icon">₹</span> No Cost EMI starting {fmtINR(monthly)}/mo — split into 3 interest-free payments</div>
                )}
                <div className="pd-offer"><span className="pd-off-icon">%</span> 10% instant discount with HDFC Bank Credit Card (max ₹1,500)</div>
                <div className="pd-offer"><span className="pd-off-icon">₹</span> ₹1,500 off on UPI payments above ₹10,000</div>
                <div className="pd-offer"><span className="pd-off-icon">↻</span> Exchange offer: Up to ₹5,000 off when you trade in your old device</div>
                <div className="pd-offer"><span className="pd-off-icon">🏦</span> Bajaj Finserv No Cost EMI on orders above ₹3,000</div>
              </div>
            )}
          </div>

          {/* ── Delivery & Returns ── */}
          <div className="pd-delivery-section">
            <div className="pd-svc-row">
              <span className="icon pd-svc-icon">local_shipping</span>
              <div style={{ flex: 1 }}>
                <div className="pd-svc-title">{p.shipping_timeline}</div>
                <div className="pd-svc-sub">Free delivery · Cash on Delivery · Easy 30-day returns</div>
              </div>
              <button
                className="pd-delivery-learn-more"
                onClick={() => {
                  setDeliveryLoading(true);
                  setTimeout(() => {
                    learnMoreDelivery();
                    setDeliveryLoading(false);
                  }, 280);
                }}
                disabled={deliveryLoading}
              >
                {deliveryLoading ? (
                  <span className="btn-spin" style={{ width: 14, height: 14 }} />
                ) : (
                  <>
                    <span>Details</span>
                    <span className="icon" style={{ fontSize: 16 }}>chevron_right</span>
                  </>
                )}
              </button>
            </div>
            <div className="pd-svc-row">
              <span className="icon pd-svc-icon">shield</span>
              <div>
                <div className="pd-svc-title">1 year brand warranty</div>
                <div className="pd-svc-sub">Extended protection available at checkout</div>
              </div>
            </div>
          </div>

          <div className="pd-actions">
            {inCart ? (
              <>
                <div className="pd-stepper">
                  <button className="pd-step-btn" onClick={remove} aria-label="decrease">−</button>
                  <span className="pd-step-count">{cartQty}</span>
                  <button className="pd-step-btn" onClick={add} aria-label="increase">+</button>
                </div>
                <Link to="/cart" className="pd-btn-ghost">View Cart</Link>
              </>
            ) : (
              <button className="pd-btn-cta" onClick={add} disabled={adding}>
                {adding ? "Adding…" : "Add to Cart"}
              </button>
            )}
            <button
              className="pd-ai-ask-pill"
              title="Ask CartFlip AI assistant about specifications, warranty, or fit"
              onClick={() => setChat({ mode: "product", skuId: sku, title: p.title })}
            >
              <span className="icon pd-sparkle-icon">auto_awesome</span>
              <span>Ask AI</span>
            </button>
          </div>
        </div>
      </div>

      {/* ── Highlights ── */}
      <section className="pd-card">
        <h2 className="pd-card-title">Highlights</h2>
        <ul className="pd-highlights">
          <li>{p.description}</li>
          <li>Rated {p.rating}/5 by {p.review_count.toLocaleString("en-IN")} verified buyers</li>
          <li>{p.brand} · {p.category}</li>
          <li>{p.emi_available === 1 ? "No-cost EMI — split this purchase across 3 months" : "Attractive offers available at checkout"}</li>
          <li>{p.shipping_timeline} with easy 30-day replacement policy</li>
        </ul>
      </section>

      {/* ── Description ── */}
      <section className="pd-card">
        <h2 className="pd-card-title">Description</h2>
        <p className="pd-desc">{p.title}. {p.description} Backed by a {p.brand} brand warranty, this product is built for reliability and everyday performance.</p>
      </section>

      <SpecTable specs={p.specs || []} />
      <ReviewsSection p={p} />

      {similar.length > 0 && (
        <section className="pd-similar">
          <h2 className="pd-card-title">Similar products</h2>
          <div className="pd-sim-grid">
            {similar.map((s) => <SimCard key={s.sku_id} s={s} />)}
          </div>
        </section>
      )}

      {chat && (
        <ChatPanel mode={chat.mode} skuId={chat.skuId} title={chat.title}
          onClose={() => setChat(null)} />
      )}
    </div>
  );
}
