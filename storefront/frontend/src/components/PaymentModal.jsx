import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { checkoutCart, fmtINR, cartTotal, respondToIntervention } from "../api";

/**
 * Payment modal: method select → processing → success (SVG check + confetti)
 * or failure (declined: cart is safe, retry / support). A failed UPI/Card
 * attempt raises RC_PAYMENT_ISSUE on the backend and returns its
 * intervention_id, which we respond to when the user retries.
 */
export default function PaymentModal({ cart, onSuccess, onFail, onClose, onOpenChat, product }) {
  const [method, setMethod] = useState("UPI");
  const [simulate, setSimulate] = useState(false);
  const [phase, setPhase] = useState("pick"); // pick | processing | success | failed
  const [result, setResult] = useState(null);
  const [confetti, setConfetti] = useState([]);
  const [stepIdx, setStepIdx] = useState(0);

  const STEPS = ["Contacting your bank", "Authorizing payment", "Confirming order"];
  const emiCount = cart?.items?.filter((i) => i.emi_enabled === 1).length ?? 0;

  // Staged processing: steps advance while the checkout request is in flight.
  // The transition never fires before the LAST step has shown, so the loading
  // is honest (min ~1.35s real blocking) - no instant spinner flips.
  useEffect(() => {
    if (phase !== "processing") return;
    if (stepIdx >= STEPS.length - 1) return;
    const t = setTimeout(() => setStepIdx((i) => i + 1), 450);
    return () => clearTimeout(t);
  }, [phase, stepIdx]);

  useEffect(() => {
    if (phase === "success") {
      const bits = Array.from({ length: 14 }, (_, i) => ({
        left: 8 + Math.random() * 84,
        delay: i * 18,
        color: ["#5433eb", "#10b981", "#f59e0b", "#ec4899"][i % 4],
        drift: (Math.random() - 0.5) * 80,
      }));
      setConfetti(bits);
      const t = setTimeout(() => setConfetti([]), 1600);
      return () => clearTimeout(t);
    }
  }, [phase]);

  if (!cart) return null;

  // Hold the final outcome until the last step has rendered.
  const settle = (r, ok) => {
    if (stepIdx >= STEPS.length - 1) {
      setResult(r);
      setPhase(ok ? "success" : "failed");
      if (!ok) onFail?.(r);
    } else {
      const hold = setInterval(() => {
        setStepIdx((i) => {
          if (i >= STEPS.length - 1) {
            clearInterval(hold);
            setResult(r);
            setPhase(ok ? "success" : "failed");
            if (!ok) onFail?.(r);
            return i;
          }
          return i + 1;
        });
      }, 200);
    }
  };

  const pay = async () => {
    setStepIdx(0);
    setPhase("processing");
    try {
      const r = await checkoutCart(method, simulate);
      settle(r, !r.payment_failed);
    } catch (e) {
      settle({ message: e.message || "Checkout failed" }, false);
    }
  };

  const retry = async () => {
    if (result?.intervention_id) {
      respondToIntervention(result.intervention_id, "interact", "retried_payment").catch(() => {});
    }
    setStepIdx(0);
    setPhase("processing");
    try {
      const r = await checkoutCart(method, false);
      settle(r, !r.payment_failed);
    } catch (e) {
      settle({ message: e.message || "Checkout failed" }, false);
    }
  };

  const close = () => {
    if (result?.intervention_id && phase === "failed") {
      respondToIntervention(result.intervention_id, "dismiss", "dismissed").catch(() => {});
    }
    onClose();
  };

  return createPortal(
    <div className="pay-overlay" role="dialog" aria-label="Payment">
      <div className="pay-modal">
        {phase === "pick" && (
          <>
            <div className="pay-head">
              <h3>Secure checkout</h3>
              <button className="pay-close" onClick={onClose} aria-label="Close">×</button>
            </div>
            <div className="pay-total">{fmtINR(cartTotal(cart))} <span className="pay-total-sub">{cart.count} item{cart.count !== 1 ? "s" : ""}</span></div>
            {emiCount > 0 && (
              <div className="pay-emi-plan">
                <span className="icon">schedule</span>
                <span>EMI plan on {emiCount} item{emiCount !== 1 ? "s" : ""}: paying 1 of 3 instalments today, with 2 recorded as pending.</span>
              </div>
            )}
            <div className="pay-methods">
              {[
                { key: "UPI", label: "UPI", icon: "qr_code_2" },
                { key: "CARD", label: "Credit / Debit Card", icon: "credit_card" },
                { key: "COD", label: "Cash on Delivery", icon: "payments" },
              ].map((m) => (
                <button key={m.key} className={`pay-method${method === m.key ? " on" : ""}`}
                  onClick={() => setMethod(m.key)}>
                  <span className="icon">{m.icon}</span>
                  <span>{m.label}</span>
                </button>
              ))}
            </div>
            {method !== "COD" && (
              <label className="pay-simulate">
                <input type="checkbox" checked={simulate} onChange={(e) => setSimulate(e.target.checked)} />
                <span>Simulate payment failure</span>
              </label>
            )}
            <button className="pay-cta" onClick={pay}>Pay {fmtINR(cartTotal(cart))}</button>
          </>
        )}

        {phase === "processing" && (
          <div className="pay-processing">
            <div className="pay-spinner" />
            <p>Contacting your bank…</p>
          </div>
        )}

        {phase === "success" && (
          <div className="pay-success">
            {confetti.map((c, i) => (
              <span key={i} className="pay-confetti" style={{ left: `${c.left}%`, background: c.color, animationDelay: `${c.delay}ms` }} />
            ))}
            <svg className="pay-check" viewBox="0 0 52 52">
              <circle cx="26" cy="26" r="24" fill="none" />
              <path fill="none" d="M14 27l8 8 16-16" />
            </svg>
            <h3>Payment successful</h3>
            <p className="pay-order-id">Order ID <span className="mono">{result?.order_id}</span></p>
            <p className="pay-success-sub">{fmtINR(result?.total || cart.total)} · confirmation sent</p>
            <button className="pay-cta" onClick={onClose}>Done</button>
          </div>
        )}

        {phase === "failed" && (
          <>
            <div className="pay-head">
              <h3>Payment declined</h3>
              <button className="pay-close" onClick={close} aria-label="Close">×</button>
            </div>
            <div className="pay-fail-icon"><span className="icon">error</span></div>
            <p className="pay-fail-msg">
              {result?.message || "Your payment was declined."}<br />
              <strong>Your cart is safe.</strong> Nothing was charged and your items are still here.
            </p>
            <div className="pay-fail-actions">
              <button className="pay-cta" onClick={retry}>Retry payment</button>
              <button className="pay-ghost"
                onClick={() => { close(); onOpenChat?.("support", product?.sku_id, product?.title); }}>
                Contact support
              </button>
            </div>
          </>
        )}
      </div>
    </div>,
    document.body
  );
}
