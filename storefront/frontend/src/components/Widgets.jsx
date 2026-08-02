import React, { useState } from "react";
import { api, fmtINR } from "../api";

function respond(id, response) {
  if (id == null) return;
  api("/session/intervention/respond", {
    method: "POST",
    body: { intervention_id: id, response },
  }).catch(() => {});
}

const BADGE_MAP = {
  RC_PRICE: { icon: "payments", label: "Zero-Stress EMI Offer" },
  RC_QUALITY: { icon: "verified", label: "Quality Summary & Reviews" },
  RC_COMPARISON: { icon: "compare_arrows", label: "Side-by-Side Comparison" },
  RC_DELIVERY: { icon: "local_shipping", label: "Delivery Guarantee" },
  RC_LOW_INTENT: { icon: "bookmark", label: "Saved Cart Assistant" },
  RC_GENERIC: { icon: "auto_awesome", label: "CartFlip Offer Assist" },
};

function WidgetCard({ headline, body, cause, interventionId, onDismiss, children, explanation, shapDrivers }) {
  const [dismissed, setDismissed] = useState(false);

  console.log(
    `%c[WidgetCard UI Render 🎨]%c Displaying Toast Widget -> cause: ${cause}, headline: "${headline}", dismissed: ${dismissed}`,
    "background: #10b981; color: #fff; font-weight: bold; padding: 4px 8px; border-radius: 4px; font-size: 12px;",
    "color: #047857; font-weight: bold;"
  );

  if (dismissed) return null;
  if (!headline && !body && !children) return null;

  const badge = BADGE_MAP[cause] || BADGE_MAP.RC_GENERIC;

  return (
    <div className={`widget widget-${cause}`}>
      <button
        className="widget-close"
        title="Dismiss"
        onClick={() => { setDismissed(true); respond(interventionId, "dismissed"); onDismiss && onDismiss(); }}
      >
        ×
      </button>
      <div className="widget-badge">
        <span className="icon">{badge.icon}</span>
        <span>{badge.label}</span>
      </div>
      {headline && <div className="widget-headline">{headline}</div>}
      {body && <div className="widget-body">{body}</div>}
      {children}
    </div>
  );
}

export function NudgeWidget({ cause, headline, body, interventionId, onDismiss, explanation, shapDrivers }) {
  return (
    <WidgetCard cause={cause} headline={headline} body={body} explanation={explanation} shapDrivers={shapDrivers}
      interventionId={interventionId} onDismiss={onDismiss} />
  );
}

export function EmiWidget({ cart, headline, body, interventionId, onDismiss, explanation, shapDrivers }) {
  return (
    <WidgetCard
      headline={headline}
      body={body}
      explanation={explanation}
      shapDrivers={shapDrivers}
      cause="RC_PRICE" interventionId={interventionId} onDismiss={onDismiss}
    />
  );
}

export function ComparisonWidget({ similar, headline, body, interventionId, onDismiss, explanation, shapDrivers }) {
  return (
    <WidgetCard headline={headline} body={body} explanation={explanation} shapDrivers={shapDrivers}
      cause="RC_COMPARISON" interventionId={interventionId} onDismiss={onDismiss}
    >
      {similar && similar.length > 0 && (
        <div className="compare-grid">
          <div className="compare-row compare-head">
            <span>Product</span><span>Price</span><span>Rating</span>
          </div>
          {similar.map((s) => (
            <div className="compare-row" key={s.sku_id || s.title}>
              <span>{s.title}</span><span>{fmtINR(s.price_inr)}</span><span>★ {s.rating}</span>
            </div>
          ))}
        </div>
      )}
    </WidgetCard>
  );
}

export function DeliveryWidget({ cart, headline, body, interventionId, onDismiss, explanation, shapDrivers }) {
  return (
    <WidgetCard
      headline={headline}
      body={body}
      explanation={explanation}
      shapDrivers={shapDrivers}
      cause="RC_DELIVERY" interventionId={interventionId} onDismiss={onDismiss}
    />
  );
}

export function ReviewWidget({ reviewSummary, headline, body, interventionId, onDismiss, explanation, shapDrivers }) {
  let pros = [], cons = [];
  try {
    const r = typeof reviewSummary === "string" ? JSON.parse(reviewSummary) : reviewSummary;
    pros = r?.pros || [];
    cons = r?.cons || [];
  } catch { /* keep empty */ }
  return (
    <WidgetCard headline={headline} body={body} explanation={explanation} shapDrivers={shapDrivers}
      cause="RC_QUALITY" interventionId={interventionId} onDismiss={onDismiss}
    >
      {pros.length > 0 && (
        <ul className="review-pros">
          {pros.map((p, i) => <li key={i}>{p}</li>)}
        </ul>
      )}
      {cons.length > 0 && (
        <ul className="review-cons">
          {cons.map((c, i) => <li key={i}>{c}</li>)}
        </ul>
      )}
    </WidgetCard>
  );
}

export function GenericWidget({ headline, body, interventionId, onDismiss, explanation, shapDrivers }) {
  return (
    <WidgetCard cause="RC_GENERIC" headline={headline} body={body} explanation={explanation} shapDrivers={shapDrivers}
      interventionId={interventionId} onDismiss={onDismiss} />
  );
}
