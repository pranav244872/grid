import { useEffect } from "react";
import { useLocation } from "react-router-dom";
import { api, getToken } from "../../api";
import { useSession } from "../SessionState";
import { useCart } from "../CartProvider";

/* ── Hidden reset shortcut: Shift+R resets the session (scenario switch) ── */
export default function GlobalResetShortcut() {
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
