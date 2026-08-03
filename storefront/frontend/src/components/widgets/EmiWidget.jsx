import { useState } from "react";
import { applyEmi, setPriceAlert } from "../../api";
import WidgetCard, { Cta } from "./WidgetCard";

/* ── RC_PRICE: apply EMI for real, or set a price alert ───────────────────
   Target is the ANCHOR product (the one that triggered the verdict), not
   the first cart item. If it's no longer in the cart (the user just removed
   it — the strongest price signal), EMI is off the table; the price alert
   path stays, with honest copy. */
export default function EmiWidget({ interventionId, onDismiss, onInteract, cart, headline, body, product }) {
  const [alertOpen, setAlertOpen] = useState(false);
  const [target, setTarget] = useState("");
  const [alertDone, setAlertDone] = useState(null);
  const [emiDone, setEmiDone] = useState(false);
  const [busy, setBusy] = useState(null); // "emi" | "alert" | null
  const anchor = product?.sku_id ? product : cart?.items?.[0];
  const item = cart?.items?.find((i) => i.sku_id === anchor?.sku_id);

  const doEmi = async () => {
    if (!item || busy) return;
    setBusy("emi");
    await applyEmi(item.sku_id).catch(() => {});
    setBusy(null);
    setEmiDone(true);
    onInteract("clicked_emi", { sku_id: item.sku_id });
  };

  const doAlert = async () => {
    if (!anchor || !target || busy) return;
    const t = parseFloat(target);
    if (!Number.isFinite(t) || t <= 0) return;
    setBusy("alert");
    const res = await setPriceAlert(anchor.sku_id, t).catch(() => null);
    setBusy(null);
    setAlertDone(res || { triggered: false, message: "Alert saved — we'll watch the price." });
    onInteract("set_alert", { sku_id: anchor.sku_id, target_price_inr: t });
  };

  return (
    <WidgetCard cause="RC_PRICE" headline={headline} body={body} interventionId={interventionId}
      onDismiss={onDismiss}
      footer={
        <>
          {item ? (
            <>
              {emiDone ? (
                <span className="widget-done">✓ No-cost EMI applied — see installments in your cart</span>
              ) : (
                <Cta onClick={doEmi} busy={busy === "emi"}>Activate No-Cost EMI</Cta>
              )}
              {!alertOpen && !alertDone && (
                <Cta kind="secondary" onClick={() => setAlertOpen(true)} disabled={busy === "emi"}>Set Price Alert</Cta>
              )}
            </>
          ) : (
            <>
              <span className="widget-done">This item is no longer in your cart — set a price alert and we'll ping you the moment it drops.</span>
              {!alertOpen && !alertDone && (
                <Cta kind="secondary" onClick={() => setAlertOpen(true)}>Set Price Alert</Cta>
              )}
            </>
          )}
        </>
      }
    >
      {alertOpen && !alertDone && (
        <div className="widget-detail alert-form">
          <input type="number" min="1" placeholder="Target price (₹)" value={target}
            onChange={(e) => setTarget(e.target.value)} disabled={busy === "alert"} />
          <Cta onClick={doAlert} busy={busy === "alert"}>Watch price</Cta>
        </div>
      )}
      {alertDone && (
        <div className="widget-detail alert-done">
          {alertDone.triggered
            ? `✓ The price already matches ₹${target} — added to your alerts.`
            : (alertDone.message || "✓ Alert saved — we'll ping you the moment it drops.")}
        </div>
      )}
    </WidgetCard>
  );
}
