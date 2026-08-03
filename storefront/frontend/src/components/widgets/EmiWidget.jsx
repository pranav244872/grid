import { useState } from "react";
import { applyEmi } from "../../api";
import WidgetCard, { Cta } from "./WidgetCard";

/* ── RC_PRICE: no-cost EMI (single eligible item) ────────────────────────
   EMI is offered ONLY when the offer matrix says so (one item, emi_available,
   not already on EMI). The anchor is the CART item — EMI applies to what you'd
   actually pay for. The verdict's anchor_product is the engine's cart anchor
   (in the cart at verdict time), so it works even on pages where the cart
   isn't loaded (PDP toast via GlobalChrome); the /cart/emi endpoint
   re-validates membership on click. The honest stale copy only renders when
   the cart is visible and the item is missing, or the click was rejected. */
export default function EmiWidget({ interventionId, onDismiss, onInteract, cart, headline, body, product, anchorProduct }) {
  const [emiDone, setEmiDone] = useState(false);
  const [busy, setBusy] = useState(false);
  const [gone, setGone] = useState(false);
  const anchor = anchorProduct ?? cart?.items?.[0] ?? product;
  const cartKnown = Array.isArray(cart?.items);
  const item = cartKnown ? cart.items.find((i) => i.sku_id === anchor?.sku_id) : null;
  const stale = !anchor?.sku_id || (cartKnown ? !item : gone);

  const doEmi = async () => {
    if (stale || busy) return;
    setBusy(true);
    try {
      await applyEmi(anchor.sku_id);
      setEmiDone(true);
      onInteract("clicked_emi", { sku_id: anchor.sku_id });
    } catch {
      setGone(true);
    } finally {
      setBusy(false);
    }
  };

  return (
    <WidgetCard cause="RC_PRICE" headline={headline} body={body} interventionId={interventionId}
      onDismiss={onDismiss}
      footer={
        stale ? (
          <span className="widget-done">This item is no longer in your cart.</span>
        ) : emiDone ? (
          <span className="widget-done">✓ No-cost EMI applied — see installments in your cart</span>
        ) : (
          <Cta onClick={doEmi} busy={busy}>Activate No-Cost EMI</Cta>
        )
      }
    />
  );
}
