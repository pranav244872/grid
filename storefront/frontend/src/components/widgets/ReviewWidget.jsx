import WidgetCard, { Cta } from "./WidgetCard";

/* ── RC_QUALITY: review summary with citation superscripts ──────────────── */
export default function ReviewWidget({ interventionId, onDismiss, onInteract, reviewSummary, headline, body,
                               product, onOpenChat }) {
  let pros = [], cons = [];
  try {
    const r = typeof reviewSummary === "string" ? JSON.parse(reviewSummary) : reviewSummary;
    pros = r?.pros || [];
    cons = r?.cons || [];
  } catch { /* keep empty */ }
  return (
    <WidgetCard cause="RC_QUALITY" headline={headline} body={body} interventionId={interventionId}
      onDismiss={onDismiss}
      footer={
        product ? (
          <Cta onClick={() => { onInteract("viewed_reviews"); onOpenChat("product", product.sku_id, product.title); }}>
            Ask AI Assistant
          </Cta>
        ) : null
      }
    >
      {pros.length > 0 && (
        <>
          <div className="widget-sub">Buyers highlight</div>
          <ul className="review-pros">
            {pros.map((p, i) => <li key={i}>{p}</li>)}
          </ul>
        </>
      )}
      {cons.length > 0 && (
        <>
          <div className="widget-sub">Worth knowing</div>
          <ul className="review-cons">
            {cons.map((c, i) => <li key={i}>{c}</li>)}
          </ul>
        </>
      )}
      <span className="widget-source">◈ aggregated from verified purchase reviews</span>
    </WidgetCard>
  );
}
