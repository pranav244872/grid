import { useState } from "react";

export const BADGE_MAP = {
  RC_PRICE: { icon: "payments", label: "Zero-Stress EMI Offer" },
  RC_QUALITY: { icon: "verified", label: "Quality Summary & Reviews" },
  RC_COMPARISON: { icon: "compare_arrows", label: "Side-by-Side Comparison" },
  RC_DELIVERY: { icon: "local_shipping", label: "Delivery Guarantee" },
  RC_LOW_INTENT: { icon: "bookmark", label: "Saved Cart Assistant" },
  RC_GENERIC: { icon: "auto_awesome", label: "CartFlip Offer Assist" },
  RC_PAYMENT_ISSUE: { icon: "credit_score", label: "Payment Assistance" },
};

export function Cta({ onClick, children, kind = "primary", busy = false, disabled = false }) {
  return (
    <button className={`widget-btn widget-btn-${kind}`} onClick={onClick}
      disabled={disabled || busy} aria-busy={busy}>
      {busy && <span className="btn-spin" aria-hidden="true" />}
      {children}
    </button>
  );
}

/**
 * Interactive intervention card. Every tap is recorded (3-state logging):
 *  - primary CTA → logs a specific action + flips the row to 'interacted'
 *  - ×          → logs 'dismissed' (row stays open — checkout still converts)
 * The morph from toast to panel is pure CSS (transform + delayed fade).
 */
export default function WidgetCard({ cause, headline, body, explanation, shapDrivers, interventionId, onDismiss,
                      children, footer, revealLabel, onReveal }) {
  const [expanded, setExpanded] = useState(false);
  const [revealed, setRevealed] = useState(false);
  const [morphing, setMorphing] = useState(false);
  const [dismissed, setDismissed] = useState(false);

  if (dismissed) return null;
  if (!headline && !body && !children && !footer) return null;

  const badge = BADGE_MAP[cause] || BADGE_MAP.RC_GENERIC;

  // Signature toast→panel morph: the CTA is the interaction. Clicking it
  // records the action (3-state) and reveals the panel content with the
  // 320ms transform morph + delayed content crossfade.
  const reveal = () => {
    setRevealed(true);
    setMorphing(true);
    onReveal?.();
    setTimeout(() => setMorphing(false), 340);
  };

  return (
    <div className={`widget widget-${cause}${morphing ? " widget-reveal" : ""}`}>
      <div className="widget-head">
        <span className="widget-badge">
          <span className="icon">{badge.icon}</span>
          <span>{badge.label}</span>
        </span>
        <button className="widget-close" title="Dismiss" aria-label="Dismiss"
          onClick={() => { setDismissed(true); onDismiss(); }}>
          ×
        </button>
      </div>
      {headline && <div className="widget-headline">{headline}</div>}
      {body && <div className="widget-body">{body}</div>}
      {revealLabel && !revealed && (
        <div className="widget-cta-row">
          <Cta onClick={reveal}>{revealLabel}</Cta>
        </div>
      )}
      {revealed && children}
      {explanation && (
        <button className="widget-explain" onClick={() => setExpanded(!expanded)}>
          {expanded ? "Hide why" : "Why am I seeing this?"}
        </button>
      )}
      {expanded && explanation && (
        <div className="widget-detail">
          <div className="widget-detail-text">{explanation}</div>
          {shapDrivers && <div className="widget-shap">Key signals: {shapDrivers}</div>}
        </div>
      )}
      {(!revealLabel || revealed) && footer && <div className="widget-cta-row">{footer}</div>}
    </div>
  );
}
