import React, { createContext, useContext, useEffect, useState, useCallback } from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter, Routes, Route, Navigate, Link, useLocation, useNavigate } from "react-router-dom";
import "./styles.css";
import { getUser, getToken, api } from "./api";
import Login from "./pages/Login";
import Register from "./pages/Register";
import Home from "./pages/Home";
import Product from "./pages/Product";
import Cart from "./pages/Cart";
import AdminLayout from "./pages/admin/AdminLayout";
import AdminOverview from "./pages/admin/Overview";
import AdminSessions from "./pages/admin/Sessions";
import AdminSessionDetail from "./pages/admin/SessionDetail";
import AdminInterventions from "./pages/admin/Interventions";
import AdminUsers from "./pages/admin/Users";
import AdminUserDetail from "./pages/admin/UserDetail";
import { SessionProvider, useSession } from "./components/SessionState";
import InterventionPanel from "./components/InterventionPanel";

/* ── Shared cart count context ── */
const CartCtx = createContext({ count: 0, refresh: () => {} });
export function useCart() { return useContext(CartCtx); }

function CartProvider({ children }) {
  const [count, setCount] = useState(0);
  const refresh = useCallback(async () => {
    if (!getToken()) return;
    try {
      const c = await api("/cart");
      setCount(c.count || 0);
    } catch { /* fail-open */ }
  }, []);
  useEffect(() => { refresh(); }, [refresh]);
  return <CartCtx.Provider value={{ count, refresh }}>{children}</CartCtx.Provider>;
}

/* ── Auth guards ── */
function RequireAuth({ children }) {
  const u = getUser();
  if (!getToken()) return <Navigate to="/login" replace />;
  if (u && u.role === "admin") return <Navigate to="/admin" replace />;
  return children;
}
function RequireAdmin({ children }) {
  const u = getUser();
  if (!getToken()) return <Navigate to="/login" replace />;
  if (!u || u.role !== "admin") return <Navigate to="/" replace />;
  return children;
}

/* ── Global Intervention Toast Component ── */
function GlobalInterventionToast() {
  const u = getUser();
  const loc = useLocation();
  // Don't show intervention toasts on login/register/admin pages;
  // the Cart page embeds its own InterventionPanel inline, so skip the global one there too.
  if (!u || u.role === "admin" || loc.pathname === "/login" || loc.pathname === "/register" || loc.pathname.startsWith("/admin") || loc.pathname === "/cart") {
    return null;
  }
  return <InterventionPanel />;
}

/* ── Hidden reset shortcut: Shift+R resets the session (scenario switch) ── */
function GlobalResetShortcut() {
  const { refresh } = useSession();
  const { refresh: refreshCart } = useCart();
  const loc = useLocation();

  useEffect(() => {
    const onKey = async (e) => {
      if (e.key !== "R" || !e.shiftKey) return;
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      if (!getToken()) return;
      if (loc.pathname === "/login" || loc.pathname === "/register" || loc.pathname.startsWith("/admin")) return;
      e.preventDefault();
      try {
        await api("/cart/reset", { method: "POST" });
        console.log(
          "%c[CartFlip]%c 🔄 Session reset (Shift+R) — epoch re-armed, intervention cleared.",
          "background: #f59e0b; color: #fff; font-weight: bold; padding: 3px 8px; border-radius: 4px;",
          "color: #b45309; font-weight: 600;"
        );
      } catch { /* fail-open */ }
      refreshCart();
      refresh();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [refresh, refreshCart, loc.pathname]);

  return null;
}

/* ── Global Nav with search, categories, cart badge ── */
function Nav() {
  const u = getUser();
  const loc = useLocation();
  const nav = useNavigate();
  const { count } = useCart();
  const [q, setQ] = useState("");
  const [categories, setCats] = useState([]);
  const [category, setCat] = useState("");

  // Load categories once
  useEffect(() => {
    if (getToken()) {
      api("/products/categories").then((r) => setCats(r.categories || [])).catch(() => {});
    }
  }, []);

  const search = (e) => {
    e.preventDefault();
    const params = new URLSearchParams();
    if (q) params.set("q", q);
    if (category) params.set("category", category);
    nav(`/?${params.toString()}`);
  };

  const onCategoryChange = (e) => {
    setCat(e.target.value);
    const params = new URLSearchParams();
    if (q) params.set("q", q);
    if (e.target.value) params.set("category", e.target.value);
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
        {isAuth && !isAdminPage && (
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
        {u && (
          <div className="user-profile-badge" title={u.username}>
            <span className="user-greeting">Hi, {firstName}</span>
            <div className="user-avatar-icon">
              <span className="icon">person</span>
            </div>
          </div>
        )}
        {u && (
          <button
            className="nav-icon-btn logout-btn"
            title="Logout"
            onClick={() => { localStorage.clear(); window.location.href = "/login"; }}
          >
            <span className="icon">logout</span>
          </button>
        )}
      </div>
    </nav>
  );
}

/* ── Offer Strip (below nav) ── */
function OfferStrip() {
  const u = getUser();
  const loc = useLocation();
  const isAuth = !!getToken();
  const isLoginPage = loc.pathname === "/login" || loc.pathname === "/register";
  const isAdminPage = loc.pathname.startsWith("/admin") || (u && u.role === "admin");
  const [closed, setClosed] = useState(false);

  if (!isAuth || isLoginPage || isAdminPage || closed) return null;

  return (
    <div className="offer-strip">
      <div className="offer-content">
        <span className="offer-item"><span className="icon offer-icon">local_shipping</span> <strong>Free delivery</strong> on all orders</span>
        <span className="offer-divider">|</span>
        <span className="offer-item"><span className="icon offer-icon">credit_card</span> <strong>No-cost EMI</strong> on eligible items</span>
        <span className="offer-divider">|</span>
        <span className="offer-item"><span className="icon offer-icon">published_with_changes</span> <strong>30-day returns</strong> — no questions asked</span>
      </div>
      <button className="offer-close-btn" title="Dismiss announcement" onClick={() => setClosed(true)}>
        <span className="icon">close</span>
      </button>
    </div>
  );
}

/* ── Footer ── */
function Footer() {
  const u = getUser();
  const loc = useLocation();
  const isLoginPage = loc.pathname === "/login" || loc.pathname === "/register";
  if (isLoginPage) return null;
  const isAdminPage = loc.pathname.startsWith("/admin") || (u && u.role === "admin");
  return (
    <footer className="site-footer">
      <div className="footer-inner">
        <div className="footer-col footer-brand-col">
          <div className="footer-brand">
            <span>CartFlip</span><span className="brand-dot">.</span>
          </div>
          <p className="footer-tagline">
            Intelligent shopping powered by personalized customer discovery.
            Every interaction is processed to deliver the most relevant experience.
          </p>
        </div>
        {!isAdminPage && (
          <>
            <div className="footer-col">
              <h4>Shop</h4>
              <Link to="/">All Products</Link>
              <Link to="/?category=Electronics">Electronics</Link>
              <Link to="/?category=Fashion">Fashion</Link>
              <Link to="/?category=Home+%26+Kitchen">Home & Kitchen</Link>
              <Link to="/?category=Beauty">Beauty</Link>
            </div>
            <div className="footer-col">
              <h4>Help</h4>
              <span>Track Order</span>
              <span>Return Policy</span>
              <span>Cancellations</span>
              <span>Payments</span>
              <span>FAQ</span>
            </div>
            <div className="footer-col">
              <h4>About</h4>
              <span>About CartFlip</span>
              <span>Flipkart GRiD 8.0</span>
              <span>SIGIR Dataset</span>
              <span>Customer Transparency</span>
              <span>Contact Us</span>
            </div>
          </>
        )}
      </div>
      <div className="footer-bottom">
        <span>© 2025 CartFlip · Flipkart GRiD 8.0 Hackathon</span>
        <span className="footer-bottom-links">
          <span>Privacy</span>
          <span>Terms</span>
          <span>Cookies</span>
        </span>
      </div>
    </footer>
  );
}

/* ── Global Sidebar Rail (Icon navigation for all shop pages) ── */
function GlobalSidebarRail() {
  const u = getUser();
  const loc = useLocation();
  const nav = useNavigate();
  const isAuth = !!getToken();
  const isLoginPage = loc.pathname === "/login" || loc.pathname === "/register";
  const isAdminPage = loc.pathname.startsWith("/admin") || (u && u.role === "admin");

  if (!isAuth || isLoginPage || isAdminPage) return null;

  const items = [
    { key: "home", label: "Home", path: "/", icon: "home" },
    { key: "deals", label: "Deals & Offers", path: "/#deals", icon: "sell" },
    { key: "top", label: "Top Picks", path: "/#top-picks", icon: "favorite" },
    { key: "cart", label: "Shopping Cart", path: "/cart", icon: "shopping_bag" },
  ];

  return (
    <aside className="global-sidebar-rail" aria-label="Navigation Rail">
      {items.map((it) => {
        const isActive = loc.pathname === it.path || (it.path === "/" && loc.pathname === "/" && !loc.hash);
        return (
          <button
            key={it.key}
            className={`rail-btn ${isActive ? "active" : ""}`}
            title={it.label}
            onClick={() => {
              if (it.path.startsWith("/#")) {
                if (loc.pathname !== "/") {
                  nav("/");
                  setTimeout(() => {
                    document.getElementById(it.path.replace("/#", ""))?.scrollIntoView({ behavior: "smooth" });
                  }, 150);
                } else {
                  document.getElementById(it.path.replace("/#", ""))?.scrollIntoView({ behavior: "smooth" });
                }
              } else {
                nav(it.path);
              }
            }}
          >
            <span className="icon">{it.icon}</span>
          </button>
        );
      })}
    </aside>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <CartProvider>
        <SessionProvider>
          <Nav />
          <OfferStrip />
          <GlobalInterventionToast />
          <GlobalResetShortcut />
          <GlobalSidebarRail />
          <Routes>
            <Route path="/login" element={<Login />} />
            <Route path="/register" element={<Register />} />
            <Route path="/" element={<RequireAuth><Home /></RequireAuth>} />
            <Route path="/product/:sku" element={<RequireAuth><Product /></RequireAuth>} />
            <Route path="/cart" element={<RequireAuth><Cart /></RequireAuth>} />
            <Route path="/admin" element={<RequireAdmin><AdminLayout /></RequireAdmin>}>
              <Route index element={<AdminOverview />} />
              <Route path="sessions" element={<AdminSessions />} />
              <Route path="session/:sessionId" element={<AdminSessionDetail />} />
              <Route path="interventions" element={<AdminInterventions />} />
              <Route path="users" element={<AdminUsers />} />
              <Route path="users/:userId" element={<AdminUserDetail />} />
            </Route>
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
          <Footer />
        </SessionProvider>
      </CartProvider>
    </BrowserRouter>
  );
}

ReactDOM.createRoot(document.getElementById("root")).render(<App />);
