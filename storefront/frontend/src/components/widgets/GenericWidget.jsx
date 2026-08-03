import WidgetCard, { Cta } from "./WidgetCard";

export default function GenericWidget({ interventionId, onDismiss, onInteract, headline, body, onOpenChat,
                                product }) {
  return (
    <WidgetCard cause="RC_GENERIC" headline={headline} body={body} interventionId={interventionId}
      onDismiss={onDismiss}
      footer={
        <Cta onClick={() => { onInteract("asked_question"); onOpenChat("support", product?.sku_id, product?.title); }}>
          Ask us anything
        </Cta>
      }
    />
  );
}
