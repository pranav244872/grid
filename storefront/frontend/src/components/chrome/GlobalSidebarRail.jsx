import { useLocation, useNavigate } from "react-router-dom";
import { getUser } from "../../api";

/* ── Global Sidebar Rail (Icon navigation for all shop pages) ── */
export default function GlobalSidebarRail() {
  const u = getUser();
  const loc = useLocation();
  const nav = useNavigate();
  const isAuth = !!u;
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
