import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../api";

/* Small reusable bits */

function StatCard({ label, value, sub, tone }) {
  return (
    <div className={`ad-stat${tone ? ` ad-stat-${tone}` : ""}`}>
      <div className="ad-stat-value">{value ?? "—"}</div>
      <div className="ad-stat-label">{label}</div>
      {sub && <div className="ad-stat-sub">{sub}</div>}
    </div>
  );
}

function CauseBars({ breakdown }) {
  const items = Object.entries(breakdown || {});
  const max = Math.max(1, ...items.map(([, v]) => v));
  return (
    <div className="ad-causes">
      {items.length === 0 && <p className="ad-empty">No interventions yet.</p>}
      {items.map(([cause, count]) => (
        <div className="ad-bar-row" key={cause}>
          <span className="ad-bar-label">{cause}</span>
          <div className="ad-bar-track">
            <div className="ad-bar-fill" style={{ width: `${(count / max) * 100}%` }} />
          </div>
          <span className="ad-bar-count">{count}</span>
        </div>
      ))}
    </div>
  );
}

export default function Overview() {
  const [ov, setOv] = useState(null);
  const [feed, setFeed] = useState([]);

  useEffect(() => {
    let alive = true;
    const load = async () => {
      try {
        const [o, f] = await Promise.all([
          api("/admin/overview"),
          api("/admin/live_feed?limit=18"),
        ]);
        if (!alive) return;
        setOv(o);
        setFeed(f.events || []);
      } catch { /* keep old data */ }
    };
    load();
    const t = setInterval(load, 3000);
    return () => { alive = false; clearInterval(t); };
  }, []);

  const resp = ov?.responses || {};
  const funnel = [
    { k: "shown", label: "Shown", v: ov?.interventions_shown ?? 0 },
    { k: "interacted", label: "Interacted", v: resp.interacted || 0 },
    { k: "converted", label: "Converted", v: resp.converted || 0 },
    { k: "ignored", label: "Ignored", v: resp.ignored || 0 },
  ];
  const funnelMax = Math.max(1, ov?.interventions_shown || 0);

  const perCause = ov?.per_cause_rates || {};
  const causeRows = Object.entries(perCause);

  return (
    <>
      <header className="ad-head">
        <h1 className="ad-title">Overview</h1>
        <p className="ad-sub">Real-time decision system health · refreshes every 3s</p>
      </header>

      <div className="ad-stat-grid">
        <StatCard label="Evaluations" value={ov?.total_evaluations} sub="ML decisions made" />
        <StatCard label="At-risk sessions" value={ov?.at_risk_count} tone={ov?.at_risk_count > 0 ? "warn" : ""} sub="flagged by Model A" />
        <StatCard label="Interventions shown" value={ov?.interventions_shown} sub="popups delivered" />
        <StatCard label="Engagement (CTR)" value={ov?.click_through_rate} tone="good" sub="interacted + converted" />
        <StatCard label="Guardrail rate" value={ov ? `${ov.guardrail_rate}%` : "—"} sub="low-confidence nudges" />
        <StatCard label="AI explanations"
          value={ov ? ov.llm_calls : undefined}
          sub={ov ? `admin-only · avg ${ov.llm_avg_ms != null ? ov.llm_avg_ms + "ms" : "—"}` : "—"} />
      </div>

      <div className="ad-grid-2">
        <section className="ad-card">
          <h2 className="ad-card-title">Outcome funnel</h2>
          <p className="ad-card-sub">3-state: converted (epoch checkout) &gt; interacted (engaged) &gt; ignored</p>
          <div className="ad-funnel">
            {funnel.map((f) => (
              <div className="ad-funnel-row" key={f.k}>
                <span className="ad-bar-label">{f.label}</span>
                <div className="ad-bar-track">
                  <div className={`ad-bar-fill ad-fill-${f.k}`} style={{ width: `${(f.v / funnelMax) * 100}%` }} />
                </div>
                <span className="ad-bar-count">{f.v}</span>
              </div>
            ))}
          </div>
        </section>

        <section className="ad-card">
          <h2 className="ad-card-title">Root causes</h2>
          <p className="ad-card-sub">Why shoppers hesitated</p>
          {ov && <CauseBars breakdown={ov.root_cause_breakdown} />}
        </section>
      </div>

      {causeRows.length > 0 && (
        <section className="ad-card">
          <h2 className="ad-card-title">Conversion by cause</h2>
          <p className="ad-card-sub">
            Per-cause conversion rates. Note: RC_LOW_INTENT alerts are designed to end at
            “interacted” — their payoff is a deferred cart return, not an in-epoch checkout.
          </p>
          <div className="ad-table-wrap">
            <table className="ad-table">
              <thead>
                <tr><th>Cause</th><th>Shown</th><th>Converted</th><th>Interacted</th><th>Ignored</th><th>Conversion</th></tr>
              </thead>
              <tbody>
                {causeRows.map(([cause, c]) => (
                  <tr key={cause}>
                    <td className="ad-td-strong">{cause}</td>
                    <td>{c.shown}</td>
                    <td>{c.converted}</td>
                    <td>{c.interacted}</td>
                    <td>{c.ignored}</td>
                    <td><span className="ad-chip ad-chip-good">{c.conversion_rate}%</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      <section className="ad-card">
        <h2 className="ad-card-title">Live activity</h2>
        <p className="ad-card-sub">Raw clicks, views & cart events as they happen</p>
        <div className="ad-table-wrap">
          <table className="ad-table">
            <thead>
              <tr><th>Time</th><th>Shopper</th><th>Session</th><th>Event</th><th>Product</th><th>Search</th></tr>
            </thead>
            <tbody>
              {feed.length === 0 && (
                <tr><td colSpan={6} className="ad-empty">Waiting for activity…</td></tr>
              )}
              {feed.map((e, i) => (
                <tr key={i}>
                  <td className="ad-td-time">{new Date(e.ts_epoch_ms).toLocaleTimeString()}</td>
                  <td className="ad-td-strong">{e.username}</td>
                  <td>
                    <Link className="ad-link mono" to={`/admin/session/${e.session_id}?from=%2Fadmin`}>
                      {e.session_id.slice(0, 14)}…
                    </Link>
                  </td>
                  <td><span className={`ad-chip ad-ev-${e.event_type}`}>{e.event_type}</span></td>
                  <td className="ad-td-mute">
                    {e.product_title ? `${e.brand ? e.brand + " " : ""}${e.product_title}` : e.sku_id || "—"}
                  </td>
                  <td className="ad-td-mute">{e.query ? `“${e.query}”` : ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}
