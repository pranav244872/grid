import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../../api";
import { formatDateTime } from "../../utils/format";

const FILTERS = ["all", "converted", "interacted", "pending", "ignored"];

export default function Interventions() {
  const nav = useNavigate();
  const [ivs, setIvs] = useState([]);
  const [ov, setOv] = useState(null);
  const [filter, setFilter] = useState("all");
  const [cause, setCause] = useState("all");

  useEffect(() => {
    let alive = true;
    const load = async () => {
      try {
        const [i, o] = await Promise.all([
          api("/admin/interventions?limit=150"),
          api("/admin/overview"),
        ]);
        if (!alive) return;
        setIvs(i.interventions || []);
        setOv(o);
      } catch { /* keep old */ }
    };
    load();
    const t = setInterval(load, 4000);
    return () => { alive = false; clearInterval(t); };
  }, []);

  const causes = useMemo(() => [...new Set(ivs.map((i) => i.root_cause_id))].sort(), [ivs]);
  const filtered = useMemo(() => {
    let r = ivs;
    if (filter !== "all") r = r.filter((i) => (i.user_response || "pending") === filter);
    if (cause !== "all") r = r.filter((i) => i.root_cause_id === cause);
    return r;
  }, [ivs, filter, cause]);

  const resp = ov?.responses || {};
  const shown = ov?.interventions_shown ?? 0;

  return (
    <>
      <header className="ad-head">
        <div>
          <h1 className="ad-title">Interventions</h1>
          <p className="ad-sub">Popups the engine showed · how shoppers responded</p>
        </div>
      </header>

      {ov && (
        <div className="ad-stat-grid">
          <div className="ad-stat"><div className="ad-stat-value">{shown}</div><div className="ad-stat-label">Shown</div></div>
          <div className="ad-stat ad-stat-good"><div className="ad-stat-value">{resp.interacted || 0}</div><div className="ad-stat-label">Interacted</div><div className="ad-stat-sub">engaged, no checkout yet</div></div>
          <div className="ad-stat"><div className="ad-stat-value">{resp.converted || 0}</div><div className="ad-stat-label">Converted</div></div>
          <div className="ad-stat"><div className="ad-stat-value">{resp.ignored || 0}</div><div className="ad-stat-label">Ignored</div></div>
        </div>
      )}

      <div className="ad-head-tools" style={{ marginBottom: 14 }}>
        {FILTERS.map((f) => (
          <button key={f} className={`ad-pill${filter === f ? " on" : ""}`} onClick={() => setFilter(f)}>
            {f === "all" ? "All" : f[0].toUpperCase() + f.slice(1)}
          </button>
        ))}
        <span className="ad-sep" />
        {causes.map((c) => (
          <button key={c} className={`ad-pill${cause === c ? " on" : ""}`} onClick={() => setCause(cause === c ? "all" : c)}>
            {c}
          </button>
        ))}
      </div>

      <div className="ad-card ad-table-wrap">
        <table className="ad-table">
          <thead>
            <tr><th>Time</th><th>Session</th><th>Cause</th><th>Popup headline</th><th>Copy</th><th>Response</th><th>Actions</th><th></th></tr>
          </thead>
          <tbody>
            {filtered.length === 0 && <tr><td colSpan={8} className="ad-empty">No interventions match.</td></tr>}
            {filtered.map((i) => (
              <tr key={i.id}
                  className="ad-row-link"
                  onClick={() => nav(`/admin/session/${i.session_id}?from=%2Fadmin%2Finterventions`)}>
                <td className="ad-td-time">{formatDateTime(i.ts)}</td>
                <td className="mono ad-td-mute">{i.session_id.slice(0, 14)}…</td>
                <td><span className="ad-chip ad-chip-violet">{i.root_cause_id}</span>{' '}
                  <span className={`ad-chip${i.decision_source === "deterministic_override" ? "" : " ad-chip-violet"}`}>
                    {({ taxonomy_rule: "rule-based", deterministic_override: "rule-based", model: "classifier", event: "event" })[i.decision_source] ?? "classifier"}
                  </span></td>
                <td className="ad-td-strong">{i.headline || "N/A"}</td>
                <td className="ad-td-mute">{i.llm_used ? "gemini" : "template"}</td>
                <td><span className="ad-chip">{i.user_response || "pending"}</span></td>
                <td className="ad-td-mute">
                  {i.actions && i.actions.length > 0
                    ? i.actions.map((a, idx) => (
                        <span key={idx} className="ad-chip">{a.action}</span>
                      ))
                    : "N/A"}
                </td>
                <td className="ad-link">Open →</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
