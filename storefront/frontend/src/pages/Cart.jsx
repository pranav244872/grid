import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, fmtINR } from "../api";
import { useCart } from "../main";
import { useSession } from "../components/SessionState";
import InterventionPanel from "../components/InterventionPanel";

const FALLBACK_PRODUCT_IMG = "https://images.unsplash.com/photo-1523275335684-37898b6baf30?w=600&auto=format&fit=crop";

function Thumb({ item }) {
  const [imgSrc, setImgSrc] = useState(item.image_url || FALLBACK_PRODUCT_IMG);
  return (
    <Link to={`/product/${item.sku_id}`} className="ct-thumb">
      <img
        src={imgSrc}
        alt={item.title}
        onError={() => setImgSrc(FALLBACK_PRODUCT_IMG)}
      />
    </Link>
  );
}

function CartLine({ item, onAdd, onRemove }) {
  const monthly = Math.round(item.price_inr / 3);
  return (
    <article className="ct-line">
      <Thumb item={item} />
      <div className="ct-info">
        <div className="ct-brand">{item.brand}</div>
        <Link to={`/product/${item.sku_id}`} className="ct-title">{item.title}</Link>
        <div className="ct-meta">
          <span className="ct-ship-badge"><span className="icon">local_shipping</span> {item.shipping_timeline}</span>
          {item.emi_available === 1 && <span className="ct-emi">EMI {fmtINR(monthly)}/mo</span>}
        </div>
      </div>
      <div className="ct-actions-col">
        <div className="ct-stepper">
          <button className="ct-step-btn" onClick={() => onRemove(item.sku_id)} aria-label="remove one">−</button>
          <span className="ct-qty">{item.qty}</span>
          <button className="ct-step-btn" onClick={() => onAdd(item.sku_id)} aria-label="add one">+</button>
        </div>
        <button className="ct-remove" onClick={() => onRemove(item.sku_id)}>
          <span className="icon">delete</span> Remove
        </button>
      </div>
      <div className="ct-price">
        <div className="ct-price-now">{fmtINR(item.price_inr * item.qty)}</div>
        {item.qty > 1 && <div className="ct-price-each">{fmtINR(item.price_inr)} each</div>}
      </div>
    </article>
  );
}

export default function Cart() {
  const [cart, setCart] = useState(null);
  const [orderId, setOrderId] = useState(null);
  const [payment, setPayment] = useState("UPI");
  const [error, setError] = useState("");
  const [anchorProduct, setAnchorProduct] = useState(null);
  const { refresh: refreshCart } = useCart();
  const { refresh: refreshSession } = useSession();

  const load = async () => {
    try {
      const c = await api("/cart");
      setCart(c);
      refreshCart();
      if (c.items?.[0]) {
        api(`/products/${c.items[0].sku_id}`).then(setAnchorProduct).catch(() => {});
      } else {
        setAnchorProduct(null);
      }
    } catch (e) { /* fail-open */ }
  };

  useEffect(() => { load(); }, []);

  const add = async (sku) => {
    await api("/cart/add", { method: "POST", body: { sku_id: sku } }).catch(() => {});
    load();
  };
  const remove = async (sku) => {
    await api("/cart/remove", { method: "POST", body: { sku_id: sku } }).catch(() => {});
    load();
  };
  const checkout = async () => {
    setError("");
    try {
      const r = await api("/cart/checkout", { method: "POST", body: { payment_method: payment } });
      setOrderId(r.order_id);
      load();
    } catch (e) {
      setError(e.message);
    }
  };
  const reset = async () => {
    await api("/cart/reset", { method: "POST" }).catch(() => {});
    load();
    refreshSession();
  };

  if (orderId) {
    return (
      <div className="page ct-page">
        <div className="ct-success">
          <div className="ct-success-tick">✓</div>
          <h2>Order placed successfully</h2>
          <p className="ct-success-id">Order ID: <span className="mono">{orderId}</span></p>
          <p className="ct-success-sub">Thank you for your purchase — a confirmation receipt has been issued.</p>
          <Link to="/" className="ct-btn-cta">Continue Shopping</Link>
        </div>
      </div>
    );
  }

  if (!cart) return <div className="page">Loading…</div>;

  return (
    <div className="page ct-page">
      <header className="ct-head">
        <div>
          <h1 className="ct-title">Shopping Bag</h1>
          <p className="ct-sub">Review your items, select payment method, and complete your purchase.</p>
        </div>
        <span className="ct-sub-count">{cart.count} item{cart.count !== 1 ? "s" : ""}</span>
      </header>

      {cart.items.length === 0 ? (
        <div className="ct-empty">
          <div className="ct-empty-icon"><span className="icon">shopping_bag</span></div>
          <h2>Your shopping bag is empty</h2>
          <p>Explore our catalogue and add items to your cart.</p>
          <Link to="/" className="ct-btn-cta">Browse Products</Link>
        </div>
      ) : (
        <div className="ct-layout">
          <div className="ct-main-col">
            <div className="ct-items">
              {cart.items.map((i) => (
                <CartLine key={i.sku_id} item={i} onAdd={add} onRemove={remove} />
              ))}
            </div>

            <div className="ct-trust-card">
              <div className="ct-trust-item">
                <span className="icon ct-trust-icon">lock</span>
                <div>
                  <div className="ct-trust-head">Secure Checkout</div>
                  <div className="ct-trust-sub">256-Bit SSL Encryption</div>
                </div>
              </div>
              <div className="ct-trust-item">
                <span className="icon ct-trust-icon">local_shipping</span>
                <div>
                  <div className="ct-trust-head">Free Express Shipping</div>
                  <div className="ct-trust-sub">Insured &amp; Tracked Delivery</div>
                </div>
              </div>
              <div className="ct-trust-item">
                <span className="icon ct-trust-icon">published_with_changes</span>
                <div>
                  <div className="ct-trust-head">30-Day Easy Returns</div>
                  <div className="ct-trust-sub">Instant Refund Guarantee</div>
                </div>
              </div>
            </div>
          </div>

          <aside className="ct-side">
            <InterventionPanel cart={cart} product={anchorProduct} onDismiss={load} />
            <div className="ct-summary">
              <h3>Order Summary</h3>
              <div className="ct-sum-row"><span>Subtotal ({cart.count} items)</span><span>{fmtINR(cart.total)}</span></div>
              <div className="ct-sum-row"><span>Delivery</span><span className="ct-free">FREE</span></div>
              <div className="ct-sum-divider" />
              <div className="ct-sum-total"><span>Total</span><span>{fmtINR(cart.total)}</span></div>

              <div className="ct-pay-label">Select Payment Method</div>
              <div className="ct-pay-grid">
                {[
                  { key: "UPI", label: "UPI Instant", icon: "qr_code_2" },
                  { key: "Card", label: "Card", icon: "credit_card" },
                  { key: "COD", label: "Cash on Delivery", icon: "payments" },
                ].map((m) => (
                  <button
                    key={m.key}
                    type="button"
                    className={`ct-pay-pill${payment === m.key ? " on" : ""}`}
                    onClick={() => setPayment(m.key)}
                  >
                    <span className="icon">{m.icon}</span>
                    <span>{m.label}</span>
                  </button>
                ))}
              </div>

              {error && <div className="ct-error">{error}</div>}
              <button className="ct-btn-cta ct-btn-block" disabled={cart.count === 0} onClick={checkout}>
                <span>Place Order</span>
                <span className="icon">arrow_forward</span>
              </button>
              <button className="ct-btn-quiet" onClick={reset}>Reset Session</button>
            </div>
          </aside>
        </div>
      )}
    </div>
  );
}
