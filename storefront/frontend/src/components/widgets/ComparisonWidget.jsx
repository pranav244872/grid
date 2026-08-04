import { useState } from "react";
import { Link } from "react-router-dom";
import { compareProducts, fmtINR } from "../../api";
import { md } from "../../lib/md";
import WidgetCard, { Cta } from "./WidgetCard";

/* ── RC_COMPARISON: AI-rendered side-by-side, spec grid as fallback ── */
export default function ComparisonWidget({ interventionId, onDismiss, onInteract, similar, headline, body,
                                   product, onOpenChat }) {
  const [llm, setLlm] = useState(null);      // { reply, citations, source } | null
  const [llmState, setLlmState] = useState("idle"); // idle | loading | done | fallback
  const [srcOpen, setSrcOpen] = useState(false);

  const rows = similar && similar.length > 0
    ? similar.filter((p) => p && p.sku_id)
    : [];

  // The reveal click is the interaction. If the AI chat service is up, it
  // renders the comparison (real loading while it generates); otherwise the
  // grid shows.
  const reveal = (fn) => {
    fn();
    if (product?.sku_id) {
      setLlmState("loading");
      compareProducts(product.sku_id)
        .then((res) => {
          if (res && res.source === "gemini" && res.reply) {
            setLlm(res);
            setLlmState("done");
          } else {
            setLlmState("fallback");
          }
        })
        .catch(() => setLlmState("fallback"));
    } else {
      setLlmState("fallback");
    }
  };

  const attrs = [
    {
      label: "Price",
      render: (p) => (
        <>
          <div className="cmp-price">{fmtINR(p.price_inr)}</div>
          {p.emi_available === 1 && <div className="cmp-sub">{fmtINR(p.price_inr / 12)}/mo</div>}
        </>
      ),
    },
    {
      label: "EMI",
      render: (p) => (p.emi_available === 1 ? <span className="cmp-yes">Available</span> : <span className="cmp-no">Not offered</span>),
    },
    {
      label: "Rating",
      render: (p) => <span className="cmp-rating">★ {p.rating}</span>,
    },
    {
      label: "Reviews",
      render: (p) => (p.review_count || 0).toLocaleString("en-IN"),
    },
    {
      label: "Delivery",
      render: (p) => <span className="cmp-sub">{p.shipping_timeline || "N/A"}</span>,
    },
  ];

  const handleAction = () => {
    onInteract("viewed_comparison");
    if (product?.sku_id) {
      onOpenChat("compare", product.sku_id, product.title);
    }
  };

  return (
    <WidgetCard cause="RC_COMPARISON" headline={headline} body={body} interventionId={interventionId}
      onDismiss={onDismiss}
      revealLabel="Compare in AI Chat"
      onReveal={handleAction}
      footer={
        product ? (
          <Cta onClick={handleAction}>
            Compare in AI Chat
          </Cta>
        ) : null
      }
    >
      {llmState === "loading" && (
        <div className="cmp-llm-loading">
          <div className="cmp-llm-loading-head">
            <span className="chat-typing"><span /> <span /> <span /></span>
            <span>Comparing specs & reviews…</span>
          </div>
          <div className="chat-shimmer chat-shimmer-1" />
          <div className="chat-shimmer chat-shimmer-2" />
          <div className="chat-shimmer chat-shimmer-3" />
        </div>
      )}

      {llmState === "done" && llm && (
        <div className="cmp-llm">
          {md(llm.reply)}
          {llm.citations && llm.citations.length > 0 && (
            <>
              <button className="cmp-src-toggle" onClick={() => setSrcOpen(!srcOpen)}>
                {srcOpen ? "Hide sources" : `Sources (${llm.citations.length})`}
              </button>
              {srcOpen && (
                <ul className="cmp-sources">
                  {llm.citations.map((c) => (
                    <li key={c.n}><sup className="cmp-cite">{c.n}</sup> {c.source}</li>
                  ))}
                </ul>
              )}
            </>
          )}
          <span className="widget-source">◈ AI-generated comparison · grounded in catalog facts</span>
        </div>
      )}

      {llmState === "fallback" && rows.length > 0 && (
        <>
          <div className="cmp-grid" style={{ gridTemplateColumns: `auto repeat(${rows.length}, 1fr)` }}>
            <div className="cmp-attr cmp-corner" />
            {rows.map((p) => (
              <div className="cmp-prod" key={p.sku_id || p.title}>
                <Link to={`/product/${p.sku_id}`} className="cmp-title" onClick={() => onInteract("viewed_comparison")}>
                  {p.title}
                </Link>
              </div>
            ))}
            {attrs.map((a) => (
              <div className="cmp-row" key={a.label}>
                <div className="cmp-attr">{a.label}</div>
                {rows.map((p) => (
                  <div className="cmp-cell" key={p.sku_id || p.title}>{a.render(p)}</div>
                ))}
              </div>
            ))}
          </div>
          {llmState === "fallback" && (
            <span className="widget-source">◈ AI comparison unavailable; showing catalog facts</span>
          )}
        </>
      )}
    </WidgetCard>
  );
}
