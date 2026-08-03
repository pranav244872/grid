import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, fmtINR, cartTotal, minVisible, removePreview, removeCartItem } from "../api";
import { useCart } from "../components/CartProvider";
import InterventionPanel from "../components/InterventionPanel";
import PaymentModal from "../components/PaymentModal";
import ChatPanel from "../components/ChatPanel";
import { useSession } from "../components/SessionState";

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
  const emiOn = item.emi_enabled === 1 && item.emi_price_inr != null;
  const unitNow = emiOn ? item.emi_price_inr : item.price_inr;
  return (
    <article className="ct-line">
      <Thumb item={item} />
      <div className="ct-info">
        <div className="ct-brand">{item.brand}</div>
        <Link to={`/product/${item.sku_id}`} className="ct-title">{item.title}</Link>
        <div className="ct-meta">
          <span className="ct-ship-badge"><span className="icon">local_shipping</span> {item.shipping_timeline}</span>
          {item.emi_available === 1 && <span className="ct-emi">EMI {fmtINR(item.emi_installment)}/mo</span>}
        </div>
      </div>
      <div className="ct-actions-col">
        <div className="ct-stepper">
          <button className="ct-step-btn" onClick={() => onRemove(item.sku_id)} aria-label="remove one">−</button>
          <span className="ct-qty">{item.qty}</span>
          <button className="ct-step-btn" onClick={() => onAdd(item.sku_id)} aria-label="add one">+</button>
        </div>
      </div>
      <div className="ct-price">
        <div className="ct-price-now">
          {emiOn && <span className="ct-price-old">{fmtINR(item.price_inr * item.qty)}</span>}
          {fmtINR(unitNow * item.qty)}
        </div>
        {item.qty > 1 && <div className="ct-price-each">{fmtINR(unitNow)} each</div>}
        {emiOn && <div className="ct-emi-note">EMI · 1 of 3 instalments today</div>}
      </div>
    </article>
  );
}

function CartSkeleton() {
  return (
    <div className="page ct-page" aria-busy="true" aria-label="Loading your shopping bag">
      <nav className="ct-crumb"><span className="skl skl-crumb" /></nav>
      <header className="ct-head">
        <div className="ct-skl-title-wrap">
          <span className="skl skl-head" />
          <span className="skl skl-sub" />
        </div>
        <span className="skl skl-count" />
      </header>
      <div className="ct-layout">
        <div className="ct-main-col">
          <div className="ct-skl-list">
            {[0, 1].map((n) => (
              <div key={n} className="ct-skl-line">
                <span className="skl ct-skl-thumb" />
                <div className="ct-skl-info">
                  <span className="skl ct-skl-1" />
                  <span className="skl ct-skl-2" />
                  <span className="skl ct-skl-3" />
                </div>
                <span className="skl ct-skl-price" />
              </div>
            ))}
          </div>
        </div>
        <aside className="ct-side">
          <div className="ct-skl-card">
            <span className="skl ct-skl-1" />
            <span className="skl ct-skl-2" />
            <span className="skl ct-skl-3" />
            <span className="skl ct-skl-total" />
            <span className="skl ct-skl-btn" />
          </div>
        </aside>
      </div>
    </div>
  );
}

export default function Cart() {
  const [cart, setCart] = useState(null);
  const [orderId, setOrderId] = useState(null);
  const [payOpen, setPayOpen] = useState(false);
  const [error, setError] = useState("");
  const [anchorProduct, setAnchorProduct] = useState(null);
  const [chat, setChat] = useState(null); // { mode, skuId, title }
  const { refresh: refreshCart } = useCart();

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
    // Full-line removals go through the RC_PRICE gate: if the verdict blocks,
    // a modal opens and the item is NOT deleted until it resolves. skip_eval
    // is only set when a modal was shown (its evaluation already ran); a plain
    // remove must re-evaluate so the epoch's single intervention can still fire.
    const line = cart?.items?.find((i) => i.sku_id === sku);
    let previewed = false;
    if (line && line.qty === 1) {
      setRemoveLoading(true);
      try {
        const r = await minVisible(removePreview(sku));
        if (r.modal) {
          previewed = true;
          openRemoveModal(r.modal, load);
          return;
        }
      } catch (e) { /* fall through to a plain remove */ }
      finally { setRemoveLoading(false); }
    }
    await removeCartItem(sku, previewed).catch(() => {});
    load();
  };
  const onOrderPlaced = (r) => {
    setOrderId(r.order_id);
    load();
  };
  const openChat = (mode, skuId, title) => setChat({ mode, skuId, title });
  const { openDelivery, openRemoveModal, setRemoveLoading } = useSession();

  if (orderId) {
    return (
      <div className="page ct-page">
        <div className="ct-success">
          <svg className="pay-check ct-check" viewBox="0 0 52 52">
            <circle cx="26" cy="26" r="24" fill="none" />
            <path fill="none" d="M14 27l8 8 16-16" />
          </svg>
          <h2>Order placed successfully</h2>
          <p className="ct-success-id">Order ID: <span className="mono">{orderId}</span></p>
          <p className="ct-success-sub">Thank you for your purchase — a confirmation receipt has been issued.</p>
          <Link to="/" className="ct-btn-cta">Continue Shopping</Link>
        </div>
      </div>
    );
  }

  if (!cart) return <CartSkeleton />;

  return (
    <div className="page ct-page">
      <nav className="ct-crumb">
        <Link to="/" className="ct-crumb-link">
          <span className="icon">arrow_back</span>
          <span>Continue Shopping</span>
        </Link>
      </nav>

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
                  <div className="ct-trust-head">Express Delivery</div>
                  <div className="ct-trust-sub">Insured &amp; Tracked — free with today's offer</div>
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
            <InterventionPanel cart={cart} product={anchorProduct} onOpenChat={openChat}
              onOpenDelivery={openDelivery} onRetryPayment={() => setPayOpen(true)} />
            {cart.delivery_waived && (
              <div className="ct-waiver-strip">
                <span className="icon">local_shipping</span>
                <div>
                  <div className="ct-waiver-head">Free delivery on this order — today only</div>
                  <div className="ct-waiver-sub">Add more to your cart, it stays free. Valid till midnight.</div>
                </div>
              </div>
            )}
            <div className="ct-summary">
              <h3>Order Summary</h3>
              <div className="ct-sum-row"><span>Subtotal ({cart.count} item{cart.count !== 1 ? "s" : ""})</span><span>{fmtINR(cart.item_total ?? cart.subtotal)}</span></div>
              <div className="ct-sum-row"><span>GST (18%)</span><span>{fmtINR(cart.tax_amount)}</span></div>
              <div className="ct-sum-row">
                <span>Delivery</span>
                {cart.delivery_waived ? (
                  <span className="ct-free"><span className="ct-free-strike">{fmtINR(Math.floor((cart.subtotal || 0) * 0.1 + 0.5))}</span> FREE</span>
                ) : (
                  <span>{fmtINR(cart.delivery_fee)}</span>
                )}
              </div>
              {cart.items.some((i) => i.emi_enabled === 1) && (
                <div className="ct-sum-row ct-sum-emi">
                  <span>EMI plan</span>
                  <span className="ct-emi-note">1 of 3 instalments today</span>
                </div>
              )}
              <div className="ct-sum-divider" />
              <div className="ct-sum-total"><span>Total</span><span>{fmtINR(cart.total ?? cartTotal(cart))}</span></div>

              {error && <div className="ct-error">{error}</div>}
              <button className="ct-btn-cta ct-btn-block" disabled={cart.count === 0} onClick={() => setPayOpen(true)}>
                <span>Proceed to Payment</span>
                <span className="icon">arrow_forward</span>
              </button>
            </div>
          </aside>
        </div>
      )}

      {payOpen && (
        <PaymentModal cart={cart} product={anchorProduct} onSuccess={onOrderPlaced}
          onClose={() => setPayOpen(false)} onOpenChat={openChat} />
      )}
      {chat && (
        <ChatPanel mode={chat.mode} skuId={chat.skuId} title={chat.title}
          onClose={() => setChat(null)} />
      )}
    </div>
  );
}
