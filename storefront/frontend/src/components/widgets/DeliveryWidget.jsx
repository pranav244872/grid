import WidgetCard, { Cta } from "./WidgetCard";

/* ── RC_DELIVERY ────────────────────────────────────────────────────────── */
export default function DeliveryWidget({ interventionId, onDismiss, onInteract, headline, body, product,
                                 onOpenDelivery }) {
  return (
    <WidgetCard cause="RC_DELIVERY" headline={headline} body={body} interventionId={interventionId}
      onDismiss={onDismiss}
      footer={
        product ? (
          <Cta onClick={() => {
            onInteract("learn_more", { sku_id: product.sku_id });
            onOpenDelivery?.(product.sku_id, product.title);
          }}>
            Check delivery details
          </Cta>
        ) : null
      }
    />
  );
}
