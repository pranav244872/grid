import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../../api";
import { formatDateTime, formatDuration } from "../../utils/format";

export default function UserDetail() {
  const { userId } = useParams();
  const nav = useNavigate();
  const [profile, setProfile] = useState(null);
  const [sess, setSess] = useState(null);

  useEffect(() => {
    setProfile(null);
    setSess(null);
    let alive = true;
    const load = async () => {
      try {
        const [p, s] = await Promise.all([
          api(`/admin/users/${userId}`),
          api(`/admin/users/${userId}/sessions`),
        ]);
        if (!alive) return;
        setProfile(p);
        setSess(s);
      } catch { /* keep old */ }
    };
    load();
    const t = setInterval(load, 5000);
    return () => { alive = false; clearInterval(t); };
  }, [userId]);

  if (!profile) return <div className="ad-empty" style={{ padding: 64 }}>Loading shopper…</div>;

  return (
    <>
      <nav className="ad-crumb">
        <Link to="/admin/users" className="ad-back">← Back to Users</Link>
      </nav>

      <header className="ad-person-head">
        <div className="ad-avatar">{profile.username.slice(0, 1).toUpperCase()}</div>
        <div>
          <h1 className="ad-title">{profile.username}</h1>
          <p className="ad-sub">{profile.email} · {profile.role}</p>
        </div>
        <div className="ad-person-stats">
          <div><strong>{profile.sessions_count}</strong><span>sessions</span></div>
          <div><strong>{profile.at_risk_evals}</strong><span>at-risk evals</span></div>
          <div><strong>{profile.cart_items}</strong><span>in cart now</span></div>
          <div><strong>{profile.cart_epoch}</strong><span>cart epochs</span></div>
        </div>
      </header>

      <section className="ad-card">
        <h2 className="ad-card-title">Sessions</h2>
        <p className="ad-card-sub">Newest activity first · click a row to open the full timeline</p>
        <div className="ad-table-wrap">
          <table className="ad-table">
            <thead>
              <tr><th>Session</th><th>Started</th><th>Last active</th><th>Duration</th><th>Events</th><th>Status</th></tr>
            </thead>
            <tbody>
              {(!sess || sess.sessions.length === 0) && (
                <tr><td colSpan={6} className="ad-empty">No sessions yet. The shopper hasn't browsed.</td></tr>
              )}
              {(sess?.sessions || []).map((s) => (
                <tr key={s.session_id}
                    className="ad-row-link"
                    onClick={() => nav(`/admin/session/${s.session_id}?from=%2Fadmin%2Fusers%2F${userId}`)}>
                  <td className="mono">{s.session_id.slice(0, 16)}…</td>
                  <td className="ad-td-time">{formatDateTime(s.started_ts)}</td>
                  <td className="ad-td-time">{formatDateTime(s.last_ts)}</td>
                  <td>{formatDuration(s.last_ts - s.started_ts)}</td>
                  <td>{s.event_count}</td>
                  <td>{s.is_live
                        ? <span className="ad-chip ad-chip-live">● LIVE</span>
                        : <span className="ad-chip">ended</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}
