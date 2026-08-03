import { useEffect, useState } from "react";
import { api } from "../api";

function deliveryDate(etaDays) {
  const d = new Date();
  d.setDate(d.getDate() + (etaDays || 3));
  return d.toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short" });
}

export default function DeliveryModal({ sku, title, onClose }) {
  const [d, setD] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    api(`/products/${sku}/delivery`)
      .then((r) => { if (!cancelled) setD(r.details); })
      .catch(() => { if (!cancelled) setD(null); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [sku]);

  const eta = d ? deliveryDate(d.eta_days) : "";

  return (
    <div className="dl-overlay" onClick={onClose}>
      <div className="dl-modal" onClick={(e) => e.stopPropagation()}>
        <div className="dl-header">
          <div>
            <div className="dl-kicker">Delivery &amp; Seller details</div>
            <div className="dl-title">{title}</div>
          </div>
          <button className="dl-close" onClick={onClose} aria-label="Close">×</button>
        </div>

        {loading && (
          <div className="dl-body">
            <div className="chat-shimmer chat-shimmer-1" />
            <div className="chat-shimmer chat-shimmer-2" />
            <div className="chat-shimmer chat-shimmer-3" />
          </div>
        )}

        {!loading && !d && (
          <div className="dl-body">
            <p className="dl-empty">Couldn't load delivery details. Try again in a moment.</p>
          </div>
        )}

        {!loading && d && (
          <div className="dl-body">
            {/* ── Primary: the delivery promise, as a timeline ── */}
            <div className="dl-promise">
              <div className="dl-promise-head">
                <span className="icon dl-promise-icon">local_shipping</span>
                <div>
                  <div className="dl-promise-title">{d.shipping_timeline}</div>
                  <div className="dl-promise-sub">
                    {d.seller.delivery_partner} · {d.seller.on_time_rate}% of {d.seller.shop} orders arrive on time
                  </div>
                </div>
              </div>
              <div className="dl-date">
                <div className="dl-date-main">Delivered by <span className="dl-date-strong">{eta}</span></div>
                <div className="dl-date-sub">
                  Arrives within {d.eta_days} day{d.eta_days === 1 ? "" : "s"} of your order
                </div>
              </div>
            </div>

            {/* ── Seller: text-forward row, like a real product page ── */}
            <div className="dl-seller">
              <div className="dl-seller-row">
                <span className="dl-seller-soldby">Sold by <strong>{d.seller.name}</strong></span>
                <span className="dl-seller-chip">★ {d.seller.rating} <span className="dl-seller-chip-sub">avg over {d.seller.products} products</span></span>
              </div>
              <div className="dl-seller-sub">
                <span className="icon">location_on</span> {d.seller.location}
                <span className="dl-seller-dot">·</span> {d.seller.shop}
                <span className="dl-seller-dot">·</span> {d.seller.tenure_years} yrs on CartFlip
              </div>
            </div>

            {/* ── Quick facts: inline chips, not stat cards ── */}
            <div className="dl-chips">
              <span className="dl-chip">{d.return_days}-day returns</span>
              <span className="dl-chip">{d.replacement_days}-day replacement</span>
              <span className="dl-chip">COD available</span>
              <span className="dl-chip">1-yr warranty</span>
              <span className="dl-chip">Express delivery</span>
              <span className="dl-chip">{d.dispatch_timeline.toLowerCase()}</span>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
