import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../../api";
import { formatDateTime, formatDuration } from "../../utils/format";

const OUTCOMES = ["all", "converted", "intervened", "unsuccessful"];

const OUTCOME_CHIP = {
  converted: "ad-chip-good",
  intervened: "ad-chip-live",
  unsuccessful: "ad-chip",
};

export default function Sessions() {
  const nav = useNavigate();
  const [rows, setRows] = useState([]);
  const [q, setQ] = useState("");
  const [onlyLive, setOnlyLive] = useState(false);
  const [onlyRisk, setOnlyRisk] = useState(false);
  const [outcome, setOutcome] = useState("all");

  useEffect(() => {
    let alive = true;
    const load = async () => {
      try {
        const d = await api("/admin/sessions?limit=200");
        if (alive) setRows(d.sessions || []);
      } catch { /* keep old */ }
    };
    load();
    const t = setInterval(load, 4000);
    return () => { alive = false; clearInterval(t); };
  }, []);

  const filtered = useMemo(() => {
    let r = rows;
    if (onlyLive) r = r.filter((s) => s.is_live);
    if (onlyRisk) r = r.filter((s) => s.max_risk != null);
    if (outcome !== "all") r = r.filter((s) => s.outcome === outcome);
    if (q) {
      const needle = q.toLowerCase();
      r = r.filter((s) =>
        s.session_id.toLowerCase().includes(needle) || s.username.toLowerCase().includes(needle));
    }
    return r;
  }, [rows, q, onlyLive, onlyRisk, outcome]);

  const counts = useMemo(() => {
    const c = { converted: 0, intervened: 0, unsuccessful: 0 };
    for (const s of rows) c[s.outcome] = (c[s.outcome] || 0) + 1;
    return c;
  }, [rows]);

  return (
    <>
      <header className="ad-head">
        <div>
          <h1 className="ad-title">Sessions</h1>
          <p className="ad-sub">{filtered.length} of {rows.length} shopping sessions · newest activity first</p>
        </div>
        <div className="ad-head-tools">
          <input
            className="ad-input"
            placeholder="Search session or shopper…"
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
          <button
            className={`ad-pill${onlyLive ? " on" : ""}`}
            onClick={() => setOnlyLive((v) => !v)}
          >
            <span className="ad-live-dot" /> Live only
          </button>
          <button
            className={`ad-pill${onlyRisk ? " on" : ""}`}
            onClick={() => setOnlyRisk((v) => !v)}
          >
            At-risk only
          </button>
        </div>
      </header>

      <div className="ad-head-tools" style={{ marginBottom: 14 }}>
        {OUTCOMES.map((o) => (
          <button key={o} className={`ad-pill${outcome === o ? " on" : ""}`} onClick={() => setOutcome(o)}>
            {o === "all" ? `All (${rows.length})` : `${o[0].toUpperCase() + o.slice(1)} (${counts[o] || 0})`}
          </button>
        ))}
      </div>

      <div className="ad-card ad-table-wrap">
        <table className="ad-table">
          <thead>
            <tr>
              <th>Shopper</th><th>Session</th><th>Started</th><th>Duration</th>
              <th>Events</th><th>ML evals</th><th>Max risk</th><th>Cause</th><th>Popups</th><th>Spent</th><th>Outcome</th><th>Status</th>
            </tr>
          </thead>
          <tbody>
            {filtered.length === 0 && (
              <tr><td colSpan={12} className="ad-empty">No sessions match.</td></tr>
            )}
            {filtered.map((s) => (
              <tr
                key={s.session_id}
                className="ad-row-link"
                onClick={() => nav(`/admin/session/${s.session_id}`)}
              >
                <td className="ad-td-strong">{s.username}</td>
                <td className="mono">{s.session_id.slice(0, 14)}…</td>
                <td className="ad-td-time">{formatDateTime(s.started_ts)}</td>
                <td>{formatDuration(s.last_ts - s.started_ts)}</td>
                <td>{s.event_count}</td>
                <td>{s.evals}</td>
                <td>{s.max_risk != null ? s.max_risk.toFixed(2) : "N/A"}</td>
                <td>{s.last_cause || "N/A"}</td>
                <td>{s.interventions || "N/A"}</td>
                <td>{s.spent_inr ? `₹${Number(s.spent_inr).toLocaleString("en-IN")}` : "N/A"}</td>
                <td>
                  <span className={`ad-chip ${OUTCOME_CHIP[s.outcome] || "ad-chip"}`}>
                    {s.outcome === "converted"
                      ? (s.converted_ivs ? "Converted" : "Bought (organic)")
                      : s.outcome === "intervened" ? "Intervened" : "Unsuccessful"}
                  </span>
                </td>
                <td>
                  {s.is_live
                    ? <span className="ad-chip ad-chip-live">● LIVE</span>
                    : <span className="ad-chip">ended</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
