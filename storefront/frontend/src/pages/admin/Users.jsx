import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../../api";

export default function Users() {
  const nav = useNavigate();
  const [users, setUsers] = useState([]);
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const pageSize = 10;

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

  const filtered = useMemo(() => {
    if (!q) return users;
    const needle = q.toLowerCase();
    return users.filter((u) =>
      u.username.toLowerCase().includes(needle) || u.email.toLowerCase().includes(needle)
    );
  }, [users, q]);

  // Reset page to 1 when search filter changes
  useEffect(() => {
    setPage(1);
  }, [q]);

  const totalPages = Math.ceil(filtered.length / pageSize) || 1;
  const paginatedUsers = useMemo(() => {
    const start = (page - 1) * pageSize;
    return filtered.slice(start, start + pageSize);
  }, [filtered, page, pageSize]);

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
            {paginatedUsers.map((u) => (
              <tr key={u.id} className="ad-row-link" onClick={() => nav(`/admin/users/${u.id}`)}>
                <td className="ad-td-mute">{u.id}</td>
                <td className="ad-td-strong">{u.username}</td>
                <td className="ad-td-mute">{u.email}</td>
                <td><span className={`ad-chip${u.role === "admin" ? " ad-chip-violet" : ""}`}>{u.role}</span></td>
                <td>{u.cart_items} item{u.cart_items === 1 ? "" : "s"}</td>
                <td>{u.sessions_count}</td>
                <td className="mono ad-td-mute">
                  {u.last_session_id ? `${u.last_session_id.slice(0, 14)}…` : "N/A"}
                </td>
                <td><span className="ad-link">View →</span></td>
              </tr>
            ))}
          </tbody>
        </table>

        {filtered.length > pageSize && (
          <div className="ad-pagination">
            <span className="ad-page-info">
              Showing {((page - 1) * pageSize) + 1}–{Math.min(page * pageSize, filtered.length)} of {filtered.length} users
            </span>
            <div className="ad-page-btns">
              <button
                className="ad-btn-outline"
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
              >
                ← Prev
              </button>
              <span className="ad-page-num">
                Page {page} of {totalPages}
              </span>
              <button
                className="ad-btn-outline"
                disabled={page >= totalPages}
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
              >
                Next →
              </button>
            </div>
          </div>
        )}
      </div>
    </>
  );
}
