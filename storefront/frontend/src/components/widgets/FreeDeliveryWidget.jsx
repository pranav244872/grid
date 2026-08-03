import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { waiveDelivery } from "../../api";
import WidgetCard, { Cta } from "./WidgetCard";

function fmtClock(ms) {
  const s = Math.max(0, Math.floor(ms / 1000));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  const pad = (n) => String(n).padStart(2, "0");
  return `${pad(h)}:${pad(m)}:${pad(sec)}`;
}

/* ── RC_PRICE free-delivery offer (separate from the EMI widget) ─────────
   "Free delivery on this order — today only." The action button IS the claim:
   clicking it grants the cart-wide waiver server-side (one call also flips the
   intervention row to 'interacted'), then redirects to /cart where the fee
   shows ₹0 and checkout is one tap away. Anything added later stays free. */
export default function FreeDeliveryWidget({ interventionId, onDismiss, onInteract, headline, body,
                                     offerExpiresAt }) {
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState(false);
  const [expired, setExpired] = useState(false);
  const [now, setNow] = useState(Date.now());
  const claimedRef = useRef(false);

  // Server-authoritative deadline (epoch ms). Client clock only drives the
  // ticking display — validity is re-checked server-side at claim + checkout.
  const expires = offerExpiresAt ? new Date(offerExpiresAt).getTime() : null;

  useEffect(() => {
    if (!expires) return;
    const tick = () => {
      setNow(Date.now());
      if (Date.now() >= expires) setExpired(true);
    };
    tick();
    const iv = setInterval(tick, 1000);
    return () => clearInterval(iv);
  }, [expires]);

  const claimAndGo = async () => {
    if (busy || claimedRef.current || expired) return;
    claimedRef.current = true;
    setBusy(true);
    setError("");
    try {
      await waiveDelivery(interventionId, "checkout_now");
      setDone(true);
      onInteract?.("checkout_now", { waived: true });
      // The claim redirects to the cart: the fee shows ₹0 and checkout is one
      // tap away. Adding more products keeps delivery free.
      navigate("/cart");
    } catch (e) {
      claimedRef.current = false;
      setBusy(false);
      setError("Couldn't claim the offer — try again.");
    }
  };

  return (
    <WidgetCard cause="RC_PRICE" headline={headline} body={body} interventionId={interventionId}
      onDismiss={onDismiss}
      footer={
        <>
          {done ? (
            <span className="widget-done">✓ Free delivery active on this order — check out any time before midnight</span>
          ) : expired ? (
            <>
              <span className="widget-done">This offer ended at midnight — standard delivery charges apply.</span>
              <Cta kind="secondary" onClick={() => navigate("/cart")}>View cart</Cta>
            </>
          ) : (
            <>
              {expires && (
                <div className="fd-countdown">
                  <span className="fd-countdown-label">Offer expires in</span>
                  <span className="fd-countdown-clock">{fmtClock(expires - now)}</span>
                  <span className="fd-countdown-sub">Add more to your cart — delivery stays free.</span>
                </div>
              )}
              <Cta onClick={claimAndGo} busy={busy} disabled={!expires}>Checkout now</Cta>
            </>
          )}
          {error && <div className="widget-error">{error}</div>}
        </>
      }
    />
  );
}
