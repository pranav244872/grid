import { useState } from "react";
import WidgetCard, { Cta } from "./WidgetCard";

/* ── RC_LOW_INTENT: save cart / support ─────────────────────────────────── */
export default function NudgeWidget({ interventionId, onDismiss, onInteract, headline, body, onOpenChat,
                              product }) {
  const [saved, setSaved] = useState(false);
  const [busy, setBusy] = useState(false);
  return (
    <WidgetCard cause="RC_LOW_INTENT" headline={headline} body={body} interventionId={interventionId}
      onDismiss={onDismiss}
      footer={
        <>
          {saved ? (
            <span className="widget-done">✓ Cart saved — it stays across visits and device restarts</span>
          ) : (
            <Cta onClick={() => {
              setBusy(true);
              setTimeout(() => { setBusy(false); setSaved(true); onInteract("saved_cart"); }, 400);
            }} busy={busy}>
              Save my cart
            </Cta>
          )}
          <Cta kind="secondary"
            onClick={() => { onInteract("contacted_support"); onOpenChat("support", product?.sku_id, product?.title); }}>
            Talk to us
          </Cta>
        </>
      }
    />
  );
}
