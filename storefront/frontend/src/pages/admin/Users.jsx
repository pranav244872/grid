import React, { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../../api";

export default function Users() {
  const nav = useNavigate();
  const [users, setUsers] = useState([]);
  const [q, setQ] = useState("");

  useEffect(() => {
    let alive = true;
    const load = async () => {
      try {
        const d = await api("/admin/users");
        if (alive) setUsers(d.users || []);
      } catch { /* keep old */ }
    };
    load();
    const t = setInterval(load, 5000);
    return () => { alive = false; clearInterval(t); };
  }, []);

  const filtered = users.filter((u) =>
    !q || u.username.toLowerCase().includes(q.toLowerCase()) || u.email.toLowerCase().includes(q.toLowerCase()));

  return (
    <>
      <header className="ad-head">
        <div>
          <h1 className="ad-title">Users</h1>
          <p className="ad-sub">{users.length} accounts · click a row to drill into their sessions</p>
        </div>
        <div className="ad-head-tools">
          <input
            className="ad-input"
            placeholder="Search name or email…"
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
        </div>
      </header>

      <div className="ad-card ad-table-wrap">
        <table className="ad-table">
          <thead>
            <tr>
              <th>ID</th><th>Shopper</th><th>Email</th><th>Role</th>
              <th>Cart now</th><th>Sessions</th><th>Latest session</th><th></th>
            </tr>
          </thead>
          <tbody>
            {filtered.length === 0 && <tr><td colSpan={8} className="ad-empty">No users match.</td></tr>}
            {filtered.map((u) => (
              <tr key={u.id} className="ad-row-link" onClick={() => nav(`/admin/users/${u.id}`)}>
                <td className="ad-td-mute">#{u.id}</td>
                <td className="ad-td-strong">{u.username}</td>
                <td className="ad-td-mute">{u.email}</td>
                <td><span className={`ad-chip${u.role === "admin" ? " ad-chip-violet" : ""}`}>{u.role}</span></td>
                <td>{u.cart_items} item{u.cart_items === 1 ? "" : "s"}</td>
                <td>{u.sessions_count}</td>
                <td className="mono ad-td-mute">
                  {u.last_session_id ? `${u.last_session_id.slice(0, 14)}…` : "—"}
                </td>
                <td><span className="ad-link">View →</span></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
