import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { fmtINR, respondToIntervention, applyEmi, waiveDelivery, removeCartItem } from "../../api";
import { Cta } from "../widgets/WidgetCard";

const FALLBACK_IMG = "https://images.unsplash.com/photo-1523275335684-37898b6baf30?w=600&auto=format&fit=crop";

function useCountUp(target, run) {
  const [n, setN] = useState(0);
  useEffect(() => {
    if (!run) return;
    let raf;
    const t0 = performance.now();
    const dur = 450;
    const tick = (t) => {
      const k = Math.min((t - t0) / dur, 1);
      const eased = 1 - Math.pow(1 - k, 3);
      setN(Math.round(target * eased));
      if (k < 1) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [run, target]);
  return n;
}

/* ── Blocking removal modal (RC_PRICE removal gate) ──────────────────────
   Shown INSTEAD of a widget when the user tries to remove an item and the
   verdict is RC_PRICE. The item is NOT deleted until the modal resolves:
     - EMI tier     → Apply EMI (interact) → keep item
     - free_delivery→ Claim today's free delivery (interact) → keep item
     - × / backdrop / Remove anyway        → ignore → real remove
   The EMI variant's centerpiece is "The Split": the one-time price visibly
   divides into three month chips with a counting monthly figure. The
   free-delivery variant swaps the price-drop reminder for the waiver claim. */
export default function RemoveModal({ modal, onClose, onResolved }) {
  const navigate = useNavigate();
  const [busy, setBusy] = useState(null); // "clicked_emi" | "claimed_free_delivery" | "remove"
  const primaryRef = useRef(null);
  const isEmi = modal.tier === "emi";
  const monthly = useCountUp(modal.monthly, isEmi);

  useEffect(() => {
    primaryRef.current?.focus();
    const onKey = (e) => { if (e.key === "Escape") resolveRemove(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const resolveRemove = async () => {
    if (busy) return;
    setBusy("remove");
    try {
      await respondToIntervention(modal.intervention_id, "ignore", "removed_anyway",
        { sku_id: modal.sku_id });
    } catch (e) { /* row stays open - sweep resolves */ }
    await removeCartItem(modal.sku_id, true).catch(() => {});
    onResolved();
    onClose();
  };

  const resolveKeep = async (action, fn) => {
    if (busy) return;
    setBusy(action);
    try {
      await fn();
      await respondToIntervention(modal.intervention_id, "interact", action,
        { sku_id: modal.sku_id });
    } catch (e) { /* fail-open: cart is the source of truth */ }
    onResolved();
    onClose();
  };

  const doEmi = async () => {
    await resolveKeep("clicked_emi", () => applyEmi(modal.sku_id));
    navigate("/cart");
  };
  // The waiver claim flips the row itself (action = claimed_free_delivery) -
  // respondToIntervention below would double-log, so the claim call carries
  // the interact and resolveKeep only handles the keep-path.
  const doWaive = async () => {
    if (busy) return;
    setBusy("claimed_free_delivery");
    try {
      await waiveDelivery(modal.intervention_id, "claimed_free_delivery");
    } catch (e) { /* fail-open */ }
    onResolved();
    onClose();
  };

  return (
    <div className="rm-overlay" onClick={resolveRemove}>
      <div className="rm-modal" role="dialog" aria-modal="true"
        aria-label={isEmi ? "Split the price into EMIs" : "Keep it with free delivery"}
        onClick={(e) => e.stopPropagation()}>
        <div className="rm-header">
          <div className="rm-kicker">{isEmi ? "One-time price, three breaths" : "One thing before you go"}</div>
          <button className="rm-close" onClick={resolveRemove} aria-label="Close and remove item">×</button>
        </div>

        <div className="rm-product">
          <img className="rm-thumb" src={modal.image_url || FALLBACK_IMG} alt="" />
          <div className="rm-product-info">
            <div className="rm-product-title">{modal.title}</div>
            <div className="rm-product-sub">{modal.brand}</div>
          </div>
        </div>

        {isEmi ? (
          <>
            <div className="rm-split">
              <div className="rm-split-row">
                <span className="rm-split-today">
                  {fmtINR(modal.price_inr)}
                  <span className="rm-split-slash" aria-hidden="true" />
                </span>
                <span className="rm-split-monthly">
                  <span className="rm-split-unit">₹</span>
                  {monthly.toLocaleString("en-IN")}
                  <span className="rm-split-per">/mo</span>
                </span>
              </div>
              <div className="rm-split-tag">no interest · no hidden fees</div>

              <div className="rm-chips" aria-hidden="true">
                {[1, 2, 3].map((m) => (
                  <div className="rm-chip" key={m}>
                    <span className="rm-chip-month">M{m}</span>
                    <span className="rm-chip-amount">₹{modal.monthly.toLocaleString("en-IN")}</span>
                  </div>
                ))}
              </div>
            </div>
            <div className="rm-headline">{modal.headline}</div>
            <div className="rm-body">{modal.body}</div>
          </>
        ) : (
          <>
            <div className="rm-watch">
              <span className="rm-watch-bell"><span className="icon">local_shipping</span></span>
              <div className="rm-watch-txt">
                <div className="rm-watch-price">Free delivery · today only</div>
                <div className="rm-watch-sub">keep the item and the whole order ships free</div>
              </div>
            </div>
            <div className="rm-headline">{modal.headline}</div>
            <div className="rm-body">{modal.body}</div>
          </>
        )}

        <div className="rm-actions">
          {isEmi ? (
            <Cta onClick={doEmi} busy={busy === "clicked_emi"} ref={primaryRef}>Apply EMI</Cta>
          ) : (
            <Cta onClick={doWaive} busy={busy === "claimed_free_delivery"} ref={primaryRef}>Keep it and get free delivery</Cta>
          )}
          <Cta kind="secondary" onClick={resolveRemove} disabled={!!busy}>Remove anyway</Cta>
        </div>
      </div>
    </div>
  );
}
