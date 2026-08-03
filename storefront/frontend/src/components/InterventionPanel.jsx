import { useSession } from "./SessionState";
import {
  EmiWidget, FreeDeliveryWidget, ComparisonWidget, DeliveryWidget, ReviewWidget, NudgeWidget,
  GenericWidget, PaymentWidget,
} from "./widgets";

function widgetFor(t, ctx) {
  const props = {
    interventionId: t.intervention_id,
    headline: t.headline,
    body: t.body,
    explanation: t.explanation,
    shapDrivers: t.shap_drivers,
    onDismiss: () => ctx.dismiss(t.intervention_id),
    onInteract: (action, payload) => ctx.interact(t.intervention_id, action, payload),
    product: ctx.product || t.anchor_product,
    anchorProduct: t.anchor_product,
    onOpenChat: ctx.onOpenChat,
    onOpenDelivery: ctx.onOpenDelivery,
    onRetry: ctx.onRetryPayment,
  };
  // Guardrail state always renders the soft nudge — never the cause widget.
  // (Previously a low-confidence RC_PRICE row showed guardrail copy under the
  // "Zero-Stress EMI Offer" badge — a badge/copy mismatch.)
  if (t.state === "guardrail_default") return <NudgeWidget {...props} />;
  switch (t.root_cause_id) {
    case "RC_PRICE":
      // Two distinct widgets — the offer matrix decides which one:
      // free_delivery (multi-item / non-EMI / already-waived) vs emi (single
      // eligible item). Never the same component for both.
      if (t.offer_type === "free_delivery") {
        return <FreeDeliveryWidget offerExpiresAt={t.offer_expires_at} {...props} />;
      }
      return <EmiWidget cart={ctx.cart} {...props} />;
    case "RC_COMPARISON": {
      const fallback = ctx.product?.similar_products || ctx.cart?.items?.[0]?.similar_products || [];
      const alternatives = t.similar_products && t.similar_products.length > 0
        ? t.similar_products
        : fallback;
      const rows = t.anchor_product
        ? [t.anchor_product, ...alternatives]
        : alternatives;
      return <ComparisonWidget similar={rows} {...props} />;
    }
    case "RC_QUALITY":
      return <ReviewWidget reviewSummary={ctx.product?.review_summary} {...props} />;
    case "RC_DELIVERY":
      return <DeliveryWidget {...props} />;
    case "RC_LOW_INTENT":
      return <NudgeWidget {...props} />;
    case "RC_PAYMENT_ISSUE":
      return <PaymentWidget {...props} />;
    case "RC_GENERIC":
    default:
      return <GenericWidget {...props} />;
  }
}

export default function InterventionPanel({ cart, product, onOpenChat, onOpenDelivery, onRetryPayment }) {
  const { state, toasts, dismiss, interact } = useSession();

  // Compose bar only when the stack is empty and ML is actively evaluating —
  // avoids layout thrashing while a toast is already visible mid-scroll.
  const showComposing = state?.state === "evaluating" && toasts.length === 0;
  const nothing = !showComposing && toasts.length === 0;
  if (nothing) return null;

  return (
    <div className="toast-container">
      {showComposing && (
        <div className="widget widget-composing" key="composing">
          <div className="widget-composing-bar" />
          <span className="widget-composing-text">Analyzing your cart…</span>
        </div>
      )}
      {toasts.map((t) => (
        <div key={t.intervention_id} className="toast-card">
          {widgetFor(t, { cart, product, dismiss, interact, onOpenChat, onOpenDelivery, onRetryPayment })}
        </div>
      ))}
    </div>
  );
}
