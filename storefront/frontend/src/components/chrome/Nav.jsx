import { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { api, getToken, getUser } from "../../api";
import { useCart } from "../CartProvider";

/* ── Global Nav with search, categories, cart badge ── */
export default function Nav() {
  const u = getUser();
  const loc = useLocation();
  const nav = useNavigate();
  const { count } = useCart();
  const [q, setQ] = useState("");

  const search = (e) => {
    e.preventDefault();
    const params = new URLSearchParams();
    if (q) params.set("q", q);
    nav(`/?${params.toString()}`);
  };

  const isAuth = !!getToken();
  const isLoginPage = loc.pathname === "/login" || loc.pathname === "/register";
  const isAdminPage = loc.pathname.startsWith("/admin") || (u && u.role === "admin");

  const rawName = u?.username || "";
  const firstName = rawName.includes(".")
    ? rawName.split(".")[0].charAt(0).toUpperCase() + rawName.split(".")[0].slice(1)
    : rawName.charAt(0).toUpperCase() + rawName.slice(1);

  return (
    <nav className="nav">
      <Link to={u && u.role === "admin" ? "/admin" : "/"} className="nav-brand">
        <span>CartFlip</span><span className="brand-dot">.</span>
      </Link>
      {isAuth && !isLoginPage && !isAdminPage && (
        <form onSubmit={search} className="nav-search">
          <input
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="What are you shopping for today?"
          />
          <button className="nav-search-submit" type="submit" title="Search">
            <span className="icon">search</span>
          </button>
        </form>
      )}
      <div className="nav-links">
        {isAuth && !isLoginPage && !isAdminPage && (
          <Link to="/cart" className={`nav-icon-btn ${loc.pathname === "/cart" ? "active" : ""}`} title="Shopping Cart">
            <span className="icon">shopping_cart</span>
            {count > 0 && <span className="cart-badge">{count}</span>}
          </Link>
        )}
        {u && u.role === "admin" && (
          <span className="nav-icon-btn active" title="Admin Console">
            <span className="icon">admin_panel_settings</span>
          </span>
        )}
        {u && !isLoginPage && (
          <div className="user-profile-badge" title={u.username}>
            <span className="user-greeting">Hi, {firstName}</span>
            <div className="user-avatar-icon">
              <span className="icon">person</span>
            </div>
          </div>
        )}
        {u && !isLoginPage && (
          <button
            className="nav-icon-btn logout-btn"
            title="Logout"
            onClick={() => {
              api("/auth/logout", { method: "POST" }).catch(() => {});
              localStorage.clear();
              window.location.href = "/login";
            }}
          >
            <span className="icon">logout</span>
          </button>
        )}
      </div>
    </nav>
  );
}
