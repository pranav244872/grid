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
            {/* ── Primary Hero: Horizontal Delivery Timeline ── */}
            <div className="dl-timeline-card">
              <div className="dl-timeline-head">
                <span className="icon dl-truck-icon">local_shipping</span>
                <div>
                  <div className="dl-promise-title">{d.shipping_timeline}</div>
                  <div className="dl-promise-sub">
                    Fulfilled by {d.seller.delivery_partner} · {d.seller.on_time_rate}% on-time delivery rate
                  </div>
                </div>
              </div>

              <div className="dl-timeline">
                <div className="dl-timeline-step done">
                  <div className="dl-node" />
                  <div className="dl-node-label">Order Placed</div>
                  <div className="dl-node-sub">Today</div>
                </div>
                <div className="dl-timeline-bar active" />
                <div className="dl-timeline-step active">
                  <div className="dl-node" />
                  <div className="dl-node-label">Dispatch</div>
                  <div className="dl-node-sub">{d.dispatch_timeline || "Within 24h"}</div>
                </div>
                <div className="dl-timeline-bar" />
                <div className="dl-timeline-step target">
                  <div className="dl-node" />
                  <div className="dl-node-label">Est. Delivery</div>
                  <div className="dl-node-sub">{eta}</div>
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
