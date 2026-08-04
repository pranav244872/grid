import { useEffect, useMemo, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { api } from "../../api";

const EV_META = {
  add_to_cart:          { chip: "ad-ev-add_to_cart", label: "Added to cart", icon: "+" },
  remove_from_cart:     { chip: "ad-ev-remove_from_cart", label: "Removed from cart", icon: "−" },
  product_detail_view:  { chip: "ad-ev-product_detail_view", label: "Viewed product detail", icon: "👁" },
  view_offers:          { chip: "ad-ev-view_offers", label: "Viewed offers", icon: "🏷" },
  view_product:         { chip: "ad-ev-view_product", label: "Viewed product", icon: "👁" },
  search:               { chip: "ad-ev-search", label: "Searched", icon: "🔎" },
  heartbeat:            { chip: "ad-ev-heartbeat", label: "Dwell heartbeat", icon: "💓" },
  heartbeat_dwell:      { chip: "ad-ev-heartbeat_dwell", label: "Dwelling (fired evaluation)", icon: "🎯" },
  checkout:             { chip: "ad-ev-checkout", label: "Checked out", icon: "✓" },
  login:                { chip: "ad-ev-login", label: "Session started", icon: "▶" },
};

const HEARTBEAT_EVENTS = new Set(["heartbeat", "heartbeat_dwell"]);

function fmtIST(value) {
  if (value == null || value === "") return value;
  let d;
  if (typeof value === "number") {
    d = new Date(value);
  } else {
    d = new Date(String(value).replace(" ", "T") + "Z");
  }
  if (isNaN(d)) return value;
  return d.toLocaleString("en-IN", {
    timeZone: "Asia/Kolkata",
    day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit",
    second: "2-digit", hour12: false,
  });
}

function respChip(r) {
  const map = {
    clicked:   "ad-rp ad-rp-clicked",
    converted: "ad-rp ad-rp-converted",
    dismissed: "ad-rp ad-rp-dismissed",
    ignored:   "ad-rp",
  };
  return map[r] || "ad-rp ad-rp-pending";
}

function ExplainBlock({ iv }) {
  const [state, setState] = useState(null); // {explanation, source, cached} | "busy" | {error}
  const load = () => {
    if (state) return;
    setState("busy");
    api(`/admin/interventions/${iv.id}/explain_ai`)
      .then((d) => setState(d))
      .catch((e) => setState({ error: e.message }));
  };
  if (!state) {
    return (
      <button className="ad-btn-outline" onClick={load}>
        <span className="icon">smart_toy</span> Explain with AI
      </button>
    );
  }
  if (state === "busy") {
    return <div className="ad-explain ad-explain-loading">✨ AI is writing the analyst narrative… (~10–20s)</div>;
  }
  if (state.error) {
    return <div className="ad-explain ad-explain-err">Explanation failed: {state.error}</div>;
  }
  return (
    <div className="ad-explain">
      <div className="ad-explain-head">
        <span className="icon">smart_toy</span> AI analyst note
        <span className={`ad-chip${state.source === "gemini" ? " ad-chip-violet" : ""}`}>
          {state.source}{state.cached ? " · cached" : ""}
        </span>
      </div>
      <p>{state.explanation}</p>
    </div>
  );
}

export default function SessionDetail() {
  const { sessionId } = useParams();
  const [sp] = useSearchParams();
  const backTo = sp.get("from") || "/admin/sessions";
  const [data, setData] = useState(null);
  const [showHeartbeats, setShowHeartbeats] = useState(false);

  const load = async () => {
    try { setData(await api(`/admin/session/${sessionId}`)); } catch { /* keep */ }
  };

  useEffect(() => {
    setData(null);
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sessionId]);

  useEffect(() => {
    if (!data?.is_live) return;
    const t = setInterval(load, 2500);
    return () => clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data?.is_live, sessionId]);

  const events = useMemo(() => {
    let evs = (data?.events || []).slice();
    evs.sort((a, b) => a.ts_epoch_ms - b.ts_epoch_ms);
    if (!showHeartbeats) evs = evs.filter((e) => !HEARTBEAT_EVENTS.has(e.event_type));
    return evs;
  }, [data, showHeartbeats]);

  if (!data) {
    return <div className="ad-empty" style={{ padding: 64 }}>Loading session…</div>;
  }

  return (
    <>
      <nav className="ad-crumb">
        <Link to={backTo} className="ad-back">← Back</Link>
        <h1 className="ad-title mono">{data.session_id}</h1>
        {data.username && <Link className="ad-link" to={`/admin/users`}>{data.username}</Link>}
        {data.is_live && <span className="ad-chip ad-chip-live">● LIVE · auto-refreshing</span>}
      </nav>

      {/* ── 1 · What the shopper did ── */}
      <section className="ad-card">
        <div className="ad-card-head-row">
          <div>
            <h2 className="ad-card-title">What the shopper did</h2>
            <p className="ad-card-sub">Chronological timeline, oldest first</p>
          </div>
          <label className="ad-toggle">
            <input type="checkbox" checked={showHeartbeats} onChange={(e) => setShowHeartbeats(e.target.checked)} />
            show heartbeats
          </label>
        </div>
        {events.length === 0 && <p className="ad-empty">No events recorded.</p>}
        <ol className="ad-timeline">
          {events.map((ev, i) => {
            const m = EV_META[ev.event_type] || { chip: "", label: ev.event_type, icon: "•" };
            return (
              <li className="ad-tl-item" key={i}>
                <span className={`ad-tl-dot ${m.chip}`}>{m.icon}</span>
                <div className="ad-tl-body">
                  <strong>{m.label}</strong>
                  {ev.sku_id && <> <span className="mono ad-tl-extra">{ev.sku_id}</span></>}
                  {ev.query && <span className="ad-tl-extra">“{ev.query}”</span>}
                </div>
                <time className="ad-tl-time">{fmtIST(ev.ts_epoch_ms)}</time>
              </li>
            );
          })}
        </ol>
      </section>

      {/* ── 2 · What the ML decided ── */}
      <section className="ad-card">
        <h2 className="ad-card-title">What the ML engine decided</h2>
        <p className="ad-card-sub">One evaluation per cart epoch (120s window)</p>
        <div className="ad-table-wrap">
          <table className="ad-table">
            <thead>
              <tr><th></th><th>Time</th><th>Trigger</th><th>At risk</th><th>Model A risk</th><th>Cause</th><th>Classifier conf.</th><th>Guardrail</th></tr>
            </thead>
            <tbody>
              {data.evaluations.length === 0 && (
                <tr><td colSpan={8} className="ad-empty">Not evaluated yet. Waits for a decisive moment (remove, comparison, dwell beat, window close).</td></tr>
              )}
              {data.evaluations.map((e) => (
                <tr key={e.id}>
                  <td className="ad-td-mute">{e.id}</td>
                  <td className="ad-td-time">{fmtIST(e.ts)}</td>
                  <td><span className="ad-chip">{e.trigger_event}</span></td>
                  <td>{e.at_risk ? <span className="ad-chip ad-chip-warn">yes</span> : <span className="ad-chip">no</span>}</td>
                  <td>{e.risk_score != null ? e.risk_score.toFixed(2) : "N/A"}</td>
                  <td>{e.root_cause_id || "N/A"}</td>
                  <td>{e.confidence != null ? e.confidence.toFixed(2) : "N/A"}</td>
                  <td>{e.guardrail_applied ? "✓" : ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* ── 3 · What we showed the shopper ── */}
      <section className="ad-card">
        <h2 className="ad-card-title">What we showed the shopper</h2>
        <p className="ad-card-sub">Intervention popups & how the shopper responded</p>
        {data.interventions.length === 0 && (
          <p className="ad-empty">Nothing shown. The engine stayed quiet (organic or frozen).</p>
        )}
        {data.interventions.map((iv) => (
          <article className="ad-iv" key={iv.id}>
            <header className="ad-iv-head">
              <span className="ad-chip ad-chip-violet">{iv.root_cause_id}</span>
              <span className={`ad-chip ${respChip(iv.user_response).replace("ad-rp ", "") || ""}`}>{iv.user_response || "pending"}</span>
              <span className="ad-chip">{iv.llm_used ? `copy: gemini (${iv.llm_latency_ms}ms)` : "copy: template"}</span>
              {iv.ts && <time className="ad-tl-time">{fmtIST(iv.ts)}</time>}
            </header>
            <h3 className="ad-iv-headline">{iv.headline}</h3>
            <p className="ad-iv-body">{iv.body}</p>
            {iv.explanation && <p className="ad-iv-meta">Why this intervention: {iv.explanation}</p>}
            {iv.shap_drivers && <p className="ad-iv-meta mono">SHAP: {iv.shap_drivers}</p>}
            <ExplainBlock iv={iv} />
          </article>
        ))}
      </section>
    </>
  );
}
