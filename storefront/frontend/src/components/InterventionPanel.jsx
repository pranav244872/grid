import React from "react";
import { useSession } from "./SessionState";
import { EmiWidget, ComparisonWidget, DeliveryWidget, ReviewWidget, NudgeWidget, GenericWidget } from "./Widgets";

function widgetFor(t, { cart, product, dismissToast, onDismissOuter }) {
  const props = {
    interventionId: t.intervention_id,
    headline: t.headline,
    body: t.body,
    explanation: t.explanation,
    shapDrivers: t.shap_drivers,
    onDismiss: () => { dismissToast(t.intervention_id); onDismissOuter && onDismissOuter(); },
  };
  switch (t.root_cause_id) {
    case "RC_PRICE":     return <EmiWidget cart={cart} {...props} />;
    case "RC_COMPARISON": {
      const fallback = product?.similar_products || cart?.items?.[0]?.similar_products || [];
      const alternatives = t.similar_products && t.similar_products.length > 0
        ? t.similar_products
        : fallback;
      const rows = t.anchor_product
        ? [t.anchor_product, ...alternatives]
        : alternatives;
      return <ComparisonWidget similar={rows} {...props} />;
    }
    case "RC_QUALITY":   return <ReviewWidget reviewSummary={product?.review_summary} {...props} />;
    case "RC_DELIVERY":  return <DeliveryWidget cart={cart} {...props} />;
    case "RC_LOW_INTENT": return <NudgeWidget cause="RC_LOW_INTENT" {...props} />;
    case "RC_GENERIC":
    default:             return t.state === "guardrail_default"
                            ? <NudgeWidget cause="RC_LOW_INTENT" {...props} />
                            : <GenericWidget {...props} />;
  }
}

export default function InterventionPanel({ cart, product, onDismiss }) {
  const { state, toasts, dismissToast } = useSession();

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
          {widgetFor(t, { cart, product, dismissToast, onDismissOuter: onDismiss })}
        </div>
      ))}
    </div>
  );
}
