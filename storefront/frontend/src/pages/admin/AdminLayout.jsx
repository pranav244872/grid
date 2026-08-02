import React from "react";
import { NavLink, Outlet } from "react-router-dom";

/* ── Icons (Material paths, 20px viewBox 24) ── */
const ICONS = {
  overview: "M3 13h8V3H3v10zm0 8h8v-6H3v6zm10 0h8V11h-8v10zm0-18v6h8V3h-8z",
  activity: "M3 12h4l2-7 4 14 2-7h6v-2h-3.6l-1.4 4.9-4-14-2.8 9.1H5v2z",
  sessions: "M4 6h16v2H4V6zm0 5h16v2H4v-2zm0 5h10v2H4v-2z",
  users: "M16 11c1.66 0 2.99-1.34 2.99-3S17.66 5 16 5s-3 1.34-3 3 1.34 3 3 3zm-8 0c1.66 0 2.99-1.34 2.99-3S9.66 5 8 5 5 6.34 5 8s1.34 3 3 3zm0 2c-2.33 0-7 1.17-7 3.5V19h14v-2.5c0-2.33-4.67-3.5-7-3.5zm8 0c-.29 0-.62.02-.97.05 1.16.84 1.97 1.97 1.97 3.45V19h6v-2.5c0-2.33-4.67-3.5-7-3.5z",
  interventions: "M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm1 15h-2v-2h2v2zm0-4h-2V7h2v6z",
};

function Icon({ d }) {
  return (
    <svg className="ad-icon" viewBox="0 0 24 24" width="20" height="20" fill="currentColor" aria-hidden="true">
      <path d={d} />
    </svg>
  );
}

const LINKS = [
  { to: "/admin", icon: "overview", label: "Overview", end: true },
  { to: "/admin/sessions", icon: "sessions", label: "Sessions" },
  { to: "/admin/interventions", icon: "interventions", label: "Interventions" },
  { to: "/admin/users", icon: "users", label: "Users" },
];

export default function AdminLayout() {
  return (
    <div className="ad-wrap">
      <aside className="ad-side">
        <div className="ad-side-brand">
          <span className="icon admin-title-icon">psychology</span>
          <div>
            <strong>Mission Control</strong>
            <div className="ad-side-sub">Decision orchestrator</div>
          </div>
        </div>
        <nav className="ad-side-nav">
          {LINKS.map((l) => (
            <NavLink
              key={l.to}
              to={l.to}
              end={l.end}
              className={({ isActive }) => `ad-side-link${isActive ? " active" : ""}`}
            >
              <Icon d={ICONS[l.icon]} />
              <span>{l.label}</span>
            </NavLink>
          ))}
        </nav>
        <div className="ad-side-foot">
          <span className="ad-live-dot" /> engine live
        </div>
      </aside>
      <main className="ad-main">
        <Outlet />
      </main>
    </div>
  );
}
