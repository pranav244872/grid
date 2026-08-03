import WidgetCard, { Cta } from "./WidgetCard";

/* ── RC_PAYMENT_ISSUE: event-driven (checkout failure), not a decision ──── */
export default function PaymentWidget({ interventionId, onDismiss, onInteract, headline, body, onRetry,
                                onOpenChat, product }) {
  return (
    <WidgetCard cause="RC_PAYMENT_ISSUE" headline={headline} body={body} interventionId={interventionId}
      onDismiss={onDismiss}
      footer={
        <>
          <Cta onClick={() => { onInteract("retried_payment"); onRetry(); }}>Retry payment</Cta>
          <Cta kind="secondary"
            onClick={() => { onInteract("contacted_support"); onOpenChat("support", product?.sku_id, product?.title); }}>
            Contact support
          </Cta>
        </>
      }
    />
  );
}
